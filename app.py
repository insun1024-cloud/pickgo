"""픽런(PickRun) · 외부 배포용 웹앱 (Flask + SQLite, 0원 배포 가능)

- GET  /                     : 앱 화면 (PWA)
- GET  /terms                : 이용약관·개인정보처리방침·운영정책 전문
- GET  /api/load, /api/me    : 콜 목록·내 정보
- POST /api/calls ...        : 콜 등록·수락·진행·취소·채팅
- POST /api/calls/<id>/ai-check : AI 가능픽(크기·무게·인원·이동수단만 안내)

브라우저마다 pickgo_uid 쿠키로 임시 사용자 구분을 합니다(실제 본인인증 아님, 테스트용).
"""

import base64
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
PHOTO_DIR = os.path.join(BASE_DIR, "static", "uploads")
TERMS_PATH = os.environ.get("TERMS_PATH", os.path.join(BASE_DIR, "terms.md"))
APP_VERSION = "4.5.13"

# 대면 전달에서 상대가 응답하지 않을 때 [도착 호출] 후 기다리는 시간(초).
ARRIVAL_WAIT_SEC = 5 * 60

# 진행 중인 픽·코스가 있으면 새 픽을 잡거나 코스에 담을 수 없습니다. (정시 도착 보호)
COURSE_LOCK_MESSAGE = "진행 중인 코스를 마친 뒤 새로 담을 수 있어요 — 정시 도착 보호"
COURSE_MAX = 3

# ── v4.5.8 물건값 수금·대납 원천 차단 ──────────────────────────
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

# ── v4.5.11 오후 7시(19:00) 이후 비대면 도어픽 기본 · 차량 수평 운반 ──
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


# ── v4.5.8 신뢰 배터리 (엄격 점수제 · 4단계 색상) ────────────────
# 기본 40%에서 시작하고, 경고 누적(warning_count)에 따라 잔량이 내려갑니다.
#   0~2회 정상 #10B981(초록) · 3~4회 주의 #F97316(주황) · 5회 경고 #EC4899(핑크)
#   5회 초과 위험 #EF4444(빨강, 깜빡임) — 20%대
BATTERY_BASE = 40


def battery_state(warnings):
    try:
        w = max(0, int(warnings or 0))
    except (TypeError, ValueError):
        w = 0
    if w <= 2:
        pct, color, state, label = BATTERY_BASE - w, "#10B981", "normal", "정상"
    elif w <= 4:
        pct, color, state, label = 30 - (w - 3) * 3, "#F97316", "caution", "주의"
    elif w == 5:
        pct, color, state, label = 26, "#EC4899", "warn", "경고"
    else:
        pct, color, state, label = 20, "#EF4444", "danger", "위험"
    return {
        "battery": pct,
        "warnings": w,
        "color": color,
        "state": state,
        "label": label,
        "pulse": w > 5,
    }


# ── v4.5.8 최소 심부름비 가드 · 추천 심부름비 ────────────────────
# 무게(직접 입력 kg)·대형/2인 운반·이동 거리에 따라 최소 금액이 올라갑니다.
def min_fee_for(weight_kg=0, large_item=0, two_person=0, distance_band=0, people_needed=1):
    try:
        kg = float(weight_kg or 0)
    except (TypeError, ValueError):
        kg = 0
    try:
        band = int(distance_band or 0)
    except (TypeError, ValueError):
        band = 0
    try:
        people = int(people_needed or 1)
    except (TypeError, ValueError):
        people = 1
    people = max(1, min(10, people))
    fee = 5000
    if kg > 3:
        fee = max(fee, 6000)
    if kg > 5:
        fee = max(fee, 8000)
    if large_item or two_person:
        fee = max(fee, 20000)
    # v4.5.9 필요 인원 — 2명 20,000원~, 3명 30,000원~ (1명 늘 때마다 10,000원)
    if people >= 2:
        fee = max(fee, 20000 + (people - 2) * 10000)
    if band >= 10:
        fee = max(fee, 9000)
    elif band >= 8:
        fee = max(fee, 7000)
    return fee


# ── v4.5.11 AI 가능픽 — 물건·무게·포장·수평 운반·필요 인원·거리만 분석 ──────
# 가격·가치·상품 품질·추천 여부는 어떤 경우에도 답하지 않습니다(질문 즉시 차단).
AI_SCOPE_NOTICE = "AI 안내는 참고용이며, 최종 수락 전 사진과 크기를 꼭 확인하세요"
AI_REFUSE_MESSAGE = (
    "픽런 AI 가능픽은 물건의 가격·가치·상품 품질·추천 여부는 안내하지 않습니다. "
    "크기·무게·인원·이동수단으로 운반 가능한지만 확인해 드려요."
)
AI_REFUSE_PATTERN = re.compile(
    r"(물건값|값어치|가격|비용|요금|얼마(?!나)|싼|비싼|싸게|비싸|이득|남는|남겨|할만|할 만|"
    r"품질|진품|정품|짝퉁|유통기한|맛|시세|가치|추천|사도|살까|팔까|중고가|가성비|"
    r"괜찮은 물건|좋은 물건|믿을 만|믿을만)"
)


def ai_question_hits(question):
    """가격·상품 품질·추천 여부를 묻는 질문인지 확인합니다(인원 추천은 허용)."""
    text = re.sub(r"\s+", " ", str(question or ""))
    if not text:
        return []
    # "2인 추천인가요" 같은 인원·운반 추천은 크기·인원 답변 범위라 막지 않습니다.
    text = re.sub(r"(2인|3인|두 명|세 명|몇 명|인원)[^?]{0,6}추천", "", text)
    text = re.sub(r"추천[^?]{0,6}(인원|몇 명|사람)", "", text)
    return [m.group(0) for m in AI_REFUSE_PATTERN.finditer(text)]


def ai_weight_kg(row):
    try:
        kg = float(row["weight_kg"] or 0)
    except (TypeError, ValueError):
        kg = 0.0
    if kg > 0:
        return kg
    m = re.search(r"(\d+(?:\.\d+)?)\s*kg", str(row["weight"] or ""))
    return float(m.group(1)) if m else 0.0


