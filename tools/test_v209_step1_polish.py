#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 — 올리기 1단계 색·순서·도메인·토스트 정리 영구 가드.

스쿨님 직접 지적(work/v45205_spec_notes.md 16·17·18·19번):
 1) 1단계 제목·입력·본문·금액 글씨가 전부 진한 남색(#032456)이라 파래 보임
    → 일반 글씨는 검정/차콜(#181A1F), 남색은 홈 히어로·로고 등 1% 포인트에만.
 2) '카톡·문자 캡처로 자동 채우기'가 남색 통짜 네모 + 남색 테두리 + 남색 글씨
    → 시그니처 노랑(#FEBC0B) 네모 + 차콜(#181A1F) 아이콘, 바깥 카드 테두리는 연회색(#E5E8EB).
 3) '자주 맡기는 일' 순서 → 1. 직거래 대신 픽업 · 2. 편의점·마트 · 3. 포장·카페 · 4. 세탁물·수선,
    아이콘 박스는 채움 0(투명) + 각 SVG 안쪽 작은 면/포인트에만 절제된 색.
 4) app.py 가게 링크 복사 옛 도메인(pickgo-3pb1.onrender.com) 0건 → pickrun.kr · APP_VERSION 4.5.226.
 5) 주소 확정 토스트 잘림('도착지 시 사우동' = '김포' 누락) → '도착지를 김포시 사우동으로 정했어요'.

실행: python3 tools/test_v209_step1_polish.py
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

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []
PROC = None
SHOT_DIR = os.environ.get("V209_SHOT_DIR", "")

NAVY = "rgb(3, 36, 86)"
CHARCOAL = "rgb(24, 26, 31)"

INIT_FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
              "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k)});localStorage.removeItem('pickrun_draft_v180');}catch(e){}"
              "try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){}}")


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
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr209-guard-")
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


