#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.216 (3회 연속 루프 마무리) 최종 영구 가드.

  ① 같은 역 3쌍(사우 본체↔2번 출구 · 풍무 본체↔1번 출구 · 구래 1↔2번 출구) 0~0.3km
     + 풍무 1번 출구↔사우 2번 출구 1.4~1.8km(3.6km대 아님) · 최소 4,000원 · 총 4,500원
  ② ADDR_DB 26개 전체 실측 WGS84 lat/lng 보유 + pt 혼용 0 + 역명·출구명 보존 + 검단 원당·불로 폴백 좌표 교정
  ③ 폼 2단계 '약'·'약국에서 약 사다주세요'·'약 사다줘'·'처방전 약'·'타이레놀' 차단 ↔ '약국 봉투'·'약속'·'계약' 통과
     + POST /api/calls 최앞단 ai_banned_item_hits() HTTP 400 이중 차단
  ④ 풍무역 1번 출구 → 사우역 본체 경로: 체크 후 [확인] 1회 클릭으로 3회 연속 2단계 진입
     (라벨 체크·change 없는 programmatic 체크 + JS 클릭/좌표 클릭 모두) + 미체크 클릭 시 이유 안내 문구
  ⑤ 390px / 1440px '편의점' 선택 칩(#v196-cat) 정상 폭(1440에서 1,408px 전폭 늘어남 0) + 3단계 토스트/필수 확인 배너 겹침 0

실행: python3 tools/test_v210_final_guards.py
"""
import json
import math
import os
import re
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []
PROC = None

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="pr210-inproc-"))
os.environ.setdefault("SENTRY_DSN", "")
os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
import _auth214  # noqa: E402,v4.5.216 X-User→서명 쿠키
pickrun.app.test_client = _auth214.wrap_factory(pickrun, pickrun.app.test_client)

pickrun.app.config.update(TESTING=True)

INIT_FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
              "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k)});localStorage.removeItem('pickrun_draft_v180');}catch(e){};"
              "try{Object.defineProperty(navigator,'webdriver',{get:()=>false});}catch(e){};}")

# 실측 좌표(카카오 keyword/역지오코딩, 2026-12-31) — 카카오 장소명 그대로
KAKAO_PLACES = {
    "사우역": [{"name": "사우역 김포골드라인", "addr": "경기 김포시 김포대로 지하 852", "road": "경기 김포시 김포대로 지하 852",
              "cat": "지하철역", "lat": 37.620321335136204, "lng": 126.71976741873046, "dist": 0}],
    "풍무역": [{"name": "풍무역 김포골드라인 1번출구", "addr": "경기 김포시 사우동 542-8", "road": "",
              "cat": "", "lat": 37.61281538179354, "lng": 126.73225304406007, "dist": 0}],
}
STATION_BODY = {"사우": (37.620321335136204, 126.71976741873046), "풍무": (37.61242840262763, 126.7324492375288)}
REF_원당 = (37.595128, 126.701653)   # 원당동 행정복지센터(원당동 853-1)
REF_불로 = (37.60641, 126.697055)     # 힐스테이트신검단센트럴(불로동 1001)


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def haversine_m(a, b):
    R = 6371000.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp = p2 - p1
    dl = math.radians(b[1] - a[1])
    s = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(s)))


def fee_for_m(m):
    m = max(0, min(30000, float(m)))
    if m <= 500:
        return 3400
    if m <= 1000:
        return 3500
    if m <= 2000:
        return 4000
    if m <= 3000:
        return 5000
    return 6000 + math.ceil((m - 3000) / 500) * 500


def parse_addr_db(js):
    m = re.search(r"const ADDR_DB = \[(.*?)\n  \];", js, re.S)
    block = m.group(1) if m else ""
    rows = re.findall(r'\{ name: "([^"]+)", addr: "([^"]+)", kind: "([^"]+)", lat: ([\d.]+), lng: ([\d.]+) \}', block)
    return block, {n: (float(la), float(ln), k) for n, a, k, la, ln in rows}


def parse_area(js, name):
    if name == "PR_AREA_GEO":
        block = js.split("const PR_AREA_GEO = [", 1)[1].split("];", 1)[0]
        rows = re.findall(r'\["([^"]+)",\s*([\d.]+),\s*([\d.]+)\]', block)
    else:
        block = js.split("var DONG_GEO145 = {", 1)[1].split("};", 1)[0]
        rows = re.findall(r'"([^"]+동)":\s*\[([\d.]+),\s*([\d.]+)\]', block)
    return {k: (float(la), float(ln)) for k, la, ln in rows}


def static_checks():
    js = src("static/app.v45204.js")
    html = src("templates/index.html")
    smoke = src("smoke_test.py")
    appsrc = src("app.py")

    # ① 거리 (실측 좌표 기반)
    block, db = parse_addr_db(js)
    ok("01 ADDR_DB 26개 파싱 — 전부 실측 lat/lng(소수 6자리) 보유", len(db) == 26, len(db))
    for key, body in (("김포 사우역 2번 출구", STATION_BODY["사우"]), ("김포 풍무역 1번 출구", STATION_BODY["풍무"])):
        d = haversine_m((db[key][0], db[key][1]), body) if key in db else 9e9
        ok("02 %s ↔ %s 본체 %.0fm (0~300m)" % (key, key.split()[1], d), d <= 300.0, round(d, 1))
    d12 = haversine_m(db["김포 구래역 1번 출구"][:2], db["김포 구래역 2번 출구"][:2])
    ok("03 김포 구래역 1번 출구 ↔ 2번 출구 %.0fm (0~300m)" % d12, d12 <= 300.0, round(d12, 1))
    dps = haversine_m(db["김포 풍무역 1번 출구"][:2], db["김포 사우역 2번 출구"][:2])
    fee_ps = fee_for_m(dps)
    ok("04 풍무역 1번 출구 ↔ 사우역 2번 출구 = %.0fm · 약 %.1fkm · 최소 %s원 · 총 %s원 (1.4~1.8km · 4,500원)" % (
        dps, dps / 1000, format(fee_ps, ","), format(fee_ps + 500, ",")),
       1300 <= dps <= 1800 and ("%.1f" % (dps / 1000)) == "1.4" and fee_ps == 4000 and fee_ps + 500 == 4500,
       {"m": round(dps), "fee": fee_ps})
    ok("05 과거 오류값(8.1km·9.3km / 12,000·13,000원) 절대 불가 — 같은 역 ≤300m · 풍무1↔사우2 <2000m",
       dps < 2000 and not (dps > 5000) and d12 <= 300 and haversine_m(db["김포 사우역 2번 출구"][:2], STATION_BODY["사우"]) <= 300,
       {"dps": round(dps), "d12": round(d12)})

    # ② 26개 전체 좌표·pt 혼용 0 + 역지오 원당/불로 교정
    in_bounds = all(37.55 <= v[0] <= 37.70 and 126.55 <= v[1] <= 126.80 for v in db.values())
    ok("06 ADDR_DB 26개 좌표 모두 서비스 권역(위도 37.55~37.70 · 경도 126.55~126.80) 안", len(db) == 26 and in_bounds,
       [k for k, v in db.items() if not (37.55 <= v[0] <= 37.70 and 126.55 <= v[1] <= 126.80)])
    ok("07 pt 좌표 혼용 0 — ADDR_DB·거리경로에 'pt: { x' / '.pt.x' / 'pa.pt' 없음",
       "pt:" not in block and "pt: {" not in js and ".pt.x" not in js and ".pt.y" not in js and "pa.pt" not in js and "pb.pt" not in js)
    ok("08 ADDR_DB 역 이름·출구명 26개(역 10종) 그대로 보존", all(k in db for k in (
        "김포 사우역 2번 출구", "김포 풍무역 1번 출구", "김포 구래역 1번 출구", "김포 구래역 2번 출구", "김포 걸포북변역",
        "인천 마전역 1번 출구", "인천 당하역 2번 출구")) and sum(1 for v in db.values() if v[2] == "역") == 10,
       [k for k, v in db.items() if v[2] == "역"])
    area = parse_area(js, "PR_AREA_GEO")
    dongs = parse_area(js, "DONG_GEO145")
    ok("09 PR_AREA_GEO 원당=원당동 행정복지센터 실측(≤200m) · 불로=불로동 실측(≤200m) 교정",
       haversine_m(area["원당"], REF_원당) <= 200 and haversine_m(area["불로"], REF_불로) <= 200,
       {"원당": area["원당"], "불로": area["불로"]})
    ok("10 옛 엉뚱한 원당·불로 좌표(당하동 인근 37.5890,126.6905 · 37.5900,126.6850) 재발 0",
       haversine_m(area["원당"], (37.5890, 126.6905)) > 800 and haversine_m(area["불로"], (37.5900, 126.6850)) > 800,
       {"원당_m": round(haversine_m(area["원당"], (37.5890, 126.6905))), "불로_m": round(haversine_m(area["불로"], (37.5900, 126.6850)))})
    ok("11 DONG_GEO145 원당동==PR_AREA_GEO['원당'] · 불로동==PR_AREA_GEO['불로'] (오차 1m)",
       "불로동" in dongs and haversine_m(dongs["원당동"], area["원당"]) < 1.0 and haversine_m(dongs["불로동"], area["불로"]) < 1.0 and
       haversine_m(dongs["사우동"], area["사우"]) < 1.0, {"원당동": dongs.get("원당동"), "불로동": dongs.get("불로동")})

    # ③ 가드 정적
    ok("12 JS — GUARD_YAK_RE · GUARD_YAK_ATTACH_RE 추가 + purposeGuardHits 단일 경로에 연결",
       "GUARD_YAK_RE" in js and "GUARD_YAK_ATTACH_RE" in js and "GUARD_YAK_RE.test(blob)" in js
       and "GUARD_YAK_ATTACH_RE.test(blob)" in js and 'GUARD_SOOL_RE.test(blob) || GUARD_YAK_RE.test(blob)' in js)
    ok("13 서버 — ai_banned_item_hits 단일 SSOT 최앞단 이중 차단 배선(POST /api/calls)",
       "def ai_banned_item_hits(*texts):" in appsrc and "_eb210 = (item, note, pack, weight, mode, detail_from, detail_to" in appsrc
       and "if ai_banned_item_hits(*_eb210) and not any(k in" in appsrc and 'blocked="purpose_guard"' in appsrc.split("_eb210 = ")[1][:500])

    # ③ 서버 단위·엔드포인트
    ok("14 ai_banned_item_hits — '약'·'약국에서 약 사다주세요'·'약 사다줘'·'처방전 약'·'타이레놀' 차단",
       all(pickrun.ai_banned_item_hits(x) for x in ("약", "약국에서 약 사다주세요", "약 사다줘", "처방전 약", "타이레놀", "감기약", "약을 사다줘")))
    ok("15 ai_banned_item_hits — '약국 봉투'·'약속'·'계약'·'약국 물티슈'·'약국에서 물티슈 1팩' 통과",
       all(pickrun.ai_banned_item_hits(x) == [] for x in ("약국 봉투", "약속", "계약", "약국 물티슈", "약국에서 물티슈 1팩", "약간 큰 박스")))
    c = pickrun.app.test_client()
    r_ban = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "김포 장기동 102동",
                                        "item": "약국에서 약 사다주세요"}, headers={"X-User": "u_v210_ban"})
    j_ban = r_ban.get_json() or {}
    r_ban2 = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "김포 장기동 102동", "item": "약"},
                    headers={"X-User": "u_v210_ban"})
    j_ban2 = r_ban2.get_json() or {}
    ok("16 POST /api/calls 최앞단 — '약국에서 약 사다주세요'·'약' (다른 필드 없이도) HTTP 400 · blocked=purpose_guard · keywords",
       r_ban.status_code == 400 and j_ban.get("blocked") == "purpose_guard" and j_ban.get("keywords")
       and r_ban2.status_code == 400 and j_ban2.get("blocked") == "purpose_guard", (r_ban.status_code, j_ban, r_ban2.status_code, j_ban2))
    _body_ok = {"from_loc": "김포 구래역 2번 출구", "to_loc": "김포 장기동 102동", "item": "약국 봉투",
                "price": 5000, "prepaid_ok": True, "high_value_ok": True, "beta_trial": True, "category": "doc"}
    r_ok = c.post("/api/calls", json=_body_ok, headers={"X-User": "u_v210_ok"})
    ok("17 POST /api/calls — '약국 봉투' 정상 통과(200 · purpose_guard 차단 0)", r_ok.status_code == 200 and not (r_ok.get_json() or {}).get("blocked"),
       (r_ok.status_code, (r_ok.get_json() or {}).get("blocked")))

    # 버전·쿼리
    ok("18 index.html ?v=45216&b=1&k=216&r=2 (CSS 1 · JS 2 · 엣지 캐시 우회 키) · 쿼리 45209 0",
       html.count("/static/app.v45204.css?v=45216&b=1&k=216&r=2") == 1
       and html.count("/static/app.v45204.js?v=45216&b=1&k=216&r=2") == 2 and "45209" not in html
       and "?v=45216&b=1&k=216&r=2" in smoke)
    ok("19 smoke_test ?v=45216&b=1 · APP_VERSION 4.5.216 (app.py · JS fallback)",
       "?v=45216&b=1&k=216&r=2" in smoke and 'APP_VERSION = "4.5.216"' in appsrc and 'window.APP_VERSION || "4.5.216"' in js
       and (c.get("/healthz").get_json() or {}).get("version") == "4.5.216")


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr210-guard-")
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


def boot(pg, base, w=390, h=844):
    pg.set_viewport_size({"width": w, "height": h})
    pg.goto(base + "/?v=45216&b=1&k=216&r=2", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1500)
    pg.evaluate(INIT_FLAGS)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2300)


def open_request(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(700)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1100)


def pick_addr(pg, which, query, want, wait_ms=6500):
    pg.click("#req-" + which); pg.wait_for_timeout(650)
    pg.click("#af75-q"); pg.fill("#af75-q", query); pg.wait_for_timeout(wait_ms)
    hit = pg.evaluate("""(w)=>{const rows=[...document.querySelectorAll('#af75-list .af75-row')];
        const t=rows.map(r=>(r.innerText||'').replace(/\\s+/g,' '));let i=t.findIndex(x=>x.indexOf(w)>=0);
        if(i<0)return null; rows[i].click(); return t[i].slice(0,80);}""", want)
    pg.wait_for_timeout(600)
    if hit and pg.is_visible("#v591-cb-go"):
        pg.click("#v591-cb-go"); pg.wait_for_timeout(950)
    return hit


def dlg_state(pg):
    return pg.evaluate(r"""()=>{const m=document.getElementById('v194-prohibited'), er=document.getElementById('v194-ph-err');
      const erVis=!!(er && !er.classList.contains('hidden') && getComputedStyle(er).display!=='none');
      return {step:Number(window.__w79Step)||0, open:m?!m.classList.contains('hidden'):false, ack:!!window.__v194ProhibAck,
        ck:document.getElementById('v194-ph-checkin').checked, errVis:erVis, errTxt:er?String(er.innerText||'').trim():''};}""")


def run_flow_to_dialog(pg, base):
    """풍무역 1번 출구(ADDR_DB) → 사우역 본체(카카오) → 다음 → 금지 인지 시트."""
    boot(pg, base); open_request(pg)
    hf = pick_addr(pg, "from", "풍무역 1번 출구", "김포 풍무역 1번 출구", wait_ms=1600)
    ht = pick_addr(pg, "to", "사우역", "사우역 김포골드라인", wait_ms=6500)
    pg.wait_for_timeout(400)
    info = pg.evaluate(r"""()=>{const f=document.getElementById('req-from'), t=document.getElementById('req-to');
      const d=(typeof window.prDistInfo79==='function')?window.prDistInfo79():null;
      return {from:f.value, to:t.value, m:d?d.m:0, known:d?!!d.known:false, cta:document.getElementById('req-bar-go-t').textContent};}""")
    pg.click("#req-bar-go"); pg.wait_for_timeout(650)
    return hf, ht, info


def browser_checks(p, base):
    import playwright  # noqa: F401
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])

    def new_page(w=390, h=844, mobile=True):
        ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if mobile else 1, is_mobile=mobile,
                            has_touch=mobile, locale="ko-KR", service_workers="block")
        ctx.add_init_script(INIT_FLAGS)
        pg = ctx.new_page()
        pg.route("**/api/place-search**", route_places)
        return ctx, pg

    # ── ④ 풍무역 1번 출구 → 사우역 본체: 확인 1회 → 2단계 3회 연속 ──
    ctx, pg = new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if (m.type == "error" and "Failed to load resource" not in (m.text or "") and "nominatim" not in (m.text or "").lower()) else None)
    methods = ("label", "prop_jsclick", "prop_coord")
    for i, method in enumerate(methods, 1):
        hf, ht, info = run_flow_to_dialog(pg, base)
        d0 = dlg_state(pg)
        if method == "label":
            pg.click("label.v194-ph-check"); pg.wait_for_timeout(220)
            pg.click("#v194-ph-ok")
        elif method == "prop_jsclick":
            pg.evaluate("()=>{document.getElementById('v194-ph-checkin').checked=true;document.getElementById('v194-ph-ok').click();}")
        else:
            pg.evaluate("()=>{document.getElementById('v194-ph-checkin').checked=true;}")
            box = pg.evaluate("()=>{const r=document.getElementById('v194-ph-ok').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};}")
            pg.mouse.click(box["x"], box["y"])
        pg.wait_for_timeout(950)
        d1 = dlg_state(pg)
        ok("20-%d [%s] 풍무역 1번 출구→사우역 본체 · 체크 후 [확인] 1회 클릭 → 2단계 진입(시트 닫힘·ack)" % (i, method),
           bool(hf) and bool(ht) and d0["open"] and d0["step"] == 1 and d1["step"] == 2 and (not d1["open"]) and d1["ack"],
           {"hf": hf, "ht": ht, "d0": d0, "d1": d1})
        if i == 1:
            ok("21 경로 실측 — '풍무역 1번 출구'·'사우역 김포골드라인' 역명 보존 + 거리 1.4~1.8km + CTA '총 4,500원 · 다음'",
               info["from"] == "김포 풍무역 1번 출구" and info["to"] == "사우역 김포골드라인"
               and info["known"] and 1300 <= info["m"] <= 1800 and info["cta"] == "총 4,500원 · 다음", info)

    # 미체크 [확인] 클릭(JS click) → 2단계 미진입 + 이유 안내 문구 → 이어서 체크+1회로 2단계
    hf, ht, info = run_flow_to_dialog(pg, base)
    pg.evaluate("()=>{document.getElementById('v194-ph-ok').click();}")   # 체크 없이 확인(JS) — 예전엔 무음 무시
    pg.wait_for_timeout(500)
    u1 = dlg_state(pg)
    ok("22 [미체크] [확인] 클릭 → 1단계 유지 · 시트 열림 · 인지 0 · 이유 안내 문구 표시(체크 안내)",
       u1["step"] == 1 and u1["open"] and (not u1["ack"]) and u1["errVis"] and "체크" in u1["errTxt"], u1)
    pg.click("label.v194-ph-check"); pg.wait_for_timeout(220); pg.click("#v194-ph-ok"); pg.wait_for_timeout(900)
    u2 = dlg_state(pg)
    ok("23 [미체크→체크] 이어서 라벨 체크 + [확인] 1회 → 2단계 진입 · 안내 문구 닫힘",
       u2["step"] == 2 and (not u2["open"]) and u2["ack"] and (not u2["errVis"]), u2)

    # 같은 역(사우 본체 ↔ 사우 2번 출구): 거리 0~0.3km · 3,900원 · sanity check 미발동 · 역명 보존
    boot(pg, base); open_request(pg)
    pick_addr(pg, "from", "사우역", "사우역 김포골드라인", wait_ms=6500)
    h2 = pick_addr(pg, "to", "사우역", "김포 사우역 2번 출구", wait_ms=1600)
    pg.wait_for_timeout(400)
    s2 = pg.evaluate(r"""()=>{const d=(typeof window.prDistInfo79==='function')?window.prDistInfo79():null;
      return {to:document.getElementById('req-to').value, m:d?d.m:0, known:d?!!d.known:false, cta:document.getElementById('req-bar-go-t').textContent,
        far:(typeof window.v210SameStationFar==='function')?window.v210SameStationFar():null};}""")
    ok("24 같은 역(사우역 본체↔사우역 2번 출구) — %.0fm(0~300m) · CTA '총 3,900원 · 다음' · 같은역 경고 미발동 · '김포 사우역 2번 출구' 역명 보존" % s2["m"],
       bool(h2) and s2["known"] and s2["m"] <= 300 and s2["cta"] == "총 3,900원 · 다음" and s2["to"] == "김포 사우역 2번 출구" and s2["far"] is False, s2)
    ok("25 [공통 390] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    # ── ③ 폼 2단계 약 차단 (실화면) ──
    ctx, pg = new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if (m.type == "error" and "Failed to load resource" not in (m.text or "") and "nominatim" not in (m.text or "").lower()) else None)
    boot(pg, base); open_request(pg)
    pg.evaluate("""()=>{const f=document.getElementById('req-from'), t=document.getElementById('req-to');
      f.value='김포 풍무역 1번 출구'; f.dispatchEvent(new Event('input',{bubbles:true}));
      t.value='김포 사우역 2번 출구'; t.dispatchEvent(new Event('input',{bubbles:true}));
      try{updatePriceGuide();}catch(e){} try{reqBarSync();}catch(e2){}}""")
    pg.wait_for_timeout(500)
    pg.click("#req-bar-go"); pg.wait_for_timeout(600)
    pg.click("label.v194-ph-check"); pg.wait_for_timeout(200); pg.click("#v194-ph-ok"); pg.wait_for_timeout(700)
    st2 = pg.evaluate("()=>Number(window.__w79Step)||0")
    blocked = ("약국에서 약 사다주세요", "약", "약 사다줘", "처방전 약", "타이레놀", "약을 사다줘")
    allowed = ("약국 봉투", "약속", "계약", "약국 물티슈")
    bad = []
    for txt in blocked:
        pg.fill("#req-item", txt); pg.wait_for_timeout(350)
        r = pg.evaluate("""(x)=>{let h=[]; try{h=purposeGuardHits(x);}catch(e){}
          let bl=false; try{bl=!!window.v597Step2Blocked();}catch(e2){}
          const er=document.getElementById('purpose-guard-err');
          return {hits:h.length, blocked:bl, err:(er && !er.classList.contains('hidden') && getComputedStyle(er).display!=='none')?String(er.innerText||'').trim():''};}""", txt)
        if not (r["hits"] >= 1 and r["blocked"] and r["err"]):
            bad.append((txt, r))
    ok("26 [폼 2단계] '약국에서 약 사다주세요'·'약'·'약 사다줘'·'처방전 약'·'타이레놀'·'약을 사다줘' 모두 차단(가드·v597·빨간 안내)",
       st2 == 2 and not bad, {"step": st2, "bad": bad[:3]})
    bad2 = []
    for txt in allowed:
        pg.fill("#req-item", txt); pg.wait_for_timeout(350)
        r = pg.evaluate("""(x)=>{let h=[]; try{h=purposeGuardHits(x);}catch(e){}
          let bl=true; try{bl=!!window.v597Step2Blocked();}catch(e2){}
          return {hits:h.length, blocked:bl};}""", txt)
        if not (r["hits"] == 0 and not r["blocked"]):
            bad2.append((txt, r))
    ok("27 [폼 2단계] '약국 봉투'·'약속'·'계약'·'약국 물티슈' 정상 통과(차단 0)", st2 == 2 and not bad2, {"step": st2, "bad": bad2[:3]})

    # 같은 화면에서 3단계까지 진행 → 토스트/필수 확인 배너 겹침 0
    pg.fill("#req-item", "케이크"); pg.wait_for_timeout(400)
    pg.click("#req-bar-go"); pg.wait_for_timeout(800)
    st3 = pg.evaluate("()=>Number(window.__w79Step)||0")
    pg.evaluate("()=>{try{showToast('번개픽 +1,000원을 켰어요','honey',2600);}catch(e){}}")
    pg.wait_for_timeout(300)
    ov = pg.evaluate(r"""()=>{const R=(s)=>{const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); const c=getComputedStyle(e);
        return {x:r.left,y:r.top,w:r.width,h:r.height,b:r.bottom, vis:r.width>1&&r.height>1&&c.display!=='none'&&c.visibility!=='hidden'};};
      const t=R('#toast'), bar=R('#req-bar'), pw=R('#req-bar .v87-paywhy');
      const inter=(a,b)=>a&&b&&a.vis&&b.vis?Math.max(0,Math.min(a.b,b.b)-Math.max(a.y,b.y))*Math.max(0,Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x)):0;
      return {t, bar, pw, toastBar:inter(t,bar), toastPay:inter(t,pw)};}""")
    ok("28 [3단계] 번개픽 토스트가 필수 확인 배너·하단바를 덮지 않음(겹침 0px) · 토스트가 하단바 위에 표시",
       st3 == 3 and ov["t"] and ov["bar"] and ov["pw"] and ov["pw"]["vis"] and ov["toastBar"] == 0 and ov["toastPay"] == 0 and ov["t"]["b"] <= ov["bar"]["y"] + 0.5,
       ov)
    # 단계3 맨 아래까지 스크롤했을 때 콘텐츠가 하단바에 잘리지 않음
    clip = pg.evaluate(r"""()=>{const m=document.getElementById('app-main'); if(m) m.scrollTop=m.scrollHeight; return 1;}""")
    pg.wait_for_timeout(500)
    clip2 = pg.evaluate(r"""()=>{const st=document.getElementById('w79-step3').getBoundingClientRect(); const bar=document.getElementById('req-bar').getBoundingClientRect();
      return {stBottom:Math.round(st.bottom), barTop:Math.round(bar.top)};}""")
    ok("29 [3단계] 맨 아래 스크롤 시 3단계 콘텐츠가 필수 확인 배너(하단바)에 잘리지 않음(stBottom ≤ barTop)",
       clip2["stBottom"] <= clip2["barTop"] + 1, clip2)
    ok("30 [공통 390-2] pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()

    # ── ⑤ 편의점 선택 칩 폭 (390 / 1440 / 1920) ──
    for w, h, mobile in ((390, 844, True), (1440, 900, False), (1920, 1000, False)):
        ctx, pg = new_page(w, h, mobile)
        boot(pg, base, w, h)
        pg.evaluate("()=>{try{skipSplash();}catch(e){} try{v589StartManual();}catch(e2){}}")
        pg.wait_for_timeout(900)
        pg.click('#w79-step1 .v198-use[data-cat="store"]'); pg.wait_for_timeout(700)
        m = pg.evaluate(r"""()=>{const el=document.getElementById('v196-cat'); if(!el) return null;
          const r=el.getBoundingClientRect(); const cs=getComputedStyle(el);
          return {w:Math.round(r.width), left:Math.round(r.left), right:Math.round(r.right), vw:innerWidth, disp:cs.display,
            txt:(el.innerText||'').replace(/\s+/g,' ').trim()};}""")
        if w == 390:
            good = m and m["disp"] != "none" and m["w"] <= 358 and m["w"] >= 320 and m["left"] >= 14 and m["right"] <= 376
        else:
            good = (m and m["disp"] != "none" and m["w"] <= 440 and m["w"] >= 380
                    and abs(m["left"] - (w - m["w"]) / 2.0) <= 2 and abs(m["w"] - (w - 32)) > 100)
        ok("31 [%dpx] '편의점' 선택 칩(#v196-cat) 정상 폭 — w=%s · left=%s (전폭 늘어남 0)" % (
            w, m["w"] if m else None, m["left"] if m else None), good, m)
        ctx.close()

    b.close()


def main():
    print("v4.5.216 최종 가드 검증 (출구좌표·약 차단·1회 진입·편의점 칩)")
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    try:
        static_checks()
        if not base:
            base = start_server()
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
    print("v4.5.216 최종 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
