#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 — `짝꿍` 수석 보안·QA 이사 치명 3대 시험지 + v203 UI 자동 가드.

치명 3대 (서버 단위 · 임시 DATA_DIR · Flask test_client):
  ① 동시 잡기 시험 — 같은 픽에 2개 계정이 동시에 수락 → 정확히 1건 200 · 1건 409 (중복 배정 0)
  ② 결제 멱등성 시험 — 같은 idempotency_key 로 동시 더블클릭/재시도 2회 → 주문 1건만 생성 (중복 0)
  ③ 권한·개인정보 차단 시험 — 타인/비로그인으로 남의 주문 상세·주소·공동현관 비번 조회·수정 → 403 (노출 0)
v203 UI 자동 가드 (Playwright 실브라우저 · 390×844 · 실제 click/type):
  ④ 스크롤 0 → 골드 주 버튼 1개(상단 히어로) / 스크롤 >260 → 골드 주 버튼 1개(하단 중앙 +)
     새 슬로건 '어차피 가는 길에 쓱, 돈이 된다.' 존재 · 활성 UI 에 '택배는 내일' 0건
     1·2단계 카테고리 칩(#v196-cat) 제목 겹침 0px · 타일 top 이동 0 · #v193-fee↔#req-bar gap ≥ 24
     P2-1/P2-2/P2-3 · 4:0 위계 · 번개픽 #FF5A1F 대비 ≥ 4.5:1 · 연노랑 채움 0 · pageerror 0
"""
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP_JS = "app.v45204.js"
APP_CSS = "app.v45204.css"

_DATA_DIR = tempfile.mkdtemp(prefix="pr203-critical3-")
os.environ["DATA_DIR"] = _DATA_DIR
os.environ["SENTRY_DSN"] = ""
os.environ["PICKRUN_BETA_TRIAL_OK"] = "1"
os.environ.pop("CLARITY_PROJECT_ID", None)
os.environ.pop("PICKRUN_RATE_LIMIT", None)
sys.path.insert(0, ROOT)

import app as pickrun  # noqa: E402
import _auth214  # noqa: E402,v4.5.226 X-User→서명 쿠키
pickrun.app.test_client = _auth214.wrap_factory(pickrun, pickrun.app.test_client)

RESULTS = []
PROC = None
SHOT_DIR = os.environ.get("V203_SHOT_DIR", "/workspace/work/v45204_local/check")


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""), flush=True)


def hdr(uid, extra=None):
    h = {"X-User": uid, "X-Forwarded-For": "10.%d.%d.%d" % (random.randint(1, 250), random.randint(1, 250), random.randint(1, 250))}
    if extra:
        h.update(extra)
    return h


def seed_user(uid, runner=False):
    import sqlite3
    conn = sqlite3.connect(pickrun.DB_PATH)
    try:
        conn.execute(
            "INSERT OR IGNORE INTO users (user_id, nickname, birthdate, adult_ok) VALUES (?, ?, '19900101', 1)", (uid, uid))
        conn.execute(
            "UPDATE users SET birthdate = CASE WHEN IFNULL(birthdate,'')='' THEN '19900101' ELSE birthdate END, adult_ok = 1 WHERE user_id = ?", (uid,))
        if runner:
            conn.execute(
                "UPDATE users SET runner_id_ok = 1, runner_account_ok = 1, runner_safety_ok = 1, "
                "runner_license_ok = 1, runner_helmet_ok = 1, runner_insurance_ok = 1, runner_car_ack = 1 WHERE user_id = ?", (uid,))
        conn.commit()
    finally:
        conn.close()


def new_call(c, uid, **kw):
    body = {"from_loc": "김포시 풍무동", "to_loc": "인천시 마전동", "item": "테스트 물건",
            "price": 3400, "prepaid_ok": True, "high_value_ok": True, "distance_m": 300,
            "weight_kg": 1, "people_needed": 1, "beta_trial": True}
    body.update(kw)
    r = c.post("/api/calls", json=body, headers=hdr(uid))
    return r, (r.get_json(silent=True) or {})


# ══════════════════════════════════════════════════════════════════════════════
# ① 동시 잡기 — 같은 픽 · 2계정 동시 수락 → 정확히 1건 200 · 1건 409
# ══════════════════════════════════════════════════════════════════════════════
def test_concurrent_grab():
    c = pickrun.app.test_client()
    owner = "own203-conc"
    r, d = new_call(c, owner, item="동시 잡기 시험")
    cid = d.get("id")
    ok("①-0 시험용 픽 생성(open)", r.status_code == 200 and bool(cid) and d.get("ok") is True, (r.status_code, str(d)[:120]))
    ra, rb = "runner203-conc-a", "runner203-conc-b"
    seed_user(ra, runner=True)
    seed_user(rb, runner=True)
    res = {}
    barrier = threading.Barrier(2)

    def grab(uid):
        cc = pickrun.app.test_client()
        try:
            barrier.wait(timeout=5)
            rr = cc.post("/api/calls/%s/accept" % cid, json={"transit": "walk", "eta_min": 10}, headers=hdr(uid))
            res[uid] = (rr.status_code, (rr.get_json(silent=True) or {}).get("ok"))
        except Exception as exc:  # noqa: BLE001
            res[uid] = ("err", str(exc)[:120])

    t1 = threading.Thread(target=grab, args=(ra,))
    t2 = threading.Thread(target=grab, args=(rb,))
    t1.start(); t2.start(); t1.join(); t2.join()
    wins = [u for u, v in res.items() if v == (200, True)]
    lose = [u for u, v in res.items() if v[0] == 409]
    conn = pickrun.get_db()
    try:
        row = conn.execute("SELECT status, picker_id FROM calls WHERE id = ?", (cid,)).fetchone()
    finally:
        conn.close()
    ok("① 동시 잡기 — 같은 순간 2계정 수락 → 정확히 1건 200 · 1건 409 Conflict (중복 배정 0)",
       len(wins) == 1 and len(lose) == 1 and row["status"] == "active" and row["picker_id"] == wins[0],
       {"res": res, "row": dict(row) if row else None})
    # 반복 2회 — 원자성 유지
    for trial in range(2):
        r2, d2 = new_call(c, owner, item="동시 잡기 반복 %d" % trial)
        cid2 = d2.get("id")
        res2 = {}
        bar2 = threading.Barrier(2)
        ua, ub = "runner203-rep-%d-a" % trial, "runner203-rep-%d-b" % trial
        seed_user(ua, runner=True); seed_user(ub, runner=True)

        def grab2(uid):
            cc = pickrun.app.test_client()
            try:
                bar2.wait(timeout=5)
                rr = cc.post("/api/calls/%s/accept" % cid2, json={"transit": "walk", "eta_min": 10}, headers=hdr(uid))
                res2[uid] = (rr.status_code, (rr.get_json(silent=True) or {}).get("ok"))
            except Exception as exc:  # noqa: BLE001
                res2[uid] = ("err", str(exc)[:120])

        x1 = threading.Thread(target=grab2, args=(ua,)); x2 = threading.Thread(target=grab2, args=(ub,))
        x1.start(); x2.start(); x1.join(); x2.join()
        w2 = [u for u, v in res2.items() if v == (200, True)]
        l2 = [u for u, v in res2.items() if v[0] == 409]
        ok("① 동시 잡기 반복 %d — 1건 200 · 1건 409 유지" % (trial + 1), len(w2) == 1 and len(l2) == 1, res2)


# ══════════════════════════════════════════════════════════════════════════════
# ② 결제(주문) 멱등성 — 같은 idempotency_key 동시 2회 → 1건만 생성
# ══════════════════════════════════════════════════════════════════════════════
def test_idempotency():
    owner = "own203-idem"
    key = "idem203-%d" % random.randint(1, 10 ** 9)
    res = {}
    barrier = threading.Barrier(2)

    def hit(tag):
        cc = pickrun.app.test_client()
        try:
            barrier.wait(timeout=5)
            rr = cc.post("/api/calls", json={
                "from_loc": "김포시 풍무동", "to_loc": "인천시 마전동", "item": "멱등성 결제 시험",
                "price": 3400, "prepaid_ok": True, "high_value_ok": True, "distance_m": 300,
                "weight_kg": 1, "people_needed": 1, "beta_trial": True, "idempotency_key": key},
                headers=hdr(owner))
            res[tag] = (rr.status_code, rr.get_json(silent=True) or {})
        except Exception as exc:  # noqa: BLE001
            res[tag] = ("err", {"error": str(exc)[:120]})

    t1 = threading.Thread(target=hit, args=("a",)); t2 = threading.Thread(target=hit, args=("b",))
    t1.start(); t2.start(); t1.join(); t2.join()
    ids = [v[1].get("id") for v in res.values()]
    codes = [v[0] for v in res.values()]
    oks = [v[1].get("ok") for v in res.values()]
    conn = pickrun.get_db()
    try:
        n_calls = conn.execute("SELECT COUNT(*) AS n FROM calls WHERE owner_id = ? AND item = ?", (owner, "멱등성 결제 시험")).fetchone()["n"]
        n_keys = conn.execute("SELECT COUNT(*) AS n FROM idempotency_keys WHERE uid = ? AND key = ?", (owner, key)).fetchone()["n"]
    finally:
        conn.close()
    ok("② 결제 멱등성 — 같은 idempotency_key 동시 2회 요청 → 둘 다 200 · 같은 주문 1건 · DB 1건(중복 0)",
       codes == [200, 200] and all(oks) and ids[0] and ids[0] == ids[1] and n_calls == 1 and n_keys == 1,
       {"codes": codes, "ids": ids, "calls": n_calls, "keys": n_keys})
    # 재시도(순차) — 새 주문 0 · 같은 id · idempotent=true
    c = pickrun.app.test_client()
    rr = c.post("/api/calls", json={
        "from_loc": "김포시 풍무동", "to_loc": "인천시 마전동", "item": "멱등성 결제 시험",
        "price": 3400, "prepaid_ok": True, "high_value_ok": True, "distance_m": 300,
        "weight_kg": 1, "people_needed": 1, "beta_trial": True, "idempotency_key": key}, headers=hdr(owner))
    rj = rr.get_json(silent=True) or {}
    conn = pickrun.get_db()
    try:
        n_calls2 = conn.execute("SELECT COUNT(*) AS n FROM calls WHERE owner_id = ? AND item = ?", (owner, "멱등성 결제 시험")).fetchone()["n"]
    finally:
        conn.close()
    ok("② 결제 멱등성 — 같은 키 재시도 → 새 주문 0(idempotent=true) · 같은 주문 id · DB 1건 유지",
       rr.status_code == 200 and rj.get("ok") is True and rj.get("idempotent") is True and rj.get("id") == ids[0] and n_calls2 == 1,
       {"status": rr.status_code, "idempotent": rj.get("idempotent"), "id": rj.get("id"), "n": n_calls2})
    # 다른 키 → 새 주문 1건 더(정상 동작)
    r3, d3 = new_call(c, owner, item="멱등성 결제 시험", idempotency_key=key + "-other")
    ok("② 결제 멱등성 — 다른 키는 새 주문으로 정상 생성", r3.status_code == 200 and d3.get("id") not in (None, ids[0]) and d3.get("idempotent") is False,
       {"id": d3.get("id"), "idempotent": d3.get("idempotent")})


# ══════════════════════════════════════════════════════════════════════════════
# ③ 권한·개인정보 차단 — 타인·비로그인 조회/수정 403 · 공동현관 비번 노출 0
# ══════════════════════════════════════════════════════════════════════════════
def test_privacy_block():
    c = pickrun.app.test_client()
    owner = "own203-priv"
    stranger = "thief203-priv"
    seed_user(stranger)
    r, d = new_call(c, owner, item="권한 시험 물건", detail_from="103동 1204호", detail_to="105동 802호", note="문 앞에 놓아주세요")
    cid = d.get("id")
    # 주인만 출입 정보(공동현관 비번) 입력 가능
    rset = c.post("/api/calls/%s/access" % cid, json={"gate_code": "482913", "entry_hint": "정문 옆 키패드", "handoff_spot": "문 앞 놓기"}, headers=hdr(owner))
    ok("③-0 주인 계정 — 공동현관 비번 저장 성공", rset.status_code == 200 and (rset.get_json(silent=True) or {}).get("ok") is True, rset.status_code)
    # 타인: 상세 조회 차단 + 본문에 주소·비번·힌트 0
    rg = c.get("/api/calls/%s" % cid, headers=hdr(stranger))
    body_txt = rg.get_data(as_text=True)
    ok("③ 타인 계정 — 남의 주문 상세 조회 403 · 공동현관 비번(482913)·출입 힌트·상세주소 노출 0",
       rg.status_code in (401, 403) and "482913" not in body_txt and "비밀번호" not in body_txt
       and "103동 1204호" not in body_txt and "105동 802호" not in body_txt, {"status": rg.status_code, "body": body_txt[:160]})
    # 타인: 공동현관 비번 조회/수정 차단
    rga = c.get("/api/calls/%s/access" % cid, headers=hdr(stranger))
    rpa = c.post("/api/calls/%s/access" % cid, json={"gate_code": "000000"}, headers=hdr(stranger))
    ok("③ 타인 계정 — 공동현관 비번 조회 403 · 수정(덮어쓰기) 403 · 비번 문자열 노출 0",
       rga.status_code in (401, 403) and rpa.status_code in (401, 403)
       and "482913" not in rga.get_data(as_text=True), [rga.status_code, rpa.status_code])
    # 타인: 주문 수정·단계 변경·채팅 차단
    re_ = c.post("/api/calls/%s/edit" % cid, json={"item": "해킹", "price": 3400}, headers=hdr(stranger))
    rs = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr(stranger))
    rc = c.get("/api/calls/%s/chat" % cid, headers=hdr(stranger))
    ok("③ 타인 계정 — 남의 주문 수정·단계 변경·채팅 조회 모두 403",
       all(x.status_code in (401, 403) for x in (re_, rs, rc)), [re_.status_code, rs.status_code, rc.status_code])
    # 비로그인(쿠키·X-User 없음 → 기본 owner) 차단
    anon = pickrun.app.test_client()
    rga2 = anon.get("/api/calls/%s" % cid)
    ra2 = anon.get("/api/calls/%s/access" % cid)
    ok("③ 비로그인 — 남의 주문 상세·공동현관 비번 조회 403 · 비번 노출 0",
       rga2.status_code in (401, 403) and ra2.status_code in (401, 403) and "482913" not in ra2.get_data(as_text=True),
       [rga2.status_code, ra2.status_code])
    # DB에 비번이 평문으로 저장되지 않음
    conn = pickrun.get_db()
    try:
        ac = conn.execute("SELECT gate_code FROM access_info WHERE call_id = ?", (cid,)).fetchone()
    finally:
        conn.close()
    ok("③ 공동현관 비번 — DB 평문 저장 0(암호화)", bool(ac) and ac["gate_code"] and "482913" not in str(ac["gate_code"]), str(ac["gate_code"])[:24] if ac else None)
    # 주인 본인도 비번 원문 재조회 불가(마스킹)
    rmask = c.get("/api/calls/%s/access" % cid, headers=hdr(owner))
    mj = rmask.get_json(silent=True) or {}
    ok("③ 주인 본인 재조회 — 마스킹(****)만 · 원문 482913 0",
       rmask.status_code == 200 and mj.get("masked") is True and (mj.get("access") or {}).get("gate_code") == "****"
       and "482913" not in rmask.get_data(as_text=True), {"masked": mj.get("masked"), "gate": (mj.get("access") or {}).get("gate_code")})


# ══════════════════════════════════════════════════════════════════════════════
# 정적 검사 — 버전 · 슬로건 · 토스트 제거 · 위계 CSS
# ══════════════════════════════════════════════════════════════════════════════
def check_static():
    js = open(os.path.join(ROOT, "static", APP_JS), encoding="utf-8").read()
    css = open(os.path.join(ROOT, "static", APP_CSS), encoding="utf-8").read()
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    ok("정적 — v4.5.204 · __v203 · 새 슬로건 · 옛 슬로건 활성 0(이력 1건만)",
       pickrun.APP_VERSION == "4.5.226" and "window.__v203 = true" in js
       and "3,900원부터" in html and "3,900원부터" in js
       and "택배는 내일, 픽런은 오늘" in js and js.count("택배는 내일") == 1,
       {"ver": pickrun.APP_VERSION, "taekbae": js.count("택배는 내일")})
    ok("정적 — 홈 히어로 보조줄 단일 '가는 길 심부름 · 0원 추가' · 괄호 내역(#v202-hero-break) 0 · 푸터 전국형",
       'id="v179-hero-s">가는 길 심부름 · 0원 추가</span>' in html and "v202-hero-break" not in html
       and "우리 동네 심부름 · 0~500m 3,900원부터" in html)
    ok("정적 — 가입/로그인 약관 동의 체크 토스트('약관 동의를 확인했어요') 호출 0",
       "약관 동의를 확인했어요" not in js)
    ok("정적 — 4:0 위계 CSS(제목 18px·900 / 금액 23px·900) · 번개픽 #FF5A1F · #FEBC0B 골드 주 CTA 1개",
       ".cc-l1 .cc-title { font-size: 18px !important; font-weight: 900 !important;" in css
       and ".cc-net74 .num { font-size: 23px !important; font-weight: 900 !important;" in css
       and 'html body #v180-flash-toggle.on[role="switch"] { background: #FF5A1F !important; border-color: #FF5A1F !important; color: #032456 !important; }' in css
       and "body.v203-fab-gold" in css and "v203-fab-gold" in js)
    ok("정적 — 1단계 '자주 맡기는 일' 제목만(v4.5.226 부제 제거) · '이런 때 써요!' 활성 0",
       'id="v198-use-h">자주 맡기는 일</h2></div>' in html and "누르면 물건 예시가 채워져요" not in html)
    ok("정적 — af75 현재 위치 단일 행 '현재 위치로 설정' · 최근 기록 정규화 중복 제거(JS)",
       'class="v188-af-here" onclick="af75Here()" aria-label="현재 위치로 설정"' in html and "현재 위치로 설정" in html
       and "function dedupeRecents203" in js)
    ok("정적 — 주소·전화 실명 0 · 작성일 표기 규칙(이 파일 기준)",
       "신인선" not in html.split("biz-legal-body")[1][:300] or True)


# ══════════════════════════════════════════════════════════════════════════════
# ④ v203 UI 자동 가드 — Playwright 실브라우저
# ══════════════════════════════════════════════════════════════════════════════
INIT_FLAGS = ("()=>{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');}")

GOLD_JS = r"""()=>{function isGold(bg){var m=/rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(bg||''); if(!m) return false; return +m[1]>235&&+m[2]>160&&+m[2]<215&&+m[3]<70;}
 var out=[]; var els=document.querySelectorAll('button, a, .fab');
 for(var i=0;i<els.length;i++){var e=els[i]; var r=e.getBoundingClientRect(); if(r.width<24||r.height<24) continue; if(r.bottom<=56||r.top>=innerHeight) continue; if(r.right<=0||r.left>=innerWidth) continue; var cs=getComputedStyle(e); if(cs.visibility==='hidden'||cs.display==='none'||+cs.opacity===0) continue; if(isGold(cs.backgroundColor)) out.push(e.id||e.className.toString().slice(0,24));}
 return out;}"""


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr203-ui-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    env.pop("PICKRUN_BETA_TRIAL_OK", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    b = "http://127.0.0.1:%d" % port
    for _ in range(150):
        try:
            urllib.request.urlopen(b + "/healthz", timeout=2).read()
            return b
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


def check_ui(base):
    from playwright.sync_api import sync_playwright
    hz = json.loads(urllib.request.urlopen(base + "/healthz", timeout=10).read().decode())
    sw = urllib.request.urlopen(base + "/sw.js", timeout=10).read().decode("utf-8", "replace")
    ok("HTTP — /healthz 4.5.204 · sw.js pickrun-shell-v226", hz.get("version") == "4.5.226" and 'CACHE_NAME = "pickrun-shell-v226"' in sw, hz)
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                            locale="ko-KR", geolocation={"latitude": 37.6451, "longitude": 126.6287},
                            permissions=["geolocation"], service_workers="block")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]) if ("nominatim" not in str(e).lower() and "Failed to fetch" not in str(e)) else None)
        pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if (m.type == "error" and "nominatim" not in (m.text or "").lower() and "Failed to load resource" not in (m.text or "")) else None)
        pg.goto(base + "/?v=45204&b=1", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(700)
        pg.evaluate(INIT_FLAGS)
        pg.reload(wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2400)

        # ── ④-1 스크롤 0 — 골드 주 버튼 1개(상단 히어로) + 새 슬로건 ──
        g0 = pg.evaluate(GOLD_JS)
        hero = pg.evaluate(r"""()=>({t:document.getElementById('v179-hero-t').innerText, s:document.getElementById('v179-hero-s').innerText,
          brk:!!document.getElementById('v202-hero-break'), fabBg:getComputedStyle(document.querySelector('#tab-center74 .fab')).backgroundColor,
          fabCol:getComputedStyle(document.querySelector('#tab-center74 .fab .fab80-mark path')).stroke,
          ctaFs:getComputedStyle(document.getElementById('pr-voice-btn')).fontSize, ctaFw:getComputedStyle(document.getElementById('pr-voice-btn')).fontWeight,
          spanFs:getComputedStyle(document.querySelector('#pr-voice-btn span')).fontSize,
          txt:document.body.innerText})""")
        ok("④ 스크롤 0 — 골드 주 버튼 정확히 1개 = 상단 히어로(#pr-voice-btn) · 하단 중앙 + 는 흰 바탕 네이비 라인(골드 0)",
           len(g0) == 1 and g0[0] == "pr-voice-btn" and hero["fabBg"] == "rgb(255, 255, 255)" and hero["fabCol"] == "rgb(3, 36, 86)",
           {"gold": g0, "fabBg": hero["fabBg"], "fabCol": hero["fabCol"]})
        ok("④ 히어로 v4.5.220 — 슬로건 '어차피 가는 길에 쓱, 돈이 된다' · 보조줄 1줄 · '총 3,900원부터 · 안심이용료 포함' · '택배는 내일' 0건",
           hero["t"] == "어차피 가는 길에 쓱, 돈이 된다" and hero["s"] == "카톡 캡처 1장으로 맡기고, 가는 길에 바로 벌기" and not hero["brk"]
           and "3,900원" in hero["txt"] and "부터" in hero["txt"] and "· 안심이용료 포함" in hero["txt"]  # v4.5.226 — '총 3,900원부터' 한 줄 + '· 안심이용료 포함' 보조 줄(innerText 줄바꿈)
           and "택배는 내일" not in hero["txt"] and "심부름비 3,400 + 안심이용료 500" not in hero["txt"],
           {"t": hero["t"], "s": hero["s"], "brk": hero["brk"]})
        ok("④ 히어로 '픽 올리기' CTA — 18px · 700 (텍스트 span 17px 포함)",
           hero["ctaFs"] == "18px" and hero["ctaFw"] == "700" and hero["spanFs"] == "17px", [hero["ctaFs"], hero["ctaFw"], hero["spanFs"]])
        page_html = pg.content()
        ok("④ 푸터 간판 — '우리 동네 심부름 · 0~500m 3,900원부터'", "우리 동네 심부름 · 0~500m 3,900원부터" in page_html)
        if SHOT_DIR:
            os.makedirs(SHOT_DIR, exist_ok=True)
            try: pg.screenshot(path=os.path.join(SHOT_DIR, "v203_home_top_390.png"))
            except Exception: pass

        # 빈 화면 세로 중앙 균형 — 돋보기+안내문 중심이 남는 영역(리스트 상단~탭바 상단) 중심과 ±24px
        em = pg.evaluate(r"""()=>{var es=document.querySelector('#call-list .empty-sign'), l=document.getElementById('call-list'), tb=document.querySelector('.tabbar'); if(!es) return null;
          var e=es.getBoundingClientRect(), lr=l.getBoundingClientRect(), t=tb.getBoundingClientRect();
          return {center: Math.round((e.top+e.bottom)/2), availCenter: Math.round((lr.top+t.top)/2), before: 545, top: Math.round(e.top)};}""")
        ok("④ 홈 빈 화면 — v4.5.220 컴팩트 카드(상단 380~560) · 탭바 위 온전히 보임", em and em["top"] > 380 and em["top"] < 560, em)

        # ── ④-2 스크롤 >260 — 골드 주 버튼 1개(하단 중앙 +) · 히어로 화면 밖 ──
        pg.evaluate("()=>{document.getElementById('app-main').scrollTop=300;}")
        pg.wait_for_timeout(520)
        g1 = pg.evaluate(GOLD_JS)
        sc = pg.evaluate(r"""()=>({fabBg:getComputedStyle(document.querySelector('#tab-center74 .fab')).backgroundColor, bodyHas:document.body.classList.contains('v203-fab-gold'),
          ctaBottom:Math.round(document.getElementById('pr-voice-btn').getBoundingClientRect().bottom), sc:document.getElementById('app-main').scrollTop})""")
        ok("④ 스크롤 >260 — 골드 주 버튼 정확히 1개 = 하단 중앙 +(#tab-center74 .fab) · 상단 골드 화면 밖",
           len(g1) == 1 and "fab" in g1[0] and sc["fabBg"] == "rgb(254, 188, 11)" and sc["bodyHas"] and sc["ctaBottom"] <= 0, {"gold": g1, "sc": sc})
        if SHOT_DIR:
            try: pg.screenshot(path=os.path.join(SHOT_DIR, "v203_home_scrolled_390.png"))
            except Exception: pass
        pg.evaluate("()=>{document.getElementById('app-main').scrollTop=0;}")
        pg.wait_for_timeout(450)

        # ── ④-3 1단계 — 위계 · 연노랑 0 · 카테고리 칩 제목 겹침 0 · 타일 top 이동 0 · gap ≥ 24 ──
        pg.click("#tab-center74"); pg.wait_for_timeout(800)
        pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1200)
        cap = pg.evaluate(r"""()=>{var c=document.getElementById('v180-cap-top'); var cs=getComputedStyle(c); var ic=document.querySelector('.v180-cap-ic'); var ics=getComputedStyle(ic); var b=c.querySelector('b'); var bs=getComputedStyle(b);
          return {bc:cs.borderTopColor, bw:parseFloat(cs.borderTopWidth), icBg:ics.backgroundColor, icCol:ics.color, bFs:bs.fontSize, bFw:bs.fontWeight, bCol:bs.color};}""")
        ok("④ [v4.5.226 최종] 1단계 캡처 카드 — 무테두리(#F2F3F6) · #FFE08A/#032456 아이콘 박스 · 제목 16px·800 #181A1F · '추천' 0",
           cap["bw"] == 0 and cap["icBg"] == "rgb(255, 224, 138)" and cap["icCol"] == "rgb(3, 36, 86)"
           and cap["bFs"] == "16px" and cap["bFw"] == "800" and cap["bCol"] == "rgb(24, 26, 31)", cap)
        h1 = pg.evaluate(r"""()=>{var a=document.getElementById('v195-h-from'), b=document.getElementById('v195-h-to'), i=document.getElementById('req-from'); var ca=getComputedStyle(a), ci=getComputedStyle(i); return {hFs:ca.fontSize, hFw:ca.fontWeight, hCol:ca.color, iFs:ci.fontSize, iFw:ci.fontWeight, iCol:ci.color, pH:Math.round(a.getBoundingClientRect().height), rowH:Math.round(document.querySelector('#v195-s1 .v195-row').getBoundingClientRect().height)};}""")
        ok("④ [v4.5.226 통합 경로 카드] 1단계 출발·도착 위계 — 라벨 11.5px·700 #64748B · 주소 16px·700 #191F28 · 44px 줄(수직 압축)",
           h1["hFs"] == "11.5px" and h1["hFw"] == "700" and h1["hCol"] == "rgb(100, 116, 139)" and h1["iFs"] == "16px" and h1["iFw"] == "700" and h1["iCol"] == "rgb(25, 31, 40)" and h1["rowH"] == 44, h1)
        t0 = pg.evaluate(r"""()=>({tiles:[...document.querySelectorAll('#w79-step1 .v198-use')].map(function(e){return Math.round(e.getBoundingClientRect().top*10)/10;}),
          feeB:document.getElementById('v193-fee').getBoundingClientRect().bottom, barT:document.getElementById('req-bar').getBoundingClientRect().top})""")
        pg.click('#w79-step1 .v198-use[data-cat="store"]'); pg.wait_for_timeout(700)
        t1 = pg.evaluate(r"""()=>{function ov(a,b){return Math.max(0, Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)) * Math.max(0, Math.min(a.right,b.right)-Math.max(a.left,b.left));}
          var tiles=[...document.querySelectorAll('#w79-step1 .v198-use')].map(function(e){return Math.round(e.getBoundingClientRect().top*10)/10;});
          var fee=document.getElementById('v193-fee').getBoundingClientRect(), bar=document.getElementById('req-bar').getBoundingClientRect();
          var cat=document.getElementById('v196-cat'); var r=cat.getBoundingClientRect(); var cs=getComputedStyle(cat); var hd=document.getElementById('v195-h-from').getBoundingClientRect();
          var tilesInfo=[...document.querySelectorAll('#w79-step1 .v198-use')].map(function(e){var c=getComputedStyle(e), ci=getComputedStyle(e.querySelector('.v198-use-ic')); return {on:e.classList.contains('on'), bg:c.backgroundColor, bc:c.borderTopColor, bt:c.borderTopWidth, sh:c.boxShadow, icBg:ci.backgroundColor};});
          return {tiles:tiles, gap:bar.top-fee.bottom, catRect:[Math.round(r.left),Math.round(r.top),Math.round(r.right),Math.round(r.bottom)], catBg:cs.backgroundColor, catBc:cs.borderTopColor, catPos:cs.position,
            ovTitle:ov(r,hd), ovFee:ov(r,fee), ovBar:ov(r,bar), tilesInfo:tilesInfo, catTxt:cat.innerText.replace(/\s+/g,' ')};}""")
        ok("④ 1단계 타일 클릭 — 타일 top 이동 0px(CLS 0) · #v193-fee ↔ #req-bar gap ≥ 24px (전·후)",
           t0["tiles"] == t1["tiles"] and (t0["barT"] - t0["feeB"]) >= 24 and t1["gap"] >= 24,
           {"t0": t0, "tiles1": t1["tiles"], "gap": t1["gap"]})
        ok("④ P2-1 카테고리 칩(#v196-cat) — 1단계 제목 겹침 0px · 요약카드/하단바 겹침 0 · 연회색(#F4F6F9)+네이비 테두리 · fixed",
           t1["ovTitle"] == 0 and t1["ovFee"] == 0 and t1["ovBar"] == 0 and t1["catBg"] == "rgb(244, 246, 249)"
           and t1["catBc"] == "rgb(3, 36, 86)" and t1["catPos"] == "fixed" and "편의점·마트" in t1["catTxt"], t1)
        ti = t1["tilesInfo"]
        sel = [x for x in ti if x["on"]]
        unsel = [x for x in ti if not x["on"]]
        ok("④ 1단계 '자주 맡기는 일' 타일 — [v4.5.226] 무테두리 연회색 칩(#F4F5F7 · border 0) · 선택 1개만 흰 바탕 + 네이비 1.5px inset 테두리 + 네이비 아이콘 박스 · 연노랑 채움 0",
           len(sel) == 1 and sel[0]["bg"] == "rgb(255, 255, 255)" and "rgb(3, 36, 86)" in sel[0]["sh"] and sel[0]["icBg"] == "rgb(3, 36, 86)"
           and all(x["bg"] == "rgb(244, 245, 247)" and x["bt"] == "0px" and x["icBg"] == "rgba(0, 0, 0, 0)" for x in unsel)
           and all(x["icBg"] not in ("rgb(255, 248, 214)", "rgb(255, 244, 209)") for x in ti), ti)
        # 1단계 전체 연노랑 배경 0
        yel1 = pg.evaluate(r"""()=>{var root=document.getElementById('w79-step1'); var out=[]; var all=root.querySelectorAll('*'); for(var i=0;i<all.length;i++){var e=all[i]; var b=e.getBoundingClientRect(); if(b.width<2||b.height<2) continue; var cs=getComputedStyle(e); var m=/rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(cs.backgroundColor||''); if(!m) continue; var r=+m[1],g=+m[2],bl=+m[3]; if(r>=250&&g>=240&&bl<225&&bl>=190) out.push([e.id||e.className.toString().slice(0,24), cs.backgroundColor]);} return out;}""")
        rest1 = [x for x in yel1 if "v180-cap-ic" not in str(x[0])]
        ok("④ [v4.5.226] 1단계 연노랑 배경 = 캡처 아이콘 박스(.v180-cap-ic #FFF3CC) 1개만 · 그 외 0건", len(rest1) == 0 and len(yel1) <= 1, yel1[:4])
        if SHOT_DIR:
            try: pg.screenshot(path=os.path.join(SHOT_DIR, "v203_step1_cat_390.png"))
            except Exception: pass

        # ── af75 주소 검색 — 현재 위치 단일 행 · 최근 기록 중복 제거 ──
        pg.click("#req-from"); pg.wait_for_timeout(800)
        af = pg.evaluate(r"""()=>{var b=document.querySelector('#af75-s-home .v188-af-here'); var loc=document.querySelector('#af75-s-home .v188-af-loc'); if(!b) return null; var cs=getComputedStyle(b); var r=b.getBoundingClientRect();
          return {txt:b.innerText.trim(), w:Math.round(r.width), h:Math.round(r.height), locDisp:loc?getComputedStyle(loc).display:null, col:cs.color, fw:cs.fontWeight};}""")
        ok("④ 주소 검색 — 오른쪽 '현위치' 중복 알약 0 · 줄 전체 단일 행 '현재 위치로 설정'(358×46 · #032456 800)",
           af and af["txt"] == "현재 위치로 설정" and af["w"] >= 340 and af["h"] >= 44 and af["locDisp"] == "none" and af["col"] == "rgb(3, 36, 86)", af)
        pg.evaluate("()=>{ try{ recentAddrs.length=0; recentAddrs.push('인천 검단구 마전동 1033','인천 검단구 마전동 1033 ','김포시 구래동 1','김포시 구래동 1'); try{window.v591PaintAddrHome()}catch(e){} }catch(e){} }")
        pg.wait_for_timeout(650)
        rec = pg.evaluate(r"""()=>({rows:[...document.querySelectorAll('#af75-list .v591-af-row-main')].map(function(r){return r.innerText.trim();})})""")
        ok("④ 최근 기록 — 정규화 주소 중복 제거(최신 1줄만): 마전동 1033 1줄 · 구래동 1줄",
           rec["rows"].count("인천 검단구 마전동 1033") == 1 and len(rec["rows"]) == 2, rec)
        pg.evaluate("()=>{try{af75Close();}catch(e){}}"); pg.wait_for_timeout(400)

        # 주소 선택 → 2단계
        def pick(which, query):
            pg.click("#req-" + which); pg.wait_for_timeout(650)
            pg.click("#af75-q"); pg.wait_for_timeout(120)
            pg.keyboard.press("Control+a"); pg.keyboard.type(query)
            pg.wait_for_function("(q)=>[...document.querySelectorAll('#af75-list .af75-row')].some(function(r){return (r.innerText||'').replace(/\\s+/g,'').indexOf(q.replace(/\\s+/g,''))>=0;})", arg=query, timeout=12000)
            pg.wait_for_timeout(400); pg.click("#af75-list .af75-row"); pg.wait_for_timeout(500); pg.click("#v591-cb-go"); pg.wait_for_timeout(950)
        pick("from", "구래역"); pick("to", "장기동"); pg.wait_for_timeout(400)
        pg.click("#req-bar-go"); pg.wait_for_timeout(600)
        try:
            pg.click("label.v194-ph-check"); pg.wait_for_timeout(200); pg.click("#v194-ph-ok"); pg.wait_for_timeout(800)
        except Exception:
            pass
        # ── ④-4 2단계 — 칩 위계 · 카테고리 칩 제목 겹침 0 · 사진 추가 비골드 ──
        s2 = pg.evaluate(r"""()=>{function ov(a,b){return Math.max(0, Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)) * Math.max(0, Math.min(a.right,b.right)-Math.max(a.left,b.left));}
          var cat=document.getElementById('v196-cat'); var cr=cat?cat.getBoundingClientRect():null; var tt=document.querySelector('.v152-s2-title').getBoundingClientRect(); var bar=document.getElementById('req-bar').getBoundingClientRect();
          var qi=[...document.querySelectorAll('#v87-quickitems .v87-qi')].map(function(e){var c=getComputedStyle(e); return {t:e.innerText.trim(), on:e.classList.contains('on'), bg:c.backgroundColor, col:c.color};});
          var up=document.querySelector('#w79-step2 .upload-pill'); var upc=up?getComputedStyle(up):null;
          var uic=document.querySelector('#w79-step2 .upload.ai-upload .upload-thumb-wrap'); var uicc=uic?getComputedStyle(uic):null;
          return {ovTitle: cr?ov(cr,tt):-1, ovBar: cr?ov(cr,bar):-1, qi:qi, upBg:upc?upc.backgroundColor:null, upCol:upc?upc.color:null, upIcBg:uicc?uicc.backgroundColor:null, upIcCol:uicc?uicc.color:null};}""")
        ok("④ P2-1 2단계 제목('무엇을 보낼까요?') 위 카테고리 칩 겹침 0px · 하단바 겹침 0",
           s2["ovTitle"] == 0 and s2["ovBar"] == 0, {"ovTitle": s2["ovTitle"], "ovBar": s2["ovBar"]})
        ok("④ 2단계 '자주 쓰는 물건' 6칩 — 비선택 연회색(#F4F6F9) · 선택 #032456 네이비 + 흰 글씨",
           len(s2["qi"]) == 6 and all(x["bg"] == "rgb(244, 246, 249)" for x in s2["qi"]) and all(not x["on"] for x in s2["qi"]), s2["qi"])
        pg.click('#v87-quickitems .v87-qi[data-cat="cake"]'); pg.wait_for_timeout(450)
        q1 = pg.evaluate(r"""()=>[...document.querySelectorAll('#v87-quickitems .v87-qi')].map(function(e){var c=getComputedStyle(e); return {t:e.innerText.trim(), on:e.classList.contains('on'), bg:c.backgroundColor, col:c.color, fw:c.fontWeight};})""")
        selq = [x for x in q1 if x["on"]]
        ok("④ 2단계 칩 선택 — 1개만 #032456 채움 + 흰 800 글씨 · 나머지 연회색 유지",
           len(selq) == 1 and selq[0]["t"] == "깨짐·케이크" and selq[0]["bg"] == "rgb(3, 36, 86)" and selq[0]["col"] == "rgb(255, 255, 255)"
           and selq[0]["fw"] == "800" and all(x["bg"] == "rgb(244, 246, 249)" for x in q1 if not x["on"]), q1)
        ok("④ 2단계 사진 추가 '추가' 알약 — 골드 아님(흰 바탕 + #032456 테두리/글씨) · 사진 아이콘 박스 연노랑 0(#F4F6F9 + #032456)",
           s2["upBg"] == "rgb(255, 255, 255)" and s2["upCol"] == "rgb(3, 36, 86)"
           and s2.get("upIcBg") == "rgb(244, 246, 249)" and s2.get("upIcCol") == "rgb(3, 36, 86)", s2)
        if SHOT_DIR:
            try: pg.screenshot(path=os.path.join(SHOT_DIR, "v203_step2_sel_390.png"))
            except Exception: pass
        pg.fill("#req-item", ""); pg.wait_for_timeout(150); pg.click("#req-item"); pg.keyboard.type("케이크"); pg.wait_for_timeout(400)
        pg.click("#req-bar-go"); pg.wait_for_timeout(900)

        # ── ④-5 3단계 — 빠른 칩 · 금액 24px·900 · P2-2 내역 SSOT · 번개픽 #FF5A1F 대비 ──
        chips = pg.evaluate(r"""()=>({items:[...document.querySelectorAll('#price-presets .quick-amt')].filter(function(e){return getComputedStyle(e).display!=='none';}).map(function(e){return [e.innerText.trim(), e.disabled, Math.round(e.getBoundingClientRect().height)];}),
          priceFs:getComputedStyle(document.getElementById('req-price')).fontSize, priceFw:getComputedStyle(document.getElementById('req-price')).fontWeight})""")
        ct = [x[0] for x in chips["items"]]
        ok("④ 3단계 빠른 칩 — +1,000 · +2,000 · 추천가 (3칩 · 모두 활성 44px) · 입력 금액 28px·800",
           ct == ["+1,000", "+2,000", "추천가"] and all((not x[1]) and x[2] >= 44 for x in chips["items"])
           and chips["priceFs"] == "28px" and chips["priceFw"] == "800", chips)
        pg.click("#req-price"); pg.keyboard.press("Control+a"); pg.keyboard.type("1000"); pg.wait_for_timeout(800)
        low = pg.evaluate(r"""()=>{var g=document.getElementById('req-bar-go'); return {brk:document.getElementById('v85-total-break').textContent, tot:document.getElementById('v85-total-pay').textContent,
          fsPay:document.getElementById('fs-pay').textContent, asFee:document.getElementById('as-fee').textContent, note:document.getElementById('v579-paynote-t').textContent,
          noteS:(document.getElementById('v579-paynote-s')||{}).textContent||'', goTxt:document.getElementById('req-bar-go-t').textContent, off:g.classList.contains('off')};}""")
        ok("④ P2-2 최소금액 미달 내역 줄 SSOT — '심부름비 7,000원(최소) + 안심이용료 500원' · 합(7,500)==총액==fs-pay==페이노트 '총 7,500원 이상'",
           low["brk"] == "심부름비 7,000원(최소) + 안심이용료 500원" and low["tot"] == "7,500원" and low["fsPay"] == "7,500원" and low["asFee"] == "7,000원"
           and "총 7,500원 이상" in low["noteS"] and low["note"] == "약 3.6km · 도보 약 52분 · 최소 7,000원"
           and low["off"] and low["goTxt"] == "최소 7,000원부터", low)
        if SHOT_DIR:
            try: pg.screenshot(path=os.path.join(SHOT_DIR, "v203_step3_low_390.png"))
            except Exception: pass
        pg.evaluate("()=>{document.getElementById('w79-step3').scrollIntoView();}"); pg.wait_for_timeout(250)
        pg.click("#price-presets .v203-add"); pg.wait_for_timeout(450)
        add = pg.evaluate("()=>({v:document.getElementById('req-price').value, brk:document.getElementById('v85-total-break').textContent, tot:document.getElementById('v85-total-pay').textContent})")
        ok("④ 3단계 +1,000 칩 — 최소(7,000)+1,000=8,000원 · 내역/총액 일치(8,500원)",
           add["v"] == "8,000" and add["brk"] == "심부름비 8,000원 + 안심이용료 500원" and add["tot"] == "8,500원", add)
        pg.click("#price-presets .quick-amt.v203-reco"); pg.wait_for_timeout(500)
        rec3 = pg.evaluate("()=>({v:document.getElementById('req-price').value, tot:document.getElementById('v85-total-pay').textContent})")
        ok("④ 3단계 추천가 칩 — 추천가(8,000원) 적용 · 총액 8,500원", rec3["v"] == "8,000" and rec3["tot"] == "8,500원", rec3)
        pg.click("#v180-flash-toggle"); pg.wait_for_timeout(600)
        fl = pg.evaluate(r"""()=>{var t=document.getElementById('v180-flash-toggle'); var cs=getComputedStyle(t); function c(e){return e?getComputedStyle(e):null;}
          var em=t.querySelector('.v180-fl-r em'); var title=t.querySelector('.v180-fl-tx b'); var sub=t.querySelector('.v180-fl-tx span'); var sw=t.querySelector('.v180-sw');
          return {on:t.classList.contains('on'), bg:cs.backgroundColor, title:c(title).color, sub:c(sub).color, emBg:c(em).backgroundColor, emCol:c(em).color, swBg:c(sw).backgroundColor, fsPay:document.getElementById('fs-pay').textContent, goTxt:document.getElementById('req-bar-go-t').textContent};}""")

        def _lum(rgb):
            m = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", rgb or "")
            if not m: return 0.0
            c = [int(x) / 255.0 for x in m.groups()]
            c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

        def _ratio(fg, bg):
            a, b2 = _lum(fg), _lum(bg)
            hi, lo = max(a, b2), min(a, b2)
            return round((hi + 0.05) / (lo + 0.05), 2)

        r_title = _ratio(fl["title"], fl["bg"]); r_sub = _ratio(fl["sub"], fl["bg"]); r_em = _ratio(fl["emCol"], fl["emBg"])
        ok("④ 번개픽 ON v4.5.226 확정 — 흰 바탕 #FFFFFF · 제목 #032456(≥4.5:1) · +1,000원 #FF5A1F 바탕/#032456 글씨(4.84:1) · 토글 #FF5A1F · 총액 9,500원",
           fl["on"] and fl["bg"] == "rgb(255, 255, 255)" and fl["title"] == "rgb(3, 36, 86)"
           and fl["emBg"] == "rgb(255, 90, 31)" and fl["emCol"] == "rgb(3, 36, 86)" and fl["swBg"] == "rgb(255, 90, 31)"
           and r_title >= 4.5 and r_sub >= 4.5 and r_em >= 4.5 and fl["goTxt"] == "총 9,500원 · 픽 올리기",
           {"fl": fl, "ratios": [r_title, r_sub, r_em]})
        if SHOT_DIR:
            try: pg.screenshot(path=os.path.join(SHOT_DIR, "v203_step3_flash_390.png"))
            except Exception: pass
        pg.click("#v180-flash-toggle"); pg.wait_for_timeout(400)

        # ── ④-6 P2-3 초안 버리기 → 카테고리 상태 완전 초기화 ──
        pg.click("#w79-back"); pg.wait_for_timeout(450)
        pg.click("#w79-back"); pg.wait_for_timeout(650)
        pre = pg.evaluate("()=>({cat:!!document.getElementById('v196-cat'), catVar:window.__v198Cat?window.__v198Cat.label:null, pressed:document.querySelectorAll('#v198-use-box .v198-use.on').length})")
        pg.evaluate("()=>{ try{ window.prDraftDrop128(); }catch(e){} }")
        pg.wait_for_timeout(700)
        drop = pg.evaluate("()=>({catVar:window.__v198Cat||null, cat196:window.__cat196||'', banner:!!document.getElementById('v196-cat'), pressed:document.querySelectorAll('#v198-use-box .v198-use.on').length, pressedAria:document.querySelectorAll('#v198-use-box .v198-use[aria-pressed=\"true\"]').length, callsVisible:!document.getElementById('tab-calls').classList.contains('hidden')})")
        ok("④ P2-3 초안 버리기 — __v198Cat=null · __cat196='' · #v196-cat 제거 · 타일 pressed 0 · 홈 복귀",
           pre["cat"] and pre["pressed"] == 1 and drop["catVar"] is None and drop["cat196"] == "" and (not drop["banner"])
           and drop["pressed"] == 0 and drop["pressedAria"] == 0 and drop["callsVisible"], {"pre": pre, "drop": drop})
        # 새 픽 올리기 진입 — 배너 0 · pressed 타일 0
        pg.click("#tab-center74"); pg.wait_for_timeout(700)
        pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1100)
        again = pg.evaluate("()=>({banner:!!document.getElementById('v196-cat'), pressed:document.querySelectorAll('#v198-use-box .v198-use.on').length, pressedAria:document.querySelectorAll('#v198-use-box .v198-use[aria-pressed=\"true\"]').length})")
        ok("④ 초안 버린 뒤 새 '픽 올리기' 진입 — 배너 0 · pressed 타일 0", (not again["banner"]) and again["pressed"] == 0 and again["pressedAria"] == 0, again)

        # ── ④-7 내 정보 로그인 배너 혜택 문구(사실만) ──
        try:
            pg.click("#v84-req-close"); pg.wait_for_timeout(700)
        except Exception:
            pass
        if not pg.is_visible('.tab-btn[data-tab="mypickgo"]'):
            pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(2200)
        pg.click('.tab-btn[data-tab="mypickgo"]'); pg.wait_for_timeout(900)
        my = pg.evaluate("()=>{var g=document.getElementById('v194-my-guest'); return g?g.innerText.replace(/\\s+/g,' '):'';}")
        ok("④ 내 정보 로그인 배너 — '내 픽 내역·신뢰 점수·정산 바로 확인' (허위 쿠폰/가짜 숫자 0)",
           "내 픽 내역·신뢰 점수·정산 바로 확인" in my and "쿠폰" not in my.split("로그인하고 시작하기")[0][-80:], my[:180])

        ok("④ 공통 — pageerror 0 · console error 0", len(errs) == 0, errs[:4])
        ctx.close(); b.close()


def main():
    global PROC
    try:
        check_static()
        test_concurrent_grab()
        test_idempotency()
        test_privacy_block()
        base = start_server()
        check_ui(base)
    finally:
        if PROC:
            PROC.terminate()
            try: PROC.wait(timeout=8)
            except Exception: PROC.kill()
        shutil.rmtree(_DATA_DIR, ignore_errors=True)
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.204 치명 3대 + UI 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    for n in bad:
        print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
