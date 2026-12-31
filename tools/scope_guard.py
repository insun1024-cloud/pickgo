#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""범위 잠금장치 — 승인한 파일 밖의 변경이 있으면 FAIL.

[기본 모드] v4.5.193
  · 기준 커밋(base)과 현재 작업 트리·커밋 사이에서 바뀐 파일을 `git diff` 로 뽑습니다.
  · `tools/scope.txt` 에 적힌 파일(정확한 경로 · 폴더 `dir/` · 글롭 `*`) 밖이면 FAIL(exit 1).
  · 새로 만든 untracked 파일도 검사합니다(.gitignore 제외).

[엄격 모드] v4.5.204 도구 보강 — `--allow` (1지시 = 1수정 잠금)
  · `--allow "a.py,static/app.v45205.js"` 처럼 이번 지시에서 건드리기로 한 파일을
    정확한 경로로만 적습니다(폴더 `/` · 글롭 `*?` 금지).
  · 목록 밖 파일이 하나라도 바뀌면 — 수정·추가·삭제·이름변경(원래 경로까지) — 즉시 FAIL(exit 1).
  · 엄격 모드에서는 `tools/scope.txt` 를 보지 않고 `--allow` 목록만 봅니다.

사용:
  python3 tools/scope_guard.py --base v4.5.204-stable
  python3 tools/scope_guard.py --base v4.5.204-stable --scope tools/scope.txt
  python3 tools/scope_guard.py --base v4.5.204-stable --allow "tools/scope_guard.py,.ci-budget.json"
  PICKRUN_SCOPE_BASE=v4.5.204-stable PICKRUN_SCOPE_ALLOW="a.py,b.css" python3 tools/scope_guard.py
  PICKRUN_SCOPE_BASE=v4.5.204-stable python3 tools/scope_guard.py      (preflight 연동용)
  python3 tools/scope_guard.py --list                                 (이번에 바뀐 파일만 출력)
  python3 tools/scope_guard.py --self-test                            (임시 저장소로 자체 시험)

