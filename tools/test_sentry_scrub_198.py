#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.200 P0 보안 — Sentry before_send / before_breadcrumb / anomaly 마스킹 영구 회귀 테스트.

실행: SENTRY_DSN="" python3 tools/test_sentry_scrub_198.py
외부 Sentry 로 전송하지 않습니다. 실제 init 인자와 스크러버 결과를 로컬에서만 검증합니다.
"""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
DATA_DIR = tempfile.mkdtemp(prefix="pr198-sentry-")
os.environ["DATA_DIR"] = DATA_DIR
os.environ["SENTRY_DSN"] = ""
os.environ.pop("CLARITY_PROJECT_ID", None)

import app as pickrun  # noqa: E402

RESULTS = []


def ok(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (" — " + str(detail)[:280] if detail and not cond else ""), flush=True)


def json_text(obj):
    return json.dumps(obj, ensure_ascii=False, default=str)


def main():
    raw = {
        "phone_dash": "010-2715-3499",
        "phone_plain": "01027153499",
        "phone_seoul": "02-1234-5678",
        "bank": "국민은행 123456-01-234567",
        "account": "계좌 110-123-456789",
        "barcode": "8801234567890",
        "lobby": "1234",
        "gate": "9876*",
        "dongho": "103동 1204호",
        "detail": "김포시 마전동 1033 103동 1204호",
        "token": "sk_live_SECRET_TOKEN_998877",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzZWNyZXQxMjM0NTYifQ.abcdefghijklmnop123456",
        "cookie": "pickgo_uid=secret-cookie-value-12345",
    }

    # ── 1) init 인자 — before_send / before_breadcrumb 필수 연결 ─────────────
    src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    ok("app.py sentry_sdk.init 에 before_send=_sentry_before_send 연결",
       "before_send=_sentry_before_send" in src and "def _sentry_before_send(event, hint=None)" in src)
    ok("app.py sentry_sdk.init 에 before_breadcrumb=_sentry_before_breadcrumb 연결",
       "before_breadcrumb=_sentry_before_breadcrumb" in src and "def _sentry_before_breadcrumb(breadcrumb, hint=None)" in src)
    ok("sentry_anomaly 가 detail 을 같은 스크러버(_scrub_sentry_value)로 마스킹",
       "safe_detail = _scrub_sentry_value(detail)" in src and 'json.dumps(safe_detail' in src)

    # ── 2) 예외 프레임 — locals / context_line / exception value ─────────────
    event = {
        "event_id": "abc123",
        "level": "error",
        "release": "pickrun@4.5.200",
        "message": "failed delivery to " + raw["detail"] + " / " + raw["phone_dash"],
        "exception": {"values": [{"type": "ValueError", "value": "gate " + raw["gate"] + " acct " + raw["bank"],
                                  "stacktrace": {"frames": [
                                      {"filename": "app.py", "function": "submit",
                                       "context_line": f"phone={raw['phone_dash']} addr={raw['dongho']}",
                                       "locals": {
                                           "phone": raw["phone_dash"],
                                           "tel": raw["phone_plain"],
                                           "detail_addr": raw["detail"],
                                           "from_detail": raw["dongho"],
                                           "to_detail": raw["detail"],
                                           "gate_pw": raw["lobby"],
                                           "door_pw": raw["gate"],
                                           "entrance": "공동현관 " + raw["lobby"],
                                           "access_info": "비번 " + raw["gate"],
                                           "bank_account": raw["bank"],
                                           "barcode": raw["barcode"],
                                           "token": raw["token"],
                                           "authorization": "Bearer " + raw["token"],
                                           "cookie": raw["cookie"],
                                           "safe_amount": 4500,
                                       }},
                                  ]}}]},
        "request": {
            "url": f"https://pickrun.kr/api/calls?phone={raw['phone_plain']}&barcode={raw['barcode']}",
            "headers": {
                "Authorization": "Bearer " + raw["token"],
                "Cookie": raw["cookie"],
                "X-User": "u_public_123",
                "Content-Type": "application/json",
            },
            # Sentry might keep the parsed JSON body as a string here.
            "data": json.dumps({
                "from_loc": "김포시 마전동", "to_loc": "김포시 풍무동",
                "detail_addr": raw["detail"], "from_detail": raw["dongho"], "to_detail": raw["detail"],
                "gate_pw": raw["lobby"], "door_pw": raw["gate"],
                "access_info": "공동현관 " + raw["lobby"],
                "phone": raw["phone_dash"], "bank_account": raw["account"],
                "barcode": raw["barcode"], "gift_token": raw["token"],
                "item": "식빵 2개", "price": 4500,
            }, ensure_ascii=False),
        },
        "extra": {
            "note": f"문 앞에 두고 공동현관 비밀번호 {raw['lobby']} / 비번: {raw['gate']}",
            "계좌": raw["bank"],
            "상세주소": raw["detail"],
            "공동현관": raw["lobby"],
            "비밀번호": raw["gate"],
            "바코드": raw["barcode"],
            "token": raw["token"],
            "header_cookie": raw["cookie"],
        },
        "breadcrumbs": [{
            "category": "http", "message": "GET /api/load?token=" + raw["token"],
            "data": {"url": "https://pickrun.kr/?phone=" + raw["phone_plain"], "body": "gate_pw=" + raw["lobby"]},
        }],
        "tags": {"route": "request", "phone": raw["phone_dash"]},
        "user": {"id": "u_public_123", "ip_address": "203.0.113.9", "email": "x@example.com"},
        "timestamp": 1790000000,
    }

    cleaned = pickrun._sentry_before_send(event, {})
    out = json_text(cleaned)
    leak_targets = [
        raw["phone_dash"], raw["phone_plain"], raw["phone_seoul"],
        "123456-01-234567", "110-123-456789", raw["barcode"], raw["token"], raw["jwt"],
        raw["cookie"], raw["detail"], raw["dongho"], "1204호", "103동",
        "1234", "9876*", "203.0.113.9", "x@example.com",
    ]
    leaks = [x for x in leak_targets if x in out]
    ok("Sentry 이벤트 — 예외 프레임·요청 JSON·extra·tag·user·breadcrumb 원문 유출 0건", not leaks, leaks)

    # ── 3) 세부 유형별 [REDACTED] 마스킹 검증 ─────────────────────────────────
    probe = pickrun._sentry_before_send({
        "message": (
            f"전화 {raw['phone_dash']} / {raw['phone_plain']} / {raw['phone_seoul']} "
            f"계좌 {raw['bank']} / {raw['account']} "
            f"공동현관 비밀번호 {raw['lobby']} / 비번: {raw['gate']} "
            f"상세주소 {raw['detail']} 바코드 {raw['barcode']} "
            f"Bearer {raw['token']} barcode: {raw['barcode']}"
        ),
        "extra": {"phone": raw["phone_dash"], "detail_addr": raw["detail"], "gate_pw": raw["lobby"],
                  "account": raw["account"], "barcode": raw["barcode"], "token": raw["token"]},
    }, {})
    pout = json_text(probe)
    ok("전화번호(하이픈·무하이픈·지역번호) 마스킹",
       all(x not in pout for x in (raw["phone_dash"], raw["phone_plain"], raw["phone_seoul"])) and "[REDACTED]" in pout)
    ok("한국 은행 계좌 패턴 마스킹", all(x not in pout for x in ("123456-01-234567", "110-123-456789")))
    ok("공동현관/도어 비밀번호 마스킹", "1234" not in pout and "9876*" not in pout)
    ok("상세주소·동/호수 마스킹", raw["detail"] not in pout and raw["dongho"] not in pout and "1204호" not in pout)
    ok("바코드·토큰·인증 헤더·쿠키 마스킹",
       all(x not in out for x in (raw["barcode"], raw["token"], raw["jwt"], raw["cookie"])))
    ok("민감하지 않은 금액·정상 값은 보존", cleaned.get("exception", {}).get("values", [{}])[0].get("stacktrace", {}).get("frames", [{}])[0].get("locals", {}).get("safe_amount") == 4500
       and "4500" in out and "식빵" in out)
    ok("user.email / ip_address 마스킹", "x@example.com" not in out and "203.0.113.9" not in out)

    # ── 4) before_breadcrumb 단독 ─────────────────────────────────────────────
    crumb = pickrun._sentry_before_breadcrumb({
        "category": "ui.input", "message": f"도착지 {raw['detail']} · {raw['phone_dash']}",
        "data": {"detail_addr": raw["detail"], "gate_pw": raw["lobby"], "url": "/api/x?barcode=" + raw["barcode"]},
    }, {})
    cout = json_text(crumb)
    ok("before_breadcrumb — message/data/url 모두 마스킹", not any(x in cout for x in (raw["detail"], raw["phone_dash"], raw["barcode"], "1204호")) and "[REDACTED]" in cout)

    # ── 5) sentry_anomaly — 외부 전송 문구와 메모리 이벤트 모두 마스킹 ────────
    captured = []
    import sentry_sdk as _sdk
    orig_capture = _sdk.capture_message
    orig_on = pickrun.SENTRY_ON
    try:
        _sdk.capture_message = lambda msg, **kw: captured.append(msg) or "evt"
        pickrun.SENTRY_ON = True
        ev = pickrun.sentry_anomaly(
            "self_trade_suspect",
            phone=raw["phone_dash"], detail_addr=raw["detail"], gate_pw=raw["lobby"],
            bank_account=raw["bank"], barcode=raw["barcode"], note=f"공동현관 비밀번호 {raw['lobby']}",
        )
    finally:
        _sdk.capture_message = orig_capture
        pickrun.SENTRY_ON = orig_on
    an_ev = json_text(ev)
    an_msg = "\n".join(captured)
    an_leaks = [x for x in (raw["phone_dash"], raw["detail"], raw["lobby"], "123456-01-234567", raw["barcode"], "1204호")
                if (x in an_ev or x in an_msg)]
    ok("sentry_anomaly — capture_message 문구에 원문 유출 0건 · [REDACTED] 포함",
       len(captured) == 1 and not an_leaks and "[REDACTED]" in an_msg, (an_leaks, an_msg[:200]))
    ok("sentry_anomaly — ANOMALY_EVENTS 메모리 detail 도 마스킹", not an_leaks and "[REDACTED]" in an_ev)

    # ── 6) 원본 이벤트 dict 재귀 스크러버가 모든 타입(list/tuple) 처리 ─────────
    nested = pickrun._scrub_sentry_value({"a": [{"phone": raw["phone_dash"]}, ("비번 1234", raw["barcode"])]})
    nout = json_text(nested)
    ok("중첩 list/tuple 안의 민감값도 마스킹", raw["phone_dash"] not in nout and raw["barcode"] not in nout and "1234" not in nout)

    shutil.rmtree(DATA_DIR, ignore_errors=True)
    fails = [r for r in RESULTS if not r[1]]
    print("\nSentry 마스킹 P0 검증: %d/%d PASS · %d FAIL" % (len(RESULTS) - len(fails), len(RESULTS), len(fails)))
    for f in fails:
        print("  FAIL:", f[0], "—", str(f[2])[:200])
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
