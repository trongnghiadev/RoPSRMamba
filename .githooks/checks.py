"""Kiểm tra trước khi commit / merge.

    python -I .githooks/checks.py pre-commit
    python -I .githooks/checks.py commit-msg <tệp message>
    python -I .githooks/checks.py ci <base-ref>
    python -I .githooks/checks.py pr-body <event.json>

Tùy chọn trên máy (không bắt buộc):
    git config hooks.author "Tên <email>"   # chỉ cho commit với đúng tác giả này
    git config hooks.nocoauthor true        # chặn dòng Co-authored-by
"""
import json
import os
import re
import subprocess
import sys

MAX_BYTES = 1_000_000
PROTECTED_BRANCHES = {"main", "master"}

FORBIDDEN_PATHS = [
    re.compile(p)
    for p in (
        r"^data/",
        r"^seed/rop_ops/",
        r"\.ndjson$",
        r"\.zip$",
        r"\.dcm$",
        r"\.parquet$",
        r"(^|/)\.env(\.(?!example$)[^/]*)?$",
        r"\.(pem|key)$",
    )
]

SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("AWS secret key", re.compile(r"(?i)aws_secret_access_key\s*[=:]\s*['\"]?[A-Za-z0-9/+=]{40}")),
    ("URI có mật khẩu", re.compile(r"(?i)\b(mongodb(\+srv)?|rediss?|postgres(ql)?|mysql)://[^\s:/@'\"]*:[^\s@'\"$<{]+@")),
    ("Khóa riêng", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("Upstash/Redis token", re.compile(r"(?i)upstash_redis_rest_token\s*[=:]\s*['\"]?[A-Za-z0-9_=-]{20,}")),
]

SUBJECT_RE = re.compile(r"^(feat|fix|data|docs|test|refactor|chore|ci|exp)(\([\w\-./]+\))?: \S.*")
COAUTHOR_RE = re.compile(r"(?im)^co-authored-by:")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def local_config(key: str) -> str:
    r = subprocess.run(["git", "config", "--get", key], capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip()


def path_problems(path: str) -> list[str]:
    return [f"{path}: tệp/thư mục không được commit" for p in FORBIDDEN_PATHS if p.search(path)][:1]


def secret_problems(where: str, text: str) -> list[str]:
    return [f"{where}: nghi có bí mật ({name})" for name, rx in SECRET_PATTERNS if rx.search(text)]


def message_problems(where: str, msg: str) -> list[str]:
    lines = [ln for ln in msg.splitlines() if not ln.startswith("#")]
    subject = lines[0].strip() if lines else ""
    if subject.startswith(("Merge ", "Revert ")):
        return []
    out = []
    if not SUBJECT_RE.match(subject):
        out.append(f"{where}: dòng đầu nên dạng '<loại>(<phạm vi>): <mô tả>' (feat, fix, data, docs, test, refactor, chore, ci, exp)")
    if local_config("hooks.nocoauthor") == "true" and COAUTHOR_RE.search(msg):
        out.append(f"{where}: có dòng Co-authored-by")
    return out


def author_problems(where: str, ident: str) -> list[str]:
    want = local_config("hooks.author")
    if want and ident != want:
        return [f"{where}: tác giả là '{ident}', cấu hình hooks.author là '{want}'"]
    return []


def pre_commit() -> list[str]:
    out = []
    branch = git("symbolic-ref", "--short", "-q", "HEAD").strip()
    if branch in PROTECTED_BRANCHES and os.environ.get("ALLOW_MAIN") != "1":
        out.append(f"đang ở nhánh '{branch}': tạo nhánh riêng rồi mở PR")
    m = re.match(r"(.* <.*>) ", git("var", "GIT_AUTHOR_IDENT"))
    out += author_problems("tác giả", m.group(1) if m else "?")
    for path in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0"):
        if not path:
            continue
        out += path_problems(path)
        size = int(git("cat-file", "-s", f":{path}").strip())
        if size > MAX_BYTES:
            out.append(f"{path}: {size:,} byte > giới hạn {MAX_BYTES:,}")
    added = "\n".join(
        ln[1:] for ln in git("diff", "--cached", "-U0", "--no-color").splitlines() if ln.startswith("+") and not ln.startswith("+++")
    )
    out += secret_problems("phần thêm mới", added)
    return out


def ci(base: str) -> list[str]:
    out = []
    for path in git("ls-files", "-z").split("\0"):
        if path:
            out += path_problems(path)
            if os.path.getsize(path) > MAX_BYTES:
                out.append(f"{path}: lớn hơn {MAX_BYTES:,} byte")
    log = git("log", f"{base}..HEAD", "--format=%H%x1f%B%x1e")
    for rec in filter(None, (r.strip("\n") for r in log.split("\x1e"))):
        sha, body = rec.split("\x1f", 1)
        out += message_problems(f"commit {sha[:7]}", body)
    diff = git("diff", f"{base}...HEAD", "-U0", "--no-color")
    out += secret_problems("diff của PR", "\n".join(ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")))
    return out


def pr_body(event_path: str) -> list[str]:
    body = (json.load(open(event_path, encoding="utf-8")).get("pull_request") or {}).get("body") or ""
    unticked = re.findall(r"(?m)^\s*- \[ \] (.+)$", body)
    if not re.search(r"(?m)^\s*- \[[xX]\] ", body):
        return ["mô tả PR không có checklist (dùng mẫu PR)"]
    return [f"checklist chưa tích: {item}" for item in unticked]


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "pre-commit":
        problems = pre_commit()
    elif cmd == "commit-msg":
        problems = message_problems("commit message", open(sys.argv[2], encoding="utf-8").read())
    elif cmd == "ci":
        problems = ci(sys.argv[2])
    elif cmd == "pr-body":
        problems = pr_body(sys.argv[2])
    else:
        print(__doc__)
        return 2
    for p in problems:
        print(f"✗ {p}", file=sys.stderr)
    if problems:
        print(f"\n{len(problems)} lỗi.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
