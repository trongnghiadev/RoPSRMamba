"""Check seed/rop_ops/*.ndjson without a MongoDB server: Extended JSON parse, $jsonSchema validators,
unique keys, references between collections, size budget for Atlas M0.  Usage: python -I tools/check_seed.py <project_root>"""
import sys, os, json, collections, copy, base64
import jsonschema

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = os.path.abspath(ARGS[0] if ARGS else ".")
SEED = os.path.join(ROOT, "seed"); DIR = os.path.join(SEED, "rop_ops")
V = json.load(open(os.path.join(SEED, "validators.json"), encoding="utf-8"))

def to_json_schema(s):
    """Translate MongoDB $jsonSchema (bsonType) into draft-7 JSON Schema operating on Extended JSON v2."""
    if not isinstance(s, dict): return s
    o = {}
    for k, v in s.items():
        if k == "bsonType":
            alts = []
            for t in (v if isinstance(v, list) else [v]):
                alts.append({"string": {"type": "string"}, "object": {"type": "object"}, "array": {"type": "array"},
                             "bool": {"type": "boolean"}, "null": {"type": "null"}, "int": {"type": "integer"},
                             "long": {"type": "object", "required": ["$numberLong"], "additionalProperties": False,
                                      "properties": {"$numberLong": {"type": "string", "pattern": "^[0-9]+$"}}},
                             "double": {"type": "number"}, "number": {"type": "number"},
                             "binData": {"type": "object", "required": ["$binary"]},
                             "date": {"type": "object", "required": ["$date"], "properties": {"$date": {"type": "string", "format": "date-time"}}}}[t])
            o.setdefault("anyOf", []).append({"anyOf": alts}) if len(alts) > 1 else o.update(alts[0])
        elif k == "properties": o[k] = {pk: to_json_schema(pv) for pk, pv in v.items()}
        elif k == "items": o[k] = to_json_schema(v)
        else: o[k] = v
    # numeric bounds must not reject null / non-number alternatives
    for b in ("minimum", "maximum"):
        if b in o and "anyOf" in o:
            bound = o.pop(b); o["anyOf"] = [{"anyOf": [dict(a, **{b: bound}) if a.get("type") in ("number", "integer") else a for a in o["anyOf"][0]["anyOf"]]}]
    return o

data, errors = {}, collections.Counter()
for f in sorted(os.listdir(DIR)):
    name = f[:-7]; docs = []
    for i, line in enumerate(open(os.path.join(DIR, f), encoding="utf-8"), 1):
        try: docs.append(json.loads(line))
        except Exception as e: errors[f"{name}: bad json line {i}"] += 1
    data[name] = docs
    ids = collections.Counter(d.get("_id") for d in docs)
    dup = [k for k, n in ids.items() if n > 1]
    if dup: errors[f"{name}: duplicate _id x{len(dup)}"] += 1
    if name in V:
        val = jsonschema.Draft7Validator(to_json_schema(V[name]))
        for d in docs:
            for e in val.iter_errors(d):
                errors[f"{name}: {'/'.join(map(str, e.absolute_path))}: {e.message[:80]}"] += 1
    print(f"{name:14s} {len(docs):6d} docs {os.path.getsize(os.path.join(DIR, f))/1e6:7.2f} MB")

ix = {k: {d["_id"] for d in v} for k, v in data.items()}
def ref(coll, field, target, many=False, allow_null=False):
    n = 0
    for d in data[coll]:
        vals = d.get(field) if many else [d.get(field)]
        for v in vals or []:
            if v is None and allow_null: continue
            if v not in ix[target]: n += 1
    if n: errors[f"ref {coll}.{field} -> {target}: {n} missing"] += 1
ref("users", "org_id", "organizations", allow_null=True); ref("support_grants", "user_id", "users"); ref("support_grants", "org_id", "organizations")
ref("cases", "org_id", "organizations"); ref("cases", "created_by", "users")
ref("images", "case_id", "cases"); ref("images", "org_id", "organizations")
ref("jobs", "image_ids", "images", many=True); ref("jobs", "user_id", "users"); ref("jobs", "case_id", "cases"); ref("jobs", "model_version", "models")
ref("predictions", "image_id", "images"); ref("predictions", "job_id", "jobs"); ref("predictions", "model_version", "models")
for s in data["images"]:
    for a in s["also_seen_at"]:
        if a["case_id"] not in ix["cases"]: errors["ref images.also_seen_at.case_id missing"] += 1