def static_checks(base):
    html = src("templates/index.html")
    css = src("static/app.v45204.css")
    js = src("static/app.v45204.js")
    app = src("app.py")
    smoke = src("smoke_test.py")

    # 01) 자주 맡기는 일 순서 + 4개 SVG 색 포인트
    box = html.split('id="v198-use-box"')[1].split("</section>")[0]
    cats = re.findall(r'data-cat="([a-z]+)"', box)
    labels = [re.sub(r"\s+", " ", t).strip() for t in re.findall(r"<b>([^<]+)</b>", box)]
    svgs = re.findall(r"<svg[^>]*>(.*?)</svg>", box, re.S)
    accent_fills = []
    for sv in svgs:
        fills = re.findall(r'fill="(#[0-9A-Fa-f]{6})"', sv)
        strokes = re.findall(r'stroke="(#[0-9A-Fa-f]{6})"', sv)
        accent_fills.append(fills + strokes)
    ok("01 index.html '자주 맡기는 일' 순서 = 1.직거래 대신 픽업 · 2.편의점·마트 · 3.포장·카페 · 4.세탁물·수선",
       cats == ["pickup", "store", "cafe", "laundry"]
       and labels == ["직거래 대신 픽업", "편의점·마트", "포장·카페", "세탁물·수선"],
       {"cats": cats, "labels": labels})
    ok("02 4개 손그림 SVG 모두 안쪽 색 포인트 1개 이상(연노랑 채움 0 · 유니코드 이모지 0)",
       len(svgs) == 4 and all(len(a) >= 1 for a in accent_fills)
       and not any(c in ("#FFF4CC", "#FFF7D6", "#FFF8D6") for a in accent_fills for c in a)
       and not re.search(r"[\U0001F300-\U0001FAFF]", box),
       accent_fills)

    # 03) CSS 단일 규칙 값
    def has(s):
        return s in css
    ok("03 CSS — 1단계 제목·입력·바꾸기·도착점 차콜(#181A1F) · 일반 글씨 자리 #032456 0",
       ".v195-h {" in css and "font-size: 22px !important; font-weight: 800 !important; line-height: 1.3 !important; letter-spacing: -0.02em !important; color: #191F28 !important; margin: 0 0 10px !important; }" in css
       and ".v195-row input { height: 56px !important; min-height: 56px !important; font-size: 19px !important; font-weight: 800 !important; color: #181A1F !important; }" in css
       and ".v195-swap { color: #181A1F !important; font-weight: 800 !important; }" in css
       and ".v195-dot.to { background: #181A1F !important; border: 2px solid #181A1F !important; }" in css
       and "color: #032456 !important; margin: 0 0 8px !important" not in css
       and "font-weight: 800 !important; color: #032456 !important; }" not in css.split(".v195-row input {")[1][:140])
    ok("04 CSS — 캡처 카드 연회색(#E5E8EB) 1px 테두리 · h44 한 줄 · 아이콘 박스 #F2F4F6/#032456 · 제목 14/700 #191F28",
       "html body #tab-request #v180-cap-top { border: 1px solid #E5E8EB !important;" in css
       and "min-height: 44px !important; }" in css
       and "html body #tab-request #v180-cap-top .v180-cap-ic { background: #F2F4F6 !important; color: #032456 !important; }" in css
       and "html body #tab-request #v180-cap-top .v180-cap-ic svg { color: #032456 !important; stroke: #032456 !important; }" in css
       and "html body #tab-request #v180-cap-top .v180-cap-tx b { font-size: 14px !important; font-weight: 700 !important; color: #191F28 !important;" in css
       and "v180-cap-top .v180-cap-tx span { display: none !important; }" in css)
    ok("05 CSS — '자주 맡기는 일' 아이콘 박스 투명(채움 0) + 차콜 선화",
       "html body #w79-step1 .v198-use-box .v198-use .v198-use-ic { background: transparent !important; color: #181A1F !important; }" in css
       and "html body #w79-step1 .v198-use-box .v198-use .v198-use-ic svg { color: #181A1F !important; stroke: #181A1F !important; }" in css)

    # 06) app.py — 옛 도메인 0건 · pickrun.kr · APP_VERSION 4.5.226
    ok("06 app.py — 옛 도메인 onrender.com 0건 · 가게 링크 'https://pickrun.kr/?ref=shop' 1건",
       "onrender.com" not in app and app.count("https://pickrun.kr/?ref=shop") == 1
       and "pickgo-3pb1" not in app)
    ok("07 app.py — APP_VERSION = \"4.5.226\" · 라이브 /healthz 버전 일치",
       'APP_VERSION = "4.5.226"' in app
       and (json.loads(urllib.request.urlopen(base + "/healthz", timeout=10).read().decode()).get("version") == "4.5.226"),
       urllib.request.urlopen(base + "/healthz", timeout=10).read().decode()[:160])

    # 08) JS 토스트 — 시/동 살린 이름 + 새 문장 순서
    ok("08 JS — v209PlaceToastName(시/동 살림) + 토스트 문장 '도착지를 김포시 사우동으로 정했어요' · 옛 잘림 문장 0",
       "function v209PlaceToastName(name, road)" in js and "window.v209PlaceToastName = v209PlaceToastName" in js
       and 'toast75(tgtLabel + "를 " + shortName + (typeof josaRo === "function" ? josaRo(shortName) : "로") + " 정했어요", "arrive")' in js
       and "window.v200ShortPlaceName(name || road)" not in js)

    # 09) 캐시 우회 쿼리
    ok("09 캐시 우회 쿼리 ?v=45226&b=1 — index.html(CSS 1 · JS 2) · smoke_test · 구 쿼리 ?v=45208&b=1 0",
       html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2
       and "?v=45208&b=1" not in html and "?v=45208&b=1" not in smoke
       and "?v=45226&b=1&k=226&r=2" in smoke)


def boot(pg, base):
    pg.goto(base + "/?v=45226&b=1&k=226&r=2", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1500)
    pg.evaluate(INIT_FLAGS)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2200)


def open_request(pg):
    pg.click("#tab-center74")
    pg.wait_for_timeout(700)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)")
    pg.wait_for_timeout(1100)


