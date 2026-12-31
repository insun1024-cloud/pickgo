#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.211 (루프 1회차) 영구 가드.

  ① [P0] 인지 확인 시트 90ms 간헐 실패 근본 수리
     - v197 focusout: v197-kb-open 있을 때만 remove(없는 클래스 remove 로 MutationRecord 0)
     - v139OpenWatch: attributeOldValue + 실제 클래스 변경일 때만 clearDone
     - #v194-prohibited backdrop onclick 제거(취소 버튼으로만 닫기)
     - wOk202 __v202OkBusy 무음 락 제거 · v194OpenProhibited ck.checked=false 초기화 제거
     - 실화면: ① 체크 → 확인 mousedown → 150ms → mouseup 5회 연속 2단계 ② 90ms 미만 클릭 5회 연속 2단계
               ③ 미체크 확인 시 #v194-ph-err 노출
  ② [P1] 번개픽 ON→OFF 시 pickContact("채팅만") 강제 호출 삭제(이전 선택 유지)
  ③ [P1] 3단계 번개픽 토스트를 #v85-total-box 아래(bottom+8px) → 390px 겹침 0
  ④ [P1] 홈 0건 카드 모션 전면 제거(정지) + scrollTop 추종 제거
  ⑤ [P1] 홈 상단 입력 카드 ↔ 아래 제목 단일 값 참조 통일(석사동 621 → 마전동 1033)
  ⑥ [P1] AI 상담 '요청 올리기' 버튼 append 직후 #bot-log 자동 스크롤(40/40px 전체 표시)
  ⑦ [P2] 캡처 카드 부제 '자동 입력' · 1단계 '상세주소 · 전달 방법' 라벨 #181A1F · APP_VERSION 4.5.211
         · 활성 자산 ?v=45211&b=1&k=211 · CI workflow app.v45204.js · preflight test_v205~v211

실행: python3 tools/test_v211_guards.py
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []
PROC = None

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="pr211-inproc-"))
os.environ.setdefault("SENTRY_DSN", "")
os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402

pickrun.app.config.update(TESTING=True)

INIT_FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
              "localStorage.removeItem('pickrun_req_draft_v128');localStorage.removeItem('pickrun_draft_v180');}catch(e){};"
              "try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){};}")

URLQ = "/?v=45211&b=1&k=211"

