#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""픽런 화면 스냅샷 비교(v4.5.183) — 무료 시각 회귀 도구 (Playwright + Pillow).

핵심 기준 화면 5장을 tests/snapshots/<name>.png 에 기준선으로 저장하고
바뀐 화면을 픽셀 단위로 비교합니다. 유료 SaaS·외부 서비스 0.

  이름              화면
  home              홈(픽 잡기) — 주소바 + 픽 카드 목록 (검수 ?review=1)
  home_clean        비로그인 첫 화면 — 전폭 히어로 · 경로 카드 · 빈 상태 (v4.5.199 추가)
  map_1line         지도 1줄 필터 — [이동수단 ▾] + 반경 5칸(200m·300m·500m·1km·2km)
  search_hl         주소 검색 결과 — 검색어 하이라이트(.pr-q-hl)
  request_step1     픽 올리기 1단계 — 2단 정렬 요금표 · 1px 줄 목록 (v4.5.199 추가)
  request_step3     픽 올리기 3단계 — 하드캡 동의 · 050 안심통화 · 예상 소요 시간
  my_info           내 정보 — 안내 4칸 · 사업자 정보 · 버전 표기 (v4.5.199 추가)
  giftpick          기프트픽 — 3장 흰 카드(사진·쿠폰 / 쿠폰 종류 / 실물 상태)

실행:
  python3 tools/snapshot_diff.py               # 기준선과 비교 (다르면 exit 1)
  python3 tools/snapshot_diff.py --update      # 기준선 새로 저장
  PICKRUN_BASE=http://127.0.0.1:5000 python3 tools/snapshot_diff.py
  (PICKRUN_BASE 가 없으면 임시 DATA_DIR·임의 포트로 로컬 app.py 를 스스로 띄웁니다 · SENTRY_DSN="" 격리)

비교 규칙:
  · 390×844 · device_scale_factor=2 · 애니메이션/커서 숨김 · 같은 시드(?review=1)
  · 채널당 ±TOL(기본 12) 이하 차이는 무시, 달라진 픽셀 비율이 MAX_RATIO(기본 0.35%) 초과면 FAIL
  · diff 이미지: tests/snapshots/diff/<name>_diff.png (빨간 픽셀 = 달라진 곳)
"""
import io
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP_DIR = os.path.join(HERE, "tests", "snapshots")
DIFF_DIR = os.path.join(SNAP_DIR, "diff")
TOL = int(os.environ.get("SNAPSHOT_TOL", "12"))
MAX_RATIO = float(os.environ.get("SNAPSHOT_MAX_RATIO", "0.0035"))

INIT_JS = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
    localStorage.setItem('pickgo_route', JSON.stringify({ from: '김포 마전동', to: '인천 검단동' }));
    localStorage.setItem('pr_my_dongs_v1', JSON.stringify({ v: 1, active: 1, items: [{ name: '마전동', addr: '경기 김포시 마전동', lat: 37.5981, lng: 126.6665 }, { name: '사우동', addr: '경기 김포시 사우동', lat: 37.62, lng: 126.72 }] }));
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
})();
"""

SETTLE_CSS = """
*, *::before, *::after { animation: none !important; transition: none !important; caret-color: transparent !important; }
html { scroll-behavior: auto !important; }
"""


def start_server():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr183-snap-")
    env["PORT"] = str(port)
    env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=HERE, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(80):
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    return proc, base
        except Exception:
            time.sleep(0.4)
    proc.kill()
    raise RuntimeError("스냅샷용 로컬 서버를 띄우지 못했어요")


def hide_js(selectors):
    """동적 영역 숨김(기준선 흔들림 방지) — 자리(레이아웃)는 그대로 둠."""
    return "() => { %s }" % "".join(
        "document.querySelectorAll(%r).forEach(function(e){ e.style.visibility='hidden'; });" % sel
        for sel in selectors)


SHOTS = [
    {
        "name": "home",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 1200),
            ("js", hide_js([".cc-whenchip", "#kr-one-from", "#kr-one-to", "#my-areas"])),
            ("wait", 200),
        ],
    },
    {
        "name": "home_clean",
        "steps": [
            ("goto", "/"),
            ("wait", 2800),
            ("wait", 500),
        ],
    },
    {
        "name": "map_1line",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 800),
            ("js", "() => { try { switchTab('map'); } catch (e) {} }"),
            ("wait", 2600),
            ("js", hide_js(["#tab-map .kk-map", "#tab-map #leaflet-map", "#tab-map #v85-map-card", "#m46-near-n", "#m46-route-n", "#map-see-n"])),
            ("wait", 300),
        ],
    },
    {
        "name": "search_hl",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 700),
            ("js", "() => { try { openAddrFull('rto'); } catch (e) {} }"),
            ("wait", 900),
            ("js", "() => { var q = document.getElementById('af75-q'); if (q) { q.value = '마전'; q.dispatchEvent(new Event('input', { bubbles: true })); } try { if (typeof af75Input === 'function') af75Input('마전'); } catch (e) {} }"),
            ("wait", 1500),
            ("js", hide_js([".pr-rec-date", ".af75-meta182 .pr-meta-dist"])),
            ("wait", 250),
        ],
    },
    {
        "name": "request_step1",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 700),
            ("js", "() => { try { switchTab('request'); } catch (e) {} }"),
            ("wait", 1500),
            ("js", hide_js([".v180-draft-note"])),
            ("wait", 300),
        ],
    },
    {
        "name": "my_info",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 700),
            ("js", "() => { try { switchTab('mypickgo'); } catch (e) {} }"),
            ("wait", 1200),
        ],
    },
    {
        "name": "request_step3",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 700),
            ("js", "() => { try { switchTab('request'); } catch (e) {} }"),
            ("wait", 700),
            ("js", "() => { var f = document.getElementById('req-from'); var t = document.getElementById('req-to'); var i = document.getElementById('req-item'); if (f) f.value = '김포 마전동'; if (t) t.value = '인천 검단동'; if (i) i.value = '서류 봉투'; try { updatePriceGuide(); } catch (e) {} }"),
            ("wait", 500),
            ("js", "() => { try { w79GoStep(2); } catch (e) {} }"),
            ("wait", 900),
            ("js", "() => { try { w79GoStep(3); } catch (e) {} }"),
            ("wait", 1200),
        ],
    },
    {
        "name": "giftpick",
        "steps": [
            ("goto", "/?review=1"),
            ("wait_fn", "() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", 9000),
            ("wait", 700),
            ("js", "() => { try { switchTab('calls'); } catch (e) {} }"),
            ("wait", 500),
            ("js", "() => { try { openGiftpick(); } catch (e) {} }"),
            ("wait", 1000),
            ("js", hide_js(["#gp172-coupon-done"])),
            ("wait", 250),
        ],
    },
]


