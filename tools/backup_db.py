#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.180 픽런 SQLite DB 자동 백업 헬퍼 ($0 · 표준 라이브러리만).

배포 전·정기 백업·복구 검증용입니다.
  · sqlite3 온라인 백업 API(connection.backup)로 일관된 사본을 만듭니다(쓰기 중에도 안전).
  · 백업 직후 PRAGMA integrity_check 로 무결성을 확인합니다.
  · sha256 체크섬 파일(.sha256)을 함께 남기고, 오래된 백업은 --keep 개수만큼 자동 정리합니다.

사용 예:
  python3 tools/backup_db.py                 # DATA_DIR 또는 repo/pickgo.db 자동 탐색
  python3 tools/backup_db.py --src x.db --dst backups --keep 14
  python3 tools/backup_db.py --list --dst backups
  python3 tools/backup_db.py --verify backups/pickgo-20261227-131500.db
"""
import argparse
import glob
import hashlib
import json
import os
import sqlite3
import sys
import time


def default_db_path():
    env_db = (os.environ.get("PICKRUN_DB") or "").strip()
    if env_db:
        return env_db
    data_dir = (os.environ.get("DATA_DIR") or "").strip()
    if data_dir:
        return os.path.join(data_dir, "pickgo.db")
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(here, "pickgo.db")


def default_backup_dir():
    return (os.environ.get("PICKRUN_BACKUP_DIR") or "").strip() or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backups")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_backup(path):
    """백업 파일 무결성 + 체크섬 파일 확인 → dict."""
    out = {"ok": False, "path": path, "integrity": "", "sha256": "", "bytes": 0, "checksum_ok": None}
    if not os.path.isfile(path):
        out["error"] = "not_found"
        return out
    out["bytes"] = os.path.getsize(path)
    out["sha256"] = _sha256(path)
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=5)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            out["integrity"] = str(row[0] if row else "")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        out["error"] = str(exc)[:160]
        return out
    sha_file = path + ".sha256"
    if os.path.isfile(sha_file):
        try:
            want = open(sha_file, encoding="utf-8").read().strip().split()[0]
            out["checksum_ok"] = (want == out["sha256"])
        except OSError:
            out["checksum_ok"] = None
    out["ok"] = (out["integrity"].lower() == "ok") and (out["checksum_ok"] is not False)
    return out


def backup_db(src=None, dst_dir=None, keep=10, prefix="pickgo"):
    """DB 1회 백업 → 결과 dict 반환. 실패 시 예외를 던지지 않고 ok=False 로 돌려줍니다."""
    src = src or default_db_path()
    dst_dir = dst_dir or default_backup_dir()
    res = {"ok": False, "src": src, "dest": "", "bytes": 0, "sha256": "", "integrity": "", "pruned": []}
    if not os.path.isfile(src):
        res["error"] = "source_db_not_found"
        return res
    try:
        os.makedirs(dst_dir, exist_ok=True)
    except OSError as exc:
        res["error"] = "cannot_create_dir: %s" % str(exc)[:120]
        return res
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = "%s-%s.db" % (prefix, stamp)
    dest = os.path.join(dst_dir, base)
    n = 1
    while os.path.exists(dest):
        dest = os.path.join(dst_dir, "%s-%s-%d.db" % (prefix, stamp, n))
        n += 1
    tmp = dest + ".part"
    try:
        sconn = sqlite3.connect(src, timeout=10)
        dconn = sqlite3.connect(tmp)
        try:
            sconn.backup(dconn)
            dconn.commit()
        finally:
            dconn.close()
            sconn.close()
        os.replace(tmp, dest)
    except (sqlite3.Error, OSError) as exc:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        res["error"] = "backup_failed: %s" % str(exc)[:160]
        return res
    chk = verify_backup(dest)
    res.update(dest=dest, bytes=chk.get("bytes", 0), sha256=chk.get("sha256", ""), integrity=chk.get("integrity", ""))
    if not chk.get("ok"):
        res["error"] = "integrity_failed"
        return res
    try:
        with open(dest + ".sha256", "w", encoding="utf-8") as f:
            f.write("%s  %s\n" % (res["sha256"], os.path.basename(dest)))
    except OSError:
        pass
    # 오래된 백업 정리(최신 keep 개만 유지)
    try:
        keep = max(1, int(keep or 1))
        files = sorted(glob.glob(os.path.join(dst_dir, "%s-*.db" % prefix)))
        while len(files) > keep:
            old = files.pop(0)
            for p in (old, old + ".sha256"):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError:
                    pass
            res["pruned"].append(os.path.basename(old))
    except Exception:
        pass
    res["ok"] = True
    return res


def list_backups(dst_dir=None, prefix="pickgo"):
    dst_dir = dst_dir or default_backup_dir()
    out = []
    for p in sorted(glob.glob(os.path.join(dst_dir, "%s-*.db" % prefix))):
        v = verify_backup(p)
        out.append({"name": os.path.basename(p), "bytes": v.get("bytes"), "ok": v.get("ok"), "integrity": v.get("integrity")})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="픽런 SQLite DB 백업 헬퍼 (v4.5.180)")
    ap.add_argument("--src", default=None, help="원본 DB 경로 (기본: DATA_DIR/pickgo.db 또는 repo/pickgo.db)")
    ap.add_argument("--dst", default=None, help="백업 폴더 (기본: repo/backups)")
    ap.add_argument("--keep", type=int, default=10, help="유지할 최신 백업 개수 (기본 10)")
    ap.add_argument("--list", action="store_true", help="백업 목록과 무결성 확인")
    ap.add_argument("--verify", default=None, help="특정 백업 파일 무결성 확인")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.verify:
        r = verify_backup(a.verify)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.list:
        rows = list_backups(a.dst)
        print(json.dumps(rows, ensure_ascii=False))
        return 0
    r = backup_db(a.src, a.dst, a.keep)
    if not a.quiet:
        print(json.dumps(r, ensure_ascii=False))
    return 0 if r.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
