#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.208 — 올리기 1단계 → 금지 요청 인지 다이얼로그 → 2단계 진입 불가 P0 영구 가드.

  근본 원인: 금지 요청 인지 시트(#v194-prohibited)의 [확인] 버튼이 체크박스 'change' 이벤트로만
  풀리는 disabled 버튼이었고, 체크가 어느 경로로든(자동화·프로그램 입력 등) change 없이 들어오면
  [확인]이 영원히 비활성 → 클릭이 무음으로 무시(안내 문구 0) → 1단계에 머물고, 다시 '다음'을 누르면
  시트 밖(배경) 탭으로 시트가 닫혔다가 같은 시트가 다시 떠 '무한 반복'처럼 보였습니다.
  → [확인] 클릭 시 체크 상태를 그 자리에서 다시 읽고, 체크돼 있으면 1회 클릭에 곧바로 2단계로 갑니다.
    체크가 안 됐으면 2단계로 보내지 않고 이유 안내 문구(#v194-ph-err)를 보여 줍니다.

  이 가드가 실브라우저(Playwright)로 고정하는 것:
   1) 풍무역→사우역 (로컬 행) 1단계 → 다음 → 인지 시트 → 라벨 체크 → [확인] 1회 클릭 → 2단계 진입
   2) 풍무역→사우역 (카카오 행) 위와 동일 1회 클릭 진입
   3) '편의점·마트'(store) 선택 상태에서도 1회 클릭 진입
   4) 미체크 상태 [확인] 클릭 → 2단계 미진입 + 1단계 유지 + 이유 안내 문구 표시 → 이어서 체크 후 [확인] 1회로 진입
   5) 체크가 change 이벤트 없이 들어온 경우(속성만 체크)에도 [확인] 1회 클릭으로 2단계 진입 (5회 막힘 재발 0)
   6) 2단계 → 3단계 진입 가능
   7) 캐시 우회 쿼리 ?v=45221&b=1 (index.html · smoke_test) · pageerror/console error 0

실행: python3 tools/test_v208_step2_guard.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []
PROC = None
SHOT_DIR = os.environ.get("V208_SHOT_DIR", "")

INIT_FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
              "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k)});localStorage.removeItem('pickrun_draft_v180');}catch(e){}"
              "try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){}}")

# 카카오 행(지하철역 본체) 모사 — 실서버 좌표(v4.5.207 교정)와 같은 실측 좌표
KAKAO_PLACES = {
    "풍무역": [{"name": "풍무역 김포골드라인", "addr": "경기 김포시 김포대로 지하 710", "road": "김포대로 지하 710",
                "cat": "지하철,전철", "lat": 37.6124, "lng": 126.7324, "dist": 90}],
    "사우역": [{"name": "사우역 김포골드라인", "addr": "경기 김포시 김포대로 지하 852", "road": "김포대로 지하 852",
                "cat": "지하철,전철", "lat": 37.6203, "lng": 126.7198, "dist": 90}],
}


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr208-guard-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""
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


def route_places(route):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(route.request.url).query).get("q", [""])[0]
    items = []
    for k, v in KAKAO_PLACES.items():
        if k in q:
            items = v
            break
    route.fulfill(status=200, content_type="application/json",
                  body=json.dumps({"ok": True, "q": q, "items": items, "source": "kakao"}, ensure_ascii=False))


