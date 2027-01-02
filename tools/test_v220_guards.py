#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — 앞단 디자인 집중 수리 5건
① 홈 히어로 슬로건 '쓱·돈' 글씨 크기 붕괴 수정 — 모든 글자 26px/800/1.28/‑0.025em 통일('쓱'·'돈'은 색만 #FEBC0B) · getComputedStyle 동일 실측
② 홈 히어로 회색 호(arc)·끊긴 점선 길 SVG 전면 제거 → 깊은 네이비 그라데이션 + 내부 1px 하이라이트
③ 홈 0건 카드 컴팩트화 — 얇은 심플 아이콘 30px · '0건 · 지금 이 반경은 조용해요' + '새 픽이 올라오면 바로 알려드릴게요' + 버튼 2개 · 390×720·390×844 모두 버튼이 탭 바 위 온전 노출
④ 홈 중복 주소 제목 제거 — 경로 입력 시 '가는 길 픽', 단일 위치 '내 주변 근처 픽'
⑤ 줄바꿈 2건 — 3단계 '약 4,500원' 1줄 고정 · 설정 '1:1 문의'·ARS 070-8983-9553 1줄 정렬
실행: python3 tools/test_v220_guards.py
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
UA = "Mozilla/5.0 (Linux; Android 14; SM-N975F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
SLOGAN = "어차피 가는 길에 쓱, 돈이 된다"
GRAD = "linear-gradient(155deg, rgb(34, 68, 118) 0%, rgb(27, 57, 99) 52%, rgb(22, 46, 82) 100%)"
OUT = "/workspace/work/v45226_local"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:620]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v226.data"), src("static/v226c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더 · sw v220 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=219" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc and '@app.get("/v226.css")' in appsrc
       and '/v219.js' not in appsrc
       and "/v226.css?v=45226&b=1&k=226&r=2" in vj and "window.__v225 = true" in vj
       and "test_v220_guards" in pf and "tools/test_v220_guards.py" in sc
       and "static/v226.data" in sc and "static/v226c.data" in sc, "버전/등록")
    ok("02 ① 슬로건 CSS·JS — #v179-hero-t 및 .v219-hl 26px/800/1.28/-0.025em 강제 · '쓱'·'돈' 색만 #FEBC0B · .pr-hero span 14px 덮어쓰기 차단",
       "html body #tab-calls#tab-calls #pr-hero.pr-hero.v179-hero .v179-hero-copy>#v179-hero-t{font-size:26px !important;font-weight:800 !important;line-height:1.28 !important;letter-spacing:-0.025em !important;color:#FFFFFF !important}" in vc
       and "html body #tab-calls#tab-calls #pr-hero.pr-hero.v179-hero #v179-hero-t .v219-hl,html body #tab-calls#tab-calls #pr-hero.pr-hero.v179-hero #v179-hero-t .v219-hl *{font-size:26px !important;font-weight:800 !important;line-height:1.28 !important;letter-spacing:-0.025em !important;font-family:inherit !important;color:#FEBC0B !important;display:inline !important;vertical-align:baseline !important}" in vc
       and 'e.style.setProperty("font-size", "26px", "important")' in vj
       and 'e.style.setProperty("font-weight", "800", "important")' in vj
       and 'e.style.setProperty("line-height", "1.28", "important")' in vj
       and 'var HERO_HL_HTML = \'어차피 가는 길에 <span class="v219-hl">쓱</span>, <span class="v219-hl">돈</span>이 된다\';' in vj)
    ok("03 ② 회색 호·점선 길 SVG 전면 제거 — ROUTE_SVG219 소스 0 · v219-route-svg 생성 코드 0 · 기존 노드 제거 코드 유지",
       "ROUTE_SVG219" not in vj and 'wrap.className = "v219-route-svg"' not in vj and 'stroke-dasharray' not in vj
       and 'hero.querySelector(".v219-route-svg")' in vj and "removeChild(oldRoute)" in vj, "route svg")
    ok("03b ② 그라데이션 CSS — linear-gradient(155deg, #072F6B 0%, #032456 58%, #021B40 100%) + inset 0 0 0 1px rgba(255,255,255,0.08) + .v219-route-svg display none",
       "background:linear-gradient(155deg,#072F6B 0%,#032456 58%,#021B40 100%) !important" in vc
       and "box-shadow:inset 0 0 0 1px rgba(255,255,255,0.08),0 10px 26px rgba(3,36,86,.18) !important" in vc
       and "html body #tab-calls#tab-calls #pr-hero.pr-hero.v179-hero .v219-route-svg{display:none !important}" in vc
       and "oldRoute.parentNode.removeChild(oldRoute)" in vj)
    ok("04 ③ 0건 카드 컴팩트 소스 — 중복 문구·큰 말풍선 제거 · '0건 · 지금 이 반경은 조용해요' + '새 픽이 올라오면 바로 알려드릴게요' + 버튼 2개 · 아이콘 30px",
       "v220-empty-art" in vj and "v220-empty-kicker" in vj and "v220-empty-next" in vj
       and "0건</b> · 지금 이 반경은 조용해요" in vj and "새 픽이 올라오면 바로 알려드릴게요" in vj
       and "카톡 캡처 1장, 가는 길 이웃이 문 앞까지" not in vj.split('var EMPTY_HTML220')[1].split('].join')[0]
       and "v204-sig-safe" not in vj.split('var EMPTY_HTML220')[1].split('].join')[0]
       and 'onclick="widenBoundary()">반경 넓히기' in vj and 'onclick="openNotifSettings()">알림 켜기' in vj
       and "html body #call-list .v220-empty-art{display:flex !important;align-items:center !important;justify-content:center !important;width:30px !important;max-width:30px !important;height:30px !important" in vc
       and "html body #call-list .v220-empty .v204-sig-act{min-height:40px !important;height:40px !important" in vc)
    ok("05 ④ 홈 제목 — 경로 입력 시 '가는 길 픽' · 단일 위치 '내 주변 근처 픽' · paintTitle220 가 lt-count/live-feed-title 동기",
       'if (lb.f && lb.t && lb.f !== lb.t) return "가는 길 픽";' in vj
       and 'return "내 주변 근처 픽";' in vj and "function paintTitle220()" in vj
       and 'var lt = $("lt-count");' in vj and 'var lf = $("live-feed-title");' in vj)
    ok("06 ⑤ 줄바꿈 2건 CSS — 3단계 #v85-total-pay white-space nowrap(동 주소 라벨·배지 포함 한 줄) · 설정 1:1 문의 라벨/우측 번호 nowrap",
       "html body #w79-step3 #v85-total-pay{white-space:nowrap !important;flex:0 1 auto !important;min-width:0 !important}" in vc
       and "html body.v217-dong-on #w79-step3 .v85-total-box .v85-tb-top{flex-wrap:nowrap !important;align-items:center !important;gap:6px !important}" in vc
       and "html body.v217-dong-on #w79-step3 .v85-total-box .v85-tb-top>span:first-child{white-space:nowrap !important;flex:0 0 auto !important;font-size:12px !important;letter-spacing:-0.02em !important}" in vc
       and "html body #my-settings-modal .setting-row>b{white-space:nowrap !important;flex:0 0 auto !important}" in vc
       and "html body #my-settings-modal .setting-row>span{white-space:nowrap !important;flex:0 0 auto !important;margin-left:auto !important;font-size:11px !important;letter-spacing:-0.03em !important}" in vc)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr220-guard-"); env["PORT"] = str(port)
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
    r_old = requests.get(base + "/v219.js", timeout=10)
    ok("08 /sw.js pickrun-shell-v226 · /v226.js 200(__v221·__v219) · /v226.css 200(.v220-empty-kicker) · 구 /v219.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v219" not in sw
       and rj.status_code == 200 and "window.__v225 = true" in rj.text and "window.__v219 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and ".v220-empty-kicker" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("09 홈 HTML — 버스터 ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더",
       idx.count("?v=45226&b=1&k=226&r=2") >= 3 and "v=45219" not in idx)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, w=390, h=844, geo=True):
    kw = dict(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
              locale="ko-KR", user_agent=UA, service_workers="block")
    if geo:
        kw["geolocation"] = {"latitude": 37.6208, "longitude": 126.7203}
        kw["permissions"] = ["geolocation"]
    ctx = b.new_context(**kw)
    return ctx, ctx.new_page()


