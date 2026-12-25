"""Phân quyền nhị phân (đề xuất website §9): sổ đăng ký quyền, đổi quyền tài khoản, tính năng của đơn vị, điều cần rà về bảo mật, nhật ký.

`effective_mask = ((OR mask vai trò | grant_mask) & ~deny_mask) & feature_mask của đơn vị`. Mỗi thay đổi và dòng nhật ký của nó nằm trong
một transaction (cần replica set)."""
import json
import os
import re
import unicodedata
from datetime import timezone

from bson.int64 import Int64
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from services.api.app.registry import Refused

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
with open(os.path.join(ROOT, "seed", "permissions.json"), encoding="utf-8") as f:
    REG = json.load(f)
BIT = {p["name"]: 1 << p["bit"] for p in REG["permissions"]}
KNOWN = sum(BIT.values())
ORG_GRANTABLE = int(REG["org_grantable"], 16)
ROLE_NAMES = REG["org_assignable_roles"]                             # `sys_admin` không gán được qua API
SYSTEM_ONLY = sum(1 << b for b in REG["grant_forbidden_bits"])       # chỉ đi với vai trò sys_admin
APPROVED_ONLY = sum(1 << b for b in REG["system_grant_only_bits"])   # cần người thứ hai duyệt
AUDIT_PAGE = 50


def names_of(mask):
    return [n for n, b in BIT.items() if mask & b]


def mask_of(names):
    unknown = [n for n in names if n not in BIT]
    if unknown:
        raise Refused(422, "unknown_permission")
    return sum({BIT[n] for n in names})


def ts(d):
    """Giờ UTC không kèm múi giờ của MongoDB → giây epoch."""
    return d.replace(tzinfo=timezone.utc).timestamp() if d else None


def role_masks(db, session=None):
    return {r["_id"]: int(r["mask"]) for r in db.roles.find({}, {"mask": 1}, session=session)}


def effective(roles, grant, deny, feature, masks):
    m = grant
    for r in roles:
        m |= masks.get(r, 0)
    return (m & ~deny) & (feature if feature is not None else ~0)


