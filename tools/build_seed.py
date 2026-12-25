"""Build a sample MongoDB dump (database `rop_ops`) from the 5 public ROP datasets in data/raw/.

Real data:   image hashes, sizes, source paths, labels, patient keys, eye, device, GA/BW/PMA, exam dates where the
             source has them, QC measures, duplicate groups (from data/raw/*/_inspect/).
Simulated:   organizations, users, exam dates that the source lacks, jobs, predictions, models, sync_state.
             Every simulated document or field is marked (`simulated: true` or listed in `simulated_fields`).

Usage:  python -I tools/build_seed.py <project_root>
Output: <project_root>/seed/rop_ops/<collection>.ndjson  (MongoDB Extended JSON v2, one document per line)
"""
import sys, os, json, hashlib, math, collections, base64
from datetime import datetime, timedelta, timezone
import numpy as np, pandas as pd

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(ROOT, "seed", "rop_ops"); os.makedirs(OUT, exist_ok=True)
NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
RNG = np.random.default_rng(20261221)
BUCKET = "s3://rop-lake-demo"
MAPPING_VERSION = "lm-0.2"   # same mapping as spark/labels/label_map.yaml
MODEL_ACTIVE, MODEL_OLD = "rop-ensemble:0.1.0-sim", "rop-ensemble:0.0.9-sim"
DATA_VERSION = "dv-2026.12.21-sim"

class Long(int):
    """Int64 in MongoDB (masks); serialised as {"$numberLong": "..."}."""
def iso(d): return {"$date": d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"}
def clean(o):
    if isinstance(o, Long): return {"$numberLong": str(int(o))}
    if isinstance(o, datetime): return iso(o)
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating, float)): return None if (o != o) else round(float(o), 4)
    if isinstance(o, np.bool_): return bool(o)
    return o
def nn(v):
    if v is None: return None
    try:
        if pd.isna(v): return None
    except (TypeError, ValueError): pass
    return v

# ------------------------------------------------------------------ datasets
DATASETS = {
 "ostrava": dict(title="Retinal Image Dataset of Infants and ROP (RIDIRP)", version="kaggle-v4", license="CC0-1.0 (mô tả ghi: chỉ dùng phi thương mại)",
                 license_short="CC0/NC", url="https://www.kaggle.com/datasets/jananowakova/retinal-image-dataset-of-infants-and-rop",
                 label_scheme="DG 0–12 (+13 Toxoplasma, chỉ ghi trong bài gốc), plus form 0/2", ingest_folder="images_stack_without_captions"),
 "shenzhen": dict(title="Shenzhen ROP fundus dataset", version="figshare-25514449-v2", license="CC-BY-4.0", license_short="CC-BY-4.0",
                  url="https://doi.org/10.6084/m9.figshare.25514449", label_scheme="Normal, Stage1–3, laser scars"),
 "farfum": dict(title="FARFUM-RoP", version="figshare-c6721269-v2", license="CC-BY-4.0", license_short="CC-BY-4.0",
                url="https://doi.org/10.6084/m9.figshare.c.6721269.v2",
                label_scheme="label 1/2/3 (giả định normal/pre-plus/plus, chưa xác nhận)"),
 "hvdropdb": dict(title="HVDROPDB (classification + segmentation)", version="mendeley-xw5xc7xrmp-v3", license="CC-BY-4.0", license_short="CC-BY-4.0",
                  url="https://data.mendeley.com/datasets/xw5xc7xrmp/3",
                  label_scheme="ROP/Normal; mask BV/OD/RIDGE"),
 "rop_vl": dict(title="ROP-VL", version="figshare-30143461", license="CC-BY-4.0", license_short="CC-BY-4.0",
                url="https://doi.org/10.6084/m9.figshare.30143461",
                label_scheme="Normal, Stage 1–5, A-ROP, Laser-treated + text descriptions"),
}
# Trích dẫn đầy đủ lấy từ ref/datasets.json (cùng nguồn với LICENSE_AND_CITATION.md); giấy phép và phiên bản phải khớp
with open(os.path.join(ROOT, "ref", "datasets.json"), encoding="utf-8") as _f:
    for _k, _r in json.load(_f).items():
        assert DATASETS[_k]["license"] == _r["license"] and DATASETS[_k]["version"] == _r["version"], _k
        DATASETS[_k]["citation"] = (_r["paper"] or _r["title"]) + f" doi:{_r['doi']}"

def unified(rop_binary=None, rop_stage=None, aggressive=None, plus=None, treated=None, other=None):
    return {"rop_binary": rop_binary, "rop_stage": rop_stage, "aggressive_rop": aggressive, "plus_status": plus,
            "treated": treated, "other_pathology": other, "mapping_version": MAPPING_VERSION}

recs = []   # one per file (before sha256 collapse)

# ------------------------------------------------------------------ Ostrava
DG = {0: "physio", 1: "ROP0", 2: "ROP1", 3: "ROP2", 4: "ROP3", 5: "ROP4A", 6: "ROP4B", 7: "ROP5", 8: "AP-ROP",
      9: "st.p.ROP", 10: "hamartoma", 11: "hemorrhage", 12: "hypoplasia n.II", 13: "toxoplasma"}
