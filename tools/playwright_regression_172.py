# -*- coding: utf-8 -*-
"""v4.5.172 영구 회귀 테스트 — 픽 잡기 '드드드드' 무한 진동 박멸.

[P0] v4.5.171: #tab-calls.scrolled 토글이 .hseg / .fav-route-row / .kr-live 를 display:none 하면
문서 높이가 순간 줄어 scrollTop 이 56px 밑으로 강제 되돌려지고 .scrolled 가 해제되며
초당 수십 번 무한 진동했습니다. v4.5.172에서 높이를 줄이는 토글을 제거했습니다.

이 스크립트는 Playwright(Chromium)로
  1) 카드 있는 화면(홈 기본 목록)
  2) 빈 결과 화면(예시 숨기기 → 실제 0건)
양쪽에서 위로 쓸어올린 뒤 2초 동안 #app-main.scrollTop 방향 반전(진동) 0건 ·
#tab-calls 의 .scrolled 클래스 토글 0건 · 후반 2초 scrollTop 변화 0건을 실측합니다.

실행:
    python3 tools/playwright_regression_172.py
    (선택) PICKRUN_BASE=http://127.0.0.1:5000 python3 tools/playwright_regression_172.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
# 이 개발 환경에만 있는 브라우저 시스템 라이브러리 경로(있을 때만 보탬)
for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

INIT = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickgo_route', JSON.stringify({ from: '김포 마전동', to: '김포 마전동' }));
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
})();
"""

JIT_START = r"""() => {
  const main = document.getElementById('app-main');
  const tab = document.getElementById('tab-calls');
  const rec = window.__jit172 = { toggles: 0, classMut: 0, samples: [] };
  let prevScrolled = /\bscrolled\b/.test(tab.className);
  rec.mo = new MutationObserver((ms) => {
    ms.forEach((m) => {
      if (m.attributeName === 'class' && m.target === tab) {
        const cur = /\bscrolled\b/.test(tab.className);
        if (cur !== prevScrolled) { rec.toggles++; prevScrolled = cur; }
        rec.classMut++;
      }
    });
  });
  rec.mo.observe(tab, { attributes: true, attributeFilter: ['class'] });
  rec.iv = setInterval(() => { rec.samples.push(Math.round(main.scrollTop * 10) / 10); }, 50);
  return { top: main.scrollTop, scrollH: main.scrollHeight, clientH: main.clientHeight };
}"""

JIT_STOP = r"""() => {
  const main = document.getElementById('app-main');
  const rec = window.__jit172;
  clearInterval(rec.iv); rec.mo.disconnect();
  const s = rec.samples;
  let dir = 0, rev = 0;
  for (let i = 1; i < s.length; i++) {
    const d = s[i] - s[i - 1];
    if (Math.abs(d) < 0.5) continue;
    const nd = d > 0 ? 1 : -1;
    if (dir && nd !== dir) rev++;
    dir = nd;
  }
  const tail = s.slice(-40);
  const tailChanges = tail.filter((v, i) => i > 0 && Math.abs(v - tail[i - 1]) >= 0.5).length;
  return { toggles: rec.toggles, classMut: rec.classMut, reversals: rev, samples: s.length,
           minTop: Math.min(...s), maxTop: Math.max(...s), endTop: main.scrollTop,
           tailChanges, tailMin: Math.min(...tail), tailMax: Math.max(...tail) };
}"""


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_health(base, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    return json.loads(r.read().decode())
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("server did not start: " + base)


def cdp_touch(client, typ, x, y):
    pts = [] if typ == "touchEnd" else [{"x": x, "y": y, "id": 1, "radiusX": 6, "radiusY": 6, "force": 1}]
    client.send("Input.dispatchTouchEvent", {"type": typ, "touchPoints": pts})


def cdp_swipe_up(client, x, y0, y1, steps=16, step_ms=16):
    cdp_touch(client, "touchStart", x, y0)
    for i in range(1, steps + 1):
        t = i / steps
        yy = y0 + (y1 - y0) * (1 - (1 - t) ** 1.4)
        client.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": round(yy, 1), "id": 1, "radiusX": 6, "radiusY": 6, "force": 1}]})
        time.sleep(step_ms / 1000.0)
    cdp_touch(client, "touchEnd", x, y1)


def measure(pg, ctx, vw, vh, require_scroll):
    init = pg.evaluate(JIT_START)
    client = ctx.new_cdp_session(pg)
    cdp_swipe_up(client, int(vw / 2), min(640, vh - 130), 120)
    pg.wait_for_timeout(1300)
    mid = pg.evaluate("() => document.getElementById('app-main').scrollTop")
    pg.wait_for_timeout(2000)
    res = pg.evaluate(JIT_STOP)
    ok = (res["toggles"] == 0 and res["reversals"] == 0 and res["tailChanges"] == 0
          and (not require_scroll or res["maxTop"] > 56))
    return ok, {"init": init, "midTop": mid, "res": res}


def main():
    base = os.environ.get("PICKRUN_BASE", "").strip()
    proc = None
    if not base:
        port = free_port()
        base = "http://127.0.0.1:%d" % port
        env = dict(os.environ)
        env.pop("SENTRY_DSN", None)  # 로컬 테스트 에러가 Sentry로 가지 않게 비웁니다
        env["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-jit172-")
        env["PORT"] = str(port)
        proc = subprocess.Popen([sys.executable, os.path.join(REPO, "app.py")], cwd=REPO, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        wait_health(base)
    fails = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            for label, empty, vw, vh, need_scroll in (("카드 화면 390×844", False, 390, 844, True), ("카드 화면 360×800", False, 360, 800, True),
                                         ("빈 결과 화면 390×844", True, 390, 844, False), ("빈 결과 화면 360×800", True, 360, 800, False),
                                         ("빈 결과 화면 360×640 (스크롤 가능)", True, 360, 640, True)):
                br = p.chromium.launch(headless=True, args=["--no-sandbox"])
                ctx = br.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=2, is_mobile=True,
                                     has_touch=True, locale="ko-KR", service_workers="block")
                ctx.add_init_script(INIT)
                pg = ctx.new_page()
                pg.goto(base + "/?review=1", wait_until="domcontentloaded", timeout=60000)
                pg.wait_for_timeout(2600)
                pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
                pg.wait_for_timeout(1500)
                if not empty:
                    try:
                        pg.wait_for_function("() => document.querySelectorAll('#call-list .call-card.v2').length >= 5", timeout=9000)
                    except Exception:
                        pass
                    pg.wait_for_timeout(1500)
                else:
                    pg.evaluate("() => { try { window.v594ToggleExamples(); } catch (e) {} }")
                    pg.wait_for_timeout(700)
                cards = pg.evaluate("() => document.querySelectorAll('#call-list .call-card.v2').length")
                good, detail = measure(pg, ctx, vw, vh, require_scroll=need_scroll)
                if empty and cards != 0:
                    good = False
                    detail["cards"] = cards
                print(("[PASS] " if good else "[FAIL] ") + label + " — " + json.dumps(detail, ensure_ascii=False))
                if not good:
                    fails.append(label)
                br.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
    print("=== regression 172: %d FAIL ===" % len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