uniq = collections.Counter((p["image_id"], p["model_version"]) for p in data["predictions"])
if any(n > 1 for n in uniq.values()): errors["predictions image_id+model_version not unique"] += 1
uc = collections.Counter((c["org_id"], c["case_code"]) for c in data["cases"])
if any(n > 1 for n in uc.values()): errors["cases org_id+case_code not unique"] += 1
cnt = collections.Counter(i["case_id"] for i in data["images"])
for a in (x for i in data["images"] for x in i["also_seen_at"]): cnt[a["case_id"]] += 1
bad = sum(1 for c in data["cases"] if cnt[c["_id"]] != c["n_images"])
if bad: errors[f"cases.n_images mismatch: {bad}"] += 1
if sum(1 for m in data["models"] if m["status"] == "active") != 1: errors["models: need exactly one active"] += 1
img_ok = {i["_id"] for i in data["images"] if i["status"] == "ingested"}
if any(p["image_id"] not in img_ok for p in data["predictions"]): errors["prediction on excluded image"] += 1

# ---------------------------------------------------------------- binary permissions (website proposal §9)
PERM = json.load(open(os.path.join(SEED, "permissions.json"), encoding="utf-8"))
BIT = {p["name"]: p["bit"] for p in PERM["permissions"]}
def mk(names): return sum(1 << BIT[n] for n in names)
def L(v): return int(v["$numberLong"])
if sorted(BIT.values()) != list(range(len(BIT))) or max(BIT.values()) >= 63: errors["permissions: bits not contiguous or uses bit 63"] += 1
RM = {r: mk(n) for r, n in PERM["roles"].items()}
for r, h in PERM["expected_role_masks"].items():
    if RM[r] != int(h, 16): errors[f"role mask {r} = {hex(RM[r])} != documented {h}"] += 1
for r in data["roles"]:
    if L(r["mask"]) != RM[r["_id"]]: errors[f"roles.{r['_id']} mask differs from registry"] += 1
for pd_ in data["permissions"]:
    if BIT.get(pd_["_id"]) != pd_["bit"] or L(pd_["value"]) != 1 << pd_["bit"]: errors[f"permissions.{pd_['_id']} differs from registry"] += 1
GRANTABLE, FORBID = int(PERM["org_grantable"], 16), sum(1 << b for b in PERM["grant_forbidden_bits"])
SYS_ONLY = sum(1 << b for b in PERM.get("system_grant_only_bits", []))
org = {o["_id"]: o for o in data["organizations"]}; usr = {u["_id"]: u for u in data["users"]}
def eff(u):
    rm = 0
    for r in u["roles"]: rm |= RM[r]
    m = (rm | L(u["grant_mask"])) & ~L(u["deny_mask"])
    return m & L(org[u["org_id"]]["feature_mask"]) if u["org_id"] else m
def has(uid, names, org_id=None):
    u = usr.get(uid); return bool(u) and u["status"] == "active" and (org_id is None or u["org_id"] == org_id) and (L(u["effective_mask"]) & mk(names)) == mk(names)
for u in data["users"]:
    e = eff(u)
    if L(u["effective_mask"]) != e: errors[f"users.{u['_id']}: effective_mask {hex(L(u['effective_mask']))} != formula {hex(e)}"] += 1
    if u.get("effective_mask_hex") != "0x%X" % L(u["effective_mask"]): errors[f"users.{u['_id']}: effective_mask_hex mismatch"] += 1
    if L(u["grant_mask"]) & FORBID: errors[f"users.{u['_id']}: system bits 16-22 granted via grant_mask"] += 1
    if u["org_id"] and L(u["grant_mask"]) & ~(GRANTABLE | SYS_ONLY): errors[f"users.{u['_id']}: grant outside ORG_GRANTABLE"] += 1
    if u["org_id"] and set(u["roles"]) - set(PERM["org_assignable_roles"]): errors[f"users.{u['_id']}: non-assignable role in an org"] += 1
    if not u["org_id"] and set(u["roles"]) != {"sys_admin"}: errors[f"users.{u['_id']}: user without org must be sys_admin"] += 1
    if u["org_id"] and u["org_id"] not in org: errors[f"users.{u['_id']}: unknown org"] += 1
    if any(L(x) >> 63 for x in (u["grant_mask"], u["deny_mask"], u["effective_mask"])): errors["bit 63 used"] += 1
