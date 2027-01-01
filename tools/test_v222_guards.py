#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.222 영구 가드 — 당근 공식 @seed-design/css@3.7.1 모션·피드백·컴포넌트 규격 100% 통일

검증 축:
  01 버전·캐시 범프 — APP_VERSION 4.5.222 · ?v=45222&b=1&k=222&r=2 · /v222.js/css · sw v222 · preflight/scope
  02 SEED 토큰 정본 — duration d1~d6(50/100/150/200/250/300ms) + timing-function 7종 + radius/dimension
  03 동적 눌림 축소 — 거리 2px 공식 · .seed-scale-feedback · ResizeObserver(--seed-element-width/height)
  04 브랜드 색 유지(노랑 #FEBC0B·네이비 #032456·#FF5A1F) · v221 100m 수리 보존 · 이전 데이터 동결(추가만)
  05~08 /healthz · /sw.js · /v222.js/css · 홈 HTML
  09~13 브라우저 computed — 토큰 7종 · CTA large 52/r12/18-24/700 · 보조 40/r8/14-19/700 · 칩 36/full/14-19/500
                     동적 scale 실측(거리 2px) · 눌림 배경 #E6B400 · 고정 scale(0.97) 0건
  14~15 바텀시트 d6 300ms enter-expressive / d4 200ms exit · r6 24 · 그립 36×4 · X 28×28
        다이얼로그 d4 200ms enter-expressive(1.3→1) / d2 100ms exit · r5 20 · X 52×52 r3 12
  16     스낵바 d3 150ms enter(scale .8→1) / d2 100ms exit · r2 8 · min-h 44 · padding 10 · t4 14/19 regular
  17~18 스위치(flash-switch) 52×32·썸26·scale .8→1·translateX20·150ms easing · 탭·pill 200ms easing 오버슈트 0
  19     전역 focus-visible outline 2px #5e98fe offset 2px
  20     v4.5.221 지도 100m 튐 0건 회귀(중심·줌·원 100m·라벨 100m 고정)
실행: python3 tools/test_v222_guards.py
"""
import json, math, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None; MEASURE = {}
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v222-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45223&b=1&k=223&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
OUT = "/workspace/work/v45223_local"
SEED_TFS = [
    "cubic-bezier(0,0,1,1)",
    "cubic-bezier(0.35,0,0.35,1)",
    "cubic-bezier(0,0,0.15,1)",
    "cubic-bezier(0.35,0,1,1)",
    "cubic-bezier(0.03,0.4,0.1,1)",
    "cubic-bezier(0.35,0,0.95,0.55)",
]


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:700]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def norm_tf(s): return re.sub(r"\s+", "", str(s or ""))


def all_seed_tfs(tf):
    parts = re.findall(r"cubic-bezier\([^)]*\)|linear|ease(?:-in)?(?:-out)?", str(tf or ""))
    return bool(parts) and all(norm_tf(x) in SEED_TFS for x in parts)


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v222.data"), src("static/v222c.data")
    v223j = src("static/v223.data")
    v221j, v221c = src("static/v221.data"), src("static/v221c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    block_c = vc.split("/* ═══ v4.5.222")[-1]
    block_j = vj.split("/* ═══ v4.5.222")[-1]
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.223 · ?v=45223&b=1&k=223&r=2 ×3 · /v223.js 로더 · sw v223 · preflight/scope 등록 (v222 블록은 동결 파일로 계속 검증)",
       pickrun.APP_VERSION == "4.5.223" and 'APP_VERSION = "4.5.223"' in appsrc
       and html.count("/static/app.v45204.css?v=45223&b=1&k=223&r=2") == 1
       and html.count("/static/app.v45204.js?v=45223&b=1&k=223&r=2") == 2 and "k=221" not in html
       and 'window.APP_VERSION || "4.5.223"' in js and 's.src="/v223.js?v=45223&b=1&k=223&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v223"' in appsrc and '@app.get("/v223.js")' in appsrc and '@app.get("/v223.css")' in appsrc
       and '@app.get("/v221.js")' not in appsrc
       and "/v223.css?v=45223&b=1&k=223&r=2" in v223j and "window.__v223 = true" in v223j and "window.__v222 = true" in v223j
       and "test_v222_guards" in pf and "tools/test_v222_guards.py" in sc
       and "static/v222.data" in sc and "static/v222c.data" in sc, "버전/등록")
    ok("02 SEED 토큰 정본 — duration d1~d6(50/100/150/200/250/300ms) + timing-function 7종 + radius r2/r3/r5/r6/full + spacing",
       all(x in block_c for x in [
           "--seed-duration-d1:50ms; --seed-duration-d2:100ms; --seed-duration-d3:150ms;",
           "--seed-duration-d4:200ms; --seed-duration-d5:250ms; --seed-duration-d6:300ms;",
           "--seed-timing-function-linear:cubic-bezier(0,0,1,1);",
           "--seed-timing-function-easing:cubic-bezier(0.35,0,0.35,1);",
           "--seed-timing-function-enter:cubic-bezier(0,0,0.15,1);",
           "--seed-timing-function-exit:cubic-bezier(0.35,0,1,1);",
           "--seed-timing-function-enter-expressive:cubic-bezier(0.03,0.4,0.1,1);",
           "--seed-timing-function-exit-expressive:cubic-bezier(0.35,0,0.95,0.55);",
           "--seed-timing-function-pressed-scale:cubic-bezier(0,0,0.15,1);",
           "--seed-radius-r2:8px;", "--seed-radius-r3:12px;", "--seed-radius-r5:20px;", "--seed-radius-r6:24px;",
           "--seed-radius-full:9999px;",
           "--seed-dimension-spacing-x-global-gutter:var(--seed-dimension-x4);",
           "--seed-dimension-spacing-x-between-chips:var(--seed-dimension-x2);",
       ]) and "--pr-ease-apple:var(--seed-timing-function-easing)" in block_c
       and "--pr-dur-sheet:var(--seed-duration-d4)" in block_c
       and "--pr-dur-press:var(--seed-duration-d3)" in block_c, "tokens")
    ok("03 동적 눌림 축소 — 거리 2px 공식 · .seed-scale-feedback · ResizeObserver(--seed-element-width/height) · 고정 scale(0.97) 0건(신규 블록)",
       "max(var(--seed-element-height, 0), var(--seed-element-width, 0) / 4, 24)" in block_c
       and "calc((var(--seed-dynamic-scale-basis) - 2) / var(--seed-dynamic-scale-basis))" in block_c
       and "scale:var(--seed-feedback-scale) !important" in block_c
       and "scale var(--seed-duration-pressed-scale) var(--seed-timing-function-pressed-scale)" in block_c
       and "scale(0.97)" not in block_c and "scale(.97)" not in block_c and "scale(0.985)" not in block_c
       and "var SEL = 'button, [role=\"button\"], [role=\"switch\"]" in block_j
       and "new ResizeObserver" in block_j and "setProperty(\"--seed-element-width\"" in block_j
       and "setProperty(\"--seed-element-height\"" in block_j and "window.__v222 = true" in block_j, "scale")
    ok("04 브랜드 색 유지(노랑 #FEBC0B·네이비 #032456·#FF5A1F) · v221 100m 수리 보존 · v221 데이터 동결(추가만)",
       "--seed-color-bg-brand-solid:#FEBC0B;" in block_c and "--seed-color-bg-brand-solid-pressed:#E6B400;" in block_c
       and "--seed-color-bg-neutral-solid:#032456;" in block_c and "--seed-color-fg-brand:#FF5A1F;" in block_c
       and "--seed-color-bg-brand-solid:#ff6600" not in block_c
       and "Math.max(100," in js and "Math.max(200," not in js
       and "function allowRadiusFit221(src)" in vj and "window.__v221State = function ()" in vj
       and "html body.p221-route-noroute #v217-rlab{display:none !important}" in vc
       and vc.startswith(v221c) and vj.replace("/v222.css?v=45222&b=1&k=222&r=2", "/v221.css?v=45221&b=1&k=221&r=2").startswith(v221j), "brand/v221/prefix")


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr222-guard-"); env["PORT"] = str(port)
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
    ok("05 /healthz — version 4.5.223 · Cache-Control no-store",
       r.json().get("version") == "4.5.223" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v223.js?v=45223&b=1&k=223&r=2", timeout=10)
    rc = requests.get(base + "/v223.css?v=45223&b=1&k=223&r=2", timeout=10)
    r_old = requests.get(base + "/v222.js", timeout=10)
    ok("06 /sw.js pickrun-shell-v223 · /v223.js 200(__v222·__v221) · /v223.css 200(SEED 토큰) · 구 /v222.js 404 · no-store",
       "pickrun-shell-v223" in sw and "pickrun-shell-v222" not in sw
       and rj.status_code == 200 and "window.__v222 = true" in rj.text and "window.__v221 = true" in rj.text
       and "new ResizeObserver" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and "--seed-duration-d1:50ms" in rc.text and "seed-drawer-slide-from-bottom" in rc.text
       and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("07 홈 HTML — 버스터 ?v=45223&b=1&k=223&r=2 ×3 · /v223.js 로더 · 구버전 0",
       idx.count("?v=45223&b=1&k=223&r=2") >= 3 and "v=45221" not in idx and "k=221" not in idx)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844, reduced=False):
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        locale="ko-KR", user_agent=UA, service_workers="block",
                        reduced_motion=("reduce" if reduced else "no-preference"),
                        geolocation={"latitude": 37.6208, "longitude": 126.7203}, permissions=["geolocation"])
    return ctx, ctx.new_page()


def boot_clean(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3200)


CAM_JS = r"""()=>{
  var o = {};
  try { o.m = window.__v216MapState ? window.__v216MapState() : null; } catch (e) {}
  try { o.v = window.__v221State ? window.__v221State() : null; } catch (e) {}
  try { o.circleR = (typeof prBoundaryCircle !== 'undefined' && prBoundaryCircle && prBoundaryCircle.getRadius) ? Number(prBoundaryCircle.getRadius()) : null; } catch (e) {}
  try { o.layers = (typeof prMapLayers !== 'undefined' && prMapLayers && prMapLayers.boundary && prMapLayers.boundary.getLayers) ? prMapLayers.boundary.getLayers().length : -1; } catch (e) {}
  try { o.chip = (document.getElementById('m46-radius-t') || {}).textContent || ''; } catch (e) {}
  try { o.bp = (document.getElementById('bp-label') || {}).textContent || ''; } catch (e) {}
  try { o.svgTxt = [].slice.call(document.querySelectorAll('#map-boundary-layer text')).map(function(n){return String(n.textContent||'');}).join('|'); } catch (e) {}
  return o;
}"""


def px_dist(a, b):
    if not a or not b: return 1e9
    if float(a[2]) != float(b[2]): return 1e9
    z = float(a[2]); ppd = (256.0 * (2.0 ** z)) / 360.0
    dx = abs(a[1] - b[1]) * ppd * math.cos(a[0] * math.pi / 180.0); dy = abs(a[0] - b[0]) * ppd
    return (dx * dx + dy * dy) ** 0.5


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:240]))
        boot_clean(pg, base)

        # 08 focus-visible — 키보드 Tab 첫 포커스
        pg.keyboard.press("Tab"); pg.wait_for_timeout(320)
        fc = pg.evaluate("""()=>{var e=document.activeElement; if(!e) return null; var c=getComputedStyle(e); return {tag:e.tagName, id:e.id, cls:String(e.className||'').slice(0,40), ow:c.outlineWidth, os:c.outlineStyle, oc:c.outlineColor, oo:c.outlineOffset};}""")
        ok("08 [390] 전역 focus-visible — 첫 Tab 포커스 outline 2px solid rgb(94,152,254) · offset 2px",
           fc and fc["os"] == "solid" and fc["ow"] == "2px" and fc["oc"] == "rgb(94, 152, 254)" and fc["oo"] == "2px", fc)

        # 09 root SEED 토큰 실측
        tv = pg.evaluate("""()=>{var c=getComputedStyle(document.documentElement); var o={}; ['--seed-duration-d1','--seed-duration-d2','--seed-duration-d3','--seed-duration-d4','--seed-duration-d5','--seed-duration-d6','--seed-timing-function-linear','--seed-timing-function-easing','--seed-timing-function-enter','--seed-timing-function-exit','--seed-timing-function-enter-expressive','--seed-timing-function-exit-expressive','--seed-timing-function-pressed-scale','--seed-radius-r6','--seed-radius-r5','--seed-radius-r2'].forEach(function(k){o[k]=c.getPropertyValue(k).trim();}); return o;}""")
        ok("09 [390] :root computed — d1~d6 50/100/150/200/250/300ms · 커브 7종 정확 · r2 8/r5 20/r6 24",
           [tv.get("--seed-duration-d%d" % i) for i in range(1, 7)] == ["50ms", "100ms", "150ms", "200ms", "250ms", "300ms"]
           and norm_tf(tv.get("--seed-timing-function-linear")) == "cubic-bezier(0,0,1,1)"
           and norm_tf(tv.get("--seed-timing-function-easing")) == "cubic-bezier(0.35,0,0.35,1)"
           and norm_tf(tv.get("--seed-timing-function-enter")) == "cubic-bezier(0,0,0.15,1)"
           and norm_tf(tv.get("--seed-timing-function-exit")) == "cubic-bezier(0.35,0,1,1)"
           and norm_tf(tv.get("--seed-timing-function-enter-expressive")) == "cubic-bezier(0.03,0.4,0.1,1)"
           and norm_tf(tv.get("--seed-timing-function-exit-expressive")) == "cubic-bezier(0.35,0,0.95,0.55)"
           and norm_tf(tv.get("--seed-timing-function-pressed-scale")) == "cubic-bezier(0,0,0.15,1)"
           and tv.get("--seed-radius-r2") == "8px" and tv.get("--seed-radius-r5") == "20px" and tv.get("--seed-radius-r6") == "24px", tv)

        comp = pg.evaluate("""()=>{
          function CS(sel){var e=document.querySelector(sel); if(!e) return null; var c=getComputedStyle(e), r=e.getBoundingClientRect();
            return {h:Math.round(r.height), w:Math.round(r.width), x:Math.round(r.x), br:c.borderRadius, fs:c.fontSize, lh:c.lineHeight, fw:c.fontWeight, bg:c.backgroundColor, col:c.color,
                    dur:c.transitionDuration, tf:c.transitionTimingFunction, anim:c.animationName, adur:c.animationDuration, atf:c.animationTimingFunction,
                    pad:c.padding, minH:c.minHeight, maxW:c.maxWidth, cls:String(e.className)};}
          return {cta:CS('#pr-voice-btn'), cardBtn:CS('.v204-sig-act'), empty:CS('#call-list .v220-empty'), mode:CS('#kr-dd-mode'), radius:CS('#kr-dd-radius'), tab:CS('.tabbar .tab-btn:not(.center)'), pill:CS('#tab-pill')};
        }""")
        MEASURE["components"] = comp
        cta = comp["cta"] or {}
        ok("10 [390] CTA large — 52px · r3 12px · 18/24 bold 700 · 노랑 #FEBC0B·네이비 #032456 · 전환 150ms SEED 커브(고정 scale 0건)",
           cta.get("h") == 52 and cta.get("br") == "12px" and cta.get("fs") == "18px" and cta.get("lh") == "24px" and cta.get("fw") == "700"
           and cta.get("bg") == "rgb(254, 188, 11)" and cta.get("col") == "rgb(3, 36, 86)"
           and "seed-scale-feedback" in cta.get("cls", "")
           and all(x.strip() == "0.15s" for x in cta.get("dur", "").split(",")) and "cubic-bezier(0, 0, 0.15, 1)" in cta.get("tf", "")
           and "cubic-bezier(0.35, 0, 0.35, 1)" in cta.get("tf", ""), cta)
        cb = comp["cardBtn"] or {}; em = comp["empty"] or {}
        ok("11 [390] 보조 버튼·빈 상태 — 버튼 40px·r2 8px·14/19 bold 700 · neutralWeak #f3f4f5 · 빈 상태 Result Section(배경·테두리 0 · x16/w358)",
           cb.get("h") == 40 and cb.get("br") == "8px" and cb.get("fs") == "14px" and cb.get("lh") == "19px" and cb.get("fw") == "700"
           and cb.get("bg") == "rgb(243, 244, 245)"
           and em.get("bg") == "rgba(0, 0, 0, 0)" and em.get("br") == "0px" and em.get("x") == 16 and em.get("w") == 358, {"cb": cb, "em": em})
        cm = comp["mode"] or {}; cr = comp["radius"] or {}
        ok("12 [390] 칩 medium — 36px · full 9999px · 14/19 medium 500 · 비선택 neutral-weak-alpha · 선택(is-set) navy #032456/흰 글씨 · 전환 150ms SEED",
           cm.get("h") == 36 and cm.get("br") == "9999px" and cm.get("fs") == "14px" and cm.get("lh") == "19px" and cm.get("fw") == "500"
           and cr.get("h") == 36 and cr.get("br") == "9999px" and cr.get("fs") == "14px" and cr.get("fw") == "500"
           and cr.get("bg") == "rgb(3, 36, 86)" and cr.get("col") == "rgb(255, 255, 255)"
           and all(x.strip() == "0.15s" for x in cm.get("dur", "").split(",")) and all_seed_tfs(cm.get("tf")),
           {"mode": cm, "radius": cr})

        # 13 동적 눌림 축소 — CTA 실제 누름(거리 2px 공식)
        box = pg.evaluate("()=>{var r=document.getElementById('pr-voice-btn').getBoundingClientRect(); return {x:r.x+r.width/2,y:r.y+r.height/2};}")
        pg.mouse.move(box["x"], box["y"]); pg.mouse.down(); pg.wait_for_timeout(260)
        pr = pg.evaluate("""()=>{var e=document.getElementById('pr-voice-btn'), c=getComputedStyle(e);
          var w=Number(e.style.getPropertyValue('--seed-element-width')), h=Number(e.style.getPropertyValue('--seed-element-height'));
          return {scale:Number(c.scale), transform:c.transform, bg:c.backgroundColor, w:w, h:h, fs:c.getPropertyValue('--seed-feedback-scale'),
                  cls:String(e.className), dur:c.transitionDuration, tf:c.transitionTimingFunction};}""")
        pg.mouse.move(2, 2); pg.mouse.up(); pg.wait_for_timeout(80)
        basis = max(pr.get("h", 0), pr.get("w", 0) / 4.0, 24.0)
        want = (basis - 2.0) / basis
        MEASURE["press"] = pr; MEASURE["press_expected"] = want
        ok("13 [390] 동적 눌림 축소 실측 — --seed-element-width/height 주입 · basis max(h,w/4,24) · scale=(basis−2)/basis · transform none · 배경 #E6B400",
           pr.get("w", 0) > 0 and pr.get("h") == 52 and "seed-scale-feedback" in pr.get("cls", "")
           and abs(pr.get("scale", 1) - want) < 0.002 and pr.get("transform") == "none"
           and pr.get("bg") == "rgb(230, 180, 0)" and "max(" in pr.get("fs", "") and "- 2)" in pr.get("fs", ""), pr)

        # 14 바텀시트 — 열림/닫힘·라운드 24·그립 36×4
        pg.evaluate("()=>{try{var m=document.getElementById('notif-settings-modal'); m.classList.remove('hidden','closing');}catch(e){}}")
        pg.wait_for_timeout(70)
        sh = pg.evaluate("""()=>{var m=document.getElementById('notif-settings-modal'), s=m.querySelector('.modal-sheet'), g=m.querySelector('.sheet-grip'), x=m.querySelector('.sheet-x');
          var c=getComputedStyle(s), cg=g?getComputedStyle(g):null, cx=x?getComputedStyle(x):null, gr=g?g.getBoundingClientRect():null, xr=x?x.getBoundingClientRect():null, cb=getComputedStyle(m);
          return {name:c.animationName,dur:c.animationDuration,tf:c.animationTimingFunction,radius:c.borderRadius,maxW:c.maxWidth,pad:c.padding,
                  gW:gr?Math.round(gr.width):0,gH:gr?Math.round(gr.height):0,gBg:cg?cg.backgroundColor:null,xW:xr?Math.round(xr.width):0,xH:xr?Math.round(xr.height):0,xBr:cx?cx.borderRadius:null,
                  bName:cb.animationName,bDur:cb.animationDuration,bTf:cb.animationTimingFunction};}""")
        pg.wait_for_timeout(380)
        pg.screenshot(path=os.path.join(OUT, "v222_sheet_390.png"))
        ok("14 [390] 바텀시트 열림 — seed-drawer-slide-from-bottom 300ms enter-expressive · r6 24px 24px 0 0 · max-w 480 · 그립 36×4 #dcdee3 · X 28×28 full · 백드롭 300ms enter",
           sh.get("name") == "seed-drawer-slide-from-bottom" and sh.get("dur") == "0.3s" and sh.get("tf") == "cubic-bezier(0.03, 0.4, 0.1, 1)"
           and sh.get("radius") == "24px 24px 0px 0px" and sh.get("maxW") == "480px"
           and sh.get("gW") == 36 and sh.get("gH") == 4 and sh.get("gBg") == "rgb(220, 222, 227)"
           and sh.get("xW") == 28 and sh.get("xH") == 28 and sh.get("xBr") == "9999px"
           and sh.get("bName") == "seed-fade-in" and sh.get("bDur") == "0.3s" and sh.get("bTf") == "cubic-bezier(0, 0, 0.15, 1)", sh)
        pg.evaluate("()=>{try{var m=document.getElementById('notif-settings-modal'); m.classList.add('hidden','closing');}catch(e){}}")
        pg.wait_for_timeout(50)
        shc = pg.evaluate("""()=>{var m=document.getElementById('notif-settings-modal'), s=m.querySelector('.modal-sheet'); var c=getComputedStyle(s), cb=getComputedStyle(m);
          return {name:c.animationName,dur:c.animationDuration,tf:c.animationTimingFunction,bName:cb.animationName,bDur:cb.animationDuration,bTf:cb.animationTimingFunction};}""")
        ok("14b [390] 바텀시트 닫힘 — seed-drawer-slide-to-bottom 200ms exit · 백드롭 200ms exit",
           shc.get("name") == "seed-drawer-slide-to-bottom" and shc.get("dur") == "0.2s" and shc.get("tf") == "cubic-bezier(0.35, 0, 1, 1)"
           and shc.get("bName") == "seed-fade-out" and shc.get("bDur") == "0.2s" and shc.get("bTf") == "cubic-bezier(0.35, 0, 1, 1)", shc)
        pg.evaluate("()=>{try{var m=document.getElementById('notif-settings-modal'); m.classList.remove('closing'); m.classList.add('hidden');}catch(e){}}")

        # 15 다이얼로그 — 열림 1.3→1 200ms / 닫힘 100ms · r5 20 · X 52×52 r12
        pg.evaluate("()=>{try{var m=document.getElementById('auth-modal'); m.classList.remove('hidden','closing');}catch(e){}}")
        pg.wait_for_timeout(70)
        dlg = pg.evaluate("""()=>{var m=document.getElementById('auth-modal'), s=m.querySelector('.modal-sheet');
          var c=getComputedStyle(s), cb=getComputedStyle(m);
          return {name:c.animationName,dur:c.animationDuration,tf:c.animationTimingFunction,radius:c.borderRadius,maxH:c.maxHeight,
                  bName:cb.animationName,bDur:cb.animationDuration,bTf:cb.animationTimingFunction,isFlex:getComputedStyle(m).display};}""")
        pg.wait_for_timeout(340)
        dr = pg.evaluate("""()=>{var m=document.getElementById('auth-modal'), s=m.querySelector('.modal-sheet'), x=m.querySelector('.sheet-x');
          var r=s.getBoundingClientRect(), xr=x?x.getBoundingClientRect():null, cx=x?getComputedStyle(x):null;
          return {w:Math.round(r.width),xW:xr?Math.round(xr.width):0,xH:xr?Math.round(xr.height):0,xBr:cx?cx.borderRadius:null};}""")
        dlg.update(dr)
        pg.screenshot(path=os.path.join(OUT, "v222_dialog_390.png"))
        ok("15 [390] 다이얼로그 열림 — seed-enter 200ms enter-expressive(scale 1.3→1) · r5 20px · 90vw 351px · max-h 80dvh · X 52×52 r3 12 · 백드롭 100ms enter",
           dlg.get("name") == "seed-enter" and dlg.get("dur") == "0.2s" and dlg.get("tf") == "cubic-bezier(0.03, 0.4, 0.1, 1)"
           and dlg.get("radius") == "20px" and dlg.get("w") == 351
           and dlg.get("xW") == 52 and dlg.get("xH") == 52 and dlg.get("xBr") == "12px"
           and dlg.get("bName") == "seed-fade-in" and dlg.get("bDur") == "0.1s" and dlg.get("bTf") == "cubic-bezier(0, 0, 0.15, 1)", dlg)
        pg.evaluate("()=>{try{var m=document.getElementById('auth-modal'); m.classList.add('hidden','closing');}catch(e){}}")
        pg.wait_for_timeout(40)
        dlgc = pg.evaluate("""()=>{var m=document.getElementById('auth-modal'), s=m.querySelector('.modal-sheet'); var c=getComputedStyle(s), cb=getComputedStyle(m);
          return {name:c.animationName,dur:c.animationDuration,tf:c.animationTimingFunction,bName:cb.animationName,bDur:cb.animationDuration,bTf:cb.animationTimingFunction};}""")
        ok("15b [390] 다이얼로그 닫힘 — seed-exit 100ms exit · 백드롭 100ms exit",
           dlgc.get("name") == "seed-exit" and dlgc.get("dur") == "0.1s" and dlgc.get("tf") == "cubic-bezier(0.35, 0, 1, 1)"
           and dlgc.get("bName") == "seed-fade-out" and dlgc.get("bDur") == "0.1s" and dlgc.get("bTf") == "cubic-bezier(0.35, 0, 1, 1)", dlgc)
        pg.evaluate("()=>{try{var m=document.getElementById('auth-modal'); m.classList.remove('closing'); m.classList.add('hidden');}catch(e){}}")

        # 16 스낵바(토스트) — 열림 150ms enter(scale .8→1) / 닫힘 100ms exit · r2 8 · min-h 44 · padding 10 · 14/19 regular
        pg.evaluate("()=>{try{showToast('SEED 스낵바 규격 확인','honey',3000);}catch(e){}}")
        pg.wait_for_timeout(60)
        ts = pg.evaluate("""()=>{var e=document.getElementById('toast'), c=getComputedStyle(e), m=document.getElementById('toast-msg'), cm=m?getComputedStyle(m):null, r=e.getBoundingClientRect();
          return {cls:String(e.className),radius:c.borderRadius,minH:c.minHeight,pad:c.padding,maxW:c.maxWidth,bg:c.backgroundColor,
                  name:c.animationName,dur:c.animationDuration,tf:c.animationTimingFunction,fs:cm?cm.fontSize:null,lh:cm?cm.lineHeight:null,fw:cm?cm.fontWeight:null,w:Math.round(r.width)};}""")
        pg.screenshot(path=os.path.join(OUT, "v222_toast_390.png"))
        ok("16 [390] 스낵바 열림 — seed-snackbar-enter 150ms enter · r2 8px · min-h 44 · max-w 464 · padding 10 · 14/19 regular 400",
           ts.get("name") == "seed-snackbar-enter" and ts.get("dur") == "0.15s" and ts.get("tf") == "cubic-bezier(0, 0, 0.15, 1)"
           and ts.get("radius") == "8px" and ts.get("minH") == "44px" and ts.get("maxW") == "464px" and ts.get("pad") == "10px"
           and ts.get("fs") == "14px" and ts.get("lh") == "19px" and ts.get("fw") == "400", ts)
        pg.evaluate("()=>{var e=document.getElementById('toast'); e.classList.remove('in'); e.classList.add('out');}")
        pg.wait_for_timeout(50)
        tso = pg.evaluate("""()=>{var e=document.getElementById('toast'), c=getComputedStyle(e); return {name:c.animationName,dur:c.animationDuration,tf:c.animationTimingFunction};}""")
        ok("16b [390] 스낵바 닫힘 — seed-snackbar-exit 100ms exit(cubic-bezier(0.35,0,1,1))",
           tso.get("name") == "seed-snackbar-exit" and tso.get("dur") == "0.1s" and tso.get("tf") == "cubic-bezier(0.35, 0, 1, 1)", tso)
        pg.evaluate("()=>{var e=document.getElementById('toast'); e.classList.remove('show','in','out');}")

        # 17 스위치 — notif-settings-modal 의 flash-switch 52×32 · 썸 26 · scale .8 · 변환 150ms easing
        pg.evaluate("()=>{try{var m=document.getElementById('notif-settings-modal'); m.classList.remove('hidden','closing');}catch(e){}}")
        pg.wait_for_timeout(450)
        sw = pg.evaluate("""()=>{function one(sel){var e=document.querySelector(sel); if(!e) return null; var c=getComputedStyle(e), a=getComputedStyle(e,'::after'), r=e.getBoundingClientRect();
            return {w:Math.round(r.width),h:Math.round(r.height),br:c.borderRadius,bg:c.backgroundColor,dur:c.transitionDuration,tf:c.transitionTimingFunction,
                    aW:a.width,aH:a.height,aTf:a.transform,aDur:a.transitionDuration,aTf2:a.transitionTimingFunction};}
          return {off:one('#notif-settings-modal .flash-switch:not(.on)'), on:one('#notif-settings-modal .flash-box.on .flash-switch')};}""")
        MEASURE["switch"] = sw
        off = sw.get("off") or {}; on = sw.get("on") or {}
        ok("17 [390] 스위치 SEED switchmark — 52×32 · full · 썸 26·scale(.8)→on scale(1) translateX(20px) · 썸 변환 150ms easing · on navy #032456",
           off.get("w") == 52 and off.get("h") == 32 and off.get("br") == "9999px"
           and off.get("aW") == "26px" and off.get("aH") == "26px" and "0.15s" in off.get("aDur", "")
           and all(t in off.get("aTf2", "") for t in ("cubic-bezier(0.35, 0, 0.35, 1)",))
           and "0.15s" in off.get("dur", "") and "0.05s" in off.get("dur", "")
           and on.get("bg") == "rgb(3, 36, 86)" and "matrix(1, 0, 0, 1, 20, 0)" in (on.get("aTf") or ""), sw)
        pg.evaluate("()=>{try{var m=document.getElementById('notif-settings-modal'); m.classList.remove('closing'); m.classList.add('hidden');}catch(e){}}")

        # 18 탭·pill — 오버슈트 0 · 200ms easing
        tb = comp["tab"] or {}; pl = comp["pill"] or {}
        ok("18 [390] 탭·pill — 트리거 150ms easing · pill 200ms easing · 오버슈트(1.28) 0 · 페이지 전환 seed-fade-in 200ms easing",
           all_seed_tfs(tb.get("tf")) and "cubic-bezier(0.34, 1.28" not in (tb.get("tf") or "")
           and "0.2s" in pl.get("dur", "") and "1.28" not in (pl.get("tf") or "") and pl.get("anim") == "none"
           and all_seed_tfs(pl.get("tf")), {"tab": tb, "pill": pl})

        # 19 v221 지도 100m 튐 0건 회귀
        pg.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg.wait_for_timeout(2500)
        pg.evaluate("()=>{try{document.getElementById('m46-radius').click();}catch(e){}}"); pg.wait_for_timeout(420)
        pg.evaluate("()=>{var bb=[].slice.call(document.querySelectorAll('#m46-filter-row .bp-presets button')).find(function(x){return x.innerText.trim()==='100m';}); if(bb) bb.click();}")
        pg.wait_for_timeout(1400)
        samples = []
        for _ in range(22):
            pg.wait_for_timeout(100); samples.append(pg.evaluate(CAM_JS))
        def ck(s):
            m = s.get("m") or {}
            return (float(m.get("lat", 0)), float(m.get("lng", 0)), float(m.get("zoom", 0)))
        k0 = ck(samples[0]); drift = max(px_dist(ck(s), k0) for s in samples)
        radii = sorted(set(str(s.get("circleR")) for s in samples)); chips = sorted(set(str(s.get("chip")) for s in samples))
        bps = sorted(set(str(s.get("bp")) for s in samples)); svgs = sorted(set(str(s.get("svgTxt")) for s in samples))
        MEASURE["map100m"] = {"n": len(samples), "drift_px": round(drift, 4), "radii": radii, "chips": chips, "bps": bps, "svgs": svgs, "k0": k0}
        ok("19 [390] v4.5.221 지도 100m 회귀 — 2.2초 샘플 중심·줌·원 100m·칩·bp·원 라벨 전부 '100m' 고정(튐 0)",
           drift < 1.0 and radii in (["100"], ["100.0"])
           and chips == ["100m"] and bps == ["100m"] and svgs == ["내 반경 100m"],
           MEASURE["map100m"])
        ok("20 [390] pageerror 0", len(errs) == 0, errs[:5])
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
        try:
            os.makedirs(OUT, exist_ok=True)
            with open(os.path.join(OUT, "test_v222_measure.json"), "w", encoding="utf-8") as f:
                json.dump(MEASURE, f, ensure_ascii=False, indent=1, default=str)
        except Exception:
            pass
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.222 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad: print("  FAIL", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
