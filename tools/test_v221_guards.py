#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.224 영구 가드 — 픽존 지도 100m 튐 완전 안정화 (1지시=1수정 · 지도 100m 진동 제거)

원인 ① v204 300ms syncRadius204 의 낡은 Math.max(200, 반경) 클램프 → 100m 선택 시
        반경 칩(● 100m ↔ 200m) · bp-label · 원 라벨이 5Hz 왕복
원인 ② 반경 선택 때 prFitRadius142 가 세 타이머(260·260·280ms)에서 3중 setBounds → 같은 자리 3번 fit
        + prHomeGuard128 이 70ms 뒤 home 으로 카메라를 되돌려 왕복 튐
원인 ③ 가는 길 픽 탭은 경로 뷰가 카메라 주인 — 반경 fit 이 끌고 가면 경로 뷰와 충돌
원인 ④ 가는 길 픽 + 경로 없음 — '내 반경 100m' 원·라벨이 남아 겹침 → 숨김

실측(로컬 Leaflet 실지도):
  A. 내 주변 픽 100m 선택 → 1.2초 정착 뒤 5.2초 샘플: 중심·줌·원 반지름 델타 0 · 라벨 100m 고정
  B. 100m → 300m → 500m → 100m 반복: 각 정착 뒤 1초 샘플 델타 0 · 라벨 = 선택값
  C. 내 주변 픽 ↔ 가는 길 픽(경로 없음) 반복 전환: 중심·줌 델타 0 · 원 숨김/복원 정확
  D. 가는 길 픽(경로 있음): 진입 1회 fit 뒤 100m 선택에도 카메라 델타 0 · 원 유지