def pick_addr(pg, which, query, want):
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
            if(i<0)return null;rows[i].click();return t[i].slice(0,70);}""", want)
    pg.wait_for_timeout(500)
    if pg.is_visible("#v591-cb-go"):
        pg.click("#v591-cb-go")
        pg.wait_for_timeout(900)
    return hit


def toast_text(pg):
    return pg.evaluate("()=>String((document.getElementById('toast')||{}).innerText||'').replace(/\\s+/g,' ').trim()")


def browser_checks(p, base):
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                        has_touch=True, locale="ko-KR", service_workers="block")
    ctx.add_init_script(INIT_FLAGS)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if (m.type == "error" and "Failed to load resource" not in (m.text or "")) else None)

    boot(pg, base)
    open_request(pg)

    # ── 10) 1단계 제목·입력 글씨 = 차콜(#181A1F), 남색 0 ──
    c1 = pg.evaluate(r"""()=>{
      const s=(sel)=>{const e=document.querySelector(sel); if(!e)return null; const c=getComputedStyle(e); return {col:c.color,bg:c.backgroundColor,bc:c.borderTopColor,fs:c.fontSize,fw:c.fontWeight};};
      return {hFrom:s('#v195-h-from'), hTo:s('#v195-h-to'), inFrom:s('#req-from'), inTo:s('#req-to'), swap:s('.v195-swap'),
        capBox:s('#v180-cap-top'), capIc:s('#v180-cap-top .v180-cap-ic'), capIco:s('#v180-cap-top .v180-cap-ic svg'), capB:s('#v180-cap-top .v180-cap-tx b'), capGo:s('#v180-cap-top .v180-cap-go'),
        feeK:s('#v193-fee .v193-k'), feeV:s('#v193-fee .v193-v'), feeT:s('#v193-fee-total'), ctaT:s('#req-bar-go-t')};}""")
    ok("10 [v4.5.226] 실화면 1단계 라벨(출발·도착)=#64748B 11.5/700 · 주소 입력 = #191F28 16/700 · 바꾸기 = 차콜 #4E5968 (남색 #032456 아님)",
       c1["hFrom"]["col"] == "rgb(100, 116, 139)" and c1["hTo"]["col"] == "rgb(100, 116, 139)"
       and c1["hFrom"]["fs"] == "11.5px" and c1["hFrom"]["fw"] == "700"
       and c1["inFrom"]["col"] == "rgb(25, 31, 40)" and c1["inTo"]["col"] == "rgb(25, 31, 40)"
       and c1["inFrom"]["fs"] == "16px" and c1["inFrom"]["fw"] == "700"
       and c1["swap"]["col"] == "rgb(78, 89, 104)"
       and NAVY not in (c1["hFrom"]["col"], c1["hTo"]["col"], c1["inFrom"]["col"], c1["inTo"]["col"], c1["swap"]["col"]),
       c1)

    # ── 11) 캡처 카드 [v4.5.226 톤다운] — 무테두리 연회색 면 + 작은 노란 아이콘 박스 + 차콜 제목 ──
    ok("11 [v4.5.226 최종] 실화면 캡처 카드 — 무테두리 #F2F3F6 · 아이콘 박스 #FFE08A/#032456 · 제목 16/800 #181A1F · '추천' 0",
       c1["capBox"]["bg"] == "rgb(242, 243, 246)" and c1["capIc"]["bg"] == "rgb(255, 224, 138)"
       and c1["capIc"]["col"] == NAVY and c1["capIco"]["col"] == NAVY
       and c1["capB"]["col"] == "rgb(24, 26, 31)" and c1["capB"]["fs"] == "16px" and c1["capB"]["fw"] == "800"
       and c1["capGo"]["col"] != NAVY,
       c1)

    # ── 12) '자주 맡기는 일' DOM 순서 + 4개 SVG 색 포인트 + 아이콘 박스 투명 ──
    tiles = pg.evaluate(r"""()=>[...document.querySelectorAll('#w79-step1 .v198-use')].map(b=>{
        const svg=b.querySelector('svg'), ic=b.querySelector('.v198-use-ic'); const cs=getComputedStyle(ic);
        const accents=[...svg.querySelectorAll('*')].flatMap(e=>['fill','stroke'].map(a=>e.getAttribute(a)).filter(v=>v&&v.startsWith('#')&&v.toLowerCase()!=='#181a1f'));
        return {cat:b.getAttribute('data-cat'), label:(b.innerText||'').trim(), icBg:cs.backgroundColor, icCol:cs.color, accents:accents};})""")
    ok("12 실화면 '자주 맡기는 일' 1번 = 직거래 대신 픽업 · 순서 [직거래 대신 픽업, 편의점·마트, 포장·카페, 세탁물·수선]",
       [t["cat"] for t in tiles] == ["pickup", "store", "cafe", "laundry"]
       and [t["label"] for t in tiles] == ["직거래 대신 픽업", "편의점·마트", "포장·카페", "세탁물·수선"],
       tiles)
    ok("13 실화면 4개 SVG 모두 색 포인트 존재 · 아이콘 박스 배경 투명(연노랑 채움 0) · 선화 차콜",
       len(tiles) == 4 and all(len(t["accents"]) >= 1 for t in tiles)
       and all(t["icBg"] == "rgba(0, 0, 0, 0)" for t in tiles)
       and all(t["icCol"] == CHARCOAL for t in tiles),
       tiles)

    # ── 14) 주소 확정 토스트 — '사우동' 법정동 행 → '도착지를 김포시 사우동으로 정했어요' ──
    pick_addr(pg, "from", "풍무역", "김포 풍무역")
    t_from = toast_text(pg)
    pick_addr(pg, "to", "사우동", "사우동")
    t1 = toast_text(pg)
    ok("14 '사우동' 확정 토스트 = '도착지를 김포시 사우동으로 정했어요' (시/동 살림 · '도착지 시' 잘림 0)",
       t1 == "도착지를 김포시 사우동으로 정했어요" and "도착지 시" not in t1 and "사우동으로 도착지를" not in t1,
       {"toast": t1})
    ok("15 '풍무역 1번 출구' 확정 토스트 = '출발지를 김포 풍무역 1번 출구로 정했어요' (역 이름 유지 · '1번 출구로'만 남던 잘림 0)",
       t_from == "출발지를 김포 풍무역 1번 출구로 정했어요", {"toast": t_from})

    # 역 행(김포 사우역 2번 출구)도 확인
    pick_addr(pg, "to", "사우역", "김포 사우역")
    t2 = toast_text(pg)
    ok("16 '사우역 2번 출구' 확정 토스트 = '도착지를 김포 사우역 2번 출구로 정했어요' ('2번 출구로'만 남던 잘림 0)",
       t2 == "도착지를 김포 사우역 2번 출구로 정했어요", {"toast": t2})

    # ── 17) 출발·도착 채운 뒤 1단계 전체 — 남색 글씨 0 · 금액·하단 CTA 차콜 ──
    pg.wait_for_timeout(500)
    scan = pg.evaluate(r"""()=>{
      const root=document.querySelector('#tab-request'); const navy=[]; let txt=0;
      for(const el of root.querySelectorAll('*')){
        const r=el.getBoundingClientRect(); const cs=getComputedStyle(el);
        if(r.width<2||r.height<2||cs.display==='none'||cs.visibility==='hidden') continue;
        const own=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(' ').trim();
        if(!own && el.tagName!=='INPUT') continue; txt++;
        if(cs.color==='rgb(3, 36, 86)') navy.push({tag:el.tagName,id:el.id,cls:String(el.className).slice(0,30),txt:own.slice(0,30)});
      }
      const g=(id)=>{const e=document.getElementById(id); return e?getComputedStyle(e).color:null;};
      return {txt:txt, navy:navy, feeTotal:g('v193-fee-total'), feeAmt:g('v193-fee-amt'), cta:g('req-bar-go-t'), step:Number(window.__w79Step)||0};}""")
    ok("17 실화면 주소 확정 뒤 1단계 — 남색(#032456) 글씨 0건 · 금액(심부름비·안심이용료·총 결제금액) 차콜 · 하단 CTA(v4.5.226 남색 버튼) 흰 글씨",
       len(scan["navy"]) == 0 and scan["step"] == 1
       and scan["feeTotal"] != NAVY and scan["feeAmt"] != NAVY and scan["cta"] != NAVY
       and scan["cta"] == "rgb(255, 255, 255)",
       scan)
    if SHOT_DIR:
        try:
            os.makedirs(SHOT_DIR, exist_ok=True)
            pg.screenshot(path=os.path.join(SHOT_DIR, "v209_step1_polish_390.png"))
        except Exception:
            pass

    ok("18 공통 — pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()
    b.close()


def main():
    print("v4.5.226 올리기 1단계 색·순서·도메인·토스트 정리 영구 가드 검증")
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    try:
        if not base:
            base = start_server()
        static_checks(base)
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
    print("v4.5.226 1단계 정리 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