def transact(db, fn):
    with db.client.start_session() as s:
        return s.with_transaction(fn, read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"))


def acting(db, s, actor):
    """Người làm còn đúng quyền đã kiểm ở đầu yêu cầu không. Có ghi vào tài khoản của họ, nên hai quản trị khóa nhau cùng lúc thì
    hai transaction va nhau và người làm sau bị từ chối."""
    if not db.users.update_one({"_id": actor.id, "status": "active", "perm_version": actor.version}, {"$inc": {"admin_actions": 1}}, session=s).matched_count:
        raise Refused(401, "perm_stale")


def record(db, s, actor, org, action, target, now, before, after):
    db.audit_logs.insert_one({"org_id": org, "actor_id": actor.id, "action": action, "target": target, "at": now, "before": before, "after": after}, session=s)


def hexes(**masks):
    return {k: "0x%X" % v for k, v in masks.items()}


# ---------- tài khoản

def change_user(db, actor, scope, uid, now, seen=None, roles=None, grant=None, deny=None, status=None):
    """Đổi một tài khoản trong phạm vi `scope` ({} là mọi đơn vị). `seen`: perm_version người đổi đang thấy. → (effective_mask, perm_version)."""
    def tx(s):
        acting(db, s, actor)
        t = db.users.find_one({"$and": [{"_id": uid}, scope]}, session=s)
        if not t:
            raise Refused(404, "not_found")
        if uid == actor.id:
            raise Refused(403, "self_change")
        if seen is not None and seen != t["perm_version"]:
            raise Refused(409, "concurrent_change")
        old = {"roles": t["roles"], "grant": int(t["grant_mask"]), "deny": int(t["deny_mask"]), "eff": int(t["effective_mask"]), "status": t["status"]}
        new = {**old, **{k: v for k, v in (("roles", roles), ("grant", grant), ("deny", deny), ("status", status)) if v is not None}}
        new["roles"] = list(dict.fromkeys(new["roles"]))
        if set(new["roles"]) == set(old["roles"]):
            new["roles"] = old["roles"]
        rights = [new[k] != old[k] for k in ("roles", "grant", "deny")]
        if any(rights) and t["org_id"] is None:
            raise Refused(403, "system_account")                   # quyền của quản trị hệ thống chỉ đổi ở nơi triển khai
        if new["roles"] != old["roles"] and (not new["roles"] or set(new["roles"]) - set(ROLE_NAMES)):
            raise Refused(403, "role_not_assignable")
        if new["grant"] < 0 or new["deny"] < 0 or (new["grant"] ^ old["grant"]) & ~ORG_GRANTABLE:
            # bit ngoài ORG_GRANTABLE (vd. bit 23 do quản trị hệ thống cấp) không được thêm, cũng không được gỡ ở đây
            raise Refused(403, "grant_outside_org_grantable")
        if (new["deny"] ^ old["deny"]) & ~KNOWN:
            raise Refused(422, "unknown_permission")
        if t["status"] == "invited" and new["status"] != "invited":
            raise Refused(403, "account_invited")                  # chủ tài khoản tự kích hoạt
        if (new["grant"] & ~old["grant"]) & ~actor.mask:
            raise Refused(403, "grant_bits_not_held")
        eff = old["eff"]
        if t["org_id"] is not None:
            org = db.organizations.find_one({"_id": t["org_id"]}, {"feature_mask": 1}, session=s)
            eff = effective(new["roles"], new["grant"], new["deny"], int(org["feature_mask"]), role_masks(db, s))
        if new == old and eff == old["eff"]:
            return eff, t["perm_version"]
        db.users.update_one({"_id": uid}, {"$set": {
            "roles": new["roles"], "grant_mask": Int64(new["grant"]), "deny_mask": Int64(new["deny"]), "effective_mask": Int64(eff), "effective_mask_hex": "0x%X" % eff,
            "status": new["status"], "updated_at": now}, "$inc": {"perm_version": 1}}, session=s)
        if any(rights) or eff != old["eff"]:
            def side(x, e):
                return {"roles": x["roles"], **hexes(grant_mask=x["grant"], deny_mask=x["deny"], effective_mask=e)}
            record(db, s, actor, t["org_id"], "user.permission_change", uid, now, side(old, old["eff"]), side(new, eff))
        if new["status"] != old["status"]:
            record(db, s, actor, t["org_id"], "user.status_change", uid, now, {"status": old["status"]}, {"status": new["status"]})
        return eff, t["perm_version"] + 1
    return transact(db, tx)


def users(db, actor, scope):
    orgs = list(db.organizations.find({"_id": scope["org_id"]} if scope else {}).sort("_id", 1))
    fields = ("org_id", "display_name", "roles", "status", "perm_version", "totp_enrolled", "failed_logins", "simulated")
    return {
        "users": [{"id": u["_id"], **{k: u.get(k) for k in fields}, "grant": names_of(int(u["grant_mask"])), "deny": names_of(int(u["deny_mask"])),
                   "effective": names_of(int(u["effective_mask"])), "last_login": ts(u.get("last_login_at"))}
                  for u in db.users.find(scope).sort([("org_id", 1), ("_id", 1)])],
        "orgs": [{"id": o["_id"], "name": o["name"], "status": o["status"], "features": names_of(int(o["feature_mask"]))} for o in orgs],
        "roles": [{"id": r["_id"], "permissions": names_of(int(r["mask"])), "assignable": r["_id"] in ROLE_NAMES} for r in db.roles.find()],
        "permissions": [{k: p[k] for k in ("name", "group", "description")} for p in REG["permissions"]],
        "grantable": names_of(ORG_GRANTABLE & actor.mask),          # người gọi chỉ cấp thêm được quyền chính họ đang có
        "removable": names_of(ORG_GRANTABLE),
    }


# ---------- đơn vị

def orgs(db):
    count = {(r["_id"]["org"], r["_id"]["status"]): r["n"]
             for r in db.users.aggregate([{"$group": {"_id": {"org": "$org_id", "status": "$status"}, "n": {"$sum": 1}}}])}
    return {
        "orgs": [{"id": o["_id"], "name": o["name"], "status": o["status"], "features": names_of(int(o["feature_mask"])), "version": ts(o["updated_at"]),
                  "share_aggregate": o["share_aggregate"], "retention_days": o.get("data_retention_days"), "simulated": o.get("simulated", False),
                  "users": sum(n for (org, _), n in count.items() if org == o["_id"]), "active_users": count.get((o["_id"], "active"), 0)}
                 for o in db.organizations.find().sort("_id", 1)],
        "permissions": [{k: p[k] for k in ("name", "group", "description")} for p in REG["permissions"] if not BIT[p["name"]] & SYSTEM_ONLY],
    }


def change_org(db, actor, org, now, version, features=None, status=None):
    """Bật tắt tính năng hoặc khóa đơn vị, rồi tính lại quyền của mọi tài khoản trong đó. → các tài khoản phải xóa cache."""
    def tx(s):
        acting(db, s, actor)
        o = db.organizations.find_one({"_id": org}, session=s)
        if not o:
            raise Refused(404, "not_found")
        if ts(o["updated_at"]) != version:
            raise Refused(409, "concurrent_change")
        old, new = int(o["feature_mask"]), int(o["feature_mask"]) if features is None else features
        if (new ^ old) & SYSTEM_ONLY:
            raise Refused(403, "feature_not_allowed")
        state = status or o["status"]
        if new == old and state == o["status"]:
            return db.users.distinct("_id", {"org_id": org}, session=s)
        db.organizations.update_one({"_id": org}, {"$set": {"feature_mask": Int64(new), "feature_mask_hex": "0x%X" % new, "status": state, "updated_at": now}}, session=s)
        masks, ids = role_masks(db, s), []
        for u in list(db.users.find({"org_id": org}, session=s)):
            eff = effective(u["roles"], int(u["grant_mask"]), int(u["deny_mask"]), new, masks)
            moved = eff != int(u["effective_mask"]) or state != o["status"]
            # luôn ghi, kể cả khi quyền không đổi: người khác đang sửa tài khoản này theo tính năng cũ thì hai transaction phải va nhau
            db.users.update_one({"_id": u["_id"]}, {"$set": {"effective_mask": Int64(eff), "effective_mask_hex": "0x%X" % eff, "updated_at": now},
                                                    "$inc": {"perm_version": int(moved)}}, session=s)
            ids.append(u["_id"])
        if new != old:
            record(db, s, actor, org, "org.feature_mask", org, now, hexes(feature_mask=old), hexes(feature_mask=new))
        if state != o["status"]:
            record(db, s, actor, org, "org.status_change", org, now, {"status": o["status"]}, {"status": state})
        return ids
    return transact(db, tx)


# ---------- bảo mật

def security(db, redis_ok, dev_login, now):
    """Các điều kiểm được ngay trên dữ liệu. `who` là những tài khoản, đơn vị hay mô hình cần xem."""
    people, masks = list(db.users.find()), role_masks(db)
    places = {o["_id"]: o for o in db.organizations.find()}
    active = [u for u in people if u["status"] == "active"]

    def off(u):
        place = places.get(u["org_id"])
        if u["org_id"] and place is None:
            return True
        return effective(u["roles"], int(u["grant_mask"]), int(u["deny_mask"]), int(place["feature_mask"]) if place else None, masks) != int(u["effective_mask"])

    approved = {(a["target"], a["org_id"]) for a in db.audit_logs.find({"action": "user.grant_system", "approved_by": {"$type": "string"}})
                if a["approved_by"] != a["actor_id"]}
    managers = {u["org_id"] for u in active if int(u["effective_mask"]) & BIT["ORG_USER_MANAGE"]}
    system = [u["_id"] for u in active if "sys_admin" in u["roles"]]
    model = db.models.find_one({"status": "active"}, {"uploaded_by": 1, "activated_by": 1})
    checks = [
        ("mask_mismatch", "bad", [u["_id"] for u in people if off(u)]),
        ("system_bits_outside_role", "bad", [u["_id"] for u in people if "sys_admin" not in u["roles"] and int(u["effective_mask"]) & SYSTEM_ONLY]),
        ("unapproved_system_grant", "bad", [u["_id"] for u in people if int(u["grant_mask"]) & APPROVED_ONLY and (u["_id"], u["org_id"]) not in approved]),
        ("model_same_person", "bad", [model["_id"]] if model and model.get("uploaded_by") == model.get("activated_by") else []),
        ("few_system_admins", "warn", system if len(system) < 2 else []),
        ("org_without_admin", "warn", [o for o, d in places.items() if d["status"] == "active" and o not in managers]),
        ("no_totp", "warn", [u["_id"] for u in active if {"doctor", "org_admin", "sys_admin"} & set(u["roles"]) and not u.get("totp_enrolled")]),
        ("failed_logins", "warn", [u["_id"] for u in people if (u.get("failed_logins") or 0) >= 5]),
        ("dev_login", "warn", ["DEV_LOGIN=1"] if dev_login else []),
        ("no_rate_limit", "warn", [] if redis_ok else ["Redis"]),
    ]
    support = list(db.support_grants.find({"expires_at": {"$gt": now}}).sort("expires_at", 1))
    return {
        "names": names_in(db, [*(w for _, _, who in checks for w in who), *(g[k] for g in support for k in ("user_id", "granted_by"))]),
        "checks": [{"id": i, "state": level if who or i == "few_system_admins" and not system else "ok", "who": who} for i, level, who in checks],
        "accounts": {"total": len(people), "active": len(active), "system": len(system), "simulated": sum(bool(u.get("simulated")) for u in active)},
        "support": [{"org": g["org_id"], "user": g["user_id"], "permissions": names_of(int(g["mask"])), "reason": g["reason"], "by": g["granted_by"], "until": ts(g["expires_at"])}
                    for g in support],
    }


# ---------- nhật ký

def changes(before, after):
    """Từng trường đổi gì. Mask viết dạng hex thì đổi thành tên quyền được thêm và bị bỏ."""
    out, before, after = [], before or {}, after or {}
    for k in dict.fromkeys([*before, *after]):
        a, b = before.get(k), after.get(k)
        if a == b:
            continue
        if k == "mask" or k.endswith("_mask"):
            x, y = (v if isinstance(v, int) else int(v or "0x0", 16) for v in (a, b))
            out.append({"field": k, "added": names_of(y & ~x), "removed": names_of(x & ~y)})
        else:
            out.append({"field": k, "from": a, "to": b})
    return out


def plain(text):
    """Chữ thường không dấu, để gõ "minh chau" vẫn tìm ra "Lê Minh Châu"."""
    return "".join(c for c in unicodedata.normalize("NFD", text or "") if not unicodedata.combining(c)).lower().replace("đ", "d")


def names_in(db, ids):
    """Tên người của các mã tài khoản; mã không phải tài khoản, hoặc hồ sơ không ghi tên, thì không có trong kết quả."""
    return {u["_id"]: u["display_name"] for u in db.users.find({"_id": {"$in": [i for i in set(ids) if i]}}, {"display_name": 1}) if u.get("display_name")}


def audit(db, scope, page, action=None, org=None, who=None):
    named = [u["_id"] for u in db.users.find({}, {"display_name": 1}) if plain(who) in plain(u.get("display_name"))] if who else []
    q = {"$and": [scope, *([{"action": action}] if action else []), *([{"org_id": org}] if org else []),
                  *([{"$or": [{k: {"$regex": re.escape(who), "$options": "i"}} for k in ("actor_id", "target")]
                            + [{k: {"$in": named}} for k in ("actor_id", "target")]}] if who else [])]}
    rows = list(db.audit_logs.find(q).sort([("at", -1), ("_id", -1)]).skip(page * AUDIT_PAGE).limit(AUDIT_PAGE))
    return {
        "rows": [{"id": str(a["_id"]), "at": ts(a["at"]), "org": a.get("org_id"), "actor": a["actor_id"], "action": a["action"], "target": a["target"],
                  "approved_by": a.get("approved_by"), "reason": a.get("reason"), "simulated": a.get("simulated", False),
                  "changes": changes(a.get("before"), a.get("after"))} for a in rows],
        "names": names_in(db, [a.get(k) for a in rows for k in ("actor_id", "target", "approved_by")] + [(a.get("after") or {}).get("uploaded_by") for a in rows]),
        "total": db.audit_logs.count_documents(q), "simulated": db.audit_logs.count_documents({"$and": [q, {"simulated": True}]}),
        "filtered": bool(action or org or who), "page": page, "page_size": AUDIT_PAGE,
        "actions": sorted(db.audit_logs.distinct("action", scope)), "orgs": sorted(o for o in db.audit_logs.distinct("org_id", scope) if o),
    }