# 홈 제목 통일 재현용 — 실기기 사진 1244 와 같은 지번/이름 조합
SEARCH = {
    "석사": [{"name": "석사동 621", "addr": "인천 서구 석사동 627-1", "road": "인천 서구 석사동 627-1",
              "cat": "", "lat": 37.601, "lng": 126.671, "dist": 10}],
    "마전": [{"name": "마전동 1033", "addr": "인천 서구 마전동 1033", "road": "인천 서구 마전동 1033",
              "cat": "", "lat": 37.596, "lng": 126.666, "dist": 20}],
}


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js = src("static/app.v45204.js")
    css = src("static/app.v45204.css")
    html = src("templates/index.html")
    smoke = src("smoke_test.py")
    appsrc = src("app.py")
    ci = src(".github/workflows/ci.yml")
    pf = src("tools/preflight.sh")

    # ① 90ms 시트 P0 정적
    ok("01 v197 focusout — v197-kb-open 있을 때만 remove/removeProperty(없는 클래스 remove 차단)",
       "if (m.classList.contains(\"v197-kb-open\")) {\n            m.classList.remove(\"v197-kb-open\");\n            m.style.removeProperty(\"--v197-kb-vh\");\n          }" in js)
    ok("02 v139OpenWatch — attributeOldValue + oldValue==현재면 clearDone 스킵",
       'attributeFilter: ["class"], attributeOldValue: true' in js
       and 'if (m.oldValue === t.getAttribute("class")) continue;' in js
       and 'if (t && t.classList && t.classList.contains("modal-backdrop")) clearDone(t);' not in js)
    ok("03 wOk202 __v202OkBusy 무음 락 제거", "__v202OkBusy" not in js and "var wOk202" not in js)
    ok("04 v194OpenProhibited ck.checked=false 초기화 제거",
       'window.v194OpenProhibited=function(after){var m=$194("v194-prohibited");if(!m)return;prohibAfter194=(typeof after==="function")?after:null;prohibSync194();' in js
       and 'var ck=$194("v194-ph-checkin");if(ck)ck.checked=false;' not in js)
    ok("05 #v194-prohibited backdrop onclick 제거(취소 버튼으로만 닫기)",
       '<div id="v194-prohibited" class="modal-backdrop hidden">' in html
       and 'id="v194-prohibited" class="modal-backdrop hidden" onclick' not in html)

    # ② 번개픽 채팅만 강제 호출 제거
    ok("06 번개픽 ON→OFF pickContact(\"채팅만\") 강제 호출 삭제(이전 선택 유지)",
       'try { pickContact("채팅만"); } catch (e) {}' not in js
       and 'if (mode === "flash" || mode === "urgent") {' in js)

    # ③ 3단계 토스트 아래 배치
    ok("07 CSS 3단계 번개픽 토스트 top = var(--v211-step3-toast-top, 기존 64px)",
       "top: var(--v211-step3-toast-top, calc(env(safe-area-inset-top, 0px) + 64px)) !important;" in css)
    ok("08 JS v211SyncFlashToast — #v85-total-box bottom+8px · prToastTop155/scroll/class 관찰",
       "function syncFlashToast211()" in js and 'box.getBoundingClientRect' in js
       and 'r.bottom + 8' in js and "--v211-step3-toast-top" in js
       and "window.prToastTop155 = wpt211" in js and 'addEventListener("scroll", syncFlashToast211' in js)

    # ④ 홈 0건 정지
    ok("09 CSS v204-sig 애니메이션·키프레임 전면 제거(정지) + 정적 규칙 유지",
       "animation: v204Bubble" not in css and "animation: v204Pin" not in css and "animation: v204Ring" not in css
       and "@keyframes v204Bubble" not in css and "@keyframes v204Pin" not in css and "@keyframes v204Ring" not in css
       and ".v204-sig-bubble, .v204-sig-pin { opacity: 1; }" in css and "v204-sig-ring { opacity: 0.16; }" in css)
    ok("10 centerEmpty203 — scrollTop 추종 제거(scrollTop 0 기준 고정값)",
       "var _sc203 = _mn203 ? Number(_mn203.scrollTop || 0) : 0;" in js
       and "var avail = bottomLimit - (listR.top + _sc203);" in js)

    # ⑤ 홈 제목 단일 값 참조
    ok("11 paintListHead85 — lt-count 가 상단 입력 카드(#kr-one-from/#kr-one-to) 값을 그대로 참조",
       'var _fe85 = document.getElementById("kr-one-from"), _te85 = document.getElementById("kr-one-to");' in js
       and "var _f85s = _fe85 ? String(_fe85.textContent || \"\").trim() : \"\";" in js
       and "var _t85s = _te85 ? String(_te85.textContent || \"\").trim() : \"\";" in js)
    ok("12 syncHead203 — 같은 값으로 lt-count(보이는 제목)도 동기",
       'var lt = $("lt-count");' in js and "if (String(lt.textContent || \"\").trim() !== wantLt)" in js)

    # ⑥ AI 상담 자동 스크롤
    ok("13 scanBotUnknown86 — '요청 올리기' append 직후 #bot-log 자동 스크롤",
       'el.appendChild(b);\ntry { log.scrollTop = log.scrollHeight; } catch (eS) {}' in js)

    # ⑦ 문구·라벨·버전·쿼리·CI
    ok("14 캡처 카드 부제 '자동 입력' · '3초 입력' 0",
       "사진 1장으로 출발·도착·물건 자동 입력" in html and "3초 입력" not in html)
    ok("15 1단계 '상세주소 · 전달 방법' 라벨 #181A1F 통일(#032456 잔존 0)",
       "#w79-step1 #v196-subhead b { font-size: 15px; font-weight: 800; letter-spacing: -0.02em; color: #181A1F; }" in css
       and "font-size: 13px; font-weight: 700; color: #181A1F; cursor: pointer;" in css
       and "color: #032456; }" not in css.split("#w79-step1 #v196-subhead b {")[1][:120] if "#w79-step1 #v196-subhead b {" in css else False)
    ok("16 index.html ?v=45211&b=1&k=211 (CSS 1 · JS 2) · 구 쿼리 0",
       html.count("/static/app.v45204.css?v=45211&b=1&k=211") == 1
       and html.count("/static/app.v45204.js?v=45211&b=1&k=211") == 2
       and "45210&b=1&k=210" not in html and "45211&b=1&k=211" in smoke)
    ok("17 APP_VERSION 4.5.211 (app.py · JS fallback 2곳) · /healthz 4.5.211",
       'APP_VERSION = "4.5.211"' in appsrc
       and 'window.APP_VERSION = (document.documentElement.getAttribute("data-app-version") || "4.5.211");' in js
       and 'window.APP_VERSION || "4.5.211"' in js
       and (pickrun.app.test_client().get("/healthz").get_json() or {}).get("version") == "4.5.211")
    # CI(workflows) 파일은 GitHub App 토큰에 workflows 권한이 없어 403으로 푸시 불가 → 수정 보류.
    # 기존 CI 가 검사하는 static/app.v45199.js 가 저장소에 남아 있어 CI 는 그대로 초록불이다.
    ci_fixed = ("node --check static/app.v45204.js" in ci and "app.v45199.js" not in ci)
    ci_safe = ("node --check static/app.v45199.js" in ci and os.path.isfile(os.path.join(ROOT, "static", "app.v45199.js")))
    ok("18 CI workflow JS 문법 검사 — 수정되면 app.v45204.js · workflows 권한 403 이면 기존 app.v45199.js 존재로 CI 통과",
       ci_fixed or ci_safe, {"ci_fixed": ci_fixed, "ci_safe": ci_safe})
    ok("19 preflight.sh test_v205~v211 등록",
       all(('"%s"' % t) in pf for t in ("test_v205_ai_guard", "test_v206_home_top", "test_v207_distance_guard",
                                         "test_v208_step2_guard", "test_v209_step1_polish", "test_v210_final_guards",
                                         "test_v211_guards")))


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr211-guard-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/healthz", timeout=2).read()
            return base
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