DEV = {1: "Clarity RetCam 3", 2: "Phoenix ICON", 3: "Natus RetCam Envision"}
om = pd.read_csv(os.path.join(RAW, "ostrava", "_inspect", "manifest.csv"), dtype={"patient": str, "series": str})
ox = pd.read_excel(os.path.join(RAW, "ostrava", "extracted", "infant_retinal_database_info.xlsx"))
ox.columns = ["id", "sex", "ga", "bw", "pa", "dg", "pf", "dev", "ser"]; oxk = ox.set_index(["id", "ser"])
nc_dir = os.path.join(RAW, "ostrava", "extracted", "images_stack_without_captions", "images_stack_without_captions")
for r in om.itertuples():
    pid, ser = int(r.patient), int(r.series)
    x = oxk.loc[(pid, ser)]
    p = os.path.join(nc_dir, r.file); b = open(p, "rb").read()
    dg, pf = int(x.dg), int(x.pf)
    if dg in (0, 1): u = unified(0, 0 if dg == 1 else None, False, "plus" if pf == 2 else "normal", False, "none")
    elif dg in (2, 3, 4, 5, 6, 7): u = unified(1, {2: 1, 3: 2, 4: 3, 5: 4, 6: 4, 7: 5}[dg], False, "plus" if pf == 2 else "normal", False, None)
    elif dg == 8: u = unified(1, None, True, "plus" if pf == 2 else "normal", False, None)
    # "Status post ROP": the source does not say whether the eye was treated or ROP regressed on its own
    elif dg == 9: u = unified(None, None, None, "plus" if pf == 2 else "normal", None, None)
    elif dg in (10, 11, 12): u = unified(0, None, False, "plus" if pf == 2 else "normal", False, DG[dg])
    else: u = unified()          # DG13, toxoplasmosis chorioretinitis: held out, the split was fixed before its meaning was known
    recs.append(dict(source="ostrava", source_path=f"images_stack_without_captions/{r.file}", sha256=hashlib.sha256(b).hexdigest(),
                     bytes=len(b), fmt="jpeg", width=r.width, height=r.height, device=DEV[int(x.dev)], eye=None,
                     patient_key=f"ostrava:{pid:03d}", exam_key=f"ostrava:{pid:03d}:S{ser:02d}",
                     patient=dict(sex=x.sex, ga_weeks=float(x.ga), birth_weight_g=int(x.bw)), pma_weeks=float(x.pa), exam_date=None,
                     raw={"DG": dg, "DG_name": DG.get(dg, "undefined"), "PF": pf, "D": int(x.dev), "S": ser},
                     unified=u, brightness=r.brightness, blur=r.blur_lapvar,
                     flags=(["held_out_label_code"] if dg == 13 else []) + (["has_exif_device_xml"] if r.exif_n else []),
                     exclude=("held_out_toxoplasma_DG13" if dg == 13 else None)))

# ------------------------------------------------------------------ Shenzhen
sm = pd.read_csv(os.path.join(RAW, "shenzhen", "_inspect", "manifest.csv"))
sx = pd.read_excel(os.path.join(RAW, "shenzhen", "zip information.xlsx"), sheet_name=None)
s1 = sx["Sheet1"].set_index("img_name"); s2 = sx["Sheet2"].set_index("ID")
SZ = {"Normal": unified(0, None, False, None, False), "Stage1": unified(1, 1, False, None, False), "Stage2": unified(1, 2, False, None, False),
      "Stage3": unified(1, 3, False, None, False), "laser scars": unified(None, None, None, None, True)}
for r in sm.itertuples():
    a = s1.loc[r.file]; pid = int(a.ID); q = s2.loc[pid]
    ga = float(q["Gestational age at birth(week)"]) + float(nn(q["Gestational age at birth(day)"]) or 0) / 7
    bw = nn(q["Birth weight(g)"]); bw = int(bw) if bw and bw > 0 else None
    recs.append(dict(source="shenzhen", source_path=f"ROP dataset/image/{r.cls}/{r.file}", sha256=r.sha256, bytes=r.bytes,
                     fmt=str(r.fmt).lower(), width=r.width, height=r.height, device=None, eye=a.eye,
                     patient_key=f"shenzhen:{pid}", exam_key=f"shenzhen:{pid}",
                     patient=dict(sex={"Female": "F", "Male": "M"}.get(q.Gender), ga_weeks=round(ga, 2), birth_weight_g=bw),
                     pma_weeks=None, exam_date=None, raw={"class": r.cls, "ID": pid, "eye": a.eye}, unified=SZ[r.cls],
                     brightness=r.brightness, blur=r.blur_lapvar,
                     flags=(["extension_mismatch_png_as_jpg"] if str(r.fmt).upper() == "PNG" else []) + ([] if bw else ["birth_weight_invalid"]),
                     exclude=None))

# ------------------------------------------------------------------ FARFUM-RoP
fm = pd.read_csv(os.path.join(RAW, "farfum", "_inspect", "manifest.csv"))
fl = pd.read_csv(os.path.join(RAW, "farfum", "_meta", "dataset_labels.csv")).set_index(["id", "image_name"])
fd = pd.read_csv(os.path.join(RAW, "farfum", "_meta", "dataset_details.csv")).set_index("id")
PLUS = {1: "normal", 2: "pre-plus", 3: "plus"}
for r in fm.itertuples():
    lab = int(fl.loc[(r.pid, r.image_name)].label); d = fd.loc[r.pid]
    bw, ga = int(d["Patient.BirthWeight"]), float(d["Patient.Gestation Age"])
    bad = bw < 300 or ga < 22
    dob = datetime.strptime(d["Patient.DateOfBirth"], "%d-%m-%y").replace(tzinfo=timezone.utc)
    recs.append(dict(source="farfum", source_path=f"{r.pid}/{r.file}", sha256=r.sha256, bytes=r.bytes, fmt="jpeg",
                     width=r.width, height=r.height, device="Clarity RetCam 3", eye=None,
                     patient_key=f"farfum:{r.pid}", exam_key=f"farfum:{r.pid}",
                     patient=dict(sex={"boy": "M", "girl": "F"}.get(d["Patient.Gender"]), ga_weeks=None if bad else ga,
                                  birth_weight_g=None if bad else bw, date_of_birth=dob),
                     pma_weeks=None, exam_date=None, raw={"label": lab}, unified=unified(None, None, None, PLUS[lab], None),
                     brightness=r.brightness, blur=r.blur_lapvar,
                     flags=["has_exif_device_xml", "plus_mapping_unverified"] + (["metadata_out_of_range"] if bad else []), exclude=None))