changes = collections.Counter()
for a_ in data["audit_logs"]:
    if a_["action"] in ("user.grant", "user.deny", "user.role_change"):
        tgt = usr.get(a_["target"]); act = usr.get(a_["actor_id"])
        if not tgt or not act: errors[f"audit {a_['_id']}: unknown actor/target"] += 1; continue
        if a_["actor_id"] == a_["target"]: errors[f"audit {a_['_id']}: self permission change"] += 1
        if not has(a_["actor_id"], ["ORG_USER_MANAGE"], tgt["org_id"]): errors[f"audit {a_['_id']}: actor lacks ORG_USER_MANAGE in target org"] += 1
        new = int(a_["after"]["grant_mask"], 16) & ~int(a_["before"]["grant_mask"], 16)
        if new & ~L(act["effective_mask"]): errors[f"audit {a_['_id']}: actor granted bits it does not hold"] += 1
    if a_["action"].startswith("user.") and a_["action"] != "user.create": changes[a_["target"]] += 1
    if a_["action"] == "org.feature_mask" and not has(a_["actor_id"], ["ORG_MANAGE"]): errors[f"audit {a_['_id']}: feature change without ORG_MANAGE"] += 1
for u in data["users"]:
    if u["perm_version"] != 1 + changes[u["_id"]]: errors[f"users.{u['_id']}: perm_version {u['perm_version']} != 1 + {changes[u['_id']]} audited changes"] += 1
SUP = mk(PERM["support_access_mask"])
for g in data["support_grants"]:
    if L(g["mask"]) != SUP: errors[f"support_grants {g['_id']}: mask is not the read-only support mask"] += 1
    if not has(g["granted_by"], ["ORG_USER_MANAGE"], g["org_id"]): errors[f"support_grants {g['_id']}: grantor not admin of org"] += 1
    if "sys_admin" not in usr.get(g["user_id"], {}).get("roles", []): errors[f"support_grants {g['_id']}: grantee not sys_admin"] += 1
for m in data["models"]:
    if m["uploaded_by"] == m["activated_by"]: errors[f"models {m['_id']}: two-person rule violated"] += 1
    if not has(m["uploaded_by"], ["MODEL_MANAGE"]) or not has(m["activated_by"], ["MODEL_ACTIVATE"]): errors[f"models {m['_id']}: uploader/activator lacks bit"] += 1
bad_c = sum(1 for c in data["cases"] if not has(c["created_by"], ["CASE_CREATE"], c["org_id"]))
if bad_c: errors[f"cases created by users without CASE_CREATE in that org: {bad_c}"] += 1
bad_j = sum(1 for j in data["jobs"] if not has(j["user_id"], ["RESULT_VIEW"], j["org_id"]))
if bad_j: errors[f"jobs run by users without RESULT_VIEW in that org: {bad_j}"] += 1
print("permissions: role masks", {r: hex(m) for r, m in RM.items()}, "| users", len(usr), "| audit", len(data["audit_logs"]))

