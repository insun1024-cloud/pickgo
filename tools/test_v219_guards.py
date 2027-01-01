#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.223 영구 가드 — ①홈 히어로 '쓱'·'돈' 노랑 포인트·노란 길 SVG·보조줄 대비·가격 한 줄
②1단계 캡처 카드 강화(17px·44px·70px) & 하단 '총 결제금액' 잘림 제거(padding-bottom)
③동 단위 주소 풍무역→사우동 1.4km 정상화(오염 캐시 무시) & '약' 표기
④출구 번호 정확 일치 정렬 + 없는 출구 안내('1번 출구는 없어요 · 가까운 2번 출구로 보여드려요')
⑤비로그인 설정 로그아웃·회원 탈퇴 숨김 & 약관 시트 하단 탭 비침 제거
⑥토스트 겹침 0 · 2단계 이전 단계 바로 1단계(닫기만 보호 모달) · 가는 길 1km 클램프 새로고침 유지 · FAQ 배지 일치
실행: python3 tools/test_v219_guards.py
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v223-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45223&b=1&k=223&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-N975F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
SLOGAN = "어차피 가는 길에 쓱, 돈이 된다"
SUB = "카톡 캡처 1장으로 맡기고, 가는 길에 바로 벌기"
PRICE_TXT = "총 3,900원부터 · 안심이용료 포함"
EXIT_MSG = "1번 출구는 없어요 · 가까운 2번 출구로 보여드려요"
OUT = "/workspace/work/v45223_local"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:620]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v223.data"), src("static/v223c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.223 · ?v=45223&b=1&k=223&r=2 ×3 · /v223.js 로더 · sw v220 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.223" and 'APP_VERSION = "4.5.223"' in appsrc
       and html.count("/static/app.v45204.css?v=45223&b=1&k=223&r=2") == 1
       and html.count("/static/app.v45204.js?v=45223&b=1&k=223&r=2") == 2 and "k=218" not in html
       and 'window.APP_VERSION || "4.5.223"' in js and 's.src="/v223.js?v=45223&b=1&k=223&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v223"' in appsrc and '@app.get("/v223.js")' in appsrc and '@app.get("/v223.css")' in appsrc
       and '/v218.js' not in appsrc
       and "/v223.css?v=45223&b=1&k=223&r=2" in vj
       and "test_v219_guards" in pf and "tools/test_v219_guards.py" in sc
       and "static/v223.data" in sc and "static/v223c.data" in sc
       and '<span class="count-pill" id="faq-count">9</span>' in html, "버전/등록")
    ok("02 ① 히어로 소스 — '쓱'·'돈' 노랑 스팬 · v4.5.223 점선 길 SVG 철수(ROUTE_SVG219 0) · 단일 요금 소스(base_min_fee+safe_fee) · 보조줄 rgba 0.88/13.5px · 그라데이션",
       'var HERO_HL_HTML = \'어차피 가는 길에 <span class="v219-hl">쓱</span>, <span class="v219-hl">돈</span>이 된다\';' in vj
       and "ROUTE_SVG219" not in vj and ".v219-route-svg{display:none !important}" in vc
       and "linear-gradient(155deg,#072F6B 0%,#032456 58%,#021B40 100%)" in vc
       and 'pf("base_min_fee")' in vj and 'pf("safe_fee")' in vj and '· 안심이용료 포함' in vj
       and "#v179-hero-t .v219-hl{color:#FEBC0B !important" in vc
       and "color:rgba(255,255,255,0.88) !important" in vc and "font-size:13.5px !important" in vc
       and ".v219-route-svg{position:absolute !important" in vc and ".v219-hero-price{display:block !important" in vc)
    ok("03 ② 캡처 카드·하단 잘림 소스 — 제목 17px · 아이콘 44px · 70px · 1단계 padding-bottom 168px · 요금 행 26/30px",
       "html body #tab-request #v180-cap-top.v218-sig{min-height:70px !important;padding:12px 14px !important}" in vc
       and ".v180-cap-ic{flex:0 0 44px !important;width:44px !important;height:44px !important" in vc
       and ".v180-cap-tx b{font-size:17px !important" in vc
       and "html body.req-on #w79-step1{padding-bottom:calc(168px + env(safe-area-inset-bottom, 0px)) !important}" in vc
       and "#v193-fee .v193-frow{min-height:26px !important}" in vc
       and "#v193-fee .v193-frow.v193-total{min-height:30px !important}" in vc)
    ok("04 ③ 동 주소 정본 좌표 — DONG_GEO219(사우 37.6203,126.7198) · prAddrGeo79/prFallbackGeo88 래퍼 · 오염 캐시 세척 · 1단계 '약' CSS",
       "var DONG_GEO219 = {" in vj and '"사우": [37.6203, 126.7198]' in vj
       and "window.prAddrGeo79 = _wpag219" in vj and "window.prFallbackGeo88 = _wfbg219" in vj
       and "function cleanDongCache219()" in vj and "function isDong219(s)" in vj and "window.prDongGeo219 = dongGeo219" in vj
       and 'body.v217-dong-on #v193-fee-amt::before,body.v217-dong-on #v193-fee-total::before{content:"약 ";font-weight:inherit}' in vc
       and 'body.v217-dong-on #v85-total-pay::before' in vc)
    ok("05 ④ 출구 정확 일치 — addrMatches 정렬 래퍼 · .v219-exit-note · 안내 문구 '…번 출구는 없어요 · 가까운 …번 출구로 보여드려요'",
       "window.addrMatches = _wam219" in vj and "function paintExit219()" in vj
       and '번 출구는 없어요 · 가까운 ' in vj and "v219-exit-note" in vj
       and ".v219-exit-note{display:flex !important" in vc and "background:#FFF4CC !important" in vc)
    ok("06 ⑤ 비로그인 숨김·약관 비침 — is-guest 로그아웃/탈퇴 display none · 계정 관리 문구 '수신 동의 설정' · terms z 1500·탭바 hidden",
       "html body.is-guest #my46-logout,html body.is-guest #my46-logout2{display:none !important}" in vc
       and "html body.is-guest #account-modal #acc-logout-btn," in vc and "html body.is-guest #account-modal #acc-delete-btn," in vc
       and 'var want = guest ? "수신 동의 설정" : "로그아웃 · 탈퇴 · 수신 동의";' in vj
       and "html body #terms-modal{z-index:1500 !important;background:rgba(17,20,24,0.5) !important}" in vc
       and "html body.v219-terms-open .tabbar{opacity:0 !important;visibility:hidden !important" in vc
       and "function paintTerms219()" in vj)
    ok("07 ⑥ 토스트·이전 단계·반경 유지·FAQ 배지 소스 — same-note 슬롯 · v194ReqBack 직행 · pickrun_radius219 · faq-count 동기",
       "function protectToast219()" in vj and "#v218-same-note1, #v217-same-note" in vj and "window.showToast = _wst219" in vj
       and "window.v194ReqBack = function ()" in vj and "window.__v215BackOk = 1;" in vj
       and 'var RKEY219 = "pickrun_radius219";' in vj and "function restoreRadius219()" in vj and "function postBoundary219(r)" in vj
       and "function paintFaq219()" in vj and 'if (n > 0 && String(badge.textContent || "").trim() !== String(n)) badge.textContent = String(n);' in vj)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr219-guard-"); env["PORT"] = str(port)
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
    ok("08 /healthz — version 4.5.223 · Cache-Control no-store", r.json().get("version") == "4.5.223" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v223.js?v=45223&b=1&k=223&r=2", timeout=10)
    rc = requests.get(base + "/v223.css?v=45223&b=1&k=223&r=2", timeout=10)
    r_old = requests.get(base + "/v218.js", timeout=10)
    ok("09 /sw.js pickrun-shell-v223 · /v223.js 200(__v221·__v218) · /v223.css 200(.v219-hl) · 구 /v218.js 404 · no-store",
       "pickrun-shell-v223" in sw and "pickrun-shell-v218" not in sw
       and rj.status_code == 200 and "window.__v223 = true" in rj.text and "window.__v218 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and ".v219-hl" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("10 홈 HTML — 버스터 ?v=45223&b=1&k=223&r=2 ×3 · FAQ 배지 기본 9",
       idx.count("?v=45223&b=1&k=223&r=2") >= 3 and 'id="faq-count">9<' in idx)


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


def boot_clean(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3000)


def open_step1(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(850)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1300)


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])

        # ══ A. 홈 히어로 ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        hero = pg.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),h:Math.round(b.height)};}
          function CS(e,ps){var c=getComputedStyle(e),o={};ps.forEach(function(p){o[p]=c[p];});return o;}
          var h=document.getElementById('pr-hero'), t=document.getElementById('v179-hero-t'), s=document.getElementById('v179-hero-s'), pr=document.getElementById('v219-hero-price'), cta=document.getElementById('pr-voice-btn'), sv=document.getElementById('pr-hero').querySelector('.v219-route-svg');
          return {hl:[].slice.call(t.querySelectorAll('.v219-hl')).map(function(e){return {t:e.textContent,c:getComputedStyle(e).color,fs:getComputedStyle(e).fontSize,fw:getComputedStyle(e).fontWeight,lh:getComputedStyle(e).lineHeight};}),
            tTxt:t.textContent, tC:getComputedStyle(t).color, tFs:getComputedStyle(t).fontSize, tFw:getComputedStyle(t).fontWeight, tLh:getComputedStyle(t).lineHeight,
            heroBgi:getComputedStyle(h).backgroundImage, heroShadow:getComputedStyle(h).boxShadow,
            sTxt:s.textContent, sCS:CS(s,['fontSize','color','fontWeight']), sR:R(s),
            prTxt:pr?pr.textContent:null, prR:R(pr), prCS:pr?CS(pr,['fontSize','color','fontWeight','textAlign']):null,
            ctaR:R(cta), heroR:R(h), heroBg:getComputedStyle(h).backgroundColor, heroBr:getComputedStyle(h).borderRadius,
            sv:sv?{html:sv.innerHTML.slice(0,900), op:getComputedStyle(sv).opacity, pe:getComputedStyle(sv).zIndex, r:R(sv)}:null};}""")
        ok("11 [390] ① 히어로 슬로건 — '쓱'·'돈' 2개만 노랑(#FEBC0B) · 나머지 흰색 · 문구 유지",
           hero["tTxt"] == SLOGAN and [h["t"] for h in hero["hl"]] == ["쓱", "돈"]
           and all(h["c"] == "rgb(254, 188, 11)" for h in hero["hl"])
           and hero["tC"] == "rgb(255, 255, 255)" and hero["tFs"] == "26px", hero)
        ok("12 [390] ① 보조줄 대비 강화 — 13.5px · rgba(255,255,255,0.88) · 600 · 한 줄 유지",
           hero["sTxt"] == SUB and hero["sCS"]["fontSize"] == "13.5px" and hero["sCS"]["color"] == "rgba(255, 255, 255, 0.88)"
           and hero["sCS"]["fontWeight"] == "600" and hero["sR"]["h"] <= 24, hero["sCS"])
        ok("13 [390] ① [v4.5.223] 회색 호·점선 길 SVG 전면 제거 — .v219-route-svg 0 · 슬로건 글자·쓱·돈 26px/800/33.28px 동일",
           (not hero["sv"]) and hero["tFs"] == "26px" and hero["tFw"] == "800" and hero["tLh"] == "33.28px"
           and all(h["fs"] == "26px" and h["fw"] == "800" and h["lh"] == hero["tLh"] and h["c"] == "rgb(254, 188, 11)" for h in hero["hl"]), hero)
        ok("14 [390] ① CTA 아래 가격 한 줄 — '총 3,900원부터 · 안심이용료 포함'(3,400+500) · 12.5px · CTA 아래",
           hero["prTxt"] == PRICE_TXT and hero["prCS"]["fontSize"] == "12.5px" and hero["prCS"]["fontWeight"] == "700"
           and hero["prR"]["t"] >= hero["ctaR"]["b"], hero["prTxt"])
        ok("15 [390] ① 히어로 — top 82 · 둥근 카드 20px · [v4.5.223] 깊은 네이비 그라데이션 + 내부 1px 하이라이트 · CTA 52px",
           hero["heroR"]["t"] == 82 and hero["heroBr"] == "20px" and hero["ctaR"]["h"] == 52
           and hero["heroBgi"] == "linear-gradient(155deg, rgb(7, 47, 107) 0%, rgb(3, 36, 86) 58%, rgb(2, 27, 64) 100%)"
           and "rgba(255, 255, 255, 0.08) 0px 0px 0px 1px inset" in (hero["heroShadow"] or ""), hero["heroR"])
        pg.wait_for_timeout(1000)
        steady = pg.evaluate("()=>({txt:document.getElementById('v179-hero-t').textContent, n:document.querySelectorAll('#v179-hero-t .v219-hl').length})")
        ok("15b [390] ① 슬로건·노랑 포인트 1초 뒤에도 유지(되돌림 0)", steady["txt"] == SLOGAN and steady["n"] == 2, steady)
        pg.screenshot(path=os.path.join(OUT, "v219_home_hero_390.png"))
        ok("15c [390] pageerror 0 (홈)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ B. 1단계 캡처 카드 + 하단 잘림 ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); open_step1(pg)
        st1 = pg.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),h:Math.round(b.height),w:Math.round(b.width)};}
          var cap=document.getElementById('v180-cap-top'), ic=cap.querySelector('.v180-cap-ic'), b=cap.querySelector('.v180-cap-tx b'), fee=document.getElementById('v193-fee'), bar=document.getElementById('req-bar');
          return {cap:R(cap), capBg:getComputedStyle(cap).backgroundColor, capBc:getComputedStyle(cap).borderTopColor, capBw:getComputedStyle(cap).borderTopWidth, capBr:getComputedStyle(cap).borderRadius, titleFs:getComputedStyle(b).fontSize, titleFw:getComputedStyle(b).fontWeight,
            reco:(cap.querySelector('.v218-reco')||{}).textContent||null, ic:R(ic), icBg:getComputedStyle(ic).backgroundColor,
            fee:R(fee), bar:R(bar), feeTxt:String(fee.innerText||'').replace(/\\s+/g,' '), pad:getComputedStyle(document.getElementById('w79-step1')).paddingBottom};}""")
        ok("16 [390] ② [v4.5.223 톤다운] 캡처 카드 — 높이 58 · 제목 15px/700 · 아이콘 38px #FFF3CC · '추천' 배지 · 무테두리 #F2F3F6 r14",
           st1["cap"]["h"] == 58 and st1["titleFs"] == "15px" and st1["titleFw"] == "700"
           and st1["ic"]["w"] == 38 and st1["ic"]["h"] == 38 and st1["icBg"] == "rgb(255, 243, 204)"
           and st1["reco"] == "추천" and st1["capBw"] == "0px" and st1["capBr"] == "14px" and st1["capBg"] == "rgb(242, 243, 246)", st1)
        ok("17 [390] ② 빈 상태 — '총 결제금액 3,900원부터' 줄이 하단 버튼 위 온전히(간격 ≥ 40) · padding-bottom 168px",
           st1["fee"]["b"] <= st1["bar"]["t"] - 40 and "총 결제금액 3,900원부터" in st1["feeTxt"] and st1["pad"] == "168px", st1)
        pg.screenshot(path=os.path.join(OUT, "v219_step1_empty_390.png"))
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pg.wait_for_timeout(900)
        pg.evaluate("()=>{try{document.querySelectorAll('.toast,#toast').forEach(function(t){t.classList.remove('show','on','visible');t.style.display='none';});}catch(e){}}"); pg.wait_for_timeout(150)
        st1f = pg.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),h:Math.round(b.height)};}
          var fee=document.getElementById('v193-fee'), bar=document.getElementById('req-bar'), tot=document.getElementById('v193-fee-total');
          return {fee:R(fee), bar:R(bar), tot:R(tot), totTxt:String(tot.textContent||''), gap:Math.round(bar.getBoundingClientRect().top-fee.getBoundingClientRect().bottom)};}""")
        ok("18 [390] ② 출발지만 채운 상태(상세주소 행 추가) — 총 결제금액 줄 하단 버튼에 안 잘림(gap ≥ 8)",
           st1f["gap"] >= 8 and st1f["tot"]["b"] <= st1f["bar"]["t"] and "3,900원부터" in st1f["totTxt"], st1f)
        pg.screenshot(path=os.path.join(OUT, "v219_step1_filled_390.png"))
        ok("18b [390] pageerror 0 (1단계)", len(errs) == 0, errs[:3])
        ctx.close()

        # 360 캡처 카드 한 줄 유지
        ctx, pg = new_mobile(b, 360, 800, geo=False); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); open_step1(pg)
        s360 = pg.evaluate("""()=>{var cap=document.getElementById('v180-cap-top'), b=cap.querySelector('.v180-cap-tx b'), fee=document.getElementById('v193-fee'), bar=document.getElementById('req-bar');
          return {capH:Math.round(cap.getBoundingClientRect().height), titleFs:getComputedStyle(b).fontSize, gap:Math.round(bar.getBoundingClientRect().top-fee.getBoundingClientRect().bottom)};}""")
        ok("18c [360] ② [v4.5.223] 캡처 카드 한 줄(58px·15px) · 빈 상태 총 결제금액 줄 온전(gap ≥ 10)",
           s360["capH"] == 58 and s360["titleFs"] == "15px" and s360["gap"] >= 10, s360)
        ok("18d [360] pageerror 0", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ C. 동 거리(오염 캐시) + 약 표기 + 출구 정렬 ══
        ctx, pg = new_mobile(b, geo=False); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        pg.evaluate("""()=>{try{var g=JSON.parse(localStorage.getItem('pickrun_geo_cache')||'{}'); g['경기도 김포시 사우동']={lat:37.6180,lng:126.6280}; g['경기 김포시 사우동']={lat:37.6180,lng:126.6280}; localStorage.setItem('pickrun_geo_cache',JSON.stringify(g));}catch(e){}}""")
        pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3000)
        open_step1(pg)
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pg.wait_for_timeout(700)
        pg.click("#req-to"); pg.wait_for_timeout(600); pg.fill("#af75-q", "사우동"); pg.wait_for_timeout(2500)
        rows = pg.evaluate("()=>[].slice.call(document.querySelectorAll('#af75-list .af75-row')).map(function(r){return r.innerText.replace(/\\s+/g,' ').trim();})")
        pg.click("#af75-list .af75-row"); pg.wait_for_timeout(1100); pg.click("#v591-cb-go"); pg.wait_for_timeout(2500)
        dong = pg.evaluate("""()=>{function T(id){var e=document.getElementById(id);return e?String(e.textContent||'').trim():null;}
          var di=window.__prDist79||{}; var g={}; try{g=JSON.parse(localStorage.getItem('pickrun_geo_cache')||'{}');}catch(e){}
          return {from:(document.getElementById('req-from')||{}).value, to:(document.getElementById('req-to')||{}).value, m:di.m, known:di.known, guide:T('price-guide-text'),
            feeTxt:String((document.getElementById('v193-fee')||{}).innerText||'').replace(/\\s+/g,' '),
            preAmt:getComputedStyle(document.getElementById('v193-fee-amt'),'::before').content, preTot:getComputedStyle(document.getElementById('v193-fee-total'),'::before').content,
            dongOn:document.body.classList.contains('v217-dong-on'), badge:(function(){var e=document.getElementById('v217-dong-to');return e?{hidden:e.hidden,txt:e.textContent}:null;})(),
            cache:g['경기도 김포시 사우동']||null};}""")
        ok("19 [390] ③ 풍무역→사우동 — 오염 캐시(9.2km급)가 있어도 정본 좌표로 1~2km(≈1.4km) · 9.2km/13,000원 0",
           1000 <= (dong["m"] or 0) <= 2000 and dong["known"] and "약 1.4km" in (dong["guide"] or "")
           and "9.2" not in (dong["guide"] or "") and "13,000" not in dong["feeTxt"]
           and dong["cache"] and abs(dong["cache"]["lat"] - 37.6203) < 0.0005 and abs(dong["cache"]["lng"] - 126.7198) < 0.0005
           and dong["to"].endswith("사우동"), dong)
        ok("20 [390] ③ 동 중심 기준 배지 + 1단계 요금 '약' 표기 — 약 4,000원 / 약 4,500원(총 결제금액)",
           dong["dongOn"] and dong["badge"] and (not dong["badge"]["hidden"]) and dong["badge"]["txt"] == "동 중심 기준"
           and dong["preAmt"] == '"약 "' and dong["preTot"] == '"약 "' and "4,500원" in dong["feeTxt"], dong)
        pg.screenshot(path=os.path.join(OUT, "v219_dong_step1_390.png"))
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(500)
        pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(300)
        pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(1400)
        d3 = pg.evaluate("""()=>{function T(id){var e=document.getElementById(id);return e?String(e.textContent||'').trim():null;}
          return {pay:T('v85-total-pay'), ts:(document.querySelector('.total-sticky .ts-v')||{}).textContent, fee:T('as-fee'),
            prePay:getComputedStyle(document.getElementById('v85-total-pay'),'::before').content, preFee:getComputedStyle(document.getElementById('as-fee'),'::before').content,
            box:String((document.getElementById('v85-total-box')||{}).innerText||'').replace(/\\s+/g,' '), badge:(function(){var e=document.getElementById('v217-dong-total');return e?e.textContent:null;})()};}""")
        ok("21 [390] ③ 3단계 동 단위 — 총액 4,500원 · 스티키/심부름비/총액 앞 '약' · '동 중심 기준' 배지 · 총액=심부름비+500",
           d3["pay"] == "4,500원" and d3["ts"] == "4,500원" and d3["fee"] == "4,000원"
           and d3["prePay"] == '"약 "' and d3["preFee"] == '"약 "' and d3["badge"] == "동 중심 기준"
           and "동 중심 기준" in d3["box"], d3)
        pg.evaluate("()=>{try{window.w79GoStep(1);}catch(e){}}"); pg.wait_for_timeout(600)
        # 출구 검색 — 없는 출구 안내
        pg.click("#req-to"); pg.wait_for_timeout(500); pg.fill("#af75-q", "사우역 1번 출구"); pg.wait_for_timeout(2600)
        ex = pg.evaluate("""()=>{var l=document.getElementById('af75-list'); var n=document.getElementById('v219-exit-note'); var rows=[].slice.call(document.querySelectorAll('#af75-list .af75-row'));
          return {rows:rows.map(function(r){return r.innerText.replace(/\\s+/g,' ').trim();}), note:n?{txt:n.textContent,disp:getComputedStyle(n).display,top:Math.round(n.getBoundingClientRect().top),first:l.firstElementChild===n}:null,
            firstRowTop:rows.length?Math.round(rows[0].getBoundingClientRect().top):null};}""")
        ok("22 [390] ④ '사우역 1번 출구' — 첫 결과 2번 출구 · 최상단 노란 안내 '%s'" % EXIT_MSG,
           ex["rows"] and "김포 사우역 2번 출구" in ex["rows"][0] and ex["note"] and ex["note"]["txt"] == EXIT_MSG
           and ex["note"]["disp"] != "none" and ex["note"]["first"] and ex["note"]["top"] < ex["firstRowTop"], ex)
        pg.screenshot(path=os.path.join(OUT, "v219_exit_missing_390.png"))
        pg.fill("#af75-q", "구래역 1번 출구"); pg.wait_for_timeout(2600)
        ex2 = pg.evaluate("""()=>({rows:[].slice.call(document.querySelectorAll('#af75-list .af75-row')).map(function(r){return r.innerText.replace(/\\s+/g,' ').trim();}), note:(function(){var n=document.getElementById('v219-exit-note'); return n?{txt:n.textContent,disp:getComputedStyle(n).display}:null;})()})""")
        ok("23 [390] ④ '구래역 1번 출구' — 정확 일치 1번 출구가 최상단 · 안내 숨김 · 2번 출구도 아래 유지",
           len(ex2["rows"]) >= 2 and "김포 구래역 1번 출구" in ex2["rows"][0] and "김포 구래역 2번 출구" in ex2["rows"][1]
           and (not ex2["note"] or ex2["note"]["disp"] == "none"), ex2)
        pg.fill("#af75-q", "풍무역 2번 출구"); pg.wait_for_timeout(2600)
        ex3 = pg.evaluate("""()=>({rows:[].slice.call(document.querySelectorAll('#af75-list .af75-row')).map(function(r){return r.innerText.replace(/\\s+/g,' ').trim();}), note:(function(){var n=document.getElementById('v219-exit-note'); return n?{txt:n.textContent,disp:getComputedStyle(n).display}:null;})()})""")
        ok("24 [390] ④ '풍무역 2번 출구'(1번만 존재) — '2번 출구는 없어요 · 가까운 1번 출구로 보여드려요' + 1번 출구 최상단",
           ex3["note"] and ex3["note"]["disp"] != "none" and ex3["note"]["txt"] == "2번 출구는 없어요 · 가까운 1번 출구로 보여드려요"
           and ex3["rows"] and "김포 풍무역 1번 출구" in ex3["rows"][0], ex3)
        ok("24b [390] pageerror 0 (동·출구)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ D. 비로그인 설정 · 약관 ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); pg.click('[data-tab="mypickgo"]'); pg.wait_for_timeout(1100)
        pg.click("#my-gear"); pg.wait_for_timeout(900)
        gs = pg.evaluate("""()=>{var m=document.getElementById('my-settings-modal'); return {open:!m.classList.contains('hidden'), txt:String(m.innerText||'').replace(/\\s+/g,' '),
          logoutDisp:getComputedStyle(document.getElementById('my46-logout')).display, rowTxt:(function(){var rs=[].slice.call(document.querySelectorAll('#my-settings-modal .setting-row')); var r=rs.filter(function(x){return /계정 관리/.test(x.innerText);})[0]; return r?r.innerText.replace(/\\s+/g,' ').trim():null;})()};}""")
        ok("25 [390] ⑤ 비로그인 설정 — '로그아웃'·'회원 탈퇴' 문구 0 · 계정 관리 줄 '수신 동의 설정' · 내 정보 로그아웃 숨김",
           gs["open"] and "로그아웃" not in gs["txt"] and "회원 탈퇴" not in gs["txt"]
           and "수신 동의 설정" in gs["txt"] and gs["logoutDisp"] == "none"
           and gs["rowTxt"] and "수신 동의 설정" in gs["rowTxt"], gs)
        pg.screenshot(path=os.path.join(OUT, "v219_guest_settings_390.png"))
        pg.evaluate("()=>{var rs=[].slice.call(document.querySelectorAll('#my-settings-modal .setting-row')); var r=rs.filter(function(x){return /계정 관리|수신 동의/.test(x.innerText);})[0]; if(r)r.click();}"); pg.wait_for_timeout(1000)
        acc = pg.evaluate("""()=>{var l=document.getElementById('acc-logout-btn'), d=document.getElementById('acc-delete-btn'), m=document.getElementById('account-modal');
          return {open:!m.classList.contains('hidden'), lDisp:l?getComputedStyle(l).display:null, dDisp:d?getComputedStyle(d).display:null, txt:String(m.innerText||'').replace(/\\s+/g,' ')};}""")
        ok("26 [390] ⑤ 비로그인 내 계정 관리 — 로그아웃·회원 탈퇴 버튼 display none · 화면 문구에 '로그아웃'/'회원 탈퇴' 0",
           acc["open"] and acc["lDisp"] == "none" and acc["dDisp"] == "none"
           and "로그아웃" not in acc["txt"] and "회원 탈퇴" not in acc["txt"], acc)
        pg.evaluate("()=>{try{closeModal('account-modal');}catch(e){}}"); pg.wait_for_timeout(500)
        pg.evaluate("()=>{try{openTerms();}catch(e){}}"); pg.wait_for_timeout(1300)
        tm = pg.evaluate("""()=>{var m=document.getElementById('terms-modal'), sh=m.querySelector('.modal-sheet'), tb=document.querySelector('.tabbar'); var ct=getComputedStyle(tb), cs=getComputedStyle(sh), cm=getComputedStyle(m);
          return {open:!m.classList.contains('hidden'), bodyCls:document.body.className, tabVis:ct.visibility, tabOp:ct.opacity, sheetBg:cs.backgroundColor, z:cm.zIndex, shBottom:Math.round(sh.getBoundingClientRect().bottom), vh:window.innerHeight};}""")
        ok("27 [390] ⑤ 약관 시트 — 열림 중 하단 탭바 hidden·opacity 0 · z-index 1500 · 흰 불투명 배경 · 시트가 화면 하단까지 덮음",
           tm["open"] and "v219-terms-open" in tm["bodyCls"] and tm["tabVis"] == "hidden" and tm["tabOp"] == "0"
           and tm["z"] == "1500" and tm["sheetBg"] == "rgb(255, 255, 255)" and tm["shBottom"] >= tm["vh"], tm)
        pg.screenshot(path=os.path.join(OUT, "v219_terms_390.png"))
        ok("27b [390] pageerror 0 (설정·약관)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ E. 토스트 겹침 · 이전 단계 · 반경 유지 · FAQ ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); open_step1(pg)
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'}); window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
        pg.wait_for_timeout(340)
        ts = pg.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();var c=getComputedStyle(e);if(c.display==='none'||b.width<2)return null;return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right)};}
          var n=document.getElementById('v218-same-note1'), t=document.getElementById('toast');
          function ov(a,x){if(!a||!x)return 0;return Math.round(Math.max(0,Math.min(a.r,x.r)-Math.max(a.l,x.l))*Math.max(0,Math.min(a.b,x.b)-Math.max(a.t,x.t)));}
          return {note:R(n), nTxt:n?n.textContent:null, toast:R(t), show:t?t.classList.contains('show'):null, ov:ov(R(n),R(t)), noteDisp:n?getComputedStyle(n).display:null};}""")
        ok("28 [390] ⑥ 동일 주소 빨간 안내 ↔ 토스트 겹침 0 — 안내 온전히 보이고 토스트와 서로 안 가림(v4.5.223 카드 컴팩트로 토스트가 아래 슬롯)",
           ts["show"] and ts["noteDisp"] != "none" and ts["nTxt"] == "출발지와 도착지를 다르게 골라 주세요"
           and ts["toast"] and (ts["toast"]["b"] <= ts["note"]["t"] or ts["note"]["b"] <= ts["toast"]["t"]) and ts["ov"] == 0, ts)
        pg.screenshot(path=os.path.join(OUT, "v219_same_toast_390.png"))
        # 2단계 이전 단계 → 모달 없이 바로 1단계
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(600)
        pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(500)
        pg.click("#w79-back"); pg.wait_for_timeout(700)
        bk = pg.evaluate("""()=>({step:window.__w79Step, modals:[].slice.call(document.querySelectorAll('.modal-backdrop:not(.hidden)')).map(function(m){return m.id;}), item:(document.getElementById('req-item')||{}).value})""")
        ok("29 [390] ⑥ 2단계 '이전 단계' — 초안 보호 모달 없이 바로 1단계 · 입력값 보존",
           bk["step"] == 1 and len(bk["modals"]) == 0 and bk["item"] == "우유 2팩", bk)
        pg.click("#v194-req-back"); pg.wait_for_timeout(700)  # step1 나가기 → 보호 모달
        lv = pg.evaluate("()=>({step:window.__w79Step, modals:[].slice.call(document.querySelectorAll('.modal-backdrop:not(.hidden)')).map(function(m){return m.id;})})")
        ok("30 [390] ⑥ 1단계에서 나가기(뒤로 화살표) — 초안 보호 모달 'v128-draft-modal' 표시(닫기/나가기만 보호)",
           lv["step"] == 1 and "v128-draft-modal" in lv["modals"], lv)
        pg.evaluate("()=>{try{window.prDraftKeep128();}catch(e){}}"); pg.wait_for_timeout(400)
        pg.click("#v84-req-close"); pg.wait_for_timeout(650)
        cl = pg.evaluate("()=>({modals:[].slice.call(document.querySelectorAll('.modal-backdrop:not(.hidden)')).map(function(m){return m.id;})})")
        ok("30b [390] ⑥ 닫기(X) — 초안 보호 모달 표시", "v128-draft-modal" in cl["modals"], cl)
        ok("30c [390] pageerror 0 (토스트·이전 단계)", len(errs) == 0, errs[:3])
        ctx.close()

        # 반경 클램프 유지
        ctx, pg = new_mobile(b, geo=False); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        def rstate(pg):
            return pg.evaluate("""()=>({hr:window.homeRadius, kr:(document.getElementById('kr-dd-radius-t')||{}).textContent, m46:(document.getElementById('m46-radius-t')||{}).textContent, rad:(typeof boundaryRadius!=='undefined'?boundaryRadius:null), ls:localStorage.getItem('pickrun_radius219')})""")
        pg.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg.wait_for_timeout(1500)
        pg.evaluate("()=>{try{toggleKrDD('radius');}catch(e){}}"); pg.wait_for_timeout(400)
        pg.evaluate("()=>{try{pickKrDD('radius',5000);}catch(e){}}"); pg.wait_for_timeout(1500)
        r5 = rstate(pg)
        pg.evaluate("()=>{try{document.getElementById('m46-radius').click();}catch(e){}}"); pg.wait_for_timeout(400)
        pg.evaluate("()=>{try{setMapSheetTab('route');}catch(e){}}"); pg.wait_for_timeout(1800)
        rc = rstate(pg)
        pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3200)
        rr = rstate(pg)
        pg.evaluate("()=>{try{switchTab('calls');}catch(e){}}"); pg.wait_for_timeout(900)
        rh = rstate(pg)
        ok("31 [390] ⑥ 가는 길 1km 클램프 — 5km→1km 후 새로고침해도 홈 칩·지도 칩·반경 모두 1km 유지(5km 복귀 0)",
           r5["hr"] == 5000 and rc["hr"] == 1000 and rc["rad"] == 1000
           and rr["hr"] == 1000 and rr["kr"] == "1km" and rr["m46"] == "1km" and rr["rad"] == 1000 and rr["ls"] == "1000"
           and rh["kr"] == "1km", {"r5": r5, "rc": rc, "rr": rr, "rh": rh})
        ok("31b [390] pageerror 0 (반경)", len(errs) == 0, errs[:3])
        ctx.close()

        # FAQ 배지
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); pg.click('[data-tab="mypickgo"]'); pg.wait_for_timeout(1000)
        pg.evaluate("()=>{try{openSub('help');}catch(e){}}"); pg.wait_for_timeout(1800)
        faq = pg.evaluate("""()=>({badge:(document.getElementById('faq-count')||{}).textContent, n:document.querySelectorAll('#faq-help-list .faq-item').length})""")
        ok("32 [390] ⑥ FAQ 배지 숫자 = 실제 표시 항목 수 일치(%s개)" % faq["n"],
           faq["n"] >= 1 and str(faq["n"]) == str(faq["badge"]).strip(), faq)
        ok("32b [390] pageerror 0 (FAQ)", len(errs) == 0, errs[:3])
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
    print("v4.5.223 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad: print("  FAIL", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
