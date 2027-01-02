#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — ①주소 어순 무관 역 검색 ②동일 주소 총액 0원/안내 ③출발지 고정('고정됨')
④3단계 스티키 실제 스크롤 라벨 잘림 0 ⑤반경 정본(100m~5km)·원 라벨·칩·0건 일치
⑥동 단위 '동 중심 기준' 배지 + '약' 표기 ⑦토스트 슬롯·최소금액 클램프·시트/다이얼로그 버튼·AI 상담 술 차단
실행: python3 tools/test_v217_guards.py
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
CANON = ["100m", "300m", "500m", "1km", "2km", "3km", "5km"]


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:620]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, css, html, appsrc = src("static/app.v45204.js"), src("static/app.v45204.css"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v226.data"), src("static/v226c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더 · sw v217 · preflight/scope 등록",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=216" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc and '@app.get("/v226.css")' in appsrc
       and "/v226.css?v=45226&b=1&k=226&r=2" in vj
       and "test_v217_guards" in pf and "tools/test_v217_guards.py" in sc
       and "static/v226.data" in sc and "static/v226c.data" in sc)
    ok("02 ① 어순 무관 역 검색 소스 — 토큰 파서(prStationParse217) · af75Input 정규화 · addrMatches/원격검색 래퍼 · 역 필터 정규화 키",
       "window.prStationParse217 = function (q)" in vj and "window.prStationKey217 = function (q)" in vj
       and "window.prCanonAddr217 = function (q)" in vj and "_wam217" in vj and "_wafIn217" in vj
       and "window.prPlaceSearch142 = _wps142" in vj and "window.prPlacesSearch68 = _wps68" in vj
       and "var _sk = (typeof window.prStationKey217 === \"function\") ? window.prStationKey217(qv) : \"\"; if (!_sk) return;" in vj
       and "mm[1]" not in vj)
    ok("03 ② 동일 주소 — 요금 정본 래퍼(0원) · 안내 문구 · .v217-same CSS(내역 숨김·여백·안내)",
       "window.v204PaySummary = _wps217" in vj and "window.requestPayTotal = _wrpt217" in vj
       and "window.requestPayBreakText = _wrpb217" in vj and 'var SAME_MSG217 = "출발지와 도착지를 다르게 골라 주세요";' in vj
       and "html body #w79-step3.v217-same #amount-summary .as-row:not(.is-total){display:none !important}" in vc
       and "html body #w79-step3.v217-same{padding-bottom:150px !important}" in vc
       and "html body #w79-step3.v217-same .v579-paynote{display:none !important}" in vc)
    ok("04 ③ 출발지 고정 — 로컬 잠금(pickrun_from_lock217) · '고정됨' 배지 · addrApply 차단 · myRoute 감시",
       'var LKEY217 = "pickrun_from_lock217";' in vj and 'badge217("v217-from-lock", "v217-lock-badge", "고정됨")' in vj
       and "function placeFromBadge217(el)" in vj and '"#v195-h-from"' in vj
       and "window.__v217FromBlocked" in vj and "myRoute.from = lk.label" in vj
       and "window.v217RestoreLock = function ()" in vj and ".v217-lock-badge{" in vc)
    ok("05 ④ 스티키 — 실제 스크롤 라벨 잘림 0 CSS(패딩 8px+safe · z 20 유지) · 진행바 숨김(body.v217-sticky-on)",
       "padding-top:calc(8px + env(safe-area-inset-top, 0px)) !important" in vc and "z-index:40 !important" not in vc
       and "html body.v217-sticky-on #w79-progress{opacity:0 !important;pointer-events:none !important}" in vc
       and "function syncSticky217()" in vj and 'document.body.classList.toggle("v217-sticky-on", on)' in vj)
    ok("06 ⑤ 반경 정본 — 100m·300m·500m·1km·2km·3km·5km 하나 · 홈 드롭다운 교체 · 원 라벨(실지도 #v217-rlab 포함) · 칩 동기",
       "var CANON217 = [100, 300, 500, 1000, 2000, 3000, 5000];" in vj and "function canonRows217()" in vj
       and "window.toggleKrDD = _wtk217" in vj and "function placeRadiusLabel217(lab, r)" in vj
       and 'var wtxt = "내 반경 " + lab;' in vj and "function syncRadius217()" in vj
       and "#v217-rlab{position:absolute" in vc and "window.widenBoundary = _wwb217" in vj)
    ok("07 ⑥ 동 단위 — '동 중심 기준' 배지 · 거리/총액 '약' 접두 · 같은 주소일 때는 제외",
       "function isDong217(s)" in vj and 'badge217("v217-dong-from", "v217-dong-badge", "동 중심 기준")' in vj
       and 'badge217("v217-dong-total", "v217-dong-badge", "동 중심 기준")' in vj and '"#v195-h-to"' in vj
       and "function stripApprox217()" in vj
       and ".v217-dong-badge{background:#FFF4CC;color:#6B5200}" in vc
       and "body.v217-dong-on #v85-total-pay::before,body.v217-dong-on .total-sticky .ts-v::before,body.v217-dong-on #fs-pay::before,body.v217-dong-on #as-fee::before{content:\"약 \";font-weight:inherit}" in vc
       and "function paintDong217()" in vj and 'classList.toggle("v217-dong-on", on)' in vj)
    ok("08 ⑦ 토스트 하단 슬롯 · 최소금액 클램프 · 설정/금지 시트 뷰포트 CSS",
       "html body.req-on #toast.toast,html body.req-on .toast{top:auto !important;bottom:var(--v217-toast-bottom, var(--v577-toast-bottom, 82px)) !important}" in vc
       and "function placeToast217()" in vj and "function clampMin217()" in vj
       and "html body #my-settings-modal .modal-sheet{max-height:calc(100dvh - 10px) !important;overflow-y:auto !important" in vc
       and "html body #v194-prohibited .v194-ph-sheet{max-height:calc(100dvh - 10px) !important;overflow-y:auto !important" in vc)


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr217-guard-"); env["PORT"] = str(port)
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
    ok("09 /healthz — version 4.5.226 · Cache-Control no-store", r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store", r.headers.get("Cache-Control"))
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v226.js?v=45226&b=1&k=226&r=2", timeout=10)
    rc = requests.get(base + "/v226.css?v=45226&b=1&k=226&r=2", timeout=10)
    r_old = requests.get(base + "/v216.js", timeout=10)
    ok("10 /sw.js 캐시 pickrun-shell-v226 · /v226.js 200(__v217) · /v226.css 200(.v217-same) · 구 /v216.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v216" not in sw
       and rj.status_code == 200 and "window.__v217 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and ".v217-same" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844, geo=True):
    kw = dict(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
              locale="ko-KR", user_agent=UA, service_workers="block")
    if geo:
        kw["geolocation"] = {"latitude": 37.6208, "longitude": 126.7203}
        kw["permissions"] = ["geolocation"]
    ctx = b.new_context(**kw)
    pg = ctx.new_page()
    return ctx, pg


def boot_clean(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(600)
    pg.evaluate(FLAGS_JS)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(2600)


def open_step1(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(800)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1200)


def pick_addr(pg, which, q):
    pg.click("#req-" + which); pg.wait_for_timeout(600)
    pg.fill("#af75-q", q); pg.wait_for_timeout(1500)
    pg.click("#af75-list .af75-row"); pg.wait_for_timeout(600)
    pg.click("#v591-cb-go"); pg.wait_for_timeout(700)


def to_step3(pg, frm, to, item="우유 2팩"):
    pg.evaluate("(a)=>{try{window.addrApply('from',{name:a[0],val:a[0]}); window.addrApply('to',{name:a[1],val:a[1]});}catch(e){}}", [frm, to])
    pg.wait_for_timeout(600)
    pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(400)
    pg.fill("#req-item", item); pg.wait_for_timeout(250)
    pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(1100)


SAME_JS = r"""()=>{function T(id){var e=document.getElementById(id); return e?String(e.textContent||'').trim():null;}
  var s3=document.getElementById('w79-step3');
  var note=document.getElementById('v217-same-note');
  var box=document.getElementById('v85-total-box');
  var sticky=document.querySelector('#w79-step3 > .total-sticky');
  function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),w:Math.round(b.width),h:Math.round(b.height)};}
  return {cls:s3?s3.classList.contains('v217-same'):false, note:note?String(note.textContent||'').trim():null,
    noteDisp:note?getComputedStyle(note).display:null, noteR:R(note), boxR:R(box), stickyR:R(sticky), reqbarR:R(document.getElementById('req-bar')),
    pay:T('v85-total-pay'), ts:sticky?String((sticky.querySelector('.ts-v')||{}).textContent||''):null, brk:T('v85-total-break'),
    fee:T('as-fee'), safe:T('as-safe'), fs:T('fs-pay'), fsn:T('fs-net'), totalLabel:T('total-pay-label'), sumfee:T('sum-fee'),
    go:T('req-bar-go-t'), boxTxt:box?String(box.innerText||'').replace(/\s+/g,' ').trim():null,
    sumDisplay:(function(){var e=document.getElementById('amount-summary'); return e?getComputedStyle(e).display:null;})(),
    feeRowDisp:(function(){var e=document.getElementById('as-fee'); var r=e&&e.closest?e.closest('.as-row'):null; return r?getComputedStyle(r).display:null;})(),
    from:(document.getElementById('req-from')||{}).value, to:(document.getElementById('req-to')||{}).value};}"""


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox"])

        # ══ A. ① 주소 어순 역전 — 세 순서 동일 결과 · ② 동일 주소 0원/안내 + 복원 ══
        ctx, pg = new_mobile(b, base, geo=False); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg, base); open_step1(pg)
        rows_by_q = {}
        for q in ("풍무역 1번 출구", "1번 출구 풍무역", "출구 1번 풍무역", "풍무역1번출구"):
            pg.click("#req-to"); pg.wait_for_timeout(500)
            pg.fill("#af75-q", ""); pg.wait_for_timeout(80)
            pg.fill("#af75-q", q); pg.wait_for_timeout(1600)
            rows_by_q[q] = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
            pg.evaluate("()=>{try{window.af75Close();}catch(e){} try{var m=document.getElementById('af75'); if(m) m.classList.add('hidden');}catch(e){}}"); pg.wait_for_timeout(350)
        base_rows = rows_by_q["풍무역 1번 출구"]
        ok("11 [390] ① 주소 어순 역전 — '1번 출구 풍무역'·'출구 1번 풍무역'·'풍무역1번출구' 모두 '풍무역 1번 출구'와 같은 결과(0건 아님)",
           len(base_rows) >= 1 and any("김포 풍무역 1번 출구" in r for r in base_rows)
           and all(rows_by_q[q] == base_rows for q in ("1번 출구 풍무역", "출구 1번 풍무역", "풍무역1번출구")),
           {k: v[:3] for k, v in rows_by_q.items()})
        # 다른 역도 순서 무관
        pg.click("#req-to"); pg.wait_for_timeout(500); pg.fill("#af75-q", "1번 출구 사우역"); pg.wait_for_timeout(1500)
        r_s1 = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
        pg.fill("#af75-q", "사우역 2번 출구"); pg.wait_for_timeout(1500)
        r_s2 = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
        ok("11b [390] ① 다른 역 어순 무관 — '1번 출구 사우역' 1번 출구 최상단 · '사우역 2번 출구' 2번 출구 최상단 (v4.5.226 출구 2곳 추가로 각각 정확 일치)",
           len(r_s1) >= 2 and len(r_s2) >= 2 and "김포 사우역 1번 출구" in r_s1[0] and "김포 사우역 2번 출구" in r_s2[0]
           and any("김포 사우역 2번 출구" in x for x in r_s1) and any("김포 사우역 1번 출구" in x for x in r_s2), (r_s1[:2], r_s2[:2]))
        pg.evaluate("()=>{try{window.af75Close();}catch(e){} try{var m=document.getElementById('af75'); if(m) m.classList.add('hidden');}catch(e){}}"); pg.wait_for_timeout(400)
        # 동일 주소 — 1단계 DOM
        pg.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'}); window.addrApply('to',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'});}catch(e){}}")
        pg.wait_for_timeout(900)
        s1 = pg.evaluate(SAME_JS)
        bad1 = "3,900" in " ".join(str(s1.get(k)) for k in ("pay", "ts", "brk", "boxTxt", "fee", "safe", "fs", "fsn", "totalLabel", "sumfee"))
        ok("12 [390] ② 동일 주소 1단계 — 총액·스티키·내역 0원 · 안내 '출발지와 도착지를 다르게 골라 주세요' · 3,900 잔존 0 · DOM/안내 일치",
           s1["cls"] and s1["pay"] == "0원" and s1["ts"] == "0원" and s1["brk"] == "출발지와 도착지를 다르게 골라 주세요"
           and s1["fee"] == "0원" and s1["safe"] == "0원" and s1["fs"] == "0원" and s1["fsn"] == "0원"
           and s1["note"] == "출발지와 도착지를 다르게 골라 주세요" and not bad1 and "3,900" not in (s1["boxTxt"] or ""), s1)
        # 3단계
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(400)
        pg.fill("#req-item", "우유 2팩"); pg.wait_for_timeout(250)
        pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(1300)
        s3 = pg.evaluate(SAME_JS)
        stage_ok = (s3["cls"] and s3["pay"] == "0원" and s3["ts"] == "0원" and s3["brk"] == "출발지와 도착지를 다르게 골라 주세요"
                    and s3["fee"] == "0원" and s3["safe"] == "0원" and s3["fs"] == "0원" and s3["fsn"] == "0원"
                    and "3,900" not in json.dumps(s3, ensure_ascii=False)
                    and s3["note"] == "출발지와 도착지를 다르게 골라 주세요" and s3["noteDisp"] != "none")
        ok("13 [390] ② 동일 주소 3단계 — 총액 카드 '0원' · 내역 3,900/3,400/500 잔존 0 · 안내 노출 · box innerText 일치",
           stage_ok, s3)
        # 하단 버튼에 가림 없음: 스크롤 끝에서 안내·총액 카드가 req-bar 위에 완전히 보임
        pg.evaluate("()=>{var m=document.getElementById('app-main'); m.scrollTop=0;}"); pg.wait_for_timeout(350)
        geo = pg.evaluate("""()=>{function R(e){var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom)};}
          var bx=R(document.getElementById('v85-total-box')); var nt=R(document.getElementById('v217-same-note')); var rb=R(document.getElementById('req-bar'));
          return {box:bx, note:nt, reqbar:rb, vh:window.innerHeight};}""")
        ok("13b [390] ② 동일 주소 — 총액 카드·안내가 하단 버튼(req-bar)에 가리지 않음(겹침 0) · 화면 안",
           geo["box"]["t"] >= 0 and geo["box"]["b"] <= geo["reqbar"]["t"] and geo["note"]["t"] >= 0 and geo["note"]["b"] <= geo["reqbar"]["t"], geo)
        pg.screenshot(path="/workspace/work/v45226_local/v217_same_step3_390.png")
        # 다른 주소로 바꾸면 즉시 복원 — 1단계로 돌아가 to 변경 후 3단계
        pg.evaluate("()=>{try{window.w79GoStep(1);}catch(e){}}"); pg.wait_for_timeout(500)
        pg.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg.wait_for_timeout(700)
        s_r1 = pg.evaluate(SAME_JS)
        pg.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg.wait_for_timeout(400)
        pg.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg.wait_for_timeout(1000)
        s_r3 = pg.evaluate(SAME_JS)
        ok("14 [390] ② 다른 주소로 바꾸면 즉시 복원 — .v217-same 해제 · 총액 3,900원 이상 · 내역 줄 복귀",
           (not s_r1["cls"]) and (not s_r3["cls"]) and s_r3["pay"] not in ("0원", None) and "원" in (s_r3["pay"] or "")
           and s_r3["pay"] != "0원" and s_r3["feeRowDisp"] != "none" and "심부름비" in (s_r3["boxTxt"] or "") and s_r3["fee"] == "4,000원", {"r1": s_r1["cls"], "r3": {k: s_r3[k] for k in ("cls", "pay", "fee", "fs", "brk", "sumDisplay", "feeRowDisp", "pay", "go")}})
        ok("14b [390] ② 복원 후 3,900 재등장 0·내역 줄 복귀 — as-fee 내역 줄 표시",
           s_r3["feeRowDisp"] != "none" and "3,900" not in (s_r3["boxTxt"] or ""), {"feeRowDisp": s_r3["feeRowDisp"], "box": (s_r3["boxTxt"] or "")[:120]})
        ok("15 [390] pageerror 0 (어순·동일주소)", len(errs) == 0, errs[:3])
        ctx.close()

        # ══ B. ③ 출발지 고정 + '고정됨' 배지 ══
        ctx2, pg2 = new_mobile(b, base, geo=True); errs2 = []
        pg2.on("pageerror", lambda e: errs2.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg2, base); open_step1(pg2)
        pick_addr(pg2, "from", "풍무역"); pg2.wait_for_timeout(1900)
        a1 = pg2.evaluate("""()=>{var e=document.getElementById('v217-from-lock'); var c=e?getComputedStyle(e):null;
          return {from:document.getElementById('req-from').value, badge:e?{hidden:e.hidden,disp:c.display,txt:e.textContent,parent:e.parentNode?e.parentNode.id:null}:null,
            lock:JSON.parse(localStorage.getItem('pickrun_from_lock217')||'null')};}""")
        ok("16 [390] ③ 사용자가 고른 출발지 — '고정됨' 배지 표시 · 잠금 저장 · 값 유지",
           a1["from"] == "김포 풍무역 1번 출구" and a1["badge"] and (not a1["badge"]["hidden"]) and a1["badge"]["disp"] in ("flex", "inline-flex")
           and a1["badge"]["txt"] == "고정됨" and a1["badge"]["parent"] == "v195-h-from" and a1["lock"] and a1["lock"]["label"] == "김포 풍무역 1번 출구", a1)
        pg2.evaluate("()=>{try{window.addrApply('from',{name:'현재 위치',val:'현재 위치'});}catch(e){}}"); pg2.wait_for_timeout(500)
        pg2.evaluate("()=>{try{ if(typeof window.aimPut70==='function') window.aimPut70('from','현재 위치',true); }catch(e){}}"); pg2.wait_for_timeout(400)
        pg2.evaluate("()=>{try{ myRoute.from='김포 사우역'; }catch(e){}}"); pg2.wait_for_timeout(800)
        a2 = pg2.evaluate("()=>({from:document.getElementById('req-from').value, mf:(typeof myRoute!=='undefined'?myRoute.from:null), blocked:window.__v217FromBlocked||0})")
        ok("17 [390] ③ 자동 갱신 차단 — addrApply('from','현재 위치') 무시 · myRoute.from 덮어쓰기 되돌림 · 값 유지",
           a2["from"] == "김포 풍무역 1번 출구" and a2["mf"] == "김포 풍무역 1번 출구" and a2["blocked"] >= 1, a2)
        pg2.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg2.wait_for_timeout(900)
        pg2.evaluate("()=>{try{switchTab('request');}catch(e){}}"); pg2.wait_for_timeout(900)
        a3 = pg2.evaluate("()=>({from:document.getElementById('req-from').value, mf:(typeof myRoute!=='undefined'?myRoute.from:null)})")
        pg2.reload(wait_until="domcontentloaded", timeout=60000); pg2.wait_for_timeout(3400)
        a4 = pg2.evaluate("""()=>{var e=document.getElementById('v217-from-lock'); var c=e?getComputedStyle(e):null; return {from:document.getElementById('req-from').value, mf:(typeof myRoute!=='undefined'?myRoute.from:null), badge:e?!e.hidden:false, lock:JSON.parse(localStorage.getItem('pickrun_from_lock217')||'null')};}""")
        ok("18 [390] ③ 탭 이동·새로고침에도 유지 — 값·배지·잠금 그대로",
           a3["from"] == "김포 풍무역 1번 출구" and a3["mf"] == "김포 풍무역 1번 출구"
           and a4["from"] == "김포 풍무역 1번 출구" and a4["mf"] == "김포 풍무역 1번 출구" and a4["badge"]
           and a4["lock"] and a4["lock"]["label"] == "김포 풍무역 1번 출구", {"tab": a3, "reload": a4})
        # 내 위치(명시) → 바뀜 + 잠금 갱신
        open_step1(pg2)
        pg2.click("#req-from"); pg2.wait_for_timeout(700)
        pg2.click(".v188-af-here"); pg2.wait_for_timeout(2200)
        pg2.click(".af75-done"); pg2.wait_for_timeout(1600)
        a5 = pg2.evaluate("()=>({from:document.getElementById('req-from').value, lock:JSON.parse(localStorage.getItem('pickrun_from_lock217')||'null')})")
        ok("19 [390] ③ 내 위치 버튼을 눌렀을 때만 변경 — 출발지가 새 현재 위치로 바뀌고 잠금도 새 값으로 갱신",
           a5["from"] != "김포 풍무역 1번 출구" and a5["from"].strip() != "" and a5["lock"] and a5["lock"]["label"] == a5["from"], a5)
        ok("20 [390] pageerror 0 (출발지 고정)", len(errs2) == 0, errs2[:3])
        ctx2.close()

        # ══ C. ④ 스티키 실제 스크롤 (390×844 · 360×800, scroll 200/360/520/700) ══
        for W, H in ((390, 844), (360, 800)):
            ctx3, pg3 = new_mobile(b, base, W, H, geo=False); errs3 = []
            pg3.on("pageerror", lambda e: errs3.append("PAGEERR:" + str(e)[:220]))
            boot_clean(pg3, base); open_step1(pg3); to_step3(pg3, "김포 사우역 2번 출구", "김포 풍무역 1번 출구")
            meas = []
            for sc in (200, 360, 520, 700):
                pg3.evaluate("(s)=>{var m=document.getElementById('app-main'); m.scrollTop=s;}", sc); pg3.wait_for_timeout(420)
                meas.append(pg3.evaluate("""()=>{function R(e){var b=e.getBoundingClientRect();return {t:Math.round(b.top*10)/10,b:Math.round(b.bottom*10)/10};}
                  var st=document.querySelector('#w79-step3 > .total-sticky'); var k=st.querySelector('.ts-k'); var v=st.querySelector('.ts-v');
                  var pr=document.getElementById('w79-progress'); var sc=document.getElementById('app-main').scrollTop;
                  return {sc:Math.round(sc), disp:getComputedStyle(st).display, st:R(st), k:R(k), v:R(v), z:Number(getComputedStyle(st).zIndex), pz:Number(getComputedStyle(pr).zIndex), pop:getComputedStyle(pr).opacity, bodyOn:document.body.classList.contains('v217-sticky-on'), txt:String(st.innerText||'').replace(/\\s+/g,' ').trim()};}"""))
            good = all(m["disp"] == "flex" and m["sc"] == sc and m["st"]["t"] == 0 and m["st"]["b"] - m["st"]["t"] == 48
                       and m["k"]["t"] - m["st"]["t"] >= 8 and m["v"]["b"] <= m["st"]["b"] + 0.2
                       and m["z"] == 20 and m["pop"] == "0" and m["bodyOn"] and "요청자 부담 총액" in m["txt"] and "4,500원" in m["txt"]
                       for m, sc in zip(meas, (200, 360, 520, 700)))
            ok("21 [%d×%d] ④ 실제 스크롤 200/360/520/700 — 스티키 top 0·h48·z20 · 라벨 8px 이상 아래(잘림 0) · 숫자 바닥 ≤ 48 · 진행바 숨김(겹침 0)" % (W, H),
               good, meas[:2])
            ok("21b [%d×%d] pageerror 0 (스티키)" % (W, H), len(errs3) == 0, errs3[:3])
            ctx3.close()

        # ══ D. ⑤ 반경 정본 + ⑥ 동 기준 약 + ⑦ 클램프/토스트/시트/AI ══
        ctx4, pg4 = new_mobile(b, base, 390, 844, geo=False); errs4 = []
        pg4.on("pageerror", lambda e: errs4.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg4, base)
        # 홈 반경 드롭다운
        pg4.evaluate("()=>{try{document.getElementById('kr-dd-radius').click();}catch(e){}}"); pg4.wait_for_timeout(400)
        home_items = pg4.evaluate("()=>[...document.querySelectorAll('#kr-pop button')].map(b=>b.textContent.replace(/\\s+/g,' ').trim().replace(/\\*$/,''))")
        sig0 = pg4.evaluate("()=>({c:(document.getElementById('v204-sig-count')||{}).textContent||null, home:(document.getElementById('tab-calls')||{}).innerText.indexOf('0건')>=0})")
        pg4.evaluate("()=>{try{document.body.click();}catch(e){}}"); pg4.wait_for_timeout(200)
        ok("22 [390] ⑤ 홈 반경 드롭다운 = 정본 7개(100m·300m·500m·1km·2km·3km·5km) · '전체' 없음 · 0건 표기 유지",
           [i.strip("*") for i in home_items] == CANON and "전체" not in " ".join(home_items) and sig0["home"], {"items": home_items, "sig": sig0})
        # 지도
        pg4.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pg4.wait_for_timeout(2800)
        def map_state():
            return pg4.evaluate("""()=>{function T(id){var e=document.getElementById(id); return e?String(e.textContent||'').trim():null;}
              var svg=[]; var nodes=document.querySelectorAll('#tab-map svg text, .pr-map svg text'); for(var i=0;i<nodes.length;i++){var t=String(nodes[i].textContent||'').trim(); if(/^내 반경/.test(t)) svg.push(t);}
              var rl=document.getElementById('v217-rlab'); var hosts=[]; if(rl&&rl.parentNode){hosts.push(rl.parentNode.id);}
              return {chips:[...document.querySelectorAll('#m46-filter-row .bp-presets button')].map(b=>b.textContent.trim()+(b.classList.contains('active')?'*':'')),
                m46:T('m46-radius-t'), bp:T('bp-label'), kr:T('kr-dd-radius-t'), rlab:rl?String(rl.textContent||'').trim():null, rlabHost:hosts[0]||null, svg:svg,
                rad:(typeof boundaryRadius!=='undefined'?Number(boundaryRadius):null)};}""")
        m0 = map_state()
        pg4.evaluate("()=>{try{document.getElementById('m46-radius').click();}catch(e){}}"); pg4.wait_for_timeout(500)
        pg4.evaluate("()=>{var b=[...document.querySelectorAll('#m46-filter-row .bp-presets button')].find(x=>x.textContent.trim()==='5km'); if(b)b.click();}"); pg4.wait_for_timeout(1300)
        m5 = map_state()
        ok("23 [390] ⑤ 지도 반경 — 정본 칩 7개 · 5km 선택 = 칩/칩라벨/원 라벨(#v217-rlab·SVG) 모두 '5km' · 홈 칩도 5km",
           [c.strip("*") for c in m0["chips"]] == CANON and m0["m46"] == "500m" and m5["chips"] == ["100m", "300m", "500m", "1km", "2km", "3km", "5km*"]
           and m5["rad"] == 5000 and m5["m46"] == "5km" and m5["bp"] == "5km" and m5["kr"] == "5km"
           and m5["rlab"] == "내 반경 5km" and all(s == "내 반경 5km" for s in m5["svg"]), {"m0": m0, "m5": m5})
        pg4.evaluate("()=>{try{document.getElementById('m46-radius').click();}catch(e){}}"); pg4.wait_for_timeout(400)
        pg4.evaluate("()=>{try{setMapSheetTab('route');}catch(e){}}"); pg4.wait_for_timeout(1700)
        mr = map_state()
        ok("24 [390] ⑤ 가는 길 띠 100m~1km — 5km→1km 클램프 · 칩(100m·300m·500m·1km)·m46·bp·홈 칩·원 라벨 모두 '1km' (칩=선택=원 라벨)",
           mr["rad"] == 1000 and mr["chips"] == ["100m", "300m", "500m", "1km*"] and mr["m46"] == "1km" and mr["bp"] == "1km"
           and mr["kr"] == "1km" and mr["rlab"] == "내 반경 1km" and all(s == "내 반경 1km" for s in mr["svg"]), mr)
        ok("24b [390] pageerror 0 (반경)", len(errs4) == 0, errs4[:3])

        # ⑥ 동 단위 + ⑦ 클램프
        open_step1(pg4)
        pg4.evaluate("()=>{try{window.addrApply('from',{name:'김포 풍무역 1번 출구',val:'김포 풍무역 1번 출구'}); window.addrApply('to',{name:'김포시 사우동',val:'김포시 사우동'});}catch(e){}}")
        pg4.wait_for_timeout(900)
        d1 = pg4.evaluate("""()=>{function B(id){var e=document.getElementById(id); return e?{hidden:e.hidden,disp:getComputedStyle(e).display,txt:e.textContent}:null;}
          var bt=document.getElementById('v217-dong-to');
          return {bTo:B('v217-dong-to'), bFrom:B('v217-dong-from'), bParent:bt&&bt.parentNode?bt.parentNode.id:null, guide:String((document.getElementById('price-guide-text')||{}).textContent||'')};}""")
        ok("25 [390] ⑥ 동 단위 도착지 — '동 중심 기준' 배지 표시(출발 역에는 없음) · 거리 안내 '약' 유지",
           d1["bTo"] and (not d1["bTo"]["hidden"]) and d1["bTo"]["disp"] in ("flex", "inline-flex") and d1["bTo"]["txt"] == "동 중심 기준" and d1["bParent"] == "v195-h-to"
           and d1["bFrom"] and d1["bFrom"]["hidden"] and "약" in d1["guide"], d1)
        pg4.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg4.wait_for_timeout(400)
        pg4.fill("#req-item", "우유 2팩"); pg4.wait_for_timeout(250)
        pg4.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg4.wait_for_timeout(1500)
        d3 = pg4.evaluate("""()=>{function T(id){var e=document.getElementById(id); return e?String(e.textContent||'').trim():null;}
          var bx=document.getElementById('v217-dong-total'); var c=bx?getComputedStyle(bx):null;
          return {pay:T('v85-total-pay'), ts:(document.querySelector('.total-sticky .ts-v')||{}).textContent, fee:T('as-fee'), fs:T('fs-pay'), go:T('req-bar-go-t'),
            badge:bx?{hidden:bx.hidden,disp:c.display,txt:bx.textContent}:null, box:String(document.getElementById('v85-total-box').innerText||'').replace(/\\s+/g,' ').trim(),
            price:document.getElementById('req-price').value, min:(typeof currentMinFee==='function'?Number(currentMinFee()):null),
            dongOn:document.body.classList.contains('v217-dong-on'),
            prePay:(function(){var e=document.getElementById('v85-total-pay'); return e?getComputedStyle(e,'::before').content:null;})(),
            preTs:(function(){var e=document.querySelector('.total-sticky .ts-v'); return e?getComputedStyle(e,'::before').content:null;})(),
            preFee:(function(){var e=document.getElementById('as-fee'); return e?getComputedStyle(e,'::before').content:null;})(),
            preFs:(function(){var e=document.getElementById('fs-pay'); return e?getComputedStyle(e,'::before').content:null;})()};}""")
        ok("26 [390] ⑥ 동 단위 3단계 — 총액·심부름비·스티키 앞 '약' 표기 · '동 중심 기준' 배지 · 총액=심부름비+500 산술 유지",
           d3["fee"] == "4,000원" and d3["pay"] == "4,500원" and d3["ts"] == "4,500원"
           and d3["fs"] == "4,500원" and d3["dongOn"] and d3["prePay"] == '"약 "' and d3["preTs"] == '"약 "' and d3["preFee"] == '"약 "' and d3["preFs"] == '"약 "'
           and d3["badge"] and (not d3["badge"]["hidden"]) and d3["badge"]["txt"] == "동 중심 기준"
           and "동 중심 기준" in d3["box"], d3)
        pg4.screenshot(path="/workspace/work/v45226_local/v217_dong_step3_390.png")
        # ⑦ 최소금액 클램프 — 1,000 입력 후 blur → 입력값 == 최소 심부름비 == 내역 심부름비, 총액 = 최소+500
        pg4.click("#req-price"); pg4.wait_for_timeout(150); pg4.keyboard.press("Control+a"); pg4.keyboard.type("1000"); pg4.wait_for_timeout(300)
        pg4.keyboard.press("Tab"); pg4.wait_for_timeout(1000)
        c1 = pg4.evaluate("""()=>({price:String(document.getElementById('req-price').value||'').replace(/[^0-9]/g,''), sel:Number(typeof selectedPrice!=='undefined'?selectedPrice:0), fee:String(document.getElementById('as-fee').textContent||''), pay:String(document.getElementById('v85-total-pay').textContent||''), min:(typeof currentMinFee==='function'?Number(currentMinFee()):null), preFee:getComputedStyle(document.getElementById('as-fee'),'::before').content, prePay:getComputedStyle(document.getElementById('v85-total-pay'),'::before').content})""")
        mn = c1["min"] or 0
        ok("27 [390] ⑦ 최소금액 클램프 — 1,000 입력 → blur 뒤 입력값 = 최소 심부름비(%s) = 내역 심부름비 · 총액 = 최소+500" % mn,
           mn >= 3400 and c1["price"] == str(mn) and c1["sel"] == mn and c1["fee"] == "%s원" % format(mn, ",")
           and c1["pay"] == "%s원" % format(mn + 500, ",") and c1["preFee"] == '"약 "' and c1["prePay"] == '"약 "', c1)
        # 다른(역) 주소로 바꾸면 배지·약 제거
        pg4.evaluate("()=>{try{window.w79GoStep(1);}catch(e){}}"); pg4.wait_for_timeout(500)
        pg4.evaluate("()=>{try{window.addrApply('to',{name:'김포 사우역 2번 출구',val:'김포 사우역 2번 출구'});}catch(e){}}"); pg4.wait_for_timeout(1100)
        d4 = pg4.evaluate("""()=>{function B(id){var e=document.getElementById(id); return e?{hidden:e.hidden,disp:getComputedStyle(e).display}:null;}
          return {bTo:B('v217-dong-to'), bTotal:B('v217-dong-total'), pay:String(document.getElementById('v85-total-pay').textContent||''), guide:String((document.getElementById('price-guide-text')||{}).textContent||''), dongOn:document.body.classList.contains('v217-dong-on'), prePay:getComputedStyle(document.getElementById('v85-total-pay'),'::before').content};}""")
        ok("28 [390] ⑥ 역 주소로 바뀌면 배지 숨김 · 총액 '약' 제거 복원",
           d4["bTo"]["hidden"] and d4["bTotal"]["hidden"] and (not d4["dongOn"]) and d4["prePay"] != '"약 "' and ("약" in d4["guide"]), d4)
        ok("28b [390] pageerror 0 (동 단위·클램프)", len(errs4) == 0, errs4[:3])
        ctx4.close()

        # ══ E. ⑦ 번개픽 OFF 토스트 + 설정 시트/금지 다이얼로그 + AI 술 ══
        for W, H in ((390, 844), (360, 800)):
            ctx5, pg5 = new_mobile(b, base, W, H, geo=False); errs5 = []
            pg5.on("pageerror", lambda e: errs5.append("PAGEERR:" + str(e)[:220]))
            boot_clean(pg5, base); open_step1(pg5)
            to_step3(pg5, "김포 사우역 2번 출구", "김포 풍무역 1번 출구")
            # 번개픽 ON → OFF 토스트
            pg5.evaluate("()=>{try{window.v180ToggleFlash();}catch(e){}}"); pg5.wait_for_timeout(2600)
            pg5.evaluate("()=>{try{window.v180ToggleFlash();}catch(e){}}"); pg5.wait_for_timeout(420)
            t0 = pg5.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();var c=getComputedStyle(e);if(c.display==='none'||b.width<1)return null;return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right)};}
              function ov(a,x){if(!a||!x)return 0;return Math.round(Math.max(0,Math.min(a.r,x.r)-Math.max(a.l,x.l))*Math.max(0,Math.min(a.b,x.b)-Math.max(a.t,x.t)));}
              var t=R(document.getElementById('toast')); var out={show:document.getElementById('toast').classList.contains('show'), t:t, txt:String((document.getElementById('toast-msg')||{}).innerText||'').slice(0,40)};
              var map={prog:'#w79-progress', q1:'.quick-amt.v203-add[data-add="1000"]', q2:'.quick-amt.v203-add[data-add="2000"]', reco:'.v203-reco', sticky:'#w79-step3 > .total-sticky', total:'#v85-total-box', bar:'#req-bar', rep:'#v196-repeat-on'};
              for(var k in map){ var els=document.querySelectorAll(map[k]); var o=0; for(var i=0;i<els.length;i++){ o=Math.max(o, ov(t, R(els[i]))); } out['h_'+k]=o; }
              return out;}""")
            ok("29 [%d] ⑦ 번개픽 OFF 토스트 — 진행바·+1,000/+2,000/추천가·스티키·총액·하단 바 비침범(겹침 0px)" % W,
               t0["show"] and t0["t"] and all(t0["h_" + k] == 0 for k in ("prog", "q1", "q2", "reco", "sticky", "total", "bar", "rep")), t0)
            # 스크롤 360에서도
            pg5.evaluate("()=>{var m=document.getElementById('app-main'); m.scrollTop=360;}"); pg5.wait_for_timeout(400)
            pg5.evaluate("()=>{try{window.showToast('번개픽을 끄면 시간 무관 픽만 보여요','fast',1800);}catch(e){}}"); pg5.wait_for_timeout(380)
            t1 = pg5.evaluate("""()=>{function R(e){if(!e)return null;var b=e.getBoundingClientRect();var c=getComputedStyle(e);if(c.display==='none'||b.width<1)return null;return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right)};}
              function ov(a,x){if(!a||!x)return 0;return Math.round(Math.max(0,Math.min(a.r,x.r)-Math.max(a.l,x.l))*Math.max(0,Math.min(a.b,x.b)-Math.max(a.t,x.t)));}
              var t=R(document.getElementById('toast')); var out={show:document.getElementById('toast').classList.contains('show'), t:t};
              var map={prog:'#w79-progress', q1:'.quick-amt.v203-add[data-add="1000"]', q2:'.quick-amt.v203-add[data-add="2000"]', reco:'.v203-reco', sticky:'#w79-step3 > .total-sticky', total:'#v85-total-box', bar:'#req-bar'};
              for(var k in map){ var els=document.querySelectorAll(map[k]); var o=0; for(var i=0;i<els.length;i++){ o=Math.max(o, ov(t, R(els[i]))); } out['h_'+k]=o; }
              return out;}""")
            ok("30 [%d] ⑦ 번개픽 OFF 토스트(스크롤 360) — 위로 올라온 금액 버튼·진행바·스티키 비침범(겹침 0px)" % W,
               t1["show"] and t1["t"] and all(t1["h_" + k] == 0 for k in ("prog", "q1", "q2", "reco", "sticky", "total", "bar")), t1)
            # 설정 시트 · 금지 다이얼로그 버튼 뷰포트 안
            pg5.evaluate("()=>{try{window.openMySettings();}catch(e){}}"); pg5.wait_for_timeout(700)
            st = pg5.evaluate("""()=>{var m=document.getElementById('my-settings-modal'); if(!m)return null; var btn=[...m.querySelectorAll('button')].find(x=>x.textContent.trim()==='닫기');
              function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right)};}
              var sh=m.querySelector('.modal-sheet'); return {hidden:m.classList.contains('hidden'), btn:R(btn), sheet:R(sh), vh:window.innerHeight, vw:window.innerWidth, ov:getComputedStyle(sh).overflowY};}""")
            pg5.evaluate("()=>{try{closeModal('my-settings-modal');}catch(e){}}"); pg5.wait_for_timeout(400)
            pg5.evaluate("()=>{try{window.v194OpenProhibited();}catch(e){}}"); pg5.wait_for_timeout(700)
            pr = pg5.evaluate("""()=>{var m=document.getElementById('v194-prohibited'); if(!m)return null;
              function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right)};}
              return {hidden:m.classList.contains('hidden'), cancel:R(document.getElementById('v194-ph-cancel')), ok:R(document.getElementById('v194-ph-ok')), sheet:R(m.querySelector('.modal-sheet')), vh:window.innerHeight, vw:window.innerWidth};}""")
            pg5.evaluate("()=>{try{window.v194ProhibClose();}catch(e){}}"); pg5.wait_for_timeout(300)
            def inside(r, vw, vh):
                return r and r["t"] >= 0 and r["b"] <= vh and r["l"] >= 0 and r["r"] <= vw and r["b"] > r["t"]
            ok("31 [%d] ⑦ 설정 시트 '닫기' 버튼 뷰포트 안 (내부 스크롤 가능)" % W,
               st and (not st["hidden"]) and inside(st["btn"], st["vw"], st["vh"]) and st["sheet"]["t"] >= 0 and st["sheet"]["b"] <= st["vh"] and st["ov"] in ("auto", "scroll"), st)
            ok("32 [%d] ⑦ 금지 안내 다이얼로그 취소/확인 버튼 뷰포트 안" % W,
               pr and (not pr["hidden"]) and inside(pr["cancel"], pr["vw"], pr["vh"]) and inside(pr["ok"], pr["vw"], pr["vh"]), pr)
            ok("32b [%d] pageerror 0 (토스트·시트)" % W, len(errs5) == 0, errs5[:3])
            ctx5.close()

        # AI 상담 술 차단 (API + UI)
        import requests as _rq
        rr = _rq.post(base + "/api/ai/help", json={"q": "술"}, timeout=15)
        jd = rr.json() if rr.status_code == 200 else {}
        ok("33 [API] POST /api/ai/help {q:'술'} — 200 · blocked true · engine guard · 차단 안내 문구",
           rr.status_code == 200 and jd.get("ok") and jd.get("blocked") is True and jd.get("engine") == "guard" and "금지 품목" in str(jd.get("answer", "")), jd)
        ctx6, pg6 = new_mobile(b, base, 390, 844, geo=False); errs6 = []
        pg6.on("pageerror", lambda e: errs6.append("PAGEERR:" + str(e)[:220]))
        boot_clean(pg6, base)
        pg6.evaluate("()=>{try{switchTab('mypickgo');switchTab('mypickgo');openSub('cs');}catch(e){}}"); pg6.wait_for_timeout(900)
        pg6.fill("#bot-input", "술"); pg6.wait_for_timeout(200)
        pg6.evaluate("()=>{try{sendBotMsg();}catch(e){}}"); pg6.wait_for_timeout(2600)
        log = pg6.evaluate("()=>String((document.getElementById('bot-log')||{innerText:''}).innerText||'').replace(/\\s+/g,' ').trim()")
        ok("34 [390·UI] AI 상담 입력창에 '술' 입력 후 전송 — 실제 응답에 차단 안내('금지 품목') 표시",
           "금지 품목" in log and "안내할 수 없어요" in log, log[-260:])
        ok("34b [390] pageerror 0 (AI 상담)", len(errs6) == 0, errs6[:3])
        ctx6.close()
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