종료 코드: 0 = 범위 안(통과) · 1 = 범위 밖 변경 있음 · 2 = 사용법 오류
"""
import fnmatch
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_SCOPE = os.path.join(HERE, "scope.txt")


def repo_root():
    return os.environ.get("PICKRUN_SCOPE_ROOT") or ROOT


def git(root, *args):
    out = subprocess.run(["git"] + list(args), cwd=root, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or ("git " + " ".join(args) + " 실패"))
    return out.stdout


def changed_files(base, root=None, strict=False):
    """base..작업트리(커밋·스테이지·수정·새 파일 포함)에서 바뀐 경로 목록.

    strict=True 면 이름변경(--no-renames)까지 펼쳐서 원래 경로 삭제도 잡는다.
    """
    root = root or repo_root()
    files = set()
    args = ["diff", "--name-only"]
    if strict:
        args.append("--no-renames")
    args.append(base)
    for line in git(root, *args).splitlines():
        if line.strip():
            files.add(line.strip())
    # 아직 커밋 안 한 새 파일
    for line in git(root, "ls-files", "--others", "--exclude-standard").splitlines():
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


def parse_allow(raw):
    """--allow / PICKRUN_SCOPE_ALLOW 문자열 → 정확한 파일 경로 목록.

    폴더(`dir/`) · 글롭(`* ? [ ]`) 은 엄격 모드에서 거부한다(반환값 둘째 항목에 오류).
    """
    items, bad = [], []
    for piece in (raw or "").replace("\n", ",").split(","):
        p = piece.strip().replace("\\", "/")
        while p.startswith("./"):
            p = p[2:]
        if not p:
            continue
        if p.endswith("/") or any(ch in p for ch in "*?[]"):
            bad.append(piece.strip())
        else:
            items.append(p)
    return items, bad


def main(argv):
    base = None
    scope_path = DEFAULT_SCOPE
    allow_raw = None
    list_only = False
    self_test = False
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
        if a.startswith("--scope="):
            scope_path = a.split("=", 1)[1]
            i += 1
            continue
        if a == "--allow" and i + 1 < len(argv):
            allow_raw = (allow_raw + "," if allow_raw else "") + argv[i + 1]
            i += 2
            continue
        if a.startswith("--allow="):
            allow_raw = (allow_raw + "," if allow_raw else "") + a.split("=", 1)[1]
            i += 1
            continue
        if a == "--list":
            list_only = True
            i += 1
            continue
        if a == "--self-test":
            self_test = True
            i += 1
            continue
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        i += 1

    if self_test:
        return run_self_test()

    strict = allow_raw is not None
    if allow_raw is None:
        allow_raw = os.environ.get("PICKRUN_SCOPE_ALLOW", "").strip() or None
        strict = allow_raw is not None

    if not base:
        base = os.environ.get("PICKRUN_SCOPE_BASE", "").strip()
    if not base:
        print("사용법: python3 tools/scope_guard.py --base <기준 커밋/태그> [--scope tools/scope.txt]")
        print("        python3 tools/scope_guard.py --base <기준> --allow \"파일1,파일2\"   (엄격 1지시=1수정)")
        print("     또는 PICKRUN_SCOPE_BASE=v4.5.204-stable python3 tools/scope_guard.py")
        return 2

    if strict:
        rules, bad = parse_allow(allow_raw)
        if bad:
            print("사용법 오류: 엄격 모드 --allow 에는 정확한 파일 경로만 적어요 (폴더·글롭 금지): %s" % ", ".join(bad))
            return 2
        if not rules:
            print("사용법 오류: 엄격 모드 --allow 목록이 비어 있어요.")
            return 2
        rules = sorted(set(rules))
        label = "엄격 1지시=1수정 · --allow"
    else:
        if not os.path.exists(scope_path):
            print("FAIL: 범위 목록 파일이 없어요 — %s" % scope_path)
            return 1
        rules = load_scope(scope_path)
        label = os.path.relpath(scope_path, repo_root())

    try:
        changed = changed_files(base, strict=strict)
    except Exception as e:
        print("FAIL: git diff 를 읽지 못했어요 — %s" % e)
        return 1
    outside = [p for p in changed if not in_scope(p, rules)]
    if list_only:
        for p in changed:
            print(("OUT " if p in outside else "ok  ") + p)
        return 1 if outside else 0
    print("── [범위 잠금장치%s] base=%s · 바뀐 파일 %d개 · 허용 %d개 (%s)" % (
        " · 엄격" if strict else "", base, len(changed), len(rules), label))
    for p in changed:
        print("   %s %s" % ("OUT" if p in outside else "ok ", p))
    if outside:
        print("범위 잠금장치 FAIL — %s 밖 변경 %d개: %s" % (
            "허용 목록" if strict else "지시한 범위", len(outside), ", ".join(outside[:10])))
        if strict:
            print("  → 1지시 = 1수정: 이번 지시에서 건드리기로 한 파일만 --allow 에 적어 주세요. 딴 파일은 1줄도 건드리지 않습니다.")
        else:
            print("  → 정말 필요한 파일이면 tools/scope.txt 에 근거와 함께 추가한 뒤 다시 돌려 주세요.")
        return 1
    print("범위 잠금장치 PASS — %s 외 변경 0줄" % ("허용한 파일" if strict else "지시한 파일"))
    return 0


# ── 자체 시험: 임시 git 저장소에서 엄격 모드가 정말 막는지 확인 ──────────────
def run_self_test():
    tmp = tempfile.mkdtemp(prefix="scope_guard_selftest_")
    env = dict(os.environ)
    env["PICKRUN_SCOPE_ROOT"] = tmp
    env.pop("PICKRUN_SCOPE_BASE", None)
    env.pop("PICKRUN_SCOPE_ALLOW", None)
    script = os.path.abspath(__file__)

    def g(*args):
        out = subprocess.run(["git"] + list(args), cwd=tmp, capture_output=True, text=True)
        if out.returncode != 0:
            raise RuntimeError(out.stderr)

    def run(*args):
        out = subprocess.run([sys.executable, script] + list(args), cwd=tmp, env=env,
                             capture_output=True, text=True)
        return out.returncode, out.stdout + out.stderr

    def reset():
        g("reset", "--hard", "-q", "HEAD")
        g("clean", "-fdq")

    results = []
    try:
        g("init", "-q")
        g("config", "user.email", "selftest@example.invalid")
        g("config", "user.name", "selftest")
        for name, body in (("a.txt", "a\n"), ("b.txt", "b\n"), ("keep.txt", "k\n")):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                f.write(body)
        g("add", "-A")
        g("commit", "-q", "-m", "base")

        # 1) 허용한 파일 1개만 수정 → PASS(0)
        with open(os.path.join(tmp, "a.txt"), "a", encoding="utf-8") as f:
            f.write("edit\n")
        rc, out = run("--base", "HEAD", "--allow", "a.txt")
        results.append(("허용 파일만 수정 → PASS", rc == 0 and "PASS" in out, rc, out))
        reset()

        # 2) 허용 목록 밖 파일까지 수정 → FAIL(1)
        with open(os.path.join(tmp, "a.txt"), "a", encoding="utf-8") as f:
            f.write("edit\n")
        with open(os.path.join(tmp, "b.txt"), "a", encoding="utf-8") as f:
            f.write("edit\n")
        rc, out = run("--base", "HEAD", "--allow", "a.txt")
        results.append(("허용 밖 파일 수정 → FAIL", rc == 1 and "b.txt" in out and "OUT b.txt" in out, rc, out))
        reset()

        # 3) 허용 안 한 새 untracked 파일 추가 → FAIL(1)
        with open(os.path.join(tmp, "new.txt"), "w", encoding="utf-8") as f:
            f.write("new\n")
        rc, out = run("--base", "HEAD", "--allow", "a.txt")
        results.append(("허용 밖 새 파일 → FAIL", rc == 1 and "new.txt" in out, rc, out))
        reset()

        # 4) 빈 허용 목록 → 사용법 오류(2)
        rc, out = run("--base", "HEAD", "--allow", " , ")
        results.append(("빈 --allow → 사용법 오류", rc == 2, rc, out))
        reset()

        # 5) 폴더·글롭 허용 → 사용법 오류(2)
        rc1, out1 = run("--base", "HEAD", "--allow", "tools/")
        rc2, out2 = run("--base", "HEAD", "--allow", "*.txt")
        results.append(("폴더·글롭 --allow 거부 → 사용법 오류", rc1 == 2 and rc2 == 2, (rc1, rc2), out1 + out2))
        reset()

        # 6) 이름변경: 허용한 새 경로로 옮겨도 원래 파일 삭제가 목록 밖이면 → FAIL(1)
        g("mv", "keep.txt", "c.txt")
        rc, out = run("--base", "HEAD", "--allow", "c.txt")
        results.append(("이름변경 원래 경로 삭제 → FAIL", rc == 1 and "keep.txt" in out, rc, out))
        reset()
    except Exception as e:
        print("scope_guard 자체 시험 ERROR — %s" % e)
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = 0
    for name, ok, rc, out in results:
        print("   %s  %s (exit %s)" % ("PASS" if ok else "FAIL", name, rc))
        if ok:
            passed += 1
        else:
            print("      ── 출력: %s" % out.strip().replace("\n", " | ")[:300])
    print("scope_guard 자체 시험 %s — %d/%d" % ("PASS" if passed == len(results) else "FAIL", passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