# ------------------------------------------------------------------ HVDROPDB
hm = pd.read_csv(os.path.join(RAW, "hvdropdb", "_inspect", "manifest.csv"))
masks = hm[hm.is_mask]
mask_of = {}
for r in masks.itertuples():
    img_rel = r.rel.replace("_masks/", "_images/")
    mask_of[img_rel] = r.rel
for r in hm[~hm.is_mask].itertuples():
    if r.subset == "cls":
        u = unified(1 if r.folder.endswith("ROP") else 0, None, None, None, None); raw = {"folder": r.folder}
    else:
        u = unified(); raw = {"segmentation_set": r.subset.split(":")[1], "folder": r.folder}
    ann = [{"type": r.subset.split(":")[1].split("-")[1].lower(), "source_path": mask_of[r.rel],
            "binary": r.camera == "RetCam"}] if r.rel in mask_of else []
    recs.append(dict(source="hvdropdb", source_path=r.rel, sha256=r.sha256, bytes=r.bytes, fmt="png", width=r.width, height=r.height,
                     device={"Neo": "Forus 3nethra Neo", "RetCam": "RetCam"}[r.camera], eye=None, patient_key=None,
                     exam_key=f"hvdropdb:{r.sha256[:12]}", patient=dict(sex=None, ga_weeks=None, birth_weight_g=None),
                     pma_weeks=None, exam_date=None, raw=raw, unified=u, brightness=r.brightness, blur=r.blur_lapvar,
                     flags=["no_patient_id"], exclude=None, annotations=ann))

# ------------------------------------------------------------------ ROP-VL
rm = pd.read_csv(os.path.join(RAW, "rop_vl", "_inspect", "manifest.csv"))
ri = pd.read_excel(os.path.join(RAW, "rop_vl", "extracted", "img_info.xlsx")).set_index("image")
RV = {"Normal": unified(0, None, False, None, False), "Stage 1 ROP": unified(1, 1, False, None, False),
      "Stage 2 ROP": unified(1, 2, False, None, False), "Stage 3 ROP": unified(1, 3, False, None, False),
      "Stage 4 ROP": unified(1, 4, False, None, False), "Stage 5 ROP": unified(1, 5, False, None, False),
      "A-ROP": unified(1, None, True, None, False), "Laser-treated ROP": unified(None, None, None, None, True)}
for r in rm.itertuples():
    q = ri.loc[r.file]
    recs.append(dict(source="rop_vl", source_path=f"Image/{r.cls}/{r.file}", sha256=r.sha256, bytes=r.bytes, fmt="jpeg",
                     width=r.width, height=r.height, device=None, eye={"L": "OS", "R": "OD"}[r.eye],
                     patient_key=f"rop_vl:{r.pid}", exam_key=f"rop_vl:{r.pid}:{r.date}",
                     patient=dict(sex={"male": "M", "female": "F"}.get(q.gender), ga_weeks=float(q.gestational_age),
                                  birth_weight_g=int(q.birth_weight), plurality=int(q.plurality), delivery_mode=q.delivery_mode),
                     pma_weeks=None, exam_date=datetime.strptime(r.date, "%Y-%m-%d").replace(tzinfo=timezone.utc),
                     raw={"category": q.categories}, unified=RV[r.cls], brightness=r.brightness, blur=r.blur_lapvar,
                     flags=[], exclude=None))

R = pd.DataFrame(recs)
print("files:", len(R), R.source.value_counts().to_dict())

# ------------------------------------------------------------------ duplicate groups (union-find over sha256)
parent = {}
def find(a):
    parent.setdefault(a, a)
    while parent[a] != a: parent[a] = parent[parent[a]]; a = parent[a]
    return a
def union(a, b): parent[find(a)] = find(b)
key2sha = {(s, p): h for s, p, h in zip(R.source, R.source_path, R.sha256)}
name2sha = collections.defaultdict(list)
for s, p, h in zip(R.source, R.source_path, R.sha256): name2sha[(s, os.path.basename(p))].append(h)
for h in R.sha256: find(h)
ov = pd.read_csv(os.path.join(RAW, "rop_vl", "_inspect", "overlap_shenzhen.csv"))
for a, b in zip(ov.ropvl, ov.shz):
    union(key2sha[("rop_vl", "Image/" + a)], key2sha[("shenzhen", "ROP dataset/image/" + b)])
sn = pd.read_csv(os.path.join(RAW, "shenzhen", "_inspect", "near_duplicates.csv"))
for a, b in zip(sn.a, sn.b): union(name2sha[("shenzhen", a)][0], name2sha[("shenzhen", b)][0])
hn = pd.read_csv(os.path.join(RAW, "hvdropdb", "_inspect", "near_duplicates.csv"))
hrel = {os.path.relpath(p, "").replace("\\", "/"): h for (s, p), h in key2sha.items() if s == "hvdropdb"}
for a, b, d in zip(hn.a, hn.b, hn.hamming):
    if d <= 4:
        ka = [h for p, h in hrel.items() if p.endswith(a)]; kb = [h for p, h in hrel.items() if p.endswith(b)]
        if ka and kb: union(ka[0], kb[0])
