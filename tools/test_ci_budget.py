#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""픽런 CI 다이어트 래칫 (대기업 버그 차단 3종 · $0)

`.ci-budget.json` 에 적힌 숫자 상한선과 지금 저장소를 재어 비교합니다.
  · 지표가 1개라도 예산을 넘으면 FAIL(exit 1).
  · 예산보다 줄었으면 PASS — "내릴 수 있음" 안내만 하고 .ci-budget.json 은 건드리지 않습니다.
  · 검사 대상 활성 JS/CSS 는 `templates/index.html` 이 실제로 불러오는 `static/app.v*.js` ·
    `static/app.v*.css` 를 자동으로 찾습니다(심볼릭 링크 중복은 realpath 로 1개만 셉니다).
  · 활성 JS/CSS 가 바닥선(100KB) 미만이면 빈 껍데기(stub) 의심으로 FAIL.

사용:
  python3 tools/test_ci_budget.py            # 현재 값 vs 예산 → PASS/FAIL
  python3 tools/test_ci_budget.py --measure  # 현재 측정값만 JSON 으로 출력
  python3 tools/test_ci_budget.py --json     # 결과를 JSON 으로 출력

종료 코드: 0 = 예산 이하(통과) · 1 = 예산 초과/바닥선 미달/활성 파일 누락 · 2 = 설정·사용법 오류
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUDGET_PATH = os.path.join(ROOT, ".ci-budget.json")
INDEX_PATH = os.path.join(ROOT, "templates", "index.html")

ASSET_RE = re.compile(r"static/(app\.v[A-Za-z0-9._-]+\.(?:js|css))")
IMPORTANT_RE = re.compile(r"!important\b")
SETINTERVAL_RE = re.compile(r"\bsetInterval\s*\(")

METRIC_ORDER = [
    "css_important",
    "js_setinterval_calls",
    "app_py_lines",
    "js_bytes",
    "css_bytes",
    "app_py_bytes",
]


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def active_assets():
    """templates/index.html 이 실제로 불러오는 활성 JS·CSS (realpath 중복 제거)."""
    if not os.path.exists(INDEX_PATH):
        raise FileNotFoundError("templates/index.html 이 없어요")
    with open(INDEX_PATH, encoding="utf-8", errors="replace") as f:
        html = f.read()
    js, css, seen = [], [], set()
    for name in ASSET_RE.findall(html):
        full = os.path.join(ROOT, "static", name)
        if not os.path.exists(full):
            raise FileNotFoundError("index.html 이 부르는 static/%s 파일이 없어요" % name)
        real = os.path.realpath(full)
        if real in seen:
            continue
        seen.add(real)
        (js if name.endswith(".js") else css).append(full)
    if not js or not css:
        # 안전망: index.html 에서 못 찾으면 static/app.v*.js·css 중 가장 최근 파일을 기준으로 한다.
        for pat, bucket in (("static/app.v*.js", js), ("static/app.v*.css", css)):
            cands = [p for p in glob.glob(os.path.join(ROOT, pat)) if not os.path.islink(p)]
            if cands:
                bucket.append(max(cands, key=os.path.getmtime))
    if not js or not css:
        raise FileNotFoundError("활성 JS/CSS 를 찾지 못했어요 (templates/index.html · static/app.v*)")
    return sorted(js), sorted(css)


def _count(path, pattern):
    with open(path, encoding="utf-8", errors="replace") as f:
        return len(pattern.findall(f.read()))


def measure():
    js_files, css_files = active_assets()
    app_py = os.path.join(ROOT, "app.py")
    if not os.path.exists(app_py):
        raise FileNotFoundError("app.py 가 없어요")
    with open(app_py, encoding="utf-8", errors="replace") as f:
        app_lines = len(f.read().splitlines())
    return {
        "js_files": [_rel(p) for p in js_files],
        "css_files": [_rel(p) for p in css_files],
        "metrics": {
            "css_important": sum(_count(p, IMPORTANT_RE) for p in css_files),
            "js_setinterval_calls": sum(_count(p, SETINTERVAL_RE) for p in js_files),
            "app_py_lines": app_lines,
            "js_bytes": sum(os.path.getsize(p) for p in js_files),
            "css_bytes": sum(os.path.getsize(p) for p in css_files),
            "app_py_bytes": os.path.getsize(app_py),
        },
    }


def load_budget():
    with open(BUDGET_PATH, encoding="utf-8") as f:
        return json.load(f)


def _fmt(n):
    return "{:,}".format(n)


