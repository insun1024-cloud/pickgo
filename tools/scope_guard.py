#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.193 [범위 잠금장치] — 승인한 파일 목록(tools/scope.txt) 밖의 변경이 있으면 FAIL.

스쿨님 요청(2026-12-29): "업데이트할 때 딴 거 안 건드리는 자동 잠금장치".
  · 기준 커밋(base)과 현재 작업 트리·커밋 사이에서 바뀐 파일을 `git diff`로 뽑습니다.
  · `tools/scope.txt` 에 적힌 파일(정확한 경로 · 폴더 `dir/` · 글롭 `*`) 밖이면 FAIL(exit 1).
  · 새로 만든 untracked 파일도 검사합니다(.gitignore 제외).

사용:
  python3 tools/scope_guard.py --base v4.5.192-stable
  python3 tools/scope_guard.py --base b14af70 --scope tools/scope.txt
  PICKRUN_SCOPE_BASE=v4.5.192-stable python3 tools/scope_guard.py   (preflight 연동용)
  python3 tools/scope_guard.py --list                                (이번에 바뀐 파일만 출력)

종료 코드: 0 = 범위 안(통과) · 1 = 범위 밖 변경 있음 · 2 = 사용법 오류(base 없음)
"""
import fnmatch
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_SCOPE = os.path.join(HERE, "scope.txt")


def git(*args):
    out = subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or ("git " + " ".join(args) + " 실패"))
    return out.stdout


def changed_files(base):
    """base..작업트리(커밋·스테이지·수정·새 파일 포함)에서 바뀐 경로 목록."""
    files = set()
    # 커밋된 변경 + 스테이지 + 작업트리 수정 (base 와 현재 HEAD, 그리고 작업트리 비교)
    try:
        for line in git("diff", "--name-only", "-M", base).splitlines():
            if line.strip():
                files.add(line.strip())
    except RuntimeError:
        pass
    # 아직 커밋 안 한 새 파일
    for line in git("ls-files", "--others", "--exclude-standard").splitlines():
        if line.strip():
            files.add(line.strip())
    return sorted(files)


def load_scope(path):
    rules = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if line:
                rules.append(line)
    return rules


def in_scope(path, rules):
    for r in rules:
        if r.endswith("/") and (path == r[:-1] or path.startswith(r)):
            return True
        if path == r:
            return True
        if ("*" in r or "?" in r) and fnmatch.fnmatch(path, r):
            return True
    return False


def main(argv):
    base = None
    scope_path = DEFAULT_SCOPE
    list_only = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--base" and i + 1 < len(argv):
            base = argv[i + 1]
            i += 2
            continue
        if a.startswith("--base="):
            base = a.split("=", 1)[1]
            i += 1
            continue
        if a == "--scope" and i + 1 < len(argv):
            scope_path = argv[i + 1]
            i += 2
            continue
        if a == "--list":
            list_only = True
            i += 1
            continue
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        i += 1
    if not base:
        base = os.environ.get("PICKRUN_SCOPE_BASE", "").strip()
    if not base:
        print("사용법: python3 tools/scope_guard.py --base <기준 커밋/태그> [--scope tools/scope.txt]")
        print("     또는 PICKRUN_SCOPE_BASE=v4.5.192-stable python3 tools/scope_guard.py")
        return 2
    if not os.path.exists(scope_path):
        print("FAIL: 범위 목록 파일이 없어요 — %s" % scope_path)
        return 1
    rules = load_scope(scope_path)
    try:
        changed = changed_files(base)
    except Exception as e:
        print("FAIL: git diff 를 읽지 못했어요 — %s" % e)
        return 1
    outside = [p for p in changed if not in_scope(p, rules)]
    if list_only:
        for p in changed:
            print(("OUT " if p in outside else "ok  ") + p)
        return 1 if outside else 0
    print("── [범위 잠금장치] base=%s · 바뀐 파일 %d개 · 허용 목록 %d줄 (%s)" % (
        base, len(changed), len(rules), os.path.relpath(scope_path, ROOT)))
    for p in changed:
        print("   %s %s" % ("OUT" if p in outside else "ok ", p))
    if outside:
        print("범위 잠금장치 FAIL — 지시한 범위 밖 변경 %d개: %s" % (len(outside), ", ".join(outside[:10])))
        print("  → 정말 필요한 파일이면 tools/scope.txt 에 근거와 함께 추가한 뒤 다시 돌려 주세요.")
        return 1
    print("범위 잠금장치 PASS — 지시한 파일 외 변경 0줄")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
