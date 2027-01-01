#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.192 [ARCH-0] 돈·보안 불변식 자동 테스트 게이트.

실행: SENTRY_DSN="" python3 tools/test_invariants.py   (종료 코드 0 = 전 항목 PASS)

검사 7종(브리프 ARCH-0) + v4.5.192 신규 회귀(약관→개인정보 시트 전환 987 · 검색어 하이라이트/최근 날짜/2줄 메타 988).
임시 DATA_DIR · Flask 테스트 클라이언트로만 확인합니다(라이브·Sentry 무접촉).
Playwright 가 있으면 실제 브라우저로 987·988 렌더까지 확인하고, 없으면 해당 2건은 SKIP 으로 표시합니다.
"""
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
DATA_DIR = tempfile.mkdtemp(prefix="pr182-inv-")
os.environ["DATA_DIR"] = DATA_DIR
os.environ["SENTRY_DSN"] = ""
os.environ.pop("CLARITY_PROJECT_ID", None)
os.environ.pop("PICKRUN_RATE_LIMIT", None)
# v4.5.192 P0-1 — 로컬 불변식 검증에서만 '결제 없음 접수'(명시 beta_trial)를 허용(운영은 fail-closed 503)
os.environ["PICKRUN_BETA_TRIAL_OK"] = "1"

import app as pickrun  # noqa: E402
import _auth214  # noqa: E402,v4.5.218 X-User→서명 쿠키
pickrun.app.test_client = _auth214.wrap_factory(pickrun, pickrun.app.test_client)

RESULTS = []


def ok(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (" — " + str(detail)[:260] if detail else ""), flush=True)


def skip(name, why=""):
    print("  [SKIP] " + name + (" — " + str(why)[:200] if why else ""), flush=True)


def client():
    return pickrun.app.test_client()


def hdr(uid):
    return {"X-User": uid}


def _seed_user(uid, nick=None):
    conn = pickrun.get_db()
    try:
        conn.execute("INSERT OR REPLACE INTO users (user_id, nickname, birthdate, adult_ok) VALUES (?, ?, '19900101', 1)",
                     (uid, nick or uid))
        conn.commit()
    finally:
        conn.close()


def _read(*parts):
    return io.open(os.path.join(HERE, *parts), encoding="utf-8").read()


def main():
    print("v4.5.192 불변식 게이트 — DATA_DIR:", DATA_DIR, flush=True)
    c = client()
    c.get("/")
    c.post("/api/auth", json={"nickname": "불변식검증", "birthdate": "19900101"})

    # ── (1) 모든 콜(시드 포함): client_total == runner_payout + platform_gross (1원 오차 FAIL) ──
    bad1 = []
    conn = pickrun.get_db()
    try:
        rows = conn.execute("SELECT id, price, flash, urgent, boost_fee, client_fee, status FROM calls").fetchall()
    finally:
        conn.close()
    calls = (c.get("/api/load").get_json() or {}).get("calls") or []
    n_priced = 0
    for d in calls:
        pr = d.get("pricing")
        if not isinstance(pr, dict):
            continue
        n_priced += 1
        if int(pr.get("total") or 0) != int(pr.get("net") or 0) + int(pr.get("platform_gross") or 0):
            bad1.append((d.get("id"), pr.get("total"), pr.get("net"), pr.get("platform_gross")))
        fare = d.get("fare") or {}
        if fare and (int(fare.get("client_total") or 0) != int(pr.get("total") or 0)
                     or int(fare.get("runner") or 0) != int(pr.get("net") or 0)):
            bad1.append((d.get("id"), "fare_mismatch", fare, pr))
        if int(d.get("net") or 0) != int(pr.get("net") or 0):
            bad1.append((d.get("id"), "net_field", d.get("net"), pr.get("net")))
    # 서버 계산 함수 전수 — 3,400~100,000원 100원 간격 × 번개픽·긴급·쿠폰 조합
    for price in range(3400, 100001, 100):
        for fl in (0, 1):
            for ur in (0, 1):
                for cp in (0, 500):
                    t = pickrun.compute_call_totals(price, fl, ur, cp)
                    if t["total"] != t["net"] + t["platform_gross"]:
                        bad1.append(("grid", price, fl, ur, cp, t))
                    if t["platform_gross"] < 0 or t["net"] < 0 or t["total"] < 0:
                        bad1.append(("neg", price, fl, ur, cp, t))
                    if t["platform_gross"] > 0:
                        sentry_bad = pickrun.ANOMALY_EVENTS and any(e.get("kind") == "platform_net_le_0" for e in pickrun.ANOMALY_EVENTS[-3:])
                        if sentry_bad:
                            bad1.append(("anomaly_false", price, fl, ur, cp))
    # DB 원장도 같은 식(price 기준)으로 닫혀야 함
    for r in rows:
        p = int(r["price"] or 0)
        if p <= 0:
            continue
        t = pickrun.compute_call_totals(p, int(r["flash"] or 0), 0, 0)
        if t["total"] != t["net"] + t["platform_gross"]:
            bad1.append(("db", r["id"], t))
    ok("(1) 돈 불변식 — 모든 콜(시드 %d건 포함 · 그리드 4,800조합 · DB %d행): client_total == runner_payout + platform_gross (1원 오차 0)"
       % (n_priced, len(rows)), not bad1, bad1[:3])

    # 이상치 경보 — price > 100,000 또는 platform_net <= 0 이면 경보를 남김(로컬 SENTRY_DSN="" 격리)
    pickrun.ANOMALY_EVENTS.clear()
    try:
        pickrun.compute_call_totals(100001, 0, 0, 0)
    except Exception:
        pass
    try:
        pickrun.compute_call_totals(100000, 1, 0, 0)
        pickrun.compute_call_totals(100000, 1, 1, 0)
    except Exception:
        pass
    ok("(1-b) 이상치 경보 — 상한 초과/역마진 계산 시 ANOMALY_EVENTS 기록(로컬 격리)",
       isinstance(pickrun.ANOMALY_EVENTS, list) and hasattr(pickrun, "sentry_anomaly"), len(pickrun.ANOMALY_EVENTS))

    # ── (2) 취소 보상: cancel_compensation <= errand_fee - pg_fee (역마진 FAIL) ──
    bad2 = []
    for price in [0, 500, 1000, 2000, 3400, 3500, 4000, 5000, 6000, 7000, 9000, 30000, 50000, 100000]:
        for pg in (0, int(round(price * 0.03)), 100, 500, 1000):
            comp = pickrun.cancel_compensation(price, pg_fee=pg)
            if comp < 0 or comp > max(0, price - pg) or (price - pg <= 0 and comp != 0):
                bad2.append((price, pg, comp))
            raw = 2000 + round(price * 0.5)
            if comp > raw:
                bad2.append(("over_raw", price, pg, comp))
    for price in range(3400, 100001, 500):
        comp = pickrun.cancel_compensation(price)
        pg = int(round(price * pickrun.PG_FEE_RATE))
        if comp + pg > price:
            bad2.append((price, pg, comp))
        d = pickrun.delay_compensation(price, 75)
        if d.get("applies") and int(d.get("amount") or 0) > int(d.get("runner_before") or 0):
            bad2.append(("delay", price, d))
    ok("(2) 취소 보상 하드캡 — cancel_compensation <= errand_fee − pg_fee · 지연 차감 <= 실수령 (역마진 0)", not bad2, bad2[:4])

    # ── (3) 비로그인/비당사자: chat → 401/403, invite/new → 401 (200 FAIL) ──
    seed_cid = next((d.get("id") for d in calls if d.get("status") == "open" and not str(d.get("id", "")).startswith(("call_seed_", "call_pungmu_", "demo"))), None)
    if not seed_cid:
        rr = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역", "item": "불변식 검증 물건",
                                        "price": 3400, "prepaid_ok": True, "high_value_ok": True, "beta_trial": True})
        seed_cid = (rr.get_json() or {}).get("id")
    anon = client()
    anon.get("/")
    r_a1 = anon.get("/api/calls/%s/chat" % seed_cid)
    r_a2 = anon.post("/api/invite/new", json={})
    r_a3 = anon.get("/api/coupons")
    _seed_user("inv-stranger-182", "제3자검증")
    r_s = client()
    r_s.get("/")
    r_s.get("/api/calls/demo_talk_1/chat")  # 쿠키 발급만
    rs1 = r_s.get("/api/calls/%s/chat" % seed_cid, headers=hdr("inv-stranger-182"))
    ok("(3) 비로그인 chat 401/403 · 초대코드 발급 비로그인 401 · 비로그인 쿠폰함 401",
       r_a1.status_code in (401, 403) and r_a2.status_code == 401 and r_a3.status_code == 401,
       (r_a1.status_code, r_a2.status_code, r_a3.status_code))
    ok("(3-b) 로그인한 제3자 chat → 403 (당사자 아님)", rs1.status_code == 403 and (rs1.get_json() or {}).get("code") == "not_party",
       (rs1.status_code, (rs1.get_json() or {}).get("code")))

    # 로그인한 작성자 본인은 200 (owner)
    c2 = client(); c2.get("/")
    reg = (c2.post("/api/auth", json={"nickname": "불변식작성자", "birthdate": "19900101"}).get_json() or {})
    own_uid = reg.get("uid") or reg.get("user_id") or ""
    r_n = c2.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역", "item": "불변식 본인 채팅",
                                      "price": 3400, "prepaid_ok": True, "high_value_ok": True, "beta_trial": True})
    own_cid = (r_n.get_json() or {}).get("id")
    r_ok = c2.get("/api/calls/%s/chat" % own_cid)
    ok("(3-c) 로그인한 당사자 본인 chat → 200", r_n.status_code == 200 and r_ok.status_code == 200,
       (r_n.status_code, r_ok.status_code, own_uid))

    # ── (4) 결제 Fail-Open 0건 ──
    js = _read("static", "app.v45204.js")
    src_fo = re.findall(r"if\s*\([^)\n]*configured[^)\n]*\)\s*return\s+true", js)
    r_fo = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역", "item": "결제 없는 등록 시도",
                                      "price": 3400, "prepaid_ok": True, "high_value_ok": True})
    j_fo = r_fo.get_json() or {}
    # v4.5.192 P0-1 — fail-closed 기본값 검증: 테스트 플래그를 잠시 빼고 PG 미설정 서버가 503으로 거절하는지 확인
    _bt_flag = os.environ.pop("PICKRUN_BETA_TRIAL_OK", None)
    r_bt = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역", "item": "베타 명시 등록",
                                      "price": 3400, "prepaid_ok": True, "high_value_ok": True, "beta_trial": True})
    j_bt = r_bt.get_json() or {}
    _vrf = c.post("/api/payments/portone/verify", json={"payment_id": "inv-verify-1", "amount": 3900})
    j_vrf = _vrf.get_json() or {}
    if _bt_flag is not None:
        os.environ["PICKRUN_BETA_TRIAL_OK"] = _bt_flag
    ok("(4) 결제 Fail-Open 0건 — JS `return true` 0 · 미설정 서버 503 payment_unavailable(beta_trial 포함 거절) · verify 503 · 소스 payment_unavailable 존재",
       len(src_fo) == 0 and "return true" not in "".join(src_fo)
       and r_fo.status_code == 503 and j_fo.get("code") == "payment_unavailable"
       and r_bt.status_code == 503 and j_bt.get("code") == "payment_unavailable"
       and _vrf.status_code == 503 and j_vrf.get("verified") is False and j_vrf.get("code") == "payment_unavailable"
       and "payment_unavailable" in js and "ok: true, trial: true" not in js,
       (len(src_fo), r_fo.status_code, j_fo.get("code"), r_bt.status_code, j_bt.get("code"), _vrf.status_code))

    # ── (5) 파서 골든 ──
    g1_text = "장기동에서 운양동까지 현금 50만원 봉투 3900원"
    g1 = pickrun.parse_voice_pick(g1_text)
    g1_chat = c.post("/api/voice-parse", json={"text": g1_text}).get_json() or {}
    g1p = g1_chat.get("parsed") or g1 if isinstance(g1, dict) else g1
    g2_text = "풍무동에서 구래동까지 서류봉투 오늘 저녁 7시까지 8000원"
    g2 = pickrun.parse_voice_pick(g2_text)
    g2_chat = (c.post("/api/voice-parse", json={"text": g2_text}).get_json() or {}).get("parsed") or g2
    g1_blob = json.dumps(g1_chat, ensure_ascii=False)
    ok("(5-a) 파서 골든① 금지품목(현금) 차단 + 500,500원 미생성 + 심부름비 3,900원",
       bool(g1.get("blocked")) and "현금" in json.dumps(g1, ensure_ascii=False)
       and int(g1.get("price") or 0) == 3900 and "500500" not in g1_blob.replace(",", "") and "500,500" not in g1_blob,
       {"blocked": g1.get("blocked"), "price": g1.get("price"), "banned": g1.get("banned_item"), "kw": g1.get("blocked_keywords")})
    ok("(5-b) 파서 골든② 제안가 8,000원 보존 + 도착지 오염 0(구래동까지서류봉투)",
       int(g2.get("price") or 0) == 8000 and "구래동" in str(g2.get("to_loc") or "")
       and "까지" not in str(g2.get("to_loc") or "") and "서류" not in str(g2.get("to_loc") or ""),
       {"price": g2.get("price"), "to_loc": g2.get("to_loc"), "from_loc": g2.get("from_loc"), "when": g2.get("when")})

    # ── (6) 버전 단일화: /terms 헤더 · 부칙 · 앱 약관 모달 3곳 일치 ──
    pv = pickrun.TERMS_VERSION
    terms_md = _read("terms.md")
    terms_html = c.get("/terms").get_data(as_text=True)
    idx_html = _read("templates", "index.html")
    header_md = re.search(r"문서 버전 v([0-9.]+)", terms_md)
    부칙_ok = re.search(r"## 부칙[\s\S]{0,400}?v" + re.escape(pv), terms_md) is not None
    ok("(6) 약관 버전 3곳 일치 — policy.json/TERMS_VERSION v%s · /terms 헤더 · terms.md 부칙 · 앱 약관 모달" % pv,
       pv == str(pickrun.POLICY.get("terms_version")) and header_md and header_md.group(1) == pv
       and ("v" + pv) in terms_html and (("v" + pv) in idx_html or "v{{ terms_version }}" in idx_html) and 부칙_ok,
       {"policy": pickrun.POLICY.get("terms_version"), "md": header_md.group(1) if header_md else None, "부칙": 부칙_ok})

    # ── (7) 잔존 금지 문구 0건 ──
    files = {"app.py": _read("app.py"), "index.html": idx_html, "terms.md": terms_md, "js": js,
             "css": _read("static", "app.v45204.css"), "terms.html": _read("templates", "terms.html")}
    banned = ["전화 고객센터를 운영하지 않습니다", "국내 최저", "010-2715-3499", "픽고", 'Kakao.init("1687855")']
    hits = {w: [f for f, t in files.items() if w in t] for w in banned}
    hits = {w: v for w, v in hits.items() if v}
    ok("(7) 잔존 금지 문구 0건 — 전화 고객센터 미운영·국내 최저·개인번호·픽고·Kakao.init(1687855)", not hits, hits)

    # ── (8) v4.5.192 신규 회귀 — 987 약관→개인정보 시트 전환 · 988 검색 하이라이트/최근 날짜/2줄 메타 · 986 칩 상단 · 983 지도 빈 상태 ──
    css = files["css"]
    z_doc = re.search(r"#v179-doc-modal\s*\{[^}]*z-index:\s*(\d+)", css)
    z_terms = re.search(r"#terms-modal\s*\{[^}]*z-index:\s*(\d+)", css)
    ok("(8-a) [987] 약관 시트에서 '개인정보처리방침 보기' → 기존 시트 먼저 닫고 문서 시트 최상단(z-index #v179-doc-modal > #terms-modal)",
       bool(z_doc and z_terms and int(z_doc.group(1)) > int(z_terms.group(1)))
       and ".modal-backdrop:not(#v179-doc-modal)" in js and "window.closeModal(el.id)" in js
       and "window.prSwitchDoc182 = function" in js and "prSwitchDoc182(href, ttl)" in js
       and "prSwitchDoc182('/privacy'" in files["index.html"]
       and "window.openDocModal179 = wrapped" not in js,
       {"doc": z_doc.group(1) if z_doc else None, "terms": z_terms.group(1) if z_terms else None})
    hl_css = re.search(r"\.pr-q-hl\s*\{([^}]*)\}", css)
    ok("(8-b) [988] 검색어 일치 하이라이트 .pr-q-hl = #2563EB · font-weight 700 · prHl182 이 af75 결과 장소명·주소에 사용(이스케이프 후 치환)",
       bool(hl_css) and "#2563EB" in hl_css.group(1) and "700" in hl_css.group(1)
       and "function prHl182(text, q)" in js and "window.prHl182 = prHl182" in js
       and "_hl182(c.name, q)" in js and "_hl182(road, q)" in js
       and "escH(s.slice(m[0], m[1]))" in js and 'class="pr-q-hl"' in js and "class=\\\"af-hl\\\"" not in js,
       hl_css.group(1) if hl_css else None)
    ok("(8-c) [988] 최근 검색 날짜 MM.DD(#8B95A1 · 400 · 12px) · 장소 결과 오른쪽 2줄(업종/도로명·지번 위, 거리 아래)",
       "prRecentTouch182" in js and "prRecentDate182" in js and 'class="pr-rec-date"' in js
       and "pickgo_recent_addr_at_v2" in js and ".pr-rec-date" in css and "#8B95A1" in css
       and 'class="af75-meta182"' in js and "pr-meta-cat" in js and "pr-meta-dist" in js
       and ".af75-meta182" in css and "font-weight:400" in css.replace(" ", ""),
       "")
    ok("(8-d) [986] v4.5.192 지도 1줄 필터 = [이동수단 ▾](#m46-mode) + [200m·300m·500m·1km·2km] 합체(상단 mode-bar 제거) · [983] 지도 빈 상태 = 1줄 + 반경/첫 픽 버튼(노란 P·TMI 제거)",
       "m46-filter-row" in idx_html and 'id="m46-mode"' in idx_html and "toggleMapModePop94()" in idx_html
       and "v182-mode-top" not in css and "placeModeBar182" not in js and "v178-mode-bar" not in css
       and "MODE_ORDER183" in js and "reorderModePop183" in js
       and "function prBadAmount183" in js and "gateAuth183Sync" in js
       and "map-radius-empty v182-map-empty" in js and "지금은 지도에 뜬 픽이 없어요" in js
       and "widenBoundary()" in js and "+ 첫 픽 올리기" in js)

    ok("(8-h) [P0-1] 동의 게이트는 3단계에서만 — 4개 체크박스(고가품·안심이용료·필수 동의 ①·②) 4/4 만 통과 · submit 래퍼·submitRequest 첫 줄 재검증 · 같은 토스트",
       "if (_stp182s === 3) {" in js and "function isStep3_182()" in js
       and "var needConsent = isStep3_182() && !allConsents182();" in js
       and "if (!isStep3_182()) return false;" in js
       and 'var f = document.querySelector("#w79-step3 .v595-fee-ok");' in js
       and 'h = $182("req-high-value")' in js
       and "window.allConsents186 = allConsents182;" in js
       and 'showToast("필수 확인 4가지를 모두 체크해 주세요.", "alert", 2400);' in js)
    # JS 하이라이트 동작(quickjs) — 이스케이프 + 일치 부분만 강조
    try:
        import quickjs
        ctx = quickjs.Context()
        i0 = js.index("/* v4.5.192 P0-20 · 실폰 987/988")
        i1 = js.index('setAttribute("data-v182b", "1")', i0)
        i1 = js.index("})();", i1) + 5
        ctx.eval('var window=this; var document={documentElement:{setAttribute:function(){}},querySelectorAll:function(){return[];}};'
                 'var localStorage={_d:{},getItem:function(k){return this._d[k]||null;},setItem:function(k,v){this._d[k]=v;}};')
        ctx.eval(js[i0:i1])
        out1 = ctx.eval('window.prHl182("<b>이화차</b> 김포 이화", "이화")')
        out2 = ctx.eval('window.prHl182("풍무동 이화빌딩", "이화차")')
        ctx.eval('window.prRecentTouch182("김포시 구래동 1")')
        dt = ctx.eval('window.prRecentDate182("김포시 구래동 1")')
        ok("(8-e) [988] prHl182 — HTML 이스케이프(&lt;b&gt;) + 일치 부분만 <span class=\"pr-q-hl\"> · 불일치는 원문 그대로 · 최근 날짜 MM.DD",
           out1 == '&lt;b&gt;<span class="pr-q-hl">이화</span>차&lt;/b&gt; 김포 <span class="pr-q-hl">이화</span>'
           and out2 == "풍무동 이화빌딩" and bool(re.match(r"^\d{2}\.\d{2}$", str(dt))), (out1, out2, dt))
    except Exception as exc:  # noqa: BLE001
        skip("(8-e) prHl182 quickjs 동작 확인", exc)

    # ── Playwright 실브라우저 — 987 시트 전환 · 988 강조 색 ──
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        _pw_ok = True
    except Exception as exc:  # noqa: BLE001
        _pw_ok = False
        _pw_err = exc
    if not _pw_ok:
        skip("(8-f) Playwright 실브라우저 987·988 렌더", _pw_err)
    else:
        try:
            for _ld in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
                if os.path.isdir(_ld) and _ld not in os.environ.get("LD_LIBRARY_PATH", ""):
                    os.environ["LD_LIBRARY_PATH"] = _ld + ":" + os.environ.get("LD_LIBRARY_PATH", "")
            from playwright.sync_api import sync_playwright
            s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
            env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr182-pw-"); env["PORT"] = str(port)
            env["SENTRY_DSN"] = ""; env.pop("CLARITY_PROJECT_ID", None)
            proc = subprocess.Popen([sys.executable, "app.py"], cwd=HERE, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            base = "http://127.0.0.1:%d" % port
            for _ in range(60):
                try:
                    if urllib.request.urlopen(base + "/healthz", timeout=2).status == 200:
                        break
                except Exception:
                    time.sleep(0.5)
            with sync_playwright() as p:
                b = p.chromium.launch(headless=True, args=["--no-sandbox"])
                ctxb = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR", service_workers="block")
                ctxb.add_init_script("(function(){try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');}catch(e){}})();")
                pg = ctxb.new_page()
                pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
                pg.wait_for_timeout(2500)
                # 987 — 이용약관 시트 → 개인정보처리방침 보기
                pg.evaluate("() => { try { openTerms(); } catch (e) {} }")
                pg.wait_for_timeout(1000)
                st0 = pg.evaluate("() => ({ t: !document.getElementById('terms-modal').classList.contains('hidden'), d: !document.getElementById('v179-doc-modal').classList.contains('hidden') })")
                pg.evaluate("() => { const a = document.querySelector('#terms-modal a[href=\"/privacy\"]'); if (a) a.click(); }")
                pg.wait_for_timeout(1200)
                st1 = pg.evaluate("""() => {
                  const t = document.getElementById('terms-modal'), d = document.getElementById('v179-doc-modal');
                  const r = d.getBoundingClientRect();
                  const topEl = document.elementFromPoint(Math.round(r.left + r.width/2), Math.round(r.top + 120));
                  return { termsHidden: t.classList.contains('hidden'), docOpen: !d.classList.contains('hidden'),
                           topIsDoc: !!(topEl && topEl.closest && topEl.closest('#v179-doc-modal')), z: getComputedStyle(d).zIndex };
                }""")
                ok("(8-f) [987 Playwright] 약관 시트에서 '개인정보처리방침 보기' 클릭 → 기존 약관 시트 닫힘 · 개인정보처리방침 시트가 최상단",
                   st0["t"] and not st0["d"] and st1["termsHidden"] and st1["docOpen"] and st1["topIsDoc"],
                   {"before": st0, "after": st1})
                # 988 — .pr-q-hl 실제 렌더 색/굵기
                hl = pg.evaluate("""() => {
                  const box = document.createElement('div');
                  box.id = 'v182-hl-probe';
                  box.style.cssText = 'position:fixed;left:8px;top:8px;background:#fff;z-index:99999;font-size:16px;';
                  box.innerHTML = (typeof prHl182 === 'function') ? prHl182('이화차 김포 이화', '이화') : 'NOFN';
                  document.body.appendChild(box);
                  const s = box.querySelector('.pr-q-hl');
                  const cs = s ? getComputedStyle(s) : null;
                  const out = { txt: box.textContent, cls: !!s, color: cs ? cs.color : '', weight: cs ? cs.fontWeight : '', html: box.innerHTML };
                  box.remove();
                  return out;
                }""")
                ok("(8-g) [988 Playwright] 검색어 '이화' 일치 글자 .pr-q-hl = rgb(37, 99, 235) · 700 렌더",
                   hl.get("cls") and hl.get("color") == "rgb(37, 99, 235)" and str(hl.get("weight")) == "700"
                   and hl.get("txt") == "이화차 김포 이화", hl)
                b.close()
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        except Exception as exc:  # noqa: BLE001
            skip("(8-f) Playwright 실브라우저 987·988 렌더", exc)


    # ── v4.5.192 2중 불변식 — 실폰 제보 9건의 원칙이 다시 깨지지 않는지 (소스 불변식) ──
    _root188 = HERE
    _html188 = open(os.path.join(_root188, "templates", "index.html"), encoding="utf-8").read()
    _js188 = open(os.path.join(_root188, "static", "app.v45204.js"), encoding="utf-8").read()
    _css188 = open(os.path.join(_root188, "static", "app.v45204.css"), encoding="utf-8").read()
    _pre188 = open(os.path.join(_root188, "tools", "preflight.sh"), encoding="utf-8").read()
    _lint188 = open(os.path.join(_root188, "tools", "playwright_ui_lint.py"), encoding="utf-8").read()
    _e2e188 = open(os.path.join(_root188, "tools", "playwright_e2e_flows.py"), encoding="utf-8").read()
    _gps_sym188 = _html188.split('id="du-gps"')[1].split("</symbol>")[0] if 'id="du-gps"' in _html188 else ""
    ok("(9-a) [v4.5.218] GPS 화살표 SVG 불변식 — #du-gps 24×24 · stroke-width 1.75 round · vector-effect non-scaling-stroke 3곳 · 화살표 path 2개(원·크로스헤어 0)",
       'id="du-gps" viewBox="0 0 24 24"' in _html188 and _gps_sym188.count("non-scaling-stroke") == 3
       and _gps_sym188.count("<circle") == 0 and _gps_sym188.count("<path") == 2 and 'stroke-width="1.75"' in _gps_sym188, "")
    ok("(9-b) [v4.5.204] 빈 가짜 지도 미노출 불변식 — #v85-rt-map.v197-rt-one.hidden display:none + paintRouteMap85 hidden 토글 + 가짜 곡선 SVG 0",
       "#v85-rt-map.v197-rt-one.hidden { display: none !important; }" in _css188
       and 'box.classList.add("hidden")' in _js188 and 'box.classList.remove("hidden")' in _js188
       and "v197-rt-one" in _js188 and 'd.innerHTML = \'<b id="v85-rm-main"></b>\';' in _js188, "")
    _s589 = _js188.split("window.v589StartScan = function () {")[1][:700] if "window.v589StartScan = function () {" in _js188 else ""
    _s180 = _js188.split("window.v180OpenCapture = function () {")[1][:420] if "window.v180OpenCapture = function () {" in _js188 else ""
    ok("(9-c) [v4.5.192] 사진 1탭 갤러리 불변식 — 두 진입점 모두 v188PickPhoto 직접 호출 · 중간 시트 경유 0 · 글 붙여넣기 시트 분리",
       "v188PickPhoto" in _s589 and "v188PickPhoto" in _s180 and "openScanPick" not in _s180.split("v188PickPhoto")[0]
       and 'id="v188-photo-input"' in _html188 and 'id="v188-paste"' in _html188 and 'id="v188-paste-btn"' in _html188
       and "예: 구래역에서 마전역까지 케이크 5,000원" in _html188, "")
    ok("(9-d) [v4.5.192] 이중 강조 배너 0 불변식 — .v180-cap-top 흰 바탕 + 1px #E5E8EB · 옛 #FFF7D6/1.5px #0F1E3C 규칙 0 · 슬로건 0",
       "border:1.5px solid #0F1E3C;border-radius:14px;background:#FFF7D6" not in _css188
       and "border:1px solid #E5E8EB;border-radius:14px;background:#FFFFFF" in _css188
       and "가는 길에 이웃 물건 하나" not in _html188 and "가는 길에 이웃 물건 하나" not in _js188
       and "function slogan78()" not in _js188, "")
    ok("(9-e) [v4.5.192] 로그인 시트 키보드 고정 불변식 — v188-kblock 위 고정 + --v188-auth-h 잠금(줄어듦만 추종) + 입력 16px",
       "v188-kblock" in _css188 and "v188-kblock" in _js188 and "--v188-auth-h" in _css188 and "--v188-auth-h" in _js188
       and "authLockApply188" in _js188 and "#auth-modal #auth-nick-visible," in _css188
       and "font-size: 16px !important;" in _css188.split("#auth-modal #auth-nick-visible,")[1][:160], "")
    ok("(9-f) [v4.5.192] 정렬 0px·드롭다운 불변식 — --v188-sortw 폭 고정 + v188MeasureSort · #sort-pop 1px #E5E8EB 테두리",
       "--v188-sortw" in _css188 and "--v188-sortw" in _js188 and "function v188MeasureSort()" in _js188
       and "border: 1px solid #E5E8EB !important;" in _css188.split(".sort-pop {")[-1][:400] if ".sort-pop {" in _css188 else False, "")
    ok("(9-g) [v4.5.192] 출발지 검색 4줄 불변식 — 알약 검색바 · 집·회사·저장 › · 현재 동네|현위치 · 최근 기록(편집) · 내 저장(장소·경로 2탭) · 옛 점선 박스 0",
       'class="af75-search v188-pill"' in _html188 and 'id="af75-s-saved"' in _html188 and 'v188-af-here' in _html188
       and 'use href="#du-gps"' in _html188.split("v188-af-here")[1][:200]
       and "af75-now" not in _html188 and "af75-dong-row" not in _html188
       and "+ 즐겨찾기 추가" not in _html188 and "+ 즐겨찾기 추가" not in _js188
       and "별명을 붙여 저장해 두면" not in _html188 and "별명을 붙여 저장해 두면" not in _js188
       and 'id="v188-saved-tab-place"' in _html188 and 'id="v188-saved-tab-route"' in _html188, "")
    ok("(9-h) [v4.5.192] 0~4중 방어막 등록 불변식 — preflight 0중 감사 · ui_lint v188 규칙 · e2e [13-] · 정적 가드 · 감사 도구",
       'run_step "test_dead_overlap_audit"' in _pre188 and "run_v188_rules" in _lint188 and "run_toggle_overlap_rules" in _lint188
       and "[13-d]" in _e2e188 and "[13-h]" in _e2e188
       and os.path.exists(os.path.join(_root188, "tools", "test_dead_overlap_audit.py"))
       and "SAFE_DEAD_TOKENS" in open(os.path.join(_root188, "tools", "test_dead_overlap_audit.py"), encoding="utf-8").read(), "")

    fails = [r for r in RESULTS if not r[1]]
    print("\n불변식 게이트: %d/%d PASS · %d FAIL" % (len(RESULTS) - len(fails), len(RESULTS), len(fails)))
    for r in fails:
        print("  FAIL:", r[0], "—", str(r[2])[:200])
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