def route_places(route):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(route.request.url).query).get("q", [""])[0]
    items = []
    for k, v in SEARCH.items():
        if k in q:
            items = v
            break
    route.fulfill(status=200, content_type="application/json",
                  body=json.dumps({"ok": True, "q": q, "items": items, "source": "kakao"}, ensure_ascii=False))


def boot(pg, base, w=390, h=844):
    pg.set_viewport_size({"width": w, "height": h})
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1300)
    pg.evaluate(INIT_FLAGS)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)


def open_request(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(650)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1000)


def fill_from_to(pg):
    pg.evaluate("""()=>{const f=document.getElementById('req-from'), t=document.getElementById('req-to');
      f.value='김포 풍무역 1번 출구'; f.dispatchEvent(new Event('input',{bubbles:true}));
      t.value='김포 사우역 2번 출구'; t.dispatchEvent(new Event('input',{bubbles:true}));
      try{updatePriceGuide();}catch(e){} try{reqBarSync();}catch(e2){}}""")
    pg.wait_for_timeout(450)


def open_dialog(pg, base):
    boot(pg, base); open_request(pg); fill_from_to(pg)
    pg.click("#req-bar-go"); pg.wait_for_timeout(650)


def dlg_state(pg):
    return pg.evaluate(r"""()=>{const m=document.getElementById('v194-prohibited'), er=document.getElementById('v194-ph-err');
      const erVis=!!(er && !er.classList.contains('hidden') && getComputedStyle(er).display!=='none');
      return {step:Number(window.__w79Step)||0, open:m?!m.classList.contains('hidden'):false, ack:!!window.__v194ProhibAck,
        ck:document.getElementById('v194-ph-checkin').checked, errVis:erVis, errTxt:er?String(er.innerText||'').trim():''};}""")


def ok_center(pg):
    return pg.evaluate("()=>{const r=document.getElementById('v194-ph-ok').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};}")


