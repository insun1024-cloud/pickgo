"""픽고(PickGo) · 외부 배포용 웹앱 (Flask + SQLite, 0원 배포 가능)

- GET  /                     : 앱 화면 (PWA)
- GET  /terms                : 이용약관·개인정보처리방침·운영정책 전문
- GET  /api/load, /api/me    : 콜 목록·내 정보
- POST /api/calls ...        : 콜 등록·수락·진행·취소·채팅

브라우저마다 pickgo_uid 쿠키로 임시 사용자 구분을 합니다(실제 본인인증 아님, 테스트용).
"""

import html as html_lib
import os
import re
import sqlite3
import time
import uuid
from flask import Flask, Response, jsonify, make_response, render_template, request

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except OSError:
    DATA_DIR = BASE_DIR
DB_PATH = os.path.join(DATA_DIR, "pickgo.db")
TERMS_PATH = os.environ.get("TERMS_PATH", os.path.join(BASE_DIR, "terms.md"))
APP_VERSION = "1.0.0"

# 서비스워커 원문. 별도 .js 파일 없이 앱 코드 안에서 바로 내보냅니다.
SW_JS = '''/* 픽고(PickGo) 서비스워커 · 앱 껍데기만 캐시해서 두 번째 실행부터 빠르게 뜨게 합니다.
   - 화면(HTML)은 네트워크 우선(항상 최신), 실패하면 캐시
   - /api/ 요청은 캐시하지 않음 (콜·채팅은 항상 최신이어야 함)
   - 이미지·매니페스트는 캐시 우선
*/
const CACHE_NAME = "pickgo-shell-v1";
const SHELL = [
  "/",
  "/terms",
  "/static/logo.png",
  "/static/logo-192.png",
  "/static/logo-512.png",
  "/static/apple-touch-icon.png",
  "/static/favicon.png",
  "/static/manifest.json"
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

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  if (url.pathname === "/sw.js") return;

  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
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
'''

SEED_CALLS = [
    {
        "id": "call_seed_1",
        "owner_id": "seed_u1",
        "owner_nick": "풍무맘",
        "from_loc": "김포 풍무역 2번 출구",
        "to_loc": "사우동 아이파크 정문",
        "item": "닌텐도 스위치 · 🛍️ 손잡이 봉투 있음 · 한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽고페이",
        "price": 7000,
        "client_fee": 500,
        "eta": "도보 14분 · 내 경로 +6분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": 1733480000,
    },
    {
        "id": "call_seed_2",
        "owner_id": "seed_u2",
        "owner_nick": "마산이웃",
        "from_loc": "구래동 이마트 앞",
        "to_loc": "마산동 반도유보라 경비실",
        "item": "약국 처방약 봉투 · 🛍️ 손잡이 봉투 있음 · 한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽고페이",
        "price": 5000,
        "client_fee": 500,
        "eta": "자전거 9분 · 내 경로 +4분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": 1733480100,
    },
    {
        "id": "call_seed_3",
        "owner_id": "seed_u3",
        "owner_nick": "운양아빠",
        "from_loc": "장기동 라베니체 카페 앞",
        "to_loc": "운양동 한강신도시 모담마을",
        "item": "원목 유아 의자 부품 박스 · 🎒 가방 필요 · 에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 10000,
        "client_fee": 500,
        "eta": "대중교통 12분 · 내 경로 +8분",
        "nearby": 0,
        "walk": 0,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": 1733480200,
    },
]


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            nickname TEXT NOT NULL,
            verified INTEGER DEFAULT 1,
            auth_method TEXT DEFAULT 'kakao_pass'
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
            mode TEXT NOT NULL,
            price INTEGER NOT NULL,
            client_fee INTEGER NOT NULL DEFAULT 500,
            eta TEXT NOT NULL,
            nearby INTEGER DEFAULT 1,
            walk INTEGER DEFAULT 1,
            prepaid_ok INTEGER DEFAULT 1,
            status TEXT DEFAULT 'open',
            step INTEGER DEFAULT 0,
            picker_id TEXT,
            picker_nick TEXT,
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
    cnt = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    if cnt == 0:
        for s in SEED_CALLS:
            conn.execute(
                """
                INSERT INTO calls (
                    id, owner_id, owner_nick, from_loc, to_loc, item, mode,
                    price, client_fee, eta, nearby, walk, prepaid_ok,
                    status, step, picker_id, picker_nick, created_at
                ) VALUES (
                    :id, :owner_id, :owner_nick, :from_loc, :to_loc, :item, :mode,
                    :price, :client_fee, :eta, :nearby, :walk, :prepaid_ok,
                    :status, :step, :picker_id, :picker_nick, :created_at
                )
                """,
                s,
            )
    conn.commit()
    return conn


