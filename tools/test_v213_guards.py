#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 (루프 3회차) 영구 가드.

  P0-1 3단계 .total-sticky — top 0 · 금액 행이 보이면 숨김(중복 0) · 완전히 벗어난 뒤 24px hysteresis · h48
  P0-2 확정 브랜드색 #FF5A1F 원복(#FF3A1F 0) · +1,000원 알약 #FF5A1F 바탕 + #032456 글씨 · HTML #2F80ED 0
  P1-1 터치 44px — .pm-chip · #cs-bot .bot-chip · .v86-ai-go
  P1-2 1단계 상세주소 신뢰 1줄 '동·호수는 매칭된 픽러너에게만 보여요'(11.5/600 #6B7684)
  P1-3/P1-8 AI '요청 올리기' 한 줄 승계(#req-item/#req-note) · 인사말 답변 버튼 0 · 금지 0 · 일반 FAQ 1
  P1-4 /api/load 공개 목록 — 요청자·배정 픽러너가 아닌 open 픽 좌표 마스킹(0) · 당사자 상세는 원좌표
  P1-5 초안 키 pickrun_req_draft_v128_<uid|guest> · 로그아웃/계정 전환 시 이전 키 삭제
  P2-1 번개픽 ON 카드 1.5px #FF5A1F 테두리 · 스트립 '번개픽 켰어요 · +1,000원' · 부제 2줄 이하
  P2-3 AI .bot-input-row static(본문 스크롤과 분리) · 답변 본문 안 가림 · 탭바 비겹침
  P2-6/P2-7 3단계 동의 4개 통일(h52/r12/#F7F8FA/#E5E8EB) · 번개픽 OFF 토스트가 연락 방법 3버튼 위 12px
  P2-8 주소 검색 숫자 토큰(1번·2번)은 역명 일치 항목에만
  버전 4.5.226 · ?v=45226&b=1&k=226&r=2 · preflight/scope 등록

실행: python3 tools/test_v213_guards.py
"""
import json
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []
PROC = None

os.environ.setdefault("SENTRY_DSN", "")
os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v214-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402

INIT_FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
              "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
              "localStorage.removeItem('pickrun_draft_v180');}catch(e){};"
              "try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){};}")
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:560]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js = src("static/app.v45204.js")
    css = src("static/app.v45204.css")
    html = src("templates/index.html")
    appsrc = src("app.py")
    pf = src("tools/preflight.sh")

    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · 45212 잔존 0 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2
       and "k=212" not in html
       and '|| "4.5.226");' in js and 'window.APP_VERSION || "4.5.226"' in js
       and "test_v213_guards" in pf and "tools/test_v213_guards.py" in src("tools/scope.txt"))

    ok("02 P0-1 3단계 .total-sticky CSS — top 0 · display none + .show · h48 · ts-k 11/600 · ts-v 20/800 · ts-fl #FFF1E8/#B23A0C h24",
       "#w79-step3 > .total-sticky{position:sticky;top:0;z-index:20;display:none;" in css
       and "height:48px;margin:0 -16px -48px;" in css and "#w79-step3 > .total-sticky.show{display:flex}" in css
       and ".total-sticky .ts-k{font-size:11px;font-weight:600;color:#6B7684}" in css
       and ".total-sticky .ts-v{font-size:20px;font-weight:800;color:#191F28;font-variant-numeric:tabular-nums}" in css
       and ".total-sticky .ts-fl{display:none;height:24px;padding:0 10px;align-items:center;border-radius:999px;background:#FFF1E8;color:#B23A0C;font-size:11.5px;font-weight:800}" in css
       and "#FEBC0B" not in css.split(".total-sticky .ts-fl{")[1].split("}")[0]
       and 'el.closest(".total-sticky, .v213-trust")' in js
       and "if((s?b<24:b<0)!==s)st.classList.toggle(\"show\")" in js)

    ok("03 P0-2 확정 브랜드색 — #FF5A1F · #FF3A1F 0 · HTML #2F80ED 0 · 알약 #FF5A1F/#032456 · 1.5px #FF5A1F 테두리",
       "#FF3A1F" not in css and "#FF3A1F" not in html and "#2F80ED" not in html and "#FF5A1F" in css and "#FF5A1F" in html
       and "background: #FF5A1F !important;\n  color: #032456 !important;" in css
       and "border: 1.5px solid #FF5A1F !important;" in css
       and "4.84" in css)

    ok("04 P1-1 터치 44px — .pm-chip · #cs-bot .bot-chip · .v86-ai-go",
       "#w79-step1 .pm-chip{height:44px;min-height:44px;padding:0 14px" in css
       and "#cs-bot .bot-chip{flex:0 0 auto;height:44px;min-height:44px;padding:0 14px" in css
       and ".v86-ai-go { display: inline-flex; align-items: center; justify-content: center; gap: 4px; height: 44px; min-height: 44px;" in css
       and "padding: 0 16px; border-radius: 12px; border: 0; background: var(--v86-yellow)" in css)

    ok("05 P1-2 신뢰 1줄 — #req-to-detail 아래 '동·호수는 매칭된 픽러너에게만 보여요' · 11.5/600 #6B7684 margin-top 6",
       '<p class="v213-trust" id="v213-to-trust">동·호수는 매칭된 픽러너에게만 보여요</p>' in html
       and "#w79-step1 .v213-trust{margin:6px 2px 0;font-size:11.5px;font-weight:600;line-height:1.4;color:#6B7684}" in css)

    ok("06 P1-8 AI — 인사말(ㅎㅎ) 제외 문구 추가 · 금지 답변 3문구 제외 유지",
       '|| _bt.indexOf("ㅎㅎ") >= 0) continue;' in js
       and '_bt.indexOf("안내할 수 없어요") >= 0 || _bt.indexOf("잠깐만요") >= 0 || _bt.indexOf("픽런 AI 안내입니다") >= 0' in js)
    ok("06b P1-3 AI 승계 코드 — 직전 .bot-msg.me 질문 · 물건→#req-item / FAQ→#req-note · 덮어쓰기 0 · input 이벤트",
       'document.querySelectorAll("#bot-log .bot-msg.me")' in js and '$("req-item")' in js and '$("req-note")' in js
       and 'if (_tg && !String(_tg.value || "").trim()) {' in js
       and '_tg.dispatchEvent(new Event("input", { bubbles: true }))' in js)

    ok("07 P1-5 초안 키 — pickrun_req_draft_v128_<uid|guest> · purge · 로그아웃 draft_v128 삭제",
       'function prDraftKey128()' in js and 'return "pickrun_req_draft_v128_" + u;' in js
       and 'if (prLoggedIn69() && myUid && String(myUid) !== "owner") u = String(myUid);' in js
       and 'function prDraftPurge128()' in js and 'window.prDraftPurge128 = prDraftPurge128;' in js
       and 'k.indexOf("pickrun_req_draft_v128") === 0 && k !== cur' in js
       and '/token|auth|user|session|login|draft_v128/i' in js
       and 'window.prDraftPurge128(); } catch (e) {}' in js)

    _flhtml = html.split('id="v180-flash-toggle"')[1][:1200] if 'id="v180-flash-toggle"' in html else ""
    ok("08 P2-1 번개픽 — 스트립 '번개픽 켰어요 · +1,000원' · 부제 '픽러너 +800 · 운영 +200' 1줄(3줄 문구 0)",
       "번개픽 켰어요 · +1,000원" in _flhtml and "픽러너 +800 · 운영 +200" in _flhtml
       and "맨 위 우선 노출" not in _flhtml and "픽러너 +800원 추가 지급" not in _flhtml)

    ok("09 P2-3 AI 입력줄 — static(본문과 분리) · sticky bottom 96 제거",
       "#cs-bot .bot-input-row{padding:10px 12px 12px;background:#FFFFFF;border-top:1px solid #E5E8EB}" in css
       and "position:sticky;bottom:calc(96px + env(safe-area-inset-bottom,0px))" not in css
       and "function fitBot213()" in js)

    ok("10 P2-6 3단계 동의 4개 — h52/r12/#F7F8FA/#E5E8EB (hv-check·v595-fee-check·req-consent-box·req-liab-box)",
       "#w79-step3 .req-submit-card > .v595-fee-check,#w79-step3 .req-submit-card > #req-consent-box.check-box,#w79-step3 .req-submit-card > #req-liab-box.check-box,#w79-step3 .req-submit-card > .hv-check{min-height:52px !important;padding:8px 10px;border-radius:12px;background:#F7F8FA;border:1px solid #E5E8EB}" in css)

    ok("11 P2-7 토스트 — 하단 CTA 위 12px + #contact-pick-top/#v85-total-box 겹침 시 그 위 12px · 170ms 재배치",
       'var _av = ["#contact-pick-top", "#v85-total-box"]' in js
       and '_ar.bottom > window.innerHeight - b - _th && _ar.top < window.innerHeight - b' in js
       and 'setTimeout(function () { try { var te = document.getElementById("toast"); if (te && te.classList.contains("show"))' in js)

    ok("12 P1-4 서버 좌표 마스킹 — 공개 목록 open 픽 0 · demo 예외 · 당사자 상세 원좌표 유지",
       'if (d.get("status") == "open" and not is_demo_call_id(d.get("id"))' in appsrc
       and 'd["from_lat"] = d["from_lng"] = d["to_lat"] = d["to_lng"] = 0' in appsrc)

    ok("13 P2-8 주소 숫자 토큰 — numRe + 역명 일치 항목에만",
       "const numRe = /^\\d+\\s*번(출구)?$/;" in js and "if (hasName && !nameHit) return;" in js)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr213-guard-")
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
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:200]) if "Failed to fetch" not in str(e) else None)  # v4.5.226 — 로컬 오프라인 Nominatim 실패는 환경 노이즈
    return ctx, pg, errs


def boot(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1400)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2300)


def http_json(url, data=None, uid=None):
    hdr = {"Content-Type": "application/json"}
    if uid:
        hdr["Cookie"] = "pickgo_uid=" + pickrun._sign_uid214(uid)
    req = urllib.request.Request(url, data=(json.dumps(data).encode() if data is not None else None), headers=hdr,
                                 method=("POST" if data is not None else "GET"))
    return json.loads(urllib.request.urlopen(req, timeout=15).read())


def api_checks(base):
    """P1-4 — 공개 목록(/api/load)은 당사자가 아닌 open 픽 좌표를 0으로, 상세는 원좌표 유지."""
    owner = "u_owner213a"
    other = "u_other213b"
    c = http_json(base + "/api/calls", {"from_loc": "김포 사우역 2번 출구", "to_loc": "김포 풍무역 1번 출구",
                                        "item": "서류 봉투", "price": 3400, "high_value_ok": True, "prepaid_ok": True,
                                        "beta_trial": True, "from_lat": 37.621234, "from_lng": 126.714321,
                                        "to_lat": 37.612345, "to_lng": 126.733456}, uid=owner)
    cid = c.get("id")
    mine = [x for x in http_json(base + "/api/load", uid=owner).get("calls", []) if x.get("id") == cid]
    anon = [x for x in http_json(base + "/api/load", uid=other).get("calls", []) if x.get("id") == cid]
    detail = http_json(base + "/api/calls/" + str(cid), uid=owner).get("call", {})
    ok("14 P1-4 /api/load — 남(비당사자)의 open 픽은 from/to 좌표 0 · 요청자 본인에겐 원좌표 유지",
       bool(cid) and len(mine) == 1 and len(anon) == 1
       and abs(float(mine[0].get("from_lat") or 0) - 37.621234) < 1e-6
       and abs(float(mine[0].get("to_lng") or 0) - 126.733456) < 1e-6
       and all(float(anon[0].get(k) or 0) == 0 for k in ("from_lat", "from_lng", "to_lat", "to_lng")),
       {"mine": mine[0].get("from_lat") if mine else None, "anon": anon[0] if anon else None})
    ok("15 P1-4 당사자 상세 GET /api/calls/<id> — 원좌표 유지",
       abs(float(detail.get("from_lat") or 0) - 37.621234) < 1e-6 and abs(float(detail.get("to_lat") or 0) - 37.612345) < 1e-6,
       detail.get("id"))


def browser_checks(p, base):
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    # ══ A. 1단계(칩 44 · 신뢰 1줄) → 2단계(주소 검색·초안 키) → 3단계(스티키·번개픽·동의·토스트) ══
    ctx, pg, errs = new_page(browser)
    boot(pg, base)
    pg.click("#tab-center74"); pg.wait_for_timeout(600)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1000)
    pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){} try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>{const d=document.getElementById('v198-s1-more'); if(d) d.open=true;}")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>{try{if(document.getElementById('req-to-detail-wrap').classList.contains('hidden')) window.toggleAddrDetail46('to');}catch(e){}}")
    pg.wait_for_timeout(450)
    s1 = pg.evaluate(r"""()=>{const g=(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e), r=e.getBoundingClientRect(); return {txt:(e.innerText||'').replace(/\s+/g,' ').trim(), fs:c.fontSize, fw:c.fontWeight, col:c.color, h:Math.round(r.height*10)/10, w:Math.round(r.width), disp:c.display, mt:c.marginTop, vis:!!(r.height&&r.width)};};
      const chip=document.querySelector('#w79-step1 .pm-chip'); const cc=chip?getComputedStyle(chip):null; const cr=chip?chip.getBoundingClientRect():null;
      const tr=document.getElementById('v213-to-trust'); const trc=tr?getComputedStyle(tr):null; const trr=tr?tr.getBoundingClientRect():null;
      const prev=document.getElementById('req-to-detail');
      return {chip:chip?{h:Math.round(cr.height), minH:cc.minHeight, pad:cc.paddingLeft, br:cc.borderRadius}:null,
        trust:tr?{txt:tr.textContent.trim(), fs:trc.fontSize, fw:trc.fontWeight, col:trc.color, mt:trc.marginTop, h:Math.round(trr.height), vis:!!(trr.height&&trr.width), after:!!(prev&&prev.compareDocumentPosition(tr)&Node.DOCUMENT_POSITION_FOLLOWING)}:null};}""")
    ok("16 [390] P1-1 .pm-chip 터치 44px (r999 · 좌우 14)",
       s1["chip"] and s1["chip"]["h"] == 44 and s1["chip"]["minH"] == "44px" and s1["chip"]["br"] == "999px" and s1["chip"]["pad"] == "14px", s1)
    ok("17 [390] P1-2 신뢰 1줄 — 문구 · 11.5/600 #6B7684 · margin-top 6px · 한 줄(h<=18) · #req-to-detail 아래",
       s1["trust"] and s1["trust"]["txt"] == "동·호수는 매칭된 픽러너에게만 보여요"
       and s1["trust"]["fs"] == "11.5px" and s1["trust"]["fw"] == "600" and s1["trust"]["col"] == "rgb(107, 118, 132)"
       and s1["trust"]["mt"] == "6px" and s1["trust"]["vis"] and s1["trust"]["h"] <= 18 and s1["trust"]["after"], s1["trust"])

    # 주소 검색 — 숫자 토큰은 역명 일치 항목에만
    for q in ("풍무역 1번", "사우역 2번"):
        pg.evaluate("(q)=>{const i=document.getElementById('req-to'); i.value=q; i.dispatchEvent(new Event('input',{bubbles:true})); try{onAddrInput('to',q);}catch(e){}}", q)
        pg.wait_for_timeout(800)
        s = pg.evaluate("""()=>{const b=document.getElementById('req-to-sugg'); return {vis:!b.classList.contains('hidden'), names:[...b.querySelectorAll('.ai-body b')].map(e=>e.textContent)};}""")
        from_s = str(q).split()[0]
        ok("18 [390] P2-8 주소 '%s' — 무관 역 0 · 역명 일치 항목만" % q,
           s["vis"] and len(s["names"]) >= 1 and all(from_s in n for n in s["names"]), s)

    # 2단계 초안 키(비로그인 _guest)
    pg.evaluate("()=>{try{w79GoStep(2);}catch(e){}}")
    pg.wait_for_timeout(500)
    pg.evaluate("()=>{const i=document.getElementById('req-note'); if(i){i.value='v213 초안'; i.dispatchEvent(new Event('input',{bubbles:true}));}}")
    pg.wait_for_timeout(1300)
    d0 = pg.evaluate("()=>({keys:Object.keys(localStorage).filter(k=>k.indexOf('pickrun_req_draft_v128')===0), logged:prLoggedIn69()})")
    ok("19 [390] P1-5 비로그인 초안 키 — pickrun_req_draft_v128_guest (옛 키 pickrun_req_draft_v128 단독 0)",
       d0["keys"] == ["pickrun_req_draft_v128_guest"] and d0["logged"] is False, d0)
    lg = pg.evaluate("""async()=>{const r=await fetch('/api/auth',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nickname:'초안테스터',birthdate:'19900101'})}); const d=await r.json(); if(d.ok){ myUser=d.user; try{ await syncMe(); }catch(e){} } return {ok:d.ok, uid:myUid};}""")
    pg.wait_for_timeout(500)
    pg.evaluate("()=>{const i=document.getElementById('req-note'); i.value='로그인 초안'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
    pg.wait_for_timeout(1400)
    d1 = pg.evaluate("()=>({keys:Object.keys(localStorage).filter(k=>k.indexOf('pickrun_req_draft_v128')===0), uid:myUid, logged:prLoggedIn69()})")
    ok("20 [390] P1-5 로그인 후 초안 키 — pickrun_req_draft_v128_<uid> 하나만(guest 키 정리)",
       d1["logged"] is True and d1["keys"] == ["pickrun_req_draft_v128_" + str(lg.get("uid"))], {"d1": d1, "lg": lg})
    sw = pg.evaluate("""async()=>{try{localStorage.setItem('pickrun_req_draft_v128_other','{"v":1}');}catch(e){}; try{ await syncMe(); }catch(e){} return Object.keys(localStorage).filter(k=>k.indexOf('pickrun_req_draft_v128')===0);}""")
    ok("21 [390] P1-5 계정 전환 — 다른 계정 키 purged", sw == ["pickrun_req_draft_v128_" + str(lg.get("uid"))], sw)
    lo = pg.evaluate("""async()=>{try{ await logoutAccount(); }catch(e){} return Object.keys(localStorage).filter(k=>k.indexOf('pickrun_req_draft_v128')===0);}""")
    ok("22 [390] P1-5 로그아웃 — 이전 계정 초안 키 삭제", lo == [], lo)
    pg.wait_for_timeout(1200)

    # 3단계 — 새로 부팅해 표준 동선으로 (초안·주소 승계)
    boot(pg, base)
    pg.click("#tab-center74"); pg.wait_for_timeout(600)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1000)
    pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){} try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
    pg.wait_for_timeout(500)
    pg.evaluate("()=>{document.getElementById('req-bar-go').click();}"); pg.wait_for_timeout(700)
    pg.evaluate("()=>{document.querySelector('label.v194-ph-check').click();}"); pg.wait_for_timeout(150)
    pg.evaluate("()=>{document.getElementById('v194-ph-ok').click();}"); pg.wait_for_timeout(900)
    pg.evaluate("()=>{const i=document.getElementById('req-item'); if(i){i.value='케이크'; i.dispatchEvent(new Event('input',{bubbles:true}));}}"); pg.wait_for_timeout(400)
    pg.evaluate("()=>{document.getElementById('req-bar-go').click();}"); pg.wait_for_timeout(2600)
    ok("23 [390] 3단계 진입", pg.evaluate("()=>Number(window.__w79Step)===3"), pg.evaluate("()=>window.__w79Step"))

    seq = [0, 120, 160, 200, 260, 390, 210, 130, 0]
    log = []
    for y in seq:
        pg.evaluate("(y)=>{document.getElementById('app-main').scrollTop=y;}", y)
        pg.wait_for_timeout(300)
        log.append(pg.evaluate("""()=>{const m=document.getElementById('app-main'), st=document.querySelector('#w79-step3 > .total-sticky'), tp=document.querySelector('#v85-total-box .v85-tb-top');
          const sr=st.getBoundingClientRect(), tr=tp.getBoundingClientRect(); const top=document.elementFromPoint(195, 20);
          return {y:Math.round(m.scrollTop), disp:getComputedStyle(st).display, rb:Math.round(tr.bottom), st:[Math.round(sr.top),Math.round(sr.bottom)],
            holeTop: !!(st.compareDocumentPosition(top)&Node.DOCUMENT_POSITION_FOLLOWING||st===top||st.contains(top))};}"""))
    by = {x["y"]: x for x in log}
    ok("24 [390] P0-1 스크롤 0·120·160 — sticky 숨김(금액 행과 이중 노출 0)",
       log[0]["disp"] == "none" and log[1]["disp"] == "none" and log[2]["disp"] == "none", log[:3])
    ok("25 [390] P0-1 스크롤 200·260·390 — sticky top 0 · h48 · 상단 56px 투명 구멍 0(맨 위 요소 = sticky)",
       by[200]["disp"] == "flex" and by[200]["st"] == [0, 48] and by[260]["st"] == [0, 48] and by[390]["st"] == [0, 48]
       and by[390]["holeTop"] is True and by[390]["rb"] < 0, log[3:6])
    ok("26 [390] P0-1 hysteresis 24px — 보인 뒤 되돌아올 때 rb -19(<=24) 유지 → rb 60(>24) 숨김",
       by[210]["disp"] == "flex" and by[130]["disp"] == "none" and by[0]["disp"] == "none", log[6:])
    pg.evaluate("()=>{document.getElementById('app-main').scrollTop=360;}"); pg.wait_for_timeout(320)
    sty = pg.evaluate(r"""()=>{const st=document.querySelector('#w79-step3 > .total-sticky'); const k=st.querySelector('.ts-k'), v=st.querySelector('.ts-v'), f=st.querySelector('.ts-fl');
      const g=e=>{const c=getComputedStyle(e); return {fs:c.fontSize, fw:c.fontWeight, col:c.color, bg:c.backgroundColor, h:Math.round(e.getBoundingClientRect().height), disp:c.display, fvn:c.fontVariantNumeric};};
      return {k:g(k), v:g(v), f:g(f), inl:[k.getAttribute('style')||'', v.getAttribute('style')||'', f.getAttribute('style')||'']};}""")
    ok("27 [390] P0-1 계기판 글자 — ts-k 11/600 #6B7684 · ts-v 20/800 #191F28 tabular · ts-fl #FFF1E8/#B23A0C 11.5 h24 (12px 스윕 예외)",
       sty["k"]["h"] > 0 and sty["k"]["fs"] == "11px" and sty["k"]["fw"] == "600" and sty["k"]["col"] == "rgb(107, 118, 132)"
       and sty["v"]["fs"] == "20px" and sty["v"]["fw"] == "800" and sty["v"]["col"] == "rgb(25, 31, 40)" and "tabular-nums" in sty["v"]["fvn"]
       and sty["f"]["bg"] == "rgb(255, 241, 232)" and sty["f"]["col"] == "rgb(178, 58, 12)" and sty["f"]["fs"] == "11.5px" and sty["f"]["h"] in (0, 24), {"k": sty["k"], "v": sty["v"], "f": sty["f"]})

    pg.evaluate("()=>{document.getElementById('app-main').scrollTop=0;}"); pg.wait_for_timeout(300)
    pg.evaluate("()=>{document.getElementById('v180-flash-toggle').click();}"); pg.wait_for_timeout(800)
    pg.evaluate("()=>{document.getElementById('app-main').scrollTop=360;}"); pg.wait_for_timeout(320)
    flh = pg.evaluate("()=>{const e=document.querySelector('.total-sticky .ts-fl'); const r=e.getBoundingClientRect(); const c=getComputedStyle(e); return {d:c.display, h:Math.round(r.height), txt:e.textContent.trim()};}")
    fl = pg.evaluate(r"""()=>{const e=document.getElementById('v180-flash-toggle'); const c=getComputedStyle(e); const pill=e.querySelector('.v180-fl-r em'); const pc=getComputedStyle(pill);
      const strip=e.querySelector('.v212-flash-strip'); const sc=getComputedStyle(strip); const sr=strip.getBoundingClientRect();
      const sub=e.querySelector('.v180-fl-tx span'); const sc2=getComputedStyle(sub); const sr2=sub.getBoundingClientRect();
      const stf=document.querySelector('.total-sticky .ts-fl'); const scf=getComputedStyle(stf);
      return {tsfDisp:scf.display, tsfH:Math.round(stf.getBoundingClientRect().height), tsfBg:scf.backgroundColor, tsfCol:scf.color, tsfOn:document.querySelector('.total-sticky').classList.contains('on'),
        bc:c.borderTopColor, bw:c.borderTopWidth, pillBg:pc.backgroundColor, pillCol:pc.color, pillTxt:pill.textContent.trim(), pillFs:pc.fontSize,
        stripTxt:strip.textContent.trim(), stripDisp:sc.display, stripH:Math.round(sr.height), subTxt:sub.textContent.trim(), subH:Math.round(sr2.height), subLh:parseFloat(sc2.lineHeight)||16};}""")
    ok("28 [390] P2-1 번개픽 ON — 테두리 #FF5A1F(1.5px CSS) · 알약 #FF5A1F 바탕/#032456 글씨 · 스트립 '번개픽 켰어요 · +1,000원' · 부제 1~2줄",
       fl["bc"] == "rgb(255, 90, 31)" and fl["pillBg"] == "rgb(255, 90, 31)" and fl["pillCol"] == "rgb(3, 36, 86)"
       and "+1,000원" in fl["pillTxt"] and fl["stripDisp"] == "flex" and fl["stripTxt"] == "번개픽 켰어요 · +1,000원" and fl["stripH"] == 32
       and fl["subTxt"] == "픽러너 +800 · 운영 +200" and fl["subH"] <= 36
       and fl["tsfDisp"] in ("inline-flex", "flex") and flh["d"] in ("inline-flex", "flex") and flh["h"] == 24 and "번개픽 +1,000원" in flh["txt"]
       and fl["tsfBg"] == "rgb(255, 241, 232)" and fl["tsfCol"] == "rgb(178, 58, 12)", {"fl": fl, "flh": flh})

    # 3단계 동의 4개
    cons = pg.evaluate(r"""()=>{const out=[]; document.querySelectorAll('#w79-step3 .req-submit-card > label').forEach(e=>{
      if(!/hv-check|v595-fee-check|check-box/.test(e.className)) return; const c=getComputedStyle(e), r=e.getBoundingClientRect();
      out.push({cls:e.className.split(' ')[0], id:e.id||'', h:Math.round(r.height), minH:c.minHeight, br:c.borderRadius, bg:c.backgroundColor, bd:c.borderTopWidth+' '+c.borderTopColor});}); return out;}""")
    ok("29 [390] P2-6 동의 4개 — h>=52 · r12 · #F7F8FA · 1px #E5E8EB (4개 모두)",
       len(cons) == 4 and all(c["h"] >= 52 and c["br"] == "12px" and c["bg"] == "rgb(247, 248, 250)" and c["bd"] == "1px rgb(229, 232, 235)" for c in cons), cons)

    # 토스트 회피 — 연락 방법 3버튼(#contact-pick-top)을 덮지 않는다
    pg.evaluate("()=>{const cp=document.querySelector('#contact-pick-top'); const m=document.getElementById('app-main'); m.scrollTop += Math.round(cp.getBoundingClientRect().top - 671);}")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>{document.getElementById('v180-flash-toggle').click();}"); pg.wait_for_timeout(800)   # OFF
    tsm = pg.evaluate(r"""()=>{const q=s=>document.querySelector(s); const t=q('#toast').getBoundingClientRect(), c=q('#contact-pick-top').getBoundingClientRect(), b=q('#req-bar').getBoundingClientRect();
      const ov=(a,x)=>Math.max(0,Math.min(a.bottom,x.bottom)-Math.max(a.top,x.top))*Math.max(0,Math.min(a.right,x.right)-Math.max(a.left,x.left));
      const R=x=>[Math.round(x.top),Math.round(x.bottom)];
      return {cls:q('#toast').className, txt:q('#toast-msg').textContent, t:R(t), cp:R(c), bar:R(b), ovCp:Math.round(ov(t,c)), ovBar:Math.round(ov(t,b))};}""")
    ok("30 [390] P2-7 번개픽 OFF 토스트 — 연락 방법 3버튼·하단 CTA 안 덮음(겹침 0) · 문구 유지",
       "show" in tsm["cls"] and "오늘 중이면 시간 무관·장거리도 돼요" in tsm["txt"] and tsm["ovCp"] == 0 and tsm["ovBar"] == 0, tsm)
    ok("31 [흐름 390] pageerror 0", len(errs) == 0, errs[:3])
    ctx.close()

    # ══ B. AI 상담 — 인사말 0 · FAQ 1 · 승계 · 입력줄 static ══
    ctx, pg, errs = new_page(browser)
    boot(pg, base)
    pg.evaluate("()=>{try{switchTab('mypickgo');}catch(e){} try{openSub('cs');}catch(e2){} try{initBot();}catch(e3){}}")
    pg.wait_for_timeout(1000)
    ai0 = pg.evaluate(r"""()=>{const chip=document.querySelector('.bot-chip'); const cc=getComputedStyle(chip), cr=chip.getBoundingClientRect();
      const row=document.querySelector('.bot-input-row'); const rc=getComputedStyle(row);
      const log=document.getElementById('bot-log'); const lr=log.getBoundingClientRect();
      const tb=document.querySelector('.tabbar'); const tr=tb?tb.getBoundingClientRect():null;
      return {chipH:Math.round(cr.height), rowPos:rc.position, rowTop:Math.round(row.getBoundingClientRect().top), logBot:Math.round(lr.bottom),
        tbTop:tr?Math.round(tr.top):null, tbH:tr?Math.round(tr.height):0, ua: navigator.userAgent.slice(0,0)};}""")
    ok("32 [390] P1-1/P2-3 AI — 질문 칩 44px · 입력줄 static(로그 아래 · 본문 안 가림)",
       ai0["chipH"] == 44 and ai0["rowPos"] == "static" and ai0["rowTop"] >= ai0["logBot"] - 1, ai0)
    pg.evaluate("async()=>{try{await askBot('안녕하세요');}catch(e){}}"); pg.wait_for_timeout(1100)
    g1 = pg.evaluate("""()=>{const bs=[...document.querySelectorAll('#bot-log .bot-msg.bot')], l=bs[bs.length-1]; return {txt:l.innerText.replace(/\\s+/g,' ').slice(0,40), go:l.querySelectorAll('.v86-ai-go').length};}""")
    ok("33 [390] P1-8 인사말 '안녕하세요' 답변 — '요청 올리기' 버튼 0개", g1["go"] == 0, g1)
    pg.evaluate("async()=>{try{await askBot('환불 방법');}catch(e){}}"); pg.wait_for_timeout(1300)
    f1 = pg.evaluate("""()=>{const bs=[...document.querySelectorAll('#bot-log .bot-msg.bot')], l=bs[bs.length-1]; const b=l.querySelector('.v86-ai-go'); const r=b?b.getBoundingClientRect():null; const log=document.getElementById('bot-log').getBoundingClientRect();
      return {go:l.querySelectorAll('.v86-ai-go').length, h:b?Math.round(r.height):0, minH:b?getComputedStyle(b).minHeight:null, pad:b?getComputedStyle(b).paddingLeft:null, shown:r?Math.round(Math.max(0,Math.min(r.bottom,log.bottom)-Math.max(r.top,log.top))):0, hh:r?Math.round(r.height):0};}""")
    ok("34 [390] P1-1/P1-8 일반 FAQ '환불 방법' — '요청 올리기' 1개 · 44px 전체 노출",
       f1["go"] == 1 and f1["h"] == 44 and f1["minH"] == "44px" and f1["pad"] == "16px" and f1["shown"] == 44, f1)
    # 승계 — FAQ 질문 → #req-note 'AI 상담: 환불 방법'
    pg.evaluate("()=>{const i=document.getElementById('req-item'); if(i) i.value=''; const n=document.getElementById('req-note'); if(n) n.value='';}")
    pg.evaluate("()=>{const g=document.querySelectorAll('#bot-log .v86-ai-go'); g[g.length-1].click();}"); pg.wait_for_timeout(900)
    inh1 = pg.evaluate("()=>({step:Number(window.__w79Step)||0, item:document.getElementById('req-item').value, note:document.getElementById('req-note').value})")
    ok("35 [390] P1-3 AI '요청 올리기' 승계(FAQ) — 1단계 + #req-note 'AI 상담: 환불 방법'",
       inh1["step"] == 1 and inh1["note"] == "AI 상담: 환불 방법" and inh1["item"] == "", inh1)
    # 승계 — 물건 질문 → #req-item 에 그 문장
    pg.evaluate("()=>{try{switchTab('mypickgo');}catch(e){} try{openSub('cs');}catch(e2){} }"); pg.wait_for_timeout(600)
    pg.evaluate("()=>{const i=document.getElementById('req-item'); if(i) i.value=''; const n=document.getElementById('req-note'); if(n) n.value='';}")
    pg.evaluate("async()=>{try{await askBot('우유 사다줘');}catch(e){}}"); pg.wait_for_timeout(1300)
    pg.evaluate("()=>{const g=document.querySelectorAll('#bot-log .v86-ai-go'); g[g.length-1].click();}"); pg.wait_for_timeout(900)
    inh2 = pg.evaluate("()=>({step:Number(window.__w79Step)||0, item:document.getElementById('req-item').value, note:document.getElementById('req-note').value})")
    ok("36 [390] P1-3 AI '요청 올리기' 승계(물건) — #req-item = '우유 사다줘' · #req-note 비움",
       inh2["step"] == 1 and inh2["item"] == "우유 사다줘" and inh2["note"] == "", inh2)
    # 덮어쓰기 0
    pg.evaluate("()=>{try{switchTab('mypickgo');}catch(e){} try{openSub('cs');}catch(e2){} }"); pg.wait_for_timeout(600)
    pg.evaluate("()=>{const i=document.getElementById('req-item'); i.value='기존 물건'; const g=document.querySelectorAll('#bot-log .v86-ai-go'); g[g.length-1].click();}"); pg.wait_for_timeout(900)
    inh3 = pg.evaluate("()=>({item:document.getElementById('req-item').value})")
    ok("37 [390] P1-3 초안 덮어쓰기 0 — 이미 값이 있으면 그대로", inh3["item"] == "기존 물건", inh3)
    # 입력줄 자동 핏 — 질문 뒤 입력줄이 탭바 위에 온전히 보인다
    pg.evaluate("async()=>{try{await askBot('환불 방법');}catch(e){}}"); pg.wait_for_timeout(1200)
    fit = pg.evaluate(r"""()=>{const row=document.querySelector('#cs-bot .bot-input-row').getBoundingClientRect(), tb=document.querySelector('.tabbar').getBoundingClientRect();
      const log=document.getElementById('bot-log').getBoundingClientRect();
      return {rowTop:Math.round(row.top), rowBot:Math.round(row.bottom), tbTop:Math.round(tb.top), logBot:Math.round(log.bottom)};}""")
    ok("38 [390] P2-3 답변 뒤 입력줄 — 탭바 위(하단 <= 탭바 top) · 로그 본문 아래",
       fit["rowBot"] <= fit["tbTop"] and fit["rowBot"] <= fit["tbTop"] + 0 and fit["rowTop"] >= fit["logBot"], fit)
    ok("39 [AI 390] pageerror 0", len(errs) == 0, errs[:3])
    ctx.close()
    browser.close()


def main():
    print("v4.5.226 가드 검증 (sticky·색원복·44px·좌표보안·초안키·토스트)")
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    try:
        static_checks()
        if not base:
            base = start_server()
        api_checks(base)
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