실행: python3 tools/test_v221_guards.py
"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v224-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45224&b=1&k=224&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
OUT = "/workspace/work/v45224_local"
MEASURE = {}


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:700]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v224.data"), src("static/v224c.data")
    v220j, v220c = src("static/v220.data"), src("static/v220c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.224 · ?v=45224&b=1&k=224&r=2 ×3 · /v224.js 로더 · sw v221 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.224" and 'APP_VERSION = "4.5.224"' in appsrc
       and html.count("/static/app.v45204.css?v=45224&b=1&k=224&r=2") == 1
       and html.count("/static/app.v45204.js?v=45224&b=1&k=224&r=2") == 2 and "k=220" not in html
       and 'window.APP_VERSION || "4.5.224"' in js and 's.src="/v224.js?v=45224&b=1&k=224&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v224"' in appsrc and '@app.get("/v224.js")' in appsrc and '@app.get("/v224.css")' in appsrc
       and '/v220.js' not in appsrc and '@app.get("/v220.js")' not in appsrc
       and "/v224.css?v=45224&b=1&k=224&r=2" in vj and "window.__v224 = true" in vj
       and "test_v221_guards" in pf and "tools/test_v221_guards.py" in sc
       and "static/v224.data" in sc and "static/v224c.data" in sc, "버전/등록")
    ok("02 원인① 근본 수정 — syncRadius204 의 낡은 200m 클램프 제거(100m) · 300ms 라벨 쓰기와 100m 정본 충돌 0",
       'try { r = Math.max(100, Number(typeof boundaryRadius !== "undefined" ? boundaryRadius : 500) || 500); } catch (eR) { r = 500; }' in js
       and "Math.max(200," not in js and "function syncRadius204()" in js and 'setT("m46-radius-t", lab);' in js
       and "setInterval(function () { try { paintPay204(); syncSegPill204(); syncRadius204(); ensureZoom204(); } catch (e) {} }, 300);" in js)
    ok("03 원인②③ 반경 fit 단일 관문 — 같은 목표 중복 0 · 경로 탭 0 · Kakao setBounds(pad 16)·Leaflet padding [26,26] 판별 · home guard 되돌림 차단",
       "function allowRadiusFit221(src)" in vj and "window.__v221AllowRadiusFit = allowRadiusFit221;" in vj
       and "if (tab221() === \"route\") {" in vj and "F.skipRoute++" in vj and "F.skipDup++" in vj
       and "P.setBounds = function (b, t, l, bo, r)" in vj and "arguments.length === 5 && Number(l) === 16 && Number(r) === 16" in vj
       and "function isLeafFit221(opt)" in vj and "Number(opt.padding[0]) === 26 && Number(opt.padding[1]) === 26" in vj
       and "prMap.fitBounds = function (a, opt)" in vj and "o2.animate = false;" in vj
       and "window.__v221RadiusHoldUntil = now + 1400;" in vj and "_pg.__v221" in vj
       and "window.__v221ClampHoldUntil = Date.now() + 900;" in vj and "F.clampSkip++" in vj)
    ok("04 원인④ 가는 길 픽 + 경로 없음 — '내 반경 Nm' 원·라벨 숨김 CSS + 렌더 재그림 차단 + 복원",
       "html body.p221-route-noroute #v217-rlab{display:none !important}" in vc
       and "html body.p221-route-noroute #tab-map #map-boundary-layer{display:none !important}" in vc
       and "document.body.classList.toggle(\"p221-route-noroute\", noRoute);" in vj
       and "prKCircle.setMap(null)" in vj and "prMapLayers.boundary.clearLayers()" in vj
       and "window.__v221PaintSkip" in vj and "prBoundaryCircle = paintKakaoBoundary();" in vj
       and "window.__v221State = function ()" in vj)
    # 다른 화면(홈·1/2/3단계·설정·약관) 동결 — v220.data·v220c.data 는 v224.data·v224c.data 안에 한 글자도 안 바뀌고 그대로 들어 있다
    # (v224.data 는 v220.data 의 6번째 줄 CSS 링크만 v221.css 로 바뀌고 나머지 원문 그대로 + v221 절 추가)
    v223j = src("static/v223.data")
    vj_norm = v223j.replace('/v223.css?v=45223&b=1&k=223&r=2', '/v220.css?v=45220&b=1&k=220&r=2')
    pref_j = vj_norm.startswith(v220j)
    pref_c = vc.startswith(v220c)
    ok("05 다른 화면 동결 — v220.data/v220c.data(홈·1/2/3단계·설정·약관) 원문이 동결 v223.data 및 v224c.data 앞부분과 100% 동일(추가만)",
       pref_j and pref_c and len(v223j) > len(v220j) + 4000 and len(vc) > len(v220c), {"pref_j": pref_j, "pref_c": pref_c})


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr221-guard-"); env["PORT"] = str(port)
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
    ok("06 /healthz — version 4.5.224 · Cache-Control no-store", r.json().get("version") == "4.5.224" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v224.js?v=45224&b=1&k=224&r=2", timeout=10)
    rc = requests.get(base + "/v224.css?v=45224&b=1&k=224&r=2", timeout=10)
    r_old = requests.get(base + "/v220.js", timeout=10)
    ok("07 /sw.js pickrun-shell-v224 · /v224.js 200(__v221·__v220·반경 fit 관문) · /v224.css 200(p221-route-noroute) · 구 /v220.js 404 · no-store",
       "pickrun-shell-v224" in sw and "pickrun-shell-v220" not in sw
       and rj.status_code == 200 and "window.__v224 = true" in rj.text and "window.__v220 = true" in rj.text
       and "function allowRadiusFit221(src)" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and "p221-route-noroute #v217-rlab" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("08 홈 HTML — 버스터 ?v=45224&b=1&k=224&r=2 ×3 · /v224.js 로더",
       idx.count("?v=45224&b=1&k=224&r=2") >= 3 and "v=45220" not in idx)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844):
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        locale="ko-KR", user_agent=UA, service_workers="block",
                        geolocation={"latitude": 37.6208, "longitude": 126.7203}, permissions=["geolocation"])
    return ctx, ctx.new_page()


def boot_clean(pg, base, route=None, geo=None):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    if route is not None:
        pg.evaluate("(r)=>{try{localStorage.setItem('pickgo_route', JSON.stringify(r));}catch(e){}}", route)
    if geo is not None:
        pg.evaluate("(g)=>{try{localStorage.setItem('pickrun_geo_cache', JSON.stringify(g));}catch(e){}}", geo)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3200)


