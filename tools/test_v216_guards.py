#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — 3단계 스티키 safe-area · 3단계 다이어트(카드 3개) · 지도 도보/500m 연타 잠금·비겹침 · 가는 길 픽 1회 핸드오프·좌표 유지.
실행: python3 tools/test_v216_guards.py
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v226-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:620]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, css, html, appsrc = src("static/app.v45204.js"), src("static/app.v45204.css"), src("templates/index.html"), src("app.py")
    v216j, v216c = src("static/v226.data"), src("static/v226c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · 45215 잔존 0 · /v226.js 로더 · sw v216 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=215" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc
       and "test_v216_guards" in pf and "tools/test_v216_guards.py" in sc
       and "static/v226.data" in sc and "static/v226c.data" in sc)
    ok("02 ① 스티키 safe-area CSS — env(safe-area-inset-top) 높이/패딩/음수 마진 보정 · 기존 h48·top0 규칙 유지",
       "html body #tab-request #w79-step3 > .total-sticky{height:calc(48px + env(safe-area-inset-top, 0px)) !important;padding-top:env(safe-area-inset-top, 0px) !important;margin-bottom:calc(-48px - env(safe-area-inset-top, 0px)) !important;box-sizing:border-box !important}" in v216c
       and "#w79-step3 > .total-sticky{position:sticky;top:0;z-index:20;display:none;" in css)
    ok("03 ② 3단계 다이어트 CSS — 금액/추천·번개픽·결제 3카드만 테두리 · 안내 3박스는 박스 없는 얇은 회색 줄",
       "html body #tab-request #w79-step3 .req-basic-card{background:transparent !important;border:0 !important;box-shadow:none !important;padding:0 !important;margin:0 !important}" in v216c
       and "html body #tab-request #w79-step3 .v579-paynote{margin:4px 0 14px !important;padding:0 2px !important;border:0 !important;border-radius:0 !important;background:transparent !important" in v216c
       and "html body #tab-request #w79-step3 #v87-minwhy{margin:10px 2px 0 !important;padding:0 !important;border:0 !important;border-radius:0 !important;background:transparent !important" in v216c
       and "html body #tab-request #w79-step3 #v181-paynote{margin:8px 2px 0 !important;padding:0 !important;border:0 !important;border-radius:0 !important;background:transparent !important" in v216c
       and "html body #tab-request #w79-step3 .fee-guard.ok{display:none !important}" in v216c
       and "html body #tab-request #w79-step3 .price-field{gap:0 !important}" in v216c
       and "html body #tab-request #w79-step3 .cp72{margin-bottom:12px !important}" in v216c
       and "html body #tab-request #w79-step3{padding-bottom:126px !important}" in v216c)
    ok("04 ② 법적 고지·수수료 정본 문구 유지 (HTML 원문 보존) — 최소 심부름비 안내 · 안심이용료 중개·2컷 증빙 · 번개픽 +1,000원(픽러너 +800원)",
       'id="fee-guard-text"' in html and "v87-minwhy" in js
       and "안심이용료 500원은 보험료가 아닌" in html and "중개·2컷 증빙 수수료" in html
       and "번개픽 +1,000원(픽러너 +800원)" in html and "#FF5A1F" in css
       and 'id="v180-flash-toggle"' in html and 'id="pp-card"' in html and 'id="reco-fee"' in html)
    ok("05 ③ 지도 연타 잠금·비겹침 소스 — 3열 그리드 팝업 · 반경 칩 유지+프리셋 오버레이 · LOCK_MS 340 · 양방향 단일 열림",
       "display:grid !important;grid-template-columns:repeat(3,minmax(0,1fr)) !important;width:200px !important" in v216c
       and "#tab-map #boundary-panel.radius-open #m46-filter-row #m46-radius" not in v216c
       and "position:absolute !important;left:0 !important;right:0 !important;top:calc(100% + 6px) !important" in v216c
       and "#tab-map #boundary-panel.radius-open #m46-filter-row{position:relative !important}" in v216c
       and "#tab-map #boundary-panel.radius-open #m46-filter-row .bp-presets" in v216c
       and "var LOCK_MS = 340;" in v216j and "window.toggleMapModePop94 = function ()" in v216j
       and "window.m46OpenRadius = function ()" in v216j and "closeRadius216();" in v216j and "closeMode216();" in v216j)
    ok("06 ④ 가는 길 픽 1회 핸드오프 소스 — pr178RouteReady 무력화 · 900ms 후 1회 fit · 같은 경로 재진입 0px · 반경 1km 선클램프",
       "window.pr178RouteReady = function () { try { window.__v216ReadySkip = (window.__v216ReadySkip || 0) + 1; } catch (e) {} };" in v216j
       and "window.__v216RouteFitDone[routeKey216()]" in v216j and "}, 900);" in v216j
       and "window.__v216RadiusClampNoFit" in v216j and "window.__v216MapState = function ()" in v216j)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr216-guard-"); env["PORT"] = str(port)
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
    ok("07 /healthz — version 4.5.226 · Cache-Control no-store", r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v226.js?v=45226&b=1&k=226&r=2", timeout=10)
    rc = requests.get(base + "/v226.css?v=45226&b=1&k=226&r=2", timeout=10)
    r_old = requests.get(base + "/v215.js", timeout=10)
    ok("08 /sw.js 캐시 pickrun-shell-v226 · /v226.js 200(핸드오프 코드) · /v226.css 200(safe-area) · 구 /v215.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v215" not in sw
       and rj.status_code == 200 and "__v216MapState" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and "safe-area-inset-top" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844):
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        locale="ko-KR", user_agent=UA, geolocation={"latitude": 37.6451, "longitude": 126.6287},
                        permissions=["geolocation"], service_workers="block")
    pg = ctx.new_page()
    return ctx, pg