def ai_distance_m(row):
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
    living = str(row["living_type"] or "")

    # 1) 예상 크기·무게
    if "케이크" in item:
        size = "케이크 박스 1~2호 · 가로 25~30cm · 2kg 안팎 (박스째 수평 유지)"
    elif "꽃" in item:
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
    elif "세탁" in item:
        size = "세탁물 봉투 하나 · 부피 큰 편 · 5kg 안팎"
    else:
        size = "한 손(가방·봉투 하나) 크기 · 1kg 안팎으로 보여요"
    if weight_label and kg == 0:
        size += f" · 표기 {weight_label}"
    if pack:
        size += f" / 포장 {pack}"

    # 2) 혼자 vs 2인
    if people >= 2:
        who = f"{people}인 필요 · 요청자가 {people}인 운반으로 올린 픽이에요"
    elif large or two or kg > 7:
        who = "2인 권장 · 혼자는 무리예요(계단·엘리베이터에서 특히)"
    elif kg >= 5:
        who = "혼자 가능하지만 2인이면 편해요(계단이 있으면 2인 권장)"
    else:
        who = "혼자 가능 · 한 손으로 들 수 있는 무게예요"

    # 3) 이동수단
    if near:
        dist = f"약 {near/1000:.1f}km" if near >= 1000 else f"약 {near}m"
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
    elif "꽃" in item:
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

    return [
        {"key": "size", "label": "예상 크기·무게", "value": size},
        {"key": "people", "label": "혼자 / 2인", "value": who},
        {"key": "transit", "label": "이동수단", "value": transit},
        {"key": "caution", "label": "주의점", "value": caution},
    ]


def ai_focus_key(question):
    """자유 질문을 4가지 답변 중 어디로 보낼지 고릅니다."""
    q = str(question or "")
    table = (
        ("people", ("혼자", "들 수", "무게", "무거", "한 명", "인원", "몇 명", "2명", "두 명", "2인", "3인")),
        ("transit", ("자전거", "걸어", "도보", "차량", "차로", "이동", "거리", "몇 분", "시간", "걸려")),
        ("size", ("크기", "사이즈", "포장", "부피", "cm", "박스")),
        ("caution", ("주의", "조심", "깨", "흔들", "눕", "안전")),
    )
    for key, words in table:
        if any(w in q for w in words):
            return key
    return ""


def recommended_fee_for(weight_kg=0, large_item=0, two_person=0, distance_band=0, people_needed=1):
    """최소 가드 + 무게·거리·인원 할증을 반영한 추천 심부름비(1,000원 단위)."""
    min_fee = min_fee_for(weight_kg, large_item, two_person, distance_band, people_needed)
    try:
        kg = float(weight_kg or 0)
    except (TypeError, ValueError):
        kg = 0
    try:
        band = int(distance_band or 0)
    except (TypeError, ValueError):
        band = 0
    try:
        people = int(people_needed or 1)
    except (TypeError, ValueError):
        people = 1
    people = max(1, min(10, people))
    base = 5000
    if band <= 0:
        base = 6000
    elif band <= 2:
        base = 7000
    elif band <= 7:
        base = 10000
    elif band <= 9:
        base = 13000
    else:
        base = 16000
    if kg > 5:
        base += 3000
    elif kg > 3:
        base += 1000
    if large_item or two_person:
        base += 5000
    if people >= 2:
        base = max(base, min_fee) + 3000
    return max(min_fee, int(round(base / 1000.0)) * 1000)

# ── 정식 출시용 외부 연동 준비 틀 ─────────────────────────────
# 지금은 키가 없으면 자동으로 체험(데모) 모드로 동작합니다. 실제 결제·인증·지도·050이
# 일어나는 것처럼 보이게 하지 않습니다. 키를 넣으면 해당 기능의 실제 연결 지점만 켜집니다.
# 자세한 발급·연결 순서는 README.md의 "정식 출시 연동 준비"를 보세요.
INTEGRATIONS = {
    "portone": {"env": "PORTONE_API_KEY", "label": "실결제(PG·에스크로)", "demo": "결제 없이 화면 금액만 표시"},
    "kakao_map": {"env": "KAKAO_MAP_KEY", "label": "카카오맵·GPS", "demo": "김포·검단 벡터 지도로 대체"},
    "pass_auth": {"env": "PASS_AUTH_KEY", "label": "PASS 본인인증", "demo": "닉네임 체험 계정(미인증)"},
    "safe_number": {"env": "SAFE_NUMBER_KEY", "label": "050 안심번호", "demo": "안내 모달만 표시(통화 연결 없음)"},
}


def integration_status():
    return {
        key: {
            "label": meta["label"],
            "configured": bool(os.environ.get(meta["env"])),
            "env": meta["env"],
            "demo": meta["demo"] if not os.environ.get(meta["env"]) else None,
        }
        for key, meta in INTEGRATIONS.items()
    }