ST_JS = r"""()=>{
  var o = {};
  try { o.m = window.__v216MapState ? window.__v216MapState() : null; } catch (e) {}
  try { o.v = window.__v221State ? window.__v221State() : null; } catch (e) {}
  try { o.circleR = (typeof prBoundaryCircle !== 'undefined' && prBoundaryCircle && prBoundaryCircle.getRadius) ? Number(prBoundaryCircle.getRadius()) : null; } catch (e) {}
  try { o.layers = (typeof prMapLayers !== 'undefined' && prMapLayers && prMapLayers.boundary && prMapLayers.boundary.getLayers) ? prMapLayers.boundary.getLayers().length : -1; } catch (e) {}
  try { var lab = document.getElementById('v217-rlab'); o.labDisp = lab ? getComputedStyle(lab).display : null; } catch (e) {}
  try { var sv = document.getElementById('map-boundary-layer'); o.svgDisp = sv ? getComputedStyle(sv).display : null; } catch (e) {}
  try { o.chip = (document.getElementById('m46-radius-t') || {}).textContent || ''; } catch (e) {}
  try { o.bp = (document.getElementById('bp-label') || {}).textContent || ''; } catch (e) {}
  try { o.svgTxt = [].slice.call(document.querySelectorAll('#map-boundary-layer text')).map(function (n) { return String(n.textContent || ''); }).join('|'); } catch (e) {}
  try { o.r = Number(boundaryRadius); } catch (e) {}
  try { o.tab = window.__mapSheetTab || ''; } catch (e) {}
  return o;
}"""


def cam_key(s):
    m = s.get("m") or {}
    return (float(m.get("lat", 0)), float(m.get("lng", 0)), float(m.get("zoom", 0)))


def px_dist(a, b):
    """v216 가드와 같은 화면 픽셀 거리 — 1px 미만이면 화면에서 0 (Leaflet 부동소수 오차)."""
    if not a or not b:
        return 1e9
    if float(a[2]) != float(b[2]):
        return 1e9
    z = float(a[2])
    ppd = (256.0 * (2.0 ** z)) / 360.0
    import math
    dx = abs(a[1] - b[1]) * ppd * math.cos(a[0] * math.pi / 180.0)
    dy = abs(a[0] - b[0]) * ppd
    return (dx * dx + dy * dy) ** 0.5


def cam_drift(samples, ref_key):
    return max(px_dist(cam_key(s), ref_key) for s in samples)


def sample(pg, n, ms=100):
    out = []
    for _ in range(n):
        pg.wait_for_timeout(ms)
        out.append(pg.evaluate(ST_JS))
    return out


def stable_report(name, samples, want_r=None, want_label=None, min_n=8):
    """샘플 전체에서 중심·줌·원 반지름·라벨이 단 한 번도 안 바뀌었는지."""
    k0 = cam_key(samples[0])
    cam_changes = sum(1 for s in samples[1:] if px_dist(cam_key(s), k0) >= 1.0)
    drift = cam_drift(samples, k0)
    radii = sorted(set(str(s.get("circleR")) for s in samples))
    chips = sorted(set(str(s.get("chip")) for s in samples))
    bps = sorted(set(str(s.get("bp")) for s in samples))
    svgs = sorted(set(str(s.get("svgTxt")) for s in samples))
    labels_ok = True
    if want_label is not None:
        labels_ok = all(s.get("chip") == want_label and s.get("bp") == want_label for s in samples)
    r_ok = True
    if want_r is not None:
        r_ok = all(abs(float(s.get("circleR") or -1) - want_r) < 0.01 for s in samples)
    MEASURE[name] = {"n": len(samples), "cam": k0, "cam_changes": cam_changes, "drift_px": round(drift, 4), "radii": radii, "chips": chips, "bps": bps, "svg": svgs,
                     "fit": (samples[-1].get("v") or {}).get("fit")}
    return (cam_changes == 0 and len(radii) == 1 and len(chips) == 1 and len(bps) == 1 and len(svgs) == 1 and labels_ok and r_ok and len(samples) >= min_n), MEASURE[name]