def static_checks():
    html = src("templates/index.html")
    js = src("static/app.v45204.js")
    smoke = src("smoke_test.py")
    ok("01 index.html — 인지 시트 안 이유 안내 문구 #v194-ph-err(role=alert) 추가 · 체크 문구 포함",
       'id="v194-ph-err"' in html and 'role="alert"' in html
       and "체크해야 다음 단계로 넘어갈 수 있어요" in html)
    ok("02 JS — [확인] 클릭 시 체크 상태를 즉석 재확인(prohibWarn194) · 체크 없이 disabled 버튼 클릭도 컨테이너로 받음(pointerEvents none)",
       "function prohibWarn194(" in js and 'pointerEvents=dis?"none":""' in js
       and 't.closest("#v194-prohibited .v194-ph-btns")' in js
       and 'else prohibWarn194();' in js
       and 'if(!ck||!ck.checked){prohibSync194();prohibWarn194();return;}' in js)
    ok("03 JS — 인지 확인 뒤 콜백이 없어도 submitFromBar 로 진행(1회 클릭 진입 보장) · 시트 열 때 안내 문구 초기화",
       'else{try{window.submitFromBar();}catch(e3){}}' in js
       and 'var er=$194("v194-ph-err");if(er)er.classList.add("hidden");' in js)
    ok("04 JS — tick194 가 시트 열림 동안 체크 상태를 주기 동기(change 이벤트 없이 체크돼도 [확인] 활성)",
       'if(pm&&!pm.classList.contains("hidden"))prohibSync194();' in js)
    ok("05 캐시 우회 쿼리 ?v=45221&b=1 — index.html(CSS 1 · JS 2) · smoke_test · 구 쿼리 ?v=45207&b=1 0",
       html.count("/static/app.v45204.css?v=45221&b=1&k=221&r=2") == 1
       and html.count("/static/app.v45204.js?v=45221&b=1&k=221&r=2") == 2
       and "?v=45207&b=1" not in html
       and "?v=45221&b=1&k=221&r=2" in smoke and "?v=45207&b=1" not in smoke)


def boot(pg, base):
    pg.goto(base + "/?v=45221&b=1&k=221&r=2", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1500)
    pg.evaluate(INIT_FLAGS)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)


def open_request(pg):
    pg.click("#tab-center74")
    pg.wait_for_timeout(700)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)")   # 직접 올리기
    pg.wait_for_timeout(1100)


def pick_addr(pg, which, query, want):
    """#req-* 클릭 → #af75-q 입력 → want 문자열이 있는 결과 행 클릭 → [이 주소로 하기] 클릭."""
    pg.click("#req-" + which)
    pg.wait_for_timeout(650)
    pg.click("#af75-q")
    pg.wait_for_timeout(120)
    pg.fill("#af75-q", query)
    pg.wait_for_function(
        "(w)=>[...document.querySelectorAll('#af75-list .af75-row')].some(function(r){return (r.innerText||'').indexOf(w)>=0;})",
        arg=want, timeout=12000)
    pg.wait_for_timeout(400)
    hit = pg.evaluate(
        """(w)=>{const rows=[...document.querySelectorAll('#af75-list .af75-row')];
            const t=rows.map(r=>(r.innerText||'').replace(/\\s+/g,' '));let i=t.findIndex(x=>x.indexOf(w)>=0);
            if(i<0)return null;rows[i].click();return t[i].slice(0,60);}""", want)
    pg.wait_for_timeout(500)
    if pg.is_visible("#v591-cb-go"):
        pg.click("#v591-cb-go")
        pg.wait_for_timeout(900)
    return hit


def dialog_state(pg):
    return pg.evaluate(r"""()=>{
      const m=document.getElementById('v194-prohibited'), ck=document.getElementById('v194-ph-checkin');
      const ok=document.getElementById('v194-ph-ok'), er=document.getElementById('v194-ph-err');
      const erVis=!!(er && !er.classList.contains('hidden') && getComputedStyle(er).display!=='none');
      return {step:Number(window.__w79Step)||0, open:m?!m.classList.contains('hidden'):false,
        ack:!!window.__v194ProhibAck, ck:ck?ck.checked:false, okDis:ok?ok.disabled:true,
        errVis:erVis, errTxt:er?String(er.innerText||'').trim():'',
        s2off:document.getElementById('w79-step2').classList.contains('w79-off'),
        s3off:document.getElementById('w79-step3').classList.contains('w79-off')};}""")