# 서비스워커 원문. 별도 .js 파일 없이 앱 코드 안에서 바로 내보냅니다.
SW_JS = '''/* 픽런(PickRun) 서비스워커 · 앱 껍데기만 캐시해서 두 번째 실행부터 빠르게 뜨게 합니다.
   - 화면(HTML)은 네트워크 우선(항상 최신), 실패하면 캐시
   - /api/ 요청은 캐시하지 않음 (콜·채팅은 항상 최신이어야 함)
   - 이미지·매니페스트는 캐시 우선
*/
const CACHE_NAME = "pickrun-shell-v16";
const SHELL = [
  "/",
  "/terms",
  "/static/logo.png",
  "/static/logo-192.png",
  "/static/logo-512.png",
  "/static/apple-touch-icon.png",
  "/static/favicon.png",
  "/static/manifest.json",
  "/static/icon_depart.png",
  "/static/icon_arrive.png",
  "/static/icon_alert.png",
  "/static/icon_fast.png",
  "/static/icon_doorpick.png",
  "/static/icon_photo.png",
  "/static/icon_battery.png",
  "/static/icon_ledger.png",
  "/static/icon_map.png",
  "/static/icon_talk.png",
  "/static/icon_honey.png",
  "/static/icon_walk.png",
  "/static/icon_bike.png",
  "/static/icon_car.png",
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

# 픽 예시는 "돈을 내고도 직접 하기 어려운 일"만 씁니다. 커피·편의점처럼 배달앱과
# 겹치는 예시는 쓰지 않습니다. (처방약·의약품, 주류·담배, 고액 현금도 예시에서 쓰지 않습니다.)
#   ① 중고·동네 직거래 대리 픽업        ② 배달앱 미입점 단골 빵집·반찬가게 포장
#   ③ 열쇠·차키·서류·충전기 긴급 전달    ④ 세탁소 이불·우체국 등기·무거운 장보기
# 기본 루트(김포 구래역 → 인천 마전역) 위에 4건, 김포·검단 동네에 8건이 뜨도록 구성했습니다.
# 시드 내용을 바꾸면 SEED_VERSION도 함께 올려 주세요(이미 만들어진 DB도 새 예시로 교체됩니다).
SEED_VERSION = "4511"
_SEED_NOW = int(time.time())
SEED_CALLS = [
    {
        "id": "call_seed_1",
        "photo": "item_appliance.jpg",
        "owner_id": "seed_u1",
        "owner_nick": "풍무맘",
        "from_loc": "김포 풍무동 중고 직거래 장소",
        "to_loc": "사우동 아이파크 정문",
        "item": "중고 직거래 소형 가전 박스 · 선입금 완료",
        "category": "box",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "도보 14분 · 내 경로 +6분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 95 * 60,
    },
    {
        "id": "call_seed_2",
        "photo": "item_cake.jpg",
        "owner_id": "seed_u2",
        "owner_nick": "마산이웃",
        "from_loc": "구래동 동네 빵집(배달앱 미입점) 앞",
        "to_loc": "마산동 반도유보라 경비실",
        "item": "단골 빵집 딸기 생크림 케이크 포장",
        "category": "bakery",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 5500,
        "client_fee": 500,
        "eta": "자전거 9분 · 내 경로 +4분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "구래 동네 빵집",
        "speed": "daylong",
        "deadline": "오늘 19:00까지",
        "living_type": "빵·반찬픽",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 88 * 60,
    },
    {
        "id": "call_seed_3",
        "photo": "item_chair.jpg",
        "owner_id": "seed_u3",
        "owner_nick": "운양아빠",
        "from_loc": "장기동 중고 직거래 아파트 정문",
        "to_loc": "운양동 한강신도시 모담마을",
        "item": "중고 직거래 유아 의자 부품 박스 · 상태 사진 확인",
        "category": "parcel",
        "pack": "두 손",
        "weight": "두 손(5kg↑)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 15000,
        "client_fee": 500,
        "eta": "대중교통 26분 · 내 경로 +14분",
        "nearby": 0,
        "walk": 0,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 80 * 60,
    },
    {
        "id": "call_seed_4",
        "photo": None,
        "owner_id": "seed_u4",
        "owner_nick": "구래9시출근",
        "from_loc": "김포 구래동 집 앞 경비실",
        "to_loc": "인천 마전동 마전역 1번 출구",
        "item": "집에 두고 온 차키 · 사무실 급히 전달",
        "category": "parcel",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "living_type": "깜빡픽",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 10000,
        "client_fee": 500,
        "eta": "자전거 16분 · 내 경로 +3분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 3 * 60,
    },
    {
        "id": "call_seed_5",
        "photo": None,
        "owner_id": "seed_u5",
        "owner_nick": "마전9시출근",
        "from_loc": "인천 마전동 우체국 앞",
        "to_loc": "김포 구래동 힐스테이트 102동",
        "item": "우체국 등기 대신 접수할 서류 봉투",
        "category": "parcel",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 7000,
        "client_fee": 500,
        "eta": "대중교통 18분 · 내 경로 +2분",
        "nearby": 1,
        "walk": 0,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 9 * 60,
    },
    {
        "id": "call_seed_6",
        "photo": None,
        "owner_id": "seed_u6",
        "owner_nick": "구래살림꾼",
        "from_loc": "김포 구래동 세탁소 앞",
        "to_loc": "인천 마전동 마전 행복주택 105동",
        "item": "세탁소 겨울 이불(퀸) 찾아오기",
        "category": "box",
        "pack": "박스(두 손)",
        "weight": "두 손(5kg↑)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "자전거 24분 · 내 경로 +13분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "구래 세탁소",
        "living_type": "세탁픽",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 17 * 60,
    },
    {
        "id": "call_seed_7",
        "photo": None,
        "owner_id": "seed_u7",
        "owner_nick": "운양반찬맘",
        "from_loc": "운양동 반찬가게(배달앱 미입점) 앞",
        "to_loc": "운양동 모담마을 512동",
        "item": "반찬 3팩 보냉 봉투 · 저녁 6시 전에",
        "category": "grocery",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 5000,
        "client_fee": 500,
        "eta": "도보 9분 · 내 경로 +4분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "운양 반찬가게",
        "near_m": 360,
        "close_pick": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 25 * 60,
    },
    {
        "id": "call_seed_8",
        "photo": None,
        "owner_id": "seed_u8",
        "owner_nick": "불로학부모",
        "from_loc": "인천 불로동 문구점 앞",
        "to_loc": "인천 원당동 원당마을 아파트",
        "item": "초등 준비물 문구점 픽업 · 내일 체험학습",
        "category": "book",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "도보 11분 · 내 경로 +9분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "living_type": "학교 준비물",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 32 * 60,
    },
    {
        "id": "call_seed_9",
        "photo": None,
        "owner_id": "seed_u9",
        "owner_nick": "사우꽃집이웃",
        "from_loc": "김포 사우동 꽃집 앞",
        "to_loc": "풍무동 자이 1차 정문",
        "item": "꽃다발 한 단",
        "category": "flower",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "직접 대면 · 안심 픽존(사우역) · 카드(할부 가능)",
        "price": 10000,
        "client_fee": 500,
        "eta": "자전거 13분 · 내 경로 +8분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 41 * 60,
    },
    {
        "id": "call_seed_10",
        "photo": None,
        "owner_id": "seed_u10",
        "owner_nick": "당하주부",
        "from_loc": "김포 사우동 동네 마트 앞",
        "to_loc": "인천 당하동 당하역 자이 108동",
        "item": "생수·세제 대형 장보기",
        "category": "box",
        "pack": "박스(두 손)",
        "weight": "두 손(5kg↑)",
        "people_needed": 2,
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 25000,
        "client_fee": 500,
        "eta": "자전거 38분 · 내 경로 +24분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 52 * 60,
    },
    {
        "id": "call_seed_11",
        "photo": None,
        "owner_id": "seed_u11",
        "owner_nick": "운양두아이맘",
        "from_loc": "김포 운양동 동네 마트 앞",
        "to_loc": "인천 불로동 불로마을 3단지",
        "item": "기저귀·생필품 박스",
        "category": "box",
        "pack": "박스(두 손)",
        "weight": "두 손(5kg↑)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 18000,
        "client_fee": 500,
        "eta": "자전거 32분 · 내 경로 +19분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 63 * 60,
    },
    {
        "id": "call_seed_12",
        "photo": None,
        "owner_id": "seed_u12",
        "owner_nick": "사우맞벌이",
        "from_loc": "김포 사우동 사무실 앞",
        "to_loc": "풍무동 대원칸타빌",
        "item": "노트북 충전기 급히 전달 · 오후 회의 전",
        "category": "digital",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 8000,
        "client_fee": 500,
        "eta": "자전거 16분 · 내 경로 +11분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 72 * 60,
    },
    # v4.5.11 틈새픽 · 차량 수평 운반 예시 (케이크·꽃)
    {
        "id": "call_seed_13",
        "photo": "item_cake.jpg",
        "owner_id": "seed_u13",
        "owner_nick": "구래생일맘",
        "from_loc": "김포 구래동 동네 케이크집(배달앱 미입점) 앞",
        "to_loc": "구래동 대방노블랜드 208동 문 앞",
        "item": "생일 케이크 2호 박스 · 차량 수평 운반",
        "category": "bakery",
        "pack": "박스(두 손)",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "차량 8분 · 내 경로 +5분",
        "nearby": 1,
        "walk": 0,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "구래 동네 케이크집",
        "near_m": 780,
        "living_type": "케이크·꽃(차량)",
        "level_carry": 1,
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 1 * 60,
    },
    # v4.5.11 틈새픽 예시 (반찬·떡·빵·정육)
    {
        "id": "call_seed_14",
        "photo": None,
        "owner_id": "seed_u14",
        "owner_nick": "마산단골맘",
        "from_loc": "김포 마산동 떡집(배달앱 미입점) 앞",
        "to_loc": "마산동 중흥S클래스 105동",
        "item": "반찬·떡 3팩 보냉 봉투 픽업",
        "category": "grocery",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 6000,
        "client_fee": 500,
        "eta": "자전거 11분 · 내 경로 +6분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "마산 떡집",
        "near_m": 420,
        "close_pick": 1,
        "living_type": "반찬·떡·빵·정육",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 19 * 60,
    },
]


# ── 첫 화면 소셜 프루프: 방금 완료된 동네 픽 1줄 (시드 예시) ──
# 화면에는 가장 최근 1건만 "방금 완료 · 장기동 카페 → 운양동 문 앞"처럼 보입니다.
RECENT_DONE = [
    {"from_loc": "구래동 동네 빵집 앞", "to_loc": "마산동 반도유보라 경비실",
     "item": "생크림 케이크 포장", "price": 5500, "minutes_ago": 3},
    {"from_loc": "풍무동 세탁소", "to_loc": "사우동 아이파크 102동",
     "item": "겨울 이불 찾아오기", "price": 9000, "minutes_ago": 9},
    {"from_loc": "마전동 중고 직거래 장소", "to_loc": "당하동 푸르지오 문 앞",
     "item": "유아 장난감 박스", "price": 8000, "minutes_ago": 14},
]


# ── 내 활동 데모 데이터 (무료 테스트 버전 · 실제 정산·출금과 연결되지 않음) ──
# 내 픽러너 활동 = 완료된 픽업 기록. (날짜, 픽업, 도착, 물건, 심부름비)
DEMO_PICKS = [
    ("12.06", "풍무동 세탁소", "사우동 아이파크 102동", "겨울 이불 픽업", 9000),
    ("12.06", "구래동 동네 빵집", "마산동 반도유보라 경비실", "생크림 케이크 포장", 5500),
    ("12.06", "풍무동 중고 직거래 장소", "풍무동 부영 1차", "에어프라이어 박스", 9000),
    ("12.06", "구래역 2번 출구", "장기동 라베니체", "우산 전달", 5000),
    ("12.05", "마전동 우체국", "구래동 힐스테이트", "등기 서류 접수", 7000),
    ("12.05", "풍무역 2번 출구", "풍무동 한화 포레나", "화분 소형 2개", 7000),
    ("12.05", "구래동 동네 직거래 장소", "마산동 e편한세상", "유아 장난감 박스", 8000),
    ("12.04", "사우동 동네 마트", "걸포동 오션빌", "세제 리필 3통", 7000),
    ("12.04", "사우동 문구점", "운양동 진아레일시티", "초등 준비물 봉투", 7000),
    ("12.04", "사우동 베이커리", "풍무동 자이", "단골 빵집 빵 박스", 7000),
    ("12.03", "장기동 중고 직거래 장소", "운양동 초록마을", "유아 의자 부품", 15000),
    ("12.03", "풍무동 세탁소", "사우동 삼성아파트", "겨울 이불 봉투", 9000),
    ("12.03", "사우동 사무실", "구래동 힐스테이트", "노트북 충전기 급전", 8000),
    ("12.02", "구래역 2번 출구", "구래동 대방노블랜드", "문구점 학용품", 5000),
    ("12.02", "마산동 동네 빵집", "장기동 호반베르디움", "빵 2봉투", 7000),
    ("12.02", "운양동 반찬가게", "마산동 중흥S클래스", "반찬 3팩", 6000),
    ("12.01", "풍무동 중고 직거래 장소", "사우동 주공아파트", "소형 가전 박스", 9000),
    ("12.01", "사우동 사무실", "운양동 한강신도시 2차", "차키 급전", 10000),
    ("12.01", "운양동 꽃집", "장기동 자연앤", "꽃다발", 10000),
    ("12.01", "마전동 우체국", "풍무동 대원칸타빌", "등기 접수", 7000),
]

# 내가 올린 픽 = 내가 부탁한 심부름 기록. (날짜, 픽업, 도착, 물건, 심부름비, 상태)
DEMO_POSTED = [
    ("12.06", "풍무동 중고 직거래 장소", "사우동 아이파크 102동", "유아 장난감 · 손잡이 봉투", 5000, "매칭 대기"),
    ("12.03", "사우동 동네 마트 앞", "장기동 라베니체", "생수·세제 장보기 · 가방 필요", 9000, "완료"),
    ("12.01", "구래동 동네 빵집 앞", "운양동 모담마을", "생크림 케이크 포장 · 한 손", 5500, "완료"),
]

# 픽런 톡 데모 대화방 (진행 중·완료된 픽업 대화)
DEMO_TALK = [
    {
        "call_id": "demo_talk_1",
        "partner": "풍무맘",
        "from_loc": "풍무동 중고 직거래 장소",
        "to_loc": "사우동 아이파크 정문",
        "last": "문 앞에 잘 놓았습니다! 사진 확인해 주세요.",
        "time": "오후 8:12",
        "unread": 2,
        "status": "active",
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
        "price": 5500,
    },
    {
        "call_id": "demo_talk_3",
        "partner": "운양아빠",
        "from_loc": "장기동 중고 직거래 아파트 정문",
        "to_loc": "운양동 모담마을",
        "last": "출발 사진 등록했습니다. 곧 출발할게요!",
        "time": "어제",
        "unread": 1,
        "status": "done",
        "price": 15000,
    },
]

DEMO_CHATS = {
    "demo_talk_1": [
        ("seed_u1", "풍무맘", "안녕하세요! 중고 직거래 장소 앞에 도착했어요."),
        ("me", "김포 번개 픽러너", "네, 손잡이 있는 봉투로 부탁드려요."),
        ("seed_u1", "풍무맘", "문 앞에 잘 놓았습니다! 사진 확인해 주세요."),
    ],
    "demo_talk_2": [
        ("seed_u2", "마산이웃", "경비실에 맡겨 주시면 됩니다."),
        ("me", "김포 번개 픽러너", "네, 도착 사진 올렸습니다!"),
        ("seed_u2", "마산이웃", "감사합니다! 정산까지 확인했어요."),
    ],
    "demo_talk_3": [
        ("me", "김포 번개 픽러너", "출발 사진 등록했습니다. 곧 출발할게요!"),
    ],
}

# 이번 달 출금 완료 금액 (픽런 수익 잔액 = 누적 수익 − 출금액)
DEMO_WITHDRAWN = 69600


def _net(price):
    """픽러너 실수령액 (중개수수료 15% 제외)."""
    return int(price) - round(int(price) * 0.15)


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
            people_needed INTEGER DEFAULT 1,
            near_m INTEGER DEFAULT 0,
            close_pick INTEGER DEFAULT 0,
            speed TEXT DEFAULT 'normal',
            deadline TEXT DEFAULT '',
            living_type TEXT DEFAULT '',
            level_carry INTEGER DEFAULT 0,
            started_at INTEGER DEFAULT 0,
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
    # 이미 만들어진 DB(이전 버전)에도 새 컬럼을 조용히 더해 줍니다.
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
        ("people_needed", "INTEGER DEFAULT 1"),
        ("near_m", "INTEGER DEFAULT 0"),
        ("close_pick", "INTEGER DEFAULT 0"),
        ("speed", "TEXT DEFAULT 'normal'"),
        ("deadline", "TEXT DEFAULT ''"),
        ("living_type", "TEXT DEFAULT ''"),
        ("level_carry", "INTEGER DEFAULT 0"),
        ("started_at", "INTEGER DEFAULT 0"),
    ):
        if col not in existing:
            conn.execute(f"ALTER TABLE calls ADD COLUMN {col} {ddl}")

    # 기존 DB의 users 테이블에도 경고 누적 컬럼을 더합니다.(v4.5.8 배터리 점수제)
    user_cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "warning_count" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN warning_count INTEGER DEFAULT 0")

    # 예전 버전에서 만들어진 DB에도 시드 콜 사진을 한 번만 채워 넣습니다.
    for sid, photo in (("call_seed_1", "item_appliance.jpg"),
                       ("call_seed_2", "item_cake.jpg"),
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
            }
            existing = conn.execute(
                "SELECT status, step, picker_id FROM calls WHERE id = ?", (s["id"],)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO calls (
                        id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                        price, client_fee, eta, nearby, walk, prepaid_ok,
                        regular, shop, urgent, boost_fee,
                        people_needed, near_m, close_pick, speed, deadline, living_type, level_carry,
                        status, step, picker_id, picker_nick, created_at
                    ) VALUES (
                        :id, :owner_id, :owner_nick, :from_loc, :to_loc, :item, :category, :photo, :pack, :weight, :mode,
                        :price, :client_fee, :eta, :nearby, :walk, :prepaid_ok,
                        :regular, :shop, :urgent, :boost_fee,
                        :people_needed, :near_m, :close_pick, :speed, :deadline, :living_type, :level_carry,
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
    chat_cnt = conn.execute("SELECT COUNT(*) FROM chats").fetchone()[0]
    if chat_cnt == 0:
        base_ts = int(time.time()) - 5400
        for cid, msgs in DEMO_CHATS.items():
            for i, (sender_id, sender_nick, message) in enumerate(msgs):
                conn.execute(
                    "INSERT INTO chats (call_id, sender_id, sender_nick, message, masked, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                    (cid, sender_id, sender_nick, message, base_ts + i * 60),
                )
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


def current_uid():
    """테스트용 임시 사용자 ID. 실제 로그인·본인인증을 대신하지 않습니다."""
    uid = (request.headers.get("X-User") or request.cookies.get("pickgo_uid") or "owner").strip()
    return uid[:40] or "owner"


def is_face_mode(mode):
    """직접 대면 전달인지. 도어픽·경비실 맡김은 조용한 비대면 전달입니다."""
    return "직접 대면" in str(mode or "")


def serialize_calls(conn, uid=None):
    """콜 목록 직렬화.

    받는 분 실명·연락처는 서비스에서 별도로 수집하지 않으므로 응답에도 담지 않습니다.
    상대와의 연락은 별명(닉네임)과 픽런 톡, 필요할 때만 050 안심번호로 이뤄집니다.

    v4.5.8 진행 중 픽 보안 분리: 공개(누구나 볼 수 있는) 목록에는 아직 아무도 잡지 않은
    `open` 픽만 답습니다. 다른 픽러너가 잡아서 진행 중인 픽의 이동수단·도착 예정 시간·
    물건·주소는 본인(픽러너)과 그 픽 요청자에게만 보입니다.
    """
    auto_confirm_receipts(conn)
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
    for r in rows:
        d = dict(r)
        d.pop("contact", None)
        # 진행 중인 남의 픽은 위 쿼리에서 이미 빠지지만, 한 번 더 상태로 확인합니다.
        if d.get("status") != "open" and uid and d.get("owner_id") != uid and d.get("picker_id") != uid:
            continue
        out.append(d)
    return out


RECEIPT_AUTO_CONFIRM_SEC = 2 * 60 * 60  # 도어픽 2컷 완료 후 미응답 시 2시간 뒤 자동 확정


def auto_confirm_receipts(conn):
    """도어픽 2컷 완료(done) 후 2시간이 지나도록 응답이 없으면 수령 확인으로 자동 확정합니다."""
    now = int(time.time())
    conn.execute(
        "UPDATE calls SET receipt_confirmed = 1, receipt_at = done_at + ? "
        "WHERE status = 'done' AND receipt_confirmed = 0 AND done_at > 0 AND done_at + ? <= ?",
        (RECEIPT_AUTO_CONFIRM_SEC, RECEIPT_AUTO_CONFIRM_SEC, now),
    )
    conn.commit()


def save_photo_data(data_uri, cid, suffix=""):
    """픽 올리기에서 받은 사진(data URL)을 static/uploads에 저장하고 상대 경로를 돌려줍니다."""
    if not isinstance(data_uri, str) or not data_uri:
        return None
    m = re.match(r"^data:image/(png|jpe?g|webp);base64,(.+)$", data_uri, re.S)
    if not m:
        return None
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except Exception:
        return None
    if not raw or len(raw) > 2 * 1024 * 1024:
        return None
    ext = "jpg" if m.group(1) in ("jpeg", "jpg") else m.group(1)
    try:
        os.makedirs(PHOTO_DIR, exist_ok=True)
        name = f"{re.sub(r'[^A-Za-z0-9_-]', '', cid)[:40]}{suffix}.{ext}"
        with open(os.path.join(PHOTO_DIR, name), "wb") as f:
            f.write(raw)
    except OSError:
        return None
    return "uploads/" + name


def _inline(text):
    """아주 작은 마크다운 인라인 서식기 (**굵게**, `코드`)."""
    out = html_lib.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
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

    for raw in md.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            close_list()
            close_quote()
            continue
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
        m = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if m:
            close_quote()
            if list_kind != "ol":
                close_list()
                out.append("<ol>")
                list_kind = "ol"
            out.append(f"<li>{_inline(m.group(1))}</li>")
            continue
        close_list()
        close_quote()
        out.append(f"<p>{_inline(stripped)}</p>")
    close_list()
    close_quote()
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


@app.get("/api/integrations")
def api_integrations():
    """정식 출시 연동 상태. 키가 없으면 demo=True로 알려 주고, 화면은 데모임을 가장하지 않습니다."""
    items = integration_status()
    return jsonify(ok=True, demo_mode=not any(v["configured"] for v in items.values()), items=items)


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
    uid = current_uid()
    conn = get_db()
    try:
        calls = serialize_calls(conn, uid)
        return jsonify(calls=calls, recent_done=RECENT_DONE, uid=uid)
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
        trust = battery_state((user or {}).get("warning_count", 0))
        return jsonify(user=user, uid=uid, calls=calls, recent_done=RECENT_DONE, trust=trust)
    finally:
        conn.close()


@app.get("/api/mypickgo")
def mypickgo():
    """마이 픽런 허브 데이터: 프로필·수익·스탬프·내 픽러너 활동·내가 올린 픽·수익 가계부·톡 방 목록.

    데모 활동(무료 테스트 버전)과 이 브라우저의 실제 콜 기록을 합쳐 돌려줍니다.
    """
    uid = current_uid()
    conn = get_db()
    try:
        auto_confirm_receipts(conn)
        picks = [
            {
                "date": date,
                "from_loc": f,
                "to_loc": t,
                "item": item,
                "price": price,
                "net": _net(price),
                "live": False,
                "demo": True,
            }
            for date, f, t, item, price in DEMO_PICKS
        ]
        live_picks = conn.execute(
            "SELECT * FROM calls WHERE status = 'done' AND picker_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        for r in live_picks:
            picks.insert(
                0,
                {
                    "date": "오늘",
                    "from_loc": r["from_loc"],
                    "to_loc": r["to_loc"],
                    "item": r["item"],
                    "price": r["price"],
                    "net": _net(r["price"]),
                    "live": True,
                    "demo": False,
                },
            )

        posted = [
            {"date": d, "from_loc": f, "to_loc": t, "item": item, "price": price, "status": s, "demo": True}
            for d, f, t, item, price, s in DEMO_POSTED
        ]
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
                },
            )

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
        ledger_rows = list(buckets.values())
        total = {
            "calls": sum(b["calls"] for b in ledger_rows),
            "gross": sum(b["gross"] for b in ledger_rows),
            "fee": sum(b["fee"] for b in ledger_rows),
            "net": sum(b["net"] for b in ledger_rows),
        }

        # v4.5.8 신뢰 배터리: 기본 40% + 경고 누적(warning_count) 기반 4단계 색상
        prow = conn.execute("SELECT warning_count FROM users WHERE user_id = ?", (uid,)).fetchone()
        trust = battery_state(prow[0] if prow else 0)

        return (
            jsonify(
                ok=True,
                demo=True,
                demo_note="체험 데모용 샘플 기록이에요. 실제 정산·출금과 연결되지 않습니다.",
                profile={
                    "nickname": "김포 번개 픽러너",
                    "level": "Lv.4",
                    "battery": trust["battery"],
                    "battery_color": trust["color"],
                    "battery_state": trust["state"],
                    "battery_label": trust["label"],
                    "battery_pulse": trust["pulse"],
                    "warnings": trust["warnings"],
                    "areas": ["김포", "검단", "서해구"],
                    "verified": True,
                },
                battery=trust,
                earnings={
                    "month": total["net"],
                    "balance": total["net"] - DEMO_WITHDRAWN,
                    "withdrawn": DEMO_WITHDRAWN,
                    "calls": total["calls"],
                },
                commute={
                    "earnings": total["net"],
                    "distance_km": round(total["calls"] * 2.4, 1),
                    "label": "출퇴근길 왕복 기준 추정",
                },
                badges=[
                    {"label": "픽런 입문", "desc": "첫 픽 완료", "on": total["calls"] >= 1, "icon": "fast"},
                    {"label": "20건 완주", "desc": "이번 달 20건", "on": total["calls"] >= 20, "icon": "ledger"},
                    {"label": "사진 2컷 마스터", "desc": "증빙 이행률 유지", "on": trust["warnings"] <= 2, "icon": "photo"},
                    {"label": "동네 지킴이", "desc": "김포·검단·서해구", "on": True, "icon": "map"},
                ],
                praise=[
                    {"tag": "시간 약속 최고", "count": 9},
                    {"tag": "문 앞 컷 정확", "count": 7},
                    {"tag": "연락이 빨라요", "count": 5},
                ],
                stamp={"count": 3, "goal": 5, "reward": "안심이용료 500원 면제 쿠폰"},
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
    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO users (user_id, nickname, verified, auth_method)
            VALUES (?, ?, 0, 'demo')
            ON CONFLICT(user_id) DO UPDATE SET nickname = excluded.nickname
            """,
            (uid, nick),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        return jsonify(ok=True, user=dict(row))
    finally:
        conn.close()


def _active_call_for(conn, uid):
    """내가 픽러너이거나 픽 요청자인 진행 중 픽 1건. 있으면 새 픽·코스를 시작할 수 없습니다."""
    return conn.execute(
        "SELECT id FROM calls WHERE status = 'active' AND (picker_id = ? OR owner_id = ?) LIMIT 1",
        (uid, uid),
    ).fetchone()


@app.post("/api/calls")
def create_call():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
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
    # v4.5.9 필요 인원 · 가까픽 · 종일픽 · 생활픽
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
    # 가까픽은 500m 이내만 인정합니다(클라이언트 표시값을 그대로 믿지 않습니다).
    close_pick = 1 if 0 < near_m <= 500 else 0
    speed = (data.get("speed") or "").strip().lower()
    if speed not in ("normal", "daylong", "urgent"):
        speed = "urgent" if data.get("urgent") else "normal"
    deadline = (data.get("deadline") or "").strip()[:24]
    if speed == "daylong" and not deadline:
        deadline = "오늘 안에만"
    if speed != "daylong":
        deadline = ""
    living_type = (data.get("living_type") or "").strip()[:16]
    # v4.5.11 차량 수평 운반 — 케이크·꽃(차량) 틈새픽이거나 수평 운반 체크 시 자동 부여
    level_carry = 1 if (data.get("level_carry") or living_type == LEVEL_CARRY_LIVING
                        or "수평 운반" in item) else 0
    try:
        price = int(data.get("price") or 5000)
    except (TypeError, ValueError):
        price = 0
    prepaid_ok = 1 if data.get("prepaid_ok") else 0

    if not from_loc or not to_loc or not item:
        return jsonify(ok=False, error="출발지, 도착지, 물건 내용을 모두 입력해주세요."), 400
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
    # 손익 안전장치: 5,000원 미만(적자 구간)과 500,000원 초과는 받지 않습니다.
    if price < 5000:
        return jsonify(ok=False, error="최소 심부름비는 5,000원이에요. 5,000원 이상으로 올려 주세요."), 400
    if price > 500000:
        return jsonify(ok=False, error="심부름비는 최대 500,000원까지 올릴 수 있어요."), 400
    min_fee = min_fee_for(weight_kg, large_item, two_person, distance_band, people_needed)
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

    conn = get_db()
    try:
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "동네이웃"
        cid = f"call_{int(time.time() * 1000)}"
        photo = save_photo_data(data.get("photo"), cid)
        conn.execute(
            """
            INSERT INTO calls (
                id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                price, client_fee, eta, nearby, walk, prepaid_ok,
                regular, shop, urgent, boost_fee,
                weight_kg, large_item, two_person, detail_from, detail_to, note, distance_band,
                people_needed, near_m, close_pick, speed, deadline, living_type,
                level_carry, status, step, picker_id, picker_nick, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 500, ?, 1, 1, 1, 0, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', 0, NULL, NULL, ?)
            """,
            (cid, uid, nick, from_loc, to_loc, item, category, photo, pack, weight, mode, price, eta,
             1 if speed == "urgent" else 0, 1000 if speed == "urgent" else 0,
             weight_kg, large_item, two_person, detail_from, detail_to, note, distance_band,
             people_needed, near_m, close_pick, speed, deadline, living_type, level_carry,
             int(time.time())),
        )
        conn.commit()
        return jsonify(ok=True, id=cid, min_fee=min_fee, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/accept")
def accept_call(cid):
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    raw_transit = (data.get("transit") or "").strip()
    transit = raw_transit if raw_transit in ("walk", "bike", "car") else ""
    try:
        eta_min = max(1, int(data.get("eta_min") or 0))
    except (TypeError, ValueError):
        eta_min = 0
    conn = get_db()
    try:
        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "인증 픽러너"
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        # 자전거래(어뷰징) 방지: 본인이 올린 픽은 본인 세션으로 잡을 수 없습니다.
        if row["owner_id"] == uid:
            return jsonify(ok=False, error="본인이 올린 픽은 직접 잡을 수 없어요. 픽러너에게 맡겨 주세요."), 403
        if row["status"] != "open":
            return jsonify(ok=False, error="이미 다른 픽러너가 수락한 픽이에요."), 409
        # v4.5.11 차량 수평 운반 픽은 차량 픽러너만 수락할 수 있습니다.
        if int(row["level_carry"] or 0):
            if transit in ("walk", "bike"):
                return jsonify(ok=False, blocked="level_carry", error=LEVEL_CARRY_MESSAGE), 400
            transit = "car"
        elif not transit:
            transit = "walk"
        # 출발 후 중간 추가 금지: 진행 중인 픽·코스가 있으면 새로 잡을 수 없습니다.
        if _active_call_for(conn, uid):
            return jsonify(ok=False, error=COURSE_LOCK_MESSAGE), 409
        conn.execute(
            "UPDATE calls SET status = 'active', step = 0, picker_id = ?, picker_nick = ?, "
            "course_id = '', course_pos = 0, course_mode = ?, transit = ?, eta_min = ?, started_at = ? "
            "WHERE id = ?",
            (uid, nick, transit, transit, eta_min, int(time.time()), cid),
        )
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/course/start")
def start_course():
    """내 코스(최대 3건)를 순서대로 한 번에 수락하고 진행 상태로 바꿉니다."""
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "walk").strip()
    if mode not in ("walk", "bike", "car"):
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
        # 출발 후 중간 추가 금지: 이미 진행 중인 픽·코스가 있으면 새 코스를 시작할 수 없습니다.
        if _active_call_for(conn, uid):
            return jsonify(ok=False, error=COURSE_LOCK_MESSAGE), 409

        marks = ",".join("?" for _ in ids)
        rows = conn.execute(f"SELECT * FROM calls WHERE id IN ({marks})", ids).fetchall()
        by_id = {row["id"]: row for row in rows}
        missing = [cid for cid in ids if cid not in by_id]
        if missing:
            return jsonify(ok=False, error="코스에 담은 픽을 찾을 수 없어요. 목록을 새로 고쳐 주세요."), 404
        for cid in ids:
            row = by_id[cid]
            if row["owner_id"] == uid:
                return jsonify(ok=False, error="본인이 올린 픽은 코스에 담을 수 없어요. 픽러너에게 맡겨 주세요."), 403
            if row["status"] != "open":
                return jsonify(ok=False, error="이미 다른 픽러너가 수락한 픽이 있어 코스를 시작할 수 없어요."), 409
            # v4.5.11 차량 수평 운반 픽이 코스에 있으면 차량 코스로만 출발할 수 있습니다.
            if int(row["level_carry"] or 0) and mode in ("walk", "bike"):
                return jsonify(ok=False, blocked="level_carry", error=LEVEL_CARRY_MESSAGE), 400

        u = conn.execute("SELECT nickname FROM users WHERE user_id = ?", (uid,)).fetchone()
        nick = u["nickname"] if u else "인증 픽러너"
        course_id = f"course_{int(time.time() * 1000)}"
        started = int(time.time())
        for pos, cid in enumerate(ids, 1):
            try:
                eta_min = max(1, int(eta_map.get(cid) or 0))
            except (TypeError, ValueError):
                eta_min = 0
            conn.execute(
                "UPDATE calls SET status = 'active', step = 0, picker_id = ?, picker_nick = ?, "
                "course_id = ?, course_pos = ?, course_mode = ?, transit = ?, eta_min = ?, "
                "started_at = ? WHERE id = ?",
                (uid, nick, course_id, pos, mode, mode, eta_min, started, cid),
            )
        conn.commit()
        return jsonify(
            ok=True,
            course={"id": course_id, "mode": mode, "count": len(ids), "ids": ids},
            calls=serialize_calls(conn, uid),
        )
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
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if action == "cancel":
            is_owner = row["owner_id"] == uid
            is_picker = row["picker_id"] == uid
            # 아직 매칭 전(open)이면 픽 요청자가 올린 픽을 바로 내릴 수 있습니다. (결제금 전액 환불)
            if row["status"] == "open":
                if not is_owner:
                    return jsonify(ok=False, error="픽 요청자만 취소할 수 있어요."), 403
                conn.execute("UPDATE calls SET status = 'canceled' WHERE id = ?", (cid,))
                conn.commit()
                return jsonify(ok=True, refunded=True, calls=serialize_calls(conn, uid))
            if not (is_owner or is_picker):
                return jsonify(ok=False, error="이 픽을 취소할 권한이 없어요."), 403
            # 매칭 직후라도 픽업 출발(step 1) 전이면 실수 취소를 받아 줍니다.
            if row["step"] >= 1:
                return jsonify(ok=False, error="픽업 출발 이후에는 취소할 수 없어요. 채팅으로 조정해 주세요."), 400
            conn.execute(
                "UPDATE calls SET status = 'open', step = 0, picker_id = NULL, picker_nick = NULL, "
                "course_id = '', course_pos = 0, course_mode = '' WHERE id = ?",
                (cid,),
            )
        else:
            next_step = min(3, int(row["step"]) + 1)
            new_status = "done" if next_step == 3 else "active"
            if new_status == "done":
                conn.execute(
                    "UPDATE calls SET step = ?, status = ?, done_at = ? WHERE id = ?",
                    (next_step, new_status, int(time.time()), cid),
                )
            else:
                conn.execute(
                    "UPDATE calls SET step = ?, status = ? WHERE id = ?",
                    (next_step, new_status, cid),
                )
        conn.commit()
        return jsonify(ok=True, calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/confirm-receipt")
def confirm_receipt(cid):
    """수령인(픽 요청자)이 [픽 받았어요]를 누르면 2시간 대기 없이 정산을 바로 확정합니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="물건을 받는 픽 요청자만 수령 확인을 누를 수 있어요."), 403
        if row["status"] == "canceled":
            return jsonify(ok=False, error="취소된 픽은 수령 확인을 할 수 없어요."), 400
        if row["status"] != "done":
            return jsonify(ok=False, error="도어픽 2컷이 완료된 뒤에 [픽 받았어요]를 누를 수 있어요."), 400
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


@app.post("/api/calls/<cid>/door-photo")
def door_photo(cid):
    """도어픽 문 앞 컷 사진을 받아 저장합니다. 등록되면 픽 요청자에게 바로 전송됩니다."""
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
    기록이 남으면 픽 요청자 화면에서 반복 벨소리와 5분 대기 카운트다운이 시작됩니다.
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
    """픽 요청자가 [확인했어요]를 누르면 도착 호출을 확인 처리하고 벨소리를 멈춥니다."""
    uid = current_uid()
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if row["owner_id"] != uid:
            return jsonify(ok=False, error="물건을 받는 픽 요청자만 확인할 수 있어요."), 403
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
        conn.commit()
        return jsonify(ok=True, resolved=action, settled=note, simulated=simulated,
                       message=f"{note}으로 정리했어요 · 2시간 뒤 정산이 자동 확정됩니다",
                       calls=serialize_calls(conn, uid))
    finally:
        conn.close()


@app.post("/api/calls/<cid>/ai-check")
def ai_check(cid):
    """AI 가능픽 — 해당 픽의 크기·무게·인원·이동수단만 분석합니다.

    가격·비용·상품 품질·추천 여부를 묻는 질문은 답하지 않고 즉시 차단 메시지를 돌려줍니다.
    """
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()[:120]
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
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
        answers = ai_analyze_call(row)
        focus = ai_focus_key(question)
        reply = ""
        if question:
            if focus:
                hit = next((a for a in answers if a["key"] == focus), None)
                reply = f"{hit['label']} — {hit['value']}" if hit else ""
            else:
                reply = "크기·무게·인원·이동수단 4가지만 확인했어요. 아래에서 골라 보세요."
        return jsonify(
            ok=True,
            blocked=False,
            call_id=cid,
            question=question,
            item=row["item"],
            level_carry=int(row["level_carry"] or 0),
            answers=answers,
            reply=reply,
            focus=focus,
            notice=AI_SCOPE_NOTICE,
        )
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