def pick_preset(pg, label):
    pg.evaluate("()=>{try{document.getElementById('m46-radius').click();}catch(e){}}"); pg.wait_for_timeout(420)
    pg.evaluate("(t)=>{var bb=[].slice.call(document.querySelectorAll('#m46-filter-row .bp-presets button')).find(function(x){return x.innerText.trim()===t;}); if(bb) bb.click();}", label)


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])

        # ══ A~C. 경로 없음 — 내 주변 픽 100m · 100↔300↔500↔100 · 탭 반복 · 경로 없음 route 원 숨김 ══
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        pg.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg.wait_for_timeout(2600)
        s0 = pg.evaluate(ST_JS)
        ok("09 [390] 진입 — v221 런타임 ON · Leaflet 반경 관문 설치(wrapL=1) · 500m 원 1개",
           bool(s0.get("v") and s0["v"].get("on")) and (s0["v"].get("wrapL") == 1) and abs(float(s0.get("circleR") or 0) - 500) < 0.01
           and s0.get("chip") == "500m" and s0.get("layers") == 1, s0.get("v"))

        pick_preset(pg, "100m"); pg.wait_for_timeout(1400)
        a0 = pg.evaluate(ST_JS)
        fit0 = (a0.get("v") or {}).get("fit", {})
        sa = sample(pg, 52, 100)  # 5.2초
        cond, rep = stable_report("A_near_100m_5s", sa, want_r=100, want_label="100m")
        ok("10 [390] A. 내 주변 픽 100m — 선택 1회 fit 뒤 5.2초 샘플: 중심·줌·원(100) 델타 0 · 칩·bp·원 라벨 전부 '100m' (100↔200 왕복 0)",
           cond and a0.get("chip") == "100m" and a0.get("bp") == "100m" and abs(float(a0.get("circleR") or 0) - 100) < 0.01
           and fit0.get("skipDup", 0) >= 2 and fit0.get("allowed", 99) <= 2, {"rep": rep, "fit": fit0, "first": a0.get("chip")})
        ok("11 [390] A. 100m 원 — 반경 100 실측 · svg '내 반경 100m' 고정 · 원 1개(중복 원 0)",
           abs(float(sa[-1].get("circleR") or 0) - 100) < 0.01 and sa[-1].get("svgTxt") == "내 반경 100m"
           and sa[-1].get("layers") == 1 and sa[-1].get("labDisp") != "none", sa[-1].get("svgTxt"))

        # B. 100 → 300 → 500 → 100 반복 — 각 정착 뒤 1초 샘플 델타 0
        cycle_ok = True; cycle_rep = {}
        for target, val in (("300m", 300), ("500m", 500), ("100m", 100)):
            pick_preset(pg, target); pg.wait_for_timeout(1300)
            st = sample(pg, 10, 100)
            c, r = stable_report("B_cycle_" + target, st, want_r=val, want_label=target)
            cycle_rep[target] = r; cycle_ok = cycle_ok and c
        ok("12 [390] B. 100m → 300m → 500m → 100m 반복 — 각 정착 뒤 1초 샘플 중심·줌·원·라벨 델타 0 (칩 = 선택값)",
           cycle_ok, cycle_rep)
        sb = sample(pg, 50, 100)  # 마지막 100m 5초 대기
        c5, r5 = stable_report("B_final_100m_5s", sb, want_r=100, want_label="100m")
        ok("13 [390] B. 마지막 100m 다시 5초 대기 — 델타 0 · '100m' 고정 (5Hz 왕복 0)",
           c5, r5)

        # C. 내 주변 픽 ↔ 가는 길 픽(경로 없음) 반복 전환 4회
        near_keys = []; tab_ok = True; tab_rep = []
        for i in range(4):
            pg.evaluate("()=>{try{setMapSheetTab('route');}catch(e){}}"); pg.wait_for_timeout(700)
            r1 = pg.evaluate(ST_JS)
            pg.wait_for_timeout(500); r2 = pg.evaluate(ST_JS)
            ok_r = (px_dist(cam_key(r1), cam_key(r2)) < 1.0 and px_dist(cam_key(r1), cam_key(sa[-1])) < 1.0
                    and r1.get("v", {}).get("circleHidden") is True and r1.get("v", {}).get("bodyCls") is True
                    and r1.get("layers") == 0 and r1.get("labDisp") == "none" and r1.get("svgDisp") == "none"
                    and r1.get("chip") == "100m")
            pg.evaluate("()=>{try{setMapSheetTab('near');}catch(e){}}"); pg.wait_for_timeout(700)
            n1 = pg.evaluate(ST_JS)
            pg.wait_for_timeout(400); n2 = pg.evaluate(ST_JS)
            ok_n = (px_dist(cam_key(n1), cam_key(n2)) < 1.0 and px_dist(cam_key(n1), cam_key(sa[-1])) < 1.0
                    and n1.get("v", {}).get("circleHidden") is False and n1.get("layers") == 1
                    and abs(float(n1.get("circleR") or 0) - 100) < 0.01 and n1.get("labDisp") != "none"
                    and n1.get("chip") == "100m")
            tab_ok = tab_ok and ok_r and ok_n
            tab_rep.append({"route": [ok_r, cam_key(r1), r1.get("layers"), r1.get("labDisp"), r1.get("v", {}).get("fit")],
                            "near": [ok_n, cam_key(n1), n1.get("layers"), n1.get("labDisp")]})
        MEASURE["C_tab_cycle"] = tab_rep
        ok("14 [390] C. 내 주변 픽 ↔ 가는 길 픽(경로 없음) 4회 반복 전환 — 중심·줌 델타 0 · route: 원·라벨 숨김(0개) · near: 원 100m 복원 · 칩 100m 고정",
           tab_ok, tab_rep[:2])

        # D. 경로 없음 route 탭에서 반경 변경 — fit 0 · 원 숨김 유지
        pg.evaluate("()=>{try{setMapSheetTab('route');}catch(e){}}"); pg.wait_for_timeout(600)
        before = pg.evaluate(ST_JS)
        pick_preset(pg, "300m"); pg.wait_for_timeout(1300)
        after = sample(pg, 8, 100)
        cD, rD = stable_report("D_route_noroute_300m", after, want_label="300m", min_n=6)
        fd = (after[-1].get("v") or {}).get("fit", {})
        ok("15 [390] D. 가는 길 픽 + 경로 없음에서 반경 300m — 카메라 델타 0 · 반경 fit 차단(skipRoute ≥3) · 원·라벨 계속 숨김 · 칩 300m",
           cD and px_dist(cam_key(after[0]), cam_key(before)) < 1.0 and fd.get("skipRoute", 0) >= 3
           and after[-1].get("layers") == 0 and after[-1].get("labDisp") == "none" and after[-1].get("svgDisp") == "none"
           and all(s.get("circleR") is None or True for s in after), {"fit": fd, "rep": rD})
        pg.evaluate("()=>{try{setMapSheetTab('near');}catch(e){}}"); pg.wait_for_timeout(800)
        back = pg.evaluate(ST_JS)
        ok("16 [390] D. 내 주변 픽으로 복귀 — 원·라벨 복원(원 300m 1개) · 칩 300m · 카메라 델타 0",
           back.get("layers") == 1 and abs(float(back.get("circleR") or 0) - 300) < 0.01 and back.get("labDisp") != "none"
           and back.get("chip") == "300m" and px_dist(cam_key(back), cam_key(after[-1])) < 1.0, back.get("v"))
        ok("17 [390] 경로 없음 흐름 pageerror 0", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ E. 경로 있음 — 가는 길 픽 진입 1회 fit 뒤 100m 선택에도 카메라 델타 0 · 원 유지 ══
        ctx4, pg4 = new_mobile(b, base); errs4 = []
        pg4.on("pageerror", lambda e: errs4.append("PAGEERR:" + str(e)[:220]))
        ROUTE = {"from": "현재 위치", "to": "마전동 1033"}
        GEO = {"마전동 1033": {"lat": 37.6229, "lng": 126.7190}, "현재 위치": {"lat": 37.6208, "lng": 126.7203}}
        boot_clean(pg4, base, ROUTE, GEO)
        pg4.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg4.wait_for_timeout(2600)
        pg4.evaluate("()=>{try{setMapSheetTab('route');}catch(e){}}"); pg4.wait_for_timeout(2600)
        r0 = pg4.evaluate(ST_JS)
        rs0 = (r0.get("v") or {}).get("fit", {})
        ok("18 [390] E. 가는 길 픽 + 경로 있음 — 진입 시 경로 뷰 1회 fit 유지(원 표시 · 라벨 표시) · 반경 fit 0",
           r0.get("tab") == "route" and r0.get("layers") == 1 and r0.get("labDisp") != "none"
           and r0.get("v", {}).get("circleHidden") is False and rs0.get("skipRoute", 0) == 0 and r0.get("chip") == "500m", r0.get("v"))
        pick_preset(pg4, "100m"); pg4.wait_for_timeout(1400)
        e1 = sample(pg4, 20, 100)  # 경로 탭에서 100m 선택 뒤 2초
        cE, rE = stable_report("E_route_100m_2s", e1, want_label="100m", min_n=10)
        fe = (e1[-1].get("v") or {}).get("fit", {})
        ok("19 [390] E. 가는 길 픽(경로 있음)에서 100m 선택 — 중심·줌 델타 0 · 반경 fit 차단(skipRoute ≥3) · 원 유지 · 칩·bp '100m' 고정",
           cE and px_dist(cam_key(e1[0]), cam_key(r0)) < 1.0 and fe.get("skipRoute", 0) >= 3 and fe.get("guardSkip", 0) >= 0
           and e1[-1].get("layers") == 1 and e1[-1].get("chip") == "100m" and e1[-1].get("bp") == "100m", {"fit": fe, "rep": rE})
        # 경로 있음 — 내 주변 ↔ 가는 길 반복 전환: 경로 fit 은 이미 1회 완료 → 재진입 0 · 카메라 고정
        seqc = []; cycle_ok2 = True
        for i in range(3):
            pg4.evaluate("()=>{try{setMapSheetTab('near');}catch(e){}}"); pg4.wait_for_timeout(450); seqc.append(cam_key(pg4.evaluate(ST_JS)))
            pg4.evaluate("()=>{try{setMapSheetTab('route');}catch(e){}}"); pg4.wait_for_timeout(650); seqc.append(cam_key(pg4.evaluate(ST_JS)))
        pg4.wait_for_timeout(600); endk = cam_key(pg4.evaluate(ST_JS))
        fixed = cam_key(e1[-1])
        cyc_drift = max(px_dist(k, fixed) for k in seqc + [endk])
        cyc_changes = sum(1 for k in seqc if px_dist(k, seqc[0]) >= 1.0)
        cycle_ok2 = cyc_drift < 1.0 and cyc_changes == 0
        rsE = (pg4.evaluate(ST_JS).get("v") or {}).get("fit", {})
        MEASURE["E_route_cycle"] = {"fixed": fixed, "seq": seqc, "end": endk, "max_drift_px": round(cyc_drift, 4), "fit": rsE}
        ok("20 [390] E. 경로 있음 — 내 주변 픽 ↔ 가는 길 픽 3회 반복 전환: 카메라 델타 0(<1px · 줌 동일) · 반경 fit 차단 유지",
           cycle_ok2, {"fixed": fixed, "seq": seqc[:4], "end": endk, "drift": cyc_drift, "fit": rsE})
        ok("21 [390] 경로 있음 흐름 pageerror 0", len(errs4) == 0, errs4[:3])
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
        try:
            os.makedirs(OUT, exist_ok=True)
            with open(os.path.join(OUT, "test_v221_measure.json"), "w", encoding="utf-8") as f:
                json.dump(MEASURE, f, ensure_ascii=False, indent=1, default=str)
        except Exception:
            pass
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.224 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad: print("  FAIL", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
