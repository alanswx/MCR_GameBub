#!/usr/bin/env python3
"""
Check a release zip against the Game Bub Core Directory's rules.

    python3 scripts/check_release.py build/MCR_GameBub_v<version>.zip

The directory (https://github.com/gamebub/core-directory, cores.gamebub.net)
scans each repository's latest GitHub Release and drops any .zip whose cores
fail its checks. These are the strict rules from its scripts/sync.py
(validate_core_json and the zip layout), which apply to every release
published after 2026-11-23. Keep them in step with that file.

Exit status 0 if every core in the zip passes, 1 otherwise.
"""

import json
import posixpath
import re
import sys
import zipfile
from datetime import datetime

MAX_ZIP_BYTES = 64 * 1024 * 1024
MAX_CORE_JSON_BYTES = 256 * 1024
MAX_BITSTREAMS = 16
RESERVED_AUTHOR_ID_RE = re.compile(r"game.*bub", re.IGNORECASE)
MIN_FIRMWARE_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?(?:-[a-z]+\.?\d+)?$", re.IGNORECASE)
RELEASE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def blen(s):
    return len(s.encode("utf-8"))


def valid_core_id(cid):
    # sync.py is_valid_core_id: one safe path segment with an inner dot
    return (isinstance(cid, str) and 0 < blen(cid) <= 32 and "/" not in cid and "\\" not in cid
            and "\x00" not in cid and cid not in (".", "..") and "." in cid
            and not cid.startswith(".") and not cid.endswith(".") and ".." not in cid)


def check_core(doc, folder, core_dir, names):
    errs = []
    md = doc.get("metadata")
    if not isinstance(md, dict):
        return ["missing 'metadata' object"]

    cid = md.get("id")
    if not valid_core_id(cid):
        errs.append(f"metadata.id {cid!r}: must be Author.CoreName, <= 32 bytes")
    else:
        if RESERVED_AUTHOR_ID_RE.search(cid.split(".", 1)[0]):
            errs.append(f"metadata.id {cid!r}: reserved author ID")
        if cid != folder:
            errs.append(f"metadata.id {cid!r} does not match folder {folder!r}")

    for key in ("name", "author"):
        v = md.get(key)
        if not isinstance(v, str) or not v.strip() or blen(v) > 32:
            errs.append(f"metadata.{key} {v!r}: required, <= 32 bytes")

    mf = doc.get("min_firmware")   # top level, not under metadata
    if not isinstance(mf, str) or not MIN_FIRMWARE_RE.match(mf.strip()):
        errs.append(f"min_firmware {mf!r}: required at the top level, e.g. 1.1.0-beta.5")

    bs = doc.get("bitstreams")
    if not isinstance(bs, list) or not bs or len(bs) > MAX_BITSTREAMS:
        errs.append("missing or invalid 'bitstreams' array")
    else:
        for i, b in enumerate(bs):
            t = b.get("target") if isinstance(b, dict) else None
            f = b.get("filename") if isinstance(b, dict) else None
            if not isinstance(t, str) or not t.strip() or blen(t.strip()) > 16:
                errs.append(f"bitstreams[{i}].target {t!r}")
            if (not isinstance(f, str) or blen(f) > 32 or not f.endswith(".bit")
                    or f.startswith("/") or ".." in f.split("/")):
                errs.append(f"bitstreams[{i}].filename {f!r}: <= 32 bytes, .bit, relative")
            elif posixpath.normpath(f"{core_dir}/{f}") not in names:
                errs.append(f"bitstreams[{i}]: {core_dir}/{f} not in the zip")

    def opt(key, limit, required=False):
        v = md.get(key)
        if v is None:
            if required:
                errs.append(f"metadata.{key}: required by the directory")
            return None
        if not isinstance(v, str) or not v.strip():
            errs.append(f"metadata.{key}: must be a non-empty string")
            return None
        if blen(v.strip()) > limit:
            errs.append(f"metadata.{key}: {blen(v.strip())} bytes, max {limit}")
        return v.strip()

    opt("description", 256)
    opt("version", 16, required=True)
    opt("license", 32)
    rd = opt("release_date", 16)
    if rd is not None:
        try:
            if not RELEASE_DATE_RE.match(rd):
                raise ValueError
            datetime.strptime(rd, "%Y-%m-%d")
        except ValueError:
            errs.append(f"metadata.release_date {rd!r}: YYYY-MM-DD")
    url = opt("url", 128)
    if url is not None and not re.match(r"^https?://[^/\s]+", url):
        errs.append(f"metadata.url {url!r}: http(s) URL")
    return errs


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__.strip().split("\n\n")[1])
    path = sys.argv[1]
    with open(path, "rb") as fh:
        size = fh.seek(0, 2)
    if size > MAX_ZIP_BYTES:
        sys.exit(f"FAIL {path}: {size} bytes, max {MAX_ZIP_BYTES}")

    with zipfile.ZipFile(path) as z:
        names = {posixpath.normpath(n) for n in z.namelist() if not n.endswith("/")}
        # strict layouts only: <id>/core.json or cores/<id>/core.json
        cores = []
        for n in sorted(names):
            parts = n.split("/")
            if len(parts) == 3 and parts[0] == "cores" and parts[2] == "core.json":
                cores.append((n, "/".join(parts[:2]), parts[1]))
            elif len(parts) == 2 and parts[1] == "core.json":
                cores.append((n, parts[0], parts[0]))
        if not cores:
            sys.exit(f"FAIL {path}: no <id>/core.json or cores/<id>/core.json")

        ok = True
        for name, core_dir, folder in cores:
            raw = z.read(name)
            if len(raw) > MAX_CORE_JSON_BYTES:
                errs = [f"{len(raw)} bytes, max {MAX_CORE_JSON_BYTES}"]
            else:
                try:
                    doc = json.loads(raw.decode("utf-8"))
                    errs = check_core(doc, folder, core_dir, names) if isinstance(doc, dict) \
                        else ["top-level JSON must be an object"]
                except (UnicodeDecodeError, json.JSONDecodeError) as e:
                    errs = [f"invalid JSON: {e}"]
            if errs:
                ok = False
                print(f"FAIL {name}")
                for e in errs:
                    print(f"  - {e}")
            else:
                md = doc["metadata"]
                print(f"OK   {name}: {md['id']} {md['version']}, min_firmware {doc['min_firmware']}"
                      f"{', released ' + md['release_date'] if md.get('release_date') else ''}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