def mask_contacts(text):
    masked = False
    # Mask Korean phone numbers like 010-1234-5678, 01012345678, 02-123-4567
    p1 = re.compile(r"01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}")
    if p1.search(text):
        text = p1.sub("[연락처 보호됨]", text)
        masked = True
    # Mask obvious bank account patterns (10-14 digits with optional dashes)
    p2 = re.compile(r"\b\d{3,6}[-\s]?\d{2,6}[-\s]?\d{3,6}\b")
    if p2.search(text):
        text = p2.sub("[계좌번호 보호됨]", text)
        masked = True
    return text, masked


def current_uid():
    """테스트용 임시 사용자 ID. 실제 로그인·본인인증을 대신하지 않습니다."""
    uid = (request.headers.get("X-User") or request.cookies.get("pickgo_uid") or "owner").strip()
    return uid[:40] or "owner"


def serialize_calls(conn):
    rows = conn.execute("SELECT * FROM calls ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def _inline(text):
    """아주 작은 마크다운 인라인 서식기 (**굵게**, `코드`)."""
    out = html_lib.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return out


def md_to_html(md):
    """약관 마크다운을 의존성 없이 HTML로 바꾸는 최소 변환기.

    지원: #~#### 제목, -/• 목록, 1. 번호목록, > 인용, --- 구분선, 문단.
    표는 쓰지 않고 목록으로 적는다(변환기를 단순하게 유지하려고).
    """
    out = []
    list_kind = None

    def close_list():
        nonlocal list_kind
        if list_kind:
            out.append(f"</{list_kind}>")
            list_kind = None

    for raw in md.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            close_list()
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            close_list()
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            continue
        if re.match(r"^-{3,}$", stripped):
            close_list()
            out.append("<hr>")
            continue
        if stripped.startswith(">"):
            close_list()
            out.append(f"<blockquote>{_inline(stripped.lstrip('>').strip())}</blockquote>")
            continue
        m = re.match(r"^[-*•]\s+(.*)$", stripped)
        if m:
            if list_kind != "ul":
                close_list()
                out.append("<ul>")
                list_kind = "ul"
            out.append(f"<li>{_inline(m.group(1))}</li>")
            continue
        m = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if m:
            if list_kind != "ol":
                close_list()
                out.append("<ol>")
                list_kind = "ol"
            out.append(f"<li>{_inline(m.group(1))}</li>")
            continue
        close_list()
        out.append(f"<p>{_inline(stripped)}</p>")
    close_list()
    return "\n".join(out)


@app.get("/")
def index():
    resp = make_response(render_template("index.html", app_version=APP_VERSION))
    if not request.cookies.get("pickgo_uid"):
        resp.set_cookie(
            "pickgo_uid",
            "u_" + uuid.uuid4().hex[:12],
            max_age=60 * 60 * 24 * 365,
            samesite="Lax",
        )
    return resp


@app.get("/healthz")
def healthz():
    return jsonify(ok=True, version=APP_VERSION)


@app.get("/sw.js")
def service_worker():
    resp = Response(SW_JS, mimetype="application/javascript")
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/terms")
def terms():
    try:
        with open(TERMS_PATH, "r", encoding="utf-8") as f:
            md = f.read()
    except OSError:
        return render_template("terms.html", body_html="<p>약관 문서를 찾을 수 없습니다.</p>", app_version=APP_VERSION), 404
    return render_template("terms.html", body_html=md_to_html(md), app_version=APP_VERSION)


@app.get("/api/load")
def load():
    conn = get_db()
    try:
        calls = serialize_calls(conn)
        return jsonify(calls=calls)
    finally:
        conn.close()


@app.get("/api/me")
def me():
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        user = dict(row) if row else None
        calls = serialize_calls(conn)
        return jsonify(user=user, uid=uid, calls=calls)
    finally:
        conn.close()


@app.post("/api/auth")
def auth():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    nick = (data.get("nickname") or "").strip()[:16] or "동네이웃"
    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO users (user_id, nickname, verified, auth_method)
            VALUES (?, ?, 1, 'kakao_pass')
            ON CONFLICT(user_id) DO UPDATE SET nickname = excluded.nickname
            """,
            (uid, nick),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        return jsonify(ok=True, user=dict(row))
    finally:
        conn.close()


@app.post("/api/calls")
def create_call():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    from_loc = (data.get("from_loc") or "").strip()
    to_loc = (data.get("to_loc") or "").strip()
    item = (data.get("item") or "").strip()
    mode = (data.get("mode") or "도어픽(문 앞 비대면) · 픽고페이").strip()
    price = max(5000, int(data.get("price") or 5000))
    prepaid_ok = 1 if data.get("prepaid_ok") else 0

    if not from_loc or not to_loc or not item:
        return jsonify(ok=False, error="출발지, 도착지, 물건 내용을 모두 입력해주세요."), 400
    if not prepaid_ok:
        return jsonify(ok=False, error="물건값 입금 완료(현장 결제 없음) 확인이 필요해요."), 400

    conn = get_db()
    try:
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "동네이웃"
        cid = f"call_{int(time.time() * 1000)}"
        conn.execute(
            """
            INSERT INTO calls (
                id, owner_id, owner_nick, from_loc, to_loc, item, mode,
                price, client_fee, eta, nearby, walk, prepaid_ok,
                status, step, picker_id, picker_nick, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 500, ?, 1, 1, 1, 'open', 0, NULL, NULL, ?)
            """,
            (cid, uid, nick, from_loc, to_loc, item, mode, price, "방금 등록 · 내 동네 추천", int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, id=cid, calls=serialize_calls(conn))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/accept")
def accept_call(cid):
    uid = current_uid()
    conn = get_db()
    try:
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "인증픽커"
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="콜을 찾을 수 없어요."), 404
        if row["status"] != "open":
            return jsonify(ok=False, error="이미 다른 픽커가 수락한 콜이에요."), 409
        conn.execute(
            "UPDATE calls SET status = 'active', step = 0, picker_id = ?, picker_nick = ? WHERE id = ?",
            (uid, nick, cid),
        )
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/step")
def step_call(cid):
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    action = data.get("action", "next")
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="콜을 찾을 수 없어요."), 404
        if action == "cancel":
            if row["step"] >= 1:
                return jsonify(ok=False, error="물건 픽업 이후에는 취소할 수 없어요."), 400
            conn.execute(
                "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL WHERE id = ?",
                (cid,),
            )
        else:
            next_step = min(3, int(row["step"]) + 1)
            new_status = "done" if next_step == 3 else "active"
            conn.execute(
                "UPDATE calls SET step = ?, status = ? WHERE id = ?",
                (next_step, new_status, cid),
            )
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn))
    finally:
        conn.close()


@app.get("/api/calls/<cid>/chat")
def get_chat(cid):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, sender_id, sender_nick, message, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()
        return jsonify(ok=True, messages=[dict(r) for r in rows])
    finally:
        conn.close()


@app.post("/api/calls/<cid>/chat")
def post_chat(cid):
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    raw = (data.get("message") or "").strip()[:300]
    if not raw:
        return jsonify(ok=False, error="메시지를 입력해주세요."), 400
    clean, was_masked = mask_contacts(raw)
    conn = get_db()
    try:
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "이용자"
        conn.execute(
            "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (cid, uid, nick, clean, 1 if was_masked else 0, int(time.time())),
        )
        conn.commit()
        rows = conn.execute(
            "SELECT id, sender_id, sender_nick, message, masked, created_at FROM chats WHERE call_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()
        return jsonify(ok=True, masked=was_masked, messages=[dict(r) for r in rows])
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
