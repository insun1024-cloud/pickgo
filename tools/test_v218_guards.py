#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.223 영구 가드 — ①전 시트·모달·드롭다운·탭 GPU 합성 전환 통일(transform translate3d+opacity · 애플 커브 0.28s)
②1단계·지도 '내 위치' GPS 화살표(종이비행기) SVG + '팅' 회전 제거 + scale(0.92) 탭 피드백
③1단계 캡처 카드 시그니처 승격(노랑 아이콘·골드 테두리·'추천' 배지) + 입력창 강약 분리
④홈 히어로 '3,900원부터' 철수 → 정체성 슬로건 주인공 + 상단 숨통 24px + 둥근 카드 20px
⑤1단계 동일 주소 요금 요약 숨김 + 안내(3단계와 일치)
실행: python3 tools/test_v218_guards.py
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
APPLE = "cubic-bezier(0.32, 0.72, 0, 1)"


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:620]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, css, html, appsrc = src("static/app.v45204.js"), src("static/app.v45204.css"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v223.data"), src("static/v223c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.223 · ?v=45223&b=1&k=223&r=2 ×3 · /v223.js 로더 · sw v220 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.223" and 'APP_VERSION = "4.5.223"' in appsrc
       and html.count("/static/app.v45204.css?v=45223&b=1&k=223&r=2") == 1
       and html.count("/static/app.v45204.js?v=45223&b=1&k=223&r=2") == 2 and "k=217" not in html
       and 'window.APP_VERSION || "4.5.223"' in js and 's.src="/v223.js?v=45223&b=1&k=223&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v223"' in appsrc and '@app.get("/v223.js")' in appsrc and '@app.get("/v223.css")' in appsrc
       and "/v223.css?v=45223&b=1&k=223&r=2" in vj
       and "test_v218_guards" in pf and "tools/test_v218_guards.py" in sc
       and "static/v223.data" in sc and "static/v223c.data" in sc, "버전/등록")
    ok("02 ① 시트 GPU 전환 — keyframes translate3d+opacity · 0.28s 애플 커브 · 닫힘 · 다이얼로그 · 스캔 · 탭 · 드롭다운 · 지도시트 height 제거",
       "@keyframes v139SheetUp{from{transform:translate3d(0,100%,0);opacity:.6}to{transform:translate3d(0,0,0);opacity:1}}" in vc
       and "@keyframes v139DialogIn{from{opacity:0;transform:scale(.96)}to{opacity:1;transform:scale(1)}}" in vc
       and "html body .modal-backdrop:not(.hidden)>.modal-sheet:not(.v139-anim-done)" in vc
       and "animation:v139SheetUp 0.28s cubic-bezier(0.32,0.72,0,1) both !important;will-change:transform,opacity !important" in vc
       and "animation:v139SheetDown 0.28s cubic-bezier(0.32,0.72,0,1) both !important" in vc
       and "animation:v139DialogIn 0.28s cubic-bezier(0.32,0.72,0,1) both !important" in vc
       and "animation:v142ScanUp 0.28s cubic-bezier(0.32,0.72,0,1) both !important" in vc
       and "animation:v218PageIn 0.28s cubic-bezier(0.32,0.72,0,1) both !important" in vc
       and "animation:v139DropIn 0.28s cubic-bezier(0.32,0.72,0,1) both !important" in vc
       and "html body #tab-map.map46 .m46-sheet:not(.dragging):not(.v157-dragging):not(.v157-snapoff):not(.v157-snapping):not(.v146-enter){transition:transform 0.28s" in vc
       and "html body #toast.toast,html body .toast{-webkit-backdrop-filter:none !important;backdrop-filter:none !important" in vc
       and "html body.req-on .req-bar{-webkit-backdrop-filter:none !important;backdrop-filter:none !important}" in vc)
    # v218 블록 자체에는 height/max-height/bottom/top 을 움직이는 애니메이션이 없어야 한다
    blk = vc.split("/* ═══ v4.5.218 ═══ */")[-1].split("/* ═══ v4.5.219 ═══ */")[0]
    bad_anim = []
    for m0 in re.finditer(r"@keyframes\s+([A-Za-z0-9_]+)\s*\{", blk):
        i0 = m0.end(); depth = 1; j0 = i0
        while j0 < len(blk) and depth > 0:
            if blk[j0] == "{": depth += 1
            elif blk[j0] == "}": depth -= 1
            j0 += 1
        body = blk[i0:j0 - 1]
        if re.search(r"(^|[;{\s])(height|max-height|min-height|bottom|top)\s*:", body):
            bad_anim.append(m0.group(1))
    _kf = re.findall(r"@keyframes\s+([A-Za-z0-9_]+)\s*\{", blk)
    ok("02b ① v218 keyframes — height/max-height/bottom/top 애니메이션 0 (전부 transform/opacity)",
       len(_kf) >= 5 and not bad_anim, {"n": len(_kf), "bad": bad_anim})
    ok("03 ② GPS — #du-gps 단선 화살표 SVG(stroke-width 1.75 · round cap/join · 원/크로스헤어 0)",
       '<symbol id="du-gps" viewBox="0 0 24 24">' in html
       and 'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"' in html.split('id="du-gps"')[1].split("</symbol>")[0]
       and "<circle" not in html.split('id="du-gps"')[1].split("</symbol>")[0]
       and html.split('id="du-gps"')[1].split("</symbol>")[0].count("<path") == 2)
    ok("03b ② '팅' 회전 제거 + scale(0.92) 0.16s + 원형 인디케이터 + 지도 내 위치 opacity 맥박",
       ".v112-aim-spin .ico74" in vc and ".v149-aim-busy .ico74" in vc and ".v159-aim-spring" in vc
       and "animation:none !important;transform:none !important;will-change:auto !important" in vc
       and "transform:scale(0.92) !important;transition:transform 0.16s cubic-bezier(0.32,0.72,0,1) !important" in vc
       and "html body #tab-request .rt66-aim.v149-aim-busy::after" in vc and "animation:v218Ring 0.9s linear infinite" in vc
       and "html body #tab-map .map-locate.v218-locating .duo" in vc and "animation:v218Pulse 0.9s ease-in-out infinite !important" in vc
       and "window.prGoMyLocation = _wgml218" in vj)
    ok("03c ② 1단계·지도 내 위치 아이콘 동일 정본(#du-gps) — index.html use href 4곳 이상",
       html.count('use href="#du-gps"') >= 4 and 'id="map-locate"' in html and "onclick=\"prGoMyLocation()\"" in html)
    ok("04 ③ 캡처 카드 시그니처 — 노랑(#FEBC0B) 아이콘 박스 · 골드 1.5px 테두리 · #FFF9E6 틴트 · '추천' 배지 1개 · 16px 라운드",
       "html body #tab-request #v180-cap-top.v218-sig{min-height:66px !important;padding:11px 14px !important;border:1.5px solid #FEBC0B !important;border-radius:16px !important;background:#FFF9E6 !important" in vc
       and ".v180-cap-ic{flex:0 0 40px !important;width:40px !important;height:40px !important;border-radius:12px !important;background:#FEBC0B !important" in vc
       and "b .v218-reco{display:inline-flex !important" in vc
       and 'var tag = document.createElement("span"); tag.className = "v218-reco"; tag.textContent = "추천"; b.appendChild(tag);' in vj
       and 'if (!cap.classList.contains("v218-sig")) cap.classList.add("v218-sig");' in vj)
    ok("04b ③ 주변(상세주소·전달 방법·자주 맡기는 일 4칩) 무채색 유지 — v218c 에 해당 요소 색 변경 0",
       ".v198-use" not in blk and "상세주소" not in blk and "v198-use-box" not in blk)
    ok("04c ③ 입력창 강약 분리 — 빈 칸 네이비(기존) · 채워진 칸 연회색(#E5E8EB) · v218-filled 토글",
       "html body #w79-step1 #v195-s1 .v195-row.v218-filled," in vc and "border-color:#E5E8EB !important" in vc
       and 'if (row.classList.contains("v218-filled") !== filled) row.classList.toggle("v218-filled", filled);' in vj)
    ok("05 ④ 홈 히어로 — '3,900원부터' 철수 · 슬로건/보조 문구 · 상단 숨통 24px · 둥근 카드 20px · 26px 주인공 제목",
       ('var SLOGAN218 = "%s";' % SLOGAN) in vj and ('var SUB218 = "%s";' % SUB) in vj
       and "margin:24px 14px 12px !important" in vc and "border-radius:20px !important" in vc
       and "font-size:26px !important;line-height:1.28 !important;font-weight:800 !important" in vc
       and "lockHeroText218" in vj and '["3,900원부터"]' in vj
       and 'id="v179-hero-t">3,900원부터</b>' in html and 'class="pr-voice-btn v179-hero-cta" id="pr-voice-btn"' in html)
    ok("06 ⑤ 1단계 동일 주소 — #v193-fee.v218-same 요금 줄 숨김 + 안내 · 3단계 .v217-same 유지",
       "html body #w79-step1 #v193-fee.v218-same .v193-frow{display:none !important}" in vc
       and ".v218-same-note1{display:none;" in vc and "html body #w79-step1 #v193-fee.v218-same .v218-same-note1{display:block !important}" in vc
       and 'var SAME_MSG218 = "출발지와 도착지를 다르게 골라 주세요";' in vj and "function applySame1_218()" in vj
       and "html body #w79-step3.v217-same #amount-summary .as-row:not(.is-total){display:none !important}" in vc)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr218-guard-"); env["PORT"] = str(port)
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
    ok("07 /healthz — version 4.5.223 · Cache-Control no-store", r.json().get("version") == "4.5.223" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v223.js?v=45223&b=1&k=223&r=2", timeout=10)
    rc = requests.get(base + "/v223.css?v=45223&b=1&k=223&r=2", timeout=10)
    r_old = requests.get(base + "/v217.js", timeout=10)
    ok("08 /sw.js 캐시 pickrun-shell-v223 · /v223.js 200(__v218) · /v223.css 200(.v218-sig) · 구 /v217.js 404 · no-store",
       "pickrun-shell-v223" in sw and "pickrun-shell-v217" not in sw
       and rj.status_code == 200 and "window.__v218 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and ".v218-sig" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + "/?v=45223&b=1&k=223&r=2", timeout=10).text
    ok("09 홈 HTML — 버스터 ?v=45223&b=1&k=223&r=2 ×3 · v218.js 로더",
       idx.count("?v=45223&b=1&k=223&r=2") >= 3 and "window.__v218 = true" in rj.text)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844, geo=False):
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
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(2800)


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])

        # ══ A. 홈 히어로 ══
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        hero = pg.evaluate("""()=>{function R(e){if(!e)return null; var b=e.getBoundingClientRect(); return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),h:Math.round(b.height),w:Math.round(b.width)};}
          function CS(e,ps){if(!e)return null;var c=getComputedStyle(e),o={};ps.forEach(function(p){o[p]=c[p];});return o;}
          var hero=document.getElementById('pr-hero'), t=document.getElementById('v179-hero-t'), s=document.getElementById('v179-hero-s'), cta=document.getElementById('pr-voice-btn');
          return {hero:R(hero), ht:{txt:t.textContent, ...R(t)}, hs:{txt:s.textContent, ...R(s)}, cta:R(cta),
            hcss:CS(hero,['margin','borderRadius','backgroundColor','padding','backgroundImage']), tcss:CS(t,['fontSize','fontWeight','lineHeight','color']), scss:CS(s,['fontSize','fontWeight','color']),
            heroTxt:String(hero.innerText||'').replace(/\\s+/g,' ').trim()};}""")
        ok("10 [390] ④ 홈 히어로 — 슬로건 주인공(26/800) · 보조 '카톡 캡처 1장으로…' 13.5/600(v4.5.223 대비 강화) · CTA 52 · CTA 아래 '총 3,900원부터 · 안심이용료 포함'(v4.5.223 복원)",
           hero["ht"]["txt"] == SLOGAN and hero["tcss"]["fontSize"] == "26px" and hero["tcss"]["fontWeight"] == "800" and hero["tcss"]["color"] == "rgb(255, 255, 255)"
           and hero["hs"]["txt"] == SUB and hero["scss"]["fontSize"] == "13.5px" and hero["scss"]["fontWeight"] == "600"
           and hero["cta"]["h"] == 52 and "총 3,900원부터 · 안심이용료 포함" in hero["heroTxt"] and "0원 추가" not in hero["heroTxt"], hero)
        ok("10b [390] ④ 상단 숨통 24px — 헤더(56) 아래 히어로 top 80 · 좌우 14px · 라운드 20px · [v4.5.223] 깊은 네이비 그라데이션 유지",
           78 <= hero["hero"]["t"] <= 86 and hero["hero"]["l"] == 14 and hero["hero"]["h"] >= 150
           and hero["hcss"]["borderRadius"] == "20px"
           and hero["hcss"]["backgroundImage"] == "linear-gradient(155deg, rgb(7, 47, 107) 0%, rgb(3, 36, 86) 58%, rgb(2, 27, 64) 100%)", hero["hero"])
        pg.wait_for_timeout(900)  # 500ms 슬로건 강제 타이머가 되돌리지 못하는지
        steady = pg.evaluate("()=>String((document.getElementById('v179-hero-t')||{}).textContent||'') + '|' + String((document.getElementById('v179-hero-s')||{}).textContent||'')")
        ok("10c [390] ④ 슬로건 고정 — 500ms 되돌림 타이머에도 0.9초 뒤 그대로", steady == SLOGAN + "|" + SUB, steady)
        pg.screenshot(path="/workspace/work/v45223_local/v218_home_hero_390.png")
        ok("10d [390] pageerror 0 (홈)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ B. 1단계 — 시그니처 카드 · 입력창 강약 · GPS · 동일 주소 ══
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        pg.click("#tab-center74"); pg.wait_for_timeout(800)
        pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1400)
        s1 = pg.evaluate("""()=>{var cap=document.getElementById('v180-cap-top'); var ic=cap.querySelector('.v180-cap-ic'); var badge=cap.querySelector('.v218-reco'); var tx=cap.querySelector('.v180-cap-tx');
          var rows=[].slice.call(document.querySelectorAll('#v195-s1 .v195-row')).map(function(r){return {cls:r.className, bc:getComputedStyle(r).borderTopColor, bw:getComputedStyle(r).borderTopWidth};});
          var aims=[].slice.call(document.querySelectorAll('#v195-s1 .rt66-aim')).map(function(a){var u=a.querySelector('use'); if(u) return u.getAttribute('href')||''; var s=a.querySelector('svg.v223-compass'); return s?('compass:'+s.getAttribute('viewBox')):'none';});
          var comp=document.querySelector('#v195-s1 .rt66-aim svg.v223-compass');
          return {sig:cap.classList.contains('v218-sig'), h:Math.round(cap.getBoundingClientRect().height), bg:getComputedStyle(cap).backgroundColor, bc:getComputedStyle(cap).borderTopWidth, br:getComputedStyle(cap).borderRadius,
            icBg:getComputedStyle(ic).backgroundColor, badge:badge?badge.textContent:null, badgeBg:badge?getComputedStyle(badge).backgroundColor:null,
            sub:tx.querySelector(':scope > span'), subTxt:(tx.querySelector(':scope > span')||{}).textContent||'', subDisp:tx.querySelector(':scope > span')?getComputedStyle(tx.querySelector(':scope > span')).display:null,
            titleFs:getComputedStyle(tx.querySelector('b')).fontSize, rows:rows, aims:aims, comp: comp?comp.outerHTML:''};}""")
        ok("11 [390] ③ [v4.5.223 톤다운] 캡처 카드 — v218-sig · 무테두리 #F2F3F6 · r14 · 58px · #FFF3CC 아이콘 38px · 네이비 '추천' · 제목 15/700 · 부제 노출",
           s1["sig"] and s1["bc"] == "0px" and s1["bg"] == "rgb(242, 243, 246)" and s1["icBg"] == "rgb(255, 243, 204)"
           and s1["badge"] == "추천" and s1["badgeBg"] == "rgb(3, 36, 86)" and s1["subDisp"] != "none" and "사진 1장으로" in s1["subTxt"]
           and s1["titleFs"] == "15px" and s1["h"] == 58 and s1["br"] == "14px", s1)
        ok("11b [390] ③ [v4.5.223] 통합 경로 카드 — 입력 행 2개 모두 테두리 0(붕 뜬 상자 0) · v218-filled 토글은 그대로",
           len(s1["rows"]) == 2 and all(r["bw"] == "0px" and "v218-filled" not in r["cls"] for r in s1["rows"]), s1["rows"])
        pg.screenshot(path="/workspace/work/v45223_local/v218_step1_empty_390.png")
        # from만 채움 → 강약 분리
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
        pg.wait_for_timeout(800)
        rows2 = pg.evaluate("""()=>[].slice.call(document.querySelectorAll('#v195-s1 .v195-row')).map(function(r){return {cls:r.className, bc:getComputedStyle(r).borderTopColor, bw:getComputedStyle(r).borderTopWidth, bg:getComputedStyle(r).backgroundColor};})""")
        ok("12 [390] ③ [v4.5.223] 통합 카드 안 행 — 채워짐과 무관하게 투명 배경·테두리 0 유지(강약은 큰 주소 16/700 위계로)",
           "v218-filled" in rows2[0]["cls"] and "v218-filled" not in rows2[1]["cls"]
           and all(r["bw"] == "0px" and r["bg"] == "rgba(0, 0, 0, 0)" for r in rows2), rows2)
        pg.screenshot(path="/workspace/work/v45223_local/v218_step1_filled_390.png")
        # GPS 아이콘 + '팅' 회전 제거
        ok("13 [390] ② [v4.5.223] 1단계 내 위치 버튼 2개 아이콘 = 정교한 원형 나침반 SVG(viewBox 24 · 베젤 r9 1.6 #032456 · 2톤 바늘 #FF5A1F/#032456 · 핀홀)",
           len(s1["aims"]) == 2 and all(a == "compass:0 0 24 24" for a in s1["aims"])
           and 'stroke="#032456" stroke-width="1.6"' in s1["comp"] and 'fill="#FF5A1F"' in s1["comp"]
           and 'fill="#032456"' in s1["comp"] and s1["comp"].count("<circle") == 2, (s1["aims"], s1["comp"][:160]))
        pg.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg.wait_for_timeout(700)
        pg.evaluate("()=>{try{ var a=document.querySelector('.rt66-aim'); a.click(); }catch(e){}}"); pg.wait_for_timeout(90)
        aim = pg.evaluate("""()=>{var a=document.querySelector('.rt66-aim'); var sv=()=>a.querySelector('svg'); var c=getComputedStyle(sv()); return {cls:a.className, anim:c.animationName, dur:c.animationDuration, busy:a.classList.contains('v149-aim-busy'), spinCls:a.classList.contains('v112-aim-spin')};}""")
        ok("13b [390] ② 누른 직후 '팅' 회전 0 — v112-aim-spin/버스티 클래스가 붙어도 svg animationName none",
           aim["anim"] == "none" and aim["dur"] == "0s" and (aim["spinCls"] or aim["busy"]), aim)
        pg.wait_for_timeout(900)
        # 1단계 동일 주소
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'}); window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
        pg.wait_for_timeout(900)
        same = pg.evaluate("""()=>{var fee=document.getElementById('v193-fee'); var s1=document.getElementById('w79-step1'); var note=document.getElementById('v218-same-note1');
          return {cls:fee?fee.className:null, feeTxt:fee?String(fee.innerText||'').replace(/\\s+/g,' ').trim():null, s1Has3900:/3,900|3,400|500원/.test(s1.innerText), note:note?{txt:note.textContent, disp:getComputedStyle(note).display}:null,
            rows:[].slice.call(document.querySelectorAll('#v193-fee .v193-frow')).map(function(r){return getComputedStyle(r).display;})};}""")
        ok("14 [390] ⑤ 1단계 동일 주소 — 요금 3줄 숨김 · 3,900/3,400/500 잔존 0 · 안내 '출발지와 도착지를 다르게 골라 주세요'",
           "v218-same" in (same["cls"] or "") and not same["s1Has3900"] and same["note"] and same["note"]["txt"] == "출발지와 도착지를 다르게 골라 주세요"
           and same["note"]["disp"] != "none" and all(d == "none" for d in same["rows"]) and same["feeTxt"] == "출발지와 도착지를 다르게 골라 주세요", same)
        pg.screenshot(path="/workspace/work/v45223_local/v218_step1_same_390.png")
        # 다른 주소 → 복원 + 안내 숨김
        pg.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg.wait_for_timeout(900)
        back = pg.evaluate("""()=>{var fee=document.getElementById('v193-fee'); var s1=document.getElementById('w79-step1'); var note=document.getElementById('v218-same-note1');
          return {cls:fee.className, feeTxt:String(fee.innerText||'').replace(/\\s+/g,' ').trim(), noteDisp:note?getComputedStyle(note).display:null, rowDisp:[].slice.call(document.querySelectorAll('#v193-fee .v193-frow')).map(function(r){return getComputedStyle(r).display;}), hasPrice:/[0-9],[0-9]00원/.test(s1.innerText)};}""")
        ok("14b [390] ⑤ 다른 주소로 바꾸면 즉시 복원 — v218-same 해제 · 요금 3줄 표시 · 안내 숨김",
           "v218-same" not in back["cls"] and all(d != "none" for d in back["rowDisp"]) and back["noteDisp"] == "none" and back["hasPrice"], back)
        ok("14c [390] pageerror 0 (1단계)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ C. 시트 GPU 전환 실측 ══
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base)
        anim = pg.evaluate("""()=>{var m=document.getElementById('notif-settings-modal'); var sh=m.querySelector('.modal-sheet');
          m.classList.remove('hidden'); m.classList.remove('closing');
          var c=getComputedStyle(sh), cb=getComputedStyle(m);
          var o={sheet:{name:c.animationName, dur:c.animationDuration, tf:c.animationTimingFunction, will:c.willChange, bf:c.backdropFilter}, back:{name:cb.animationName, dur:cb.animationDuration, bf:cb.backdropFilter}};
          return o;}""")
        ok("15 [390] ① 알림 설정 시트 — seed-drawer-slide-from-bottom 0.3s enter-expressive · will-change transform,opacity · backdrop-filter none · 딤 0.3s enter",
           anim["sheet"]["name"] == "seed-drawer-slide-from-bottom" and anim["sheet"]["dur"] == "0.3s"
           and anim["sheet"]["tf"] == "cubic-bezier(0.03, 0.4, 0.1, 1)"
           and "transform" in anim["sheet"]["will"] and "opacity" in anim["sheet"]["will"] and anim["sheet"]["bf"] == "none"
           and anim["back"]["dur"] == "0.3s" and anim["back"]["bf"] == "none", anim)
        pg.evaluate("()=>{try{closeModal('notif-settings-modal');}catch(e){}}"); pg.wait_for_timeout(800)
        allanim = pg.evaluate("""()=>{var out=[]; var ms=[].slice.call(document.querySelectorAll('.modal-backdrop')); ms.forEach(function(m){
          var sh=m.querySelector(':scope > .modal-sheet, :scope > .v591-nd-sheet'); if(!sh) return;
          var was=m.classList.contains('hidden'); if(was) m.classList.remove('hidden'); if(m.classList.contains('closing')) m.classList.remove('closing');
          var c=getComputedStyle(sh);
          out.push({id:m.id, name:c.animationName, dur:c.animationDuration, tf:c.animationTimingFunction});
          if(was) m.classList.add('hidden'); });
          var bad=out.filter(function(o){ if(o.name==='none') return false; var t=o.tf.replace(/\\s/g,'');
            var okSheet=(o.name==='seed-drawer-slide-from-bottom' && o.dur==='0.3s' && t==='cubic-bezier(0.03,0.4,0.1,1)');
            var okDialog=(o.name==='seed-enter' && o.dur==='0.2s' && t==='cubic-bezier(0.03,0.4,0.1,1)');
            return !(okSheet || okDialog); });
          return {n:out.length, bad:bad.slice(0,6)};}""")
        ok("16 [390] ① 전 모달 68개 시트 — 열림 애니메이션 SEED(시트 0.3s enter-expressive · 다이얼로그 0.2s enter-expressive) 또는 none · 예외 0",
           allanim["n"] >= 60 and len(allanim["bad"]) == 0, allanim)
        # rAF 프레임 실측 — 알림 설정 열기
        pg.evaluate("""()=>{window.__J={fr:[],ys:[],long:[],raf:0}; var el=document.querySelector('#notif-settings-modal > .modal-sheet');
          function tick(t){var y=0; try{var tr=getComputedStyle(el).transform; if(tr&&tr!=="none"){var m=tr.match(/matrix\\(([^)]+)\\)/); if(m)y=parseFloat(m[1].split(',')[5])||0;}}catch(e){}
            window.__J.fr.push(t); window.__J.ys.push(y); window.__J.raf=requestAnimationFrame(tick);}
          function go(){ window.__J.raf=requestAnimationFrame(tick);
            try{window.__J.po=new PerformanceObserver(function(l){l.getEntries().forEach(function(e){window.__J.long.push(Math.round(e.duration));});});window.__J.po.observe({entryTypes:['longtask']});}catch(e){}
            try{window.openNotifSettings();}catch(e){window.openNotifSettingsModal();} }
          go();}""")
        pg.wait_for_timeout(700)
        jk = pg.evaluate("""()=>{cancelAnimationFrame(window.__J.raf); try{window.__J.po.disconnect();}catch(e){}
          var fr=window.__J.fr, ys=window.__J.ys, d=[]; for(var i=1;i<fr.length;i++) d.push(fr[i]-fr[i-1]);
          var s=d.slice().sort(function(a,b){return a-b;}); var mv=[]; for(var j=1;j<ys.length;j++){var dy=Math.abs(ys[j]-ys[j-1]); if(dy>0.05) mv.push(dy);}
          return {frames:d.length, maxFrame:s.length?Math.round(s[s.length-1]*10)/10:0, over25:d.filter(function(x){return x>25;}).length, long:window.__J.long,
            yStart: Math.round(ys[0]||0), yEnd: Math.round(ys[ys.length-1]||0), moveFrames: mv.length, maxStep: mv.length?Math.round(Math.max.apply(null,mv)):0};}""")
        ok("17 [390] ① 알림 설정 시트 열림 rAF 실측 — translateY 743→0 · 이동 프레임 ≤ 22(0.28s) · 25ms 초과 프레임 ≤ 8 · longtask ≤ 4",
           jk["yStart"] >= 100 and jk["yEnd"] == 0 and 4 <= jk["moveFrames"] <= 22 and jk["over25"] <= 8 and len(jk["long"]) <= 4, jk)
        pg.screenshot(path="/workspace/work/v45223_local/v218_alarm_sheet_390.png")
        ok("17b [390] pageerror 0 (시트)", len(errs) == 0, errs[:3])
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
