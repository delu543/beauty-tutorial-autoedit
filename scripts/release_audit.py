#!/usr/bin/env python3
"""Source-only release gate. Supply any additional private terms on stdin, one per line."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = {
    "scripts",
    "engine",
    "tests",
    "references",
    "profiles",
    "tools",
    "assets",
    "agents",
    "licenses",
}
NAMES = {
    "README.md",
    "SKILL.md",
    "CHANGELOG.md",
    ".gitignore",
    ".gitattributes",
    "requirements.txt",
    "package.json",
    "package-lock.json",
    "release.json",
}
EXT = {".py", ".sh", ".md", ".yaml", ".json", ".html", ".cjs", ".txt", ".c", ".js"}
PATTERNS = {
    "user_path": r"/(?:Users|home)/[a-z0-9_.-]+|[A-Z]:\\Users\\|(?:^|\s)~/(?:\.local|Documents)/",
    "private_dependency": r"take[f]orm|(?:v[0-9]+|\.\.)/(工作|工程|交付)",
    "secret": r'-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk-[a-z0-9_-]{22,}|gh[pousr]_[A-Za-z0-9]{24,}|github_pat_[\w]{30,})|(?:password|api_key|access_token)\s*[:=]\s*["\'][^"\']{10,}',
    "embedded_binary": r"[a-zA-Z0-9+/]{550,}={0,2}",
    "customer_media_name": r"C0[0-9]{3}\.(?:mov|mp4)|(?:wx|mm)export[0-9]{7,}",
}


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def inspect(name, blob, forbid, mode):
    p = Path(name)
    errors = []
    if (
        mode not in ("100644", "100755")
        or len(p.parts) == 1
        and name not in NAMES
        or len(p.parts) > 1
        and (
            p.parts[0] not in TOP
            or (p.suffix not in EXT and name not in ("scripts/beauty", "tests/apple_hdr.swift"))
        )
    ):
        errors.append("unapproved_file_or_media")
    if re.search(
        r"(?i)(?:^|/)(?:preferences|library|clearance|personal|project|reply|answers|customer|client|secrets|credentials|intake|engine-lock|episode|profile\.private)\.json$",
        name,
    ):
        errors.append("local_data")
    if any(part in (".creator", "tracks", "previews", "runs") for part in p.parts):
        errors.append("local_data")
    if len(blob) > 256 * 1024:
        errors.append("oversized")
    try:
        text = unicodedata.normalize("NFC", name + "\n" + blob.decode())
    except UnicodeDecodeError:
        return errors + ["binary"]
    if "\0" in text:
        errors.append("binary")
    for item, pat in PATTERNS.items():
        if re.search(pat, text, re.I | re.M):
            errors.append(item)
    if any(x.casefold() in text.casefold() for x in forbid):
        errors.append("private_term")
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--prepare",
        action="store_true",
        help="Write inventory from safe local sources before staging",
    )
    ap.add_argument("--terms-stdin", action="store_true")
    args = ap.parse_args()
    forbid = [s.strip() for s in sys.stdin if s.strip()] if args.terms_stdin else []
    entries = {}
    if args.prepare:
        mac = ROOT / "scripts/mac.sh"
        content = mac.read_text()
        replacement = hashlib.sha256((ROOT / "scripts/client.py").read_bytes()).hexdigest()
        tag = json.loads((ROOT / "package.json").read_text())["version"]
        content, n = re.subn(
            r'(?<=hash "\$d/client.py"\)" = ")[a-f0-9]{64}|CLIENT_DIGEST', replacement, content
        )
        if n != 1:
            raise ValueError("Mac client pin")
        mac.write_text(
            re.sub(
                r"(/beauty-tutorial-autoedit/v)[0-9.]+(/scripts/client.py)",
                lambda m: m[1] + tag + m[2],
                content,
            )
        )
        for p in ROOT.rglob("*"):
            name = p.relative_to(ROOT).as_posix()
            if name.split("/")[0] == ".git" or name == "release.json":
                continue
            if p.is_symlink():
                raise SystemExit("No links in release")
            if p.is_file():
                if p.stat().st_size > 256 * 1024:
                    raise SystemExit("oversized: " + name)
                entries[name] = (p.read_bytes(), "100755" if os.access(p, os.X_OK) else "100644")
    else:
        for line in git("ls-files", "--stage", "-z").strip(b"\0").split(b"\0"):
            if not line:
                continue
            status, n = line.split(b"\t", 1)
            mode, oid, stage = status.decode().split()
            if stage != "0":
                raise SystemExit("Unmerged entries")
            entries[n.decode()] = (git("cat-file", "blob", oid), mode)
    if not args.prepare and git("ls-files", "--others", "--exclude-standard", "-z"):
        raise SystemExit("Review unstaged new files first")
    if len(entries) < 10:
        raise SystemExit("No complete distribution to scan")
    issues = {k: bad for k, (v, m) in entries.items() if (bad := inspect(k, v, forbid, m))}
    if issues:
        raise SystemExit(str(issues))
    hashes = {
        k: hashlib.sha256(v[0]).hexdigest()
        for k, v in sorted(entries.items())
        if k != "release.json"
    }
    version = json.loads(entries["package.json"][0])["version"]
    manifest = dict(version=version, files=hashes)
    if args.prepare:
        (ROOT / "release.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
    else:
        if json.loads(entries["release.json"][0]) != manifest:
            raise SystemExit("Index mismatch")
        if git("diff", "--name-only"):
            raise SystemExit("Unstaged tracked edits")
    print(
        json.dumps(
            dict(
                scope="source" if args.prepare else "index",
                count=len(entries),
                bytes=sum(len(t[0]) for t in entries.values()),
                max_bytes=max(len(t[0]) for t in entries.values()),
                terms=len(forbid),
                hits={
                    x: 0
                    for x in [
                        *PATTERNS,
                        "private_term",
                        "binary",
                        "oversized",
                        "local_data",
                        "unapproved_file_or_media",
                    ]
                },
            )
        )
    )


if __name__ == "__main__":
    main()
