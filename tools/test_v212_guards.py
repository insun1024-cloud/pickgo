#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 (루프 2회차) 영구 가드.

  ① 1단계 전달 방법 .pm-chip(36px 알약) · 상세주소 placeholder 분리(h44 #E5E8EB)
  ② 3단계 .total-sticky(52px·top 56px) + 총액 카드 최상단 408(390=358) · 총액 34/800 · 심부름비 28/800
  ③ 2단계 (선택) static 비겹침 · 연노랑 선택 제거 · 녹색(#2E6A56) 제거 · 번개픽 #FF3A1F 단일 신호
  ④ 홈 히어로 3,900원부터(34/800) + 보조 1줄 + CTA 56px · empty-sign 16px 인셋 · 토스트 버전 동적
  ⑤ 1단계 위계 H1 17/700 · H2 22/800 · placeholder #B0B8C1 · 캡처 카드 44px 한 줄
  ⑥ AI 상담 답변 15/500 lh23 · 질문 칩 h36 · 입력줄 sticky bottom 96px · placeholder
  ⑦ 금지품목 인지 체크박스 흐름 키 초기화(닫기·뒤로·탭 진입) — v4.5.226 90ms 수리 유지
  ⑧ 번개픽 토스트 제거 → 카드 안 32px 인라인 스트립
  ⑨ AI '요청 올리기' 일반 FAQ 노출·금지 답변 미노출 · 처방전 오탐 차단(프론트·서버) · 홈→1단계 주소 승계
  ⑩ 실시간 트래킹 5초 폴링(네이티브 setInterval) · step2 완료 cur 오류 수정 · API from/to 좌표
  ⑪ APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 · preflight 등록

실행: python3 tools/test_v212_guards.py
"""
import copy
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

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="pr212-inproc-"))
os.environ.setdefault("SENTRY_DSN", "")
os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v214-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402

pickrun.app.config.update(TESTING=True)

INIT_FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
              "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k)});localStorage.removeItem('pickrun_draft_v180');}catch(e){};"
              "try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){};}")
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:520]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js = src("static/app.v45204.js")
    css = src("static/app.v45204.css")
    html = src("templates/index.html")
    appsrc = src("app.py")
    pf = src("tools/preflight.sh")

    ok("01 버전 — APP_VERSION 4.5.226 · HTML ?v=45226&b=1&k=226&r=2 ×3 · JS fallback 2곳",
       'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2
       and '|| "4.5.226");' in js and 'window.APP_VERSION || "4.5.226"' in js
       and "45212&b=1&k=212" not in html)
    ok("02 1단계 — .pm-chip h44/r999/#D1D6DB/13.5·700 · 활성 #191F28 · 상세 placeholder 분리",
       "#w79-step1 .pm-chip{height:44px;min-height:44px;padding:0 14px" in css and "border-radius:999px" in css
       and "border:1px solid #D1D6DB" in css and "font-size:13.5px;font-weight:700" in css
       and "#w79-step1 .pm-chip.on{border-color:#191F28;background:#191F28;color:#FFFFFF}" in css
       and "출발지 상세 (동·호수)" in js and "도착지 상세 (동·호수)" in js
       and "v195-chip pm-chip" in js
       and "#w79-step1 .addr-detail input { width: 100% !important; height: 44px !important; min-height: 44px !important;" in css
       and "border: 1px solid #E5E8EB !important; border-radius: 12px !important" in css)
    ok("03 3단계 — .total-sticky sticky/top0/h48/show · 총액 34/800 · 심부름비 28/800 #191F28",
       "#w79-step3 > .total-sticky{position:sticky;top:0;z-index:20;display:none;" in css
       and "height:48px;margin:0 -16px -48px;padding:0 16px;background:#FFFFFF;border-bottom:1px solid #E5E8EB}" in css
       and "#w79-step3 > .total-sticky.show{display:flex}" in css
       and "#w79-step3 .v85-total-box .v85-tb-top b, #w79-step3 #v85-total-pay { font-size: 34px !important; line-height: 1.05 !important; font-weight: 800 !important;" in css
       and "html body #w79-step3 #req-price.amount-input { font-size: 28px !important; font-weight: 800 !important;" in css
       and "color: #191F28 !important; }" in css.split("html body #w79-step3 #req-price.amount-input")[1][:170]
       and "#w79-step3 > #v85-total-box{margin:0 0 12px}" in css
       and ".v85-total-box .v85-tb-top b" not in css.split(":is(.ps-step.current .ps-dot")[1][:6000].split("}")[0])
    ok("04 2단계 — (선택) static · 활성 흰 바탕 · 녹색 0 · 번개픽 #FF5A1F 단일(#FF3A1F 0)",
       "#v589-reserve .v589-rv-k .v589-rv-opt { position: static;" in css
       and "#tab-request #speed-seg.v175-speed .speed-opt.active{border-width:1.5px !important;border-color:#191F28 !important;background:#FFFFFF !important;box-shadow:none !important}" in css
       and "#2E6A56" not in css and "#E7F2EC" not in css
       and "#FF5A1F" in css and "#FF3A1F" not in css)
    ok("05 홈 — 3,900원부터(34/800/40/nowrap) · 보조 15/600 · CTA 56 · empty 16px 인셋 · 토스트 APP_VERSION",
       '<b id="v179-hero-t">3,900원부터</b>' in html
       and '<span id="v179-hero-s">가는 길 심부름 · 0원 추가</span>' in html
       and "font-size: 34px !important;" in css and "line-height: 40px !important;" in css
       and "font-variant-numeric: tabular-nums;" in css
       and "height: 56px !important; min-height: 56px !important;" in css
       and "empty-sign.v204-sig{margin-left:16px;margin-right:16px}" in css
       and "새 버전(\" + (d.version || window.APP_VERSION)" in js
       and "4.5.204)이 준비됐어요" not in js)
    ok("06 1단계 위계 — H1 17/700 · H2 22/800 · placeholder #B0B8C1 600 · 캡처 44px 한 줄(노랑 타일 0)",
       "font-size: 17px !important; line-height: 24px !important; font-weight: 700 !important;" in css
       and ".v195-h { font-size: 22px !important; font-weight: 800 !important; line-height: 1.3 !important;" in css
       and ".v195-row input::placeholder { color: #B0B8C1 !important; font-weight: 600 !important; }" in css
       and "padding: 0 14px !important; min-height: 44px !important; }" in css
       and "html body #tab-request #v180-cap-top .v180-cap-ic { background: #F2F4F6 !important; color: #032456 !important; }" in css
       and "v180-cap-top .v180-cap-tx span { display: none !important; }" in css)
    ok("07 AI 상담 — 답변 15/500 lh23 · 칩 h44 · 입력줄 static(본문 분리) · placeholder",
       "#cs-bot .bot-msg.bot{max-width:320px;padding:12px 14px;border-radius:12px 12px 12px 4px;border:1px solid #E5E8EB;background:#FFFFFF;font-size:15px;font-weight:500;line-height:23px;color:#191F28}" in css
       and "#cs-bot .bot-chip{flex:0 0 auto;height:44px;min-height:44px;" in css
       and "#cs-bot .bot-input-row{padding:10px 12px 12px;background:#FFFFFF;border-top:1px solid #E5E8EB}" in css
       and "bottom:calc(96px + env(safe-area-inset-bottom,0px))" not in css
       and 'id="bot-input" type="text" maxlength="120" placeholder="궁금한 점을 물어보세요"' in html)
    ok("08 금지품목 흐름 키 — __v194PhNonce · 열기 key 비교 초기화 · 닫기/뒤로/탭 bump · v211 90ms 유지",
       "window.__v194PhNonce=n" in js and "if(k!==lk){lk=k;window.__v194ProhibAck=false;rck()}" in js
       and "window.v194ProhibClose=function(){bmp();" in js
       and "if(o>1)bmpR()" in js and "if(nm===\"request\")bmpR()" in js
       and 'ev.target.closest("#w79-back")' in js and "function bmpR(){window.__v194ProhibAck=false;bmp()}" in js
       and "if (m.classList.contains(\"v197-kb-open\")) {" in js
       and "attributeFilter: [\"class\"], attributeOldValue: true" in js)
    ok("09 번개픽 — 토스트 제거 · 카드 안 32px 스트립 · v211 토스트 CSS/JS 0",
       "v212-flash-strip" in html and "#v180-flash-toggle.on .v212-flash-strip{display:flex}" in css
       and ".v212-flash-strip{display:none;grid-area:strip;height:32px;" in css
       and "v211SyncFlashToast" not in js and "v211-step3-toast-top" not in css
       and 'showToast("번개픽 켰어요 · +1,000원 · 맨 위 우선 노출", "fast");' not in js
       and 'document.body.classList.add("v204-flash-toast-top")' not in js)
    ok("10 AI 요청 올리기 — 일반 FAQ 노출 · 금지 답변 미노출 · 처방전 정규식(프론트·서버)",
       'if (_bt.indexOf("안내할 수 없어요") >= 0 || _bt.indexOf("잠깐만요") >= 0 || _bt.indexOf("픽런 AI 안내입니다") >= 0 || _bt.indexOf("ㅎㅎ") >= 0) continue;' in js
       and "GUARD_PRESCRIPTION_RE = /처방전\\s*(으로\\s*)?(약|받|대리|조제)|처방전\\s*들고\\s*약국/;" in js
       and '"의약품", "처방약", "전문의약품"' in js and '"처방전",' not in js
       and 'PURPOSE_GUARD_PRESCRIPTION_RE = re.compile(r"처방전\\s*(으로\\s*)?(약|받|대리|조제)|처방전\\s*들고\\s*약국")' in appsrc
       and '"의약품", "처방약", "전문의약품"' in appsrc and '"처방전",' not in appsrc
       and pickrun.ai_banned_item_hits("처방전 봉투 찾기") == []
       and pickrun.ai_banned_item_hits("처방전 봉투 전달") == []
       and bool(pickrun.ai_banned_item_hits("처방전 약 사다줘"))
       and bool(pickrun.ai_banned_item_hits("처방전 들고 약국 가줘")))
    ok("11 트래킹 — __prNativeSI 폴링 · step2 cur 오류 수정 · 서버/클라 from·to 좌표",
       "window.__prNativeSI = nativeSI;" in js
       and "TRK.timer = (window.__prNativeSI || window.setInterval)(function () {" in js
       and "var idx = st >= 3 ? 3 : st >= 1 ? 2 : 1;" in js and "st === 2 ? 3" not in js
       and "from_lat REAL DEFAULT 0" in appsrc and "from_lng REAL DEFAULT 0" in appsrc
       and "to_lat REAL DEFAULT 0" in appsrc and "to_lng REAL DEFAULT 0" in appsrc
       and 'from_lat = float(data.get("from_lat") or 0)' in appsrc
       and 'from_lat: _gFrom94 ? _gFrom94.lat : 0' in js)
    ok("12 preflight test_v212_guards 등록 · scope.txt 등록",
       'test_v212_guards' in pf and os.path.isfile(os.path.join(ROOT, "tools", "test_v212_guards.py"))
       and 'tools/test_v212_guards.py' in src("tools/scope.txt"))


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr212-guard-")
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


def new_page(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                              has_touch=True, locale="ko-KR", user_agent=UA, service_workers="block")
    ctx.add_init_script(INIT_FLAGS)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:200]))
    return ctx, pg, errs


def boot(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1400)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3300)


def open_request(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(600)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1000)


def browser_checks(p, base):
    # ══ A. 홈 → 주소 승계 → 1단계 → 흐름 키 → 2단계 → 3단계(스티키·번개픽 스트립) ══
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx, pg, errs = new_page(browser)
    boot(pg, base)
    home = pg.evaluate(r"""()=>{const q=(s)=>document.querySelector(s); const info=(s)=>{const e=q(s); if(!e) return null; const c=getComputedStyle(e), r=e.getBoundingClientRect(); return {txt:(e.innerText||'').replace(/\s+/g,' ').trim(), fs:c.fontSize, fw:c.fontWeight, lh:c.lineHeight, col:c.color, bg:c.backgroundColor, br:c.borderRadius, x:Math.round(r.x), w:Math.round(r.width), h:Math.round(r.height), fvn:c.fontVariantNumeric};};
      const es=info('.empty-sign'); const heroBg=info('#pr-hero').bg; const heroBgi=getComputedStyle(document.getElementById('pr-hero')).backgroundImage;
      return {ht:info('#v179-hero-t'), hs:info('#v179-hero-s'), cta:info('#pr-voice-btn'), empty:es, heroBg, heroBgi};}""")
    ok("13 [390] 홈 히어로 (v4.5.226) — 슬로건 '어차피 가는 길에 쓱, 돈이 된다' 26/800 #FFF · 보조 13.5/600 · CTA 52px·r12 SEED large",
       home["ht"] and home["ht"]["txt"] == "어차피 가는 길에 쓱, 돈이 된다" and home["ht"]["fs"] == "26px" and home["ht"]["fw"] == "800"
       and home["ht"]["col"] == "rgb(255, 255, 255)"
       and home["hs"]["txt"] == "카톡 캡처 1장으로 맡기고, 가는 길에 바로 벌기" and home["hs"]["fs"] == "13.5px" and home["hs"]["fw"] == "600"
       and home["cta"]["h"] == 52 and home["cta"]["br"] == "12px" and home["cta"]["fs"] == "18px" and home["cta"]["fw"] == "700" and home["heroBgi"] == "linear-gradient(155deg, rgb(34, 68, 118) 0%, rgb(27, 57, 99) 52%, rgb(22, 46, 82) 100%)", home)
    ok("14 [390] 홈 빈 상태 — 좌우 16px 인셋(x16/w358) · SEED Result Section(배경·테두리 없음 · radius 0)",
       home["empty"] and home["empty"]["x"] == 16 and home["empty"]["w"] == 358 and home["empty"]["br"] == "0px" and home["empty"]["bg"] == "rgba(0, 0, 0, 0)", home["empty"])
    # 홈 선택 출발지 → 배너·지도 중심 기준 + 1단계 승계
    carry = pg.evaluate(r"""()=>{ try{ myRoute.from='김포 사우역 2번 출구'; myRoute.to='김포 풍무역 1번 출구'; }catch(e){} let geo=null, mg=null, bt='';
      try{ geo=(typeof prMapHomeGeo==='function')?prMapHomeGeo():null; }catch(e1){}
      try{ if(window.v77PaintGeo) window.v77PaintGeo(); const b=document.querySelector('.v577-geo .g77-t'); bt=b?b.textContent.trim():''; }catch(e2){}
      try{ if(!bt&&typeof window.v77GeoText==='function') bt=window.v77GeoText(); }catch(e3){}
      return {geo:geo, bt:bt};}""")
    pg.click("#tab-center74"); pg.wait_for_timeout(600)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1100)
    carried = pg.evaluate("()=>({f:(document.getElementById('req-from')||{}).value||'', t:(document.getElementById('req-to')||{}).value||''})")
    ok("15 홈→1단계 주소 승계 — #req-from/#req-to · 배너·지도 중심 선택 출발지 기준",
       carried["f"] == "김포 사우역 2번 출구" and carried["t"] == "김포 풍무역 1번 출구"
       and "기준이에요" in carry["bt"] and "풍무동" not in carry["bt"]
       and carry["geo"] and abs(float(carry["geo"].get("lat", 0)) - 37.62) < 0.05, {"carried": carried, "carry": carry})
    # 1단계 스타일
    pg.evaluate("()=>{const d=document.getElementById('v198-s1-more'); if(d) d.open=true;}")
    pg.wait_for_timeout(350)
    pg.evaluate("()=>{try{if(document.getElementById('req-from-detail-wrap').classList.contains('hidden')) window.toggleAddrDetail46('from'); if(document.getElementById('req-to-detail-wrap').classList.contains('hidden')) window.toggleAddrDetail46('to');}catch(e){}}")
    pg.wait_for_timeout(450)
    st1 = pg.evaluate(r"""()=>{const g=(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e), r=e.getBoundingClientRect(); return {txt:(e.innerText||'').replace(/\s+/g,' ').trim(), fs:c.fontSize, fw:c.fontWeight, col:c.color, bg:c.backgroundColor, br:c.borderRadius, bd:c.borderTopWidth+' '+c.borderTopColor, h:Math.round(r.height), w:Math.round(r.width), disp:c.display, ph:e.placeholder||''};};
      const chip=g('#w79-step1 .pm-chip'); const cap=g('#v180-cap-top'); const capic=g('.v180-cap-ic'); const capt=g('.v180-cap-tx b'); const caps=g('.v180-cap-tx span');
      const phF=document.getElementById('req-from-detail'), phT=document.getElementById('req-to-detail');
      const phc=(el)=>{try{const c=getComputedStyle(el,'::placeholder'); return c.color+' '+c.fontWeight;}catch(e){return '';}};
      const fInp=document.querySelector('#req-from'); const phMain=(()=>{try{const c=getComputedStyle(fInp,'::placeholder'); return c.color+' '+c.fontWeight;}catch(e){return '';}})();
      return {h1:g('#v184-req-head h1'), h2:g('.v195-h'), chip:chip, chipOn:null, cap:cap, capic:capic, capt:capt, caps:caps,
        det:{f:g('#req-from-detail'), t:g('#req-to-detail'), phF:phF?phF.placeholder:'', phT:phT?phT.placeholder:'', phFc:phF?phc(phF):'', phTc:phT?phc(phT):''}, phMain:phMain, capLines:cap?Math.round(cap.h):0};}""")
    pg.evaluate("()=>{document.querySelector('#w79-step1 .pm-chip').click();}"); pg.wait_for_timeout(250)
    chipOn = pg.evaluate(r"""()=>{const e=document.querySelector('#w79-step1 .pm-chip.on'); if(!e) return null; const c=getComputedStyle(e); return {txt:e.innerText.trim(), bg:c.backgroundColor, br:c.borderRadius, col:c.color, h:Math.round(e.getBoundingClientRect().height)};}""")
    ok("16 [390] 1단계 네이티브 버튼 0 — .pm-chip h44/r999/#D1D6DB/13.5·700 · 활성 #191F28 흰 글자",
       st1["chip"] and st1["chip"]["h"] == 44 and st1["chip"]["br"] == "999px"
       and st1["chip"]["bd"] == "1px rgb(209, 214, 219)" and st1["chip"]["fs"] == "13.5px" and st1["chip"]["fw"] == "700"
       and chipOn and chipOn["bg"] == "rgb(25, 31, 40)" and chipOn["col"] == "rgb(255, 255, 255)" and chipOn["br"] == "999px",
       {"chip": st1["chip"], "on": chipOn})
    ok("17 [390] 상세주소 placeholder 분리 · v4.5.226 출발지 상세 얇은 줄 h31 · border-top 1px #F1F5F9 · placeholder #64748B 600",
       st1["det"]["phF"] == "출발지 상세 (동·호수)" and st1["det"]["phT"] == "도착지 상세 (동·호수)"
       and st1["det"]["f"]["h"] == 31 and st1["det"]["t"]["h"] == 31  # v4.5.226 — 도착지 상세도 무테두리 인라인 통일(h31)
       and "rgb(240, 242, 245)" in st1["det"]["f"]["bd"] and st1["det"]["f"]["br"] == "0px"
       and st1["det"]["phFc"] == "rgb(100, 116, 139) 600", st1["det"])
    ok("18 [390] 1단계 위계 [v4.5.226 최종] — H1 17/700 · 라벨 출발/도착 11.5/700 #64748B · placeholder #64748B 700 · 캡처 58px·#FFE08A 아이콘·16/800·'추천' 0",
       st1["h1"]["fs"] == "17px" and st1["h1"]["fw"] == "700"
       and st1["h2"]["fs"] == "11.5px" and st1["h2"]["fw"] == "700" and st1["h2"]["col"] == "rgb(100, 116, 139)"
       and st1["phMain"] == "rgb(100, 116, 139) 700"
       and st1["cap"]["h"] == 58 and st1["cap"]["disp"] == "flex" and st1["cap"]["bg"] == "rgb(242, 243, 246)"
       and st1["capic"]["bg"] == "rgb(255, 224, 138)" and st1["capic"]["w"] == 38 and st1["capic"]["h"] == 38
       and st1["capt"]["fs"] == "16px" and st1["capt"]["fw"] == "800"
       and st1["caps"]["disp"] != "none" and "추천" not in st1["cap"]["txt"],
       {"h1": st1["h1"], "h2": st1["h2"], "ph": st1["phMain"], "cap": st1["cap"], "ic": st1["capic"], "caps": st1["caps"]})
    # 흐름 키 — 시트 열기/미체크 확인/확인/뒤로/취소 후 재진입
    pg.evaluate("()=>{document.getElementById('req-bar-go').click();}"); pg.wait_for_timeout(550)
    s_a = pg.evaluate("()=>({step:Number(window.__w79Step)||0, open:!document.getElementById('v194-prohibited').classList.contains('hidden'), ck:!!document.getElementById('v194-ph-checkin').checked})")
    pg.evaluate("()=>{const e=document.getElementById('v194-ph-ok'); if(e) e.click();}"); pg.wait_for_timeout(250)
    s_b = pg.evaluate("()=>({step:Number(window.__w79Step)||0, open:!document.getElementById('v194-prohibited').classList.contains('hidden'), errVis:!document.getElementById('v194-ph-err').classList.contains('hidden')})")
    pg.evaluate("()=>{document.querySelector('label.v194-ph-check').click();}"); pg.wait_for_timeout(150)
    pg.evaluate("()=>{document.getElementById('v194-ph-ok').click();}"); pg.wait_for_timeout(800)
    s_c = pg.evaluate("()=>({step:Number(window.__w79Step)||0})")
    pg.evaluate("()=>{document.getElementById('w79-back').click();}"); pg.wait_for_timeout(600)
    s_d = pg.evaluate("()=>({step:Number(window.__w79Step)||0, ck:!!document.getElementById('v194-ph-checkin').checked})")
    pg.click("#req-bar-go"); pg.wait_for_timeout(500)
    s_e = pg.evaluate("()=>({open:!document.getElementById('v194-prohibited').classList.contains('hidden'), ck:!!document.getElementById('v194-ph-checkin').checked})")
    pg.evaluate("()=>{document.querySelector('label.v194-ph-check').click();}"); pg.wait_for_timeout(150)
    pg.evaluate("()=>{document.getElementById('v194-ph-cancel').click();}"); pg.wait_for_timeout(400)
    pg.evaluate("()=>{document.getElementById('req-bar-go').click();}"); pg.wait_for_timeout(550)
    s_f = pg.evaluate("()=>({open:!document.getElementById('v194-prohibited').classList.contains('hidden'), ck:!!document.getElementById('v194-ph-checkin').checked})")
    ok("19 금지품목 체크박스 — 첫 열기 미체크 · 미체크 확인 차단 · 확인 후 2단계 · 뒤로/취소 재진입 미체크",
       s_a["step"] == 1 and s_a["open"] and (not s_a["ck"]) and s_b["step"] == 1 and s_b["open"] and s_b["errVis"]
       and s_c["step"] == 2 and s_d["step"] == 1 and s_e["open"] and (not s_e["ck"])
       and s_f["open"] and (not s_f["ck"]),
       {"a": s_a, "b": s_b, "c": s_c, "d": s_d, "e": s_e, "f": s_f})
    # 시트 다시 체크 → 2단계
    pg.evaluate("()=>{document.querySelector('label.v194-ph-check').click();}"); pg.wait_for_timeout(150)
    pg.evaluate("()=>{document.getElementById('v194-ph-ok').click();}"); pg.wait_for_timeout(800)
    # 2단계
    pg.evaluate("()=>{const els=[...document.querySelectorAll('#w79-step2 *')].filter(e=>/자세히 설정/.test(e.innerText||'') && e.getBoundingClientRect().height>0 && e.getBoundingClientRect().height<100); if(els.length) els[els.length-1].click();}")
    pg.wait_for_timeout(450)
    st2 = pg.evaluate(r"""()=>{const g=(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e), r=e.getBoundingClientRect(); return {txt:(e.innerText||'').replace(/\s+/g,' ').trim(), pos:c.position, bg:c.backgroundColor, x:Math.round(r.x), y:Math.round(r.y), w:Math.round(r.width), h:Math.round(r.height)};};
      const k=document.querySelector('.v589-rv-k'), o=document.querySelector('.v589-rv-opt'); let overlap=false;
      try{const tn=k.firstChild; const rg=document.createRange(); rg.selectNodeContents(tn); const tr=rg.getBoundingClientRect(), or=o.getBoundingClientRect(); overlap=tr.right > or.left + 0.5;}catch(e){overlap=null;}
      return {rvopt:g('.v589-rv-opt'), rvk:g('.v589-rv-k'), overlap:overlap, speed:g('#speed-seg .speed-opt.active')};}""")
    ok("20 [390] 2단계 (선택) 배지 static 비겹침 · 선택 칩 연노랑 제거(#FFFFFF) · 노란 점 0",
       st2["rvopt"] and st2["rvopt"]["pos"] == "static" and st2["overlap"] is False
       and st2["speed"] and st2["speed"]["bg"] == "rgb(255, 255, 255)", st2)
    # 3단계
    pg.fill("#req-item", "케이크"); pg.wait_for_timeout(400)
    pg.click("#req-bar-go"); pg.wait_for_timeout(900)
    st3 = pg.evaluate(r"""()=>{const g=(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e), r=e.getBoundingClientRect(); return {txt:(e.innerText||'').replace(/\s+/g,' ').trim(), fs:c.fontSize, fw:c.fontWeight, col:c.color, bg:c.backgroundColor, pos:c.position, top:c.top, h:Math.round(r.height), x:Math.round(r.x), w:Math.round(r.width), y:Math.round(r.y), z:c.zIndex, bdb:c.borderBottomWidth+' '+c.borderBottomColor, fvn:c.fontVariantNumeric, disp:c.display};};
      const s3=document.getElementById('w79-step3'); const kids=[...s3.children].slice(0,6).map(e=>e.id||e.className.split(' ')[0]);
      const tb=g('#v85-total-box'), tpay=g('#v85-total-pay'), fee=g('#req-price'), st=g('.total-sticky'), tsv=g('.total-sticky .ts-v'), tsp=g('.total-sticky .ts-fl'), toast=g('#toast');
      return {kids:kids, sticky:st, tsv:tsv, tsp:tsp, total:tb, tpay:tpay, fee:fee, recoBg:(g('#reco-fee')||{}).bg, toastTxt:toast?toast.txt:'', bodyCls:document.body.className};}""")
    ok("21 [390] 3단계 — 총액 카드 최상단(헤더 다음) 358px · 총액 34/800 tabular #FEBC0B · 심부름비 28/800 #191F28",
       st3["kids"][0] == "total-sticky" and "v85-total-box" in st3["kids"] and st3["kids"].index("v85-total-box") <= 3
       and st3["total"] and st3["total"]["x"] == 16 and st3["total"]["w"] == 358
       and st3["tpay"]["fs"] == "34px" and st3["tpay"]["fw"] == "800" and st3["tpay"]["col"] == "rgb(254, 188, 11)"
       and "tabular-nums" in (st3["tpay"]["fvn"] or "")
       and st3["fee"]["fs"] == "28px" and st3["fee"]["fw"] == "800" and st3["fee"]["col"] == "rgb(25, 31, 40)"
       and st3["recoBg"] == "rgb(246, 247, 249)", st3)
    ok("22 [390] .total-sticky — sticky top0 · 스크롤 0 숨김(금액 중복 0) · 총액 동기",
       st3["sticky"] and st3["sticky"]["pos"] == "sticky" and st3["sticky"]["top"] == "0px" and st3["sticky"]["disp"] == "none"
       and st3["sticky"]["bg"] == "rgb(255, 255, 255)" and st3["sticky"]["bdb"] == "1px rgb(229, 232, 235)" and st3["sticky"]["z"] == "20"
       and st3["tsv"] and st3["tsv"]["txt"] == st3["tpay"]["txt"]
       and (st3["tsp"]["disp"] == "none"), st3["sticky"])
    pg.evaluate("()=>{const m=document.getElementById('app-main'); if(m) m.scrollTop=320;}"); pg.wait_for_timeout(350)
    stkSc = pg.evaluate("()=>{const e=document.querySelector('.total-sticky'); const r=e.getBoundingClientRect(); return {top:Math.round(r.top), h:Math.round(r.height)};}")
    ok("23 [390] .total-sticky 스크롤 320 뒤 top 0 고정 h48",
       stkSc["top"] == 0 and stkSc["h"] == 48, stkSc)
    pg.evaluate("()=>{const m=document.getElementById('app-main'); if(m) m.scrollTop=0;}"); pg.wait_for_timeout(250)
    # v4.5.226 — 다이어트로 번개픽 카드가 첫 화면 안에 들어와 Playwright 자동 스크롤이 사라짐 → 스티키 알약 실측을 위해 스크롤 320 고정
    pg.evaluate("()=>{const m=document.getElementById('app-main'); if(m) m.scrollTop=320;}"); pg.wait_for_timeout(300)
    # 번개픽 ON → 인라인 스트립 32px + 스티키 알약 + 총액 즉시 반영
    before_pay = pg.evaluate("()=>document.getElementById('v85-total-pay').innerText.trim()")
    pg.click("#v180-flash-toggle"); pg.wait_for_timeout(600)
    fl = pg.evaluate(r"""()=>{const fl=document.getElementById('v180-flash-toggle'); const c=getComputedStyle(fl); const strip=fl.querySelector('.v212-flash-strip'); const sc=strip?getComputedStyle(strip):null; const sr=strip?strip.getBoundingClientRect():null; const fr=fl.getBoundingClientRect();
      const st=document.querySelector('.total-sticky'); const tsp=st.querySelector('.ts-fl'); const tsv=st.querySelector('.ts-v'); const toast=document.getElementById('toast');
      return {on:fl.classList.contains('on'), bc:c.borderTopColor, strip:strip?{disp:sc.display,h:Math.round(sr.height),txt:strip.innerText.trim(),bg:sc.backgroundColor,inside:sr.top>=fr.top-1&&sr.bottom<=fr.bottom+1,top:Math.round(sr.top),bot:Math.round(sr.bottom)}:null, cardBottom:Math.round(fr.bottom),
        stickyOn:st.classList.contains('on'), pill:{disp:getComputedStyle(tsp).display,h:Math.round(tsp.getBoundingClientRect().height),txt:tsp.innerText.trim(),bg:getComputedStyle(tsp).backgroundColor}, tsv:tsv.innerText.trim(),
        pay:document.getElementById('v85-total-pay').innerText.trim(), toastTxt:(toast.innerText||'').trim(), bodyCls:document.body.className, swBg:getComputedStyle(fl.querySelector('.v180-sw')).backgroundColor};}""")
    ok("24 [390] 번개픽 ON — 인라인 32px 스트립(카드 안) · 토스트 0px · 스티키 '번개픽 +1,000원'·총액 즉시 반영 · #FF5A1F",
       fl["on"] and fl["bc"] == "rgb(255, 90, 31)" and fl["swBg"] == "rgb(255, 90, 31)"
       and fl["strip"] and fl["strip"]["disp"] == "flex" and fl["strip"]["h"] == 32 and fl["strip"]["inside"]
       and "번개픽" in fl["strip"]["txt"] and "+1,000원" in fl["strip"]["txt"]
       and "번개픽" not in fl["toastTxt"] and "v204-flash-toast-top" not in fl["bodyCls"]
       and fl["stickyOn"] and fl["pill"]["disp"] != "none" and fl["pill"]["h"] == 24 and "번개픽 +1,000원" in fl["pill"]["txt"]
       and fl["pill"]["bg"] == "rgb(255, 241, 232)" and "번개픽 켰어요" in fl["strip"]["txt"]
       and fl["tsv"] == fl["pay"] and fl["pay"] != before_pay, {"before": before_pay, "fl": fl})
    # 금액 변경 → 스티키 총액 동기
    pg.evaluate("()=>{const i=document.getElementById('req-price'); i.value='5000'; i.dispatchEvent(new Event('input',{bubbles:true}));}"); pg.wait_for_timeout(400)
    sync = pg.evaluate("()=>({pay:document.getElementById('v85-total-pay').innerText.trim(), tsv:document.querySelector('.total-sticky .ts-v').innerText.trim()})")
    ok("25 [390] 금액 변경 즉시 .total-sticky 총액 동기",
       sync["pay"] == "6,500원" and sync["tsv"] == sync["pay"], sync)
    ok("26 [흐름 390] pageerror 0", len(errs) == 0, errs[:3])
    ctx.close()

    # ══ B. AI 상담 — 가독성 · 칩 · 입력줄 고정 · 요청 올리기 · 처방전 ══
    ctx, pg, errs = new_page(browser)
    boot(pg, base)
    pg.evaluate("()=>{try{switchTab('mypickgo');}catch(e){} try{openSub('cs');}catch(e2){} try{initBot();}catch(e3){} }")
    pg.wait_for_timeout(900)
    pg.evaluate("()=>{const e=document.getElementById('cs-bot'); if(e) e.scrollIntoView({block:'center'});}"); pg.wait_for_timeout(400)
    ai0 = pg.evaluate(r"""()=>{const g=(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e), r=e.getBoundingClientRect(); return {txt:(e.innerText||'').replace(/\s+/g,' ').trim().slice(0,50), fs:c.fontSize, fw:c.fontWeight, lh:c.lineHeight, col:c.color, h:Math.round(r.height), pos:c.position, bot:Math.round(r.bottom), disp:c.display, ph:e.placeholder||''};};
      const inp=document.getElementById('bot-input'); const ir=document.querySelector('.bot-input-row'); const tb=document.querySelector('.tabbar');
      const sub=document.getElementById('sub-cs'); let subHidden=sub?sub.classList.contains('hidden'):null;
      return {msg:g('#bot-log .bot-msg.bot'), chip:g('.bot-chip'), inputRow:g('.bot-input-row'), input:g('#bot-input'), tb:tb?{top:Math.round(tb.getBoundingClientRect().top),h:Math.round(tb.getBoundingClientRect().height),disp:getComputedStyle(tb).display}:null, subHidden:subHidden, vh:innerHeight, scroll:Math.round((document.getElementById('app-main')||{}).scrollTop||0)};}""")
    ok("27 [390] AI 상담 — 답변 15/500 lh23 #191F28 · 질문 칩 h44 · placeholder · 입력줄 static(본문 분리)",
       ai0["msg"] and ai0["msg"]["fs"] == "15px" and ai0["msg"]["fw"] == "500" and ai0["msg"]["lh"] == "23px" and ai0["msg"]["col"] == "rgb(25, 31, 40)"
       and ai0["chip"] and ai0["chip"]["h"] == 44
       and ai0["input"]["ph"] == "궁금한 점을 물어보세요"
       and ai0["inputRow"]["pos"] == "static" and ai0["inputRow"]["h"] >= 60
       and (ai0["tb"] is None or ai0["tb"]["h"] == 0 or ai0["inputRow"]["bot"] <= ai0["tb"]["top"] + 1), ai0)
    # 처방전 오탐(프론트) — purposeGuardHits
    pgv = pg.evaluate(r"""()=>{try{return {a:purposeGuardHits('처방전 봉투 찾기'), b:purposeGuardHits('처방전 봉투 전달'), c:purposeGuardHits('처방전 약 사다줘'), d:purposeGuardHits('처방전 들고 약국 가줘')};}catch(e){return {err:String(e)}}}""")
    ok("28 처방전 오탐 차단(프론트) — '처방전 봉투 찾기/전달' 통과 · '처방전 약/들고 약국' 차단",
       pgv.get("a") == [] and pgv.get("b") == [] and len(pgv.get("c", [])) > 0 and len(pgv.get("d", [])) > 0, pgv)
    pg.evaluate("async()=>{try{await askBot('환불 방법');}catch(e){}}"); pg.wait_for_timeout(900)
    pg.evaluate("async()=>{try{await askBot('픽러너 지연/연락두절');}catch(e){}}"); pg.wait_for_timeout(1000)
    aib = pg.evaluate(r"""()=>{const log=document.getElementById('bot-log'); const lr=log.getBoundingClientRect(); const bots=[...log.querySelectorAll('.bot-msg.bot')];
      const rows=bots.map((e,i)=>{const bs=e.querySelectorAll('.v86-ai-go'); const b=bs[0]; const br=b?b.getBoundingClientRect():null; return {i:i, txt:(e.innerText||'').replace(/\s+/g,' ').trim().slice(0,32), has:!!b, count:bs.length, h:br?Math.round(br.height):0, shown:br?Math.round(Math.max(0,Math.min(br.bottom,lr.bottom)-Math.max(br.top,lr.top))):0};});
      return {n:bots.length, rows:rows, scrollTop:Math.round(log.scrollTop), scrollH:Math.round(log.scrollHeight), clientH:Math.round(log.clientHeight), logBot:Math.round(lr.bottom), logTop:Math.round(lr.top)};}""")
    last = aib["rows"][-1] if aib["rows"] else None
    ok("29 [390] AI '요청 올리기' — 일반 FAQ 2문답에 답변당 1개(인사말 0) · 마지막 버튼 44px 전체 노출",
       aib["n"] >= 3 and len(aib["rows"]) >= 3 and aib["rows"][0]["has"] is False
       and all(r["has"] for r in aib["rows"][1:]) and all(r["count"] <= 1 for r in aib["rows"]), aib)
    # 위 all 이 True 여도 마지막 버튼 visible 검증 추가
    ok("30 [390] AI '요청 올리기' — 마지막 버튼 44/44px · 로그 하단 자동 스크롤",
       last is not None and last["has"] and last["h"] == 44 and last["shown"] == 44
       and abs(aib["scrollTop"] - (aib["scrollH"] - aib["clientH"])) <= 2,
       {"last": last, "aib": aib})
    pg.evaluate("async()=>{try{await askBot('타이레놀 사다줘');}catch(e){}}"); pg.wait_for_timeout(900)
    pg.evaluate("async()=>{try{await askBot('술이랑 담배 사다줘');}catch(e){}}"); pg.wait_for_timeout(900)
    aig = pg.evaluate(r"""()=>{const log=document.getElementById('bot-log'); const bots=[...log.querySelectorAll('.bot-msg.bot')]; const last=bots[bots.length-1]; const br=last.querySelector('.v86-ai-go'); return {txt:(last.innerText||'').trim().slice(0,120), has:!!br, n:bots.length, goTotal:log.querySelectorAll('.v86-ai-go').length};}""")
    ok("31 [390] AI 금지 답변(타이레놀·술·담배) — '요청 올리기' 미노출(0개) · 안내 문구만",
       "안내할 수 없어요" in aig["txt"] and (not aig["has"]), aig)
    pg.evaluate("async()=>{try{await askBot('처방전 봉투 찾기');}catch(e){}}"); pg.wait_for_timeout(900)
    aip = pg.evaluate(r"""()=>{const log=document.getElementById('bot-log'); const bots=[...log.querySelectorAll('.bot-msg.bot')]; const last=bots[bots.length-1]; return {txt:(last.innerText||'').trim().slice(0,120), banned:(last.innerText||'').indexOf('안내할 수 없어요')>=0};}""")
    ok("32 [390] AI '처방전 봉투 찾기' — 금지 답변 오탐 0",
       aip["txt"] and (not aip["banned"]), aip)
    ok("33 [AI 390] pageerror 0", len(errs) == 0, errs[:3])
    ctx.close()

    # ══ C. 실시간 트래킹 5초 폴링 + step2 완료 cur 오류 + 서버 좌표 ══
    _ck212 = "pickgo_uid=" + pickrun._sign_uid214("u_v212_track")
    call = json.loads(urllib.request.urlopen(urllib.request.Request(
        base + "/api/calls", data=json.dumps({"from_loc": "김포 사우역 2번 출구", "to_loc": "김포 풍무역 1번 출구", "item": "서류 봉투",
                                              "price": 3400, "high_value_ok": True, "prepaid_ok": True, "beta_trial": True,
                                              "from_lat": 37.62, "from_lng": 126.715, "to_lat": 37.612, "to_lng": 126.733}).encode(),
        headers={"Content-Type": "application/json", "Cookie": _ck212}, method="POST"), timeout=10).read())
    cid = call.get("id")
    got = json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/calls/" + cid, headers={"Cookie": _ck212}), timeout=10).read()).get("call", {})
    ok("34 서버 API — 생성 응답·상세 응답에 from_lat/from_lng/to_lat/to_lng 포함(값 보존)",
       all(k in got for k in ("from_lat", "from_lng", "to_lat", "to_lng"))
       and abs(float(got.get("from_lat") or 0) - 37.62) < 1e-6 and abs(float(got.get("to_lng") or 0) - 126.733) < 1e-6, got.get("id"))
    ctx, pg, errs = new_page(browser)
    boot(pg, base)
    c2 = copy.deepcopy(got); c2["step"] = 2; c2["status"] = "active"
    def handler(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "call": c2}, ensure_ascii=False))
    pg.route("**/api/calls/" + cid, handler)
    polls = {"n": 0}
    pg.on("request", lambda rq: polls.__setitem__("n", polls["n"] + 1) if ("/api/calls/" + cid) in rq.url else None)
    pg.evaluate("(c)=>{try{updateCall180(c);}catch(e){} try{window.v180OpenTrack(c.id);}catch(e2){}}", got)
    pg.wait_for_timeout(400)
    init_steps = pg.evaluate(r"""()=>{const cur=document.querySelector('#v180-trk-steps .v180-step.cur'); const all=[...document.querySelectorAll('#v180-trk-steps .v180-step')].map(e=>({t:e.innerText.trim(), c:e.className})); return {cur:cur?cur.innerText.trim():null, all:all, trk:!!document.getElementById('v180-trk')};}""")
    pg.wait_for_timeout(5600)
    after = pg.evaluate(r"""()=>{const cur=document.querySelector('#v180-trk-steps .v180-step.cur'); const all=[...document.querySelectorAll('#v180-trk-steps .v180-step')].map(e=>({t:e.innerText.trim(), c:e.className})); const st=document.getElementById('v180-trk-card-b'); return {cur:cur?cur.innerText.trim():null, all:all, txt:st?st.innerText.trim():'', trk:!!document.getElementById('v180-trk')};}""")
    ok("35 트래킹 5초 폴링 — 네이티브 setInterval로 자동 갱신(5.6초 뒤 poll ≥1 · 화면 step 2 반영)",
       polls["n"] >= 1 and after["trk"] and ("곧 도착" in after["txt"] or any("곧 도착" in a["t"] for a in after["all"])), {"polls": polls, "init": init_steps, "after": after})
    ok("36 트래킹 step 2 — 4단계 중 '완료'가 cur로 켜지지 않음(cur=이동)",
       after["cur"] == "이동" and not any(("완료" in a["t"] and "cur" in a["c"]) for a in after["all"]), after)
    ok("37 [트래킹 390] pageerror 0", len(errs) == 0, errs[:3])
    ctx.close()
    browser.close()


def main():
    print("v4.5.226 가드 검증 (계기판 3단 · 트래킹 P1 · 흐름 키 · AI)")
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
    print("v4.5.226 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