def main(argv):
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__)
        return 0
    unknown = [a for a in argv if a not in ("--measure", "--json")]
    if unknown:
        print("사용법 오류: 알 수 없는 인자 %s" % " ".join(unknown))
        print("  python3 tools/test_ci_budget.py [--measure] [--json]")
        return 2

    try:
        cur = measure()
    except Exception as e:
        print("CI 예산 FAIL — 측정 실패: %s" % e)
        return 1

    if "--measure" in argv:
        out = dict(cur["metrics"])
        out["_active"] = {"js": cur["js_files"], "css": cur["css_files"]}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    try:
        budget = load_budget()
    except FileNotFoundError:
        print("CI 예산 FAIL — .ci-budget.json 이 없어요")
        return 2
    except Exception as e:
        print("CI 예산 FAIL — .ci-budget.json 을 읽지 못했어요: %s" % e)
        return 2

    want = budget.get("metrics")
    if not isinstance(want, dict) or not want:
        print("CI 예산 FAIL — .ci-budget.json 에 metrics 가 없어요")
        return 2
    missing = [k for k in want if k not in cur["metrics"]]
    if missing:
        print("CI 예산 FAIL — .ci-budget.json 에 모르는 지표가 있어요: %s" % ", ".join(missing))
        return 2

    floors = budget.get("floors") or {}
    over, lowered, floor_bad = [], [], []
    for key, limit in want.items():
        now = cur["metrics"][key]
        if now > limit:
            over.append((key, now, limit, now - limit))
        elif now < limit:
            lowered.append((key, now, limit, limit - now))
    for key, floor in floors.items():
        mkey = key.replace("_min_", "_")
        if mkey in cur["metrics"] and cur["metrics"][mkey] < floor:
            floor_bad.append((mkey, cur["metrics"][mkey], floor))

    result = {
        "ok": not over and not floor_bad,
        "active": {"js": cur["js_files"], "css": cur["css_files"]},
        "metrics": {k: {"now": cur["metrics"][k], "limit": want[k]} for k in want},
        "over": [{"metric": k, "now": n, "limit": l, "diff": d} for k, n, l, d in over],
        "lowered": [{"metric": k, "now": n, "limit": l, "room": d} for k, n, l, d in lowered],
        "floor_bad": [{"metric": k, "now": n, "floor": f} for k, n, f in floor_bad],
        "locked": {"version": budget.get("locked_version"), "commit": budget.get("locked_commit")},
    }
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1

    lock_ver = budget.get("locked_version") or "?"
    lock_sha = (budget.get("locked_commit") or "")[:7]
    print("── [CI 다이어트 래칫] 기준 v%s (%s) · 활성 JS %s · CSS %s" % (
        lock_ver, lock_sha or "-", ", ".join(cur["js_files"]), ", ".join(cur["css_files"])))
    print("   %-22s %12s %12s %10s" % ("지표", "현재", "예산", "증감"))
    for key in METRIC_ORDER + [k for k in want if k not in METRIC_ORDER]:
        if key not in want:
            continue
        now, limit = cur["metrics"][key], want[key]
        diff = now - limit
        mark = "✗" if diff > 0 else ("▼" if diff < 0 else " ")
        print("   %s %-20s %12s %12s %10s" % (
            mark, key, _fmt(now), _fmt(limit), ("%+d" % diff) if diff else "0"))
    if cur["metrics"].get("js_bytes") is not None:
        print("   · 크기: JS %s바이트(%.1fKB) · CSS %s바이트(%.1fKB) · app.py %s줄(%s바이트)" % (
            _fmt(cur["metrics"]["js_bytes"]), cur["metrics"]["js_bytes"] / 1024.0,
            _fmt(cur["metrics"]["css_bytes"]), cur["metrics"]["css_bytes"] / 1024.0,
            _fmt(cur["metrics"]["app_py_lines"]), _fmt(cur["metrics"]["app_py_bytes"])))

    if floor_bad:
        print("CI 예산 FAIL — 바닥선 미달 %d개 (빈 껍데기 stub 의심):" % len(floor_bad))
        for k, n, f in floor_bad:
            print("   ✗ %s %s < 바닥선 %s" % (k, _fmt(n), _fmt(f)))
        return 1
    if over:
        print("CI 예산 FAIL — 예산 초과 %d개:" % len(over))
        for k, n, l, d in over:
            print("   ✗ %s %s > %s (+%s)" % (k, _fmt(n), _fmt(l), _fmt(d)))
        print("   → 덧댄 양을 줄이거나(새 기능은 static/modules/ 분리) 승인받은 판에서만 .ci-budget.json 을 갱신하세요.")
        print("   → 이번 지시의 허용 파일에 .ci-budget.json 이 없다면 예산을 건드리지 않은 채 코드부터 줄여야 합니다.")
        return 1

    print("CI 예산 PASS — 지표 %d개 모두 예산 이하 (늘어난 것 0개)" % len(want))
    if lowered:
        print("   ▼ 예산보다 줄어든 지표 %d개: %s" % (
            len(lowered), ", ".join("%s(-%s)" % (k, _fmt(d)) for k, _, _, d in lowered)))
        print("   → .ci-budget.json 은 자동으로 바꾸지 않습니다. 승인받은 판에서만 내려 잠급니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