def boot_clean(pg, base, route_setup=None):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    if route_setup:
        pg.evaluate(route_setup)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(2500)


def open_step3(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(800)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1200)
    pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){} try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
    pg.wait_for_timeout(550)
    pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(350)
    pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(220)
    pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(900)


ST3_JS = r"""()=>{
  function r(s){var e=document.querySelector(s); if(!e)return null; var b=e.getBoundingClientRect(); var c=getComputedStyle(e);
    return {x:Math.round(b.left),w:Math.round(b.width),t:Math.round(b.top),b:Math.round(b.bottom),h:Math.round(b.height),
      bg:c.backgroundColor,bt:c.borderTopWidth,bb:c.borderBottomWidth,bts:c.borderTopStyle,rad:c.borderRadius,disp:c.display,
      txt:(e.innerText||'').replace(/\s+/g,' ').trim()};}
  var st=document.querySelector('#w79-step3 > .total-sticky');
  return {total:r('#v85-total-box'), paynote:r('#w79-step3 .v579-paynote'), amount:r('#w79-step3 .amount-card'), minwhy:r('#v87-minwhy'),
    reco:r('#reco-fee'), fee:r('#fee-guard'), feeTxt:r('#fee-guard-text'), legal:r('#v181-paynote'), flash:r('#v180-flash-toggle'), pp:r('#pp-card'),
    cp72:r('.cp72'), opt:r('.cp72-opt'), sticky:r('#w79-step3 > .total-sticky'), tsK:r('#w79-step3 > .total-sticky .ts-k'), tsV:r('#w79-step3 > .total-sticky .ts-v'),
    step3Pad:getComputedStyle(document.getElementById('w79-step3')).paddingBottom,
    em:r('.v180-fl-r em'), pillBg:getComputedStyle(document.querySelector('.v180-fl-r em')).backgroundColor,
    pillCol:getComputedStyle(document.querySelector('.v180-fl-r em')).color,
    scroll:Math.round(document.getElementById('app-main').scrollTop)};
}"""


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])

        # ══ A. 3단계 — 스티키 유지 + 다이어트 + safe-area 32 시뮬레이션 ══
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); open_step3(pg)
        d0 = pg.evaluate(ST3_JS)
        ok("09 [390] ③ 3단계 다이어트 실측 — [v4.5.226] 금액·추천은 무테두리 연회색 면(#F6F7F9) 1장으로 부착(간격 0px) · 번개픽·결제만 테두리",
           d0["amount"]["x"] == 16 and d0["amount"]["w"] == 358 and d0["amount"]["bt"] == "0px" and d0["amount"]["bg"] == "rgb(246, 247, 249)"
           and d0["reco"]["x"] == 16 and d0["reco"]["w"] == 358 and d0["reco"]["t"] == d0["amount"]["b"] and d0["reco"]["bb"] == "0px" and d0["reco"]["bg"] == "rgb(246, 247, 249)"
           and d0["flash"]["x"] == 16 and d0["flash"]["w"] == 358 and d0["flash"]["bt"] != "0px"
           and d0["pp"]["x"] == 16 and d0["pp"]["w"] == 358 and d0["pp"]["bt"] != "0px", d0)
        ok("10 [390] ② 안내 3박스 → 박스 없는 얇은 회색 줄 — paynote 회색 글 · 최소 안내 박스 제거 · 안심이용료 고지 박스 제거 · ok 가드 숨김",
           d0["paynote"]["bg"] == "rgba(0, 0, 0, 0)" and d0["paynote"]["bt"] == "0px"
           and d0["minwhy"]["bg"] == "rgba(0, 0, 0, 0)" and d0["minwhy"]["bt"] == "0px"
           and d0["legal"]["bg"] == "rgba(0, 0, 0, 0)" and d0["legal"]["bt"] == "0px"
           and d0["fee"]["disp"] == "none", {k: d0[k] for k in ("paynote", "minwhy", "legal", "fee")})
        ok("11 [390] ② 법적 고지·수수료 문구 유지 — 최소 4,000원 · 안심이용료 500원 중개·2컷 증빙 · 번개픽 +1,000원(픽러너 +800원) · #FF5A1F 알약",
           "최소 심부름비는 4,000원" in d0["minwhy"]["txt"] and "최소 4,000원" in d0["feeTxt"]["txt"]
           and "안심이용료 500원" in d0["legal"]["txt"] and "중개·2컷 증빙 수수료" in d0["legal"]["txt"]
           and "번개픽 +1,000원(픽러너 +800원)" in d0["legal"]["txt"]
           and d0["pillBg"].replace(" ", "") == "rgb(255,90,31)" and d0["pillCol"].replace(" ", "") == "rgb(3,36,86)", d0)
        ok("12 [390] ② 연락 허락 버튼 44px · 하단 여백 확보(cp72 margin-bottom 12 · step3 padding-bottom 126 = 기존 108+18)",
           d0["opt"]["h"] >= 44 and d0["step3Pad"] == "126px" and d0["cp72"]["h"] >= 90, {"opt": d0["opt"], "pad": d0["step3Pad"], "cp72": d0["cp72"]})
        ok("13 [390] ① safe-area 0 — 스크롤 0 숨김 유지 · 스크롤 360에서 top 0 · h48 (기존 동작 회귀 0)",
           d0["sticky"]["disp"] == "none", d0["sticky"])
        pg.evaluate("()=>{document.getElementById('app-main').scrollTop=360;}"); pg.wait_for_timeout(350)
        s0 = pg.evaluate(ST3_JS)
        ok("13b [390] ① safe-area 0 스크롤 360 — sticky top 0 · h48",
           s0["sticky"]["disp"] == "flex" and s0["sticky"]["t"] == 0 and s0["sticky"]["h"] == 48, s0["sticky"])
        # safe-area 32px 시뮬레이션(CDP)
        cdp = ctx.new_cdp_session(pg)
        cdp.send("Emulation.setSafeAreaInsetsOverride", {"insets": {"top": 32, "bottom": 0, "left": 0, "right": 0}})
        pg.wait_for_timeout(450)
        s32 = pg.evaluate(ST3_JS)
        ok("14 [390·safe-area 32px 시뮬] ① 스티키 — top 0 · 높이 80(48+32) · 라벨 ts-k/ts-v 상단 ≥32px(상태바 침범 0) · 값 유지",
           s32["sticky"]["disp"] == "flex" and s32["sticky"]["t"] == 0 and s32["sticky"]["h"] == 80
           and s32["tsK"]["t"] >= 32 and s32["tsV"]["t"] >= 32 and "4,500원" in s32["tsV"]["txt"], {"st": s32["sticky"], "k": s32["tsK"], "v": s32["tsV"]})
        ok("15 [390] pageerror 0 (3단계)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ B. 데스크톱 1280×800 확인 ══
        ctxd = b.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1, is_mobile=False, has_touch=False, locale="ko-KR")
        pgd = ctxd.new_page(); pgd.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pgd.wait_for_timeout(600)
        pgd.evaluate(FLAGS_JS); pgd.reload(wait_until="domcontentloaded", timeout=60000); pgd.wait_for_timeout(2300)
        pgd.evaluate("()=>{try{switchTab('request');}catch(e){} setTimeout(function(){try{openStart89();}catch(e){}},40);}")
        pgd.wait_for_timeout(900)
        pgd.evaluate("()=>{try{addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
        pgd.wait_for_timeout(500)
        pgd.evaluate("()=>{try{w79GoStep(2);}catch(e){}}"); pgd.wait_for_timeout(300); pgd.fill("#req-item", "우유 2팩"); pgd.wait_for_timeout(200)
        pgd.evaluate("()=>{try{w79GoStep(3);}catch(e){}}"); pgd.wait_for_timeout(800)
        pgd.evaluate("()=>{var m=document.getElementById('app-main'); m.scrollTop=(m.scrollHeight||0);}"); pgd.wait_for_timeout(300)
        pgd.evaluate("()=>{var m=document.getElementById('app-main'); m.scrollTop=380;}"); pgd.wait_for_timeout(350)
        dd = pgd.evaluate("""()=>{var st=document.querySelector('#w79-step3 > .total-sticky'); var b=st.getBoundingClientRect(); var k=st.querySelector('.ts-k').getBoundingClientRect();
          return {disp:getComputedStyle(st).display, t:Math.round(b.top), h:Math.round(b.height), kt:Math.round(k.top)};}""")
        pgd.evaluate("()=>{var m=document.getElementById('app-main'); m.scrollTop=520;}"); pgd.wait_for_timeout(300)
        dd2 = pgd.evaluate("""()=>{var st=document.querySelector('#w79-step3 > .total-sticky'); var b=st.getBoundingClientRect(); var k=st.querySelector('.ts-k').getBoundingClientRect();
          return {disp:getComputedStyle(st).display, t:Math.round(b.top), h:Math.round(b.height), kt:Math.round(k.top)};}""")
        ok("16 [데스크톱 1280×800] ① 스티키 — h48 · 스크롤 380/520 모두 같은 위치 고정(이동 0) · 라벨 잘림 0",
           dd["disp"] == "flex" and dd["h"] == 48 and dd["t"] >= 0 and dd["kt"] >= dd["t"]
           and dd2["t"] == dd["t"] and dd2["h"] == 48 and dd2["kt"] >= dd2["t"], {"a": dd, "b": dd2})
        ctxd.close()

        # ══ C. 지도 — 도보 ↓ / 500m ↓ 1회·2연타·3연타·교차연타 ══
        for W, H in ((390, 844), (360, 800)):
            ctx2, pg2 = new_mobile(b, base, W, H); errs2 = []
            pg2.on("pageerror", lambda e: errs2.append("PAGEERR:" + str(e)[:220]))
            boot_clean(pg2, base)
            pg2.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg2.wait_for_timeout(2800)

            def tap_xy(x, y):
                pg2.touchscreen.tap(x, y)

            def center_xy(sel):
                return pg2.evaluate("(s)=>{var e=document.querySelector(s);var b=e.getBoundingClientRect();return [b.left+b.width/2,b.top+b.height/2];}", sel)

            def pop_state():
                return pg2.evaluate("""()=>{function R(s){var e=document.querySelector(s); if(!e)return null; var b=e.getBoundingClientRect(); var c=getComputedStyle(e);
                    if(c.display==='none'||c.visibility==='hidden'||b.width<1||b.height<1)return null; return {l:Math.round(b.left),t:Math.round(b.top),r:Math.round(b.right),b:Math.round(b.bottom),w:Math.round(b.width),h:Math.round(b.height)};}
                  function ov(a,x){if(!a||!x)return 0; return Math.max(0,Math.min(a.r,x.r)-Math.max(a.l,x.l))*Math.max(0,Math.min(a.b,x.b)-Math.max(a.t,x.t));}
                  var pop=R('#m46-mode-pop'), btn=R('#m46-mode'), rad=R('#m46-radius'), tabs=R('#tab-map .m46-tabs'), tabbar=R('.tabbar'), pres=R('#m46-filter-row .bp-presets');
                  var m=document.getElementById('app-main');
                  return {popOpen:!document.getElementById('m46-mode-pop').classList.contains('hidden'), radiusOpen:document.getElementById('boundary-panel').classList.contains('radius-open'),
                    pop:pop, btn:btn, rad:rad, tabs:tabs, tabbar:tabbar, pres:pres, modeTxt:document.getElementById('m46-mode-t').innerText, radTxt:document.getElementById('m46-radius-t').textContent,
                    scroll:Math.round(m?m.scrollTop:0), winScroll:Math.round(window.scrollY||0),
                    ovBtn:ov(pop,btn), ovRad:ov(pop,rad), ovTabs:ov(pop,tabs), ovTabbar:ov(pop,tabbar),
                    ovPTabs:ov(pres,tabs), ovPTabbar:ov(pres,tabbar), ovPRad:ov(pres,rad), ovPMode:ov(pres,btn)};}""")

            def reset_panels():
                pg2.evaluate("()=>{try{var p=document.getElementById('m46-mode-pop'); if(p&&!p.classList.contains('hidden')) document.getElementById('m46-mode').click();}catch(e){} }")
                pg2.wait_for_timeout(420)
                pg2.evaluate("()=>{try{var bp=document.getElementById('boundary-panel'); if(bp&&bp.classList.contains('radius-open')) document.getElementById('m46-radius').click();}catch(e){} }")
                pg2.wait_for_timeout(420)

            reset_panels()
            # 1회 탭 도보
            c = center_xy("#m46-mode"); tap_xy(c[0], c[1]); pg2.wait_for_timeout(420)
            st1 = pop_state()
            ok("17 [%d] ③ 도보 ↓ 1회 — 열림 · 버튼/반경 칩/상단 탭/하단 탭바 겹침 0px · 스크롤 점프 0" % W,
               st1["popOpen"] and st1["pop"] is not None and st1["ovBtn"] == 0 and st1["ovRad"] == 0 and st1["ovTabs"] == 0 and st1["ovTabbar"] == 0
               and st1["tabs"]["b"] <= st1["pop"]["t"] and st1["pop"]["b"] <= st1["tabbar"]["t"] and st1["scroll"] == 0 and st1["winScroll"] == 0, st1)
            reset_panels()
            # 2연타 80/150/200
            gl = []
            for gap in (80, 150, 200):
                c = center_xy("#m46-mode"); tap_xy(c[0], c[1]); pg2.wait_for_timeout(gap); tap_xy(c[0], c[1]); pg2.wait_for_timeout(420)
                gl.append(pop_state())
                reset_panels()
            ok("18 [%d] ③ 도보 ↓ 2연타(80/150/200ms) — 팝업 유지(튕김 0) · 선택 '도보' 유지 · 스크롤 점프 0" % W,
               all(g["popOpen"] and g["modeTxt"] == "도보" and g["scroll"] == 0 for g in gl), gl)
            # 3연타
            c = center_xy("#m46-mode")
            for _ in range(3):
                tap_xy(c[0], c[1]); pg2.wait_for_timeout(80)
            pg2.wait_for_timeout(420); g3 = pop_state(); reset_panels()
            ok("19 [%d] ③ 도보 ↓ 3연타(80ms) — 팝업 유지 · '도보' 유지 · 스크롤 점프 0" % W,
               g3["popOpen"] and g3["modeTxt"] == "도보" and g3["scroll"] == 0, g3)
            # 500m 1회
            c = center_xy("#m46-radius"); tap_xy(c[0], c[1]); pg2.wait_for_timeout(420)
            r1 = pop_state()
            ok("20 [%d] ③ 500m ↓ 1회 — 프리셋 7개 열림 · 프리셋 오버레이가 상단 탭/하단 탭바/도보 버튼 비겹침 0px · 반경 500m 유지" % W,
               r1["radiusOpen"] and r1["radTxt"] == "500m" and r1["pres"] is not None and r1["pres"]["w"] >= 200
               and r1["ovPTabs"] == 0 and r1["ovPTabbar"] == 0 and r1["ovPRad"] == 0 and r1["ovPMode"] == 0 and r1["scroll"] == 0, r1)
            reset_panels()
            # 2연타 80/150/200
            rl = []
            for gap in (80, 150, 200):
                c = center_xy("#m46-radius"); tap_xy(c[0], c[1]); pg2.wait_for_timeout(gap); tap_xy(c[0], c[1]); pg2.wait_for_timeout(420)
                rl.append(pop_state())
                reset_panels()
            ok("21 [%d] ③ 500m ↓ 2연타(80/150/200ms) — 프리셋 유지 · 반경 500m 유지(100m 오선택 0) · 스크롤 점프 0" % W,
               all(g["radiusOpen"] and g["radTxt"] == "500m" and g["pres"] is not None and g["scroll"] == 0 for g in rl), rl)
            # 3연타
            c = center_xy("#m46-radius")
            for _ in range(3):
                tap_xy(c[0], c[1]); pg2.wait_for_timeout(80)
            pg2.wait_for_timeout(420); r3 = pop_state(); reset_panels()
            ok("22 [%d] ③ 500m ↓ 3연타(80ms) — 프리셋 유지 · 반경 500m 유지 · 스크롤 점프 0" % W,
               r3["radiusOpen"] and r3["radTxt"] == "500m" and r3["scroll"] == 0, r3)
            # 교차 연타 도보→500m→도보
            cm = center_xy("#m46-mode"); cr = center_xy("#m46-radius")
            tap_xy(cm[0], cm[1]); pg2.wait_for_timeout(100); tap_xy(cr[0], cr[1]); pg2.wait_for_timeout(100); tap_xy(cm[0], cm[1]); pg2.wait_for_timeout(520)
            cx = pop_state()
            ok("23 [%d] ③ 교차 연타(도보→500m→도보) — 한쪽만 열림(동시 열림 0) · 최종 도보 팝업 · 겹침 0 · 스크롤 0" % W,
               cx["popOpen"] and (not cx["radiusOpen"]) and cx["ovBtn"] == 0 and cx["ovRad"] == 0 and cx["ovTabs"] == 0 and cx["ovTabbar"] == 0 and cx["scroll"] == 0, cx)
            reset_panels()
            ok("24 [%d] 지도 pageerror 0" % W, len(errs2) == 0, errs2[:3])
            ctx2.close()

        # ══ D. 가는 길 픽 — 경로 없음(점프 0) · 반경 2km 클램프(점프 0) · 실제 경로(1회만) · 3회 순환 ══
        ctx3, pg3 = new_mobile(b, base); errs3 = []
        pg3.on("pageerror", lambda e: errs3.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg3, base)
        pg3.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg3.wait_for_timeout(2800)

        def map_state():
            return pg3.evaluate("()=>({c:window.__v216MapState(), rs:window.__v216RouteState()})")

        def wait_stable(pg, ms=300, tries=14):
            prev = pg.evaluate("()=>window.__v216MapState()")
            for _ in range(tries):
                pg.wait_for_timeout(ms); cur = pg.evaluate("()=>window.__v216MapState()")
                if prev and cur and abs(prev["lat"] - cur["lat"]) < 1e-9 and abs(prev["lng"] - cur["lng"]) < 1e-9 and prev["zoom"] == cur["zoom"]:
                    return cur
                prev = cur
            return prev

        def px_dist(a, b2):
            if not a or not b2: return 1e9
            z = a["zoom"]
            ppd = (256.0 * (2.0 ** z)) / 360.0
            dx = abs(a["lng"] - b2["lng"]) * ppd * (abs(a["lat"]) * 3.14159265 / 180.0 and __import__("math").cos(a["lat"] * 3.14159265 / 180.0) or 1.0)
            dy = abs(a["lat"] - b2["lat"]) * ppd
            return (dx * dx + dy * dy) ** 0.5

        c0 = wait_stable(pg3)
        pg3.tap('.m46-tab[data-mt="route"]')
        samples = []
        for _ in range(16):
            pg3.wait_for_timeout(100); samples.append(map_state())
        c1 = map_state()
        rs = c1["rs"]; c1c = c1["c"]
        ok("25 [390] ④ 경로 없음 — 가는 길 픽 눌러도 지도 중심/줌 이동 0px(최대 이동 <1px · 1.6초 샘플 모두 동일) · fit 0 · 경로 상태 null",
           all(px_dist(s["c"], c0) < 1.0 and s["c"]["zoom"] == c0["zoom"] for s in samples)
           and all(s["c"] == samples[0]["c"] for s in samples) and px_dist(c1c, c0) < 1.0 and rs["fitCount"] == 0 and rs["fit2"] == 0 and (not rs["has"]),
           {"c0": c0, "c1": c1c, "px": round(px_dist(c0, c1c), 3), "rs": rs, "s": samples[:2]})
        seq = []
        for i in range(3):
            pg3.tap('.m46-tab[data-mt="near"]'); pg3.wait_for_timeout(300); seq.append(map_state()["c"])
            pg3.tap('.m46-tab[data-mt="route"]'); pg3.wait_for_timeout(300); seq.append(map_state()["c"])
        pg3.wait_for_timeout(1300); c2 = map_state()
        ok("26 [390] ④ 경로 없음 내 주변↔가는 길 3회 연속 전환(300ms) + 도보/500m 연타 조합 — 좌표 튐 0px(모든 샘플 동일) · fit 0 · 스크롤 0",
           all(x == seq[0] for x in seq) and c2["c"] == seq[0] and px_dist(seq[0], c0) < 1.0 and c2["rs"]["fitCount"] == 0 and c2["rs"]["fit2"] == 0,
           {"seq": seq[:2], "c2": c2["c"], "px": round(px_dist(seq[0], c0), 3), "rs": c2["rs"]})
        # 반경 2km → 경로 없음 route 전환 시 클램프해도 카메라 0
        pg3.tap('.m46-tab[data-mt="near"]'); pg3.wait_for_timeout(400)
        pg3.evaluate("()=>{try{document.getElementById('m46-radius').click();}catch(e){}}"); pg3.wait_for_timeout(450)
        pg3.evaluate("()=>{var b=[...document.querySelectorAll('#m46-filter-row .bp-presets button')].find(x=>x.innerText==='2km'); if(b)b.click();}"); pg3.wait_for_timeout(1500)
        pre = wait_stable(pg3); rr = pg3.evaluate("()=>document.getElementById('m46-radius-t').innerText")
        pg3.tap('.m46-tab[data-mt="route"]'); pg3.wait_for_timeout(1500)
        postm = map_state(); post = postm["c"]; rr2 = pg3.evaluate("()=>document.getElementById('m46-radius-t').innerText")
        ok("27 [390] ④ 반경 2km → 가는 길 픽(경로 없음) — 1km 클램프돼도 지도 중심/줌 이동 0px (반경 fit 미발동)",
           rr == "2km" and rr2 == "1km" and px_dist(pre, post) < 1.0 and pre["zoom"] == post["zoom"]
           and postm["rs"]["fit2"] == 0 and postm["rs"]["fitCount"] == 0,
           {"pre": pre, "post": post, "px": round(px_dist(pre, post), 3), "rr": rr, "rr2": rr2, "rs": postm["rs"]})
        ok("28 [390] 경로 없음 흐름 pageerror 0", len(errs3) == 0, errs3[:3])
        ctx3.close()

        ctx4, pg4 = new_mobile(b, base); errs4 = []
        pg4.on("pageerror", lambda e: errs4.append("PAGEERR:" + str(e)[:220]))
        ROUTE_SETUP = ("()=>{try{localStorage.setItem('pickgo_route', JSON.stringify({from:'현재 위치', to:'김포 사우역 2번 출구'}));"
                       "localStorage.setItem('pickrun_geo_cache', JSON.stringify({'김포 사우역 2번 출구':{lat:37.620752,lng:126.720297},'현재 위치':{lat:37.5260,lng:126.8750}}));"
                       "localStorage.setItem('pickrun_last_geo', JSON.stringify({lat:37.5260,lng:126.8750,at:Date.now()}));}catch(e){}}")
        pg4.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg4.wait_for_timeout(600)
        pg4.evaluate(FLAGS_JS); pg4.evaluate(ROUTE_SETUP)
        ctx4.set_geolocation({"latitude": 37.5260, "longitude": 126.8750})
        pg4.reload(wait_until="domcontentloaded", timeout=60000); pg4.wait_for_timeout(2400)
        pg4.evaluate(ROUTE_SETUP)
        pg4.reload(wait_until="domcontentloaded", timeout=60000); pg4.wait_for_timeout(2600)
        pg4.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg4.wait_for_timeout(3000)

        def map4():
            return pg4.evaluate("()=>({c:window.__v216MapState(), rs:window.__v216RouteState()})")

        before = wait_stable(pg4, 250, 12)
        myr = pg4.evaluate("()=>{try{return {from:myRoute.from,to:myRoute.to};}catch(e){return null;}}")
        pg4.tap('.m46-tab[data-mt="route"]')
        tr = []
        for i in range(16):
            pg4.wait_for_timeout(100); m = map4(); tr.append({"c": m["c"], "fc": m["rs"]["fitCount"], "f2": m["rs"]["fit2"]})
        pg4.wait_for_timeout(700)
        finm = map4(); fin = finm["c"]; rsf = finm["rs"]
        pre_fit = [x["c"] for x in tr if x["fc"] == 0]
        early_still = len(pre_fit) >= 6 and all(px_dist(x, before) < 1.0 and x["zoom"] == before["zoom"] for x in pre_fit) and all(x == pre_fit[0] for x in pre_fit)
        latem = [x for x in tr if x["fc"] > 0]
        settle_stable = len(latem) >= 2 and all(x["c"] == fin for x in latem[-3:])
        moved = px_dist({"lat": 0, "lng": 0, "zoom": 0}, {"lat": 0, "lng": 0, "zoom": 0}) == 0 and (abs(fin["lat"] - before["lat"]) > 1e-3 or abs(fin["lng"] - before["lng"]) > 1e-3)
        in_box = 37.50 <= fin["lat"] <= 37.65 and 126.68 <= fin["lng"] <= 126.90
        ok("29 [390] ④ 실제 경로(목동→김포 사우) — 전환 직후 0.8초간 이동 0 → 레이아웃 고정 뒤 딱 1회만 부드럽게 이동(총 fit 1회) · 도착 후 흔들림 0",
           myr and myr["to"] == "김포 사우역 2번 출구" and early_still and rsf["fitCount"] == 1 and rsf["fit2"] <= 12 and settle_stable and moved and in_box and rsf["has"] and rsf["pts"] > 10,
           {"myr": myr, "before": before, "fin": fin, "rsf": rsf, "n": len(tr), "early": early_still, "late": len(latem)})
        ok("30 [390] ④ 실제 경로 — 전환 중간 샘플(1.7초)에서 fit2 단계 증가가 0→9 한 번뿐(연속 재-fit 0) · ready 강제 fit 재발 0",
           [x["f2"] for x in tr].count(0) >= 7 and len(set(x["f2"] for x in tr)) <= 2 and max(x["f2"] for x in tr) <= 12 and rsf["readySkip"] >= 1,
           {"f2": [x["f2"] for x in tr], "skip": rsf["readySkip"]})
        c_after = fin
        seqc = []
        for i in range(3):
            pg4.tap('.m46-tab[data-mt="near"]'); pg4.wait_for_timeout(320); seqc.append(map4()["c"])
            pg4.tap('.m46-tab[data-mt="route"]'); pg4.wait_for_timeout(320); seqc.append(map4()["c"])
        pg4.wait_for_timeout(1300)
        endm = map4(); c_end = endm["c"]; rse = endm["rs"]
        ok("31 [390] ④ 실제 경로 내 주변↔가는 길 3회 연속 전환 — 재-fit 0 · 지도 좌표 0px 유지(튕김 0) · 재진입 skip ≥3",
           all(px_dist(x, c_after) < 1.0 and x["zoom"] == c_after["zoom"] for x in seqc)
           and px_dist(c_end, c_after) < 1.0 and c_end["zoom"] == c_after["zoom"]
           and rse["fitCount"] == 1 and rse["fit2"] <= 12 and rse["reentry"] >= 3,
           {"end": c_end, "after": c_after, "px": round(px_dist(c_end, c_after), 3), "rse": rse})
        ok("32 [390] 실제 경로 흐름 pageerror 0", len(errs4) == 0, errs4[:3])
        ctx4.close()
        b.close()


def main():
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