groups = collections.defaultdict(set)
for h in set(R.sha256): groups[find(h)].add(h)
dup_group = {}
for k, members in groups.items():
    if len(members) > 1:
        gid = "dg_" + sorted(members)[0][:12]
        for h in members: dup_group[h] = gid

# ------------------------------------------------------------------ binary permissions (website proposal §9)
PERM = json.load(open(os.path.join(ROOT, "seed", "permissions.json"), encoding="utf-8"))
BIT = {p["name"]: p["bit"] for p in PERM["permissions"]}
def mask(names): return sum(1 << BIT[n] for n in names)
ROLE_MASK = {r: mask(ns) for r, ns in PERM["roles"].items()}
for r, h in PERM["expected_role_masks"].items():
    assert ROLE_MASK[r] == int(h, 16), (r, hex(ROLE_MASK[r]), h)        # registry must reproduce the documented masks
ORG_GRANTABLE = int(PERM["org_grantable"], 16)
FORBIDDEN = sum(1 << b for b in PERM["grant_forbidden_bits"])
SUPPORT_MASK = mask(PERM["support_access_mask"])
ORG_DEFAULT_FEATURES = (1 << 16) - 1                                  # bits 0-15: clinical + org admin
def hx(m): return "0x%X" % m
def effective(roles, grant, deny, feature):
    role_mask = 0
    for r in roles: role_mask |= ROLE_MASK[r]
    m = (role_mask | grant) & ~deny
    return m & feature if feature is not None else m
def names_of(m): return [p["name"] for p in PERM["permissions"] if m >> p["bit"] & 1]

perm_docs = [dict(_id=p["name"], bit=p["bit"], value=Long(1 << p["bit"]), hex=hx(1 << p["bit"]), group=p["group"],
                  description=p["description"], registry_version=PERM["registry_version"]) for p in PERM["permissions"]]
role_docs = [dict(_id=r, mask=Long(m), mask_hex=hx(m), permissions=PERM["roles"][r], org_assignable=r in PERM["org_assignable_roles"])
             for r, m in ROLE_MASK.items()]

# ------------------------------------------------------------------ simulated organizations, users, audit log
ORG_NAME = {"ostrava": "Đơn vị demo A", "shenzhen": "Đơn vị demo B", "farfum": "Đơn vị demo C", "hvdropdb": "Đơn vị demo D", "rop_vl": "Đơn vị demo E"}
PEOPLE = {                                                            # tên bịa, không phải người thật; ai không có ở đây thì build dừng
    "usr_sysadmin": "Nguyễn Văn An", "usr_sysadmin2": "Trần Thị Bình",
    "usr_qt_ostrava": "Lê Minh Châu", "usr_bs_ostrava": "Phạm Quốc Dũng", "usr_ktv_ostrava": "Hoàng Thị Giang",
    "usr_qt_shenzhen": "Vũ Thanh Hà", "usr_bs_shenzhen": "Đặng Văn Hùng", "usr_ktv_shenzhen": "Bùi Thị Lan",
    "usr_qt_farfum": "Đỗ Hoàng Long", "usr_bs_farfum": "Ngô Thị Mai", "usr_bs2_farfum": "Hồ Văn Nam", "usr_ktv_farfum": "Dương Thị Oanh",
    "usr_qt_hvdropdb": "Lý Văn Phúc", "usr_bs_hvdropdb": "Phan Thị Quỳnh", "usr_ktv_hvdropdb": "Võ Minh Sơn",
    "usr_qt_rop_vl": "Đinh Thị Thảo", "usr_bs_rop_vl": "Trịnh Văn Tuấn", "usr_ktv_rop_vl": "Mai Thị Yến",
}
T0 = NOW - timedelta(days=120)
orgs, users, audit = [], {}, []
def ip(): return f"10.0.{int(RNG.integers(0, 255))}.{int(RNG.integers(1, 255))}"
def log(org, actor, action, target, at, **kw):
    audit.append(dict(_id="aud_" + hashlib.sha1(f"{len(audit)}|{action}|{target}".encode()).hexdigest()[:16], org_id=org, actor_id=actor,
                      action=action, target=target, ip=ip(), at=at, simulated=True, **kw))
def add_user(uid, org, email, roles, at, by):
    feature = next(o["feature_mask"] for o in orgs if o["_id"] == org) if org else None
    e = effective(roles, 0, 0, feature)
    users[uid] = dict(_id=uid, org_id=org, email=email, display_name=PEOPLE[uid], roles=roles, grant_mask=Long(0), deny_mask=Long(0),
                      effective_mask=Long(e), effective_mask_hex=hx(e), perm_version=1, password_hash=None, totp_enrolled=False,
                      failed_logins=0, status="active", simulated=True, created_by=by, created_at=at, updated_at=at)
    log(org, by, "user.create", uid, at, after={"roles": roles, "effective_mask": hx(e)})