def open_dialog(pg, base, kakao=False):
    boot(pg, base)
    open_request(pg)
    hit_f = pick_addr(pg, "from", "풍무역", "풍무역 김포골드라인" if kakao else "김포 풍무역")
    hit_t = pick_addr(pg, "to", "사우역", "사우역 김포골드라인" if kakao else "김포 사우역")
    pg.wait_for_timeout(400)
    ready = pg.evaluate("()=>{const g=document.getElementById('req-bar-go');return !g.classList.contains('off')&&g.getAttribute('aria-disabled')==='false';}")
    pg.click("#req-bar-go")
    pg.wait_for_timeout(550)
    return hit_f, hit_t, ready


def browser_checks(p, base):
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                        has_touch=True, locale="ko-KR", service_workers="block")
    ctx.add_init_script(INIT_FLAGS)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if (m.type == "error" and "Failed to load resource" not in (m.text or "") and "nominatim" not in (m.text or "").lower()) else None)
    pg.route("**/api/place-search**", route_places)

    # ── 1) 로컬 행 풍무역→사우역: 다음 → 시트 → 라벨 체크 → [확인] 1회 클릭 → 2단계 ──
    hf, ht, ready = open_dialog(pg, base, kakao=False)
    d1 = dialog_state(pg)
    ok("06 [로컬 행] 풍무역→사우역 1단계 CTA 활성 · '다음' 클릭 → 금지 요청 인지 시트 열림(1단계 유지)",
       ready and hf and ht and d1["open"] and d1["step"] == 1, {"hf": hf, "ht": ht, "ready": ready, "d1": d1})
    pg.click("label.v194-ph-check")
    pg.wait_for_timeout(250)
    d2 = dialog_state(pg)
    pg.click("#v194-ph-ok")          # 단 1회 클릭
    pg.wait_for_timeout(800)
    d3 = dialog_state(pg)
    ok("07 [로컬 행] 체크 후 [확인] 1회 클릭 → 즉시 2단계 진입 · 시트 닫힘 · 인지 기록됨",
       d2["ck"] and not d2["okDis"] and d3["step"] == 2 and (not d3["open"]) and d3["ack"] and (not d3["s2off"]), {"d2": d2, "d3": d3})
    if SHOT_DIR:
        try:
            os.makedirs(SHOT_DIR, exist_ok=True)
            pg.screenshot(path=os.path.join(SHOT_DIR, "v208_step2_entered_390.png"))
        except Exception:
            pass

    # ── 6) 2단계 → 3단계 진입 ──
    pg.fill("#req-item", "케이크")
    pg.wait_for_timeout(500)
    pg.click("#req-bar-go")
    pg.wait_for_timeout(800)
    d4 = dialog_state(pg)
    ok("08 [로컬 행] 2단계에서 물건 입력('케이크') → '다음' → 3단계 진입(2단계 패널 off · 3단계 패널 on)",
       d4["step"] == 3 and d4["s2off"] and (not d4["s3off"]) and (not d4["open"]), d4)

    # ── 2) 카카오 행 풍무역→사우역: 동일 1회 클릭 진입 ──
    hf2, ht2, ready2 = open_dialog(pg, base, kakao=True)
    e1 = dialog_state(pg)
    pg.click("label.v194-ph-check")
    pg.wait_for_timeout(250)
    pg.click("#v194-ph-ok")
    pg.wait_for_timeout(800)
    e2 = dialog_state(pg)
    ok("09 [카카오 행] 풍무역→사우역(지하철역 본체 행) → 시트 → 체크 → [확인] 1회 클릭 → 2단계 진입",
       ready2 and hf2 and ht2 and e1["open"] and e1["step"] == 1 and e2["step"] == 2 and (not e2["open"]) and e2["ack"],
       {"hf": hf2, "ht": ht2, "e1": e1, "e2": e2})

    # ── 3) '편의점·마트' 선택 상태에서도 1회 클릭 진입 ──
    boot(pg, base)
    open_request(pg)
    pick_addr(pg, "from", "풍무역", "김포 풍무역")
    pick_addr(pg, "to", "사우역", "김포 사우역")
    pg.wait_for_timeout(400)
    pg.click('#w79-step1 .v198-use[data-cat="store"]')
    pg.wait_for_timeout(600)
    item_val = pg.evaluate("()=>String((document.getElementById('req-item')||{}).value||'')")
    pg.click("#req-bar-go")
    pg.wait_for_timeout(550)
    f1 = dialog_state(pg)
    pg.click("label.v194-ph-check")
    pg.wait_for_timeout(250)
    pg.click("#v194-ph-ok")
    pg.wait_for_timeout(800)
    f2 = dialog_state(pg)
    ok("10 [편의점·마트 선택] 시트 → 체크 → [확인] 1회 클릭 → 2단계 진입(물건칸 '편의점·마트 …' 채워짐)",
       "편의점" in item_val and f1["open"] and f1["step"] == 1 and f2["step"] == 2 and (not f2["open"]) and f2["ack"],
       {"item": item_val, "f1": f1, "f2": f2})

    # ── 4) 미체크 상태 [확인] 클릭 → 미진입 + 이유 안내 문구 → 이어서 체크 후 1회 클릭 진입 ──
    boot(pg, base)
    open_request(pg)
    pick_addr(pg, "from", "풍무역", "김포 풍무역")
    pick_addr(pg, "to", "사우역", "김포 사우역")
    pg.wait_for_timeout(400)
    pg.click("#req-bar-go")
    pg.wait_for_timeout(550)
    ok_box = pg.evaluate("()=>{const r=document.getElementById('v194-ph-ok').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};}")
    pg.mouse.click(ok_box["x"], ok_box["y"])        # 비활성 [확인] 자리 실제 좌표 클릭
    pg.wait_for_timeout(500)
    g1 = dialog_state(pg)
    ok("11 [미체크] [확인] 클릭 → 2단계 미진입(1단계 유지 · 시트 열림 · 인지 기록 0) + 이유 안내 문구 표시",
       g1["step"] == 1 and g1["open"] and (not g1["ack"]) and g1["errVis"] and "체크" in g1["errTxt"], g1)
    pg.click("label.v194-ph-check")
    pg.wait_for_timeout(250)
    g2 = dialog_state(pg)
    pg.click("#v194-ph-ok")                          # 이어서 단 1회 클릭
    pg.wait_for_timeout(800)
    g3 = dialog_state(pg)
    ok("12 [미체크→체크] 안내 뒤 라벨 체크 → [확인] 1회 클릭 → 2단계 진입 · 안내 문구 닫힘(잠금 먹통 0)",
       g2["ck"] and (not g2["okDis"]) and g3["step"] == 2 and (not g3["open"]) and g3["ack"] and (not g3["errVis"]),
       {"g2": g2, "g3": g3})

    # ── 5) change 이벤트 없이(속성만 체크) [확인] 1회 클릭 → 2단계 (5회 막힘 재발 0) ──
    boot(pg, base)
    open_request(pg)
    pick_addr(pg, "from", "풍무역", "김포 풍무역")
    pick_addr(pg, "to", "사우역", "김포 사우역")
    pg.wait_for_timeout(400)
    pg.click("#req-bar-go")
    pg.wait_for_timeout(550)
    pg.evaluate("()=>{document.getElementById('v194-ph-checkin').checked=true;}")   # change 이벤트 없음
    pg.mouse.click(ok_box["x"], ok_box["y"])
    pg.wait_for_timeout(800)
    h1 = dialog_state(pg)
    ok("13 [change 없는 체크] 속성만 체크된 상태에서 [확인] 1회 클릭 → 2단계 진입 (5회 반복 막힘 재발 0)",
       h1["step"] == 2 and (not h1["open"]) and h1["ack"], h1)

    ok("14 공통 — pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()
    b.close()


def main():
    print("v4.5.208 올리기 2단계 진입 불가 P0 영구 가드 검증")
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    try:
        static_checks()
        if not base:
            base = start_server()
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
    print("v4.5.208 2단계 진입 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
