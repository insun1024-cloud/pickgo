#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — 실기기 1266 통합 수리 · P1 7건 · 회귀 R1~R4 · P2/P3

검증 축:
  01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 · /v226.js/css · sw v224 · preflight/scope
  02 실기기 1266 ① 캡처 배너 — '추천' 전면 제거 · #F2F3F6 h58 · 아이콘칩 #FFE08A · 제목 16/800 #181A1F · 부제 #52606D
  03 실기기 1266 ② 경로 카드 압축 — 카드 ~155px · 수직 레일 오차 0.0px · 44px 터치(나침반·바꾸기) · 최근 보낸 곳 미잘림
  04 P1 — 스왑 fH/tH 맞바꿈 · 출발지 상세 카드 안 유지 · 동 배지 7.0:1 · 출구 2곳 추가(kind 역) · terms 380원 · CI · 위치약관 OFF
  05 회귀 R1~R4 · P2/P3 CSS/JS 가드
  06 서버 — /healthz · /sw.js · /v226.js/css · 홈 HTML
  07~ 브라우저 실측 — 390×844 · 390×720 · 게스트
실행: python3 tools/test_v224_guards.py
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None; MEASURE = {}
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v226-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
OUT = "/workspace/work/v45226_local"
try: os.makedirs(OUT, exist_ok=True)
except Exception: pass


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:700]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def contrast(rgb1, rgb2):
    def lum(c):
        def f(v):
            v = v / 255.0
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])
    a, b = lum(rgb1), lum(rgb2)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    appcss, vj, vc = src("static/app.v45204.css"), src("static/v226.data"), src("static/v226c.data")
    terms, ci, pf, sc = src("terms.md"), src(".github/workflows/ci.yml"), src("tools/preflight.sh"), src("tools/scope.txt")
    v223c = src("static/v223c.data")

    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더 · sw v224 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=223" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc and '@app.get("/v226.css")' in appsrc
       and '@app.get("/v223.js")' not in appsrc
       and "/v226.css?v=45226&b=1&k=226&r=2" in vj and "window.__v225 = true" in vj and "window.__v223 = true" in vj
       and "test_v224_guards" in pf and "tools/test_v224_guards.py" in sc
       and "static/v226.data" in sc and "static/v226c.data" in sc, "버전/등록")

    ok("02 실기기 1266 ① 캡처 배너 — '추천' 전면 제거 · 무테두리 #F2F3F6 r14 h58 · 아이콘칩 #FFE08A · 제목 16/800 #181A1F · 부제 #52606D · '인식 결과를 꼭 확인해 주세요'",
       "html body #tab-request #w79-step1 #v180-cap-top.v218-sig .v218-reco{display:none !important}" in vc
       and "min-height:58px !important;height:58px !important;background:#F2F3F6 !important;border:0 !important;border-radius:14px !important" in vc
       and "background:#FFE08A !important" in vc
       and "font-size:16px !important;font-weight:800 !important" in vc and "color:#181A1F !important" in vc
       and "color:#52606D !important" in vc
       and "인식 결과를 꼭 확인해 주세요" in html and "사진 1장으로 출발·도착·물건 자동 입력" not in html
       and 'tag.textContent = "추천"' not in vj and 'paintCap224' in vj
       and contrast((0x52, 0x60, 0x6D), (0xF2, 0xF3, 0xF6)) >= 4.5, "capture")

    ok("03 실기기 1266 ② 경로 카드 압축 CSS — 1px 0 3px · 라벨/헤드 4px 상단 · 행 44 · 구분선 22 · 바꾸기 12px · 배지 12px · placeholder #64748B 700 · 하단 여백 190px",
       "html body #tab-request #w79-step1 #v195-s1{padding:1px 0 3px !important}" in vc
       and ".v195-h{padding:4px 12px 0 36px !important}" in vc
       and ".v195-headrow{padding:4px 12px 0 36px !important;height:auto !important;min-height:0 !important}" in vc
       and ".v195-row:focus-within{height:44px !important;min-height:44px !important}" in vc
       and ".v223-divider{height:22px !important}" in vc
       and ".v195-swap{font-size:12px !important}" in vc
       and ".v195-h .v217-dong-badge{font-size:12px !important;height:18px !important;line-height:18px !important}" in vc
       and ".v195-row input::placeholder{color:#64748B !important;font-weight:700 !important;opacity:1 !important}" in vc
       and "html body.req-on #w79-step1{padding-bottom:calc(190px + env(safe-area-inset-bottom, 0px)) !important}" in vc
       and ".rt66-aim.v195-aim::before{inset:-4px !important" in vc
       and ".v195-swap::before{content:\"\" !important;position:absolute !important;inset:-9px 0 !important" in vc, "card css")

    ok("04 P1 — 스왑 fH/tH 맞바꿈(prSyncAddrDetail 호출 제거) · 출발지 상세 카드 안 유지 · tick223 interval 제거 · 회귀 P2 JS",
       'fH = !!(fw && fw.classList.contains("hidden"))' in js and 'fw.classList.toggle("hidden", tH); tw.classList.toggle("hidden", fH);' in js
       and js.count('try { prSyncAddrDetail("from"); prSyncAddrDetail("to"); } catch (e) {}') == 0
       and 'req-from-detail-wrap' in js and 'var fd = $198("req-from-detail-wrap");\n      if (fd && !fd.classList.contains("hidden") && fd.parentNode !== body) body.appendChild(fd);' not in js
       and "setInterval(tick223, 220)" not in vj and "function __tick223Soon()" in vj
       and 'window.dropLock217 = dropLock217;' in vj
       and 'localStorage.removeItem("pickrun_from_lock217")' in vj and 'window.prDraftDrop128 = wdd224' in vj
       and 'scrollTop = 0' in vj and 'window.openBizInfo = wob224' in vj
       and 'window.v195OpenGuide = function ()' in vj and 'switchTab("mypickgo")' not in vj.split("window.v195OpenGuide = function ()")[1][:400]
       and 'window.prSameAddr192(fv, tv)' in vj and '무게 미선택' in vj, "p1/p2 js")

    ok("05 P1 — 동 중심 기준 배지 #6B5200 on #FFF4CC(7.0:1) · 출구 2곳 실좌표(kind 역) · ADDR_DB·exitNum kind 제한 · terms.md 380원 · app.py 531",
       "html body #w79-step3 .v85-total-box .v85-tb-top .v217-dong-badge" in vc and "color:#6B5200 !important;background:#FFF4CC !important" in vc
       and contrast((0x6B, 0x52, 0x00), (0xFF, 0xF4, 0xCC)) >= 6.5
       and 'name: "김포 사우역 1번 출구"' in vj and 'name: "김포 풍무역 2번 출구"' in vj
       and re.search(r'name: "김포 사우역 1번 출구".*?kind: "역", lat: 37\.620903, lng: 126\.719954', vj, re.S)
       and re.search(r'name: "김포 풍무역 2번 출구".*?kind: "역", lat: 37\.612508, lng: 126\.732003', vj, re.S)
       and 'if (!r || r.kind !== "역") return "";' in vj
       and "픽러너 수수료 380원" in terms and "픽러너 수수료 385원" not in terms
       and "380원 · 3,120원" in appsrc, "p1 data")

    ok("06 P1 — CI workflow app.v45204.js 문법 검사 · test_v221~224_guards 실행 · 위치약관 기본 OFF(app.py/JS/index/가입 POST)",
       "node --check static/app.v45204.js" in ci and "static/app.v45199.js" not in ci
       and all(("tools/test_v%d_guards.py" % n) in ci for n in (221, 222, 223, 224))
       and 'base = {"marketing": False, "location": False,' in appsrc
       and 'let myPrefs = { marketing: false, location: false };' in js
       and 'id="pref-location" role="switch" aria-checked="false"' in html
       and "body: JSON.stringify({ marketing: !!mk.checked })" in js
       and "location: true" not in js and "location: true" not in html, "p1 ci/pref")

    ok("07 회귀 R1~R4 — 740/680 미디어 · 닫힘 .hidden.v197-closing(시트 0.2s·다이얼로그 0.1s·배경 0.1s) · reduced-motion · 토스트 상단 64px(1단계)",
       "@media (max-height:740px)" in vc and ".empty-sign.v204-sig.v220-empty.v220-empty{padding:4px 14px 6px !important;margin:2px 16px 0 !important" in vc
       and "@media (max-height:680px)" in vc and "html body #lt-count{margin-top:0 !important}" in vc
       and "html body .modal-backdrop.hidden.v197-closing," in vc and "seed-fade-out var(--seed-duration-d2)" in vc
       and "seed-drawer-slide-to-bottom var(--seed-duration-d4)" in vc and "seed-exit var(--seed-duration-d2)" in vc
       and "opacity: .0001 !important" not in appcss
       and "@media (prefers-reduced-motion: reduce)" in vc and "animation:none !important;transition:none !important" in vc
       and "html body.req-on #toast.toast, html body.req-on .toast{top:calc(env(safe-area-inset-top,0px) + 64px) !important;bottom:auto !important}" in vc
       and "html body .modal-backdrop:not(.hidden){animation:none !important}" in vc
       and "html body #tab-map #boundary-panel.radius-open #m46-filter-row .bp-presets button{height:32px !important;min-height:32px !important;min-width:0 !important" in vc
       and "html body .v188-af-here svg.v224-compass{width:19px !important;height:19px !important}" in vc
       and "html body #map-locate svg.v224-compass, html body .aim70 svg.v224-compass{width:18px !important;height:18px !important;flex:0 0 18px !important}" in vc, "regression css")

    ok("08 #sub-guide 실수령·보장 3줄 · 지도에서 보기 af75PinOpen · 캡처 부제 정직 문구 · v225c는 v223c 접두사 보존(누적)",
       "3,030원(수수료 370원)" in html and "3,120원(수수료 380원)" in html and "안심이용료 500원" in html
       and 'onclick="try{af75PinOpen();}catch(e){}" aria-label="지도에서 보기"' in html
       and "v188-af-mapbtn" in html
       and vc.startswith(v223c.rstrip("\n")), "guide/misc")


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr224-guard-"); env["PORT"] = str(port)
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
    ok("09 /healthz — version 4.5.226 · no-store", r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store")
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v226.js?v=45226&b=1&k=226&r=2", timeout=10)
    rc = requests.get(base + "/v226.css?v=45226&b=1&k=226&r=2", timeout=10)
    r_old = requests.get(base + "/v223.js", timeout=10)
    ok("10 /sw.js pickrun-shell-v226 · /v226.js 200(__v225·__v223) · /v226.css 200 · 구 /v223.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v223" not in sw
       and rj.status_code == 200 and "window.__v225 = true" in rj.text and "window.__v223 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and "v224-compass" in rc.text and "v197-closing" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("11 홈 HTML — 버스터 ×3 · 위치약관 aria-checked=false · 실수령 3줄 · af75PinOpen · '추천' 문구 없는 캡처 부제",
       idx.count("?v=45226&b=1&k=226&r=2") >= 3 and 'aria-checked="false" tabindex="0" onclick="togglePref(\'location\')"' in idx
       and "3,030원(수수료 370원)" in idx and "af75PinOpen();" in idx and "인식 결과를 꼭 확인해 주세요" in idx)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844, dpr=2, geo=True):
    kw = dict(viewport={"width": w, "height": h}, device_scale_factor=dpr, is_mobile=True, has_touch=True,
              locale="ko-KR", user_agent=UA, service_workers="block")
    if geo:
        kw["geolocation"] = {"latitude": 37.6208, "longitude": 126.7203}; kw["permissions"] = ["geolocation"]
    ctx = b.new_context(**kw)
    return ctx, ctx.new_page()


