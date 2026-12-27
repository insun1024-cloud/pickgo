# -*- coding: utf-8 -*-
"""v4.5.179 — placeLabel() 스냅샷 20건 (도착지 이름 유실 '김포대로' 회귀 차단).

  · place_name > building_name > road_address_name(+번지) 우선순위
  · 저장 라벨 레지스트리(주소 → 장소 이름) 조회 + 상세주소 꼬리 허용
  · 등록 안 된 주소는 shortPlace() 폴백 · 동 이름만은 라벨로 저장하지 않음

실행: SENTRY_DSN="" python3 tools/test_placelabel_golden.py  (종료 코드 0 = 20/20 PASS)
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

REG = {
    "경기 김포시 김포대로 지하 710": "풍무역 김포골드라인",
    "경기 김포시 김포대로 1005": "풍무푸르지오 102동",
    "경기 김포시 사우중로 1": "김포시청",
    "경기 김포시 김포한강9로 76": "구래역 김포골드라인",
    "인천광역시 서구 검단로 100": "검단사거리역",
    "경기 김포시 풍무로 5": "풍무동 행정복지센터",
}

# (설명, 입력, 기대값) — 기대값이 "=shortPlace" 이면 shortPlace(입력) 와 같아야 함
CASES = [
    ("① place_name 최우선(객체)", {"place_name": "풍무역 김포골드라인", "road_address_name": "경기 김포시 김포대로 지하 710"}, "풍무역 김포골드라인"),
    ("② building_name 2순위", {"building_name": "풍무타워", "road_address_name": "경기 김포시 김포대로 100"}, "풍무타워"),
    ("③ road_address_name 3순위", {"road_address_name": "경기 김포시 김포대로 200"}, "경기 김포시 김포대로 200"),
    ("④ name 폴백", {"name": "김포시청"}, "김포시청"),
    ("⑤ 지하 710 → 풍무역 김포골드라인", "경기 김포시 김포대로 지하 710", "풍무역 김포골드라인"),
    ("⑥ 상세 꼬리 붙은 주소도 장소 이름", "경기 김포시 김포대로 지하 710 3층", "풍무역 김포골드라인"),
    ("⑦ 아파트 동·호 꼬리", "경기 김포시 김포대로 1005 102동 301호", "풍무푸르지오 102동"),
    ("⑧ 시청", "경기 김포시 사우중로 1", "김포시청"),
    ("⑨ 구래역", "경기 김포시 김포한강9로 76", "구래역 김포골드라인"),
    ("⑩ 검단사거리역", "인천광역시 서구 검단로 100", "검단사거리역"),
    ("⑪ 행정복지센터", "경기 김포시 풍무로 5", "풍무동 행정복지센터"),
    ("⑫ 빈 문자열", "", ""),
    ("⑬ null", None, ""),
    ("⑭ 동 이름은 그대로", "풍무동", "풍무동"),
    ("⑮ 미등록 주소 = shortPlace 폴백", "경기 김포시 하성면 마곡리 123", "=shortPlace"),
    ("⑯ 미등록 도로명 = shortPlace 폴백", "서울특별시 강남구 테헤란로 152", "=shortPlace"),
    ("⑰ 현재 위치 = shortPlace 폴백", "현재 위치", "=shortPlace"),
    ("⑱ '2번 출구'가 붙어 저장된 주소도 장소 이름", "경기 김포시 김포대로 지하 710 2번 출구", "풍무역 김포골드라인"),
    ("⑲ 새로 배운 라벨 즉시 반영", {"__remember": ["경기 김포시 김포대로 330", "풍무역 김포골드라인 2번 출구"], "__then": "경기 김포시 김포대로 330"}, "풍무역 김포골드라인 2번 출구"),
    ("⑳ 동 이름만은 라벨로 저장하지 않음", {"__remember": ["경기 김포시 구래동", "구래동"], "__then": "경기 김포시 구래동"}, "=shortPlace"),
]

INIT = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
    localStorage.removeItem('pickrun_place_labels_v179');
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
})();
"""


def start_server():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr179pl-")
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
    proc, base = start_server()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script(INIT)
            pg = ctx.new_page()
            pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(2400)
            pg.evaluate("(reg) => { Object.keys(reg).forEach(function (k) { window.prRememberPlaceLabel(k, reg[k]); }); }", REG)
            got = pg.evaluate("""(cases) => {
              return cases.map(function (c) {
                var inp = c[1];
                if (inp && typeof inp === 'object') {
                  if (inp.__remember) { window.prRememberPlaceLabel(inp.__remember[0], inp.__remember[1]); inp = inp.__then; }
                  else inp = Object.assign({}, inp);
                }
                var out = window.placeLabel(inp);
                var sp = (typeof inp === 'string') ? window.shortPlace(inp) : null;
                return { out: String(out == null ? '' : out), sp: sp == null ? null : String(sp) };
              });
            }""", [[c[0], c[1]] for c in CASES])
            for i, ((desc, inp, exp), g) in enumerate(zip(CASES, got)):
                want = g["sp"] if exp == "=shortPlace" else exp
                ok = (g["out"] == want) and not (exp != "=shortPlace" and g["out"] == "김포대로")
                print(("  [PASS] " if ok else "  [FAIL] ") + "%02d %s — '%s' (기대 '%s')" % (i + 1, desc, g["out"], want))
                if not ok:
                    fails.append("%02d %s" % (i + 1, desc))
            b.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
    print("\nplaceLabel 스냅샷: %d/%d PASS" % (len(CASES) - len(fails), len(CASES)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