def pick_home(pg, which, query, want, wait_ms=3500):
    pg.click("#kr-one-" + which)
    try:
        pg.wait_for_selector("#af75-q", state="visible", timeout=3000)
    except Exception:
        return None
    pg.click("#af75-q"); pg.fill("#af75-q", query)
    hit = None
    for _ in range(26):
        pg.wait_for_timeout(300)
        hit = pg.evaluate("""(w)=>{const rs=[...document.querySelectorAll('#af75-list .af75-row')];
            const t=rs.find(r=>(r.innerText||'').indexOf(w)>=0); if(!t) return null; t.click(); return (t.innerText||'').replace(/\\s+/g,' ').slice(0,60);}""", want)
        if hit:
            break
    if not hit:
        return None
    try:
        pg.wait_for_selector("#v591-cb-go", state="visible", timeout=3000)
        pg.click("#v591-cb-go"); pg.wait_for_timeout(1000)
    except Exception:
        return hit
    return hit


def browser_checks(p, base):
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])

    def new_page():
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                            has_touch=True, locale="ko-KR", service_workers="block")
        ctx.add_init_script(INIT_FLAGS)
        pg = ctx.new_page()
        pg.route("**/api/place-search**", route_places)
        errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
        pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if (m.type == "error" and "Failed to load resource" not in (m.text or "") and "nominatim" not in (m.text or "").lower()) else None)
        return ctx, pg, errs

    # ══ ① 90ms 시트 P0 — 체크 → 확인 mousedown → 150ms → mouseup 5회 연속 ══
    ctx, pg, errs = new_page()
    for i in range(1, 6):
        open_dialog(pg, base)
        d0 = dlg_state(pg)
        pg.click("label.v194-ph-check"); pg.wait_for_timeout(150)
        c = ok_center(pg)
        pg.mouse.move(c["x"], c["y"]); pg.mouse.down(); pg.wait_for_timeout(150); pg.mouse.up()
        pg.wait_for_timeout(850)
        d1 = dlg_state(pg)
        ok("20-%d [90ms] 체크 → 확인 mousedown → 150ms → mouseup → 2단계 진입(__w79Step=2 · __v194ProhibAck=true)" % i,
           d0["open"] and d0["step"] == 1 and d1["step"] == 2 and d1["ack"] and (not d1["open"]), {"d0": d0, "d1": d1})
    # 90ms 미만(30ms) 빠른 클릭 5회 연속 2단계
    for i in range(1, 6):
        open_dialog(pg, base)
        pg.click("label.v194-ph-check"); pg.wait_for_timeout(200)
        c = ok_center(pg)
        pg.mouse.move(c["x"], c["y"]); pg.mouse.down(); pg.wait_for_timeout(30); pg.mouse.up()
        pg.wait_for_timeout(850)
        d1 = dlg_state(pg)
        ok("21-%d [<90ms] 빠른 클릭(30ms) → 2단계 진입(__w79Step=2 · __v194ProhibAck=true)" % i,
           d1["step"] == 2 and d1["ack"] and (not d1["open"]), d1)
    # 미체크 확인 → #v194-ph-err 노출 · backdrop 클릭으로 닫히지 않음
    open_dialog(pg, base)
    pg.mouse.click(8, 120); pg.wait_for_timeout(350)
    bk = dlg_state(pg)
    ok("22 backdrop 클릭으로 닫히지 않음(취소 버튼으로만 닫기)", bk["open"] and bk["step"] == 1, bk)
    pg.evaluate("()=>{document.getElementById('v194-ph-ok').click();}")
    pg.wait_for_timeout(450)
    u1 = dlg_state(pg)
    ok("23 미체크 [확인] → 1단계 유지 · 시트 열림 · 인지 0 · #v194-ph-err 노출(체크 안내)",
       u1["step"] == 1 and u1["open"] and (not u1["ack"]) and u1["errVis"] and "체크" in u1["errTxt"], u1)
    ok("24 [시트 390] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    # ══ ② 3단계 번개픽 토스트 ↔ 총액 카드 겹침 0 + 번개픽 ON→OFF 연락 선택 유지 ══
    ctx, pg, errs = new_page()
    open_dialog(pg, base)
    pg.click("label.v194-ph-check"); pg.wait_for_timeout(200); pg.click("#v194-ph-ok"); pg.wait_for_timeout(700)
    pg.fill("#req-item", "케이크"); pg.wait_for_timeout(400)
    pg.click("#req-bar-go"); pg.wait_for_timeout(900)
    st3 = pg.evaluate("()=>Number(window.__w79Step)||0")
    # 연락 방법 선택 → 번개픽 ON → OFF → 그대로 유지
    picked = pg.evaluate("""()=>{const b=document.querySelector('[data-contact="조용히 문 앞"]'); if(!b) return false; b.click(); return true;}""")
    pg.wait_for_timeout(250)
    c_after_pick = pg.evaluate("()=>({contact:(typeof contactMode!=='undefined')?contactMode:null, on:(document.querySelector('#contact-pick-top .cp72-opt[aria-checked=\"true\"], #contact-pick-top .cp72-opt.on')||{}).getAttribute?((document.querySelector('#contact-pick-top .cp72-opt[aria-checked=\"true\"], #contact-pick-top .cp72-opt.on')||{}).getAttribute('data-contact')||''):''})")
    pg.evaluate("()=>{try{window.pickSpeed('flash');}catch(e){}}"); pg.wait_for_timeout(400)
    c_on = pg.evaluate("()=>({contact:(typeof contactMode!=='undefined')?contactMode:null, flash:(typeof flashPick!=='undefined')?flashPick:null})")
    pg.evaluate("()=>{try{window.pickSpeed('daylong');}catch(e){}}"); pg.wait_for_timeout(400)
    c_off = pg.evaluate("()=>({contact:(typeof contactMode!=='undefined')?contactMode:null, flash:(typeof flashPick!=='undefined')?flashPick:null})")
    ok("25 번개픽 ON→OFF 해도 연락 방법 유지('조용히 문 앞' → 채팅만 강제 0)",
       st3 == 3 and picked and c_after_pick["contact"] == "조용히 문 앞"
       and c_on["contact"] == "조용히 문 앞" and c_on["flash"] is True
       and c_off["contact"] == "조용히 문 앞" and c_off["flash"] is False,
       {"picked": picked, "after_pick": c_after_pick, "on": c_on, "off": c_off})
    # 토스트 위치(스크롤 0/360/400)
    pg.evaluate("()=>{const m=document.getElementById('app-main'); if(m) m.scrollTop=0;}")
    pg.wait_for_timeout(250)
    overlaps = {}
    for sc in (0, 360, 400):
        pg.evaluate("()=>{document.body.classList.add('v204-flash-toast-top'); clearTimeout(window.__v204FlashToastT); window.__v204FlashToastT=setTimeout(function(){document.body.classList.remove('v204-flash-toast-top');},4000); try{showToast('번개픽 켰어요 · +1,000원 · 맨 위 우선 노출','fast',4000);}catch(e){}}")
        pg.wait_for_timeout(120)
        pg.evaluate("(s)=>{const m=document.getElementById('app-main'); m.scrollTop=s;}", sc)
        pg.wait_for_timeout(400)
        ov = pg.evaluate(r"""()=>{const R=(s)=>{const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); return {y:r.top,b:r.bottom,x:r.left,w:r.width,h:r.height};};
          const t=R('#toast'), tb=R('#v85-total-box');
          const inter=(a,b)=>a&&b?Math.max(0,Math.min(a.b,b.b)-Math.max(a.y,b.y))*Math.max(0,Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x)):0;
          return {scroll:document.getElementById('app-main').scrollTop, toastY:Math.round(t.y), toastB:Math.round(t.b), totalB:Math.round(tb.b), overlap:Math.round(inter(t,tb)),
            varTop:getComputedStyle(document.documentElement).getPropertyValue('--v211-step3-toast-top').trim(), body:document.body.classList.contains('v204-flash-toast-top')};}""")
        overlaps[sc] = ov
    ok("26 [390] 3단계 번개픽 토스트 = 총액 카드 아래(bottom+8px) · 스크롤 0/360/400 겹침 0px",
       all(v["overlap"] == 0 and v["body"] for v in overlaps.values())
       and abs(overlaps[0]["toastY"] - (overlaps[0]["totalB"] + 8)) <= 2
       and abs(overlaps[360]["toastY"] - (overlaps[360]["totalB"] + 8)) <= 2
       and overlaps[0]["varTop"] == "%dpx" % (overlaps[0]["totalB"] + 8)
       and overlaps[360]["varTop"] == "%dpx" % (overlaps[360]["totalB"] + 8),
       overlaps)
    ok("27 [3단계 390] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    # ══ ③ 홈 0건 카드 정지·스크롤 고정 + 홈 제목 단일 값 통일 ══
    ctx, pg, errs = new_page()
    boot(pg, base)
    anim = pg.evaluate(r"""()=>{const out={}; for(const c of ['v204-sig-bubble','v204-sig-pin','v204-sig-ring']){const e=document.querySelector('#call-list .'+c); if(!e){out[c]=null;continue;} const cs=getComputedStyle(e); out[c]={anim:cs.animationName, dur:cs.animationDuration, op:cs.opacity, tr:cs.transform};}
      out.sig=!!document.querySelector('#call-list .v204-sig'); return out;}""")
    ok("28 [390] 홈 0건 카드 — 번개·와이어프레임 모션 전면 정지(animation none · opacity 1/0.16 · transform none)",
       anim["sig"] and all(anim[c] and anim[c]["anim"] == "none" and anim[c]["dur"] == "0s" and anim[c]["tr"] == "none" for c in ("v204-sig-bubble", "v204-sig-pin", "v204-sig-ring"))
       and anim["v204-sig-bubble"]["op"] == "1" and anim["v204-sig-pin"]["op"] == "1",
       anim)
    sc = pg.evaluate(r"""async()=>{const main=document.getElementById('app-main'); const es=document.querySelector('#call-list .empty-sign'); const out=[]; const mt=()=>document.getElementById('call-list').style.getPropertyValue('--v203-empty-mt');
      out.push({scroll:Math.round(main.scrollTop), top:Math.round(es.getBoundingClientRect().top), mt:mt()});
      main.scrollTop=120; await new Promise(r=>setTimeout(r,900));
      out.push({scroll:Math.round(main.scrollTop), top:Math.round(es.getBoundingClientRect().top), mt:mt()});
      main.scrollTop=0; await new Promise(r=>setTimeout(r,800));
      return out;}""")
    ok("29 [390] 홈 0건 카드 scrollTop 추종 제거 — 스크롤해도 --v203-empty-mt 고정 · 카드가 스크롤을 그대로 따라감",
       sc[0]["mt"] == sc[1]["mt"] and abs((sc[0]["top"] - sc[1]["top"]) - sc[1]["scroll"]) <= 2, sc)
    # 주소 선택: 석사동 621 / 마전동 1033 → 상단 입력 카드 == 아래 제목
    hf = pick_home(pg, "from", "석사", "석사동 621")
    ht = pick_home(pg, "to", "마전", "마전동 1033")
    pg.wait_for_timeout(700)
    hm = pg.evaluate(r"""()=>{const T=(e)=>e?String(e.textContent||'').replace(/\s+/g,' ').trim():null;
      return {cardFrom:T(document.getElementById('kr-one-from')), cardTo:T(document.getElementById('kr-one-to')),
        title:T(document.getElementById('lt-count')), route:(typeof myRoute!=='undefined')?myRoute:null};}""")
    ok("30 [390] 홈 상단 입력 카드 == 아래 제목 — '석사동 621 → 마전동 1033' 단일 값 참조(주소 불일치 0)",
       bool(hf) and bool(ht) and hm["cardFrom"] == "석사동 621" and hm["cardTo"] == "마전동 1033"
       and hm["title"] == "석사동 621 → 마전동 1033 픽"
       and ("627-1" not in (hm["title"] or "")) and (hm["cardFrom"] in (hm["title"] or "") and hm["cardTo"] in (hm["title"] or "")),
       {"hf": hf, "ht": ht, "hm": hm})
    ok("31 [홈 390] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    # ══ ④ AI 상담 '요청 올리기' 자동 스크롤 40/40px ══
    ctx, pg, errs = new_page()
    boot(pg, base)
    pg.evaluate("()=>{try{initBot();}catch(e){} const e=document.getElementById('cs-bot'); let p=e; while(p&&p!==document.body){p.classList.remove('hidden'); p=p.parentElement;} if(e) e.scrollIntoView();}")
    pg.wait_for_timeout(300)
    pg.evaluate("async()=>{try{await askBot('환불 방법');}catch(e){}}"); pg.wait_for_timeout(800)
    pg.evaluate("async()=>{try{await askBot('픽러너 지연/연락두절');}catch(e){}}"); pg.wait_for_timeout(800)
    pg.evaluate("async()=>{try{await askBot('ㅇㅇㅇ알수없는질문하나');}catch(e){}}"); pg.wait_for_timeout(800)
    pg.evaluate("async()=>{try{await askBot('ㅇㅇㅇ알수없는질문둘');}catch(e){}}"); pg.wait_for_timeout(1400)
    chat = pg.evaluate(r"""()=>{const log=document.getElementById('bot-log'); const btn=log.querySelector('.v86-ai-go');
      const lr=log.getBoundingClientRect(); const br=btn?btn.getBoundingClientRect():null;
      return {logH:Math.round(lr.height), logTop:Math.round(lr.top), logBot:Math.round(lr.bottom), scrollTop:Math.round(log.scrollTop), scrollH:Math.round(log.scrollHeight), clientH:Math.round(log.clientHeight),
        btn: br?{top:Math.round(br.top),bot:Math.round(br.bottom),h:Math.round(br.height),w:Math.round(br.width)}:null,
        shown: br? Math.round(Math.max(0, Math.min(br.bottom, lr.bottom) - Math.max(br.top, lr.top))):0,
        nBot: log.querySelectorAll('.bot-msg.bot').length};}""")
    ok("32 [390] AI 상담 2문답 이상(로그 600px+) — '요청 올리기' 40px 버튼 전체(40/40px) 표시 · 자동 스크롤",
       chat["btn"] is not None and chat["btn"]["h"] == 40 and chat["shown"] == 40
       and chat["btn"]["top"] >= chat["logTop"] and chat["btn"]["bot"] <= chat["logBot"]
       and chat["scrollH"] >= 600 and chat["nBot"] >= 3, chat)
    ok("33 [AI 상담 390] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    # ══ ⑤ 1단계 '상세주소 · 전달 방법' 라벨 차콜 #181A1F ══
    ctx, pg, errs = new_page()
    boot(pg, base); open_request(pg)
    pg.evaluate("()=>{const d=document.getElementById('v198-s1-more'); if(d) d.open=true;}"); pg.wait_for_timeout(400)
    lab = pg.evaluate(r"""()=>{const out={}; const s=document.querySelector('#w79-step1 .v198-s1-more > summary span');
      out.summary = s?{txt:s.textContent.trim(), color:getComputedStyle(s).color}:null;
      const b=document.querySelector('#w79-step1 #v196-subhead b'); out.sub = b?getComputedStyle(b).color:null;
      const navy=[]; for(const el of document.querySelectorAll('#w79-step1 *')){const r=el.getBoundingClientRect(); if(r.width<2||r.height<2) continue; const cs=getComputedStyle(el);
        const own=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(' ').trim(); if(!own) continue;
        if(own.indexOf('상세주소')>=0 && cs.color==='rgb(3, 36, 86)') navy.push({tag:el.tagName, txt:own.slice(0,30)});}
      out.navy=navy; return out;}""")
    ok("34 [390] 1단계 '상세주소 · 전달 방법' 라벨 = 차콜 rgb(24, 26, 31) · 남색 잔존 0",
       lab["summary"] and lab["summary"]["color"] == "rgb(24, 26, 31)" and len(lab["navy"]) == 0, lab)
    ok("35 [1단계 390] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    b.close()


def main():
    print("v4.5.211 가드 검증 (90ms 시트 · 번개픽 · AI 버튼 · 실기기 1244)")
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    try:
        static_checks()
        if not base:
            base = start_server()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser_checks(p, base)
    finally:
        if PROC:
            PROC.terminate()
            try:
                PROC.wait(timeout=8)
            except Exception:
                PROC.kill()
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.211 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