def boot_clean(pg, base, route=None):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    if route:
        pg.evaluate("(r)=>{try{localStorage.setItem('pickgo_route', JSON.stringify(r));}catch(e){}}", route)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3200)


HERO_JS = """()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),h:Math.round(b.height),w:Math.round(b.width)};}
  function CS(e){var c=getComputedStyle(e);return {fs:c.fontSize,fw:c.fontWeight,lh:c.lineHeight,ls:c.letterSpacing,color:c.color};}
  var h=document.getElementById('pr-hero'), t=document.getElementById('v179-hero-t'), tab=document.querySelector('.tabbar');
  var hls=[].slice.call(t.querySelectorAll('.v219-hl'));
  var card=document.querySelector('#call-list .v204-sig');
  var acts=document.querySelectorAll('#call-list .v204-sig-act');
  var btns=[].slice.call(acts).map(function(b){var r=R(b); var tb=tab?tab.getBoundingClientRect().top:innerHeight; return {txt:(b.innerText||'').trim(),r:r, aboveTab:r.b<=tb-2 && r.t>=0 && r.l>=0 && r.r<=innerWidth && r.h>=40};});
  var html=card?card.innerHTML:'';
  return {tHtml:t.innerHTML, tTxt:t.textContent, tCS:CS(t), hlTxt:hls.map(function(e){return e.textContent;}), hlCS:hls.map(function(e){return CS(e);}),
    hasRouteSvg:!!(h&&h.querySelector('.v219-route-svg')), heroBgi:h?getComputedStyle(h).backgroundImage:null, heroShadow:h?getComputedStyle(h).boxShadow:null,
    heroR:R(h), tabR:R(tab), vh:innerHeight,
    card:card?{r:R(card), compact:card.classList.contains('v220-empty'), art:R(card.querySelector('.v220-empty-art')), artSvg:!!card.querySelector('.v220-empty-art svg'),
      txt:card.innerText.replace(/\\s+/g,' ').trim(), btns:btns, hasOldTitle:!!card.querySelector('.v204-sig-title'),
      hasBubble:!!card.querySelector('.v204-sig-bubble'), hasSafe:!!card.querySelector('.v204-sig-safe'), hasFallback:!!card.querySelector('.v204-sig-fallback')}:null,
    title:(function(){var e=document.getElementById('lt-count'); return e?String(e.textContent||'').replace(/\\s+/g,' ').trim():null;})(),
    liveFeed:(function(){var e=document.getElementById('live-feed-title'); return e?String(e.textContent||'').replace(/\\s+/g,' ').trim():null;})(),
    v220:!!window.__v221};}"""


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])

        # ══ A. 홈 390×720 · 390×844 — 슬로건 통일 · 그라데이션 · 0건 카드 버튼 노출 ══
        for (w, h) in ((390, 720), (390, 844)):
            ctx, pg = new_mobile(b, w, h); errs = []
            pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
            boot_clean(pg, base)
            d = pg.evaluate(HERO_JS)
            tag = "%dx%d" % (w, h)
            ok("10 [%s] ① 슬로건 통일 — 본문·'쓱'·'돈' fontSize 26px · fontWeight 800 · lineHeight 33.28px · letterSpacing -0.65px 100%% 동일" % tag,
               d["tTxt"] == SLOGAN and d["tCS"]["fs"] == "26px" and d["tCS"]["fw"] == "800" and d["tCS"]["lh"] == "33.28px" and d["tCS"]["ls"] == "-0.65px"
               and d["hlTxt"] == ["쓱", "돈"]
               and all(x["fs"] == "26px" and x["fw"] == "800" and x["lh"] == "33.28px" and x["ls"] == "-0.65px" for x in d["hlCS"])
               and d["hlCS"][0]["color"] == "rgb(254, 188, 11)" and d["hlCS"][1]["color"] == "rgb(254, 188, 11)" and d["tCS"]["color"] == "rgb(255, 255, 255)", d)
            ok("11 [%s] ② 회색 호·점선 길 SVG 0 · 깊은 네이비 그라데이션 + 내부 1px 하이라이트" % tag,
               d["hasRouteSvg"] is False and d["heroBgi"] == GRAD
               and "rgba(255, 255, 255, 0.08) 0px 0px 0px 1px inset" in (d["heroShadow"] or ""), {"bgi": d["heroBgi"], "sh": d["heroShadow"], "svg": d["hasRouteSvg"]})
            c = d["card"] or {}
            ok("12 [%s] ③ 0건 카드 컴팩트 — '0건 · 지금 이 반경은 조용해요' + '새 픽이 올라오면 바로 알려드릴게요' + 버튼 2개 · 중복 문구·큰 말풍선 0 · 아이콘 30px" % tag,
               c and c["compact"] and c["artSvg"] and c["art"]["h"] == 30
               and c["txt"] == "0건 · 지금 이 반경은 조용해요 새 픽이 올라오면 바로 알려드릴게요 반경 넓히기 알림 켜기"
               and (not c["hasOldTitle"]) and (not c["hasBubble"]) and (not c["hasSafe"]) and (not c["hasFallback"])
               and [x["txt"] for x in c["btns"]] == ["반경 넓히기", "알림 켜기"], c)
            ok("13 [%s] ③ 반경 넓히기·알림 켜기 버튼이 하단 탭 바 위로 온전히 노출(스크롤 0)" % tag,
               c and len(c["btns"]) == 2 and all(x["aboveTab"] for x in c["btns"])
               and c["btns"][0]["r"]["b"] <= d["tabR"]["t"] - 4, {"btns": c["btns"], "tab": d["tabR"], "vh": d["vh"]})
            ok("14 [%s] ④ 단일 위치(경로 미입력) 제목 — '내 주변 근처 픽'" % tag,
               d["title"] == "내 주변 근처 픽" and d["liveFeed"] in ("내 주변 근처 픽", "내 주변 근처 픽실수령 기준"), {"t": d["title"], "lf": d["liveFeed"]})
            ok("14b [%s] pageerror 0" % tag, len(errs) == 0, errs[:3])
            pg.screenshot(path=os.path.join(OUT, "v220_home_%s.png" % tag.replace("x", "_")))
            ctx.close()

        # ══ B. 경로 입력 홈 390×844 — 제목 '가는 길 픽' + 버튼 노출 ══
        ctx, pg = new_mobile(b, 390, 844); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base, route={"from": "검단동", "to": "마전동 1033"})
        d = pg.evaluate(HERO_JS)
        ok("15 [390] ④ 경로 입력 제목 — '검단동 → 마전동 1033 픽' 중복 제거 → '가는 길 픽' · 상단 검색 카드 주소는 유지",
           d["title"] == "가는 길 픽" and d["liveFeed"] in ("가는 길 픽", "가는 길 픽실수령 기준")
           and (d["card"] or {}).get("compact") and "검단동 → 마전동 1033" not in (d["title"] or ""), {"t": d["title"], "lf": d["liveFeed"]})
        ok("16 [390] ④ 경로 입력 상태 0건 카드 — 버튼 2개 탭 바 위 온전 노출 · 안내 2줄 유지",
           (d["card"] or {}).get("compact") and all(x["aboveTab"] for x in d["card"]["btns"])
           and d["card"]["txt"] == "0건 · 지금 이 반경은 조용해요 새 픽이 올라오면 바로 알려드릴게요 반경 넓히기 알림 켜기",
           d["card"])
        ok("16b [390] pageerror 0 (경로 홈)", len(errs) == 0, errs[:3])
        pg.screenshot(path=os.path.join(OUT, "v220_home_route_390.png"))
        ctx.close()

        # ══ C. 3단계 동 주소 — '약 4,500원' 1줄 고정 ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        pg.click("#tab-center74"); pg.wait_for_timeout(850)
        pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1300)
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pg.wait_for_timeout(700)
        pg.click("#req-to"); pg.wait_for_timeout(500); pg.fill("#af75-q", "사우동"); pg.wait_for_timeout(2500)
        pg.click("#af75-list .af75-row"); pg.wait_for_timeout(1100); pg.click("#v591-cb-go"); pg.wait_for_timeout(2200)
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(500)
        pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(300)
        pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(1400)
        s3 = pg.evaluate("""()=>{function R(e){var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),w:Math.round(b.width),h:Math.round(b.height)};}
          var top=document.querySelector('#v85-total-box .v85-tb-top'), pay=document.getElementById('v85-total-pay'), box=document.getElementById('v85-total-box');
          var c=getComputedStyle(pay); var before=getComputedStyle(pay,'::before').content;
          var badge=document.getElementById('v217-dong-total');
          return {topR:R(top), topSW:top.scrollWidth, topCW:top.clientWidth, boxR:R(box),
            payTxt:String(pay.textContent||'').trim(), payWS:c.whiteSpace, payH:Math.round(pay.getBoundingClientRect().height), before:before,
            label:(function(){var s=top.querySelector('span'); return s?{txt:s.textContent.trim(),h:Math.round(s.getBoundingClientRect().height),ws:getComputedStyle(s).whiteSpace}:null;})(),
            badge:badge?{txt:badge.textContent.trim(),h:Math.round(badge.getBoundingClientRect().height),ws:getComputedStyle(badge).whiteSpace}:null,
            dongOn:document.body.classList.contains('v217-dong-on')};}""")
        ok("17 [390] ⑤ 3단계 동 주소 총액 계기판 — '약 4,500원' white-space nowrap 1줄 고정(높이 36px·'약'과 금액 분리 0) · ::before '약 '",
           s3["dongOn"] and s3["payTxt"] == "4,500원" and s3["payWS"] == "nowrap" and s3["before"] == '"약 "' and 30 <= s3["payH"] <= 40, s3)
        ok("18 [390] ⑤ 총액 줄 정렬 — 라벨 1줄(≤20px) · 배지 1줄(≤20px) · 한 줄 넘침 0(scrollWidth ≤ clientWidth) · '동 중심 기준' 유지",
           s3["label"] and s3["label"]["h"] <= 20 and s3["label"]["ws"] == "nowrap"
           and s3["badge"] and s3["badge"]["txt"] == "동 중심 기준" and s3["badge"]["h"] <= 20 and s3["badge"]["ws"] == "nowrap"
           and s3["topSW"] <= s3["topCW"] + 1, s3)
        ok("18b [390] pageerror 0 (3단계)", len(errs) == 0, errs[:3])
        pg.screenshot(path=os.path.join(OUT, "v220_step3_dong_390.png"))
        ctx.close()

        # ══ D. 설정 시트 — '1:1 문의' · ARS 1줄 정렬 ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        pg.click('[data-tab="mypickgo"]'); pg.wait_for_timeout(1000)
        pg.click("#my-gear"); pg.wait_for_timeout(900)
        st = pg.evaluate("""()=>{function R(e){var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),w:Math.round(b.width),h:Math.round(b.height)};}
          var m=document.getElementById('my-settings-modal'); var rows=[].slice.call(m.querySelectorAll('.setting-row')); var last=rows[rows.length-1];
          var b=last.querySelector('b'), sp=last.querySelector('span');
          return {open:!m.classList.contains('hidden'), rowR:R(last), rowSW:last.scrollWidth, rowCW:last.clientWidth,
            bTxt:b.textContent.trim(), bH:Math.round(b.getBoundingClientRect().height), bWS:getComputedStyle(b).whiteSpace,
            spTxt:sp.textContent.trim(), spH:Math.round(sp.getBoundingClientRect().height), spWS:getComputedStyle(sp).whiteSpace, spR:R(sp),
            txt:last.innerText.replace(/\\s+/g,' ').trim(),
            otherOver:rows.slice(0,-1).filter(function(r){return r.scrollWidth>r.clientWidth+1;}).length};}""")
        ok("19 [390] ⑤ 설정 '1:1 문의' 라벨 1줄(nowrap·높이 ≤16px) · 우측 '앱 내 고객안내센터 채팅 · ARS 070-8983-9553' 1줄(nowrap·높이 ≤14px)",
           st["open"] and st["bTxt"] == "1:1 문의" and st["bWS"] == "nowrap" and st["bH"] <= 16
           and st["spTxt"] == "앱 내 고객안내센터 채팅 · ARS 070-8983-9553" and st["spWS"] == "nowrap" and st["spH"] <= 14, st)
        ok("20 [390] ⑤ 설정 줄 넘침 0 — 마지막 줄·다른 8줄 모두 가로 넘침 0 · 우측 번호가 카드 밖으로 안 잘림",
           st["rowSW"] <= st["rowCW"] + 1 and st["otherOver"] == 0 and st["spR"]["r"] <= st["rowR"]["r"] - 4, st)
        ok("20b [390] pageerror 0 (설정)", len(errs) == 0, errs[:3])
        pg.screenshot(path=os.path.join(OUT, "v220_settings_390.png"))
        ctx.close()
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