def recompute(uid, actor, action, at, **change):
    u = users[uid]; before = {k: (hx(u[k]) if k.endswith("mask") else u[k]) for k in ("roles", "grant_mask", "deny_mask", "effective_mask")}
    for k, v in change.items(): u[k] = Long(v) if k.endswith("mask") else v
    feature = next(o["feature_mask"] for o in orgs if o["_id"] == u["org_id"]) if u["org_id"] else None
    e = effective(u["roles"], int(u["grant_mask"]), int(u["deny_mask"]), feature)
    u["effective_mask"], u["effective_mask_hex"] = Long(e), hx(e); u["perm_version"] += 1; u["updated_at"] = at
    after = {k: (hx(u[k]) if k.endswith("mask") else u[k]) for k in ("roles", "grant_mask", "deny_mask", "effective_mask")}
    log(u["org_id"], actor, action, uid, at, before=before, after=after)

add_user("usr_sysadmin", None, "sysadmin@demo.invalid", ["sys_admin"], T0, "bootstrap")
add_user("usr_sysadmin2", None, "mlops@demo.invalid", ["sys_admin"], T0 + timedelta(hours=1), "usr_sysadmin")
for i, (src, nm) in enumerate(ORG_NAME.items()):
    oid = f"org_{src}"; at = T0 + timedelta(days=1 + i)
    orgs.append(dict(_id=oid, name=f"{nm} (dữ liệu từ bộ {src})", status="active", feature_mask=Long(ORG_DEFAULT_FEATURES),
                     feature_mask_hex=hx(ORG_DEFAULT_FEATURES), data_source=src, pilot_agreement_ref=None, ethics_approval_ref=None,
                     data_retention_days=3650, share_aggregate=src != "hvdropdb", simulated=True, created_by="usr_sysadmin", created_at=at, updated_at=at))
    log(oid, "usr_sysadmin", "org.create", oid, at, after={"feature_mask": hx(ORG_DEFAULT_FEATURES)})
    add_user(f"usr_qt_{src}", oid, f"qt.{src}@demo.invalid", ["doctor", "org_admin"], at + timedelta(hours=1), "usr_sysadmin")
    add_user(f"usr_bs_{src}", oid, f"bs.{src}@demo.invalid", ["doctor"], at + timedelta(hours=2), f"usr_qt_{src}")
    add_user(f"usr_ktv_{src}", oid, f"ktv.{src}@demo.invalid", ["technician"], at + timedelta(hours=3), f"usr_qt_{src}")

# Scenarios that exercise every part of the formula effective = ((role | grant) & ~deny) & feature
t = T0 + timedelta(days=10)
recompute("usr_ktv_shenzhen", "usr_qt_shenzhen", "user.grant", t,               # grant inside ORG_GRANTABLE, by someone holding the bits
          grant_mask=mask(["REPORT_DOWNLOAD", "COMPARE_VIEW"]))
recompute("usr_bs_rop_vl", "usr_qt_rop_vl", "user.deny", t + timedelta(days=1),  # deny always wins over role bits
          deny_mask=mask(["IMAGE_DOWNLOAD_ORIGINAL"]))
add_user("usr_bs2_farfum", "org_farfum", "bs2.farfum@demo.invalid", ["doctor"], t, "usr_qt_farfum")
recompute("usr_bs2_farfum", "usr_qt_farfum", "user.deny", t + timedelta(days=30), deny_mask=ORG_GRANTABLE)   # offboarding: all clinical bits denied
users["usr_bs2_farfum"]["status"] = "disabled"
recompute("usr_ktv_ostrava", "usr_qt_ostrava", "user.role_change", t + timedelta(days=3), roles=["technician", "doctor"])  # promotion
# org feature switch: no agreement for downloading originals -> bit 6 off for everybody in the org
o = next(o for o in orgs if o["_id"] == "org_hvdropdb"); before = hx(int(o["feature_mask"]))
o["feature_mask"] = Long(ORG_DEFAULT_FEATURES & ~mask(["IMAGE_DOWNLOAD_ORIGINAL"])); o["feature_mask_hex"] = hx(int(o["feature_mask"]))
o["updated_at"] = t + timedelta(days=2)
log("org_hvdropdb", "usr_sysadmin", "org.feature_mask", "org_hvdropdb", t + timedelta(days=2), before={"feature_mask": before}, after={"feature_mask": o["feature_mask_hex"]})
for uid, u in users.items():
    if u["org_id"] == "org_hvdropdb": recompute(uid, "usr_sysadmin", "user.recompute_feature", t + timedelta(days=2))

# Temporary support access (bit 22 + read-only bits), granted by the organisation; TTL index removes it at expires_at
support = [dict(_id="sup_" + hashlib.sha1(b"shenzhen-support").hexdigest()[:16], org_id="org_shenzhen", user_id="usr_sysadmin",
                mask=Long(SUPPORT_MASK), mask_hex=hx(SUPPORT_MASK), reason="Kiểm tra ca có ảnh trùng mâu thuẫn nhãn (demo)",
                granted_by="usr_qt_shenzhen", created_at=NOW - timedelta(hours=3), expires_at=NOW + timedelta(days=7), simulated=True)]
log("org_shenzhen", "usr_qt_shenzhen", "support.grant", "usr_sysadmin", NOW - timedelta(hours=3),
    after={"mask": hx(SUPPORT_MASK), "expires_at": (NOW + timedelta(days=7)).isoformat()})
users = list(users.values())

