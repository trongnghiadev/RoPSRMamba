"""Đóng gói shard cho J5, thuần Python (không cần Spark): tar xác định và manifest SHA256."""
import hashlib
import io
import json
import os
import tarfile
import uuid


def atomic_write(path, data: bytes):
    """Ghi qua tệp tạm tên ngẫu nhiên rồi đổi tên: không để lại tệp ghi dở, hai lần ghi song song không đụng nhau."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{uuid.uuid4().hex}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def tar_bytes(members):
    """members: [(tên, bytes)] theo thứ tự → bytes tar USTAR xác định (mtime/uid/gid 0, không tên người dùng)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as t:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname = len(data), 0, 0o644, 0, 0, "", ""
            t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def write_tar(path, members):
    data = tar_bytes(members)
    atomic_write(path, data)
    return hashlib.sha256(data).hexdigest()


def manifest(pv, params, shards):
    """shards: [{shard, uri, n, sha256}] → dict manifest, sắp theo shard."""
    rows = sorted(({k: s[k] for k in ("shard", "uri", "n", "sha256")} for s in shards), key=lambda s: s["shard"])
    if [s["shard"] for s in rows] != list(range(len(rows))):
        raise SystemExit(f"shard không liên tục hoặc trùng: {[s['shard'] for s in rows]}")
    return {"preprocess_version": pv, "params": params, "n": sum(s["n"] for s in rows), "shards": rows}


def write_manifest(lake, pv, params, shards):
    m = manifest(pv, params, shards)
    atomic_write(os.path.join(lake, f"shards/pv={pv}/manifest.json"), json.dumps(m, indent=1, sort_keys=True).encode())
    return m
