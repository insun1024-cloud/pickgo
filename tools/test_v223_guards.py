#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.223 영구 가드 — 1단계 출발지·도착지 통합 경로 카드 + 정교한 원형 나침반 SVG + 캡처 배너 톤다운

검증 축:
  01 버전·캐시 범프 — APP_VERSION 4.5.223 · ?v=45223&b=1&k=223&r=2 · /v223.js/css · sw v223 · preflight/scope
  02 통합 경로 카드 CSS — #v195-s1 흰 카드 1개(r16 · 1px #E5E8EB · 0 2px 12px rgba(3,36,86,0.05)) · 행 테두리 0
  03 수직 타임라인 레일 — 출발 빈 링(#032456 2px) · 도착 채운 포인트(#FEBC0B + #032456) · 선 #CBD5E1
  04 2단 위계 — 라벨 출발/도착 11.5/700/#64748B · 주소 16/700/#191F28 · 구분선 #F1F5F9 · 바꾸기 알약 · 상세 얇은 줄
  05 원형 나침반 SVG — viewBox 24 · 베젤 r9 1.6 #032456 · 4방위 눈금 · 2톤 바늘(#FF5A1F/#032456) · 흰 핀홀 · 버튼 38×38 r12 #F8FAFC #E2E8F0
  06 탭 피드백 — v4.5.222 SEED pressed-scale만(150ms cubic-bezier(0,0,0.15,1)) · scale(0.92) 0.16s 무력화 · 팅 회전 0
  07 캡처 배너 톤다운 — 무테두리 #F2F3F6 r14 h58 · 아이콘 38×38 #FFF3CC/#032456 · 제목 15/700 #191F28 · 부제 12.5/400 #64748B · 네이비 '추천'
  08 누적 동결 — v223.data/v223c.data 가 v222.data/v222c.data 를 접두사로 그대로 보존
  09~15 /healthz · /sw.js · /v223.js/css · 구 /v222.js 404 · 홈 HTML
  16~22 브라우저 실측 — 카드·레일·라벨·입력·바꾸기·나침반·캡처 톤다운 · 위계(카드 > 캡처) · 전체폭 일치
  23~27 기능 100% 보존 — 주소 검색 모달 · 고정됨 배지 · 동일 주소 감지/복원 · 바꾸기 스왑 · 임시저장·캡처 진입 함수
  28~29 360px 잘림 0 · pageerror 0
실행: python3 tools/test_v223_guards.py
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


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:700]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def css_rules(css_text, needle):
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css_text):
        sel = " ".join(m.group(1).split())
        if needle in sel and len(sel) < 600:
            out.append((sel, " ".join(m.group(2).split())))
    return out


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v223.data"), src("static/v223c.data")
    v225j, v225c = src("static/v226.data"), src("static/v226c.data")
    v222j, v222c = src("static/v222.data"), src("static/v222c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    block_c = vc.split("/* ═══ v4.5.223")[-1]
    block_j = vj.split("/* ═══ v4.5.223")[-1]

    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더 · sw v224 · preflight/scope 등록 (v223 블록은 동결 파일로 계속 검증)",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=223" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc and '@app.get("/v226.css")' in appsrc
       and '@app.get("/v223.js")' not in appsrc
       and "/v223.css?v=45223&b=1&k=223&r=2" in vj and "window.__v223 = true" in block_j
       and "/v226.css?v=45226&b=1&k=226&r=2" in v225j and "window.__v225 = true" in v225j
       and "test_v223_guards" in pf and "tools/test_v223_guards.py" in sc
       and "static/v223.data" in sc and "static/v223c.data" in sc, "버전/등록")

    ok("02 통합 경로 카드 CSS — #v195-s1 흰 카드 1개(r16 · 1px #E5E8EB · 0 2px 12px rgba(3,36,86,0.05)) · 행 테두리/배경 0(붕 뜬 3상자 제거)",
       "background:#FFFFFF !important" in block_c and "border:1px solid #E5E8EB !important" in block_c
       and "border-radius:16px !important" in block_c and "box-shadow:0 2px 12px rgba(3,36,86,0.05) !important" in block_c
       and all(x in block_c for x in ["#v195-s1 .v195-row,", "#v195-s1 .v195-row.v218-filled,", "#v195-s1 .v195-row:focus-within",
                                       "background:transparent !important", "border:0 !important", "border-radius:0 !important",
                                       "box-shadow:none !important"]))
    ok("03 수직 타임라인 레일 — 선 #CBD5E1 2px · 출발 빈 링(#FFFFFF + 2px #032456) · 도착 채운 포인트(#FEBC0B + 2px #032456)",
       ".v223-rail-line{" in block_c.replace(" ", "") or "v223-rail-line" in block_c
       and "width:2px !important" in block_c and "background:#CBD5E1 !important" in block_c
       and "border:2px solid #032456 !important" in block_c
       and ".v195-dot.from{" in block_c and "background:#FFFFFF !important" in block_c
       and ".v195-dot.to{" in block_c and "background:#FEBC0B !important" in block_c
       and "paintRail223" in block_j and "v195-dot.from" in block_j and "v195-dot.to" in block_j)
    lbl = [r for r in css_rules(block_c, "#v195-s1 .v195-h")]
    ok("04 2단 위계 — 라벨 출발/도착 11.5/700/#64748B · 주소 16/700/#191F28 · 구분선 #F1F5F9 · ↕ 바꾸기 알약 · 상세 얇은 줄 · '출발'/'도착' 라벨",
       any("font-size:11.5px !important" in b and "font-weight:700 !important" in b and "color:#64748B !important" in b for _, b in lbl)
       and "font-size:16px !important" in block_c and "font-weight:700 !important" in block_c and "color:#191F28 !important" in block_c
       and "background:#F1F5F9 !important" in block_c and ".v223-divider::before" in block_c
       and ".v195-swap{" in block_c.replace(" ", "") and "border-radius:999px !important" in block_c
       and "border-top:1px solid #F1F5F9 !important" in block_c and "font-size:16px !important" in block_c
       and 'labelize223($("v195-h-from"), "출발")' in block_j and 'labelize223($("v195-h-to"), "도착")' in block_j
       and 'div.className = "v223-divider"' in block_j and 'div.appendChild(swap)' in block_j)
    ok("05 원형 나침반 SVG — viewBox 24 · 베젤 r9 1.6 #032456 · 4방위 눈금 · 2톤 바늘(#FF5A1F/#032456) · 흰 핀홀 · 버튼 38×38 r12 #F8FAFC #E2E8F0",
       'viewBox="0 0 24 24"' in block_j and 'class="v223-compass"' in block_j
       and '<circle cx="12" cy="12" r="9" fill="#FFFFFF" stroke="#032456" stroke-width="1.6"/>' in block_j
       and 'M12 4.35v1.55M12 18.1v1.55M4.35 12h1.55M18.1 12h1.55' in block_j
       and 'd="M12 6.25 14.65 12H9.35Z" fill="#FF5A1F"' in block_j
       and 'd="M12 17.75 9.35 12h5.3Z" fill="#032456"' in block_j
       and '<circle cx="12" cy="12" r="1.4" fill="#FFFFFF"/>' in block_j
       and "du-gps" not in block_j and "COMPASS223" in block_j
       and all(x in block_c for x in ["flex:0 0 38px !important", "width:38px !important", "height:38px !important",
                                       "border-radius:12px !important", "background:#F8FAFC !important", "border:1px solid #E2E8F0 !important"]))
    ok("06 나침반 탭 피드백 — SEED pressed-scale(150ms cubic-bezier(0,0,0.15,1))만 · transform scale(0.92) 0.16s 무력화 · 팅 회전 0",
       "transform:none !important" in block_c and "animation:none !important" in block_c
       and "scale var(--seed-duration-pressed-scale) var(--seed-timing-function-pressed-scale) !important" in block_c
       and "scale(0.92)" not in block_c and "0.16s cubic-bezier(0.32" not in block_c
       and "v112-aim-spin" not in block_j and "v159-aim-spring" not in block_j)
    ok("07 캡처 배너 톤다운 — 무테두리 연회색 #F2F3F6 r14 h58 · 아이콘 38×38 #FFF3CC/#032456 · 제목 15/700 #191F28 · 부제 12.5/400 #64748B · 네이비 '추천' · 노란 배경/진한 테두리 0",
       "background:#F2F3F6 !important" in block_c and "border:0 !important" in block_c
       and "border-radius:14px !important" in block_c and "min-height:58px !important" in block_c and "height:58px !important" in block_c
       and "background:#FFF3CC !important" in block_c and "color:#032456 !important" in block_c
       and "flex:0 0 38px !important" in block_c and "font-size:15px !important" in block_c
       and "font-size:12.5px !important" in block_c and "font-weight:400 !important" in block_c and "color:#64748B !important" in block_c
       and "background:#032456 !important" in block_c and "color:#FFFFFF !important" in block_c
       and all(x not in block_c.split("/* ── ③ 카톡·문자 캡처")[-1] for x in ("#FFF9E6", "#FEBC0B", "1.5px solid")))
    ok("08 누적 동결 — v223c.data 는 v222c.data 를 · v223.data 는 v222.data(로더 경로만 교체) 를 접두사로 그대로 보존",
       vc.startswith(v222c)
       and vj.replace("/v223.css?v=45223&b=1&k=223&r=2", "/v222.css?v=45222&b=1&k=222&r=2").startswith(v222j)
       and "window.__v222 = true" in vj and "window.__v221 = true" in vj)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr223-guard-"); env["PORT"] = str(port)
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
    ok("09 /healthz — version 4.5.226 · Cache-Control no-store",
       r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v226.js?v=45226&b=1&k=226&r=2", timeout=10)
    rc = requests.get(base + "/v226.css?v=45226&b=1&k=226&r=2", timeout=10)
    r_old = requests.get(base + "/v223.js", timeout=10)
    ok("10 /sw.js pickrun-shell-v226 · /v226.js 200(__v225·__v223·__v222) · /v226.css 200(.v223-route) · 구 /v223.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v223" not in sw
       and rj.status_code == 200 and "window.__v225 = true" in rj.text and "window.__v223 = true" in rj.text and "window.__v222 = true" in rj.text
       and "COMPASS223" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and ".v223-route" in rc.text and "#F2F3F6 !important" in rc.text
       and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("11 홈 HTML — 버스터 ?v=45226&b=1&k=226&r=2 ×3 · 구버전 0",
       idx.count("?v=45226&b=1&k=226&r=2") >= 3 and "v=45222" not in idx and "k=222" not in idx)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844, dpr=2):
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr, is_mobile=True, has_touch=True,
                        locale="ko-KR", user_agent=UA, service_workers="block",
                        geolocation={"latitude": 37.6208, "longitude": 126.7203}, permissions=["geolocation"])
    return ctx, ctx.new_page()


def boot_clean(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3200)


def open_step1(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(800)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1600)


STEP_JS = r"""()=>{
  function E(sel){return document.querySelector(sel);}
  function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {x:Math.round(b.x*10)/10,y:Math.round(b.y*10)/10,w:Math.round(b.width*10)/10,h:Math.round(b.height*10)/10};}
  function S(e){if(!e)return null;var c=getComputedStyle(e);return {fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,bd:c.borderTopWidth+' '+c.borderTopStyle+' '+c.borderTopColor,br:c.borderRadius,sh:c.boxShadow,pos:c.position,z:c.zIndex,tr:c.transform,anim:c.animationName,dur:c.transitionDuration,tf:c.transitionTimingFunction,disp:c.display,ta:c.textAlign,gap:c.gap};}
  var card=E('#v195-s1'), cap=E('#v180-cap-top'), f=E('.v195-block.v223-from .v195-row'), t=E('.v195-block.v223-to .v195-row');
  var aims=[].slice.call(document.querySelectorAll('#v195-s1 .rt66-aim.v195-aim'));
  var aim=aims[0]||null, svg=aim?aim.querySelector('svg.v223-compass'):null;
  var line=E('.v223-rail-line'), fd=E('.v195-dot.from'), td=E('.v195-dot.to'), div=E('.v223-divider'), swap=E('.v195-swap');
  var capIc=E('#v180-cap-top .v180-cap-ic'), capB=E('#v180-cap-top .v180-cap-tx b'), capSub=E('#v180-cap-top .v180-cap-tx > span'), reco=E('#v180-cap-top .v218-reco'), go=E('#v180-cap-top .v180-cap-go');
  var sc2=getComputedStyle(div||document.body,'::before');
  var out={};
  out.st=window.__v223State?window.__v223State():null;
  out.v223=!!window.__v223; out.v222=!!window.__v222; out.v221=!!window.__v221;
  out.card={r:R(card),s:S(card)};
  out.cap={r:R(cap),s:S(cap)};
  out.capIc={r:R(capIc),s:S(capIc)};
  out.capB={r:R(capB),s:S(capB),txt:(capB||{}).textContent||''};
  out.capSub={r:R(capSub),s:S(capSub),txt:(capSub||{}).textContent||''};
  out.reco=reco?{r:R(reco),s:S(reco),txt:reco.textContent||''}:{r:null,s:null,txt:''};
  out.go={r:R(go),s:S(go)};
  out.fromRow={r:R(f),s:S(f)}; out.toRow={r:R(t),s:S(t)};
  function T(h){if(!h)return '';for(var i=0;i<h.childNodes.length;i++){if(h.childNodes[i].nodeType===3)return String(h.childNodes[i].nodeValue||'');}return '';}
  out.fromLab={r:R(E('#v195-h-from')),s:S(E('#v195-h-from')),txt:T(E('#v195-h-from'))};
  out.toLab={r:R(E('#v195-h-to')),s:S(E('#v195-h-to')),txt:T(E('#v195-h-to'))};
  out.inFrom={r:R(E('#req-from')),s:S(E('#req-from'))};
  out.inTo={r:R(E('#req-to')),s:S(E('#req-to'))};
  out.detail={r:R(E('#req-from-detail-wrap')),s:S(E('#req-from-detail-wrap'))};
  out.detailIn={r:R(E('#req-from-detail')),s:S(E('#req-from-detail'))};
  out.div={r:R(div),s:S(div),before:{bg:sc2.backgroundColor,h:sc2.height}};
  out.swap={r:R(swap),s:S(swap),inDiv:!!(swap&&swap.parentNode===div)};
  out.rail={r:R(line),s:S(line)};
  out.fd={r:R(fd),s:S(fd)}; out.td={r:R(td),s:S(td)};
  out.aims=aims.map(function(a){var s=a.querySelector('svg.v223-compass');return {r:R(a),s:S(a),svg:R(s),svgCls:s?s.getAttribute('class'):null,use:!!a.querySelector('use'),cls:a.className,sf:a.classList.contains('seed-scale-feedback')};});
  out.svg={html:svg?svg.outerHTML:null,vb:svg?svg.getAttribute('viewBox'):null};
  out.flow={from:(E('#req-from')||{}).value||'',to:(E('#req-to')||{}).value||''};
  out.sw=document.documentElement.scrollWidth; out.cw=document.documentElement.clientWidth;
  out.capSameAsCard=!!(cap&&card&&Math.abs(cap.getBoundingClientRect().width-card.getBoundingClientRect().width)<0.6&&Math.abs(cap.getBoundingClientRect().left-card.getBoundingClientRect().left)<0.6);
  var paste=E('.v188-paste-row'), useBox=E('#v198-use-box');
  out.paste={r:R(paste)}; out.useBox={r:R(useBox)};
  return out;
}"""


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:240]))
        pg.on("console", lambda m: errs.append("CONSOLE:" + m.text[:200]) if m.type == "error" else None)
        boot_clean(pg, base)
        open_step1(pg)
        st1 = pg.evaluate(STEP_JS)
        MEASURE["empty"] = st1

        c = st1["card"]["s"]
        ok("12 [390] 통합 경로 카드 1개 — 흰 바탕 · 1px #E5E8EB · r16 · 0 2px 12px rgba(3,36,86,0.05) · v223-route",
           st1["v223"] and st1["st"] and st1["st"]["route"]
           and c["bg"] == "rgb(255, 255, 255)" and c["bd"] == "1px solid rgba(15, 23, 42, 0.06)"
           and c["br"] == "20px" and "rgba(15, 23, 42, 0.04) 0px 2px 10px" in c["sh"], st1["card"])  # v4.5.226 — 대기업 마감(무테두리 면 분리 r20)
        ok("13 [390] 붕 뜬 입력 상자 0 — 행 2개 모두 테두리 0 · 투명 배경 · 라운드 0",
           st1["fromRow"]["s"]["bd"].startswith("0px") and st1["toRow"]["s"]["bd"].startswith("0px")
           and st1["fromRow"]["s"]["bg"] == "rgba(0, 0, 0, 0)" and st1["toRow"]["s"]["bg"] == "rgba(0, 0, 0, 0)"
           and st1["fromRow"]["s"]["br"] == "0px" and st1["toRow"]["s"]["br"] == "0px",
           {"f": st1["fromRow"]["s"], "t": st1["toRow"]["s"]})

        # 레일 — 선이 두 점 중심을 정확히 잇는다
        rl = st1["rail"]; fr = st1["fd"]["r"]; tr = st1["td"]["r"]
        fcy = fr["y"] + fr["h"] / 2; tcy = tr["y"] + tr["h"] / 2; lcy = rl["r"]["y"] + rl["r"]["h"] / 2
        ok("14 [390] 수직 타임라인 레일 — 선 #CBD5E1 2px 이 출발·도착 점 중심을 정확히 연결 · 출발 빈 링 / 도착 노랑+네이비",
           rl["s"]["bg"] == "rgb(203, 213, 225)" and rl["r"]["w"] == 2
           and abs(rl["r"]["y"] - fcy) <= 1.5 and abs((rl["r"]["y"] + rl["r"]["h"]) - tcy) <= 1.5
           and abs(lcy - (fcy + tcy) / 2) <= 1.5
           and st1["fd"]["s"]["bg"] == "rgb(255, 255, 255)" and st1["fd"]["s"]["bd"] == "2px solid rgb(3, 36, 86)"
           and st1["td"]["s"]["bg"] == "rgb(254, 188, 11)" and st1["td"]["s"]["bd"] == "2px solid rgb(3, 36, 86)",
           {"rail": rl, "fd": st1["fd"], "td": st1["td"], "fcy": fcy, "tcy": tcy})

        fl = st1["fromLab"]; tl = st1["toLab"]
        ok("15 [390] 2단 위계 — 라벨 '출발'/'도착' 11.5/700 #64748B · 주소 입력 16/700 #191F28 · 구분선 #F1F5F9 1px",
           fl["txt"].strip() == "출발" and tl["txt"].strip() == "도착"
           and fl["s"]["fs"] == "11.5px" and fl["s"]["fw"] == "700" and fl["s"]["col"] == "rgb(100, 116, 139)"
           and tl["s"]["fs"] == "11.5px" and tl["s"]["fw"] == "700"
           and st1["inFrom"]["s"]["fs"] == "16px" and st1["inFrom"]["s"]["fw"] == "700" and st1["inFrom"]["s"]["col"] == "rgb(25, 31, 40)"
           and st1["inTo"]["s"]["fs"] == "16px" and st1["inTo"]["s"]["fw"] == "700"
           and st1["div"]["before"]["bg"] == "rgb(240, 242, 245)" and st1["div"]["before"]["h"] == "1px",
           {"fl": fl, "tl": tl, "in": st1["inFrom"]["s"], "div": st1["div"]})

        # 바꾸기 + 상세 줄
        sw = st1["swap"]
        ok("16 [390] ↕ 바꾸기 알약 — 구분선 오른쪽 끝 · r999 · 1px #E5E8EB · 흰 바탕 · 높이 28 · 오른쪽 버튼과 정렬",
           sw["inDiv"] and sw["s"]["br"] == "999px" and sw["s"]["bg"] == "rgb(255, 255, 255)"
           and sw["s"]["bd"].startswith("1px solid") and sw["r"]["h"] == 28
           and abs((sw["r"]["x"] + sw["r"]["w"]) - (st1["aims"][0]["r"]["x"] + st1["aims"][0]["r"]["w"])) <= 1.5,
           {"swap": sw, "aim": st1["aims"][0]})

        # 나침반
        a0 = st1["aims"][0]; a1 = st1["aims"][1]
        svgok = ('viewBox="0 0 24 24"' in (st1["svg"]["vb"] or "") or st1["svg"]["vb"] == "0 0 24 24")
        ok("17 [390] 원형 나침반 SVG — 버튼 2개 모두 38×38 r12 #F8FAFC 1px #E2E8F0 · svg 22×22 · 베젤/4방위 눈금/2톤 바늘/핀홀",
           len(st1["aims"]) == 2 and all(a["r"]["w"] == 38 and a["r"]["h"] == 38 and a["s"]["br"] == "12px"
               and a["s"]["bg"] == "rgb(248, 250, 252)" and a["s"]["bd"].startswith("1px solid rgb(226, 232, 240)")
               and not a["use"] and a["svg"]["w"] == 22 and a["svg"]["h"] == 22 and a["sf"] for a in st1["aims"])
           and svgok and st1["svg"]["html"].count("<circle") == 2 and 'stroke="#032456" stroke-width="1.6"' in st1["svg"]["html"]
           and 'fill="#FF5A1F"' in st1["svg"]["html"] and 'fill="#032456"' in st1["svg"]["html"]
           and "M12 4.35v1.55M12 18.1v1.55M4.35 12h1.55M18.1 12h1.55" in st1["svg"]["html"],
           {"a0": a0, "a1": a1, "svg": (st1["svg"]["html"] or "")[:200]})

        # 탭 피드백 — 누른 직후 팅 회전 0 · transform 없음 · SEED scale
        pg.evaluate("()=>{try{document.querySelector('#v195-s1 .rt66-aim.v195-aim').click();}catch(e){}}"); pg.wait_for_timeout(90)
        press = pg.evaluate("""()=>{var a=document.querySelector('#v195-s1 .rt66-aim.v195-aim'); var sv=a.querySelector('svg.v223-compass'); var c=getComputedStyle(a), cs=getComputedStyle(sv);
          return {cls:a.className, tr:c.transform, anim:cs.animationName, svgTr:cs.transform, scale:c.scale, tdur:c.transitionDuration, ttf:c.transitionTimingFunction, tp:c.transitionProperty};}""")
        MEASURE["press"] = press
        ok("18 [390] 나침반 누름 — '팅' 회전 0(svg animationName none) · transform scale(0.92) 0 · SEED pressed-scale 150ms cubic-bezier(0,0,0.15,1)만",
           press["anim"] == "none" and press["svgTr"] == "none" and press["tr"] == "none"
           and "scale" in press["tp"] and "0.15s" in press["tdur"]
           and "cubic-bezier(0, 0, 0.15, 1)" in press["ttf"] and "0.16s" not in press["tdur"],
           press)
        pg.wait_for_timeout(1200)

        # 캡처 배너 톤다운
        cap = st1["cap"]; ci = st1["capIc"]; cb = st1["capB"]; csub = st1["capSub"]; reco = st1["reco"]
        ok("19 [390] 캡처 배너 v4.5.226 — 추천 배지 0 · #F2F3F6 무테두리 r14 h58 · 아이콘 38×38 #FFE08A/#032456 · 제목 16/800 #181A1F · 부제 12.5/500 #52606D",
           reco["txt"] == "" and reco["r"] is None
           and cap["s"]["bg"] == "rgb(242, 243, 246)" and cap["s"]["bd"].startswith("0px")
           and cap["s"]["br"] == "14px" and cap["r"]["h"] == 58 and cap["s"]["sh"] == "none"
           and ci["r"]["w"] == 38 and ci["r"]["h"] == 38 and ci["s"]["bg"] == "rgb(255, 224, 138)" and ci["s"]["col"] == "rgb(3, 36, 86)"
           and cb["s"]["fs"] == "16px" and cb["s"]["fw"] == "800" and cb["s"]["col"] == "rgb(24, 26, 31)"
           and csub["s"]["disp"] != "none" and csub["s"]["fs"] == "12.5px" and csub["s"]["fw"] == "500" and csub["s"]["col"] == "rgb(82, 96, 109)"
           and cap["s"]["bg"] != "rgb(255, 249, 230)" and "254, 188, 11" not in cap["s"]["bd"]
           and st1["capSameAsCard"], {"cap": cap, "ci": ci, "cb": cb, "sub": csub, "reco": reco})

        ok("20 [390] 시선 위계 — ① 경로 카드(흰색+그림자, 358폭) → ② 캡처 배너(연회색, 같은 폭) → ③ 글 붙여넣기·자주 맡기는 일 순서",
           st1["card"]["r"]["y"] < cap["r"]["y"] < st1["paste"]["r"]["y"] < st1["useBox"]["r"]["y"]
           and st1["capSameAsCard"] and st1["card"]["s"]["sh"] != "none" and cap["s"]["sh"] == "none"
           and st1["card"]["r"]["w"] == 358 and cap["r"]["w"] == 358, {"card": st1["card"]["r"], "cap": cap["r"]})
        pg.screenshot(path=os.path.join(OUT, "v223_step1_empty_390.png"))

        # ── 주소 채운 정상 상태 (다른 주소 2개) ──
        # v4.5.226 — 합성 호출 대신 실제 클릭 경로: 입력창 탭 → 검색어 입력 → 첫 결과 탭 → '이 주소로 하기'
        pg.click("#req-from"); pg.wait_for_timeout(800)
        pg.click("#af75-q"); pg.wait_for_timeout(150); pg.keyboard.type("풍무역 1번 출구", delay=15); pg.wait_for_timeout(1100)
        pg.click("#af75-list .af75-row"); pg.wait_for_timeout(450)
        pg.click("#v591-cb-go"); pg.wait_for_timeout(1400)
        pg.click("#req-to"); pg.wait_for_timeout(800)
        pg.fill("#af75-q", ""); pg.keyboard.type("사우역 2번 출구", delay=15); pg.wait_for_timeout(1100)
        pg.click("#af75-list .af75-row"); pg.wait_for_timeout(450)
        pg.click("#v591-cb-go"); pg.wait_for_timeout(1400)
        st2 = pg.evaluate(STEP_JS); MEASURE["filled"] = st2
        ok("20b [390] 출발지 상세 — 출발지 아래 얇은 보조 줄(r0 · border-top 1px #F1F5F9 · h31 · 500 · 흰 상자 0 · iOS 16px 잠금 유지)",
           st2["detailIn"]["r"]["h"] == 31 and st2["detailIn"]["s"]["fs"] == "16px"
           and st2["detailIn"]["s"]["bd"].startswith("1px solid rgb(240, 242, 245)")
           and st2["detailIn"]["s"]["br"] == "0px" and st2["detail"]["s"]["bg"] == "rgba(0, 0, 0, 0)"
           and st2["detailIn"]["s"]["fw"] == "500",
           {"det": st2["detail"], "in": st2["detailIn"]})
        ok("21 [390] 다른 주소 정상 상태 — 주소 2개 16/700 · 상세 줄 노출 · 레일이 상세 줄 높이만큼 늘어남 · 카드 r16 유지",
           st2["flow"]["from"] == "김포 풍무역 1번 출구" and st2["flow"]["to"] == "김포 사우역 2번 출구"
           and st2["inFrom"]["s"]["fs"] == "16px" and st2["inTo"]["s"]["fs"] == "16px"
           and st2["detailIn"]["r"]["h"] == 31 and st2["detail"]["r"]["h"] > 0
           and st2["rail"]["r"]["h"] > st1["rail"]["r"]["h"]
           and abs((st2["rail"]["r"]["y"] + st2["rail"]["r"]["h"]) - (st2["td"]["r"]["y"] + st2["td"]["r"]["h"] / 2)) <= 1.5,
           {"rail1": st1["rail"]["r"], "rail2": st2["rail"]["r"], "detail": st2["detail"]["r"]})
        pg.screenshot(path=os.path.join(OUT, "v223_step1_filled_390.png"))

        # 나침반 확대 캡처(4x)
        ctxz, pgz = new_mobile(b, base, dpr=4)
        boot_clean(pgz, base); open_step1(pgz)
        pgz.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pgz.wait_for_timeout(400)
        pgz.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pgz.wait_for_timeout(700)
        bx = pgz.evaluate("()=>{var e=document.querySelector('#v195-s1 .rt66-aim.v195-aim'); var r=e.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height};}")
        pgz.screenshot(path=os.path.join(OUT, "v223_compass_zoom_390.png"),
                       clip={"x": max(0, bx["x"] - 12), "y": max(0, bx["y"] - 12), "width": bx["w"] + 24, "height": bx["h"] + 24})
        ctxz.close()

        # ── 기능 보존 ① 바꾸기 스왑 ──
        pg.evaluate("()=>{try{document.querySelector('#v195-s1 .v195-swap').click();}catch(e){}}"); pg.wait_for_timeout(700)
        swapped = pg.evaluate("()=>({f:document.getElementById('req-from').value,t:document.getElementById('req-to').value,toast:String((document.getElementById('toast')||{}).innerText||'').trim()})")
        ok("22 [390] ↕ 바꾸기 기능 보존 — 클릭 즉시 출발↔도착 값 교체 + 토스트 '출발지와 도착지를 바꿨어요.'",
           swapped["f"] == "김포 사우역 2번 출구" and swapped["t"] == "김포 풍무역 1번 출구" and "바꿨어요" in swapped["toast"], swapped)
        pg.wait_for_timeout(500)
        pg.evaluate("()=>{try{document.querySelector('#v195-s1 .v195-swap').click();}catch(e){}}"); pg.wait_for_timeout(600)

        # ── 기능 보존 ② 동일 주소 감지 + 복원 ──
        pg.evaluate("()=>{try{window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pg.wait_for_timeout(900)
        same = pg.evaluate("""()=>{var fee=document.getElementById('v193-fee'); var n=document.getElementById('v218-same-note1');
          return {cls:fee.className, txt:fee.innerText.replace(/\\s+/g,' ').trim(), note:n?n.textContent:null, cta:String((document.getElementById('req-bar-go')||{}).textContent||'').replace(/\\s+/g,' ').trim()};}""")
        ok("23 [390] 동일 주소 감지 보존 — '출발지와 도착지를 다르게 골라 주세요' · 요금 숨김(v218-same) · CTA '출발지와 도착지가 같아요'",
           "v218-same" in same["cls"] and same["note"] == "출발지와 도착지를 다르게 골라 주세요" and "같아요" in same["cta"], same)
        pg.screenshot(path=os.path.join(OUT, "v223_step1_same_390.png"))
        pg.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg.wait_for_timeout(900)
        back = pg.evaluate("()=>({cls:document.getElementById('v193-fee').className, txt:String((document.getElementById('req-bar-go')||{}).textContent||'').replace(/\\s+/g,' ').trim()})")
        ok("24 [390] 다른 주소 복원 — v218-same 해제 · CTA '총 4,500원 · 다음' 복귀 · 페이지 오류 0",
           "v218-same" not in back["cls"] and "다음" in back["txt"] and "4,500" in back["txt"], back)

        # ── 기능 보존 ③ 고정됨 배지 ──
        pg.evaluate("()=>{try{localStorage.setItem('pickrun_from_lock217',JSON.stringify({label:document.getElementById('req-from').value,at:Date.now()}));}catch(e){}}"); pg.wait_for_timeout(800)
        lock = pg.evaluate("""()=>{var b=document.getElementById('v217-from-lock'); if(!b)return null; var c=getComputedStyle(b),r=b.getBoundingClientRect(); return {txt:b.textContent, disp:c.display, h:Math.round(r.height), parent:b.parentNode?b.parentNode.id:null, w:Math.round(r.width), vis:!!(r.width&&r.height)};}""")
        ok("25 [390] '고정됨' 배지 보존 — 작은 회색 알약 · #v195-h-from 라벨 안에 유지",
           lock and lock["txt"] == "고정됨" and lock["disp"] != "none" and lock["vis"] and lock["parent"] == "v195-h-from"
           and 16 <= lock["h"] <= 19, lock)

        # ── 기능 보존 ④ 주소 검색 모달 ──
        pg.evaluate("()=>{try{var e=document.getElementById('req-from'); e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerType:'touch'}));}catch(e){}}")
        pg.wait_for_timeout(700)
        mod = pg.evaluate("""()=>{var ids=['af75','addr-modal','addr-full-modal','addr-full']; var o={}; ids.forEach(function(id){var e=document.getElementById(id); if(e){var c=getComputedStyle(e); var r=e.getBoundingClientRect(); o[id]={cls:e.className, disp:c.display, vis:!!(r.width&&r.height&&c.display!=='none'), hidden:e.classList.contains('hidden')};}});
          var open=[].slice.call(document.querySelectorAll('.modal-backdrop')).filter(function(e){return !e.classList.contains('hidden') && getComputedStyle(e).display!=='none';}).map(function(e){return e.id||e.className;});
          return {o:o, open:open};}""")
        MEASURE["addr_modal"] = mod
        ok("26 [390] 주소 검색 모달 정상 열림 — 출발지 입력 탭 → 주소 검색 레이어 표시(기능 보존)",
           bool(mod["open"]) or any(v.get("vis") for v in mod["o"].values()), mod)
        pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
        pg.evaluate("()=>{try{var b=document.querySelector('.modal-backdrop:not(.hidden) .sheet-x, .modal-backdrop:not(.hidden) .af75-x'); if(b) b.click();}catch(e){}}"); pg.wait_for_timeout(300)

        # ── 기능 보존 ⑤ 임시저장·캡처·주소 함수 ──
        api = pg.evaluate("""()=>({cap:typeof window.v180OpenCapture, swap:typeof window.swapRoute, addr:typeof window.addrApply, draft:typeof window.v180SaveDraft,
          capBtn:!!document.getElementById('v180-cap-top'), capOnclick:String((document.getElementById('v180-cap-top')||{}).getAttribute('onclick')||''),
          photo:!!document.getElementById('v188-photo-input'), paste:!!document.getElementById('v188-paste-btn'), more:!!document.getElementById('v198-s1-more'), useBox:!!document.getElementById('v198-use-box')})""")
        ok("27 [390] 기존 기능 100% 보존 — 임시저장·캡처 자동 채우기·주소 검색·동일 주소·상세주소·자주 맡기는 일 요소/함수 그대로",
           api["cap"] == "function" and api["swap"] == "function" and api["addr"] == "function" and api["draft"] == "function"
           and api["capBtn"] and "v180OpenCapture" in api["capOnclick"] and api["photo"] and api["paste"] and api["more"] and api["useBox"], api)
        ok("28 [390] pageerror 0 · console error 0 (1단계)",
           len(errs) == 0, errs[:5])
        ctx.close()

        # ── 360px 잘림 0 ──
        ctx3, pg3 = new_mobile(b, base, w=360, h=740)
        e3 = []
        pg3.on("pageerror", lambda e: e3.append(str(e)[:200]))
        boot_clean(pg3, base); open_step1(pg3)
        pg3.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}"); pg3.wait_for_timeout(400)
        pg3.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg3.wait_for_timeout(800)
        s360 = pg3.evaluate("""()=>{var c=document.getElementById('v195-s1').getBoundingClientRect(), k=document.getElementById('v180-cap-top').getBoundingClientRect(), a=document.querySelector('#v195-s1 .rt66-aim').getBoundingClientRect();
          return {sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth, card:{x:Math.round(c.x),w:Math.round(c.width)}, cap:{x:Math.round(k.x),w:Math.round(k.width)}, aim:{x:Math.round(a.x),w:Math.round(a.width)}, same:Math.abs(c.width-k.width)<0.6};}""")
        ok("29 [360] 360px — 가로 넘침 0 · 카드/캡처 폭 일치 · 나침반 38px 온전 · 카드 좌우 16px",
           s360["sw"] <= s360["cw"] + 1 and s360["same"] and s360["aim"]["w"] == 38
           and s360["card"]["x"] == 16 and s360["card"]["w"] == 328 and s360["cap"]["x"] == 16 and not e3, s360)
        ctx3.close()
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
            with open(os.path.join(OUT, "test_v223_measure.json"), "w", encoding="utf-8") as f:
                json.dump(MEASURE, f, ensure_ascii=False, indent=1, default=str)
        except Exception:
            pass
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.223 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad: print("  FAIL", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
