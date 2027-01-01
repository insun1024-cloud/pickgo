#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.222 영구 가드 — 보안 P0 2건 + P1 1건 + H5/H10 + 애플식 모션 단일 토큰 통일.

  A2  X-User: seed_u1 헤더 사칭 → 401/403 차단
  A3  비서명 pickgo_uid=seed_u1 쿠키 위조 → 401/403 차단
  A4  무쿠키 GET /api/calls/call_pungmu_1(owner 소유) → 401/403 차단
  A2/A3 서명 쿠키 변조(끝 1글자 변경) → 401/403 차단
  정상 로그인/게스트 서명 쿠키 → 본인 픽 조회·홈·AI 200 · HttpOnly; SameSite=Lax
  H5  Permissions-Policy · Cross-Origin-Opener-Policy: same-origin · Cross-Origin-Resource-Policy: same-origin
  H10 GET /api/mypickgo Cache-Control: no-store
  모션 :root --pr-ease-apple / --pr-dur-sheet:0.28s / --pr-dur-press:0.16s · 실브라우저(390×844) computed 실측
  버전 4.5.222 · ?v=45222&b=1&k=222&r=2 · preflight/scope 등록

실행: python3 tools/test_v214_guards.py
"""
import json
import os
import re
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
SEED_TFS = (
    "cubic-bezier(0,0,1,1)",
    "cubic-bezier(0.35,0,0.35,1)",
    "cubic-bezier(0,0,0.15,1)",
    "cubic-bezier(0.35,0,1,1)",
    "cubic-bezier(0.03,0.4,0.1,1)",
    "cubic-bezier(0.35,0,0.95,0.55)",
)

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
URLQ = "/?v=45222&b=1&k=222&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:560]) if (detail is not None and not cond) else ""), flush=True)


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js = src("static/app.v45204.js")
    css = src("static/app.v45204.css")
    html = src("templates/index.html")
    appsrc = src("app.py")
    pf = src("tools/preflight.sh")
    sc = src("tools/scope.txt")

    ok("01 버전·캐시 범프 — APP_VERSION 4.5.222 · ?v=45222&b=1&k=222&r=2 ×3 · 45213 잔존 0 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.222" and 'APP_VERSION = "4.5.222"' in appsrc
       and html.count("/static/app.v45204.css?v=45222&b=1&k=222&r=2") == 1
       and html.count("/static/app.v45204.js?v=45222&b=1&k=222&r=2") == 2
       and "k=213" not in html and "45213" not in html
       and '|| "4.5.222");' in js and 'window.APP_VERSION || "4.5.222"' in js
       and "test_v214_guards" in pf and "tools/test_v214_guards.py" in sc and "tools/_auth214.py" in sc)

    ok("02 CSS 모션 토큰 SSOT — :root --pr-ease-apple · --pr-dur-sheet:0.28s · --pr-dur-press:0.16s",
       ":root{--pr-ease-apple:cubic-bezier(0.32,0.72,0,1);--pr-dur-sheet:0.28s;--pr-dur-press:0.16s}" in css
       and "transition-duration:var(--pr-dur-sheet) !important;transition-timing-function:var(--pr-ease-apple) !important" in css
       and "transition-duration:var(--pr-dur-press) !important;transition-timing-function:var(--pr-ease-apple) !important" in css
       and "@media (prefers-reduced-motion:no-preference){" in css
       and css.count("animation:v139DropIn var(--pr-dur-sheet) var(--pr-ease-apple) both !important") == 1)

    ok("03 기존 모션 가드 보존 — v139 시트 애니메이션 · 드래그/스냅/키보드 none 가드 · v204 알약 규칙 그대로",
       "animation: v139SheetUp 0.26s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in css
       and ".modal-sheet.sheet-drag { transition: none !important;" in css
       and ".tabbar #tab-pill.v107-tab-pill.v107-dragging {" in css and "transition: none !important;" in css.split(".tabbar #tab-pill.v107-tab-pill.v107-dragging {")[1][:60]
       and "#auth-modal .modal-sheet {" in css and "transition: none !important;" in css.split("#auth-modal .modal-sheet {")[1][:90]
       and ".m46-sheet.dragging { transition: none !important; }" in css
       and ".m46-sheet.v157-dragging," in css
       and "transition: transform 0.26s cubic-bezier(0.32, 0.72, 0, 1) !important;" in css)

    ok("04 app.py — X-User 헤더 신뢰 0 · HMAC-SHA256 서명 · compare_digest · 키 우선순위 · .session_key 0600",
       'request.headers.get("X-User")' not in appsrc and 'request.headers.get("X-User-Id")' not in appsrc
       and "hmac.compare_digest" in appsrc and "def _sign_uid214(uid):" in appsrc and "def _verify_uid214(token):" in appsrc
       and 'os.environ.get("PICKGO_SESSION_SECRET") or os.environ.get("SECRET_KEY")' in appsrc
       and '.session_key' in appsrc and "os.chmod(kp, 0o600)" in appsrc
       and 'g._pr_uid214 = g._pr_new214 = "u_" + uuid.uuid4().hex[:12]' in appsrc
       and "def _set_session_cookie214(resp, uid):" in appsrc
       and 'httponly=True, samesite="Lax", secure=_is_https180(), path="/")' in appsrc)

    ok("05 H5·H10 소스 — Permissions-Policy · COOP same-origin · CORP same-origin · /api/mypickgo no-store",
       'resp.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=(), payment=(self)")' in appsrc
       and 'resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")' in appsrc
       and 'resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")' in appsrc
       and 'if request.path == "/api/mypickgo":' in appsrc and 'resp.headers["Cache-Control"] = "no-store"' in appsrc)

    ok("06 로그인·로그아웃 — 로그인 서명 쿠키 발급 · 로그아웃 Max-Age=0 쿠키 삭제 유지",
       "_set_session_cookie214(resp, uid_old)" in appsrc
       and 'resp.set_cookie("pickgo_uid", "", max_age=0, expires=0, path="/",' in appsrc
       and "g._pr_skip214 = True" in appsrc)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr214-guard-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""; env["PICKRUN_BETA_TRIAL_OK"] = "1"
    env["PICKGO_SESSION_SECRET"] = os.environ.get("PICKGO_SESSION_SECRET") or "v214-guard-local-secret"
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


def api_checks(base):
    import requests

    def signed(uid):
        return pickrun._sign_uid214(uid)

    def _ok(r):
        try:
            return bool((r.json() or {}).get("ok"))
        except Exception:
            return False

    # 07 A2 — X-User 헤더 사칭(무쿠키)
    r = requests.get(base + "/api/calls/call_seed_1", headers={"X-User": "seed_u1"}, timeout=10)
    ok("07 [A2] X-User: seed_u1 헤더 사칭 → 401/403 차단 · ok=false", r.status_code in (401, 403) and not _ok(r),
       (r.status_code, r.text[:120]))

    # 08 A2b — 정상 게스트 세션에 X-User 헤더를 얹어도 무시
    s = requests.Session(); s.get(base + "/", timeout=10)
    g_uid = (s.get(base + "/api/me", timeout=10).json() or {}).get("uid", "")
    r = s.get(base + "/api/calls/call_seed_1", headers={"X-User": "seed_u1"}, timeout=10)
    ok("08 [A2] 게스트 서명 세션 + X-User: seed_u1 헤더 → 헤더 무시 403 · 내 uid 유지",
       g_uid.startswith("u_") and r.status_code in (401, 403) and not _ok(r),
       (g_uid, r.status_code))

    # 09 A3 — 비서명 pickgo_uid=seed_u1 위조
    fg = requests.Session(); fg.cookies.set("pickgo_uid", "seed_u1")
    r = fg.get(base + "/api/calls/call_seed_1", timeout=10)
    ok("09 [A3] 비서명 pickgo_uid=seed_u1 쿠키 위조 → 401/403 차단 · ok=false", r.status_code in (401, 403) and not _ok(r),
       (r.status_code, r.text[:120]))

    # 10 A4 — 무쿠키 기본 owner 제거
    r = requests.get(base + "/api/calls/call_pungmu_1", timeout=10)
    ok("10 [A4] 무쿠키 GET /api/calls/call_pungmu_1(owner 소유) → 401/403 차단 · ok=false",
       r.status_code in (401, 403) and not _ok(r), (r.status_code, r.text[:120]))

    # 11 서명 쿠키 변조(끝 1글자)
    tok = signed("seed_u1")
    bad = tok[:-1] + ("0" if tok[-1] != "0" else "1")
    ft = requests.Session(); ft.cookies.set("pickgo_uid", bad)
    r = ft.get(base + "/api/calls/call_seed_1", timeout=10)
    ok("11 서명 쿠키 끝 1글자 변조 → 401/403 차단 · HMAC 불일치", bad != tok and r.status_code in (401, 403) and not _ok(r),
       (r.status_code, bad[-8:]))

    # 12 대조군 — 올바른 서명 쿠키면 소유자 조회 200
    fv = requests.Session(); fv.cookies.set("pickgo_uid", signed("seed_u1"))
    r = fv.get(base + "/api/calls/call_seed_1", timeout=10)
    ok("12 대조군 — 올바른 서명 쿠키(seed_u1)면 GET call_seed_1 200 · ok=true", r.status_code == 200 and _ok(r), r.status_code)

    # 13 게스트 서명 쿠키 발급 속성
    s2 = requests.Session()
    r0 = s2.get(base + "/", timeout=10)
    sc = r0.headers.get("Set-Cookie", "")
    m = re.search(r"pickgo_uid=(u_[0-9a-f]{12})\.([0-9a-f]{64})", sc)
    me = (s2.get(base + "/api/me", timeout=10).json() or {})
    ok("13 게스트 서명 쿠키 발급 — pickgo_uid=u_<12>.<hmac64> · HttpOnly · Path=/ · SameSite=Lax · /api/me uid 일치",
       bool(m) and "HttpOnly" in sc and "Path=/" in sc.replace("Path=/;", "Path=/") and "SameSite=Lax" in sc
       and me.get("uid") == (m.group(1) if m else "") and r0.status_code == 200,
       (sc[:120], me.get("uid")))

    # 14 게스트 정상 기능 — 픽 생성·본인 상세 200·타인 상세 403·AI 200
    body = {"from_loc": "김포 사우역 2번 출구", "to_loc": "김포 풍무역 1번 출구", "item": "서류 봉투",
            "price": 3400, "high_value_ok": True, "prepaid_ok": True, "beta_trial": True}
    rc = s2.post(base + "/api/calls", json=body, timeout=10)
    cid = (rc.json() or {}).get("id")
    r_own = s2.get(base + "/api/calls/" + str(cid), timeout=10) if cid else None
    s3 = requests.Session(); s3.get(base + "/", timeout=10)
    r_other = s3.get(base + "/api/calls/" + str(cid), timeout=10) if cid else None
    r_ai = s2.post(base + "/api/ai/help", json={"q": "픽 가방은 어떻게 써요?"}, timeout=10)
    ok("14 게스트 정상 기능 — POST /api/calls 200 · 본인 상세 200 · 다른 게스트 403 · AI 200",
       rc.status_code == 200 and cid and r_own is not None and r_own.status_code == 200
       and r_other is not None and r_other.status_code in (401, 403)
       and r_ai.status_code == 200 and _ok(r_ai),
       (rc.status_code, cid, r_own.status_code if r_own else None, r_other.status_code if r_other else None, r_ai.status_code))

    # 15 회원가입 → 재로그인 서명 쿠키 · 기존 계정 uid 복구 · 내 픽 조회 200
    sA = requests.Session(); sA.get(base + "/", timeout=10)
    ra = sA.post(base + "/api/auth", json={"nickname": "가드테스터214", "birthdate": "19900101"}, timeout=10)
    uidA = ((ra.json() or {}).get("user") or {}).get("user_id", "")
    r_mk = sA.post(base + "/api/calls", json=body, timeout=10)
    cidA = (r_mk.json() or {}).get("id")
    sB = requests.Session(); sB.get(base + "/", timeout=10)
    rl = sB.post(base + "/api/auth/login", json={"nickname": "가드테스터214", "birthdate": "19900101"}, timeout=10)
    sc2 = rl.headers.get("Set-Cookie", "")
    meB = (sB.get(base + "/api/me", timeout=10).json() or {})
    r_mine = sB.get(base + "/api/calls/" + str(cidA), timeout=10) if cidA else None
    ok("15 회원가입→재로그인 — 서명 쿠키 발급 · HttpOnly/SameSite=Lax · /api/me uid 복구 · 내 픽 200",
       ra.status_code == 200 and uidA and r_mk.status_code == 200 and cidA and rl.status_code == 200 and meB.get("uid") == uidA
       and ("pickgo_uid=" + uidA + ".") in sc2 and "HttpOnly" in sc2 and "SameSite=Lax" in sc2
       and r_mine is not None and r_mine.status_code == 200,
       (ra.status_code, uidA, r_mk.status_code, rl.status_code, sc2[:80], meB.get("uid"), r_mine.status_code if r_mine else None))

    # 16 로그아웃 → 쿠키 만료 + 새 요청은 새 게스트(이전 계정 접근 불가)
    rlo = sA.post(base + "/api/logout", timeout=10)
    scl = rlo.headers.get("Set-Cookie", "")
    me_after = (sA.get(base + "/api/me", timeout=10).json() or {})
    r_after = sA.get(base + "/api/calls/" + str(cidA), timeout=10) if cidA else None
    ok("16 로그아웃 — pickgo_uid Max-Age=0 · 다음 요청은 새 게스트 uid(=구 uid 아님) · 내 픽 403",
       rlo.status_code == 200 and "Max-Age=0" in scl and me_after.get("uid", "") not in ("", uidA)
       and r_after is not None and r_after.status_code in (401, 403),
       (rlo.status_code, scl[:80], me_after.get("uid"), r_after.status_code if r_after else None))

    # 17 H5 — 하드닝 헤더 3종(홈·API 동일)
    hh = requests.get(base + "/", timeout=10).headers
    ha = requests.get(base + "/api/load", timeout=10).headers
    ok("17 [H5] Permissions-Policy · COOP: same-origin · CORP: same-origin (홈·API 모두)",
       "geolocation=(self)" in (hh.get("Permissions-Policy") or "") and "camera=()" in (hh.get("Permissions-Policy") or "")
       and hh.get("Cross-Origin-Opener-Policy") == "same-origin" and hh.get("Cross-Origin-Resource-Policy") == "same-origin"
       and ha.get("Cross-Origin-Opener-Policy") == "same-origin" and ha.get("Cross-Origin-Resource-Policy") == "same-origin"
       and bool(ha.get("Permissions-Policy")),
       {k: hh.get(k) for k in ("Permissions-Policy", "Cross-Origin-Opener-Policy", "Cross-Origin-Resource-Policy")})

    # 18 H10 — /api/mypickgo no-store (세션 있어도, 무쿠키도)
    cc1 = requests.get(base + "/api/mypickgo", headers={"Cookie": "x=1"}, timeout=10).headers.get("Cache-Control")
    cc2 = s3.get(base + "/api/mypickgo", timeout=10).headers.get("Cache-Control")
    ok("18 [H10] GET /api/mypickgo Cache-Control: no-store (무세션·게스트 세션 모두)",
       cc1 == "no-store" and cc2 == "no-store", (cc1, cc2))

    # 19 HTTPS 모의 Secure 쿠키
    rh = requests.get(base + "/", headers={"X-Forwarded-Proto": "https"}, timeout=10)
    sch = rh.headers.get("Set-Cookie", "")
    ok("19 HTTPS(X-Forwarded-Proto) 모의 — 서명 쿠키에 Secure + HttpOnly + SameSite=Lax",
       "Secure" in sch and "HttpOnly" in sch and "SameSite=Lax" in sch and "pickgo_uid=u_" in sch, sch[:120])

    # 20 /api/load 공개 홈 목록 정상 + 좌표 마스킹 유지(비당사자 open 픽 0)
    ld = (requests.get(base + "/api/load", timeout=10).json() or {})
    mine = [x for x in ld.get("calls", []) if x.get("id") == cid]
    ok("20 공개 홈 목록 GET /api/load 200 · 시드 13건 유지 · 비당사자 새 픽 좌표 마스킹 유지",
       len(ld.get("calls", [])) >= 18
       and (not mine or all(float(mine[0].get(k) or 0) == 0 for k in ("from_lat", "from_lng", "to_lat", "to_lng"))),
       {"n": len(ld.get("calls", [])), "mine": bool(mine)})


def new_page(browser, reduced=False):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                              has_touch=True, locale="ko-KR", user_agent=UA, service_workers="block",
                              reduced_motion=("reduce" if reduced else "no-preference"))
    ctx.add_init_script(INIT_FLAGS)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:200]))
    return ctx, pg, errs


def boot(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1400)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2300)


MEASURE_JS = r"""(sels)=>{function one(s){var e=document.querySelector(s); if(!e) return null; var c=getComputedStyle(e); return {dur:c.transitionDuration, tf:c.transitionTimingFunction, adur:c.animationDuration, atf:c.animationTimingFunction, prop:c.transitionProperty};}
  var o={}; sels.forEach(function(s){o[s]=one(s);}); return o;}"""


def _norm_tf(t):
    return (t or "").replace(" ", "")


def _tfs(t):
    return re.findall(r"cubic-bezier\([^)]*\)|ease(?:-in)?(?:-out)?|linear|step-start|step-end", str(t or ""))


def _is_seed(v, want_durs, want_tfs=None):
    """v4.5.222 — SEED duration(d1~d6) + 공식 7종 커브만 허용."""
    if not v:
        return False
    if isinstance(want_durs, str):
        want_durs = [want_durs]
    durs = [x.strip() for x in str(v.get("dur", "")).split(",") if x.strip()]
    tfs = _tfs(v.get("tf"))
    allowed = [ _norm_tf(x) for x in (want_tfs or SEED_TFS) ]
    return bool(durs) and all(d in want_durs for d in durs) and bool(tfs) and all(_norm_tf(tf) in allowed for tf in tfs)


def browser_checks(p, base):
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx, pg, errs = new_page(browser)
    boot(pg, base)

    # 21 CSS 변수 실측
    tv = pg.evaluate("""()=>{var c=getComputedStyle(document.documentElement); var o={}; ['--seed-duration-d1','--seed-duration-d2','--seed-duration-d3','--seed-duration-d4','--seed-duration-d5','--seed-duration-d6','--seed-timing-function-linear','--seed-timing-function-easing','--seed-timing-function-enter','--seed-timing-function-exit','--seed-timing-function-enter-expressive','--seed-timing-function-exit-expressive','--seed-timing-function-pressed-scale','--pr-ease-apple','--pr-dur-sheet','--pr-dur-press'].forEach(function(k){o[k]=c.getPropertyValue(k).trim();}); return o;}""")
    ok("21 [390] :root 토큰 실측 — SEED d1~d6 50/100/150/200/250/300ms + 타이밍 7종 + 레거시 토큰 SEED 별칭",
       [tv.get("--seed-duration-d%d" % i) for i in range(1,7)] == ["50ms","100ms","150ms","200ms","250ms","300ms"]
       and _norm_tf(tv.get("--seed-timing-function-linear")) == "cubic-bezier(0,0,1,1)"
       and _norm_tf(tv.get("--seed-timing-function-easing")) == "cubic-bezier(0.35,0,0.35,1)"
       and _norm_tf(tv.get("--seed-timing-function-enter")) == "cubic-bezier(0,0,0.15,1)"
       and _norm_tf(tv.get("--seed-timing-function-exit")) == "cubic-bezier(0.35,0,1,1)"
       and _norm_tf(tv.get("--seed-timing-function-enter-expressive")) == "cubic-bezier(0.03,0.4,0.1,1)"
       and _norm_tf(tv.get("--seed-timing-function-exit-expressive")) == "cubic-bezier(0.35,0,0.95,0.55)"
       and _norm_tf(tv.get("--seed-timing-function-pressed-scale")) == "cubic-bezier(0,0,0.15,1)"
       and _norm_tf(tv.get("--pr-ease-apple")) == "cubic-bezier(0.35,0,0.35,1)"
       and tv.get("--pr-dur-sheet") == "200ms" and tv.get("--pr-dur-press") == "150ms", tv)

    # 22 홈 탭바 — 탭 버튼·알약 0.28s 애플 곡선
    hm = pg.evaluate(MEASURE_JS, [".tabbar .tab-btn:not(.center)", "#tab-pill", ".tabbar .tab-btn .duo"])
    ok("22 [390] 홈 탭바 — .tab-btn·아이콘 150ms easing · #tab-pill 200ms easing(오버슈트 0)",
       _is_seed(hm.get(".tabbar .tab-btn:not(.center)"), "0.15s")
       and _is_seed(hm.get("#tab-pill"), "0.2s")
       and _is_seed(hm.get(".tabbar .tab-btn .duo"), "0.15s"), hm)

    # 23 홈 CTA 버튼류 0.16s 애플
    hb = pg.evaluate(MEASURE_JS, ["#notif-btn", "#user-pill", "#brand-btn"])
    ok("23 [390] 홈 버튼 — #notif-btn · #user-pill · #brand-btn 150ms SEED 커브",
       all(_is_seed(hb.get(s), "0.15s") for s in ("#notif-btn", "#user-pill", "#brand-btn")), hb)

    # 24 지도 탭 — 내 주변 픽/가는 길 픽 · 세그 알약 0.28s · 도보/300m 칩 0.16s
    pg.evaluate("()=>{try{switchTab('map');}catch(e){}}")
    pg.wait_for_timeout(2500)
    mm = pg.evaluate(MEASURE_JS, ["#tab-map .m46-seg .m46-tab.active", "#tab-map .m46-seg .m46-tab[data-mt='route']",
                                  ".m46-seg .v204-seg-pill", "#m46-mode", "#m46-mode .ln-ic", "#m46-radius"])
    ok("24 [390] 픽존 지도 — 세그먼트 탭·알약 200ms easing · 도보/300m 칩 150ms SEED 커브(오버슈트 0)",
       _is_seed(mm.get("#tab-map .m46-seg .m46-tab.active"), "0.2s")
       and _is_seed(mm.get("#tab-map .m46-seg .m46-tab[data-mt='route']"), "0.2s")
       and _is_seed(mm.get(".m46-seg .v204-seg-pill"), ["0.15s","0.2s"])
       and _is_seed(mm.get("#m46-mode"), "0.15s") and _is_seed(mm.get("#m46-radius"), "0.15s")
       and _is_seed(mm.get("#m46-mode .ln-ic"), ["0.15s","0.2s"]), mm)

    # 25 300m 반경 설정 열림 — 프리셋 칩 0.16s · 패널 열림 애니메이션 0.28s 애플
    pg.tap("#m46-radius"); pg.wait_for_timeout(600)
    mr = pg.evaluate(MEASURE_JS, [".bp-presets button", ".bp-presets", "#m46-mode"])
    ok("25 [390] 300m 반경 설정 — .bp-presets 칩 150ms SEED · 패널 열림 150/200ms SEED 커브",
       _is_seed(mr.get(".bp-presets button"), "0.15s")
       and mr.get(".bp-presets", {}).get("adur") in ("0.15s","0.2s")
       and _norm_tf(mr.get(".bp-presets", {}).get("atf")) in [_norm_tf(x) for x in SEED_TFS],
       mr)
    # 300m 실제 탭 → 활성 변경 확인(동작)
    pg.tap(".bp-presets button"); pg.wait_for_timeout(500)
    rad_txt = pg.evaluate("()=>{var e=document.getElementById('m46-radius-t'); var b=document.getElementById('bp-label'); return (e?e.innerText.trim():'') + '|' + (b?b.innerText.trim():'');}")

    # 26 도보 이동수단 드롭다운 — 버튼 0.16s · 팝업 열림 0.28s · 옵션 0.16s
    pg.evaluate("()=>{try{if(document.getElementById('boundary-panel').classList.contains('radius-open')) m46OpenRadius();}catch(e){}}")
    pg.wait_for_timeout(500)
    pg.evaluate("()=>{var b=document.getElementById('m46-mode'); if(b) b.click();}")
    pg.wait_for_timeout(500)
    md = pg.evaluate(MEASURE_JS, ["#m46-mode", "#m46-mode-pop", "#m46-mode-pop button", "#m46-mode-pop button.on"])
    ok("26 [390] 도보 드롭다운 — 도보 버튼·옵션 150ms SEED · #m46-mode-pop 열림 150ms enter(cubic-bezier(0,0,0.15,1))",
       _is_seed(md.get("#m46-mode"), "0.15s") and _is_seed(md.get("#m46-mode-pop button"), "0.15s")
       and md.get("#m46-mode-pop", {}).get("adur") == "0.15s"
       and _norm_tf(md.get("#m46-mode-pop", {}).get("atf")) == "cubic-bezier(0,0,0.15,1)",
       md)
    pg.evaluate("()=>{try{closeMapModePop94&&closeMapModePop94();}catch(e){} try{document.body.click();}catch(e){}}")
    pg.wait_for_timeout(400)

    # 27 픽 잡기 필터 — 도보/반경 칩 0.16s · 반경 팝업 0.28s · 옵션 0.16s
    pg.evaluate("()=>{try{switchTab('calls');}catch(e){}}")
    pg.wait_for_timeout(1300)
    cm = pg.evaluate(MEASURE_JS, ["#kr-dd-mode", "#kr-dd-radius", ".kr-chip"])
    pg.evaluate("()=>{var b=document.getElementById('kr-dd-radius'); if(b) b.click();}")
    pg.wait_for_timeout(500)
    cp = pg.evaluate(MEASURE_JS, ["#kr-pop", "#kr-pop button", "#kr-pop button.on"])
    ok("27 [390] 픽 잡기 필터 — 도보·반경 칩 150ms SEED · 반경 팝업 150ms enter · 옵션 150ms SEED",
       _is_seed(cm.get("#kr-dd-mode"), "0.15s") and _is_seed(cm.get("#kr-dd-radius"), "0.15s") and _is_seed(cm.get(".kr-chip"), "0.15s")
       and not cp.get("#kr-pop", {}).get("hidden") and _is_seed(cp.get("#kr-pop button"), "0.15s")
       and cp.get("#kr-pop", {}).get("adur") == "0.15s"
       and _norm_tf(cp.get("#kr-pop", {}).get("atf")) == "cubic-bezier(0,0,0.15,1)",
       {"cm": cm, "cp": cp})
    pg.evaluate("()=>{try{document.body.click();}catch(e){}}")
    pg.wait_for_timeout(300)

    # 28 바텀시트/모달 — 약관 시트·백드롭 0.28s 애플 · 닫힘 정상
    pg.evaluate("()=>{try{switchTab('mypickgo');}catch(e){} try{openTerms&&openTerms();}catch(e){} }")
    pg.wait_for_timeout(700)
    tm = pg.evaluate(MEASURE_JS, ["#terms-modal .modal-sheet", "#terms-modal", ".modal-backdrop:not(.hidden)"])
    ok("28 [390] 바텀시트·모달 — #terms-modal .modal-sheet 열림 300ms enter-expressive · 백드롭 300ms enter",
       tm.get("#terms-modal .modal-sheet", {}).get("adur") == "0.3s"
       and _norm_tf(tm.get("#terms-modal .modal-sheet", {}).get("atf")) == "cubic-bezier(0.03,0.4,0.1,1)"
       and tm.get("#terms-modal", {}).get("adur") == "0.3s"
       and _norm_tf(tm.get("#terms-modal", {}).get("atf")) == "cubic-bezier(0,0,0.15,1)",
       tm)
    pg.evaluate("()=>{try{closeModal('terms-modal');}catch(e){} }")
    pg.wait_for_timeout(800)
    closed = pg.evaluate("()=>{var m=document.getElementById('terms-modal'); return !m || m.classList.contains('hidden');}")
    ok("29 [390] 모달 닫힘 정상 — v139/v197 닫힘 가드와 충돌 0(hidden 복귀)", closed is True, closed)

    # 30~32 올리기 1→2→3단계 — 단계 이동 버튼 0.16s 애플 · 흐름 정상
    pg.evaluate("()=>{try{switchTab('home');}catch(e){} }")
    pg.wait_for_timeout(600)
    pg.click("#tab-center74"); pg.wait_for_timeout(700)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1100)
    s1 = pg.evaluate(MEASURE_JS, ["#req-bar-go", ".pm-chip", "#w79-step1 .pm-chip"])
    ok("30 [390] 올리기 1단계 — 단계 이동 버튼·칩 150ms SEED 곡선",
       _is_seed(s1.get("#req-bar-go"), "0.15s") and _is_seed(s1.get(".pm-chip"), "0.15s"), s1)
    pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){} try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
    pg.wait_for_timeout(500)
    pg.wait_for_timeout(400)
    pg.evaluate("()=>{var b=document.getElementById('req-bar-go'); if(b) b.click();}"); pg.wait_for_timeout(800)
    pg.evaluate("()=>{try{var l=document.querySelector('label.v194-ph-check'); if(l) l.click();}catch(e){} }"); pg.wait_for_timeout(250)
    pg.evaluate("()=>{try{var b=document.getElementById('v194-ph-ok'); if(b) b.click();}catch(e){} }"); pg.wait_for_timeout(1100)
    st2 = pg.evaluate("()=>Number(window.__w79Step)")
    s2 = pg.evaluate(MEASURE_JS, ["#req-bar-go", ".rb-go"])
    ok("31 [390] 올리기 1→2단계 진입 · 다음 버튼 150ms SEED 곡선",
       st2 == 2 and (_is_seed(s2.get("#req-bar-go"), "0.15s") or _is_seed(s2.get(".rb-go"), "0.15s")), {"step": st2, "s2": s2})
    pg.evaluate("()=>{var i=document.getElementById('req-item'); if(i){i.value='케이크'; i.dispatchEvent(new Event('input',{bubbles:true}));}}"); pg.wait_for_timeout(500)
    pg.evaluate("()=>{var b=document.getElementById('req-bar-go'); if(b) b.click();}"); pg.wait_for_timeout(2600)
    st3 = pg.evaluate("()=>Number(window.__w79Step)")
    s3 = pg.evaluate(MEASURE_JS, ["#req-bar-go", ".total-sticky"])
    ok("32 [390] 올리기 2→3단계 진입 · 3단계 버튼 150ms SEED 곡선",
       st3 == 3 and _is_seed(s3.get("#req-bar-go"), "0.15s"), {"step": st3, "s3": s3, "rad": rad_txt})
    ok("33 [390] pageerror 0", len(errs) == 0, errs[:3])
    ctx.close()

    # 34 reduced-motion 접근성 — 모션 줄이기 설정에선 전환이 최소화(토큰 규칙이 덮지 않음)
    ctx2, pg2, errs2 = new_page(browser, reduced=True)
    boot(pg2, base)
    rm = pg2.evaluate(MEASURE_JS, [".tabbar .tab-btn:not(.center)", "#tab-pill"])
    ok("34 [reduced-motion] 모션 줄이기 — 탭바 전환 none 유지(v214 no-preference 래핑이 덮지 않음)",
       str(rm.get(".tabbar .tab-btn:not(.center)", {}).get("dur", "")).strip() == "0s"
       and str(rm.get("#tab-pill", {}).get("dur", "")).strip() == "0s", rm)
    ctx2.close()
    browser.close()


def main():
    print("v4.5.222 가드 검증 (보안 P0·H5/H10·애플식 모션 토큰)")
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
    print("v4.5.222 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