# ------------------------------------------------------------------ cases (exams): one per (source, exam_key)
cases, case_of = [], {}
sim_dob = {}
for (src, ek), g in R.groupby(["source", "exam_key"], sort=True):
    f = g.iloc[0]; pk = nn(f.patient_key); simf = []
    pat = dict(f.patient)
    dob = pat.pop("date_of_birth", None)
    if dob is None and pk:
        if pk not in sim_dob: sim_dob[pk] = NOW - timedelta(days=int(RNG.integers(800, 2900)))
        dob = sim_dob[pk]; simf.append("date_of_birth")
    elif dob is None:
        dob = NOW - timedelta(days=int(RNG.integers(800, 2900))); simf.append("date_of_birth")
    ga = pat.get("ga_weeks")
    pma = nn(f.pma_weeks)
    exam = nn(f.exam_date)
    exam = exam.to_pydatetime() if hasattr(exam, "to_pydatetime") else exam
    if exam is None:
        if pma is not None and ga is not None:
            exam = dob + timedelta(days=round((pma - ga) * 7))
        else:
            exam = dob + timedelta(days=int(RNG.integers(21, 70)))
        simf.append("exam_date")
    elif src == "rop_vl":
        dob = exam - timedelta(days=int(RNG.integers(21, 70))); simf = ["date_of_birth"]
    if pma is None and ga is not None:
        pma = round(ga + (exam - dob).days / 7, 1); simf.append("pma_weeks")
    worst = g.unified.apply(lambda u: (u["rop_binary"] == 1, u["rop_stage"] or 0)).max()
    cid = "case_" + hashlib.sha1(f"{src}|{ek}".encode()).hexdigest()[:16]
    code = {"ostrava": "OST", "shenzhen": "SZH", "farfum": "FAR", "hvdropdb": "HVD", "rop_vl": "RVL"}[src] + "-" + ek.split(":", 1)[1].replace(":", "-")
    doc = dict(_id=cid, org_id=f"org_{src}", case_code=code, source=src, patient_key=pk, sex=pat.get("sex"),
               ga_weeks=ga, birth_weight_g=pat.get("birth_weight_g"), pma_weeks=pma, exam_date=exam,
               device=nn(f.device), eyes=sorted({e for e in g.eye if nn(e)}), n_images=len(g),
               has_rop=bool(worst[0]), max_stage=int(worst[1]) if worst[0] else None,
               created_by=f"usr_ktv_{src}", consent_research_use=True,
               simulated_fields=simf, created_at=exam + timedelta(hours=2), updated_at=NOW - timedelta(days=1))
    for k in ("plurality", "delivery_mode"):
        if pat.get(k) is not None: doc[k] = pat[k]
    cases.append(doc)
    for sp in g.source_path: case_of[(src, sp)] = cid
print("cases:", len(cases))

# ------------------------------------------------------------------ images (collapse by sha256 = _id)
images = {}
for r in R.itertuples():
    cid = case_of[(r.source, r.source_path)]
    if r.sha256 in images:
        d = images[r.sha256]
        d["also_seen_at"].append({"source": r.source, "source_path": r.source_path, "case_id": cid, "labels_raw": r.raw})
        cur = d["labels"]["unified"]
        clash = [k for k, v in r.unified.items() if k != "mapping_version" and v is not None and cur.get(k) is not None and cur[k] != v]
        if clash:
            d["qc"]["flags"] = sorted(set(d["qc"]["flags"]) | {"label_conflict_exact_duplicate"}); d["status"] = "excluded"
            d["exclude_reason"] = "label_conflict_exact_duplicate"
        else:
            for k, v in r.unified.items():
                if v is not None and cur.get(k) is None: cur[k] = v
        if nn(r.patient_key) is not None and nn(d["patient_key"]) is not None and r.patient_key != d["patient_key"]:
            d["qc"]["flags"] = sorted(set(d["qc"]["flags"]) | {"cross_patient_duplicate"})
        continue
    ext = os.path.splitext(r.source_path)[1].lower().lstrip(".")
    flags = list(r.flags)
    if r.brightness < 20: flags.append("too_dark")
    ingested = NOW - timedelta(days=int(RNG.integers(20, 90)), minutes=int(RNG.integers(0, 1440)))
    images[r.sha256] = dict(
        _id=r.sha256, source=r.source, source_path=r.source_path, org_id=f"org_{r.source}", case_id=cid,
        patient_key=r.patient_key, eye=r.eye, device=r.device, width=int(r.width), height=int(r.height), bytes=int(r.bytes), format=r.fmt,
        s3={"landing": f"{BUCKET}/landing/source={r.source}/{r.source_path}", "bronze": f"{BUCKET}/objects/bronze/{r.sha256}.{ext}",
            "thumb": f"{BUCKET}/objects/thumbs/{r.sha256}.webp", "silver": None},
        labels={"raw": r.raw, "unified": r.unified},
        qc={"brightness": r.brightness, "blur_lapvar": r.blur, "flags": sorted(set(flags))},
        annotations=getattr(r, "annotations", None) if isinstance(getattr(r, "annotations", None), list) else [],
        dup_group=dup_group.get(r.sha256), also_seen_at=[], license=DATASETS[r.source]["license_short"],
        status="excluded" if nn(r.exclude) else "ingested", exclude_reason=nn(r.exclude),
        ingested_at=ingested, updated_at=ingested + timedelta(minutes=5))
# near-duplicates with conflicting labels across files -> flag
gl = collections.defaultdict(list)
for d in images.values():
    if d["dup_group"]: gl[d["dup_group"]].append(d)
for gid, ds in gl.items():
    vals = collections.defaultdict(set)
    for x in ds:
        for k, v in x["labels"]["unified"].items():
            if k != "mapping_version" and v is not None: vals[k].add(json.dumps(v))
    if any(len(v) > 1 for v in vals.values()):
        for x in ds: x["qc"]["flags"] = sorted(set(x["qc"]["flags"]) | {"label_conflict_near_duplicate"})