# ---------------------------------------------------------------- extended features (§6.15.3 aggregate stats, §6.15.4 similar cases)
AGG = 1 << BIT["CROSS_ORG_AGGREGATE"]
def extended(data):
    e = collections.Counter()
    org = {o["_id"]: o for o in data["organizations"]}; usr = {u["_id"]: u for u in data["users"]}
    sysadm = {u["_id"] for u in data["users"] if "sys_admin" in u["roles"] and u["status"] == "active"}
    approved = collections.defaultdict(int)
    for a in data["audit_logs"]:
        if a["action"] not in ("user.grant", "user.deny", "user.role_change", "user.grant_system"): continue
        new = int(a["after"]["grant_mask"], 16) & ~int(a["before"]["grant_mask"], 16)
        if a["action"] != "user.grant_system":
            if new & SYS_ONLY: e[f"audit {a['_id']}: system-only bit granted by {a['actor_id']} (not a system grant)"] += 1
            continue
        if a["actor_id"] not in sysadm: e[f"audit {a['_id']}: system grant by non sys_admin"] += 1
        elif a.get("approved_by") not in sysadm or a["approved_by"] == a["actor_id"]: e[f"audit {a['_id']}: system grant without a second sys_admin"] += 1
        elif new & ~SYS_ONLY: e[f"audit {a['_id']}: system grant carries ordinary bits"] += 1
        else: approved[a["target"]] |= new
    for u in data["users"]:
        if L(u["grant_mask"]) & SYS_ONLY & ~approved[u["_id"]]: e[f"users.{u['_id']}: system-only bit without an approved system grant"] += 1
    for p in data.get("privacy_ledger", []):
        u = usr.get(p["user_id"])
        if not u or not L(u["effective_mask"]) & AGG: e[f"privacy_ledger {p['_id']}: user lacks CROSS_ORG_AGGREGATE"] += 1
        if abs(round(sum(q["epsilon"] for q in p["queries"]), 4) - p["epsilon_used"]) > 1e-9: e[f"privacy_ledger {p['_id']}: epsilon_used != sum of queries"] += 1
        if p["epsilon_used"] > p["epsilon_budget"] + 1e-9: e[f"privacy_ledger {p['_id']}: epsilon budget exceeded"] += 1
        for q in p["queries"]:
            no = [o for o in q["orgs_included"] if not org.get(o, {}).get("share_aggregate")]
            if no: e[f"privacy_ledger {p['_id']}: org without consent included ({','.join(no)})"] += 1
    if "image_vectors" in data:
        img = {i["_id"]: i for i in data["images"]}
        if {v["_id"] for v in data["image_vectors"]} != set(img): e["image_vectors: not exactly one vector per image"] += 1
        for v in data["image_vectors"]:
            b = base64.b64decode(v["vec"]["$binary"]["base64"])
            if v["vec"]["$binary"]["subType"] != "09" or b[:2] != b"\x27\x00" or len(b) != 2 + 4 * v["dim"]: e["image_vectors: not a float32 BSON vector of dim"] += 1
            i = img.get(v["_id"])
            if i and (i["org_id"], i["status"]) != (v["org_id"], v["status"]): e["image_vectors: org_id/status differs from images"] += 1
    return e
errors.update(extended(data))
print("extended: privacy_ledger", len(data.get("privacy_ledger", [])), "| image_vectors", len(data.get("image_vectors", [])),
      "| share_aggregate", sorted(o["_id"] for o in data["organizations"] if o.get("share_aggregate")))

if "--self-test" in sys.argv:   # three violations the checks above must catch (week 3 contract)
    def inject(name, mutate, expect):
        d = copy.deepcopy({k: data[k] for k in ("organizations", "users", "audit_logs", "privacy_ledger", "images")})
        mutate(d); got = [k for k in extended(d) if expect in k]
        print(("PASS" if got else "FAIL"), "bắt vi phạm:", name, "->", got[:2])
        if not got: errors[f"self-test: {name} not caught"] += 1
    def org_admin_grants(d):
        u = next(u for u in d["users"] if u["_id"] == "usr_ktv_shenzhen"); before = L(u["grant_mask"])
        u["grant_mask"] = {"$numberLong": str(before | AGG)}
        d["audit_logs"].append({"_id": "aud_selftest", "action": "user.grant", "actor_id": "usr_qt_shenzhen", "target": u["_id"],
                                "before": {"grant_mask": hex(before)}, "after": {"grant_mask": hex(before | AGG)}})
    def no_consent(d): d["privacy_ledger"][-1]["queries"][0]["orgs_included"].append("org_hvdropdb")
    def over_budget(d):
        p = d["privacy_ledger"][-1]
        p["queries"] += [dict(p["queries"][0], epsilon=1.0), dict(p["queries"][0], epsilon=1.0)]
        p["epsilon_used"] = round(sum(q["epsilon"] for q in p["queries"]), 4)
    inject("org_admin cấp bit 23", org_admin_grants, "system-only bit")
    inject("đơn vị không đồng ý bị tính vào", no_consent, "without consent")
    inject("vượt ngân sách epsilon", over_budget, "budget exceeded")

total = sum(os.path.getsize(os.path.join(DIR, f)) for f in os.listdir(DIR))
print(f"total {total/1e6:.1f} MB of JSON (M0 limit 512 MB; BSON + indexes typically 1.5-2x)")
if errors:
    print("ERRORS:"); [print(f"  {n:5d}  {k}") for k, n in errors.most_common(40)]; sys.exit(1)
print("OK: all checks passed")
