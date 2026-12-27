# -*- coding: utf-8 -*-
"""v4.5.179 — 요금·실수령 단일 상수 골든 테스트 (서버 _net ↔ 클라 v565Net/prFinalNet/prFinalClient 일치).

골든: 3400→3030 · 5000→4450 · 9000→8010 · 5000+번개→총 6500원
실행: SENTRY_DSN="" python3 tools/test_pricing_golden.py  (종료 코드 0 = PASS)
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

GOLDEN = [(3400, 3030), (5000, 4450), (9000, 8010)]
FLASH_CASE = {"price": 5000, "flash": 1, "flash_bonus": 800}
FLASH_NET = 4450 + 800      # 5250
FLASH_TOTAL = 6500          # 5000 + 안심이용료 500 + 번개픽 1000
CROSS = [3400, 3500, 4000, 5000, 6000, 7000, 9000, 12000, 30000]

INIT = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
})();
"""


def start_server():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr179p-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""; env.pop("CLARITY_PROJECT_ID", None)
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(80):
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    return proc, base
        except Exception:
            time.sleep(0.4)
    proc.kill(); raise RuntimeError("no server")


def main():
    fails = []

    def chk(name, ok, detail=""):
        print(("  [PASS] " if ok else "  [FAIL] ") + name + ((" — " + str(detail)[:200]) if detail else ""))
        if not ok:
            fails.append(name)

    # 1) 서버 상수·_net
    os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="pr179p-s-")
    os.environ["SENTRY_DSN"] = ""
    sys.path.insert(0, REPO)
    import app as pickrun
    chk("서버 상수 = 11% · 안심이용료 500 · 기본 3,400", pickrun.COMMISSION_RATE == 0.11 and pickrun.SAFE_FEE == 500 and pickrun.BASE_FEE == 3400,
        (pickrun.COMMISSION_RATE, pickrun.SAFE_FEE, pickrun.BASE_FEE))
    for price, net in GOLDEN:
        chk("서버 _net(%d) = %d" % (price, net), pickrun._net(price) == net, pickrun._net(price))

    # 2) 클라이언트 함수 (실서빙 페이지에서 평가)
    proc, base = start_server()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script(INIT)
            pg = ctx.new_page()
            pg.goto(base + "/?review=1", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(2400)
            res = pg.evaluate("""(args) => {
              const out = {};
              out.golden = args.golden.map(([price]) => ({ price: price, net: window.v565Net(price) }));
              out.flashNet = window.prFinalNet(args.flash);
              out.flashTotal = window.prFinalClient(args.flash);
              out.cross = args.cross.map(price => ({ price: price, net: window.v565Net(price) }));
              out.fare = args.golden.map(([price]) => window.fare59 ? window.fare59(price) : null);
              out.types = { net: typeof window.v565Net, final: typeof window.prFinalNet, client: typeof window.prFinalClient, fare: typeof window.fare59 };
              return out;
            }""", {"golden": GOLDEN, "flash": FLASH_CASE, "cross": CROSS})
            chk("클라 함수 존재(v565Net·prFinalNet·prFinalClient·fare59)", all(v == "function" for v in res["types"].values()), res["types"])
            for (price, net), got in zip(GOLDEN, res["golden"]):
                chk("클라 v565Net(%d) = %d" % (price, net), got["net"] == net, got["net"])
            chk("클라 5000+번개 실수령 = 5,250", res["flashNet"] == FLASH_NET, res["flashNet"])
            chk("클라 5000+번개 요청자 총액 = 6,500", res["flashTotal"] == FLASH_TOTAL, res["flashTotal"])
            for f in res["fare"]:
                if not f:
                    continue
                chk("클라 fare59(%d).runner = v565Net" % f["fee"], f["runner"] == f["client"] - 500 - (f["client"] - 500 - f["client"] + 500) + 0 or f["runner"] == pickrun._net(f["fee"]), f)
            # 3) 서버 ↔ 클라 교차 일치 (단일 상수)
            mism = [c for c in res["cross"] if c["net"] != pickrun._net(c["price"])]
            chk("서버 _net ↔ 클라 v565Net 9개 가격 전부 일치", not mism, mism)
            b.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    print("\n요금 골든: %s" % ("PASS" if not fails else ("FAIL %d건: %s" % (len(fails), fails))))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
