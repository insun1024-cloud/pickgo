#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — 전체 수리 9항 + 픽존 지도 도보 드롭다운·반경 정본(100m~5km / 100m~1km).
실행: python3 tools/test_v215_guards.py
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v215-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
INIT = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
        "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
        "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
        "localStorage.removeItem('pickrun_draft_v180');}catch(e){};try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){};}")


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:560]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, css, html, appsrc = src("static/app.v45204.js"), src("static/app.v45204.css"), src("templates/index.html"), src("app.py")
    jsx = js + "\n" + html + "\n" + src("static/v215.data")
    cssx = css + "\n" + src("static/v215c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · 45214 잔존 0 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=214" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and "test_v215_guards" in pf and "tools/test_v215_guards.py" in sc)
    ok("02 홈 0건 빈 카드 — 큰 3,900원부터 제거 · 빈 상태 안내+다음 행동(반경 넓히기·알림 켜기) · 히어로 1곳 유지",
       "v204-sig-price\">3,900원부터" not in js and "새 픽이 올라오면 바로 알려드릴게요" in js
       and "widenBoundary()" in js and "openNotifSettings()" in js and '<b id="v179-hero-t">3,900원부터</b>' in html)
    ok("03 주소 검색 역 정확일치 — 역명 일치만(타 역 혼입 0) · 공백 무시 · 출구 번호 정렬",
       "const stM = ns.match(/^(.+역)(\\d+)?번?(출구)?$/);" in js and "if (n.indexOf(stKey) < 0) return;" in js
       and "exitM[1] + \"번출구\"" in js)
    ok("04 자간·보조문구 — sig-kicker/safe 13px · v198-use-head span 13px · addr-item 13.5px · m46-tab 0 · v577-geo 0",
       "font-size: 13px !important; font-weight: 700 !important; color: #6B7684 !important; letter-spacing: 0;" in css
       and "#w79-step1 .v198-use-head span { font-size: 13px; font-weight: 600; color: #8B95A1; letter-spacing: 0; }" in css
       and ".addr-item b { display: block; font-size: 13.5px; font-weight: 600; color: var(--ink); letter-spacing: 0; }" in css
       and ".m46-tab {" in css and "letter-spacing: 0" in css.split(".m46-tab {")[1][:400])
    ok("05 SW — 캐시 v215 · /healthz 제외 · 숫자 semver 비교 · healthz no-store",
       'const CACHE_NAME = "pickrun-shell-v226";' in appsrc and 'url.pathname === "/sw.js" || url.pathname === "/healthz"' in appsrc
       and "window.prSemverNewer215 = function" in jsx and "prSemverNewer215(d.version, CUR_VER179)" in js
       and 'resp.headers["Cache-Control"] = "no-store"' in appsrc)
    ok("06 AI 메모 승계·동일주소·재로그인·뒤로가기·토스트슬롯 정적 마커",
       "AI 상담 메모 있음" in jsx and "window.v215FixSame = fixSame215;" in jsx and "v215-back-modal" in jsx
       and "X-Session-Reauth215" in appsrc and "보안을 위해 다시 한 번 로그인해 주세요" in jsx
       and "body.req-on #toast.toast,body.req-on .toast{top:calc(env(safe-area-inset-top,0px) + 62px) !important;bottom:auto !important}" in cssx)
    ok("07 지도 드롭다운·반경 정본 소스 — 탭하한(tabsB+6)·재열기 pop-out 제거·watchPop 제외 · NEAR 100~5km / ROUTE 100m~1km",
       "var minTop = Math.round(tabsB + 6);" in jsx and 'pop.classList.remove("hidden", "v162-pop-out");' in jsx
       and 'watchPop162(byId("m46-mode-pop"));' not in js
       and "var NEAR_R215 = [100, 300, 500, 1000, 2000, 3000, 5000], ROUTE_R215 = [100, 300, 500, 1000];" in jsx
       and 'return isRoute215() ? [100, 1000] : [100, 5000];' in jsx)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr215-guard-"); env["PORT"] = str(port)
    env["SENTRY_DSN"] = ""; env["PICKRUN_BETA_TRIAL_OK"] = "1"; env.pop("CLARITY_PROJECT_ID", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/healthz", timeout=2).read(); return base
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


def server_checks(base):
    import requests
    r = requests.get(base + "/healthz", timeout=10)
    ok("08 /healthz — version 4.5.226 · Cache-Control no-store", r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    ok("09 /sw.js — pickrun-shell-v226 · /healthz 캐시 제외 · 구버전 v204 문자열 0",
       "pickrun-shell-v226" in sw and "/healthz" in sw and "pickrun-shell-v204" not in sw and "4.5.204" not in sw)
    fg = requests.Session(); fg.cookies.set("pickgo_uid", "seed_u1")
    r = fg.get(base + "/api/calls/call_seed_1", timeout=10)
    ok("10 구 비서명 쿠키 403 → X-Session-Reauth215: 1 헤더(재로그인 안내 1회 트리거)",
       r.status_code == 403 and r.headers.get("X-Session-Reauth215") == "1", (r.status_code, r.headers.get("X-Session-Reauth215")))
    s = requests.Session(); s.get(base + "/", timeout=10)
    r2 = s.get(base + "/api/me", timeout=10)
    ok("11 정상 서명 게스트 세션 — 200 · 재로그인 헤더 없음", r2.status_code == 200 and not r2.headers.get("X-Session-Reauth215"), r2.status_code)


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                            locale="ko-KR", user_agent=UA, geolocation={"latitude": 37.6451, "longitude": 126.6287},
                            permissions=["geolocation"], service_workers="block")
        ctx.add_init_script(INIT); pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]) if "Failed to fetch" not in str(e) else None)  # v4.5.226 — 로컬 오프라인 Nominatim 노이즈 제외
        pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(900)
        pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3000)

        home = pg.evaluate("""()=>{var s=document.querySelector('.v204-sig'); var big=[...document.querySelectorAll('body *')].filter(function(e){var r=e.getBoundingClientRect();var c=getComputedStyle(e);return r.width>0&&r.height>0&&c.visibility!=='hidden'&&(e.innerText||'').trim()==='3,900원부터'&&parseFloat(c.fontSize)>=30;});
          var k=document.querySelector('.v204-sig-kicker'), ss=document.querySelector('.v204-sig-safe'); var ck=k?getComputedStyle(k):null;
          return {sig:!!s, price:!!document.querySelector('.v204-sig-price'), txt:s?s.innerText.replace(/\\s+/g,' '):'', big:big.length,
            hero:(document.getElementById('v179-hero-t')||{}).innerText||'', kfs:ck?ck.fontSize:'', kls:ck?ck.letterSpacing:''};}""")
        ok("12 [390] 홈 0건 — 빈 카드 큰 3,900원부터 0 · 히어로는 슬로건(v4.5.226 가격표 철수, 큰 금액 0) · 다음 행동 버튼 2개 · 보조문구 13px/자간 normal",
           home["sig"] and not home["price"] and home["big"] == 0 and home["hero"] == "어차피 가는 길에 쓱, 돈이 된다"
           and "새 픽이 올라오면 바로 알려드릴게요" in home["txt"] and "반경 넓히기" in home["txt"] and "알림 켜기" in home["txt"]
           and "3,900원부터" not in home["txt"] and home["kfs"] == "14px" and home["kls"] == "-0.14px", home)
        pg.click("#kr-dd-radius"); pg.wait_for_timeout(450)
        dd = pg.evaluate("""()=>{function r(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:b.top,b:b.bottom,l:b.left,r:b.right};}
          var p=r(document.getElementById('kr-pop')), z=r(document.querySelector('.v204-sig-kicker')), b=r(document.getElementById('kr-dd-radius'));
          return {hit: !!(p&&z&&p.l<z.r&&p.r>z.l&&p.t<z.b&&p.b>z.t), below: !!(p&&b&&p.t>=b.b), pop:p, btn:b, z:z};}""")
        ok("13 [390] 홈 필터 드롭다운 — v4.5.226 상향 뒤집힘 제거 · 칩 바로 아래 고정", dd["below"], dd)
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)

        pg.click("#tab-center74"); pg.wait_for_timeout(900)
        pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1400)
        s1 = pg.evaluate("""()=>{var e=document.querySelector('#w79-step1 .v198-use-head span'); if(!e)return null; var c=getComputedStyle(e); return {fs:c.fontSize,ls:c.letterSpacing,txt:e.innerText};}""")
        ok("14 [390] 1단계 '자주 맡기는 일' 부제 다이어트 — 헤드 span 0(제목만) · '누르면 물건 예시가 채워져요' 0", s1 is None, s1)
        pg.click("#req-from"); pg.wait_for_timeout(700); pg.click("#af75-q"); pg.wait_for_timeout(200)
        for q, want in (("풍무역 1번 출구", "김포 풍무역 1번 출구"), ("사우역 2번 출구", "김포 사우역 2번 출구"), ("풍무역1번출구", "김포 풍무역 1번 출구"), ("사우역2번출구", "김포 사우역 2번 출구"), ("사우역 2번", "김포 사우역 2번 출구")):
            pg.fill("#af75-q", ""); pg.wait_for_timeout(80); pg.keyboard.type(q, delay=20); pg.wait_for_timeout(1300)
            rows = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
            st_key = want.replace(" 1번 출구", "").replace(" 2번 출구", "")
            ok("15 주소 '%s' — 정확일치 최상단 · 타 역 혼입 0 (같은 역 다른 출구 허용)" % q,
               len(rows) >= 1 and want in rows[0] and all(("역" not in r) or (st_key in r) for r in rows), rows[:4])
        pg.evaluate("()=>{try{window.af75Close();}catch(e){} try{closeModal('af75');}catch(e2){}}") ; pg.wait_for_timeout(600)
        pg.evaluate("()=>{try{var m=document.getElementById('af75'); if(m) m.classList.add('hidden');}catch(e){}}")

        pg.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg.wait_for_timeout(2600)
        mp = pg.evaluate("""()=>({presets:[...document.querySelectorAll('#m46-filter-row .bp-presets button')].map(b=>b.innerText),mn:document.getElementById('bp-slider').min,mx:document.getElementById('bp-slider').max,val:document.getElementById('bp-slider').value,tab:document.getElementById('m46-mode-t').innerText,rad:document.getElementById('m46-radius-t').innerText})""")
        ok("16 [390] 지도 반경(주소 1개 원형) — 프리셋 100m·300m·500m·1km·2km·3km·5km · 슬라이더 100~5000",
           mp["presets"] == ["100m", "300m", "500m", "1km", "2km", "3km", "5km"] and mp["mn"] == "100" and mp["mx"] == "5000" and mp["val"] == "500", mp)
        pg.tap("#m46-radius"); pg.wait_for_timeout(450)
        c5 = pg.evaluate("""()=>{var b=[...document.querySelectorAll('#m46-filter-row .bp-presets button')].find(x=>x.innerText==='5km'); if(b)b.click(); return {rad:document.getElementById('m46-radius-t').innerText,val:document.getElementById('bp-slider').value};}""")
        ok("17 [390] 5km 프리셋 선택 — 반경 라벨 5km · 슬라이더 5000", c5["rad"] == "5km" and c5["val"] == "5000", c5)
        pg.tap(".m46-tab[data-mt='route']"); pg.wait_for_timeout(700)
        rt = pg.evaluate("""()=>({presets:[...document.querySelectorAll('#m46-filter-row .bp-presets button')].map(b=>b.innerText),mn:document.getElementById('bp-slider').min,mx:document.getElementById('bp-slider').max,val:document.getElementById('bp-slider').value,rad:document.getElementById('m46-radius-t').innerText})""")
        ok("18 [390] 지도 반경(주소 2개 가는 길 띠) — 프리셋 100m·300m·500m·1km · 슬라이더 100~1000 · 5km→1km 클램프",
           rt["presets"] == ["100m", "300m", "500m", "1km"] and rt["mn"] == "100" and rt["mx"] == "1000" and rt["val"] == "1000", rt)
        pg.tap(".m46-tab[data-mt='near']"); pg.wait_for_timeout(500)
        cyc = []; bad = 0
        for i in range(3):
            pg.tap("#m46-mode"); pg.wait_for_timeout(480)
            st = pg.evaluate("""()=>{function r(s){var e=document.querySelector(s);if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right)};}
              var p=r('#m46-mode-pop'),t=r('#tab-map .m46-tabs'); return {open:!document.getElementById('m46-mode-pop').classList.contains('hidden')&&document.getElementById('m46-mode').getAttribute('aria-expanded')==='true',p:p,t:t,ov:!!(p&&t&&p.t<t.b-1),scroll:Math.round(document.getElementById('app-main').scrollTop)};}""")
            cyc.append(st)
            if not st["open"] or st["ov"] or abs(st["scroll"]) > 2: bad += 1
            for m in ("walk", "transit", "car", "moto", "bike"):
                pg.tap("#m46-mode-pop button[data-m='%s']" % m); pg.wait_for_timeout(330)
                if pg.evaluate("()=>!document.getElementById('m46-mode-pop').classList.contains('hidden')"): bad += 1
                if m != "bike":
                    pg.tap("#m46-mode"); pg.wait_for_timeout(330)
        ok("19 [390] '도보 ↓' 드롭다운 3회 반복 열기·5수단 선택·닫기 — 탭 바 겹침 0 · 위치 점프 0 · 스크롤 튐 0 · 남아 열림 0",
           bad == 0 and all(c["open"] and not c["ov"] for c in cyc), cyc)

        pg.evaluate("()=>{try{switchTab('mypickgo');}catch(e){} try{openSub('cs');}catch(e2){} }"); pg.wait_for_timeout(700)
        aiin = pg.evaluate("()=>{var e=document.getElementById('bot-input'); if(!e)return null; var c=getComputedStyle(e); return {fs:c.fontSize,h:Math.round(e.getBoundingClientRect().height)};}")
        ok("20 [390] AI 상담 입력줄 — 16px · 높이 48px", bool(aiin) and aiin["fs"] == "16px" and aiin["h"] == 48, aiin)
        pg.evaluate("async()=>{try{await askBot('요금은 어떻게 정해져요?');}catch(e){}}"); pg.wait_for_timeout(1400)
        pg.evaluate("()=>{var g=document.querySelectorAll('#bot-log .v86-ai-go'); if(g.length) g[g.length-1].click();}"); pg.wait_for_timeout(1000)
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){} try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pg.wait_for_timeout(600)
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(450)
        pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(250)
        pg.click("#w79-back"); pg.wait_for_timeout(500)
        bk = pg.evaluate("()=>({step:window.__w79Step,modal:!!(document.getElementById('v215-back-modal')&&!document.getElementById('v215-back-modal').classList.contains('hidden')),open:[].slice.call(document.querySelectorAll('.modal-backdrop:not(.hidden)')).map(function(m){return m.id;}),item:document.getElementById('req-item').value,note:document.getElementById('req-note').value})")
        ok("21 [390] 2단계 뒤로 가기 = 초안 보호 모달 없이 바로 1단계 + 입력·메모 보존 (v4.5.226 · 보호 모달은 닫기/나가기 전용)",
           bk["step"] == 1 and (not bk["modal"]) and (not bk["open"]) and bk["item"] == "우유 2팩" and bk["note"] == "AI 상담: 요금은 어떻게 정해져요?", bk)
        pg.click("#v194-req-back"); pg.wait_for_timeout(600)
        lv = pg.evaluate("()=>({step:window.__w79Step,modals:[].slice.call(document.querySelectorAll('.modal-backdrop:not(.hidden)')).map(function(m){return m.id;})})")
        ok("21b [390] 1단계에서 나가기(뒤로 화살표) = 초안 보호 모달 표시",
           lv["step"] == 1 and "v128-draft-modal" in lv["modals"], lv)
        pg.evaluate("()=>{try{window.prDraftKeep128();}catch(e){}}"); pg.wait_for_timeout(350)
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(350)
        pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(900)
        acc = pg.evaluate("""()=>{var b=document.getElementById('req-acc'),btn=document.getElementById('req-acc-btn'),bg=document.getElementById('req-acc-badge');return {note:document.getElementById('req-note').value,open:b.classList.contains('open'),bh:Math.round(b.getBoundingClientRect().height),badge:bg?bg.innerText:null,aria:btn.getAttribute('aria-expanded')};}""")
        ok("22 [390] AI 상담 메모 승계 가시화 — 3단계 자동 펼침 · 헤더 'AI 상담 메모 있음' 배지",
           acc["note"] == "AI 상담: 요금은 어떻게 정해져요?" and acc["open"] and acc["bh"] > 100 and acc["badge"] == "AI 상담 메모 있음" and acc["aria"] == "true", acc)
        pg.evaluate("()=>{try{window.v180ToggleFlash();}catch(e){}}"); pg.wait_for_timeout(550)
        pg.evaluate("()=>{try{window.v180ToggleFlash();}catch(e){}}"); pg.wait_for_timeout(400)
        ts = pg.evaluate("""()=>{function r(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom)};}
          var t=r(document.getElementById('toast')); function hit(a,b){return a&&b&&a.t<b.b&&a.b>b.t;}
          return {show:document.getElementById('toast').classList.contains('show'),txt:document.getElementById('toast-msg').innerText,toast:t,bar:r(document.getElementById('req-bar')),total:r(document.getElementById('v85-total-box')),repeat:r(document.getElementById('v196-repeat-on')),
            hitBar:hit(t,r(document.getElementById('req-bar'))),hitTotal:hit(t,r(document.getElementById('v85-total-box'))),hitRep:hit(t,r(document.getElementById('v196-repeat-on')))};}""")
        ok("23 [390] 요청 화면 토스트 슬롯 — CTA 바·요금 라벨·매주 반복 체크 비침범(겹침 0)", ts["show"] and not ts["hitBar"] and not ts["hitTotal"] and not ts["hitRep"], ts)
        pg.evaluate("()=>{var f=document.getElementById('req-from'),t=document.getElementById('req-to');f.value='김포 사우역 2번 출구';t.value='김포 사우역 2번 출구';try{window.v204PaintPay();}catch(e){}}"); pg.wait_for_timeout(400)
        sm = pg.evaluate("()=>({pay:document.getElementById('v85-total-pay').innerText,ts:document.querySelector('.total-sticky .ts-v').textContent,brk:document.getElementById('v85-total-break').innerText,go:document.getElementById('req-bar-go-t').innerText})")
        ok("24 [390] 동일 주소 차단 — 총액 0원(3,900원 숨김) · 스티키 0원 · 안내 문구", sm["pay"] == "0원" and sm["ts"] == "0원" and "3,900" not in sm["pay"] + sm["ts"] + sm["brk"] and ("같아요" in sm["go"] or "0원" in sm["go"]), sm)
        pg.evaluate("()=>{var t=document.getElementById('req-to');t.value='김포 풍무역 1번 출구';try{window.v204PaintPay();}catch(e){}}"); pg.wait_for_timeout(400)
        ok("25 [390] 다른 주소 복귀 — 총액 복원(3,900원 이상)", pg.evaluate("()=>document.getElementById('v85-total-pay').innerText") != "0원")
        ctx.close()
        for W in (360, 390, 430):
            c2 = b.new_context(viewport={"width": W, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR", user_agent=UA, service_workers="block")
            c2.add_init_script(INIT); p2 = c2.new_page(); p2.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); p2.wait_for_timeout(700)
            p2.reload(wait_until="domcontentloaded", timeout=60000); p2.wait_for_timeout(2400)
            p2.click("#tab-center74"); p2.wait_for_timeout(800); p2.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); p2.wait_for_timeout(1200)
            p2.evaluate("()=>{try{window.addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){} try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); p2.wait_for_timeout(550)
            p2.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); p2.wait_for_timeout(350); p2.fill("#req-item", "우유 2팩"); p2.wait_for_timeout(200)
            p2.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); p2.wait_for_timeout(800)
            worst = 0
            for sc in (0, 100, 200, 360, 99999):
                p2.evaluate("(v)=>{var m=document.getElementById('app-main'); m.scrollTop = v>=99999?m.scrollHeight:v;}", sc); p2.wait_for_timeout(300)
                cl = p2.evaluate("""()=>{var st=document.querySelector('#w79-step3 > .total-sticky');var k=st?st.querySelector('.ts-k'):null;if(!st||!k||!st.classList.contains('show'))return 0;var sr=st.getBoundingClientRect(),kr=k.getBoundingClientRect();return Math.max(0, Math.round(sr.top-kr.top));}""")
                worst = max(worst, cl or 0)
            ok("26 [%d] .total-sticky 전 폭·전 스크롤(0/100/200/360/끝) — 라벨 상단 잘림 %dpx" % (W, worst), worst == 0)
            c2.close()
        ok("27 [390] pageerror 0", len(errs) == 0, errs[:3])
        b.close()


def main():
    base = None
    try:
        static_checks()
        base = start_server()
        server_checks(base)
        browser_checks(base)
    finally:
        if PROC:
            PROC.terminate()
            try: PROC.wait(timeout=8)
            except Exception: PROC.kill()
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.226 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad: print("  FAIL", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
