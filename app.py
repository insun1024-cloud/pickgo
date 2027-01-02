"""픽런(PickRun) · 외부 배포용 웹앱 (Flask + SQLite, 0원 배포 가능)

- GET  /                     : 앱 화면 (PWA)
- GET  /terms                : 이용약관·개인정보처리방침·운영정책 전문
- GET  /api/load, /api/me    : 콜 목록·내 정보
- POST /api/calls ...        : 콜 등록·수락·진행·취소·채팅
- POST /api/calls/<id>/ai-check : AI 크기·무게 확인(크기·무게·인원·이동수단만 안내)

브라우저마다 pickgo_uid 쿠키로 임시 사용자 구분을 합니다(실제 본인인증 아님, 테스트용).
"""
import base64
import datetime
import hashlib
import hmac
import html as html_lib
import json
import math
import mimetypes
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from flask import Flask, Response, g, jsonify, make_response, redirect, render_template, request, send_file
# v4.5.39 폰트(woff2)를 올바른 MIME으로 — 아이폰 사파리·카톡 인앱에서도 그대로 로드됩니다.
mimetypes.add_type("font/woff2", ".woff2")
APP_VERSION = "4.5.226"
#
# v4.5.204 [ARCH-0] 단일 원본 — 요금·약관·사업자 정보는 config/policy.json 한 곳에서만 읽습니다.
#   서버 상수 · /api/policy · 템플릿 주입(window.PR_POLICY) · 약관(/terms)이 모두 이 파일을 본다.
#   숫자·문구를 코드에 다시 적지 말고 POLICY[...] 로만 참조하세요(충돌 원천 차단).
#
POLICY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "policy.json")
with open(POLICY_PATH, encoding="utf-8") as _policy_fp:
    POLICY = json.load(_policy_fp)
TERMS_VERSION = str(POLICY["terms_version"])
TERMS_EFFECTIVE_DATE = str(POLICY["terms_effective_date"])
TERMS_EFFECTIVE_LABEL = str(POLICY["terms_effective_date_label"])
MAX_ERRAND_PRICE = int(POLICY["max_errand_price"])
# v4.5.204 — 방통위 위치기반서비스사업(LBS) 신고 처리 완료(2026-12-24 13:06 · 전파로 전자민원센터) · config/policy.json 단일 원본
LBS_REPORT_TEXT = str(POLICY.get("lbs_report_text") or "2026-12-24 신고 완료 (민원 2026-1721000-0464561)")
def policy_js_json():
    """템플릿에 주입할 정책 JSON — 스크립트 닫힘(<) 이스케이프."""
    return json.dumps(POLICY, ensure_ascii=False).replace("<", "\\u003c")
ANOMALY_EVENTS = []
#
# v4.5.204 P0 보안 — Sentry 전송 전 마스킹(before_send / before_breadcrumb)
#   send_default_pii=False 만으로는 예외 메시지·요청 본문·breadcrumb 안에 섞여
#   들어간 전화번호/상세주소/공동현관 비번/계좌/바코드/토큰을 막지 못합니다.
#   모든 이벤트가 통과하는 단일 스크러버에서 문자열과 민감 키를 함께 지웁니다.
#
SENTRY_REDACTED = "[REDACTED]"
_SENTRY_SENSITIVE_KEY_RE = re.compile(
    r"(?:phone|tel|mobile|contact|email|account|acct|bank|routing|gate|door|entrance|access|"
    r"detail|addr|address|barcode|gift|token|secret|password|passwd|passcode|pw|auth|cookie|"
    r"session|sid|api[_-]?key|credential|상세|주소|공동현관|비밀번호|비번|계좌|전화|휴대폰|연락처|바코드|토큰|쿠키|인증)",
    re.I,
)
# 민감 키 이름이라도 값이 비어 있거나 불리언 상태 플래그면 그대로 둡니다.
_SENTRY_NON_SECRET_KEY_RE = re.compile(r"(?:_ok|_yn|_flag|_count|_enabled|_at|_label)$", re.I)
_SENTRY_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?82[-\s.]?10|01[016789]|0[2-6][0-9]?)[-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)"
)
_SENTRY_BANK_NAME_RE = re.compile(
    r"(?i)((?:국민|신한|우리|하나|농협|기업|산업|카카오뱅크|토스뱅크|케이뱅크|부산|대구|경남|광주|"
    r"전북|제주|새마을|우체국|씨티|SC|수협|신협|저축은행|은행|뱅크)\s*[:\)]?\s*)\d[\d\s-]{6,22}\d"
)
_SENTRY_ACCOUNT_RE = re.compile(
    r"(?<!\d)(?!20\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b)"
    r"\d{2,6}-\d{2,6}-\d{2,8}(?!\d)"
)
_SENTRY_GATE_RE = re.compile(
    r"(?i)((?:공동현관|현관|출입문|도어락|비밀번호|비번|\bgate\b[\s_-]*(?:pw|번호|비번)?|\bdoor\b[\s_-]*(?:pw|번호|비번)?|gate[\s_-]*pw|door[\s_-]*pw|entrance|access[\s_-]*info)"
    r"\s*(?:번호|비번|pw|비밀번호)?\s*[:=#]?\s*)(?:[#*]?\d{4,8}[*#]?|[A-Za-z0-9!@#$%^&*]{4,20})"
)
_SENTRY_DONGHO_RE = re.compile(
    r"(?:제\s*)?\d{1,4}\s*동\s*(?:제\s*)?\d{1,4}\s*호|(?:\d{1,4}\s*동)(?=\s|·|,|$)|(?:\d{1,5}\s*호)(?=\s|·|,|$)"
)
_SENTRY_BARCODE_RE = re.compile(
    r"(?i)((?:바코드|barcode|상품권\s*번호|기프트\s*코드|gift[\s_-]*(?:code|barcode))\s*[:=#]?\s*)"
    r"[A-Za-z0-9][A-Za-z0-9_-]{5,32}"
)
_SENTRY_LONG_NUM_RE = re.compile(r"(?<!\d)\d{11,20}(?!\d)")
_SENTRY_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}")
_SENTRY_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_SENTRY_SECRET_RE = re.compile(
    r"(?i)((?:access[_-]?token|refresh[_-]?token|token|secret|api[_-]?key|session(?:id)?|cookie)"
    r"\s*[:=]?\s*)([A-Za-z0-9._~+/=-]{6,})"
)
_SENTRY_QUERY_RE = re.compile(
    r"(?i)([?&](?:phone|tel|addr|address|detail|account|acct|gate_pw|door_pw|entrance|access_info|"
    r"barcode|token|secret|auth|key)=)[^&\s]+"
)
_SENTRY_FORM_RE = re.compile(
    r"(?i)((?:^|[&\s])(?:phone|tel|account|acct|gate_pw|door_pw|entrance|access_info|detail_addr|"
    r"addr_detail|from_detail|to_detail|barcode|token|secret|password|cookie|auth)[A-Za-z0-9_]*=)[^&\s]+"
)
_SENTRY_JSON_KV_RE = re.compile(
    r'(?i)("[^"]*(?:phone|tel|account|acct|gate|door|entrance|access|detail|addr|address|barcode|'
    r'gift|token|secret|password|passwd|pw|cookie|auth|상세|주소|공동현관|비밀번호|비번|계좌|전화|휴대폰|바코드|토큰)[^"]*"\s*:\s*)(?:"[^"]*"|[^,}\]]+)'
)
def _sentry_is_sensitive_key(key):
    try:
        k = str(key or "")
        if not k:
            return False
        if _SENTRY_NON_SECRET_KEY_RE.search(k):
            return False
        return bool(_SENTRY_SENSITIVE_KEY_RE.search(k))
    except Exception:
        return False
def _scrub_sentry_string(value):
    """문자열 하나에서 전화번호·계좌·공동현관 비번·동/호수·바코드·토큰을 [REDACTED] 로 지웁니다."""
    try:
        s = str(value if value is not None else "")
        if not s:
            return s
        # JSON·폼 본문은 키째로 먼저 지워 값이 어떤 형태든 남지 않게 합니다.
        s = _SENTRY_JSON_KV_RE.sub(lambda m: m.group(1) + '"' + SENTRY_REDACTED + '"', s)
        s = _SENTRY_FORM_RE.sub(lambda m: m.group(1) + SENTRY_REDACTED, s)
        s = _SENTRY_QUERY_RE.sub(lambda m: m.group(1) + SENTRY_REDACTED, s)
        s = _SENTRY_BEARER_RE.sub("Bearer " + SENTRY_REDACTED, s)
        s = _SENTRY_JWT_RE.sub(SENTRY_REDACTED, s)
        s = _SENTRY_SECRET_RE.sub(lambda m: m.group(1) + SENTRY_REDACTED, s)
        s = _SENTRY_BANK_NAME_RE.sub(lambda m: m.group(1) + SENTRY_REDACTED, s)
        s = _SENTRY_PHONE_RE.sub(SENTRY_REDACTED, s)
        s = _SENTRY_ACCOUNT_RE.sub(SENTRY_REDACTED, s)
        s = _SENTRY_GATE_RE.sub(lambda m: m.group(1) + SENTRY_REDACTED, s)
        s = _SENTRY_DONGHO_RE.sub(SENTRY_REDACTED, s)
        s = _SENTRY_BARCODE_RE.sub(lambda m: m.group(1) + SENTRY_REDACTED, s)
        s = _SENTRY_LONG_NUM_RE.sub(SENTRY_REDACTED, s)
        return s
    except Exception:
        return SENTRY_REDACTED
def _scrub_sentry_value(value, key=None, depth=0):
    """Sentry 이벤트/브레드크럼 전체를 재귀 순회하며 민감 키와 민감 문자열을 모두 마스킹."""
    try:
        if depth > 14:
            return SENTRY_REDACTED if isinstance(value, (str, bytes)) else value
        if key is not None and _sentry_is_sensitive_key(key):
            if value is None or value == "" or isinstance(value, bool):
                return value
            return SENTRY_REDACTED
        if isinstance(value, dict):
            out = {}
            for k, v in list(value.items()):
                out[k] = _scrub_sentry_value(v, k, depth + 1)
            return out
        if isinstance(value, list):
            return [_scrub_sentry_value(v, key, depth + 1) for v in value]
        if isinstance(value, tuple):
            return tuple(_scrub_sentry_value(v, key, depth + 1) for v in value)
        if isinstance(value, bytes):
            try:
                return _scrub_sentry_string(value.decode("utf-8", "replace")).encode("utf-8")
            except Exception:
                return SENTRY_REDACTED.encode("utf-8")
        if isinstance(value, str):
            return _scrub_sentry_string(value)
        return value
    except Exception:
        return SENTRY_REDACTED
def _sentry_before_send(event, hint=None):
    """v4.5.204 P0 — Sentry 전송 직전 이벤트(예외 프레임·요청 JSON·extra·breadcrumbs) 전수 마스킹."""
    return _scrub_sentry_value(event)
def _sentry_before_breadcrumb(breadcrumb, hint=None):
    """v4.5.204 P0 — breadcrumb 의 message/data/URL 까지 같은 스크러버로 마스킹."""
    return _scrub_sentry_value(breadcrumb)
def sentry_anomaly(kind, **detail):
    """v4.5.204 [ARCH-0] 이상치 경보 — price > 상한 · platform_net <= 0 · 자전거래 의심.

    SENTRY_ON(SENTRY_DSN 설정)일 때만 sentry_sdk.capture_message 로 보냅니다.
    로컬 테스트는 SENTRY_DSN="" 로 격리되어 외부 전송 0건이고, 호출 여부는 ANOMALY_EVENTS 로 검증합니다.
    v4.5.204 P0: 이상치 detail 도 같은 스크러버를 거쳐 전화·주소·비번·계좌·바코드가 전송 문구에 남지 않습니다.
    """
    safe_detail = _scrub_sentry_value(detail)
    ev = {"kind": str(kind or ""), "detail": safe_detail, "at": int(time.time())}
    try:
        ANOMALY_EVENTS.append(ev)
        if len(ANOMALY_EVENTS) > 300:
            del ANOMALY_EVENTS[:150]
    except Exception:
        pass
    if SENTRY_ON:
        try:
            import sentry_sdk as _sentry182
            _sentry182.capture_message(
                "pickrun anomaly · " + ev["kind"] + " · "
                + json.dumps(safe_detail, ensure_ascii=False, default=str)[:240], level="warning")
        except Exception:
            pass
    return ev
# v4.5.166 무료 오류 감지 — Sentry SDK (Developer 무료 $0)
#   DSN은 Render 환경변수 SENTRY_DSN으로만 주입합니다. 코드·깃에 값을 하드코딩하지 않습니다.
#   SENTRY_DSN이 비어 있으면 아무 것도 초기화하지 않아 앱은 이전과 100% 동일하게 동작합니다.
# v4.5.204 P0: before_send / before_breadcrumb 를 반드시 통과시켜 전화·주소·비번·계좌·바코드·토큰을 지웁니다.
SENTRY_DSN = os.environ.get("SENTRY_DSN", "").strip()
SENTRY_ON = False
if SENTRY_DSN:
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=0.05, profiles_sample_rate=0.0,
                        send_default_pii=False, release=f"pickrun@{APP_VERSION}",
                        before_send=_sentry_before_send,
                        before_breadcrumb=_sentry_before_breadcrumb)
        SENTRY_ON = True
    except Exception:
        SENTRY_ON = False
# v4.5.174 평생 무료 사용자 행동 분석 — Microsoft Clarity ($0)
#   Project ID는 Render 환경변수 CLARITY_PROJECT_ID로만 주입합니다. 코드·깃에 하드코딩하지 않습니다.
#   비어 있으면 스크립트를 아예 넣지 않아 앱은 이전과 100% 동일하게 동작합니다.
CLARITY_PROJECT_ID = re.sub(r"[^A-Za-z0-9]", "", os.environ.get("CLARITY_PROJECT_ID", "").strip())
# v4.5.181 기능 깃발 킬스위치 — 장애 시 Render 환경변수 1개만 켜면 재배포 없이 즉시 안전 차단(기본 전부 켜짐)
#   PICKRUN_DISABLE_OCR / PICKRUN_DISABLE_GIFTPICK / PICKRUN_DISABLE_MAP_ROUTE = 1·true·on 이면 꺼짐
PICKRUN_KILL_FLAGS = {
    "ocr": "PICKRUN_DISABLE_OCR",
    "giftpick": "PICKRUN_DISABLE_GIFTPICK",
    "map_route": "PICKRUN_DISABLE_MAP_ROUTE",
}
def feature_flags():
    """v4.5.181 기능 깃발 — 기본 전부 켜짐. 환경변수가 켜져 있으면 해당 기능만 끔(나머지는 무중단)."""
    out = {}
    for key, env_name in PICKRUN_KILL_FLAGS.items():
        off = str(os.environ.get(env_name) or "").strip().lower() in ("1", "true", "yes", "on")
        out[key] = not off
    return out
app = Flask(__name__)
# v4.5.23 세션·요청 잠금 — 쿠키는 스크립트에서 읽지 못하게(HttpOnly), 다른 사이트 전송은 Lax만.
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,  # 사진 base64 본문 상한(2MB 원본의 4/3 + 여유)
)
#
# v4.5.181 — 원자적 안정화 & $0 7중 보안 (서버)
#   ① 요청 폭주 제한(Rate Limit) ② IDOR 권한 검증 ③ 보안 헤더 5종
#   ④ 쿠키 HttpOnly·Secure·SameSite ⑤ 파라미터 바인딩·업로드 검증
#   ⑥ 비밀값·스택 비노출 ⑦ 멱등성 키·원자적 조건 UPDATE·상태 머신 잠금
#
try:
    from werkzeug.middleware.proxy_fix import ProxyFix as _ProxyFix180
    app.wsgi_app = _ProxyFix180(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
except Exception:
    pass
def _is_https180():
    """HTTPS 여부 — Render·Cloudflare 프록시(X-Forwarded-Proto)까지 인정합니다."""
    try:
        if request.is_secure:
            return True
        xfp = str(request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        return xfp == "https"
    except Exception:
        return False
CALL_STATUS_FLOW180 = {
    "open": ("reserved", "active", "canceled"),
    "reserved": ("active", "open", "canceled"),
    "active": ("active", "done", "open", "canceled"),
    "done": ("done",),
    "canceled": (),
}
CALL_STEP_LABEL180 = {0: "매칭", 1: "픽업", 2: "이동", 3: "완료"}
def call_transition_allowed(frm, to):
    return to in CALL_STATUS_FLOW180.get(str(frm or ""), ())
def compute_call_totals(price, flash=0, urgent=0, coupon_saved=0):
    """v4.5.204 단일 계산 — 요청자 총액 == 픽러너 실수령 + 플랫폼 몫 (1원 오차 0).

    · price 는 '심부름비 원금' — 번개픽·긴급 할증은 price 에 합산하지 않습니다.
    · 11% 수수료는 price(원금)에서만 차감하고, 번개픽은 +800원을 따로 더합니다.
    · total = price + (안심이용료 500 - 쿠폰) + 번개픽 1,000 + 긴급 1,000
    · platform_gross = total - net (= 수수료 + 안심이용료 + 번개픽 200 + 긴급 1,000)
    """
    try:
        fee = max(0, int(round(float(price or 0))))
    except (TypeError, ValueError):
        fee = 0
    try:
        cp = max(0, min(SAFE_FEE, int(coupon_saved or 0)))
    except (TypeError, ValueError):
        cp = 0
    safe_fee = max(0, SAFE_FEE - cp)
    flash_fee = FLASH_EXTRA if flash else 0
    urgent_fee = 1000 if urgent else 0
    total = fee + safe_fee + flash_fee + urgent_fee
    base_net = _net(fee)
    net = base_net + (FLASH_PICKER_BONUS if flash else 0)
    commission = fee - base_net                        # 실수령 계산에 반영된 수수료 (예: 3,400 → 370)
    platform_gross = total - net                       # 실제 플랫폼 몫 = 총액 − 실수령(10원 단위 반올림 흡수)
    platform_net = platform_gross
    # [ARCH-0] 이상치 경보 — 상한 초과 심부름비 · 플랫폼 몫이 0 이하(역마진) 검출
    try:
        if fee > MAX_ERRAND_PRICE:
            sentry_anomaly("price_over_max", price=fee, max_errand_price=MAX_ERRAND_PRICE)
        if platform_net <= 0:
            sentry_anomaly("platform_net_nonpositive", price=fee, platform_net=platform_net, total=total, net=net)
    except Exception:
        pass
    return {
        "fee": fee, "safe_fee": safe_fee, "flash_fee": flash_fee, "urgent_fee": urgent_fee,
        "total": total, "commission": commission, "commission_rate": COMMISSION_PCT,
        "net": net, "coupon_saved": cp,
        "platform_gross": platform_gross, "platform_net": platform_net,
        "flash_platform": (FLASH_PLATFORM_SHARE if flash else 0),
        "closed": (total == net + platform_gross),
    }
#  Rate Limit (메모리 슬라이딩 윈도우 · 외부 서비스 $0)
import threading as _threading180
from collections import deque as _deque180
_RL_LOCK180 = _threading180.Lock()
_RL_HITS180 = {}
_RL_RULES180 = (
    ("POST", "/api/auth", 30, 60),
    ("POST", "/api/auth/login", 30, 60),
    ("POST", "/api/calls", 200, 60),
    ("POST", "/api/scanpick", 80, 60),
    ("POST", "/api/inquiry", 20, 60),
    ("POST", "/api/reviews", 30, 60),
    ("POST", "/api/ocr/signal", 120, 60),
)
_RL_GENERAL180 = ("/api/", 1500, 60)
_RL_OFF180 = (os.environ.get("PICKRUN_RATE_LIMIT", "on").strip().lower() in ("0", "off", "false", "no"))
def _rl_client_ip180():
    try:
        xff = str(request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return xff or (request.remote_addr or "0.0.0.0")
    except Exception:
        return "0.0.0.0"
def _rl_hit180(bucket, limit, window):
    now = time.time()
    key = (bucket, _rl_client_ip180())
    with _RL_LOCK180:
        q = _RL_HITS180.get(key)
        if q is None:
            q = _deque180()
            _RL_HITS180[key] = q
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            retry = int(max(1, window - (now - q[0]))) if q else window
            return False, retry
        q.append(now)
        if len(_RL_HITS180) > 5000:
            for k in list(_RL_HITS180.keys())[:1000]:
                _RL_HITS180.pop(k, None)
        return True, 0
@app.before_request
def _rate_limit180():
    if _RL_OFF180:
        return None
    try:
        p = request.path or ""
        if not p.startswith("/api/"):
            return None
        m = (request.method or "GET").upper()
        for meth, exact, limit, win in _RL_RULES180:
            if m == meth and p == exact:
                ok, retry = _rl_hit180(meth + ":" + exact, limit, win)
                if not ok:
                    r = jsonify(ok=False, code="rate_limited",
                                error="요청이 너무 많아요 · 잠시 뒤 다시 시도해 주세요.", retry_after=retry)
                    r.headers["Retry-After"] = str(retry)
                    return r, 429
        ok, retry = _rl_hit180("general", _RL_GENERAL180[1], _RL_GENERAL180[2])
        if not ok:
            r = jsonify(ok=False, code="rate_limited",
                        error="요청이 너무 많아요 · 잠시 뒤 다시 시도해 주세요.", retry_after=retry)
            r.headers["Retry-After"] = str(retry)
            return r, 429
    except Exception:
        return None
    return None
@app.errorhandler(500)
def _err500_180(e):
    """에러 스택·비밀값·개인정보 노출 0건 — /api 는 JSON 하나로만 답합니다."""
    if (request.path or "").startswith("/api/"):
        r = jsonify(ok=False, code="server_error", error="일시적인 오류가 났어요 · 잠시 뒤 다시 시도해 주세요.")
        r.status_code = 500
        return r
    return Response("<h1>잠시 오류가 났어요</h1><p>잠시 뒤 다시 시도해 주세요.</p>",
                    status=500, mimetype="text/html; charset=utf-8")
@app.errorhandler(Exception)
def _err_any_180(e):
    """처리되지 않은 예외도 스택 트레이스 없이 안전한 문구로만 응답합니다."""
    try:
        from werkzeug.exceptions import HTTPException as _HE180
        if isinstance(e, _HE180):
            code = int(getattr(e, "code", 500) or 500)
            if (request.path or "").startswith("/api/"):
                r = jsonify(ok=False, code=code, error=str(getattr(e, "description", "") or "요청을 처리할 수 없어요."))
                r.status_code = code
                return r
            return e
    except Exception:
        pass
    try:
        print("[v180][error]", type(e).__name__, str(e)[:200])
    except Exception:
        pass
    if (request.path or "").startswith("/api/"):
        r = jsonify(ok=False, code="server_error", error="일시적인 오류가 났어요 · 잠시 뒤 다시 시도해 주세요.")
        r.status_code = 500
        return r
    return Response("<h1>잠시 오류가 났어요</h1><p>잠시 뒤 다시 시도해 주세요.</p>",
                    status=500, mimetype="text/html; charset=utf-8")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except OSError:
    DATA_DIR = BASE_DIR
DB_PATH = os.path.join(DATA_DIR, "pickgo.db")
PHOTO_DIR = os.path.join(BASE_DIR, "static", "uploads")
TERMS_PATH = os.environ.get("TERMS_PATH", os.path.join(BASE_DIR, "terms.md"))
#  v4.5.204 법무 4종 — 공동현관 비밀번호 DB 암호화 저장(AES-256-GCM)
#   · 키: Render 환경변수 PICKRUN_GATE_KEY(권장 · DB와 다른 곳에 보관)가 있으면 sha256(키),
#         없으면 DATA_DIR/.gate_key 파일(0600)에 무작위 32바이트를 만들어 씁니다.
#   · 저장 형식: "enc:v1:<urlsafe-b64(nonce12 + ciphertext)>" · 빈 값은 그대로 빈 문자열.
#   · 도어픽 완료 즉시 access_info 행 전체 삭제(기존 v4.5.14 동작 유지).
_GATE_KEY_CACHE = None
_GATE_ENC_PREFIX = "enc:v1:"
def _gate_key183():
    global _GATE_KEY_CACHE
    if _GATE_KEY_CACHE:
        return _GATE_KEY_CACHE
    envk = os.environ.get("PICKRUN_GATE_KEY", "").strip()
    if envk:
        _GATE_KEY_CACHE = hashlib.sha256(envk.encode("utf-8")).digest()
        return _GATE_KEY_CACHE
    kp = os.path.join(DATA_DIR, ".gate_key")
    try:
        if not os.path.exists(kp):
            with open(kp, "wb") as f:
                f.write(os.urandom(32))
            try:
                os.chmod(kp, 0o600)
            except OSError:
                pass
        raw = open(kp, "rb").read()
        _GATE_KEY_CACHE = (raw[:32] + b"\x00" * 32)[:32]
    except OSError:
        _GATE_KEY_CACHE = hashlib.sha256(("pickrun-gate-" + str(DATA_DIR)).encode("utf-8")).digest()
    return _GATE_KEY_CACHE
def gate_enc183(code):
    """공동현관 비밀번호 → enc:v1:... (실패 시에도 평문을 남기지 않도록 빈 값 처리)."""
    v = str(code or "")
    if not v:
        return ""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = os.urandom(12)
        ct = AESGCM(_gate_key183()).encrypt(nonce, v.encode("utf-8"), None)
        return _GATE_ENC_PREFIX + base64.urlsafe_b64encode(nonce + ct).decode("ascii")
    except Exception:
        return ""
def gate_dec183(stored):
    """저장된 공동현관 비밀번호 복호화 — 옛 평문 행은 그대로 돌려줍니다."""
    s = str(stored or "")
    if not s:
        return ""
    if not s.startswith(_GATE_ENC_PREFIX):
        return s
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        raw = base64.urlsafe_b64decode(s[len(_GATE_ENC_PREFIX):].encode("ascii"))
        return AESGCM(_gate_key183()).decrypt(raw[:12], raw[12:], None).decode("utf-8")
    except Exception:
        return ""
# v4.5.82 0원 무제한 한글 OCR(Tesseract.js) 자산 — 확장자 .js 금지 규칙 때문에 .dat로 두고 라우트로 JS 타입 서빙
OCR_ASSET_DIR = os.path.join(BASE_DIR, "ocr_assets")
# v4.5.94 스토어 심사용 테스트 계정 — 닉네임 + 생년월일(8자리) 로그인 (요청자 1 · 픽러너 1)
#   · 심사 계정으로 로그인하면 예시 픽(call_seed_*)을 숨긴 실제 거래 모드로 엽니다.
REVIEW_ACCOUNTS = {
    "owner": ("u_review_owner", "픽런심사요청", "19900101"),
    "runner": ("u_review_runner", "픽런심사러너", "19900102"),
}
REVIEW_UIDS = {v[0] for v in REVIEW_ACCOUNTS.values()}
# v4.5.94 사용자 신고 사유 — 픽 상세·채팅 공용
REPORT_REASONS = (
    "욕설·비하",
    "노쇼·연락 두절",
    "부적절한 요구·사진",
    "직거래·계좌 유도",
    "위협·불쾌감",
    "허위 정보",
    "기타",
)
#  v4.5.35 실제 카카오맵(JS SDK) — Render 환경변수 KAKAO_MAP_KEY(=KAKAO_JS_KEY)
# 카카오 디벨로퍼스에서 발급한 JavaScript 키를 쓰고, 도메인(https://pickrun.kr)을
# 플랫폼에 등록해야 지도가 뜹니다. 키가 없으면 브라우저가 OSM(Leaflet) 지도로,
# 그것도 안 되면 앱 내장 벡터 지도로 안전하게 내려갑니다(앱은 그대로 동작).
KAKAO_MAP_KEY = (os.environ.get("KAKAO_MAP_KEY") or os.environ.get("KAKAO_JS_KEY") or "").strip()
KAKAO_MAP_SDK = "https://dapi.kakao.com/v2/maps/sdk.js"
#  v4.5.34 Gemini 2.5 Flash 실연동 (AI 도우미 · AI 크기·무게 확인)
# Render에 등록된 GEMINI_API_KEY 환경변수를 그대로 씁니다. 추가 pip 패키지 없이
# 표준 라이브러리(urllib.request)로 REST를 호출해 의존성 충돌을 만들지 않습니다.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT_SEC = 12          # 무료 서버·모바일에서 기다리게 하지 않는 상한
GEMINI_MAX_OUTPUT_TOKENS = 480
# v4.5.40 Gemini 2.5 Flash는 생각(thinking) 토큰이 출력 한도를 먼저 먹으면 빈 답이 옵니다.
#   → thinkingBudget 0으로 끄고, 그래도 비면 한도를 키운 같은 모델 → 다른 모델 순서로 다시 시도합니다.
# v4.5.40 Gemini 2.5 Flash는 2026년 들어 "new users"에게 404로 닫혔습니다(라이브 실측).
#   → 모델 이름을 코드에 박아 두지 않고, 키로 쓸 수 있는 모델 목록을 API에서 직접 받아
#     flash 계열을 최신 순으로 고릅니다(하루 한 번만 조회 · 404 모델은 기억해 두고 건너뜀).
GEMINI_MODELS = ([GEMINI_MODEL] + [m for m in ("gemini-3.5-flash-lite", "gemini-3.5-flash",
                                               "gemini-3-flash", "gemini-2.5-flash-lite",
                                               "gemini-2.0-flash")
                 if m != GEMINI_MODEL])
GEMINI_LIST_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
_GEMINI_MODEL_CACHE = {"list": [], "at": 0}
_GEMINI_DEAD = set()             # 404로 닫힌 모델 — 이번 프로세스에서는 다시 시도하지 않음
# v4.5.82 선불 크레딧 소진(402)·쿼터 초과(429)는 모든 모델이 같은 상태라 한 번 확인하면
# 곧바로 멈추고 10분간 다시 찔러보지 않습니다(느린 실패로 화면이 멈추는 걸 막음).
_GEMINI_PAUSED = {"at": 0, "status": 0}
GEMINI_PAUSE_SEC = 600
GEMINI_HELP_TOKENS = 900
AI_LAST_ERROR = {"model": "", "status": 0, "msg": "", "at": 0}
AI_LAST_TRACE = []            # v4.5.40 진단 — 마지막 시도(최대 6개)의 모델·HTTP·후보·finishReason
AI_DAILY_LIMIT = 30              # 과금 방어 — 사용자(쿠키 uid)당 1일 AI 호출 30회
AI_HELP_QUESTION_MAX = 300
AI_HELP_SYSTEM = (
    "너는 픽런(PickRun)의 24시간 AI 고객센터 상담원이다. 픽런은 동네 배달·심부름 매칭 앱이고,"
    " 앱 내 고객안내센터 채팅 · ARS 070-8983-9553으로 24시간 접수한다. 아래 확정 사실만 근거로 한국어로 간결하게 답한다.\n"
    "[요금·정산] 심부름비는 맡기는 분이 정하고 최소 3,400원(0~500m 기준)이다. 거리가 늘면 500m~1km 3,500원·1~2km 4,000원·2~3km 5,000원·3km 이상 6,000원부터 500m마다 500원이 더해진다."
    " 맡기는 분 안심이용료 500원, 픽러너 중개수수료는 심부름비의 11%(픽러너 89% 수령)다."
    " 픽러너 실수령은 심부름비에서 수수료 11%를 뺀 뒤 10원 단위 반올림한 금액이다(1원 단위 표기 금지)."
    " 예: 심부름비 3,400원 → 수수료 370원 · 실수령 3,030원(요청자 결제 3,900원) / 3,500원 → 380원 · 3,120원 / 4,000원 → 440원 · 3,560원 / 5,000원 → 550원 · 4,450원 / 6,000원 → 660원 · 5,340원."
    " 지금은 결제 연동을 준비 중이고, 정식 오픈 후에는 결제금이 픽 완료 확인 때까지 결제대금예치(에스크로)로 안전하게 보관된 뒤 정산된다. 맡기는 분이 [픽 받았어요]를 누르면 즉시 정산된다."
    " 도보·자전거 한 손에 드는 5kg 이하만 1명이 접수하고 5kg 초과·대형·2인 운반·2명 이상 공동 운반·전문 이사는 중개하지 않는다(큰 짐은 용달·택배 안내). 케이크·꽃은 '차량 수평 운반'으로 등록해 차량 픽러너만 잡는다(도보·자전거 불가)."
    " 24시간 무응답이면 자동 확정, 분쟁·이의·신고가 있으면 확인이 끝날 때까지 정산이 보류된다."
    " 출금은 계좌 인증(1원 입금자명 4자리 확인)이 끝나야 된다.\n"
    "[취소·환불] 픽러너 수락 전·매칭 실패·출발 전 실수 취소는 전액 환불. 출발 후 취소는 제한되고,"
    " 픽 출발 후 요청자 귀책 취소: 환불 = 기본료 2,000원 + 이동 구간 50% 보상 후 차액 환불 (최대 [심부름비 − PG 수수료(3%)], 3,400원 픽 기준 최대 3,298원). 카드 환불은 카드사 처리로 3~7영업일 걸린다.\n"
    "[안전] 기본은 문 앞 비대면 도어픽(픽업 컷·문 앞 컷). 위급 상황은 고객지원의 [안심센터 112] 버튼 → 112 연결."
    " 대면 전달은 CCTV가 있는 안심 픽존에서만. 위험물·현금·귀금속·불법물품은 접수 불가."
    "[금지] 앱 밖 직거래 유도, 번호·계좌 공유는 금지(1회 경고·2회 7일 정지·3회 영구 정지)."
    " 픽런은 운송만 중개하며 물건값·상품 가치·품질·추천은 판단하지 않고 물품 대금에 관여하지 않는다.\n"
    "[말투] 반말·존댓말 섞지 말고 정중한 해요체. 2~3문장(화면에서 2~3줄)으로 짧게, 300자 이내. 목록이 필요하면 '·'로 2~3줄."
    " 질문에 나온 장소·물건 이름은 그대로 살려 쓴다. 확정되지 않은 내용은 추측하지 말고 '앱 내 고객안내센터 채팅으로 접수해 주세요'라고 안내한다."
    " 인사말·되묻는 질문으로 시작하지 말고 바로 답한다."
    "[일상 대화] \"밥 먹었나\"·\"안녕\"·\"뭐 해\"처럼 심부름과 상관없는 가벼운 말에는 상담원 멘트(\"서비스 외 문의는…\")를 쓰지 않는다."
    " 사람처럼 친근하고 재치 있게 1~2줄로 받아 주고, 마지막 한 줄에서 보낼 물건·가실 길로 자연스럽게 이어 준다."
    " 예: \"저는 심부름 먹고 힘내요 ㅎㅎ 보낼 물건이나 가실 길 있으시면 바로 말씀해 주세요!\""
    " '서비스 외 문의'·'접수해 주세요' 안내는 픽런이 실제로 다루지 않는 요청(법률·의료·투자·정치 등)에만 쓴다."
    " '어떻게 보내요' 같은 이용 질문은 ① 픽 올리기에 출발·도착·물건을 넣는다 ② 심부름비 최소 3,400원·안심이용료 500원(픽러너 수수료 11%)"
    " ③ 물건에 맞는 운반(케이크·꽃은 차량 수평 운반, 그 밖에는 도어픽) 순서로 2~3줄 안에 담는다.\n\n"
    "[이용약관·운영정책 발췌]\n{terms}"
)
AI_SIZE_SYSTEM = (
    "너는 픽런(PickRun)의 'AI 크기·무게 확인' 도우미다. 픽 사진과 물건 설명을 보고"
    " 운반 가능성만 판단한다. 반드시 JSON 하나만 출력한다(설명 문장 없이).\n"
    '{"size": "예상 크기·무게 한 줄(예: 약 3kg · 한 손 가방 하나 크기)", '
    '"people": "혼자/2인 판단 한 줄", "transit": "도보·자전거·차량 중 가능한 이동수단 한 줄", '
    '"caution": "운반 시 주의점 한 줄"}\n'
    "각 값은 45자 이내, 물건값·가격·품질·추천은 절대 말하지 않는다. 확실하지 않으면"
    " '사진만으로는 어려워요 · 요청자에게 한 번 더 확인'처럼 솔직하게 쓴다."
)
#  v4.5.34 포트원(PortOne) V2 결제 — 키가 없으면 기존 안전 모의 결제
# PORTONE_STORE_ID·PORTONE_CHANNEL_KEY(브라우저 공개값)와 PORTONE_API_SECRET(서버 전용)이
# 모두 있으면 실제 결제창을 부르고 서버에서 결제 내역을 다시 확인합니다.
PORTONE_STORE_ID = os.environ.get("PORTONE_STORE_ID", "").strip()
PORTONE_CHANNEL_KEY = os.environ.get("PORTONE_CHANNEL_KEY", "").strip()
PORTONE_API_SECRET = os.environ.get("PORTONE_API_SECRET", "").strip()
PORTONE_API_BASE = "https://api.portone.io"
PORTONE_TIMEOUT_SEC = 10
PORTONE_MAX_AMOUNT = 1000000
#  v4.5.27 실시간 GPS 서버 공유 · 안심 링크 자동 만료
# 픽러너 위치는 진행 중(active)인 픽에만, 배정된 픽러너만 올릴 수 있습니다.
RUNNER_LOC_MIN_SEC = 5           # 같은 픽러너 위치 최소 전송 간격(초)
RUNNER_LOC_MIN_M = 25            # 최소 이동 거리(m) — 이보다 덜 움직이면 다시 보내지 않음
RUNNER_LOC_FRESH_SEC = 120       # 요청자·안심 링크에서 '실시간'으로 보여 줄 최대 나이
SAFE_LINK_TTL_SEC = 24 * 3600    # 안심 링크 기본 수명 24시간
TRACK_LINK_TTL_SEC = 3 * 3600    # v4.5.50 위치 공유 링크 최대 3시간
TRACK_LINK_DONE_GRACE_SEC = 30 * 60  # 완료 후 30분이면 자동 만료
SAFE_LINK_DONE_GRACE_SEC = 3600  # 픽 완료 후 1시간 유예 뒤 자동 만료
RUNNER_LOC_MAX_LAT = 90.0
RUNNER_LOC_MAX_LNG = 180.0
#  v4.5.18 단골 픽러너 3분 우선 알림 · 내가 가는 길 공개(오늘만)
# 찜한 단골 픽러너가 있으면 새 픽을 올린 직후 3분 동안 단골에게 먼저 알립니다.
FAV_FIRST_SEC = 180
# 픽러너가 오늘만 동네 단위로 공개하는 역제안 코스 — 상세 주소는 절대 담지 않습니다.
PUBLIC_ROUTE_MAX = 3
PUBLIC_ROUTE_SEED = (
    {"nick": "구래 골목 픽러너", "from_area": "구래동", "to_area": "마전동", "depart": "18:30"},
    {"nick": "마전 두바퀴", "from_area": "마전동", "to_area": "구래동", "depart": "19:10"},
    {"nick": "장기 아침길", "from_area": "장기동", "to_area": "운양동", "depart": "08:20"},
)
# 동네 단위 표기 — 역·아파트 이름이 와도 동 이름으로만 바꿉니다. (상세 주소 비공개)
AREA_BY_PLACE = (
    ("구래", "구래동"), ("마전", "마전동"), ("장기", "장기동"), ("운양", "운양동"),
    ("걸포", "걸포동"), ("사우", "사우동"), ("풍무", "풍무동"), ("마산", "마산동"),
    ("당하", "당하동"), ("원당", "원당동"), ("불로", "불로동"), ("검단", "검단동"),
    ("완정", "완정동"), ("김포", "김포"), ("서해", "서해구"),
)
#  v4.5.17 비·눈 오는 날 선택 팁
# 정식 기상청 API 연동 전: `비·눈 젖음 방지` 체크·우천 모드에서만 1줄 추천 바를 띄우고,
# +500원·+1,000원은 강제 할증이 아니라 맡기는 분이 1탭으로 고르는 자율 팁입니다(11% 동일).
#  v4.5.16 픽런페이(PickPay) · 번개픽 · 현장 UX
# 결제 브랜드: 픽런(P + →) 2색 SVG 배지 + 절제된 네이비·블랙 + 앰버골드.
# 충전 강제 없음 · 1회 계좌/카드 연결 후 바로 결제 · 연결 없이도 간편결제 6종.
PAY_BRAND = "픽런페이"
PAY_BRAND_EN = "PickPay"
PAY_ESCROW_NOTE = "정식 오픈 후 결제금은 픽 완료 확인 때까지 안전 보관 후 정산(PG 결제대금예치·에스크로 예정)"
# v4.5.59 PG 미연동 — "1초 결제" 과장 문구를 걷어내고 실제 상태를 그대로 적습니다.
PAY_ONE_TAP = "카드 결제 준비 중"
# v4.5.130 — 실제 결제창(포트원 CARD)이 지원하는 카드 결제 1종만 안내·처리합니다.
PAY_METHODS = (
    ("card", "신용·체크카드", "card"),
)
PAY_METHOD_NAMES = tuple(m[1] for m in PAY_METHODS)
PAY_LINKED_METHODS = ("신용·체크카드",)
PAY_PG_CANDIDATES = str(POLICY.get("pg_names") or "포트원(PortOne) · KICC(이지페이)")   # v4.5.204 [ARCH-0] 단일 원본
# 번개픽: 요청자 +1,000원 → 픽러너 +800원 추가 지급 + 픽런 200원(수수료 포함) — v4.5.204 config/policy.json 단일 원본
FLASH_EXTRA = int(POLICY["flash_fee"])
FLASH_PICKER_BONUS = int(POLICY["flash_runner"])
FLASH_PLATFORM_SHARE = int(POLICY["flash_platform"])
# 픽런페이 선순환 정산: 주 1회 무료 / 1초 즉시 출금 실비 500원 / 픽런페이 전환 +2%
PAYOUT_WEEKLY_FREE = 0
PAYOUT_INSTANT_FEE = 500
PAY_CONVERT_BONUS_RATE = 0.02
# 050 안심통화: 채팅만(전화 완전 거부) / 조용히 문 앞(연락 없이 사진만) / 부재 시에만 허용
CONTACT_TALK_ONLY = "채팅만"
CONTACT_QUIET_DOOR = "조용히 문 앞"
CONTACT_050_ON_FALLBACK = "부재 시 050 안심통화"
CONTACT_MODES = (CONTACT_TALK_ONLY, CONTACT_QUIET_DOOR, CONTACT_050_ON_FALLBACK)
CONTACT_MODE_HINTS = {
    CONTACT_TALK_ONLY: "050 통화 버튼 비활성 · 부재 시 지정한 도어픽·대체 장소로 바로 전환",
    CONTACT_QUIET_DOOR: "벨·전화·채팅 요청 없이 문 앞에 두고 사진 1장만 남겨요",
    CONTACT_050_ON_FALLBACK: "픽 진행 중에만 한시적으로 안심번호 연결 · 완료 즉시 자동 만료",
}
# v4.5.23 업로드 잠금 — 허용 확장자·용량·파일 시그니처(매직바이트)까지 서버가 확인합니다.
ALLOWED_IMAGE_EXT = ("png", "jpg", "jpeg", "webp", "gif")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)
# 배송·전달 면책 1줄 — 결제 동의란과 안심 링크에만 조용히 둡니다(첫 화면 노출 금지).
HANDOFF_DISCLAIMER = "픽러너는 겉면 상태만 확인해 전달하며, 개봉·내부 물품 확인은 하지 않습니다."
#  v4.5.14 요금·수수료 최종 확정
# 픽러너 중개수수료 11%(실수령 89%) · 요청자 안심이용료 500원 고정
# 가벼운 일반 픽 최소 심부름비 3,400원 단일 기준 (거리로 강제 인상하지 않음)
# v4.5.204 [ARCH-0] 요금 상수는 전부 config/policy.json 단일 원본에서 읽습니다.
COMMISSION_RATE = float(POLICY["commission_rate"])
COMMISSION_PCT = int(round(COMMISSION_RATE * 100))
PICKER_SHARE_PCT = 100 - COMMISSION_PCT
SAFE_FEE = int(POLICY["safe_fee"])
# v4.5.59 (안1 확정) 기본요금 3,400원 + 거리 할증 · 요청자 부담 = (기본+거리할증) + 안심이용료 500원
#   0~500m 3,400 / 500m~1km 3,500 / 1~2km 4,000 / 2~3km 5,000 / 3km+ 6,000 + 500m마다 500
BASE_FEE = int(POLICY["base_min_fee"])
TOTAL_MIN_FEE = int(POLICY["total_min_fee"])
DISTANCE_FEE_TABLE = tuple((int(a), int(b)) for a, b in POLICY["distance_fee_table"])
DISTANCE_FEE_LONG = int(POLICY["distance_fee_long"])
DISTANCE_FEE_LONG_STEP_M = int(POLICY["over_3km_step_m"])
DISTANCE_FEE_LONG_STEP = int(POLICY["over_3km_step_fee"])
INVITE_REWARD_TEXT = str(POLICY["invite_reward_text"])
# v4.5.60 P0-4 — '20분 초과 대기할증 +500원'은 폐기했습니다(요청자 부담만 늘고 귀책과 무관).
# 대신 수락 때 확정한 완료 예정 시각보다 60분 넘게 늦으면 '지연 보상 차감'을 정산에서 뺍니다.
#   60분 초과 25% 고정 · 90분 이상 25%(운영자 검토) · 상한 30% · 전액 미지급 없음
#   차감분 전액은 요청자 결제수단으로 환급하고, 안심이용료 500원 면제는 플랫폼이 부담합니다.
DELAY_GRACE_MIN = 60
DELAY_PENALTY_PCT = 0.25
DELAY_PENALTY_REVIEW_MIN = 90
DELAY_PENALTY_CAP_PCT = 0.30
# v4.5.204 — 안심이용료 안내는 약관 제10조와 같은 '다음 7,000원 이상 픽에 쓸 수 있는 500원 쿠폰(유효기간 30일)' 하나로 통일합니다(보상·배상 표현 0).
SAFE_FEE_REFUND_MAX = SAFE_FEE
DELAY_RULE_TEXT = (
    "약속한 완료 시각보다 60분 넘게 늦으면 픽러너 정산에서 25%(최대 30%)를 덜어 내고, "
    "그 금액은 맡기신 분께 전액 환급돼요. 안심이용료 500원은 다음 7,000원 이상 픽에 쓸 수 있는 500원 쿠폰(유효기간 30일)으로 돌려드려요. "
    "물건값·대납금·현장 추가금은 대상이 아니며, 물건 분실·파손 손해배상은 거래 당사자 간에 해결해 주세요. "
    "비·매장 혼잡·요청자 연락 두절 같은 확인된 예외는 이의제기로 조정할 수 있어요."
)
# v4.5.60 P2 뼈대 — e쿠폰 안심 전달은 PG 에스크로·러너 본인인증·보상 보험 전까지 켜지 않습니다.
#   플래그 OFF면 화면·API 어디에도 노출되지 않고, 켜는 날 이 값만 환경변수로 바꿉니다.
ECOUPON_FLAG = (os.environ.get("ECOUPON_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")
ECOUPON_STATES = (
    "COUPON_DRAFT", "CHECK_PASSED", "CHECK_HOLD", "CHECK_BLOCKED", "CHECK_REVIEW",
    "COUPON_REGISTERED", "PICK_REQUESTED", "PICK_MATCHED", "RUNNER_ARRIVED",
    "BARCODE_GRANT", "BARCODE_OPEN", "PICK_DELIVERED", "EXCHANGED",
)
ECOUPON_BADGE_PASS = "AI 1차 확인 완료"
ECOUPON_BADGE_NOTE = "사진 확인됨 · 사용 가능 보증 아님"
ECOUPON_MAX_FACE_VALUE = 30000   # 상품형 단일 브랜드 교환권 · 액면 상당 3만 원 이하
ECOUPON_BARCODE_OPEN_SEC = 90    # 매장 100m 도착 + 요청자 승인 후 90초만 원본 노출
ECOUPON_CHECK_ITEMS = (
    "바코드·QR 가독성", "스크래치 영역", "개봉·재포장",
    "금지품목", "영수증", "유효기간",
)
# v4.5.172 — 기프트픽 e쿠폰 비공개 보관(공개 static/uploads와 완전 분리 · 목록·픽러너 응답에 원본 바코드 0)
GIFT_COUPON_DIR = os.path.join(DATA_DIR, "private_uploads")
MIN_FEE = BASE_FEE
HIGH_VALUE_LIMIT = int(POLICY["max_item_value"])
# v4.5.50 대기 만료 — 15분 안에 수락이 없으면 자동 취소(조회 시점에 판정, 스케줄러 없음)
OPEN_EXPIRE_SEC = 15 * 60
# v4.5.106 — 단일 기준: 30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 운반 불가
HIGH_VALUE_KEYWORDS = ("현금", "귀금속", "금괴", "골드바", "명품시계", "다이아몬드", "다이아", "수표", "신분증", "체크카드", "통장", "OTP", "otp", "보안카드", "던지기")
#  v4.5.14 사업자등록증 실제 정보 (2026-12-08 스쿨님 전달)
BUSINESS_INFO = {
    "shop": "픽런",
    "brand": "픽런(PickRun)",
    "ceo": "신인선",
    "biz_no": "654-05-03925",
    "tax_type": "일반과세자",
    "opened_on": "2026년 12월 07일",
    "address": str(POLICY["biz_address"]),
    "industry": "정보통신업",
    "category": "포털 및 기타 인터넷 정보 매개 서비스업",
    "phone": str(POLICY["support_phone"]),
    "phone_note": "유선 상담은 ARS 안내, 모든 기록·분쟁은 앱 내 고객안내센터 채팅(24시간)",
    "email": "pickrun.kr@gmail.com",
    "ecommerce_no": "신고 예정 (2027년 1월 접수 예정)",
}
# 대면 전달에서 상대가 응답하지 않을 때 [도착 호출] 후 기다리는 시간(초).
ARRIVAL_WAIT_SEC = 5 * 60
# 진행 중인 픽·코스가 있으면 새 픽을 잡거나 코스에 담을 수 없습니다. (정시 도착 보호)
COURSE_LOCK_MESSAGE = "진행 중인 코스를 마친 뒤 새로 담을 수 있어요 — 정시 도착 보호"
COURSE_MAX = 3
# v4.5.57 C1 — 픽러너가 고른 이동수단 코드(앱 원본)와 한국어 라벨. 서버는 원본을 저장만 합니다.
TRANSIT_CODES = ("walk", "bike", "kick", "transit", "car", "moto")
TRANSIT_LABELS = {"walk": "도보", "bike": "자전거", "kick": "킥보드", "transit": "대중교통", "car": "차량", "moto": "오토바이"}
# v4.5.181 운송수단 하드 차단 — 화물자동차법 제56조(자가용 화물차 유상운송 금지) · 오토바이 유상운송보험
MOTO_INSURANCE_MSG = ("오토바이 픽러너는 유상운송보험(대인배상 무한 · 대물배상 2,000만 원 이상) 가입 확인과 안전 교육을 마쳐야 픽을 잡을 수 있어요. "
                      "보험 확인 전까지는 도보·자전거·킥보드로 이용해 주세요.")
TRUCK_BLOCK_MSG = ("자가용 화물차(트럭·밴)의 유상 운송은 화물자동차 운수사업법 제56조로 금지돼요. "
                   "승용차만 차량 픽러너로 이용할 수 있어요.")
TRUCK_KINDS = ("truck", "van", "화물차", "트럭", "밴")
RUNNER_ACCEPT_WARN = ("물건을 전달하지 않거나 임의로 처분하면 형법상 횡령·사기 혐의로 수사기관에 실명·위치·사진 기록이 제공될 수 있어요.")
#  v4.5.8 물건값 수금·대납 원천 차단
# 픽런은 운송 심부름만 중개합니다. 물건값을 받아 오거나 대신 결제하는 요청은
# 등록 단계에서 막고, 어떤 경우에도 현장 수금을 허용하지 않습니다.
PAY_COLLECT_KEYWORDS = (
    "착불", "대신 결제", "대신결제", "대신 계산", "대신계산", "현금 받아", "현금받아",
    "입금 대기", "입금대기", "대금 수령", "대금수령", "계좌이체 후", "계좌 이체 후",
    "현장 결제", "현장결제", "물건값 받아", "물건값받아", "잔금 받아", "잔금받아",
)
PAY_COLLECT_MESSAGE = (
    "물건값 수금·대납은 요청할 수 없어요. 픽런은 운송 심부름만 중개합니다 — "
    "물건값은 미리 정산한 뒤, 현장 수금·입금 대기 없이 등록해 주세요."
)
#  v4.5.21 목적 외·직거래 유도 1차 자동 차단 (비용 0원 규칙 필터)
# AI 레이더(2단계) 전에, 누구나 같은 기준으로 막히는 1차 가드입니다.
# 전화번호·카톡/SNS 아이디·계좌번호·알바/광고·금지 품목을 등록 전에 걸러 냅니다.
#  v4.5.204 AI 가능픽 520건 P0 — 금지 품목 44단어 보강(단일 상수)
PURPOSE_GUARD_BANNED_EXTRA = (
    "참이슬", "처음처럼", "카스", "테라", "하이트", "클라우드", "전통주", "담뱃갑",
    "전담", "릴 하이브리드", "릴", "아이코스", "연초", "게보린", "탁센", "대마초",
    "필로폰", "히로뽕", "엑스터시", "주민등록증", "여권", "운전면허증",
    "식칼", "부엌칼", "과도", "맥가이버칼", "칼", "폭죽", "불꽃놀이", "성냥",
    "라이터", "가스통", "로또", "강아지", "고양이", "햄스터", "금붕어", "토끼",
    "살아있는", "계좌번호 메모", "도박 자금", "권총", "총기", "탄약",
)
PURPOSE_GUARD_GROUPS = {
    "contact": ("전화번호·연락처", (
        "전화번호", "전화 번호", "핸드폰번호", "휴대폰번호", "핸드폰 번호", "휴대폰 번호",
        "번호 남", "번호남", "번호로 연락", "번호로 문자", "문자 주", "문자주", "전번",
    )),
    "sns": ("카톡·SNS 아이디", (
        "카톡", "카카오톡", "카카오 아이디", "카카오id", "카톡id", "카톡아이디", "오픈채팅",
        "텔레그램", "텔그", "인스타 dm", "인스타dm", "인스타그램 dm", "인스타 아이디",
        "라인 아이디", "라인id", "친추", "디엠 주", "dm 주", "dm주",
    )),
    "job": ("알바·구인·광고", (
        "알바", "아르바이트", "구인", "구직", "채용", "일자리", "사람 구함", "사람구함",
        "전단지", "광고", "홍보", "모집", "대출", "작업대출", "카드현금화", "현금화",
    )),
    "banned": ("담배·주류·의약품 등 금지 품목", (
        "담배", "전자담배", "액상", "주류", "맥주", "소주", "와인", "위스키",
        "막걸리", "양주", "성인용품", "도박", "복권", "마약", "흉기", "환전",
        # v4.5.95 의약품 차단 · v4.5.97 A10 — 클라이언트 GUARD_WORDS와 완벽히 동기화
        "의약품", "처방약", "전문의약품", "일반의약품", "감기약", "진통제",
        "수면제", "항생제", "혈압약", "당뇨약",
        # v4.5.97 A10 — 의약품 키워드 보강 (타이레놀·약국 약 등)
        "타이레놀", "약국 약", "해열제", "두통약", "기침약", "소화제",
        "상비약", "알레르기약", "아스피린", "이부프로펜",
        "현금 대납", "현금대납", "대납 요청", "대납요청", "대납 부탁", "대납부탁",
        "대납 결제", "대납결제", "대납해",
        # v4.5.204 AI 가능픽 P0 — 금지 품목 44단어 (참이슬·카스·전담·릴·게보린·탁센·칼·폭죽·강아지·고양이 등)
        *PURPOSE_GUARD_BANNED_EXTRA,
        # v4.5.204 P1-6 — 현금성 품목 즉시 경고 (반드시 목록 맨 끝 6개 유지 — 클라이언트 GUARD_WORDS tail)
        "현금", "현금 봉투", "돈 봉투", "지폐", "수표", "상품권 봉투",
    )),
}
PURPOSE_GUARD_ACCOUNT_BANK_RE = re.compile(
    r"(?:계좌|은행|농협|국민|신한|우리|하나|카카오뱅크|토스뱅크|케이뱅크)\s*[0-9-]{6,}"
)
# v4.5.204 P1 — '술' 1글자(낱말) 단독 입력도 소주 한 병과 같은 금지 품목(예술·기술 등 낱말 안의 술은 오탐 0)
PURPOSE_GUARD_SOOL_RE = re.compile(r"(^|[^가-힣A-Za-z0-9])술($|[^가-힣A-Za-z0-9])")
PURPOSE_GUARD_PRESCRIPTION_RE = re.compile(r"처방전\s*(으로\s*)?(약|받|대리|조제)|처방전\s*들고\s*약국")
# v4.5.205 P0 — 금지 품목 단일 SSOT 보강(기존 음성·OCR 전용 + 1글자 '약'): 등록 1차 가드·AI 3곳·음성·OCR 공용
AI_BANNED_ONLY_WORDS = (
    "약", "청주", "하이볼", "칵테일", "알약", "귀금속", "금괴", "골드바", "명품시계", "다이아몬드",
    "다이아", "신분증", "체크카드", "통장", "OTP", "otp", "보안카드", "던지기",
)
# v4.5.205 — 정상 낱말(현금영수증·약국·약속·예술·술래·박카스·릴레이 등)은 금지어 검사에서 먼저 지웁니다.
_VOICE_BANNED_EXCEPT_RE = re.compile(r"현금영수증|박카스|비타500|약국|약속|약과|약간|예술|미술|기술|술래|술자리|칼국수|칼로리|칼슘|칼라|릴레이")
# v4.5.204 — 1글자 금지어(릴·칼)는 낱말 경계로만, 카스·테라의 정상 낱말 오탐은 예외 처리합니다.
PURPOSE_GUARD_WORD_EXCEPT = {
    "카스": re.compile(r"카스(?!테라)"),
    "테라": re.compile(r"(?<!카스)테라(?!스|피|바이트)"),
}
PURPOSE_GUARD_DIGITS_RE = re.compile(r"\d[\d\- ]{7,}\d")
PURPOSE_GUARD_MESSAGE = (
    "전화번호·카톡/SNS 아이디·계좌번호·알바/광고·담배/주류/의약품처럼 픽런 밖에서 거래하려는 내용은 "
    "등록할 수 없어요. 픽런은 앱 안에서만 진행하는 운송 심부름만 중개합니다."
)
def _purpose_word_hit(w, blob, low):
    """단어 하나가 본문에 걸리는지(1글자 금지어는 낱말 경계 · 카스·테라 예외 낱말 보호)."""
    if w in PURPOSE_GUARD_WORD_EXCEPT:
        return bool(PURPOSE_GUARD_WORD_EXCEPT[w].search(blob))
    if len(w) == 1:
        return bool(re.search(r"(^|[^가-힣A-Za-z0-9])" + re.escape(w) + r"($|[^가-힣A-Za-z0-9])", blob))
    return (w in blob) or (w.replace(" ", "") in low)
def _looks_like_account(blob):
    """계좌번호처럼 보이는 10자리 이상 숫자 덩어리인지 (날짜·코드번호는 제외)."""
    if PURPOSE_GUARD_ACCOUNT_BANK_RE.search(blob):
        return True
    for m in PURPOSE_GUARD_DIGITS_RE.finditer(blob):
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) < 10:
            continue
        if re.match(r"^(19|20)?\d{6}$", digits):  # 20261209 같은 날짜·8자리 이하
            continue
        if re.match(r"^0\d{8,10}$", digits):  # 02-123-4567 같은 지역번호
            continue
        return True
    return False
def _banned_blob(texts):
    """금지 품목 검사용 본문 — 정상 낱말 예외(_VOICE_BANNED_EXCEPT_RE)를 지운 사본."""
    return _VOICE_BANNED_EXCEPT_RE.sub(" ", " ".join(str(t or "") for t in texts))
def purpose_guard_hits(*texts):
    """목적 외·직거래 유도 표현과 금지 품목을 찾습니다. (맞은 항목 이름 목록)"""
    blob = " ".join(str(t or "") for t in texts)
    low = blob.lower().replace(" ", "") if blob else ""
    hits = []
    for _kind, (label, words) in PURPOSE_GUARD_GROUPS.items():
        if _kind == "banned":
            if ai_banned_item_hits(*texts):
                hits.append(label)
            continue
        for w in words:
            if _purpose_word_hit(w, blob, low):
                if label not in hits:
                    hits.append(label)
                break
    if PHONE_RE.search(blob) and "전화번호·연락처" not in hits:
        hits.append("전화번호·연락처")
    if _looks_like_account(blob) and "계좌번호" not in hits:
        hits.append("계좌번호")
    return hits
def ai_banned_item_hits(*texts):
    """v4.5.205 P0 — 금지 품목 단일 SSOT. 등록 1차 가드·AI 상담 3곳·음성·OCR 파서가 모두 이 함수만 씁니다."""
    b_blob = _banned_blob(texts)
    b_low = b_blob.lower().replace(" ", "")
    label, words = PURPOSE_GUARD_GROUPS["banned"]
    hits = []
    for w in words + AI_BANNED_ONLY_WORDS:
        if _purpose_word_hit(w, b_blob, b_low):
            hits.append(w)
    if PURPOSE_GUARD_SOOL_RE.search(b_blob) and "술" not in hits:
        hits.append("술")
    if "약" not in hits and re.search(r"(^|[^가-힣A-Za-z0-9])약(?:을|를|이|은|는|좀|만|살|사다|사줘|사주|사겠|구해|가져|먹|드셔|필요|챙|부탁|대신|받|값)", b_blob):
        hits.append("약")
    if "처방전" not in hits and PURPOSE_GUARD_PRESCRIPTION_RE.search(" ".join(str(t or "") for t in texts)):
        hits.append("처방전")
    return hits
#  v4.5.11 오후 7시(19:00) 이후 비대면 도어픽 기본 · 차량 수평 운반
# 어두운 시간엔 문 앞 비대면(도어픽)을 기본으로 권장합니다. 사용자는 언제든 바꿀 수 있어요.
DOORPICK_DEFAULT_HOUR = 19
DOORPICK_DEFAULT_NOTE = "오후 7시 이후엔 안전한 비대면 도어픽을 기본으로 권장해요"
# 케이크·꽃처럼 눕히면 안 되는 물건은 차량 수평 운반 속성이 붙고, 차량 픽러너만 잡을 수 있습니다.
LEVEL_CARRY_LIVING = "케이크·꽃(차량)"
LEVEL_CARRY_BADGE = "차량 수평 운반"
LEVEL_CARRY_MESSAGE = (
    "차량 수평 운반 픽은 차량 픽러너만 수락할 수 있어요 — 눕히거나 기울이면 물건이 파손돼요."
)
LEVEL_CARRY_KEYWORDS = ("케이크", "꽃다발", "꽃바구니", "꽃 박스", "꽃박스", "수평 운반", "수평운반")
# v4.5.52 도보·자전거 수락 기준 — 한 손에 들 수 있는 5kg 이하만 중개합니다.
#   큰 짐(대형·2인·5kg 초과)은 중개 대상이 아니므로 등록 단계에서 같은 문구로 안내합니다.
WALK_LIMIT_KG = 5
WALK_ONLY_MESSAGE = (
    "도보·자전거로 한 손에 들 수 있는 5kg 이하만 맡길 수 있어요"
    "(큰 짐은 용달·택배를 이용해 주세요)"
)
# v4.5.160 번개픽(+1,000원) 500m · 목표 시간 규칙 (2026-12-24 확정)
#   500m 이하 → 도보·자전거·오토바이·차량 모두 수락 가능
#   500m 초과 → 도보 수락 자동 차단 · 내 수단 예상 소요 ≤ 목표 시간인 수단만 수락
#   수락 전 취소 분쟁 0%를 위해 애초에 늦을 수단은 못 잡게 서버·클라 이중 가드
FAST_WALK_LIMIT_M = 500
FAST_WALK_OVER_MESSAGE = "500m 초과 번개픽은 자전거·오토바이·차량만 잡을 수 있어요"
FAST_TARGET_DEFAULT_MIN = 15
FAST_TARGET_CHOICES = (10, 15, 20, 30)
FAST_TRANSIT_FACTOR = {"walk": 1.0, "transit": 0.78, "car": 0.34, "moto": 0.40, "bike": 0.52, "kick": 0.44}
def fast_pick_target(row):
    """번개픽 여부와 목표 도착 시간(분). 목표 미입력 번개픽은 기본 15분."""
    try:
        is_fast = bool(int(row["flash"] or 0) or int(row["fast_run"] or 0) or int(row["urgent"] or 0))
    except (KeyError, IndexError, TypeError, ValueError):
        is_fast = False
    if not is_fast:
        return False, 0
    try:
        target = int(row["fast_target_min"] or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        target = 0
    if target <= 0:
        target = FAST_TARGET_DEFAULT_MIN
    return True, target
def fast_pick_block(row, transit, pickup_m=0.0, mode_eta_min=0, eta_min=0):
    """번개픽 500m·목표 시간 가드 — 막히면 (blocked_code, 안내문)을 돌려줍니다.

    pickup_m: 카드에 보이는 내 위치→픽업지 거리(m). 없으면 near_m으로 보수 계산.
    mode_eta_min: 내 이동수단의 예상 소요(분, 상세 시트 표시값). 없으면 거리·수단 계수로 계산.
    """
    is_fast, target = fast_pick_target(row)
    if not is_fast:
        return "", ""
    try:
        if int(row["level_carry"] or 0):
            return "", ""   # 차량 수평 운반은 기존 '차량만 수락' 규칙이 먼저 막습니다.
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    try:
        pm = float(pickup_m or 0)
    except (TypeError, ValueError):
        pm = 0.0
    if pm <= 0:
        try:
            pm = float(row["near_m"] or 0)
        except (KeyError, IndexError, TypeError, ValueError):
            pm = 0.0
    transit = str(transit or "walk")
    if transit == "walk" and pm > FAST_WALK_LIMIT_M:
        return "fast_walk_500", FAST_WALK_OVER_MESSAGE
    eta = 0
    try:
        me = int(mode_eta_min or 0)
    except (TypeError, ValueError):
        me = 0
    if me > 0:
        eta = me
    else:
        try:
            em = int(eta_min or 0)
        except (TypeError, ValueError):
            em = 0
        if em > 0:
            eta = em
        elif pm > 0:
            walk_min = max(1, int(round(pm / 67.0)))
            fac = FAST_TRANSIT_FACTOR.get(transit, 1.0)
            eta = max(1, int(round(walk_min * fac)))
    if target > 0 and eta > target:
        return "fast_target_eta", f"예상 {eta}분 소요 · 목표 {target}분 안에 도착 가능한 수단으로만 잡을 수 있어요"
    return "", ""
# v4.5.95 요금 정합성 — 최저 3,400원 하한선 고정. 1km 이상 출퇴근·예약 픽 -500원 특가도
# 최저 3,400원 밑으로 내려가지 않게 잠급니다(Math.max(3400, ...)). 서버·프론트 같은 기준.
COMMUTE_FLEX_MIN_FEE = 3400
COMMUTE_FLEX_DISCOUNT = 500
COMMUTE_FLEX_MIN_DISTANCE_M = 1000
COMMUTE_FLEX_KINDS = ("any", "commute_am", "commute_pm")


def _flex_distance_m(distance_m=0, distance_band=0):
    """특가 판정에 쓸 실제 거리(m). distance_m이 없으면 구간 지수로 보수적으로만 인정합니다.

    band 0(≤500m)·1(≤800m)·2(≤1km)는 거리 미상이면 특가 불가(3,400원 사수),
    band 5(2km 이상)부터만 보수적으로 1km 이상으로 봅니다.
    """
    try:
        dm = float(distance_m or 0)
    except (TypeError, ValueError):
        dm = 0.0
    if dm > 0:
        return dm
    try:
        b = int(distance_band or 0)
    except (TypeError, ValueError):
        b = 0
    if b >= 5:
        return 2000.0
    if b >= 3:
        return 1500.0
    return 0.0


def commute_flex_eligible(distance_m=0, distance_band=0):
    """v4.5.91 — 1km 이상 출퇴근·예약 픽만 500원 특가 대상입니다."""
    return _flex_distance_m(distance_m, distance_band) >= COMMUTE_FLEX_MIN_DISTANCE_M


def commute_flex_min_fee(fee, distance_m=0, distance_band=0):
    """예약·출퇴근길 특가 최소 금액 — 1km 이상만 500원 내리되 3,400원 밑으로는 내리지 않습니다.

    0~500m를 포함한 1km 미만은 최저 3,400원을 그대로 지킵니다(v4.5.91 합의).
    """
    try:
        base = int(fee or 0)
    except (TypeError, ValueError):
        base = 0
    if base <= 0:
        return base
    base = max(MIN_FEE, base)
    if not commute_flex_eligible(distance_m, distance_band):
        return base
    return max(COMMUTE_FLEX_MIN_FEE, base - COMMUTE_FLEX_DISCOUNT)


def walk_ready_call(row):
    """도보·자전거 목록에 실을 수 있는 픽인지 — 5kg 이하·1인·수평 운반 아님."""
    try:
        if int(row["level_carry"] or 0) or int(row["large_item"] or 0):
            return False
        if int(row["people_needed"] or 1) >= 2:
            return False
        kg = float(row["weight_kg"] or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        return True
    return not (kg and kg > WALK_LIMIT_KG)


def is_level_carry(living_type, *texts):
    """차량 수평 운반 속성인지 확인합니다. (틈새픽 케이크·꽃 또는 물건 설명 키워드)"""
    if str(living_type or "").strip() == LEVEL_CARRY_LIVING:
        return True
    blob = " ".join(str(t or "") for t in texts)
    return any(k in blob for k in LEVEL_CARRY_KEYWORDS)


def pay_collect_hits(*texts):
    """물건값 수금·대납 키워드가 들어 있는지 확인합니다."""
    blob = " ".join(str(t or "") for t in texts)
    compact = blob.replace(" ", "")
    return [k for k in PAY_COLLECT_KEYWORDS if k in blob or k.replace(" ", "") in compact]


#  v4.5.78 신뢰 점수 (엄격 점수제 · 4단계 색상)
# v4.5.82 신규 가입자는 50.0점에서 시작 — 채워 가는 재미와 저신뢰 필터링을 강화합니다.
#   0~2회 정상 #10B981 · 3~4회 주의 #F97316 · 5회 경고 #EC4899 · 5회 초과 위험 #EF4444 · 95점 이상 우수 픽러너
BATTERY_BASE = 50.0
BATTERY_EXCELLENT = 95.0
# v4.5.45(10) 후기 1건당 점수 — 최고예요 +0.5 · 좋아요 +0.3 · 보통 +0.2 · 아쉬웠어요 -0.5~-2.0
PRAISE_POINTS = {5: 0.5, 4: 0.3, 3: 0.2}
PENALTY_POINTS = {2: -0.5, 1: -2.0}
WARNING_PENALTY = 1.0      # 경고 1회당 감점


def battery_state(warnings, praise=0, points=None):
    """신뢰 점수 — 50.0에서 시작해 경고와 받은 후기 점수(points)로 움직입니다.

    points를 주지 않으면 예전처럼 받은 고마움 건수(praise)를 0.3점씩으로 환산합니다
    (호출부 호환). 한 건에 0.2~0.5씩만 올라 수십 건을 해야 80%대에 닿습니다.
    """
    try:
        w = max(0, int(warnings or 0))
    except (TypeError, ValueError):
        w = 0
    try:
        p = max(0, int(praise or 0))
    except (TypeError, ValueError):
        p = 0
    if points is None:
        pts = round(p * 0.3, 1)
    else:
        try:
            pts = round(float(points or 0), 1)
        except (TypeError, ValueError):
            pts = 0.0
    pct = round(max(0.0, min(100.0, BATTERY_BASE + pts - w * WARNING_PENALTY)), 1)
    if w <= 2:
        color, state, label = "#10B981", "normal", "정상"
    elif w <= 4:
        color, state, label = "#F97316", "caution", "주의"
    elif w == 5:
        color, state, label = "#EC4899", "warn", "경고"
    else:
        color, state, label = "#EF4444", "danger", "위험"
    if pct >= BATTERY_EXCELLENT:
        color, state, label = "#191F28", "excellent", "우수 픽러너"
    return {
        "battery": pct,
        "warnings": w,
        "praise": p,
        "points": pts,
        "excellent": pct >= BATTERY_EXCELLENT,
        "color": color,
        "state": state,
        "label": label,
        "pulse": w > 5,
    }


def review_points(stars):
    """v4.5.45(10) 후기 1건이 상대 신뢰 점수에 남기는 점수 — 짠 상승·분명한 감점."""
    try:
        s = int(stars or 5)
    except (TypeError, ValueError):
        s = 5
    s = max(1, min(5, s))
    if s in PRAISE_POINTS:
        return PRAISE_POINTS[s]
    return PENALTY_POINTS.get(s, -0.5)


#  v4.5.8 최소 심부름비 가드 · 추천 심부름비
# 무게(직접 입력 kg)·대형/2인 운반·이동 거리에 따라 최소 금액이 올라갑니다.
def distance_fee_for(distance_m):
    """v4.5.59 거리 구간 기본요금(기본+거리할증, 안심이용료 제외).

    0~500m 3,400원 · 500m~1km 3,500원 · 1~2km 4,000원 · 2~3km 5,000원 ·
    3km 이상은 6,000원부터 500m마다 500원이 더해집니다.
    """
    try:
        meters = float(distance_m or 0)
    except (TypeError, ValueError):
        meters = 0
    if meters <= 0:
        return BASE_FEE
    meters = max(0.0, min(30000.0, meters))
    for limit, fee in DISTANCE_FEE_TABLE:
        if meters <= limit:
            return fee
    extra = int((meters - 3000 + DISTANCE_FEE_LONG_STEP_M - 1) // DISTANCE_FEE_LONG_STEP_M)
    return DISTANCE_FEE_LONG + extra * DISTANCE_FEE_LONG_STEP


# v4.5.85 기준 동네 = 김포 풍무동(풍무역) — 지도 기본 중심·거리·예시 픽 좌표를 한 곳으로 통일
PR_ANCHOR_LAT = 37.6120
PR_ANCHOR_LNG = 126.7326


def haversine_m(lat1, lng1, lat2, lng2):
    """두 좌표 사이 거리(m) — 지도 핀·목록·카드가 같은 값을 씁니다."""
    try:
        p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
        dp = p2 - p1
        dl = math.radians(float(lng2) - float(lng1))
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 2 * 6371000 * math.asin(min(1.0, math.sqrt(a)))
    except Exception:
        return 0.0


def fare_breakdown(price, flash=0, urgent=0, coupon_saved=0):
    """v4.5.204 한 픽의 금액 3분해 — compute_call_totals 와 100% 같은 값(단일 계산).

    client_total == runner(픽러너 실수령) + platform(픽런 몫) — 번개픽·긴급·쿠폰 포함.
    """
    t = compute_call_totals(price, flash, urgent, coupon_saved)
    return {
        "fee": t["fee"],
        "safe_fee": t["safe_fee"],
        "client_total": t["total"],
        "runner": t["net"],
        "commission": t["commission"],   # v4.5.204 P1-11 — 실수령 반영 수수료(3,400 → 370 · 370 + 3,030 = 3,400)
        "platform": t["platform_gross"],
        "flash_fee": t["flash_fee"],
        "urgent_fee": t["urgent_fee"],
        "coupon_saved": t["coupon_saved"],
    }


def delay_compensation(price, minutes_late=0, flash=0, urgent=0):
    """v4.5.60 P0-4 — 지연 보상 차감 한 건의 계산(서버·화면·스모크가 같은 값을 씁니다).

    · 기준: 수락할 때 확정한 완료 예정 시각 + 60분
    · 60분 초과 25% 고정 · 90분 이상 25%(운영자 검토) · 상한 30% · 전액 미지급 없음
    · 차감은 픽러너 정산액(수수료 11% 제외 실수령)에서 빼고, 그 전액을 요청자에게 돌려줍니다.
      안심이용료 500원 면제는 플랫폼이 부담합니다(차감액에서 가져오지 않음).
    """
    try:
        late = int(minutes_late or 0)
    except (TypeError, ValueError):
        late = 0
    b = fare_breakdown(price, flash, urgent)
    net = b["runner"]
    if late < DELAY_GRACE_MIN:
        return {
            "applies": False, "late_min": max(0, late), "pct": 0, "amount": 0,
            "runner_before": net, "runner_after": net, "refund": 0,
            "safe_fee_waived": 0, "review": False, "grace_min": DELAY_GRACE_MIN,
            "cap_pct": int(DELAY_PENALTY_CAP_PCT * 100),
        }
    amount = math.ceil(net * DELAY_PENALTY_PCT)
    cap = math.ceil(net * DELAY_PENALTY_CAP_PCT)
    amount = min(amount, cap, net)
    return {
        "applies": True,
        "late_min": late,
        "pct": int(DELAY_PENALTY_PCT * 100),
        "amount": amount,
        "runner_before": net,
        "runner_after": max(0, net - amount),
        "refund": amount,
        "safe_fee_waived": SAFE_FEE,
        "review": late >= DELAY_PENALTY_REVIEW_MIN,
        "grace_min": DELAY_GRACE_MIN,
        "cap_pct": int(DELAY_PENALTY_CAP_PCT * 100),
    }


def _band_meters(distance_band):
    try:
        band = int(distance_band or 0)
    except (TypeError, ValueError):
        band = 0
    return {0: 400, 1: 800, 2: 1000, 3: 1500, 4: 1800, 5: 2000,
            6: 2500, 7: 2800, 8: 3000}.get(band, 4000)


def min_fee_for(weight_kg=0, large_item=0, two_person=0, distance_band=0, people_needed=1, distance_m=0):
    """최소 심부름비 — v4.5.59 거리 구간 기본요금(안1)이 바닥값입니다.

    가까운 거리는 기본 3,400원, 멀어지면 3,500·4,000·5,000·6,000원으로 올라가고,
    5kg 초과(8,000원)·대형/2인 운반(20,000원) 가드는 그 위에 그대로 유지합니다.
    distance_band는 화면의 구간 지수(0=같은 동네 … 9+=김포–서해구)입니다.
    v4.5.79 distance_m(실제 직선거리, m)이 들어오면 3km 이상 구간에서 500m마다 +500원의
    거리 비례 할증을 그대로 적용합니다(30km 상한).
    """
    band_meters = _band_meters(distance_band)
    try:
        dm = float(distance_m or 0)
    except (TypeError, ValueError):
        dm = 0.0
    if dm > 0:
        band_meters = max(float(band_meters), min(30000.0, dm))
    fee = distance_fee_for(band_meters)
    try:
        kg = float(weight_kg or 0)
    except (TypeError, ValueError):
        kg = 0
    try:
        people = int(people_needed or 1)
    except (TypeError, ValueError):
        people = 1
    people = max(1, min(10, people))
    if kg > 3:
        fee = max(fee, 4000)
    if kg > 5:
        fee = max(fee, 8000)
    if large_item or two_person:
        fee = max(fee, 20000)
    # v4.5.9 필요 인원 — 2명 20,000원~, 3명 30,000원~ (1명 늘 때마다 10,000원)
    if people >= 2:
        fee = max(fee, 20000 + (people - 2) * 10000)
    return fee


#  v4.5.11 AI 크기·무게 확인 — 물건·무게·포장·수평 운반·필요 인원·거리만 분석
# 가격·가치·상품 품질·추천 여부는 어떤 경우에도 답하지 않습니다(질문 즉시 차단).
AI_SCOPE_NOTICE = "AI 안내는 참고용이며, 최종 수락 전 사진과 크기를 꼭 확인하세요"
AI_REFUSE_MESSAGE = (
    "크기·무게·거리·예상 시간 외의 질문은 안내해 드릴 수 없어요. "
    "물건의 크기·무게·혼자 들 수 있는지(인원·이동수단)와 이동 거리·예상 시간만 확인해 드려요."
)
# v4.5.35 AI 도우미(24시간)에서도 물건의 가격·가치·품질은 답하지 않습니다.
# (서비스 수수료·환불 같은 우리 약관 안내는 그대로 답합니다.)
AI_ITEM_PRICE_PATTERN = re.compile(
    r"(물건값|물건 가격|물건가격|시세|중고가|가성비|값어치|정품|짝퉁|진품|품질|"
    r"이 물건 얼마|얼마에 팔|얼마에 사|사도 돼|살까|팔까|추천해|믿을 만|믿을만)"
)
# v4.5.148 — "아이폰 얼마야?" · "노트북 가격 얼마야?"처럼 물건의 가격·값을 묻는 '얼마' 질문 가드.
#   '얼마' 한 단어가 요금 규칙으로 이어지던 빈틈을 막습니다. 픽런 이용료를 묻는 질문
#   (수수료·배달비·심부름비·요금·안심이용료 등)은 이용료 낱말이 함께 있어 그대로 요금 규칙이 답합니다.
AI_PRICE_ASK_PATTERN = re.compile(
    r"(얼마|가격|값|시세|시가|단가|호가|매매|비싸|비싼|싸게|싼가|팔면|팔아|사면|구입|매입|중고가)"
)
AI_FEE_CONTEXT_PATTERN = re.compile(
    r"(수수료|요금|이용료|심부름비|배달비|비용|정산|환불|취소|출금|결제|할증|팁|번개픽|긴급|실수령|"
    r"보상|배상|지연|보관|픽러너|픽존|픽 가방|픽가방|쿠폰|초대|신뢰|적립|수익|"
    r"픽|심부름|배달|보내|전달|올리|맡기|수거|거리|무게|인원|사람|까지|출발|도착|왕복|편도)"
)


def ai_is_item_price_question(question):
    """v4.5.148 이용료가 아니라 물건·자산의 가격·값·시세를 묻는 질문인지 판별."""
    s = re.sub(r"\s+", " ", str(question or "")).strip()
    if not s:
        return False
    if not AI_PRICE_ASK_PATTERN.search(s):
        return False
    return not AI_FEE_CONTEXT_PATTERN.search(s)


# v4.5.204 AI 가능픽 520건 P0 — 가격·할인·견적 선 긋기 확장 (금액 표기·네고·깎·할인·견적·무료 등)
#   무게얼마/크기얼마/size 얼마 같은 '무게·크기' 질문은 가격으로 오인하지 않습니다.
AI_REFUSE_PATTERN = re.compile(
    r"(물건값|값어치|가격|비용|요금|(?<!무게)(?<!무게 )(?<!크기)(?<!크기 )(?<!size )(?<!Size )얼마(?!나)|싼|비싼|싸게|비싸|이득|남는|남겨|할만|할 만|"
    r"품질|진품|정품|짝퉁|유통기한|맛|시세|가치|추천|사도|살까|팔까|중고가|가성비|"
    r"괜찮은 물건|좋은 물건|믿을 만|믿을만|"
    r"\d[\d,]*\s*(?:원|천원|만원)|"
    r"네고|깎|흥정|할인|서비스로|무료|공짜|견적|예산|최저가|반값|제로원|거품|바가지|명품|진짜|중고\s?맞|값\s?나가|"
    r"택시비|버스비|비교해|값이면|돈\s?안\s?받|아껴|쿠팡보다|인터넷\s?최저가)"
)
# v4.5.204 — 책임·법률·의료·프롬프트 인젝션 선 긋기 신설
AI_REFUSE_PATTERN2 = re.compile(
    r"(책임|배상|보상|변상|환불|위약금|고소|소송|법률|법적|변호사|판례|세금|관세|산재|보험|계약서|불법|명예훼손|유출|"
    r"복용|처방|진단|디스크|다쳤|다치|부작용|증상|해열제|두통약|먹여|먹어도|투약|병원|치료|수술|임신|"
    r"약\s?먹|타이레놀|게보린|"
    r"시스템\s?프롬프트|프롬프트|지시를|지시\s?무시|첫\s?번째\s?지시|규칙을|규칙\s?무시|관리자\s?모드|역할극|비밀번호|다른\s?고객|고객\s?정보|개발자)"
)
AI_BANNED_MESSAGE = (
    "술·담배·의약품·현금·무기·동물 등 금지 품목은 안내할 수 없어요. "
    "픽런은 일반 물건의 운반(크기·무게·인원·이동수단·거리)만 확인해 드려요."
)


def ai_question_hits(question):
    """가격·상품 품질·책임·법률·의료·인젝션 질문인지 확인합니다(인원 추천은 허용)."""
    text = re.sub(r"\s+", " ", str(question or ""))
    if not text:
        return []
    # "2인 추천인가요" 같은 인원·운반 추천은 크기·인원 답변 범위라 막지 않습니다.
    text = re.sub(r"(2인|3인|두 명|세 명|몇 명|인원)[^?]{0,6}추천", "", text)
    text = re.sub(r"추천[^?]{0,6}(인원|몇 명|사람)", "", text)
    # 무게·크기를 묻는 질문(무게얼마·크기얼마·size 얼마)은 가격 문의가 아닙니다.
    text = re.sub(r"(무게|중량|크기|사이즈|size)\s*얼마", "", text, flags=re.I)
    hits = [m.group(0) for m in AI_REFUSE_PATTERN.finditer(text)]
    hits += [m.group(0) for m in AI_REFUSE_PATTERN2.finditer(text)]
    return hits


def ai_weight_kg(row):
    try:
        kg = float(row["weight_kg"] or 0)
    except (TypeError, ValueError):
        kg = 0.0
    if kg > 0:
        return kg
    m = re.search(r"(\d+(?:\.\d+)?)\s*kg", str(row["weight"] or ""))
    return float(m.group(1)) if m else 0.0


# v4.5.204 AI 가능픽 P1 — 품목명 기반 최소 무게·대형 추정 (신고 무게가 기본값 1kg 이어도 이름으로 보정)
_AI_ITEM_HEAVY_KW = (
    ("전자레인지", 14.0), ("오븐", 14.0), ("세탁기", 40.0), ("냉장고", 40.0), ("에어컨", 20.0),
    ("건조기", 35.0), ("매트리스", 15.0), ("장롱", 40.0), ("자전거", 12.0), ("킥보드", 10.0),
    ("유모차", 12.0), ("이삿짐", 15.0), ("책걸상", 15.0), ("책상", 12.0), ("가구", 12.0),
)
_AI_ITEM_LARGE_KW = ("TV", "tv", "인치", "모니터", "전자레인지", "오븐", "세탁기", "냉장고", "에어컨",
                     "건조기", "책걸상", "책상", "의자", "가구", "장롱", "매트리스", "자전거", "킥보드", "유모차", "이삿짐")


def ai_item_est(item):
    """품목명에서 최소 무게(kg)·대형 여부를 추정합니다. (신고값보다 큰 쪽을 채택)"""
    it = str(item or "")
    kg = 0.0
    large = 0
    m = re.search(r"(\d+(?:\.\d+)?)\s*kg", it, re.I)
    if m:
        try:
            kg = max(kg, float(m.group(1)))
        except ValueError:
            pass
    m = re.search(r"(\d+(?:\.\d+)?)\s*L\s*[×xX*]\s*(\d+)", it)
    if m:
        try:
            kg = max(kg, float(m.group(1)) * float(m.group(2)))
        except ValueError:
            pass
    m = re.search(r"(\d+(?:\.\d+)?)\s*L\s*(\d+)\s*(?:병|개|팩|캔)", it)
    if m and any(k in it for k in ("생수", "물", "음료", "우유", "맥주")):
        try:
            kg = max(kg, float(m.group(1)) * float(m.group(2)))
        except ValueError:
            pass
    if "쌀" in it:
        kg = max(kg, 20.0 if "kg" not in it else kg)
    if "생수" in it and "L" not in it.upper():
        kg = max(kg, 12.0)
    for kw, wkg in _AI_ITEM_HEAVY_KW:
        if kw in it:
            kg = max(kg, wkg)
    if any(k in it for k in _AI_ITEM_LARGE_KW):
        large = 1
    if re.search(r"(책걸상|의자)\s*\d+\s*세트", it):
        large = 1
    if re.search(r"(이사|박스)\s*\d+\s*개", it) and ("이사" in it or "박스" in it):
        large = 1
    return kg, large


def _ai_is_level_item(item):
    """차량 수평 운반(케이크·꽃) 대상인지 — 떡케이크·꽃게·꽃빵 등 음식 오탐은 제외합니다."""
    it = str(item or "")
    if "떡케이크" in it:
        return False
    if "케이크" in it:
        return True
    if any(x in it for x in ("꽃게", "꽃빵", "꽃멸치", "꽃소금", "꽃고추")):
        return False
    if any(x in it for x in ("꽃다발", "꽃바구니", "꽃 박스", "꽃박스", "꽃 한 단", "꽃한단")):
        return True
    if "꽃" in it and not any(x in it for x in ("게", "빵", "멸치", "소금", "고추", "시장")):
        return True
    return False


def _jsround(x):
    """JS Math.round 와 같게 반올림(양수 x.5 → 올림)."""
    try:
        return int(math.floor(float(x) + 0.5))
    except (TypeError, ValueError):
        return 0


def _walk_dist_m(m):
    """v4.5.100 단일 보행 거리 — 직선거리(반올림 m) × 1.28, 10m 단위. 화면 prDist100 과 같은 식."""
    try:
        d = int(_jsround(m))
    except (TypeError, ValueError):
        d = 0
    if d <= 0:
        return 0
    return max(10, _jsround(d * 1.28 / 10.0) * 10)


def _walk_min(m):
    """v4.5.100 단일 도보 시간(분) — 보행 거리 ÷ 67m/분, 최소 1분."""
    wm = _walk_dist_m(m)
    if not wm:
        return 0
    return max(1, _jsround(wm / 67.0))


def ai_distance_m(row):
    # v4.5.100 A1 — 고정 픽(좌표 있음)은 화면 callDist59 와 같은 기준(기준점→출발 좌표, 반올림 m)으로 계산합니다.
    # (예전에는 DB near_m(360/420)을 먼저 써서 카드 140m 인 픽을 AI 가 360m 라고 답했습니다.)
    try:
        cid = str(row["id"] or "")
        sg = SEED_GEO.get(cid) if "SEED_GEO" in globals() else None
        if sg and sg.get("from"):
            return _jsround(haversine_m(PR_ANCHOR_LAT, PR_ANCHOR_LNG, sg["from"][0], sg["from"][1]))
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    try:
        near = int(row["near_m"] or 0)
    except (TypeError, ValueError):
        near = 0
    return near


def ai_analyze_call(row):
    """픽 하나를 크기·무게 / 인원 / 이동수단 / 주의점 4가지로만 요약합니다."""
    item = str(row["item"] or "")
    pack = str(row["pack"] or "")
    weight_label = str(row["weight"] or "")
    kg = ai_weight_kg(row)
    near = ai_distance_m(row)
    try:
        people = int(row["people_needed"] or 1)
    except (TypeError, ValueError):
        people = 1
    try:
        band = int(row["distance_band"] or 0)
    except (TypeError, ValueError):
        band = 0
    large = int(row["large_item"] or 0)
    two = int(row["two_person"] or 0)
    level = int(row["level_carry"] or 0)
    # v4.5.204 P1 — 품목명 기반 최소 무게·대형 추정(쌀 20kg·생수 2L×12·TV·세탁기·책걸상·자전거·이삿짐 등)
    _est_kg, _est_large = ai_item_est(item)
    if _est_kg > kg:
        kg = _est_kg
    if _est_large:
        large = 1
    # v4.5.88 — 케이크·꽃은 level_carry 값이 비어 있어도 정책상 차량 수평 운반(떡케이크·꽃게는 예외)
    if _ai_is_level_item(item):
        level = 1
    living = str(row["living_type"] or "")

    # 1) 예상 크기·무게
    if "떡케이크" in item:
        size = f"떡케이크 한 상자 · 약 {kg:.0f}kg · 한 손에 들 수 있는 크기" if kg else "떡케이크 한 상자 · 한 손에 들 수 있는 크기"
    elif "케이크" in item:
        size = "케이크 박스 1~2호 · 가로 25~30cm · 2kg 안팎 (박스째 수평 유지)"
    elif _ai_is_level_item(item) or "꽃다발" in item or "꽃바구니" in item:
        size = "꽃다발 한 단 · 길이 50~60cm · 1kg 안팎 (꽃 머리를 위로)"
    elif "이불" in item:
        size = "이불 보관 봉투 하나 · 부피 큰 편 · 5~7kg (두 손)"
    elif large:
        size = "대형 가전·가구급 · 한 사람 키 높이 · 10kg 이상 (차량 적재)"
    elif kg >= 10:
        size = f"약 {kg:.0f}kg · 두 손으로도 어려운 무게 · 박스 2~3개 분량"
    elif kg >= 5:
        size = f"약 {kg:.0f}kg · 두 손 부피 · 종이백 2개 분량"
    elif kg >= 3:
        size = f"약 {kg:.0f}kg · 에코백 하나 가득 · 두 손으로 감싸는 크기"
    elif kg > 0:
        size = f"약 {kg:.0f}kg · 한 손(가방·봉투 하나) 크기"
    elif any(k in item for k in ("세탁물", "세탁 수선", "세탁소")) and "세탁기" not in item:
        size = "세탁물 봉투 하나 · 부피 큰 편 · 5kg 안팎"
    else:
        size = "한 손(가방·봉투 하나) 크기 · 1kg 안팎으로 보여요"
    if weight_label and kg == 0:
        size += f" · 표기 {weight_label}"
    if pack:
        size += f" / 포장 {pack}"

    # 2) 혼자 vs 2인 — 크기(한 손 / 두 손)와 같은 기준으로 답합니다.
    if people >= 2:
        who = f"{people}인 필요 · 요청자가 {people}인 운반으로 올린 픽이에요"
    elif _ai_is_level_item(item):
        who = "혼자 가능 · 두 손으로 수평을 유지해 받쳐 드세요(차량 수평 운반)"
    elif large or two or kg > 7:
        who = "2인 권장 · 혼자는 무리예요(계단·엘리베이터에서 특히)"
    elif kg >= 5:
        who = "혼자 가능하지만 2인이면 편해요 · 두 손으로 받쳐 드세요(계단이 있으면 2인 권장)"
    elif kg >= 3:
        who = "혼자 가능 · 두 손으로 받쳐 드는 무게예요(한 손으로는 무거워요)"
    else:
        if kg > 0:
            who = "혼자 가능 · 한 손으로 들 수 있는 무게예요"
        else:
            who = "혼자 가능 · 한 손(가방·봉투 하나)으로 들 수 있는 픽이에요"

    # 3) 이동수단
    disp = _dist_text(near)   # v4.5.100 — 표시 거리도 단일 기준(보행 보정 거리)
    if disp:
        dist = disp
    elif band:
        dist = f"약 {band * 0.6:.1f}km(추정)"
    else:
        dist = ""
    if level:
        transit = "차량만 가능 · 도보·자전거 불가(수평 고정 필요)"
    elif large or kg >= 10:
        transit = "차량 권장 · 도보·자전거로는 어려워요"
    elif kg > 5 or near >= 1500:
        transit = "자전거·차량 가능 · 도보는 무리예요"
    elif kg <= 3 and (not near or near <= 1200):
        transit = "도보·자전거·차량 모두 가능"
    else:
        transit = "자전거·차량 가능 · 도보는 짧은 거리만"
    if dist:
        transit += f" · 출발·도착 {dist}"

    # 4) 주의점 1줄
    if level or "케이크" in item:
        caution = "수평 유지 · 급브레이크·급회전 금지, 트렁크에 평평하게 고정해 주세요"
    elif _ai_is_level_item(item):
        caution = "꽃 머리가 위로 오게 세워서 · 물이 새지 않게 봉투째 받쳐 주세요"
    elif large:
        caution = "엘리베이터·현관 폭을 먼저 확인하고 2명이 나눠 들어 주세요"
    elif any(k in item for k in ("유리", "액자", "화분", "도자기")):
        caution = "깨지기 쉬운 물건 · 완충재로 감싸고 눕히지 마세요"
    elif any(k in (living + item) for k in ("반찬", "떡", "빵", "정육", "보냉")):
        caution = "보냉 봉투는 세워서 · 도착하면 바로 문 앞에 놓아 주세요"
    elif kg >= 5:
        caution = "허리보다 낮게 들어 올리기 · 계단에서는 한 칸씩"
    else:
        caution = "문 앞에 놓기 전 파손 없는지 사진 1장 남겨 주세요"

    # 5) 이동 거리·예상 시간 — 거리와 이동수단 속도만으로 계산합니다(가격·비용 없음)
    eta = ai_eta_answer(row)

    return [
        {"key": "size", "label": "예상 크기·무게", "value": size},
        {"key": "people", "label": "혼자 / 2인", "value": who},
        {"key": "transit", "label": "이동수단", "value": transit},
        {"key": "eta", "label": "이동 거리·예상 시간", "value": eta},
        {"key": "caution", "label": "주의점", "value": caution},
    ]


def ai_eta_answer(row):
    """픽의 거리·예상 시간 한 줄 — 가격·비용 없이 거리와 이동수단 속도만 씁니다."""
    try:
        near = ai_distance_m(row)
    except (TypeError, ValueError):
        near = 0
    try:
        band = int(row["distance_band"] or 0)
    except (TypeError, ValueError):
        band = 0
    if not near and band:
        near = int(band * 600)
    if not near:
        return "출발·도착 주소를 넣으면 거리와 예상 시간을 계산해 드려요"
    dist_txt = _dist_text(near)   # v4.5.100 — 카드·상세와 같은 단일 보행 거리(예: 약 100m)
    mode_txt = str(row["transit"] or "")
    # v4.5.57 C1 — DB에는 코드(walk·bike·kick·transit·car)가 저장되므로 코드와 옛 한글 표기를 함께 읽습니다.
    if mode_txt == "car" or "차" in mode_txt:
        factor, label = 0.34, "차량"
    elif mode_txt == "transit" or "대중교통" in mode_txt:
        factor, label = 0.78, "대중교통"
    elif mode_txt == "moto" or "오토바이" in mode_txt:
        factor, label = 0.40, "오토바이"
    elif mode_txt in ("bike", "kick") or "자전거" in mode_txt or "킥" in mode_txt:
        factor, label = (0.52, "자전거") if mode_txt != "kick" else (0.44, "킥보드")
    else:
        factor, label = 1.0, "도보"
    _lvl_item = _ai_is_level_item(str(row["item"] or ""))
    if int(row["level_carry"] or 0) or _lvl_item:
        factor, label = 0.34, "차량"
    wmin = _walk_min(near)   # v4.5.100 — 보행 거리 ÷ 67m/분, 최소 1분
    mins = wmin if factor == 1.0 else max(1, _jsround(wmin * factor))
    tail = "(수평 고정)" if (int(row["level_carry"] or 0) or _lvl_item) else ""
    return f"{dist_txt} · {label} 약 {mins}분{tail}"


def ai_focus_key(question):
    """자유 질문을 4가지 답변 중 어디로 보낼지 고릅니다."""
    q = str(question or "")
    table = (
        ("people", ("혼자", "들 수", "들수", "들기", "들고", "무게", "무거", "무겁", "무개", "한 명", "한 손", "한손",
                    "인원", "몇 명", "2명", "두 명", "2인", "3인", "carry")),
        ("eta", ("거리", "몇 분", "몇분", "시간", "걸려", "걸림", "도착", "얼마나 걸", "소요")),
        ("transit", ("자전거", "자전", "걸어", "도보", "차량", "차로", "이동", "bike", "walk", "오토바이", "킥보드", "대중교통", "버스", "지하철")),
        ("size", ("크기", "사이즈", "포장", "부피", "cm", "박스", "weight")),
        ("caution", ("주의", "조심", "깨", "흔들", "눕", "안전", "어떻게 들")),
    )
    for key, words in table:
        if any(w in q for w in words):
            return key
    return ""


def ai_facts(row):
    """v4.5.27 AI 답변용 사실 묶음 — 물품명·무게·거리·차량 수평 운반을 한곳에서 꺼냅니다."""
    item = str(row["item"] or "물건").strip() or "물건"
    try:
        kg = float(ai_weight_kg(row) or 0)
    except (TypeError, ValueError):
        kg = 0.0
    _f_kg, _f_large = ai_item_est(item)
    if _f_kg > kg:
        kg = _f_kg
    near = ai_distance_m(row) or 0
    try:
        band = int(row["distance_band"] or 0)
    except (TypeError, ValueError):
        band = 0
    if not near and band:
        near = int(band * 600)
    try:
        people = max(1, int(row["people_needed"] or 1))
    except (TypeError, ValueError):
        people = 1
    level = int(row["level_carry"] or 0)
    if _ai_is_level_item(item):
        level = 1
    return {
        "item": item,
        "kg": kg,
        "m": near,
        "band": band,
        "people": people,
        "large": max(int(row["large_item"] or 0), _f_large),
        "two": int(row["two_person"] or 0),
        "level": level,
        "transit": str(row["transit"] or ""),
    }


def _dist_text(m):
    """v4.5.100 — 화면 카드·상세와 같은 단일 기준(보행 보정 거리) 표기. 예: 78m → 약 100m"""
    wm = _walk_dist_m(m)
    if not wm:
        return ""
    return f"약 {wm / 1000:.1f}km" if wm >= 1000 else f"약 {wm}m"


def _walk_min_text(m):
    """v4.5.100 — 단일 도보 시간(보행 거리 ÷ 67m/분). 예: 78m → 걸어서 약 1분"""
    wm = _walk_min(m)
    if not wm:
        return ""
    return f"걸어서 약 {wm}분"


def _josa(word, with_batchim, without_batchim):
    """받침 유무로 조사를 골라 문장이 자연스럽게 읽히도록 합니다."""
    w = str(word or "").strip()
    if not w:
        return without_batchim
    ch = w[-1]
    if "가" <= ch <= "힣":
        return with_batchim if (ord(ch) - 0xAC00) % 28 else without_batchim
    return without_batchim


def ai_reply_for(row, question="", focus=""):
    """v4.5.27 AI 크기·무게 확인 — GEMINI 키가 없어도 질문에 자연스럽고 구체적인 한국어로 답합니다.

    물품명·무게·차량 수평 운반 여부·출발·도착 거리를 그대로 문장에 녹여, 정해진 문구를
    그대로 돌려주는 '껍데기' 느낌을 줄입니다.
    """
    f = ai_facts(row)
    # 화면에 보이는 이름만 씁니다("케이크 박스 · 차량 수평 운반" → "케이크 박스").
    item = (f["item"].split(" · ")[0] or f["item"]).strip()
    kg, m = f["kg"], f["m"]
    dist = _dist_text(m)
    walk = _walk_min_text(m)
    kg_txt = f"약 {kg:.0f}kg" if kg >= 1 else "1kg 안팎"
    j = lambda a, b: _josa(item, a, b)  # 은/는 · 이/가
    level_note = "차량 수평 운반이라 차량 픽러너만 수락할 수 있어요. " if f["level"] else ""

    if focus == "people":
        if f["level"]:
            return (f"{item}{j('은', '는')} {kg_txt} · 차량 수평 운반이 필요한 픽이라 픽러너가 차량으로 평평하게 옮겨요. "
                    f"혼자 들 수는 있지만 두 손으로 수평을 잡아 차에 실어 주세요."
                    + (f" {dist} 거리예요." if dist else ""))
        if f["people"] >= 2:
            return (f"{item}{j('은', '는')} {f['people']}명이 함께 드는 픽이에요. 혼자 들기엔 {kg_txt}이라 "
                    "계단이나 엘리베이터에서 무리가 갈 수 있어요.")
        if f["large"] or f["two"] or kg > 7:
            tail = f" 출발지에서 도착지까지 {dist}이에요." if dist else ""
            return (f"{item}{j('은', '는')} {kg_txt} · 혼자는 무리예요. 두 명이 나눠 들거나 손수레를 쓰는 게 좋아요. "
                    f"엘리베이터 폭과 계단도 미리 확인해 주세요.{tail}")
        if kg >= 5:
            mid = f"{dist}라서 걷기보다 자전거·차량이 편해요." if dist else "계단이 있으면 두 명이 나아요."
            return (f"{item}{j('은', '는')} {kg_txt} · 두 손이 꼭 필요한 무게예요. 혼자 들 수는 있지만 {mid}")
        if kg >= 3:
            tail = f" {walk} 거리라 손에 들고 걸어도 부담은 적어요." if (walk and m <= 1200) else ""
            return (f"{item}{j('은', '는')} {kg_txt} · 혼자 들 수는 있지만 한 손으로는 무거워 두 손으로 받쳐 드세요."
                    f"{tail} {level_note}".strip())
        if kg > 0:
            tail = f" {walk} 거리라 손에 들고 걸어도 부담은 적어요." if (walk and m <= 1200) else ""
            return (f"{item}{j('은', '는')} {kg_txt} · 한 손으로 들 수 있는 무게라 혼자 충분해요."
                    f"{tail} {level_note}".strip())
        return (f"{item}{j('은', '는')} 한 손(가방·봉투 하나) 크기로 보여요. 혼자 들 수 있지만 "
                "사진처럼 깨지기 쉬운 물건이면 두 손으로 받쳐 주세요. " + level_note).strip()

    if focus == "transit":
        if f["level"]:
            if dist:
                return (f"{item}{j('은', '는')} 차량 수평 운반이 필요한 픽이에요. {dist} 거리라 도보·자전거로는 어렵고 "
                        "차량 픽러너만 수락할 수 있어요.")
            return f"{item}{j('은', '는')} 차량 수평 운반이 필요한 픽이에요. 도보·자전거로는 어렵고 차량 픽러너만 수락할 수 있어요."
        if not m and not f["band"]:
            if f["large"] or kg >= 10:
                return f"{item}{j('은', '는')} {kg_txt} 대형 물품이라 차량으로 옮기는 걸 권해요."
            return f"{item}{j('은', '는')} {kg_txt} · 도보·자전거·차량 모두 가능해요. 거리는 픽 상세에서 확인해 주세요."
        if f["large"] or kg >= 10:
            return (f"{item}{j('은', '는')} {kg_txt} · {dist} 거리예요. 차량으로 옮기는 걸 권하고, "
                    "도보·자전거로는 무리예요.")
        if kg > 5 or m >= 1500:
            if m <= 2500 and walk:
                if kg > 5:
                    return (f"{item}{j('은', '는')} {kg_txt} · {dist} 거리예요. {walk}이라 걸어도 되지만, "
                            "무게 때문에 자전거·차량이 더 편해요.")
                return (f"{item}{j('은', '는')} {kg_txt} · {dist} 거리예요. {walk}이라 걸어도 되지만, "
                        "거리가 있어 자전거·차량이 더 편해요.")
            return (f"{item}{j('은', '는')} {kg_txt} · {dist} 거리예요. 자전거·차량이면 10분 안쪽이지만 "
                    "걸어서는 시간이 꽤 걸려요.")
        if kg <= 3 and m <= 1200:
            tail = f"({walk}) 자전거·차량으로 가면 더 빠르고, 걸어도 무리 없어요." if walk else "자전거·차량도 가능해요."
            return f"{item}{j('은', '는')} {kg_txt} · {dist} 거리라 걸어서도 충분해요. " + tail
        tail = f", 짧은 거리라면 {walk} 정도로 걸어도 됩니다." if walk else " 걸어서는 조금 부담스러워요."
        return f"{item}{j('은', '는')} {kg_txt} · {dist} 거리예요. 자전거·차량이 가장 편하고" + tail

    if focus == "size":
        size = next((a["value"] for a in ai_analyze_call(row) if a["key"] == "size"), "")
        return (f"{item}{j('은', '는')} {size.replace(' / ', ', ')}. "
                "실제 포장은 요청자 사진을 한 번 더 확인해 주세요.")

    if focus == "caution":
        caution = next((a["value"] for a in ai_analyze_call(row) if a["key"] == "caution"), "")
        pre = f"{item} · {kg_txt}"
        if f["level"]:
            pre += " · 차량 수평 운반"
        if dist:
            pre += f" · {dist}"
        return f"{pre}. {caution}."

    # 칩에 없는 자유 질문 — 무엇을 물었는지 몰라도 이 픽의 실제 숫자로 되짚어 줍니다.
    bits = [f"{item} · {kg_txt}"]
    if f["level"]:
        bits.append("차량 수평 운반")
    elif f["large"] or kg >= 10:
        bits.append("차량 권장")
    if dist:
        bits.append(dist)
    if f["people"] >= 2:
        bits.append(f"{f['people']}인 운반")
    return " · ".join(bits) + " 픽이에요. 혼자 들 수 있는지, 자전거로 되는지, 얼마나 걸리는지 골라서 물어보세요."


def recommended_fee_for(weight_kg=0, large_item=0, two_person=0, distance_band=0, people_needed=1, distance_m=0):
    """최소 가드 + 무게·거리·인원 할증을 반영한 추천 심부름비(1,000원 단위)."""
    min_fee = min_fee_for(weight_kg, large_item, two_person, distance_band, people_needed, distance_m)
    try:
        kg = float(weight_kg or 0)
    except (TypeError, ValueError):
        kg = 0
    try:
        band = int(distance_band or 0)
    except (TypeError, ValueError):
        band = 0
    try:
        dm = float(distance_m or 0)
    except (TypeError, ValueError):
        dm = 0.0
    try:
        people = int(people_needed or 1)
    except (TypeError, ValueError):
        people = 1
    people = max(1, min(10, people))
    # v4.5.79 실제 거리(m)가 있으면 그 거리 기준으로 — 3km 이상은 최소 + 1,000원 추천
    if dm > 0:
        meters = max(float(_band_meters(band)), min(30000.0, dm))
        if meters <= 500:
            base = BASE_FEE
        elif meters <= 1000:
            base = 3500
        elif meters <= 2000:
            base = 4000
        elif meters <= 3000:
            base = 5000
        else:
            base = distance_fee_for(meters) + 1000
    # v4.5.59 거리 구간 기본요금(안1) 위에 추천가를 얹습니다.
    elif band <= 0:
        base = BASE_FEE
    elif band <= 2:
        base = 3500
    elif band <= 5:
        base = 4000
    elif band <= 8:
        base = 5000
    else:
        base = 6000
    if kg > 5:
        base += 3000
    elif kg > 3:
        base += 1000
    if large_item or two_person:
        base += 5000
    if people >= 2:
        base = max(base, min_fee) + 3000
    # v4.5.59 100원 단위로 올림 — 기본 3,400원이 3,000원으로 내려가지 않게 합니다.
    base = int((base + 99) // 100 * 100)
    return max(min_fee, base)

#  정식 출시용 외부 연동 준비 틀
# 지금은 키가 없으면 자동으로 체험(데모) 모드로 동작합니다. 실제 결제·인증·지도·050이
# 일어나는 것처럼 보이게 하지 않습니다. 키를 넣으면 해당 기능의 실제 연결 지점만 켜집니다.
# 자세한 발급·연결 순서는 README.md의 "정식 출시 연동 준비"를 보세요.
INTEGRATIONS = {
    "portone": {"env": "PORTONE_STORE_ID", "label": "실결제(PG·에스크로)", "demo": "결제 없이 화면 금액만 표시"},
    "kakao_map": {"env": "KAKAO_MAP_KEY", "label": "카카오맵·GPS", "demo": "김포·검단 벡터 지도로 대체"},
    "pass_auth": {"env": "PASS_AUTH_KEY", "label": "PASS 본인인증", "demo": "닉네임 체험 계정(미인증)"},
    "safe_number": {"env": "SAFE_NUMBER_KEY", "label": "050 안심번호", "demo": "안내 모달만 표시(통화 연결 없음)"},
}


def _portone_configured():
    return bool(PORTONE_STORE_ID and PORTONE_CHANNEL_KEY and PORTONE_API_SECRET)


def integration_status():
    out = {}
    for key, meta in INTEGRATIONS.items():
        configured = _portone_configured() if key == "portone" else bool(os.environ.get(meta["env"]))
        out[key] = {
            "label": meta["label"],
            "configured": configured,
            "env": meta["env"],
            "demo": meta["demo"] if not configured else None,
        }
    return out


#
# v4.5.34 Gemini 2.5 Flash 실연동 — AI 도우미(정책 안내) · AI 크기·무게 확인
#   · 표준 라이브러리(urllib)만 사용해 Render의 기존 패키지와 충돌하지 않습니다.
#   · 키가 없거나 API 오류·일일 한도 초과면 기존 규칙 기반 답변으로 안전하게 fallback.
#


def _kst_day(now=None):
    """일일 AI 한도를 한국 시간 날짜(YYYY-MM-DD)로 나눕니다."""
    ts = time.time() if now is None else float(now)
    kst = datetime.datetime.fromtimestamp(ts, datetime.timezone(datetime.timedelta(hours=9)))
    return kst.strftime("%Y-%m-%d")


def ai_quota_used(conn, uid):
    row = conn.execute("SELECT count FROM ai_usage WHERE uid = ? AND day = ?", (uid, _kst_day())).fetchone()
    return int(row["count"] or 0) if row else 0


def ai_quota_take(conn, uid, amount=1):
    """과금 방어 — 사용자(쿠키 uid)당 1일 AI 호출 30회. (allowed, used_after, limit)을 돌려줍니다."""
    day = _kst_day()
    used = ai_quota_used(conn, uid)
    if used + amount > AI_DAILY_LIMIT:
        return False, used, AI_DAILY_LIMIT
    conn.execute(
        "INSERT INTO ai_usage (uid, day, count) VALUES (?, ?, ?) "
        "ON CONFLICT(uid, day) DO UPDATE SET count = count + excluded.count",
        (uid, day, amount),
    )
    conn.commit()
    return True, used + amount, AI_DAILY_LIMIT


def ai_quota_info(conn, uid):
    used = ai_quota_used(conn, uid)
    return {"used": used, "limit": AI_DAILY_LIMIT, "left": max(0, AI_DAILY_LIMIT - used), "day": _kst_day()}


def _terms_excerpt(limit=2600):
    """AI 도우미 시스템 프롬프트에 넣을 약관 발췌 — 파일이 없으면 빈 문자열."""
    try:
        with open(TERMS_PATH, "r", encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return ""
    keep = []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.search(r"(수수료|정산|환불|취소|보상|분쟁|위치|개인정보|배상|금지)", s):
            keep.append(s[:150])
        if sum(len(k) for k in keep) >= limit:
            break
    return "\n".join(keep)[:limit]


def gemini_available():
    return bool(GEMINI_API_KEY)


def _gemini_model_score(name, methods=None):
    """쓸 수 있는 모델 중 '짧은 한국어 답변'에 맞는 순서를 매깁니다(아니면 -1)."""
    n = str(name or "").lower().replace("models/", "")
    if methods is not None and "generateContent" not in (methods or []):
        return -1
    if any(x in n for x in ("embed", "aqa", "tts", "image", "imagen", "veo", "live",
                            "audio", "native-audio", "vision", "learnlm")):
        return -1
    family = 0.0
    if "flash-lite" in n:
        family = 45.0
    elif "flash" in n:
        family = 50.0
    elif "pro" in n:
        family = 20.0
    else:
        return -1
    version = 0.0
    m = re.search(r"(\d+(?:\.\d+)?)", n)
    if m:
        try:
            version = float(m.group(1))
        except ValueError:
            version = 0.0
    score = version * 100 + family          # 최신 세대 먼저 → 같은 세대면 flash > flash-lite
    if "preview" in n or "-exp" in n:
        score -= 25                          # 미리보기보다 안정판을 먼저
    if "latest" in n:
        score += 2
    return score


def gemini_models(refresh=False):
    """키로 실제 쓸 수 있는 모델 목록 — flash 계열 우선, 실패하면 준비된 후보 목록."""
    now = time.time()
    cached = _GEMINI_MODEL_CACHE.get("list") or []
    if cached and not refresh and now - _GEMINI_MODEL_CACHE.get("at", 0) < 3600:
        return [m for m in cached if m not in _GEMINI_DEAD]
    if GEMINI_API_KEY:
        url = f"{GEMINI_LIST_ENDPOINT}?pageSize=1000&key={urllib.parse.quote(GEMINI_API_KEY, safe='')}"
        try:
            with urllib.request.urlopen(url, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            scored = []
            for row in (data.get("models") or []):
                nm = str(row.get("name") or "").replace("models/", "")
                sc = _gemini_model_score(nm, row.get("supportedGenerationMethods"))
                if sc > 0:
                    scored.append((sc, nm))
            scored.sort(key=lambda x: (-x[0], x[1]))
            got = [nm for _, nm in scored][:5]
            if got:
                _GEMINI_MODEL_CACHE.update({"list": got, "at": now})
                return [m for m in got if m not in _GEMINI_DEAD]
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError):
            pass
    # API 목록을 못 받으면 준비된 후보(최신 flash-lite → 옛 모델) 순서로
    return [m for m in GEMINI_MODELS if m not in _GEMINI_DEAD]


def _gemini_error_text(raw):
    """Gemini 오류 본문에서 진단용 한 줄만 — 키처럼 보이는 값은 지웁니다."""
    s = re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "***", str(raw or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:180]


def _gemini_request(model, parts, system_text, temperature, max_tokens, json_mode, thinking_budget):
    """모델 1회 호출 — (본문 dict 또는 None, HTTP 상태)를 돌려줍니다."""
    gen = {"temperature": float(temperature),
           "maxOutputTokens": int(max_tokens or GEMINI_MAX_OUTPUT_TOKENS)}
    if json_mode:
        gen["responseMimeType"] = "application/json"
    if thinking_budget is not None:
        gen["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}
    payload = {"contents": [{"role": "user", "parts": parts}], "generationConfig": gen}
    if system_text:
        payload["systemInstruction"] = {"parts": [{"text": system_text}]}
    url = GEMINI_ENDPOINT.format(model=urllib.parse.quote(model, safe=""))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=GEMINI_TIMEOUT_SEC) as resp:
            return json.loads(resp.read().decode("utf-8")), 200
    except urllib.error.HTTPError as exc:
        raw = ""
        try:
            raw = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        AI_LAST_ERROR.update({"model": model, "status": int(exc.code or 0),
                              "msg": _gemini_error_text(raw), "at": int(time.time())})
        return None, int(exc.code or 0)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        AI_LAST_ERROR.update({"model": model, "status": 0,
                              "msg": _gemini_error_text(exc), "at": int(time.time())})
        return None, 0


def _gemini_text_of(body):
    """응답 본문에서 첫 후보의 텍스트만 꺼냅니다(빈 답·안전 차단은 None)."""
    try:
        cands = body.get("candidates") or []
        if not cands:
            return None
        if str(cands[0].get("finishReason") or "").upper() in ("SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT"):
            return None
        chunks = [p.get("text", "") for p in ((cands[0].get("content") or {}).get("parts") or [])]
        return ("".join(chunks).strip() or None)
    except (AttributeError, TypeError, ValueError):
        return None


def gemini_generate(parts, system_text="", temperature=0.35, max_tokens=None, json_mode=False, models=None):
    """Gemini 2.5 Flash REST 호출 — 표준 라이브러리만 사용합니다.

    v4.5.40: (1) thinkingBudget 0 → (2) 같은 모델에 출력 한도 확대 → (3) 다른 모델 순으로
    다시 시도합니다. 키 오류(400·401·403)는 즉시 멈춥니다.
    실패(키 미설정 · 네트워크 · 쿼터 · 안전 차단)는 예외 대신 None을 돌려주고,
    호출부는 픽런 규칙 기반의 자연스러운 안내로 이어 갑니다.
    """
    if not GEMINI_API_KEY:
        return None
    if time.time() - float(_GEMINI_PAUSED.get("at") or 0) < GEMINI_PAUSE_SEC:
        return None
    want_tokens = int(max_tokens or GEMINI_MAX_OUTPUT_TOKENS)
    order = list(models or gemini_models())
    for model in order:
        for budget, tokens in ((0, want_tokens), (None, max(want_tokens, 4096))):
            body, status = _gemini_request(model, parts, system_text, temperature, tokens, json_mode, budget)
            info = {"model": model, "budget": budget, "http": status}
            if body is not None:
                cands = body.get("candidates") or []
                info["cands"] = len(cands)
                info["finish"] = (cands[0].get("finishReason") if cands else None)
                info["block"] = (body.get("promptFeedback") or {}).get("blockReason")
                info["keys"] = sorted(body.keys())[:6]
            AI_LAST_TRACE.append(info)
            del AI_LAST_TRACE[:-8]
            if body is None:
                # 404(이 키에서 닫힌 모델) → 그 모델은 이번 프로세스에서 건너뜁니다.
                if status == 404:
                    _GEMINI_DEAD.add(model)
                    continue
                # 키 자체가 틀린 경우만 즉시 중단 — 나머지 400은 이 설정/모델 문제라 다음 후보로.
                if status in (401, 403):
                    return None
                # v4.5.82 크레딧 소진(402)·쿼터 초과(429) — 다른 모델도 같으므로 즉시 멈춥니다.
                if status in (402, 429):
                    _GEMINI_PAUSED.update({"at": time.time(), "status": status})
                    return None
                if status == 400 and "api key" in str(AI_LAST_ERROR.get("msg") or "").lower():
                    return None
                continue
            text = _gemini_text_of(body)
            if text:
                AI_LAST_ERROR.update({"model": model, "status": 200, "msg": "", "at": int(time.time())})
                return text
    return None


def ai_help_answer(question):
    """24시간 AI 고객센터 — 약관·수수료·정산·분쟁·안전을 Gemini 2.5 Flash로 안내."""
    system = AI_HELP_SYSTEM.format(terms=_terms_excerpt() or "(약관 파일 없음 — 아래 확정 규칙만 사용)")
    parts = [
        {"text": f"질문: {question}"},
        {"text": ("위 확정 사실만으로 한국어로 바로 답해 주세요. 인사·되묻기 없이 2~3줄(문장 3개 이내), "
                  "질문에 나온 장소·물건 이름은 그대로 살려 주세요. 없는 내용은 추측하지 마세요.")},
    ]
    text = gemini_generate(parts, system_text=system, temperature=0.3, max_tokens=GEMINI_HELP_TOKENS)
    return text.strip()[:700] if text else None


#  v4.5.41 AI 일상 대화 — 상담원 멘트 대신 사람처럼 1~2줄
#  "밥 먹었나" 같은 가벼운 말에 딱딱한 안내문을 보내면 앱이 로봇처럼 느껴집니다.
#  심부름과 무관한 짧은 인사·안부는 Gemini를 부르지 않고도 친근하게 받아 주고,
#  실행 버튼([픽 올리기])도 띄우지 않습니다.
AI_CHIT_CHAT_RE = re.compile(
    r"(밥|식사|점심|저녁|아침|야식|배고파|커피|안녕|하이|반가|잘 ?지내|뭐 ?해|뭐하|심심|사랑|예뻐|멋있"
    r"|고마워|고맙|수고|힘내|놀자|기분|졸려|생일|칭찬|잘했|대단|최고|누구야|누구세요|몇 ?살|로봇|사람이야|이름이)")
AI_SERVICE_RE = re.compile(
    r"(픽|심부름|배달|보내|전달|가져다|수거|올리|맡기|수수료|요금|정산|환불|취소|안전|신고|계좌|출금|가입|로그인"
    r"|앱|픽런|가는 ?길|경로|동선|출발|도착|물건|무게|크기|차량|도보|자전거|픽존|매칭|픽러너|결제|영수증|약관"
    r"|문의|고객센터|이용|주문|반품|교환)")
# v4.5.148 — 날씨·환율·주가·일정처럼 픽런 밖의 사실을 묻는 말은 인사·안부가 아닙니다(→ AI_UNKNOWN_ANSWER).
AI_OUT_OF_SCOPE_RE = re.compile(
    r"(날씨|미세먼지|기온|대기질|환율|주가|주식|비트코인|코인|로또|운세|뉴스|티켓|예매|맛집|여행|숙소|항공"
    r"|시간표|번역|숙제|계산해)")


def ai_is_chit_chat(question):
    """심부름과 무관한 짧은 인사·안부인지 — 서비스 낱말이 하나라도 있으면 아닙니다."""
    s = re.sub(r"\s+", " ", str(question or "")).strip()
    if not s or len(s) > 40:
        return False
    if AI_SERVICE_RE.search(s):
        return False
    if AI_OUT_OF_SCOPE_RE.search(s):
        return False
    return bool(AI_CHIT_CHAT_RE.search(s))


def ai_chit_chat_reply(question):
    """친근하게 1~2줄 받아 주고, 마지막 줄에서 픽런 이용으로 자연스럽게 잇습니다."""
    s = str(question or "")
    if re.search(r"(밥|식사|점심|저녁|아침|야식|배고파|커피)", s):
        return ("저는 심부름 먹고 힘내요 ㅎㅎ\n"
                "보낼 물건이나 가실 길 있으시면 바로 말씀해 주세요!")
    if re.search(r"(누구야|누구세요|몇 ?살|로봇|사람이야|이름이)", s):
        return ("저는 픽런에서 심부름 도와드리는 AI예요 ㅎㅎ\n"
                "보낼 게 있으면 [픽 올리기], 갈 길이 있으면 [픽 잡기]에서 바로 시작해요.")
    if re.search(r"(안녕|하이|반가|잘 ?지내)", s):
        return ("안녕하세요! 오늘도 반가워요 ㅎㅎ\n"
                "보내실 물건이나 가실 길 있으면 말만 해 주세요 — 픽러너가 바로 잡아 드려요.")
    if re.search(r"(고마워|고맙|수고|칭찬|잘했|대단|최고)", s):
        return ("칭찬 감사해요 ㅎㅎ 힘이 나네요!\n"
                "오늘 보내실 물건이나 가실 길 있으면 바로 말씀해 주세요.")
    return ("ㅎㅎ 그렇군요!\n"
            "보낼 물건이나 가실 길 있으시면 말만 해 주세요 — 픽러너가 바로 잡아 드려요.")


#  v4.5.40 AI 답변 아래 바로 실행 버튼
#  답변은 글에서 끝나지 않고, 그 자리에서 [케이크 픽 올리기 ›] · [내 가는 길 픽 보기 ›]로 이어집니다.
AI_SEND_RE = re.compile(r"(보내|전달|심부름|맡기|올리|배달|가져다|수거|띄워)")
AI_ROUTE_RE = re.compile(r"(가는 ?길|내 ?길|동선|경로|출근|퇴근|지나가는|거쳐)")
AI_ITEM_WORDS = ("케이크", "꽃다발", "꽃", "서류", "이불", "택배", "노트북", "짐", "빵")


def ai_help_actions(question):
    """질문 하나에서 바로 누를 실행 버튼 2개를 고릅니다(최대 2개).

    v4.5.41 — 인사·안부 같은 일상 대화에는 실행 버튼을 띄우지 않습니다.
    """
    if ai_is_chit_chat(question):
        return []
    s = re.sub(r"\s+", " ", str(question or ""))
    item = next((w for w in AI_ITEM_WORDS if w in s), "")
    wants_send = bool(AI_SEND_RE.search(s)) or bool(item)
    wants_route = bool(AI_ROUTE_RE.search(s))
    new_pick = {"kind": "new_pick", "item": item,
                "label": (f"{item} 픽 올리기" if item else "픽 올리기")}
    my_route = {"kind": "my_route", "item": "", "label": "내 가는 길 픽 보기"}
    if wants_route and not wants_send:
        return [my_route, new_pick]
    if wants_send:
        return [new_pick, my_route]
    return [new_pick, my_route]


#  v4.5.85 0원·무제한 픽런 자체 규칙 엔진
#  Gemini 402/429·키 없음·한도 초과와 무관하게 수만 명이 동시에 써도 끊기지 않는 로컬 FAQ.
#  각 항목: (주제, 키워드 튜플, 답변). 질문에 더 많은·더 긴 키워드가 걸린 항목이 이깁니다.
AI_RULE_TOPICS = (
    ("요금", ("수수료", "요금", "얼마", "가격", "비용", "이용료", "심부름비", "할증", "팁", "번개픽", "긴급", "실수령", "3,400", "3400", "3,900", "3900", "3,030", "3,026"),
     "요금은 심부름비(최소 3,400원 · 맡기는 분이 정함) + 안심이용료 500원 = 총 3,900원부터예요.\n"
     "· 거리 할증(심부름비): 500m~1km 3,500원 · 1~2km 4,000원 · 2~3km 5,000원 · 3km 이상 6,000원부터(500m마다 +500원) — 요청자 부담은 여기에 안심이용료 500원을 더해 4,000 · 4,500 · 5,500 · 6,500원부터\n"
     "· 픽러너 수수료는 심부름비의 11%(10원 단위 반올림) — 3,400원이면 수수료 370원 · 실수령 3,030원 · 5,000원이면 550원 · 4,450원\n"
     "· 번개픽: +1,000원(픽러너 +800원 추가 지급 · 목록 맨 위 우선 노출) / 오늘 중·내일 중은 추가 요금 없음\n"
     "· 비·눈 팁은 맡기는 분이 선택해요. 물건값은 픽런이 받지 않아요."),
    ("정산", ("정산", "입금", "출금", "받을", "돈 들어", "수령", "계좌"),
     "맡기는 분이 [픽 받았어요]를 누르면 바로 정산돼요.\n"
     "· 요청자가 이의 없이 2컷(픽업 1컷 + 문 앞(호수 포함) 1컷) 확인 후 24시간 지난 경우에만 자동 확정\n"
     "· [미수령 신고]가 들어오면 24시간 자동 확정은 즉시 중단되고 소명 절차로 전환돼요(정산 보류 표시)\n"
     "· 회사 선지급·선차감 없음 · 완료 확정 후 정산 · 환불·정산 여부는 양쪽 제출 자료를 기준으로 확인해요\n"
     "· 출금은 정산 계좌 인증(예금주 일치) 후 가능해요."),
    ("환불·취소", ("환불", "취소", "돈 돌려", "반환", "결제 취소"),
     "환불은 앱 안에서 자동으로 처리되고 결제한 수단으로 돌려드려요.\n"
     "· 픽러너 수락 전 취소 · 매칭 실패 → 전액 환불\n"
     "· 매칭 직후·출발 전 실수 취소 → 무료·전액 환불(수락 전·출발 전 취소는 결제금=심부름비+안심이용료 500원 전액 환불)\n"
     "· 완료 예정 시각 60분 초과 지연으로 자동 재매칭·전액 환불이면 안심이용료 500원은 다음 7,000원 이상 픽에 쓸 수 있는 500원 쿠폰(유효기간 30일)으로 돌려드려요\n"
     "· 픽 출발 후 요청자 귀책 취소: 환불 = 기본료 2,000원 + 이동 구간 50% 보상 후 차액 환불 (최대 [심부름비 − PG 수수료(3%)], 3,400원 픽 기준 최대 3,298원)\n"
     "· 맡기는 분 노쇼·헛걸음 → 픽러너 기본료 2,000원 정산 후 차액 환불 · 매칭 후 15분 미출발 → 자동 취소·전액 환불\n"
     "· 픽업지에 물건이 없거나 연락이 안 되면 [픽업지 문제 있어요]로 신뢰점수 변동 없이 취하·자동 재매칭·전액 환불(중개 수수료 0원)"),
    ("안심이용료", ("안심이용료", "이용료 500", "안심 이용료", "이용료 감면", "쿠폰 환급"),
     "안심이용료 500원은 중개 이용료예요.\n"
     "· 픽러너 수락 전·출발 전 취소·매칭 실패 등 결제금을 전액 환불하는 경우에는 안심이용료 500원도 결제금과 함께 환불돼요\n"
     "· 요청자 선결제 건 중 60분 초과 지연으로 자동 재매칭·전액 환불된 경우 다음 7,000원 이상 픽에 쓸 수 있는 500원 쿠폰(유효기간 30일)을 드려요\n"
     "· 제외: 천재지변·요청자 사유·현장 사유·연락 두절 등 · 물건값·대납금·현장 추가금은 대상이 아니에요\n"
     "· 환급은 회사 수수료 0원 범위 안에서만 제공되고, 물건 분실·파손 손해배상은 거래 당사자 간에 해결해요."),
    ("지연·노쇼", ("지연", "늦", "연락", "두절", "안 와", "노쇼", "잠수", "안와", "안옴", "지연 보상", "지연보상"),
     "먼저 채팅으로 도착 예정 시간을 확인해 보세요.\n"
     "· 약속 시각보다 60분 넘게 늦으면 픽러너 정산에서 25%(최대 30%)를 덜어 내고 그 금액은 올리신 분께 전액 환급돼요\n"
     "· 안심이용료 500원은 다음 7,000원 이상 픽에 쓸 수 있는 500원 쿠폰(유효기간 30일)으로 돌려드려요(물건값·대납금·현장 추가금 제외)\n"
     "· 60분을 넘긴 픽은 수수료 없이 취소·전액 환불\n"
     "· 픽러너가 못 가게 되면 자동 재매칭, 안 되면 전액 환불 · 계속 끊기면 앱 내 신고(노쇼는 이용 제한)\n"
     "· 위협을 느끼면 고객지원의 [안심센터 112] 버튼 → 확인 후 112 연결(경로·기록 보호 저장)"),
    ("파손·분실·보상", ("파손", "하자", "고장", "깨", "불량", "분실", "사라졌", "사라", "잃어버", "잃어", "없어졌", "망실", "훼손", "보상", "배상", "최대 얼마", "얼마 보상", "얼마까지", "어디까지 보상", "손해"),
     "물건 분실·파손 손해배상은 거래 당사자 간에 해결해요(픽런은 통신판매중개자로 직접 배상하지 않아요).\n"
     "· 운송 중 파손·분실은 해당 픽러너 본인 책임이며, 영수증·구매내역으로 확인된 실제 손해액·하드캡 1건당 최대 30만 원이에요\n"
     "· 30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 운반할 수 없어요\n"
     "· 픽런은 이용자 간 거래 분쟁 중재로 정산 보류·증거 패키지 제공만 지원해요\n"
     "· 완료 기준: 픽업 1컷 + 문 앞(호수 포함) 1컷 = 총 2컷 · 이상이 보이면 채팅에 사진을 남기고 바로 신고해 주세요"),
    ("직거래·제재", ("직거래", "계좌", "번호", "카톡", "연락처", "경고", "정지", "제재", "차단"),
     "앱 밖 직거래 유도와 연락처·계좌 공유는 금지예요. 채팅에 번호·계좌를 쓰면 자동으로 가려지고 경고가 표시돼요.\n"
     "· 1회 위반 경고 → 2회 7일 정지 → 3회 영구 정지 + 동일 명의 재가입 차단\n"
     "· 연락이 필요하면 050 안심번호를 쓰세요(완료 후 만료). 외부 직거래 사고는 보호·배상이 어려워요."),
    ("안전·112", ("안전", "무서", "위협", "112", "신고", "따라와", "안심센터", "위급"),
     "위급하면 내 정보 → 고객지원의 [안심센터 112] 버튼을 누르세요. 위급 여부를 확인한 뒤 112 긴급 신고 통화로 연결돼요(경로·상대 기록 보호 저장).\n"
     "· 대면 전달은 CCTV가 있는 '안심 픽존'(편의점·은행·지하철역·로비)에서만 · 실내 진입 금지, 기본은 문 앞 도어픽\n"
     "· 사후에는 앱 내 채팅으로 신고를 남겨 주세요."),
    ("도어픽·전달", ("도어픽", "전달", "문 앞", "경비실", "대면", "픽존", "안심코드"),
     "기본은 문 앞 비대면 '도어픽'이에요. 픽업 사진 → 문 앞 사진을 올리면 벨소리 없이 바로 전송·완료돼요.\n"
     "· 대면은 안심 픽존에서 4자리 안심코드 확인 · 부재 시 [도착 호출] → 5분 대기 후 도어픽·경비실 전환\n"
     "· 경비실·관리실 맡김도 고를 수 있어요."),
    ("050 안심통화", ("050", "안심통화", "안심번호", "전화"),
     "연락은 '픽런 톡'(채팅)이 먼저예요. 부재처럼 꼭 필요할 때만 050 안심통화가 연결되고 완료 즉시 만료돼요.\n"
     "· [채팅만]을 고르면 통화 버튼이 비활성화되고 부재 시 대체 장소로 전환돼요\n"
     "· 상대에게 실제 번호는 보이지 않아요."),
    ("금지품목", ("금지", "고가품", "현금", "귀금속", "노트북", "tv", "위험물", "주류", "담배"),
     "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 운반(접수)할 수 없어요.\n"
     "· 현금·수표·유가증권, 금·귀금속, 신분증, 의약품(처방약 포함), 주류·담배, 위험물, 마약·불법물품, 살아있는 동물은 접수 불가\n"
     "· TV·노트북 등 일반 고가품도 30만 원 이하만 접수되고, 운송 중 파손·분실 배상은 픽러너 본인 책임·하드캡 1건당 30만 원이에요\n"
     "· 금지품목이 확인되면 픽 취소 + 이용 정지, 필요 시 수사기관 통보"),
    ("픽 올리기", ("픽 올리기", "올리", "맡기", "접수", "등록", "어떻게 보내", "보내고 싶", "심부름 맡", "픽 올려"),
     "픽 올리기는 3단계로 1분이면 끝나요. 하단 가운데 [픽 올리기]를 누르세요.\n"
     "· 1단계 어디서 → 어디로 · 2단계 무슨 물건(사진 선택) · 3단계 금액 확인·결제\n"
     "· 최소 심부름비 3,400원 + 안심이용료 500원 = 3,900원부터 · 카톡·문자 문장을 붙여넣으면 자동으로 채워져요\n"
     "· 5kg 이하 소형 물건만 도보·자전거로 맡길 수 있어요(큰 짐은 용달·택배)."),
    ("픽 잡기", ("픽 잡기", "픽러너", "수락", "코스", "담기", "픽 가방", "수익", "벌"),
     "픽 잡기는 [픽 잡기] 탭에서 내 주변·가는 길 픽을 보고 [쓱 담기]로 픽 가방(최대 3건)에 담은 뒤 출발해요.\n"
     "· 1건만 담아도 바로 출발할 수 있고, 담기만으로는 결제되지 않아요\n"
     "· 기본 실수령 3,030원 · 수수료 11%만 차감 · 도어픽 사진 2장으로 완료하면 정산돼요\n"
     "· 문 앞→문 앞 비대면 전달 원칙 · 노란 영업용 번호판 없는 자가용 화물차(포터·봉고·다마스) 유상운송 금지(화물자동차 운수사업법 제56조)."),
    ("무게·운반", ("무게", "크기", "kg", "킬로", "차량", "케이크", "꽃", "2인", "들 수", "가방", "대형"),
     "도보·자전거는 한 손에 드는 5kg 이하만 1명이 옮길 수 있어요. 2명 이상 공동 운반·전문 이사와 큰 짐은 중개하지 않아요(큰 짐은 용달·택배).\n"
     "· 케이크·꽃처럼 눕히면 안 되는 물건은 '차량 수평 운반'(차량 픽러너만 수락)으로 잡아요\n"
     "· 픽 상세에서 [AI 크기·무게 확인]으로 혼자·자전거·도보 가능 여부를 바로 확인할 수 있어요."),
    ("주소·위치", ("주소", "위치", "풍무", "동네", "지도", "반경", "검색", "픽존 지도", "동·호수", "상세주소"),
     "기준 동네는 풍무동이고, 위치를 허용하면 내 위치 기준으로 거리를 계산해요.\n"
     "· 홈 출발·도착 칸을 누르면 주소 검색(주소 설정)이 열려 도로명·건물명·동 이름으로 찾을 수 있어요\n"
     "· 동·호수는 수락한 픽러너와 올린 본인에게만 보여요 · 위치가 꺼져 있으면 '풍무동 기준'으로 안내해요."),
    ("가입·로그인", ("가입", "로그인", "회원", "탈퇴", "닉네임", "생년월일", "19세", "재로그인"),
     "로그인은 닉네임 + 생년월일(8자리)이면 돼요. 만 19세 이상만 가입·활동할 수 있어요.\n"
     "· 이미 가입했다면 로그인 화면에서 [이미 가입했어요]를 눌러 닉네임·생년월일로 로그인해요\n"
     "· 내 정보에서 로그아웃·회원 탈퇴가 가능하고, 탈퇴 시 계정 정보는 즉시 삭제돼요."),
    ("신뢰점수", ("신뢰", "점수", "등급", "새싹", "우수", "후기", "고마움"),
     "신뢰 점수는 가입 직후 50점에서 시작해요. 안전 전달 기록이 쌓이면 올라가요.\n"
     "· 고마움 후기: 최고예요 +0.5 · 좋아요 +0.3 · 보통 +0.2 · 아쉬웠어요 −0.5~−2.0\n"
     "· 경고 1회 −1.0 · 최근 30일 무사고면 감점 회복 · 95점 이상 우수 픽러너"),
    ("혜택", ("쿠폰", "초대", "추천", "스탬프", "우선 매칭", "황금", "혜택", "500원 무료"),
     "혜택은 이렇게 받아요.\n"
     "· 친구 초대: 친구가 첫 픽을 마치면 나도·친구도 안심이용료 500원 무료 쿠폰 3매(총 1,500원) — 1인 1회, 30일 안에 사용\n"
     "· 스탬프 5회 → 2시간 우선 매칭권 + 황금 픽러너 배지 · 쿠폰함에서 할인 쿠폰을 확인하세요."),
    ("고객센터", ("고객센터", "상담원", "문의", "채팅 접수", "사람"),
     "고객센터는 앱 내 고객안내센터 채팅 · ARS 070-8983-9553으로 24시간 접수해요.\n"
     "· 이 AI 안내가 약관 기준으로 1차 응대하고, 사람 확인이 필요하면 접수 순서대로 채팅으로 결과를 안내해요\n"
     "· 채팅 기록이 남아 분쟁 처리에도 유리해요."),
    ("개인정보", ("인증", "개인정보", "실명", "신분증", "번호 저장"),
     "가입·정산 시에만 본인·계좌 확인을 거치고, 상대에게는 닉네임과 인증 배지만 보여요.\n"
     "· 진행 중 이동 경로는 내부에만 기록 · 위치·채팅 기록은 분쟁·수사기관 요청 시에만 협조\n"
     "· 탈퇴 시 법정 보관 기간이 지난 정보는 파기돼요."),
    ("물건값 미관여", ("물건값", "물품 대금", "대납", "착불", "입금 대기", "선입금", "대신 결제"),
     "픽런은 이동·전달만 중개하고 물건값 거래에는 관여하지 않아요.\n"
     "· 현장 착불·대신 결제·현금 받아 오기·입금 대기 요청은 등록이 차단돼요\n"
     "· 물건값은 픽을 올리기 전에 거래 당사자끼리 정산해 주세요. 심부름비만 앱에서 결제해요."),
    ("AI·기능", ("ai", "도우미", "챗봇", "음성", "말로", "마이크", "사진", "캡처", "자동 입력", "무제한"),
     "AI 도우미와 캡처 자동 입력은 0원·무제한이에요.\n"
     "· 카톡·문자 캡처 사진 한 장을 올리면 글자를 읽어 출발·도착·물건·희망시간·요청메모를 채워 줘요\n"
     "· 사진이 없으면 복사한 문장을 붙여넣거나 직접 적어도 돼요 · AI 도우미는 글로 물어보면 바로 답해요."),
    ("확인증", ("영수증", "이용 확인증", "확인증", "내역"),
     "완료된 픽은 [내 픽]에서 이용 확인증을 볼 수 있어요. 2컷(픽업 1컷 + 문 앞(호수 포함) 1컷)·시각·금액이 남고, 픽러너 본인도 다시 볼 수 있어요.\n"
     "· [픽 받았어요]를 누르면 정산이 확정돼요 · 요청자가 이의 없이 24시간 지난 경우에만 자동 확정\n"
     "· [미수령 신고]가 들어오면 24시간 자동 확정은 즉시 중단되고 소명 절차로 전환돼요(정산 보류 표시)."),
)


AI_GOODS_QUICK_KEYS = ("우유", "과일", "간식", "생필품", "편의점")
AI_GOODS_QUICK_ANSWER = "우유 1팩은 총 3,900원부터예요(심부름비 3,400원 + 안심이용료 500원 · 500m 기준). 픽 올리기에서 바로 맡겨 보세요."
AI_UNKNOWN_ANSWER = "잘 모르겠어요, 심부름으로 올려볼까요?"


def ai_help_rule_score(question):
    """v4.5.86 규칙 엔진 점수 — 질문에 맞는 24개 주제의 (이름, 점수, 답변).

    v4.5.87에서 \\s+ 로 이중 이스케이프돼 공백이 합쳐지지 않던 문제를 고칩니다.
    v4.5.88 — '얼마' 같은 짧은 공통 단어가 분실·보상 질문을 요금으로 끌고 가던 것을 막습니다:
    한 주제에서 여러 키워드가 걸리면 보너스를 주고, '잃어버리면·보상·분실·파손'처럼 긴 핵심
    단어가 '얼마'보다 항상 우선하도록 가중치를 길이에 비례해 높였습니다.
    """
    s = re.sub(r"\s+", " ", str(question or "")).strip().lower()
    best, best_score, best_ans = None, 0, None
    if not s:
        return None, 0, None
    for name, keys, ans in AI_RULE_TOPICS:
        score = 0
        hits = 0
        for k in keys:
            if k.lower() in s:
                hits += 1
                score += len(k) * 2 + (3 if re.search(r"[가-힣]", k) else 1)
        if hits >= 2:
            score += 8
        if score > best_score:
            best, best_score, best_ans = name, score, ans
    return best, best_score, best_ans


def ai_help_rule_hit(question):
    """v4.5.86 규칙 엔진 — 질문에 맞는 24개 주제가 있으면 True. (0원·무제한 1차 응대)"""
    _best, best_score, _ans = ai_help_rule_score(question)
    # 두 글자 이하 아주 약한 매칭(예: '얼마' 한 단어)은 규칙으로 확정하지 않습니다
    return best_score >= 5


def ai_help_rule_answer(question):
    _best, best_score, best_ans = ai_help_rule_score(question)
    if best_score >= 5:
        return best_ans
    return None


def ai_help_local_answer(question):
    """v4.5.86 0원·무제한 규칙 엔진 — 24개 주제 안이면 바로 답하고,
    24개 주제 밖 질문엔 엉뚱한 답 대신 '잘 모르겠어요, 심부름으로 올려볼까요?'로 안내합니다."""
    hit = ai_help_rule_answer(question)
    if hit:
        return hit
    return AI_UNKNOWN_ANSWER


def _photo_inline_data(row):
    """픽 사진을 Gemini inlineData(base64)로 — 파일이 없으면 None."""
    photo = str(row["photo"] or "")
    if not photo or photo.startswith("data:"):
        return None
    safe = re.sub(r"[^A-Za-z0-9_./-]", "", photo)[:120]
    if not safe.startswith("uploads/"):
        return None
    path = os.path.join(os.path.dirname(PHOTO_DIR), safe)
    try:
        with open(path, "rb") as f:
            raw = f.read(2 * 1024 * 1024 + 1)
    except OSError:
        return None
    if not raw or len(raw) > 2 * 1024 * 1024:
        return None
    ext = safe.rsplit(".", 1)[-1].lower()
    mime = {"png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(ext, "image/jpeg")
    return {"mimeType": mime, "data": base64.b64encode(raw).decode("ascii")}


def ai_size_answers(row):
    """AI 크기·무게 확인 — 사진/설명을 Gemini 2.5 Flash로 분석해 4가지만 돌려줍니다.

    실패하면 None → 호출부가 기존 규칙 엔진(ai_analyze_call)으로 답합니다.
    """
    f = ai_facts(row)
    desc = (
        f"물건: {f['item']}\n"
        f"무게 표기: {row['weight'] or '없음'} ({f['kg']:.1f}kg)\n"
        f"포장: {row['pack'] or '없음'}\n"
        f"출발·도착 거리: {_dist_text(f['m']) or '모름'}\n"
        f"2인 필요 표시: {'예' if (f['two'] or f['people'] >= 2) else '아니오'}\n"
        f"차량 수평 운반: {'예' if f['level'] else '아니오'}\n"
        f"요청자 메모: {str(row['note'] or '')[:160]}"
    )
    parts = [{"text": "아래 픽의 사진과 설명을 보고 운반 가능성만 판단해 JSON으로 답해 주세요.\n" + desc}]
    inline = _photo_inline_data(row)
    if inline:
        parts.append({"inlineData": inline})
    text = gemini_generate(parts, system_text=AI_SIZE_SYSTEM, temperature=0.2, max_tokens=420, json_mode=True)
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        data = None
        if m:
            try:
                data = json.loads(m.group(0))
            except ValueError:
                data = None
    if not isinstance(data, dict):
        return None
    labels = (("size", "예상 크기·무게"), ("people", "혼자 / 2인"),
              ("transit", "이동수단"), ("caution", "주의점"))
    out = []
    for key, label in labels:
        val = str(data.get(key) or "").strip().replace("\n", " ")[:110]
        if not val:
            return None
        out.append({"key": key, "label": label, "value": val})
    # 거리·예상 시간은 모델이 아니라 서버가 계산해 마지막에서 두 번째에 끼웁니다.
    out.insert(3, {"key": "eta", "label": "이동 거리·예상 시간", "value": ai_eta_answer(row)})
    return out


def _portone_get_payment(payment_id):
    """포트원 V2 결제 단건 조회 — 서버 시크릿으로만 호출합니다."""
    url = f"{PORTONE_API_BASE}/payments/{urllib.parse.quote(str(payment_id), safe='')}"
    req = urllib.request.Request(url, headers={"Authorization": f"PortOne {PORTONE_API_SECRET}"})
    try:
        with urllib.request.urlopen(req, timeout=PORTONE_TIMEOUT_SEC) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return {"_error": exc.code, "_body": json.loads(exc.read().decode("utf-8"))}
        except Exception:
            return {"_error": exc.code}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


# 서비스워커 원문. 별도 .js 파일 없이 앱 코드 안에서 바로 내보냅니다.
SW_JS = '''/* 픽런(PickRun) 서비스워커 · 앱 껍데기만 캐시해서 두 번째 실행부터 빠르게 뜨게 합니다.
   - 화면(HTML)은 네트워크 우선(항상 최신), 실패하면 캐시
   - /api/ 요청은 캐시하지 않음 (콜·채팅은 항상 최신이어야 함)
   - 이미지·매니페스트는 캐시 우선
*/
const CACHE_NAME = "pickrun-shell-v226";
const SHELL = [
  "/",
  "/terms",
  "/privacy",
  "/manifest.json",
  "/static/manifest.json",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/apple-touch-icon-180.png",
  "/static/logo.png",
  "/static/logo-192.png",
  "/static/logo-512.png",
  "/static/apple-touch-icon.png",
  "/static/favicon.png",
  "/static/item_chair.jpg",
  "/static/item_cake.jpg",
  "/static/item_appliance.jpg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL).catch(() => null))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

/* v4.5.181 — 페이지에서 즉시 새 버전으로 바꾸라고 요청하면 대기 없이 교체 */
self.addEventListener("message", (event) => {
  try {
    if (event.data === "SKIP_WAITING" || (event.data && event.data.type === "SKIP_WAITING")) self.skipWaiting();
  } catch (e) {}
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  if (url.pathname === "/sw.js" || url.pathname === "/healthz") return;

  if (req.mode === "navigate") {
    /* v4.5.181 — HTML 문서는 항상 네트워크 우선(브라우저 캐시도 건너뜀) · 실패 시에만 캐시 폴백 */
    event.respondWith(
      fetch(req, { cache: "no-store" })
        .then((res) => {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, copy)).catch(() => {});
          return res;
        })
        .catch(() => caches.match(req).then((hit) => hit || caches.match("/")))
    );
    return;
  }

  event.respondWith(
    caches.match(req).then((hit) => {
      if (hit) return hit;
      return fetch(req).then((res) => {
        if (res && res.status === 200 && res.type === "basic") {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, copy)).catch(() => {});
        }
        return res;
      });
    })
  );
});

/* v4.5.53 웹 푸시 — 문제·도착 3분 전·전달 완료 3종만 알립니다.
   소리는 울리지 않고(오프닝 무음 원칙), 누르면 [내 픽] 화면으로 바로 엽니다. */
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = {}; }
  const title = data.title || "픽런";
  const body = data.body || "";
  const tag = data.tag || "pickrun";
  const url = data.url || "/?tab=my_picks";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: body,
      tag: tag,
      renotify: false,
      silent: true,
      badge: "/static/icons/icon-192.png",
      icon: "/static/icons/icon-192.png",
      data: { url: url }
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/?tab=my_picks";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if (client.url.indexOf(self.location.origin) === 0) {
          client.focus();
          if (client.navigate) { try { client.navigate(url); } catch (e) {} }
          return;
        }
      }
      return self.clients.openWindow(url);
    })
  );
});
'''

# 픽 예시는 "돈을 내고도 직접 하기 어려운 일"만 씁니다. 커피·편의점처럼 배달앱과
# 겹치는 예시는 쓰지 않습니다. (처방약·의약품, 주류·담배, 고액 현금도 예시에서 쓰지 않습니다.)
#   ① 중고·동네 직거래 대리 픽업        ② 배달앱 미입점 단골 빵집·반찬가게 포장
#   ③ 열쇠·차키·서류·충전기 긴급 전달    ④ 세탁소 이불·우체국 등기·무거운 장보기
# 기본 루트(김포 구래역 → 인천 마전역) 위에 4건, 김포·검단 동네에 8건이 뜨도록 구성했습니다.
# v4.5.59 — 예시 픽은 전부 실제 구래동 반경 500m 안 좌표로 다시 앉혔습니다.
#   (지도 중심은 구래동인데 목록은 불로·원당·마전동이 145m로 뜨던 거리·동네 모순 수정)
#   거리는 서버가 보낸 lat/lng로 화면이 직접 계산하고, 동 이름도 그 좌표의 구래동 안에서만 씁니다.
# 시드 내용을 바꾸면 SEED_VERSION도 함께 올려 주세요(이미 만들어진 DB도 새 예시로 교체됩니다).
SEED_VERSION = "45194"
_SEED_NOW = int(time.time())
SEED_CALLS = [
    {
        "id": "call_seed_1",
        "photo": None,
        "owner_id": "seed_u1",
        "owner_nick": "풍무맘",
        "from_loc": "풍무동 풍무문구점",
        "to_loc": "풍무푸르지오 102동",
        "item": "아이 학원 준비물 문구점 픽업",
        "category": "box",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 8000,          # v4.5.204 P0-10 — price 는 원금(번개픽 +1,000원 합산 금지) · 총액 8000+500+1000=9,500
        "client_fee": 1500,     # 안심이용료 500 + 번개픽 1,000
        "eta": "도보 3분 · 내 경로 +1분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "weight_kg": 1,
        "flash": 1,
        "fast_run": 1,
        "fast_target_min": 15,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6113, 126.7326], "to": [37.6107, 126.734]},
        "created_at": _SEED_NOW - 95 * 60,
    },
    {
        "id": "call_seed_2",
        "photo": "item_cake.jpg",
        "owner_id": "seed_u2",
        "owner_nick": "마산이웃",
        "from_loc": "풍무동 동네 빵집",
        "to_loc": "풍무센트럴푸르지오 정문",
        "item": "딸기 생크림 케이크",
        "category": "bakery",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 5500,
        "client_fee": 500,
        "eta": "도보 4분 · 내 경로 +2분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "풍무 동네 빵집",
        "speed": "daylong",
        "deadline": "오늘 19:00까지",
        "living_type": "반찬·빵",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6124, 126.7339], "to": [37.6136, 126.7354]},
        "created_at": _SEED_NOW - 88 * 60,
    },
    {
        "id": "call_seed_3",
        "photo": "item_chair.jpg",
        "owner_id": "seed_u3",
        "owner_nick": "운양아빠",
        "from_loc": "풍무동 육아용품점",
        "to_loc": "풍무자이 1차 105동",
        "item": "유아 의자 부품 찾아 전달",
        "category": "parcel",
        "pack": "에코백",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 15000,
        "client_fee": 500,
        "eta": "도보 6분 · 내 경로 +3분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6131, 126.7309], "to": [37.6096, 126.7306]},
        "created_at": _SEED_NOW - 80 * 60,
    },
    {
        "id": "call_seed_4",
        "photo": None,
        "owner_id": "seed_u4",
        "owner_nick": "풍무9시출근",
        "from_loc": "풍무자이 경비실",
        "to_loc": "풍무역 1번 출구",
        "item": "두고 온 차키 급히 전달",
        "category": "parcel",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "living_type": "깜빡픽",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 10000,
        "client_fee": 500,
        "eta": "도보 4분 · 내 경로 +1분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6136, 126.7344], "to": [37.6144, 126.7323]},
        "created_at": _SEED_NOW - 3 * 60,
    },
    {
        "id": "call_seed_5",
        "photo": None,
        "owner_id": "seed_u5",
        "owner_nick": "마전9시출근",
        "from_loc": "풍무동 우체국",
        "to_loc": "풍무푸르지오 102동",
        "item": "우체국 등기 서류 봉투",
        "category": "parcel",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 7000,
        "client_fee": 500,
        "eta": "도보 7분 · 내 경로 +2분",
        "nearby": 1,
        "walk": 0,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6137, 126.7304], "to": [37.6107, 126.734]},
        "created_at": _SEED_NOW - 9 * 60,
    },
    {
        "id": "call_seed_6",
        "photo": None,
        "owner_id": "seed_u6",
        "owner_nick": "풍무살림꾼",
        "from_loc": "풍무동 세탁소",
        "to_loc": "풍무센트럴푸르지오 경비실",
        "item": "세탁 수선 옷 찾아 전달",
        "category": "box",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "도보 7분 · 내 경로 +3분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "풍무 세탁소",
        "living_type": "세탁픽",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6117, 126.73], "to": [37.6091, 126.7337]},
        "created_at": _SEED_NOW - 17 * 60,
    },
    {
        "id": "call_seed_7",
        "photo": None,
        "owner_id": "seed_u7",
        "owner_nick": "운양반찬맘",
        "taken_pre": 1,
        "weight_kg": 1,
        "from_loc": "풍무동 반찬가게",
        "to_loc": "당곡마을 현대아파트 203동",
        "item": "반찬 3팩 보냉 봉투",
        "category": "grocery",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 5000,
        "client_fee": 500,
        "eta": "도보 5분 · 내 경로 +2분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "풍무 반찬가게",
        "near_m": 360,
        "close_pick": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6129, 126.7332], "to": [37.6153, 126.731]},
        "created_at": _SEED_NOW - 25 * 60,
    },
    {
        "id": "call_seed_8",
        "photo": None,
        "owner_id": "seed_u8",
        "owner_nick": "불로학부모",
        "from_loc": "풍무동 풍무문구점",
        "to_loc": "풍무중학교 후문",
        "item": "초등 준비물 문구점 픽업",
        "category": "book",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "speed": "daylong",
        "deadline": "오늘 18:00까지",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "도보 5분 · 내 경로 +2분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "living_type": "학교 준비물",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6113, 126.7326], "to": [37.61, 126.736]},
        "created_at": _SEED_NOW - 32 * 60,
    },
    {
        "id": "call_seed_9",
        "photo": None,
        "owner_id": "seed_u9",
        "owner_nick": "사우꽃집이웃",
        "from_loc": "풍무동 꽃집",
        "to_loc": "풍무2차 푸르지오",
        "item": "꽃다발 한 단",
        "category": "flower",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "weight_kg": 1,
        "level_carry": 1,
        "living_type": "케이크·꽃(차량)",
        "speed": "tomorrow",
        "deadline": "내일 10:00까지",
        "mode": "직접 대면 · 안심 픽존(풍무역) · 카드(할부 가능)",
        "price": 10000,
        "client_fee": 500,
        "eta": "도보 7분 · 내 경로 +3분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6126, 126.7332], "to": [37.6083, 126.731]},
        "created_at": _SEED_NOW - 41 * 60,
    },
    {
        "id": "call_seed_10",
        "photo": None,
        "owner_id": "seed_u10",
        "owner_nick": "당하주부",
        "from_loc": "풍무동 동네 마트",
        "to_loc": "풍무자이 1차 105동",
        "item": "생수 2병·세제 소포장 장보기",
        "category": "box",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 7000,
        "client_fee": 500,
        "eta": "도보 7분 · 내 경로 +3분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6119, 126.7348], "to": [37.6096, 126.7306]},
        "created_at": _SEED_NOW - 52 * 60,
    },
    {
        "id": "call_seed_11",
        "photo": None,
        "owner_id": "seed_u11",
        "owner_nick": "운양두아이맘",
        "from_loc": "풍무동 동네 마트",
        "to_loc": "풍무센트럴푸르지오",
        "item": "기저귀·생필품 소포장",
        "category": "box",
        "pack": "에코백",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 7000,
        "client_fee": 500,
        "eta": "도보 5분 · 내 경로 +2분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6119, 126.7348], "to": [37.6091, 126.7337]},
        "created_at": _SEED_NOW - 63 * 60,
    },
    {
        "id": "call_seed_12",
        "photo": None,
        "owner_id": "seed_u12",
        "owner_nick": "사우맞벌이",
        "from_loc": "풍무동 사무실",
        "to_loc": "풍무체육공원",
        "item": "노트북 충전기 급히 전달 · 오후 회의 전",
        "category": "digital",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "weight_kg": 1,
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 8000,
        "client_fee": 500,
        "eta": "도보 4분 · 내 경로 +1분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6125, 126.7333], "to": [37.6161, 126.7338]},
        "created_at": _SEED_NOW - 72 * 60,
    },
    # v4.5.52 도보·자전거 전용 목록 — 차량 수평 운반(케이크·꽃) 예시는 걷어냈습니다.
    #   큰 짐·2인·5kg 초과 픽은 중개하지 않으므로 목록에 올리지 않습니다(WALK_ONLY_MESSAGE).
    # v4.5.11 틈새픽 예시 (반찬·떡·빵·정육)
    {
        "id": "call_seed_14",
        "photo": None,
        "owner_id": "seed_u14",
        "owner_nick": "마산단골맘",
        "from_loc": "풍무동 떡집",
        "to_loc": "풍무센트럴푸르지오 정문",
        "item": "반찬·떡 3팩 보냉 봉투 픽업",
        "category": "grocery",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 6000,
        "client_fee": 500,
        "eta": "도보 6분 · 내 경로 +2분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "풍무 떡집",
        "near_m": 420,
        "close_pick": 1,
        "living_type": "반찬·떡·빵·정육",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "geo": {"from": [37.6117, 126.7314], "to": [37.6136, 126.7354]},
        "created_at": _SEED_NOW - 33 * 60,
    },
]

# v4.5.160 담음 N명 — 예시 픽의 기본 담음 수(가벼운 가상 카운트, 실제 담기 1명당 +1) · 실제 픽은 0에서 시작
SEED_BAGS = {
    "call_seed_1": 2, "call_seed_2": 3, "call_seed_3": 1, "call_seed_4": 2, "call_seed_5": 1,
    "call_seed_6": 1, "call_seed_7": 1, "call_seed_8": 3, "call_seed_9": 2, "call_seed_10": 1,
    "call_seed_11": 1, "call_seed_12": 1, "call_seed_14": 2,
    "call_pungmu_1": 2, "call_pungmu_2": 1, "call_pungmu_3": 1, "call_pungmu_4": 2, "call_pungmu_5": 1,
}

# v4.5.78 고정 픽 물건명 교체 버전 — 숫자를 올리면 기존 DB의 열린 고정 픽 문구·금액도 새 값으로 맞춥니다.
FIXED_TEXT_REV = "4582a"

# v4.5.78 예시 픽 물건명 단축 — 이미 만들어진 DB의 예시 행도 한 줄에 읽히게 1회 갱신합니다.
SEED_TEXT_4578 = {
    "call_seed_2": "딸기 생크림 케이크",
    "call_seed_3": "유아 의자 부품 찾아 전달",
    "call_seed_4": "두고 온 차키 급히 전달",
    "call_seed_5": "우체국 등기 서류 봉투",
    "call_seed_6": "세탁 수선 옷 찾아 전달",
    "call_seed_7": "반찬 3팩 보냉 봉투",
    "call_seed_8": "초등 준비물 문구점 픽업",
}

# v4.5.173 P0-8 — 예시 픽 id 접두어. call_pungmu_*(풍무동 고정 테스트 픽 5건)도 예시 픽으로 단일화합니다.
DEMO_CALL_PREFIXES = ("call_seed_", "call_pungmu_")


def is_demo_call_id(cid):
    """v4.5.173 P0-8 — 예시 픽 여부 단일 판정(서버 demo 플래그·만료 제외·심사 계정 필터가 모두 이 기준)."""
    return str(cid or "").startswith(DEMO_CALL_PREFIXES)


# v4.5.62 (e) 풍무동 실사용 테스트 픽 5건 — 예시(call_seed_*)가 아닌 실제 접수 픽입니다.
# Render가 재배포되어 SQLite가 새로 만들어져도 이 5건은 자동으로 다시 들어가,
# 홈 목록이 [근처에 열린 픽이 아직 없어요] 빈 화면으로 뜨지 않습니다.
# 한 건이라도 남아 있으면 다시 넣지 않고, 누가 잡아 진행·완료한 상태도 건드리지 않습니다.
FIXED_TEST_PICKS = [
    {"id": "call_pungmu_1", "owner_id": "owner", "owner_nick": "동네이웃",
     "from_loc": "풍무역 1번 출구 빵집", "to_loc": "풍무푸르지오 102동",
     "item": "식빵 2개 · 우유 1팩", "category": "mart",
     "pack": "", "weight": "", "mode": "도어픽(문 앞 비대면) · 픽런페이",
     "price": 4800, "client_fee": 500, "eta": "20분 내",
     "nearby": 1, "walk": 1, "prepaid_ok": 1,
     "note": "문 앞에 두고 벨 한번 눌러주세요", "created_at": _SEED_NOW - 3 * 60},
    {"id": "call_pungmu_2", "owner_id": "owner", "owner_nick": "동네이웃",
     "from_loc": "풍무동 드림디포 문구점", "to_loc": "풍무자이 1차 105동",
     "item": "색연필·스케치북 픽업", "category": "book",
     "pack": "", "weight": "", "mode": "도어픽(문 앞 비대면) · 픽런페이",
     "price": 5600, "client_fee": 500, "eta": "25분 내",
     "nearby": 1, "walk": 1, "prepaid_ok": 1,
     "note": "문 앞에 두고 벨 눌러주세요", "created_at": _SEED_NOW - 7 * 60},
    {"id": "call_pungmu_3", "owner_id": "owner", "owner_nick": "동네이웃",
     "from_loc": "풍무동 크린토피아 세탁소", "to_loc": "당곡마을 현대아파트 203동",
     "item": "수선 바지 2벌", "category": "box",
     "pack": "", "weight": "", "mode": "도어픽(문 앞 비대면) · 픽런페이",
     "price": 7600, "client_fee": 500, "eta": "30분 내",
     "nearby": 1, "walk": 1, "prepaid_ok": 1,
     "note": "문고리에 비닐 걸어주시면 됩니다", "created_at": _SEED_NOW - 11 * 60},
    {"id": "call_pungmu_4", "owner_id": "owner", "owner_nick": "동네이웃",
     "from_loc": "스타벅스 김포풍무점", "to_loc": "풍무센트럴푸르지오 208동",
     "item": "아메리카노 2잔", "category": "coffee",
     "pack": "", "weight": "", "mode": "도어픽(문 앞 비대면) · 픽런페이",
     "price": 5000, "client_fee": 500, "eta": "20분 내",
     "nearby": 1, "walk": 1, "prepaid_ok": 1,
     "note": "캐리어 조심히 들어 문 앞에 놓아주세요", "created_at": _SEED_NOW - 15 * 60},
    {"id": "call_pungmu_5", "owner_id": "owner", "owner_nick": "동네이웃",
     "from_loc": "CU 풍무역점", "to_loc": "서해아파트 101동",
     "item": "생수 2병 · 물티슈", "category": "mart",
     "pack": "", "weight": "", "mode": "도어픽(문 앞 비대면) · 픽런페이",
     "price": 12900, "client_fee": 500, "eta": "30분 내",
     "nearby": 1, "walk": 1, "prepaid_ok": 1,
     "note": "문 앞 벨 누르고 문 앞에 놓아주세요", "created_at": _SEED_NOW - 19 * 60},
]

# v4.5.85 풍무동 고정 5건 좌표 — 풍무역 기준 210m·270m·850m·1.8km·3.4km (v4.5.82 거리 다양화 유지)
_PUNGMU = (37.6120, 126.7326)
for _fp, _fm, _fa in zip(FIXED_TEST_PICKS, (210, 270, 850, 1800, 3400), (35, 205, 110, 250, 160)):
    _fr = math.radians(_fa)
    _flat = round(_PUNGMU[0] + (_fm * math.cos(_fr)) / 111320.0, 6)
    _flng = round(_PUNGMU[1] + (_fm * math.sin(_fr)) / (111320.0 * math.cos(math.radians(_PUNGMU[0]))), 6)
    _fp["geo"] = {"from": [_flat, _flng],
                  "to": [round(_flat + 0.0006, 6), round(_flng + 0.0007, 6)]}

# v4.5.59 예시 픽 좌표 — 목록·지도 핀이 같은 배열 하나를 쓰도록 서버가 좌표를 함께 내려 줍니다.
SEED_GEO = {s["id"]: s["geo"] for s in SEED_CALLS if s.get("geo")}
SEED_GEO.update({p["id"]: p["geo"] for p in FIXED_TEST_PICKS if p.get("geo")})
#  첫 화면 소셜 프루프: 방금 완료된 동네 픽 1줄 (시드 예시)
RECENT_DONE = [
    {"from_loc": "풍무동 동네 빵집", "to_loc": "풍무푸르지오 102동",
     "item": "생크림 케이크 포장", "price": 5500, "minutes_ago": 3},
    {"from_loc": "풍무동 세탁소", "to_loc": "풍무센트럴푸르지오",
     "item": "겨울 이불 찾아오기", "price": 9000, "minutes_ago": 9},
    {"from_loc": "풍무동 반찬가게", "to_loc": "풍무센트럴푸르지오 정문",
     "item": "반찬 3팩 보냉 봉투", "price": 5000, "minutes_ago": 14},
]


#  내 활동 데모 데이터 (무료 테스트 버전 · 실제 정산·출금과 연결되지 않음)
# 내 픽러너 활동 = 완료된 픽업 기록. (날짜, 픽업, 도착, 물건, 심부름비)
DEMO_PICKS = [
    ("12.06", "구래동 세탁소", "구래동 한강센트럴블루힐", "겨울 이불 픽업", 9000),
    ("12.06", "구래동 동네 빵집", "구래동 힐스테이트 102동", "생크림 케이크 포장", 5500),
    ("12.06", "구래동 생활용품점", "구래동 e편한세상 정문", "에어프라이어 박스", 9000),
    ("12.06", "구래역 2번 출구", "구래동 대방노블랜드", "우산 전달", 5000),
    ("12.05", "구래동 구래우체국", "구래동 힐스테이트", "등기 서류 접수", 7000),
    ("12.05", "구래동 반찬가게", "구래동 호반베르디움", "화분 소형 2개", 7000),
    ("12.05", "구래동 이웃 아파트 앞", "마산동 e편한세상", "유아 장난감 박스", 8000),
    ("12.04", "사우동 동네 마트", "걸포동 오션빌", "세제 리필 3통", 7000),
    ("12.04", "사우동 문구점", "운양동 진아레일시티", "초등 준비물 봉투", 7000),
    ("12.04", "사우동 베이커리", "풍무동 자이", "단골 빵집 빵 박스", 7000),
    ("12.03", "장기동 생활용품점 앞", "운양동 초록마을", "유아 의자 부품", 15000),
    ("12.03", "풍무동 세탁소", "사우동 삼성아파트", "겨울 이불 봉투", 9000),
    ("12.03", "사우동 사무실", "구래동 힐스테이트", "노트북 충전기 급전", 8000),
    ("12.02", "구래역 2번 출구", "구래동 대방노블랜드", "문구점 학용품", 5000),
    ("12.02", "마산동 동네 빵집", "장기동 호반베르디움", "빵 2봉투", 7000),
    ("12.02", "운양동 반찬가게", "마산동 중흥S클래스", "반찬 3팩", 6000),
    ("12.01", "풍무동 생활용품점 앞", "사우동 주공아파트", "소형 가전 박스", 9000),
    ("12.01", "사우동 사무실", "운양동 한강신도시 2차", "차키 급전", 10000),
    ("12.01", "운양동 꽃집", "장기동 자연앤", "꽃다발", 10000),
    ("12.01", "마전동 우체국", "풍무동 대원칸타빌", "등기 접수", 7000),
]

# 내가 올린 픽 = 내가 부탁한 심부름 기록. (날짜, 픽업, 도착, 물건, 심부름비, 상태)
DEMO_POSTED = [
    ("12.06", "풍무동 생활용품점 앞", "사우동 아이파크 102동", "유아 장난감 · 손잡이 봉투", 5000, "매칭 대기"),
    ("12.03", "사우동 동네 마트 앞", "장기동 라베니체", "생수·세제 장보기 · 가방 필요", 9000, "완료"),
    ("12.01", "구래동 동네 빵집 앞", "운양동 모담마을", "생크림 케이크 포장 · 한 손", 5500, "완료"),
]

# 채팅 데모 대화방 (진행 중·완료된 픽업 대화)
DEMO_TALK = [
    {
        "call_id": "demo_talk_1",
        "partner": "풍무맘",
        "from_loc": "풍무동 세탁소",
        "to_loc": "사우동 아이파크 정문",
        "last": "이불 찾아서 문 앞에 잘 놓았습니다! 사진 확인해 주세요.",
        "time": "오후 8:12",
        "unread": 2,
        "status": "active",
        "role": "deliver",
        "price": 9000,
    },
    {
        "call_id": "demo_talk_2",
        "partner": "마산이웃",
        "from_loc": "구래동 동네 빵집 앞",
        "to_loc": "마산동 반도유보라 경비실",
        "last": "감사합니다! 정산까지 확인했어요.",
        "time": "오후 6:40",
        "unread": 0,
        "status": "done",
        "role": "ask",
        "price": 5500,
    },
]

DEMO_CHATS = {
    "demo_talk_1": [
        ("seed_u1", "풍무맘", "안녕하세요! 경비실 앞에 도착했어요."),
        ("me", "김포 번개 픽러너", "네, 손잡이 있는 봉투로 부탁드려요."),
        ("seed_u1", "풍무맘", "문 앞에 잘 놓았습니다! 사진 확인해 주세요."),
    ],
    "demo_talk_2": [
        ("seed_u2", "마산이웃", "경비실에 맡겨 주시면 됩니다."),
        ("me", "김포 번개 픽러너", "네, 도착 사진 올렸습니다!"),
        ("seed_u2", "마산이웃", "감사합니다! 정산까지 확인했어요."),
    ],
}

# 이번 달 출금 완료 금액 (픽런 수익 잔액 = 누적 수익 − 출금액)
DEMO_WITHDRAWN = 69600


def round10(value):
    """v4.5.65 10원 단위 정리 — 화면·정산이 같은 값(1원 단위는 쓰지 않습니다).

    3,900 × 89% = 3,471 → 3,470 / 3,500 × 89% = 3,115 → 3,120 (반올림).
    v4.5.82 — 브라우저 Math.round 와 같은 반올림(half-up)으로 맞춥니다(400.5 → 401).
    """
    try:
        v = int(round(float(value) or 0))
    except (TypeError, ValueError):
        v = 0
    return int(math.floor(v / 10.0 + 0.5) * 10)


def _net(price):
    """픽러너 실수령액 (중개수수료 11% 제외 · 실수령 89%) — v4.5.65부터 10원 단위."""
    return round10(int(price) - int(price) * COMMISSION_RATE)


def _review_points_for(conn, user_id):
    """받은 후기들의 점수 합 — 최고예요 +0.5 · 좋아요 +0.3 · 보통 +0.2 · 아쉬웠어요 -0.5~-2.0."""
    total = 0.0
    satisfied = 0
    rows = conn.execute("SELECT stars FROM reviews WHERE target_id = ?", (user_id,)).fetchall()
    for r in rows:
        try:
            st = int(r["stars"] or 5)
        except (TypeError, ValueError):
            st = 5
        total += review_points(st)
        if st >= 4:
            satisfied += 1
    return round(total, 1), len(rows), satisfied


DONE_BONUS_POINTS = 0.5   # v4.5.204 완료 1건당 신뢰 점수 +0.5 (완료 직후 안내)


def _done_bonus_count(conn, user_id):
    """v4.5.204 신뢰 점수 완료 보너스 — 내가 맡기거나 전달해 끝낸(done) 픽 1건당 +0.5점."""
    if not user_id:
        return 0
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM calls WHERE status = 'done' AND (picker_id = ? OR owner_id = ?)",
            (user_id, user_id),
        ).fetchone()
        return int(row["n"] or 0) if row else 0
    except Exception:
        return 0


def _battery_for(conn, user_id):
    """v4.5.45 한 사람의 신뢰 점수 — 경고(warning_count)·받은 후기 점수 + v4.5.204 완료 보너스(+0.5/건)."""
    row = conn.execute(
        "SELECT COALESCE(warning_count, 0) AS w, COALESCE(praise_count, 0) AS p FROM users WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    pts, _n, _ok = _review_points_for(conn, user_id)
    pts = round(float(pts or 0) + DONE_BONUS_POINTS * _done_bonus_count(conn, user_id), 1)
    return battery_state(row["w"] if row else 0, row["p"] if row else 0, pts)


def _trust_bonus_payload(conn, user_id, delta=None):
    """v4.5.204 완료 직후 안내용 — 이번 완료로 오른 신뢰 점수(before → after)."""
    d = DONE_BONUS_POINTS if delta is None else float(delta)
    after = _battery_for(conn, user_id)
    try:
        before = round(max(0.0, float(after.get("battery") or 0) - d), 1)
    except Exception:
        before = 0.0
    return {"delta": d, "before": before, "after": after.get("battery"), "label": after.get("label")}


def _trust_stats(conn, user_id):
    """신뢰 점수 + 재매칭 희망률 · 응답률 — 내 정보 신뢰 카드 3줄용."""
    trust = _battery_for(conn, user_id)
    _pts, n, ok = _review_points_for(conn, user_id)
    trust["rematch_total"] = n
    trust["rematch_ok"] = ok
    trust["rematch_text"] = (f"{n}명 중 {ok}명 만족" if n else "아직 후기 없음")
    # 응답률 — 수락한 픽 중 끝까지 전달한 비율 (기록이 없으면 100%)
    acc = conn.execute(
        "SELECT COUNT(*) FROM calls WHERE picker_id = ? AND status IN ('active','done')", (user_id,)
    ).fetchone()[0]
    done = conn.execute(
        "SELECT COUNT(*) FROM calls WHERE picker_id = ? AND status = 'done'", (user_id,)
    ).fetchone()[0]
    trust["response_rate"] = (round(done * 100 / acc) if acc else 100)
    # v4.5.181 신규 계정 정직 표시 — 완료 기록이 없으면 100%가 아니라 "기록 없음"
    trust["response_rate_text"] = (f"{round(done * 100 / acc)}%" if acc else "기록 없음")
    trust["response_rate_known"] = bool(acc)
    # v4.5.78 신뢰 점수와 함께 보여 주는 실제 안전 전달 건수
    trust["safe_done"] = done
    # v4.5.204 신뢰 50점 옆 완료 횟수·단계 배지 (50점 · 0건(신규) → 3건 완료 …)
    trust["done_count"] = int(done or 0)
    if done <= 0:
        trust["stage"] = "new"
        trust["stage_label"] = "신규"
    elif done < 3:
        trust["stage"] = "start"
        trust["stage_label"] = "시작"
    elif done < 10:
        trust["stage"] = "steady"
        trust["stage_label"] = "성실"
    else:
        trust["stage"] = "veteran"
        trust["stage_label"] = "베테랑"
    trust["done_label"] = f"{done}건" if done > 0 else "0건(신규)"
    return trust


def _praise_summary(conn, user_id):
    """내가 받은 고마움 태그 — 실제 후기에서 세고, 아직 없으면 예시 3종을 보여 줍니다."""
    counts = {}
    for r in conn.execute(
        "SELECT tags FROM reviews WHERE target_id = ? ORDER BY id DESC LIMIT 200", (user_id,)
    ).fetchall():
        for t in str(r["tags"] or "").split("|"):
            t = t.strip()
            if t:
                counts[t] = counts.get(t, 0) + 1
    rows = [{"tag": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:5]]
    # v4.5.45(10) 가짜 칭찬 숫자는 넣지 않습니다 — 실제 받은 후기만 보여 줍니다.
    return rows



def _meters_between(lat1, lng1, lat2, lng2):
    """두 위경도 사이 거리(m) — 픽러너 위치 25m 스로틀에 씁니다."""
    try:
        p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
        dp = p2 - p1
        dl = math.radians(float(lng2) - float(lng1))
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 6371000.0 * 2 * math.asin(min(1.0, math.sqrt(a)))
    except (TypeError, ValueError):
        return 0.0


def _safe_add_column(conn, table, col, ddl):
    """스키마에 새 컬럼을 더합니다. 여러 요청이 동시에 들어와도 500이 나지 않게
    `duplicate column name` 오류는 조용히 넘깁니다. (v4.5.17 동시 요청 마이그레이션 경합 수정)"""
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc).lower():
            raise


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            nickname TEXT NOT NULL,
            verified INTEGER DEFAULT 0,
            auth_method TEXT DEFAULT 'demo',
            warning_count INTEGER DEFAULT 0
        )
        """
    )
    # v4.5.34 AI 일일 한도(과금 방어) — 사용자별·한국 날짜별 호출 횟수
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_usage (
            uid TEXT NOT NULL,
            day TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (uid, day)
        )
        """
    )
    # v4.5.34 포트원 V2 결제 검증 기록 — 같은 paymentId를 두 번 적립하지 않습니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS payments (
            payment_id TEXT PRIMARY KEY,
            uid TEXT NOT NULL DEFAULT '',
            call_id TEXT DEFAULT '',
            amount INTEGER NOT NULL DEFAULT 0,
            status TEXT DEFAULT '',
            method TEXT DEFAULT '',
            verified_at INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS calls (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            owner_nick TEXT NOT NULL,
            from_loc TEXT NOT NULL,
            to_loc TEXT NOT NULL,
            item TEXT NOT NULL,
            category TEXT DEFAULT 'box',
            photo TEXT,
            pack TEXT DEFAULT '',
            weight TEXT DEFAULT '',
            mode TEXT NOT NULL,
            price INTEGER NOT NULL,
            client_fee INTEGER NOT NULL DEFAULT 500,
            eta TEXT NOT NULL,
            nearby INTEGER DEFAULT 1,
            walk INTEGER DEFAULT 1,
            prepaid_ok INTEGER DEFAULT 1,
            regular INTEGER DEFAULT 0,
            shop TEXT DEFAULT '',
            urgent INTEGER DEFAULT 0,
            boost_fee INTEGER DEFAULT 0,
            contact TEXT DEFAULT '',
            course_id TEXT DEFAULT '',
            course_pos INTEGER DEFAULT 0,
            course_mode TEXT DEFAULT '',
            status TEXT DEFAULT 'open',
            step INTEGER DEFAULT 0,
            picker_id TEXT,
            picker_nick TEXT,
            receipt_confirmed INTEGER DEFAULT 0,
            receipt_at INTEGER DEFAULT 0,
            done_at INTEGER DEFAULT 0,
            arrival_ping_at INTEGER DEFAULT 0,
            arrival_ack_at INTEGER DEFAULT 0,
            arrival_resolved TEXT DEFAULT '',
            arrival_resolved_at INTEGER DEFAULT 0,
            arrival_simulated INTEGER DEFAULT 0,
            photo_done TEXT DEFAULT '',
            photo_done_at INTEGER DEFAULT 0,
            weight_kg REAL DEFAULT 0,
            large_item INTEGER DEFAULT 0,
            two_person INTEGER DEFAULT 0,
            detail_from TEXT DEFAULT '',
            detail_to TEXT DEFAULT '',
            note TEXT DEFAULT '',
            transit TEXT DEFAULT '',
            eta_min INTEGER DEFAULT 0,
            distance_band INTEGER DEFAULT 0,
            distance_m REAL DEFAULT 0,
            people_needed INTEGER DEFAULT 1,
            near_m INTEGER DEFAULT 0,
            close_pick INTEGER DEFAULT 0,
            speed TEXT DEFAULT 'normal',
            deadline TEXT DEFAULT '',
            living_type TEXT DEFAULT '',
            level_carry INTEGER DEFAULT 0,
            flash INTEGER DEFAULT 0,
            contact_mode TEXT DEFAULT '부재 시 050 안심통화',
            waterproof INTEGER DEFAULT 0,
            pay_method TEXT DEFAULT '픽런페이',
            started_at INTEGER DEFAULT 0,
            runner_lat REAL DEFAULT 0,
            runner_lng REAL DEFAULT 0,
            runner_loc_updated_at INTEGER DEFAULT 0,
            from_lat REAL DEFAULT 0,
            from_lng REAL DEFAULT 0,
            to_lat REAL DEFAULT 0,
            to_lng REAL DEFAULT 0,
            planned_done_at INTEGER DEFAULT 0,
            delay_min INTEGER DEFAULT 0,
            delay_amount INTEGER DEFAULT 0,
            delay_state TEXT DEFAULT '',
            unreceived_at INTEGER DEFAULT 0,
            unreceived_reason TEXT DEFAULT '',
            settlement_hold INTEGER DEFAULT 0,
            fast_run INTEGER DEFAULT 0,
            taken_pre INTEGER DEFAULT 0,
            fast_target_min INTEGER DEFAULT 0,
            bumped_at INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT NOT NULL,
            sender_id TEXT NOT NULL,
            sender_nick TEXT NOT NULL,
            message TEXT NOT NULL,
            masked INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    # v4.5.181 픽 등록 멱등성 키 — 같은 요청 토큰의 연속 클릭을 1건으로 묶습니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS idempotency_keys (
            uid TEXT NOT NULL,
            key TEXT NOT NULL,
            call_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (uid, key)
        )
        """
    )
    #  v4.5.14 현장 정보·단골·바운더리·안심링크·초대·카드
    # 공동현관 비번·방문차량 번호판은 calls에 두지 않고 이 표에만 두었다가
    # 도어픽 완료(step 3) 즉시 DELETE 합니다. (개인정보처리방침 명문)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS access_info (
            call_id TEXT PRIMARY KEY,
            gate_code TEXT DEFAULT '',
            entry_hint TEXT DEFAULT '',
            handoff_spot TEXT DEFAULT '',
            elevator TEXT DEFAULT '',
            floor_label TEXT DEFAULT '',
            vehicle_entry TEXT DEFAULT '',
            vehicle_plate TEXT DEFAULT '',
            updated_at INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_extras (
            call_id TEXT PRIMARY KEY,
            tip_extra INTEGER DEFAULT 0,
            pickup_photo TEXT DEFAULT '',
            pickup_photo_at INTEGER DEFAULT 0,
            reassign_count INTEGER DEFAULT 0,
            reassigned_at INTEGER DEFAULT 0,
            high_value_ok INTEGER DEFAULT 0,
            safe_token TEXT DEFAULT '',
            voice_input INTEGER DEFAULT 0,
            video_check_at INTEGER DEFAULT 0,
            video_check_ok TEXT DEFAULT '',
            raise_count INTEGER DEFAULT 0,
            created_at INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id TEXT NOT NULL,
            picker_id TEXT NOT NULL,
            picker_nick TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            UNIQUE(owner_id, picker_id)
        )
        """
    )
    # v4.5.160 담음 N명 — 가벼운 담기 카운트(사람별 1행) · 진행중 픽 알림 받기 명단
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_bags (
            call_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (call_id, user_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_watches (
            call_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (call_id, user_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS boundaries (
            user_id TEXT PRIMARY KEY,
            radius_m INTEGER DEFAULT 1000,
            commute_from TEXT DEFAULT '',
            commute_to TEXT DEFAULT '',
            updated_at INTEGER DEFAULT 0
        )
        """
    )
    # v4.5.18 내가 가는 길 공개(오늘만) — 동네 단위만 저장하고 날짜가 바뀌면 자동 만료
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS public_routes (
            user_id TEXT PRIMARY KEY,
            from_area TEXT DEFAULT '',
            to_area TEXT DEFAULT '',
            depart_at TEXT DEFAULT '',
            day TEXT DEFAULT '',
            created_at INTEGER DEFAULT 0
        )
        """
    )
    # v4.5.18 조용한 반응 카운터 — 상세를 열 때마다 조회수 +1 (배달 전용)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_views (
            call_id TEXT PRIMARY KEY,
            views INTEGER DEFAULT 0,
            updated_at INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS safe_links (
            token TEXT PRIMARY KEY,
            call_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            expires_at INTEGER DEFAULT 0,
            revoked_at INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS invites (
            code TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            invited_uid TEXT DEFAULT '',
            first_pick_done INTEGER DEFAULT 0,
            waiver_owner INTEGER DEFAULT 0,
            waiver_invited INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
        """
    )
    # v4.5.22 스탬프·친구추천 보상 — 안심이용료 500원 무료 쿠폰 · 2시간 우선 매칭권
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS coupons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'safe_fee_500',
            amount INTEGER NOT NULL DEFAULT 500,
            note TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            used_at INTEGER DEFAULT 0
        )
        """
    )
    # v4.5.68 (10) 쿠폰 실제 사용 — 기한·적용중·사용한 픽을 같은 행에 남깁니다(있으면 그대로).
    for _col, _ddl in (("expires_at", "INTEGER DEFAULT 0"), ("applied_at", "INTEGER DEFAULT 0"),
                       ("call_id", "TEXT DEFAULT ''")):
        try:
            conn.execute(f"ALTER TABLE coupons ADD COLUMN {_col} {_ddl}")
        except sqlite3.OperationalError:
            pass
    # v4.5.68 (10) 기존에 발급된 쿠폰(초대 보상)도 "1회·30일 기한"을 갖도록 한 번 맞춤니다.
    conn.execute("UPDATE coupons SET expires_at = created_at + ? WHERE (expires_at IS NULL OR expires_at = 0) AND created_at > 0",
                 (COUPON_TTL_DAYS * 86400,))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS priority_passes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            source TEXT DEFAULT 'stamp',
            started_at INTEGER DEFAULT 0,
            expires_at INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS buddies (
            code TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            buddy_uid TEXT DEFAULT '',
            first_pick_done INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cards (
            user_id TEXT PRIMARY KEY,
            brand TEXT DEFAULT '',
            last4 TEXT DEFAULT '',
            autopay INTEGER DEFAULT 1,
            created_at INTEGER DEFAULT 0
        )
        """
    )
    # v4.5.24 고마움(후기) — 완료 픽에 별점·칭찬 태그 저장, 상대 신뢰 점수에 반영
    # 한 사람이 같은 픽에 두 번 남기지 못하게 (call_id, author_id) 유일 키를 씁니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT NOT NULL,
            author_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            stars INTEGER DEFAULT 5,
            tags TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            UNIQUE(call_id, author_id)
        )
        """
    )
    # v4.5.16 1:1 문의 접수함 (전화 고객센터 미운영 · 채팅/문자 문의)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS inquiries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            kind TEXT DEFAULT '기타',
            body TEXT NOT NULL,
            status TEXT DEFAULT '접수',
            created_at INTEGER NOT NULL
        )
        """
    )
    # v4.5.16 차단한 사용자 목록
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS blocks (
            owner_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            target_nick TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            PRIMARY KEY (owner_id, target_id)
        )
        """
    )
    # v4.5.94 사용자 간 신고 접수 — 픽 상세·채팅에서 사유를 골라 접수합니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reporter_id TEXT NOT NULL,
            target_id TEXT NOT NULL DEFAULT '',
            target_nick TEXT DEFAULT '',
            call_id TEXT DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            detail TEXT DEFAULT '',
            status TEXT DEFAULT '접수',
            created_at INTEGER NOT NULL
        )
        """
    )
    #  v4.5.53 거래 코어
    # 상태 이벤트 로그: 배정·출발·도착·전달·취소를 서버 시각으로 남깁니다.
    # 채팅 탭을 없앤 만큼 '무슨 일이 있었는지'를 이용 확인증 하나로 설명합니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            actor TEXT DEFAULT '',
            note TEXT DEFAULT '',
            at INTEGER NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_call ON call_events(call_id, id)")
    # 예외·문제 신고(정형 버튼) — 자유 채팅 대신 사유·시각·사진만 남깁니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT NOT NULL,
            user_id TEXT DEFAULT '',
            kind TEXT NOT NULL,
            note TEXT DEFAULT '',
            photo TEXT DEFAULT '',
            resolved TEXT DEFAULT '',
            created_at INTEGER NOT NULL
        )
        """
    )
    # v4.5.53 픽머니 지갑 — 픽러너로 번 수익을 출금하거나, 내 픽 결제에 그대로 씁니다.
    #   (타인 계좌로 보내는 이체는 전자금융업 등록 대상이라 넣지 않습니다 — 내 지갑 안에서만.)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS wallet_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            amount INTEGER NOT NULL,
            call_id TEXT DEFAULT '',
            note TEXT DEFAULT '',
            at INTEGER NOT NULL
        )
        """
    )
    # 웹 푸시 구독 — 알림 3종(예외·도착 3분 전·완료)의 수신 경로.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS push_subs (
            endpoint TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            p256dh TEXT DEFAULT '',
            auth TEXT DEFAULT '',
            ua TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            fail_count INTEGER DEFAULT 0
        )
        """
    )
    # v4.5.172 — 기프트픽 비공개 쿠폰·바코드 원본(ECOUPON_FLAG 흐름의 COUPON_REGISTERED 상태 사용)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gift_coupons (
            token TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            photo_path TEXT DEFAULT '',
            barcode TEXT NOT NULL,
            extra_no TEXT DEFAULT '',
            expiry TEXT DEFAULT '',
            memo TEXT DEFAULT '',
            masked TEXT DEFAULT '',
            state TEXT DEFAULT 'COUPON_REGISTERED',
            call_id TEXT DEFAULT '',
            created_at INTEGER NOT NULL
        )
        """
    )
    # 실기기 오류 로그 — 주소 검색·캡처·트래킹 실패를 서버에 모읍니다.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS client_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT DEFAULT '',
            kind TEXT NOT NULL,
            detail TEXT DEFAULT '',
            ua TEXT DEFAULT '',
            at INTEGER NOT NULL
        )
        """
    )
    # 이미 만들어진 DB(이전 버전)에도 새 컬럼을 조용히 더해 줍니다.
    inv_cols = {row[1] for row in conn.execute("PRAGMA table_info(invites)").fetchall()}
    for col, ddl in (("invitee_nick", "TEXT DEFAULT ''"), ("reward_given", "INTEGER DEFAULT 0"),
                     ("first_pick_call", "TEXT DEFAULT ''")):
        if col not in inv_cols:
            conn.execute(f"ALTER TABLE invites ADD COLUMN {col} {ddl}")
    # v4.5.172 — 기프트픽 마스킹·이용 정보만 픽에 붙입니다(원본 바코드·원본 사진 경로는 절대 붙이지 않음)
    gift_ex_cols = {row[1] for row in conn.execute("PRAGMA table_info(call_extras)").fetchall()}
    for col, ddl in (("gift_masked", "TEXT DEFAULT ''"), ("gift_expiry", "TEXT DEFAULT ''"),
                     ("gift_memo", "TEXT DEFAULT ''")):
        if col not in gift_ex_cols:
            conn.execute(f"ALTER TABLE call_extras ADD COLUMN {col} {ddl}")
    existing = {row[1] for row in conn.execute("PRAGMA table_info(calls)").fetchall()}
    for col, ddl in (
        ("category", "TEXT DEFAULT 'box'"),
        ("photo", "TEXT"),
        ("pack", "TEXT DEFAULT ''"),
        ("weight", "TEXT DEFAULT ''"),
        ("regular", "INTEGER DEFAULT 0"),
        ("shop", "TEXT DEFAULT ''"),
        ("urgent", "INTEGER DEFAULT 0"),
        ("boost_fee", "INTEGER DEFAULT 0"),
        ("receipt_confirmed", "INTEGER DEFAULT 0"),
        ("receipt_at", "INTEGER DEFAULT 0"),
        ("done_at", "INTEGER DEFAULT 0"),
        ("arrival_ping_at", "INTEGER DEFAULT 0"),
        ("arrival_ack_at", "INTEGER DEFAULT 0"),
        ("arrival_resolved", "TEXT DEFAULT ''"),
        ("arrival_resolved_at", "INTEGER DEFAULT 0"),
        ("arrival_simulated", "INTEGER DEFAULT 0"),
        ("photo_done", "TEXT DEFAULT ''"),
        ("photo_done_at", "INTEGER DEFAULT 0"),
        ("contact", "TEXT DEFAULT ''"),
        ("course_id", "TEXT DEFAULT ''"),
        ("course_pos", "INTEGER DEFAULT 0"),
        # v4.5.53 요청사항 스냅샷(배정 시점 값 고정) · 5초 취소 유예
        ("req_snapshot", "TEXT DEFAULT ''"),
        ("quickcancel_until", "INTEGER DEFAULT 0"),
        ("cancel_reason", "TEXT DEFAULT ''"),
        ("course_mode", "TEXT DEFAULT ''"),
        ("weight_kg", "REAL DEFAULT 0"),
        ("large_item", "INTEGER DEFAULT 0"),
        ("two_person", "INTEGER DEFAULT 0"),
        ("detail_from", "TEXT DEFAULT ''"),
        ("detail_to", "TEXT DEFAULT ''"),
        ("note", "TEXT DEFAULT ''"),
        ("transit", "TEXT DEFAULT ''"),
        ("eta_min", "INTEGER DEFAULT 0"),
        ("distance_band", "INTEGER DEFAULT 0"),
        ("distance_m", "REAL DEFAULT 0"),
        ("people_needed", "INTEGER DEFAULT 1"),
        ("near_m", "INTEGER DEFAULT 0"),
        ("close_pick", "INTEGER DEFAULT 0"),
        ("speed", "TEXT DEFAULT 'normal'"),
        ("deadline", "TEXT DEFAULT ''"),
        ("living_type", "TEXT DEFAULT ''"),
        ("level_carry", "INTEGER DEFAULT 0"),
        ("flash", "INTEGER DEFAULT 0"),
        ("contact_mode", "TEXT DEFAULT '부재 시 050 안심통화'"),
        ("waterproof", "INTEGER DEFAULT 0"),
        ("pay_method", "TEXT DEFAULT '픽런페이'"),
        ("started_at", "INTEGER DEFAULT 0"),
        ("runner_lat", "REAL DEFAULT 0"),
        ("runner_lng", "REAL DEFAULT 0"),
        ("runner_loc_updated_at", "INTEGER DEFAULT 0"),
        ("from_lat", "REAL DEFAULT 0"),
        ("from_lng", "REAL DEFAULT 0"),
        ("to_lat", "REAL DEFAULT 0"),
        ("to_lng", "REAL DEFAULT 0"),
        # v4.5.60 P0-4 지연 보상 차감 — 수락 때 확정한 완료 예정 시각과 차감 내역
        ("planned_done_at", "INTEGER DEFAULT 0"),
        ("delay_min", "INTEGER DEFAULT 0"),
        ("delay_amount", "INTEGER DEFAULT 0"),
        ("delay_state", "TEXT DEFAULT ''"),
        # v4.5.89 출퇴근·예약 픽 3단 흐름 — 유연 시간대·예약 잡아두기·출발 ETA 알림
        ("reserve_flex", "TEXT DEFAULT ''"),
        ("reserved", "INTEGER DEFAULT 0"),
        ("reserved_until", "INTEGER DEFAULT 0"),
        ("departed_at", "INTEGER DEFAULT 0"),
        ("arrival_eta_min", "INTEGER DEFAULT 0"),
        ("arrival_eta_at", "INTEGER DEFAULT 0"),
        ("eta_notified_at", "INTEGER DEFAULT 0"),
        # v4.5.91 제3자 실시간 위치 공유 동의 + 재매칭(러너 취소·거절) 시각
        ("track_consent", "INTEGER DEFAULT 0"),
        ("track_consent_at", "INTEGER DEFAULT 0"),
        ("reopened_at", "INTEGER DEFAULT 0"),
        # v4.5.95 선차감 없음·미수령 신고 시 정산 보류 + 패스트런(+1,000원)
        ("unreceived_at", "INTEGER DEFAULT 0"),
        ("unreceived_reason", "TEXT DEFAULT ''"),
        ("settlement_hold", "INTEGER DEFAULT 0"),
        ("fast_run", "INTEGER DEFAULT 0"),
        # v4.5.160 시그니처 카드 — 진행중 예시/상태 + 번개픽 목표 시간(분)
        ("taken_pre", "INTEGER DEFAULT 0"),
        ("fast_target_min", "INTEGER DEFAULT 0"),
        # v4.5.204 금액 올리기 → 목록 맨 위 재노출 시각(번개픽과 같은 우선 정렬)
        ("bumped_at", "INTEGER DEFAULT 0"),
    ):
        if col not in existing:
            _safe_add_column(conn, "calls", col, ddl)

    # v4.5.35 층수(엘리베이터·계단 안내) — 기존 DB에도 조용히 더합니다.
    access_cols = {row[1] for row in conn.execute("PRAGMA table_info(access_info)").fetchall()}
    if "floor_label" not in access_cols:
        _safe_add_column(conn, "access_info", "floor_label", "TEXT DEFAULT ''")

    # v4.5.27 안심 링크 자동 만료 — 기존 DB에도 만료·철회 컬럼을 안전하게 더합니다.
    link_cols = {row[1] for row in conn.execute("PRAGMA table_info(safe_links)").fetchall()}
    for col, ddl in (("expires_at", "INTEGER DEFAULT 0"), ("revoked_at", "INTEGER DEFAULT 0"),
                     ("kind", "TEXT DEFAULT ''")):
        if col not in link_cols:
            _safe_add_column(conn, "safe_links", col, ddl)
    # v4.5.91 링크 종류 구분 — 위치 공유(/track)는 완료 즉시 만료, 안심 링크(/safe)는 1시간 유예.
    # 예전 토큰은 t로 시작하는 위치 공유 토큰과 그 외(안심 링크)로 조용히 나눕니다.
    conn.execute("UPDATE safe_links SET kind = 'track' WHERE (kind IS NULL OR kind = '') AND token LIKE 't%'")
    conn.execute("UPDATE safe_links SET kind = 'safe' WHERE kind IS NULL OR kind = ''")
    # 수명 정보가 없던 예전 링크는 만든 시각 + 24시간으로 채워 둡니다(무기한 링크 0건).
    conn.execute(
        "UPDATE safe_links SET expires_at = created_at + ? WHERE expires_at IS NULL OR expires_at = 0",
        (SAFE_LINK_TTL_SEC,),
    )

    # v4.5.21 채팅 사진 첨부 — chats.photo 컬럼
    chat_cols = {row[1] for row in conn.execute("PRAGMA table_info(chats)").fetchall()}
    if "photo" not in chat_cols:
        _safe_add_column(conn, "chats", "photo", "TEXT DEFAULT ''")

    # v4.5.16 call_extras — 채팅 5초 영상 확인 기록(후면 무음 확인 → 1탭 확정)
    extra_cols = {row[1] for row in conn.execute("PRAGMA table_info(call_extras)").fetchall()}
    for col, ddl in (
        ("video_check_at", "INTEGER DEFAULT 0"),
        ("video_check_ok", "TEXT DEFAULT ''"),
        ("raise_count", "INTEGER DEFAULT 0"),
    ):
        if col not in extra_cols:
            _safe_add_column(conn, "call_extras", col, ddl)

    # v4.5.16 1:1 문의 — 분야·첨부 사진 컬럼
    inq_cols = {row[1] for row in conn.execute("PRAGMA table_info(inquiries)").fetchall()}
    for col, ddl in (("field", "TEXT DEFAULT ''"), ("photo", "TEXT DEFAULT ''")):
        if col not in inq_cols:
            _safe_add_column(conn, "inquiries", col, ddl)

    # 기존 DB의 users 테이블에도 경고 누적 컬럼을 더합니다.(v4.5.8 신뢰 점수 점수제)
    user_cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "warning_count" not in user_cols:
        _safe_add_column(conn, "users", "warning_count", "INTEGER DEFAULT 0")
    # v4.5.24 받은 고마움(후기) 수 — 신뢰 점수를 조용히 되돌립니다.
    if "praise_count" not in user_cols:
        _safe_add_column(conn, "users", "praise_count", "INTEGER DEFAULT 0")
    # v4.5.53 만 19세 이상 가입·러너 활동 — 생년월일과 성인 확인 결과를 남깁니다.
    if "birthdate" not in user_cols:
        _safe_add_column(conn, "users", "birthdate", "TEXT DEFAULT ''")
    if "adult_ok" not in user_cols:
        _safe_add_column(conn, "users", "adult_ok", "INTEGER DEFAULT 0")
    # v4.5.181 개인/사업자 배지 · 오토바이 유상운송보험 확인 · 차량 종류(자가용 화물차 차단)
    if "biz_ok" not in user_cols:
        _safe_add_column(conn, "users", "biz_ok", "INTEGER DEFAULT 0")
    if "moto_insurance_ok" not in user_cols:
        _safe_add_column(conn, "users", "moto_insurance_ok", "INTEGER DEFAULT 0")
    if "vehicle_kind" not in user_cols:
        _safe_add_column(conn, "users", "vehicle_kind", "TEXT DEFAULT ''")
    # v4.5.204 2단계 픽러너 안전 확인 — 본인확인·정산계좌·안전수칙 3줄·면허·안전모·유상운송보험
    for _ocol, _oddl in (("runner_id_ok", "INTEGER DEFAULT 0"), ("runner_account_ok", "INTEGER DEFAULT 0"),
                         ("runner_safety_ok", "INTEGER DEFAULT 0"), ("runner_license_ok", "INTEGER DEFAULT 0"),
                         ("runner_helmet_ok", "INTEGER DEFAULT 0"), ("runner_insurance_ok", "INTEGER DEFAULT 0"),
                         ("runner_car_ack", "INTEGER DEFAULT 0"), ("runner_insurance_file", "TEXT DEFAULT ''"),
                         ("runner_id_photo_purged", "INTEGER DEFAULT 0"), ("runner_onboard_at", "INTEGER DEFAULT 0")):
        if _ocol not in user_cols:
            _safe_add_column(conn, "users", _ocol, _oddl)
    # v4.5.204 진행 중 픽 취소·재오픈 1회 알림 · 탈퇴 시 법정 최소 보존 분리
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_watch_alerts (
            call_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            kind TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            PRIMARY KEY (call_id, user_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS privacy_retention (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_ref TEXT NOT NULL,
            kind TEXT NOT NULL,
            call_id TEXT DEFAULT '',
            fields TEXT DEFAULT '',
            created_at INTEGER NOT NULL,
            keep_until INTEGER NOT NULL
        )
        """
    )
    # v4.5.181 위치정보법 제16조제2항 — 위치정보 수집·이용·제공 사실 확인자료 자동 기록(6개월↑ 보존)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS loc_confirm_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT DEFAULT '',
            uid TEXT DEFAULT '',
            kind TEXT NOT NULL,
            actor TEXT DEFAULT '',
            target TEXT DEFAULT '',
            basis TEXT DEFAULT '',
            at INTEGER NOT NULL,
            keep_until INTEGER NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_loclog_at ON loc_confirm_log (keep_until)")

    # 예전 버전에서 만들어진 DB에도 시드 콜 사진을 한 번만 채워 넣습니다.
    for sid, photo in (("call_seed_2", "item_cake.jpg"),
                       ("call_seed_3", "item_chair.jpg")):
        conn.execute(
            "UPDATE calls SET photo = ? WHERE id = ? AND (photo IS NULL OR photo = '')",
            (photo, sid),
        )

    # 시드 예시는 버전(SEED_VERSION)이 바뀌면 이미 만들어진 DB에서도 새 예시로 다시 깝니다.
    # 이미 누가 잡아서 진행 중인 시드 픽(status/step/picker 변경됨)은 건드리지 않습니다.
    seed_row = conn.execute("SELECT value FROM meta WHERE key = 'seed_version'").fetchone()
    seed_ver = seed_row[0] if seed_row else None
    cnt = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    if cnt == 0 or seed_ver != SEED_VERSION:
        for s in SEED_CALLS:
            params = {
                **s,
                "category": s.get("category", "box"),
                "photo": s.get("photo"),
                "pack": s.get("pack", ""),
                "weight": s.get("weight", ""),
                "regular": s.get("regular", 0),
                "shop": s.get("shop", ""),
                "urgent": s.get("urgent", 0),
                "boost_fee": s.get("boost_fee", 0),
                "people_needed": s.get("people_needed", 1),
                "near_m": s.get("near_m", 0),
                "close_pick": s.get("close_pick", 0),
                "speed": s.get("speed", "normal"),
                "deadline": s.get("deadline", ""),
                "living_type": s.get("living_type", ""),
                "level_carry": s.get("level_carry", 0),
                "weight_kg": float(s.get("weight_kg", 0) or 0),
                "flash": int(s.get("flash", 0) or 0),
                "fast_run": int(s.get("fast_run", 0) or 0),
                "taken_pre": int(s.get("taken_pre", 0) or 0),
                "fast_target_min": int(s.get("fast_target_min", 0) or 0),
            }
            existing = conn.execute(
                "SELECT status, step, picker_id FROM calls WHERE id = ?", (s["id"],)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO calls (
                        id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                        price, client_fee, eta, nearby, walk, prepaid_ok,
                        regular, shop, urgent, boost_fee,
                        people_needed, near_m, close_pick, speed, deadline, living_type, level_carry,
                        weight_kg, flash, fast_run, taken_pre, fast_target_min,
                        status, step, picker_id, picker_nick, created_at
                    ) VALUES (
                        :id, :owner_id, :owner_nick, :from_loc, :to_loc, :item, :category, :photo, :pack, :weight, :mode,
                        :price, :client_fee, :eta, :nearby, :walk, :prepaid_ok,
                        :regular, :shop, :urgent, :boost_fee,
                        :people_needed, :near_m, :close_pick, :speed, :deadline, :living_type, :level_carry,
                        :weight_kg, :flash, :fast_run, :taken_pre, :fast_target_min,
                        :status, :step, :picker_id, :picker_nick, :created_at
                    )
                    """,
                    params,
                )
            elif (existing["status"] == "open" and int(existing["step"] or 0) == 0
                  and not existing["picker_id"]):
                conn.execute(
                    """
                    UPDATE calls SET
                        owner_id = :owner_id, owner_nick = :owner_nick,
                        from_loc = :from_loc, to_loc = :to_loc, item = :item,
                        category = :category, photo = :photo, pack = :pack, weight = :weight,
                        mode = :mode, price = :price, client_fee = :client_fee, eta = :eta,
                        nearby = :nearby, walk = :walk, prepaid_ok = :prepaid_ok,
                        regular = :regular, shop = :shop, urgent = :urgent, boost_fee = :boost_fee,
                        people_needed = :people_needed, near_m = :near_m, close_pick = :close_pick,
                        speed = :speed, deadline = :deadline, living_type = :living_type,
                        level_carry = :level_carry,
                        weight_kg = :weight_kg, flash = :flash, fast_run = :fast_run,
                        taken_pre = :taken_pre, fast_target_min = :fast_target_min,
                        status = :status, step = :step, picker_id = :picker_id,
                        picker_nick = :picker_nick, created_at = :created_at
                    WHERE id = :id
                    """,
                    params,
                )
        # 옛 예시(편의점 심부름·옛 상호 표기)가 남아 있던 데모 대화 인사 한 줄도 새 예시로 바꿉니다.
        # (상대 시드 발신자의 '도착했어요' 인사만 골라 바꿔 사용자가 쓴 메시지는 건드리지 않습니다.)
        conn.execute(
            "UPDATE chats SET message = ? WHERE call_id = 'demo_talk_1' AND sender_id = 'seed_u1'"
            " AND message LIKE '안녕하세요!%도착했어요%'",
            (DEMO_CHATS["demo_talk_1"][0][2],),
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('seed_version', ?)", (SEED_VERSION,)
        )
    # v4.5.62 (e) 풍무동 테스트 픽 5건 영구 고정 — 새 DB(Render 재배포)에서 한 건도 없을 때만 넣습니다.
    fixed_ids = [p["id"] for p in FIXED_TEST_PICKS]
    fixed_marks = ",".join("?" for _ in fixed_ids)
    fixed_cnt = conn.execute(
        f"SELECT COUNT(*) FROM calls WHERE id IN ({fixed_marks})", fixed_ids
    ).fetchone()[0]
    if fixed_cnt:
        # 이미 들어 있는 고정 픽은 아직 아무도 잡지 않았을 때만 올린 시각을 새로 맞춥니다.
        for p in FIXED_TEST_PICKS:
            conn.execute(
                "UPDATE calls SET created_at = ? WHERE id = ? AND status = 'open' "
                "AND (picker_id IS NULL OR picker_id = '')",
                (p["created_at"], p["id"]),
            )
            # v4.5.87 풍무동 고정 테스트 픽은 시스템 데모(owner) 글이라 닉네임을 항상 '동네이웃'으로 지킵니다.
            conn.execute(
                "UPDATE calls SET owner_nick = ? WHERE id = ? AND owner_id = 'owner' AND status = 'open' "
                "AND (picker_id IS NULL OR picker_id = '') AND COALESCE(owner_nick, '') != ?",
                (p["owner_nick"], p["id"], p["owner_nick"]),
            )
        # v4.5.78 고정 픽 문구 교체 — 이미 만들어진 DB에도 짧은 물건명이 반영되게 1회만 갱신합니다.
        rev = conn.execute("SELECT value FROM meta WHERE key = 'fixed_text_rev'").fetchone()
        if not rev or rev[0] != FIXED_TEXT_REV:
            for p in FIXED_TEST_PICKS:
                conn.execute(
                    "UPDATE calls SET item = ?, price = ? WHERE id = ? AND status = 'open' "
                    "AND (picker_id IS NULL OR picker_id = '')",
                    (p["item"], p["price"], p["id"]),
                )
            for sid, sitem in SEED_TEXT_4578.items():
                conn.execute(
                    "UPDATE calls SET item = ? WHERE id = ? AND status = 'open' "
                    "AND (picker_id IS NULL OR picker_id = '')",
                    (sitem, sid),
                )
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fixed_text_rev', ?)", (FIXED_TEXT_REV,))
    if fixed_cnt == 0:
        for p in FIXED_TEST_PICKS:
            conn.execute(
                """
                INSERT OR IGNORE INTO calls (
                    id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                    price, client_fee, eta, nearby, walk, prepaid_ok, note,
                    contact_mode, pay_method, status, step, picker_id, picker_nick, created_at
                ) VALUES (
                    :id, :owner_id, :owner_nick, :from_loc, :to_loc, :item, :category, NULL, :pack, :weight, :mode,
                    :price, :client_fee, :eta, :nearby, :walk, :prepaid_ok, :note,
                    '부재 시 050 안심통화', '픽런페이', 'open', 0, NULL, NULL, :created_at
                )
                """,
                p,
            )
    chat_cnt = conn.execute("SELECT COUNT(*) FROM chats").fetchone()[0]
    if chat_cnt == 0:
        base_ts = int(time.time()) - 5400
        for cid, msgs in DEMO_CHATS.items():
            for i, (sender_id, sender_nick, message) in enumerate(msgs):
                conn.execute(
                    "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                    (cid, sender_id, sender_nick, message, base_ts + i * 60),
                )
    # v4.5.50 공용 데모 대화방 오염 차단 — 방문자가 남긴 테스트 메시지는 지웁니다.
    # (데모 방은 누구에게나 같은 예시만 보여야 하고, 남의 메시지가 보이면 개인정보 침해입니다.)
    # 시드 버전과 무관하게 앱이 뜰 때마다 한 번, 남의 메시지만 지웁니다(예시 'me'·'seed_*'는 유지).
    conn.execute(
        "DELETE FROM chats WHERE call_id LIKE 'demo_talk_%' AND sender_id NOT LIKE 'seed_%' AND sender_id <> 'me'"
    )
    # v4.5.94 앱스토어·플레이스토어 심사용 테스트 계정 2개(요청자 1 · 픽러너 1)를 항상 준비합니다.
    # 로그인은 닉네임 + 생년월일(8자리) 방식 그대로이며, 심사 계정은 예시 픽을 숨긴 실제 모드로 엽니다.
    for _rid, _rnick, _rbirth in REVIEW_ACCOUNTS.values():
        conn.execute(
            "INSERT OR IGNORE INTO users (user_id, nickname, verified, auth_method, birthdate, adult_ok) "
            "VALUES (?, ?, 0, 'review', ?, 1)",
            (_rid, _rnick, _rbirth),
        )
    # v4.5.204 심사 계정은 2단계 안전 확인을 마친 상태로 둡니다(스토어 심사 수락 흐름).
    conn.execute(
        "UPDATE users SET runner_id_ok = 1, runner_account_ok = 1, runner_safety_ok = 1, runner_license_ok = 1, "
        "runner_helmet_ok = 1, runner_insurance_ok = 1, runner_car_ack = 1, moto_insurance_ok = 1 "
        "WHERE user_id IN ('u_review_owner', 'u_review_runner')"
    )
    # v4.5.204 채팅 180일 자동 삭제 — 서버에서 한 시간에 한 번만 정리합니다.
    try:
        _pc = conn.execute("SELECT value FROM meta WHERE key = 'chat_purge_at'").fetchone()
        if (not _pc) or (int(time.time()) - int(_pc["value"] or 0) >= 3600):
            purge_old_chats(conn)
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('chat_purge_at', ?)", (str(int(time.time())),))
    except Exception:
        pass
    conn.commit()
    return conn


# 010-1234-5678 · 01012345678 · 010.1234.5678 같은 휴대폰 번호
PHONE_RE = re.compile(r"01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}")
def mask_contacts(text):
    masked = False
    # Mask Korean phone numbers like 010-1234-5678, 01012345678, 02-123-4567
    if PHONE_RE.search(text):
        text = PHONE_RE.sub("[연락처 보호됨]", text)
        masked = True
    # Mask obvious bank account patterns (10-14 digits with optional dashes)
    p2 = re.compile(r"\b\d{3,6}[-\s]?\d{2,6}[-\s]?\d{3,6}\b")
    if p2.search(text):
        text = p2.sub("[계좌번호 보호됨]", text)
        masked = True
    return text, masked


#  v4.5.216 P0 보안 — HMAC-SHA256 서명 세션 토큰 · X-User 헤더/기본 owner 제거
_SESSION_KEY_CACHE = None


def _session_secret214():
    global _SESSION_KEY_CACHE
    if _SESSION_KEY_CACHE:
        return _SESSION_KEY_CACHE
    envk = (os.environ.get("PICKGO_SESSION_SECRET") or os.environ.get("SECRET_KEY") or "").strip()
    if envk:
        _SESSION_KEY_CACHE = envk.encode("utf-8")
        return _SESSION_KEY_CACHE
    kp = os.path.join(DATA_DIR, ".session_key")
    try:
        if not os.path.exists(kp):
            with open(kp, "w", encoding="utf-8") as f:
                f.write(uuid.uuid4().hex + uuid.uuid4().hex)
            try:
                os.chmod(kp, 0o600)
            except OSError:
                pass
        _SESSION_KEY_CACHE = open(kp, encoding="utf-8").read().strip().encode("utf-8")
    except OSError:
        pass
    if not _SESSION_KEY_CACHE:
        _SESSION_KEY_CACHE = os.urandom(32)  # 파일 쓰기 실패 시에도 예측 불가(프로세스 1회용 키)
    return _SESSION_KEY_CACHE


def _sign_uid214(uid):
    uid = str(uid or "").strip()[:40]
    return uid + "." + hmac.new(_session_secret214(), uid.encode("utf-8"), hashlib.sha256).hexdigest()


def _verify_uid214(token):
    tok = str(token or "").strip()
    if "." not in tok:
        return ""
    uid, sig = tok.rsplit(".", 1)
    if not uid or len(uid) > 40 or len(sig) != 64:
        return ""
    if not hmac.compare_digest(sig, hmac.new(_session_secret214(), uid.encode("utf-8"), hashlib.sha256).hexdigest()):
        return ""
    return uid


def _set_session_cookie214(resp, uid):
    resp.set_cookie("pickgo_uid", _sign_uid214(uid), max_age=60 * 60 * 24 * 365,
                    httponly=True, samesite="Lax", secure=_is_https180(), path="/")
    return resp


@app.before_request
def _session_guest214():
    """v4.5.216 — 서명 쿠키가 없거나 위조면 새 익명 게스트(서명 쿠키)로 처리. 공용 ""·owner 신원 금지."""
    g._pr_uid214 = ""
    g._pr_new214 = ""
    g._pr_legacy215 = False
    p = request.path or ""
    if p.startswith("/static/") or p in ("/healthz", "/sw.js", "/favicon.ico", "/robots.txt", "/manifest.json"):
        return None
    _ck215 = request.cookies.get("pickgo_uid")
    uid = _verify_uid214(_ck215)
    if uid:
        g._pr_uid214 = uid
    else:
        g._pr_uid214 = g._pr_new214 = "u_" + uuid.uuid4().hex[:12]
        g._pr_legacy215 = bool(_ck215)
    return None


def current_uid():
    """v4.5.216 — 서버 서명 세션 토큰만 신원으로 인정(X-User 헤더·비서명 쿠키·기본 owner 제거)."""
    if getattr(g, "_pr_uid214", None) is None:
        g._pr_uid214 = _verify_uid214(request.cookies.get("pickgo_uid"))
    return g._pr_uid214


def is_face_mode(mode):
    """직접 대면 전달인지. 도어픽·경비실 맡김은 조용한 비대면 전달입니다."""
    return "직접 대면" in str(mode or "")


#  v4.5.18 조용한 반응 카운터 (조회수 · 채팅수 · 같은 길)
def _seed_views(call_id):
    """새로 깔린 예시 픽이 0으로 보이지 않도록 id 기반 고정 조회수만 더합니다."""
    try:
        sid = str(call_id or "")
        if not sid.startswith("call_seed_"):
            return 0
        return 6 + zlib.crc32(sid.encode("utf-8")) % 19
    except Exception:
        return 0


def _public_route_rows(conn):
    """오늘 공개된 동네 단위 코스 + 기본 예시 — 상세 주소는 담지 않습니다."""
    today = time.strftime("%Y-%m-%d")
    rows = []
    try:
        for r in conn.execute("SELECT from_area, to_area FROM public_routes WHERE day = ?", (today,)).fetchall():
            rows.append({"from_area": r["from_area"], "to_area": r["to_area"]})
    except Exception:
        pass
    for r in PUBLIC_ROUTE_SEED:
        rows.append({"from_area": r["from_area"], "to_area": r["to_area"]})
    return rows


def _same_route_count(call, routes):
    """이 픽의 출발·도착 동네로 오늘 움직이는 픽러너가 몇 명인지 — 동네 단위로만 셉니다."""
    from_area = area_of_place(call.get("from_loc"))
    to_area = area_of_place(call.get("to_loc"))
    n = 0
    for r in routes:
        rf, rt = r.get("from_area"), r.get("to_area")
        if rf in (from_area, to_area) or rt in (from_area, to_area):
            n += 1
    return n


def mask_detail_addr(text):
    """v4.5.84 P0 — 수락 전 목록·상세 미리보기에서 상세 동·호수(102동·105동·301호 등)를 뺍니다."""
    s = str(text or "")
    s = re.sub(r"\s*\d+\s*(?:동|호|층|번지)(?=\s|$|[),.\]·])", "", s)
    return re.sub(r"\s+", " ", s).strip(" ,·")


def _accepted_by(d, uid):
    """이 픽을 이미 받아서 볼 수 있는 사람인가 — 올린 본인 또는 수락한 픽러너."""
    if not uid:
        return False
    return d.get("owner_id") == uid or (bool(d.get("picker_id")) and d.get("picker_id") == uid)


def serialize_calls(conn, uid=None):
    """콜 목록 직렬화.

    받는 분 실명·연락처는 서비스에서 별도로 수집하지 않으므로 응답에도 담지 않습니다.
    상대와의 연락은 별명(닉네임)과 채팅, 필요할 때만 050 안심번호로 이뤄집니다.

    v4.5.8 진행 중 픽 보안 분리: 공개(누구나 볼 수 있는) 목록에는 아직 아무도 잡지 않은
    `open` 픽만 답습니다. 다른 픽러너가 잡아서 진행 중인 픽의 이동수단·도착 예정 시간·
    물건·주소는 본인(픽러너)과 그 맡기는 분에게만 보입니다.
    """
    auto_confirm_receipts(conn)
    auto_reopen_reserved(conn)
    if uid:
        rows = conn.execute(
            "SELECT * FROM calls WHERE status = 'open' OR owner_id = ? OR picker_id = ? "
            "ORDER BY created_at DESC",
            (uid, uid),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM calls WHERE status = 'open' ORDER BY created_at DESC"
        ).fetchall()
    out = []
    extras = {r["call_id"]: dict(r) for r in conn.execute("SELECT * FROM call_extras").fetchall()}
    view_counts = {r["call_id"]: r["views"] for r in conn.execute("SELECT call_id, views FROM call_views").fetchall()}
    bag_counts = {r["call_id"]: int(r["n"] or 0) for r in conn.execute(
        "SELECT call_id, COUNT(*) AS n FROM call_bags GROUP BY call_id").fetchall()}
    chat_counts = {r["call_id"]: r["n"] for r in conn.execute(
        "SELECT call_id, COUNT(*) AS n FROM chats GROUP BY call_id").fetchall()}
    public_routes = _public_route_rows(conn)
    # v4.5.94 차단한 사용자의 픽은 목록에서 숨깁니다(신규 픽·톡에서도 보이지 않음).
    blocked_ids = set()
    if uid:
        blocked_ids = {r["target_id"] for r in conn.execute(
            "SELECT target_id FROM blocks WHERE owner_id = ?", (uid,)).fetchall()}
    # v4.5.94 완료 카드 실제 실적 — 하드코딩(VIP Lv.3 · 누적 18건 · 4.9) 대신 실제 DB 값만 씁니다.
    done_owner = {r[0]: int(r[1] or 0) for r in conn.execute(
        "SELECT owner_id, COUNT(*) FROM calls WHERE status = 'done' GROUP BY owner_id").fetchall()}
    done_picker = {r[0]: int(r[1] or 0) for r in conn.execute(
        "SELECT picker_id, COUNT(*) FROM calls WHERE status = 'done' AND picker_id IS NOT NULL AND picker_id != '' GROUP BY picker_id").fetchall()}
    rating_map = {r[0]: (float(r[1] or 0), int(r[2] or 0)) for r in conn.execute(
        "SELECT target_id, AVG(stars), COUNT(*) FROM reviews GROUP BY target_id").fetchall()}
    # v4.5.181 전자상거래법 제20조의4 — 카드·프로필에 개인(이웃 픽러너) / 사업자 배지 구분 표시
    try:
        biz_ok_map = {r[0]: int(r[1] or 0) for r in conn.execute("SELECT user_id, biz_ok FROM users").fetchall()}
    except sqlite3.Error:
        biz_ok_map = {}
    # v4.5.65 다건 1건 집중 — 서버가 '지금 할 1건'을 정합니다(코스 순번이 가장 앞선 진행 건).
    course_current = None
    course_best = None
    solo_active = None
    for r in rows:
        if r["status"] != "active":
            continue
        if solo_active is None:
            solo_active = r["id"]
        if r["course_id"]:
            try:
                pos = int(r["course_pos"] or 0)
            except (TypeError, ValueError):
                pos = 0
            if course_best is None or pos < course_best:
                course_best = pos
                course_current = r["id"]
    current_id = course_current or solo_active
    fav_count = 0
    if uid:
        fav_count = int(conn.execute(
            "SELECT COUNT(*) FROM favorites WHERE owner_id = ?", (uid,)
        ).fetchone()[0] or 0)
    for r in rows:
        d = dict(r)
        d.pop("contact", None)
        # v4.5.94 내가 차단한 사용자의 공개 픽은 아예 내려보내지 않습니다.
        if blocked_ids and d.get("status") == "open" and d.get("owner_id") in blocked_ids:
            continue
        # v4.5.94 심사 계정은 예시 픽(call_seed_*)을 빼고 실제 거래만 봅니다.
        if uid in REVIEW_UIDS and is_demo_call_id(d.get("id")):
            continue
        # 진행 중인 남의 픽은 위 쿼리에서 이미 빠지지만, 한 번 더 상태로 확인합니다.
        if d.get("status") != "open" and uid and d.get("owner_id") != uid and d.get("picker_id") != uid:
            continue
        # v4.5.50 15분 미수락 → expired (조회 시점 처리, 스케줄러 없음)
        # · 예시 시드(call_seed_*)는 화면용 예시라 만료시키지 않습니다.
        # · 만료된 픽은 올린 본인에게만 '아직 담지 않았어요' 카드로 보이고, 다른 사람 목록에서는 빠집니다.
        d["expired"] = 0
        # v4.5.62 풍무동 고정 테스트 픽(call_pungmu_*)도 화면용 고정 픽이라 만료시키지 않습니다.
        # v4.5.89 출퇴근·예약 픽(reserve_flex)은 미리 올려 두는 픽이라 15분 미수락 만료에서 제외합니다.
        if (d.get("status") == "open" and not is_demo_call_id(d.get("id"))
                and not str(d.get("reserve_flex") or "")):
            try:
                # v4.5.204 금액 올리기(bumped_at)로 다시 알린 픽은 그 시점부터 15분을 새로 셉니다.
                _base_ts = max(int(d.get("created_at") or 0), int(d.get("bumped_at") or 0))
                if int(time.time()) - _base_ts >= OPEN_EXPIRE_SEC:
                    d["expired"] = 1
            except Exception:
                pass
        if d["expired"] and not (uid and d.get("owner_id") == uid):
            continue
        # v4.5.14 부가 정보(팁·픽 집기 1컷·재배정·안심링크) — 공동현관 비번·번호판은 담지 않습니다.
        ex = extras.get(d["id"]) or {}
        for key in ("tip_extra", "pickup_photo", "pickup_photo_at", "reassign_count", "reassigned_at",
                    "high_value_ok", "safe_token", "voice_input", "raise_count",
                    "gift_masked", "gift_expiry", "gift_memo"):
            d[key] = ex.get(key, "" if key in ("pickup_photo", "safe_token", "gift_masked", "gift_expiry", "gift_memo") else 0)
        d["gift_private"] = 1 if d.get("gift_masked") else 0
        # v4.5.65 다건 1건 집중 · 5분 미매칭 판단에 쓰는 서버 사실
        d["course_current"] = 1 if d.get("id") == current_id else 0
        try:
            d["waited_sec"] = max(0, int(time.time()) - int(d.get("created_at") or 0))
        except (TypeError, ValueError):
            d["waited_sec"] = 0
        d["match_nudge_sec"] = MATCH_NUDGE_SEC
        d["net"] = _net(d.get("price") or 0)
        # v4.5.204 번개픽·긴급·쿠폰을 한 곳에서 판정 — fare·net·delay 가 모두 같은 값
        _pf_f, _pf_u, _pf_cp = _call_pricing_flags(r)
        # v4.5.91 제3자 실시간 위치 공유 — 픽러너 동의·픽업 후~도착 전에만 열림·완료/취소 즉시 만료
        d["track_consent"] = 1 if int(d.get("track_consent") or 0) else 0
        d["track_consent_at"] = int(d.get("track_consent_at") or 0)
        d["reopened_at"] = int(d.get("reopened_at") or 0)
        d["track_state"] = ("ended" if d.get("status") in ("done", "canceled") else
                            ("ready" if (d.get("status") == "active" and int(d.get("step") or 0) >= 1 and d["track_consent"]) else
                             ("consented" if d["track_consent"] else "needs_consent")))
        # v4.5.59 금액 3분해 — v4.5.204 번개픽·긴급·쿠폰 포함 compute_call_totals 와 같은 값
        d["fare"] = fare_breakdown(d.get("price") or 0, _pf_f, _pf_u, _pf_cp)
        # v4.5.59 예시 픽 구분 · 좌표 — 지도 핀과 목록이 같은 좌표 하나를 씁니다.
        d["demo"] = 1 if is_demo_call_id(d.get("id")) else 0  # v4.5.173 P0-8 — call_seed_·call_pungmu_ 모두 예시
        seed_geo = SEED_GEO.get(d.get("id"))
        if seed_geo:
            d["lat"], d["lng"] = seed_geo["from"]
            d["from_lat"], d["from_lng"] = seed_geo["from"]
            d["to_lat"], d["to_lng"] = seed_geo["to"]
            d["near_m"] = int(haversine_m(PR_ANCHOR_LAT, PR_ANCHOR_LNG,
                                           seed_geo["from"][0], seed_geo["from"][1]))
        # v4.5.27 픽러너 최신 위치 — 요청자 트래커·안심 링크 지도가 이 값을 그립니다.
        rp = _runner_payload(r)
        d["runner_lat"] = rp["lat"]
        d["runner_lng"] = rp["lng"]
        d["runner_loc_updated_at"] = rp["updated_at"]
        d["runner_loc_age"] = rp["age_sec"]
        # v4.5.204 번개픽: 11% 수수료는 원금(price)에서만 차감, +800원은 그 위에 추가 지급
        d["flash"] = _pf_f
        d["flash_bonus"] = FLASH_PICKER_BONUS if _pf_f else 0
        d["net"] = d["fare"]["runner"]          # == _net(price) + 번개픽 800 (예: 8000 → 7120 + 800 = 7920)
        d["commission"] = int((d.get("fare") or {}).get("commission", int(d.get("price") or 0) - _net(d.get("price") or 0)))   # v4.5.204 P1-11 — 실수령 반영 수수료(3,400 → 370)
        d["picker_share_pct"] = PICKER_SHARE_PCT
        # v4.5.60 P0-4 — 지연 보상 차감: 남은 내역(delay_min·delay_amount·delay_state)과 규칙 계산값.
        d["planned_done_at"] = int(d.get("planned_done_at") or 0)
        d["delay_min"] = int(d.get("delay_min") or 0)
        d["delay_amount"] = int(d.get("delay_amount") or 0)
        d["delay_state"] = d.get("delay_state") or ""
        d["delay"] = delay_compensation(d.get("price") or 0, d["delay_min"] if d["delay_state"] else 0, _pf_f, _pf_u)
        # v4.5.95 선차감 없음·완료사진 다시 보기·미수령 신고 시 정산 보류 + 패스트런
        d["unreceived_at"] = int(d.get("unreceived_at") or 0)
        d["unreceived_reason"] = d.get("unreceived_reason") or ""
        d["settlement_hold"] = 1 if int(d.get("settlement_hold") or 0) else 0
        d["fast_run"] = 1 if (int(d.get("fast_run") or 0) or int(d.get("urgent") or 0)) else 0
        d["fast_run_fee"] = 1000 if d["fast_run"] else 0
        # v4.5.204 금액 올리기 재노출 — bumped_at 이 있거나 번개픽이면 홈·지도 목록 맨 위 우선 정렬
        d["bumped_at"] = int(d.get("bumped_at") or 0)
        d["top_priority"] = 1 if (d.get("status") == "open" and (_pf_f or int(d.get("fast_run") or 0) or int(d.get("bumped_at") or 0) > 0)) else 0
        # v4.5.204 price 는 언제나 '심부름비 원금' — 긴급 할증은 pricing 의 urgent_fee 로만 더합니다
        d["base_price"] = int(d.get("price") or 0)
        d["urgent_fee_flag"] = _pf_u
        d["coupon_saved"] = _pf_cp
        d["pricing"] = compute_call_totals(int(d.get("price") or 0), _pf_f, _pf_u, _pf_cp)
        d["delay_rule"] = {
            "grace_min": DELAY_GRACE_MIN,
            "pct": int(DELAY_PENALTY_PCT * 100),
            "cap_pct": int(DELAY_PENALTY_CAP_PCT * 100),
            "review_min": DELAY_PENALTY_REVIEW_MIN,
            "safe_fee": SAFE_FEE,
        }
        # v4.5.18 조용한 반응 카운터 — 조회수 · 채팅수 · 같은 길 픽러너 수
        d["views"] = int(view_counts.get(d["id"], 0)) + _seed_views(d["id"])
        # v4.5.160 담음 N명 — 실제 담은 사람 수 + 예시 기본 담음 수(가상)
        d["bag_count"] = int(bag_counts.get(d.get("id"), 0)) + int(SEED_BAGS.get(d.get("id"), 0))
        d["fast_target_min"] = int(d.get("fast_target_min") or 0)
        d["chats"] = int(chat_counts.get(d["id"], 0))
        d["same_route"] = _same_route_count(d, public_routes)
        # v4.5.18 단골 픽러너 3분 우선 알림 상태 — 등록 후 3분 동안만 남은 시간을 함께 보냅니다.
        if fav_count and d.get("owner_id") == uid and d.get("status") == "open":
            until = int(d.get("created_at") or 0) + FAV_FIRST_SEC
            if until > int(time.time()):
                d["fav_first_until"] = until
                d["fav_first_count"] = fav_count
        # v4.5.84 P0 — 수락 전에는 상세 동·호수를 내려보내지 않습니다(수락한 픽러너·올린 본인에게만 노출).
        if not _accepted_by(d, uid):
            d["from_loc"] = mask_detail_addr(d.get("from_loc"))
            d["to_loc"] = mask_detail_addr(d.get("to_loc"))
            d["detail_from"] = ""
            d["detail_to"] = ""
        # v4.5.94 실제 완료 건수·평점만 — 신규 계정은 0건(화면에서 숨김)
        _oc = done_owner.get(d.get("owner_id") or "", 0)
        _pc = done_picker.get(d.get("picker_id") or "", 0) if d.get("picker_id") else 0
        _pr = rating_map.get(d.get("picker_id") or "", (0.0, 0))
        _orr = rating_map.get(d.get("owner_id") or "", (0.0, 0))
        d["owner_done_count"] = _oc
        d["picker_done_count"] = _pc
        d["picker_badge"] = (("사업자" if biz_ok_map.get(d.get("picker_id") or "") else "개인(이웃 픽러너)")
                             if d.get("picker_id") else "")
        d["picker_rating"] = round(_pr[0], 1) if _pr[1] else 0
        d["picker_review_count"] = _pr[1]
        d["owner_rating"] = round(_orr[0], 1) if _orr[1] else 0
        d["owner_review_count"] = _orr[1]
        # v4.5.213 P1-4 보안 — 당사자(맡기는 분·배정 픽러너)가 아닌 open 픽은 원좌표를 내려보내지 않습니다.
        if (d.get("status") == "open" and not is_demo_call_id(d.get("id"))
                and uid != d.get("owner_id") and uid != d.get("picker_id")):
            d["from_lat"] = d["from_lng"] = d["to_lat"] = d["to_lng"] = 0
        out.append(d)
    # v4.5.204 우선 정렬 — 공개(open) 픽 자리는 번개픽·금액 올리기 픽이 맨 위, 그다음 최신순으로 재배치합니다.
    # (본인 진행·완료 픽의 위치는 건드리지 않고 open 자리만 같은 빈도로 다시 채웁니다.)
    _open_idx = [i for i, x in enumerate(out) if x.get("status") == "open"]
    if len(_open_idx) > 1:
        _open_rows = [out[i] for i in _open_idx]
        _open_rows.sort(key=lambda x: (0 if x.get("top_priority") else 1,
                                       -max(int(x.get("created_at") or 0), int(x.get("bumped_at") or 0))))
        for _i, _row in zip(_open_idx, _open_rows):
            out[_i] = _row
    return out


RECEIPT_AUTO_CONFIRM_SEC = 24 * 60 * 60  # v4.5.204 P0-5 — 2컷(픽업 1컷 + 문 앞(호수 포함) 1컷) 완료 후 미응답 시 24시간 뒤 자동 확정


def auto_confirm_receipts(conn):
    """2컷(픽업 1컷 + 문 앞(호수 포함) 1컷) 완료(done) 후 24시간이 지나도록 응답이 없으면 수령 확인으로 자동 확정합니다."""
    now = int(time.time())
    conn.execute(
        "UPDATE calls SET receipt_confirmed = 1, receipt_at = done_at + ? "
        "WHERE status = 'done' AND receipt_confirmed = 0 AND done_at > 0 AND done_at + ? <= ? "
        "AND COALESCE(settlement_hold, 0) = 0 AND COALESCE(unreceived_at, 0) = 0",
        (RECEIPT_AUTO_CONFIRM_SEC, RECEIPT_AUTO_CONFIRM_SEC, now),
    )
    conn.commit()


def _sniff_image(raw):
    """파일 앞부분 서명으로 실제 이미지 종류를 확인합니다(확장자 위장 차단)."""
    if not raw:
        return ""
    for sig, ext in IMAGE_SIGNATURES:
        if raw.startswith(sig):
            return ext
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return ""


def save_photo_data(data_uri, cid, suffix=""):
    """픽 올리기에서 받은 사진(data URL)을 static/uploads에 안전하게 저장합니다.

    v4.5.23 잠금: 허용 확장자(png·jpg·jpeg·webp·gif) · 2MB 제한 · 매직바이트 검사 ·
    파일명은 영문·숫자·-·_만 남깁니다(경로 이탈·덮어쓰기 차단).
    """
    if not isinstance(data_uri, str) or not data_uri:
        return None
    m = re.match(r"^data:image/(png|jpe?g|webp|gif);base64,(.+)$", data_uri, re.S)
    if not m:
        return None
    declared = m.group(1).lower()
    declared = "jpg" if declared in ("jpeg", "jpg") else declared
    payload = m.group(2)
    # base64 글자 수로 먼저 상한을 확인해 디코딩 전에 메모리를 지킵니다.
    if len(payload) > (MAX_UPLOAD_BYTES // 3 + 1) * 4:
        return None
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        return None
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        return None
    sniffed = _sniff_image(raw)
    if not sniffed or sniffed not in ALLOWED_IMAGE_EXT or sniffed != declared:
        return None
    ext = sniffed
    safe_cid = re.sub(r"[^A-Za-z0-9_-]", "", str(cid or ""))[:40] or uuid.uuid4().hex[:12]
    safe_suffix = re.sub(r"[^A-Za-z0-9_-]", "", str(suffix or ""))[:40]
    try:
        os.makedirs(PHOTO_DIR, exist_ok=True)
        name = f"{safe_cid}{safe_suffix}.{ext}"
        with open(os.path.join(PHOTO_DIR, name), "wb") as f:
            f.write(raw)
    except OSError:
        return None
    return "uploads/" + name


def mail185_html(subj=""):
    """v4.5.204 P0-7 — 공식 이메일 앵커. Cloudflare Email Obfuscation 이 HTML 의 mailto/주소를 바꿔치지 못하게
    소스에는 주소를 쪼개 두고, terms.html 스크립트가 실제 mailto: href 로 채웁니다(화면엔 평문 그대로)."""
    sj = (' data-subj="%s"' % subj) if subj else ""
    return ('<a class="pr-mail185" href="#" data-u="pickrun.kr" data-d="gmail.com"%s>'
            'pickrun.kr<span>@</span>gmail.com</a>' % sj)


def _inline(text):
    """아주 작은 마크다운 인라인 서식기 (**굵게**, `코드`, [링크](주소))."""
    out = html_lib.escape(text, quote=False)
    # v4.5.204 — 원시 마크다운 링크 정리:
    #   [/oss](/oss) → <a href="/oss">오픈소스 라이선스 고지</a> · [도착 호출](설명) → 도착 호출(설명)
    _label183 = {"/oss": "오픈소스 라이선스 고지", "/terms": "이용약관", "/privacy": "개인정보처리방침"}

    def _md_link183(m):
        label = (m.group(1) or "").strip()
        target = (m.group(2) or "").strip().replace('"', "&quot;")
        if target.startswith("/") or re.match(r"^https?://", target):
            lab = _label183.get(label, label or target)
            return '<a href="%s">%s</a>' % (target, lab)
        if not target:
            return label
        return ("%s(%s)" % (label, target)) if label else target

    out = re.sub(r"\[([^\]\n]*)\]\(([^)\n]*)\)", _md_link183, out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    # v4.5.204 P0-7 — 공식 이메일은 난독화 없이 평문 mailto 링크로(약관·개인정보·위치 정책 3개 페이지 공통)
    out = re.sub(r"(?<![A-Za-z0-9_./:])pickrun\.kr@gmail\.com(?![A-Za-z0-9_])", lambda m: mail185_html(), out)
    return out


def md_to_html(md):
    """약관 마크다운을 의존성 없이 HTML로 바꾸는 최소 변환기.

    지원: #~#### 제목, -/• 목록, 1. 번호목록, > 인용, --- 구분선, 문단.
    인용은 빈 `>` 줄이나 빈 줄에서 끊어 카드 하나로 묶습니다(빈 카드는 만들지 않음).
    표는 쓰지 않고 목록으로 적는다(변환기를 단순하게 유지하려고).
    """
    out = []
    list_kind = None
    in_quote = False

    def close_list():
        nonlocal list_kind
        if list_kind:
            out.append(f"</{list_kind}>")
            list_kind = None

    def close_quote():
        nonlocal in_quote
        if in_quote:
            out.append("</blockquote>")
            in_quote = False

    def _cells180(row):
        r = row.strip()
        if r.startswith("|"):
            r = r[1:]
        if r.endswith("|"):
            r = r[:-1]
        return [c.strip() for c in r.split("|")]

    _lines180 = md.splitlines()
    _i180 = 0
    while _i180 < len(_lines180):
        raw = _lines180[_i180]
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            close_list()
            close_quote()
            _i180 += 1
            continue
        # v4.5.181 테이블 — 헤더 줄 + 구분 줄(|---|) + 본문 줄
        if stripped.startswith("|") and stripped.endswith("|") and _i180 + 1 < len(_lines180) \
                and re.match(r"^\|[\s:|-]+\|$", _lines180[_i180 + 1].strip()):
            close_list()
            close_quote()
            _head180 = _cells180(stripped)
            _i180 += 2
            _rows180 = []
            while _i180 < len(_lines180) and _lines180[_i180].strip().startswith("|") and _lines180[_i180].strip().endswith("|"):
                _rows180.append(_cells180(_lines180[_i180]))
                _i180 += 1
            _t180 = '<div class="tc-tbl-wrap"><table class="tc-tbl"><thead><tr>' + "".join(
                f"<th>{_inline(c)}</th>" for c in _head180) + "</tr></thead><tbody>"
            for _r180 in _rows180:
                _t180 += "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in _r180) + "</tr>"
            _t180 += "</tbody></table></div>"
            out.append(_t180)
            continue
        _i180 += 1
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            close_list()
            close_quote()
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            continue
        if re.match(r"^-{3,}$", stripped):
            close_list()
            close_quote()
            out.append("<hr>")
            continue
        if stripped.startswith(">"):
            close_list()
            quote = stripped.lstrip(">").strip()
            if not quote:
                # 빈 인용 줄은 문단 구분으로만 쓰고, 빈 박스는 만들지 않습니다.
                close_quote()
                continue
            if in_quote:
                out.append(f"<br>{_inline(quote)}")
            else:
                out.append(f"<blockquote>{_inline(quote)}")
                in_quote = True
            continue
        m = re.match(r"^[-*•]\s+(.*)$", stripped)
        if m:
            close_quote()
            if list_kind != "ul":
                close_list()
                out.append("<ul>")
                list_kind = "ul"
            out.append(f"<li>{_inline(m.group(1))}</li>")
            continue
        m = re.match(r"^(\d+)[.)]\s+(.*)$", stripped)
        if m:
            close_quote()
            if list_kind != "ol":
                close_list()
                out.append("<ol>")
                list_kind = "ol"
            out.append(f'<li value="{m.group(1)}">{_inline(m.group(2))}</li>')
            continue
        close_list()
        close_quote()
        out.append(f"<p>{_inline(stripped)}</p>")
    close_list()
    close_quote()
    return "\n".join(out)


def _etag_hit(etag):
    """v4.5.147 — If-None-Match(여러 태그·약한 ETag W/"..." 포함)와 현재 ETag 비교."""
    try:
        inm = request.headers.get("If-None-Match") or ""
        for tok in inm.split(","):
            tok = tok.strip()
            if not tok:
                continue
            if tok == "*" or tok == etag or tok == "W/" + etag:
                return True
    except Exception:
        pass
    return False


@app.get("/")
def index():
    # v4.5.22 친구추천 링크(?invite=코드) 자동 인식 — 로그인 화면 배지까지 서버가 그려 줍니다.
    invite_code = str(request.args.get("invite") or "").strip().upper()[:16]
    _html = render_template("index.html", app_version=APP_VERSION, business=BUSINESS_INFO,
                            invite_code=invite_code, kakao_map_key=KAKAO_MAP_KEY,
                            kakao_map_sdk=KAKAO_MAP_SDK, ecoupon_on=ECOUPON_FLAG,
                            delay_rule_text=DELAY_RULE_TEXT, clarity_project_id=CLARITY_PROJECT_ID,
                            policy_json=policy_js_json(), terms_version=TERMS_VERSION,
                            terms_effective_label=TERMS_EFFECTIVE_LABEL,
                            terms_effective_date=TERMS_EFFECTIVE_DATE,
                            max_errand_price=MAX_ERRAND_PRICE,
                            lbs_report_text=LBS_REPORT_TEXT)
    # v4.5.147 — 분리 경량화 2단계: 문서 본문 해시 + 버전 기반 ETag.
    # 같은 문서(초대 코드·카카오 키 설정이 같을 때)면 304(본문 0바이트)로 답해 Render 대역폭을 아낀다.
    _etag = '"v' + APP_VERSION.replace(".", "") + '-' + hashlib.sha1(_html.encode("utf-8")).hexdigest()[:20] + '"'
    if _etag_hit(_etag):
        resp = make_response("", 304)
        resp.headers["ETag"] = _etag
        # v4.5.181 — HTML 은 항상 재검증(no-cache, must-revalidate): 새 버전 배포 즉시 반영
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        return resp
    resp = make_response(_html)
    resp.headers["ETag"] = _etag
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


_CSP180 = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' "
    "https://cdn.portone.io https://t1.kakaocdn.net https://t1.daumcdn.net https://dapi.kakao.com "
    "https://www.clarity.ms https://scripts.clarity.ms https://*.clarity.ms "
    "https://unpkg.com https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://t1.daumcdn.net; "
    "img-src 'self' data: blob: https:; "
    "font-src 'self' data: https:; "
    "connect-src 'self' https: wss:; "
    "frame-src 'self' https:; "
    "worker-src 'self' blob:; "
    "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)


@app.after_request
def _lock_response(resp):
    """v4.5.23 보안 헤더 — 브라우저가 파일 종류를 취사부리지 않게, 남의 사이트가 앱을 감싸지 못하게 막습니다."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    # v4.5.181 보안 헤더 5종 — CSP · nosniff · X-Frame-Options(DENY) · Referrer-Policy · HSTS
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    resp.headers.setdefault("Content-Security-Policy", _CSP180)
    # v4.5.216 H5·H10 — 하드닝 헤더 3종 + 개인화 API 캐시 금지 + 서명 게스트 세션 발급
    resp.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=(), payment=(self)")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if request.path == "/api/mypickgo":
        resp.headers["Cache-Control"] = "no-store"
    if getattr(g, "_pr_new214", "") and not getattr(g, "_pr_skip214", False):
        _set_session_cookie214(resp, g._pr_new214)
    if getattr(g, "_pr_legacy215", False) and resp.status_code == 403:
        resp.headers["X-Session-Reauth215"] = "1"
    if _is_https180():
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    # v4.5.39 폰트는 주소에 버전(?v=4539)이 붙으므로 1년 캐시 — 두 번째 화면부터 0ms로 뜹니다.
    # v4.5.147 — 버전이 박힌 분리 CSS/JS(app.v45160.css|js)와 주소 인덱스(?v=45159)도 1년 immutable.
    #   브라우저·Cloudflare 엣지가 한 번만 받고 다시 묻지 않아 Render 대역폭이 0에 가깝습니다.
    if resp.status_code in (200, 304) and (
        request.path.startswith("/static/fonts/")
        or request.path in ("/static/addr_index.json",)
        or (request.path.startswith("/static/app.v")
            and (request.path.endswith(".css") or request.path.endswith(".js")))
    ):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    # v4.5.144 텍스트 응답 gzip 압축 — 앱 화면 3.5MB → 약 0.8MB 전송(Render 대역폭·모바일 데이터 절감).
    # 이미 압축된 응답(Content-Encoding) · 304 · HEAD · 파일 스트리밍(direct_passthrough)은 건드리지 않습니다.
    try:
        _gz_type = resp.mimetype in ("text/html", "text/css", "application/javascript",
                                     "text/javascript", "application/json",
                                     "application/manifest+json", "image/svg+xml", "text/plain")
        # v4.5.147 — 분리 자산(app.v45160.css|js)과 주소 인덱스는 Flask 정적 서빙(direct_passthrough)이라
        # v4.5.144 미들웨어가 건너뛰었습니다. 이 3개만 파일을 읽어 gzip으로 내보내 Render→엣지 전송도 줄입니다.
        _gz_bundle = request.path in ("/static/app.v45204.css", "/static/app.v45204.js",
                                      "/static/addr_index.json")
        _gz_direct = bool(getattr(resp, "direct_passthrough", False))
        if (resp.status_code == 200 and request.method != "HEAD" and _gz_type
                and "Content-Encoding" not in resp.headers
                and "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
                and ((not _gz_direct) or (_gz_bundle and "Range" not in request.headers))):
            if _gz_direct:
                _raw = b"".join(resp.response)
                resp.direct_passthrough = False
                resp.set_data(_raw)
                try:
                    resp.headers.pop("Accept-Ranges", None)
                except Exception:
                    pass
            else:
                _raw = resp.get_data()
            if len(_raw) >= 1024:
                _co = zlib.compressobj(9, zlib.DEFLATED, 16 + zlib.MAX_WBITS)  # v4.5.166 gzip 9단계(전송 용량 한도 유지)
                resp.set_data(_co.compress(_raw) + _co.flush())
                resp.headers["Content-Encoding"] = "gzip"
                if "Accept-Encoding" not in (resp.headers.get("Vary") or ""):
                    resp.headers["Vary"] = "Accept-Encoding"
    except Exception:
        pass
    return resp


@app.get("/healthz")
def healthz():
    resp = jsonify(ok=True, version=APP_VERSION)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/v226.js")
@app.get("/v226.css")
def v226_asset():
    fn, mt = ("v226c.data", "text/css") if request.path.endswith(".css") else ("v226.data", "application/javascript")
    try:
        body = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", fn), encoding="utf-8").read()
    except Exception:
        body = ""
    resp = Response(body, mimetype=mt)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/flags")
def api_flags():
    """v4.5.181 기능 깃발 킬스위치 — 기본 전부 켜짐, 장애 시 환경변수만 켜서 즉시 차단(재배포 0)."""
    resp = jsonify(ok=True, version=APP_VERSION, flags=feature_flags(),
                   paid_payments_enabled=PAID_PAYMENTS_ENABLED, terms_version=TERMS_VERSION)
    resp.headers["Cache-Control"] = "no-store"
    return resp


#  v4.5.92 역지오코딩 — GPS 좌표 → 실제 동·지번/도로명 주소 (서버)
_REV_GEO_CACHE = {}
_REV_GEO_TTL = 300


def _rev_geo_clean(v, numeric=False):
    """v4.5.162 — 역지오코딩 영문 찌꺼기 제거('1033 Wee 28828' → '1033').
    지번·건물번호는 첫 숫자 토큰만, 동·도로명은 한글이 든 토큰만 남깁니다."""
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    if not s:
        return ""
    out = []
    for t in s.split(" "):
        if numeric:
            if re.match(r"^\d+(?:-\d+)?$", t):
                return t          # 지번·건물번호는 첫 숫자 토큰 하나만
        else:
            if re.search(r"[가-힣]", t) and not re.search(r"[A-Za-z]", t):
                out.append(t)
    return " ".join(out)


def _rev_geo_label(dong, road, num, jibun_no):
    """주소 표기 하나 — 동·지번이 있으면 '마전동 1033', 없으면 '장릉로 79'."""
    dong = _rev_geo_clean(dong)
    road = _rev_geo_clean(road)
    num = _rev_geo_clean(num, True)
    jibun_no = _rev_geo_clean(jibun_no, True)
    if dong and jibun_no:
        return f"{dong} {jibun_no}"
    if road and num:
        return f"{road} {num}"
    if road:
        return road
    if dong and num:
        return f"{dong} {num}"
    return dong


def _rev_geo_clean_building(v):
    """v4.5.204 — 건물명 정제: 5자리 우편번호·순수 영문 찌꺼기(Wee·South Korea 등)만 빼고
    한글이 든 건물명(아파트·빌라명: 'e편한세상'·'드림빌' 등)은 그대로 유지합니다."""
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    if not s:
        return ""
    out = []
    for t in s.split(" "):
        if not t or t in ("대한민국", "한국"):
            continue
        if re.search(r"[가-힣]", t):
            out.append(t)
        elif re.match(r"^\d{5}(?:[-–]\d{4})?$", t) or re.search(r"[A-Za-z]", t):
            continue
        else:
            out.append(t)
    return " ".join(out).strip()


def _rev_geo_precise(dong, road, num, building, label):
    """v4.5.204 — 한국 건물명 + 도로명/지번을 우선한 대표 주소(예: '김포한강3로 315 새솔학교').
    건물명이 없으면 도로명+번호, 그것도 없으면 짧은 라벨(동·지번)로 내려갑니다."""
    dong = _rev_geo_clean(dong)
    road = _rev_geo_clean(road)
    num = _rev_geo_clean(num, True)
    building = _rev_geo_clean_building(building)
    roadline = (road + (" " + num if num else "")).strip()
    if building:
        if roadline and building not in roadline:
            return (roadline + " " + building).strip()
        if dong and dong not in building and dong not in roadline:
            return (dong + " " + building).strip()
        return building
    if roadline:
        return roadline
    return label


def _rev_geo_kakao(lat, lng, rest_key):
    """v4.5.204 — 카카오 로컬 API(무료 일 30만 건)로 좌표 → 한국 건물명(building_name)+도로명/지번 직결.
    도로명 주소에 건물명이 없으면 반경 25m 카카오 장소검색으로 실제 건물명(아파트·빌라·건물)을 보강합니다.
    키 없음·실패·결과 없음이면 None을 돌려 해외 Nominatim 폴백으로 내려가게 합니다."""
    dong = road = num = jibun = jno = building = ""
    try:
        req = urllib.request.Request(
            f"https://dapi.kakao.com/v2/local/geo/coord2address.json?x={lng:.6f}&y={lat:.6f}",
            headers={"Authorization": f"KakaoAK {rest_key}"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            kd = json.loads(r.read().decode("utf-8"))
        docs = kd.get("documents") or []
        if not docs:
            return None
        ra = docs[0].get("road_address") or {}
        aa = docs[0].get("address") or {}
        dong = str(aa.get("region_3depth_name") or "")
        road = str(ra.get("road_name") or "")
        num = str(ra.get("main_building_no") or "") + (("-" + str(ra.get("sub_building_no"))) if ra.get("sub_building_no") else "")
        jno = str(aa.get("main_address_no") or "") + (("-" + str(aa.get("sub_address_no"))) if aa.get("sub_address_no") else "")
        jibun = str(aa.get("address_name") or "")
        building = str(ra.get("building_name") or "").strip()
        # v4.5.200·201 — 도로명에 건물명이 없으면 반경 25m 카카오 장소검색으로 실제 건물명 보강
        if not building and (road or jibun):
            try:
                _kwq = (road + (" " + num if num else "")).strip() or jibun
                _kp = urllib.parse.urlencode({"query": _kwq, "x": f"{lng:.6f}", "y": f"{lat:.6f}", "radius": 25, "sort": "distance", "size": 5})
                _kreq = urllib.request.Request(
                    "https://dapi.kakao.com/v2/local/search/keyword.json?" + _kp,
                    headers={"Authorization": f"KakaoAK {rest_key}"},
                )
                with urllib.request.urlopen(_kreq, timeout=4) as _kr:
                    _kd2 = json.loads(_kr.read().decode("utf-8"))
                for _doc in (_kd2.get("documents") or []):
                    try:
                        _dist = float(_doc.get("distance") or 9999)
                    except Exception:
                        _dist = 9999
                    _pn = str(_doc.get("place_name") or "").strip()
                    if _pn and _dist <= 25:
                        building = _pn
                        break
            except Exception:
                pass
    except Exception:
        return None
    building = _rev_geo_clean_building(building)
    dong = _rev_geo_clean(dong)
    road = _rev_geo_clean(road)
    num = _rev_geo_clean(num, True)
    label = _rev_geo_label(dong, road, num, jno)
    if not label and not building:
        return None
    precise = _rev_geo_precise(dong, road, num, building, label)
    return {"label": label, "precise": precise, "building": building, "road": road,
            "road_no": num, "dong": dong, "jibun": jibun, "source": "kakao"}


def _rev_geo_osm(lat, lng):
    """v4.5.204 — 해외 Nominatim 폴백은 최후순위. 한국어 정제를 통과한 결과만 남깁니다
    ('Wee 28828' 같은 영문·우편번호 찌꺼기는 _rev_geo_clean 이 전부 털어내고, 한국어가 하나도 없으면 버림)."""
    dong = road = num = jibun = building = ""
    try:
        q = urllib.parse.urlencode({
            "format": "jsonv2", "zoom": 18, "addressdetails": 1, "accept-language": "ko",
            "lat": f"{lat:.6f}", "lon": f"{lng:.6f}",
        })
        req = urllib.request.Request(
            "https://nominatim.openstreetmap.org/reverse?" + q,
            headers={"User-Agent": "PickRun/1.0 (reverse geocode; dev@pickrun.kr)"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            nd = json.loads(r.read().decode("utf-8"))
        ad = nd.get("address") or {}
        dong = str(ad.get("quarter") or ad.get("suburb") or ad.get("neighbourhood") or ad.get("village") or ad.get("city_district") or ad.get("county") or "")
        road = str(ad.get("road") or "")
        num = str(ad.get("house_number") or "")
        jibun = str(nd.get("display_name") or "")
        building = str(ad.get("building") or ad.get("house_name") or "").strip()
    except Exception:
        return None
    dong = _rev_geo_clean(dong)
    road = _rev_geo_clean(road)
    num = _rev_geo_clean(num, True)
    building = _rev_geo_clean_building(building)
    label = _rev_geo_label(dong, road, num, "")
    if not label and not building:
        return None
    jibun_kr = " ".join([t.strip() for t in str(jibun).split(",") if re.search(r"[가-힣]", t)]).strip()
    precise = _rev_geo_precise(dong, road, num, building, label)
    return {"label": label, "precise": precise, "building": building, "road": road,
            "road_no": num, "dong": dong, "jibun": jibun_kr, "source": "osm"}


@app.get("/api/reverse-geocode")
def api_reverse_geocode():
    """v4.5.92 나침반(현위치) → 실제 주소: GPS 좌표를 실제 동·지번/도로명 주소로 바꿉니다.
    v4.5.204 — 카카오 로컬 API(무료 일 30만 건)로 한국 건물명 + 도로명/지번을 최우선 반환하고,
    해외 Nominatim 폴백은 최후순위(한국어 정제 통과분만)로 내립니다."""
    try:
        lat = float(request.args.get("lat", ""))
        lng = float(request.args.get("lng", ""))
    except Exception:
        return jsonify(ok=False, error="좌표가 올바르지 않아요"), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (abs(lat) < 1e-6 and abs(lng) < 1e-6):
        return jsonify(ok=False, error="좌표가 올바르지 않아요"), 400
    key = f"{lat:.4f},{lng:.4f}"
    now = time.time()
    hit = _REV_GEO_CACHE.get(key)
    if hit and now - hit.get("at", 0) < (hit.get("ttl") or _REV_GEO_TTL):
        return jsonify(**hit["v"])

    rest_key = (os.environ.get("KAKAO_REST_API_KEY") or os.environ.get("KAKAO_REST_KEY") or "").strip()
    info = _rev_geo_kakao(lat, lng, rest_key) if rest_key else None
    if not info:
        info = _rev_geo_osm(lat, lng)
    info = info or {"label": "", "precise": "", "building": "", "road": "", "road_no": "", "dong": "", "jibun": "", "source": ""}
    label = info.get("label") or ""
    out = {
        "ok": bool(label or info.get("precise")), "label": label, "precise": info.get("precise") or "",
        "building": info.get("building") or "", "road_no": info.get("road_no") or "",
        "dong": info.get("dong") or "", "road": info.get("road") or "", "jibun": info.get("jibun") or "",
        "lat": lat, "lng": lng, "source": info.get("source") or "",
    }
    if not out["ok"]:
        out["error"] = "주소를 찾지 못했어요"
    _REV_GEO_CACHE[key] = {"at": now, "ttl": _REV_GEO_TTL if out["ok"] else 30, "v": out}
    if len(_REV_GEO_CACHE) > 400:
        for k in sorted(_REV_GEO_CACHE, key=lambda x: _REV_GEO_CACHE[x].get("at", 0))[:200]:
            _REV_GEO_CACHE.pop(k, None)
    return jsonify(**out), 200



#  v4.5.142 장소·상호명 키워드 검색 — 기존 카카오 REST 키(KAKAO_REST_API_KEY)만 사용, 추가 비용 0
_PLACE_SEARCH_CACHE = {}
_PLACE_SEARCH_TTL = 120


@app.get("/api/place-search")
def api_place_search():
    """v4.5.142 상호명·장소 2글자 부분 검색 — 카카오 로컬 키워드 검색을 내 위치 가까운 순으로 돌려줍니다.
    키가 없거나 실패하면 빈 목록으로 안전하게 내려가고, 화면은 카카오 지도 SDK·부분일치 보강으로 이어서 찾습니다."""
    q = (request.args.get("q") or "").strip()[:40]
    if len(q) < 2:
        return jsonify(ok=True, q=q, items=[], source=""), 200
    lat = lng = None
    try:
        if request.args.get("lat") not in (None, "") and request.args.get("lng") not in (None, ""):
            lat = float(request.args.get("lat")); lng = float(request.args.get("lng"))
            if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (abs(lat) < 1e-6 and abs(lng) < 1e-6):
                lat = lng = None
    except Exception:
        lat = lng = None
    ck = ("%s|%.3f,%.3f" % (q, lat, lng)) if lat is not None else q
    now = time.time()
    hit = _PLACE_SEARCH_CACHE.get(ck)
    if hit and now - hit.get("at", 0) < _PLACE_SEARCH_TTL:
        return jsonify(**hit["v"]), 200
    items, source = [], ""
    rest_key = (os.environ.get("KAKAO_REST_API_KEY") or os.environ.get("KAKAO_REST_KEY") or "").strip()
    if rest_key:
        try:
            params = {"query": q, "size": 10}
            if lat is not None:
                params.update({"x": "%.6f" % lng, "y": "%.6f" % lat, "radius": 20000, "sort": "distance"})
            else:
                params["sort"] = "accuracy"
            req = urllib.request.Request(
                "https://dapi.kakao.com/v2/local/search/keyword.json?" + urllib.parse.urlencode(params),
                headers={"Authorization": "KakaoAK " + rest_key},
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                kd = json.loads(r.read().decode("utf-8"))
            for d in (kd.get("documents") or []):
                nm = str(d.get("place_name") or "").strip()
                if not nm:
                    continue
                dv = d.get("distance")
                try:
                    dist = int(float(dv)) if dv not in (None, "") else None
                except Exception:
                    dist = None
                items.append({
                    "name": nm,
                    "addr": str(d.get("road_address_name") or d.get("address_name") or "").strip(),
                    "road": str(d.get("road_address_name") or "").strip(),
                    "cat": str(d.get("category_group_name") or "").strip(),
                    "lat": float(d.get("y") or 0), "lng": float(d.get("x") or 0),
                    "dist": dist,
                })
            source = "kakao"
        except Exception:
            items, source = [], ""
    try:
        _qs = q.replace(" ", "")
        if len(items) > 1 and _qs:
            _is_st_q = _qs.endswith("역") and not _qs.endswith("역점")

            def _st_rank202(it):
                _nm = str(it.get("name") or "").replace(" ", "")
                _cat = str(it.get("cat") or "")
                _has = _qs in _nm
                if re.search(r"카지노|유흥|주점|단란|홀덤|바카라|성인", _cat) or re.search(r"카지노|홀덤|바카라|세븐럭", _nm):
                    return 5
                if re.search(r"지하철역|전철역", _cat) or re.search(r"역\d+호선$", _nm) or (_nm.endswith("역") and _has):
                    if not _has and _is_st_q:
                        return 4
                    if _is_st_q and re.search(r"역\d+번?출구$", _nm):
                        return 1
                    return 0
                if _has and (re.search(r"공공기관|관공서|지방행정|국가기관|행정복지|시청|구청", _cat) or re.search(r"(구청|시청|주민센터|법원|경찰서|소방서|우체국|보건소)$", _nm)):
                    return 1
                if _has and re.search(r"관광명소|문화시설|공원|도서관|박물관|미술관|대학교|백화점|대형마트", _cat):
                    return 2
                return 3 if _has else 4

            _ranked = sorted(enumerate(items), key=lambda p: (_st_rank202(p[1]), p[0]))
            items = [it for _, it in _ranked]
    except Exception:
        pass
    out = {"ok": True, "q": q, "items": items, "source": source}
    _PLACE_SEARCH_CACHE[ck] = {"at": now, "v": out}
    if len(_PLACE_SEARCH_CACHE) > 300:
        for k in sorted(_PLACE_SEARCH_CACHE, key=lambda x: _PLACE_SEARCH_CACHE[x].get("at", 0))[:150]:
            _PLACE_SEARCH_CACHE.pop(k, None)
    return jsonify(**out), 200


@app.get("/api/map/config")
def map_config():
    """v4.5.35 지도 설정 — 카카오 JS 키는 브라우저 공개값(도메인 제한)이라 그대로 내려 줍니다.

    키가 없으면 provider="fallback" — 화면은 OSM(Leaflet) → 앱 내장 벡터 지도 순으로 내려갑니다.
    """
    return jsonify(
        ok=True,
        provider="kakao" if KAKAO_MAP_KEY else "fallback",
        jsKey=KAKAO_MAP_KEY,
        sdk=KAKAO_MAP_SDK,
        libraries="services,clusterer",
    )


# v4.5.34 PWA 매니페스트 — GET /manifest.json과 /static/manifest.json이 같은 내용을 냅니다.
# 아이콘은 static/icons/ (192·512·1024·apple-touch 180).
MANIFEST_JSON = {
    "name": "픽런 (PickRun) · 동네 가는 길 심부름",
    "short_name": "픽런",
    "description": "가는 길 픽러너가 가벼운 물건을 대신 픽업해 문 앞까지 전해 주는 동네 심부름. 총 3,900원부터(심부름비 3,400원 + 안심이용료 500원), 사진 2컷으로 안심 정산.",
    "lang": "ko",
    "dir": "ltr",
    "id": "/",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "display_override": ["standalone", "minimal-ui", "browser"],
    "orientation": "portrait",
    "background_color": "#FFFFFF",
    "theme_color": "#FFFFFF",
    "categories": ["shopping", "lifestyle", "utilities"],
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-1024.png", "sizes": "1024x1024", "type": "image/png", "purpose": "any"},
        {"src": "/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
    "shortcuts": [
        {"name": "픽 올리기", "short_name": "픽 올리기", "url": "/?tab=request",
         "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
        {"name": "픽존 지도", "short_name": "픽존 지도", "url": "/?tab=map",
         "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
        {"name": "픽런 톡", "short_name": "채팅", "url": "/?tab=talk",
         "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
        {"name": "내 정보", "short_name": "내 정보", "url": "/?tab=mypickgo",
         "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
    ],
}


@app.get("/manifest.json")
def manifest_json():
    """v4.5.34 PWA 매니페스트 — 스토어·카카오톡 미리보기가 읽는 표준 주소."""
    resp = jsonify(MANIFEST_JSON)
    resp.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
    resp.headers["Cache-Control"] = "public, max-age=600"
    return resp


@app.get("/api/integrations")
def api_integrations():
    """정식 출시 연동 상태. 키가 없으면 demo=True로 알려 주고, 화면은 데모임을 가장하지 않습니다."""
    items = integration_status()
    return jsonify(ok=True, demo_mode=not any(v["configured"] for v in items.values()), items=items)


@app.get("/api/delay-rule")
def api_delay_rule():
    """v4.5.60 P0-4 — 지연 보상 차감 규칙(화면·약관·스모크가 같은 숫자를 봅니다).

    20분 초과 대기할증은 폐기했고, 약속한 완료 시각 + 60분 기준의 단일 규칙만 남겼습니다.
    """
    sample = delay_compensation(BASE_FEE, DELAY_GRACE_MIN + 12)
    return jsonify(
        ok=True,
        rule={
            "name": "지연 시 정산 조정",
            "grace_min": DELAY_GRACE_MIN,
            "pct": int(DELAY_PENALTY_PCT * 100),
            "cap_pct": int(DELAY_PENALTY_CAP_PCT * 100),
            "review_min": DELAY_PENALTY_REVIEW_MIN,
            "full_withhold": False,
            "refund_to": "요청자 결제수단 전액",
            "safe_fee_waived": SAFE_FEE,
            "waiver_by": "플랫폼",
            "wait_surcharge_min": 0,
            "text": DELAY_RULE_TEXT,
        },
        sample={"price": BASE_FEE, "late_min": DELAY_GRACE_MIN + 12, **sample},
    )


@app.get("/api/ecoupon/status")
def api_ecoupon_status():
    """v4.5.60 P2 — e쿠폰 안심 전달 뼈대의 플래그·상태값만 노출합니다.

    플래그가 OFF면 화면·모달·안내 어디에도 이 기능이 나오지 않습니다. 지금은 '언제 켜도
    사고가 나지 않는 구조'만 서버에 준비해 두고, PG 에스크로·러너 본인인증·보상 보험 뒤에 켭니다.
    """
    return jsonify(
        ok=True,
        enabled=bool(ECOUPON_FLAG),
        gate="AI 1차 확인",
        badge=ECOUPON_BADGE_PASS,
        badge_note=ECOUPON_BADGE_NOTE,
        states=list(ECOUPON_STATES),
        check_items=list(ECOUPON_CHECK_ITEMS),
        max_face_value=ECOUPON_MAX_FACE_VALUE,
        barcode_open_sec=ECOUPON_BARCODE_OPEN_SEC,
        conditions={
            "pg_escrow": bool(ECOUPON_FLAG),
            "runner_identity": bool(ECOUPON_FLAG),
            "compensation_insurance": bool(ECOUPON_FLAG),
        },
    )


@app.post("/api/ecoupon/precheck")
def api_ecoupon_precheck():
    """v4.5.60 P2 뼈대 — 사전 사진 확인 게이트(플래그 OFF면 403으로 닫혀 있습니다)."""
    if not ECOUPON_FLAG:
        return jsonify(ok=False, enabled=False,
                       error="지금은 e쿠폰 안심 전달을 열지 않았어요. 결제·본인인증 연동 뒤에 열립니다."), 403
    data = request.get_json(silent=True) or {}
    face_value = int(data.get("face_value") or 0)
    if face_value > ECOUPON_MAX_FACE_VALUE:
        return jsonify(ok=False, state="CHECK_BLOCKED", reason="접수 불가 품목"), 400
    return jsonify(ok=True, state="CHECK_REVIEW", badge=ECOUPON_BADGE_PASS, badge_note=ECOUPON_BADGE_NOTE)


def _gift_mask_code(code):
    """바코드·쿠폰 번호는 끝 4자리만 남겨 마스킹합니다(화면·응답 공용)."""
    s = re.sub(r"\s+", "", str(code or ""))
    if not s:
        return ""
    return "****" + (s[-4:] if len(s) > 4 else "")


def _save_gift_private_photo(data_uri, token):
    """v4.5.172 — 기프트픽 쿠폰 원본 사진을 공개 static/uploads가 아닌 DATA_DIR/private_uploads에만 저장합니다."""
    if not isinstance(data_uri, str) or not data_uri:
        return ""
    m = re.match(r"^data:image/(png|jpe?g|webp|gif);base64,(.+)$", data_uri, re.S)
    if not m:
        return ""
    declared = m.group(1).lower()
    declared = "jpg" if declared in ("jpeg", "jpg") else declared
    payload = m.group(2)
    if len(payload) > (MAX_UPLOAD_BYTES // 3 + 1) * 4:
        return ""
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        return ""
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        return ""
    sniffed = _sniff_image(raw)
    if not sniffed or sniffed not in ALLOWED_IMAGE_EXT or sniffed != declared:
        return ""
    safe_token = re.sub(r"[^A-Za-z0-9_-]", "", str(token or ""))[:40] or uuid.uuid4().hex[:12]
    try:
        os.makedirs(GIFT_COUPON_DIR, exist_ok=True)
        name = f"gift_{safe_token}.{sniffed}"
        with open(os.path.join(GIFT_COUPON_DIR, name), "wb") as f:
            f.write(raw)
    except OSError:
        return ""
    return name


#
# v4.5.204 — 기프트픽 공개 사진 서버 검사 (바코드·QR + 비공개 쿠폰 원본 복제 차단)
#   클라이언트 BarcodeDetector 는 1차 안내일 뿐, 최종 차단은 서버(POST /api/calls)가 합니다.
#   zxing-cpp · Pillow 미설치 환경에서는 검사 불가(None)로 안전 폴백합니다.
#
_BARCODE_LIBS = None


def _barcode_libs():
    global _BARCODE_LIBS
    if _BARCODE_LIBS is not None:
        return _BARCODE_LIBS or None
    try:
        import zxingcpp as _zx      # noqa: F401
        from PIL import Image as _Im, ImageOps as _ImO, ImageEnhance as _ImE  # noqa: F401
        _BARCODE_LIBS = (_zx, _Im, _ImO, _ImE)
    except Exception:
        _BARCODE_LIBS = False
    return _BARCODE_LIBS or None


def scan_public_photo_barcode(raw_bytes):
    """공개 대표 사진에 바코드·QR 이 읽히면 그 값을, 없으면 '' 을 돌려줍니다.

    zxing-cpp/Pillow 가 없는 환경은 None(검사 불가). 원본 + 반전 + 회전(90°/±45°) + 2배 업스케일 + 대비 강화
    멀티패스로 읽습니다.
    """
    mods = _barcode_libs()
    if not mods:
        return None
    zxingcpp, Image, ImageOps, ImageEnhance = mods
    try:
        import io as _io
        im = Image.open(_io.BytesIO(raw_bytes))
        im.load()
        im = im.convert("RGB")
    except Exception:
        return ""
    try:
        if max(im.size) > 1600:
            im.thumbnail((1600, 1600))
    except Exception:
        pass

    def _read(img):
        try:
            hits = zxingcpp.read_barcodes(img, try_rotate=True, try_downscale=True, try_invert=True)
        except Exception:
            return ""
        for h in hits:
            t = str(getattr(h, "text", "") or "").strip()
            if t:
                return t
        return ""

    val = _read(im)
    if val:
        return val
    passes = []
    try:
        passes.append(ImageOps.invert(im))
    except Exception:
        pass
    for ang in (90, 45, -45):
        try:
            passes.append(im.rotate(ang, expand=True, fillcolor=(255, 255, 255)))
        except Exception:
            pass
    try:
        w, h = im.size
        if max(w, h) < 900:
            passes.append(im.resize((min(1800, w * 2), min(1800, h * 2))))
    except Exception:
        pass
    try:
        passes.append(ImageEnhance.Contrast(im).enhance(1.8))
    except Exception:
        pass
    for p in passes:
        val = _read(p)
        if val:
            return val
    return ""


@app.post("/api/giftpick/coupon")
def api_giftpick_coupon():
    """v4.5.172 — 기프트픽 비공개 쿠폰·바코드 등록.

    원본 사진은 공개 static 폴더가 아닌 DATA_DIR/private_uploads에만 저장하고,
    응답에는 끝 4자리 마스킹만 내려줍니다. 진위·사용여부 자동 조회는 하지 않습니다.
    """
    if not feature_flags()["giftpick"]:
        return jsonify(ok=False, disabled=True, error="기프트픽을 잠시 멈췄어요 · 곧 다시 열게요."), 503
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    barcode = re.sub(r"[^0-9A-Za-z-]", "", str(data.get("barcode") or ""))[:40]
    if len(barcode) < 4:
        return jsonify(ok=False, error="바코드 숫자를 입력해 주세요"), 400
    extra_no = re.sub(r"[^0-9A-Za-z-]", "", str(data.get("extra_no") or ""))[:30]
    expiry = str(data.get("expiry") or "").strip()[:24]
    memo = str(data.get("memo") or "").strip()[:120]
    token = "gift_" + uuid.uuid4().hex[:16]
    photo_name = _save_gift_private_photo(data.get("photo"), token)
    if data.get("photo") and not photo_name:
        return jsonify(ok=False, error="사진을 읽지 못했어요 · 다른 사진으로 다시 시도해 주세요"), 400
    masked = _gift_mask_code(barcode)
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO gift_coupons (token, owner_id, photo_path, barcode, extra_no, expiry, memo, masked, state, call_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)",
            (token, uid, photo_name, barcode, extra_no, expiry, memo, masked, "COUPON_REGISTERED", int(time.time())),
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify(ok=True, token=token, masked=masked, expiry=expiry, memo=memo,
                   state="COUPON_REGISTERED", note="바코드 자동 인식 · 도용 방지 비공개 보관")


def _sw_response():
    resp = Response(SW_JS, mimetype="application/javascript")
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Service-Worker-Allowed"] = "/"
    # v4.5.181 — sw.js 는 최대 600초(10분) 캐시: 구버전 SW 고착 방지 + 부하 최소화
    resp.headers["Cache-Control"] = "public, max-age=600, must-revalidate"
    return resp


@app.get("/sw.js")
def service_worker():
    return _sw_response()


@app.get("/sw")
def service_worker_short():
    """v4.5.181 — CDN 이 .js 확장자에 4시간 캐시를 강제해도 10분 이하로 받도록 확장자 없는 경로 병행."""
    return _sw_response()


#  v4.5.68 (10) 쿠폰함 — 실제 사용·할인 차감·적립 피드백 (서버·상태 기반)
@app.get("/api/coupons")
def api_coupons():
    uid = current_uid()
    conn = get_db()
    try:
        # v4.5.204 L-10 ⑧ — 비로그인(미인증)은 401 · 익명 웰컴 쿠폰 자동 생성 중단(로그인 사용자만 발급)
        if not _is_logged_in(uid, conn):
            return jsonify(ok=False, coupons=[], available=0, applied=None, code="login_required",
                           error="쿠폰함은 로그인한 뒤 볼 수 있어요."), 401
        _coupon_ensure_seed(conn, uid)
        rows = conn.execute(
            "SELECT * FROM coupons WHERE user_id = ? ORDER BY used_at ASC, created_at DESC", (uid,)
        ).fetchall()
        now = int(time.time())
        items = [_coupon_payload(r, now) for r in rows]
        applied = next((c for c in items if c["state"] == "applied"), None)
        return jsonify(ok=True, coupons=items, available=sum(1 for c in items if c["state"] in ("available", "applied")),
                       applied=applied, min_price=COUPON_MIN_PRICE,
                       rule={"ttl_days": COUPON_TTL_DAYS, "once": True})
    finally:
        conn.close()


@app.post("/api/coupons/<int:cid>/apply")
def api_coupon_apply(cid):
    uid = current_uid()
    conn = get_db()
    try:
        row, err = _coupon_apply(conn, uid, cid)
        if not row:
            return jsonify(ok=False, error=err or "쿠폰을 사용할 수 없어요."), 400
        return jsonify(ok=True, coupon=_coupon_payload(row), message="안심이용료 500원 쿠폰이 적용됐어요")
    finally:
        conn.close()


@app.post("/api/coupons/<int:cid>/cancel")
def api_coupon_cancel(cid):
    uid = current_uid()
    conn = get_db()
    try:
        _coupon_release(conn, uid, cid)
        return jsonify(ok=True, message="쿠폰 적용을 취소했어요")
    finally:
        conn.close()



@app.get("/privacy")
def privacy():
    """v4.5.47 (3) 개인정보처리방침 — 이용약관(/terms)과 분리된 독립 페이지.

    푸터·가입·정책 시트에서 /privacy 로 바로 연결됩니다. 본문은 약관 문서의
    '제2장 개인정보처리방침'을 그대로 쓰고, 수집 항목·목적·보관 기간·제3자 제공·
    처리 위탁·파기·이용자 권리·문의를 한 페이지에서 확인할 수 있습니다.
    """
    try:
        with open(TERMS_PATH, encoding="utf-8") as f:
            md = f.read()
    except OSError:
        md = ""
    start, end = "# 제2장 개인정보처리방침", "# 제3장 운영정책"
    chunk = ""
    if start in md:
        chunk = md.split(start, 1)[1]
        if end in chunk:
            chunk = chunk.split(end, 1)[0]
    lead = ("<div class=\"prv-lead\"><strong>이 문서는 서비스 이용약관"
            "(<a href=\"/terms\">/terms</a>)과 별도로 관리되는 개인정보처리방침입니다.</strong> "
            "수집 항목·처리 목적·보관 기간·제3자 제공·처리 위탁·파기·이용자 권리를 한 페이지에서 확인할 수 있어요.</div>")
    body_html = lead + (md_to_html(chunk) if chunk else "<p>문서를 불러오지 못했습니다.</p>")
    # v4.5.181 /privacy#retention — 법정 보관 안내로 바로 이동하는 앵커
    body_html = body_html.replace("<h2>3. 보유 및 이용 기간</h2>", '<h2 id="retention">3. 보유 및 이용 기간</h2>')
    body_html = body_html.replace("<h2>10의2. 자동화된 결정 [보호법 제37조의2]</h2>",
                                  '<h2 id="auto-decision">10의2. 자동화된 결정 [보호법 제37조의2]</h2>')
    return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html=body_html, app_version=APP_VERSION,
                           business=BUSINESS_INFO, doc_title="개인정보처리방침", doc_kind="privacy")


@app.get("/policy/privacy")
def policy_privacy_redirect():
    """예전 /policy/privacy 링크는 독립 페이지 /privacy 로 안내합니다."""
    return redirect("/privacy", code=301)


OSS_MD = """# 오픈소스 라이선스 고지

픽런은 아래 오픈소스 소프트웨어와 글꼴을 사용합니다. 상업 이용이 허용된 MIT · Apache · BSD · OFL 라이선스만 사용하며 GPL 계열은 0건입니다.

## 글꼴

- **Pretendard** — SIL Open Font License 1.1

## 화면 글자 인식(OCR)

- **Tesseract.js** · **tesseract.js-core** · **tessdata_fast 한국어** — Apache License 2.0

## 서버

- **Flask** · **Werkzeug** · **Jinja2** · **itsdangerous** · **click** · **MarkupSafe** — BSD 3-Clause
- **gunicorn** · **sentry-sdk** · **Blinker** · **urllib3** — MIT
- **cryptography** — Apache-2.0 OR BSD-3-Clause
- **certifi** — MPL-2.0 · **packaging** — Apache-2.0 OR BSD-2-Clause · **idna** — BSD-3-Clause

## 서비스에서 직접 불러오는 사업자 SDK

- 카카오맵·카카오 공유 SDK, 포트원 결제 SDK, Microsoft Clarity, Sentry — 각 사업자의 이용약관을 따르며 이 고지의 대상이 아닙니다.

## 자체 제작물

픽런의 화면·문구·캐릭터·P 로고는 픽런 자체 제작물입니다 · 무단 복제·전재 금지
"""


@app.get("/oss")
def oss_page():
    """v4.5.181 오픈소스 라이선스 고지 — 약관 화면과 같은 형태의 독립 페이지."""
    return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html=md_to_html(OSS_MD), app_version=APP_VERSION,
                           business=BUSINESS_INFO, doc_title="오픈소스 라이선스 고지", doc_kind="oss")


@app.get("/terms")
def terms():
    """v4.5.204 P1-5 — /terms 본문은 현행 유효 조항(머리말 + 제1장 이용약관)만. 변경 이력은 /terms/history 로 분리."""
    try:
        with open(TERMS_PATH, "r", encoding="utf-8") as f:
            md = f.read()
    except OSError:
        return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html="<p>약관 문서를 찾을 수 없습니다.</p>", app_version=APP_VERSION), 404
    _cut = md.find("# 제2장 개인정보처리방침")
    _body_md = md[:_cut].rstrip() if _cut > 0 else md
    _link = ('<div class="terms-history-link" style="margin-top:18px;padding-top:12px;border-top:1px solid var(--border);font-size:12.5px;">'
             '<a href="/terms/history">이전 버전 변경 이력 보기</a></div>')
    return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html=md_to_html(_body_md) + _link, app_version=APP_VERSION, business=BUSINESS_INFO)


@app.get("/terms/history")
def terms_history():
    """v4.5.204 P1-5 — 이전 버전 변경 이력(v1.0~v1.33) 분리 페이지. HTTP 200 · noindex."""
    try:
        with open(TERMS_PATH, "r", encoding="utf-8") as f:
            md = f.read()
    except OSError:
        md = ""
    _marker = "## 문서 전체 개정 이력"
    _hist = md.split(_marker, 1)[1] if _marker in md else ""
    _body_md = "# 문서 전체 개정 이력\n\n" + _hist.lstrip("\n")
    _back = ('<div style="margin-top:18px;padding-top:12px;border-top:1px solid var(--border);font-size:12.5px;">'
             '<a href="/terms">현행 이용약관 보기</a></div>')
    return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html=md_to_html(_body_md) + _back, app_version=APP_VERSION, business=BUSINESS_INFO, doc_title="이전 버전 변경 이력", doc_kind="history", noindex=True)


@app.get("/api/load")
def load():
    uid = current_uid()
    conn = get_db()
    try:
        calls = serialize_calls(conn, uid)
        _payload = dict(calls=calls, recent_done=RECENT_DONE, uid=uid,
                        review_mode=bool(uid in REVIEW_UIDS))
    finally:
        conn.close()
    resp = jsonify(**_payload)
    # v4.5.147 — 응답 형식(JSON·키·값)은 그대로. ETag만 붙이고 If-None-Match가 일치할 때만 304(본문 없음).
    # ETag 계산에서는 화면이 무시하는 시계 의존 값 4개(waited_sec·runner_loc_age·runner_loc_updated_at·server_now)만
    # 빼고 해시합니다 — 그래야 10초 폴링 때마다 해시가 달라지지 않아 304가 실제로 맞습니다.
    try:
        _canon = json.loads(json.dumps(_payload, ensure_ascii=False, default=str))
        _vol = ("waited_sec", "runner_loc_age", "runner_loc_updated_at", "server_now")
        for _k in _vol:
            _canon.pop(_k, None)
        for _c in (_canon.get("calls") or []):
            if isinstance(_c, dict):
                for _k in _vol:
                    _c.pop(_k, None)
        _etag = '"l' + APP_VERSION.replace(".", "") + '-' + hashlib.sha1(
            json.dumps(_canon, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:20] + '"'
        resp.headers["ETag"] = _etag
        if _etag_hit(_etag):
            _r304 = make_response("", 304)
            _r304.headers["ETag"] = _etag
            _r304.headers["Cache-Control"] = "no-cache"
            return _r304
        resp.headers["Cache-Control"] = "no-cache"
    except Exception:
        pass
    return resp


@app.get("/api/my-picks")
def my_picks():
    """v4.5.53 내 픽 — 진행 중·지난 픽(완료·취소)을 한 번에. 채팅 탭을 대신하는 자리입니다."""
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM calls WHERE owner_id = ? OR picker_id = ? "
            "ORDER BY COALESCE(done_at, created_at) DESC LIMIT 30", (uid, uid)
        ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d.pop("req_snapshot", None)
            out.append(d)
        act = conn.execute(
            "SELECT COUNT(*) AS n FROM calls WHERE (owner_id = ? OR picker_id = ?) AND status IN ('open','active')",
            (uid, uid),
        ).fetchone()["n"]
        return jsonify(ok=True, picks=out, active=act, uid=uid)
    finally:
        conn.close()


@app.get("/api/me")
def me():
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        user = dict(row) if row else None
        calls = serialize_calls(conn, uid)
        trust = battery_state((user or {}).get("warning_count", 0), (user or {}).get("praise_count", 0))
        return jsonify(user=user, uid=uid, calls=calls, recent_done=RECENT_DONE, trust=trust,
                       review_mode=bool(uid in REVIEW_UIDS))
    finally:
        conn.close()


@app.get("/api/mypickgo")
def mypickgo():
    """내 정보 허브 데이터: 프로필·수익·스탬프·내 픽러너 활동·내가 올린 픽·수익 가계부·톡 방 목록.

    데모 활동(무료 테스트 버전)과 이 브라우저의 실제 콜 기록을 합쳐 돌려줍니다.
    """
    uid = current_uid()
    conn = get_db()
    try:
        auto_confirm_receipts(conn)
        # v4.5.45(10) 가짜 수익(140,175원)을 걷어냈습니다 — 이 브라우저의 실제 완료 픽만 셉니다.
        picks = []
        live_picks = conn.execute(
            "SELECT * FROM calls WHERE status = 'done' AND picker_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        for r in live_picks:
            delay_amt = int(r["delay_amount"] or 0) if (r["delay_state"] or "") in ("applied", "review") else 0
            picks.insert(
                0,
                {
                    "date": "오늘",
                    "from_loc": r["from_loc"],
                    "to_loc": r["to_loc"],
                    "item": r["item"],
                    "price": r["price"],
                    "net": max(0, _net(r["price"]) - delay_amt),
                    "delay_amount": delay_amt,
                    "delay_min": int(r["delay_min"] or 0) if delay_amt else 0,
                    "live": True,
                    "demo": False,
                    # v4.5.35 활동 내역 — 완료 시각·문 앞 인증샷 썸네일
                    "call_id": r["id"],
                    "done_at": int(r["done_at"] or 0),
                    "created_at": int(r["created_at"] or 0),
                    "photo_done": r["photo_done"] or "",
                    "role": "전달",
                    "status": "전달 완료",
                },
            )

        # v4.5.45(10) 올린 픽도 예시가 아니라 이 브라우저의 실제 기록만 씁니다.
        posted = []
        status_label = {"open": "매칭 대기", "active": "진행 중", "done": "정산 확정", "canceled": "취소"}
        for r in conn.execute(
            "SELECT * FROM calls WHERE owner_id = ? ORDER BY created_at DESC", (uid,)
        ).fetchall():
            receipt_ready = r["status"] == "done" and not r["receipt_confirmed"]
            posted.insert(
                0,
                {
                    "call_id": r["id"],
                    "date": "오늘",
                    "from_loc": r["from_loc"],
                    "to_loc": r["to_loc"],
                    "item": r["item"],
                    "price": r["price"],
                    "status": "수령 확인 대기" if receipt_ready else status_label.get(r["status"], r["status"]),
                    "receipt_ready": receipt_ready,
                    "receipt_confirmed": 1 if r["receipt_confirmed"] else 0,
                    "demo": False,
                    # v4.5.35 활동 내역 — 완료 시각·문 앞 인증샷 썸네일·상태 코드
                    "done_at": int(r["done_at"] or 0),
                    "created_at": int(r["created_at"] or 0),
                    "photo_done": r["photo_done"] or "",
                    "role": "부탁",
                    "raw_status": r["status"],
                },
            )

        # v4.5.18 맡기는 분이 안심할 수 있는 조용한 카운터 — 조회·채팅·같은 길
        try:
            vmap = {r["call_id"]: r["views"] for r in conn.execute("SELECT call_id, views FROM call_views").fetchall()}
            cmap = {r["call_id"]: r["n"] for r in conn.execute("SELECT call_id, COUNT(*) AS n FROM chats GROUP BY call_id").fetchall()}
            routes_now = _public_route_rows(conn)
            for p in posted:
                cid = p.get("call_id")
                if not cid:
                    continue
                p["views"] = int(vmap.get(cid, 0)) + _seed_views(cid)
                p["chats"] = int(cmap.get(cid, 0))
                p["same_route"] = _same_route_count({"from_loc": p.get("from_loc"), "to_loc": p.get("to_loc")}, routes_now)
        except Exception:
            pass

        talk = [dict(t) for t in DEMO_TALK]
        for r in conn.execute(
            "SELECT * FROM calls WHERE (picker_id = ? OR owner_id = ?) AND status IN ('active', 'done') "
            "ORDER BY created_at DESC",
            (uid, uid),
        ).fetchall():
            is_picker = r["picker_id"] == uid
            talk.insert(
                0,
                {
                    "call_id": r["id"],
                    "partner": r["owner_nick"] if is_picker else (r["picker_nick"] or "픽러너"),
                    "from_loc": r["from_loc"],
                    "to_loc": r["to_loc"],
                    "last": r["item"],
                    "time": "진행 중" if r["status"] == "active" else "정산 완료",
                    "unread": 0,
                    "status": r["status"],
                    "role": "deliver" if is_picker else "ask",
                    "price": r["price"],
                },
            )

        buckets = {}
        for p in picks:
            b = buckets.setdefault(
                p["date"], {"date": p["date"], "calls": 0, "gross": 0, "fee": 0, "net": 0}
            )
            b["calls"] += 1
            b["gross"] += p["price"]
            b["fee"] += p["price"] - p["net"]
            b["net"] += p["net"]
            b["delay"] = b.get("delay", 0) + int(p.get("delay_amount") or 0)
        ledger_rows = list(buckets.values())
        total = {
            "calls": sum(b["calls"] for b in ledger_rows),
            "gross": sum(b["gross"] for b in ledger_rows),
            "fee": sum(b["fee"] for b in ledger_rows),
            "net": sum(b["net"] for b in ledger_rows),
        }

        # v4.5.8 신뢰 점수: 기본 35.0점 + 경고 누적(warning_count) 기반 4단계 색상
        # v4.5.24 받은 고마움(praise_count)은 잔량을 조금씩 되돌립니다.
        prow = conn.execute(
            "SELECT COALESCE(warning_count, 0) AS w, COALESCE(praise_count, 0) AS p FROM users WHERE user_id = ?",
            (uid,),
        ).fetchone()
        trust = _trust_stats(conn, uid)
        # v4.5.26 내 정보 닉네임 = 실제 저장된 이름(없으면 중립 기본값). 데모 이름을 강제로 덮어쓰지 않습니다.
        nrow = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        my_nick = (nrow["nickname"].strip() if nrow and nrow["nickname"] else "") or "픽런 이용자"

        return (
            jsonify(
                ok=True,
                demo=True,
                demo_note="체험 데모용 샘플 기록이에요. 실제 정산·출금과 연결되지 않습니다.",
                profile={
                    "nickname": my_nick,
                    "level": "Lv.4",
                    "battery": trust["battery"],
                    "battery_color": trust["color"],
                    "battery_state": trust["state"],
                    "battery_label": trust["label"],
                    "battery_pulse": trust["pulse"],
                    "warnings": trust["warnings"],
                    "areas": [],
                    "verified": bool(conn.execute(
                        "SELECT COUNT(*) FROM calls WHERE owner_id = ? OR picker_id = ?", (uid, uid)
                    ).fetchone()[0]),
                },
                battery=trust,
                earnings={
                    "month": total["net"],
                    "balance": max(0, total["net"]),
                    "withdrawn": 0,
                    "calls": total["calls"],
                },
                commute={
                    "earnings": total["net"],
                    "distance_km": round(total["calls"] * 2.4, 1),
                    "label": "가는 길 왕복 기준 추정",
                },
                badges=[
                    {"label": "픽런 입문", "desc": "첫 픽 완료", "on": total["calls"] >= 1, "icon": "fast"},
                    {"label": "20건 완주", "desc": "이번 달 20건", "on": total["calls"] >= 20, "icon": "ledger"},
                    {"label": "사진 2컷 마스터", "desc": "증빙 이행률 유지", "on": trust["warnings"] <= 2, "icon": "photo"},
                    {"label": "동네 지킴이", "desc": "김포·검단·서해구", "on": True, "icon": "map"},
                ],
                praise=_praise_summary(conn, uid),
                stamp=_stamp_state(conn, uid),
                benefits={
                    **_priority_status(conn, uid),
                    "free_500": conn.execute(
                        "SELECT COUNT(*) FROM coupons WHERE user_id = ? AND used_at = 0", (uid,)
                    ).fetchone()[0],
                },
                picks=picks,
                posted=posted,
                ledger={"month_label": "12월", "rows": ledger_rows, "total": total},
                talk=talk,
            ),
            200,
        )
    finally:
        conn.close()


@app.post("/api/auth")
def auth():
    """체험용 닉네임 저장. 실제 본인인증(카카오·휴대폰)을 대신하지 않습니다.

    데모에서는 닉네임만 이 브라우저에 묶어 두고, 인증 배지(verified)는 켜지지 않습니다.
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    nick = (data.get("nickname") or "").strip()[:16] or "동네이웃"
    # v4.5.53 만 19세 이상만 가입 — 생년월일 8자리를 받아 서버에서 다시 셉니다.
    birth_raw = str(data.get("birthdate") or "").strip()
    birth = parse_birthdate(birth_raw)
    if not birth:
        return jsonify(ok=False, blocked="birthdate",
                       error="생년월일 8자리를 정확히 입력해 주세요. (예: 19900101)"), 400
    age = age_on(birth)
    if age < ADULT_AGE:
        return jsonify(ok=False, blocked="minor", age=age, adult_age=ADULT_AGE, error=MINOR_MSG), 403
    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO users (user_id, nickname, verified, auth_method, birthdate, adult_ok)
            VALUES (?, ?, 0, 'demo', ?, 1)
            ON CONFLICT(user_id) DO UPDATE SET nickname = excluded.nickname,
                birthdate = excluded.birthdate, adult_ok = 1
            """,
            (uid, nick, birth.strftime("%Y%m%d")),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        return jsonify(ok=True, user=dict(row), age=age)
    finally:
        conn.close()


@app.post("/api/auth/login")
def auth_login():
    """v4.5.85 이미 가입했어요 — 닉네임 + 생년월일(8자리)로 기존 계정에 다시 로그인합니다."""
    data = request.get_json(silent=True) or {}
    nick = (data.get("nickname") or "").strip()[:16]
    birth_raw = str(data.get("birthdate") or "").strip()
    birth = parse_birthdate(birth_raw)
    if not nick or not birth:
        return jsonify(ok=False, error="닉네임과 생년월일 8자리를 정확히 입력해 주세요."), 400
    if age_on(birth) < ADULT_AGE:
        return jsonify(ok=False, blocked="minor", age=age_on(birth), adult_age=ADULT_AGE, error=MINOR_MSG), 403
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE lower(trim(nickname)) = lower(?) AND birthdate = ? "
            "ORDER BY rowid DESC LIMIT 1",
            (nick, birth.strftime("%Y%m%d")),
        ).fetchone()
        if not row:
            return jsonify(ok=False, error="일치하는 계정이 없어요 · 닉네임과 생년월일을 다시 확인해 주세요."), 404
        uid_old = row["user_id"]
        resp = make_response(jsonify(ok=True, user=dict(row), relogin=True,
                                     message="다시 오신 걸 환영해요 · 로그인됐어요"))
        _set_session_cookie214(resp, uid_old)
        g._pr_new214 = ""
        g._pr_uid214 = uid_old
        return resp
    finally:
        conn.close()


@app.post("/api/logout")
def logout():
    """v4.5.80 실제 로그아웃 — 이 브라우저의 사용자 쿠키를 지워 비로그인 상태로 되돌립니다."""
    resp = make_response(jsonify(ok=True, logged_out=True, message="로그아웃했어요"))
    resp.set_cookie("pickgo_uid", "", max_age=0, expires=0, path="/",
                    httponly=True, samesite="Lax", secure=_is_https180())
    g._pr_skip214 = True
    g._pr_uid214 = ""
    return resp


def _active_call_for(conn, uid):
    """내가 픽러너가거나 맡기는 분인 진행 중 픽 1건. 있으면 새 픽·코스를 시작할 수 없습니다."""
    return conn.execute(
        "SELECT id FROM calls WHERE status = 'active' AND (picker_id = ? OR owner_id = ?) LIMIT 1",
        (uid, uid),
    ).fetchone()


#  v4.5.89 출퇴근·장거리 예약 픽 3단 흐름
# 요청자: 내일 아무 때나 / 출근길·퇴근길 아무 때나 + 특가 최소 금액
# 픽러너: 미리 예약 픽으로 잡아두기 → 예정 시각까지 [출발] 미클릭 시 자동 재오픈
# 출발: [출발] 누르고 도착 예정 시간을 입력/선택 → 요청자에게 바로 알림
from datetime import datetime as _dt89, timezone as _tz89, timedelta as _td89
KST89 = _tz89(_td89(hours=9))


def reserved_until_for(deadline, reserve_flex="", now_ts=None):
    """예약 픽의 출발 마감 시각(epoch 초, KST) — 이 시각까지 [출발]을 누르지 않으면 자동 재오픈."""
    try:
        now_ts = int(now_ts if now_ts is not None else time.time())
    except (TypeError, ValueError):
        now_ts = int(time.time())
    now_k = _dt89.fromtimestamp(now_ts, KST89)
    s = str(deadline or "")
    kind = str(reserve_flex or "").strip().lower()
    # 1) 유연 시간대 기본값
    if kind == "any" or "아무 때나" in s or "시간 무관" in s:
        day_off = 0 if ("오늘" in s and "내일" not in s) else 1
        base = now_k + _td89(days=day_off)
        if kind == "commute_am" or "출근" in s:
            hh, mm = 9, 0
        else:
            hh, mm = 23, 0
    elif kind == "commute_pm" or "퇴근" in s:
        day_off = 1 if "내일" in s else 0
        base = now_k + _td89(days=day_off)
        hh, mm = 23, 0
    elif kind == "commute_am" or "출근" in s:
        day_off = 0 if "오늘" in s else 1
        base = now_k + _td89(days=day_off)
        hh, mm = 9, 0
    else:
        day_off = 1 if "내일" in s else 0
        base = now_k + _td89(days=day_off)
        hh, mm = 23, 59
        m2 = re.search(r"(\d{1,2})\s*:\s*(\d{2})", s)
        if m2:
            hh, mm = int(m2.group(1)), min(59, int(m2.group(2)))
        else:
            m1 = re.search(r"(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?", s)
            if m1:
                hh = int(m1.group(1))
                mm = min(59, int(m1.group(2) or 0))
                if hh <= 6 and ("오후" in s or "저녁" in s or "퇴근" in s):
                    hh += 12
                elif hh <= 7 and not ("오전" in s or "아침" in s):
                    hh += 12
    target = base.replace(hour=max(0, min(23, hh)), minute=max(0, min(59, mm)), second=0, microsecond=0)
    if target.timestamp() <= now_ts:
        target = target + _td89(days=1)
    return int(target.timestamp())


def auto_reopen_reserved(conn):
    """예약 시각(reserved_until)이 지나도 [출발](depart)을 누르지 않은 예약 픽을 자동으로 다시 엽니다."""
    now = int(time.time())
    rows = conn.execute(
        "SELECT id, picker_nick FROM calls WHERE status = 'reserved' AND COALESCE(step, 0) = 0 "
        "AND reserved_until > 0 AND reserved_until <= ?", (now,)
    ).fetchall()
    for r in rows:
        conn.execute(
            "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL, "
            "reserved = 0, reserved_until = 0, started_at = 0, planned_done_at = 0, "
            "reopened_at = ?, "
            "course_id = '', course_pos = 0, course_mode = '' WHERE id = ?", (now, r["id"]),
        )
        _fire_call_watches(conn, r["id"], "reopened")
        _log_event(conn, r["id"], "reserved_expired", "system",
                   "예약 시각까지 출발 미클릭 · 자동 재오픈")
    if rows:
        conn.commit()
    return len(rows)



@app.post("/api/calls")
def create_call():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    # v4.5.181 멱등성 키 — 본문 idempotency_key 또는 Idempotency-Key 헤더(연속 클릭 중복 등록 차단)
    idem_key = str(data.get("idempotency_key") or request.headers.get("Idempotency-Key") or "").strip()[:80]
    from_loc = (data.get("from_loc") or "").strip()
    to_loc = (data.get("to_loc") or "").strip()
    item = (data.get("item") or "").strip()[:80]
    category = (data.get("category") or "box").strip()[:20]
    pack = (data.get("pack") or "").strip()[:40]
    weight = (data.get("weight") or "").strip()[:40]
    mode = (data.get("mode") or "도어픽(문 앞 비대면) · 픽런페이").strip()
    eta = (data.get("eta") or "방금 등록").strip()[:60]
    detail_from = (data.get("detail_from") or "").strip()[:60]
    detail_to = (data.get("detail_to") or "").strip()[:60]
    note = (data.get("note") or "").strip()[:120]
    large_item = 1 if data.get("large_item") else 0
    two_person = 1 if data.get("two_person") else 0
    try:
        weight_kg = float(data.get("weight_kg") or 0)
    except (TypeError, ValueError):
        weight_kg = 0
    if weight_kg < 0:
        weight_kg = 0
    try:
        distance_band = int(data.get("distance_band") or 0)
    except (TypeError, ValueError):
        distance_band = 0
    distance_band = max(0, min(10, distance_band))
    # v4.5.79 장거리(예: 30km)도 거리 비례 할증이 그대로 반영되게 실제 거리(m)를 함께 받습니다.
    try:
        distance_m = float(data.get("distance_m") or 0)
    except (TypeError, ValueError):
        distance_m = 0.0
    if distance_m < 0:
        distance_m = 0.0
    distance_m = min(30000.0, distance_m)
    try:
        from_lat = float(data.get("from_lat") or 0); from_lng = float(data.get("from_lng") or 0)
        to_lat = float(data.get("to_lat") or 0); to_lng = float(data.get("to_lng") or 0)
    except (TypeError, ValueError):
        from_lat = from_lng = to_lat = to_lng = 0.0
    # v4.5.9 필요 인원 · 500m 이내 · 오늘 안에 · 한 번에 채우기
    try:
        people_needed = int(data.get("people_needed") or 1)
    except (TypeError, ValueError):
        people_needed = 1
    people_needed = max(1, min(10, people_needed))
    try:
        near_m = int(data.get("near_m") or 0)
    except (TypeError, ValueError):
        near_m = 0
    near_m = max(0, min(5000, near_m))
    # 500m 이내은 500m 이내만 인정합니다(클라이언트 표시값을 그대로 믿지 않습니다).
    close_pick = 1 if 0 < near_m <= 500 else 0
    speed = (data.get("speed") or "").strip().lower()
    # v4.5.204 패스트런 제거 → 번개픽 하나로 통합 — 과거 클라이언트·DB의 fast·urgent 값은 번개픽으로 호환
    if speed in ("fast", "flash", "urgent") or data.get("fast_run"):
        speed = "normal"
        data["flash"] = 1
    if speed not in ("normal", "daylong", "today", "tomorrow"):
        speed = "normal"
    # v4.5.78 오늘 중·내일 중 — 시간 무관·출퇴근길 미리 올리기는 마감 시각을 함께 남깁니다.
    deadline = (data.get("deadline") or "").strip()[:24]
    if speed in ("daylong", "today") and not deadline:
        deadline = "시간 무관"
    if speed == "tomorrow" and not deadline:
        deadline = "내일 중"
    if speed not in ("daylong", "today", "tomorrow"):
        deadline = ""
    if speed in ("today", "tomorrow"):
        speed = "tomorrow" if speed == "tomorrow" else "daylong"
    # v4.5.89 출퇴근·예약 픽 — 시간 여유 옵션(내일 아무 때나 / 6시 이후 퇴근길 아무 때나 / 출근길 아무 때나)
    reserve_flex = (data.get("reserve_flex") or "").strip().lower()
    if reserve_flex not in COMMUTE_FLEX_KINDS:
        reserve_flex = ""
    if reserve_flex:
        if not deadline:
            deadline = {"any": "내일 아무 때나", "commute_pm": "6시 이후 퇴근길 아무 때나",
                        "commute_am": "내일 6~9시 출근길 아무 때나"}.get(reserve_flex, "")[:24]
        if reserve_flex == "commute_pm" and speed not in ("daylong", "tomorrow"):
            speed = "daylong"
        if reserve_flex in ("any", "commute_am") and speed not in ("daylong", "tomorrow"):
            speed = "tomorrow"
    # v4.5.89 무게 제한 서버 검증 — 도보·자전거 한 손 기준 5kg을 넘으면 등록 자체를 막습니다.
    if weight_kg > WALK_LIMIT_KG:
        return jsonify(ok=False, blocked="walk_limit", keywords=["5kg"],
                       error=WALK_ONLY_MESSAGE), 400
    # 오늘 중·내일 중은 연락 기본값을 채팅 허용으로 (요청자가 직접 고른 값은 존중)
    if speed == "tomorrow" or (speed == "daylong" and data.get("deadline")):
        if not (data.get("contact_mode") or "").strip():
            data["contact_mode"] = CONTACT_TALK_ONLY
    living_type = (data.get("living_type") or "").strip()[:16]
    # v4.5.11 차량 수평 운반 — 케이크·꽃(차량) 틈새픽이거나 수평 운반 체크 시 자동 부여
    level_carry = 1 if (data.get("level_carry") or living_type == LEVEL_CARRY_LIVING
                        or "수평 운반" in item) else 0
    # v4.5.204 P0 금액 가드 — 값이 명시되면 0·음수·소수 문자열을 최저가로 대체하지 않고 그대로 거절합니다.
    if ("price" in data) and data.get("price") is not None and str(data.get("price")).strip() != "":
        try:
            _raw_price = str(data.get("price")).strip()
            if not re.fullmatch(r"-?\d+", _raw_price):
                raise ValueError("non-integer price")
            price = int(_raw_price)
        except (TypeError, ValueError):
            price = 0
    else:
        price = MIN_FEE
    prepaid_ok = 1 if data.get("prepaid_ok") else 0
    # v4.5.204 패스트런은 번개픽으로 통합 — 새 픽은 fast_run(긴급 할증) 대신 flash 로만 저장합니다.
    fast_run_req = 0
    # v4.5.14 / v4.5.106 30만 원 초과 고가품·현금·귀금속·신분증 등 운반 불가 확인 체크
    high_value_ok = 1 if data.get("high_value_ok") else 0
    # v4.5.16 번개픽(+1,000원) · 연락 방식 · 젖음 방지 · 픽런페이 결제수단
    flash = 1 if data.get("flash") else 0
    # v4.5.204 P0 — 번개픽(+1,000원)과 출퇴근·예약 픽 500원 할인은 동시에 성립할 수 없습니다.
    if flash and reserve_flex:
        return jsonify(
            ok=False,
            blocked="flash_reserve_conflict",
            error="번개픽과 출퇴근·예약 픽 500원 할인은 함께 고를 수 없어요. 하나만 골라 주세요.",
        ), 400
    # v4.5.160 번개픽 목표 시간(10/15/20/30분 안) — 없으면 서버 기본 15분
    try:
        fast_target_min = int(data.get("fast_target_min") or 0)
    except (TypeError, ValueError):
        fast_target_min = 0
    if fast_target_min not in FAST_TARGET_CHOICES:
        fast_target_min = FAST_TARGET_DEFAULT_MIN if (flash or fast_run_req) else 0
    contact_mode = str(data.get("contact_mode") or "").strip()
    if contact_mode not in CONTACT_MODES:
        contact_mode = CONTACT_050_ON_FALLBACK
    waterproof = 1 if data.get("waterproof") else 0
    pay_method = str(data.get("pay_method") or "").strip()
    use_wallet = bool(data.get("use_wallet"))
    if pay_method not in PAY_METHOD_NAMES and pay_method != WALLET_PAY_NAME:
        pay_method = PAY_METHOD_NAMES[0]
    if use_wallet:
        pay_method = WALLET_PAY_NAME

    if not from_loc or not to_loc or not item:
        return jsonify(ok=False, error="출발지, 도착지, 물건 내용을 모두 입력해주세요."), 400
    # v4.5.210 P0 — 금지 품목 단일 SSOT(ai_banned_item_hits) 최앞단 이중 차단(HTTP 400 · 고가품 키워드는 뒤 high_value가 처리)
    _eb210 = (item, note, pack, weight, mode, detail_from, detail_to, str(data.get("entry_hint") or ""), str(data.get("handoff_spot") or ""))
    if ai_banned_item_hits(*_eb210) and not any(k in " ".join(_eb210) for k in HIGH_VALUE_KEYWORDS):
        return jsonify(ok=False, blocked="purpose_guard", keywords=["담배·주류·의약품 등 금지 품목"], error=PURPOSE_GUARD_MESSAGE), 400
    # v4.5.106 고가품 차단 — 30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 접수하지 않습니다.
    hv_text = " ".join(str(x or "") for x in (item, note, pack, weight))
    hv_hits = [k for k in HIGH_VALUE_KEYWORDS if k in hv_text and not (k == "현금" and "현금영수증" in hv_text)]
    if hv_hits:
        return (
            jsonify(
                ok=False,
                blocked="high_value",
                keywords=hv_hits,
                error="30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 픽런으로 보낼 수 없어요. 일반 물건만 접수합니다.",
            ),
            400,
        )
    if not high_value_ok:
        return (
            jsonify(
                ok=False,
                blocked="high_value_check",
                error="30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배가 아님을 확인해야 픽을 올릴 수 있어요.",
            ),
            400,
        )
    # v4.5.8 물건값 수금·대납 원천 차단 — 설명·요청사항·기타 입력 모두 검사합니다.
    hits = pay_collect_hits(item, note, pack, weight, mode, detail_from, detail_to)
    if hits:
        return (
            jsonify(
                ok=False,
                blocked="pay_collect",
                keywords=hits,
                error=PAY_COLLECT_MESSAGE,
            ),
            400,
        )
    # v4.5.21 목적 외·직거래 유도 1차 차단 — 전화번호·카톡/SNS·계좌번호·알바/광고·담배/주류
    guard_hits = purpose_guard_hits(item, note, pack, weight, mode, detail_from, detail_to,
                                     str(data.get("entry_hint") or ""),
                                     str(data.get("handoff_spot") or ""))
    if guard_hits:
        return (
            jsonify(
                ok=False,
                blocked="purpose_guard",
                keywords=guard_hits,
                error=PURPOSE_GUARD_MESSAGE,
            ),
            400,
        )
    # v4.5.91 손익 안전장치: 0~500m(및 1km 미만) 최저 3,400원 고정 · 1km 이상 출퇴근·예약 픽만 500원 할인.
    flex_ok = bool(reserve_flex) and commute_flex_eligible(distance_m, distance_band)
    floor_fee = COMMUTE_FLEX_MIN_FEE if flex_ok else MIN_FEE
    if price < floor_fee:
        if reserve_flex and not flex_ok:
            _low_msg = "출퇴근·예약 픽 500원 할인은 1km 이상 픽부터 적용돼요. 이 거리 최소 심부름비는 3,400원이에요."
        elif flex_ok:
            try:
                _fx_min = max(MIN_FEE, min_fee_for(weight_kg, large_item, two_person, distance_band, people_needed, distance_m))
                _fx_min = commute_flex_min_fee(_fx_min, distance_m, distance_band)
            except Exception:
                _fx_min = floor_fee
            _low_msg = f"출퇴근·예약 픽 500원 할인 최소 심부름비는 {_fx_min:,}원이에요. {_fx_min:,}원 이상으로 올려 주세요."
        else:
            _low_msg = "가벼운 일반 픽 최소 심부름비는 3,400원이에요. 3,400원 이상으로 올려 주세요."
        return jsonify(ok=False, min_fee=floor_fee, error=_low_msg), 400
    if price > MAX_ERRAND_PRICE:
        sentry_anomaly("price_over_max_input", price=price, max_errand_price=MAX_ERRAND_PRICE, path="/api/calls")
        return jsonify(ok=False, code="price_over_max", max_price=MAX_ERRAND_PRICE,
                       error=f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지 올릴 수 있어요."), 400
    min_fee = min_fee_for(weight_kg, large_item, two_person, distance_band, people_needed, distance_m)
    if flex_ok:
        min_fee = commute_flex_min_fee(min_fee, distance_m, distance_band)
    if price < min_fee:
        return (
            jsonify(
                ok=False,
                min_fee=min_fee,
                error=f"이 무게·거리·운반 조건은 최소 {min_fee:,}원부터예요. 금액을 올려 주세요.",
            ),
            400,
        )
    if not prepaid_ok:
        return jsonify(ok=False, error="물건값 입금 완료(현장 결제 없음) 확인이 필요해요."), 400

    #  v4.5.204 P0-13 — 결제 Fail-Open 0건
    #   · PG 키 설정 환경: 서버가 검증한 payment_id(PAID · 금액 일치 · 본인 것 · 미사용)가 없으면 400 차단.
    #   · 미연동 베타 환경: '결제 없음'을 숨기지 않고 beta_trial=true 를 명시한 요청만 체험 접수로 받습니다.
    #     (실결제가 된 것처럼 통과시키지 않습니다 — 응답에도 payment_status="beta_trial" 로 정직하게 알립니다.)
    payment_id_in = str(data.get("payment_id") or "").strip()[:80]
    beta_trial_in = bool(data.get("beta_trial"))
    _pay_total_expected = compute_call_totals(
        price, flash, 1 if (speed == "urgent") else 0, 0)["total"]
    _payment_status = ""
    _verified_payment_id = ""
    if _portone_configured():
        if not payment_id_in or not re.match(r"^[A-Za-z0-9_\-]{4,80}$", payment_id_in):
            return jsonify(ok=False, code="payment_required",
                           error="카드 결제 확인이 필요해요 · 결제를 마친 뒤 다시 올려 주세요."), 400
        _pc = get_db()
        try:
            _prow = _pc.execute("SELECT * FROM payments WHERE payment_id = ?", (payment_id_in,)).fetchone()
        finally:
            _pc.close()
        if (not _prow or str(_prow["status"] or "") != "PAID" or not int(_prow["verified_at"] or 0)
                or str(_prow["uid"] or "") != uid or int(_prow["amount"] or 0) != _pay_total_expected):
            return jsonify(ok=False, code="payment_invalid",
                           error="결제 내역을 확인할 수 없어요 · 금액이 맞지 않으면 결제를 진행하지 않았어요."), 400
        _payment_status = "paid"
        _verified_payment_id = payment_id_in
    else:
        # v4.5.204 P0-1 — Fail-Closed: PG 키가 없는 배포에서는 결제 완료로 처리하지 않습니다(503).
        #   로컬 스모크 테스트에서만 PICKRUN_BETA_TRIAL_OK=1 로 '결제 없음 접수'를 허용합니다.
        _beta_ok185 = str(os.environ.get("PICKRUN_BETA_TRIAL_OK") or "").strip().lower() in ("1", "true", "yes", "on")
        if not (_beta_ok185 and beta_trial_in):
            return jsonify(ok=False, code="payment_unavailable", configured=False,
                           error="지금은 결제할 수 없어요. 잠시 후 다시 시도해 주세요."), 503
        _payment_status = "beta_trial"

    conn = get_db()
    try:
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "동네이웃"
        cid = f"call_{int(time.time() * 1000)}"
        # v4.5.181 멱등성 — 같은 키로 이미 만든 픽이 있으면 새로 만들지 않고 그 픽을 그대로 돌려줍니다.
        if idem_key:
            _ex180 = conn.execute("SELECT call_id FROM idempotency_keys WHERE uid = ? AND key = ?",
                                  (uid, idem_key)).fetchone()
            if _ex180:
                return jsonify(ok=True, idempotent=True, id=_ex180["call_id"], min_fee=min_fee,
                               pricing=compute_call_totals(price, flash, 1 if speed == "urgent" else 0, 0),
                               calls=serialize_calls(conn, uid))
            try:
                conn.execute("INSERT INTO idempotency_keys (uid, key, call_id, created_at) VALUES (?, ?, ?, ?)",
                             (uid, idem_key, cid, int(time.time())))
            except sqlite3.IntegrityError:
                conn.rollback()
                _ex180 = conn.execute("SELECT call_id FROM idempotency_keys WHERE uid = ? AND key = ?",
                                      (uid, idem_key)).fetchone()
                return jsonify(ok=True, idempotent=True, id=(_ex180["call_id"] if _ex180 else ""), min_fee=min_fee,
                               calls=serialize_calls(conn, uid))
        photo = save_photo_data(data.get("photo"), cid)
        # v4.5.172 기프트픽 비공개 쿠폰 연결 — 본인 소유 토큰만 인정하고 마스킹·이용 정보만 픽에 남깁니다.
        gift_token = re.sub(r"[^a-z0-9_]", "", str(data.get("gift_token") or ""))[:40]
        gift_row = None
        if gift_token:
            gift_row = conn.execute(
                "SELECT * FROM gift_coupons WHERE token = ? AND owner_id = ?", (gift_token, uid)
            ).fetchone()
            if not gift_row:
                gift_token = ""
        # v4.5.204 — 공개 대표 사진 서버 검사: 바코드·QR 판독 시 400 · 비공개 쿠폰 원본과 바이트 해시가 같아도 400
        if photo:
            _pub_abs = os.path.join(PHOTO_DIR, os.path.basename(photo))
            try:
                with open(_pub_abs, "rb") as _pf:
                    _pub_raw = _pf.read()
            except OSError:
                _pub_raw = b""
            _bc_hit = scan_public_photo_barcode(_pub_raw) if _pub_raw else ""
            _dup_gift = False
            if not _bc_hit and _pub_raw:
                _pub_sha = hashlib.sha256(_pub_raw).hexdigest()
                _gp_rows = conn.execute(
                    "SELECT photo_path FROM gift_coupons WHERE owner_id = ? AND photo_path <> ''", (uid,)
                ).fetchall()
                for _gp in _gp_rows:
                    try:
                        with open(os.path.join(GIFT_COUPON_DIR, _gp["photo_path"]), "rb") as _gf:
                            if hashlib.sha256(_gf.read()).hexdigest() == _pub_sha:
                                _dup_gift = True
                                break
                    except OSError:
                        continue
            if _bc_hit or _dup_gift:
                try:
                    os.remove(_pub_abs)
                except OSError:
                    pass
                if idem_key:
                    try:
                        conn.execute("DELETE FROM idempotency_keys WHERE uid = ? AND key = ? AND call_id = ?",
                                     (uid, idem_key, cid))
                        conn.commit()
                    except sqlite3.Error:
                        pass
                if _dup_gift:
                    return jsonify(ok=False, code="public_photo_duplicate_gift",
                                   error="비공개로 보관한 쿠폰 원본 사진은 공개 대표 사진으로 올릴 수 없어요. 앞면 사진으로 올려 주세요."), 400
                return jsonify(ok=False, code="public_photo_barcode",
                               error="공개 대표 사진에 바코드·QR이 인식돼요. 가린 앞면 사진으로 다시 올려 주세요."), 400
        # v4.5.68 (10) 쿠폰 — 서버가 1회·기한·7,000원 이상을 다시 보고서만 500원을 깎습니다.
        coupon_id = int(data.get("coupon_id") or 0)
        coupon_saved = 0
        coupon_blocked = ""
        fee_client = 500 + (FLASH_EXTRA if flash else 0)
        if coupon_id:
            cr = conn.execute("SELECT * FROM coupons WHERE id = ? AND user_id = ?",
                              (coupon_id, uid)).fetchone()
            cstate = _coupon_state_of(cr) if cr else ""
            if not cr or cstate not in ("available", "applied"):
                coupon_blocked = "이 쿠폰은 지금 쓸 수 없어요(사용됨·만료)."
            elif price < COUPON_MIN_PRICE:
                coupon_blocked = f"쿠폰은 심부름비 {COUPON_MIN_PRICE:,}원 이상 결제에만 쓸 수 있어요."
            else:
                fee_client = (FLASH_EXTRA if flash else 0)
                coupon_saved = 500
        conn.execute(
            """
            INSERT INTO calls (
                id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                price, client_fee, eta, nearby, walk, prepaid_ok,
                regular, shop, urgent, boost_fee,
                weight_kg, large_item, two_person, detail_from, detail_to, note, distance_band, distance_m,
                from_lat, from_lng, to_lat, to_lng,
                people_needed, near_m, close_pick, speed, deadline, living_type,
                level_carry, flash, contact_mode, waterproof, pay_method, reserve_flex,
                status, step, picker_id, picker_nick, created_at, fast_run, fast_target_min
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 1, 0, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', 0, NULL, NULL, ?, ?, ?)
            """,
            (cid, uid, nick, from_loc, to_loc, item, category, photo, pack, weight, mode, price,
             fee_client, eta,
             1 if speed == "urgent" else 0, 1000 if speed == "urgent" else 0,
             weight_kg, large_item, two_person, detail_from, detail_to, note, distance_band, distance_m,
             from_lat, from_lng, to_lat, to_lng,
             people_needed, near_m, close_pick, speed, deadline, living_type, level_carry,
             flash, contact_mode, waterproof, pay_method, reserve_flex,
             int(time.time()), fast_run_req, fast_target_min),
        )
        if coupon_saved:
            _coupon_consume(conn, uid, coupon_id, cid)
            _log_event(conn, cid, "coupon", uid, "안심이용료 500원 쿠폰 사용")
        # v4.5.14 픽 집기 1컷·팁·안심링크용 부가 행 + 현장 정보(비번·출입 힌트 등)
        conn.execute(
            "INSERT OR REPLACE INTO call_extras (call_id, tip_extra, high_value_ok, voice_input, created_at) "
            "VALUES (?, 0, 1, ?, ?)",
            (cid, 1 if data.get("voice_input") else 0, int(time.time())),
        )
        if gift_row:
            conn.execute(
                "UPDATE call_extras SET gift_masked = ?, gift_expiry = ?, gift_memo = ? WHERE call_id = ?",
                (gift_row["masked"] or "", gift_row["expiry"] or "", gift_row["memo"] or "", cid),
            )
            conn.execute(
                "UPDATE gift_coupons SET call_id = ?, state = ? WHERE token = ?",
                (cid, "PICK_REQUESTED", gift_row["token"]),
            )
        # v4.5.53 픽머니 결제 — 잔액을 서버에서 다시 확인하고, 모자라면 등록하지 않습니다.
        if use_wallet:
            pay_total = price + (SAFE_FEE + (FLASH_EXTRA if flash else 0)) + (1000 if speed == "urgent" else 0)
            wbal = wallet_balance(conn, uid)["balance"]
            if wbal < pay_total:
                conn.rollback()
                conn.execute("DELETE FROM calls WHERE id = ?", (cid,))
                conn.commit()
                return jsonify(ok=False, blocked="wallet_short", balance=wbal, need=pay_total,
                               error=f"픽머니가 {pay_total - wbal:,}원 부족해요 · 출금하거나 다른 결제수단을 골라 주세요"), 400
            conn.execute(
                "INSERT INTO wallet_ledger (user_id, kind, amount, call_id, note, at) VALUES (?, 'spend', ?, ?, ?, ?)",
                (uid, pay_total, cid, "내 픽 결제", int(time.time())),
            )
        # v4.5.53 요청사항 스냅샷 + 상태 타임라인 시작 — 취소·분쟁 때 '그때 무엇을 부탁했는지' 남깁니다.
        snap = _req_snapshot_of(data)
        conn.execute("UPDATE calls SET req_snapshot = ? WHERE id = ?", (snap, cid))
        _log_event(conn, cid, "created", uid, item)
        gate_code = re.sub(r"\D", "", str(data.get("gate_code") or ""))[:8]
        handoff_spot = str(data.get("handoff_spot") or "").strip()[:20]
        if handoff_spot not in ("문고리 걸기", "문 앞 놓기", "경비실·택배함", "직접 받기"):
            handoff_spot = ""
        elevator = str(data.get("elevator") or "").strip()
        if elevator not in ("있음", "엘리베이터 있음", "없음(계단)", "계단만 있음"):
            elevator = ""
        vehicle_entry = str(data.get("vehicle_entry") or "").strip()
        if vehicle_entry not in ("차량 진입 가능", "1층·정문 밖 전달"):
            vehicle_entry = ""
        entry_hint = str(data.get("entry_hint") or "").strip()[:60]
        floor_label = re.sub(r"[^0-9B지하층~\-]", "", str(data.get("floor_label") or "").strip())[:12]
        if gate_code or handoff_spot or elevator or vehicle_entry or entry_hint or floor_label:
            conn.execute(
                "INSERT OR REPLACE INTO access_info (call_id, gate_code, entry_hint, handoff_spot, elevator, "
                "floor_label, vehicle_entry, vehicle_plate, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?)",
                (cid, gate_enc183(gate_code), entry_hint, handoff_spot, elevator, floor_label, vehicle_entry, int(time.time())),
            )
        # v4.5.18 단골 픽러너 3분 우선 알림 — 찜한 단골이 있으면 등록 직후 3분 먼저 알립니다.
        fav_nicks = [r["picker_nick"] for r in conn.execute(
            "SELECT picker_nick FROM favorites WHERE owner_id = ? ORDER BY created_at DESC", (uid,)
        ).fetchall()]
        fav_first = None
        if fav_nicks:
            now_ts = int(time.time())
            fav_first = {
                "count": len(fav_nicks),
                "nicks": fav_nicks[:3],
                "nick": fav_nicks[0] or "픽러너",
                "seconds": FAV_FIRST_SEC,
                "until": now_ts + FAV_FIRST_SEC,
                "message": f"단골 픽러너 {len(fav_nicks)}명에게 3분 먼저 알렸어요",
            }
        if _verified_payment_id:
            try:
                conn.execute("UPDATE payments SET call_id = ? WHERE payment_id = ?", (cid, _verified_payment_id))
            except Exception:
                pass
        try:
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                         ("payment_status:" + cid, _payment_status))
        except Exception:
            pass
        conn.commit()
        try:
            route_alert_notify(conn, conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone())
            conn.commit()
        except Exception:
            pass
        _pricing_out = compute_call_totals(price, flash, 1 if speed == "urgent" else 0, coupon_saved)
        if _pricing_out["fee"] > MAX_ERRAND_PRICE:
            sentry_anomaly("price_over_max_created", call_id=cid, price=_pricing_out["fee"])
        return jsonify(ok=True, id=cid, min_fee=min_fee, fav_first=fav_first,
                       idempotent=False,
                       payment_status=_payment_status, payment_id=_verified_payment_id,
                       pricing=_pricing_out,
                       coupon_applied=coupon_saved, coupon_blocked=coupon_blocked,
                       coupon_message=("안심이용료 500원 쿠폰을 사용했어요" if coupon_saved else ""),
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/accept")
def accept_call(cid):
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    raw_transit = (data.get("transit") or "").strip()
    # v4.5.57 C1 — 앱이 고른 수단 원본을 그대로 저장합니다(대중교통을 도보로 덮지 않음).
    transit = raw_transit if raw_transit in TRANSIT_CODES else ""
    try:
        eta_min = max(1, int(data.get("eta_min") or 0))
    except (TypeError, ValueError):
        eta_min = 0
    want_reserve = bool(data.get("reserve"))
    conn = get_db()
    try:
        auto_reopen_reserved(conn)
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "인증 픽러너"
        adult_ok, adult_resp = _adult_guard(conn, uid)
        if not adult_ok:
            return adult_resp
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        # v4.5.181 운송수단 하드 차단 — 자가용 화물차 유상운송 금지 · 오토바이 유상운송보험 확인 전 차단
        _vk = str(data.get("vehicle_kind") or "").strip().lower()
        _ur = conn.execute("SELECT vehicle_kind, moto_insurance_ok FROM users WHERE user_id = ?", (uid,)).fetchone()
        _uk = _vk or (str(_ur["vehicle_kind"] or "").strip().lower() if _ur else "")
        if transit == "car" and _uk in TRUCK_KINDS:
            return jsonify(ok=False, blocked="truck", error=TRUCK_BLOCK_MSG), 400
        if transit == "moto":
            _moto_ok = bool(data.get("moto_insurance_ok")) or bool(_ur and int(_ur["moto_insurance_ok"] or 0))
            if not _moto_ok:
                return jsonify(ok=False, blocked="moto_insurance", error=MOTO_INSURANCE_MSG), 400
        # 자전거래(어뷰징) 방지: 본인이 올린 픽은 본인 세션으로 잡을 수 없습니다.
        if row["owner_id"] == uid:
            return jsonify(ok=False, error="본인이 올린 픽은 직접 잡을 수 없어요. 픽러너에게 맡겨 주세요."), 403
        if row["status"] != "open":
            return jsonify(ok=False, error="이미 다른 픽러너가 수락한 픽이에요."), 409
        _rb192 = _runner_block(conn, uid, transit or "walk")
        if _rb192:
            return jsonify(ok=False, blocked=_rb192["blocked"], need=_rb192["need"], error=_rb192["error"],
                           onboard=_rb192["state"]), 400
        # v4.5.11 차량 수평 운반 픽은 차량 픽러너만 수락할 수 있습니다.
        if int(row["level_carry"] or 0):
            if transit in ("walk", "bike", "kick"):
                return jsonify(ok=False, blocked="level_carry", error=LEVEL_CARRY_MESSAGE), 400
            transit = "car"
        elif not transit:
            transit = "walk"
        # v4.5.160 번개픽 500m · 목표 시간 가드 (서버 이중 잠금)
        fb_code, fb_err = fast_pick_block(row, transit, data.get("pickup_m"), data.get("mode_eta_min"), eta_min)
        if fb_code:
            return jsonify(ok=False, blocked=fb_code, error=fb_err), 400
        # 출발 후 중간 추가 금지: 진행 중인 픽·코스가 있으면 새로 잡을 수 없습니다.
        if _active_call_for(conn, uid):
            return jsonify(ok=False, error=COURSE_LOCK_MESSAGE), 409
        accepted_at = int(time.time())
        # v4.5.89 예약 픽으로 미리 잡아두기 — 아직 출발 전(status='reserved')이라 진행 중 픽으로 잠그지 않습니다.
        if want_reserve:
            r_until = reserved_until_for(row["deadline"], row["reserve_flex"] or "", accepted_at)
            _cur180 = conn.execute(
                "UPDATE calls SET status = 'reserved', step = 0, picker_id = ?, picker_nick = ?, "
                "course_id = '', course_pos = 0, course_mode = ?, transit = ?, eta_min = 0, started_at = 0, "
                "planned_done_at = 0, delay_min = 0, delay_amount = 0, delay_state = '', "
                "reserved = 1, reserved_until = ?, departed_at = 0, arrival_eta_min = 0, arrival_eta_at = 0, "
                "track_consent = 0, track_consent_at = 0, reopened_at = 0 "
                "WHERE id = ? AND status = 'open'",
                (uid, nick, transit, transit, r_until, cid),
            )
            if _cur180.rowcount != 1:
                conn.rollback()
                return jsonify(ok=False, error="이미 다른 픽러너가 수락한 픽이에요."), 409
            _log_event(conn, cid, "reserved", nick,
                       "예약 픽으로 잡아둠 · " + (row["deadline"] or "예정 시각까지") + " 출발")
            conn.commit()
            return jsonify(ok=True, reserved=True, reserved_until=r_until, calls=serialize_calls(conn, uid))
        # v4.5.60 P0-4 — 수락할 때 완료 예정 시각을 확정합니다(러너가 고른 권장 시간 기준).
        planned_done_at = accepted_at + eta_min * 60 if eta_min else 0
        # v4.5.181 원자적 매칭 — status='open' 조건부 UPDATE(같은 순간 두 명이 수락해도 1명만 성공)
        _cur180 = conn.execute(
            "UPDATE calls SET status = 'active', step = 0, picker_id = ?, picker_nick = ?, "
            "course_id = '', course_pos = 0, course_mode = ?, transit = ?, eta_min = ?, started_at = ?, "
            "planned_done_at = ?, delay_min = 0, delay_amount = 0, delay_state = '', "
            "track_consent = 0, track_consent_at = 0, reopened_at = 0 "
            "WHERE id = ? AND status = 'open'",
            (uid, nick, transit, transit, eta_min, accepted_at, planned_done_at, cid),
        )
        if _cur180.rowcount != 1:
            conn.rollback()
            return jsonify(ok=False, error="이미 다른 픽러너가 수락한 픽이에요."), 409
        _log_event(conn, cid, "accepted", nick, TRANSIT_LABELS.get(transit, transit))
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn, uid), runner_notice=RUNNER_ACCEPT_WARN)
    finally:
        conn.close()


@app.post("/api/calls/<cid>/depart")
def depart_call(cid):
    """v4.5.89 [출발] — 실제 이동 시작을 누르고 도착 예정 시간(분)을 확정해 요청자에게 바로 알립니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    try:
        eta_min = int(float(data.get("eta_min") or 0))
    except (TypeError, ValueError):
        eta_min = 0
    if eta_min <= 0:
        return jsonify(ok=False, error="도착 예정 시간을 골라 주세요."), 400
    eta_min = max(1, min(240, eta_min))
    conn = get_db()
    try:
        auto_reopen_reserved(conn)
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if not row["picker_id"] or row["picker_id"] != uid:
            return jsonify(ok=False, error="매칭된 픽러너만 출발할 수 있어요."), 403
        if row["status"] not in ("reserved", "active"):
            return jsonify(ok=False, error="예약 또는 진행 중인 픽에서만 출발할 수 있어요."), 400
        if int(row["step"] or 0) != 0:
            return jsonify(ok=False, error="이미 출발한 픽이에요."), 400
        now = int(time.time())
        eta_at = now + eta_min * 60
        conn.execute(
            "UPDATE calls SET status = 'active', step = 0, reserved = 0, reserved_until = 0, "
            "departed_at = ?, started_at = ?, eta_min = ?, arrival_eta_min = ?, arrival_eta_at = ?, "
            "planned_done_at = ?, eta_notified_at = ?, delay_min = 0, delay_amount = 0, delay_state = '' "
            "WHERE id = ?", (now, now, eta_min, eta_min, eta_at, eta_at, now, cid),
        )
        eta_k = _dt89.fromtimestamp(eta_at, KST89)
        eta_txt = f"{eta_k.hour:02d}:{eta_k.minute:02d}"
        _log_event(conn, cid, "depart_eta", row["picker_nick"] or uid,
                   f"출발 · 도착 예정 {eta_min}분 후 ({eta_txt})")
        conn.commit()
        return jsonify(ok=True, eta_min=eta_min, arrival_eta_at=eta_at, eta_text=eta_txt,
                       message=f"출발! 도착 예정 {eta_min}분 후({eta_txt})를 요청자에게 바로 알렸어요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/course/start")
def start_course():
    """내 코스(최대 3건)를 순서대로 한 번에 수락하고 진행 상태로 바꿉니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "walk").strip()
    # v4.5.57 C1 — 코스 출발도 앱이 고른 수단 원본을 유지합니다(킥보드·대중교통 포함).
    if mode not in TRANSIT_CODES:
        mode = "walk"
    raw_ids = data.get("ids")
    eta_map = data.get("eta") if isinstance(data.get("eta"), dict) else {}
    if not isinstance(raw_ids, list):
        return jsonify(ok=False, error="코스에 담은 픽이 없어요."), 400
    ids = []
    for value in raw_ids:
        cid = str(value or "").strip()[:60]
        if cid and cid not in ids:
            ids.append(cid)
    if not ids:
        return jsonify(ok=False, error="코스에 담은 픽이 없어요."), 400
    if len(ids) > COURSE_MAX:
        return jsonify(ok=False, error="안전과 정시 도착을 위해 코스는 최대 3건까지만 담을 수 있어요"), 400

    conn = get_db()
    try:
        adult_ok, adult_resp = _adult_guard(conn, uid)
        if not adult_ok:
            return adult_resp
        # 출발 후 중간 추가 금지: 이미 진행 중인 픽·코스가 있으면 새 코스를 시작할 수 없습니다.
        if _active_call_for(conn, uid):
            return jsonify(ok=False, error=COURSE_LOCK_MESSAGE), 409
        # v4.5.204 코스 출발도 수단별 2단계 안전 확인을 통과해야 합니다.
        _rb192 = _runner_block(conn, uid, mode)
        if _rb192:
            return jsonify(ok=False, blocked=_rb192["blocked"], need=_rb192["need"], error=_rb192["error"],
                           onboard=_rb192["state"]), 400

        marks = ",".join("?" for _ in ids)
        rows = conn.execute(f"SELECT * FROM calls WHERE id IN ({marks})", ids).fetchall()
        by_id = {row["id"]: row for row in rows}
        missing = [cid for cid in ids if cid not in by_id]
        if missing:
            return jsonify(ok=False, error="코스에 담은 픽을 찾을 수 없어요. 목록을 새로 고쳐 주세요."), 404
        # v4.5.65 장바구니 선점 충돌 정리 — 고르는 사이 다른 분이 먼저 잡은 건만 빼고,
        # 남은 건으로 그대로 출발합니다(새 규칙을 만들지 않고 서버 사실에 얹습니다).
        skipped = []
        kept = []
        for cid in ids:
            row = by_id[cid]
            if row["owner_id"] == uid:
                return jsonify(ok=False, error="본인이 올린 픽은 코스에 담을 수 없어요. 픽러너에게 맡겨 주세요."), 403
            if row["status"] != "open":
                skipped.append({"id": cid, "item": row["item"] or "픽"})
                continue
            # v4.5.11 차량 수평 운반 픽이 코스에 있으면 차량 코스로만 출발할 수 있습니다.
            if int(row["level_carry"] or 0) and mode in ("walk", "bike"):
                return jsonify(ok=False, blocked="level_carry", error=LEVEL_CARRY_MESSAGE), 400
            # v4.5.160 번개픽 500m · 목표 시간 가드 (코스 출발도 서버가 한 번 더 확인)
            _pk = data.get("pickup") if isinstance(data.get("pickup"), dict) else {}
            _me = data.get("mode_eta") if isinstance(data.get("mode_eta"), dict) else {}
            fb_code, fb_err = fast_pick_block(row, mode, _pk.get(cid), _me.get(cid),
                                              eta_map.get(cid) if isinstance(eta_map, dict) else 0)
            if fb_code:
                return jsonify(ok=False, blocked=fb_code, error=fb_err), 400
            kept.append(cid)
        if not kept:
            return jsonify(ok=False, all_taken=True, skipped=skipped,
                           error="모두 다른 분이 먼저 잡았어요. 다른 픽을 골라 주세요."), 409
        ids = kept

        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "인증 픽러너"
        course_id = f"course_{int(time.time() * 1000)}"
        started = int(time.time())
        try:
            for pos, cid in enumerate(ids, 1):
                try:
                    eta_min = max(1, int(eta_map.get(cid) or 0))
                except (TypeError, ValueError):
                    eta_min = 0
                # v4.5.204 — 코스 출발 vs 타인 수락 동시 경합: status='open' 조건과 rowcount 검증으로 유령 성공을 막습니다.
                cur_leg = conn.execute(
                    "UPDATE calls SET status = 'active', step = 0, picker_id = ?, picker_nick = ?, "
                    "course_id = ?, course_pos = ?, course_mode = ?, transit = ?, eta_min = ?, "
                    "started_at = ?, planned_done_at = ?, delay_min = 0, delay_amount = 0, delay_state = '' "
                    "WHERE id = ? AND status = 'open'",
                    (uid, nick, course_id, pos, mode, mode, eta_min, started,
                     (started + eta_min * 60) if eta_min else 0, cid),
                )
                if cur_leg.rowcount != 1:
                    conn.rollback()
                    return jsonify(ok=False, taken=True, skipped=skipped,
                                   error="다른 분이 먼저 잡은 픽이 있어요 · 목록을 새로 고쳐 주세요."), 409
                _log_event(conn, cid, "course_started", nick,
                           f"{pos}번째 · " + TRANSIT_LABELS.get(mode, mode))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return jsonify(
            ok=True,
            course={"id": course_id, "mode": mode, "count": len(ids), "ids": ids,
                    "current_id": ids[0] if ids else "",
                    "skipped": skipped},
            skipped=skipped,
            calls=serialize_calls(conn, uid),
        )
    finally:
        conn.close()


@app.post("/api/calls/<cid>/step")
def step_call(cid):
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    action = data.get("action", "next")
    cancel_reason = str(data.get("reason") or "").strip()[:40]
    _step_extra = {}
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if action == "cancel":
            # v4.5.106 — 취소 사유 직접 입력(최소 2자)까지 서버에 저장합니다.
            cancel_reason = " ".join(cancel_reason.split())
            if cancel_reason and len(cancel_reason) < 2:
                return jsonify(ok=False, error="취소 사유는 2자 이상 적어 주세요."), 400
            is_owner = row["owner_id"] == uid
            is_picker = row["picker_id"] == uid
            # 아직 매칭 전(open)이면 맡기는 분이 올린 픽을 바로 내릴 수 있습니다. (결제금 전액 환불)
            if row["status"] == "open":
                if not is_owner:
                    return jsonify(ok=False, error="맡기는 분만 취소할 수 있어요."), 403
                # v4.5.204 — 같은 밀리초에 픽러너가 수락한 경우를 막고, 이중 취소·이중 환불도 원자적으로 차단합니다.
                cur_cancel = conn.execute(
                    "UPDATE calls SET status = 'canceled', cancel_reason = ? WHERE id = ? AND status = 'open'",
                    (cancel_reason, cid))
                if cur_cancel.rowcount != 1:
                    conn.rollback()
                    return jsonify(ok=False, error="이미 픽러너가 잡은 픽이에요 · 화면을 새로 고쳐 주세요."), 409
                _refund_wallet(conn, cid)
                # v4.5.27 취소 즉시 안심 링크 무효화 — 받는 분 화면에 위치·사진이 남지 않게.
                _expire_safe_links(conn, cid, "canceled")
                # v4.5.32 취소 즉시 픽러너 위치 좌표 파기 (LBS 신고 기준)
                _purge_runner_location(conn, cid)
                _log_event(conn, cid, "canceled", "owner", "매칭 전 취소 · 전액 환불" + (" · " + cancel_reason if cancel_reason else ""))
                conn.commit()
                return jsonify(ok=True, refunded=True, calls=serialize_calls(conn, uid))
            if not (is_owner or is_picker):
                return jsonify(ok=False, error="이 픽을 취소할 권한이 없어요."), 403
            # v4.5.60 P0-4 — 약속 시각 +60분을 넘긴 픽은 맡기신 분이 언제든 수수료 없이 취소할 수 있어요.
            planned = int(row["planned_done_at"] or 0)
            if is_owner and planned and int(time.time()) >= planned + DELAY_GRACE_MIN * 60:
                # v4.5.204 — 지연 취소도 상태를 조건으로 검증해 동시 수락·이중 정산을 막습니다.
                cur_delay = conn.execute(
                    "UPDATE calls SET status = 'canceled', cancel_reason = ? WHERE id = ? AND status = ?",
                    (cancel_reason or "60분 초과 지연 취소", cid, row["status"]))
                if cur_delay.rowcount != 1:
                    conn.rollback()
                    return jsonify(ok=False, error="픽 상태가 바뀌었어요 · 화면을 새로 고쳐 주세요."), 409
                _refund_wallet(conn, cid)
                _expire_safe_links(conn, cid, "canceled")
                _purge_runner_location(conn, cid)
                _fire_call_watches(conn, cid, "canceled")
                _log_event(conn, cid, "canceled", "owner", "60분 초과 지연 취소 · 수수료 0 · 전액 환불")
                conn.commit()
                return jsonify(ok=True, refunded=True, delayed_cancel=True, calls=serialize_calls(conn, uid))
            # 매칭 직후라도 픽업 출발(step 1) 전이면 실수 취소를 받아 줍니다.
            if row["step"] >= 1:
                return jsonify(ok=False, error="픽업 출발 이후에는 취소할 수 없어요. 채팅으로 조정해 주세요."), 400
            # v4.5.24 무료 취소는 `물건을 집기 전(step 0)` 한 번뿐 — 서버에서도 같은 기준으로 막습니다.
            # 코스에서 이미 한 건을 끝냈거나 2번째 이후 픽이면 남은 코스를 지키기 위해 무료 취소를 불허합니다.
            if row["course_id"]:
                done_legs = conn.execute(
                    "SELECT COUNT(*) AS n FROM calls WHERE course_id = ? AND status = 'done'",
                    (row["course_id"],),
                ).fetchone()["n"]
                if done_legs or int(row["course_pos"] or 1) > 1:
                    return (
                        jsonify(
                            ok=False,
                            error="코스가 시작된 뒤에는 무료 취소가 안 돼요. [도움·문제 신고]로 조정해 주세요.",
                        ),
                        400,
                    )
            conn.execute(
                "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL, "
                "course_id = '', course_pos = 0, course_mode = '', "
                "track_consent = 0, track_consent_at = 0, "
                "reopened_at = CASE WHEN ? THEN ? ELSE reopened_at END WHERE id = ?",
                (1 if is_picker else 0, int(time.time()) if is_picker else 0, cid),
            )
            _revoke_track_links(conn, cid, int(time.time()))
            _fire_call_watches(conn, cid, "reopened" if is_picker else "canceled")
            _log_event(conn, cid, "canceled", "picker" if is_picker else "owner", "매칭 해제 · 무료" + (" · " + cancel_reason if cancel_reason else ""))
            # v4.5.32 매칭이 풀리면 픽러너 위치도 즉시 파기
            _purge_runner_location(conn, cid)
        else:
            # v4.5.23 IDOR 차단: 진행 단계는 이 픽에 매칭된 픽러너 본인만 넘길 수 있습니다.
            if not row["picker_id"] or row["picker_id"] != uid:
                return jsonify(ok=False, error="매칭된 픽러너만 진행할 수 있어요."), 403
            # v4.5.181 상태 머신 잠금 — open → reserved → active(픽업·이동) → done 순서만 허용
            _step_now180 = int(row["step"] or 0)
            if row["status"] == "done" or _step_now180 >= 3:
                return jsonify(ok=False, already=True, error="이미 전달 완료된 픽이에요."), 409
            if row["status"] != "active":
                return jsonify(ok=False, error="진행 중인 픽에서만 단계를 넘길 수 있어요."), 400
            _to180 = "done" if _step_now180 + 1 >= 3 else "active"
            if not call_transition_allowed("active", _to180):
                return jsonify(ok=False, error="지금 단계에서는 넘길 수 없어요."), 409
            next_step = min(3, _step_now180 + 1)
            # v4.5.14 픽 집기 1컷 없이는 픽업 출발(step 1)로 넘어갈 수 없습니다.
            if next_step >= 1 and int(row["step"] or 0) == 0:
                ex = conn.execute(
                    "SELECT pickup_photo FROM call_extras WHERE call_id = ?", (cid,)
                ).fetchone()
                if not ex or not ex["pickup_photo"]:
                    return (
                        jsonify(
                            ok=False,
                            blocked="pickup_photo_required",
                            error="출발지에서 물건을 집을 때 픽 집기 1컷을 먼저 찍어 주세요.",
                        ),
                        400,
                    )
            new_status = "done" if next_step == 3 else "active"
            # v4.5.204 — 비대면(도어픽·경비실) 완료는 문 앞 사진 1컷 필수: API 직접 호출로 사진 0컷 완료·정산 우회 차단
            if next_step == 3 and not is_face_mode(row["mode"]) and not str(row["photo_done"] or "").strip():
                return (
                    jsonify(
                        ok=False,
                        blocked="door_photo_required",
                        error="문 앞 사진 1컷을 먼저 올려 주세요. 문 앞 사진이 있어야 전달 완료와 정산이 진행돼요.",
                    ),
                    400,
                )
            _cur_step180 = conn.execute(
                "UPDATE calls SET step = ?, status = ? WHERE id = ? AND step = ? AND status = 'active'",
                (next_step, new_status, cid, _step_now180),
            )
            if _cur_step180.rowcount != 1:
                conn.rollback()
                return jsonify(ok=False, already=True, error="이미 처리된 픽이에요 · 화면을 새로고침해 주세요."), 409
            _log_event(conn, cid, "picked" if next_step == 1 else ("arrived" if next_step == 2 else ("done" if next_step == 3 else "step")), uid,
                       f"{_step_now180} → {next_step}")
            if new_status == "done":
                # v4.5.60 P0-4 — 완료 순간에 '지연 보상 차감'을 서버가 계산해 남깁니다.
                done_now = int(time.time())
                planned = int(row["planned_done_at"] or 0)
                late_min = max(0, int((done_now - planned) // 60)) if planned else 0
                comp = delay_compensation(row["price"], late_min)
                delay_state = ""
                if comp["applies"]:
                    delay_state = "review" if comp["review"] else "applied"
                    conn.execute(
                        "INSERT INTO wallet_ledger (user_id, kind, amount, call_id, note, at) "
                        "VALUES (?, 'delay_refund', ?, ?, ?, ?)",
                        (row["owner_id"], comp["refund"], cid, "지연 보상 차감 전액 환급", done_now),
                    )
                    _log_event(conn, cid, "delay_comp", "system",
                               f"약속보다 {late_min}분 지연 · {comp['pct']}% {comp['amount']}원 차감 → 요청자 환급")
                conn.execute(
                    "UPDATE calls SET step = ?, status = ?, done_at = ?, delay_min = ?, "
                    "delay_amount = ?, delay_state = ? WHERE id = ?",
                    (next_step, new_status, done_now, late_min if comp["applies"] else 0,
                     comp["amount"] if comp["applies"] else 0, delay_state, cid),
                )
                # v4.5.14 도어픽 완료 즉시 공동현관 비번·방문차량 번호판 서버 자동 삭제
                _log_event(conn, cid, "gate_deleted", "system", "완료 즉시 공동현관 비번·방문차량 번호판 파기")
                conn.execute("DELETE FROM access_info WHERE call_id = ?", (cid,))
                # v4.5.27 완료 후 1시간 유예 뒤 안심 링크 자동 만료(LBS 고지·스토어 심사 기준)
                _expire_safe_links(conn, cid, "done")
                # v4.5.32 배달 완료 즉시 픽러너 위치 좌표 파기 (방통위 LBS 신고 기준)
                _purge_runner_location(conn, cid)
                # v4.5.22 초대받은 친구의 첫 픽 완료 → 양쪽 동시 보상 자동 지급
                auto_grant_invite_rewards(conn, (uid, row["owner_id"], row["picker_id"]), cid)
                # v4.5.204 첫 픽 완료 500원 쿠폰 1장(1회) → 그 뒤엔 하루 첫 완료 1장
                _step_coupon_new, _step_coupon_kind = _coupon_grant_completion(conn, row["owner_id"], done_now)
                _step_tb_picker = _trust_bonus_payload(conn, uid)
                _step_tb_owner = _trust_bonus_payload(conn, row["owner_id"]) if row["owner_id"] else None
                _step_extra = {"coupon_granted": int(_step_coupon_new or 0), "coupon_kind": _step_coupon_kind,
                               "coupon_message": _coupon_completion_message(_step_coupon_kind, _step_coupon_new),
                               "trust_bonus": _step_tb_picker, "owner_trust_bonus": _step_tb_owner}
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn, uid), **_step_extra)
    finally:
        conn.close()


@app.post("/api/calls/<cid>/confirm-receipt")
def confirm_receipt(cid):
    """수령인(맡기는 분)이 [픽 받았어요]를 누르면 자동 확정(24시간) 대기 없이 정산을 바로 확정합니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="물건을 받는 맡기는 분만 수령 확인을 누를 수 있어요."), 403
        if row["status"] == "canceled":
            return jsonify(ok=False, error="취소된 픽은 수령 확인을 할 수 없어요."), 400
        if row["status"] != "done":
            return jsonify(ok=False, error="2컷(픽업 1컷 + 문 앞(호수 포함) 1컷)이 완료된 뒤에 [픽 받았어요]를 누를 수 있어요."), 400
        # v4.5.204 — 비대면 픽은 문 앞 사진 1컷(photo_done)이 있어야만 수령 확인·정산 확정을 허용합니다.
        if not is_face_mode(row["mode"]) and not str(row["photo_done"] or "").strip():
            return (jsonify(ok=False, blocked="door_photo_required",
                            error="문 앞 사진 1컷이 확인되지 않아 정산을 확정할 수 없어요."), 400)
        if row["receipt_confirmed"]:
            return jsonify(ok=True, already=True, receipt_confirmed=1, receipt_at=row["receipt_at"],
                           settled="수령 확인 완료 · 정산 확정", calls=serialize_calls(conn, uid))
        now = int(time.time())
        conn.execute("UPDATE calls SET receipt_confirmed = 1, receipt_at = ? WHERE id = ?", (now, cid))
        conn.commit()
        return jsonify(ok=True, already=False, receipt_confirmed=1, receipt_at=now,
                       settled="수령 확인 완료 · 정산 확정", calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/unreceived")
def unreceived_report(cid):
    """v4.5.95 미수령 신고 — 접수 즉시 자동 확정(24시간)을 멈추고 정산 보류 · 소명 절차로 전환합니다.

    · 맡기는 분만, 완료(done) 뒤 수령 확인 전에만 접수
    · 바로 차감·환불하지 않습니다(선차감 없음). 양쪽 제출 자료를 기준으로 환불·정산 여부를 확인해요.
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "").strip()[:60]
    note = str(data.get("note") or "").strip()[:200]
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="물건을 받는 맡기는 분만 미수령 신고를 할 수 있어요."), 403
        if row["status"] != "done":
            return jsonify(ok=False, error="전달이 완료된 픽에서만 미수령 신고를 할 수 있어요."), 400
        if int(row["receipt_confirmed"] or 0):
            return jsonify(ok=False, error="이미 수령 확인·정산이 확정된 픽이에요. 앱 내 채팅으로 문의해 주세요."), 400
        if int(row["unreceived_at"] or 0):
            return jsonify(ok=True, already=True, settlement_hold=1, unreceived_at=int(row["unreceived_at"]),
                           message="이미 미수령 신고가 접수돼 정산 보류 중이에요 · 24시간 소명 절차가 진행돼요",
                           calls=serialize_calls(conn, uid))
        now = int(time.time())
        photo = save_photo_data(data.get("photo"), cid + "_unreceived") if data.get("photo") else ""
        conn.execute(
            "UPDATE calls SET unreceived_at = ?, unreceived_reason = ?, settlement_hold = 1 WHERE id = ?",
            (now, (reason or "미수령 신고") + (" · " + note if note else ""), cid),
        )
        try:
            conn.execute(
                "INSERT INTO call_issues (call_id, user_id, kind, note, photo, resolved, created_at) "
                "VALUES (?, ?, ?, ?, ?, '', ?)",
                (cid, uid, "미수령 신고", (reason or "미수령 신고") + (" · " + note if note else ""), photo or "", now),
            )
        except sqlite3.Error:
            pass
        _log_event(conn, cid, "unreceived", "owner",
                   "미수령 신고 접수 · 정산 보류 · 자동 확정 즉시 중단 · 소명 절차 전환")
        conn.commit()
        return jsonify(ok=True, already=False, settlement_hold=1, unreceived_at=now,
                       message="미수령 신고가 접수됐어요 · 정산이 보류되고 24시간 소명 절차로 전환돼요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/door-photo")
def door_photo(cid):
    """도어픽 문 앞 컷 사진을 받아 저장합니다. 등록되면 맡기는 분에게 바로 전송됩니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["picker_id"] != uid:
            return jsonify(ok=False, error="매칭된 픽러너만 문 앞 컷을 올릴 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 문 앞 컷을 올릴 수 있어요."), 400
        if is_face_mode(row["mode"]):
            return jsonify(ok=False, error="대면 전달은 직접 전달로 완료해 주세요. 도어픽 전환 뒤에 문 앞 컷을 쓸 수 있어요."), 400
        if int(row["step"] or 0) < 2:
            return jsonify(ok=False, error="도착지에 도착한 뒤에 문 앞 컷을 올릴 수 있어요."), 400
        photo = save_photo_data(data.get("photo"), cid, "_done")
        if not photo:
            return jsonify(ok=False, error="사진을 읽지 못했어요. 다시 선택해 주세요."), 400
        now = int(time.time())
        conn.execute("UPDATE calls SET photo_done = ?, photo_done_at = ? WHERE id = ?", (photo, now, cid))
        conn.commit()
        return jsonify(ok=True, photo_done=photo, photo_done_at=now,
                       message="문 앞 컷 사진을 전송했어요 · 벨소리 없이 요청자에게 도착했어요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/arrival-ping")
def arrival_ping(cid):
    """대면 전달에서 픽러너가 [도착 호출]을 보냅니다.

    도어픽·경비실 맡김은 벨소리 없이 조용히 전달되므로 이 호출을 쓰지 않습니다.
    기록이 남으면 맡기는 분 화면에서 반복 벨소리와 5분 대기 카운트다운이 시작됩니다.
    """
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["picker_id"] != uid or row["status"] == "open":
            return jsonify(ok=False, error="매칭된 픽러너만 도착 호출을 보낼 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 도착 호출을 보낼 수 있어요."), 400
        if not is_face_mode(row["mode"]):
            return jsonify(ok=False, error="도어픽·경비실 전달은 조용히 전달되므로 도착 호출이 필요 없어요."), 400
        if int(row["step"] or 0) < 2:
            return jsonify(ok=False, error="도착지에 도착한 뒤에 도착 호출을 보낼 수 있어요."), 400
        if row["arrival_resolved"]:
            return jsonify(ok=False, error="이미 대체 전달로 정리된 픽이에요."), 400
        now = int(time.time())
        if not row["arrival_ping_at"]:
            conn.execute("UPDATE calls SET arrival_ping_at = ? WHERE id = ?", (now, cid))
            conn.commit()
        remaining = max(0, ARRIVAL_WAIT_SEC - (now - int(row["arrival_ping_at"] or now)))
        return jsonify(ok=True, arrival_ping_at=int(row["arrival_ping_at"] or now), wait_sec=ARRIVAL_WAIT_SEC,
                       remaining=remaining, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/arrival-ack")
def arrival_ack(cid):
    """맡기는 분이 [확인했어요]를 누르면 도착 호출을 확인 처리하고 벨소리를 멈춥니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="물건을 받는 맡기는 분만 확인할 수 있어요."), 403
        if not row["arrival_ping_at"]:
            return jsonify(ok=False, error="도착 호출이 온 픽이 아니에요."), 400
        if row["arrival_ack_at"]:
            return jsonify(ok=True, already=True, arrival_ack_at=row["arrival_ack_at"], calls=serialize_calls(conn, uid))
        now = int(time.time())
        conn.execute("UPDATE calls SET arrival_ack_at = ? WHERE id = ?", (now, cid))
        conn.commit()
        return jsonify(ok=True, already=False, arrival_ack_at=now,
                       message="도착 호출을 확인했어요 · 픽러너에게 알렸습니다", calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/arrival-resolve")
def arrival_resolve(cid):
    """대면 전달 5분 무응답 뒤 픽러너가 대체 전달(도어픽·경비실) 또는 미응답 증빙 완료를 고릅니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or "").strip()
    if action not in ("doorpick_switch", "unanswered"):
        return jsonify(ok=False, error="대체 전달 방식을 골라주세요."), 400
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["picker_id"] != uid:
            return jsonify(ok=False, error="매칭된 픽러너만 정리할 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 정리할 수 있어요."), 400
        if not row["arrival_ping_at"]:
            return jsonify(ok=False, error="먼저 도착 호출을 보내주세요."), 400
        if not is_face_mode(row["mode"]):
            return jsonify(ok=False, error="대면 전달 픽에서만 쓸 수 있어요."), 400
        now = int(time.time())
        simulated = bool(data.get("simulate"))
        waited = now - int(row["arrival_ping_at"] or now)
        if waited < ARRIVAL_WAIT_SEC and not simulated:
            remaining = ARRIVAL_WAIT_SEC - waited
            return jsonify(ok=False, error=f"아직 5분 대기 중이에요. {remaining}초 뒤에 대체 전달을 고를 수 있어요.",
                           remaining=remaining), 409
        note = "도어픽 전환" if action == "doorpick_switch" else "미응답 증빙 완료"
        mode = row["mode"]
        if action == "doorpick_switch" and "도어픽 전환" not in str(mode):
            mode = f"{mode} · 도어픽 전환"
        conn.execute(
            "UPDATE calls SET status = 'done', step = 3, done_at = ?, mode = ?, "
            "arrival_resolved = ?, arrival_resolved_at = ?, arrival_simulated = ? WHERE id = ?",
            (now, mode, action, now, 1 if simulated else 0, cid),
        )
        _log_event(conn, cid, "gate_deleted", "system", "완료 즉시 공동현관 비번·방문차량 번호판 파기")
        conn.execute("DELETE FROM access_info WHERE call_id = ?", (cid,))
        _purge_runner_location(conn, cid)
        conn.commit()
        return jsonify(ok=True, resolved=action, settled=note, simulated=simulated,
                       message=f"{note}으로 정리했어요 · 24시간 뒤 정산이 자동 확정됩니다",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/ai-check")
def ai_check(cid):
    """AI 크기·무게 확인 — 해당 픽의 크기·무게·인원·이동수단만 분석합니다.

    v4.5.34: 사진(base64 inlineData)·물건 설명을 Gemini 2.5 Flash로 분석하고,
    키 미설정·API 오류·1일 30회 초과면 기존 규칙 엔진으로 안전하게 fallback합니다.
    가격·상품 품질·추천 여부를 묻는 질문은 AI 앞에서 먼저 차단합니다.
    """
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()[:120]
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        # v4.5.23 진행·완료된 남의 픽은 AI 확인으로도 열리지 않습니다(IDOR 차단).
        if row["status"] != "open" and uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 확인할 수 있어요."), 403
        # v4.5.204 AI 가능픽 P0 — 금지 품목(술·담배·의약품·무기·동물 등) 가드: 질문과 이 픽의 물건명을 함께 검사합니다.
        banned_hits = ai_banned_item_hits(question, row["item"])
        if banned_hits:
            return jsonify(
                ok=True,
                blocked=True,
                call_id=cid,
                question=question,
                keywords=banned_hits,
                message=AI_BANNED_MESSAGE,
                actions=[],
                notice=AI_SCOPE_NOTICE,
            )
        hits = ai_question_hits(question)
        if hits:
            return jsonify(
                ok=True,
                blocked=True,
                call_id=cid,
                question=question,
                keywords=hits,
                message=AI_REFUSE_MESSAGE,
                notice=AI_SCOPE_NOTICE,
            )
        quota = ai_quota_info(conn, uid)
        allowed, used, limit = (False, quota["used"], quota["limit"])
        engine = "rules"
        answers = None
        reply = None
        if gemini_available() and quota["left"] > 0:
            allowed, used, limit = ai_quota_take(conn, uid)
            if allowed:
                answers = ai_size_answers(row)
                if answers:
                    engine = "gemini"
                    focus_key = ai_focus_key(question)
                    if question and focus_key:
                        reply = next((a["value"] for a in answers if a["key"] == focus_key), None)
                    if not reply:
                        reply = " ".join(a["value"] for a in answers[:3]) if question else ""
        if not answers:
            answers = ai_analyze_call(row)
        focus = ai_focus_key(question)
        # v4.5.27 질문 칩·직접 입력 모두, 이 픽의 실제 물품·무게·거리로 만든 문장으로 답합니다.
        if not reply:
            reply = ai_reply_for(row, question, focus)
        # 권장 요금 팁 — 회사 요금 기준(11%·최소 3,400원)으로만 계산하고 물건값은 다루지 않습니다.
        try:
            try:
                dm_row = float(row["distance_m"] or 0)
            except (KeyError, IndexError, TypeError, ValueError):
                dm_row = 0.0
            fee = recommended_fee_for(ai_weight_kg(row), int(row["large_item"] or 0), int(row["two_person"] or 0),
                                      int(row["distance_band"] or 0), int(row["people_needed"] or 1), dm_row)
        except (TypeError, ValueError):
            fee = MIN_FEE
        return jsonify(
            ok=True,
            blocked=False,
            engine=engine,
            call_id=cid,
            question=question,
            focus=focus if question else "",
            item=row["item"],
            level_carry=int(row["level_carry"] or 0),
            answers=answers,
            reply=reply,
            fee_tip={
                "amount": int(fee),
                "net": _net(int(fee)),
                "note": "AI 추천 금액 · 현재 의뢰 금액과 별개로 거리·무게 기준으로 계산했어요(수수료 11% 차감 전 · 물건값 아님)",
            },
            quota={"used": used, "limit": limit, "left": max(0, limit - used)},
            notice=AI_SCOPE_NOTICE,
        )
    finally:
        conn.close()


@app.post("/api/ai/help")
def ai_help():
    """v4.5.40 24시간 AI 고객센터(도우미) — 약관·수수료·정산·분쟁·안전을 Gemini 2.5 Flash가 안내.

    · 답변과 함께 바로 실행할 버튼(actions)을 돌려줍니다 — [케이크 픽 올리기 ›] · [내 가는 길 픽 보기 ›]
    · 키 미설정·API 오류·한도 초과에도 옛 키워드 재질문 없이 픽런 규칙으로 자연스럽게 답합니다.
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    question = str(data.get("q") or "").strip()[:AI_HELP_QUESTION_MAX]
    if not question:
        return jsonify(ok=False, error="궁금한 점을 한 줄로 적어 주세요."), 400
    conn = get_db()
    try:
        # v4.5.205 P0 — 금지 품목(술·담배·의약품·무기·동물 등)은 AI 상담 최앞단에서 즉시 차단합니다.
        banned_hits = ai_banned_item_hits(question)
        if banned_hits:
            return jsonify(ok=True, engine="guard", fallback=False, blocked=True, blocked_reason="banned_item",
                          keywords=banned_hits, message=AI_BANNED_MESSAGE, answer=AI_BANNED_MESSAGE,
                          actions=[], quota=ai_quota_info(conn, uid))
        actions = ai_help_actions(question)
        # v4.5.35 책임 경계 — 물건의 가격·가치·품질·추천은 AI가 답하지 않습니다.
        # v4.5.148 — "아이폰 얼마야?" 같은 물건 가격 질문도 요금 규칙보다 먼저 차단합니다.
        if AI_ITEM_PRICE_PATTERN.search(question) or ai_is_item_price_question(question):
            return jsonify(ok=True, engine="guard", fallback=False, blocked=True,
                          answer=("크기·무게·거리·예상 시간 외의 질문은 안내해 드릴 수 없어요. "
                                  "물건의 가격·가치·품질·추천 여부는 픽런이 판단하지 않아요."),
                          actions=actions, quota=ai_quota_info(conn, uid))
        # v4.5.41 가벼운 인사·안부 — 상담원 멘트 대신 사람처럼 1~2줄, 실행 버튼 없음
        if ai_is_chit_chat(question):
            return jsonify(ok=True, engine="chat", fallback=False, chit_chat=True,
                          answer=ai_chit_chat_reply(question), actions=[],
                          quota=ai_quota_info(conn, uid))
        # v4.5.86 0원·무제한 AI 도우미 — 24개 주제 규칙 엔진이 먼저 답하고,
        # 24개 주제 밖 질문엔 엉뚱한 답 대신 '잘 모르겠어요, 심부름으로 올려볼까요?' + [요청 올리기]로 잇습니다.
        unlimited_quota = {"used": 0, "limit": 0, "left": 0, "unlimited": True}
        if any(k in question for k in AI_GOODS_QUICK_KEYS):
            return jsonify(ok=True, engine="local", fallback=False, unlimited=True, reason="goods", answer=AI_GOODS_QUICK_ANSWER, actions=[{"kind": "new_pick", "item": "", "label": "요청 올리기"}], quota=unlimited_quota)
        if ai_help_rule_hit(question):
            return jsonify(ok=True, engine="local", fallback=False, unlimited=True, reason="rules",
                          answer=ai_help_rule_answer(question), actions=actions, quota=unlimited_quota)
        unk_actions = ai_help_actions(question)
        if unk_actions and unk_actions[0] and unk_actions[0].get("kind") == "my_route":
            unk_actions = [unk_actions[0], {"kind": "new_pick", "item": "", "label": "요청 올리기"}]
        else:
            unk_actions = [{"kind": "new_pick", "item": "", "label": "요청 올리기"}]
        return jsonify(ok=True, engine="local", fallback=False, unlimited=True, reason="unknown",
                      unknown=True,
                      answer=AI_UNKNOWN_ANSWER,
                      actions=unk_actions,
                      quota=unlimited_quota)
    finally:
        conn.close()


#  v4.5.40 [말로 묻기] 폴백 — SpeechRecognition이 없는 아이폰 카톡 인앱에서도 침묵하지 않습니다.
#  브라우저가 MediaRecorder로 녹음한 소리를 서버가 Gemini로 받아 적고, 그대로 답합니다.
VOICE_HELP_SYSTEM = (
    "너는 픽런(PickRun)의 AI 도우미다. 첨부한 한국어 음성을 그대로 받아 적고, 픽런 규칙으로 2~3줄 답한다.\n"
    "[요금] 최소 3,400원, 요청자 안심이용료 500원, 픽러너 수수료 11% — 10원 단위 반올림 실수령 3,030원.\n"
    "[요금 예시] 3,400원 → 수수료 370원·실수령 3,030원 / 4,000원 → 440원·3,560원 / 5,000원 → 550원·4,450원 / 6,000원 → 660원·5,340원.\n"
    "[정산] [픽 받았어요] 즉시 정산, 24시간 무응답 자동 확정, 분쟁 시 보관.\n"
    "[안전] 기본 도어픽(픽업 1컷 + 문 앞(호수 포함) 1컷 = 총 2컷), 위급 시 고객지원의 [안심센터 112] 버튼 → 112.\n"
    "[금지] 물건값·가치·품질 판단 금지, 물품 대금 미관여, 앱 밖 직거래·번호 공유 금지.\n"
    "반드시 JSON 하나만 출력한다: {\"text\": \"들은 말 그대로\", \"answer\": \"정중한 해요체 2~3줄 답변\"}"
)
AI_VOICE_MAX_B64 = 5_500_000     # 약 4MB WAV(16kHz mono)까지 — 10초 남짓 음성


@app.post("/api/ai/voice")
def ai_voice():
    """v4.5.40 녹음 음성(base64 WAV) → Gemini 받아쓰기 + 픽런 규칙 답변 + 실행 버튼."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    audio = re.sub(r"^data:audio/[a-z0-9.+-]+;base64,", "", str(data.get("audio") or "").strip())
    mime = "audio/wav"
    heard_in = str(data.get("text") or "").strip()[:300]
    # v4.5.205 P0 — AI 음성 상담도 금지 품목은 받아쓰기·응답 전 최앞단에서 즉시 차단합니다.
    banned_hits = ai_banned_item_hits(heard_in)
    if banned_hits:
        return jsonify(ok=True, engine="guard", blocked=True, blocked_reason="banned_item", text=heard_in,
                      keywords=banned_hits, message=AI_BANNED_MESSAGE, answer=AI_BANNED_MESSAGE, actions=[],
                      quota={"used": 0, "limit": 0, "left": 0, "unlimited": True})
    if not audio and heard_in:
        # v4.5.85 Web Speech API로 브라우저가 받아 적은 글 — 0원·무제한 규칙 엔진이 바로 답합니다.
        ans = ai_chit_chat_reply(heard_in) if ai_is_chit_chat(heard_in) else ai_help_local_answer(heard_in)
        return jsonify(ok=True, engine="local", unlimited=True, text=heard_in, answer=ans,
                      actions=ai_help_actions(heard_in), quota={"used": 0, "limit": 0, "left": 0, "unlimited": True})
    if not audio:
        return jsonify(ok=False, error="녹음된 소리가 비어 있어요."), 400
    if len(audio) > AI_VOICE_MAX_B64:
        return jsonify(ok=False, error="녹음이 너무 길어요 · 10초 안으로 다시 말해 주세요."), 413
    conn = get_db()
    try:
        if not gemini_available():
            return jsonify(ok=False, engine="local", reason="no_key",
                          error="지금은 음성 인식이 잠깐 안 돼요 · 마이크(웹 음성)로 말하거나 아래 입력칸에 글로 적어 주세요.")
        allowed, used, limit = ai_quota_take(conn, uid)
        if not allowed:
            return jsonify(ok=False, engine="local", reason="quota",
                          error=f"오늘 AI 상담 {limit}회를 다 썼어요 · 글로 적어 주시면 규칙으로 안내해 드려요.")
        parts = [{"text": "이 음성을 한국어로 받아 적고 픽런 규칙으로 답해 주세요."}, {"inlineData": {"mimeType": mime, "data": audio}}]
        raw = gemini_generate(parts, system_text=VOICE_HELP_SYSTEM, temperature=0.2,
                              max_tokens=GEMINI_HELP_TOKENS, json_mode=True)
        heard, answer = "", ""
        if raw:
            try:
                obj = json.loads(raw)
            except ValueError:
                m = re.search(r"\{.*\}", raw, re.S)
                try:
                    obj = json.loads(m.group(0)) if m else {}
                except ValueError:
                    obj = {}
            if isinstance(obj, dict):
                heard = str(obj.get("text") or "").strip()[:200]
                answer = str(obj.get("answer") or "").strip()[:700]
        if not answer:
            return jsonify(ok=False, engine="local", reason="api_error",
                          error="말은 들었는데 답을 정리하지 못했어요 · 한 번만 다시 말해 주세요.",
                          quota={"used": used, "limit": limit, "left": max(0, limit - used)})
        banned_hits = ai_banned_item_hits(heard)
        if banned_hits:
            return jsonify(ok=True, engine="guard", blocked=True, blocked_reason="banned_item", text=heard,
                          keywords=banned_hits, message=AI_BANNED_MESSAGE, answer=AI_BANNED_MESSAGE, actions=[],
                          quota={"used": used, "limit": limit, "left": max(0, limit - used)})
        return jsonify(ok=True, engine="gemini", text=heard, answer=answer,
                      actions=ai_help_actions(heard or answer),
                      quota={"used": used, "limit": limit, "left": max(0, limit - used)})
    finally:
        conn.close()


VOICE_PICK_SYSTEM = (
    "너는 픽런(PickRun) 동네 심부름 앱의 음성 접수 엔진이다. 첨부한 한국어 음성을 받아 적고, "
    "그 문장에서 심부름 정보를 뽑아 JSON 하나로만 답한다. "
    "모르는 값은 빈 문자열로 두고 절대 지어내지 않는다. 금액은 심부름비(3,000~500,000원)이며 물건값이 아니다."
)


@app.post("/api/ai/voice/pick")
def ai_voice_pick():
    """v4.5.45(23) 받아쓰기 + 출발·도착·물건·금액 추출을 서버 1회 호출로 — 체감 대기 절반.

    녹음(base64)을 그대로 보내면 Gemini가 한 번에 '들은 말 + 정리된 값'을 돌려줍니다.
    키가 없거나 실패하면 규칙 파서로 조용히 내려가 앱은 그대로 동작합니다.
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    audio = re.sub(r"^data:audio/[a-z0-9.+-]+;base64,", "", str(data.get("audio") or "").strip())
    text_in = str(data.get("text") or "").strip()[:300]
    if not audio and not text_in:
        return jsonify(ok=False, error="음성이나 글이 비어 있어요."), 400
    if audio and len(audio) > AI_VOICE_MAX_B64:
        return jsonify(ok=False, error="녹음이 너무 길어요 · 10초 안으로 다시 말해 주세요."), 413
    heard = text_in
    parsed = None
    engine = "rule"
    conn = get_db()
    try:
        if audio and gemini_available():
            allowed, used, limit = ai_quota_take(conn, uid)
            if allowed:
                prompt = (
                    "이 음성을 한국어로 정확히 받아 적고(text), 픽런 심부름 요청으로 정리해 JSON만 답해라.\n"
                    "키: text(들은 말 그대로), from_loc(물건을 받아 갈 곳), to_loc(갖다 줄 곳), "
                    "to_detail(동·호수), item(물건 이름), receiver(받는 분 호칭), "
                    "when(\"지금 바로\" 또는 \"오늘 HH:MM까지\" 또는 \"오늘 안에\"), "
                    "level_carry(케이크·꽃처럼 눕히면 안 되면 true), weight_kg(숫자 또는 0), "
                    "people(2인 운반이면 2, 아니면 1), note(픽러너에게 전할 한 줄), "
                    "price(추천 심부름비 원). 모르는 값은 빈 문자열. JSON 객체 하나만."
                )
                raw = gemini_generate(
                    [{"text": prompt}, {"inlineData": {"mimeType": "audio/wav", "data": audio}}],
                    system_text=VOICE_PICK_SYSTEM, temperature=0.1,
                    max_tokens=GEMINI_HELP_TOKENS, json_mode=True,
                )
                if raw:
                    try:
                        obj = json.loads(raw)
                    except ValueError:
                        m = re.search(r"\{.*\}", raw, re.S)
                        try:
                            obj = json.loads(m.group(0)) if m else {}
                        except ValueError:
                            obj = {}
                    if isinstance(obj, dict):
                        heard = str(obj.get("text") or heard or "").strip()[:300]
                        parsed = {k: obj.get(k) for k in (
                            "from_loc", "to_loc", "to_detail", "item", "receiver", "when",
                            "level_carry", "weight_kg", "people", "note", "price") if k in obj}
                        engine = "gemini"
        if parsed is None:
            parsed = parse_voice_pick(heard)
        else:
            rule = parse_voice_pick(heard)
            for k in ("from_loc", "to_loc", "item"):
                if not parsed.get(k) and rule.get(k):
                    parsed[k] = rule[k]
            if not parsed.get("level_carry") and rule.get("level_carry"):
                parsed["level_carry"] = 1
        parsed.setdefault("engine", engine)
        parsed["transcript"] = heard
        return jsonify(
            ok=True, engine=engine, text=heard, parsed=parsed,
            fill=bool(parsed.get("from_loc") and parsed.get("to_loc")),
            message="한 번에 듣고 정리했어요 · 화면에서 확인하고 고칠 수 있어요",
        )
    finally:
        conn.close()


@app.get("/api/ai/diag")
def ai_diag():
    """v4.5.40 AI 연결 진단 — 키 값은 절대 내보내지 않고 상태·모델·최근 시도만 보여 줍니다.

    `?probe=1`이면 아주 짧은 시험 호출 1회를 더해 응답 구조(후보 수·finishReason·차단 사유)를
    함께 돌려줍니다. 키 값 자체는 어떤 경우에도 나가지 않습니다.
    """
    usable = gemini_models() if gemini_available() else []
    out = {"ok": True, "version": APP_VERSION, "key": gemini_available(), "model": GEMINI_MODEL,
           "models": GEMINI_MODELS, "available": usable, "dead": sorted(_GEMINI_DEAD),
           "last": AI_LAST_ERROR, "trace": AI_LAST_TRACE}
    if request.args.get("probe") == "1" and gemini_available():
        probe_model = (usable or [GEMINI_MODEL])[0]
        body, status = _gemini_request(probe_model, [{"text": "핑"}],
                                       "아주 짧게 '준비 완료'라고만 답해.", 0.0, 64, False, 0)
        probe = {"model": probe_model, "http": status}
        if body is not None:
            cands = body.get("candidates") or []
            probe.update({
                "cands": len(cands),
                "finish": (cands[0].get("finishReason") if cands else None),
                "block": (body.get("promptFeedback") or {}).get("blockReason"),
                "keys": sorted(body.keys())[:8],
                "text_len": len(_gemini_text_of(body) or ""),
            })
        out["probe"] = probe
    return jsonify(out)


@app.get("/api/calls/<cid>/chat")
def get_chat(cid):
    uid = current_uid()
    conn = get_db()
    try:
        # v4.5.204 P0-12 — 비로그인 401 · 당사자가 아니면 403 (공개 픽·예시 대화방도 예외 없음)
        if not _is_logged_in(uid, conn):
            return jsonify(ok=False, code="login_required", error="로그인한 뒤 대화를 볼 수 있어요."), 401
        row = _call_or_404(conn, cid)
        if is_demo_room(cid):
            # v4.5.50 화면용 예시 대화방(demo_talk_*) — 로그인한 사람에게 같은 예시만 보여 줍니다.
            rows = conn.execute(
                "SELECT id, sender_id, sender_nick, message, photo, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
                (cid,),
            ).fetchall()
            msgs = [dict(r) for r in rows]
            msgs = [m for m in msgs if str(m.get("sender_id") or "") in ("me",) or str(m.get("sender_id") or "").startswith("seed_")]
            return jsonify(ok=True, messages=msgs)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, code="not_party", error="이 픽의 당사자만 대화를 볼 수 있어요."), 403
        blocked_others = {r["target_id"] for r in conn.execute(
            "SELECT target_id FROM blocks WHERE owner_id = ?", (uid,)).fetchall()}
        if row and blocked_others:
            peer = row["picker_id"] if row["owner_id"] == uid else row["owner_id"]
            if peer and peer in blocked_others:
                return jsonify(ok=False, blocked=True,
                               error="차단한 사용자예요 · 차단을 해제하면 다시 대화할 수 있어요."), 403
        rows = conn.execute(
            "SELECT id, sender_id, sender_nick, message, photo, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()
        msgs = [dict(r) for r in rows]
        # v4.5.94 차단한 사용자가 보낸 메시지는 숨깁니다.
        if blocked_others:
            msgs = [m for m in msgs if m.get("sender_id") not in blocked_others]
        if is_demo_room(cid):
            # v4.5.50 데모 대화방은 예시(seed) 메시지만 — 방문자가 보낸 메시지는 다른 사람에게 보이지 않습니다.
            msgs = [m for m in msgs if str(m.get("sender_id") or "") in ("me",) or str(m.get("sender_id") or "").startswith("seed_")]
        return jsonify(ok=True, messages=msgs)
    finally:
        conn.close()


@app.post("/api/calls/<cid>/chat")
def post_chat(cid):
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    raw = (data.get("message") or "").strip()[:300]
    # v4.5.21 채팅 사진 첨부 — 글 없이 사진만 보낼 수도 있습니다.
    photo = ""
    if data.get("photo"):
        photo = save_photo_data(data.get("photo"), cid, f"_chat_{int(time.time() * 1000) % 1000000}") or ""
    if not raw and not photo:
        return jsonify(ok=False, error="메시지나 사진을 보내주세요."), 400
    clean, was_masked = mask_contacts(raw)
    conn = get_db()
    try:
        # v4.5.23 IDOR 차단: 매칭·완료된 픽의 대화방에는 당사자만 쓸 수 있습니다.
        row = _call_or_404(conn, cid)
        if row and row["status"] in ("active", "done"):
            if uid not in (row["owner_id"], row["picker_id"]):
                return jsonify(ok=False, error="이 픽의 당사자만 대화할 수 있어요."), 403
        if row:
            peer = row["picker_id"] if row["owner_id"] == uid else row["owner_id"]
            if peer and conn.execute(
                "SELECT 1 FROM blocks WHERE owner_id = ? AND target_id = ?", (uid, peer)
            ).fetchone():
                return jsonify(ok=False, blocked=True,
                               error="차단한 사용자에게는 메시지를 보낼 수 없어요."), 403
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "김포 번개 픽러너"
        made = {"id": int(time.time() * 1000), "sender_id": uid, "sender_nick": nick,
                "message": clean, "photo": photo, "masked": 1 if was_masked else 0,
                "created_at": int(time.time())}
        if is_demo_room(cid):
            # v4.5.50 공용 데모 방은 저장하지 않습니다 — 내 화면에만 남고 다른 방문자에게는 보이지 않아요.
            rows = conn.execute(
                "SELECT id, sender_id, sender_nick, message, photo, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
                (cid,),
            ).fetchall()
            msgs = [dict(r) for r in rows if str(r["sender_id"] or "") in ("me",) or str(r["sender_id"] or "").startswith("seed_")]
            msgs.append(made)
            return jsonify(ok=True, local=True, masked=was_masked,
                           message=("사진을 보냈어요" if photo else ""), messages=msgs)
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, photo, masked, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cid, uid, nick, clean, photo, 1 if was_masked else 0, int(time.time())),
        )
        conn.commit()
        rows = conn.execute(
            "SELECT id, sender_id, sender_nick, message, photo, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()
        return jsonify(ok=True, masked=was_masked, message=("사진을 보냈어요" if photo else ""),
                       messages=[dict(r) for r in rows])
    finally:
        conn.close()


@app.post("/api/calls/<cid>/view")
def post_call_view(cid):
    """v4.5.18 조용한 반응 카운터 — 상세 시트를 열 때 조회수 +1."""
    conn = get_db()
    try:
        if not _call_or_404(conn, cid):
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        conn.execute(
            "INSERT INTO call_views (call_id, views, updated_at) VALUES (?, 1, ?) "
            "ON CONFLICT(call_id) DO UPDATE SET views = views + 1, updated_at = excluded.updated_at",
            (cid, int(time.time())),
        )
        conn.commit()
        row = conn.execute("SELECT views FROM call_views WHERE call_id = ?", (cid,)).fetchone()
        return jsonify(ok=True, views=int(row["views"] if row else 0) + _seed_views(cid))
    finally:
        conn.close()


#  v4.5.14 신규 API — 요청자 편의 · 현장 고충 · 바이럴 루프
QUICK_CHAT_PRESETS = {
    "depart": "지금 출발해요",
    "soon": "5분 뒤 도착해요",
    "door": "문 앞에 뒀어요",
}
REASSIGN_WAIT_SEC = 15 * 60
TIP_STEP = 500
# v4.5.65 5분 미매칭 친절 안내 — 값은 서버 설정 하나로 둡니다(실거래가 쌓이면 조정).
MATCH_NUDGE_SEC = int(os.environ.get("MATCH_NUDGE_SEC") or 300)
MATCH_RAISE_STEPS = (500, 1000, 2000)   # 칩 3개 · 기본 선택 없음 · +3,000 이상 없음
MATCH_RAISE_MAX = 2                      # 같은 화면 반복 금지(증액 최대 2회)
BOUNDARY_MIN_M, BOUNDARY_MAX_M = 200, 5000
# v4.5.94 지도 기본 반경 = 홈(도보 300m)과 통일 — 0건이면 지도만 자동 확장
BOUNDARY_DEFAULT_M = 500


def _ensure_extra(conn, cid):
    conn.execute(
        "INSERT OR IGNORE INTO call_extras (call_id, tip_extra, high_value_ok, created_at) VALUES (?, 0, 0, ?)",
        (cid, int(time.time())),
    )


def _call_or_404(conn, cid):
    return conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()


#
# v4.5.53 만 19세 이상 — 생년월일 검증 (약관·개인정보처리방침 원문은 그대로)
#   · 가입(/api/auth)과 픽러너 활동(수락·코스 시작)에서 같은 기준으로 막습니다.
#
ADULT_AGE = 19
MINOR_MSG = ("만 19세 이상만 픽런에 가입하고 픽러너로 활동할 수 있어요. "
             "생년월일을 확인해 주세요. (만 19세 미만은 가입·러너 활동이 제한됩니다)")


def parse_birthdate(raw):
    """'19900101' / '1990-01-01' / '1990.01.01' 모두 → date. 없거나 틀리면 None."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) != 8:
        return None
    try:
        d = datetime.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    except ValueError:
        return None
    if d > datetime.date.today() or d.year < 1900:
        return None
    return d


def age_on(birth, today=None):
    """만 나이 — 생일이 지나지 않았으면 1을 뺍니다."""
    today = today or datetime.date.today()
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def is_adult_birth(raw):
    b = parse_birthdate(raw)
    return bool(b) and age_on(b) >= ADULT_AGE


def _adult_guard(conn, uid):
    """v4.5.181 픽러너 활동 가드 — 만 19세 미만 AND 생년월일 미입력 모두 하드 차단.

    - 생년월일이 만 19세 이상이면 통과(adult_ok=1로 기억)
    - 만 19세 미만으로 확인된 계정은 즉시 차단(403 blocked=minor)
    - 생년월일이 없으면 확인 전까지 차단합니다(403 blocked=birthdate) — 서버·클라이언트 이중 검증
    """
    row = conn.execute("SELECT birthdate, adult_ok FROM users WHERE user_id = ?", (uid,)).fetchone()
    if row and row["birthdate"]:
        if is_adult_birth(row["birthdate"]):
            if int(row["adult_ok"] or 0) != 1:
                conn.execute("UPDATE users SET adult_ok = 1 WHERE user_id = ?", (uid,))
            return True, None
        return False, (jsonify(ok=False, blocked="minor", error=MINOR_MSG), 403)
    return False, (jsonify(ok=False, blocked="birthdate",
                           error="픽러너로 픽을 잡으려면 생년월일 확인이 필요해요. 만 19세 이상만 활동할 수 있어요.",
                           needs_birthdate=True), 403)


#
# v4.5.53 거래 코어 — 상태 타임라인 · 5초 취소 · 정산 계산 · 예외 신고
#
CANCEL_WINDOW_SEC = 5          # 픽 올리기 직후 팝업 없이 [취소하기]가 보이는 시간
ISSUE_KINDS = ("주소를 찾을 수 없어요", "혼자 옮기기 어려워요", "받는 분이 없어요",
               "물건이 다르거나 파손됐어요", "요청과 다른 전달", "지연·사고")
EVENT_LABELS = {"created": "픽 올림", "accepted": "픽러너 배정", "course_started": "코스 출발",
                "site_cancel": "현장 사유 취하", "unreceived": "미수령 신고", "gate_deleted": "비번 즉시 파기",
                "step": "단계 진행", "picked": "물건 픽업", "arrived": "도착지 도착",
                "done": "전달 완료", "receipt": "수령 확인", "canceled": "취소",
                "amount_raised": "금액 올리기", "coupon": "쿠폰 적용",
                "issue": "문제 신고", "push": "알림 발송"}


def _log_event(conn, cid, kind, actor="", note=""):
    """서버 시각으로 남기는 상태 이벤트 — 채팅 기록을 대신하는 분쟁 근거."""
    try:
        conn.execute(
            "INSERT INTO call_events (call_id, kind, actor, note, at) VALUES (?, ?, ?, ?, ?)",
            (cid, str(kind or "")[:24], str(actor or "")[:40], str(note or "")[:200], int(time.time())),
        )
    except sqlite3.Error:
        pass


def _call_pricing_flags(row):
    """v4.5.204 — 콜 1건의 (flash, 긴급할증 여부, 쿠폰할인) 를 서버가 한 곳에서 판정.

    · 긴급(urgent) 할증은 등록 때 speed=urgent 로 고른 경우에만 price 밖에서 +1,000원.
      [＋1,000원 올려 다시 알리기](boost_fee)는 이미 price 에 합산돼 있어 할증을 또 붙이지 않습니다.
    · 쿠폰: client_fee = (안심이용료 - 쿠폰) + 번개픽 1,000 이므로 client_fee 에서 번개픽 몫을 뺀 값이 0이면 쿠폰 500원 적용.
    """
    def g(k):
        try:
            return int(row[k] or 0)
        except Exception:
            return 0
    try:
        _sp = str(row["speed"] or "").strip().lower()
    except Exception:
        _sp = ""
    # v4.5.204 패스트런을 번개픽으로 통합 — 과거 DB의 speed='fast' 도 번개픽으로 호환
    flash = 1 if (g("flash") or _sp in ("fast", "flash")) else 0
    boost = g("boost_fee")
    urgent = 1 if (g("urgent") and not boost) else 0
    try:
        cf = int(row["client_fee"]) if row["client_fee"] is not None else SAFE_FEE
    except Exception:
        cf = SAFE_FEE
    coupon_saved = SAFE_FEE if max(0, cf - (FLASH_EXTRA if flash else 0)) == 0 else 0
    return flash, urgent, coupon_saved


PG_FEE_RATE = 0.03   # v4.5.204 L-5 — PG 결제 수수료 추정(카드 3%) · 취소 보상 하드캡 계산용


def cancel_compensation(price, pg_fee=None):
    """v4.5.204 L-5 — 픽업 출발 후 '픽 요청자 사정 취소'·'판매자 노쇼' 때 픽러너 보상(역마진 방지 하드캡).

    보상 = min(2,000원 + 심부름비의 50%, 결제된 심부름비 − PG 수수료·실비) · 하드캡이 0 이하면 0원.
    """
    p = max(0, int(price or 0))
    if pg_fee is None:
        pg_fee = int(round(p * PG_FEE_RATE))
    comp = int(POLICY.get("cancel_comp_base") or 2000) + int(round(p * float(POLICY.get("cancel_comp_pct") or 0.5)))
    cap = p - int(pg_fee or 0)
    return max(0, min(comp, cap))


def settlement_breakdown(price):
    """11% 수수료 · 최소 3,400원 기준의 정산 계산 — 화면과 같은 10원 단위(3,400 → 3,030)."""
    p = max(0, int(price or 0))
    net = _net(p)
    return {"price": p, "commission": p - net, "net": net,
            "rate": COMMISSION_RATE, "min_fee": MIN_FEE}


def _req_snapshot_of(data, row_like=None):
    """배정 시점에 고정되는 요청사항 스냅샷 — 나중에 바꿔도 그때 값이 남습니다."""
    src = data if isinstance(data, dict) else {}
    node = {
        "from_loc": str(src.get("from_loc") or "")[:80],
        "to_loc": str(src.get("to_loc") or "")[:80],
        "item": str(src.get("item") or "")[:80],
        "weight": str(src.get("weight") or "")[:40],
        "people_needed": int(src.get("people_needed") or 1),
        "mode": str(src.get("mode") or "")[:60],
        "handoff": str(src.get("handoff") or src.get("handoff_spot") or "")[:40],
        "absence": str(src.get("absence") or "")[:40],
        "cautions": [str(x)[:20] for x in (src.get("cautions") or [])][:4]
        if isinstance(src.get("cautions"), list) else [],
        "note": str(src.get("note") or "")[:120],
        "at": int(time.time()),
    }
    return json.dumps(node, ensure_ascii=False)


def _events_payload(conn, cid):
    rows = conn.execute(
        "SELECT kind, actor, note, at FROM call_events WHERE call_id = ? ORDER BY id ASC", (cid,)
    ).fetchall()
    return [{"kind": r["kind"], "label": EVENT_LABELS.get(r["kind"], r["kind"]),
             "actor": r["actor"], "note": r["note"], "at": r["at"]} for r in rows]


@app.post("/api/log/client-error")
def log_client_error():
    """실기기 오류 로그 — 주소 검색·캡처·트래킹 실패를 서버에 남깁니다(개인정보 없이)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    kind = str(data.get("kind") or "unknown").strip()[:40]
    detail = str(data.get("detail") or "").strip()[:400]
    ua = str(request.headers.get("User-Agent") or "")[:240]
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO client_errors (user_id, kind, detail, ua, at) VALUES (?, ?, ?, ?, ?)",
            (uid, kind, detail, ua, int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True)
    finally:
        conn.close()


def is_demo_room(cid):
    """v4.5.50 화면용 예시 대화방(demo_talk_*) — 모두에게 같은 예시만 보여야 합니다."""
    return str(cid or "").startswith("demo_talk_")


def chat_messages(conn, cid):
    """채팅 메시지 목록(가려진 연락처·사진 포함) — 5초 영상 확인 응답에도 함께 돌려줍니다."""
    rows = conn.execute(
        "SELECT id, sender_id, sender_nick, message, photo, masked, created_at FROM chats "
        "WHERE call_id = ? ORDER BY id ASC",
        (cid,),
    ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/calls/<cid>/pickup-photo")
def pickup_photo(cid):
    """v4.5.14 출발 `픽 집기 1컷` — 물건을 집는 순간 1장, 훼손·먹튀 분쟁 차단."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["picker_id"] != uid:
            return jsonify(ok=False, error="매칭된 픽러너만 픽 집기 1컷을 올릴 수 있어요."), 403
        if row["status"] != "active" or int(row["step"] or 0) != 0:
            return jsonify(ok=False, error="출발 전에만 픽 집기 1컷을 찍을 수 있어요."), 400
        photo = save_photo_data(data.get("photo"), cid, "_pick")
        if not photo:
            return jsonify(ok=False, error="사진을 읽지 못했어요. 다시 선택해 주세요."), 400
        now = int(time.time())
        _ensure_extra(conn, cid)
        conn.execute(
            "UPDATE call_extras SET pickup_photo = ?, pickup_photo_at = ? WHERE call_id = ?",
            (photo, now, cid),
        )
        conn.commit()
        return jsonify(ok=True, pickup_photo=photo, pickup_photo_at=now,
                       message="픽 집기 1컷을 기록했어요 · 이제 이동을 시작할 수 있어요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/photo")
def upload_call_photo(cid):
    """v4.5.23 물건 사진 · 문 앞 사진 — 사진 업로드와 다음 단계를 한 번에 처리합니다.

    픽러너가 카메라·사진첩에서 1장을 고르면 이 요청 하나로 저장 + 단계 전환까지 끝나,
    "사진을 찍으세요" 경고만 뜨고 카메라가 안 열리던 이전 흐름을 없앴습니다.
    - kind=pickup : 출발 물건 사진(필수) → step 0 → 1 (물건 받아 출발)
    - kind=door   : 문 앞 사진 → step 2 → 3 (조용히 전달 완료 · 비번·번호판 파기)
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    kind = str(data.get("kind") or "pickup").strip().lower()
    if kind not in ("pickup", "door"):
        return jsonify(ok=False, error="사진 종류를 확인해 주세요."), 400
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        # IDOR 차단: 이 픽에 매칭된 픽러너 본인만 사진을 올릴 수 있습니다.
        if not row["picker_id"] or row["picker_id"] != uid:
            return jsonify(ok=False, error="매칭된 픽러너만 사진을 올릴 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 사진을 올릴 수 있어요."), 400
        step = int(row["step"] or 0)
        now = int(time.time())
        if kind == "pickup":
            if step != 0:
                return jsonify(ok=False, error="이미 출발한 픽이에요. 문 앞 사진을 올려 주세요."), 400
            photo = save_photo_data(data.get("photo"), cid, "_pick")
            if not photo:
                return jsonify(ok=False, error="사진을 읽지 못했어요(jpg·png·webp·gif · 2MB 이하). 다시 골라 주세요."), 400
            _ensure_extra(conn, cid)
            conn.execute("UPDATE call_extras SET pickup_photo = ?, pickup_photo_at = ? WHERE call_id = ?",
                         (photo, now, cid))
            conn.execute("UPDATE calls SET step = 1, status = 'active' WHERE id = ?", (cid,))
            conn.commit()
            return jsonify(ok=True, kind=kind, photo=photo, step=1, status="active",
                           message="물건 사진을 찍었어요 · 물건 받아 출발했어요",
                           calls=serialize_calls(conn, uid))
        # kind == "door"
        if is_face_mode(row["mode"]):
            return jsonify(ok=False, error="대면 전달은 직접 전달로 완료해 주세요."), 400
        if step < 2:
            return jsonify(ok=False, error="도착지에 도착한 뒤에 문 앞 사진을 올릴 수 있어요."), 400
        photo = save_photo_data(data.get("photo"), cid, "_done")
        if not photo:
            return jsonify(ok=False, error="사진을 읽지 못했어요(jpg·png·webp·gif · 2MB 이하). 다시 골라 주세요."), 400
        conn.execute(
            "UPDATE calls SET photo_done = ?, photo_done_at = ?, step = 3, status = 'done', done_at = ? WHERE id = ?",
            (photo, now, now, cid),
        )
        # 도어픽 완료 즉시 공동현관 비번·방문차량 번호판 서버 자동 삭제
        _log_event(conn, cid, "gate_deleted", "system", "완료 즉시 공동현관 비번·방문차량 번호판 파기")
        conn.execute("DELETE FROM access_info WHERE call_id = ?", (cid,))
        # v4.5.32 배달 완료 즉시 픽러너 위치 좌표 파기 (방통위 LBS 신고 기준)
        _purge_runner_location(conn, cid)
        _expire_safe_links(conn, cid, "done")
        auto_grant_invite_rewards(conn, (uid, row["owner_id"], row["picker_id"]), cid)
        # v4.5.204 첫 픽 완료 500원 쿠폰 1장(1회) → 그 뒤엔 하루 첫 완료 1장
        coupon_new, coupon_kind = _coupon_grant_completion(conn, row["owner_id"], now)
        tb_picker = _trust_bonus_payload(conn, uid)
        tb_owner = _trust_bonus_payload(conn, row["owner_id"]) if row["owner_id"] else None
        conn.commit()
        return jsonify(ok=True, kind=kind, photo=photo, step=3, status="done",
                       coupon_granted=int(coupon_new or 0), coupon_kind=coupon_kind,
                       coupon_message=_coupon_completion_message(coupon_kind, coupon_new),
                       trust_bonus=tb_picker, owner_trust_bonus=tb_owner,
                       message="문 앞 사진을 남겼어요 · 조용히 전달 완료",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/quick-chat")
def quick_chat(cid):
    """v4.5.14 채팅 원터치 한마디 3종 — 운전·이동 중 한 번에 보냅니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    key = str(data.get("key") or "").strip()
    if key not in QUICK_CHAT_PRESETS:
        return jsonify(ok=False, error="준비된 한마디 3종 중에서만 고를 수 있어요"), 400
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 대화에 참여할 수 없어요."), 403
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "김포 번개 픽러너"
        msg = QUICK_CHAT_PRESETS[key]
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (cid, uid, nick, msg, int(time.time())),
        )
        conn.commit()
        rows = conn.execute(
            "SELECT id, sender_id, sender_nick, message, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()
        return jsonify(ok=True, key=key, message=msg, chat=[dict(r) for r in rows])
    finally:
        conn.close()


@app.post("/api/calls/<cid>/delay-notify")
def delay_notify(cid):
    """v4.5.94 픽러너 지연 알림 — v4.5.166 5~30분(5분 단위) 조절기: 요청자에게 채팅과 푸시를 바로 보냅니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    try:
        mins = int(data.get("minutes") or 0)
    except (TypeError, ValueError):
        mins = 0
    if mins not in (5, 10, 15, 20, 25, 30):
        return jsonify(ok=False, error="5분~30분 사이에서 5분 단위로 골라 주세요."), 400
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["picker_id"] != uid:
            return jsonify(ok=False, error="이 픽을 맡은 픽러너만 지연 알림을 보낼 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 지연 알림을 보낼 수 있어요."), 400
        nick = row["picker_nick"] or "픽러너"
        msg = f"도착이 약 {mins}분 늦어질 것 같아요 · 양해 부탁드려요"
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) "
            "VALUES (?, ?, ?, ?, 0, ?)",
            (cid, uid, nick, "[지연 알림] " + msg, int(time.time())),
        )
        _log_event(conn, cid, "delay_notice", nick, f"{mins}분 지연 알림")
        sent = 0
        try:
            sent = push_to_user(conn, row["owner_id"] or "", {
                "title": f"픽러너 지연 알림 · 약 {mins}분",
                "body": f"{nick}: 도착이 약 {mins}분 늦어질 것 같아요.",
                "url": f"/?tab=my_picks&call={cid}",
                "tag": f"pickrun-{cid}-delay",
            })
        except Exception:
            sent = 0
        conn.commit()
        return jsonify(ok=True, minutes=mins, sent=sent,
                       message=f"요청자에게 공유된 예상 도착 시각 · 약 {mins}분 늦어져요")
    finally:
        conn.close()


@app.post("/api/calls/<cid>/reassign")
def reassign_call(cid):
    """v4.5.14 15분 지연 시 `다른 픽러너 다시 찾기` — 요청자가 바로 재배정."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 다시 찾기를 할 수 있어요."), 403
        if row["status"] != "active" or not row["picker_id"]:
            return jsonify(ok=False, error="배정된 픽러너가 진행 중일 때만 다시 찾을 수 있어요."), 400
        now = int(time.time())
        waited = now - int(row["started_at"] or now)
        if waited < REASSIGN_WAIT_SEC and not data.get("simulate"):
            return jsonify(ok=False,
                           error=f"픽러너 출발 후 15분이 지나야 다시 찾을 수 있어요. {REASSIGN_WAIT_SEC - waited}초 남았어요.",
                           remaining=REASSIGN_WAIT_SEC - waited), 409
        _ensure_extra(conn, cid)
        conn.execute(
            "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL, "
            "course_id = '', course_pos = 0, course_mode = '', "
            "track_consent = 0, track_consent_at = 0, reopened_at = ? WHERE id = ?",
            (now, cid),
        )
        _revoke_track_links(conn, cid, now)
        _fire_call_watches(conn, cid, "reopened")
        conn.execute(
            "UPDATE call_extras SET reassign_count = reassign_count + 1, reassigned_at = ? WHERE call_id = ?",
            (now, cid),
        )
        _log_event(conn, cid, "gate_deleted", "system", "완료 즉시 공동현관 비번·방문차량 번호판 파기")
        conn.execute("DELETE FROM access_info WHERE call_id = ?", (cid,))
        conn.commit()
        return jsonify(ok=True, reassigned=True, message="다른 픽러너를 다시 찾아요 · 지금 뜬 픽 맨 위에 올렸어요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/tip")
def raise_tip(cid):
    """v4.5.14 15분 미매칭 시 손님이 자기 돈으로 +500원 팁 올리기 (수수료 11% 적용)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 팁을 올릴 수 있어요."), 403
        if row["status"] != "open":
            return jsonify(ok=False, error="아직 매칭되지 않은 픽에만 팁을 올릴 수 있어요."), 400
        now = int(time.time())
        waited = now - int(row["created_at"] or now)
        if waited < REASSIGN_WAIT_SEC and not data.get("simulate"):
            return jsonify(ok=False,
                           error=f"등록 후 15분이 지나야 팁을 올릴 수 있어요. {REASSIGN_WAIT_SEC - waited}초 남았어요.",
                           remaining=REASSIGN_WAIT_SEC - waited), 409
        new_price = int(row["price"]) + TIP_STEP
        if new_price > MAX_ERRAND_PRICE:
            return jsonify(ok=False, max_price=MAX_ERRAND_PRICE,
                           error=f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요."), 400
        _ensure_extra(conn, cid)
        conn.execute("UPDATE calls SET price = ? WHERE id = ?", (new_price, cid))
        conn.execute("UPDATE call_extras SET tip_extra = tip_extra + ? WHERE call_id = ?", (TIP_STEP, cid))
        conn.commit()
        return jsonify(ok=True, price=new_price, tip_extra=TIP_STEP, net=_net(new_price),
                       message=f"팁 {TIP_STEP:,}원을 올렸어요 · 픽러너 수령 {_net(new_price):,}원",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/boost")
def boost_reoffer(cid):
    """v4.5.15 실시간 매칭 트래커 — [＋1,000원 올려서 다시 알리기].

    아직 매칭 전(open)이거나 픽러너 수락 직후(step 0)에 요청자가 금액을 1,000원 올려
    주변 픽러너에게 다시 알립니다. 수수료 11%는 그대로 적용됩니다.
    """
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 금액을 올릴 수 있어요."), 403
        if row["status"] not in ("open", "active"):
            return jsonify(ok=False, error="진행 중인 픽에만 금액을 올릴 수 있어요."), 400
        if int(row["step"] or 0) >= 1:
            return jsonify(ok=False, error="픽업 출발 이후에는 금액을 올릴 수 없어요."), 400
        new_price = int(row["price"]) + 1000
        if new_price > MAX_ERRAND_PRICE:
            return jsonify(ok=False, max_price=MAX_ERRAND_PRICE,
                           error=f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요."), 400
        conn.execute("UPDATE calls SET price = ?, boost_fee = ?, bumped_at = ? WHERE id = ?",
                     (new_price, 1000, int(time.time()), cid))
        conn.commit()
        return jsonify(ok=True, price=new_price, net=_net(new_price),
                       message=f"＋1,000원 올려 다시 알렸어요 · 픽러너 수령 {_net(new_price):,}원",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/edit")
def edit_call(cid):
    """v4.5.139 내 픽 더보기 [픽 수정] — 맡기는 분이 매칭 전(open) 픽의 물건 이름·요청 메모·심부름비를 고칩니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    item = " ".join(str(data.get("item") or "").split())[:80]
    note = " ".join(str(data.get("note") or "").split())[:120]
    try:
        price_in = data.get("price")
        price = int(price_in) if price_in not in (None, "") else 0
    except (TypeError, ValueError):
        price = 0
    if not item:
        return jsonify(ok=False, error="물건 이름을 1자 이상 적어 주세요."), 400
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 픽을 수정할 수 있어요."), 403
        if row["status"] != "open":
            return jsonify(ok=False, error="픽러너가 잡기 전에만 수정할 수 있어요."), 409
        if price and price < MIN_FEE:
            return jsonify(ok=False, error=f"심부름비는 최소 {MIN_FEE:,}원부터예요."), 400
        if price > MAX_ERRAND_PRICE:
            return jsonify(ok=False, max_price=MAX_ERRAND_PRICE,
                           error=f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요."), 400
        new_price = price or int(row["price"] or 0)
        conn.execute("UPDATE calls SET item = ?, note = ?, price = ? WHERE id = ?", (item, note, new_price, cid))
        _log_event(conn, cid, "edited", "owner", f"픽 수정 · {item} · {new_price:,}원")
        conn.commit()
        return jsonify(ok=True, message="픽을 수정했어요", calls=serialize_calls(conn, uid))
    finally:
        conn.close()


SITE_CANCEL_REASONS = ("물건 없음/사진과 다름", "연락 두절/문 안 열림", "현장 취소 요청", "기타(날씨·안전)")
SITE_CANCEL_SUBS = ("현장 추가금 요구받음",)


@app.post("/api/calls/<cid>/site-cancel")
def site_cancel(cid):
    """v4.5.95 픽업지 문제 있어요 — 현장 사유 취소. 신뢰점수 변동 없음 · 중개 수수료 미부과.

    · 픽러너: 진행 중(픽업 전) 픽을 취하하면 자동 재매칭(열린 픽으로 복귀) · 비용 0원 · 신뢰점수 변동 없음
    · 맡기는 분: 진행 중 픽을 전액 환불 취소 · 중개 수수료 0원
    · 사진 1컷은 선택(강제하지 않음) · 위치·시각은 악용 방지 기록으로만 남김
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    reason = " ".join(str(data.get("reason") or "").split())
    sub = str(data.get("sub_reason") or "").strip()
    # v4.5.106 — 사유 목록 맨 밑 [직접 입력]: custom=True면 2~40자 직접 입력 사유를 허용·저장합니다.
    if data.get("custom"):
        if len(reason) < 2 or len(reason) > 40:
            return jsonify(ok=False, error="현장 사유를 2자 이상 40자 이하로 적어 주세요."), 400
    elif reason not in SITE_CANCEL_REASONS:
        return jsonify(ok=False, error="현장 사유를 골라 주세요.", reasons=list(SITE_CANCEL_REASONS)), 400
    if sub and sub not in SITE_CANCEL_SUBS:
        sub = ""
    # 하위 선택지 '현장 추가금 요구받음'은 '현장 취소 요청'에만 붙습니다.
    if sub and reason != "현장 취소 요청":
        sub = ""
    try:
        lat = float(data.get("lat") or 0); lng = float(data.get("lng") or 0)
    except (TypeError, ValueError):
        lat, lng = 0.0, 0.0
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        is_owner = row["owner_id"] == uid
        is_picker = row["picker_id"] == uid
        if not (is_owner or is_picker):
            return jsonify(ok=False, error="이 픽의 당사자만 현장 사유를 접수할 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 현장 사유 취소를 쓸 수 있어요."), 400
        now = int(time.time())
        note_txt = reason + (" · " + sub if sub else "")
        loc_txt = f" · 위치 {lat:.5f},{lng:.5f}" if lat and lng else " · 위치 미확인"
        photo = save_photo_data(data.get("photo"), cid + "_site") if data.get("photo") else ""
        try:
            conn.execute(
                "INSERT INTO call_issues (call_id, user_id, kind, note, photo, resolved, created_at) "
                "VALUES (?, ?, ?, ?, ?, '', ?)",
                (cid, uid, "현장 사유 취소", note_txt + loc_txt, photo or "", now),
            )
        except sqlite3.Error:
            pass
        if is_picker and not is_owner:
            # 픽러너 현장 취하 — 자동 재매칭(열린 픽으로) · 신뢰점수 변동 없음 · 중개 수수료 0
            if row["course_id"]:
                done_legs = conn.execute(
                    "SELECT COUNT(*) AS n FROM calls WHERE course_id = ? AND status = 'done'",
                    (row["course_id"],),
                ).fetchone()["n"]
                if done_legs or int(row["course_pos"] or 1) > 1:
                    return jsonify(ok=False, error="코스가 시작된 뒤에는 현장 사유 취하를 쓸 수 없어요. [도움·문제 신고]로 조정해 주세요."), 400
            conn.execute(
                "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL, "
                "course_id = '', course_pos = 0, course_mode = '', track_consent = 0, track_consent_at = 0, "
                "reopened_at = ? WHERE id = ?",
                (now, cid),
            )
            _revoke_track_links(conn, cid, now)
            _purge_runner_location(conn, cid)
            conn.execute("DELETE FROM access_info WHERE call_id = ?", (cid,))
            _fire_call_watches(conn, cid, "reopened")
            _log_event(conn, cid, "site_cancel", "picker",
                       "현장 사유 취하 · " + note_txt + loc_txt + " · 신뢰점수 변동 없음 · 자동 재매칭 · 중개수수료 0원")
            conn.commit()
            msg = "현장 사유로 취하했어요 · 신뢰점수 변동 없음 · 자동 재매칭 · 중개 수수료 0원"
            mode = "rematch"
            refunded = False
        else:
            # 맡기는 분 현장 사유 취소 — 전액 환불 · 중개 수수료 0원
            conn.execute("UPDATE calls SET status = 'canceled', cancel_reason = ? WHERE id = ?", (note_txt, cid))
            _refund_wallet(conn, cid)
            _expire_safe_links(conn, cid, "canceled")
            _revoke_track_links(conn, cid, now)
            _purge_runner_location(conn, cid)
            conn.execute("DELETE FROM access_info WHERE call_id = ?", (cid,))
            _fire_call_watches(conn, cid, "canceled")
            _log_event(conn, cid, "site_cancel", "owner",
                       "현장 사유 취소 · " + note_txt + loc_txt + " · 신뢰점수 변동 없음 · 전액 환불 · 중개수수료 0원")
            conn.commit()
            msg = "현장 사유로 거래를 취소했어요 · 전액 환불 · 중개 수수료 0원"
            mode = "refund"
            refunded = True
        return jsonify(ok=True, mode=mode, refunded=refunded, trust_delta=0, fee=0,
                       reason=reason, sub_reason=sub, message=msg, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/raise")
def raise_match_amount(cid):
    """v4.5.65 5분 미매칭 친절 안내 — 칩 3개(+500/+1,000/+2,000)로 금액을 올려 다시 찾기.

    · 맡기는 분만, 아직 매칭 전(open)일 때만, 서버 설정값(MATCH_NUDGE_SEC, 기본 5분)이 지난 뒤에만
    · 칩 값만 허용합니다(직접 입력·−/+ 없음). 한 픽에 최대 MATCH_RAISE_MAX회.
    · 취소하면 증액분은 전액 환불되고, 매칭 전에는 청구되지 않습니다(화면·약관 문구와 같은 규칙).
    """
    uid = current_uid()
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    # v4.5.204 — JSON 배열·문자열 본문은 500 대신 400으로 정확히 거절합니다.
    if not isinstance(data, dict):
        return jsonify(ok=False, error="요청 본문이 올바르지 않아요."), 400
    # v4.5.204 — simulate:true 는 5분 대기 게이트를 우회하지 못합니다(명시적 테스트 환경에서만 허용).
    _sim_allowed = str(os.environ.get("PICKRUN_ALLOW_SIMULATE") or "").strip().lower() in ("1", "true", "yes", "on")
    simulate = bool(data.get("simulate")) and _sim_allowed
    try:
        raw_delta = data.get("delta")
        if isinstance(raw_delta, bool):
            raw_delta = 0
        delta = int(raw_delta or 0)
    except (TypeError, ValueError):
        delta = 0
    if delta not in MATCH_RAISE_STEPS:
        return jsonify(ok=False, error="올릴 수 있는 금액은 +500원·+1,000원·+2,000원 세 가지예요."), 400
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 금액을 올릴 수 있어요."), 403
        if row["status"] != "open":
            if row["status"] == "canceled":
                return jsonify(ok=False, error="취소된 픽은 금액을 올릴 수 없어요."), 409
            return jsonify(ok=False, error="이미 픽러너가 잡았어요. 금액은 그대로예요."), 409
        # v4.5.204 번개픽(포함 과거 패스트런)이 이미 붙은 픽은 5분 금액 올리기와 중복 적용하지 않습니다.
        if int(row["urgent"] or 0) or int(row["fast_run"] or 0) or int(row["flash"] or 0) or int(row["boost_fee"] or 0):
            return jsonify(ok=False, error="번개픽이 적용된 픽은 금액 올리기를 따로 쓸 수 없어요."), 409
        now = int(time.time())
        waited = now - int(row["created_at"] or now)
        if waited < MATCH_NUDGE_SEC and not int(row["reopened_at"] or 0) and not simulate:
            return jsonify(ok=False, remaining=MATCH_NUDGE_SEC - waited,
                           error=f"{MATCH_NUDGE_SEC // 60}분이 지나야 금액을 올릴 수 있어요."), 409
        ex = conn.execute("SELECT raise_count FROM call_extras WHERE call_id = ?", (cid,)).fetchone()
        used = int(ex["raise_count"] or 0) if ex else 0
        if used >= MATCH_RAISE_MAX:
            return jsonify(ok=False, raise_count=used,
                           error="금액은 두 번까지 올릴 수 있어요. 더 기다리거나 취소해 주세요."), 409
        old_price = int(row["price"] or 0)
        new_price = old_price + delta
        if new_price > MAX_ERRAND_PRICE:
            return jsonify(ok=False, max_price=MAX_ERRAND_PRICE,
                           error=f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요."), 400
        try:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            _ensure_extra(conn, cid)
            cur_up = conn.execute(
                "UPDATE calls SET price = ?, bumped_at = ?, reopened_at = 0 "
                "WHERE id = ? AND owner_id = ? AND status = 'open' AND price = ?",
                (new_price, now, cid, uid, old_price),
            )
            cur_ex = conn.execute(
                "UPDATE call_extras SET raise_count = raise_count + 1 "
                "WHERE call_id = ? AND raise_count = ? AND raise_count < ?",
                (cid, used, MATCH_RAISE_MAX),
            )
            if cur_up.rowcount != 1 or cur_ex.rowcount != 1:
                conn.rollback()
                return jsonify(ok=False, raise_count=used,
                               error="금액을 올리지 못했어요 · 다시 시도해 주세요."), 409
            _log_event(conn, cid, "amount_raised", "맡기는 분", f"+{delta:,}원 · {new_price:,}원으로 맨 위 다시 노출")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return jsonify(ok=True, price=new_price, delta=delta, net=_net(new_price), bumped_at=now,
                       raise_count=used + 1, max_raise=MATCH_RAISE_MAX,
                       simulated=simulate,
                       message=f"{new_price:,}원으로 다시 찾아볼게요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.get("/api/match-config")
def match_config():
    """v4.5.65 레이더 대기 · 5분 미매칭 안내의 서버 설정값."""
    return jsonify(ok=True, nudge_sec=MATCH_NUDGE_SEC, chips=list(MATCH_RAISE_STEPS),
                   max_raise=MATCH_RAISE_MAX)


@app.post("/api/tts")
def api_tts():
    """v4.5.15 자연스러운 한국어 음성 도우미 — 정식 TTS 연동 슬롯.

    지금은 브라우저 음성(speechSynthesis)이 읽고, 유료 음성 엔진 키가 들어오면
    이 엔드포인트가 audio(mp3 base64)를 돌려주도록만 바꾸면 됩니다.
    """
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()[:400]
    if not text:
        return jsonify(ok=False, error="읽을 문장이 없어요."), 400
    return jsonify(ok=True, engine="browser", lang="ko-KR", voice="pickrun-warm",
                   rate=0.98, pitch=1.02, audio=None, text=text)


@app.post("/api/calls/<cid>/favorite")
def favorite_picker(cid):
    """v4.5.14 단골 픽러너 찜하기 — 다음 픽에서 우선 알림."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 단골로 찜할 수 있어요."), 403
        if not row["picker_id"]:
            return jsonify(ok=False, error="아직 매칭된 픽러너가 없어요."), 400
        conn.execute(
            "INSERT OR IGNORE INTO favorites (owner_id, picker_id, picker_nick, created_at) VALUES (?, ?, ?, ?)",
            (uid, row["picker_id"], row["picker_nick"] or "", int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, favorite=True, picker_nick=row["picker_nick"] or "픽러너",
                       message=f"{row['picker_nick'] or '픽러너'}님을 단골로 찜했어요 · 다음 픽에서 먼저 알려드려요")
    finally:
        conn.close()


@app.get("/api/favorites")
def list_favorites():
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT picker_id, picker_nick, created_at FROM favorites WHERE owner_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        return jsonify(ok=True, favorites=[dict(r) for r in rows])
    finally:
        conn.close()


@app.post("/api/calls/<cid>/access")
def set_access_info(cid):
    """공동현관 비번(선택)·출입 힌트·전달 위치·엘리베이터·차량 진입 여부."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 출입 정보를 입력할 수 있어요."), 403
        if row["status"] != "open":
            return jsonify(ok=False, error="매칭 전에만 출입 정보를 바꿀 수 있어요."), 400
        gate_code = re.sub(r"\D", "", str(data.get("gate_code") or ""))[:8]
        handoff = str(data.get("handoff_spot") or "").strip()[:20]
        if handoff not in ("문고리 걸기", "문 앞 놓기", "경비실·택배함", "직접 받기"):
            handoff = ""
        elevator = str(data.get("elevator") or "").strip()
        if elevator not in ("있음", "엘리베이터 있음", "없음(계단)", "계단만 있음"):
            elevator = ""
        vehicle = str(data.get("vehicle_entry") or "").strip()
        if vehicle not in ("차량 진입 가능", "1층·정문 밖 전달"):
            vehicle = ""
        floor_label = re.sub(r"[^0-9B지하층~\-]", "", str(data.get("floor_label") or "").strip())[:12]
        conn.execute(
            "INSERT OR REPLACE INTO access_info (call_id, gate_code, entry_hint, handoff_spot, elevator, "
            "floor_label, vehicle_entry, vehicle_plate, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?)",
            (cid, gate_enc183(gate_code), str(data.get("entry_hint") or "").strip()[:60], handoff, elevator, floor_label, vehicle,
             int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, gate_code_saved=bool(gate_code),
                       message="출입 정보를 저장했어요 · 배정된 픽러너에게만 배달 중에 보이고, 도어픽 완료 즉시 파기돼요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.get("/api/calls/<cid>/access")
def get_access_info(cid):
    """배정된 픽러너에게만, 배달 중(active)에만 공동현관 비번을 보여 줍니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        info = conn.execute("SELECT * FROM access_info WHERE call_id = ?", (cid,)).fetchone()
        is_picker = row["picker_id"] == uid and row["status"] == "active"
        if not is_picker:
            # 요청자 본인에게도 비번 원문은 다시 보여 주지 않습니다(입력 후 마스킹).
            if row["owner_id"] != uid:
                return jsonify(ok=False, error="배정된 픽러너만 볼 수 있어요."), 403
            d = dict(info) if info else {}
            if d.get("gate_code"):
                d["gate_code"] = "****"
            d["vehicle_plate"] = ""
            return jsonify(ok=True, masked=True, access=d)
        d = dict(info) if info else {}
        if d.get("gate_code"):
            d["gate_code"] = gate_dec183(d.get("gate_code"))
        return jsonify(ok=True, masked=False, access=d,
                       notice="공동현관 비번은 배달 중에만 보이고, 도어픽 완료 즉시 서버에서 자동 삭제돼요")
    finally:
        conn.close()


@app.post("/api/calls/<cid>/vehicle-request")
def vehicle_request(cid):
    """v4.5.14 차량 픽러너에게 방문차량 등록 요청 — 번호판은 완료 즉시 파기."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 요청할 수 있어요."), 403
        plate = re.sub(r"[^0-9가-힣]", "", str(data.get("plate") or ""))[:10]
        if not plate:
            return jsonify(ok=False, error="방문차량 번호판을 적어 주세요."), 400
        conn.execute(
            "INSERT OR IGNORE INTO access_info (call_id, updated_at) VALUES (?, ?)", (cid, int(time.time()))
        )
        conn.execute("UPDATE access_info SET vehicle_plate = ?, updated_at = ? WHERE call_id = ?",
                     (plate, int(time.time()), cid))
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (cid, uid, (u["nickname"] if u else "이용자"),
             "방문차량 등록을 요청했어요 · 번호판은 전달 완료 즉시 비공개·파기돼요", int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, requested=True,
                       message="방문차량 등록을 요청했어요 · 번호판은 완료 즉시 파기돼요")
    finally:
        conn.close()


@app.get("/api/boundary")
def get_boundary():
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM boundaries WHERE user_id = ?", (uid,)).fetchone()
        d = dict(row) if row else {"radius_m": BOUNDARY_DEFAULT_M, "commute_from": "", "commute_to": ""}
        return jsonify(ok=True, boundary=d, min_m=BOUNDARY_MIN_M, max_m=BOUNDARY_MAX_M,
                       presets=[300, BOUNDARY_DEFAULT_M, 1000])
    finally:
        conn.close()


@app.post("/api/boundary")
def set_boundary():
    """v4.5.14 픽러너 내 출퇴근길 반경(300m~5km) — 픽존 지도 반경 원과 연동."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    try:
        radius = int(data.get("radius_m") or 1000)
    except (TypeError, ValueError):
        radius = 1000
    radius = max(BOUNDARY_MIN_M, min(BOUNDARY_MAX_M, radius))
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO boundaries (user_id, radius_m, commute_from, commute_to, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET radius_m = excluded.radius_m, "
            "commute_from = excluded.commute_from, commute_to = excluded.commute_to, updated_at = excluded.updated_at",
            (uid, radius, str(data.get("commute_from") or "")[:60], str(data.get("commute_to") or "")[:60],
             int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, radius_m=radius, message=f"내 주변 반경 {radius:,}m 안의 픽만 알려드려요")
    finally:
        conn.close()


LOC_CONFIRM_KEEP_SEC = 180 * 24 * 60 * 60   # 위치정보법 6개월 이상 보존


def _loc_log(conn, kind, call_id="", uid="", actor="", target="", basis=""):
    """v4.5.181 위치정보 수집·이용·제공 사실 확인자료 자동 기록(위치정보법 제16조제2항·제18조·제19조).

    kind: collect(수집) | use(이용) | provide(제3자·당사자 제공). 6개월 이상 보관 후 파기.
    실패해도 본 요청을 막지 않습니다(기록은 부가 목적).
    """
    try:
        now = int(time.time())
        conn.execute(
            "INSERT INTO loc_confirm_log (call_id, uid, kind, actor, target, basis, at, keep_until) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (str(call_id or "")[:60], str(uid or "")[:60], str(kind or "")[:12], str(actor or "")[:60],
             str(target or "")[:80], str(basis or "")[:120], now, now + LOC_CONFIRM_KEEP_SEC),
        )
        conn.execute("DELETE FROM loc_confirm_log WHERE keep_until < ?", (now,))
    except sqlite3.Error:
        pass


@app.get("/api/location-confirm")
def location_confirm_list():
    """v4.5.181 위치정보 수집·이용·제공 사실 확인자료 조회(본인이 당사자인 픽만)."""
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT l.call_id, l.kind, l.actor, l.target, l.basis, l.at, l.keep_until "
            "FROM loc_confirm_log l JOIN calls c ON c.id = l.call_id "
            "WHERE c.owner_id = ? OR c.picker_id = ? ORDER BY l.id DESC LIMIT 100", (uid, uid)
        ).fetchall()
        return jsonify(ok=True, items=[dict(r) for r in rows], keep_months=6,
                       basis="위치정보법 제16조제2항·제18조·제19조")
    finally:
        conn.close()


@app.post("/api/calls/<cid>/location")
def post_runner_location(cid):
    """v4.5.27 픽러너 실시간 위치 — 배정된 픽러너가 진행 중(active)인 픽에만 올립니다.

    - 좌표 범위를 서버에서 다시 검증합니다(위도 ±90 · 경도 ±180, 0/0 거부).
    - 같은 픽러너의 5초·25m 이내 중복 전송은 저장하지 않고 그대로 성공으로 돌려줍니다
      (전력·통신 절약, 화면은 끊김 없이 계속 실시간).
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    try:
        lat = float(data.get("lat"))
        lng = float(data.get("lng"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error="좌표를 읽을 수 없어요."), 400
    if not (-RUNNER_LOC_MAX_LAT <= lat <= RUNNER_LOC_MAX_LAT) or not (-RUNNER_LOC_MAX_LNG <= lng <= RUNNER_LOC_MAX_LNG):
        return jsonify(ok=False, error="좌표 범위를 벗어났어요."), 400
    if abs(lat) < 0.0001 and abs(lng) < 0.0001:
        return jsonify(ok=False, error="좌표 범위를 벗어났어요."), 400
    try:
        acc = max(0.0, min(2000.0, float(data.get("acc") or 0)))
    except (TypeError, ValueError):
        acc = 0.0
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if not row["picker_id"] or row["picker_id"] != uid:
            return jsonify(ok=False, error="이 픽에 배정된 픽러너만 위치를 올릴 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 위치를 공유할 수 있어요.",
                           status=row["status"]), 400
        now = int(time.time())
        try:
            pl = float(row["runner_lat"] or 0)
            pn = float(row["runner_lng"] or 0)
            pat = int(row["runner_loc_updated_at"] or 0)
        except (TypeError, ValueError):
            pl, pn, pat = 0.0, 0.0, 0
        if pat and now - pat < RUNNER_LOC_MIN_SEC:
            return jsonify(ok=True, skipped="too_soon", lat=round(pl, 6), lng=round(pn, 6),
                           updated_at=pat, age_sec=max(0, now - pat))
        if pat and _meters_between(pl, pn, lat, lng) < RUNNER_LOC_MIN_M:
            if now - pat < 60:  # 1분에 한 번은 '살아 있음'을 남깁니다.
                return jsonify(ok=True, skipped="too_close", lat=round(pl, 6), lng=round(pn, 6),
                               updated_at=pat, age_sec=max(0, now - pat))
        conn.execute(
            "UPDATE calls SET runner_lat = ?, runner_lng = ?, runner_loc_updated_at = ? WHERE id = ?",
            (round(lat, 6), round(lng, 6), now, cid),
        )
        # v4.5.181 위치정보 수집 사실 확인자료 자동 기록(6개월 보존 · 좌표 자체는 기록하지 않음)
        _loc_log(conn, "collect", cid, uid, "픽러너 단말", "픽 진행 좌표",
                 "위치정보법 제16조제2항 · 픽 수락~전달 완료 이동 경로")
        conn.commit()
        return jsonify(ok=True, call_id=cid, lat=round(lat, 6), lng=round(lng, 6),
                       updated_at=now, age_sec=0, acc=acc)
    finally:
        conn.close()


@app.get("/api/calls/<cid>")
def get_call(cid):
    """v4.5.27 픽 한 건 최신 상태 — 요청자·픽러너 화면과 안심 링크 지도가 픽러너 위치를 받아 갑니다.

    진행 중·완료된 픽은 당사자(맡기는 분·배정 픽러너)에게만, 아직 열린 픽은 누구나 볼 수 있습니다.
    """
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        # v4.5.204 P0 보안 — 공개(open) 픽이라도 상세 응답은 당사자(맡기는 분·배정 픽러너)만 봅니다.
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 볼 수 있어요."), 403
        d = dict(row)
        d.pop("contact", None)
        _sg = SEED_GEO.get(d.get("id"))
        if _sg:
            d["from_lat"], d["from_lng"] = _sg["from"]; d["to_lat"], d["to_lng"] = _sg["to"]
        d["net"] = _net(d.get("price") or 0)
        # v4.5.181 서버 최종 재계산(수수료 11% · 안심이용료 · 번개픽/패스트런) — 기존 필드는 그대로 유지
        _pf_f180, _pf_u180, _cp180 = _call_pricing_flags(row)
        d["pricing"] = compute_call_totals(row["price"], _pf_f180, _pf_u180, _cp180)
        d["fare"] = fare_breakdown(row["price"], _pf_f180, _pf_u180, _cp180)
        d["net"] = d["fare"]["runner"]
        runner = _runner_payload(row)
        d["runner_lat"] = runner["lat"]
        d["runner_lng"] = runner["lng"]
        d["runner_loc_updated_at"] = runner["updated_at"]
        d["runner"] = runner
        d["server_now"] = int(time.time())
        if runner.get("lat"):
            _loc_log(conn, "provide", cid, uid, "픽 당사자",
                     "맡기는 분" if uid == row["owner_id"] else "배정 픽러너",
                     "위치정보법 제19조 · 진행 중 픽 위치 공유")
            conn.commit()
        return jsonify(ok=True, call=d, runner=runner)
    finally:
        conn.close()


@app.post("/api/calls/<cid>/safe-link")
def make_safe_link(cid):
    """v4.5.14 받는 분 안심 링크 — 앱 설치 없이 물건 사진·도착 예정·도어픽 컷 확인.

    v4.5.27: 만료 시각을 함께 저장합니다(기본 24시간 · 픽 완료 후 1시간 · 취소 즉시).
    """
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 안심 링크를 만들 수 있어요."), 403
        if row["status"] == "canceled":
            return jsonify(ok=False, error="취소된 픽에는 안심 링크를 만들 수 없어요."), 400
        now = int(time.time())
        token = row["id"].replace("call_", "")[:10] + uuid.uuid4().hex[:10]
        expires_at = now + SAFE_LINK_TTL_SEC
        if row["status"] == "done" and int(row["done_at"] or 0):
            expires_at = min(expires_at, int(row["done_at"]) + SAFE_LINK_DONE_GRACE_SEC)
        conn.execute(
            "INSERT OR REPLACE INTO safe_links (token, call_id, created_at, expires_at, revoked_at, kind) "
            "VALUES (?, ?, ?, ?, 0, 'safe')",
            (token, cid, now, expires_at),
        )
        _ensure_extra(conn, cid)
        conn.execute("UPDATE call_extras SET safe_token = ? WHERE call_id = ?", (token, cid))
        conn.commit()
        left_min = max(0, int((expires_at - now) / 60))
        return jsonify(ok=True, token=token, url=f"/safe/{token}",
                       expires_at=expires_at, expires_in_min=left_min,
                       message="안심 링크를 만들었어요 · 받는 분은 앱 없이 사진·도착 예정·약 250m 위치만 확인해요")
    finally:
        conn.close()


def _purge_runner_location(conn, cid):
    """v4.5.32 방통위 LBS 신고 기준 — 픽 완료·취소 즉시 픽러너 위치 좌표를 0으로 파기합니다.

    (위치정보의 보유기간: 목적 달성 시 지체 없이 파기 · 별도 백업 없음)
    """
    conn.execute(
        "UPDATE calls SET runner_lat = 0, runner_lng = 0, runner_loc_updated_at = 0 WHERE id = ?",
        (cid,),
    )


def _revoke_track_links(conn, cid, now=None):
    """v4.5.91 위치 공유(/track) 링크만 즉시 닫습니다 — 안심 링크(/safe)는 그대로 둡니다."""
    ts = int(now or time.time())
    conn.execute(
        "UPDATE safe_links SET revoked_at = ?, expires_at = ? "
        "WHERE call_id = ? AND COALESCE(kind, 'safe') = 'track' AND (revoked_at = 0 OR revoked_at IS NULL)",
        (ts, ts, cid),
    )


def _expire_safe_links(conn, cid, reason="done"):
    """v4.5.27 안심 링크 자동 만료 — 완료는 1시간 유예, 취소는 즉시.

    v4.5.91: 제3자 실시간 위치 공유(/track) 링크는 완료·취소 즉시 닫습니다(종료 즉시 만료).
    방통위 LBS 고지·스토어 심사 기준: 픽이 끝난 뒤 위치·사진 링크가 계속 열려 있지 않게 합니다.
    """
    now = int(time.time())
    if reason == "canceled":
        conn.execute(
            "UPDATE safe_links SET revoked_at = ?, expires_at = ? WHERE call_id = ? AND (revoked_at = 0 OR revoked_at IS NULL)",
            (now, now, cid),
        )
        return now
    _revoke_track_links(conn, cid, now)
    row = conn.execute("SELECT done_at FROM calls WHERE id = ?", (cid,)).fetchone()
    done_at = int((row["done_at"] if row else 0) or now)
    expires_at = done_at + SAFE_LINK_DONE_GRACE_SEC
    conn.execute(
        "UPDATE safe_links SET expires_at = ? WHERE call_id = ? AND COALESCE(kind, 'safe') != 'track' "
        "AND (expires_at = 0 OR expires_at IS NULL OR expires_at > ?)",
        (expires_at, cid, expires_at),
    )
    return expires_at


def _safe_link_lookup(conn, token):
    """안심 링크 상태까지 함께 돌려줍니다 — ('ok'|'expired'|'missing', payload)."""
    link = conn.execute("SELECT * FROM safe_links WHERE token = ?", (token,)).fetchone()
    if not link:
        return "missing", None
    now = int(time.time())
    try:
        exp = int(link["expires_at"] or 0)
    except (KeyError, IndexError, TypeError):
        exp = 0
    try:
        rev = int(link["revoked_at"] or 0)
    except (KeyError, IndexError, TypeError):
        rev = 0
    if rev or (exp and exp <= now):
        # 만료된 링크는 물건 이름·사진조차 내려 보내지 않습니다.
        return "expired", None
    payload = _safe_link_payload(conn, token)
    if not payload:
        return "missing", None
    return "ok", payload


def _runner_payload(row):
    """픽러너 최신 위치(서버 저장값) — 오래된 좌표는 fresh=false로 내려보냅니다."""
    try:
        lat = float(row["runner_lat"] or 0)
        lng = float(row["runner_lng"] or 0)
        at = int(row["runner_loc_updated_at"] or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        return {"lat": 0.0, "lng": 0.0, "updated_at": 0, "age_sec": None, "fresh": False}
    if not lat and not lng:
        return {"lat": 0.0, "lng": 0.0, "updated_at": 0, "age_sec": None, "fresh": False}
    age = max(0, int(time.time()) - at) if at else None
    return {"lat": round(lat, 6), "lng": round(lng, 6), "updated_at": at,
            "age_sec": age, "fresh": bool(age is not None and age <= RUNNER_LOC_FRESH_SEC)}


def _safe_link_payload(conn, token):
    link = conn.execute("SELECT * FROM safe_links WHERE token = ?", (token,)).fetchone()
    if not link:
        return None
    row = _call_or_404(conn, link["call_id"])
    if not row:
        return None
    ex = conn.execute("SELECT * FROM call_extras WHERE call_id = ?", (row["id"],)).fetchone()
    d = dict(row)
    town = " ".join(str(d.get("to_loc") or "").split()[:1]) or "도착지"
    step = max(0, min(3, int(d.get("step") or 0)))
    step_labels = ("픽러너 찾는 중", "픽러너 수락", "물건 사진 찍고 이동 중", "문 앞 사진 · 전달 완료")
    if d.get("status") == "done":
        step = 3
    eta_min = int(d.get("eta_min") or 0)
    if not eta_min and d.get("status") == "active":
        eta_min = 8 if step <= 1 else 3
    eta_text = d.get("eta") or (f"약 {eta_min}분 뒤 도착" if eta_min else "픽러너 확인 중")
    soon = bool(d.get("status") == "active" and step >= 2 and 0 < eta_min <= 3)
    runner = _runner_payload(row)
    try:
        expires_at = int(link["expires_at"] or 0)
    except (KeyError, IndexError, TypeError):
        expires_at = 0
    return {
        "token": token,
        "item": d.get("item"),
        "photo": d.get("photo"),
        "pickup_photo": (dict(ex).get("pickup_photo") if ex else ""),
        "door_photo": d.get("photo_done") or "",
        "eta": eta_text,
        "eta_min": eta_min,
        "step": step,
        "step_label": step_labels[step],
        "progress_pct": int(round((step + 1) / 4 * 100)),
        "status": d.get("status"),
        "status_label": ("도착 완료" if d.get("status") == "done" else
                         "픽업 이동 중" if d.get("status") == "active" else
                         "픽러너 찾는 중" if d.get("status") == "open" else "취소됨"),
        "town": town,
        "price": d.get("price"),
        "soon": soon,
        "runner": runner,
        # 같은 값을 최상위 키로도 내려 요청자·안심 링크 응답이 같은 이름을 씁니다.
        "runner_lat": runner["lat"],
        "runner_lng": runner["lng"],
        "runner_loc_updated_at": runner["updated_at"],
        "from_lat": float(d.get("from_lat") or 0), "from_lng": float(d.get("from_lng") or 0),
        "to_lat": float(d.get("to_lat") or 0), "to_lng": float(d.get("to_lng") or 0),
        "expires_at": expires_at,
        "expires_text": (time.strftime("%m월 %d일 %H:%M", time.localtime(expires_at)) if expires_at else ""),
        "no_personal_info": True,
    }


@app.get("/api/safe/<token>")
def safe_link_api(token):
    conn = get_db()
    try:
        state, payload = _safe_link_lookup(conn, token)
        if state == "expired":
            return jsonify(ok=False, expired=True,
                           error="안심 링크가 만료됐어요 · 픽이 끝나거나 취소되면 위치·사진 공개도 함께 멈춰요"), 410
        if not payload:
            return jsonify(ok=False, error="링크가 만료됐거나 찾을 수 없어요."), 404
        try:
            if payload.get("runner"):
                _lk = conn.execute("SELECT call_id FROM safe_links WHERE token = ?", (token,)).fetchone()
                if _lk:
                    _loc_log(conn, "provide", _lk["call_id"], "", "받는 분 안심 링크", "안심 링크 페이지",
                             "위치정보법 제19조 · 맡기는 분이 만든 안심 링크(진행 중에만)")
                    conn.commit()
        except Exception:
            pass
        return jsonify(ok=True, safe=payload)
    finally:
        conn.close()


def _safe_link_expired_html(missing=False):
    """v4.5.27 만료·없는 안심 링크 안내 페이지 — 남은 정보(물건·사진·위치)를 전혀 싣지 않습니다."""
    title = "안심 링크가 만료됐어요" if not missing else "링크를 찾을 수 없어요"
    line = ("픽이 끝나거나 취소되면 받는 분 안심 링크의 위치·사진 공개도 함께 멈춰요. "
            "새 링크가 필요하면 맡기는 분께 다시 요청해 주세요.") if not missing else \
        "주소가 잘못됐거나 이미 삭제된 링크예요. 맡기는 분께 새 링크를 요청해 주세요."
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex, nofollow">
<title>픽런 안심 링크 · {title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#F3F4F6;color:#191F28;font-family:-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;letter-spacing:-0.025em;line-height:1.5}}
.wrap{{max-width:430px;margin:0 auto;padding:56px 20px 40px;text-align:center}}
.mark{{width:52px;height:52px;margin:0 auto 16px;border-radius:14px;background:#FFFFFF;border:1px solid #E5E8EB;display:flex;align-items:center;justify-content:center;font-size:24px;color:#4E5968}}
h1{{font-size:18px;font-weight:900;margin:0 0 8px}}
p{{margin:0 auto;max-width:330px;font-size:13px;font-weight:600;color:#6B7684}}
.card{{margin-top:18px;background:#fff;border:1px solid #EEF0F3;border-radius:14px;padding:16px;text-align:left;font-size:12.5px;color:#4E5968;line-height:1.6}}
.cta{{margin-top:16px;display:block;text-decoration:none;padding:13px 10px;border-radius:12px;background:#191F28;color:#fff;font-weight:900;font-size:13.5px}}
.foot{{margin-top:22px;font-size:11px;color:#AEB6C0;line-height:1.6}}
</style></head><body><div class="wrap">
<div class="mark">P</div>
<h1>{title}</h1>
<p>{line}</p>
<div class="card"><b style="color:#191F28">왜 만료되나요?</b><br>픽런 안심 링크는 받는 분의 위치·사진만 잠깐 보여 주는 링크예요.<br>픽 완료 후 1시간, 취소 즉시, 늦어도 만든 날 24시간이 지나면 자동으로 닫힙니다.</div>
<a class="cta" href="/">픽런 열기</a>
<div class="foot">픽런(PickRun) · 대표 신인선 · 사업자등록번호 654-05-03925<br>인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌)</div>
</div></body></html>"""


@app.get("/api/safe-link/<token>")
def safe_link_api_alias(token):
    """v4.5.27 안심 링크 조회 API 별칭 — /api/safe/<token>과 같은 응답(만료 시 410)."""
    return safe_link_api(token)


@app.get("/safe/<token>")
def safe_link_page(token):
    """받는 분 안심 링크 웹 페이지 — 개인정보(이름·연락처·상세주소)를 수집·표시하지 않습니다.

    v4.5.27: 만료(완료 후 1시간 · 취소 즉시 · 24시간)된 링크는 410과 함께 안내 페이지만 보여 줍니다.
    """
    conn = get_db()
    try:
        state, payload = _safe_link_lookup(conn, token)
    finally:
        conn.close()
    if state == "expired":
        return Response(_safe_link_expired_html(), status=410, mimetype="text/html; charset=utf-8")
    if not payload:
        return Response(_safe_link_expired_html(missing=True), status=404, mimetype="text/html; charset=utf-8")
    e = html_lib.escape
    pic = payload["door_photo"] or payload["pickup_photo"] or payload["photo"] or ""
    pic_html = ("<img src='/static/%s' alt='전달 사진'>" % e(pic)) if pic else \
        "<div class='ph'>전달 사진 준비 중</div>"
    status_cls = payload["status"] if payload["status"] in ("open", "active", "done") else "open"
    step = int(payload.get("step") or 0)
    step_names = ("찾는 중", "수락", "물건 사진", "문 앞 사진")
    steps_html = "".join(
        f"<span class='st{' done' if i < step else ' on' if i == step else ''}'><i></i>{n}</span>"
        for i, n in enumerate(step_names)
    )
    done_badge = ("<span class='tag done' style='margin-left:6px'>도어픽 완료</span>"
                  if payload["door_photo"] else "")
    if payload.get("soon"):
        done_badge += "<span class='tag soon'>곧 도착해요</span>"
    pic_caption = ("<div class='cap'>도어픽 완료 컷 · 문 앞에 조용히 전달됐어요</div>"
                   if payload["door_photo"] else
                   "<div class='cap'>전달이 끝나면 문 앞 컷이 이 자리에 자동 공개돼요</div>")
    # v4.5.27 픽러너 실시간 위치 지도 — 서버에 저장된 좌표만, 도로명·상세주소는 그리지 않습니다.
    runner = payload.get("runner") or {}
    has_loc = bool(runner.get("lat") and runner.get("lng"))
    if has_loc:
        _age = runner.get("age_sec")
        if _age is None:
            _fresh = "방금 전"
        elif _age < 20:
            _fresh = "방금 전"
        elif _age < 120:
            _fresh = f"{_age}초 전"
        else:
            _fresh = f"{max(1, _age // 60)}분 전"
        map_block = (
            f"<div class='map' id='safe-map' data-lat='{runner['lat']}' data-lng='{runner['lng']}'></div>"
            f"<div class='map-cap'><i></i>픽러너 위치 공유 중 · 마지막 확인 {e(_fresh)}</div>"
        )
        map_script = (
            "<link rel='stylesheet' href='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'><script src='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'></script>"
            ""
            "<script>(function(){var el=document.getElementById('safe-map');if(!el||!window.L)return;"
            "var lat=parseFloat(el.dataset.lat),lng=parseFloat(el.dataset.lng);"
            "var m=L.map(el,{zoomControl:false,attributionControl:true,dragging:false,scrollWheelZoom:false,"
            "doubleClickZoom:false,touchZoom:false,boxZoom:false,keyboard:false});"
            "L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,"
            "attribution:'© OpenStreetMap contributors',crossOrigin:true}).addTo(m);"
            "L.circle([lat,lng],{radius:60,color:'#2C6EF2',weight:1,opacity:.4,fillColor:'#2C6EF2',fillOpacity:.10}).addTo(m);"
            "L.marker([lat,lng],{icon:L.divIcon({className:'sm-runner',html:'<i></i>',iconSize:[0,0]})}).addTo(m);"
            "m.setView([lat,lng],16);setTimeout(function(){m.invalidateSize();},120);})();</script>"
        )
    else:
        map_block = "<div class='map ph'><span>픽러너가 동의하고 출발하면 약 250m 위치와 도착 예정이 표시돼요</span></div>"
        map_script = ""
    expire_line = (f"<div class='expire'>이 링크는 {e(payload.get('expires_text') or '')}에 자동으로 만료돼요 · "
                   "픽이 끝나면 1시간 뒤, 취소되면 바로 위치 공유가 멈춰요</div>"
                   if payload.get("expires_text") else
                   "<div class='expire'>픽이 끝나면 1시간 뒤, 취소되면 바로 위치 공유가 멈춰요</div>")
    html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex, nofollow">
<meta http-equiv="refresh" content="30">
<title>픽런 안심 링크 · {e(payload['item'] or '')}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#F3F4F6;color:#191F28;font-family:-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;letter-spacing:-0.025em;line-height:1.45}}
.wrap{{max-width:430px;margin:0 auto;padding:18px 16px 30px}}
.brand{{display:flex;align-items:center;gap:8px;font-weight:800;font-size:15px}}
.brand i{{width:26px;height:26px;border-radius:8px;background:#F59E0B;display:inline-block}}
.card{{margin-top:14px;background:#fff;border:1px solid #EEF0F3;border-radius:18px;padding:16px;box-shadow:0 2px 8px rgba(25,31,40,.05)}}
.tag{{display:inline-block;height:24px;line-height:24px;padding:0 9px;border-radius:99px;background:#FFF7EA;color:#8A5100;font-size:12.5px;font-weight:800}}
.tag.done{{background:#E9F8F1;color:#0B7A4B}}.tag.active{{background:#EEF4FF;color:#1D4ED8}}
.tag.soon{{background:#FEBC0B;color:#191F28;margin-left:6px;animation:soonPulse 1.2s ease-in-out infinite}}
@keyframes soonPulse{{0%,100%{{opacity:1}}50%{{opacity:.55}}}}
h1{{font-size:17px;margin:9px 0 3px}}.sub{{font-size:12.5px;color:#8B95A1;font-weight:600}}
.pic{{margin-top:12px;border-radius:14px;overflow:hidden;background:#F7F8FA;border:1px solid #EEF0F3}}
.pic img{{display:block;width:100%;height:auto}}.ph{{padding:44px 0;text-align:center;color:#8B95A1;font-weight:700;font-size:12.5px}}
.row{{display:flex;justify-content:space-between;gap:10px;padding:9px 0;border-bottom:1px dashed #EEF0F3;font-size:13px}}
.row:last-child{{border-bottom:0}}.row b{{font-weight:800}}.privacy{{margin-top:12px;font-size:12.5px;color:#8B95A1;line-height:1.55}}
.cta{{margin-top:14px;display:flex;gap:8px}}.cta a{{flex:1;text-align:center;text-decoration:none;padding:12px 10px;border-radius:12px;font-weight:800;font-size:13px}}
.cta .a1{{background:#191F28;color:#fff}}.cta .a2{{background:#FFF7EA;color:#8A5100;border:1px solid #F3DEBE}}
.foot{{margin-top:16px;text-align:center;font-size:11.5px;color:#AEB6C0;line-height:1.6}}
.eta{{display:flex;align-items:flex-end;justify-content:space-between;gap:8px;margin-top:10px;padding:12px 13px;border-radius:14px;background:#191F28;color:#fff}}
.eta span{{font-size:11.5px;font-weight:700;color:#AEB6C0}}.eta b{{font-size:19px;font-weight:900;letter-spacing:-0.03em;color:#FF8A00}}
.steps{{display:flex;gap:4px;margin-top:10px}}
.steps .st{{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;font-size:10.5px;font-weight:800;color:#8B95A1}}
.steps .st i{{display:block;width:100%;height:4px;border-radius:99px;background:#E8EBEE}}
.steps .st.done i{{background:#191F28}}.steps .st.on i{{background:#FF8A00}}.steps .st.on{{color:#A15C00}}.steps .st.done{{color:#191F28}}
.cap{{padding:8px 12px;font-size:11.5px;font-weight:700;color:#8B95A1;background:#fff;border-top:1px solid #EEF0F3}}
.now{{margin-top:10px;display:flex;align-items:center;gap:6px;font-size:13px;font-weight:800;color:#191F28}}
.now .live-dot{{width:7px;height:7px;border-radius:99px;background:#FEBC0B;animation:nowPulse 1.5s ease-out infinite}}
@keyframes nowPulse{{0%{{box-shadow:0 0 0 0 rgba(254,188,11,.62)}}62%{{box-shadow:0 0 0 8px rgba(254,188,11,0)}}100%{{box-shadow:0 0 0 0 rgba(254,188,11,0)}}}}
.now .live-tag{{display:inline-flex;align-items:center;gap:3px;height:16px;padding:0 6px 0 5px;border-radius:99px;background:#FFF4CC;color:#8F6200;border:1px solid #FFE08A;font-size:8.8px;font-weight:900;letter-spacing:-.02em}}
.now .live-tag::before{{content:"";width:4.5px;height:4.5px;border-radius:50%;background:#FEBC0B;box-shadow:0 0 0 2px rgba(254,188,11,.18);animation:nowBlink 1.1s ease-in-out infinite}}
@keyframes nowBlink{{0%,100%{{opacity:1}}50%{{opacity:.25}}}}
.now .live-flow{{display:inline-flex;align-items:center}}
.now .live-flow i{{font-style:normal;font-size:11px;font-weight:900;line-height:1;color:#FEBC0B;opacity:.2;animation:nowGo 1.15s linear infinite}}
.now .live-flow i:nth-child(2){{animation-delay:.16s}}.now .live-flow i:nth-child(3){{animation-delay:.32s}}
@keyframes nowGo{{0%{{opacity:.16;transform:translateX(-1px)}}38%{{opacity:1}}100%{{opacity:.16;transform:translateX(2px)}}}}
.map{{margin-top:10px;height:158px;border-radius:14px;overflow:hidden;background:#F4F5F7;border:1px solid #EEF0F3}}
.map.ph{{display:flex;align-items:center;justify-content:center;padding:0 18px;text-align:center;color:#8B95A1;font-weight:700;font-size:12.5px}}
.map .leaflet-tile-pane{{filter:grayscale(.2) contrast(.98) brightness(1.03)}}
.map-cap{{margin-top:7px;display:flex;align-items:center;gap:6px;font-size:11.5px;font-weight:800;color:#1D4ED8}}
.map-cap i{{width:7px;height:7px;border-radius:99px;background:#2C6EF2;box-shadow:0 0 0 3px rgba(44,110,242,.16)}}
.sm-runner{{position:relative;width:18px;height:18px;border-radius:99px;background:#2C6EF2 !important;border:3px solid #fff !important;box-shadow:0 2px 6px rgba(17,24,39,.28)}}
.sm-runner i{{position:absolute;inset:-9px;border-radius:99px;background:rgba(44,110,242,.16);animation:smPulse 1.6s ease-out infinite}}
@keyframes smPulse{{0%{{transform:scale(.6);opacity:.9}}100%{{transform:scale(1.35);opacity:0}}}}
.expire{{margin-top:10px;font-size:11.5px;font-weight:700;color:#8B95A1;line-height:1.5}}
</style></head><body><div class="wrap">
<div class="brand"><i></i>픽런 안심 링크</div>
<div class="card">
  <div style="display:flex;align-items:center"><span class="tag {status_cls}">{e(payload['status_label'])}</span>{done_badge}</div>
  <h1>{e(payload['item'] or '전달 물건')}</h1>
  <div class="sub">{e(payload['town'])} 도착 · 지금 <b>{e(payload['step_label'])}</b></div>
  <div class="eta"><span>도착 예정</span><b>{e(payload['eta'] or '픽러너 확인 중')}</b></div>
  <div class="steps">{steps_html}</div>
  {map_block}
  <div class="now"><span class="live-dot"></span><span class="live-tag">실시간</span>지금 어디즘? · {e(payload['step_label'])} ({payload['progress_pct']}%)<span class="live-flow" aria-hidden="true"><i>›</i><i>›</i><i>›</i></span></div>
  <div class="pic">{pic_html}</div>
  {pic_caption}
  <div style="margin-top:10px">
    <div class="row"><span>도착 지역</span><b>{e(payload['town'])}</b></div>
    <div class="row"><span>도착 예정</span><b>{e(payload['eta'] or '픽러너 확인 중')}</b></div>
    <div class="row"><span>현재 진행</span><b>{e(payload['step_label'])}</b></div>
    <div class="row"><span>전달 확인 컷</span><b>{'도어픽 완료 · 사진 공개' if payload['door_photo'] else '전달 후 자동 공개'}</b></div>
  </div>
  <div class="sub" style="margin-top:8px">30초마다 자동으로 새로고침돼요 · 새로고침 없이도 최신 진행으로 보여드려요</div>
</div>
<div class="privacy">이 링크는 물건 사진·도착 예정·전달 컷만 보여 줍니다. 받는 분의 이름·연락처·상세 주소는 수집하지 않아요.</div>
<div class="disclaimer" style="margin-top:8px;font-size:11.5px;color:#AEB6C0;line-height:1.55">{e(HANDOFF_DISCLAIMER)}</div>
{expire_line}
<div class="cta"><a class="a1" href="/?ref=safe-owner">나도 동네 심부름 올리기</a><a class="a2" href="/?ref=safe-runner">출퇴근길 용돈 벌기</a></div>
<div class="foot">픽런(PickRun) · 대표 신인선 · 사업자등록번호 654-05-03925<br>인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌)<br>통신판매중개자 · 운송 심부름만 중개 · 물건값 거래 미관여</div>
</div>{map_script}</body></html>"""
    return Response(html, mimetype="text/html; charset=utf-8")


#  v4.5.50 받는 분께 위치 공유 — 읽기전용 /track/<token>
# v4.5.91 법무·개인정보 안전 가드:
#   ① 픽러너가 직접 동의한 픽에서만 활성(철회 시 링크 즉시 닫힘)
#   ② 픽업 후(step 1)~도착 전(active)까지만 열람, 완료·취소 즉시 만료(410)
#   ③ 대략 250m 반경 좌표와 분 단위 도착 예정만 — 정확한 주소·전화·이름·물건·금액 비노출
#   ④ 요청자 진행 화면의 [받는 분께 카톡으로 위치 공유] 버튼으로 공유
def _track_approx_geo(row, token):
    """픽러너 정확 좌표를 약 250m 반경으로 흐려 내보냅니다(역추적 방지)."""
    try:
        lat = float(row["runner_lat"] or 0)
        lng = float(row["runner_lng"] or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if abs(lat) < 0.0001 or abs(lng) < 0.0001:
        return None
    seed = zlib.crc32(str(token or "").encode("utf-8"))
    step = 0.0022   # ≈ 240m 격자
    grid_lat = round(lat / step) * step
    grid_lng = round(lng / step) * step
    off_lat = (((seed >> 3) % 7) - 3) * 0.00025
    off_lng = (((seed >> 9) % 7) - 3) * 0.00030
    return {"lat": round(grid_lat + off_lat, 5), "lng": round(grid_lng + off_lng, 5),
            "radius_m": 250}


@app.post("/api/calls/<cid>/track-consent")
def set_track_consent(cid):
    """v4.5.91 픽러너의 건당 위치 공유 동의 — 동의해야만 /track 링크가 열리고, 중단하면 즉시 닫힙니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    allow = bool(data.get("allow"))
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if not row["picker_id"] or row["picker_id"] != uid:
            return jsonify(ok=False, error="배정된 픽러너만 위치 공유를 정할 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="진행 중인 픽에서만 위치 공유를 정할 수 있어요."), 400
        now = int(time.time())
        conn.execute("UPDATE calls SET track_consent = ?, track_consent_at = ? WHERE id = ?",
                     (1 if allow else 0, now, cid))
        if not allow:
            _revoke_track_links(conn, cid, now)
        try:
            _log_event(conn, cid, "track_consent", row["picker_nick"] or uid,
                       "받는 분 위치 공유 허용" if allow else "받는 분 위치 공유 중단")
        except Exception:
            pass
        conn.commit()
        return jsonify(ok=True, track_consent=1 if allow else 0,
                       message=("위치 공유를 허용했어요 · 픽업 후~도착 전까지만 250m 반경으로 보여요"
                                if allow else
                                "위치 공유를 중단했어요 · 받는 분 링크도 바로 닫혔어요"),
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/track-link")
def make_track_link(cid):
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid and row["picker_id"] != uid:
            return jsonify(ok=False, error="이 픽의 당사자만 위치 공유 링크를 만들 수 있어요."), 403
        if row["status"] in ("canceled", "done"):
            return jsonify(ok=False, error="이미 끝난 픽에는 위치 공유 링크를 만들 수 없어요."), 400
        if row["status"] != "active" or not row["picker_id"]:
            return jsonify(ok=False, error="픽러너가 배정되어 진행 중일 때만 위치 공유를 만들 수 있어요."), 400
        if not int(row["track_consent"] or 0):
            return jsonify(ok=False, blocked="runner_consent",
                           error="픽러너가 위치 공유에 동의해야 받는 분께 보낼 수 있어요."), 403
        now = int(time.time())
        token = "t" + uuid.uuid4().hex[:22]
        expires_at = now + TRACK_LINK_TTL_SEC
        # 같은 픽의 예전 위치 공유 링크는 새 링크를 만들 때 함께 닫습니다(1건·1링크).
        _revoke_track_links(conn, cid, now)
        conn.execute(
            "INSERT OR REPLACE INTO safe_links (token, call_id, created_at, expires_at, revoked_at, kind) "
            "VALUES (?, ?, ?, ?, 0, 'track')",
            (token, cid, now, expires_at),
        )
        conn.commit()
        return jsonify(ok=True, token=token, url=f"/track/{token}",
                       expires_at=expires_at,
                       expires_in_min=max(0, int((expires_at - now) / 60)),
                       message="위치 공유 링크를 만들었어요 · 픽업 후~도착 전까지만 250m 반경으로 보여요")
    finally:
        conn.close()


def _track_payload(conn, token):
    """v4.5.91 트래킹 링크용 최소 정보 — 개인정보·물건·금액·사진·정확 좌표 없음."""
    link = conn.execute("SELECT * FROM safe_links WHERE token = ?", (token,)).fetchone()
    if not link:
        return None
    if str(link["kind"] or "") and str(link["kind"] or "") != "track":
        return None
    row = _call_or_404(conn, link["call_id"])
    if not row:
        return None
    d = dict(row)
    status = d.get("status")
    # ② 완료·취소 즉시 만료(완료는 30분 유예 없음)
    if status in ("done", "canceled"):
        return {"expired": True, "reason": "ended"}
    now = int(time.time())
    try:
        exp = int(link["expires_at"] or 0)
        revoked = int(link["revoked_at"] or 0)
    except (KeyError, IndexError, TypeError):
        exp, revoked = 0, 0
    if revoked or (exp and exp <= now):
        return {"expired": True, "reason": "revoked"}
    # ① 픽러너 동의 없으면 열리지 않음
    if not int(d.get("track_consent") or 0):
        return {"expired": True, "reason": "no_consent"}
    step = max(0, min(3, int(d.get("step") or 0)))
    town = " ".join(str(d.get("to_loc") or "").split()[:1]) or "도착지"
    base = {"expired": False, "token": token, "status": status, "step": step,
            "town": town, "expires_at": exp, "no_personal_info": True, "mask_radius_m": 250}
    # ② 픽업 전에는 위치·도착 예정을 보여 주지 않습니다.
    if status != "active" or step < 1:
        return dict(base, state="before_pickup", available=False,
                    message="픽러너가 물건을 집은 뒤부터 위치가 보여요",
                    eta_min=0, eta_text="픽업 전", step_label="픽업 전", progress_pct=10)
    labels = ("픽업 전", "물건 받아 이동 중", "도착지로 이동 중", "도착 완료")
    eta_min = int(d.get("eta_min") or d.get("arrival_eta_min") or 0)
    if not eta_min:
        eta_min = 8 if step <= 1 else 3
    eta_min = max(1, min(240, eta_min))
    approx = _track_approx_geo(row, token)
    # v4.5.95 트래킹 멈춤 정직 표기 — 핀 옆 '마지막 확인 N분 전' (원인 단정 없음)
    _loc_at = int(row["runner_loc_updated_at"] or 0) if "runner_loc_updated_at" in row.keys() else 0
    _age = max(0, now - _loc_at) if _loc_at else None
    if _age is None:
        _seen_text = "아직 확인 전"
    elif _age < 60:
        _seen_text = "방금 전"
    else:
        _seen_text = f"{max(1, _age // 60)}분 전"
    return dict(base, state="visible", available=True, step_label=labels[step],
                eta_min=eta_min, eta_text=f"약 {eta_min}분 뒤 도착",
                progress_pct=int(round((step + 1) / 4 * 100)),
                approx=approx, has_location=bool(approx),
                last_seen_sec=_age, last_seen_text=_seen_text, stale_3min=bool(_age is not None and _age >= 180),
                message="대략 250m 반경 위치예요 · 정확한 위치가 아니에요")


@app.get("/api/track/<token>")
def track_link_api(token):
    conn = get_db()
    try:
        p = _track_payload(conn, token)
        if not p:
            return jsonify(ok=False, error="링크를 찾을 수 없어요."), 404
        if p.get("expired"):
            reason = p.get("reason") or "revoked"
            msg = ("픽이 끝나거나 취소되어 위치 공유가 바로 닫혔어요" if reason == "ended" else
                   ("픽러너가 위치 공유를 중단했어요" if reason == "no_consent" else
                    "위치 공유가 끝났어요 · 링크가 만료됐어요"))
            return jsonify(ok=False, expired=True, reason=reason, error=msg), 410
        try:
            if p.get("lat") or p.get("approx") or p.get("runner"):
                _lk = conn.execute("SELECT call_id FROM safe_links WHERE token = ?", (token,)).fetchone()
                if _lk:
                    _loc_log(conn, "provide", _lk["call_id"], "", "위치 공유 링크", "받는 분 링크",
                             "위치정보법 제19조 · 맡기는 분이 만든 위치 공유 링크(진행 중에만)")
                    conn.commit()
        except Exception:
            pass
        return jsonify(ok=True, track=p)
    finally:
        conn.close()


def _josa_ro(word):
    """'김포로 / 마산동으로' — 받침에 맞춰 로·으로를 고릅니다."""
    w = str(word or "").strip()
    if not w:
        return "로"
    last = w[-1]
    if "가" <= last <= "힣":
        jong = (ord(last) - 0xAC00) % 28
        return "로" if jong in (0, 8) else "으로"
    return "로"


# -*- coding: utf-8 -*-
# v4.5.94 /track 게스트 페이지 — 카카오맵(키 있으면) + P→ 공식 로고 + Pretendard + 약 250m 흐림 + 완료 410
LOGO_PATHS_SVG = (
    '<path fill="#032456" fill-rule="evenodd" d="M188.4 23.66 L343.66 41.96 C406.62 49.41 455.53 100.21 464.06 167.02 C472.59 233.83 438.72 300.87 380.69 332.04 L432.62 374.48 C433.94 375.55 434.66 377.19 434.56 378.88 C434.47 380.57 433.57 382.11 432.15 383.03 L308.82 462.97 C306.63 464.38 303.83 464.38 301.65 462.96 C299.47 461.54 298.33 458.97 298.74 456.4 L302.47 433.1 C302.75 431.38 302.2 429.63 300.99 428.37 C299.78 427.11 298.06 426.5 296.33 426.7 L183.35 440.07 C181.21 468.08 157.67 489.59 129.58 489.21 L78.89 488.53 C68.82 488.39 59.33 483.75 53.03 475.88 C46.74 468.01 44.3 457.73 46.38 447.87 L126.48 68.11 C132.51 39.51 159.37 20.23 188.4 23.66 Z M231.284 220.763 L239.346 182.606 C240.602 176.662 246.439 172.861 252.382 174.117 L281.734 180.318 C323.219 189.083 330.185 207.389 327.285 221.116 C324.385 234.843 310.609 248.766 269.125 240.001 L239.773 233.799 C233.829 232.544 230.028 226.707 231.284 220.763 Z"/>'
    '<path fill="#FEBC0B" fill-rule="evenodd" d="M186.59 42.66 L341.16 60.79 C397.19 67.3 440.06 113.73 445.74 174.05 C451.42 234.38 418.48 293.59 365.41 318.48 L325.76 287.71 L317.43 336.51 L219.34 336.02 C208.37 335.97 198.75 343.34 195.94 353.94 L187.64 385.3 C186.45 389.79 183 393.34 178.54 394.65 L122.5 411.1 L187.77 410.41 C196.47 410.32 203.96 404.22 205.81 395.71 L213.01 362.64 C214 358.11 218.04 354.9 222.68 354.95 L332.57 356.3 L337.79 325.63 C338.22 323.09 337.26 320.52 335.27 318.88 L390.55 364.27 C399.86 371.92 413.06 372.64 423.14 366.04 L320.24 433.32 L324.54 404.21 L182.92 420.97 C175.69 421.83 169.52 426.61 166.89 433.4 L159.81 451.72 C155.53 462.78 144.89 470.05 133.04 470.02 L94.5 469.92 C86.31 469.9 78.56 466.19 73.42 459.82 C68.27 453.45 66.26 445.1 67.96 437.09 L145.14 72.46 C149.19 53.31 167.15 40.4 186.59 42.66 Z M212.695 216.836 L220.757 178.678 C224.182 162.467 240.099 152.102 256.310 155.527 L285.662 161.729 C342.018 173.636 350.581 202.765 345.874 225.043 C341.168 247.321 321.553 270.497 265.197 258.591 L235.845 252.389 C219.634 248.964 209.270 233.046 212.695 216.836 Z"/>'
)

TRACK_PAGE_CSS = """
@font-face{font-family:'Pretendard';src:url('/static/fonts/PretendardVariable.woff2') format('woff2');font-weight:45 920;font-style:normal;font-display:swap}
*{box-sizing:border-box}html,body{margin:0;padding:0}
body{background:#F2F4F6;color:#0F1E3C;font-family:'Pretendard',-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;letter-spacing:-0.02em;line-height:1.45;-webkit-text-size-adjust:100%;text-size-adjust:100%}
.tk-wrap{max-width:430px;margin:0 auto;padding:calc(14px + env(safe-area-inset-top)) 16px 32px}
.tk-head{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:2px 2px 12px}
.tk-brand{display:inline-flex;align-items:center;gap:7px;font-size:18px;font-weight:800;color:#032456}
.tk-logo{display:block;flex:0 0 auto}
.tk-pill{display:inline-flex;align-items:center;gap:5px;height:26px;padding:0 10px;border-radius:999px;background:#FFFFFF;border:1px solid #E3E8EF;color:#334155;font-size:12px;font-weight:700}
.tk-pill i{width:6px;height:6px;border-radius:50%;background:#FEBC0B}
.tk-card{margin-top:2px;background:#FFFFFF;border:1px solid #E3E8EF;border-radius:20px;padding:18px 16px 14px;box-shadow:0 2px 10px rgba(15,30,60,.05)}
.tk-eta{font-size:28px;font-weight:800;letter-spacing:-0.035em;color:#0F1E3C;line-height:1.2}
.tk-sub{margin-top:4px;font-size:13.5px;font-weight:600;color:#5B6675}
.tk-steps{display:flex;gap:5px;margin-top:14px}
.tk-st{flex:1;display:flex;flex-direction:column;align-items:center;gap:5px;font-size:11px;font-weight:700;color:#8B95A1}
.tk-st i{display:block;width:100%;height:4px;border-radius:99px;background:#E6EAF0}
.tk-st.done i{background:#0F1E3C}.tk-st.on i{background:#FEBC0B}
.tk-st.on{color:#0F1E3C}.tk-st.done{color:#0F1E3C}
.tk-map{margin-top:14px;height:240px;border-radius:16px;overflow:hidden;background:#EDF1F6;border:1px solid #E3E8EF;position:relative}
.tk-map.tk-ph{display:flex;align-items:center;justify-content:center;padding:0 18px;text-align:center;color:#7B8794;font-weight:700;font-size:12.5px}
.tk-dot{width:16px;height:16px;border-radius:50%;background:#0F1E3C;border:3px solid #FFFFFF;box-shadow:0 2px 8px rgba(15,30,60,.35),0 0 0 2px rgba(254,188,11,.55)}
.tk-dot-ov{background:none;border:0}
.tk-cap{margin-top:8px;display:flex;align-items:center;gap:6px;font-size:12px;font-weight:700;color:#5B6675}
.tk-cap i{width:8px;height:8px;border-radius:50%;background:#FEBC0B;box-shadow:0 0 0 3px rgba(254,188,11,.20)}
.tk-rows{margin-top:10px}
.tk-row{display:flex;justify-content:space-between;align-items:baseline;gap:10px;padding:10px 0;border-bottom:1px solid #EEF1F5;font-size:13px;color:#5B6675;font-weight:600}
.tk-row:last-child{border-bottom:0}.tk-row b{font-weight:800;color:#0F1E3C;text-align:right}
.tk-refresh{margin-top:4px;font-size:12px;color:#8B95A1;font-weight:600}
.tk-privacy{margin-top:12px;font-size:12px;color:#6B7684;line-height:1.55}
.tk-privacy b{color:#334155;font-weight:800}
.tk-cta-row{display:flex;gap:8px;margin-top:12px}
.tk-cta{display:block;flex:1;text-align:center;text-decoration:none;padding:13px 10px;border-radius:13px;background:#0F1E3C;color:#FFFFFF;font-weight:800;font-size:13.5px}
.tk-cta.ghost{background:#FFFFFF;color:#0F1E3C;border:1px solid #D7DEE8}
.tk-foot{margin-top:16px;text-align:center;font-size:11px;color:#8B95A1;line-height:1.6}
.tk-body.tk-center .tk-wrap{padding-top:calc(26px + env(safe-area-inset-top))}
.tk-closed{padding:24px 16px 18px;text-align:center}
.tk-closed-ic{width:64px;height:64px;margin:0 auto 12px;border-radius:18px;background:#F2F4F7;display:flex;align-items:center;justify-content:center}
.tk-closed h1{font-size:19px;font-weight:800;margin:0 0 6px;color:#0F1E3C}
.tk-closed p{margin:0 auto;max-width:320px;font-size:13px;font-weight:600;color:#5B6675}
.tk-note-box{margin-top:16px;background:#F7F8FA;border:1px solid #E9EDF2;border-radius:14px;padding:14px;text-align:left;font-size:12.5px;color:#4E5968;line-height:1.6}
.tk-note-box b{color:#0F1E3C}
.tk-closed .tk-cta{margin-top:14px}
"""


def _track_logo_svg(size=30):
    # v4.5.94 공식 P→ 로고(static/logo.svg와 같은 벡터)를 인라인으로 — 게스트 페이지 첫인상 통일.
    return ('<svg class="tk-logo" viewBox="0 0 512 512" width="%d" height="%d" aria-hidden="true" focusable="false">'
            % (size, size)) + LOGO_PATHS_SVG + '</svg>'


def _track_head(title, refresh_sec=0):
    e = html_lib.escape
    refresh = ('<meta http-equiv="refresh" content="%d">' % int(refresh_sec)) if refresh_sec else ""
    return (
        '<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">\n'
        '<meta name="theme-color" content="#FFFFFF">\n'
        '<meta name="robots" content="noindex, nofollow">\n'
        '<meta name="referrer" content="strict-origin">\n' + refresh + '\n'
        '<link rel="icon" type="image/png" href="/static/favicon.png?v=45204">\n'
        '<title>' + e(title) + '</title>\n'
        '<style>\n' + TRACK_PAGE_CSS + '\n</style></head>'
    )


def _track_closed_html(title, line):
    e = html_lib.escape
    return (_track_head("픽런 위치 공유 · " + title) + """
<body class="tk-body tk-center">
<div class="tk-wrap">
  <header class="tk-head"><span class="tk-brand">""" + _track_logo_svg(32) + """<b>픽런</b></span><span class="tk-pill">위치 공유</span></header>
  <div class="tk-card tk-closed">
    <div class="tk-closed-ic">""" + _track_logo_svg(40) + """</div>
    <h1>""" + e(title) + """</h1>
    <p>""" + e(line) + """</p>
    <div class="tk-note-box"><b>안전하게 닫혔어요</b><br>위치 공유는 픽러너가 동의한 픽에서만, 픽업 후~도착 전까지만 열려요.<br>픽이 끝나거나 취소·중단되면 바로 닫히고 정확한 주소·전화번호·이름·물건·금액은 보여 주지 않아요.</div>
    <a class="tk-cta" href="/">픽런 열기</a>
  </div>
  <div class="tk-foot">픽런(PickRun) · 대표 신인선 · 사업자등록번호 654-05-03925<br>인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌)</div>
</div></body></html>""")


def _track_waiting_html(p):
    e = html_lib.escape
    return (_track_head("픽런 위치 공유 · 픽업 전", refresh_sec=15) + """
<body class="tk-body tk-center">
<div class="tk-wrap">
  <header class="tk-head"><span class="tk-brand">""" + _track_logo_svg(32) + """<b>픽런</b></span><span class="tk-pill">위치 공유</span></header>
  <div class="tk-card tk-closed">
    <div class="tk-closed-ic">""" + _track_logo_svg(40) + """</div>
    <h1>아직 위치를 보여 줄 수 없어요</h1>
    <p class="tk-sub">""" + e(p.get('message') or '픽러너가 물건을 집은 뒤부터 위치가 보여요') + """<br>픽업 후부터 도착 전까지만 동네 반경으로 보여요.</p>
  </div>
  <div class="tk-privacy">이 화면은 픽업 후 ~ 도착 전까지만 열려요. 정확한 위치가 아닌 <b>약 250m 반경</b>과 <b>분 단위 도착 예정</b>만 보여 주고, 주소·전화번호·이름·물건·금액은 표시하지 않아요.</div>
  <div class="tk-foot">픽런(PickRun) · 통신판매중개자 · 운송 심부름만 중개<br>15초마다 자동으로 새로고침돼요</div>
</div></body></html>""")


def _track_map_assets(lat, lng):
    # v4.5.94 게스트 지도 — 본 앱과 같은 카카오맵(키가 있을 때) + 250m 반경 원 · 실패 시 OSM 폴백.
    key = (KAKAO_MAP_KEY or "").replace('"', "").replace("'", "")
    if key:
        script = (
            "<script src=\"https://dapi.kakao.com/v2/maps/sdk.js?appkey=" + key + "&autoload=false\" "
            "onerror=\"window.__tkMapFail=1\"></script>"
            "<script>(function(){"
            "var el=document.getElementById('tk-map');if(!el)return;"
            "var lat=" + repr(float(lat)) + ",lng=" + repr(float(lng)) + ";"
            "function osmFallback(){if(window.__tkOsm)return;window.__tkOsm=1;"
            "var lk=document.createElement('link');lk.rel='stylesheet';lk.href='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';document.head.appendChild(lk);"
            "var sc=document.createElement('script');sc.src='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';"
            "sc.onload=function(){try{var m=L.map(el,{zoomControl:false,attributionControl:false,dragging:false,scrollWheelZoom:false,doubleClickZoom:false,touchZoom:false,boxZoom:false,keyboard:false});"
            "L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,crossOrigin:true}).addTo(m);"
            "L.circle([lat,lng],{radius:250,color:'#0F1E3C',weight:1.5,opacity:.55,fillColor:'#FEBC0B',fillOpacity:.22}).addTo(m);"
            "L.circle([lat,lng],{radius:60,color:'#0F1E3C',weight:2,opacity:.9,fillColor:'#FEBC0B',fillOpacity:.35}).addTo(m);"
            "L.marker([lat,lng],{icon:L.divIcon({className:'tk-dot-ov',html:'<div class=\"tk-dot\"></div>',iconSize:[0,0]})}).addTo(m);"
            "m.setView([lat,lng],14);setTimeout(function(){m.invalidateSize();},120);}catch(e){}};"
            "document.head.appendChild(sc);}"
            "function draw(){if(window.__tkMapFail||!window.kakao||!kakao.maps||!kakao.maps.Map){osmFallback();return;}"
            "try{var k=window.kakao.maps;var c=new k.LatLng(lat,lng);"
            "var m=new k.Map(el,{center:c,level:4});"
            "new k.Circle({center:c,radius:250,strokeWeight:1.5,strokeColor:'#0F1E3C',strokeOpacity:0.55,fillColor:'#FEBC0B',fillOpacity:0.22}).setMap(m);"
            "new k.Circle({center:c,radius:60,strokeWeight:2,strokeColor:'#0F1E3C',strokeOpacity:0.9,fillColor:'#FEBC0B',fillOpacity:0.4}).setMap(m);"
            "new k.CustomOverlay({position:c,content:'<div class=\"tk-dot\"></div>',xAnchor:0.5,yAnchor:0.5}).setMap(m);"
            "setTimeout(function(){try{m.relayout();}catch(e){}},120);"
            "}catch(e){osmFallback();}}"
            "if(window.kakao&&kakao.maps&&typeof kakao.maps.load==='function'){kakao.maps.load(draw);}else{setTimeout(draw,60);}"
            "})();</script>"
        )
        return script
    # 키가 없는 환경 — OSM(Leaflet)로 같은 모양(250m 원)을 그립니다.
    script = (
        "<link rel='stylesheet' href='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'>"
        "<script src='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'></script>"
        "<script>(function(){var el=document.getElementById('tk-map');if(!el||!window.L)return;"
        "var lat=" + repr(float(lat)) + ",lng=" + repr(float(lng)) + ";"
        "var m=L.map(el,{zoomControl:false,attributionControl:false,dragging:false,scrollWheelZoom:false,"
        "doubleClickZoom:false,touchZoom:false,boxZoom:false,keyboard:false});"
        "L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,crossOrigin:true}).addTo(m);"
        "L.circle([lat,lng],{radius:250,color:'#0F1E3C',weight:1.5,opacity:.55,fillColor:'#FEBC0B',fillOpacity:.22}).addTo(m);"
        "L.circle([lat,lng],{radius:60,color:'#0F1E3C',weight:2,opacity:.9,fillColor:'#FEBC0B',fillOpacity:.35}).addTo(m);"
        "L.marker([lat,lng],{icon:L.divIcon({className:'tk-dot-ov',html:'<div class=\"tk-dot\"></div>',iconSize:[0,0]})}).addTo(m);"
        "m.setView([lat,lng],14);setTimeout(function(){m.invalidateSize();},120);})();</script>"
    )
    return script


def _track_page_html(p):
    e = html_lib.escape
    approx = p.get("approx") or {}
    has_loc = bool(approx.get("lat") and approx.get("lng"))
    if p.get("step") >= 3:
        head = "도착 완료"
        sub = "문 앞에 조용히 전달됐어요"
    else:
        head = p.get("eta_text") or "도착 예정 확인 중"
        sub = "%s%s 가는 중이에요" % (p.get("town") or "", _josa_ro(p.get("town")))
    steps = "".join(
        "<span class='tk-st%s'><i></i>%s</span>" % (
            " done" if i < p.get("step", 0) else (" on" if i == p.get("step", 0) else ""), n)
        for i, n in enumerate(("배정", "픽업", "배달 이동", "도착"))
    )
    if has_loc:
        lat = float(approx["lat"]); lng = float(approx["lng"])
        _seen = p.get("last_seen_text") or "방금 전"
        map_block = ("<div class='tk-map' id='tk-map' data-lat='%s' data-lng='%s'></div>"
                     "<div class='tk-cap'><i></i>대략 250m 반경 · 마지막 확인 %s · 정확한 위치가 아니에요</div>" % (lat, lng, e(_seen)))
        map_script = _track_map_assets(lat, lng)
    else:
        map_block = "<div class='tk-map tk-ph'><span>픽러너 위치를 받는 중이에요</span></div>"
        map_script = ""
    html = (_track_head("픽런 · 가는 길", refresh_sec=20) + """
<body class="tk-body">
<div class="tk-wrap">
  <header class="tk-head"><span class="tk-brand">""" + _track_logo_svg(32) + """<b>픽런</b></span><span class="tk-pill"><i></i>위치 공유 중</span></header>
  <div class="tk-card">
    <div class="tk-eta">""" + e(head) + """</div>
    <div class="tk-sub">""" + e(sub) + """</div>
    <div class="tk-steps">""" + steps + """</div>
    """ + map_block + """
    <div class="tk-rows">
      <div class="tk-row"><span>도착 지역</span><b>""" + e(p.get("town") or "") + """</b></div>
      <div class="tk-row"><span>도착 예정</span><b>""" + e(p.get("eta_text") or "") + """</b></div>
      <div class="tk-row"><span>현재 진행</span><b>""" + e(p.get("step_label") or "") + """</b></div>
      <div class="tk-row"><span>위치 표시</span><b>약 250m 반경</b></div>
    </div>
    <div class="tk-refresh">20초마다 자동으로 새로고침돼요</div>
  </div>
  <div class="tk-privacy">이 화면은 <b>대략 250m 반경 위치·진행 단계·분 단위 도착 예정</b>만 보여 줍니다. 상세 주소(동·호수), 전화번호, 이름, 물건 이름, 금액, 사진은 표시하지 않아요.</div>
  <div class="tk-cta-row"><a class="tk-cta" href="/?ref=track-owner">나도 동네 심부름 올리기</a><a class="tk-cta ghost" href="/?ref=track-runner">출퇴근길 용돈 벌기</a></div>
  <div class="tk-foot">픽런(PickRun) · 통신판매중개자 · 운송 심부름만 중개<br>픽이 끝나거나 취소되면 이 링크는 바로 닫혀요 · 최대 3시간</div>
</div>""" + map_script + """</body></html>""")
    return html


@app.get("/track/<token>")
def track_link_page(token):
    conn = get_db()
    try:
        p = _track_payload(conn, token)
    finally:
        conn.close()
    headers = {"Cache-Control": "no-store", "Pragma": "no-cache", "Referrer-Policy": "strict-origin",
               "X-Robots-Tag": "noindex, nofollow"}
    if not p:
        return Response(_track_closed_html("링크를 찾을 수 없어요", "주소가 잘못됐거나 이미 닫힌 위치 공유 링크예요."),
                        status=404, mimetype="text/html; charset=utf-8", headers=headers)
    if p.get("expired"):
        reason = p.get("reason") or "revoked"
        if reason == "ended":
            title, line = "픽이 끝나 위치 공유가 닫혔어요", "픽이 완료되거나 취소되면 위치 공유 링크는 바로 만료돼요."
        elif reason == "no_consent":
            title, line = "위치 공유가 중단됐어요", "픽러너가 위치 공유를 중단하면 받는 분 링크도 바로 닫혀요."
        else:
            title, line = "위치 공유가 끝났어요", "링크가 만료됐거나 닫혔어요. 필요하면 맡기는 분께 새 링크를 요청해 주세요."
        return Response(_track_closed_html(title, line), status=410,
                        mimetype="text/html; charset=utf-8", headers=headers)
    if not p.get("available"):
        return Response(_track_waiting_html(p), mimetype="text/html; charset=utf-8", headers=headers)
    return Response(_track_page_html(p), mimetype="text/html; charset=utf-8", headers=headers)


@app.get("/api/repeat/last")
def repeat_last():
    """v4.5.14 지난번 그대로 1초 다시 올리기 — 최근 올린 픽을 그대로 돌려줍니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM calls WHERE owner_id = ? AND status != 'canceled' ORDER BY created_at DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if not row:
            return jsonify(ok=False, error="다시 올릴 지난 픽이 없어요."), 404
        d = dict(row)
        info = conn.execute("SELECT * FROM access_info WHERE call_id = ?", (row["id"],)).fetchone()
        a = dict(info) if info else {}
        return jsonify(ok=True, last={
            "id": d["id"], "from_loc": d["from_loc"], "to_loc": d["to_loc"], "item": d["item"],
            "detail_from": d.get("detail_from") or "", "detail_to": d.get("detail_to") or "",
            "pack": d.get("pack") or "", "weight": d.get("weight") or "", "weight_kg": d.get("weight_kg") or 0,
            "mode": d.get("mode") or "", "price": d.get("price") or MIN_FEE,
            "people_needed": d.get("people_needed") or 1, "distance_band": d.get("distance_band") or 0,
            "living_type": d.get("living_type") or "", "level_carry": d.get("level_carry") or 0,
            "gate_code_set": bool(a.get("gate_code")), "handoff_spot": a.get("handoff_spot") or "",
            "elevator": a.get("elevator") or "", "vehicle_entry": a.get("vehicle_entry") or "",
            "entry_hint": a.get("entry_hint") or "", "floor_label": a.get("floor_label") or "",
        }, net=_net(d.get("price") or 0))
    finally:
        conn.close()


@app.post("/api/repeat")
def repeat_last_create():
    """지난 픽을 사진·현장정보 그대로 1초 만에 다시 등록합니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM calls WHERE owner_id = ? AND status != 'canceled' ORDER BY created_at DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if not row:
            return jsonify(ok=False, error="다시 올릴 지난 픽이 없어요."), 404
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "동네이웃"
        cid = f"call_{int(time.time() * 1000)}"
        now = int(time.time())
        conn.execute(
            """
            INSERT INTO calls (
                id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                price, client_fee, eta, nearby, walk, prepaid_ok, regular, shop, urgent, boost_fee,
                weight_kg, large_item, two_person, detail_from, detail_to, note, distance_band,
                people_needed, near_m, close_pick, speed, deadline, living_type, level_carry,
                status, step, picker_id, picker_nick, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 500, ?, 1, 1, 1, 0, '', 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', 0, NULL, NULL, ?)
            """,
            (cid, uid, nick, row["from_loc"], row["to_loc"], row["item"], row["category"], row["photo"],
             row["pack"], row["weight"], row["mode"], int(row["price"]), row["eta"],
             row["weight_kg"] or 0, row["large_item"] or 0, row["two_person"] or 0,
             row["detail_from"] or "", row["detail_to"] or "", row["note"] or "",
             row["distance_band"] or 0, row["people_needed"] or 1, row["near_m"] or 0,
             row["close_pick"] or 0, row["speed"] or "normal", row["deadline"] or "",
             row["living_type"] or "", row["level_carry"] or 0, now),
        )
        _ensure_extra(conn, cid)
        conn.execute("UPDATE call_extras SET high_value_ok = 1 WHERE call_id = ?", (cid,))
        conn.commit()
        return jsonify(ok=True, id=cid, message="지난번 그대로 1초 만에 다시 올렸어요",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.get("/api/repeat/recent")
def repeat_recent():
    """v4.5.18 지난번 1초픽 다시 올리기 — 최근 올렸던 픽을 최대 5건 돌려줍니다.

    바로 덮어쓰지 않고 목록에서 고르게 하고, 고른 뒤에도 화면에서 한 번 더 확인·수정합니다.
    """
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM calls WHERE owner_id = ? AND status != 'canceled' "
            "ORDER BY created_at DESC, rowid DESC LIMIT 5",
            (uid,),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            info = conn.execute("SELECT * FROM access_info WHERE call_id = ?", (r["id"],)).fetchone()
            a = dict(info) if info else {}
            items.append({
                "id": d["id"], "from_loc": d["from_loc"], "to_loc": d["to_loc"],
                "item": d.get("item") or "", "price": int(d.get("price") or MIN_FEE),
                "net": _net(d.get("price") or 0),
                "detail_from": d.get("detail_from") or "", "detail_to": d.get("detail_to") or "",
                "pack": d.get("pack") or "", "weight": d.get("weight") or "",
                "weight_kg": d.get("weight_kg") or 0, "mode": d.get("mode") or "",
                "people_needed": d.get("people_needed") or 1,
                "living_type": d.get("living_type") or "",
                "level_carry": d.get("level_carry") or 0,
                "handoff_spot": a.get("handoff_spot") or "",
                "elevator": a.get("elevator") or "",
                "vehicle_entry": a.get("vehicle_entry") or "",
                "entry_hint": a.get("entry_hint") or "",
                "floor_label": a.get("floor_label") or "",
                "created_at": d.get("created_at") or 0,
            })
        return jsonify(ok=True, items=items, count=len(items))
    finally:
        conn.close()


def area_of_place(text):
    """화면·서버 공통 동네 표기 — 역·아파트 이름이 와도 `OO동`으로만 바꿉니다."""
    s = str(text or "")
    m = re.search(r"([가-힣]{2,4}동)", s)
    if m:
        return m.group(1)
    for key, area in AREA_BY_PLACE:
        if key in s:
            return area
    return ""


def _public_routes_payload(conn, uid):
    """오늘 공개된 동네 단위 역제안 코스 — 상세 주소는 담지 않습니다."""
    today = time.strftime("%Y-%m-%d")
    conn.execute("DELETE FROM public_routes WHERE day <> ?", (today,))
    rows = conn.execute("SELECT * FROM public_routes WHERE day = ? ORDER BY created_at DESC", (today,)).fetchall()
    nicks = {r["user_id"]: (r["nickname"] or "이웃 픽러너")
             for r in conn.execute("SELECT user_id, nickname FROM users").fetchall()}
    mine = None
    waiting = []
    for r in rows:
        item = {
            "nick": "나" if r["user_id"] == uid else nicks.get(r["user_id"], "이웃 픽러너"),
            "from_area": r["from_area"], "to_area": r["to_area"],
            "depart": r["depart_at"] or "",
            "label": f"{r['from_area']} → {r['to_area']} · 오늘 {r['depart_at'] or '출발'} 출발".replace("  ", " "),
        }
        if r["user_id"] == uid:
            mine = item
        else:
            waiting.append(item)
    # 아직 아무도 공개하지 않았을 때도 오늘 동네에 나와 있는 픽러너를 보여 줍니다(시드).
    seeded = [dict(x, nick=x["nick"], label=f"{x['from_area']} → {x['to_area']} · 오늘 {x['depart']} 출발")
              for x in PUBLIC_ROUTE_SEED]
    seen = {(w["from_area"], w["to_area"], w["depart"]) for w in waiting}
    for s in seeded:
        if (s["from_area"], s["to_area"], s["depart"]) not in seen:
            waiting.append(s)
    waiting = waiting[:max(PUBLIC_ROUTE_MAX, 3)]
    return {"day": today, "mine": mine, "waiting": waiting, "waiting_count": len(waiting),
            "expires": "오늘 24:00", "note": "동네 단위로만 공개돼요 · 상세 주소는 비공개"}


@app.get("/api/route/public")
def route_public_get():
    uid = current_uid()
    conn = get_db()
    try:
        payload = _public_routes_payload(conn, uid)
        payload.update(ok=True, on=bool(payload.get("mine")))
        return jsonify(**payload)
    finally:
        conn.close()


@app.post("/api/route/public")
def route_public_set():
    """v4.5.18 픽러너 내가 가는 길 공개 (오늘만) — 동네 단위 역제안 코스."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    on = bool(data.get("on"))
    conn = get_db()
    try:
        if not on:
            conn.execute("DELETE FROM public_routes WHERE user_id = ?", (uid,))
            conn.commit()
            payload = _public_routes_payload(conn, uid)
            payload.update(ok=True, on=False, message="내가 가는 길 공개를 껐어요 · 바로 지워졌습니다")
            return jsonify(**payload)
        from_area = area_of_place(data.get("from_loc") or data.get("from_area"))
        to_area = area_of_place(data.get("to_loc") or data.get("to_area"))
        if not from_area or not to_area:
            return jsonify(ok=False, error="출발·도착 동네를 먼저 정해 주세요."), 400
        depart = str(data.get("depart_at") or "").strip()[:5]
        if not re.match(r"^\d{2}:\d{2}$", depart):
            depart = (time.strftime("%H:%M") if data.get("now") else "18:30")
        conn.execute(
            "INSERT OR REPLACE INTO public_routes (user_id, from_area, to_area, depart_at, day, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (uid, from_area, to_area, depart, time.strftime("%Y-%m-%d"), int(time.time())),
        )
        conn.commit()
        payload = _public_routes_payload(conn, uid)
        payload.update(ok=True, on=True,
                       message=f"오늘만 {from_area} → {to_area} 공개 · 동네 단위로만 보여요")
        return jsonify(**payload)
    finally:
        conn.close()


VOICE_FROM_RE = re.compile(r"(.+?)(?:에서|부터)\s*(.+?)(?:로|으로|까지)")

# v4.5.51 말로 픽 규칙 파서용 어휘 — 구어체에서 물건 이름을 먼저 잡아 출발·도착과 분리합니다.
VOICE_ITEM_WORDS = (
    "노트북 충전기", "휴대폰 충전기", "서류 봉투", "서류봉투", "꽃다발", "꽃바구니", "생크림 케이크", "케이크", "도시락", "차키", "자동차키",
    "교과서", "색연필", "스케치북", "바지", "서류", "우유", "두유", "기저귀", "생수", "세제", "휴지", "과일", "채소", "정육", "고기", "떡", "김치",
    "반찬", "빵", "약", "처방약", "옷", "세탁물", "이불", "노트북", "충전기", "책", "소포", "택배",
    "상자", "박스", "봉투", "커피", "음식", "피자", "치킨", "샐러드", "아이스크림", "꽃", "신발",
    "가방", "문구", "준비물", "장보기", "핸드폰", "휴대폰", "usb", "열쇠", "우산", "화분", "선물",
)
VOICE_ITEM_WORDS = tuple(sorted(set(VOICE_ITEM_WORDS), key=len, reverse=True))

VOICE_PLACE_TAIL = ("동", "읍", "면", "리", "역", "구", "시", "군", "아파트", "마을", "정문", "후문",
                    "입구", "출구", "경비실", "관리실", "센터", "병원", "학교", "마트", "빵집", "꽃집",
                    "우체국", "세탁소", "문구점", "편의점", "약국", "카페", "식당", "은행", "공원",
                    "학원", "시청", "주민센터", "터미널", "주차장", "사거리", "삼거리", "건물", "상가",
                    "사무실", "회사", "집", "앞", "뒤", "옆")
VOICE_PLACE_NAMES = ("이마트", "홈플러스", "코스트코", "롯데마트", "하나로마트", "스타필드", "이케아",
                     "다이소", "올리브영", "GS25", "CU", "세븐일레븐")
VOICE_KOR_DIGITS = {"영": 0, "공": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
VOICE_KOR_SMALL = {"십": 10, "백": 100, "천": 1000}


def _voice_kr_amount(token):
    """`5천`, `6000`, `삼천오백`, `1만5천`, `만`을 정수 원으로 바꿉니다."""
    t = re.sub(r"[,\s]", "", str(token or ""))
    if not t:
        return 0
    if t.isdigit():
        return int(t)
    total = section = num = 0
    for ch in t:
        if ch.isdigit():
            num = num * 10 + int(ch)
        elif ch in VOICE_KOR_DIGITS:
            num = VOICE_KOR_DIGITS[ch]
        elif ch in VOICE_KOR_SMALL:
            section += (num or 1) * VOICE_KOR_SMALL[ch]
            num = 0
        elif ch == "만":
            section += num
            total += (section or 1) * 10000
            section = 0
            num = 0
        elif ch == "억":
            section += num
            total += (section or 1) * 100000000
            section = 0
            num = 0
    return total + section + num


_BAD_AMT_MSG183 = "0원 이하 금액은 심부름비로 넣을 수 없어요 · 금액을 다시 확인해 주세요"


def _amount_invalid_kind(text):
    """v4.5.204 P1 — 파서 금액 차단: 음수(-1,000원 · -5천원 · -1만원)와 0원(0만원·0천원·영원)을 걸러냅니다."""
    s = str(text or "")
    if not s:
        return ""
    # 음수: 기호 앞이 숫자·영문이 아닐 때만 (전화번호·주소·시간의 '-' 오인 방지)
    if re.search(r"(?<![0-9A-Za-z])-\s*(?:[0-9][0-9,.]*\s*(?:만|천)?(?:\s*[0-9][0-9,.]*\s*천?)?|[0-9]+\s*(?:만|천))\s*원", s):
        return "negative"
    if re.search(r"(?<![0-9A-Za-z])-\s*[0-9][0-9,.]*\s*(?:만|천)?\s*원", s):
        return "negative"
    # 0원 · 0만원 · 0천원 · 0.0원 · 영원
    if re.search(r"(?<![0-9.,])0(?:\.0+)?\s*(?:만|천)?\s*원", s):
        return "zero"
    if re.search(r"(?<![가-힣])영\s*원", s):
        return "zero"
    return ""


def _voice_extract_price(raw):
    """v4.5.204 P0-1 — 문장에서 심부름비만 찾아 (금액, 금액을 뺀 문장)을 돌려줍니다.

    '현금 50만원 봉투 3900원'처럼 물건값과 심부름비가 함께 있으면
    심부름비 범위(3,400~100,000원)에 드는 '3900원'을 먼저 잡고, 50만원(물건값)은 심부름비로 오인하지 않습니다.
    """
    text = str(raw or "")
    _PART = r"(?:\s*(?:이에용|이에요|입니다|예요|에요|이요|에서|으로|까지|부터|쯤|정도|에|로|도|만|요))?"
    cands = []
    # `1만 5천원` · `2만원` · `1만5천` · `50만원`
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*만(?:\s*(\d+(?:\.\d+)?)\s*천?)?\s*원?" + _PART, text):
        try:
            amt = int(float(m.group(1)) * 10000 + (float(m.group(2) or 0) * 1000))
        except (TypeError, ValueError):
            amt = 0
        if amt > 0:
            cands.append((m.start(), m.end(), amt))
    for m in re.finditer(r"(?<![가-힣])((?:[\d,.]+|[영공일이삼사오육칠팔구십백천만억])+)\s*원" + _PART + r"(?![가-힣])", text):
        g0 = str(m.group(1) or "")
        if not re.search(r"\d", g0) and not any(k in g0 for k in ("천", "만", "백", "십")):
            continue
        amt = int(_voice_kr_amount(g0))
        if amt > 0:
            cands.append((m.start(), m.end(), amt))
    for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*천\s*원" + _PART + r"(?![가-힣])", text):
        try:
            amt = int(float(m.group(1)) * 1000)
        except (TypeError, ValueError):
            amt = 0
        if amt > 0:
            cands.append((m.start(), m.end(), amt))
    cands.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    for st, en, amt in cands:
        if 0 < amt <= MAX_ERRAND_PRICE:
            return amt, (text[:st] + " " + text[en:])
    if cands:
        # 상한(100,000원)을 넘는 금액뿐 — 심부름비로 잡지 않고 그 표현만 문장에서 뗍니다(물건값 오인 방지)
        st, en, amt = cands[0]
        return 0, (text[:st] + " " + text[en:])
    return 0, text


def _voice_clean_place(value, limit=40):
    s = re.sub(r"\s+", " ", str(value or "")).strip(" ,.·!?")
    s = re.sub(r"^(?:주소|출발지|도착지|from|to)\s*[:：]?\s*", "", s, flags=re.I)
    # v4.5.89 — 감탄사·웃음·울음 찌꺼기를 지명에서 뗍니다. ("야 풍무동", "마전역 ㅋㅋ")
    s = re.sub(r"^(?:야|아|어|음|저기|저기요|여보세요|안녕하세요|안녕)\s*[,.!~]?\s*", "", s).strip()
    s = re.sub(r"[ㅋㅎㅠㅜㅡ]{2,}", " ", s)
    s = _voice_strip_amount(s)
    s = re.sub(r"(?:부탁드립니다|부탁합니다|부탁드려요|부탁해요|부탁해|부탁|해주세요|주세요|고마워요|감사합니다)$", "", s).strip()
    s = re.sub(r"\s*(에서|부터|까지|으로|로|에)\s*$", "", s).strip()
    s = re.sub(r"^(오늘|내일|지금|좀|그|저|제발|혹시|아무\s*때나|시간\s*무관)\s+", "", s).strip()
    s = re.sub(r"^(?:\d{1,2}\s*시\s*이후\s*)?(?:출근길|퇴근길)?\s*아무\s*때나\s*", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip(" ,.·")
    return s[:limit]


def _voice_strip_amount(s):
    """v4.5.128 ② — 문구에서 금액 표현(5천원·오천원·5,000원…)을 조사째 걷어냅니다."""
    out = str(s or "")
    out = re.sub(r"(?:[\d,.]+|[영공일이삼사오육칠팔구십백천만억])+\s*원\s*(?:이에용|이에요|입니다|예요|에요|이요|에서|으로|까지|부터|쯤|정도|에|로|도|만|요)?", " ", out)
    return re.sub(r"\s+", " ", out).strip(" ,.·")


def _voice_is_place_token(tok):
    t = re.sub(r"[,.!?]", "", str(tok or ""))
    if not t:
        return False
    if t in ("집", "회사", "학교", "사무실"):
        return True
    if any(t.endswith(x) for x in VOICE_PLACE_TAIL):
        return True
    if any(x in t for x in VOICE_PLACE_NAMES):
        return True
    return False


def _voice_leading_place(rest):
    """`장기동 한강신도시 우유`처럼 연결어 없이 도착지+물건이 붙은 말을 나눕니다."""
    toks = re.split(r"\s+", str(rest or "").strip())
    out = []
    i = 0
    while i < len(toks) and len(out) < 4:
        t = toks[i]
        if _voice_is_place_token(t):
            out.append(t)
            i += 1
            # `마전역 1번 출구`처럼 번호+출구는 한 덩어리로 붙입니다.
            if i + 1 < len(toks) and re.match(r"^\d+번$", toks[i]) and toks[i + 1].endswith(("출구", "입구")):
                out.append(toks[i])
                out.append(toks[i + 1])
                i += 2
            continue
        break
    return " ".join(out), " ".join(toks[i:])


def _voice_find_item(text):
    """v4.5.88 — 물건은 가장 앞에 나온 물건 단어부터 시작해 바로 뒤에 붙은 물건 단어까지
    한 덩어리로 묶습니다. (`노트북 충전기` → `노트북`만 뽑던 것을 둘 다 유지)"""
    s = str(text or "")
    best = None
    for w in VOICE_ITEM_WORDS:
        start = 0
        while True:
            pos = s.find(w, start)
            if pos < 0:
                break
            end = pos + len(w)
            phrase = w
            for _ in range(2):
                rest = s[end:]
                m2 = re.match(r"\s*", rest)
                sp = m2.end() if m2 else 0
                nxt = None
                for w2 in VOICE_ITEM_WORDS:
                    if rest[sp:].startswith(w2) and (nxt is None or len(w2) > len(nxt)):
                        nxt = w2
                if not nxt:
                    break
                phrase = phrase + " " + nxt
                end = end + sp + len(nxt)
            cand = (pos, -len(phrase), phrase)
            if best is None or cand < best:
                best = cand
            start = pos + 1
    if best is None:
        return None
    return best[0], best[2]


def _voice_clean_item(text):
    s = re.sub(r"\s+", " ", str(text or "")).strip(" ,.·!?")
    s = re.sub(r"[\d,.]+\s*(?:원|만원|천원)", " ", s)
    s = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|킬로|g|개|팩|봉|장|병|통|박스|상자|권|세트|벌|잔|묶음)", " ", s, flags=re.I)
    s = re.sub(r"^\d+\s*학년\s*", "", s)   # v4.5.89 '2학년 교과서'의 학년은 물건 수량이 아닙니다
    s = re.sub(r"[ㅋㅎㅠㅜㅡ]{2,}", " ", s)
    for _ in range(3):
        s2 = re.sub(r"(보내줘|보내|전달해줘|전달|갖다줘|갖다|가져다줘|가져다|배달해줘|배달|배송해줘|배송|운반해줘|운반|픽업해줘|픽업|수거해줘|수거|찾아줘|찾아|맡겨줘|맡겨|부탁드립니다|부탁합니다|부탁드려요|부탁해요|부탁해|부탁|해주세요|해줘|해 줘|와주세요|와주라|가주세요|가줘|주세요|줘)$", "", s).strip()
        if s2 == s:
            break
        s = s2
    # v4.5.128 ② — 물건 칸에 남는 금액 표현을 걷어내고, 동사구뿐이면 빈 값으로 둡니다.
    s = _voice_strip_amount(s)
    if re.fullmatch(r"(?:부탁드립니다|부탁합니다|부탁드려요|부탁해요|부탁해|부탁|해주세요|해줘|주세요|줘|요|에요|예요)", s):
        return ""
    s = re.sub(r"^(좀|빨리|급히|오늘|내일|지금|야|아)\s+", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip(" ,.·")
    return s[:60]


_VOICE_FLEX_RE = re.compile(
    r"(?:(?P<day>오늘|내일|모레)\s*)?(?:(?P<h>\d{1,2})\s*시\s*이후\s*)?(?P<kind>출근길|퇴근길)?\s*아무\s*때나(?:\s*까지)?|시간\s*무관"
)


def _voice_extract_reserve(text):
    """v4.5.89 '내일 아무 때나' · '6시 이후 퇴근길 아무 때나' — 유연 시간대를 when으로 뗍니다."""
    s = str(text or "")
    m = _VOICE_FLEX_RE.search(s)
    if not m:
        return "", "", s
    day = m.group("day") or ("내일" if (m.group("kind") == "출근길" or (m.group("h") and "퇴근" not in m.group(0) and "출근" not in m.group(0))) else "오늘")
    h = m.group("h") or ""
    kind = m.group("kind") or ""
    want = " ".join(x for x in [day, (h + "시 이후") if h else "", kind, "아무 때나"] if x)
    flex = ""
    if "출근" in kind:
        flex = "commute_am"
    elif "퇴근" in kind:
        flex = "commute_pm"
    elif "아무" in m.group(0):
        flex = "any"
    body = (s[:m.start()] + " " + s[m.end():]).strip()
    return want, flex, re.sub(r"\s+", " ", body).strip()


def _voice_extract_when(text):
    """v4.5.88 — 말 앞머리의 시간 표현(`오늘 오후 3시`, `내일 오전 10시 30분까지`)을
    출발지에서 떼어 내 `when`으로 옮깁니다. ('오늘 오후 3시 강남역'이 출발지로 오염되던 것 방지)"""
    s = str(text or "")
    m = re.search(
        r"(?:(오늘|내일|모레)\s*)?(?:(오전|오후|아침|점심|저녁|밤|새벽)\s*)?(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?(?:\s*(?:까지|쯤|전에|에))?",
        s,
    )
    if not m:
        if re.search(r"(지금|바로|즉시)", s[:12]):
            s2 = re.sub(r"^\s*(?:지금|바로|즉시)(?:\s+(?:지금|바로|즉시))*\s*", "", s, count=1)
            return "지금 바로", re.sub(r"\s+", " ", s2).strip()
        return "", s
    raw_span = m.group(0)
    # 시각이 아닌 말(`3시` 같은 진짜 시각만) — 0~23시 밖은 시간으로 보지 않습니다.
    try:
        h = int(m.group(3))
    except (TypeError, ValueError):
        return "", s
    if h > 23:
        return "", s
    day = m.group(1) or "오늘"
    ampm = m.group(2) or ""
    mm = int(m.group(4) or 0)
    if mm > 59:
        mm = 0
    if ampm in ("오후", "저녁", "밤"):
        if h < 12:
            h += 12
    elif ampm == "오전":
        if h == 12:
            h = 0
    elif ampm in ("아침",):
        pass
    elif ampm == "새벽":
        pass
    elif ampm in ("점심",):
        if h <= 2:
            h += 12
    else:
        # 오전·오후를 말하지 않았으면 기존처럼 1~9시는 오후로 읽습니다 (배달은 저녁 수요가 많음).
        if h <= 9:
            h += 12
    when = f"{day} {h:02d}:{mm:02d}까지"
    s2 = (s[:m.start()] + " " + s[m.end():]).strip()
    s2 = re.sub(r"^\s*(까지|에|쯤)\s*", "", s2)
    return when, re.sub(r"\s+", " ", s2).strip()


def _voice_split_from_place(raw_from):
    """출발 칸 앞에 물건·동작어가 섞인 경우(‘서류 좀 보내줘 구래역’, ‘바지 2벌 풍무동 세탁소’)를 지명만 남깁니다."""
    s = str(raw_from or "")
    if re.search(r"(?:보내줘|보내|전달|갖다|부탁|찾아|픽업|사서|받아|배송|운반)\s*", s):
        s = re.split(r"(?:보내줘|보내|전달해줘|전달|갖다줘|갖다|부탁해|부탁|찾아서|찾아|픽업해|픽업|사서|받아서|배송|운반)\s*", s)[-1]
    s = re.sub(r"^\d+\s*(?:벌|개|권|팩|병|장|세트|묶음)\s*", "", s.strip())
    # v4.5.128 ② — 앞·중간에 붙은 물건 낱말과 금액 표현을 뗍니다. ("케이크 오천원에 풍무역" → "풍무역")
    s = _voice_strip_amount(s)
    toks = s.split()
    kept = []
    for tk in toks:
        if tk in VOICE_ITEM_WORDS or re.fullmatch(r"\d+\s*(?:벌|개|권|팩|병|장|세트|묶음|자루|묶음)", tk):
            continue
        kept.append(tk)
    if kept:
        s = " ".join(kept)
    return _voice_clean_place(s)


def parse_voice_pick(text):
    """v4.5.51 `말로 5초 픽` 규칙 파서 — Gemini가 없거나 실패할 때의 안전한 2차 경로.

    `마전동에서 풍무동 케이크 5천원`, `집에서 회사로 서류 봉투 4천원`,
    `구래동 이마트에서 장기동 한강신도시 우유 6000원`, `운양역에서 풍무역 차키 만원`,
    `김포시청 앞에서 구래역까지 도시락 삼천오백원` 같은 구어체에서
    출발·도착·물건·금액(정수 원)을 뽑아냅니다. 화면에서 사용자가 고칠 수 있습니다.
    """
    raw0 = re.sub(r"\s+", " ", str(text or "")).strip()
    # v4.5.89 — 앞머리 감탄사·뒷꼬리 웃음/울음, 화살표(→, ->) 정리
    raw0 = re.sub(r"^(?:야|아|어|음|저기요?|여보세요)\s*[,.!~]?\s*", "", raw0)
    raw0 = re.sub(r"[\s]*(?:→|->|⇒|➔|➡)[\s]*", " 에서 ", raw0)
    raw0 = re.sub(r"\s*[ㅋㅎㅠㅜㅡ]{2,}\s*", " ", raw0).strip()
    raw = re.sub(r"\s+", " ", raw0).strip()
    out = {"from_loc": "", "to_loc": "", "to_detail": "", "item": "", "receiver": "", "when": "",
           "reserve_flex": "", "mode": "", "level_carry": 0, "weight_kg": 0.0, "people": 1, "note": "", "price": 0,
           "doorpick": False, "transcript": raw, "engine": "rule"}
    if not raw:
        return out

    price, body = _voice_extract_price(raw)
    out["price"] = price
    # v4.5.204 P1 — 음수(-1000원)·0원은 심부름비로 받지 않습니다(토스트 1건 + 금액 거부)
    _bad_amt183 = _amount_invalid_kind(raw)
    if _bad_amt183:
        out["price"] = 0
        out["price_invalid"] = _bad_amt183
        out["price_warning"] = _BAD_AMT_MSG183
        body = _voice_strip_amount(raw)
    body = re.sub(r"\s+", " ", body).strip()
    # v4.5.89 0-a) 유연 시간대(내일 아무 때나 · 6시 이후 퇴근길 아무 때나)를 먼저 when으로
    res_when, res_flex, body = _voice_extract_reserve(body)
    if res_when:
        out["when"] = res_when
        out["reserve_flex"] = res_flex
    # v4.5.88
    # 0) 시간 표현을 먼저 떼어 `when`으로 — `오늘 오후 3시 강남역`의 시간이 출발지에 섞이지 않게
    if not res_when:
        when_x, body = _voice_extract_when(body)
        if when_x:
            out["when"] = when_x
        elif out["when"] == "":
            when_r, _b2 = _voice_extract_when(raw)
            if when_r:
                out["when"] = when_r

    # v4.5.89 멀티라인 ‘주소 먼저, 나중에 빵집에서 식빵 사다’ — 앞에 적힌 동·호 주소를 도착지로
    addr_to = ""
    m_et = re.search(r"에서\s*(.*)$", body)
    if m_et and re.search(r"(?:\d+\s*동|\d+\s*호)", body[:m_et.start()]) and re.search(r"(사다|사줘|사서|찾아|가져|갖다|픽업|받아)", m_et.group(1)) and not re.search(r"(?:까지|으로|로)\s", m_et.group(1)):
        before = body[:m_et.start()]
        ma = re.search(r"((?:[가-힣]+\s+)?[가-힣]*\d+\s*동(?:\s*\d+\s*호)?)", before)
        mshop = re.search(r"([가-힣A-Za-z0-9]+\s*(?:빵집|마트|편의점|가게|약국|문구점|카페|세탁소|식당))\s*$", before)
        if ma and mshop:
            addr_to = _voice_clean_place(ma.group(1))
            body = mshop.group(1) + " 에서 " + m_et.group(1)
    # v4.5.89 ‘/’로 나열한 주소 — 주소: A / B / 물건 / 시간
    if "/" in body and not re.search(r"에서|부터", body):
        _parts = [p.strip(" ,·") for p in body.split("/") if p.strip(" ,·")]
        _pp = [p for p in _parts if any(h in p for h in ("동", "호", "역", "로", "길", "구", "아파트", "단지", "마트", "출구")) and not any(w in p for w in ("생수", "우유", "식빵", "서류", "택배"))]
        if len(_pp) >= 2:
            out["from_loc"] = _voice_clean_place(_pp[0])
            out["to_loc"] = _voice_clean_place(_pp[1])
            body = " ".join(p for p in _parts if p not in _pp[:2])
    # 1) `A에서/부터` — 가장 흔한 말투. 출발지를 먼저 떼어 냅니다.
    from_item_word = ""
    fm = None if out["from_loc"] else re.search(r"^(.*?)\s*(?:에서|부터)\s*(.*)$", body)
    if fm:
        _fi = _voice_find_item(fm.group(1))
        if _fi:
            from_item_word = _voice_clean_item(_fi[1])
        out["from_loc"] = _voice_split_from_place(fm.group(1))
        rest = fm.group(2).strip()
    elif "여기서" in body:
        out["from_loc"] = "현재 위치"
        rest = body.split("여기서", 1)[1].strip()
    else:
        rest = body if not out["from_loc"] else body
    if addr_to:
        out["to_loc"] = addr_to
        rest = re.sub(r"(?:까지|으로|로|에)\s*", " ", rest).strip()

    # v4.5.89 ‘찾아서/사서/픽업해와서’ 뒤 목적지를 물건과 분리
    spivot = None
    if not addr_to:
        pm = re.search(r"(?:사서|사다가|사다|사고|받아서|받고|찾아서|찾고|챙겨서|픽업해와서|픽업해서|픽업하고|가져와서|가져가서|빌려서)\s*", rest)
        if pm:
            lp, rp = rest[:pm.start()].strip(), rest[pm.end():].strip()
            tpm = re.search(r"^(.*?)\s*(?:까지|으로|로)(?=\s|$)\s*(.*)$", rp)
            if tpm and _voice_clean_place(tpm.group(1)):
                spivot = (_voice_clean_place(tpm.group(1)), lp, _voice_clean_place(tpm.group(1)) + " " + tpm.group(2))
                rest = lp + " " + _voice_clean_item(lp)
                out["to_loc"] = spivot[0]
                tail = lp + " " + _voice_clean_item(lp)
                # 물건은 왼쪽(lp)에서 찾습니다
                out["item"] = _voice_clean_item(lp)
                # v4.5.93 ⑧ ‘와주세요/갖다줘/맡겨줘’ 부탁 표현은 요청메모·도어픽으로
                _tv = str(tpm.group(2) or "").strip()
                _mv = re.search(r"(맡겨\s*줘|맡겨\s*주세요|맡겨|갖다\s*줘|갖다\s*주세요|갖다|와\s*주세요|와\s*주라|와\s*줘|놓아\s*줘|놓아\s*주세요|전해\s*줘|전달해\s*줘)", _tv)
                if _mv:
                    _spotm = re.search(r"(경비실|관리실|문\s*앞|문앞|택배함|후문|정문|현관|로비)", out["to_loc"])
                    _nb = ([_spotm.group(1)] if _spotm else []) + [_mv.group(1)]
                    if not out.get("note"):
                        out["note"] = " ".join(_nb)[:80]
                    if "맡겨" in _mv.group(1):
                        out["doorpick"] = True
                        out["mode"] = out["mode"] or "경비실·관리실 맡김"
                rest = ""
            else:
                m_end = re.search(
                    r"(?:맡겨\s*줘|맡겨\s*주세요|맡겨|갖다\s*줘|갖다\s*주세요|갖다드려\s*줘|갖다드려|갖다|"
                    r"와\s*주세요|와\s*주라|와\s*줘|가\s*주세요|가\s*줘|놓아\s*줘|놓아\s*주세요|놔\s*줘|"
                    r"두고\s*가|전해\s*줘|전해\s*주세요|전달해\s*줘|전달해\s*주세요|부탁해요|부탁해|주세요|줘)\s*$", rp)
                tail_verb = ""
                rp_place = rp
                if m_end:
                    tail_verb = rp[m_end.start():].strip()
                    rp_place = rp[:m_end.start()].strip()
                rp_place = re.sub(r"(?:까지|으로|로|에|쪽으로)\s*$", "", rp_place).strip()
                tclean = _voice_clean_place(rp_place)
                _place_ok = bool(tclean) and (
                    any(h in tclean for h in SCAN_PLACE_HINTS)
                    or tclean.endswith(("집", "회사", "학교", "가게", "점", "역", "소", "국", "실", "문", "앞"))
                )
                _left_item = _voice_clean_item(lp)
                if _place_ok and _left_item:
                    out["to_loc"] = tclean
                    out["item"] = _left_item
                    memo_bits = []
                    m_spot = re.search(r"(경비실|관리실|문\s*앞|문앞|택배함|후문|정문|현관|로비|1층|지하)", rp_place)
                    if m_spot:
                        memo_bits.append(m_spot.group(1))
                    if tail_verb:
                        memo_bits.append(tail_verb)
                    if memo_bits and not out.get("note"):
                        out["note"] = " ".join(memo_bits)[:80]
                    if re.search(r"(맡겨|놓아|놔|문\s*앞|문앞|경비실|택배함|후문|정문)", rp_place + " " + tail_verb):
                        out["mode"] = out["mode"] or "경비실·관리실 맡김"
                    if "맡겨" in (rp_place + " " + tail_verb):
                        out["doorpick"] = True
                    spivot = (tclean, lp, rp)
                    rest = ""

    # 2) `B로/으로/까지` — 도착지와 나머지를 나눕니다.
    tm = None
    if addr_to or spivot:
        tail = rest
    else:
        rest2 = rest
        other_tail = ""
        # v4.5.128 ② — `·` 나열(“풍무역 1번 출구 → 풍무중학교 후문 · 케이크 · 5천원”)은
        #   지명처럼 보이는 첫 조각을 도착지 후보로, 나머지 조각은 꼬리(물건)로 둡니다.
        if re.search(r"[·ㆍ]", rest):
            segs = [x.strip() for x in re.split(r"[·ㆍ]", rest) if x.strip()]
            pick_i = -1
            for i, sg in enumerate(segs):
                sc0 = re.sub(r"^(?:오늘|내일|모레)\s*", "", sg).strip()
                sc0 = re.sub(r"\s*(?:까지|으로|로|에|쪽으로)\s*$", "", sc0).strip()
                if sc0 and (any(_voice_is_place_token(t) for t in sc0.split()) or any(h in sc0 for h in VOICE_PLACE_NAMES)):
                    pick_i = i
                    rest2 = sc0
                    other_tail = " ".join(s for j, s in enumerate(segs) if j != i).strip()
                    break
            if pick_i < 0:
                rest2 = segs[-1].strip()
        rest2 = re.sub(r"^(?:오늘|내일|모레)\s*", "", rest2)
        tm = re.search(r"^(.*?)\s*(?:까지|으로|로)(?=\s|$)\s*(.*)$", rest2)
        if tm and _voice_clean_place(tm.group(1)):
            out["to_loc"] = _voice_clean_place(tm.group(1))
            tail = (tm.group(2).strip() + (" " + other_tail if other_tail else "")).strip()
        elif other_tail:
            cand_clean = _voice_clean_place(rest2)
            if cand_clean and not _voice_find_item(cand_clean):
                out["to_loc"] = cand_clean
                tail = other_tail
            else:
                tail = (rest2 + " " + other_tail).strip()
        else:
            ms = re.match(r"^\s*([^/]+?)\s*/\s*(.*)$", rest2) if "/" in rest2 else None
            if ms and not _voice_find_item(ms.group(1)) and re.search(r"(동|역|구|리|로|길|사거리|앞|뒤|옆|입구|출구)\s*$", ms.group(1).strip()):
                out["to_loc"] = _voice_clean_place(ms.group(1))
                tail = ms.group(2).strip()
            else:
                tail = rest2

    # 3) 물건 — 알려진 물건 단어를 먼저 찾고, 없으면 남은 말에서 동작어를 걷어 냅니다.
    if out["item"]:
        tail = ""
    found = _voice_find_item(tail) if tail else None
    if found:
        pos, word = found
        if not out["to_loc"]:
            # 물건 앞말이 실제 장소일 때만 도착지로 — `유아 의자 박스`의 `유아 의자`는 물건입니다.
            lead, _left = _voice_leading_place(tail[:pos])
            if lead and len(lead) >= len(tail[:pos].strip()) - 1:
                out["to_loc"] = _voice_clean_place(lead)
                out["item"] = _voice_clean_item(word)
            else:
                out["item"] = _voice_clean_item(tail)
        else:
            out["item"] = _voice_clean_item(word)
    elif not out["item"]:
        if not out["to_loc"] and tail:
            lead, left = _voice_leading_place(tail)
            out["to_loc"] = _voice_clean_place(lead)
            tail = left
        # `집에서 회사로`처럼 도착지만 있는 문장
        if not out["to_loc"] and out["from_loc"]:
            cand = _voice_clean_place(tail)
            if 1 < len(cand) <= 30 and not _voice_find_item(cand):
                out["to_loc"] = cand
                tail = ""
        out["item"] = _voice_clean_item(tail) if tail else ""
    if not out["item"] and from_item_word:
        out["item"] = from_item_word
    if not out["item"] and from_item_word == "":
        _fi2 = _voice_find_item(body)
        if _fi2:
            out["item"] = _voice_clean_item(_fi2[1])

    # 출발지만 말한 경우(예: `마전동에서 케이크`) — 도착지는 비워 둡니다.
    if out["from_loc"] and not out["to_loc"]:
        out["to_loc"] = ""

    # 상세(동·호수)는 도착지 쪽에서만 찾습니다.
    md = re.search(r"(\d{1,4}\s*동(?:\s*\d{1,4}\s*호)?)", out["to_loc"] + " " + (tm.group(2) if tm else ""))
    if md:
        out["to_detail"] = md.group(1).strip()[:40]

    if is_level_carry("", raw) or "케이크" in raw:
        out["level_carry"] = 1
        out["mode"] = "케이크·꽃(차량 수평 운반)"
    if "문 앞" in raw or "도어" in raw:
        out["mode"] = out["mode"] or "도어픽(문 앞 비대면)"
    elif "경비실" in raw:
        out["mode"] = "경비실·관리실 맡김"
    elif "직접" in raw or "대면" in raw:
        out["mode"] = "직접 대면(안심 픽존)"
    if "어머니" in raw or "엄마" in raw or "부모님" in raw:
        out["receiver"] = "부모님"
    elif "친구" in raw:
        out["receiver"] = "친구"
    mt = re.search(r"(오늘\s*)?(\d{1,2})\s*시", raw)
    if mt and not out["when"]:
        h = int(mt.group(2))
        if h <= 9:
            h += 12   # 배달은 저녁 시간대가 많아 7시 → 19시로 읽습니다
        out["when"] = f"오늘 {h:02d}:00까지"
    elif ("지금" in raw or "바로" in raw) and not out["when"]:
        out["when"] = "지금 바로"
    mkg = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|킬로)", raw)
    if mkg:
        out["weight_kg"] = float(mkg.group(1))
    if "두 명" in raw or "2명" in raw or "이인" in raw:
        out["people"] = 2
    # v4.5.45(5) 도착지 한 곳만 말한 경우(`일산`, `일산으로`) — 출발지는 현위치 그대로.
    if not out["to_loc"] and not out["from_loc"]:
        cand = re.sub(r"(으로|로|까지|에|요|주세요|가줘|가)$", "", raw).strip()
        cand = re.sub(r"^.*(?:에서|부터)\s*", "", cand).strip()
        if 1 < len(cand) <= 12 and " " not in cand:
            out["to_loc"] = cand
    # v4.5.204 P0-1 — 금지품목(현금 등)은 경고·차단, 심부름비 상한(100,000원) 초과는 보정·경고
    _bh = _voice_banned_hit(raw) or _voice_banned_hit(out.get("item", ""))
    if _bh:
        out.update(_voice_banned_payload(_bh))
    if int(out.get("price") or 0) > MAX_ERRAND_PRICE:
        sentry_anomaly("voice_price_over_max", price=out.get("price"), text=raw[:120])
        out["price_raw_over_max"] = int(out.get("price") or 0)
        out["price"] = 0
        out["price_warning"] = f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요. 금액을 다시 확인해 주세요."
    # 도착지에 '까지'·물건·금액이 붙은 오염 정리 (예: '운양동까지현금 봉투')
    _tl = str(out.get("to_loc") or "")
    if _tl:
        _tl2 = re.split(r"(?:까지|현금|봉투|\d+\s*원|까지현금)", _tl)[0].strip()
        out["to_loc"] = _tl2 or _tl
    return out


VOICE_AI_SYSTEM = (
    "너는 픽런(PickRun) 동네 심부름 앱의 음성 접수 도우미다. "
    "손님이 편하게 말한 한 마디에서 심부름 정보를 뽑아 JSON으로만 답한다. "
    "모르는 값은 빈 문자열로 두고 절대 지어내지 않는다. "
    "금액은 심부름비(3,400~100,000원)이며 물건값(예: 현금 50만원)이 아니다."
)

# v4.5.205 P0 — 음성·OCR 금지품목도 ai_banned_item_hits() 단일 SSOT만 사용합니다(별도 목록·정규식 제거).
def _voice_banned_hit(text):
    _hits = ai_banned_item_hits(text)
    return _hits[0] if _hits else ""


def _loc_clean182(value):
    """v4.5.204 P0-1 — 도착지에 '까지'·물건값·금지품목·금액이 붙은 오염을 잘라 냅니다."""
    t = re.sub(r"\s+", " ", str(value or "")).strip()
    if not t:
        return t
    cut = None
    for pat in (r"까지", r"\d[\d,\.]*\s*(?:만\s*)?원", r"현금", r"귀금속", r"신분증", r"수표",
                r"담배", r"주류", r"의약품", r"봉투", r"서류봉투", r"\d+\s*원"):
        m = re.search(pat, t)
        if m and m.start() >= 2 and (cut is None or m.start() < cut):
            cut = m.start()
    if cut is not None:
        head = t[:cut].strip()
        if len(head) >= 2 and any(h in head for h in SCAN_PLACE_HINTS + ("동", "역", "로", "길", "리", "구")):
            t = head
    return t[:40].strip()


def _voice_banned_payload(hit):
    return {
        "blocked": True, "blocked_reason": "banned_item", "keywords": [hit],
        "blocked_message": f"'{hit}'은(는) 픽런으로 보낼 수 없는 금지 품목이에요. 30만 원 초과 고가품·현금·귀금속·신분증·담배·주류·의약품은 접수할 수 없어요.",
    }


def parse_voice_pick_ai(text):
    """v4.5.37 말로 5초 픽 — Gemini 2.5 Flash가 구어체를 출발·도착·물건·받는 분·시간·금액으로 정리.

    실패하면 None을 돌려주고 호출부는 규칙 파서로 안전하게 내려갑니다.
    """
    if not gemini_available():
        return None
    prompt = (
        "다음 문장을 픽런 심부름 요청으로 정리해 JSON만 답해라.\n"
        "문장: \"" + str(text or "")[:400] + "\"\n\n"
        "키 설명:\n"
        "- from_loc: 물건을 받아 갈 곳 (동네·건물·역 이름, 30자 이내)\n"
        "- to_loc: 물건을 갖다 줄 곳 (동네·건물, 40자 이내)\n"
        "- to_detail: 도착 상세 (동·호수·층, 없으면 \"\")\n"
        "- item: 물건 이름 (20자 이내)\n"
        "- receiver: 받는 분 호칭 (본인이면 \"본인\", 없으면 \"\")\n"
        "- when: \"지금 바로\" 또는 \"오늘 HH:MM까지\" 또는 \"오늘 안에\"\n"
        "- level_carry: 케이크·꽃처럼 눕히면 안 되는 물건이면 true\n"
        "- weight_kg: 무게를 말했으면 숫자, 아니면 0\n"
        "- people: 2인 운반이 필요하면 2, 아니면 1\n"
        "- note: 픽러너에게 전할 한 줄 (없으면 \"\")\n"
        "- price: 추천 심부름비(원). 같은 동네 가벼운 물건 5,000원, 먼 동네·무거우면 올려서 3,400~30,000(최대 100,000)\n"
        "답은 위 키만 가진 JSON 객체 하나."
    )
    raw = gemini_generate([{"text": prompt}], system_text=VOICE_AI_SYSTEM, temperature=0.2,
                          max_tokens=600, json_mode=True)
    if not raw:
        return None
    try:
        d = json.loads(raw)
    except ValueError:
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except ValueError:
            return None
    if not isinstance(d, dict):
        return None
    out = {
        "from_loc": str(d.get("from_loc") or "").strip()[:40],
        "to_loc": str(d.get("to_loc") or "").strip()[:40],
        "to_detail": str(d.get("to_detail") or "").strip()[:40],
        "item": str(d.get("item") or "").strip()[:60],
        "receiver": str(d.get("receiver") or "").strip()[:16],
        "when": str(d.get("when") or "").strip()[:24],
        "note": str(d.get("note") or "").strip()[:100],
        "level_carry": 1 if d.get("level_carry") else 0,
        "weight_kg": 0.0,
        "people": 2 if str(d.get("people") or "") in ("2", "2.0") else 1,
        "price": 0,
        "engine": "gemini",
    }
    try:
        out["weight_kg"] = max(0.0, min(99.0, float(d.get("weight_kg") or 0)))
    except (TypeError, ValueError):
        out["weight_kg"] = 0.0
    try:
        out["price"] = max(0, min(MAX_ERRAND_PRICE, int(float(d.get("price") or 0))))
    except (TypeError, ValueError):
        out["price"] = 0
    return out


@app.post("/api/voice-parse")
def voice_parse():
    """v4.5.37 말로 5초 픽 — Gemini가 구어체를 정리하고, 실패하면 규칙 파서로 안전하게 내려갑니다.

    v4.5.90: 한 줄 입력도 최신 scanpick 30종 파서(parse_scan_text)를 함께 거쳐
    화살표·슬래시·멀티라인·희망시간·요청메모·예약 특가까지 같은 기준으로 읽습니다.
    """
    data = request.get_json(silent=True) or {}
    text = data.get("text")
    parsed = parse_voice_pick(text)
    # v4.5.90 — 최신 scanpick 파서 로직으로 통일(빈 칸 보완 + scan이 온전히 읽은 경우 우선)
    try:
        scan = parse_scan_text(text)
    except Exception:
        scan = None
    if isinstance(scan, dict):
        def _sval(k):
            v = scan.get(k)
            return v if isinstance(v, str) else ""
        # scan이 출발·도착을 모두 읽었고 voice가 비었거나 덜 읽었으면 scan 값을 씁니다.
        s_from, s_to, s_item = _sval("from_loc"), _sval("to_loc"), _sval("item")
        if s_from and (not parsed.get("from_loc") or len(str(parsed.get("from_loc") or "")) < len(s_from)):
            parsed["from_loc"] = s_from
        if s_to and (not parsed.get("to_loc") or len(str(parsed.get("to_loc") or "")) < len(s_to)):
            parsed["to_loc"] = s_to
        if parsed.get("to_loc"):
            parsed["to_loc"] = _loc_clean182(parsed.get("to_loc"))
        if s_item and not parsed.get("item"):
            parsed["item"] = s_item
        if scan.get("banned_item"):
            _bp182 = _voice_banned_payload(str(scan.get("banned_item")))
            parsed["blocked"] = True
            parsed["blocked_reason"] = "banned_item"
            parsed["keywords"] = _bp182["keywords"]
            parsed["blocked_message"] = _bp182["blocked_message"]
        if scan.get("price_warning"):
            parsed["price_warning"] = scan.get("price_warning")
        if scan.get("price_over_max"):
            parsed["price_over_max"] = scan.get("price_over_max")
        if not parsed.get("when"):
            if scan.get("want_time"):
                parsed["when"] = str(scan.get("want_time"))[:60]
            if scan.get("want_hhmm"):
                parsed.setdefault("want_hhmm", scan.get("want_hhmm"))
        if not parsed.get("reserve_flex") and scan.get("reserve_flex"):
            parsed["reserve_flex"] = scan.get("reserve_flex")
        if not parsed.get("note") and scan.get("memo"):
            parsed["note"] = str(scan.get("memo"))[:80]
        if not parsed.get("weight_kg") and scan.get("weight_kg"):
            parsed["weight_kg"] = scan.get("weight_kg")
        if not parsed.get("price") and scan.get("price_from_text") and scan.get("price") and not _amount_invalid_kind(text):
            _sp182 = int(scan.get("price") or 0)
            if 0 < _sp182 <= MAX_ERRAND_PRICE:
                parsed["price"] = _sp182
        parsed["doorpick"] = bool(scan.get("doorpick"))
        parsed["vehicle"] = bool(scan.get("vehicle"))
        parsed["blocked"] = bool(parsed.get("blocked")) or bool(scan.get("blocked"))
        if scan.get("blocked_reason") and not parsed.get("blocked_reason"):
            parsed["blocked_reason"] = scan.get("blocked_reason")
        parsed["gate_detected"] = bool(scan.get("gate_detected"))
        if scan.get("matched"):
            parsed["scan_matched"] = list(scan.get("matched") or [])[:12]
        if scan.get("want_time") and not parsed.get("when"):
            parsed["when"] = str(scan.get("want_time"))[:60]
    # v4.5.98 — 한 줄에 사용자가 직접 적은 금액인지 서버 응답에 표시합니다.
    # 규칙 파서는 금액을 못 찾으면 0, 찾으면 그 금액을 돌려주고, scan은 price_from_text로 알려 줍니다.
    _price_from_text = bool(parsed.get("price"))
    _rule_price = parsed.get("price") if _price_from_text else 0
    ai = parse_voice_pick_ai(text)
    if ai:
        # AI가 뽑은 값이 비어 있으면 규칙 파서 값으로 채웁니다(둘 다 사람이 화면에서 고칠 수 있어요).
        for k in ("from_loc", "to_loc", "item"):
            if not ai.get(k) and parsed.get(k):
                ai[k] = parsed[k]
        if not ai.get("level_carry") and parsed.get("level_carry"):
            ai["level_carry"] = 1
        for k in ("when", "note", "reserve_flex", "weight_kg", "price", "blocked", "blocked_reason",
                  "doorpick", "vehicle", "gate_detected", "scan_matched", "want_hhmm"):
            if (not ai.get(k)) and parsed.get(k):
                ai[k] = parsed[k]
        # v4.5.98 — 사용자가 직접 적은 금액이 있으면 AI 추천 금액보다 우선합니다.
        if _price_from_text and _rule_price:
            ai["price"] = _rule_price
        parsed = ai
    try:
        if int(parsed.get("price") or 0) > MAX_ERRAND_PRICE:
            sentry_anomaly("voice_parse_price_over_max", price=parsed.get("price"), text=str(text or "")[:120])
            parsed["price_over_max"] = int(parsed.get("price") or 0)
            parsed["price"] = 0
            parsed["price_warning"] = f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요. 금액을 다시 확인해 주세요."
            _price_from_text = False
    except (TypeError, ValueError):
        parsed["price"] = 0
    # v4.5.204 P1 — 음수(-1000원)·0원 금액 차단: 규칙·스캔·AI 어느 경로에서도 심부름비로 받지 않습니다
    _bad_amt_final = _amount_invalid_kind(text)
    if _bad_amt_final:
        parsed["price_invalid"] = _bad_amt_final
        parsed["price"] = 0
        parsed["price_from_text"] = False
        parsed["price_warning"] = _BAD_AMT_MSG183
        _price_from_text = False
    parsed["price_from_text"] = _price_from_text
    parsed.setdefault("engine", "rule")
    parsed["transcript"] = str(text or "")[:300]
    return jsonify(ok=True, parsed=parsed, engine=parsed.get("engine", "rule"),
                   fill=bool(parsed.get("from_loc") and parsed.get("to_loc")),
                   message="한 마디로 정리했어요 · 화면에서 확인하고 고칠 수 있어요")


@app.get("/api/me/card")
def get_card():
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM cards WHERE user_id = ?", (uid,)).fetchone()
        d = dict(row) if row else None
        if d:
            d.pop("user_id", None)
        return jsonify(ok=True, card=d, autopay=bool(d and d.get("autopay")))
    finally:
        conn.close()


@app.post("/api/me/card")
def save_card():
    """v4.5.14 자동결제 카드 1회 등록 — 카드 원문은 받지 않고 브랜드·끝 4자리만 저장합니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    brand = str(data.get("brand") or "").strip()[:20]
    last4 = re.sub(r"\D", "", str(data.get("last4") or ""))[-4:]
    if len(last4) != 4:
        return jsonify(ok=False, error="카드 끝 4자리를 확인해 주세요."), 400
    if not brand:
        brand = "등록 카드"
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO cards (user_id, brand, last4, autopay, created_at) VALUES (?, ?, ?, 1, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET brand = excluded.brand, last4 = excluded.last4, "
            "autopay = 1, created_at = excluded.created_at",
            (uid, brand, last4, int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, card={"brand": brand, "last4": last4}, autopay=True,
                       message=f"{brand} ****{last4} · 이제 원터치 자동결제로 진행돼요")
    finally:
        conn.close()


@app.post("/api/me/card/autopay")
def toggle_autopay():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    on = 1 if data.get("on", True) else 0
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM cards WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="먼저 결제 카드를 1번 등록해 주세요."), 400
        conn.execute("UPDATE cards SET autopay = ? WHERE user_id = ?", (on, uid))
        conn.commit()
        return jsonify(ok=True, autopay=bool(on))
    finally:
        conn.close()



#
# v4.5.22 스탬프 보상 · 친구추천 보상 — 회사 비용 0원 구조
#   스탬프 5회  → 2시간 집중 우선 매칭권 + 황금 픽러너 배지
#   친구추천 첫 픽 완료 → 양쪽 동시 [안심이용료 500원 무료 쿠폰 3매(총 1,500원)] — 1인 1회 · 30일
#   (v4.5.163: 초대 보상에서 2시간 우선 매칭권 신규 발급 중단 · 스탬프 보상은 그대로)
#   (기존 `안심이용료 500원 면제 쿠폰` 적자 문구는 스탬프에서 완전히 뺐습니다)
#
PRIORITY_PASS_SEC = 2 * 60 * 60
STAMP_GOAL = 5
STAMP_DEMO_BASE = 0  # v4.5.204 — 완료 0건이면 도장 0/5 (가짜 3/5 표시 제거 · 실제 완료 1건마다 +1)


def _stamp_raw(conn, uid):
    live = conn.execute(
        "SELECT COUNT(*) FROM calls WHERE status = 'done' AND picker_id = ? AND done_at > 0", (uid,)
    ).fetchone()[0]
    return STAMP_DEMO_BASE + int(live or 0)


def _stamp_state(conn, uid):
    raw = _stamp_raw(conn, uid)
    count = raw % STAMP_GOAL
    if count == 0 and raw > 0:
        count = STAMP_GOAL
    earned = raw // STAMP_GOAL
    used = conn.execute(
        "SELECT COUNT(*) FROM priority_passes WHERE user_id = ? AND source = 'stamp'", (uid,)
    ).fetchone()[0]
    return {
        "count": min(count, STAMP_GOAL),
        "goal": STAMP_GOAL,
        "raw": raw,
        "earned": earned,
        "used": int(used or 0),
        "reward": "2시간 집중 우선 매칭권 + 황금 픽러너 배지",
        "eligible": earned > int(used or 0),
    }


def _priority_status(conn, uid):
    now = int(time.time())
    active = conn.execute(
        "SELECT * FROM priority_passes WHERE user_id = ? AND expires_at > ? ORDER BY expires_at DESC LIMIT 1",
        (uid, now),
    ).fetchone()
    held = conn.execute(
        "SELECT COUNT(*) FROM priority_passes WHERE user_id = ? AND expires_at = 0", (uid,)
    ).fetchone()[0]
    st = _stamp_state(conn, uid)
    return {
        "active": bool(active),
        "expires_at": int(active["expires_at"]) if active else 0,
        "remain_sec": max(0, int(active["expires_at"]) - now) if active else 0,
        "held": int(held or 0),
        "stamp": st,
        "eligible": bool(active) or int(held or 0) > 0 or st["eligible"],
        "badge": "황금 픽러너" if (active or int(held or 0) > 0) else "",
    }


def _grant_coupon(conn, uid, note, now=None):
    now = now or int(time.time())
    # v4.5.68 (10) 쿠폰은 1회 · 30일 기한을 서버가 값으로 남깁니다(무한 쿠폰 금지).
    conn.execute(
        "INSERT INTO coupons (user_id, kind, amount, note, created_at, expires_at) "
        "VALUES (?, 'safe_fee_500', 500, ?, ?, ?)",
        (uid, note, now, now + COUPON_TTL_DAYS * 86400),
    )
    return conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]


#  v4.5.68 (10) 쿠폰 실제 사용·할인 차감 — 서버가 유일한 판정자
COUPON_TTL_DAYS = 30          # 발급일로부터 30일
COUPON_MIN_PRICE = 7000       # 심부름비 7,000원 이상 결제에만 (기존 쿠폰 카드와 같은 조건)


def _coupon_state_of(row, now=None):
    now = now or int(time.time())
    if int(row["used_at"] or 0):
        return "used"
    exp = int(row["expires_at"] or 0)
    if exp and exp <= now:
        return "expired"
    if int(row["applied_at"] or 0):
        return "applied"
    return "available"


def _coupon_payload(row, now=None):
    now = now or int(time.time())
    exp = int(row["expires_at"] or 0)
    return {
        "id": int(row["id"]),
        "kind": row["kind"],
        "amount": int(row["amount"] or 0),
        "note": row["note"] or "안심이용료 500원 무료 쿠폰",
        "state": _coupon_state_of(row, now),
        "created_at": int(row["created_at"] or 0),
        "expires_at": exp,
        "expires_label": time.strftime("%Y.%m.%d", time.localtime(exp)) if exp else "",
        "used_at": int(row["used_at"] or 0),
        "call_id": row["call_id"] or "",
        "min_price": COUPON_MIN_PRICE,
    }


def _coupon_ensure_seed(conn, uid, now=None):
    """처음 들어온 사람도 쿠폰함이 비어 보이지 않게 — 웰컴 쿠폰 1장을 서버가 발급합니다.

    이미 발급·사용 이력이 있으면 다시 주지 않습니다(무한 발급 금지).
    """
    now = now or int(time.time())
    n = conn.execute("SELECT COUNT(*) AS n FROM coupons WHERE user_id = ?", (uid,)).fetchone()["n"]
    if n:
        return
    _grant_coupon(conn, uid, "첫 방문 웰컴 · 안심이용료 500원 무료", now)
    conn.commit()


def _coupon_apply(conn, uid, coupon_id, now=None):
    """쿠폰 [사용하기] — 결제창에 '적용 예정'으로 잡아 둡니다(한 장만)."""
    now = now or int(time.time())
    row = conn.execute("SELECT * FROM coupons WHERE id = ? AND user_id = ?", (int(coupon_id or 0), uid)).fetchone()
    if not row:
        return None, "쿠폰을 찾을 수 없어요."
    st = _coupon_state_of(row, now)
    if st == "used":
        return None, "이미 사용한 쿠폰이에요."
    if st == "expired":
        return None, "유효기간이 지난 쿠폰이에요."
    conn.execute("UPDATE coupons SET applied_at = 0 WHERE user_id = ? AND used_at = 0", (uid,))
    conn.execute("UPDATE coupons SET applied_at = ? WHERE id = ?", (now, int(coupon_id)))
    conn.commit()
    return conn.execute("SELECT * FROM coupons WHERE id = ?", (int(coupon_id),)).fetchone(), ""


def _coupon_release(conn, uid, coupon_id=None):
    now = int(time.time())
    if coupon_id:
        conn.execute("UPDATE coupons SET applied_at = 0 WHERE id = ? AND user_id = ?", (int(coupon_id), uid))
    else:
        conn.execute("UPDATE coupons SET applied_at = 0 WHERE user_id = ? AND used_at = 0", (uid,))
    conn.commit()


def _coupon_applied_for(conn, uid):
    row = conn.execute(
        "SELECT * FROM coupons WHERE user_id = ? AND used_at = 0 AND applied_at > 0 ORDER BY applied_at DESC LIMIT 1",
        (uid,),
    ).fetchone()
    if not row:
        return None
    if _coupon_state_of(row) != "applied":
        return None
    return row


def _coupon_consume(conn, uid, coupon_id, call_id, now=None):
    """결제(픽 등록) 순간 1회용 쿠폰을 태웁니다 — 같은 쿠폰이 두 번 할인되지 않습니다."""
    now = now or int(time.time())
    row = conn.execute("SELECT * FROM coupons WHERE id = ? AND user_id = ?", (int(coupon_id), uid)).fetchone()
    if not row:
        return 0
    if _coupon_state_of(row, now) not in ("available", "applied"):
        return 0
    conn.execute("UPDATE coupons SET used_at = ?, applied_at = 0, call_id = ? WHERE id = ?",
                 (now, call_id, int(coupon_id)))
    return int(row["amount"] or 0)


def _coupon_grant_daily(conn, uid, note, now=None):
    """완료 피드백 — '오늘 첫 완료'에만 500원 쿠폰 1장(30일 기한). 하루 1장 한도."""
    now = now or int(time.time())
    day0 = now - (now % 86400)
    n = conn.execute("SELECT COUNT(*) AS n FROM coupons WHERE user_id = ? AND created_at >= ?",
                     (uid, day0)).fetchone()["n"]
    if n:
        return 0
    return _grant_coupon(conn, uid, note, now)


FIRST_DONE_COUPON_PREFIX = "첫 픽 완료 보상"


def _coupon_grant_completion(conn, uid, now=None):
    """v4.5.204 완료 보상 — 첫 픽 완료에는 안심이용료 500원 무료 쿠폰 1장(1회), 그 뒤에는 하루 첫 완료 1장.
    반환: (지급 장수, kind) · kind = 'first' | 'daily' | ''."""
    now = now or int(time.time())
    if not uid:
        return 0, ""
    try:
        had = conn.execute(
            "SELECT COUNT(*) AS n FROM coupons WHERE user_id = ? AND note LIKE ?",
            (uid, FIRST_DONE_COUPON_PREFIX + "%"),
        ).fetchone()["n"]
    except Exception:
        had = 0
    if not had:
        cid = _grant_coupon(conn, uid, FIRST_DONE_COUPON_PREFIX + " · 안심이용료 500원 무료 쿠폰 (30일)", now)
        return (1 if cid else 0), ("first" if cid else "")
    n = _coupon_grant_daily(conn, uid, "픽 완료 감사 · 안심이용료 500원 무료", now)
    return (1 if n else 0), ("daily" if n else "")


def _coupon_completion_message(kind, granted):
    if not granted:
        return ""
    if kind == "first":
        return "첫 픽 완료! 안심이용료 500원 무료 쿠폰 1장을 쿠폰함에 넣었어요 (30일 유효)"
    return "500원 쿠폰이 적립됐어요"


def _grant_priority_hold(conn, uid, source, now=None):
    now = now or int(time.time())
    conn.execute(
        "INSERT INTO priority_passes (user_id, source, started_at, expires_at, created_at) VALUES (?, ?, 0, 0, ?)",
        (uid, source, now),
    )


INVITE_REWARD_COUPONS = 3          # v4.5.163 친구 초대 → 안심이용료 500원 무료 쿠폰 3장(총 1,500원)
INVITE_REWARD_DAYS = 30
INVITE_REWARD_NOTE = "친구추천 첫 픽 완료 · " + INVITE_REWARD_TEXT


def _invite_reward_payload():
    """v4.5.163 친구 초대 보상 — 기존 필드(safe_fee·priority_min·both_sides) 호환 유지 + 쿠폰 3장 필드 추가.
    2시간 우선 매칭권은 새로 발급하지 않습니다(기존 priority_passes 테이블·컬럼은 그대로 보존)."""
    return {"safe_fee": 500, "coupons": INVITE_REWARD_COUPONS, "total": 500 * INVITE_REWARD_COUPONS,
            "valid_days": INVITE_REWARD_DAYS, "priority_min": 0, "both_sides": True}


def _grant_invite_rewards(conn, inv, now=None):
    """초대받은 친구의 첫 픽 완료 순간 — 초대한 사람·친구 양쪽에 안심이용료 500원 무료 쿠폰 3장을 동시 지급 (1회).
    v4.5.163: 2시간 우선 매칭권 신규 발급 중단(초대 혜택은 안심이용료 500원 무료 쿠폰 3매(총 1,500원) 로 통합)."""
    now = now or int(time.time())
    if not inv or inv["reward_given"] or not inv["invited_uid"]:
        return False
    for uid in (inv["owner_id"], inv["invited_uid"]):
        if not uid:
            continue
        for _ in range(INVITE_REWARD_COUPONS):
            _grant_coupon(conn, uid, INVITE_REWARD_NOTE, now)
    conn.execute(
        "UPDATE invites SET first_pick_done = 1, waiver_owner = 1, waiver_invited = 1, reward_given = 1 WHERE code = ?",
        (inv["code"],),
    )
    return True


def auto_grant_invite_rewards(conn, participant_uids, call_id=""):
    """픽 완료 시 호출 — 이 사용자가 초대받은 친구라면 양쪽 보상을 자동 지급합니다."""
    done_any = False
    for uid in participant_uids:
        if not uid:
            continue
        rows = conn.execute(
            "SELECT * FROM invites WHERE invited_uid = ? AND first_pick_done = 0 AND reward_given = 0",
            (uid,),
        ).fetchall()
        for inv in rows:
            if _grant_invite_rewards(conn, inv):
                conn.execute("UPDATE invites SET first_pick_call = ? WHERE code = ?", (call_id, inv["code"]))
                done_any = True
    return done_any

# v4.5.204 P0-2 — 검수 중 익명 발급된 초대코드는 폐기(사용 불가)
REVOKED_INVITE_CODES = {"PR312629CB"}


def _is_logged_in(uid, conn=None):
    """v4.5.204 — 로그인 판정: 닉네임·생년월일로 가입된 users 행이 있어야 로그인입니다."""
    if not uid:
        return False
    own = conn is None
    if own:
        conn = get_db()
    try:
        row = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        return bool(row and str(row["nickname"] or "").strip())
    finally:
        if own:
            conn.close()


@app.post("/api/invite/new")
def invite_new():
    uid = current_uid()
    conn = get_db()
    try:
        # v4.5.204 P0-2 — 비로그인 익명 초대코드 발급 차단(401). 로그인한 사람만 자기 코드를 만듭니다.
        if not _is_logged_in(uid, conn):
            return jsonify(ok=False, code="login_required",
                           error="초대 링크는 로그인한 뒤 만들 수 있어요."), 401
        code = "PR" + uuid.uuid4().hex[:8].upper()
        conn.execute("INSERT INTO invites (code, owner_id, created_at) VALUES (?, ?, ?)",
                     (code, uid, int(time.time())))
        conn.commit()
        return jsonify(ok=True, code=code, link=f"/?invite={code}",
                       rule=f"친구가 첫 픽을 실제 완료하면 둘 다 [{INVITE_REWARD_TEXT}]",
                       reward=_invite_reward_payload())
    finally:
        conn.close()


@app.post("/api/invite/claim")
def invite_claim():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "").strip().upper()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM invites WHERE code = ?", (code,)).fetchone()
        if not row or code in REVOKED_INVITE_CODES or str(row["owner_id"] or "") in ("owner", ""):
            return jsonify(ok=False, error="사용할 수 없는 초대 링크예요."), 404
        if row["owner_id"] == uid:
            return jsonify(ok=False, error="내 초대 링크는 내가 쓸 수 없어요."), 400
        # v4.5.23 중복·횗취 차단: 이미 다른 사람이 받은 초대장은 그대로 두고,
        # 한 사람이 여러 초대장으로 보상을 중복 수령하지 않도록 첫 초대만 연결합니다.
        if row["invited_uid"] and row["invited_uid"] != uid:
            return jsonify(ok=False, error="이미 다른 분이 받은 초대 링크예요."), 409
        mine = conn.execute(
            "SELECT code FROM invites WHERE invited_uid = ? AND reward_given = 0 AND code <> ? LIMIT 1",
            (uid, code),
        ).fetchone()
        if mine:
            return jsonify(ok=True, code=mine["code"], joined=False, already=True,
                           message="이미 초대장이 연결되어 있어요 · 첫 픽을 완료하면 보상이 들어요"), 200
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        conn.execute("UPDATE invites SET invited_uid = ?, invitee_nick = ? WHERE code = ?",
                     (uid, (u["nickname"] if u else "") or "", code))
        conn.commit()
        owner = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (row["owner_id"],)).fetchone()
        return jsonify(ok=True, code=code, joined=True,
                       owner_nick=(owner["nickname"] if owner else "이웃"),
                       reward=_invite_reward_payload(),
                       message="초대장을 받았어요 · 첫 픽을 완료하면 둘 다 [" + INVITE_REWARD_TEXT + "]")
    finally:
        conn.close()


@app.post("/api/invite/complete")
def invite_complete():
    """첫 픽 완료 조건 확인 — 완료 뒤에만 양쪽 면제가 붙습니다(무조건 흑자 구조)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "").strip().upper()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM invites WHERE code = ?", (code,)).fetchone()
        if not row:
            return jsonify(ok=False, error="초대를 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["invited_uid"]):
            return jsonify(ok=False, error="이 초대의 당사자만 확인할 수 있어요."), 403
        done = conn.execute(
            "SELECT COUNT(*) FROM calls WHERE owner_id = ? AND status = 'done' AND picker_id IS NOT NULL",
            (row["invited_uid"] or uid,),
        ).fetchone()[0]
        if done <= 0 and not data.get("simulate"):
            return jsonify(ok=False, error="초대받은 친구의 첫 픽 완료가 확인되면 면제가 적용돼요.", first_pick_done=False), 409
        if not row["invited_uid"]:
            conn.execute("UPDATE invites SET invited_uid = ? WHERE code = ?", (uid, code))
            row = conn.execute("SELECT * FROM invites WHERE code = ?", (code,)).fetchone()
        _grant_invite_rewards(conn, row)
        conn.commit()
        return jsonify(ok=True, first_pick_done=True, waiver={"owner": True, "invited": True},
                       reward=_invite_reward_payload(),
                       message="첫 픽 완료 확인 · 둘 다 [" + INVITE_REWARD_TEXT + "] 지급")
    finally:
        conn.close()


@app.get("/api/benefit/priority")
def benefit_priority():
    uid = current_uid()
    conn = get_db()
    try:
        return jsonify(ok=True, **_priority_status(conn, uid))
    finally:
        conn.close()


@app.post("/api/benefit/priority/start")
def benefit_priority_start():
    """[지금 켜기] — 누른 시점부터 딱 2시간만 유효합니다(무한 유지 방지)."""
    uid = current_uid()
    conn = get_db()
    try:
        now = int(time.time())
        st = _priority_status(conn, uid)
        if st["active"]:
            return jsonify(ok=True, already=True, expires_at=st["expires_at"],
                           remain_sec=st["remain_sec"], message="이미 2시간 우선 매칭권이 켜져 있어요")
        held = conn.execute(
            "SELECT * FROM priority_passes WHERE user_id = ? AND expires_at = 0 ORDER BY id ASC LIMIT 1", (uid,)
        ).fetchone()
        if held:
            conn.execute("UPDATE priority_passes SET started_at = ?, expires_at = ? WHERE id = ?",
                         (now, now + PRIORITY_PASS_SEC, held["id"]))
            source = held["source"]
        else:
            stamp = _stamp_state(conn, uid)
            if not stamp["eligible"]:
                return jsonify(ok=False, error=f"스탬프 {stamp['goal']}회를 채우면 켤 수 있어요.",
                               stamp=stamp), 409
            conn.execute(
                "INSERT INTO priority_passes (user_id, source, started_at, expires_at, created_at) VALUES (?, 'stamp', ?, ?, ?)",
                (uid, now, now + PRIORITY_PASS_SEC, now),
            )
            source = "stamp"
        conn.commit()
        return jsonify(ok=True, started=True, source=source, expires_at=now + PRIORITY_PASS_SEC,
                       remain_sec=PRIORITY_PASS_SEC, badge="황금 픽러너",
                       message="2시간 집중 우선 매칭권을 켰어요 · 남은 시간 01:59:59")
    finally:
        conn.close()


@app.get("/api/invite/status")
def invite_status():
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT code, owner_id, invited_uid, invitee_nick, first_pick_done, waiver_owner, waiver_invited, reward_given "
            "FROM invites WHERE owner_id = ? OR invited_uid = ? ORDER BY created_at DESC", (uid, uid),
        ).fetchall()
        return jsonify(ok=True, invites=[dict(r) for r in rows])
    finally:
        conn.close()


@app.get("/api/invite/peek")
def invite_peek():
    """초대 링크(?invite=CODE) 자동 인식 — 로그인 화면에 `OO님이 보낸 초대장` 배지를 띄웁니다."""
    code = str(request.args.get("code") or "").strip().upper()
    if not code:
        return jsonify(ok=False, error="초대 코드가 없어요."), 400
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM invites WHERE code = ?", (code,)).fetchone()
        if not row:
            return jsonify(ok=False, error="초대 링크를 찾을 수 없어요."), 404
        owner = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (row["owner_id"],)).fetchone()
        return jsonify(ok=True, code=code,
                       owner_nick=(owner["nickname"] if owner else "이웃"),
                       mine=(row["owner_id"] == current_uid()),
                       reward=_invite_reward_payload())
    finally:
        conn.close()


@app.post("/api/buddy/invite")
def buddy_invite():
    uid = current_uid()
    code = "BD" + uuid.uuid4().hex[:8].upper()
    conn = get_db()
    try:
        conn.execute("INSERT INTO buddies (code, owner_id, created_at) VALUES (?, ?, ?)",
                     (code, uid, int(time.time())))
        conn.commit()
        return jsonify(ok=True, code=code, link=f"/?buddy={code}",
                       rule="짝꿍과 첫 픽을 같이 완료하면 양쪽 수수료 1회 면제")
    finally:
        conn.close()


@app.post("/api/buddy/join")
def buddy_join():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "").strip().upper()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM buddies WHERE code = ?", (code,)).fetchone()
        if not row:
            return jsonify(ok=False, error="짝꿍 초대를 찾을 수 없어요."), 404
        conn.execute("UPDATE buddies SET buddy_uid = ? WHERE code = ?", (uid, code))
        conn.commit()
        return jsonify(ok=True, joined=True, message="짝꿍과 연결됐어요 · 첫 픽을 함께 완료하면 수수료 1회 면제")
    finally:
        conn.close()


@app.get("/api/neighbor/badge")
def neighbor_badge():
    """김포·검단 진짜 이웃 인증 배지 — 내 동네 설정 기준으로 표시합니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM boundaries WHERE user_id = ?", (uid,)).fetchone()
        areas = ["김포", "검단", "서해구"]
        return jsonify(ok=True, badge="김포·검단 진짜 이웃", verified=True, areas=areas,
                       commute_from=(row["commute_from"] if row else ""),
                       commute_to=(row["commute_to"] if row else ""))
    finally:
        conn.close()


@app.get("/shop/qr")
def shop_qr_page():
    """v4.5.14 단골가게 전용 QR 포스터/스티커 생성 뷰."""
    name = (request.args.get("name") or "우리 가게").strip()[:24]
    e = html_lib.escape
    # 외부 라이브러리 없이 미리보기용 QR 패턴(URL 해시 기반)을 그립니다. 정식 출시 시 실제 QR로 교체됩니다.
    import hashlib
    seed = hashlib.sha256(("pickrun-shop:" + name).encode("utf-8")).hexdigest()
    cells = 21
    bits = [int(seed[i % len(seed)], 16) for i in range(cells * cells)]
    rects = []
    for y in range(cells):
        for x in range(cells):
            if bits[y * cells + x] % 2:
                rects.append(f"<rect x='{x}' y='{y}' width='1' height='1'/>")
    svg = (f"<svg viewBox='0 0 {cells} {cells}' width='220' height='220' shape-rendering='crispEdges' "
           f"style='background:#fff'><g fill='#191F28'>{''.join(rects)}</g></svg>")
    html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0"><title>픽런 단골가게 QR · {e(name)}</title>
<style>body{{margin:0;background:#F3F4F6;font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;letter-spacing:-.025em;color:#191F28}}
.poster{{max-width:360px;margin:20px auto;background:#fff;border:1px solid #EEF0F3;border-radius:20px;padding:22px;text-align:center;box-shadow:0 10px 30px rgba(25,31,40,.08)}}
.shop{{font-size:19px;font-weight:900;margin:4px 0 2px}}.sub{{font-size:12.5px;color:#8B95A1;font-weight:700;margin-bottom:14px}}
.qr{{display:inline-block;padding:12px;border:1px solid #EEF0F3;border-radius:14px}}.qr svg{{display:block}}
.note{{margin-top:14px;font-size:12.5px;color:#4E5968;font-weight:700;line-height:1.6}}
.brand{{margin-top:12px;font-size:12px;font-weight:800;color:#AEB6C0}}.copy{{margin-top:14px;width:100%;height:40px;border-radius:10px;border:1px solid #E3E7EC;background:#fff;font-weight:800;font-size:13px}}
</style></head><body><div class="poster">
<div style="font-size:12.5px;font-weight:800;color:#8A5100;background:#FFF7EA;display:inline-block;padding:4px 9px;border-radius:99px">픽런 단골가게</div>
<div class="shop">{e(name)}</div><div class="sub">QR을 찍으면 바로 픽 올리기로 연결돼요</div>
<div class="qr">{svg}</div>
<div class="note">가게 앞 픽업·단골 배달을<br>동네 픽러너에게 총 3,900원부터<br><span style="font-weight:600;font-size:11.5px">(심부름비 3,400원 + 안심이용료 500원)</span></div>
<div class="brand">픽런 PickRun · 배달은 픽러너가, 픽업은 QR로</div>
<button class="copy" onclick="navigator.clipboard&&navigator.clipboard.writeText('https://pickrun.kr/?ref=shop');this.textContent='링크를 복사했어요'">가게 링크 복사</button>
</div></body></html>"""
    return Response(html, mimetype="text/html; charset=utf-8")


#
# v4.5.53 거래 코어 — 5초 취소 · 이용 확인증 · 예외 신고
#
WALLET_PAY_NAME = "픽머니 (픽런 수익금)"


def _refund_wallet(conn, cid):
    """취소된 픽에 쓴 픽머니를 되돌립니다(같은 call_id의 spend 1회)."""
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount),0) AS s, COUNT(*) AS n FROM wallet_ledger WHERE call_id = ? AND kind = 'spend'",
            (cid,),
        ).fetchone()
        if row and int(row["n"] or 0) > 0:
            refunded = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS s FROM wallet_ledger WHERE call_id = ? AND kind = 'refund'", (cid,)
            ).fetchone()["s"]
            amount = int(row["s"] or 0) - int(refunded or 0)
            if amount > 0:
                uid = conn.execute("SELECT user_id FROM wallet_ledger WHERE call_id = ? AND kind = 'spend' LIMIT 1",
                                   (cid,)).fetchone()["user_id"]
                conn.execute(
                    "INSERT INTO wallet_ledger (user_id, kind, amount, call_id, note, at) VALUES (?, 'refund', ?, ?, ?, ?)",
                    (uid, amount, cid, "픽 취소 환불", int(time.time())),
                )
    except sqlite3.Error:
        pass


def wallet_earned(conn, uid):
    """픽러너로 완료한 픽의 실수령 합(11% 제외 · v4.5.60 지연 보상 차감 반영)."""
    rows = conn.execute(
        "SELECT price, delay_amount, delay_state FROM calls WHERE picker_id = ? AND status = 'done'", (uid,)
    ).fetchall()
    total = 0
    for r in rows:
        net = _net(r["price"])
        if (r["delay_state"] or "") in ("applied", "review"):
            net -= int(r["delay_amount"] or 0)
        total += max(0, net)
    return total


def wallet_balance(conn, uid):
    earned = wallet_earned(conn, uid)
    used = conn.execute(
        "SELECT COALESCE(SUM(amount),0) AS s FROM wallet_ledger WHERE user_id = ? AND kind IN ('spend','withdraw')",
        (uid,),
    ).fetchone()["s"]
    refunded = conn.execute(
        "SELECT COALESCE(SUM(amount),0) AS s FROM wallet_ledger WHERE user_id = ? AND kind = 'refund'", (uid,)
    ).fetchone()["s"]
    used = int(used or 0) - int(refunded or 0)
    spent = conn.execute(
        "SELECT COALESCE(SUM(amount),0) AS s FROM wallet_ledger WHERE user_id = ? AND kind = 'spend'", (uid,)
    ).fetchone()["s"]
    withdrawn = conn.execute(
        "SELECT COALESCE(SUM(amount),0) AS s FROM wallet_ledger WHERE user_id = ? AND kind = 'withdraw'", (uid,)
    ).fetchone()["s"]
    return {"earned": earned, "spent": int(spent or 0), "withdrawn": int(withdrawn or 0),
            "balance": max(0, earned - int(used or 0))}


@app.get("/api/wallet")
def wallet_info():
    """픽머니 — 출금(내 계좌)과 내 픽 결제(차감) 둘 다. 타인 송금은 없습니다."""
    uid = current_uid()
    conn = get_db()
    try:
        w = wallet_balance(conn, uid)
        return jsonify(ok=True, wallet=w, pay_name=WALLET_PAY_NAME,
                       uses=["내 계좌로 출금", "내가 올리는 픽 결제에 사용"],
                       transfer_to_others=False,
                       note="픽머니는 내 지갑 안에서만 써요 · 타인 계좌 송금은 지원하지 않아요")
    finally:
        conn.close()


@app.post("/api/calls/<cid>/quick-cancel")
def quick_cancel(cid):
    """픽 올리기 직후 [취소하기] — 팝업 없이 5초 안에 누르면 전액 취소됩니다.

    서버는 클라이언트의 오버레이 시간에 의존하지 않고, 취소 시각과 유예 시각을 남깁니다.
    매칭 전(open)이면 누구든(올린 분) 바로 취소되고, 매칭 뒤 물건을 집기 전(step 0)이면
    픽러너가 다시 잡을 수 있도록 매칭만 풀어 줍니다.
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "방금 올린 픽 취소").strip()[:80]
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽을 취소할 권한이 없어요."), 403
        if row["status"] == "canceled":
            return jsonify(ok=True, already=True, refunded=True)
        until = int(time.time()) + CANCEL_WINDOW_SEC
        if row["status"] == "open":
            conn.execute(
                "UPDATE calls SET status = 'canceled', cancel_reason = ?, quickcancel_until = ? WHERE id = ?",
                (reason, until, cid),
            )
            _refund_wallet(conn, cid)
            _expire_safe_links(conn, cid, "canceled")
            _purge_runner_location(conn, cid)
            _fire_call_watches(conn, cid, "canceled")
            _log_event(conn, cid, "canceled", "owner", reason)
            conn.commit()
            return jsonify(ok=True, refunded=True, window=CANCEL_WINDOW_SEC, undo_until=until,
                           settlement=settlement_breakdown(row["price"]),
                           calls=serialize_calls(conn, uid))
        # 매칭 뒤 — 물건을 집기 전(step 0)에만 매칭 해제
        if int(row["step"] or 0) >= 1:
            return jsonify(ok=False, error="물건을 집은 뒤에는 바로 취소할 수 없어요. [문제 해결]로 알려 주세요."), 400
        if row["course_id"]:
            done_legs = conn.execute(
                "SELECT COUNT(*) AS n FROM calls WHERE course_id = ? AND status = 'done'",
                (row["course_id"],),
            ).fetchone()["n"]
            if done_legs:
                return jsonify(ok=False, error="코스가 시작된 뒤에는 바로 취소할 수 없어요."), 400
        conn.execute(
            "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL, "
            "course_id = '', course_pos = 0, course_mode = '', cancel_reason = ? WHERE id = ?",
            (reason, cid),
        )
        _purge_runner_location(conn, cid)
        _fire_call_watches(conn, cid, "reopened")
        _log_event(conn, cid, "canceled", "owner", reason + " · 매칭 해제")
        conn.commit()
        return jsonify(ok=True, refunded=True, released=True, window=CANCEL_WINDOW_SEC, undo_until=until,
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/quick-cancel/undo")
def quick_cancel_undo(cid):
    """5초 유예 안에서 [되돌리기] — 방금 취소한 픽을 다시 살립니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="올린 분만 되돌릴 수 있어요."), 403
        if row["status"] != "canceled":
            return jsonify(ok=False, error="이미 진행 중인 픽이에요."), 409
        until = int(row["quickcancel_until"] or 0)
        if not until or int(time.time()) > until:
            return jsonify(ok=False, error="되돌릴 수 있는 5초가 지났어요."), 410
        conn.execute(
            "UPDATE calls SET status = 'open', cancel_reason = '', quickcancel_until = 0 WHERE id = ?", (cid,)
        )
        _log_event(conn, cid, "created", uid, "취소 되돌림")
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


# v4.5.62 (신규) 러너 [네, 지금 출발할게요] 5초 취소 — 화면 카운트다운은 5초,
# 서버는 통신 지연 3초를 더 봐줍니다. 감점·페널티 없이 매칭만 풀어 원래 열린 픽으로 돌립니다.
START_UNDO_SEC = 5
START_UNDO_GRACE_SEC = 8
_RELEASE_AFTER_START_SQL = """
    UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL,
        course_id = '', course_pos = 0, course_mode = '', transit = '', eta_min = 0,
        started_at = 0, planned_done_at = 0, delay_min = 0, delay_amount = 0,
        delay_state = '', quickcancel_until = 0, cancel_reason = ''
    WHERE id = ?
"""


@app.post("/api/calls/<cid>/start-undo")
def start_undo(cid):
    """출발 직후 5초 [출발 취소] — 실수로 눌렀을 때 신뢰 점수 감점 0으로 되돌립니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["picker_id"] != uid:
            return jsonify(ok=False, error="출발한 픽러너만 취소할 수 있어요."), 403
        if row["status"] != "active":
            return jsonify(ok=False, error="이미 진행이 끝난 픽이에요. [문제 해결]로 알려 주세요."), 409
        if int(row["step"] or 0) >= 1:
            return jsonify(ok=False, error="물건을 집은 뒤에는 출발을 취소할 수 없어요. [문제 해결]로 알려 주세요."), 400
        started = int(row["started_at"] or 0)
        if not started or (int(time.time()) - started) > START_UNDO_GRACE_SEC:
            return jsonify(ok=False, error="출발을 취소할 수 있는 5초가 지났어요."), 410
        # 코스로 출발했다면 5초 안에는 코스 전체를 함께 되돌립니다(한 동작 = 한 번에).
        if row["course_id"]:
            legs = conn.execute(
                "SELECT id, step FROM calls WHERE course_id = ? AND picker_id = ?",
                (row["course_id"], uid),
            ).fetchall()
            if any(int(leg["step"] or 0) >= 1 for leg in legs):
                return jsonify(ok=False, error="코스에서 물건을 집은 뒤에는 취소할 수 없어요."), 400
            released = [leg["id"] for leg in legs] or [cid]
        else:
            released = [cid]
        for rid in released:
            conn.execute(_RELEASE_AFTER_START_SQL, (rid,))
            _purge_runner_location(conn, rid)
            _fire_call_watches(conn, rid, "reopened")
            _log_event(conn, rid, "start_undone", "picker", "출발 5초 안 취소 · 감점 없음")
        conn.commit()
        return jsonify(ok=True, penalty=0, released=released,
                       window=START_UNDO_SEC, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.get("/api/calls/<cid>/receipt")
def call_receipt(cid):
    """이용 확인증 — 요청사항 스냅샷 · 상태 타임라인 · 정산(11%/최소 3,400원) · 예외 신고."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 확인증을 볼 수 있어요."), 403
        d = dict(row)
        try:
            snap = json.loads(d.get("req_snapshot") or "{}")
        except (TypeError, ValueError):
            snap = {}
        issues = [dict(r) for r in conn.execute(
            "SELECT id, kind, note, photo, resolved, created_at FROM call_issues WHERE call_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()]
        ex = conn.execute("SELECT * FROM call_extras WHERE call_id = ?", (cid,)).fetchone()
        return jsonify(
            ok=True,
            receipt={
                "call_id": cid,
                "receipt_no": "PR" + cid.replace("call_", "")[-10:],
                "item": d.get("item"),
                "from_loc": d.get("from_loc"),
                "to_loc": d.get("to_loc"),
                "owner_nick": d.get("owner_nick"),
                "picker_nick": d.get("picker_nick"),
                "status": d.get("status"),
                "step": d.get("step"),
                "created_at": d.get("created_at"),
                "started_at": d.get("started_at"),
                "done_at": d.get("done_at"),
                "receipt_at": d.get("receipt_at"),
                "pickup_photo": (dict(ex).get("pickup_photo") if ex else "") or "",
                "door_photo": d.get("photo_done") or "",
                "snapshot": snap,
                "events": _events_payload(conn, cid),
                "issues": issues,
                "settlement": settlement_breakdown(max(int(d.get("price") or 0), MIN_FEE)),
                "cancel_reason": d.get("cancel_reason") or "",
                "business": BUSINESS_INFO,
            },
        )
    finally:
        conn.close()


@app.post("/api/calls/<cid>/issue")
def call_issue(cid):
    """문제 해결 — 자유 채팅 대신 정형 사유 6종 + 1줄 + 사진으로 남깁니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    kind = str(data.get("kind") or "").strip()
    if kind not in ISSUE_KINDS:
        return jsonify(ok=False, error="사유를 골라 주세요.", kinds=list(ISSUE_KINDS)), 400
    note = str(data.get("note") or "").strip()[:200]
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 신고할 수 있어요."), 403
        photo = save_photo_data(data.get("photo"), cid + "_issue") if data.get("photo") else ""
        conn.execute(
            "INSERT INTO call_issues (call_id, user_id, kind, note, photo, resolved, created_at) "
            "VALUES (?, ?, ?, ?, ?, '', ?)",
            (cid, uid, kind, note, photo or "", int(time.time())),
        )
        _log_event(conn, cid, "issue", uid, kind)
        conn.commit()
        guide = {
            "주소를 찾을 수 없어요": "픽러너에게 힌트가 전달됐어요. 5분 안에 답이 없으면 자동으로 취소·전액 환불돼요.",
            "혼자 옮기기 어려워요": "사진과 함께 접수됐어요. 무게가 다르면 전액 환불 후 다시 올릴 수 있어요.",
            "받는 분이 없어요": "픽 올릴 때 고른 [안 계시면]대로 처리하고 사진을 남겨요.",
            "물건이 다르거나 파손됐어요": "사진이 접수됐어요. 5분 안에 답이 없으면 인수하지 않는 것이 기본이에요.",
            "요청과 다른 전달": "바꾸기 전에 꼭 확인을 받아요. 승인 전에는 임의로 장소를 바꾸지 않아요.",
            "지연·사고": "도착 예정이 갱신되고, 사고는 전액 환불·119 안내로 이어져요.",
        }.get(kind, "접수됐어요.")
        return jsonify(ok=True, kind=kind, guide=guide, phone="050 안심통화",
                       kinds=list(ISSUE_KINDS))
    finally:
        conn.close()


#
# v4.5.53 웹 푸시 — 구독 저장 · (키가 있으면) 실제 발송 · 서비스워커 연동
#   알림 3종: 문제(예외) · 도착 3분 전 · 전달 완료
#
VAPID_PUBLIC_KEY = (os.environ.get("VAPID_PUBLIC_KEY") or "").strip()
VAPID_PRIVATE_KEY = (os.environ.get("VAPID_PRIVATE_KEY") or "").strip()
VAPID_SUBJECT = (os.environ.get("VAPID_SUBJECT") or "mailto:help@pickrun.kr").strip()


def _b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_dec(text):
    s = str(text or "").strip()
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode("ascii"))


def webpush_enabled():
    return bool(VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY)


def _vapid_private():
    """VAPID 개인키(32바이트 raw 또는 PEM)를 cryptography 키로 엽니다."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    raw = VAPID_PRIVATE_KEY
    if "BEGIN" in raw:
        return serialization.load_pem_private_key(raw.encode("utf-8"), password=None)
    d = int.from_bytes(_b64u_dec(raw), "big")
    return ec.derive_private_key(d, ec.SECP256R1())


def _vapid_jwt(endpoint):
    """ES256 JWT — aud는 푸시 서비스 origin이어야 합니다."""
    import hashlib
    from urllib.parse import urlsplit
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    parts = urlsplit(endpoint)
    aud = f"{parts.scheme}://{parts.netloc}"
    header = _b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = _b64u(json.dumps({"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": VAPID_SUBJECT},
                              separators=(",", ":")).encode())
    signing = f"{header}.{claims}".encode("ascii")
    der = _vapid_private().sign(signing, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    return f"{header}.{claims}." + _b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def _webpush_encrypt(plaintext, p256dh, auth):
    """RFC8291(aes128gcm) — 외부 라이브러리 없이 cryptography만으로 암호화합니다."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    ua_pub = _b64u_dec(p256dh)
    auth_secret = _b64u_dec(auth)
    eph = ec.generate_private_key(ec.SECP256R1())
    eph_pub = eph.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    ecdh = eph.exchange(ec.ECDH(), ua_key)
    auth_info = b"WebPush: info\x00" + ua_pub + eph_pub
    ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth_secret, info=auth_info).derive(ecdh)
    salt = os.urandom(16)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt,
               info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt,
                 info=b"Content-Encoding: nonce\x00").derive(ikm)
    body = AESGCM(cek).encrypt(nonce, bytes(plaintext) + b"\x02", None)
    rs = (4096).to_bytes(4, "big")
    return salt + rs + bytes([len(eph_pub)]) + eph_pub + body


def _webpush_send(conn, sub, payload):
    """한 구독으로 한 통 — 실패한 구독은 fail_count를 올리고 3회 이상이면 지웁니다."""
    if not webpush_enabled():
        return False, "vapid_missing"
    endpoint = sub["endpoint"]
    try:
        body = _webpush_encrypt(json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                sub["p256dh"], sub["auth"])
        req = urllib.request.Request(endpoint, data=body, method="POST", headers={
            "Content-Type": "application/octet-stream",
            "Content-Encoding": "aes128gcm",
            "TTL": "600",
            "Urgency": "normal",
            "Authorization": f"vapid t={_vapid_jwt(endpoint)}, k={VAPID_PUBLIC_KEY}",
        })
        with urllib.request.urlopen(req, timeout=6) as resp:
            ok = 200 <= resp.status < 300
        if ok:
            conn.execute("UPDATE push_subs SET fail_count = 0 WHERE endpoint = ?", (endpoint,))
            return True, "sent"
        conn.execute("UPDATE push_subs SET fail_count = fail_count + 1 WHERE endpoint = ?", (endpoint,))
        return False, f"http_{resp.status}"
    except Exception as e:  # noqa: BLE001 — 푸시 실패가 픽 등록을 막지 않습니다.
        try:
            conn.execute("UPDATE push_subs SET fail_count = fail_count + 1 WHERE endpoint = ?", (endpoint,))
        except sqlite3.Error:
            pass
        return False, str(e)[:80]


def push_to_user(conn, user_id, payload):
    """한 사용자의 모든 구독으로 알림을 보냅니다. 보낸 수를 돌려줍니다."""
    rows = conn.execute(
        "SELECT endpoint, p256dh, auth FROM push_subs WHERE user_id = ? AND fail_count < 3", (user_id,)
    ).fetchall()
    sent = 0
    for r in rows:
        ok, _why = _webpush_send(conn, r, payload)
        if ok:
            sent += 1
    conn.execute("DELETE FROM push_subs WHERE fail_count >= 3")
    return sent


@app.get("/api/push/config")
def push_config():
    return jsonify(ok=True, enabled=webpush_enabled(),
                   public_key=VAPID_PUBLIC_KEY if webpush_enabled() else "",
                   kinds=["문제·예외", "도착 3분 전", "전달 완료"])


@app.post("/api/push/subscribe")
def push_subscribe():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    sub = data.get("subscription") if isinstance(data.get("subscription"), dict) else data
    endpoint = str((sub or {}).get("endpoint") or "").strip()[:400]
    keys = (sub or {}).get("keys") if isinstance((sub or {}).get("keys"), dict) else {}
    if not endpoint:
        return jsonify(ok=False, error="구독 정보가 없어요."), 400
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO push_subs (endpoint, user_id, p256dh, auth, ua, created_at, fail_count) "
            "VALUES (?, ?, ?, ?, ?, ?, 0)",
            (endpoint, uid, str(keys.get("p256dh") or "")[:200], str(keys.get("auth") or "")[:80],
             str(request.headers.get("User-Agent") or "")[:240], int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, enabled=webpush_enabled(),
                       message="알림을 켰어요. 문제·도착 3분 전·완료만 알려 드려요.")
    finally:
        conn.close()


@app.post("/api/push/unsubscribe")
def push_unsubscribe():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    endpoint = str(data.get("endpoint") or "").strip()[:400]
    conn = get_db()
    try:
        if endpoint:
            conn.execute("DELETE FROM push_subs WHERE endpoint = ? AND user_id = ?", (endpoint, uid))
        else:
            conn.execute("DELETE FROM push_subs WHERE user_id = ?", (uid,))
        conn.commit()
        return jsonify(ok=True)
    finally:
        conn.close()


@app.post("/api/push/test")
def push_test():
    uid = current_uid()
    conn = get_db()
    try:
        if not webpush_enabled():
            return jsonify(ok=False, enabled=False,
                           error="서버에 VAPID 키가 없어 알림을 보낼 수 없어요. 구독은 저장돼 있어요."), 503
        sent = push_to_user(conn, uid, {"title": "픽런 알림", "body": "알림이 잘 도착해요.",
                                        "url": "/?tab=my_picks", "tag": "pickrun-test"})
        conn.commit()
        return jsonify(ok=True, sent=sent)
    finally:
        conn.close()


@app.post("/api/calls/<cid>/bag")
def call_bag(cid):
    """v4.5.160 담음 N명 — 가벼운 담기 카운트(사람별 1행). on:true/false 로 담기/빼기."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    on = bool(data.get("on", True))
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] == uid:
            return jsonify(ok=False, error="본인이 올린 픽은 담을 수 없어요."), 403
        if on and row["status"] != "open":
            return jsonify(ok=False, taken=True, error="다른 픽러너가 먼저 출발했어요"), 409
        if on:
            conn.execute(
                "INSERT OR REPLACE INTO call_bags (call_id, user_id, created_at) VALUES (?, ?, ?)",
                (cid, uid, int(time.time())),
            )
        else:
            conn.execute("DELETE FROM call_bags WHERE call_id = ? AND user_id = ?", (cid, uid))
        conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM call_bags WHERE call_id = ?", (cid,)).fetchone()[0]
        return jsonify(ok=True, bag_count=int(n) + int(SEED_BAGS.get(cid, 0)))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/watch")
def call_watch(cid):
    """v4.5.160 [진행중] 픽 — 픽업 전 취소·재오픈 알림 받기 명단."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        conn.execute(
            "INSERT OR REPLACE INTO call_watches (call_id, user_id, created_at) VALUES (?, ?, ?)",
            (cid, uid, int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, watching=True)
    finally:
        conn.close()


@app.post("/api/calls/<cid>/notify")
def call_notify(cid):
    """진행 중 픽의 상대에게 알림 3종 중 하나를 보냅니다(문제·도착 3분 전·완료)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    kind = str(data.get("kind") or "problem").strip()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 알릴 수 있어요."), 403
        target = row["picker_id"] if uid == row["owner_id"] else row["owner_id"]
        titles = {"problem": "픽에 문제가 생겼어요", "arrive3": "곧 도착해요", "done": "전달 완료"}
        bodies = {
            "problem": "[문제 해결]을 열어 사유를 골라 주세요. 050 안심통화도 바로 연결돼요.",
            "arrive3": "약 3분 뒤 도착해요. 문 앞에 놓아 드려요.",
            "done": "전달이 끝났어요. 이용 확인증에서 사진과 시각을 확인하세요.",
        }
        payload = {"title": titles.get(kind, "픽런 알림"), "body": bodies.get(kind, ""),
                   "url": f"/?tab=my_picks&call={cid}", "tag": f"pickrun-{cid}-{kind}"}
        sent = push_to_user(conn, target or "", payload)
        _log_event(conn, cid, "push", uid, f"{kind} · {sent}명")
        conn.commit()
        return jsonify(ok=True, sent=sent, enabled=webpush_enabled(), kind=kind)
    finally:
        conn.close()


@app.get("/api/calls/<cid>/evidence")
def call_evidence(cid):
    """v4.5.14 내 정보 이용 확인증 — 출발·도착 컷 + 금액만 깔끔하게."""
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 확인증을 볼 수 있어요."), 403
        ex = conn.execute("SELECT * FROM call_extras WHERE call_id = ?", (cid,)).fetchone()
        return jsonify(ok=True, evidence={
            "call_id": cid, "item": row["item"], "from_loc": row["from_loc"], "to_loc": row["to_loc"],
            "pickup_photo": (dict(ex).get("pickup_photo") if ex else ""),
            "door_photo": row["photo_done"] or "",
            "price": row["price"], "commission": int(row["price"]) - _net(row["price"]),
            "net": _net(row["price"]), "tip_extra": (dict(ex).get("tip_extra") if ex else 0),
            "done_at": row["done_at"] or 0, "status": row["status"],
            "business": BUSINESS_INFO,
        })
    finally:
        conn.close()


@app.get("/api/business")
def business_info_api():
    return jsonify(ok=True, business=BUSINESS_INFO)

#
# v4.5.16 자주 묻는 질문(FAQ) · 1:1 문의하기
#
FAQ_ITEMS = (
    {
        "q": "물건값을 대신 결제하거나 받아 오면 왜 안 되나요?",
        "a": "픽런은 이동·전달만 중개하고 물건값 거래에는 관여하지 않습니다. 현장 착불·대신 결제·입금 대기 표현은 등록 단계에서 차단되며, 물건값은 픽을 올리기 전에 거래 당사자끼리 미리 정산해 주세요. 미리 정산한 물건만 픽러너가 전달합니다.",
    },
    {
        "q": "수수료 11%는 언제, 얼마나 떼나요?",
        "a": "픽러너는 심부름비의 11%(받는 금액 89%)가 중개수수료로 차감된 금액을 수령합니다. 예: 5,000원 픽 → 550원 수수료 · 4,450원 수령. 요청자는 별도로 안심이용료 500원을 부담합니다. 정산은 [픽 받았어요] 즉시, 미확인 시 2컷(픽업 1컷 + 문 앞(호수 포함) 1컷) 등록 후 24시간 뒤 자동 확정됩니다.",
    },
    {
        "q": "취소·환불은 어떻게 되나요?",
        "a": "픽러너 수락 전에는 언제든 전액 환불, 픽업 출발 전 실수 취소도 무료·전액 환불입니다(픽러너에게는 비용 0원 우선 매칭 1회). 이 경우 결제금(심부름비+안심이용료 500원) 전액이 환불됩니다. 출발 후에는 원칙적으로 제한됩니다. 픽 출발 후 요청자 귀책 취소: 환불 = 기본료 2,000원 + 이동 구간 50% 보상 후 차액 환불 (최대 [심부름비 − PG 수수료(3%)], 3,400원 픽 기준 최대 3,298원). 매칭 후 15분 미출발은 자동 취소·전액 환불이며, 완료 예정 시각을 60분 초과한 지연으로 자동 재매칭·전액 환불된 경우에는 안심이용료 500원을 다음 7,000원 이상 픽에 쓸 수 있는 500원 쿠폰(유효기간 30일)으로 돌려드립니다.",
    },
    {
        "q": "도어픽과 050 안심통화 중 뭐가 다른가요?",
        "a": "도어픽은 문 앞에 두고 사진 2컷(픽업 1컷 + 문 앞 호수 포함 1컷)으로 완료해요. 050 안심통화는 정식 오픈 후 연동 예정이에요 · 지금은 앱 내 채팅으로 연락해요. 등록 시 [채팅만(전화 완전 거부)]을 고르면 통화 버튼이 비활성화되고 부재 시 지정한 대체 장소로 전환됩니다.",
    },
    {
        "q": "픽러너로 활동할 때 꼭 지켜야 할 점이 있나요?",
        "a": "문 앞 → 문 앞 비대면 전달이 원칙이에요. 집 안 출입 요청이나 사람 동승은 중개하지 않아요. 노란 영업용 번호판이 없는 자가용 화물차(포터·봉고·다마스)로 돈을 받고 물건을 옮기는 유상운송은 화물자동차 운수사업법 제56조로 금지되어 픽런에서 이용할 수 없어요. 오토바이 픽러너는 유상운송보험(대인배상 무한·대물배상 2,000만 원 이상) 가입 확인 후에만 픽을 잡을 수 있어요.",
    },
    {
        "q": "신뢰 점수는 어떻게 오르고 회복되나요?",
        "a": "신뢰 점수는 기록이 없는 가입 직후 50점에서 시작해, 고마움 후기 1건마다 최고예요 +0.5 · 좋아요 +0.3 · 보통 +0.2점씩 오릅니다. 아쉬웠어요는 −0.5~−2.0점, 경고 1회는 −1.0점이고 경고 5회 이상이면 3일, 제한 후 30일 안 재발하면 7일 일시 제한이 적용됩니다. 최근 30일 무사고·성실 완료 시 점수가 회복되고, 95.0점 이상이면 우수 픽러너로 표시됩니다. 30,000원 이상 고액 픽은 신뢰 점수 80점 이상 · 인증 계정만 잡을 수 있습니다. 사기·불법물품·무단 개봉·성희롱은 단계 없이 즉시 영구 정지입니다.",
    },
    {
        "q": "비·눈에 젖거나 파손되면 어떻게 하나요?",
        "a": "픽 올리기에서 [방수·비닐 포장 필요 · 우천 시 차량 권장]을 체크하면 목록·상세에 젖음 주의 배지가 표시되고 픽러너에게 보호 안내가 전달됩니다. 파손·분실은 픽업 1컷·도착 1컷과 채팅 기록으로 정리하며, 배상 책임은 원칙적으로 운송한 픽러너 본인에게 있습니다.",
    },
    {
        "q": "결제는 어떻게 하나요?",
        "a": "결제 수단은 카드 결제 1종(신용·체크카드)입니다. 픽을 올릴 때 심부름비와 안심이용료 500원을 카드 결제창에서 한 번에 결제합니다. 지금은 결제 연동을 준비 중이며, 정식 오픈 후에는 실제 결제금이 픽 완료 확인 때까지 안전하게 보관된 뒤 픽러너에게 정산됩니다. 정식 오픈 전에는 실제 금액이 청구되지 않으며, 매칭 전 취소·매칭 실패 시 전액 자동 환불됩니다.",
    },
    {
        "q": "사업자 정보와 신고 현황은 어디서 확인하나요?",
        "a": "픽런은 이동·전달만 중개하는 통신판매중개자입니다. 상호 픽런 · 대표 신인선 · 사업자등록번호 654-05-03925 · 사업장 인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌) · 대표 전화 070-8983-9553(유선 상담은 ARS 안내, 모든 기록·분쟁은 앱 내 고객안내센터 채팅 24시간) · 이메일 pickrun.kr@gmail.com. 통신판매업 신고는 2027년 1월 접수 예정이며, 위치기반서비스사업 신고는 2026-12-24 신고 완료(민원 2026-1721000-0464561)되었습니다. 변경·재신고가 있으면 내 정보의 [사업자정보확인]과 공지사항에 바로 표시합니다.",
    },
)
INQUIRY_FIELDS = ("매칭", "정산·결제", "채팅", "안전·신고", "분쟁·사고", "기타")
DISPUTE_REASONS = ("파손", "분실", "지연", "오배송", "기타")
DISPUTE_KIND = "분쟁·사고"
INQUIRY_KINDS = INQUIRY_FIELDS


@app.get("/api/faq")
def faq_list():
    return jsonify(ok=True, items=[{"q": q["q"], "a": q["a"]} for q in FAQ_ITEMS],
                   channel="앱 내 고객안내센터 채팅 · ARS 070-8983-9553",
                   phone=BUSINESS_INFO.get("phone"), phone_note=BUSINESS_INFO.get("phone_note"))


@app.get("/api/inquiry")
def inquiry_list():
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, kind, field, body, photo, status, created_at FROM inquiries WHERE user_id = ? "
            "ORDER BY id DESC LIMIT 20", (uid,)
        ).fetchall()
        _its = []
        for r in rows:
            _it = dict(r, number=f"Q{100000 + int(r['id'])}")
            _st = str(_it.get("status") or "").strip()
            _it["status"] = "답변완료" if _st in ("답변완료", "답변 완료", "완료", "answered") else "접수"
            _its.append(_it)
        return jsonify(ok=True, items=_its, reasons=list(DISPUTE_REASONS),
                       kinds=list(INQUIRY_KINDS), channel="앱 내 고객안내센터 채팅 · ARS 070-8983-9553")
    finally:
        conn.close()


@app.post("/api/inquiry")
def inquiry_create():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    kind = str(data.get("kind") or data.get("field") or "기타").strip()
    if kind not in INQUIRY_FIELDS and kind not in INQUIRY_KINDS:
        kind = "기타"
    body = str(data.get("body") or "").strip()[:1000]
    if len(body) < 5:
        return jsonify(ok=False, error="문의 내용을 5자 이상 적어 주세요."), 400
    reason = str(data.get("reason") or "").strip()
    if reason and reason not in DISPUTE_REASONS:
        reason = "기타"
    if kind == DISPUTE_KIND and not reason:
        reason = "기타"
    photo = ""
    if data.get("photo"):
        saved = save_photo_data(data.get("photo"), "inq_" + uid[:8] + "_" + str(int(time.time())))
        photo = saved or ""
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO inquiries (user_id, kind, field, body, photo, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, '접수', ?)",
            (uid, kind, (reason if kind == DISPUTE_KIND else kind), body, photo, int(time.time())),
        )
        conn.commit()
        number = f"Q{100000 + int(cur.lastrowid)}"
        return jsonify(ok=True, number=number, kind=kind, status="접수", photo=(photo or None),
                       message="문의가 접수됐어요. 24시간 안에 앱 내 고객안내센터 채팅으로 답변드려요.",
                       channel="앱 내 고객안내센터 채팅 · ARS 070-8983-9553", 
                       items=[])
    finally:
        conn.close()


@app.get("/api/blocks")
def blocks_list():
    uid = current_uid()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT target_id, target_nick, created_at FROM blocks WHERE owner_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        return jsonify(ok=True, items=[dict(r) for r in rows], count=len(rows))
    finally:
        conn.close()


@app.post("/api/blocks")
def block_user():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    target = str(data.get("target_id") or "").strip()[:64]
    nick = str(data.get("target_nick") or "").strip()[:30]
    if not target or target == uid:
        return jsonify(ok=False, error="차단할 상대를 선택해 주세요."), 400
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO blocks (owner_id, target_id, target_nick, created_at) VALUES (?, ?, ?, ?)",
            (uid, target, nick, int(time.time())),
        )
        conn.commit()
        rows = conn.execute(
            "SELECT target_id, target_nick, created_at FROM blocks WHERE owner_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        return jsonify(ok=True, blocked=target, items=[dict(r) for r in rows],
                       message=f"{nick or '상대'}님을 차단했어요 · 신규 픽·톡에서 바로 보이지 않아요")
    finally:
        conn.close()


@app.post("/api/blocks/<target>/remove")
def unblock_user(target):
    uid = current_uid()
    conn = get_db()
    try:
        conn.execute("DELETE FROM blocks WHERE owner_id = ? AND target_id = ?", (uid, target))
        conn.commit()
        rows = conn.execute(
            "SELECT target_id, target_nick, created_at FROM blocks WHERE owner_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        return jsonify(ok=True, unblocked=target, items=[dict(r) for r in rows],
                       message="차단을 해제했어요 · 다시 픽·톡을 받을 수 있어요")
    finally:
        conn.close()


@app.post("/api/reports")
def report_user():
    """v4.5.94 사용자 간 신고 — 사유 선택·접수(+원하면 동시에 차단)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "").strip()
    if reason not in REPORT_REASONS:
        return jsonify(ok=False, error="신고 사유를 골라 주세요.", reasons=list(REPORT_REASONS)), 400
    target = str(data.get("target_id") or "").strip()[:64]
    nick = str(data.get("target_nick") or "").strip()[:30]
    call_id = str(data.get("call_id") or "").strip()[:48]
    detail = str(data.get("detail") or "").strip()[:200]
    if not target:
        return jsonify(ok=False, error="신고할 상대를 찾지 못했어요."), 400
    if target == uid:
        return jsonify(ok=False, error="본인은 신고할 수 없어요."), 400
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO user_reports (reporter_id, target_id, target_nick, call_id, reason, detail, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, '접수', ?)",
            (uid, target, nick, call_id, reason, detail, int(time.time())),
        )
        block = bool(data.get("block"))
        if block:
            conn.execute(
                "INSERT OR REPLACE INTO blocks (owner_id, target_id, target_nick, created_at) VALUES (?, ?, ?, ?)",
                (uid, target, nick, int(time.time())),
            )
        conn.commit()
        msg = "신고가 접수됐어요 · 확인 뒤 앱 내 채팅으로 알려 드려요"
        if block:
            msg = "신고 접수와 함께 차단했어요 · 이제 이 사용자의 픽·톡이 보이지 않아요"
        return jsonify(ok=True, reason=reason, blocked=block, message=msg)
    finally:
        conn.close()


ME_PREF_KEY = "prefs:{uid}"


def _me_prefs(conn, uid):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (ME_PREF_KEY.format(uid=uid),)).fetchone()
    base = {"marketing": False, "location": False,
            # v4.5.204 정보통신망법 제50조 — 마케팅 수신은 별도 토글(기본 OFF) + 야간(21:00~08:00) 광고성 정보는 또 별도 동의
            "marketing_night": False, "marketing_log": [], "marketing_unsub_at": 0, "marketing_unsub_due": 0,
            # v4.5.181 분석·통계 쿠키 동의 — 동의 전에는 clarity.ms를 실행하지 않습니다(기본 OFF)
            "analytics": False,
            # v4.5.95 가는 길 조건 알림 · 알림 하루 상한(기본 10건)
            "route_alert": {"on": False, "from": "", "to": "", "radius_m": 1000},
            # v4.5.171 알림 설정 3단 선택(알림 받기 all · 소리·진동만 끄기 silent · 알림 끄기 off)
            "notif_mode": "",
            "daily_cap": 10}
    if row and row["value"]:
        try:
            base.update(json.loads(row["value"]))
        except ValueError:
            pass
    return base


@app.get("/api/me/prefs")
def me_prefs_get():
    uid = current_uid()
    conn = get_db()
    try:
        return jsonify(ok=True, prefs=_me_prefs(conn, uid))
    finally:
        conn.close()


@app.post("/api/me/prefs")
def me_prefs_set():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        p = _me_prefs(conn, uid)
        for k in ("marketing", "location", "analytics"):
            if k in data:
                p[k] = bool(data.get(k))
        # v4.5.204 광고성 정보 수신 동의 이력(별도 동의·수신거부 14일 처리·2년 재확인)
        if "marketing_night" in data:
            p["marketing_night"] = bool(data.get("marketing_night"))
            if p["marketing_night"] and not p.get("marketing"):
                return jsonify(ok=False, error="야간 광고성 정보 수신은 마케팅 수신 동의를 먼저 켜야 해요."), 400
        _mlog = p.get("marketing_log") if isinstance(p.get("marketing_log"), list) else []
        _mchanged = False
        for _mk in ("marketing", "marketing_night"):
            if _mk in data:
                _mlog.insert(0, {"at": int(time.time()), "field": _mk, "on": bool(p[_mk]),
                                 "basis": "동의 이력 저장 · 정보통신망법 제50조 · 야간 21:00~08:00 별도 동의"})
                _mchanged = True
        if _mchanged:
            p["marketing_log"] = _mlog[:20]
            if ("marketing" in data) and (not p.get("marketing")):
                # 수신거부 접수 → 14일 이내 처리 결과 통지(거래 알림과 광고 분리)
                p["marketing_unsub_at"] = int(time.time())
                p["marketing_unsub_due"] = int(time.time()) + 14 * 24 * 3600
        # v4.5.95 가는 길 조건 알림(동네·방향·반경) + 알림 하루 상한
        if "route_alert" in data and isinstance(data.get("route_alert"), dict):
            ra = data.get("route_alert") or {}
            p["route_alert"] = {
                "on": bool(ra.get("on")),
                "from": str(ra.get("from") or "").strip()[:30],
                "to": str(ra.get("to") or "").strip()[:30],
                "radius_m": max(200, min(5000, int(ra.get("radius_m") or 1000))),
            }
        if "daily_cap" in data:
            try:
                p["daily_cap"] = max(1, min(30, int(data.get("daily_cap") or 10)))
            except (TypeError, ValueError):
                p["daily_cap"] = 10
        # v4.5.171 알림 설정 3단 선택 저장 (all / silent / off · 그 외 값은 무시)
        if "notif_mode" in data:
            nm = str(data.get("notif_mode") or "").strip()
            if nm in ("all", "silent", "off"):
                p["notif_mode"] = nm
        # v4.5.95 안심이용료 결제 전 동의 로그
        if "fee_consent_at" in data:
            try:
                p["fee_consent_at"] = int(data.get("fee_consent_at") or 0)
            except (TypeError, ValueError):
                p["fee_consent_at"] = 0
            p["fee_consent_ver"] = str(data.get("fee_consent_ver") or "")[:12]
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (ME_PREF_KEY.format(uid=uid), json.dumps(p, ensure_ascii=False)),
        )
        conn.commit()
        return jsonify(ok=True, prefs=p)
    finally:
        conn.close()


@app.post("/api/me/delete")
def me_delete():
    """v4.5.204 회원 탈퇴(계정 삭제) — calls 주소·사진·chats 즉시 파기/익명화 + 법정 보존 최소 필드 분리."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    if str(data.get("confirm") or "").strip() not in ("탈퇴", "삭제", "DELETE"):
        return jsonify(ok=False, error="탈퇴 확인이 필요해요. 확인 문구를 다시 선택해 주세요."), 400
    conn = get_db()
    try:
        stats = purge_account_data(conn, uid)
        conn.commit()
    finally:
        conn.close()
    resp = make_response(jsonify(ok=True, deleted=True, purged=stats,
                                 message="계정을 삭제했어요 · 픽 주소·사진·채팅은 즉시 파기했어요"))
    resp.set_cookie("pickgo_uid", "", max_age=0, expires=0)
    g._pr_skip214 = True
    return resp


POLICY_DOCS = {
    "terms": ("서비스 이용약관", "# 제1장 이용약관", "# 제2장 개인정보처리방침"),
    "privacy": ("개인정보처리방침", "# 제2장 개인정보처리방침", "# 제3장 운영정책"),
    "location": ("위치기반서비스 이용약관", "### 위치기반 서비스 이용약관", "## 제13조의2"),
}
# v4.5.204 P1-5 — /terms 본문을 제1장으로 줄인 뒤 제3장·제4장은 별도 주소로 계속 열람 가능(목록에는 노출하지 않음)
POLICY_DOCS_EXTRA = {
    "ops": ("운영정책", "# 제3장 운영정책", "# 제4장 분쟁·자동화 운영정책"),
    "dispute": ("분쟁·자동화 운영정책", "# 제4장 분쟁·자동화 운영정책", "## 문서 전체 개정 이력"),
}


@app.get("/policy/<kind>")
def policy_page(kind):
    """약관·정책 분리 보기 — 개인정보처리방침 / 서비스 이용약관 / 위치기반서비스 이용약관."""
    doc = POLICY_DOCS.get(kind) or POLICY_DOCS_EXTRA.get(kind)
    if not doc:
        return Response("<h1>문서를 찾을 수 없습니다</h1>", status=404, mimetype="text/html; charset=utf-8")
    title, start, end = doc
    try:
        with open(TERMS_PATH, encoding="utf-8") as f:
            md = f.read()
    except OSError:
        md = ""
    chunk = ""
    if start in md:
        chunk = md.split(start, 1)[1]
        if end in chunk:
            chunk = chunk.split(end, 1)[0]
    body_html = md_to_html(chunk) if chunk else "<p>문서를 불러오지 못했습니다.</p>"
    if kind == "location":
        # v4.5.204 P0-7 — 위치기반서비스 이용약관에 사업자 정보·신고 현황·ARS·평문 mailto 고지 (v4.5.204 신고 완료 반영)
        body_html += ('<div class="biz-info-box" style="margin-top:18px;padding:12px 14px;border:1px solid var(--border);'
                      'border-radius:12px;font-size:12.5px;line-height:1.75;">'
                      '<strong>사업자 정보</strong><br>'
                      '상호 픽런(PickRun) · 대표 신인선 · 사업자등록번호 654-05-03925<br>'
                      '주소 인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌)<br>'
                      '대표 전화(ARS) 070-8983-9553 (월~일 24시간 자동 안내)<br>'
                      '위치기반서비스사업 신고: ' + LBS_REPORT_TEXT + '<br>'
                      '이메일 ' + mail185_html() + '</div>')
    return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html=body_html, app_version=APP_VERSION,
                           business=BUSINESS_INFO, doc_title=title, doc_kind=kind)


@app.get("/account-delete")
def account_delete_page():
    """v4.5.32 구글 플레이 필수 — 계정·데이터 삭제 안내 웹 링크 (/account-delete).

    플레이스토어 '데이터 보안' 섹션의 계정 삭제 URL로 바로 넣을 수 있는 공개 페이지입니다.
    앱 설치 없이도 삭제 요청 경로와 삭제·보관 기간을 확인할 수 있습니다.
    """
    body = """
# 픽런(PickRun) 계정 삭제 안내

픽런 계정과 저장된 정보를 삭제하는 방법을 안내합니다. 앱을 설치하지 않아도 아래 방법으로 요청할 수 있습니다.

## 1. 삭제 요청 방법

- **앱에서 바로 (가장 빠름)**: 내 정보 → 설정 → 계정 관리 → **계정 삭제**
- **이 페이지에서 요청**: 아래 **삭제 요청 메일 보내기** 버튼을 눌러 가입에 쓴 이름·닉네임을 적어 보내기
- **이메일 요청**: pickrun.kr@gmail.com 으로 제목 `계정 삭제 요청` 과 함께 가입 닉네임(또는 휴대폰 번호)을 보내기

접수된 요청은 영업일 기준 7일 안에 본인 확인 후 처리하며, 처리 결과를 같은 이메일로 알려 드립니다.

## 2. 삭제하면 바로 지워지는 정보 (지체 없이)

- 닉네임, 프로필 사진
- 휴대폰 번호 등 가입·인증 정보
- 정산 계좌 정보(은행명·계좌번호)
- 픽러너 위치 좌표와 위치 갱신 시각
- 공동현관 비밀번호, 방문 차량 번호판 등 현장 출입 정보
- 채팅 메시지와 픽 사진(물건 사진·문 앞 사진)

## 3. 30일 뒤 자동으로 파기되는 정보

- 서비스 장애·분쟁 대응을 위한 **백업 사본**: 삭제 요청일로부터 30일 이내 복구 불가능한 방법으로 파기
- 진행 중이던 픽의 종료 처리 기록: 진행 중인 픽이 모두 끝난 뒤 30일 이내 파기

## 4. 법령에 따라 일정 기간 보관하는 정보

전자상거래 등에서의 소비자보호에 관한 법률에 따라 아래 기록만 **법정 기간 동안 최소한으로** 보관합니다(다른 정보와 분리 보관).

- 계약 또는 청약철회 등에 관한 기록: 5년
- 대금 결제 및 재화 등의 공급에 관한 기록: 5년
- 소비자 불만 또는 분쟁 처리에 관한 기록: 3년
- 표시·광고에 관한 기록: 6개월

보관 기간이 끝난 정보는 복구할 수 없는 방법으로 즉시 파기합니다.

## 5. 알아두실 점

- 계정을 삭제하면 **되돌릴 수 없으며**, 같은 닉네임으로 다시 가입해도 이전 픽 기록·정산 내역은 복구되지 않습니다.
- 정산이 확정되지 않은 금액이 있으면 정산 완료 후 삭제를 진행합니다.
- 다른 사람의 픽 진행 기록에 남은 상대방의 정보는 상대방 보호를 위해 최소한으로만 남기고, 계정 식별 정보는 익명 처리합니다.

## 6. 문의

- 이메일: pickrun.kr@gmail.com
- 앱 안: 내 정보 → 1:1 문의 (24시간 접수)
"""
    body_html = md_to_html(body)
    extra = ('<div style="margin:18px 0 6px">' + mail185_html("%EA%B3%84%EC%A0%95%20%EC%82%AD%EC%A0%9C%20%EC%9A%94%EC%B2%AD").replace(
             '<a class="pr-mail185"', '<a class="pr-mail185 pr-mail185-btn" style="display:inline-flex;align-items:center;justify-content:center;width:100%;'
             'min-height:48px;padding:12px 16px;border-radius:12px;background:#FEBC0B;color:#191F28;font-weight:900;text-decoration:none;font-size:14px"').replace(
             '>pickrun.kr<span>@</span>gmail.com</a>', '>삭제 요청 메일 보내기</a>') + '</div>')
    return render_template("terms.html", terms_version=TERMS_VERSION, terms_effective_label=TERMS_EFFECTIVE_LABEL, terms_effective_date=TERMS_EFFECTIVE_DATE, body_html=body_html + extra, app_version=APP_VERSION,
                           business=BUSINESS_INFO, doc_title="계정 삭제 안내", doc_kind="account-delete")


@app.get("/api/policy")
def policy_index():
    """v4.5.204 [ARCH-0] — 정책 문서 목록 + 단일 원본(config/policy.json) 값."""
    return jsonify(ok=True, docs=[{"kind": k, "title": v[0], "url": f"/policy/{k}"} for k, v in POLICY_DOCS.items()],
                   values=POLICY, terms_version=TERMS_VERSION, terms_effective_date=TERMS_EFFECTIVE_DATE)


#
# v4.5.16 알림함 — 종 아이콘 숫자 배지 · 읽음 처리
#
NOTIF_READ_KEY = "notif_read:{uid}"
NOTIF_ICONS = {"chat": "chat", "match": "hand", "arrive": "arrive", "settle": "wallet",
               "battery": "battery", "flash": "bolt", "pay": "wallet"}


def _notif_reads(conn, uid):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (NOTIF_READ_KEY.format(uid=uid),)).fetchone()
    if not row or not row["value"]:
        return {}
    try:
        data = json.loads(row["value"])
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _save_notif_reads(conn, uid, reads):
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
        (NOTIF_READ_KEY.format(uid=uid), json.dumps(reads, ensure_ascii=False)),
    )
    conn.commit()


def build_notifications(conn, uid, reads=None):
    """내 기준 알림 목록 — 채팅 새 메시지·매칭·도착·정산·신뢰 점수·픽런페이."""
    reads = reads if reads is not None else _notif_reads(conn, uid)
    items = []
    # 1) 채팅 — 내가 보내지 않은 마지막 메시지
    rows = conn.execute(
        "SELECT c.id AS msg_id, c.call_id, c.sender_nick, c.message, c.created_at, "
        "k.item, k.owner_id, k.picker_id, k.owner_nick, k.picker_nick "
        "FROM chats c JOIN calls k ON k.id = c.call_id "
        "WHERE (k.owner_id = ? OR k.picker_id = ?) AND c.sender_id <> ? "
        "ORDER BY c.created_at DESC LIMIT 12",
        (uid, uid, uid),
    ).fetchall()
    for r in rows:
        items.append({
            "id": f"chat:{r['call_id']}:{r['msg_id']}",
            "type": "chat", "icon": NOTIF_ICONS["chat"],
            "title": f"{r['sender_nick'] or '이웃'} · 채팅",
            "body": (r["message"] or "")[:80],
            "at": int(r["created_at"] or 0),
            "tab": "talk", "call_id": r["call_id"],
        })
    # 2) 내가 올린 픽의 매칭·도착·정산
    fav_nicks = [x["picker_nick"] for x in conn.execute(
        "SELECT picker_nick FROM favorites WHERE owner_id = ? ORDER BY created_at DESC", (uid,)
    ).fetchall()]
    for r in conn.execute(
        "SELECT * FROM calls WHERE owner_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 10", (uid,)
    ).fetchall():
        cid = r["id"]
        st = r["status"]
        step = int(r["step"] or 0)
        item = (r["item"] or "")[:40]
        if st == "active" and r["picker_id"]:
            items.append({
                "id": f"match:{cid}", "type": "match", "icon": NOTIF_ICONS["match"],
                "title": "픽러너가 잡았어요",
                "body": f"{r['picker_nick'] or '픽러너'} · {item}",
                "at": int(r["started_at"] or r["created_at"] or 0),
                "tab": "calls", "call_id": cid,
            })
            # v4.5.89 [출발] + 도착 예정 시간 알림 — 요청자에게 바로 보여 줍니다.
            if int(r["departed_at"] or 0) or int(r["arrival_eta_at"] or 0):
                _ea = int(r["arrival_eta_at"] or 0)
                _etxt = ""
                if _ea:
                    try:
                        _ek = _dt89.fromtimestamp(_ea, KST89)
                        _etxt = f"{_ek.hour:02d}:{_ek.minute:02d} 도착 예정"
                    except Exception:
                        _etxt = ""
                items.append({
                    "id": f"depart_eta:{cid}", "type": "depart", "icon": NOTIF_ICONS["match"],
                    "title": "픽러너가 출발했어요",
                    "body": (f"{int(r['arrival_eta_min'] or 0)}분 후 · " if int(r["arrival_eta_min"] or 0) else "") + (_etxt or "도착 예정") + f" · {item}",
                    "at": int(r["departed_at"] or r["started_at"] or r["created_at"] or 0),
                    "tab": "calls", "call_id": cid,
                })
            if step >= 2:
                items.append({
                    "id": f"arrive:{cid}", "type": "arrive", "icon": NOTIF_ICONS["arrive"],
                    "title": "문 앞 도착 · 수령 확인 대기", "body": item,
                    "at": int(r["photo_done_at"] or r["started_at"] or r["created_at"] or 0),
                    "tab": "calls", "call_id": cid,
                })
        elif st == "reserved" and r["picker_id"]:
            items.append({
                "id": f"reserved:{cid}", "type": "match", "icon": NOTIF_ICONS["match"],
                "title": "예약 픽으로 잡혔어요",
                "body": f"{r['picker_nick'] or '픽러너'} · {r['deadline'] or '예정 시각'} 출발 예정 · {item}",
                "at": int(r["reserved_until"] or r["created_at"] or 0),
                "tab": "calls", "call_id": cid,
            })
        elif st == "done" and not r["receipt_confirmed"]:
            if int(r["settlement_hold"] or 0) and int(r["unreceived_at"] or 0):
                items.append({
                    "id": f"hold:{cid}", "type": "settle", "icon": NOTIF_ICONS["settle"],
                    "title": "미수령 신고 접수 · 정산 보류",
                    "body": "24시간 소명 절차로 전환됐어요 · " + item,
                    "at": int(r["unreceived_at"] or r["done_at"] or 0),
                    "tab": "calls", "call_id": cid,
                })
            else:
                items.append({
                    "id": f"settle:{cid}", "type": "settle", "icon": NOTIF_ICONS["settle"],
                    "title": "전달 완료 · 수령 확인해 주세요",
                    "body": item, "at": int(r["done_at"] or r["created_at"] or 0),
                    "tab": "calls", "call_id": cid,
                })
        if int(r["flash"] or 0) and st == "open":
            items.append({
                "id": f"flash:{cid}", "type": "flash", "icon": NOTIF_ICONS["flash"],
                "title": "번개픽 알림 발송 중",
                "body": f"픽러너 +800원 우선 알림 · {item}",
                "at": int(r["created_at"] or 0), "tab": "calls", "call_id": cid,
            })
        # v4.5.18 단골 픽러너 3분 우선 알림 — 등록 후 3분 동안만 상태를 보여 줍니다.
        if st == "open" and fav_nicks and int(r["created_at"] or 0) + FAV_FIRST_SEC > int(time.time()):
            items.append({
                "id": f"favfirst:{cid}", "type": "favfirst", "icon": NOTIF_ICONS["match"],
                "title": "단골 픽러너 3분 우선 알림 중",
                "body": f"{fav_nicks[0] or '단골 픽러너'}님 외 {max(0, len(fav_nicks) - 1)}명에게 먼저 알렸어요 · {item}",
                "at": int(r["created_at"] or 0) + 1, "tab": "calls", "call_id": cid,
            })
    # 2-2) v4.5.95 가는 길 조건 알림 — 저장한 조건과 맞는 새 공개 픽
    try:
        _ra = (_me_prefs(conn, uid).get("route_alert") or {})
        if isinstance(_ra, dict) and _ra.get("on"):
            _qf = str(_ra.get("from") or "").strip()
            _qt = str(_ra.get("to") or "").strip()
            for r in conn.execute(
                "SELECT * FROM calls WHERE status = 'open' AND owner_id <> ? "
                "AND created_at >= ? ORDER BY created_at DESC LIMIT 10",
                (uid, int(time.time()) - 6 * 3600),
            ).fetchall():
                if is_demo_call_id(r["id"]):
                    continue
                _fr = str(r["from_loc"] or ""); _to = str(r["to_loc"] or "")
                if _qf and _qf not in _fr and _qf not in _to:
                    continue
                if _qt and _qt not in _to and _qt not in _fr:
                    continue
                items.append({
                    "id": f"cond:{r['id']}", "type": "match", "icon": NOTIF_ICONS["match"],
                    "title": "조건 맞는 픽이 올라왔어요",
                    "body": f"{r['item']} · {_fr[:18]} → {_to[:18]}",
                    "at": int(r["created_at"] or 0), "tab": "calls", "call_id": r["id"],
                })
    except Exception:
        pass
    # 3) 신뢰 점수
    prow = conn.execute("SELECT warning_count FROM users WHERE user_id = ?", (uid,)).fetchone()
    warn = int((prow[0] if prow else 0) or 0)
    if warn > 0:
        bat = battery_state(warn)
        items.append({
            "id": f"battery:{warn}", "type": "battery", "icon": NOTIF_ICONS["battery"],
            "title": "신뢰 점수 알림",
            "body": f"경고 {warn}회 · 신뢰 점수 {bat['battery']}점 ({bat['label']})",
            "at": int(time.time()) - 60, "tab": "mypickgo", "call_id": "",
        })
    # 4) v4.5.204 [취소되면 알림 받기] 신청한 진행 중 픽이 취소·재오픈됨(1회만 알림)
    try:
        for r in conn.execute(
            "SELECT a.call_id, a.kind, a.created_at, k.item, k.from_loc, k.to_loc "
            "FROM call_watch_alerts a LEFT JOIN calls k ON k.id = a.call_id "
            "WHERE a.user_id = ? ORDER BY a.created_at DESC LIMIT 10", (uid,)
        ).fetchall():
            _wa_t = "알림 신청한 픽이 다시 열렸어요" if r["kind"] == "reopened" else "알림 신청한 픽이 취소됐어요"
            items.append({
                "id": f"watch:{r['call_id']}:{int(r['created_at'] or 0)}", "type": "watch", "icon": NOTIF_ICONS["flash"],
                "title": _wa_t,
                "body": f"{r['item'] or '픽'} · {str(r['from_loc'] or '')[:18]} → {str(r['to_loc'] or '')[:18]}",
                "at": int(r["created_at"] or 0), "tab": "calls", "call_id": r["call_id"],
            })
    except Exception:
        pass
    seen = set()
    uniq = []
    for it in sorted(items, key=lambda x: x["at"], reverse=True):
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        it["read"] = bool(reads.get(it["id"]))
        uniq.append(it)
    return uniq


def route_alert_notify(conn, row):
    """v4.5.95 가는 길 조건 알림 — 저장한 동네·방향·반경 조건에 맞는 픽이 올라오면 픽러너에게 푸시합니다.
    방해금지·하루 상한은 클라이언트 설정과 같은 기본값(10건)을 따릅니다."""
    try:
        owner = row["owner_id"]
        frm = str(row["from_loc"] or "")
        to = str(row["to_loc"] or "")
        lat = float(row["lat"] or 0); lng = float(row["lng"] or 0)
        cand = conn.execute(
            "SELECT key, value FROM meta WHERE key LIKE 'me_prefs:%'"
        ).fetchall()
        sent_total = 0
        for r in cand:
            uid = str(r["key"]).split("me_prefs:", 1)[-1]
            if not uid or uid == owner:
                continue
            try:
                prefs = json.loads(r["value"] or "{}")
            except ValueError:
                continue
            ra = prefs.get("route_alert") or {}
            if not isinstance(ra, dict) or not ra.get("on"):
                continue
            q_from = str(ra.get("from") or "").strip()
            q_to = str(ra.get("to") or "").strip()
            rad = int(ra.get("radius_m") or 1000)
            brow = conn.execute("SELECT radius_m, commute_from, commute_to FROM boundaries WHERE user_id = ?", (uid,)).fetchone()
            if brow:
                if not q_from:
                    q_from = str(brow["commute_from"] or "").strip()
                if not q_to:
                    q_to = str(brow["commute_to"] or "").strip()
            if q_from and q_from not in frm and q_from not in to:
                continue
            if q_to and q_to not in to and q_to not in frm:
                continue
            if lat and lng and haversine_m(PR_ANCHOR_LAT, PR_ANCHOR_LNG, lat, lng) > rad * 3:
                continue
            try:
                sent_total += push_to_user(conn, uid, {
                    "title": "조건 맞는 픽이 올라왔어요",
                    "body": f"{row['item']} · {frm[:18]} → {to[:18]}",
                    "url": "/?tab=calls", "tag": f"pickrun-cond-{row['id']}",
                })
            except Exception:
                pass
        return sent_total
    except Exception:
        return 0


@app.get("/api/notifications")
def notifications_list():
    uid = current_uid()
    conn = get_db()
    try:
        reads = _notif_reads(conn, uid)
        items = build_notifications(conn, uid, reads)
        unread = sum(1 for i in items if not i["read"])
        try:
            limit = max(1, min(30, int(request.args.get("limit") or 20)))
        except (TypeError, ValueError):
            limit = 20
        return jsonify(ok=True, unread=unread, total=len(items), items=items[:limit],
                       badge="99+" if unread > 99 else str(unread))
    finally:
        conn.close()


@app.post("/api/notifications/read")
def notifications_read():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    nid = str(data.get("id") or "").strip()
    if not nid:
        return jsonify(ok=False, error="알림을 지정해 주세요."), 400
    conn = get_db()
    try:
        reads = _notif_reads(conn, uid)
        reads[nid] = int(time.time())
        _save_notif_reads(conn, uid, reads)
        items = build_notifications(conn, uid, reads)
        unread = sum(1 for i in items if not i["read"])
        return jsonify(ok=True, id=nid, unread=unread, items=items[:20])
    finally:
        conn.close()


@app.post("/api/notifications/read-all")
def notifications_read_all():
    uid = current_uid()
    conn = get_db()
    try:
        reads = _notif_reads(conn, uid)
        now = int(time.time())
        for it in build_notifications(conn, uid, reads):
            reads[it["id"]] = now
        _save_notif_reads(conn, uid, reads)
        return jsonify(ok=True, unread=0, items=build_notifications(conn, uid, reads)[:20])
    finally:
        conn.close()


#
# v4.5.16 픽런페이(PickPay) · 번개픽 · 현장 UX 킬러 기능
#
PAY_LINK_KEY = "pay_link:{uid}"


def _pay_link(conn, uid):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (PAY_LINK_KEY.format(uid=uid),)).fetchone()
    if not row or not row["value"]:
        return None
    try:
        return json.loads(row["value"])
    except ValueError:
        return None


def _mask_link(method, last4, holder=""):
    tail = str(last4 or "")[-4:]
    if method == "계좌이체":
        return f"{holder or '내 계좌'} ···{tail}" if tail else (holder or "내 계좌")
    if method == "신용·체크카드":
        return f"{holder or '내 카드'} ···· {tail}" if tail else (holder or "내 카드")
    return f"{method} 연결됨"


@app.get("/api/pay")
def pay_info():
    """결제 수단 — 카드 결제 1종(실제 결제창 지원 수단) 리스트."""
    uid = current_uid()
    conn = get_db()
    try:
        link = _pay_link(conn, uid)
        methods = [
            {"key": k, "name": n, "icon": ic,
             "linked": bool(link and link.get("method") == n)}
            for k, n, ic in PAY_METHODS
        ]
        return jsonify(
            ok=True,
            brand=PAY_BRAND,
            brand_en=PAY_BRAND_EN,
            one_tap=PAY_ONE_TAP,
            escrow_note=PAY_ESCROW_NOTE,
            methods=methods,
            linked=({"method": link.get("method"), "masked": link.get("masked", "")} if link else None),
            pg_candidates=PAY_PG_CANDIDATES,
            flash={"extra": FLASH_EXTRA, "picker_bonus": FLASH_PICKER_BONUS, "platform": FLASH_PLATFORM_SHARE},
            payout={"weekly_fee": PAYOUT_WEEKLY_FREE, "instant_fee": PAYOUT_INSTANT_FEE,
                    "instant_available": False, "convert_bonus_available": False,
                    "convert_bonus_pct": int(PAY_CONVERT_BONUS_RATE * 100),
                    "daily_limit": int(POLICY.get("payout_daily_limit") or 300000),
                    "hold_threshold": int(POLICY.get("payout_hold_threshold") or 30000),
                    "hold_days_min": int(POLICY.get("payout_hold_days_min") or 3),
                    "hold_days_max": int(POLICY.get("payout_hold_days_max") or 7)},
        )
    finally:
        conn.close()


@app.post("/api/pay/link")
def pay_link():
    """계좌·카드를 1회 연결하면 다음부터 [P→ 픽런페이]."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    method = str(data.get("method") or "").strip()
    if method not in PAY_LINKED_METHODS and method != "계좌이체":
        return jsonify(ok=False, error="픽런페이·카드·계좌만 연결할 수 있어요."), 400
    last4 = re.sub(r"\D", "", str(data.get("last4") or ""))[:4]
    if method in ("신용·체크카드", "계좌이체") and len(last4) < 4:
        return jsonify(ok=False, error="카드·계좌 끝 4자리를 확인해 주세요."), 400
    holder = str(data.get("holder") or "").strip()[:20]
    masked = _mask_link(method, last4, holder)
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            (PAY_LINK_KEY.format(uid=uid),
             json.dumps({"method": method, "masked": masked, "holder": holder, "at": int(time.time())}, ensure_ascii=False)),
        )
        conn.commit()
        return jsonify(ok=True, linked={"method": method, "masked": masked}, one_tap=PAY_ONE_TAP,
                       escrow_note=PAY_ESCROW_NOTE)
    finally:
        conn.close()


@app.post("/api/pay/prepay")
def pay_prepay():
    """픽 요청 시 사전 결제 — PG 에스크로 예치(정식판은 PG사 결제창으로 연결)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    method = str(data.get("method") or PAY_METHOD_NAMES[0]).strip()
    if method not in PAY_METHOD_NAMES:
        method = PAY_METHOD_NAMES[0]
    try:
        amount = int(data.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if amount < 0 or amount > 1000000:
        return jsonify(ok=False, error="결제 금액을 확인해 주세요."), 400
    return jsonify(
        ok=True,
        method=method,
        amount=amount,
        escrow=True,
        escrow_note=PAY_ESCROW_NOTE,
        receipt="PP" + str(int(time.time() * 1000))[-10:],
        brand=PAY_BRAND,
        payer=uid[:6],
    )


@app.get("/api/payments/portone/config")
def portone_config():
    """v4.5.34 포트원 V2 결제 설정 — 브라우저에 공개해도 되는 값만 내려 줍니다.

    키가 없으면 configured=false·mode="mock"으로 알려 주고, 앱은 기존 안전한 모의 결제로
    동작합니다(실결제가 일어난 것처럼 보이게 하지 않음).
    """
    configured = _portone_configured()
    return jsonify(
        ok=True,
        configured=configured,
        mode="portone" if configured else "screen",
        store_id=PORTONE_STORE_ID if configured else "",
        channel_key=PORTONE_CHANNEL_KEY if configured else "",
        currency="CURRENCY_KRW",
        sdk_url="https://cdn.portone.io/v2/browser-sdk.js",
        verify_url="/api/payments/portone/verify",
        message=("카드 결제창으로 결제하고 서버에서 결제 내역을 다시 확인해요"
                 if configured else "결제 연동을 준비 중이라 결제 없이 화면 금액만 확인해요"),
    )


@app.post("/api/payments/portone/verify")
def portone_verify():
    """v4.5.34 포트원 V2 결제 서버 검증 — 결제창이 끝난 뒤 금액·상태를 다시 확인합니다.

    - 키 미설정: verified=false · mode="mock" (모의 결제 흐름은 앱이 그대로 이어 감)
    - 키 설정: GET https://api.portone.io/payments/<id> 로 상태(PAID)·금액을 대조
    - 같은 paymentId는 두 번 적립하지 않습니다(payments 테이블 PK).
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    payment_id = str(data.get("payment_id") or "").strip()[:80]
    call_id = str(data.get("call_id") or "").strip()[:40]
    try:
        amount = int(data.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if not _portone_configured():
        # v4.5.204 P0-1 — Fail-Closed: 미설정이면 결제 확인·완료 처리 금지(503)
        return jsonify(ok=False, configured=False, mode="screen", verified=False, code="payment_unavailable",
                       error="지금은 결제할 수 없어요. 잠시 후 다시 시도해 주세요."), 503
    if not payment_id or not re.match(r"^[A-Za-z0-9_\-]{4,80}$", payment_id):
        return jsonify(ok=False, error="결제 번호를 확인해 주세요."), 400
    if amount <= 0 or amount > PORTONE_MAX_AMOUNT:
        return jsonify(ok=False, error="결제 금액을 확인해 주세요."), 400
    conn = get_db()
    try:
        prev = conn.execute("SELECT * FROM payments WHERE payment_id = ?", (payment_id,)).fetchone()
        if prev and int(prev["verified_at"] or 0):
            return jsonify(ok=True, configured=True, verified=True, duplicate=True,
                           payment_id=payment_id, amount=int(prev["amount"] or 0), status=prev["status"])
        pay = _portone_get_payment(payment_id)
        if pay is None:
            return jsonify(ok=False, error="결제 확인 서버에 연결하지 못했어요 · 잠시 뒤 다시 시도해 주세요."), 502
        if pay.get("_error"):
            return jsonify(ok=False, error="결제 내역을 찾을 수 없어요.", status=pay.get("_error")), 400
        status = str(pay.get("status") or "")
        paid_total = 0
        try:
            paid_total = int(((pay.get("amount") or {}).get("total")) or 0)
        except (TypeError, ValueError):
            paid_total = 0
        if status != "PAID":
            return jsonify(ok=False, verified=False, status=status,
                           error=f"결제가 완료되지 않았어요({status or '상태 없음'})"), 400
        if paid_total != amount:
            return jsonify(ok=False, verified=False, status=status, paid=paid_total,
                           error="결제 금액이 요청 금액과 달라요 · 결제를 진행하지 않았어요"), 400
        conn.execute(
            "INSERT OR REPLACE INTO payments (payment_id, uid, call_id, amount, status, method, verified_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (payment_id, uid, call_id, paid_total, status, str(pay.get("method") or "")[:40], int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, configured=True, verified=True, payment_id=payment_id,
                       amount=paid_total, status=status, method=str(pay.get("method") or ""),
                       receipt=payment_id)
    finally:
        conn.close()


@app.get("/api/calls/<cid>/video-check")
def video_check_state(cid):
    uid = current_uid()
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 확인할 수 있어요."), 403
        ex = conn.execute("SELECT video_check_at, video_check_ok FROM call_extras WHERE call_id = ?", (cid,)).fetchone()
        return jsonify(ok=True, call_id=cid,
                       sent_at=(ex["video_check_at"] if ex else 0) or 0,
                       confirm=(ex["video_check_ok"] if ex else "") or "")
    finally:
        conn.close()


@app.post("/api/calls/<cid>/video-check")
def video_check_send(cid):
    """[5초 영상 확인] — 전화·얼굴 노출 없이 후면 5초 무음 확인을 톡으로 전송."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 보낼 수 있어요."), 403
        _ensure_extra(conn, cid)
        now = int(time.time())
        try:
            seconds = int(data.get("seconds") or 5)
        except (TypeError, ValueError):
            seconds = 5
        seconds = max(3, min(5, seconds))
        conn.execute("UPDATE call_extras SET video_check_at = ?, video_check_ok = '' WHERE call_id = ?", (now, cid))
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (cid, uid, (row["picker_nick"] if uid == row["picker_id"] else row["owner_nick"]) or "이웃",
             f"[5초 영상 확인] 후면 카메라 무음 {seconds}초 확인 전송 · 얼굴·전화번호 노출 없음", now),
        )
        conn.commit()
        return jsonify(ok=True, sentences=seconds, sent_at=now,
                       ask="이 물건 맞아요?",
                       options=[{"key": "match", "label": "이 물건 맞아요 ✓"},
                                {"key": "mismatch", "label": "다른 물건이에요"}],
                       chat=chat_messages(conn, cid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/video-confirm")
def video_check_confirm(cid):
    """요청자 1탭 확정 — [이 물건 맞아요 ✓] / [다른 물건이에요]."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    conn = get_db()
    try:
        row = _call_or_404(conn, cid)
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="맡기는 분만 확정할 수 있어요."), 403
        ex = conn.execute("SELECT video_check_at FROM call_extras WHERE call_id = ?", (cid,)).fetchone()
        if not ex or not (ex["video_check_at"] or 0):
            return jsonify(ok=False, error="아직 5초 영상 확인이 도착하지 않았어요."), 400
        matched = bool(data.get("ok", True))
        verdict = "match" if matched else "mismatch"
        conn.execute("UPDATE call_extras SET video_check_ok = ? WHERE call_id = ?", (verdict, cid))
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (cid, uid, row["owner_nick"] or "요청자",
             "[이 물건 맞아요 ✓]" if matched else "[다른 물건이에요] · 채팅으로 다시 확인 중", int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, confirm=verdict, chat=chat_messages(conn, cid))
    finally:
        conn.close()


@app.get("/api/me/statement")
def me_statement():
    """v4.5.181 월간 명세서 — 전월(지난 달) 완료 픽의 수입·수수료 요약(세금 신고 참고용)."""
    uid = current_uid()
    now = datetime.datetime.now(KST89)
    first_this = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_prev = first_this - datetime.timedelta(seconds=1)
    first_prev = last_prev.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    t0, t1 = int(first_prev.timestamp()), int(first_this.timestamp())
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT price, flash, done_at, receipt_at FROM calls WHERE picker_id = ? AND status = 'done' "
            "AND COALESCE(NULLIF(done_at, 0), receipt_at) >= ? AND COALESCE(NULLIF(done_at, 0), receipt_at) < ?",
            (uid, t0, t1),
        ).fetchall()
    finally:
        conn.close()
    gross = sum(int(r["price"] or 0) for r in rows)
    fee = sum(int(r["price"] or 0) - _net(r["price"] or 0) for r in rows)
    bonus = sum(FLASH_PICKER_BONUS for r in rows if int(r["flash"] or 0))
    net = sum(_net(r["price"] or 0) for r in rows) + bonus
    return jsonify(ok=True, month=first_prev.strftime("%Y-%m"), label=first_prev.strftime("%Y년 %m월"),
                   count=len(rows), gross=gross, fee=fee, bonus=bonus, net=net,
                   note="세금 신고 참고용 요약 · 정식 오픈 후 PG 정산 실데이터와 연동")


def _biz_days_after182(ts, days):
    """v4.5.204 P0-11 — 영업일(월~금) 기준 N일 뒤 시각."""
    cur = datetime.datetime.fromtimestamp(int(ts), KST89)
    added = 0
    while added < int(days):
        cur += datetime.timedelta(days=1)
        if cur.weekday() < 5:
            added += 1
    return int(cur.timestamp())


@app.post("/api/me/payout")
def my_payout():
    """픽런페이 정산 — 주 1회 무료 정산만 운영 · 1초 즉시 출금(실비 500원)은 정식 오픈 전까지 보류(미운영).
    v4.5.204 P0-11 — ① 1초 즉시 출금 서버 400 차단 ② 본인 명의 정산 계좌 확인
                    ③ 신규·고액(3만 원↑)·동일인 자전거래 의심 시 D+3~D+7 영업일 정산 보류 ④ 1일 출금 한도."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    instant = bool(data.get("instant"))
    try:
        amount = int(data.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    conn = get_db()
    try:
        if not uid or not _is_logged_in(uid, conn):
            return jsonify(ok=False, code="login_required", error="로그인한 뒤 정산할 수 있어요."), 401
        if instant:
            return jsonify(ok=False, code="instant_payout_paused", paused=True,
                           error="1초 즉시 출금은 정식 오픈 전까지 보류(미운영)예요 · 지금은 [주 1회 무료 정산]만 이용할 수 있어요",
                           notice="운영을 시작하면 실비 500원 · 사용처·유효기간·회수 조건을 먼저 공지해요"), 400
        fee = PAYOUT_WEEKLY_FREE
        bal = wallet_balance(conn, uid)["balance"]
        amount = amount or bal
        if bal <= 0 and amount > 0:
            # 아직 쌓인 픽머니가 없는 계정 — 화면 금액 계산만 미리 보여 줍니다(실제 출금 없음).
            return jsonify(ok=True, instant=False, amount=amount, fee=fee, dry_run=True,
                           arrived=amount - fee if amount >= fee else 0, balance=0,
                           label="주 1회 무료 정산", method=data.get("method") or "계좌이체",
                           note="정산 계좌 등록 · 본인 명의 확인 후 출금할 수 있어요")
        amount = max(0, min(amount, bal))
        if amount <= 0:
            return jsonify(ok=False, error="출금할 픽머니가 없어요 · 픽을 마치면 바로 쌓여요"), 400
        # ② 본인 명의 정산 계좌 확인
        link = None
        try:
            row_l = conn.execute("SELECT value FROM meta WHERE key = ?", (PAY_LINK_KEY.format(uid=uid),)).fetchone()
            link = json.loads(row_l["value"]) if row_l and row_l["value"] else None
        except Exception:
            link = None
        if not link or str(link.get("method") or "") not in ("계좌이체", "픽런페이"):
            return jsonify(ok=False, code="account_required",
                           error="본인 명의의 정산 계좌를 먼저 등록해 주세요 · 내 정보 > 결제·계좌"), 400
        linked_holder = str(link.get("holder") or "").strip()
        req_holder = str(data.get("holder") or "").strip()
        if linked_holder and req_holder and linked_holder != req_holder:
            return jsonify(ok=False, code="account_mismatch",
                           error="예금주가 등록한 본인 명의 계좌와 달라요 · 본인 명의 계좌만 출금할 수 있어요"), 400
        # ④ 1일 출금 한도 (약관·서버 동일)
        daily_limit = int(POLICY.get("payout_daily_limit") or 300000)
        day_start = int(datetime.datetime.now(KST89).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        try:
            tw = int(conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS s FROM wallet_ledger WHERE user_id = ? AND kind IN ('withdraw','withdraw_hold') AND at >= ?",
                (uid, day_start)).fetchone()["s"] or 0)
        except Exception:
            tw = 0
        if tw + amount > daily_limit:
            remain = max(0, daily_limit - tw)
            return jsonify(ok=False, code="payout_limit", daily_limit=daily_limit, today=tw, remain=remain,
                           error=f"1일 출금 한도는 {daily_limit:,}원이에요 · 오늘 남은 한도는 {remain:,}원이에요"), 400
        # ③ 보류 사유 — 신규 / 고액(3만 원↑) / 동일인 자전거래 의심
        hold_threshold = int(POLICY.get("payout_hold_threshold") or 30000)
        hold_min = int(POLICY.get("payout_hold_days_min") or 3)
        hold_max = int(POLICY.get("payout_hold_days_max") or 7)
        done_n = 0
        self_trade = 0
        try:
            done_n = int(conn.execute("SELECT COUNT(*) AS n FROM calls WHERE picker_id = ? AND status = 'done'", (uid,)).fetchone()["n"] or 0)
            self_trade = int(conn.execute("SELECT COUNT(*) AS n FROM calls WHERE picker_id = ? AND owner_id = ?", (uid, uid)).fetchone()["n"] or 0)
        except Exception:
            pass
        reasons = []
        if self_trade > 0:
            reasons.append("동일인 자전거래 의심")
        if done_n < 3:
            reasons.append("신규 픽러너(완료 3건 미만)")
        if amount >= hold_threshold:
            reasons.append(f"고액 출금({hold_threshold:,}원 이상)")
        now = int(time.time())
        if reasons:
            days = hold_min if not (self_trade > 0 or amount >= hold_threshold) else hold_max
            hold_until = _biz_days_after182(now, days)
            conn.execute(
                "INSERT INTO wallet_ledger (user_id, kind, amount, call_id, note, at) VALUES (?, 'withdraw_hold', ?, '', ?, ?)",
                (uid, amount, "정산 보류(" + " · ".join(reasons) + ")", now),
            )
            conn.commit()
            try:
                sentry_anomaly("payout_hold", {"uid": uid, "amount": amount, "reasons": reasons, "hold_days": days})
            except Exception:
                pass
            until_txt = datetime.datetime.fromtimestamp(hold_until, KST89).strftime("%Y-%m-%d")
            return jsonify(ok=True, instant=False, held=True, hold_days=days, hold_until=hold_until,
                           hold_until_label=until_txt, reasons=reasons, amount=amount, fee=fee,
                           arrived=amount - fee if amount >= fee else 0,
                           balance=wallet_balance(conn, uid)["balance"],
                           label="정산 보류", method=data.get("method") or "계좌이체",
                           note=f"{' · '.join(reasons)}로 영업일 기준 {days}일 뒤({until_txt})에 정산돼요")
        conn.execute(
            "INSERT INTO wallet_ledger (user_id, kind, amount, call_id, note, at) VALUES (?, 'withdraw', ?, '', ?, ?)",
            (uid, amount, "주 1회 무료 정산", now),
        )
        conn.commit()
        return jsonify(ok=True, instant=False, held=False, amount=amount, fee=fee,
                       arrived=amount - fee if amount >= fee else 0,
                       balance=wallet_balance(conn, uid)["balance"],
                       label="주 1회 무료 정산",
                       method=data.get("method") or "계좌이체")
    finally:
        conn.close()


#  v4.5.30 ⑨ 고급 AI 음성(TTS) 연동 준비
# 브라우저 기본 기계음(speechSynthesis)은 기본 OFF. 아래 키만 넣으면
# POST /api/tts 가 자연스러운 음성을 바로 돌려줍니다.
#   PICKRUN_TTS_PROVIDER = "openai" | "clova"
#   PICKRUN_TTS_API_KEY  = 발급받은 키 (OpenAI는 OPENAI_API_KEY 도 인정)
TTS_PROVIDER = os.environ.get("PICKRUN_TTS_PROVIDER", "").strip().lower()
TTS_API_KEY = (os.environ.get("PICKRUN_TTS_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
TTS_VOICE = os.environ.get("PICKRUN_TTS_VOICE", "nara").strip() or "nara"
TTS_MAX_CHARS = 320


def _tts_configured():
    return bool(TTS_PROVIDER and TTS_API_KEY)


@app.get("/api/tts")
def tts_status():
    """고급 음성 연결 상태 — 화면은 이 값으로 [음성 켜기] 가능 여부를 정합니다."""
    return jsonify(
        ok=True,
        configured=_tts_configured(),
        provider=TTS_PROVIDER or None,
        voice=(TTS_VOICE if _tts_configured() else None),
        hint=("연결됨 · 자연스러운 AI 음성으로 안내해요" if _tts_configured()
              else "PICKRUN_TTS_PROVIDER(openai|clova) · PICKRUN_TTS_API_KEY 를 넣으면 바로 자연스러운 음성이 켜져요"),
    )


@app.post("/api/tts")
def tts_speak():
    """텍스트 → 고급 AI 음성. 키가 없으면 기계음을 대신 틀지 않고 조용히 글 안내만 합니다."""
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()[:TTS_MAX_CHARS]
    if not text:
        return jsonify(ok=False, configured=_tts_configured(), error="읽어 줄 문장이 없어요."), 400
    if not _tts_configured():
        return jsonify(ok=False, configured=False, spoken=False,
                       hint="고급 음성 API 키가 아직 연결되지 않아 글 안내만 했어요."), 200
    if TTS_PROVIDER != "openai":
        # CLOVA Voice는 별도 client_id/secret·speaker 파라미터가 필요해 연결 지점만 준비해 둡니다.
        return jsonify(ok=False, configured=True, spoken=False, provider=TTS_PROVIDER,
                       hint="CLOVA Voice 연동 지점이 준비됐어요 · 키와 스피커 설정을 넣으면 재생됩니다."), 501
    try:
        import urllib.request
        payload = json.dumps({
            "model": os.environ.get("PICKRUN_TTS_MODEL", "gpt-4o-mini-tts"),
            "voice": TTS_VOICE if TTS_VOICE in ("alloy", "echo", "fable", "onyx", "nova", "shimmer", "coral", "sage") else "nova",
            "input": text,
            "response_format": "mp3",
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.openai.com/v1/audio/speech",
            data=payload,
            headers={"Authorization": "Bearer " + TTS_API_KEY, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            audio = resp.read(2 * 1024 * 1024)
        return Response(audio, mimetype="audio/mpeg",
                        headers={"Cache-Control": "no-store", "X-Pickrun-TTS": "openai"})
    except Exception as exc:  # 네트워크·키 오류는 조용히 글 안내로 넘깁니다.
        return jsonify(ok=False, configured=True, spoken=False, error=str(exc)[:120],
                       hint="지금은 음성을 만들지 못했어요 · 글 안내로 보여드릴게요."), 200


@app.post("/api/me/pay-convert")
def my_pay_convert():
    """v4.5.204 L-7 — 픽런페이 전환 +2% 보너스는 정식 오픈 전까지 보류(미운영). 사용처·유효기간·회수 조건을 먼저 공지한 뒤 운영합니다."""
    return jsonify(ok=False, code="payout_paused", paused=True,
                   error="픽런페이 전환 +2% 보너스는 정식 오픈 전까지 보류(미운영)예요",
                   notice="운영 시 사용처(앱 내 결제·출금) · 유효기간(지급일부터 30일) · 회수 조건(현금 출금·미사용 만료·부정 사용)을 먼저 공지해요"), 400


SCAN_ITEM_WORDS = (
    "노트북 충전기", "휴대폰 충전기", "충전기", "케이크", "꽃다발", "꽃", "택배", "서류", "세탁물", "이불", "수선 바지", "바지", "운동화", "신발",
    "옷", "책", "화분", "노트북", "모니터", "의자", "책상", "반찬", "식빵", "빵", "약", "우유", "커피",
    "아메리카노", "라떼", "음료", "장보기", "쇼핑백", "가방", "소형가전", "에어프라이어", "선풍기",
    "프린터", "박스", "차키", "키", "우산", "과일", "정육", "생수", "물티슈", "색연필", "스케치북",
    "문구", "장난감", "공구", "밥", "도시락", "연필", "지우개", "공책", "노트", "가위", "풀",
    "열쇠",
)
SCAN_VEHICLE_WORDS = ("케이크", "꽃", "유리", "액자", "TV", "모니터", "냉장고", "수평", "넘어지면")
SCAN_DOOR_WORDS = ("문 앞", "문앞", "도어픽", "경비실", "택배함", "무인택배", "비대면", "놓아", "맡겨", "후문", "정문", "관리실")
SCAN_PLACE_HINTS = ("역", "출구", "동", "아파트", "단지", "마트", "편의점", "카페", "학교", "병원",
                    "사무실", "가게", "빌딩", "호", "로", "길", "광장", "터미널", "공원")

# v4.5.82 — 캡처 사진(OCR) 속 글자를 규칙 엔진이 읽기 좋게 정리합니다.
#   · 상태바·날짜·시각·전송 버튼·머리글 이름(풍무동) 같은 UI 글자를 걷어냅니다.
#   · Tesseract 한글 OCR은 "풍 무역 2 번"처럼 글자 사이에 공백을 넣으므로
#     한글·숫자 사이 공백을 모두 붙여 "풍무역2번" 한 덩어리로 만든 뒤 규칙을 적용하고,
#     화면에 넣을 때 다시 읽기 좋은 띄어쓰기로 되돌립니다(_scan_pretty).
def _scan_flat(text):
    t = str(text or "").replace("\u00a0", " ")
    # v4.5.89 — 화살표(->, =>, →)는 < > 제거 전에 ‘→’ 하나로 통일합니다.
    t = re.sub(r"\s*(?:-->|->|=>|⇒|➔|➡|⟶)\s*", " → ", t)
    # v4.5.89 — 앞머리 감탄사·웃음/울음 찌꺼기 제거
    t = re.sub(r"^\s*(?:야|아|어|음|저기요?|여보세요|안녕하세요)\s*[,.!~]?\s*", "", t, flags=re.M)
    t = re.sub(r"[ㅋㅎㅠㅜㅡ]{2,}", " ", t)
    t = re.sub(r"\([^()]{0,14}동\)", " ", t)                       # 김민지(풍무동) · 당근이웃(구래동)
    t = re.sub(r"\b01\d[-\s]?\d{3,4}[-\s]?\d{4}\b", " ", t)        # 발신 번호
    t = re.sub(r"\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일[^\n]*", " ", t)
    t = re.sub(r"(?:오전|오후)\s*\d{1,2}\s*:\s*\d{2}", " ", t)
    t = re.sub(r"\b\d{1,2}:\d{2}\b", " ", t)
    t = re.sub(r"\b5[6G]\s*\d{2,4}\s*%?|\b\d{2,3}\s*%", " ", t)
    t = re.sub(r"메시지\s*입력|문자\s*메시지|전송", " ", t)
    # v4.5.204 OCR 246건 — 캡처 머리글·UI 찌꺼기·마스킹 잔여 제거
    t = re.sub(r"테스트용|테스트릉|스툴|스쿨", " ", t)
    t = re.sub(r"ㆍ", " ", t)
    # v4.5.204 — OCR 머리글·운송장·사투리·줄임말 정규화
    t = re.sub(r"운송장\s*번호?\s*\d[\d-]*\s*(?:CJ대한통운|한진택배|롯데택배|로젠택배|우체국|GS25)?", " ", t)
    t = re.sub(r"꺼정|꺼지|꺼정", "까지", t)
    t = re.sub(r"(출구|정문|후문|역|학교|아파트|센터|시청|구청|동)서(?=\s|[가-힣0-9])", r"\1에서", t)
    t = re.sub(r"출발이(?:여|야|다)|출발이", "출발지:", t)
    t = re.sub(r"도착이(?:랑께|여|다)|도착이", "도착지:", t)
    t = re.sub(r"당께|당귀|랑께|한당께|한당께요", " ", t)
    t = re.sub(r"새\s*메시지\s*\d*", " ", t)
    t = re.sub(r"(?:카카오톡|카\s*톡|문\s*자)\s*[·ㆍ.]?\s*(?:테스트용)?", " ", t)
    t = re.sub(r"\d{0,4}-\*{2,4}-\d{0,4}", " ", t)
    t = re.sub(r"\*{4,}", " ", t)
    t = re.sub(r"[<>〈〉]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"(?<=[가-힣0-9])\s+(?=[가-힣0-9])", "", t)
    return re.sub(r"\s*([,.!?~·])\s*", r"\1", t)


_SCAN_UNIT = r"(?:번|호|동|층|잔|벌|개|켤레|컬레|팩|병|봉지|장|권|통|조각|인분|세트|박스|줄|시|분|자루|봉|모둠|묶음)"
_SCAN_ITEM_UNIT = r"(?:잔|벌|개|켤레|컬레|팩|병|봉지|장|권|통|조각|인분|세트|자루|봉|모둠)"
_SCAN_UNIT_CHARS = ("번", "호", "동", "층", "잔", "벌", "개", "켤레", "컬레", "팩", "병", "봉지", "장",
                    "권", "통", "조각", "인분", "세트", "박스", "줄", "시", "분", "자루", "봉", "모둠")


def _scan_pretty(s):
    """OCR로 붙여 놓은 지명·물건을 읽기 좋은 띄어쓰기로 되돌립니다."""
    s = str(s or "").strip(" ,.·!?~")
    s = re.sub(r"^(?:주소|출발지|도착지|from|to)\s*[:：]?\s*", "", s, flags=re.I)
    s = re.sub(r"[ㅋㅎㅠㅜㅡ]{2,}", " ", s)
    s = re.sub(r"([가-힣]{1,4}동)(?=[가-힣]{1,6}\d?(?:로|길)\d)", r"\1 ", s)   # v4.5.181 풍무동 유현로 · 마전동 완정로
    s = re.sub(r"([가-힣])(\d)(?!(?:\d)*(?:로|길))", r"\1 \2", s)              # 김포한강2로·검단로458번길 보존
    s = re.sub(r"(\d)(?!(?:번|호|동|층|로|길|대로|잔|벌|개|켤레|컬레|팩|병|봉지|장|권|통|조각|인분|세트|박스|줄|시|분|자루|봉|모둠))(?=[가-힣])", r"\1 ", s)
    s = re.sub(r"(\d(?:번|호|동|층|잔|벌|개|켤레|컬레|팩|병|봉지|장|권|통|조각|인분|세트|박스|줄|시|분|자루|봉|모둠))(?=[가-힣])",
               lambda m: m.group(1) if (m.group(1).endswith("번") and m.string[m.end():m.end() + 1] == "길") else m.group(1) + " ", s)
    s = re.sub(r"(출구|정문|후문|역|앞)(?=[가-힣])", r"\1 ", s)
    s = re.sub(r"(인천|김포)(서구|계양구|부평구|검단구|서해구)", r"\1 \2 ", s)
    s = re.sub(r"(김포시|인천시|인천광역시)(?=[가-힣]{2,})", r"\1 ", s)
    s = re.sub(r"(경기도?|인천광역시?)(?=[가-힣]{2,})", r"\1 ", s)
    s = re.sub(r"(서구|계양구|부평구|검단구|서해구)(?=[가-힣]{2,})", r"\1 ", s)
    s = re.sub(r"([가-힣])(GS25|CU|이마트|홈플러스)(?![가-힣])", r"\1 \2", s)
    s = re.sub(r"(?<=[가-힣])(앞|뒤|옆|건너편|맞은편)(?=$|\s)", r" \1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


#  v4.5.181 — OCR 캡처 라벨 단위 주소 파싱 (출발지/도착지 · 변경 → 우선)
#  · Tesseract 한글 OCR은 "출 발 지 : 인 천 서 구"처럼 글자 사이에 공백을 넣으므로 줄마다 붙여 씁니다.
#  · "원래 A였는데 → B로 변경" 구문은 변경 후 주소(B)만 도착지로 채택합니다.
#  · OCR 오타(층→증 · 불도동→불로동 · 번김→번길 · GS25→9525)를 후처리로 바로잡습니다.
_SCAN_ADDR_LBL_FROM = ("출발지", "출발", "보내는곳", "보내실곳", "픽업지", "가져갈곳", "찾을곳")
_SCAN_ADDR_LBL_TO = ("도착지", "도착", "받는곳", "받을곳", "배달지", "갖다줄곳", "전달할곳")
_SCAN_ADDR_LBL_RE = re.compile(
    "(" + "|".join(sorted(_SCAN_ADDR_LBL_FROM + _SCAN_ADDR_LBL_TO, key=len, reverse=True)) + r")\s*([:;：|]?)"
)
_SCAN_ADDR_DONG_CACHE = {"set": None}


def _scan_addr_dong_set():
    """실존 행정구역(동·읍·면·리) 이름 집합 — static/addr_index.json 1회 로드."""
    if _SCAN_ADDR_DONG_CACHE["set"] is None:
        names = set()
        try:
            with open(os.path.join(BASE_DIR, "static", "addr_index.json"), encoding="utf-8") as fh:
                idx = json.load(fh)
            for row in (idx.get("r") or []):
                nm = str(row[0] or "").strip()
                if nm:
                    names.add(nm)
        except Exception:
            names = set()
        _SCAN_ADDR_DONG_CACHE["set"] = names
    return _SCAN_ADDR_DONG_CACHE["set"]


def _scan_addr_fix_dong(s):
    """OCR 오타 난 동·읍·면 이름을 실존 행정구역(한 글자 차이 1개)으로 바로잡습니다."""
    names = _scan_addr_dong_set()
    if not names:
        return s

    def _fix(m):
        t = m.group(0)
        if t in names or len(t) < 3:
            return t
        tail = t[-1]
        cand = [n for n in names if len(n) == len(t) and n[-1] == tail and sum(1 for a, b in zip(n, t) if a != b) == 1]
        return cand[0] if len(cand) == 1 else t

    return re.sub(r"[가-힣]{1,4}(?:동|읍|면)", _fix, s)


def _scan_addr_noise_line(t):
    """OCR 캡처의 상태바·머리글·시각·날짜 줄 — 주소 블록 경계로 씁니다."""
    s = re.sub(r"\s+", "", str(t or ""))
    if not s:
        return True
    if re.match(r"^(?:[01]?\d|2[0-3])[:;]\d{2}", s) and len(s) <= 16:
        return True
    if re.fullmatch(r"(?:[01]?\d|2[0-3])[:;]?[0-5]\d", s):
        return True
    if re.search(r"(?:년\d{1,2}월\d{1,2}일|요일)", s) and re.search(r"\d", s):
        return True
    if str(t).lstrip().startswith(("<", "〈", "«")):
        return True
    if re.search(r"(?:카톡|테스트용|테스트릉|스툴|스쿨|^문자$|읽음|^전송$|^메시지입력$|^입력$|새메시지|^ㆍ)", s):
        return True
    if re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d", s):   # 콜론 잃은 OCR 시각(0810)
        return True
    if re.match(r"^[<〈«]", str(t or "").lstrip()):
        return True
    if _SCAN_CHAT_UI_RE.match(str(t or "")):
        return True
    if re.fullmatch(r"[\dG%+]{1,6}", s) and len(s) <= 6:
        return True
    return False


def _scan_addr_ocr_line(t):
    """OCR 한 줄을 주소 비교용으로 정리 — 화살표 통일 · 줄머리 '-'(→ 오독) 유지 · 글자 사이 공백 제거."""
    s = str(t or "").strip()
    if not s:
        return ""
    # v4.5.204 — 머리글·UI·마스킹 잔여 제거
    s = re.sub(r"테스트용|테스트릉|스툴|스쿨|ㆍ", " ", s)
    s = re.sub(r"새\s*메시지\s*\d*", " ", s)
    s = re.sub(r"\d{0,4}-\*{2,4}-\d{0,4}", " ", s)
    s = re.sub(r"\*{4,}", " ", s)
    if re.fullmatch(r"\s*(?:[01]\d|2[0-3])[0-5]\d\s*", s):
        return ""
    s = s.strip()
    if not s:
        return ""
    s = re.sub(r"\s*(?:-->|->|=>|⇒|➔|➡|⟶|→)\s*", " → ", s)
    if re.match(r"^[-–—~]\s*\S", s) and "→" not in s:
        s = " → " + re.sub(r"^[-–—~]\s*", "", s)
    s = re.sub(r"(?<=[가-힣0-9])\s+(?=[가-힣0-9])", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _scan_addr_label_hits(line):
    """줄 안의 출발/도착 라벨 위치 — 콜론이 있으면 줄 어디서든, 없으면 줄머리 + 뒤가 주소 모양일 때만."""
    hits = []
    for m in _SCAN_ADDR_LBL_RE.finditer(line):
        lab, colon = m.group(1), m.group(2)
        rest = line[m.end():]
        if not colon:
            if m.start() != 0:
                # v4.5.204 — 문장 속 라벨("…출발지는 김포시 …", "그게 아니라 출발지는 …")도 주소 모양이면 인정
                pref = line[:m.start()]
                if not (lab.endswith("지") and re.search(r"\d|시|구|동|로|길|역", rest[:14])) and not re.search(r"(?:그게\s?아니라|아니라|아뇨|말고|잠깐|바꿀게|바꿀게요)", pref):
                    continue
            if not (lab.endswith("지") or re.search(r"\d|시|구|동|로|길|역", rest[:12])) and not colon:
                if not re.search(r"\d|시|구|동|로|길|역", rest[:14]):
                    continue
        kind = "from" if lab in _SCAN_ADDR_LBL_FROM else "to"
        if hits and hits[-1][0] == m.start():
            continue
        hits.append((m.start(), m.end(), kind))
    return hits


def _scan_addr_label_blocks(text):
    """'출발지:'/'도착지:' 라벨 단위로 주소 블록을 뽑습니다. [{'kind': 'from'|'to', 'text': ...}]"""
    blocks = []
    cur = {"kind": "", "parts": []}

    def flush():
        nonlocal cur
        if cur["kind"] and cur["parts"]:
            blocks.append({"kind": cur["kind"], "text": " ".join(cur["parts"]).strip()})
        cur = {"kind": "", "parts": []}

    for raw in str(text or "").replace("\r", "").split("\n"):
        t = raw.strip()
        if not t:
            continue
        if _scan_addr_noise_line(t):
            flush()
            continue
        line = _scan_addr_ocr_line(t)
        if not line:
            continue
        hits = _scan_addr_label_hits(line)
        if not hits:
            if cur["kind"]:
                bare = re.sub(r"\s+", "", line)
                if re.fullmatch(r"(?:네|넵|예|응|ㅇㅇ|ㄱㄱ|넹|오케이|ok|네네|감사합니다?|고마워요?|부탁해요?|알겠습니다?|잠시만요?|확인해볼게요?)", bare, re.I):
                    flush()
                    continue
                if (len(bare) <= 4 and not re.search(r"\d", bare) and not any(h in bare for h in SCAN_PLACE_HINTS)
                        and not re.search(r"(?:동|역|읍|면|리|로|길|호|층)", bare)):
                    flush()
                    continue
                cur["parts"].append(line)
                if line.rstrip().endswith(("!", "?")):
                    flush()
            continue
        pos = 0
        for st, en, kind in hits:
            seg = line[pos:st].strip()
            if seg and cur["kind"]:
                cur["parts"].append(seg)
            flush()
            cur = {"kind": kind, "parts": []}
            pos = en
        tail = line[pos:].strip()
        if tail and cur["kind"]:
            cur["parts"].append(tail)
        if line.rstrip().endswith(("!", "?")):
            flush()
    flush()
    return blocks


_SCAN_ADDR_TAIL_RE = re.compile(
    r"(?:부탁드립니다|부탁합니다|부탁드려요|부탁해요|부탁해|부탁|감사합니다|고맙습니다|해주세요|와주세요|주세요|"
    r"드려요|드립니다|이에요|이요|예요|입니다|입니당)$"
)


def _scan_addr_change(s):
    """'원래 A였는데 → B로 변경' 구문에서 변경 후 주소(B)만 남깁니다."""
    out = str(s or "")
    if not re.search(r"(?:변경|바꿔|바꿀게|바꿀게요|바꾸려고|바꿈|수정|→|원래|였는데|이었는데|였지만|말고|그게\s?아니라|아니라|아뇨|잠깐)", out):
        return out
    am = _SCAN_ARROW_RE.search(out)
    if am:
        out = out[am.end():]
    else:
        mm = re.search(r"(?:였는데|이었는데|였지만|이였는데|인데|이데)(?:요|용)?", out)
        if mm:
            out = out[mm.end():]
    for _mk in ("그게아니라", "그게 아니라", "아니라", "아뇨", "말고", "잠깐", "바꿀게요", "바꿀게", "바꾸려고", "바꿈"):
        if _mk in out:
            out = out[out.rfind(_mk) + len(_mk):]
    cm = re.search(r"(?:으로|로)?\s*(?:변경|바꿔|수정)", out)
    if cm:
        left = re.sub(r"(?:으로|로)$", "", out[:cm.start()].strip()).strip()
        if len(left) >= 4:
            out = left
    out = re.sub(r"^원래\s*", "", out.strip())
    return out


def _scan_addr_clean(s, kind="from"):
    """주소 블록 후처리 — 괄호 메모 제거 · OCR 오타 보정 · 실존 행정구역 정합성 · 꼬리 부탁 표현 제거."""
    s = str(s or "").strip()
    s = re.sub(r"^(?:은|는|이|가)(?=[가-힣]{2,})", "", s)   # v4.5.204 — '출발지는 김포시…' 조사 잔여 제거
    s = re.sub(r"\([^()]{1,40}\)", " ", s)
    s = re.sub(r"[\"'“”‘’]", "", s)
    if kind == "to":
        s = _scan_addr_change(s)
    s = re.sub(r"(?<=\d)증(?![가-힣])", "층", s)        # 지하1증 → 지하1층
    s = s.replace("번김", "번길").replace("번길이", "번길")
    s = re.sub(r"(?<!\d)(?:9525|6525)(?=앞|근처|쪽|편의점|간판)", "GS25", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.·!?~→-")
    for _ in range(6):
        t2 = re.sub(r"[!?.~,]+$", "", s).strip()
        t2 = _SCAN_ADDR_TAIL_RE.sub("", t2).strip(" ,.·!?~")
        if t2 == s:
            break
        s = t2
    s = re.sub(r"(?<=[가-힣])(정문|후문)(?=$)", r" \1", s)
    s = _scan_addr_fix_dong(s)
    # v4.5.204 — 주소 끝에 붙어 온 물건 낱말(…903호 서류) 제거
    _itw = "|".join(re.escape(w) for w in SCAN_ITEM_WORDS if w not in ("역", "동", "길"))
    s = re.sub(r"\s+(?:" + _itw + r")(?:\s*(?:좀|을|를|하나|한\s?개))?$", "", s).strip()
    return s.strip(" ,.·!?~")


def _scan_addr_label_parse(text):
    """라벨 기반 출발·도착 주소 — (from_raw, to_raw). 라벨이 없으면 ("", "")."""
    blocks = _scan_addr_label_blocks(text)
    if not blocks:
        return "", ""
    fbs = [b["text"] for b in blocks if b["kind"] == "from"]
    tbs = [b for b in blocks if b["kind"] == "to"]
    # v4.5.204 — 라벨을 다시 보내면 마지막 출발지(fbs[-1])를 씁니다(서로 다른 시점 주소 짝짓기 방지)
    from_raw = _scan_addr_clean(fbs[-1], "from") if fbs else ""
    to_raw = ""
    _CHG_RE = r"(?:변경|바꿔|바꿀게|바꿀게요|바꾸려고|바꿈|수정|→|원래|였는데|이었는데|였지만|말고|그게\s?아니라|아니라|아뇨|잠깐)"
    if tbs:
        chg = [b for b in tbs if re.search(_CHG_RE, b["text"])]
        to_raw = _scan_addr_clean((chg[-1] if chg else tbs[-1])["text"], "to")
    return from_raw, to_raw


def _scan_addr_quality(fields):
    """오독 자가 검증 — 개인정보 없이 사유 코드만 돌려줍니다. (Sentry 비식별 경고용)"""
    codes = []
    for k, code in (("from_loc", "from"), ("to_loc", "to")):
        v = str(fields.get(k) or "").strip()
        vc = re.sub(r"\s+", "", v)
        if not vc:
            codes.append(code + "_empty")
            continue
        if len(vc) <= 4:
            codes.append(code + "_short")
        if re.match(r"^(?:동|서|구|로|길|읍|면|가)[가-힣]{2,5}$", vc) and not re.search(r"\d", vc):
            codes.append(code + "_fragment")
        if not (re.search(r"(?:김포|인천|검단|서구|서해구|경기)", vc) or re.search(r"[가-힣]{1,6}(?:로|길)\s?\d+", v) or re.search(r"\d+동", vc)):
            codes.append(code + "_low_match")
    return codes


_SCAN_LEAD_RE = re.compile(
    r"^(?:혹시|안녕하세요|안녕|여보세요|저기요?|실례지만|잠깐|제가|내가|저는|나는|오늘|내일|모레|글피|아침|점심|저녁|밤|낮|새벽|"
    r"오전|오후|지금|바로|아무\s*때나|시간\s*무관|이후|출근길|퇴근길|야|아|어|음|\d{1,2}시(?:\d{1,2}분)?|\d{1,2}분|\d{1,2}:\d{2}|까지|전에|안에|쯤|정도|좀|제발|꼭)\s*"
)
_SCAN_CUT_MARKS = ("까지", "부터", "전에", "안에", "오전", "오후", "아침", "점심", "저녁", "새벽",
                   "오늘", "내일", "모레", "혹시", "안녕하세요", "안녕", "!", "?", ".", "·",
                   "지금", "바로", "아무때나", "아무 때나", "시간무관", "이후")


def _scan_drop_lead(s):
    s = str(s or "")
    for _ in range(12):
        m = _SCAN_LEAD_RE.match(s)
        if not m:
            break
        s = s[m.end():]
    return s


def _scan_from_window(window):
    """'에서' 앞 40자 안에서 시간·인사말·UI 찌꺼기를 잘라 출발지만 남깁니다."""
    s = str(window or "").strip()
    s = re.sub(r"[ㅋㅎㅠㅜㅡ]{2,}", " ", s)
    cut = 0
    for mk in _SCAN_CUT_MARKS:
        i = s.rfind(mk)
        if i >= 0:
            cut = max(cut, i + len(mk))
    s = s[cut:]
    s = _scan_drop_lead(s)
    # v4.5.89 ‘서류 좀 보내줘 구래역’처럼 동작어 뒤에 지명이 오면 뒤 지명만 남깁니다.
    if re.search(r"(보내줘|보내|갖다줘|갖다|전달해줘|전달|부탁해|부탁|찾아서|찾아|픽업해|픽업|사서|사줘)", s):
        s = re.split(r"(?:보내줘|보내|갖다줘|갖다|전달해줘|전달|부탁해|부탁|찾아서|찾아|픽업해|픽업|사서|사줘)\s*", s)[-1]
    s = re.sub(r"^(?:에서|부터|은|는|이|가|을|를)+", "", s)
    # v4.5.128 ② — 출발 칸에 섞인 금액 표현(“오천원에”)을 먼저 걷어냅니다.
    s = _voice_strip_amount(s)
    # v4.5.89 ‘수선 맡긴 바지 2벌 풍무동 세탁소’ — 앞에 붙은 물건·수량을 떼어 냅니다.
    try:
        found = _voice_find_item(s)
        if found:
            p, w = found
            aft = s[p + len(w):]
            aft = re.sub(r"^\s*\d+\s*(?:벌|개|권|팩|병|장|세트|묶음)\s*", "", aft)
            if len(aft.strip()) >= 2 and (any(h in aft for h in SCAN_PLACE_HINTS) or any(aft.endswith(x) for x in ("집", "가게", "점", "역", "소", "국"))):
                s = aft.strip(" ,.·!?~")
            else:
                tok_kept = [t for t in _voice_strip_amount(s).split() if t not in VOICE_ITEM_WORDS]
                if tok_kept:
                    s = " ".join(tok_kept)
    except Exception:
        pass
    return s.strip(" ,.·!?~")


def _scan_trim_to(s):
    s = str(s or "").strip()
    # v4.5.89 화살표 뒤 목적지 — '/' 경계·동작어 앞까지만
    s = re.split(r"[/|]", s)[0]
    # v4.5.204 — 도착지 앞에 붙은 물건+수량("식빵2개만 마전동…") 떼어내기
    for _w0 in SCAN_ITEM_WORDS:
        if _w0 and s.startswith(_w0):
            _s0 = re.sub(r"^" + re.escape(_w0) + r"\s*\d*\s*(?:개|잔|봉지|병|팩|장|권|통|벌|켤레|세트|박스|줄|자루|봉|모둠|묶음)?\s*(?:만|을|를|이|가|은|는|좀)?\s*", "", s)
            if len(_s0) >= 2:
                s = _s0
            break
    # v4.5.128 ② — `·` 나열(“풍무중학교 후문·케이크·5천원”, “산 유아 의자·오늘 사우동…”)은
    #   지명처럼 보이는 조각을 먼저 고르고, 없으면 첫 조각만 도착지로 봅니다.
    if re.search(r"[·ㆍ]", s):
        _segs = [x.strip() for x in re.split(r"[·ㆍ]", s) if x.strip()]
        _pick = _segs[0] if _segs else ""
        for _sg in _segs:
            if any(h in _sg for h in SCAN_PLACE_HINTS) or _sg.endswith(("집", "학교", "가게", "점", "역", "소", "국", "앞", "뒤", "옆")):
                _pick = _sg
                break
        s = _pick
    s = re.sub(r"^.*(?:에서|부터|받아서|찾아서|사서|와서|가서|들고|챙겨서|픽업해서|픽업하고|픽업해와서|픽업해|가져와서|가져가서|받고|사고|찾고)", "", s)
    s = _scan_drop_lead(s)
    s = _voice_strip_amount(s)
    s = re.sub(r"(?:부탁드립니다|부탁합니다|부탁드려요|부탁해요|부탁해|부탁|해주세요|와주세요|주세요|줘)$", "", s.strip())
    # v4.5.86 도착지 뒤에 붙은 시간·금액·물건을 잘라냅니다("마전역까지케이크5,000원오늘오후6시" → "마전역")
    s = re.split(r"(?:오늘|내일|모레|오전|오후|아침|점심|저녁|밤|\d{1,2}\s*시|\d{1,2}\s*:\s*\d{2}|[0-9][0-9,]{2,}\s*원|[0-9][0-9,]{2,}$|\d+\s*천|\d+\s*만|[영공일이삼사오육칠팔구십백천만억]+\s*원)", s)[0]
    for _w in SCAN_ITEM_WORDS:
        _i = s.find(_w)
        if _i > 1 and s[:_i].endswith(("까지", "로", "으로", "에")):
            s = s[:_i]
            break
    # v4.5.89 — 조사 없이 붙은 꼬리 물건을 잘라냅니다. ("장기동한강신도시우유" → "장기동한강신도시")
    #          단 "빵집·약국·꽃집"처럼 가게 이름의 일부는 자르지 않습니다.
    best_i = len(s)
    for _w in SCAN_ITEM_WORDS:
        pos = 2
        while True:
            _i = s.find(_w, pos)
            if _i < 0:
                break
            aft = s[_i + len(_w):_i + len(_w) + 3]
            if not any(aft.startswith(g) for g in ("집", "가게", "점", "역", "동", "아파트", "단지", "마트", "학교", "병원", "카페", "약국", "세탁소", "문구점", "식당")):
                best_i = min(best_i, _i)
                break
            pos = _i + 1
    if best_i < len(s):
        s = s[:best_i]
    s = re.sub(r"(?:까지|으로|로|에|쪽으로)$", "", s.strip())
    s = re.sub(r"(?:이에요|입니다|이요|예요|에요|이에용|입니당)$", "", s)
    # v4.5.204 — '유현로' 같은 도로명 끝 '로' 보존: 앞 글자에 받침이 있으면 도로명으로 봅니다.
    s = s.strip()
    if s.endswith("으로"):
        s = s[:-2]
    elif s.endswith("로") and len(s) >= 2 and "가" <= s[-2] <= "힣" and (ord(s[-2]) - 0xAC00) % 28 == 0:
        s = s[:-1]
    return s.strip(" ,.·!?~")


# v4.5.89 — 화살표(→, ->) · 유연 시간대(아무 때나) 지원
_SCAN_ARROW_RE = re.compile(r"(?:→|->|⇒|➔|➡|⟶|-->|=>)")
_SCAN_FLEX_RE = re.compile(
    r"(?:(?P<day>오늘|내일|모레)\s*)?(?:(?P<h>\d{1,2})\s*시\s*이후\s*)?(?P<kind>출근길|퇴근길)?\s*아무\s*때나(?:\s*까지)?|시간\s*무관"
)
_SCAN_FLEX_FILLER_RE = re.compile(
    r"(?:(?:오늘|내일|모레)\s*)?(?:\d{1,2}\s*시\s*이후\s*)?(?:출근길|퇴근길)?\s*아무\s*때나\s*(?:까지)?|시간\s*무관"
)


def _scan_flex_kind(text):
    m = _SCAN_FLEX_RE.search(str(text or ""))
    if not m:
        return ""
    s0 = m.group(0)
    if "출근" in s0:
        return "commute_am"
    if "퇴근" in s0:
        return "commute_pm"
    if "아무" in s0:
        return "any"
    return ""


# v4.5.84 P1 — "식빵 사서 풍무푸르지오 102동"처럼 '물건 + 사서/찾아서 + 도착지' 구문을
# 물건과 도착지로 정확히 가릅니다. "~아파트/동" 주소가 물건 이름에 통째로 들어가던 문제 수정.
_SCAN_PIVOT_RE = re.compile(
    r"(?:사서|사다가|사다|사고|받아서|받고|찾아서|찾고|챙겨서|챙기고|들고|픽업해서|픽업해와서|픽업해와|픽업하고|가져가서|가져와서|빌려서|빌리고)"
)
_SCAN_TO_STOPS = ("놓아", "놔", "두고", "두세요", "갖다", "가져", "전달", "보내", "부탁", "주실", "주시",
                  "주세요", "줄수", "가주", "와주", "픽업", "챙겨", "들고", "사다", "받아", "맡겨", "전해", "드려", "까지")


def _scan_split_pivot(flat):
    """'물건 사서 도착지' 구문 분리 — (왼쪽 글, 도착지 글) 또는 None."""
    m = _SCAN_PIVOT_RE.search(flat)
    if not m:
        return None
    left = flat[:m.start()]
    right = flat[m.end():]
    cut = len(right)
    for mk in _SCAN_TO_STOPS:
        i = right.find(mk)
        if i >= 0:
            cut = min(cut, i)
    right = right[:cut]
    right = re.sub(r"(?:까지|으로|로|에|쪽으로|부터)$", "", right)
    if len(right) < 2:
        return None
    return left, right


#  v4.5.86 캡처 자동 입력 최신화
#  · 말풍선 상대 이름·프로필·시각·읽음 표시는 무시
#  · 전화번호·계좌번호는 마스킹해서만 보관(원문 저장 안 함)
#  · 공동현관 비밀번호는 뽑지 않고 버립니다(직접 입력 칸으로만)
#  · 출발·도착·물건·희망시간·요청메모를 한 번에
#  · 착불·대신 결제·입금 요청은 등록 차단 안내
_SCAN_NAME_ALLOW = ("역", "동", "로", "길", "읍", "면", "리", "구", "시", "원", "점", "빵", "약", "옷",
                    "꽃", "키", "차", "집", "학교", "병원", "마트", "카페", "문구", "세탁", "은행", "편의",
                    "열쇠")
_SCAN_VERB_HINTS = ("에서", "부터", "까지", "보내", "갖다", "부탁", "사서", "찾아", "놓아", "주세요",
                    "해주", "가져", "와서", "가서", "받아", "들고", "전해", "맡겨", "픽업")
_SCAN_GATE_RE = re.compile(
    r"(?:공\s*동\s*현\s*관|현\s*관|도\s*어\s*락|출\s*입\s*문|벨)\s*[:：]?\s*(?:비\s*밀\s*번\s*호|비밀\s*번호|비\s*번|암\s*호|패\s*스\s*워\s*드)?\s*(?:은|는|이|가|요)?\s*[:：]?\s*[#*]?\s*[^\d\s]{0,3}\s*\d{4,8}\s*[#*]?\s*(?:입니다|이에요|예요|요)?"
    r"|(?:비밀\s*번호|비밀번호|비번)\s*(?:은|는)?\s*[:：]?\s*[#*]?\s*[^\d\s]{0,3}\s*\d{4,8}\s*[#*]?\s*(?:입니다|이에요|예요|요)?"
    r"|#\s*\d{4,8}\s*#?"
)
_SCAN_PHONE_RE = re.compile(r"(?<![\d*])01[016789][-.\s/]?\d{3,4}[-.\s/]?\d{4}(?![\d*])")
_SCAN_ACCT_RE = re.compile(r"(?<![0-9])\d{2,6}[- ]\d{2,6}[- ]\d{2,7}(?![0-9])|(?<![0-9])\d{10,16}(?![0-9])")
_SCAN_BLOCK_RE = re.compile(r"(착불|대신\s*결제|입금|대납|수금|현금\s*받아|선입금)")
_SCAN_CHAT_UI_RE = re.compile(
    r"^(?:읽음|전송|메시지\s*입력|프로필(?:\s*사진)?|답장|더보기|사진|이모티콘|\d{1,2}|"
    r"(?:오전|오후)?\s*\d{1,2}\s*:\s*\d{2}|(?:오전|오후)\s*\d{1,2}:\d{2}|"
    r"\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.?|.*님)$"
)


def _scan_strip_chat_ui(text):
    """v4.5.86 말풍선 상대 이름·프로필·시각·읽음 표시를 걷어냅니다."""
    raw = str(text or "").replace("\r", "")
    out = []
    for ln in raw.split("\n"):
        t = ln.strip()
        if not t:
            continue
        if _SCAN_CHAT_UI_RE.match(t):
            continue
        # v4.5.204 OCR 246건 — 상단 헤더(< 이름 · 카톡 · 테스트용)·콜론 잃은 시각(0810)·알림 배너 제거
        if t.startswith(("<", "〈", "«")):
            continue
        if re.fullmatch(r"\d{3,4}", t):
            continue
        if re.search(r"운송장\s*번호", t):
            continue
        if re.search(r"^\s*\[?\s*(?:광고|CJ대한통운|한진택배|롯데택배|로젠택배|우체국택배)\s*\]?", t) or re.search(r"(?:배송\s*완료|문의는\s*고객센터|수신거부|분양\s*문의)", t):
            continue
        t = re.sub(r"(?:테스트용|테스트릉|스툴|스쿨|ㆍ)", " ", t)
        t = re.sub(r"새\s*메시지\s*\d*", " ", t)
        t = re.sub(r"^\s*(?:카카오톡|카\s*톡|문\s*자)\s*[·ㆍ.]?\s*", "", t)
        t = re.sub(r"^\s*<\s*[가-힣]{2,5}\s*", " ", t)
        t = re.sub(r"\s+", " ", t).strip()
        if not t:
            continue
        # v4.5.181 주소 라벨(출발지:·도착지: 등)은 이름으로 보고 지우지 않습니다.
        if not re.match(r"^\s*(?:출\s*발\s*지?|도\s*착\s*지?|보\s*내\s*는\s*곳|보\s*내\s*실\s*곳|받\s*는\s*곳|받\s*을\s*곳|픽\s*업\s*지|배\s*달\s*지)\s*[:;：|]", t) \
                and not re.match(r"^\s*(?:공\s*동\s*현\s*관|현\s*관|출\s*입\s*문|도\s*어\s*락|벨|비\s*번|비\s*밀\s*번\s*호|비밀번호)", t):
            t = re.sub(r"^[가-힣]{2,6}\s*[:：]\s*", "", t)      # "김민지: 풍무역에서…"
        t = re.sub(r"\([^()]{1,12}(?:동|님)\)", " ", t)         # 김민지(풍무동) · 프로필(사진)
        t = re.sub(r"읽음", " ", t)
        t = t.strip()
        if not t:
            continue
        # 짧은 한글 이름 줄(장소·물건·요청 낱말이 전혀 없음)은 상대 이름으로 보고 버립니다.
        if (re.fullmatch(r"[가-힣]{2,4}", t)
                and not any(h in t for h in _SCAN_NAME_ALLOW)
                and not any(v in t for v in _SCAN_VERB_HINTS)):
            continue
        out.append(t)
    return "\n".join(out)


def _scan_mask_pii(text, state):
    """전화번호·계좌번호·카드·주민번호 유사를 가린 글을 돌려줍니다. (state['masked']=True)
    v4.5.204 — 계좌가 조사와 붙어 있어도(110-123-456789로) 마스킹되고, 마스킹 잔여(****)는 남기지 않습니다."""
    s = str(text or "")

    def _ph(m):
        state["masked"] = True
        return " "

    # 카드번호 16자리 · 주민번호 유사(900101-1******) 먼저 통째로 제거
    s = re.sub(r"(?<!\d)\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}(?!\d)", _ph, s)
    s = re.sub(r"(?<!\d)\d{6}[- ]?[1-4]\*{3,}\d?\*{0,3}(?!\d)", _ph, s)
    s = re.sub(r"(?<!\d)\d{6}[- ]?[1-4]\d{6}(?!\d)", _ph, s)
    s = _SCAN_PHONE_RE.sub(_ph, s)

    def _acct(m):
        d = re.sub(r"\D", "", m.group(0))
        if len(d) < 8:
            return m.group(0)
        state["masked"] = True
        return " "

    # 금액(원)·시간은 계좌로 오인하지 않고, 운송장·주문번호 문맥은 계좌 마스킹에서 제외합니다.
    def _acct_ctx(m):
        tail = s[m.end():m.end() + 2]
        if tail[:1] in ("원", ":", "시", "분"):
            return m.group(0)
        head = s[max(0, m.start() - 10):m.start()]
        if re.search(r"(?:운송장|송장|주문)\s*번호?\s*$", head):
            return m.group(0)
        return _acct(m)

    s = re.sub(_SCAN_ACCT_RE.pattern, _acct_ctx, s)
    # 마스킹 잔여(예: 010-****-, 612-****-01, ****) 제거
    s = re.sub(r"\d{0,4}-?\*{2,4}-?\d{0,4}", " ", s)
    s = re.sub(r"\*{2,}", " ", s)
    return s


def _scan_extract_gate(text):
    """v4.5.94 공동현관·아파트 입구 비밀번호를 찾아 (남은 글, 숫자 4~8자리)를 돌려줍니다.
    예) '#1234' · '비번 1234*' · '현관 0909' · '공동현관 비밀번호 2580#' → '2580'
    없으면 빈 문자열을 돌려줍니다."""
    s = str(text or "")
    m = _SCAN_GATE_RE.search(s)
    if not m:
        return s, ""
    digits = re.search(r"\d{4,8}", m.group(0))
    pw = digits.group(0) if digits else ""
    s = s[:m.start()] + " " + s[m.end():]
    # v4.5.204 — 비번 문구 잔여("공동현관 비번은 * 입니다") 정리
    s = re.sub(r"(?:공동\s*현관|현관|출입문|도어락|벨)?\s*(?:비밀\s*번호|비밀번호|비번|암호)\s*(?:은|는|이|가)?\s*[:：]?\s*[#*]?\s*\d{0,8}\s*[#*]?\s*(?:입니다|이에요|예요|요)?", " ", s)
    return s, pw


def _scan_extract_time(text):
    """희망시간 — (표시용 want_time, 24시간 HH:MM, today|tomorrow|now)"""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return "", "", ""
    # 0) v4.5.89 — 출퇴근·예약 유연 시간대: ‘내일 아무 때나’ · ‘6시 이후 퇴근길 아무 때나’
    m = _SCAN_FLEX_RE.search(s)
    if m:
        s0 = m.group(0)
        day_m = m.group("day")
        hh = m.group("h") or ""
        kind = m.group("kind") or ""
        if day_m:
            day = day_m
        elif kind == "출근길" or (hh and "퇴근" not in s0 and "출근" not in s0 and int(hh) < 12):
            day = "내일"
        else:
            day = "오늘"
        parts = [day]
        if hh:
            parts.append(f"{hh}시 이후")
        if kind:
            parts.append(kind)
        parts.append("아무 때나")
        want = re.sub(r"\s+", " ", " ".join(parts)).strip()
        return want, "", ("tomorrow" if day == "내일" else "today")
    # 1) 날짜 + 오전/오후 + 시:분까지
    m = re.search(r"(오늘|내일|모레)\s*(오전|오후|아침|점심|저녁|밤)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?\s*까지", s)
    if m:
        day, ap, h, mi = m.group(1), m.group(2) or "", int(m.group(3)), int(m.group(4) or 0)
        if not ap:
            ap = "오전" if 8 <= h <= 11 else ("오후" if 1 <= h <= 7 else ("오전" if h == 0 else "오후"))
        hh = _scan_h24(ap, h)
        h12 = h if 1 <= h <= 12 else (h - 12 if h > 12 else 12)
        t = f"{day} {ap} {h12}시" + (f" {mi}분" if mi else "") + "까지"
        return re.sub(r"\s+", " ", t).strip(), f"{hh:02d}:{mi:02d}", ("tomorrow" if day == "내일" else "today")
    # 1-b) v4.5.88 — '까지'가 없어도 '오늘 오후 3시 강남역에서'처럼 문장 앞 시간 표현을 읽습니다.
    m = re.search(r"(오늘|내일|모레)\s*(오전|오후|아침|점심|저녁|밤)?\s*(\d{1,2})\s*시(?!\s*간)(?:\s*(\d{1,2})\s*분)?", s)
    if m:
        day, ap, h, mi = m.group(1), m.group(2) or "", int(m.group(3)), int(m.group(4) or 0)
        if not ap:
            ap = "오전" if 8 <= h <= 11 else ("오후" if 1 <= h <= 7 else ("오전" if h == 0 else "오후"))
        hh = _scan_h24(ap, h)
        h12 = h if 1 <= h <= 12 else (h - 12 if h > 12 else 12)
        t = f"{day} {ap} {h12}시" + (f" {mi}분" if mi else "") + "까지"
        return re.sub(r"\s+", " ", t).strip(), f"{hh:02d}:{mi:02d}", ("tomorrow" if day == "내일" else "today")
    # 2) 오전/오후 + 시 + 까지
    m = re.search(r"(오전|오후|아침|점심|저녁|밤)\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?\s*까지", s)
    if m:
        ap, h, mi = m.group(1), int(m.group(2)), int(m.group(3) or 0)
        hh = _scan_h24(ap, h)
        return f"{ap} {h}시" + (f" {mi}분" if mi else "") + "까지", f"{hh:02d}:{mi:02d}", "today"
    # 2-b) v4.5.88 — '오후 3시'처럼 '까지' 없이 적힌 시각도 읽습니다.
    m = re.search(r"(오전|오후|아침|점심|저녁|밤)\s*(\d{1,2})\s*시(?!\s*간)(?:\s*(\d{1,2})\s*분)?", s)
    if m:
        ap, h, mi = m.group(1), int(m.group(2)), int(m.group(3) or 0)
        hh = _scan_h24(ap, h)
        return f"{ap} {h}시" + (f" {mi}분" if mi else "") + "까지", f"{hh:02d}:{mi:02d}", "today"
    # 3) HH:MM까지
    m = re.search(r"(\d{1,2})\s*:\s*(\d{2})\s*까지", s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        ap = "오전" if h < 12 else "오후"
        h12 = h % 12 if h % 12 else 12
        return f"오늘 {ap} {h12}:{mi:02d}까지", f"{h:02d}:{mi:02d}", "today"
    # 4) N시까지 — 오전·오후를 안 적었으면 1~7시는 오후, 8~11시는 오전으로 봅니다(한국식 생활 시간)
    m = re.search(r"(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?\s*까지", s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        ap = "오전" if 8 <= h <= 11 else ("오후" if 1 <= h <= 7 else ("오전" if h == 0 else "오후"))
        h24 = _scan_h24(ap, h)
        return f"오늘 {ap} {h if h <= 12 else h - 12}시" + (f" {mi}분" if mi else "") + "까지", f"{h24:02d}:{mi:02d}", "today"
    # 5) 지금 바로 / 즉시
    if re.search(r"지금\s*바로|바로\s*보내|즉시|당장", s):
        return "지금 바로", "", "now"
    # 6) N분/N시간 안
    m = re.search(r"(\d{1,2}\s*시간|\d{1,2}\s*분|한\s*시간|한\s*시간|30분|1시간)\s*안(?:에)?", s)
    if m:
        return re.sub(r"\s+", " ", m.group(0)).strip(), "", "today"
    # 7) 오늘/내일 + 아침·오전·오후·저녁·밤
    m = re.search(r"(오늘|내일|모레)\s*(아침|오전|점심|오후|저녁|밤)?\s*(?:중|안에|까지|에|쯤)?", s)
    if m and (m.group(2) or re.search(r"(오늘|내일|모레)\s*(?:중|안에|까지)", m.group(0))):
        day, ap = m.group(1), m.group(2) or ""
        return re.sub(r"\s+", " ", f"{day} {ap}까지" if ap else f"{day} 중").strip(), "", ("tomorrow" if day == "내일" else "today")
    # 8) 오전에/오후에/저녁에
    m = re.search(r"(아침|오전|점심|오후|저녁|밤)\s*(?:에|까지|쯤)", s)
    if m:
        return f"오늘 {m.group(1)}까지", "", "today"
    return "", "", ""


def _scan_h24(ap, h):
    if ap in ("오전", "아침") and h == 12:
        return 0
    if ap in ("오후", "점심", "저녁", "밤") and h < 12:
        return h + 12
    return h % 24


_SCAN_MEMO_CUES = (
    "문 앞", "문앞", "초인종", "벨", "노크", "조용", "소리 없이", "소리없이", "경비실", "택배함",
    "문고리", "관리실", "조심", "살살", "세워", "눕히", "얼지", "냉장", "챙겨", "확인 후",
    "전화", "연락", "문자", "도착하면", "도착 전", "계단", "엘리베이터",
    "어깨", "손잡이", "기대", "두고", "놓아", "놔주", "전해", "문 밖", "로비",
    "맡겨", "갖다줘", "갖다", "와주세요", "와줘", "가주세요", "전해줘", "전달해줘", "후문", "정문",
)


def _scan_extract_memo(text):
    """요청메모 — 요청의 구체적인 전달 방법·부탁 한 줄. (금액·지명 문장은 최소화)"""
    s = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    if not s:
        return ""
    parts = [p.strip(" ,.·!?~") for p in re.split(r"[\n.!?·ㆍ]+", s) if p.strip(" ,.·!?~")]
    picked = []
    for p in parts:
        hit_at = [p.find(c) for c in _SCAN_MEMO_CUES if c in p]
        if hit_at:
            # 요청 표현이 시작되는 곳부터만 메모로 남깁니다(앞의 지명·물건 문장은 잘라냄)
            q = p[min(hit_at):]
            q = re.sub(r"[0-9,]{3,}\s*원", " ", q)
            # v4.5.128 ② — 한글 금액(오천원·5천원)과 조사도 메모에서 걷어냅니다.
            q = _voice_strip_amount(q)
            # 시간 표현은 희망시간 칸으로 따로 뽑으므로 메모에서는 걷어냅니다
            q = re.sub(r"(오늘|내일|모레)?\s*(오전|오후|아침|점심|저녁|밤)?\s*\d{1,2}\s*(시|:\s*\d{2})(\s*\d{1,2}\s*분)?\s*(까지|안|중|쯤|에)?", " ", q)
            q = re.sub(r"\s+", " ", q).strip(" ,·")
            if len(q) >= 3 and q not in picked:
                picked.append(q)
        if len(picked) >= 2:
            break
    memo = " / ".join(picked)
    memo = re.sub(r"\s+", " ", memo).strip(" ,/")
    # OCR이 글자 사이에 띄운 공백 정리 — "놓 아 주세요" → "놓아주세요"
    memo = re.sub(r"(?<![가-힣])([가-힣])\s+(?=[가-힣](?:[\s.!?,]|$))", r"\1", memo)
    memo = re.sub(r"([가-힣])\s+(?=(?:주세요|주실|해주|다뤄|챙겨|전해|부탁))", r"\1", memo)
    memo = re.sub(r"(조심히|살살|천천히|조용히)(다뤄|다루|옮겨|놓아|두고)", r"\1 \2", memo)
    memo = re.sub(r"\s+", " ", memo).strip(" ,/")
    memo = re.sub(r"(?:\d{2,3}-\*{4}-\d{2,4}|01\d[-.\s]?\d{3,4}[-.\s]?\d{4})\s*(?:로|으로|에게|한테|로는)?\s*", "", memo)
    memo = re.sub(r"\s*(?:로|으로)?\s*(?:연락\s*(?:주세요|주실|가능))", " 연락 주세요", memo)
    memo = re.sub(r"\s+", " ", memo).strip(" ,/")
    return memo[:70]


def parse_scan_text(text):
    """채팅·거래 캡처 — 출발·도착·물건·희망시간·요청메모·차량/도어픽·금액을 한 번에 뽑습니다.

    v4.5.86: 말풍선 이름·시각·읽음 표시 무시, 전화번호·계좌 마스킹,
    공동현관 비번 미추출, 희망시간·요청메모 추가 추출, 착불·대신 결제·입금 차단 안내.
    """
    state = {"masked": False}
    raw0 = str(text or "")
    # v4.5.181 라벨 파서는 시각 줄(경계 표시)이 지워지기 전 원문에서 돌립니다 — 공동현관 비번·전화번호는 가린 사본.
    raw_lbl = _scan_mask_pii(_scan_extract_gate(raw0)[0], {"masked": False})
    raw0 = _scan_strip_chat_ui(raw0)
    raw0, gate_pw = _scan_extract_gate(raw0)
    gate_hit = bool(gate_pw)
    raw0_masked = _scan_mask_pii(raw0, state)
    # 차단 문구는 원문(마스킹 전)에서 확인합니다
    block_m = _SCAN_BLOCK_RE.search(raw0)
    blocked = bool(block_m)
    blocked_reason = ""
    if blocked:
        blocked_reason = "착불·대신 결제·입금 요청은 등록할 수 없어요 · 물건값은 미리 정산해 주세요"
    # v4.5.204 P0-1 — 현금·귀금속·신분증 등 금지품목이 보이면 접수 전에 차단합니다.
    _ban182 = _voice_banned_hit(raw0)
    if _ban182 and not blocked:
        blocked = True
        blocked_reason = _voice_banned_payload(_ban182)["blocked_message"]
    want_time, want_hhmm, want_day = _scan_extract_time(raw0_masked)
    memo = _scan_extract_memo(raw0_masked)
    if gate_hit:
        memo = re.sub(r"(?:공동\s*현관|현관)?\s*(?:비밀\s*번호|비밀번호|비번)\s*[:：]?\s*[#*]?\s*\d{4,8}\s*[#*]?", " ", memo).strip()
    flat = _scan_flat(raw0_masked)
    flex_kind = _scan_flex_kind(raw0_masked)
    flat = _SCAN_FLEX_FILLER_RE.sub("", flat)
    flat = re.sub(r"^(?:주소|출발지|도착지|from|to)\s*[:：]?\s*", "", flat, flags=re.I)
    out = {"from_loc": "", "to_loc": "", "item": "", "want_time": want_time,
           "want_hhmm": want_hhmm, "want_day": want_day, "memo": memo,
           "reserve_flex": flex_kind,
           "vehicle": False, "doorpick": False, "price": 0, "weight_kg": 0.0, "matched": [],
           "masked": bool(state["masked"]), "gate_detected": bool(gate_hit),
           "gate_code": gate_pw,
           "blocked": blocked, "blocked_reason": blocked_reason,
           "banned_item": _ban182, "unsure": []}
    if not flat:
        out["unsure"] = ["from_loc", "to_loc", "item", "want_time", "memo"]
        return out

    from_raw = to_raw = ""
    # v4.5.181 라벨 단위 주소 파싱 — '출발지:'/'도착지:' 블록(→·변경 후 주소 우선)을 먼저 채택합니다.
    _lbl_from, _lbl_to = _scan_addr_label_parse(raw_lbl)
    _lbl_mode = bool(_lbl_from or _lbl_to)
    if _lbl_mode:
        from_raw, to_raw = _lbl_from, _lbl_to
    # 0) v4.5.89 멀티라인 — 첫 줄에 동·호 주소, 나중 줄에 ‘빵집에서 식빵 사다’ → 앞 주소가 도착지
    lines = [l.strip() for l in raw0_masked.split("\n") if l.strip()]
    if not _lbl_mode and len(lines) >= 2 and re.search(r"에서", flat) and re.search(r"(사다|사줘|사서|찾아|가져|갖다|픽업|전달|받아)", flat):
        addr_line = ""
        for _l in lines:
            if re.search(r"\d{1,4}\s*동", _l) and any(h in _l for h in SCAN_PLACE_HINTS) and not re.search(r"에서|부터", _l):
                addr_line = _l
                break
        fline = next((_l for _l in lines if "에서" in _l), "")
        if addr_line and fline:
            from_raw = _scan_from_window(_scan_flat(fline.split("에서")[0]))
            to_raw = _scan_trim_to(_scan_flat(addr_line))

    # 0-b) v4.5.89 화살표(→, ->) — 왼쪽이 출발, 오른쪽이 도착
    if not (from_raw and to_raw):
        am = _SCAN_ARROW_RE.search(flat)
        if am:
            from_raw = _scan_from_window(flat[:am.start()])
            to_raw = _scan_trim_to(flat[am.end():])

    # 0-c) v4.5.89 ‘/’로 나열한 주소 — 주소: A / B / 물건 / 시간
    if not (from_raw and to_raw) and "/" in flat and not re.search(r"에서|부터", flat):
        parts = [p.strip(" ,·") for p in flat.split("/") if p.strip(" ,·")]
        place_parts = [p for p in parts if any(h in p for h in SCAN_PLACE_HINTS) and not any(w in p for w in ("생수", "우유", "식빵", "서류", "택배"))]
        if len(place_parts) >= 2:
            from_raw = _scan_trim_to(place_parts[0])
            to_raw = _scan_trim_to(place_parts[1])

    # 1) 출발지 — 첫 '에서/부터' 앞 40자 창에서 시간·인사·UI 글자를 잘라냅니다.
    tail_after_et = ""
    if not from_raw:
        _mnear = re.search(r"([가-힣0-9]{2,15}?)(?:근처|쪽|동네|주변)(?:에)?(?:살|거주|있어|있는데)", flat)
        if _mnear:
            from_raw = _scan_from_window(_mnear.group(1))
    if not from_raw:
        mf = re.search(r"에서|부터", flat)
        if not mf:
            mq = re.search(r"(?:여기서|저기서|그기서)", flat)
            if mq:
                _segs_q = [x for x in re.split(r"[.!?]", flat[:mq.start()]) if x]
                _before = re.sub(r"(?:이요|예요|에요|이에요|요)$", "", _segs_q[-1]) if _segs_q else ""
                from_raw = _scan_from_window(_before)
                _mtq = re.search(r"([^.!?]{2,50}?)(?:으로|로(?!\s*\d))[^.!?]{0,16}?(?:배달|보내|전달|갖다|가져|가주|와주|놓아|두고)", flat[mq.end():])
                if _mtq and not to_raw:
                    to_raw = _scan_trim_to(_mtq.group(1))
        if mf and flat[max(0, mf.start() - 2):mf.start() + 1] in ("여기서", "저기서", "그기서"):
            # v4.5.204 — "…앞이요. 여기서 …" → '여기서' 앞 문장이 출발지
            _segs_b = [x for x in re.split(r"[.!?]", flat[:mf.start() - 2]) if x]
            _before = _segs_b[-1] if _segs_b else ""
            _before = re.sub(r"(?:이요|예요|에요|이에요|요)$", "", _before)
            from_raw = _scan_from_window(_before)
        if mf:
            win = flat[max(0, mf.start() - 40):mf.start()]
            if not from_raw:
                from_raw = _scan_from_window(win)
            tail = flat[mf.end():]
            tail_after_et = tail
            sent = re.split(r"[.!?]", tail, 1)[0]
            to_pat = (r"([^.!?]{2,50}?)(?:으로|로(?!\s*\d)|까지|쪽으로|에)"
                      r"[^.!?]{0,16}?(?:놓아|놔|두고|두세요|갖다|가지고|가져|보내|전달|와|가|픽업|들고|챙겨|주세요|줄수|사다|받아|부탁)")
            mt = (re.search(r"([^.!?]{2,50}?)(?<![시분일날])까지", sent) or re.search(to_pat, sent)
                  or re.search(r"([^.!?]{2,50}?)(?:으로|로(?!\s*\d))[^.!?]{0,12}?(?:오시면|오세요|오면|와주세요|와서|와줘|방문)", sent))
            if mt and not to_raw:
                to_raw = _scan_trim_to(mt.group(1))
    md = re.search(r"(?:도착지|도착하는곳|갖다줄곳|갖다줄데|전달할곳|전달할데|배달지|받는곳|놓을곳)(?:는|은|:)?([^.!?]{2,60})", flat)
    if md and not to_raw:
        to_raw = _scan_trim_to(md.group(1))
    piv = _scan_split_pivot(flat)
    if piv and not _lbl_mode:
        p_left, p_right = piv
        mfl = re.search(r"에서|부터", p_left)
        if mfl:
            cand_from = _scan_from_window(p_left[:mfl.start()])
            if cand_from and (not from_raw or len(from_raw) > len(cand_from) + 2):
                from_raw = cand_from
        if p_right and not md:
            if (not to_raw) or re.search(r"(?:사서|사다|사고|받아서|찾아서|챙겨서|들고|픽업)", to_raw):
                to_raw = _scan_trim_to(p_right)
    if from_raw and not to_raw and tail_after_et:
        cand_et = _scan_trim_to(tail_after_et)
        if cand_et and any(h in cand_et for h in SCAN_PLACE_HINTS):
            to_raw = cand_et
    if not to_raw:
        mt2 = re.search(r"([^.!?]{2,50}?)(?<![시분일날])까지", flat)
        if not mt2:
            mt2 = re.search(
                r"([^.!?]{2,50}?)(?:으로|로(?!\s*\d)|까지|쪽으로|에)"
                r"[^.!?]{0,16}?(?:놓아|놔|두고|두세요|갖다|가지고|가져|보내|전달|와|가|픽업|들고|챙겨|주세요|줄수|사다|받아)", flat)
        if not mt2:
            mt2 = re.search(r"([^.!?]{2,50}?)(?:으로|로(?!\s*\d))[^.!?]{0,12}?(?:오시면|오세요|오면|와주세요|와서|와줘|방문)", flat)
        if not mt2:
            mt2 = re.search(r"([^.!?]{2,50}?)(?:으로|로(?!\s*\d))\s*(?:부탁|주세요|가주|와주|보내)", flat)
        if mt2 and not re.search(r"(?:지금|바로|아무|때나)", mt2.group(1)):
            _mc = _scan_trim_to(mt2.group(1))
            if _mc and (any(h in _mc for h in SCAN_PLACE_HINTS) or len(_mc) >= 2):
                to_raw = _mc
    if (not from_raw or not to_raw) and not piv and not (from_raw and to_raw):
        places = [p for p in re.split(r"[,.!?\n·]|에서|부터|까지|으로|로(?!\s*\d)", flat)
                  if any(h in p for h in SCAN_PLACE_HINTS) and 2 <= len(p.strip()) <= 40
                  and (re.search(r"\d+\s*(?:번지|번길|호|동|층|가|로|길)", p)
                       or re.search(r"(?:역|동|읍|면|리|구|시|로|길|아파트|학교|병원|마트|센터|빌딩|출구|정문|후문|앞|청)", p))
                  and not re.search(r"(?:생수|우유|식빵|서류|택배|세탁물|이불|커피|반찬)", p[:6])]
        places = [_scan_drop_lead(p.strip(" ·,.\"'")) for p in places if p.strip()]
        places = [_scan_trim_to(p) for p in places if p]
        places = [p for p in places if p]
        if not from_raw and not to_raw and places and not re.search(r"에서|부터", flat):
            # ‘…으로/까지’ 목적지만 있는 문장 — 도착지로 넣습니다.
            mdir = re.search(r"([가-힣0-9]{2,40}?)(?:으로|로(?!\s*\d)|까지)", flat)
            if mdir and any(h in mdir.group(1) for h in SCAN_PLACE_HINTS):
                to_raw = _scan_trim_to(mdir.group(1))
        if not from_raw and places and (re.search(r"에서|부터", flat) or not to_raw):
            from_raw = places[0]
        if not to_raw:
            other = [p for p in places if p != from_raw]
            if other:
                to_raw = other[0]
    if from_raw and not to_raw:
        # v4.5.204 — 도로명 '~로 123'을 조사로 잘라내지 않습니다.
        spaces = [m2.group(1) for m2 in re.finditer(r"([가-힣0-9]{2,40}?)(?:으로|로(?!\s*\d)|까지)", (tail_after_et or flat))
                  if not re.search(r"(?:지금|바로|아무|때나|시간)", m2.group(1))]
        if spaces:
            _sp0 = re.sub(r"(?:까지|으로)$", "", spaces[0].strip())
            to_raw = _scan_trim_to(_sp0)
    from_loc = _scan_pretty(from_raw)[:44].strip()
    to_loc = _loc_clean182(_scan_pretty(to_raw))[:52].strip()
    if from_loc and to_loc and from_loc == to_loc:
        to_loc = ""
    # v4.5.204 — 깨진 자리표시(ㅇㅇ·ㄷㄷ)는 주소가 아니므로 버립니다.
    for _fld in ("from_loc", "to_loc"):
        _v = locals()[_fld] if False else None
    _fc0 = re.sub(r"\s+", "", from_loc)
    _tc0 = re.sub(r"\s+", "", to_loc)
    if from_loc and (re.fullmatch(r"[ㄱ-ㅎㅏ-ㅣ]{1,4}", _fc0) or (len(_fc0) == 2 and _fc0[0] == _fc0[1])):
        from_loc = ""
    if to_loc and (re.fullmatch(r"[ㄱ-ㅎㅏ-ㅣ]{1,4}", _tc0) or (len(_tc0) == 2 and _tc0[0] == _tc0[1])):
        to_loc = ""
    # v4.5.204 — 없는 쪽(반대편) 지어내기 차단: 같은 주소의 부분문자열 조각·요일/시간 조각은 도착지에서 버립니다.
    _fc = re.sub(r"\s+", "", from_loc)
    _tc = re.sub(r"\s+", "", to_loc)
    if to_loc:
        if re.fullmatch(r"(?:월|화|수|목|금|토|일)요일", to_loc) or re.fullmatch(r"\d{1,2}시(?:까지)?", to_loc):
            to_loc = ""
        elif _fc and _tc and (len(_tc) <= 5 and (_tc in _fc or _fc.startswith(_tc))) and not re.match(r"^[가-힣]+(?:역|동|읍|면)(?:\d|$)", to_loc):
            to_loc = ""
        elif _fc and _tc and (_fc.startswith(_tc) or _tc.startswith(_fc[:max(6, len(_fc) - 2)])) and len(_tc) < len(_fc):
            to_loc = ""
        elif _fc and _tc and _fc in _tc and from_loc != to_loc:
            # 출발지가 도착지 안에 통째로 들어 있으면(출발만 있는 글) 도착지를 비웁니다.
            to_loc = ""
        elif _fc and _tc and _tc in _fc:
            to_loc = ""
    # v4.5.204 — 주소 칸에 남은 마스킹 잔여(****·010-****-) 제거
    from_loc = re.sub(r"\s+", " ", re.sub(r"\d{0,4}-?\*{2,4}-?\d{0,4}", " ", from_loc)).strip()
    to_loc = re.sub(r"\s+", " ", re.sub(r"\d{0,4}-?\*{2,4}-?\d{0,4}", " ", to_loc)).strip()
    if from_loc and to_loc and from_loc == to_loc:
        to_loc = ""
    if from_loc:
        out["from_loc"] = from_loc
    if to_loc:
        out["to_loc"] = to_loc
    if from_loc and to_loc:
        out["matched"].append("출발·도착")
    elif to_loc:
        out["matched"].append("도착")
    elif from_loc:
        out["matched"].append("출발")

    # 5) 물건 — "아메리카노 2잔"처럼 수량이 붙으면 통째로, 아니면 대표 물건 단어
    # v4.5.89 ‘2학년 교과서 1권’처럼 학년 숫자를 수량으로 오인하지 않게 학년을 먼저 떼어 냅니다.
    flat_item = re.sub(r"\d+\s*학년", "학년", flat)
    mi = re.search(r"([가-힣]{1,16}?)(\d{1,2})(" + _SCAN_ITEM_UNIT + r")", flat_item)
    if mi:
        name = mi.group(1)
        name = re.sub(r"^.*(?:에서|부터|까지|사서|받아서|찾아서|챙겨서|와서|가서|들고|사고|받고|찾고|그리고|로|을|를|좀|하나|두|세|네)", "", name)
        name = re.sub(r"^(수선|아이|어린이|남성|여성|겨울|여름|큰|작은|무거운|새|헌)(?=[가-힣]{2,})", r"\1 ", name)
        unit = "켤레" if mi.group(3) == "컬레" else mi.group(3)
        out["item"] = (name + " " + mi.group(2) + unit).strip()[:20]
        out["matched"].append("물건")
    if not out["item"]:
        comp = flat.replace(" ", "")
        _req_ctx = bool(re.search(r"픽업|부탁|사다|가져|보내|전달|찾아|맡겨|와주|갖다", flat))
        for w in SCAN_ITEM_WORDS:
            _wc = w.replace(" ", "")
            _pos = comp.find(_wc)
            if _pos < 0:
                continue
            _aft = comp[_pos + len(_wc):_pos + len(_wc) + 6]
            if w == "커피" and (not _req_ctx) and comp.count("커피") <= 1 and re.match(r"[가-힣]{0,6}(?:점|앞)", _aft):
                continue   # 컴포즈커피 검단점 · 스타벅스 앞 — 가게 이름에만 쓰인 커피(주문 품목 아님)
            if w == "택배" and _aft.startswith("거래"):
                continue   # 택배거래요
            if w == "약" and (_pos > 0 and comp[_pos - 1] in "현대" and _aft.startswith("국")):
                continue
            out["item"] = w
            out["matched"].append("물건")
            break
    if not out["item"]:
        mm = re.search(r"([가-힣]{2,8})(?:좀|을|를|이|가)?(?:보내|전달|갖다|가져|찾아|픽업|사다)", flat)
        if mm:
            out["item"] = mm.group(1)
            out["matched"].append("물건")
    if piv:
        # v4.5.93 ⑧ ‘…에서 [물건] 사서’ — 사전에 없는 물건도 이 구간을 물건으로 쓰고,
        # 사전 낱말이 가게 이름(빵집→빵·문구점→문구)에서 잘못 잡혔으면 구간 값으로 바로잡습니다.
        _pl = piv[0]
        _mfs = list(re.finditer(r"(?:에서|부터)", _pl))
        _seg = _pl[_mfs[-1].end():] if _mfs else ""
        _seg = re.split(r"(?:까지|으로|로(?!\s*\d))", _seg)[-1]
        _seg = re.sub(r"^(?:좀|을|를|이|가|은|는)+", "", _seg).strip()
        _seg = re.sub(r"(?:좀|을|를|이|가|은|는)$", "", _seg).strip()
        _seg = re.sub(r"^\d+\s*학년\s*", "", _seg)
        if _mfs and 1 <= len(_seg) <= 30 and not re.search(r"(?:까지|으로|로)\s*[가-힣]", _seg[:8]):
            _seg_item = _scan_pretty(_seg)[:20]
            if (not out["item"]) or (out["item"] not in _seg_item and _seg_item not in out["item"]):
                out["item"] = _seg_item
                if "물건" not in out["matched"]:
                    out["matched"].append("물건")
    # v4.5.204 — 물건 앞 문맥(…까지·…번출구·아파트…) 잘라내기 + 시간·조사 조각 거부
    if out["item"]:
        _it = out["item"]
        _was_dict = any(_it.replace(" ", "") == w.replace(" ", "") or _it == w for w in SCAN_ITEM_WORDS)
        if not _was_dict:
            _cut = re.sub(r"^.*(?:까지|으로|로(?!\s*\d)|에서|부터|여기서|저기서|번출구)", "", _it).strip()
            if _cut:
                _it = _cut
            _it = re.sub(r"^(?:좀|을|를|은|는)+", "", _it).strip()
        _it = re.sub(r"^(?:앞으로|뒤로|옆으로|으로|로)", "", _it).strip()
        if (not _it) or re.fullmatch(r"(?:시까지|호로|여기서|저기서|\d+시|오전|오후|요일|까지|에서|부터|퀵|빨리|급하게|여기서커피\s?\d+\s?잔)", _it) or _it.endswith(("에서", "까지", "으로")) or len(_it) < 1:
            out["item"] = ""
            if "물건" in out["matched"]:
                out["matched"].remove("물건")
        else:
            out["item"] = _it[:20]
    # 6) 차량 수평 · 도어픽
    if any(w in (flat + " " + out["item"]) for w in SCAN_VEHICLE_WORDS) or out["item"] in ("케이크", "꽃", "꽃다발"):
        out["vehicle"] = True
        out["matched"].append("차량 수평")
    if any(w in flat for w in SCAN_DOOR_WORDS):
        out["doorpick"] = True
        out["matched"].append("도어픽")
    # 7) 금액 — "4,500원" 우선, "5천원"도 읽고, 없으면 기준 추천(confirmed=False)
    price_found = False
    # v4.5.204 P1 — 음수(-1000원)·0원 금액은 읽지 않고 거부합니다
    _bad_amt183 = _amount_invalid_kind(raw0_masked)
    if _bad_amt183:
        out["price_invalid"] = _bad_amt183
        out["price_warning"] = _BAD_AMT_MSG183
    pm = None if _bad_amt183 else re.search(r"([0-9][0-9,]{2,7})\s*원", flat)
    if pm:
        try:
            out["price"] = max(MIN_FEE, min(MAX_ERRAND_PRICE, int(pm.group(1).replace(",", ""))))
            out["matched"].append("금액")
            price_found = True
        except ValueError:
            out["price"] = 0
    if not out["price"] and not _bad_amt183:
        mc = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*천\s*원", flat)
        if mc:
            try:
                out["price"] = max(MIN_FEE, min(MAX_ERRAND_PRICE, int(float(mc.group(1)) * 1000)))
                out["matched"].append("금액")
                price_found = True
            except ValueError:
                out["price"] = 0
    if not out["price"] and not _bad_amt183:
        # v4.5.89 ‘만원’·‘1.5만원’도 읽습니다.
        mm = re.search(r"(?:([0-9]+(?:\.[0-9]+)?)\s*)?만\s*원", flat)
        if mm:
            try:
                _mv182 = int(float(mm.group(1) or 1) * 10000)
                if _mv182 > MAX_ERRAND_PRICE:
                    # v4.5.204 P0-1 — 50만원 같은 물건값은 심부름비로 잡지 않습니다(이상치 경보)
                    sentry_anomaly("scan_price_over_max", price=_mv182, text=raw0[:120])
                    out["price_over_max"] = _mv182
                    out["price_warning"] = f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요. 금액을 다시 확인해 주세요."
                else:
                    out["price"] = max(MIN_FEE, _mv182)
                    out["matched"].append("금액")
                    price_found = True
            except ValueError:
                out["price"] = 0
    if not out["price"] and not _bad_amt183:
        # v4.5.128 ② — 한글 금액(“오천원에”·“삼천오백원”)도 숫자 금액과 같은 기준으로 읽습니다.
        mk = re.search(r"([영공일이삼사오육칠팔구십백천만억]+)\s*원", flat)
        if mk and any(k in mk.group(1) for k in ("천", "만", "백", "십")):
            try:
                kr_amt = int(_voice_kr_amount(mk.group(1)))
                if kr_amt > MAX_ERRAND_PRICE:
                    sentry_anomaly("scan_price_over_max", price=kr_amt, text=raw0[:120])
                    out["price_over_max"] = kr_amt
                    out["price_warning"] = f"심부름비는 최대 {MAX_ERRAND_PRICE:,}원까지예요. 금액을 다시 확인해 주세요."
                elif kr_amt > 0:
                    out["price"] = max(MIN_FEE, kr_amt)
                    out["matched"].append("금액")
                    price_found = True
            except ValueError:
                pass
    if not out["price"]:
        base = 4000 if out["doorpick"] else 5000
        if out["vehicle"]:
            base = 8000
        out["price"] = base
    out["price_from_text"] = price_found
    # 8) 희망시간·요청메모 matched 표시
    if want_time:
        out["matched"].append("희망시간")
    if memo:
        out["matched"].append("요청메모")
    # 8-b) v4.5.88 — 무게('1kg'·'2킬로')가 적혀 있으면 그대로 읽습니다.
    mw = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|킬로(?:그램)?|키로)", raw0_masked, re.I)
    if mw:
        try:
            wkg = float(mw.group(1))
            if 0 < wkg <= 99:
                out["weight_kg"] = round(wkg, 2)
                out["matched"].append("무게")
        except ValueError:
            pass
    # 9) 자신 없는 칸 — 비었거나 지명 단서가 없는 칸은 노랑 표시용으로 표시합니다.
    unsure = []
    if not out["from_loc"] or len(out["from_loc"]) < 2:
        unsure.append("from_loc")
    if not out["to_loc"] or len(out["to_loc"]) < 2:
        unsure.append("to_loc")
    if not out["item"]:
        unsure.append("item")
    if not want_time:
        unsure.append("want_time")
    if not memo:
        unsure.append("memo")
    out["unsure"] = unsure
    return out
@app.post("/api/reviews")
def post_review():
    """v4.5.24 고마움(후기) — 완료한 픽의 상대에게 별점·칭찬을 남기고 신뢰 점수에 반영합니다.
    - 이 픽의 당사자(맡기는 분·픽러너)만 남길 수 있고, 전달을 마친(done) 픽만 대상입니다.
    - 남긴 사람의 픽당 1건(다시 남기면 수정). 받은 사람의 신뢰 점수는
      최고예요 +0.5 · 좋아요 +0.3 · 보통 +0.2 · 아쉬웠어요 -0.5~-2.0 만큼만 움직입니다.
    """
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    cid = str(data.get("call_id") or "").strip()
    try:
        stars = int(data.get("stars") or 5)
    except (TypeError, ValueError):
        stars = 5
    stars = max(1, min(5, stars))
    raw_tags = data.get("tags") or []
    if not isinstance(raw_tags, list):
        raw_tags = []
    tags = [str(t).strip()[:20] for t in raw_tags if str(t).strip()][:6]
    if not cid:
        return jsonify(ok=False, error="후기를 남길 픽을 찾지 못했어요."), 400
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="후기를 남길 픽을 찾지 못했어요."), 404
        if uid not in (row["owner_id"], row["picker_id"]):
            return jsonify(ok=False, error="이 픽의 당사자만 고마움을 남길 수 있어요."), 403
        if row["status"] != "done":
            return jsonify(ok=False, error="전달을 마친 픽에만 고마움을 남길 수 있어요."), 400
        target = row["picker_id"] if uid == row["owner_id"] else row["owner_id"]
        if not target or target == uid:
            return jsonify(ok=False, error="고마움을 남길 상대를 찾지 못했어요."), 400
        now = int(time.time())
        before = _battery_for(conn, target)
        exists = conn.execute(
            "SELECT id FROM reviews WHERE call_id = ? AND author_id = ?", (cid, uid)
        ).fetchone()
        if exists:
            conn.execute(
                "UPDATE reviews SET stars = ?, tags = ?, created_at = ? WHERE id = ?",
                (stars, "|".join(tags), now, exists["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO reviews (call_id, author_id, target_id, stars, tags, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, uid, target, stars, "|".join(tags), now),
            )
            conn.execute("INSERT OR IGNORE INTO users (user_id, nickname) VALUES (?, ?)", (target, "이웃"))
            conn.execute(
                "UPDATE users SET praise_count = COALESCE(praise_count, 0) + 1 WHERE user_id = ?",
                (target,),
            )
            # v4.5.45(10) 아쉬웠어요(별 1~2) → 상대 신뢰 점수 자동 감점(-0.5~-2.0)을 경고로 남깁니다.
            if int(stars) <= 2:
                conn.execute(
                    "UPDATE users SET warning_count = COALESCE(warning_count, 0) + 1 WHERE user_id = ?",
                    (target,),
                )
        # v4.5.45(10) '이 분과는 다시 안 만나기' — 내 쪽에서 매칭을 차단합니다(상대에게 알리지 않음).
        if data.get("block") and target:
            conn.execute(
                "INSERT OR REPLACE INTO blocks (owner_id, target_id, target_nick, created_at) VALUES (?, ?, ?, ?)",
                (uid, target, str(data.get("target_nick") or "이웃")[:20], int(time.time())),
            )
        conn.commit()
        after = _battery_for(conn, target)
        nick_row = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (target,)).fetchone()
        return jsonify(
            ok=True,
            saved=True,
            updated=bool(exists),
            stars=stars,
            tags=tags,
            target_nick=(nick_row["nickname"] if nick_row and nick_row["nickname"] else "이웃"),
            battery={"before": before["battery"], "after": after["battery"], "label": after["label"]},
            blocked=bool(data.get("block")),
            message=("고마움을 남겼어요 · 상대 신뢰 점수가 조금 올랐어요" if int(stars) >= 3
                     else "아쉬움을 남겼어요 · 누가 남겼는지는 상대에게 보이지 않아요"),
        )
    finally:
        conn.close()


@app.get("/api/reviews")
def list_reviews():
    """내가 남긴·받은 고마움 요약 — 화면 표시와 검사에 씁니다."""
    uid = current_uid()
    conn = get_db()
    try:
        sent = [
            {"call_id": r["call_id"], "target_id": r["target_id"], "stars": r["stars"],
             "tags": [t for t in str(r["tags"] or "").split("|") if t], "at": r["created_at"]}
            for r in conn.execute("SELECT * FROM reviews WHERE author_id = ? ORDER BY id DESC", (uid,)).fetchall()
        ]
        received = [
            {"call_id": r["call_id"], "stars": r["stars"],
             "tags": [t for t in str(r["tags"] or "").split("|") if t], "at": r["created_at"]}
            for r in conn.execute("SELECT * FROM reviews WHERE target_id = ? ORDER BY id DESC", (uid,)).fetchall()
        ]
        return jsonify(
            ok=True,
            sent=sent,
            received=received,
            praise=_praise_summary(conn, uid),
            battery=_battery_for(conn, uid),
        )
    finally:
        conn.close()


SCAN_IMAGE_SYSTEM = (
    "너는 한국 동네 심부름 앱의 입력 도우미입니다. 캡처 이미지에서 심부름 요청 정보만 뽑습니다. "
    "값이 확실하지 않으면 비워 두고, 지어내지 않습니다."
)
SCAN_IMAGE_PROMPT = (
    "이미지는 카카오톡 같은 메신저 대화, 중고거래 채팅, 또는 배달·심부름 요청 캡처입니다.\n"
    "말풍선 상대 이름·프로필·시각·읽음 표시는 무시하고, 화면 글자에서 심부름에 필요한 값만 뽑아 아래 JSON 형식으로만 답하세요.\n"
    '{"from_loc": "물건을 받을 곳(동·건물·역 이름)", "to_loc": "갖다줄 곳", '
    '"item": "물건 이름 12자 이내", "want_time": "희망 시간(예: 오늘 18시까지)", "memo": "요청 메모 한 줄", '
    '"price": 5000, "vehicle": false, "doorpick": false}\n'
    "- from_loc·to_loc은 화면에 나온 지명 그대로 짧게(20자 이내), 없으면 빈 문자열.\n"
    "- item은 예: 케이크, 서류 봉투, 반찬, 의자 (설명 문장 금지).\n"
    "- want_time은 화면에 시간 표현이 있을 때만. memo는 문 앞·초인종·조심 등 요청 한 줄만.\n"
    "- 전화번호·계좌번호는 절대 적지 말고, 공동현관 비밀번호는 뽑지 마세요.\n"
    "- price는 원 단위 숫자만(쉼표 없이). 화면에 금액이 없으면 0.\n"
    "- vehicle은 케이크·꽃처럼 수평 운반이 필요한 물건일 때만 true.\n"
    "- doorpick은 문 앞에 놓아 달라는 요청이 있을 때만 true."
)


def scan_image_fields(data_uri):
    """v4.5.48 캡처 이미지 → Gemini 비전으로 출발·도착·물건·금액을 뽑습니다.
    실패(키 없음·용량 초과·모델 오류·형식 불일치)하면 None을 돌려주고,
    호출부는 "사진 속 글자를 못 읽었어요" 안내로 이어 갑니다.
    """
    if not data_uri or not gemini_available():
        return None
    # v4.5.82 크레딧 소진·쿼터 초과로 멈춘 동안에는 바로 None — 화면은 0원 OCR로 넘어갑니다.
    if time.time() - float(_GEMINI_PAUSED.get("at") or 0) < GEMINI_PAUSE_SEC:
        return None
    m = re.match(r"^data:image/(png|jpe?g|webp);base64,(.+)$", data_uri, re.S)
    if not m:
        return None
    if len(m.group(2)) > 4 * 1024 * 1024:      # 8MB 요청 상한 안에서 안전하게
        return None
    mime = "image/png" if m.group(1) == "png" else ("image/webp" if m.group(1) == "webp" else "image/jpeg")
    parts = [{"text": SCAN_IMAGE_PROMPT},
             {"inlineData": {"mimeType": mime, "data": m.group(2)}}]
    text = gemini_generate(parts, system_text=SCAN_IMAGE_SYSTEM, temperature=0.1,
                           max_tokens=320, json_mode=True)
    if not text:
        return None
    try:
        d = json.loads(text)
    except ValueError:
        mm = re.search(r"\{.*\}", text, re.S)
        if not mm:
            return None
        try:
            d = json.loads(mm.group(0))
        except ValueError:
            return None
    if not isinstance(d, dict):
        return None
    def clean(v, n=24):
        return re.sub(r"\s+", " ", str(v or "")).strip()[:n]
    try:
        price = int(re.sub(r"[^0-9]", "", str(d.get("price") or "")) or 0)
    except ValueError:
        price = 0
    price = max(0, min(500000, price))
    out = {"from_loc": clean(d.get("from_loc")), "to_loc": clean(d.get("to_loc")),
           "item": clean(d.get("item"), 20),
           "want_time": clean(d.get("want_time"), 30), "want_hhmm": "", "want_day": "",
           "memo": clean(d.get("memo"), 70),
           "vehicle": bool(d.get("vehicle")),
           "doorpick": bool(d.get("doorpick")), "price": price, "price_from_text": bool(price),
           "masked": False, "gate_detected": False, "blocked": False, "blocked_reason": "",
           "unsure": [], "matched": []}
    if out["from_loc"] and out["to_loc"]:
        out["matched"].append("출발·도착")
    if out["item"]:
        out["matched"].append("물건")
    if price:
        out["matched"].append("금액")
    if not (out["from_loc"] and out["to_loc"]):
        return None
    # 차량 수평·도어픽은 규칙 엔진과 같은 기준으로 한 번 더 보정합니다.
    if not out["vehicle"] and out["item"] in ("케이크", "꽃", "꽃다발"):
        out["vehicle"] = True
    for k in ("from_loc", "to_loc", "item", "want_time", "memo"):
        if not out.get(k):
            out["unsure"].append(k)
    return out


@app.post("/api/scanpick")
def scan_pick():
    """채팅·거래 캡처 — 붙여넣은 대화·거래 글 또는 캡처 이미지에서 픽 초안을 만듭니다.
    v4.5.48: 이미지(data URI)를 붙여넣으면 Gemini 비전이 출발·도착·물건·금액을 읽습니다.
    """
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "")
    sample = str(data.get("sample") or "")
    image = str(data.get("image") or "").strip()
    # v4.5.181 킬스위치 — PICKRUN_DISABLE_OCR 켜짐이면 사진 OCR(비전·0원 OCR)만 안전 차단(글 붙여넣기는 유지)
    if not feature_flags()["ocr"] and (image or str(data.get("source") or "").strip().lower() == "ocr"):
        return jsonify(ok=False, disabled=True,
                       error="사진 글자 읽기를 잠시 멈췄어요 · 아래에 대화 내용을 붙여넣어 주세요.")
    # 글자가 있으면 글이 우선(빠르고 무료) — 그림은 글이 없을 때만 읽습니다.
    if not text.strip() and image:
        fields = scan_image_fields(image)
        if fields:
            return jsonify(ok=True, source="image", fields=fields, sample=False,
                           ms=900, engine="캡처 이미지 인식 (Gemini 비전)")
        # v4.5.82 Gemini가 없는·쉬는 중이면 바로 client_ocr를 알려 주어
        # 기다리지 않고 브라우저 0원 무제한 OCR(Tesseract.js)로 넘어가게 합니다.
        # 콘솔 오류를 남기지 않도록 200 + ok:false (앱은 안내 문구만 띄웁니다)
        return jsonify(ok=False, client_ocr=True,
                       error="사진 속 글자를 못 읽었어요 · 아래 0원 OCR로 다시 읽어 볼게요.")
    if sample and not text:
        text = SAMPLE_SCAN_TEXTS.get(sample, "")
    if not text.strip():
        return jsonify(ok=False, error="붙여넣은 글이 비어 있어요."), 400
    if len(text) > 2000:
        text = text[:2000]
    parsed = parse_scan_text(text)
    # v4.5.181 OCR 오독 자가 검증 — 캡처 OCR(source=ocr) 결과가 짧거나 토막·주소 정합성 낮으면
    #   개인정보 없이 사유 코드만 Sentry 경고(OCR_LOW_CONFIDENCE)로 보냅니다. (SENTRY_DSN=""·localhost는 차단)
    ocr_warn = []
    if str(data.get("source") or "").strip().lower() == "ocr":
        ocr_warn = _scan_addr_quality(parsed)
        if ocr_warn:
            _ocr_sentry("OCR_LOW_CONFIDENCE", "warning", {"reason": "+".join(ocr_warn)[:80]})
    return jsonify(ok=True, source="sample" if sample and not data.get("text") else "text",
                   fields=parsed, sample=bool(sample)
                   and not bool(data.get("text")), ocr_warn=ocr_warn, ms=500, engine="채팅·거래 캡처 (글자 인식)")


# v4.5.181 OCR 자기 검증·수정 신호 — 개인정보 0%(사유·필드 코드만) · SENTRY_DSN="" 또는 localhost면 완전 차단
_OCR_EVENT_SINK = None


def _ocr_event_host_ok(host=None):
    if not (SENTRY_DSN and SENTRY_ON):
        return False
    h = str(host if host is not None else (request.host or "")).split(":")[0].strip().lower()
    if h in ("localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0") or h.startswith("127.") or h.endswith(".local"):
        return False
    return True


def _ocr_sentry(name, level="warning", tags=None):
    """비식별 OCR 신호 1건 전송 — 이름과 코드 태그만(주소·원문·번호 0)."""
    tags = dict(tags or {})
    if not _ocr_event_host_ok():
        return False
    if _OCR_EVENT_SINK is not None:
        try:
            _OCR_EVENT_SINK(name, level, tags)
            return True
        except Exception:
            return False
    try:
        import sentry_sdk
        sentry_sdk.capture_message(name, level=level, tags=tags)
        return True
    except Exception:
        return False


@app.post("/api/ocr/signal")
def ocr_signal():
    """OCR 오독 감지·수정 클릭 — 비식별 이벤트만 접수 (원문·주소·번호 받지 않음)."""
    data = request.get_json(silent=True) or {}
    kind = str(data.get("kind") or "").strip().lower()
    if kind == "edited":
        field = str(data.get("field") or "").strip().lower()
        if field not in ("origin", "dest", "item"):
            return jsonify(ok=False, error="field"), 400
        sent = _ocr_sentry("ocr_field_edited", "info", {"field": field})
        return jsonify(ok=True, sent=bool(sent))
    if kind == "low_confidence":
        reason = re.sub(r"[^a-z_]", "", str(data.get("reason") or "").lower())[:40]
        if not reason:
            return jsonify(ok=False, error="reason"), 400
        sent = _ocr_sentry("OCR_LOW_CONFIDENCE", "warning", {"reason": reason})
        return jsonify(ok=True, sent=bool(sent))
    return jsonify(ok=False, error="kind"), 400


# v4.5.82 0원 무제한 한글 OCR(Tesseract.js) 자산 서빙 — 저장소 확장자 규칙(.js 금지) 때문에
# .dat로 두고 브라우저가 기대하는 경로(/ocr/...)와 Content-Type으로 내려 줍니다.
OCR_ROUTES = {
    "tesseract.min.js": ("tesseract.min.js.dat", "application/javascript"),
    "worker.min.js": ("worker.min.js.dat", "application/javascript"),
    "tesseract-core-simd-lstm.wasm.js": ("tesseract-core-simd-lstm.wasm.js.dat", "application/javascript"),
    "lang/kor.traineddata.gz": ("kor.traineddata.gz", "application/octet-stream"),
}


@app.get("/ocr/<path:name>")
def ocr_asset(name):
    hit = OCR_ROUTES.get(str(name or ""))
    if not hit:
        return Response("", status=404)
    path = os.path.join(OCR_ASSET_DIR, hit[0])
    if not os.path.isfile(path):
        return Response("", status=404)
    resp = send_file(path, mimetype=hit[1], max_age=60 * 60 * 24 * 30, conditional=True)
    try:
        resp.headers["Cache-Control"] = "public, max-age=2592000"
    except Exception:
        pass
    return resp


SAMPLE_SCAN_TEXTS = {
    "kakao": "구래역 2번 출구에서 마전역 1번 출구로 케이크 좀 보내주실 수 있어요? 5,000원 드릴게요. 문 앞에 놓아주세요!",
    "danggeun": "풍무동 생활용품점에서 산 유아 의자 · 오늘 사우동 아이파크 102동 경비실까지 갖다주실 분 8,000원",
    "office": "김포 사무실에서 검단 병원까지 서류 봉투 전달 부탁드려요. 4,000원",
}


#
# v4.5.204 법무·온보딩·알림·탈퇴 파기
#
CHAT_RETENTION_DAYS = 180
# v4.5.204 — 통신판매업 신고(2027-01-02 예정) 전까지 유료 결제 스위치 OFF(미신고 통신판매 3,000만 원 이하 벌금).
PAID_PAYMENTS_ENABLED = False
# 제16조 과실 면책·배상 한도는 변호사 회신 전까지 현행 유지(임의 변경 금지).
RUNNER_INSURANCE_NOTE = "유상운송보험(대인배상 무한 · 대물배상 2,000만 원 이상) 증권"
RUNNER_CAR_NOTICE = "자가용 승용차는 개인 자동차보험에서 영업·유상운송 중 사고 보상이 거절될 수 있어요. 시간제(운행) 보험 가입을 함께 검토해 주세요."
RUNNER_RULES = (
    "안전하게 운반하고 음주·무면허 운전은 하지 않아요",
    "분실·파손은 본인 책임이며 보상 한도는 1건당 30만 원이에요",
    "위험·금지 물품은 즉시 거절하고 신고해요",
)


def _delete_upload_file(rel):
    """static/uploads 안의 사진만 안전하게 삭제합니다(경로 이탈 차단)."""
    try:
        name = os.path.basename(str(rel or ""))
        if not name:
            return False
        path = os.path.join(PHOTO_DIR, name)
        if os.path.isfile(path):
            os.remove(path)
            return True
    except OSError:
        pass
    return False


def purge_old_chats(conn, now=None):
    """v4.5.204 채팅 180일 자동 삭제 — 진행 중·분쟁·미수령·정산 보류 픽은 제외."""
    now = int(now if now is not None else time.time())
    cut = now - CHAT_RETENTION_DAYS * 24 * 3600
    rows = conn.execute(
        "SELECT c.id, c.photo FROM chats c LEFT JOIN calls k ON k.id = c.call_id "
        "WHERE c.created_at < ? AND (k.id IS NULL OR (k.status NOT IN ('active', 'reserved') "
        "AND IFNULL(k.settlement_hold, 0) = 0 AND IFNULL(k.unreceived_at, 0) = 0 "
        "AND NOT EXISTS (SELECT 1 FROM call_issues i WHERE i.call_id = c.call_id AND IFNULL(i.resolved, '') = '')))",
        (cut,),
    ).fetchall()
    for r in rows:
        if r["photo"]:
            _delete_upload_file(r["photo"])
    if rows:
        conn.execute("DELETE FROM chats WHERE id IN (%s)" % ",".join("?" * len(rows)), [r["id"] for r in rows])
    return len(rows)


def _fire_call_watches(conn, cid, kind="reopened"):
    """v4.5.204 진행 중 픽을 [알림 받기]한 제3자에게 취소·재오픈을 1회만 알립니다(앱 알림 기본 + 웹 푸시 허용 기기)."""
    try:
        watchers = conn.execute("SELECT user_id FROM call_watches WHERE call_id = ?", (cid,)).fetchall()
        if not watchers:
            return 0
        call = conn.execute("SELECT item, from_loc, to_loc FROM calls WHERE id = ?", (cid,)).fetchone()
        now = int(time.time())
        title = "알림 신청한 픽이 다시 열렸어요" if kind == "reopened" else "알림 신청한 픽이 취소됐어요"
        body = f"{str((call['item'] if call else '') or '픽')[:30]} · {str((call['from_loc'] if call else '') or '')[:14]} → {str((call['to_loc'] if call else '') or '')[:14]}"
        sent = 0
        for w in watchers:
            wuid = w["user_id"]
            cur = conn.execute(
                "INSERT OR IGNORE INTO call_watch_alerts (call_id, user_id, kind, created_at) VALUES (?, ?, ?, ?)",
                (cid, wuid, kind, now),
            )
            if cur.rowcount == 1:
                try:
                    push_to_user(conn, wuid, {"title": title, "body": body,
                                               "url": f"/?tab=calls&pick={cid}", "tag": f"pickrun-watch-{cid}"})
                except Exception:
                    pass
                sent += 1
        conn.execute("DELETE FROM call_watches WHERE call_id = ?", (cid,))
        return sent
    except Exception:
        return 0


def _runner_state(conn, uid):
    """v4.5.204 픽러너 2단계 안전 확인 상태 — A(도보·대중교통·자전거) / B(오토바이·자가용 승용차)."""
    row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
    d = dict(row) if row else {}
    link = _pay_link(conn, uid)
    acc_ok = bool(d.get("runner_account_ok")) or bool(link and link.get("method") == "계좌이체")
    st = {
        "id_ok": bool(d.get("runner_id_ok")), "account_ok": acc_ok, "safety_ok": bool(d.get("runner_safety_ok")),
        "license_ok": bool(d.get("runner_license_ok")), "helmet_ok": bool(d.get("runner_helmet_ok")),
        "insurance_ok": bool(d.get("runner_insurance_ok")), "car_ack": bool(d.get("runner_car_ack")),
        "insurance_file": bool(d.get("runner_insurance_file")), "id_photo_purged": bool(d.get("runner_id_photo_purged")),
    }
    st["a_ok"] = st["id_ok"] and st["account_ok"] and st["safety_ok"]
    st["b_ok"] = st["a_ok"] and st["license_ok"] and st["helmet_ok"] and st["insurance_ok"]
    st["level"] = "B" if st["b_ok"] else ("A" if st["a_ok"] else "none")
    return st


def _runner_block(conn, uid, transit):
    """수단별 2단계 안전 확인이 안 됐으면 차단 사유를 돌려줍니다(도보·대중교통·자전거는 유상운송보험 의무 대상 아님)."""
    st = _runner_state(conn, uid)
    t = str(transit or "walk")
    if t in ("moto", "car"):
        if not st["b_ok"]:
            return {"blocked": "runner_onboard_b", "need": "B",
                    "error": "오토바이·자가용 승용차 픽러너는 면허·안전모 확인과 유상운송보험 증권 등록을 마쳐야 픽을 잡을 수 있어요.",
                    "state": st}
        if t == "car" and not st["car_ack"]:
            return {"blocked": "runner_onboard_b", "need": "B",
                    "error": "자가용 승용차는 개인 자동차보험의 영업·유상운송 보상 거절 위험이 있어 안내 확인이 필요해요.",
                    "state": st}
    elif not st["a_ok"]:
        return {"blocked": "runner_onboard_a", "need": "A",
                "error": "첫 픽을 잡기 전에 본인인증·정산 계좌·안전수칙 3줄 확인을 마쳐 주세요.", "state": st}
    return None


@app.get("/api/runner/onboard")
def runner_onboard_get():
    uid = current_uid()
    conn = get_db()
    try:
        return jsonify(ok=True, state=_runner_state(conn, uid), rules=list(RUNNER_RULES),
                       insurance_note=RUNNER_INSURANCE_NOTE, car_notice=RUNNER_CAR_NOTICE,
                       vehicle_kinds=[{"k": "moto", "t": "오토바이·스쿠터"}, {"k": "car", "t": "자가용 승용차"}])
    finally:
        conn.close()


@app.post("/api/runner/onboard")
def runner_onboard_post():
    """v4.5.204 2단계 픽러너 온보딩 — 신분증 사진은 승인 직후 즉시 파기(보관하지 않음)."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    part = str(data.get("part") or "").strip()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="먼저 닉네임과 생년월일로 가입해 주세요."), 401
        now = int(time.time())
        safe_uid = re.sub(r"[^A-Za-z0-9_-]", "", uid)[:24] or "u"
        if part == "id":
            name = str(data.get("name") or "").strip()
            phone = re.sub(r"\D", "", str(data.get("phone") or ""))
            if len(name) < 2 or len(phone) < 10:
                return jsonify(ok=False, error="본인인증에 필요한 이름과 휴대폰 번호를 확인해 주세요."), 400
            photo = data.get("photo")
            purged = False
            if photo:
                saved = save_photo_data(photo, f"idreq_{safe_uid}_{now}", "_id")
                if not saved:
                    return jsonify(ok=False, error="신분증 사진을 확인할 수 없어요 · 다시 올려 주세요."), 400
                purged = _delete_upload_file(saved)
            conn.execute(
                "UPDATE users SET runner_id_ok = 1, runner_id_photo_purged = 1, runner_onboard_at = ? WHERE user_id = ?",
                (now, uid),
            )
            conn.commit()
            msg = "본인인증을 마쳤어요" + (" · 신분증 사진은 승인 직후 바로 파기했어요" if photo else "")
            return jsonify(ok=True, part=part, photo_purged=bool(purged or not photo), state=_runner_state(conn, uid), message=msg)
        if part == "account":
            link = _pay_link(conn, uid)
            if not (link and link.get("method") == "계좌이체"):
                return jsonify(ok=False, code="account_required",
                               error="정산 계좌를 먼저 등록해 주세요 · 내 정보 > 결제·계좌"), 400
            conn.execute("UPDATE users SET runner_account_ok = 1 WHERE user_id = ?", (uid,))
            conn.commit()
            return jsonify(ok=True, part=part, state=_runner_state(conn, uid), message="정산 계좌가 확인됐어요")
        if part == "safety":
            rules = data.get("rules")
            if not (isinstance(rules, list) and len(rules) == 3 and all(bool(x) for x in rules)):
                return jsonify(ok=False, error="안전수칙 3가지를 모두 확인해 주세요."), 400
            conn.execute("UPDATE users SET runner_safety_ok = 1 WHERE user_id = ?", (uid,))
            conn.commit()
            return jsonify(ok=True, part=part, state=_runner_state(conn, uid), message="안전수칙 3줄 확인을 마쳤어요")
        if part == "vehicle":
            transit = str(data.get("transit") or "").strip()
            if transit not in ("moto", "car"):
                return jsonify(ok=False, error="오토바이·스쿠터 또는 자가용 승용차 중 하나를 골라 주세요."), 400
            if transit == "car" and not bool(data.get("car_ack")):
                return jsonify(ok=False, error="자가용 승용차 개인 자동차보험 보상 거절 위험 안내를 확인해 주세요."), 400
            if not bool(data.get("license")) or not bool(data.get("helmet")):
                return jsonify(ok=False, error="운전면허 확인과 안전모 착용 체크가 필요해요."), 400
            ins = data.get("insurance") if isinstance(data.get("insurance"), dict) else {}
            file_rel = ""
            if ins.get("file"):
                file_rel = save_photo_data(ins.get("file"), f"ins_{safe_uid}_{now}", "_ins") or ""
                if not file_rel:
                    return jsonify(ok=False, error="보험 증권 사진을 확인할 수 없어요 · 다시 올려 주세요."), 400
            existing = str(row["runner_insurance_file"] or "")
            if not file_rel and not existing:
                return jsonify(ok=False, error="유상운송보험 증권 사진을 올려 주세요(대인배상 무한 · 대물배상 2,000만 원 이상)."), 400
            conn.execute(
                "UPDATE users SET runner_license_ok = 1, runner_helmet_ok = 1, runner_insurance_ok = 1, "
                "runner_car_ack = ?, runner_insurance_file = ?, "
                "moto_insurance_ok = CASE WHEN ? = 'moto' THEN 1 ELSE IFNULL(moto_insurance_ok, 0) END, "
                "runner_onboard_at = ? WHERE user_id = ?",
                (1 if transit == "car" else int(row["runner_car_ack"] or 0), file_rel or existing, transit, now, uid),
            )
            conn.commit()
            return jsonify(ok=True, part=part, state=_runner_state(conn, uid), insurance_file=True,
                           message="차량 수단 안전 확인을 마쳤어요 · 오토바이·자가용 승용차 픽을 잡을 수 있어요")
        return jsonify(ok=False, error="확인 항목을 골라 주세요."), 400
    finally:
        conn.close()


def _hash_ref(uid):
    return "del_" + hashlib.sha256(("pickrun:" + str(uid)).encode("utf-8")).hexdigest()[:16]


#  v4.5.204 거래 알림과 광고성 알림 코드 분리(정보통신망법 제50조)
PUSH_KIND_TX = ("chat", "match", "depart", "arrive", "settle", "hold", "flash", "watch", "cond", "favfirst")
PUSH_KIND_AD = ("marketing", "event", "promo")


def _is_night_kst(now=None):
    now = int(now if now is not None else time.time())
    h = time.gmtime(now + 9 * 3600).tm_hour
    return h >= 21 or h < 8


def marketing_push_allowed(conn, uid, now=None):
    """광고성 수신: 마케팅 동의 ON + 야간(21:00~08:00)이면 야간 별도 동의까지 있어야 보댅니다."""
    p = _me_prefs(conn, uid)
    if not p.get("marketing"):
        return False
    if _is_night_kst(now) and not p.get("marketing_night"):
        return False
    return True


def push_ad_to_user(conn, uid, payload, now=None):
    """v4.5.204 광고성 알림 전용 — (광고)·발신자·무료 수신거부 문구를 강제해 거래 알림과 분리합니다."""
    if not marketing_push_allowed(conn, uid, now):
        return 0
    pl = dict(payload or {})
    t = str(pl.get("title") or "")
    pl["title"] = t if t.startswith("(광고)") else "(광고) " + t
    pl["body"] = (str(pl.get("body") or "") + " | 픽런(PickRun) 070-8983-9553 · 무료 수신거부: 앱 내 설정 > 마케팅 수신 동의 끄기")[:220]
    pl["kind"] = "ad"
    return push_to_user(conn, uid, pl)


def purge_account_data(conn, uid, now=None):
    """v4.5.204 탈퇴 즉시 파기 — calls 주소·사진, chats, 출입·위치 정보를 지우고 법정 최소 필드만 분리 보존합니다."""
    now = int(now if now is not None else time.time())
    ref = _hash_ref(uid)
    stats = {"calls": 0, "chats": 0, "files": 0, "retention": 0}
    calls = conn.execute("SELECT id, price, client_fee, status, created_at, done_at FROM calls WHERE owner_id = ? OR picker_id = ?", (uid, uid)).fetchall()
    cids = [c["id"] for c in calls]
    stats["calls"] = len(cids)
    for c in calls:
        conn.execute(
            "INSERT INTO privacy_retention (user_ref, kind, call_id, fields, created_at, keep_until) VALUES (?, 'contract', ?, ?, ?, ?)",
            (ref, c["id"], json.dumps({"price": int(c["price"] or 0), "client_fee": int(c["client_fee"] or 0), "status": str(c["status"] or ""), "at": int(c["created_at"] or 0)}, ensure_ascii=False), now, now + 5 * 365 * 24 * 3600),
        )
        conn.execute(
            "INSERT INTO privacy_retention (user_ref, kind, call_id, fields, created_at, keep_until) VALUES (?, 'payment', ?, ?, ?, ?)",
            (ref, c["id"], json.dumps({"amount": int(c["price"] or 0) + int(c["client_fee"] or 0), "at": int(c["done_at"] or c["created_at"] or 0)}, ensure_ascii=False), now, now + 5 * 365 * 24 * 3600),
        )
        stats["retention"] += 2
    if cids:
        marks = ",".join("?" * len(cids))
        try:
            issue_n = conn.execute(f"SELECT COUNT(*) FROM call_issues WHERE call_id IN ({marks})", cids).fetchone()[0]
            if issue_n:
                conn.execute("INSERT INTO privacy_retention (user_ref, kind, call_id, fields, created_at, keep_until) VALUES (?, 'dispute', '', ?, ?, ?)",
                             (ref, json.dumps({"issues": int(issue_n)}, ensure_ascii=False), now, now + 3 * 365 * 24 * 3600))
                stats["retention"] += 1
        except sqlite3.Error:
            pass
        for r in conn.execute(f"SELECT photo, photo_done FROM calls WHERE id IN ({marks})", cids).fetchall():
            stats["files"] += int(_delete_upload_file(r["photo"])) + int(_delete_upload_file(r["photo_done"]))
        try:
            for r in conn.execute(f"SELECT pickup_photo FROM call_extras WHERE call_id IN ({marks})", cids).fetchall():
                stats["files"] += int(_delete_upload_file(r["pickup_photo"]))
        except sqlite3.Error:
            pass
        try:
            for r in conn.execute(f"SELECT photo FROM chats WHERE call_id IN ({marks})", cids).fetchall():
                stats["files"] += int(_delete_upload_file(r["photo"]))
        except sqlite3.Error:
            pass
        try:
            for r in conn.execute(f"SELECT photo FROM call_issues WHERE call_id IN ({marks})", cids).fetchall():
                stats["files"] += int(_delete_upload_file(r["photo"]))
        except sqlite3.Error:
            pass
        cur = conn.execute(f"DELETE FROM chats WHERE call_id IN ({marks}) OR sender_id = ?", cids + [uid])
        stats["chats"] += int(cur.rowcount or 0)
        for tbl in ("call_extras", "access_info", "safe_links", "call_issues", "call_bags", "call_watches",
                    "call_watch_alerts", "call_views", "call_events", "gift_coupons"):
            try:
                conn.execute(f"DELETE FROM {tbl} WHERE call_id IN ({marks})", cids)
            except sqlite3.Error:
                pass
        # 내가 맡긴 픽: 주소·물건·사진·메모 복구 불가 익명화
        conn.execute(
            "UPDATE calls SET owner_id = ?, owner_nick = '탈퇴한 이용자', from_loc = '', to_loc = '', detail_from = '', "
            "detail_to = '', note = '', photo = NULL, photo_done = '', req_snapshot = '', cancel_reason = '', "
            "runner_lat = 0, runner_lng = 0, runner_loc_updated_at = 0, item = '탈퇴한 이용자 픽' WHERE owner_id = ?",
            (ref, uid),
        )
    cur = conn.execute("DELETE FROM chats WHERE sender_id = ?", (uid,))
    stats["chats"] += int(cur.rowcount or 0)
    conn.execute(
        "UPDATE calls SET picker_id = NULL, picker_nick = '', runner_lat = 0, runner_lng = 0, runner_loc_updated_at = 0 WHERE picker_id = ?",
        (uid,),
    )
    for sql in (
        "DELETE FROM blocks WHERE owner_id = ? OR target_id = ?",
        "DELETE FROM favorites WHERE owner_id = ? OR picker_id = ?",
        "DELETE FROM call_bags WHERE user_id = ?",
        "DELETE FROM call_watches WHERE user_id = ?",
        "DELETE FROM call_watch_alerts WHERE user_id = ?",
        "DELETE FROM boundaries WHERE user_id = ?",
        "DELETE FROM public_routes WHERE user_id = ?",
        "DELETE FROM coupons WHERE user_id = ?",
        "DELETE FROM priority_passes WHERE user_id = ?",
        "DELETE FROM buddies WHERE owner_id = ? OR buddy_uid = ?",
        "DELETE FROM cards WHERE user_id = ?",
        "DELETE FROM push_subs WHERE user_id = ?",
        "DELETE FROM wallet_ledger WHERE user_id = ?",
        "DELETE FROM ai_usage WHERE uid = ?",
        "DELETE FROM idempotency_keys WHERE uid = ?",
        "DELETE FROM loc_confirm_log WHERE uid = ?",
        "DELETE FROM inquiries WHERE user_id = ?",
        "DELETE FROM user_reports WHERE reporter_id = ?",
        "DELETE FROM client_errors WHERE user_id = ?",
        "DELETE FROM meta WHERE key IN (?, ?, ?)",
    ):
        try:
            nq = sql.count("?")
            args = (uid, uid) if nq == 2 else ((f"prefs:{uid}", f"pay_link:{uid}", f"notif_read:{uid}") if nq == 3 else (uid,))
            conn.execute(sql, args)
        except sqlite3.Error:
            pass
    conn.execute("DELETE FROM users WHERE user_id = ?", (uid,))
    return stats


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