images = list(images.values())
print("images (unique sha256):", len(images), collections.Counter(d["status"] for d in images))

# ------------------------------------------------------------------ simulated jobs, predictions, models
img_by_case = collections.defaultdict(list)
for d in images:
    if d["status"] == "ingested": img_by_case[d["case_id"]].append(d)
case_by_id = {c["_id"]: c for c in cases}
jobs, preds = [], []
def sig(x): return 1 / (1 + math.exp(-x))
for cid, ims in sorted(img_by_case.items()):
    c = case_by_id[cid]
    created = NOW - timedelta(days=float(RNG.uniform(0.5, 60)))
    dur = float(2 + 0.8 * len(ims) + RNG.exponential(3))
    failed = RNG.random() < 0.01
    jid = "job_" + hashlib.sha1(cid.encode()).hexdigest()[:16]
    fin = created + timedelta(seconds=dur)
    jobs.append(dict(_id=jid, type="infer", org_id=c["org_id"], user_id=f"usr_bs_{c['source']}", case_id=cid,
                     image_ids=[d["_id"] for d in ims], model_version=MODEL_ACTIVE, status="failed" if failed else "succeeded",
                     progress=round(RNG.uniform(0.1, 0.9), 2) if failed else 1.0, attempts=3 if failed else 1,
                     error="TimeoutError: inference Lambda exceeded 60 s (simulated)" if failed else None,
                     simulated=True, created_at=created, finished_at=fin, updated_at=fin))
    if failed: continue
    for d in ims:
        y = d["labels"]["unified"]["rop_binary"]
        past_rop = d["labels"]["unified"]["treated"] or d["labels"]["raw"].get("DG") == 9
        base = (1.5 if y == 1 else -1.5) if y is not None else (0.8 if past_rop else RNG.normal(0, 1.5))
        shift = 1.0 if d["device"] == "Forus 3nethra Neo" else 0.0
        lg = base + RNG.normal(0, 1.5 + shift)
        probs = {m: round(sig(lg + RNG.normal(0, 0.6)), 4) for m in ("densenet121", "efficientnet_b0", "mobilenetv3", "xception")}
        ens = round(float(np.mean(list(probs.values()))), 4); probs["ensemble"] = ens
        drift = float(np.clip(RNG.beta(2, 18) + (0.45 if shift else 0) + (0.1 if d["width"] < 700 else 0), 0, 1))
        t = fin - timedelta(seconds=float(RNG.uniform(0, 2)))
        preds.append(dict(_id="pred_" + hashlib.sha1(f"{d['_id']}|{MODEL_ACTIVE}".encode()).hexdigest()[:20],
                          image_id=d["_id"], job_id=jid, case_id=cid, org_id=c["org_id"], model_version=MODEL_ACTIVE,
                          data_version=DATA_VERSION, probs=probs, pred="rop" if ens >= 0.5 else "no_rop",
                          confidence=round(max(ens, 1 - ens), 4), drift_score=round(drift, 4), ood_flag=drift > 0.4,
                          gradcam_key=f"outputs/{jid}/{d['_id']}/gradcam.webp", simulated=True, created_at=t, updated_at=t))
print("jobs:", len(jobs), " predictions:", len(preds))

def auc(y, s):
    y = np.asarray(y); s = np.asarray(s); o = np.argsort(s); r = np.empty(len(s)); r[o] = np.arange(1, len(s) + 1)
    n1 = y.sum(); n0 = len(y) - n1; return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))
lab = {d["_id"]: d["labels"]["unified"]["rop_binary"] for d in images}
yy = [(lab[p["image_id"]], p["probs"]["ensemble"]) for p in preds if lab[p["image_id"]] is not None]
Y = np.array([a for a, _ in yy]); S = np.array([b for _, b in yy])
metrics = {"auc_ensemble": round(auc(Y, S), 4), "accuracy": round(float(((S >= 0.5) == Y).mean()), 4),
           "sensitivity": round(float(((S >= 0.5) & (Y == 1)).sum() / (Y == 1).sum()), 4),
           "specificity": round(float(((S < 0.5) & (Y == 0)).sum() / (Y == 0).sum()), 4), "n_eval": int(len(Y)),
           "note": "Tính trên dự đoán giả lập; không phải hiệu năng mô hình thật"}
models = [dict(_id=MODEL_OLD, model_name="rop-ensemble", model_version="0.0.9-sim", onnx_sha256=hashlib.sha256(b"sim-0.0.9").hexdigest(),
               data_version="dv-2026.11.01-sim", metrics={"auc_ensemble": round(metrics["auc_ensemble"] - 0.03, 4)}, status="retired", uploaded_by="usr_sysadmin2", activated_by="usr_sysadmin",
               members=["densenet121", "efficientnet_b0", "mobilenetv3", "xception"], simulated=True,
               created_at=NOW - timedelta(days=75), updated_at=NOW - timedelta(days=60)),
          dict(_id=MODEL_ACTIVE, model_name="rop-ensemble", model_version="0.1.0-sim", onnx_sha256=hashlib.sha256(b"sim-0.1.0").hexdigest(),
               data_version=DATA_VERSION, metrics=metrics, status="active", uploaded_by="usr_sysadmin2", activated_by="usr_sysadmin",
               members=["densenet121", "efficientnet_b0", "mobilenetv3", "xception"], simulated=True,
               created_at=NOW - timedelta(days=62), updated_at=NOW - timedelta(days=60))]