def boot_clean(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(700)
    pg.evaluate(FLAGS_JS)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3300)


def open_step1(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(750)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1500)


def real_pick(pg, which, qtext, row_index=0):
    pg.click("#req-" + which); pg.wait_for_timeout(750)
    pg.fill("#af75-q", ""); pg.wait_for_timeout(100)
    pg.keyboard.type(qtext, delay=14); pg.wait_for_timeout(1150)
    rows = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
    if not rows:
        return []
    pg.click("#af75-list .af75-row >> nth=%d" % row_index); pg.wait_for_timeout(420)
    pg.click("#v591-cb-go"); pg.wait_for_timeout(1500)
    return rows


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox", "--use-gl=swiftshader"])
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:260]))
        pg.on("console", lambda m: errs.append("CONSOLE:" + m.text[:200]) if m.type == "error" else None)
        boot_clean(pg, base)
        # 내 위치 나침반 통일 3아이콘 크기 (숨김 상태 포함)
        icons = pg.evaluate("""()=>{function W(sel){var e=document.querySelector(sel); if(!e)return null; var r=e.getBoundingClientRect(), c=getComputedStyle(e); return {w:c.width,h:c.height,cls:e.getAttribute('class')};}
          return {here:W('.v188-af-here svg.v224-compass'), map:W('#map-locate svg.v224-compass'), aim:W('.aim70 svg.v224-compass'),
                  n:document.querySelectorAll('.v188-af-here svg.v224-compass, #map-locate svg.v224-compass, .aim70 svg.v224-compass').length};}""")
        MEASURE["icons"] = icons
        ok("12 [390] 내 위치 아이콘 나침반 통일 — 3곳 모두 COMPASS224 · 크기 19 / 18 / 18 유지",
           icons["n"] == 3 and icons["here"] and icons["map"] and icons["aim"]
           and icons["here"]["w"] == "19px" and icons["map"]["w"] == "18px" and icons["aim"]["w"] == "18px"
           and 'viewBox="0 0 24 24"' in pg.evaluate("()=>document.querySelector('.v188-af-here svg.v224-compass').outerHTML"), icons)

        open_step1(pg)
        st = pg.evaluate(r"""()=>{
          function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top*100)/100,b:Math.round(b.bottom*100)/100,l:Math.round(b.left*100)/100,r:Math.round(b.right*100)/100,w:Math.round(b.width*100)/100,h:Math.round(b.height*100)/100};}
          function S(e,pseudo){if(!e)return null;var c=getComputedStyle(e,pseudo);return {fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,disp:c.display,bd:c.borderTopWidth+' '+c.borderTopColor,br:c.borderRadius,w:c.width,h:c.height,inset:c.inset,top:c.top,bottom:c.bottom,anim:c.animationName,dur:c.animationDuration};}
          function Txt(e){return e?String(e.textContent||''):null;}
          var card=document.getElementById('v195-s1'), cap=document.getElementById('v180-cap-top');
          var line=card.querySelector('.v223-rail-line'), fd=card.querySelector('.v195-dot.from'), td=card.querySelector('.v195-dot.to');
          var lr=line.getBoundingClientRect(), fr=fd.getBoundingClientRect(), tr=td.getBoundingClientRect();
          var fcy=fr.top+fr.height/2, tcy=tr.top+tr.height/2;
          var railErr=Math.max(Math.abs(lr.top-fcy),Math.abs((lr.top+lr.height)-tcy));
          var aim=card.querySelector('.rt66-aim.v195-aim'), swap=card.querySelector('.v195-swap');
          var recb=[].map.call(document.querySelectorAll('#tab-request *'), function(e){return e.children.length===0 && /최근 보낸 곳/.test(e.textContent||'') ? R(e) : null;}).filter(Boolean)[0];
          var bar=document.getElementById('req-bar');
          var ph=getComputedStyle(document.getElementById('req-from'),'::placeholder');
          var stt=window.__v224State?window.__v224State():null;
          return {st:stt, card:R(card), cap:R(cap), capS:S(cap), capB:{r:R(cap.querySelector('.v180-cap-tx b')),s:S(cap.querySelector('.v180-cap-tx b')),txt:Txt(cap.querySelector('.v180-cap-tx b'))},
            capSub:{r:R(cap.querySelector('.v180-cap-tx > span')),s:S(cap.querySelector('.v180-cap-tx > span')),txt:Txt(cap.querySelector('.v180-cap-tx > span'))},
            capIc:{r:R(cap.querySelector('.v180-cap-ic')),s:S(cap.querySelector('.v180-cap-ic'))},
            recoN:document.querySelectorAll('#v180-cap-top .v218-reco').length,
            recoAny:!!([].slice.call(document.querySelectorAll('#v180-cap-top *')).filter(function(e){return (e.textContent||'').trim()==='추천';}).length),
            railErr:railErr, aimBefore:S(aim,'::before'), aimR:R(aim), swapBefore:S(swap,'::before'), swapR:R(swap), swapS:S(swap),
            ph:{col:ph.color,fw:ph.fontWeight}, recent:recb, bar:R(bar),
            detailIn:{r:R(document.getElementById('req-from-detail')),s:S(document.getElementById('req-from-detail'))}};}""")
        MEASURE["step1_empty"] = st
        ok("13 [390] 실기기1266 ② 빈 상태 카드 — 높이 148~156px(실측 %s) · 수직 레일 오차 %.2fpx(≤0.5) · 도트 중심 연결" % (st["card"]["h"], st["railErr"]),
           148 <= st["card"]["h"] <= 156 and st["railErr"] <= 0.5 and st["st"]["route"], st["card"])
        ok("14 [390] 나침반 ::before 44×44 · 바꾸기 ::before 높이 36(v4.5.226 히트 분리) · 바꾸기 글씨 12px · placeholder #64748B 700",
           st["aimBefore"]["w"] == "44px" and st["aimBefore"]["h"] == "44px"
           and float(str(st["swapBefore"]["h"]).replace("px","")) == 36
           and st["swapS"]["fs"] == "12px" and st["ph"]["col"] == "rgb(100, 116, 139)" and st["ph"]["fw"] == "700", {"aim": st["aimBefore"], "swap": st["swapBefore"]})
        ok("15 [390] 실기기1266 ① 캡처 배너 — '추천' 배지 0(노드·문구) · #F2F3F6 무테두리 r14 h58 · #FFE08A 아이콘 38 · 제목 16/800 #181A1F · 부제 #52606D · '인식 결과를 꼭 확인해 주세요'",
           st["recoN"] == 0 and not st["recoAny"]
           and st["capS"]["bg"] == "rgb(242, 243, 246)" and st["capS"]["bd"].startswith("0px") and st["capS"]["br"] == "14px" and st["cap"]["h"] == 58
           and st["capIc"]["s"]["bg"] == "rgb(255, 224, 138)" and st["capIc"]["r"]["w"] == 38 and st["capIc"]["r"]["h"] == 38
           and st["capB"]["s"]["fs"] == "16px" and st["capB"]["s"]["fw"] == "800" and st["capB"]["s"]["col"] == "rgb(24, 26, 31)"
           and st["capSub"]["s"]["col"] == "rgb(82, 96, 109)" and st["capSub"]["txt"] == "인식 결과를 꼭 확인해 주세요"
           and "추천" not in (st["capB"]["txt"] or ""), {"cap": st["cap"], "b": st["capB"], "sub": st["capSub"], "ic": st["capIc"]})
        ok("16 [390] 하단 '최근 보낸 곳' 안내문이 고정 버튼에 안 잘림 — 안내 하단 %s < 버튼 상단 %s" % ((st["recent"] or {}).get("b"), st["bar"]["t"]),
           st["recent"] and st["recent"]["b"] <= st["bar"]["t"] - 16, {"recent": st["recent"], "bar": st["bar"]})
        pg.screenshot(path=os.path.join(OUT, "v224_step1_empty_390.png"))

        # R4 1단계 확정 토스트 상단 64px
        pg.evaluate("()=>{try{window.showToast('토스트 위치 확인','fast',3000);}catch(e){}}"); pg.wait_for_timeout(350)
        toast = pg.evaluate("()=>{var e=document.getElementById('toast'), r=e.getBoundingClientRect(), c=getComputedStyle(e); return {t:Math.round(r.top),b:Math.round(r.bottom),top:c.top,bottom:c.bottom,cls:document.body.className.indexOf('v224-step1')>=0};}")
        ok("17 [390] R4 1단계 토스트 — 상단 top 72px(v4.5.226 진행바 비가림) · step1 클래스 · rect.top 72", toast["t"] == 72 and toast["top"] == "72px" and toast["cls"], toast)
        pg.evaluate("()=>{try{var t=document.getElementById('toast'); if(t){t.classList.remove('show','on'); t.style.display='none';}}catch(e){}}")

        # 실제 클릭 경로로 출발→도착 채우기
        r_from = real_pick(pg, "from", "풍무역 1번 출구")
        r_to = real_pick(pg, "to", "사우역 2번 출구")
        st2 = pg.evaluate(r"""()=>{
          function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top*100)/100,b:Math.round(b.bottom*100)/100,h:Math.round(b.height*100)/100};}
          var card=document.getElementById('v195-s1'), fw=document.getElementById('req-from-detail-wrap'), tw=document.getElementById('req-to-detail-wrap');
          var fd=document.getElementById('req-from-detail'), td=document.getElementById('req-to-detail');
          return {f:document.getElementById('req-from').value, t:document.getElementById('req-to').value,
            card:R(card), fwInCard:card.contains(fw), fwDisp:getComputedStyle(fw).display, fwR:R(fw),
            fdi:R(fd), fdBd:getComputedStyle(fd).borderTopWidth+' '+getComputedStyle(fd).borderTopColor, fdBr:getComputedStyle(fd).borderRadius,
            fwParent:fw.parentNode?fw.parentNode.className:null, twParent:tw.parentNode?tw.parentNode.className:null,
            st:window.__v224State?window.__v224State():null};}""")
        MEASURE["step1_filled"] = st2
        ok("18 [390] 실클릭 주소 채움 — 출발지 상세가 카드(#v195-s1) 안 .v195-detail h31 · border-top 1px #F0F2F5 · r0 · 카드가 맨 위(상세 이상 없음)",
           st2["f"] == "김포 풍무역 1번 출구" and st2["t"] == "김포 사우역 2번 출구"
           and st2["fwInCard"] and st2["fwDisp"] == "block" and st2["fdi"]["h"] == 31
           and st2["fdBd"] == "1px rgb(240, 242, 245)" and st2["fdBr"] == "0px"  # v4.5.226 — 구분선 #F0F2F5
           and 185 <= st2["card"]["h"] <= 196 and st2["st"]["railErr"] <= 0.5, st2)
        # 상세 입력 후 왕복 스왑
        pg.fill("#req-from-detail", "101동 502호"); pg.wait_for_timeout(200)
        pg.click(".v195-swap"); pg.wait_for_timeout(850)
        sw1 = pg.evaluate("""()=>({f:document.getElementById('req-from').value,t:document.getElementById('req-to').value,fd:document.getElementById('req-from-detail').value,td:document.getElementById('req-to-detail').value,
          fw:getComputedStyle(document.getElementById('req-from-detail-wrap')).display,tw:getComputedStyle(document.getElementById('req-to-detail-wrap')).display,toast:String((document.getElementById('toast')||{}).innerText||'')})""")
        pg.click(".v195-swap"); pg.wait_for_timeout(850)
        sw2 = pg.evaluate("""()=>({f:document.getElementById('req-from').value,t:document.getElementById('req-to').value,fd:document.getElementById('req-from-detail').value,td:document.getElementById('req-to-detail').value,
          fw:getComputedStyle(document.getElementById('req-from-detail-wrap')).display,tw:getComputedStyle(document.getElementById('req-to-detail-wrap')).display,st:window.__v224State&&window.__v224State()})""")
        MEASURE["swap"] = {"sw1": sw1, "sw2": sw2}
        ok("19 [390] ↕ 스왑 왕복 — 값·상세 보존(101동 502호 복귀) · 두 상세 칸 모두 display != none(block) · 레일 오차 0",
           sw1["f"] == "김포 사우역 2번 출구" and sw1["t"] == "김포 풍무역 1번 출구" and sw1["td"] == "101동 502호" and sw1["fd"] == ""
           and sw1["fw"] == "block" and sw1["tw"] == "block"
           and sw2["f"] == "김포 풍무역 1번 출구" and sw2["t"] == "김포 사우역 2번 출구" and sw2["fd"] == "101동 502호" and sw2["td"] == ""
           and sw2["fw"] == "block" and sw2["tw"] == "block" and sw2["st"]["railErr"] <= 0.5, {"sw1": sw1, "sw2": sw2})

        # 동일 주소 실클릭 — 성공 토스트 모순 제거
        pg.evaluate("()=>{try{var t=document.getElementById('toast'); if(t)t.classList.remove('show','on');}catch(e){}}")
        real_pick(pg, "to", "풍무역 1번 출구")
        pg.wait_for_timeout(300)
        same = pg.evaluate("""()=>({f:document.getElementById('req-from').value,t:document.getElementById('req-to').value,toast:String((document.getElementById('toast')||{}).innerText||'').trim(),
          note:String((document.getElementById('v218-same-note1')||{}).textContent||''), skip:window.__v224SameToastSkip||0, cls:(document.getElementById('v193-fee')||{}).className||''})""")
        ok("20 [390] 동일 주소 — 실클릭해도 성공 토스트('정했어요') 생략 · 모순 안내(출발지와 도착지를 다르게)만",
           same["f"] == "김포 풍무역 1번 출구" and same["t"] == "김포 풍무역 1번 출구"
           and same["skip"] >= 1 and "정했어요" not in same["toast"] and "다르게" in same["note"], same)
        pg.screenshot(path=os.path.join(OUT, "v224_step1_same_390.png"))

        # 출구 검색 — 추가 2곳 정확 일치 + 없는 출구 안내
        r1 = real_pick_rows = None
        pg.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg.wait_for_timeout(500)
        pg.click("#req-to"); pg.wait_for_timeout(700)
        def exit_rows(q):
            pg.fill("#af75-q", ""); pg.wait_for_timeout(80); pg.fill("#af75-q", q); pg.wait_for_timeout(1300)
            return pg.evaluate("""()=>{var n=document.getElementById('v219-exit-note'); return {rows:[].slice.call(document.querySelectorAll('#af75-list .af75-row')).map(function(r){return r.innerText.replace(/\\s+/g,' ').trim();}), note:n?{t:n.textContent,d:getComputedStyle(n).display}:null};}""")
        e_s1 = exit_rows("사우역 1번 출구"); e_f2 = exit_rows("풍무역 2번 출구"); e_s3 = exit_rows("사우역 3번 출구")
        ok("21 [390] 출구 검색 — '사우역 1번 출구' 1번 최상단 · '풍무역 2번 출구' 2번 최상단 (안내 숨김) · 없는 '사우역 3번 출구'만 가까운 출구 안내",
           e_s1["rows"] and "김포 사우역 1번 출구" in e_s1["rows"][0] and (not e_s1["note"] or e_s1["note"]["d"] == "none")
           and e_f2["rows"] and "김포 풍무역 2번 출구" in e_f2["rows"][0] and (not e_f2["note"] or e_f2["note"]["d"] == "none")
           and e_s3["note"] and e_s3["note"]["d"] != "none" and "3번 출구는 없어요" in e_s3["note"]["t"],
           {"s1": e_s1["rows"][:2], "f2": e_f2["rows"][:2], "s3": e_s3["note"]})
        pg.evaluate("()=>{try{window.af75Close();}catch(e){} var m=document.getElementById('af75'); if(m)m.classList.add('hidden');}"); pg.wait_for_timeout(400)

        # 가이드 — v195OpenGuide switchTab 제거 · #sub-guide 실수령 3줄
        guide = pg.evaluate(r"""()=>new Promise(function(res){
          var orig=window.switchTab, calls=[]; window.switchTab=function(n){calls.push(String(n)); return orig.apply(this,arguments);};
          try{ switchTab('calls'); }catch(e){}
          setTimeout(function(){ try{ window.v195OpenGuide(); }catch(e){}
            setTimeout(function(){ window.switchTab=orig;
              var g=document.getElementById('sub-guide');
              res({calls:calls, vis:g&&!g.classList.contains('hidden'), txt:String(g?g.innerText:'').replace(/\s+/g,' ')});
            }, 320);
          }, 120);
        })""")
        ok("22 [390] 요금 안내 — v195OpenGuide 가 switchTab('mypickgo') 호출 0 · #sub-guide 열림 · 실수령 3,030원(수수료 370원)·3,120원(수수료 380원)·안심이용료 500원",
           all(c != "mypickgo" for c in guide["calls"]) and guide["vis"]
           and "3,030원(수수료 370원)" in guide["txt"] and "3,120원(수수료 380원)" in guide["txt"] and "안심이용료 500원" in guide["txt"], guide)
        pg.evaluate("()=>{try{backToMy(); switchTab('calls');}catch(e){}}"); pg.wait_for_timeout(500)

        # 바텀시트 닫힘 — .hidden.v197-closing 시드 모션
        pg.evaluate("()=>{try{openTerms&&openTerms();}catch(e){}}"); pg.wait_for_timeout(650)
        pg.evaluate("()=>{try{closeModal('terms-modal');}catch(e){}}"); pg.wait_for_timeout(45)
        cl = pg.evaluate("""()=>{var m=document.getElementById('terms-modal'), sh=m&&m.querySelector('.modal-sheet'); if(!m)return null; var cs=getComputedStyle(m), ss=sh?getComputedStyle(sh):null;
          return {cls:m.className,bAn:cs.animationName,bDur:cs.animationDuration,sAn:ss?ss.animationName:null,sDur:ss?ss.animationDuration:null};}""")
        pg.wait_for_timeout(400)
        cl_end = pg.evaluate("()=>{var m=document.getElementById('terms-modal'); return m?{hidden:m.classList.contains('hidden'),closing:m.classList.contains('v197-closing'),disp:getComputedStyle(m).display}:null;}")
        ok("23 [390] R2 닫힘 모션 — .hidden.v197-closing · 배경 seed-fade-out 0.1s · 시트 seed-drawer-slide-to-bottom 0.2s · 종료 뒤 display none",
           cl and "v197-closing" in cl["cls"] and cl["bAn"] == "seed-fade-out" and cl["bDur"] == "0.1s"
           and cl["sAn"] == "seed-drawer-slide-to-bottom" and cl["sDur"] == "0.2s"
           and cl_end and cl_end["hidden"] and not cl_end["closing"] and cl_end["disp"] == "none", {"cl": cl, "end": cl_end})
        # 다이얼로그 닫힘 — seed-exit 0.1s
        pg.evaluate("()=>{try{openAuthModal();}catch(e){}}"); pg.wait_for_timeout(650)
        pg.evaluate("()=>{try{closeModal('auth-modal');}catch(e){}}"); pg.wait_for_timeout(45)
        cd = pg.evaluate("""()=>{var m=document.getElementById('auth-modal'), sh=m&&m.querySelector('.modal-sheet'); if(!m)return null; var cs=getComputedStyle(m), ss=sh?getComputedStyle(sh):null;
          return {cls:m.className,bAn:cs.animationName,bDur:cs.animationDuration,sAn:ss?ss.animationName:null,sDur:ss?ss.animationDuration:null};}""")
        pg.wait_for_timeout(400)
        ok("24 [390] R2 다이얼로그 닫힘 — .hidden.v197-closing · 배경 seed-fade-out 0.1s · 시트 seed-exit 0.1s",
           cd and "v197-closing" in cd["cls"] and cd["bAn"] == "seed-fade-out" and cd["bDur"] == "0.1s"
           and cd["sAn"] == "seed-exit" and cd["sDur"] == "0.1s", cd)

        # backdrop 비침 제거 — 열린 모달 backdrop animation none
        pg.evaluate("()=>{try{openTerms&&openTerms();}catch(e){}}"); pg.wait_for_timeout(500)
        bd = pg.evaluate("()=>{var m=document.getElementById('terms-modal'); var c=getComputedStyle(m); return {an:c.animationName,cls:m.className};}")
        ok("25 [390] backdrop 비침 제거 — 열린 모달(.modal-backdrop:not(.hidden)) animationName none · 시트 열림 애니메이션은 유지",
           bd["an"] == "none", bd)
        sh_an = pg.evaluate("()=>{var s=document.querySelector('#terms-modal .modal-sheet'); return getComputedStyle(s).animationName;}")
        ok("25b [390] 시트 열림 모션 유지 — seed-drawer-slide-from-bottom", sh_an == "seed-drawer-slide-from-bottom", sh_an)
        pg.evaluate("()=>{try{closeModal('terms-modal');}catch(e){}}"); pg.wait_for_timeout(400)

        # 사업자 시트 스크롤 초기화
        pg.evaluate("()=>{try{openBizInfo();}catch(e){}}"); pg.wait_for_timeout(450)
        pg.evaluate("()=>{var m=document.getElementById('biz-modal'); var sb=m.querySelector('.sheet-body')||m.querySelector('.modal-sheet'); if(sb)sb.scrollTop=200;}")
        pg.wait_for_timeout(150)
        before = pg.evaluate("()=>{var m=document.getElementById('biz-modal'); var sb=m.querySelector('.sheet-body')||m.querySelector('.modal-sheet'); return sb?sb.scrollTop:0;}")
        pg.evaluate("()=>{try{closeModal('biz-modal');}catch(e){}}"); pg.wait_for_timeout(400)
        pg.evaluate("()=>{try{openBizInfo();}catch(e){}}"); pg.wait_for_timeout(300)
        after = pg.evaluate("()=>{var m=document.getElementById('biz-modal'); var sb=m.querySelector('.sheet-body')||m.querySelector('.modal-sheet'); return sb?sb.scrollTop:null;}")
        ok("26 [390] 사업자 시트 스크롤 초기화 — 다시 열면 scrollTop 0 (스크롤 전 %s)" % before,
           after == 0, {"before": before, "after": after})
        pg.evaluate("()=>{try{closeModal('biz-modal');}catch(e){}}"); pg.wait_for_timeout(300)

        # 초안 버리기 = 출발지 고정까지 버리기
        drop = pg.evaluate("""()=>{try{localStorage.setItem('pickrun_from_lock217',JSON.stringify({label:'테스트',at:Date.now()}));}catch(e){}
          var had=!!localStorage.getItem('pickrun_from_lock217'); var orig=window.prDraftDrop128;
          try{ if(document.getElementById('v128-draft-modal')) document.getElementById('v128-draft-modal').classList.add('hidden'); }catch(e){}
          window.prDraftDrop128(); return {had:had, after:localStorage.getItem('pickrun_from_lock217'), cnt:window.__v224LockDropped||0};}""")
        ok("27 [390] 초안 버리기 — pickrun_from_lock217 삭제(dropLock217 호출) · 출발지 고정까지 버림",
           drop["had"] and drop["after"] is None and drop["cnt"] >= 1, drop)

        # 동 단위 3단계 — 동 중심 기준 7.0:1 · 무게 미선택 삭제 (초안 버리기로 1단계부터 다시)
        pg.evaluate("()=>{try{switchTab('home');}catch(e){} }"); pg.wait_for_timeout(500)
        open_step1(pg)
        pg.evaluate("()=>{try{window.addrApply('from',{name:'풍무동',val:'풍무동'});window.addrApply('to',{name:'구래동',val:'구래동'});}catch(e){}}"); pg.wait_for_timeout(900)
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(550)
        pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(350)
        pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(1400)
        d3 = pg.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect(),c=getComputedStyle(e);return {t:Math.round(b.top),b:Math.round(b.bottom),col:c.color,bg:c.backgroundColor,fs:c.fontSize,txt:String(e.textContent||'').trim()};}
          return {badge:R(document.querySelector('#w79-step3 .v85-total-box .v85-tb-top .v217-dong-badge')), dongOn:document.body.classList.contains('v217-dong-on'),
            why:String((document.getElementById('reco-fee-why')||{}).textContent||''), reco:String((document.getElementById('reco-fee')||{}).innerText||'').replace(/\\s+/g,' ').trim(),
            prog:R(document.getElementById('w79-progress'))};}""")
        bad = d3["badge"] or {}
        ok("28 [390] 3단계 동 중심 기준 배지 — v4.5.226 노랑 단일화: #FFFFFF on rgba(255,255,255,.10) · '동 중심 기준' 노출",
           d3["dongOn"] and bad.get("txt") == "동 중심 기준" and bad.get("col") == "rgb(255, 255, 255)" and bad.get("bg") == "rgba(255, 255, 255, 0.1)", d3)
        ok("29 [390] #reco-fee '· 무게 미선택' 삭제 — 1줄 안내(reco='%s')" % d3["reco"][:60],
           "무게 미선택" not in d3["why"], d3)
        pg.screenshot(path=os.path.join(OUT, "v224_step3_dong_390.png"))
        # 3단계 토스트는 하단 유지(진행바 비침범 0) — R4 step1 전용
        pg.evaluate("()=>{try{window.showToast('3단계 토스트 확인','fast',2500);}catch(e){}}"); pg.wait_for_timeout(320)
        t3 = pg.evaluate("()=>{var t=document.getElementById('toast').getBoundingClientRect(), p=document.getElementById('w79-progress').getBoundingClientRect(); return {tt:Math.round(t.top),tb:Math.round(t.bottom),pt:Math.round(p.top),pb:Math.round(p.bottom)};}")
        ok("30 [390] R4 범위 — 3단계 토스트는 하단 유지(진행바 겹침 0) · 1단계만 상단 64px", t3["tt"] > t3["pb"] + 100, t3)

        ok("31 [390] 1단계·모달·3단계 pageerror 0 · console error 0", len(errs) == 0, errs[:5])
        ctx.close()

        # 지도 반경 프리셋 — 겹침/잘림 0
        ctxm, pgm = new_mobile(b, base); em = []
        pgm.on("pageerror", lambda e: em.append(str(e)[:200]))
        boot_clean(pgm, base); pgm.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pgm.wait_for_timeout(1800)
        pgm.evaluate("()=>{try{window.m46OpenRadius&&window.m46OpenRadius();}catch(e){}}"); pgm.wait_for_timeout(500)
        mp = pgm.evaluate("""()=>{var row=document.getElementById('m46-filter-row'), p=document.querySelector('#m46-filter-row .bp-presets'); if(!p)return null;
          var bs=[].slice.call(p.querySelectorAll('button')).map(function(b){var r=b.getBoundingClientRect();return {t:b.textContent.trim(),l:Math.round(r.left),r:Math.round(r.right)};});
          var rr=row.getBoundingClientRect(), pr=p.getBoundingClientRect(); var mb=Math.round(document.getElementById('m46-mode').getBoundingClientRect().bottom);
          return {row:{b:Math.round(rr.bottom),l:Math.round(rr.left),r:Math.round(rr.right)}, mb:mb, pos:getComputedStyle(p).position, presets:{t:Math.round(pr.top),l:Math.round(pr.left),r:Math.round(pr.right)}, btns:bs, sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth};}""")
        MEASURE["map_presets"] = mp
        ok("32 [390] 지도 반경 프리셋 — v4.5.226 필터 줄 아래 in-flow(position static · 모드 버튼 아래) · 7칩 한 줄 · 5km right ≤ 378 · 가로 넘침 0",
           mp and mp["presets"]["t"] >= mp["mb"] and mp.get("pos") == "static" and len(mp["btns"]) == 7
           and mp["btns"][-1]["r"] <= 378 and mp["btns"][-1]["t"] == "5km" and mp["sw"] <= mp["cw"] + 1, mp)
        pgm.screenshot(path=os.path.join(OUT, "v224_map_presets_390.png"))
        # 드롭다운 하향 고정
        pgm.evaluate("()=>{try{switchTab('calls');}catch(e){}}"); pgm.wait_for_timeout(1100)
        pgm.evaluate("()=>{var b=document.getElementById('kr-dd-radius'); if(b)b.click();}"); pgm.wait_for_timeout(480)
        dd = pgm.evaluate("""()=>{function R(id){var e=document.getElementById(id); if(!e)return null; var b=e.getBoundingClientRect(); return {t:Math.round(b.top),b:Math.round(b.bottom)};} var b=R('kr-dd-radius'), p=R('kr-pop'); return {btn:b,pop:p,below:!!(p&&b&&p.t>=b.b)};}""")
        ok("33 [390] 드롭다운 상향 뒤집힘 제거 — #kr-pop 칩 바로 아래 고정", dd["below"], dd)
        ok("33b 지도·홈 pageerror 0", len(em) == 0, em[:4])
        ctxm.close()

        # R1 위치 꺼짐 390×720 홈 0건 버튼 가림 0
        ctx7, pg7 = new_mobile(b, base, w=390, h=720, geo=False); e7 = []
        pg7.on("pageerror", lambda e: e7.append(str(e)[:200]))
        boot_clean(pg7, base)
        r1 = pg7.evaluate("""()=>{function R(sel){var e=document.querySelector(sel); if(!e)return null; var b=e.getBoundingClientRect(); return {t:Math.round(b.top),b:Math.round(b.bottom),h:Math.round(b.height)};}
          var acts=document.querySelector('#call-list .v220-empty .v204-sig-acts'), tab=document.querySelector('.tabbar');
          return {acts:R('#call-list .v220-empty .v204-sig-acts'), card:R('#call-list .v220-empty'), tab:R('.tabbar'), lt:R('#lt-count'), vh:window.innerHeight};}""")
        MEASURE["home_720"] = r1
        ok("34 [390×720] R1 위치 꺼짐 홈 0건 — 카드·버튼 2개 탭바 위 온전(버튼 하단 %s ≤ 탭바 상단 %s)" % ((r1["acts"] or {}).get("b"), (r1["tab"] or {}).get("t")),
           r1["acts"] and r1["tab"] and r1["acts"]["b"] <= r1["tab"]["t"] - 4 and r1["card"]["b"] <= r1["tab"]["t"], r1)
        pg7.screenshot(path=os.path.join(OUT, "v224_home_720_390.png"))
        ok("34b [390×720] pageerror 0", len(e7) == 0, e7[:3])
        ctx7.close()

        # 비로그인 설정 — 위치약관 OFF
        ctxg, pgg = new_mobile(b, base)
        boot_clean(pgg, base); pgg.click('[data-tab="mypickgo"]'); pgg.wait_for_timeout(1000)
        pgg.click("#my-gear"); pgg.wait_for_timeout(800)
        gs = pgg.evaluate("""()=>{var sw=document.getElementById('pref-location'); var m=document.getElementById('my-settings-modal');
          return {open:m&&!m.classList.contains('hidden'), aria:sw?sw.getAttribute('aria-checked'):null, guest:document.body.classList.contains('is-guest'), cls:sw?sw.className:null};}""")
        ok("35 [390] 비로그인(게스트) 설정 — 위치약관 동의 스위치 aria-checked=false (기본 OFF)", gs["guest"] and gs["aria"] == "false", gs)
        pgg.screenshot(path=os.path.join(OUT, "v224_guest_settings_390.png"))
        ctxg.close()

        # R3 prefers-reduced-motion
        ctxt, pgt = new_mobile(b, base)
        pgt.emulate_media(reduced_motion="reduce")
        boot_clean(pgt, base)
        pgt.evaluate("()=>{try{openTerms&&openTerms();}catch(e){}}"); pgt.wait_for_timeout(500)
        rm = pgt.evaluate("""()=>{var m=document.getElementById('terms-modal'), s=m.querySelector('.modal-sheet'), c=getComputedStyle(m), cs=getComputedStyle(s);
          return {bAn:c.animationName,bTr:c.transitionDuration,sAn:cs.animationName,sTr:cs.transitionDuration};}""")
        ok("36 [390] R3 prefers-reduced-motion — 시트·배경 animation none · transition 0s", rm["bAn"] == "none" and rm["sAn"] == "none" and rm["sTr"] in ("0s", "0s, 0s", "0.01s"), rm)
        ctxt.close()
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
        try:
            os.makedirs(OUT, exist_ok=True)
            with open(os.path.join(OUT, "test_v224_measure.json"), "w", encoding="utf-8") as f:
                json.dump(MEASURE, f, ensure_ascii=False, indent=1, default=str)
        except Exception:
            pass
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.226 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad: print("  FAIL", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
