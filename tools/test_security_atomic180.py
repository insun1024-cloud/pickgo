#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.180 — 동시 매칭 · 멱등성 · 상태 머신 · $0 7중 보안 검증 스크립트.

실행: SENTRY_DSN="" python3 tools/test_security_atomic180.py
(임시 DATA_DIR 를 만들고 Flask 테스트 클라이언트로만 확인합니다. 라이브·Sentry 무접촉)
"""
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
DATA_DIR = tempfile.mkdtemp(prefix="pr180-sec-")
os.environ["DATA_DIR"] = DATA_DIR
os.environ["SENTRY_DSN"] = ""
os.environ.pop("CLARITY_PROJECT_ID", None)
os.environ.pop("PICKRUN_RATE_LIMIT", None)
os.environ.setdefault("PICKGO_SESSION_SECRET", "v214-guard-local-secret")
os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")   # v4.5.221 로컬 체험 접수 허용(이 스크립트는 임시 DATA_DIR 전용)

import app as pickrun  # noqa: E402
import _auth214  # noqa: E402,v4.5.221 X-User→서명 쿠키
pickrun.app.test_client = _auth214.wrap_factory(pickrun, pickrun.app.test_client)

TINY_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
RESULTS = []


def ok(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (" — " + str(detail)[:260] if detail else ""), flush=True)


def client():
    return pickrun.app.test_client()


def _seed_adult181(uid):
    """v4.5.181 만 19세 미만·생년월일 미입력 러너 활동 하드 차단 — 테스트 러너 계정에 생년월일을 심습니다."""
    try:
        import sqlite3
        conn = sqlite3.connect(pickrun.DB_PATH)
        conn.execute("CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, nickname TEXT NOT NULL, verified INTEGER DEFAULT 0, auth_method TEXT DEFAULT 'demo', warning_count INTEGER DEFAULT 0)")
        conn.execute("INSERT OR IGNORE INTO users (user_id, nickname, birthdate, adult_ok) VALUES (?, ?, '19900101', 1)", (uid, uid))
        try:
            conn.execute("UPDATE users SET birthdate = CASE WHEN IFNULL(birthdate, '') = '' THEN '19900101' ELSE birthdate END, adult_ok = 1 WHERE user_id = ?", (uid,))
        except sqlite3.OperationalError:
            pass
        conn.commit()
        conn.close()
    except Exception:
        pass


def hdr(uid, xff=None, extra=None):
    if str(uid).startswith("runner") or str(uid).startswith("r_") or str(uid).startswith("race") or "runner" in str(uid):
        _seed_adult181(uid)
    h = {"X-User": uid}
    if xff:
        h["X-Forwarded-For"] = xff
    if extra:
        h.update(extra)
    return h


def new_call(c, uid, **kw):
    body = {"from_loc": "김포시 풍무동", "to_loc": "인천시 마전동", "item": "테스트 물건",
            "price": 3400, "prepaid_ok": True, "high_value_ok": True, "distance_m": 300,
            "weight_kg": 1, "people_needed": 1,
            "beta_trial": True}  # v4.5.182 P0-13 — 미연동 베타: 실제 결제 없이 접수임을 클라이언트처럼 명시
    body.update(kw)
    r = c.post("/api/calls", json=body, headers=hdr(uid))
    return r, (r.get_json(silent=True) or {})


def main():
    c = client()
    XFF = "10.%d.%d.%d" % (random.randint(1, 250), random.randint(1, 250), random.randint(1, 250))

    # ── 1) 보안 헤더 5종 ────────────────────────────────────────────────
    r = c.get("/", headers=hdr("sec-user", XFF))
    hd = r.headers
    ok("헤더① X-Content-Type-Options nosniff", hd.get("X-Content-Type-Options") == "nosniff")
    ok("헤더② X-Frame-Options DENY", hd.get("X-Frame-Options") == "DENY", hd.get("X-Frame-Options"))
    ok("헤더③ Referrer-Policy", hd.get("Referrer-Policy") == "strict-origin-when-cross-origin", hd.get("Referrer-Policy"))
    csp = hd.get("Content-Security-Policy") or ""
    ok("헤더④ CSP (default-src 'self' · frame-ancestors 'none' · object-src 'none')",
       "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "object-src 'none'" in csp, csp[:120])
    ok("헤더 HTTP(로컬)에서는 HSTS 미강제", hd.get("Strict-Transport-Security") is None)
    c_https = client()
    r2 = c_https.get("/", headers={"X-Forwarded-Proto": "https"})
    ok("헤더⑤ HTTPS(X-Forwarded-Proto) 에서 HSTS + Secure 쿠키",
       (r2.headers.get("Strict-Transport-Security") or "").startswith("max-age=31536000")
       and "Secure" in (r2.headers.get("Set-Cookie") or ""),
       (r2.headers.get("Strict-Transport-Security"), (r2.headers.get("Set-Cookie") or "")[:120]))
    sc = client().get("/").headers.get("Set-Cookie") or ""
    ok("쿠키 HttpOnly + SameSite=Lax", "HttpOnly" in sc and "SameSite=Lax" in sc, sc[:90])
    r3 = c.post("/api/logout", headers=hdr("sec-user", XFF))
    ok("로그아웃 쿠키 삭제(HttpOnly·SameSite·Secure 플래그 유지)",
       "Max-Age=0" in (r3.headers.get("Set-Cookie") or "") and "HttpOnly" in (r3.headers.get("Set-Cookie") or ""),
       (r3.headers.get("Set-Cookie") or "")[:90])
    ra = c.get("/api/load", headers=hdr("sec-user", XFF))
    ok("API 응답에도 보안 헤더 5종 중 핵심 3종",
       ra.headers.get("X-Content-Type-Options") == "nosniff" and ra.headers.get("X-Frame-Options") == "DENY"
       and bool(ra.headers.get("Content-Security-Policy")))

    # ── 2) Rate Limit ──────────────────────────────────────────────────
    rlxff = "10.250.%d.%d" % (random.randint(1, 250), random.randint(1, 250))
    codes = []
    for i in range(31):
        rr = c.post("/api/auth", json={"nickname": "제한%d" % i, "birthdate": "19900101"},
                    headers=hdr("rl-%d" % i, rlxff))
        codes.append(rr.status_code)
    last = c.post("/api/auth", json={"nickname": "제한끝", "birthdate": "19900101"}, headers=hdr("rl-x", rlxff))
    ok("Rate Limit — /api/auth 30회/분 초과 시 429 + Retry-After",
       codes[:30] == [200] * 30 and last.status_code == 429 and last.headers.get("Retry-After"),
       "codes=%s last=%s" % (set(codes), last.status_code))
    ok("429 본문은 JSON(ok False · code rate_limited)", (last.get_json(silent=True) or {}).get("code") == "rate_limited")
    other = c.get("/healthz", headers=hdr("rl-x", rlxff))
    ok("다른 IP·비API 경로는 영향 없음", other.status_code == 200)

    # ── 3) 등록 멱등성 ──────────────────────────────────────────────────
    uid_o = "own-180-a"
    k = "idem-%d" % random.randint(1, 10 ** 9)
    r1, d1 = new_call(c, uid_o, idempotency_key=k)
    r2_, d2 = new_call(c, uid_o, idempotency_key=k)
    ok("멱등성 — 같은 idempotency_key 두 번 등록 시 같은 픽 1건",
       r1.status_code == 200 and d1.get("ok") and r2_.status_code == 200 and d2.get("ok")
       and d1.get("id") == d2.get("id") and d1.get("idempotent") is False and d2.get("idempotent") is True,
       (d1.get("id"), d2.get("id"), d2.get("idempotent")))
    conn = pickrun.get_db()
    try:
        n = conn.execute("SELECT COUNT(*) AS n FROM calls WHERE owner_id = ? AND item = ?", (uid_o, "테스트 물건")).fetchone()["n"]
    finally:
        conn.close()
    ok("멱등성 — DB에는 실제 1건만 저장", n == 1, n)
    hk = "hdr-%d" % random.randint(1, 10 ** 9)
    r3_, d3 = new_call(c, uid_o, idempotency_key=None)
    r3b = c.post("/api/calls", json={"from_loc": "김포시 풍무동", "to_loc": "인천시 마전동", "item": "헤더키 물건",
                                     "price": 3400, "prepaid_ok": True, "high_value_ok": True, "distance_m": 300, "beta_trial": True},
                 headers=hdr(uid_o, extra={"Idempotency-Key": hk}))
    r3c = c.post("/api/calls", json={"from_loc": "김포시 풍무동", "to_loc": "인천시 마전동", "item": "헤더키 물건",
                                     "price": 3400, "prepaid_ok": True, "high_value_ok": True, "distance_m": 300, "beta_trial": True},
                 headers=hdr(uid_o, extra={"Idempotency-Key": hk}))
    ok("멱등성 — Idempotency-Key 헤더도 동일 처리",
       r3b.status_code == 200 and r3c.status_code == 200
       and (r3b.get_json() or {}).get("id") == (r3c.get_json() or {}).get("id"), (r3b.status_code, r3c.status_code))

    # ── 4) 금액·수수료 서버 최종 재검증 ─────────────────────────────────
    rc, dc = new_call(c, "own-180-price", price=3400, flash=1, client_fee=0, total=1, net=999999)
    pr = dc.get("pricing") or {}
    ok("요금 서버 재계산 — 번개픽 포함 총액 3400+500+1000=4900 · 수수료 11% · 실수령 3030+800",
       rc.status_code == 200 and pr.get("total") == 4900 and pr.get("fee") == 3400 and pr.get("safe_fee") == 500
       and pr.get("flash_fee") == 1000 and pr.get("commission") == 370 and pr.get("net") == 3830,
       pr)
    rb, db_ = new_call(c, "own-180-price", price=1000)
    ok("요금 — 최소 금액 미만(1,000원)은 서버가 400으로 거부", rb.status_code == 400 and not db_.get("ok"), rb.status_code)
    rg = c.get("/api/calls/%s" % dc.get("id"), headers=hdr("own-180-price"))
    ok("상세 응답에 pricing 새 필드 추가(기존 필드 유지)",
       rg.status_code == 200 and (rg.get_json() or {}).get("call", {}).get("pricing", {}).get("total") == 4900
       and "price" in ((rg.get_json() or {}).get("call") or {}))

    # ── 5) 동시 매칭 원자성 ─────────────────────────────────────────────
    for trial in range(3):
        rq, dq = new_call(c, "own-race-%d" % trial)
        cid = dq.get("id")
        res = {}
        barrier = threading.Barrier(2)

        def grab(uid):
            cc = client()
            try:
                barrier.wait(timeout=5)
                rr = cc.post("/api/calls/%s/accept" % cid, json={"transit": "walk", "eta_min": 10},
                             headers=hdr(uid))
                res[uid] = (rr.status_code, (rr.get_json(silent=True) or {}).get("ok"))
            except Exception as exc:  # noqa: BLE001
                res[uid] = ("err", str(exc)[:120])

        t1 = threading.Thread(target=grab, args=("runner-race-a-%d" % trial,))
        t2 = threading.Thread(target=grab, args=("runner-race-b-%d" % trial,))
        t1.start(); t2.start(); t1.join(); t2.join()
        wins = [u for u, v in res.items() if v == (200, True)]
        lose = [u for u, v in res.items() if v[0] == 409]
        conn = pickrun.get_db()
        try:
            row = conn.execute("SELECT status, picker_id FROM calls WHERE id = ?", (cid,)).fetchone()
        finally:
            conn.close()
        if trial == 0:
            ok("동시 수락 — 같은 순간 두 명이 수락해도 정확히 1명만 성공(나머지 409)",
               len(wins) == 1 and len(lose) == 1 and row["status"] == "active" and row["picker_id"] == wins[0],
               "res=%s row=%s" % (res, dict(row)))
        else:
            ok("동시 수락 반복 %d — 1명 성공·1명 409 유지" % (trial + 1),
               len(wins) == 1 and len(lose) == 1 and row["picker_id"] == wins[0], res)

    # ── 6) 상태 머신 잠금 + 중복 완료 방지 + IDOR ───────────────────────
    ro, do = new_call(c, "own-sm")
    cid = do.get("id")
    r_open_step = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("runner-sm"))
    ok("상태 머신 — 매칭 전(open) 픽에 step 시도 거부(400/403)",
       r_open_step.status_code in (400, 403), r_open_step.status_code)
    racc = c.post("/api/calls/%s/accept" % cid, json={"transit": "walk", "eta_min": 10}, headers=hdr("runner-sm"))
    ok("수락 성공(active)", racc.status_code == 200)
    # IDOR: 제3자 (v4.5.182 P0-12 — 비로그인은 401 · 로그인한 당사자가 아니면 403)
    _seed_adult181("stranger-180")
    rg3 = c.get("/api/calls/%s" % cid, headers=hdr("stranger-180"))
    rc3 = c.get("/api/calls/%s/chat" % cid, headers=hdr("stranger-180"))
    rs3 = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("stranger-180"))
    rl3 = c.post("/api/calls/%s/location" % cid, json={"lat": 37.6, "lng": 126.7}, headers=hdr("stranger-180"))
    rp3 = c.post("/api/calls/%s/pickup-photo" % cid, json={"photo": TINY_PNG}, headers=hdr("stranger-180"))
    rcr3 = c.post("/api/calls/%s/confirm-receipt" % cid, json={}, headers=hdr("stranger-180"))
    ok("IDOR — 타인 픽 상세·채팅·단계·위치·사진·수령확인 모두 403",
       all(x.status_code == 403 for x in (rg3, rc3, rs3, rl3, rp3, rcr3)),
       [x.status_code for x in (rg3, rc3, rs3, rl3, rp3, rcr3)])
    # 픽 집기 사진 없이 step → 차단
    rs0 = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("runner-sm"))
    ok("단계 — 픽 집기 1컷 없이 픽업 출발 차단(blocked=pickup_photo_required)",
       rs0.status_code == 400 and (rs0.get_json() or {}).get("blocked") == "pickup_photo_required", rs0.status_code)
    # 업로드 검증: SVG·텍스트·너무 큰 사진 거부
    rbad1 = c.post("/api/calls/%s/pickup-photo" % cid,
                   json={"photo": "data:image/svg+xml;base64,PHN2Zy8+"}, headers=hdr("runner-sm"))
    rbad2 = c.post("/api/calls/%s/pickup-photo" % cid,
                   json={"photo": "data:image/png;base64," + ("A" * 3_000_000)}, headers=hdr("runner-sm"))
    rbad3 = c.post("/api/calls/%s/pickup-photo" % cid,
                   json={"photo": "data:image/png;base64,aGVsbG8="}, headers=hdr("runner-sm"))
    ok("업로드 검증 — SVG·초대용량·매직바이트 불일치 모두 400",
       all(x.status_code == 400 for x in (rbad1, rbad2, rbad3)), [x.status_code for x in (rbad1, rbad2, rbad3)])
    rp_ok = c.post("/api/calls/%s/pickup-photo" % cid, json={"photo": TINY_PNG}, headers=hdr("runner-sm"))
    ok("업로드 검증 — 정상 PNG 1장 통과", rp_ok.status_code == 200, rp_ok.status_code)
    rs1 = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("runner-sm"))
    rs2 = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("runner-sm"))
    rs3b = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("runner-sm"))
    conn = pickrun.get_db()
    try:
        done_row = conn.execute("SELECT status, step, done_at FROM calls WHERE id = ?", (cid,)).fetchone()
    finally:
        conn.close()
    ok("상태 머신 — open→active→step1→step2→done(step3) 정상 전이",
       rs1.status_code == 200 and rs2.status_code == 200 and rs3b.status_code == 200
       and done_row["status"] == "done" and int(done_row["step"]) == 3,
       (rs1.status_code, rs2.status_code, rs3b.status_code, dict(done_row)))
    rs4 = c.post("/api/calls/%s/step" % cid, json={"action": "next"}, headers=hdr("runner-sm"))
    ok("중복 완료 차단 — 완료된 픽에 step 다시 호출 시 409 already",
       rs4.status_code == 409 and (rs4.get_json() or {}).get("already") is True, rs4.status_code)
    rcr1 = c.post("/api/calls/%s/confirm-receipt" % cid, json={}, headers=hdr("own-sm"))
    rcr2 = c.post("/api/calls/%s/confirm-receipt" % cid, json={}, headers=hdr("own-sm"))
    ok("중복 수령확인 — 두 번째는 already=True 로만 응답(중복 정산 없음)",
       rcr1.status_code == 200 and rcr2.status_code == 200 and (rcr2.get_json() or {}).get("already") is True)
    # 종료된 픽에 관한 쓰기(IDOR·상태)
    rloc_done = c.post("/api/calls/%s/location" % cid, json={"lat": 37.6, "lng": 126.7}, headers=hdr("runner-sm"))
    ok("완료된 픽에는 위치 공유 불가(400)", rloc_done.status_code == 400, rloc_done.status_code)

    # ── 7) 오류 응답에 스택·비밀값 비노출 ────────────────────────────────
    r404 = c.get("/api/does-not-exist-180", headers=hdr("sec-user", XFF))
    body404 = r404.get_data(as_text=True)
    ok("없는 API → JSON 오류(스택·경로 비노출)",
       r404.status_code == 404 and "Traceback" not in body404 and pickle_str(body404) is False
       and (r404.get_json(silent=True) or {}).get("ok") is False, body404[:120])
    ok("전역 예외 처리기 등록(Exception → 안전 500 JSON)", "def _err_any_180" in open(os.path.join(HERE, "app.py"), encoding="utf-8").read())

    # ── 8) 신뢰 표시 정직화 — 신규 계정 응답률 '기록 없음' ───────────────
    rpm = c.get("/api/mypickgo", headers=hdr("fresh-180-user"))
    bat = (rpm.get_json(silent=True) or {}).get("battery") or {}
    ok("신규 계정 신뢰 표시 — 응답률 '기록 없음'(response_rate_text) · 기존 필드 유지",
       bat.get("response_rate_text") == "기록 없음" and bat.get("response_rate") == 100 and bat.get("response_rate_known") is False,
       {k: bat.get(k) for k in ("response_rate", "response_rate_text", "response_rate_known")})

    # ── 9) SQLite 백업 헬퍼 ─────────────────────────────────────────────
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import backup_db  # noqa: E402
    bdir = tempfile.mkdtemp(prefix="pr180-bak-")
    br = backup_db.backup_db(src=pickrun.DB_PATH, dst_dir=bdir, keep=2)
    ok("backup_db — DB 백업 + integrity_check ok + sha256 기록",
       br.get("ok") and br.get("integrity") == "ok" and len(br.get("sha256") or "") == 64 and os.path.isfile(br.get("dest", "")),
       {k: br.get(k) for k in ("ok", "integrity", "bytes", "error")})
    ok("backup_db — .sha256 체크섬 파일 + verify OK", backup_db.verify_backup(br["dest"]).get("checksum_ok") is True)
    time.sleep(1.05)
    br2 = backup_db.backup_db(src=pickrun.DB_PATH, dst_dir=bdir, keep=2)
    time.sleep(1.05)
    br3 = backup_db.backup_db(src=pickrun.DB_PATH, dst_dir=bdir, keep=2)
    left = backup_db.list_backups(bdir)
    ok("backup_db — --keep 2 오래된 백업 자동 정리 · 남은 백업 모두 무결",
       len(left) == 2 and all(x["ok"] for x in left) and br3.get("ok") and len(br3.get("pruned") or []) >= 1,
       [x["name"] for x in left])
    bad = backup_db.backup_db(src=os.path.join(bdir, "nope.db"), dst_dir=bdir)
    ok("backup_db — 원본 없으면 ok=False(예외 없이 안전 종료)", bad.get("ok") is False and bad.get("error") == "source_db_not_found")
    # 백업 사본의 데이터가 실제로 읽히는지(복구 검증)
    conn = pickrun.get_db()
    try:
        orig_calls = conn.execute("SELECT COUNT(*) AS n FROM calls").fetchone()["n"]
    finally:
        conn.close()
    bconn = pickrun.sqlite3.connect(br3["dest"])
    try:
        bak_calls = bconn.execute("SELECT COUNT(*) AS n FROM calls").fetchone()[0]
    finally:
        bconn.close()
    ok("backup_db — 백업 사본 행 수 = 원본(calls %d건)" % orig_calls, bak_calls == orig_calls, bak_calls)

    # ── 10) HTML/JS 배포 형태 — 인라인 style 0, 보안 코드 존재 ────────────
    src_app = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    ok("app.py — 상태머신 CALL_STATUS_FLOW180 · compute_call_totals · _rate_limit180 · _is_https180",
       all(k in src_app for k in ("CALL_STATUS_FLOW180", "def compute_call_totals", "def _rate_limit180", "def _is_https180")))
    ok("app.py — 원자적 조건 UPDATE(WHERE id = ? AND status = 'open')",
       src_app.count("WHERE id = ? AND status = 'open'") >= 2)

    # 정리
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    shutil.rmtree(bdir, ignore_errors=True)
    fails = [r for r in RESULTS if not r[1]]
    print("\n보안·원자성 검증: %d/%d PASS · %d FAIL" % (len(RESULTS) - len(fails), len(RESULTS), len(fails)))
    for f in fails:
        print("  FAIL:", f[0], "—", str(f[2])[:200])
    return 0 if not fails else 1


def pickle_str(s):
    return ("SECRET" in s) or (os.environ.get("SENTRY_DSN", "x") not in ("", "x") and os.environ.get("SENTRY_DSN") in s)


if __name__ == "__main__":
    sys.exit(main())