def run_shot(pg, base, shot):
    for st in shot["steps"]:
        kind = st[0]
        if kind == "goto":
            pg.goto(base + st[1], wait_until="domcontentloaded", timeout=60000)
            pg.add_style_tag(content=SETTLE_CSS)
        elif kind == "wait_fn":
            try:
                pg.wait_for_function(st[1], timeout=st[2])
            except Exception:
                pass
        elif kind == "wait":
            pg.wait_for_timeout(st[1])
        elif kind == "js":
            pg.evaluate(st[1])
    return pg.screenshot(type="png")


def compare(expected_path, actual_bytes, diff_path):
    from PIL import Image, ImageChops
    exp = Image.open(expected_path).convert("RGB")
    act = Image.open(io.BytesIO(actual_bytes)).convert("RGB")
    if exp.size != act.size:
        return False, {"error": "size-mismatch", "expected": exp.size, "actual": act.size}, None
    diff = ImageChops.difference(exp, act)
    # 채널별 차이가 TOL 초과인 픽셀만 '달라진 픽셀'로 셈
    r, g, b = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(r.point(lambda v: 255 if v > TOL else 0),
                                                  g.point(lambda v: 255 if v > TOL else 0)),
                              b.point(lambda v: 255 if v > TOL else 0))
    changed = sum(1 for px in mask.getdata() if px)
    total = exp.size[0] * exp.size[1]
    ratio = changed / float(total) if total else 0.0
    # diff 이미지(빨간 = 달라진 곳) 저장
    red = Image.new("RGB", exp.size, (255, 0, 0))
    vis = Image.composite(red, Image.blend(exp, act, 0.35), mask)
    os.makedirs(os.path.dirname(diff_path), exist_ok=True)
    vis.save(diff_path)
    ok = ratio <= MAX_RATIO
    return ok, {"changed_px": changed, "total_px": total, "ratio": round(ratio, 5), "max_ratio": MAX_RATIO, "tol": TOL}, vis.size if not ok else None


def main():
    update = "--update" in sys.argv[1:]
    from PIL import Image  # noqa: F401
    from playwright.sync_api import sync_playwright

    os.makedirs(SNAP_DIR, exist_ok=True)
    proc = None
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    if not base:
        proc, base = start_server()
    print("스냅샷 비교 — base=%s · mode=%s · tol=%d · max_ratio=%.2f%%"
          % (base, "UPDATE" if update else "COMPARE", TOL, MAX_RATIO * 100), flush=True)
    fails = 0
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctxb = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                 locale="ko-KR", device_scale_factor=2, reduced_motion="reduce",
                                 service_workers="block")
            ctxb.add_init_script(INIT_JS)
            for shot in SHOTS:
                name = shot["name"]
                pg = ctxb.new_page()
                try:
                    actual = run_shot(pg, base, shot)
                finally:
                    pg.close()
                exp_path = os.path.join(SNAP_DIR, name + ".png")
                if update or not os.path.exists(exp_path):
                    with open(exp_path, "wb") as f:
                        f.write(actual)
                    tag = "기준선 저장" if update else "기준선 없음 → 새로 저장"
                    print("  [%s] %s — %s (%dB)" % ("SAVE" if update else "NEW", name, tag, len(actual)), flush=True)
                    continue
                diff_path = os.path.join(DIFF_DIR, name + "_diff.png")
                ok, info, _ = compare(exp_path, actual, diff_path)
                if ok:
                    print("  [PASS] %-14s 달라진 픽셀 %d/%d (%.3f%% ≤ %.2f%%)"
                          % (name, info["changed_px"], info["total_px"], info["ratio"] * 100, MAX_RATIO * 100), flush=True)
                else:
                    fails += 1
                    print("  [FAIL] %-14s 달라진 픽셀 %d/%d (%.3f%% > %.2f%%) · diff=%s · %s"
                          % (name, info.get("changed_px", 0), info.get("total_px", 0),
                             info.get("ratio", 0) * 100, MAX_RATIO * 100, diff_path, info), flush=True)
            b.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except Exception:
                proc.kill()
    print("\n스냅샷 비교: %d장 · FAIL %d장 → %s" % (len(SHOTS), fails, "PASS" if fails == 0 else "FAIL"))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
