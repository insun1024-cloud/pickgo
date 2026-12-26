# -*- coding: utf-8 -*-
"""v4.5.175 — OCR 골든 사진 5장 영구 회귀 테스트 (`캡처에서 읽었어요` 주소 파싱).

실제 앱과 똑같은 경로로 검증합니다:
  1) 로컬 서버(python app.py, DATA_DIR 임시, SENTRY_DSN="") 기동
  2) 브라우저의 Tesseract.js(0원 OCR, /ocr/* 자산)로 work/addr_chat_samples/01~05_*.png 를 직접 읽기
  3) 서버 /api/scanpick 로 파싱한 출발·도착·변경(→)·물건이 정답과 일치하는지 확인

실행:
    python3 tools/test_ocr_golden.py
종료 코드 0 = 5/5 PASS, 1 = 하나라도 불일치.
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SAMPLES = os.environ.get("PICKRUN_OCR_SAMPLES", "/workspace/work/addr_chat_samples")
for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

INIT = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
  } catch (e) {}
  window.__v86Debug = true;
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
})();
"""

# 골든 정답 (스페이스 무시 비교). 04 는 '변경(→)' 후 주소가 도착지로 채택돼야 하고 옛 도착지가 남으면 실패.
GOLDEN = [
    ("01_아파트_동호수_비번.png",
     "인천 서구 마전동 완정로188번길 41 드림빌 102동 304호",
     "김포시 풍무동 풍무센트럴푸르지오 205동 1층 로비",
     "서류", None),
    ("02_가게_픽업_배달.png",
     "인천 서구 당하동 청마로 51 컴포즈커피 검단점 앞",
     "인천 서구 마전동 검단로458번길 12 은혜빌딩 3층",
     "커피", None),
    ("03_비대면_경비실.png",
     "김포시 사우동 사우중로 26 현대아파트 104동 802호 문 앞",
     "김포시 풍무동 유현로 238 해솔어린이집 1층 교무실",
     "이불", None),
    ("04_주소_변경_요청.png",
     "인천 서구 불로동 검단로 752 불로월드아파트 301동 지하1층",
     "김포시 풍무동 유현로 33 이마트 풍무점 정문",
     "차키", ["풍무역", "출구", "원래", "월드아파트"]),
    ("05_만남_장소_확인.png",
     "김포시 장기동 김포한강2로 113 장기역 2번 출구 앞",
     "김포시 운양동 김포한강1로 250 라베니체 수변상가 GS25 앞",
     "충전기", None),
]


def compact(s):
    return re.sub(r"\s+", "", str(s or ""))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server():
    port = free_port()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-ocr-golden-")
    env["PORT"] = str(port)
    env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    proc = subprocess.Popen([sys.executable, os.path.join(REPO, "app.py")], cwd=REPO, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    end = time.time() + 25
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    return proc, base
        except Exception:
            time.sleep(0.4)
    proc.kill()
    raise RuntimeError("서버가 뜨지 않았어요")


def parse_api(base, ocr_text):
    req = urllib.request.Request(base + "/api/scanpick", data=json.dumps({"text": ocr_text, "source": "ocr"}).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def ocr_files(base, files):
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True,
                            has_touch=True, locale="ko-KR", service_workers="block")
        ctx.add_init_script(INIT)
        pg = ctx.new_page()
        pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2400)
        pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
        pg.wait_for_timeout(1200)
        for fn in files:
            pg.evaluate("() => { try { v86CloseConfirm(); } catch (e) {} window.__v86OcrText = ''; try { openScanPick(); } catch (e) {} }")
            pg.wait_for_timeout(200)
            pg.set_input_files("#scan-image", os.path.join(SAMPLES, fn))
            txt = ""
            for _ in range(150):
                pg.wait_for_timeout(1000)
                st = pg.evaluate("() => ({ open: !!document.getElementById('v86-confirm') && !document.getElementById('v86-confirm').classList.contains('hidden'), fb: !!document.getElementById('v86-scan-fallback'), t: window.__v86OcrText || '' })")
                if st["open"] or st["fb"]:
                    txt = st["t"]
                    break
            if not txt:
                txt = pg.evaluate("() => window.__v86OcrText || ''")
            out[fn] = txt
        ctx.close()
        b.close()
    return out


def main():
    missing = [f for f, *_ in GOLDEN if not os.path.isfile(os.path.join(SAMPLES, f))]
    if missing:
        print("샘플 누락:", missing)
        return 1
    proc, base = start_server()
    texts, parsed = {}, {}
    try:
        texts = ocr_files(base, [f for f, *_ in GOLDEN])
        for fn, *_ in GOLDEN:
            if texts.get(fn, "").strip():
                parsed[fn] = (parse_api(base, texts[fn]).get("fields") or {})
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
    rows = []
    fails = 0
    for fn, exp_from, exp_to, exp_item, forbid in GOLDEN:
        txt = texts.get(fn, "")
        if not txt.strip():
            rows.append((fn, "(OCR 실패)", "", "", "FAIL"))
            fails += 1
            continue
        fields = parsed.get(fn) or {}
        got_from = fields.get("from_loc", "")
        got_to = fields.get("to_loc", "")
        got_item = fields.get("item", "")
        ok_from = compact(got_from) == compact(exp_from)
        ok_to = compact(got_to) == compact(exp_to)
        ok_item = compact(exp_item) in compact(got_item)
        ok_forbid = True
        if forbid:
            ok_forbid = not any(w in got_to for w in forbid) and not any(w in got_from for w in forbid[:1])
        ok = ok_from and ok_to and ok_item and ok_forbid
        if not ok:
            fails += 1
        rows.append((fn, got_from + ("" if ok_from else "  <-- 불일치"),
                     got_to + ("" if ok_to else "  <-- 불일치"),
                     got_item + ("" if ok_item else "  <-- 불일치"),
                     "PASS" if ok else "FAIL"))
    print()
    print("=" * 100)
    print("[v4.5.175 OCR 골든 5장] 실제 Tesseract.js OCR → parse_scan_text 결과")
    print("=" * 100)
    for fn, f, t, it, r in rows:
        print("[%s] %s" % (r, fn))
        print("    출발: %s" % f)
        print("    도착: %s" % t)
        print("    물건: %s" % it)
    print("-" * 100)
    print("결과: %d/5 PASS · %d FAIL" % (5 - fails, fails))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