# ------------------------------------------------------------------ datasets & sync_state
ds_docs = []
for src, m in DATASETS.items():
    n_files = int((R.source == src).sum()); n_img = sum(1 for d in images if d["source"] == src)
    ds_docs.append(dict(_id=f"ds_{src}", name=src, version=m["version"], title=m["title"], license=m["license"], citation=m["citation"],
                        url=m["url"], label_scheme=m["label_scheme"], num_files=n_files, num_images=n_img,
                        num_patients=int(R[R.source == src].patient_key.nunique()) or None,
                        num_cases=sum(1 for c in cases if c["source"] == src), downloaded_at=NOW,
                        ingest_folder=m.get("ingest_folder"), survey_ref="KHAO_SAT_BO_DU_LIEU_ROP.md",
                        created_at=NOW, updated_at=NOW))
log(None, "usr_sysadmin2", "model.upload", MODEL_ACTIVE, NOW - timedelta(days=62))
log(None, "usr_sysadmin", "model.activate", MODEL_ACTIVE, NOW - timedelta(days=60), before={"active": MODEL_OLD}, after={"active": MODEL_ACTIVE})

# ------------------------------------------------------------------ extended features (§6.15.3 aggregate stats, §6.15.4 similar cases)
# Appended after every other random draw so the collections above stay byte-identical.
users = {u["_id"]: u for u in users}
t = NOW - timedelta(days=20)
o = next(o for o in orgs if o["_id"] == "org_shenzhen"); before = o["feature_mask_hex"]
o["feature_mask"] = Long(int(o["feature_mask"]) | mask(["CROSS_ORG_AGGREGATE"])); o["feature_mask_hex"] = hx(int(o["feature_mask"])); o["updated_at"] = t
log("org_shenzhen", "usr_sysadmin", "org.feature_mask", "org_shenzhen", t, before={"feature_mask": before}, after={"feature_mask": o["feature_mask_hex"]})
recompute("usr_bs_shenzhen", "usr_sysadmin", "user.grant_system", t + timedelta(hours=1), grant_mask=mask(["CROSS_ORG_AGGREGATE"]))
audit[-1].update(approved_by="usr_sysadmin2", reason="Nghiên cứu chung giữa các đơn vị (demo)")
users = list(users.values())
SHARE = sorted(o["_id"] for o in orgs if o["share_aggregate"])
TEMPLATES = {"rop_rate_by_ga_bw": 0.5, "stage_by_device": 0.3, "cases_by_month": 0.2}
ledger = []
for month, runs in (("2026-11", [("rop_rate_by_ga_bw", 26), ("cases_by_month", 27)]),
                    ("2026-12", [("rop_rate_by_ga_bw", 3), ("stage_by_device", 4), ("cases_by_month", 9)])):
    y, mth = map(int, month.split("-"))
    qs = [dict(template=tp, epsilon=TEMPLATES[tp], orgs_included=SHARE, k_min=5,
               at=datetime(y, mth, day, 9, tzinfo=timezone.utc)) for tp, day in runs]
    ledger.append(dict(_id=f"pl_usr_bs_shenzhen_{month}", user_id="usr_bs_shenzhen", org_id="org_shenzhen", month=month,
                       epsilon_budget=2.0, epsilon_used=round(sum(q["epsilon"] for q in qs), 4), queries=qs,
                       simulated=True, updated_at=qs[-1]["at"]))
# One float32 vector per image (BSON vector, subtype 9: dtype 0x27, padding 0). Simulated until the real backbone (week 9):
# images in one dup_group share a base vector plus small noise, so a nearest-neighbour search finds them.
VRNG = np.random.default_rng(20261222)
base, vectors = {}, []
for d in images:
    key = d.get("dup_group") or d["_id"]
    if key not in base: base[key] = VRNG.standard_normal(512).astype(np.float32)
    v = base[key] + np.float32(0.05) * VRNG.standard_normal(512).astype(np.float32); v /= np.linalg.norm(v)
    u = d["labels"]["unified"]
    vectors.append(dict(_id=d["_id"], org_id=d["org_id"], source=d["source"], status=d["status"], dup_group=d.get("dup_group"),
                        label=dict(rop_binary=u.get("rop_binary"), rop_stage=u.get("rop_stage")), backbone_version="sim-random-0",
                        dim=512, vec={"$binary": {"base64": base64.b64encode(b"\x27\x00" + v.astype("<f4").tobytes()).decode(), "subType": "09"}},
                        simulated=True, updated_at=NOW))
colls = {"datasets": ds_docs, "permissions": perm_docs, "roles": role_docs, "organizations": orgs, "users": users,
         "support_grants": support, "audit_logs": audit, "cases": cases, "images": images,
         "jobs": jobs, "predictions": preds, "models": models, "privacy_ledger": ledger, "image_vectors": vectors}
def maxu(docs): return max(d["updated_at"] for d in docs)
colls["sync_state"] = [dict(_id=k, watermark=None, last_run_id=None, note="chưa đồng bộ sang lakehouse", updated_at=NOW)
                       for k in ("images", "cases", "jobs", "predictions", "models")]

for name, docs in colls.items():
    with open(os.path.join(OUT, f"{name}.ndjson"), "w", encoding="utf-8", newline="\n") as f:
        for d in docs: f.write(json.dumps(clean(d), ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{name:14s} {len(docs):6d} docs  {os.path.getsize(os.path.join(OUT, name + '.ndjson'))/1e6:7.2f} MB")
print("simulated model metrics:", metrics)
