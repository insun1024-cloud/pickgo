"""픽런(PickRun) · 외부 배포용 웹앱 (Flask + SQLite, 0원 배포 가능)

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
APP_VERSION = "4.4.0"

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
const CACHE_NAME = "pickrun-shell-v1";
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
  "/static/item_chair.jpg",
  "/static/item_cake.jpg",
  "/static/item_switch.jpg"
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

# 픽 예시는 일상에서 부담 없이 옮길 수 있는 물건만 씁니다.
# (처방약·의약품, 주류·담배, 고액 현금처럼 취급이 제한되는 물품은 예시에서도 쓰지 않습니다.)
# 기본 루트(김포 구래역 → 인천 마전역) 위에 4건, 김포·검단 동네에 8건이 뜨도록 구성했습니다.
_SEED_NOW = int(time.time())
SEED_CALLS = [
    {
        "id": "call_seed_1",
        "photo": "item_switch.jpg",
        "owner_id": "seed_u1",
        "owner_nick": "풍무맘",
        "from_loc": "김포 풍무역 2번 출구",
        "to_loc": "사우동 아이파크 정문",
        "item": "중고 닌텐도 스위치",
        "category": "digital",
        "pack": "가방 필요",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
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
        "created_at": _SEED_NOW - 95 * 60,
    },
    {
        "id": "call_seed_2",
        "photo": "item_cake.jpg",
        "owner_id": "seed_u2",
        "owner_nick": "마산이웃",
        "from_loc": "구래동 동네 빵집 앞",
        "to_loc": "마산동 반도유보라 경비실",
        "item": "딸기 케이크 상자",
        "category": "bakery",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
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
        "created_at": _SEED_NOW - 88 * 60,
    },
    {
        "id": "call_seed_3",
        "photo": "item_chair.jpg",
        "owner_id": "seed_u3",
        "owner_nick": "운양아빠",
        "from_loc": "장기동 라베니체 카페 앞",
        "to_loc": "운양동 한강신도시 모담마을",
        "item": "유아 의자 부품 박스",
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
        "owner_nick": "구래커피러버",
        "from_loc": "김포 구래동 카페 온기 앞",
        "to_loc": "인천 마전동 마전역 1번 출구",
        "item": "아이스 아메리카노 2잔",
        "category": "cafe",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 6000,
        "client_fee": 500,
        "eta": "자전거 16분 · 내 경로 +3분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "카페 온기",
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
        "from_loc": "인천 마전동 마전역 2번 출구",
        "to_loc": "김포 구래동 힐스테이트 102동",
        "item": "등기 서류 봉투",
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
        "from_loc": "김포 구래동 다이소 앞",
        "to_loc": "인천 마전동 마전 행복주택 105동",
        "item": "다이소 생활용품(수납함)",
        "category": "box",
        "pack": "두 손",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 9000,
        "client_fee": 500,
        "eta": "자전거 24분 · 내 경로 +13분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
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
        "from_loc": "운양동 반찬가게 앞",
        "to_loc": "운양동 모담마을 512동",
        "item": "반찬 3팩 보냉 봉투",
        "category": "grocery",
        "pack": "손잡이 봉투 있음",
        "weight": "한 손(1kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 6000,
        "client_fee": 500,
        "eta": "도보 9분 · 내 경로 +4분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "운양 반찬가게",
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
        "item": "초등 학용품·도서 봉투",
        "category": "book",
        "pack": "손잡이 봉투 있음",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 픽런페이",
        "price": 12000,
        "client_fee": 500,
        "eta": "도보 11분 · 내 경로 +9분",
        "nearby": 1,
        "walk": 1,
        "prepaid_ok": 1,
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
        "from_loc": "김포 사우동 홈플러스 앞",
        "to_loc": "인천 당하동 당하역 자이 108동",
        "item": "생수·세제 대형 장보기",
        "category": "box",
        "pack": "박스(두 손)",
        "weight": "두 손(5kg↑)",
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
        "from_loc": "김포 운양동 이마트 앞",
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
        "from_loc": "김포 사우동 세탁소",
        "to_loc": "풍무동 대원칸타빌",
        "item": "와이셔츠 세탁물 봉투",
        "category": "box",
        "pack": "가방 필요",
        "weight": "에코백(3kg↓)",
        "mode": "도어픽(문 앞 비대면) · 카드(할부 가능)",
        "price": 6000,
        "client_fee": 500,
        "eta": "자전거 16분 · 내 경로 +11분",
        "nearby": 0,
        "walk": 1,
        "prepaid_ok": 1,
        "regular": 1,
        "shop": "사우 세탁소",
        "status": "open",
        "step": 0,
        "picker_id": None,
        "picker_nick": None,
        "created_at": _SEED_NOW - 72 * 60,
    },
]


# ── 첫 화면 소셜 프루프: 방금 완료된 동네 픽 1줄 (시드 예시) ──
# 화면에는 가장 최근 1건만 "방금 완료 · 장기동 카페 → 운양동 문 앞"처럼 보입니다.
RECENT_DONE = [
    {"from_loc": "장기동 라베니체 카페 앞", "to_loc": "운양동 모담마을 512동",
     "item": "케이크 박스", "price": 10000, "minutes_ago": 3},
    {"from_loc": "풍무동 GS25", "to_loc": "사우동 아이파크 102동",
     "item": "편의점 장보기 봉투", "price": 7000, "minutes_ago": 9},
    {"from_loc": "마전동 이마트24", "to_loc": "당하동 푸르지오 문 앞",
     "item": "생수 2병", "price": 5000, "minutes_ago": 14},
]


# ── 내 활동 데모 데이터 (무료 테스트 버전 · 실제 정산·출금과 연결되지 않음) ──
# 내 픽러너 활동 = 완료된 픽업 기록. (날짜, 픽업, 도착, 물건, 심부름비)
DEMO_PICKS = [
    ("12.06", "김포 풍무동 GS25", "사우동 아이파크 102동", "편의점 장보기 봉투", 7000),
    ("12.06", "장기동 라베니체 카페 앞", "운양동 모담마을 512동", "케이크 박스", 10000),
    ("12.06", "풍무동 CU", "풍무동 부영 1차", "우유·계란 봉투", 5000),
    ("12.06", "구래역 2번 출구", "장기동 라베니체", "우산 전달", 5000),
    ("12.05", "구래동 동네 빵집", "마산동 반도유보라 경비실", "딸기 케이크 상자", 5000),
    ("12.05", "풍무역 2번 출구", "풍무동 한화 포레나", "화분 소형 2개", 7000),
    ("12.05", "구래동 올리브영", "마산동 e편한세상", "화장품 봉투", 5000),
    ("12.04", "사우동 홈플러스", "걸포동 오션빌", "세제 리필 3통", 7000),
    ("12.04", "장기동 다이소", "운양동 진아레일시티", "생활용품 봉투", 7000),
    ("12.04", "사우동 베이커리", "풍무동 자이", "빵 박스", 7000),
    ("12.03", "운양역 1번 출구", "장기동 초록마을", "빵집 케이크", 15000),
    ("12.03", "풍무동 세탁소", "사우동 삼성아파트", "세탁물 봉투", 7000),
    ("12.03", "구래동 카페", "구래동 힐스테이트", "텀블러 전달", 5000),
    ("12.02", "구래역 2번 출구", "구래동 대방노블랜드", "문구점 학용품", 5000),
    ("12.02", "마산동 파리바게뜨", "장기동 호반베르디움", "빵 2봉투", 7000),
    ("12.02", "사우동 김밥집", "마산동 중흥S클래스", "김밥 3줄", 7000),
    ("12.01", "풍무동 이마트24", "사우동 주공아파트", "택배 소형 박스", 7000),
    ("12.01", "장기동 스타벅스", "운양동 한강신도시 2차", "커피 2잔", 5000),
    ("12.01", "운양동 꽃집", "장기동 자연앤", "꽃다발", 10000),
    ("12.01", "풍무동 편의점", "풍무동 대원칸타빌", "생수 2병", 5000),
]

# 내가 올린 픽 = 내가 부탁한 심부름 기록. (날짜, 픽업, 도착, 물건, 심부름비, 상태)
DEMO_POSTED = [
    ("12.06", "김포 풍무역 2번 출구", "사우동 아이파크 102동", "유아 장난감 · 손잡이 봉투", 5000, "매칭 대기"),
    ("12.03", "구래동 이마트 앞", "장기동 라베니체", "생필품 봉투 · 가방 필요", 7000, "완료"),
    ("12.01", "장기동 라베니체 카페 앞", "운양동 모담마을", "케이크 박스 · 한 손", 10000, "완료"),
]

# 픽런 톡 데모 대화방 (진행 중·완료된 픽업 대화)
DEMO_TALK = [
    {
        "call_id": "demo_talk_1",
        "partner": "풍무맘",
        "from_loc": "김포 풍무역 2번 출구",
        "to_loc": "사우동 아이파크 정문",
        "last": "문 앞에 잘 놓았습니다! 사진 확인해 주세요.",
        "time": "오후 8:12",
        "unread": 2,
        "status": "active",
        "price": 7000,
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
        "price": 5000,
    },
    {
        "call_id": "demo_talk_3",
        "partner": "운양아빠",
        "from_loc": "장기동 라베니체 카페 앞",
        "to_loc": "운양동 모담마을",
        "last": "출발 사진 등록했습니다. 곧 출발할게요!",
        "time": "어제",
        "unread": 1,
        "status": "done",
        "price": 10000,
    },
]

DEMO_CHATS = {
    "demo_talk_1": [
        ("seed_u1", "풍무맘", "안녕하세요! 편의점 앞에 도착했어요."),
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
            auth_method TEXT DEFAULT 'demo'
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
    ):
        if col not in existing:
            conn.execute(f"ALTER TABLE calls ADD COLUMN {col} {ddl}")

    # 예전 버전에서 만들어진 DB에도 시드 콜 사진을 한 번만 채워 넣습니다.
    for sid, photo in (("call_seed_1", "item_switch.jpg"),
                       ("call_seed_2", "item_cake.jpg"),
                       ("call_seed_3", "item_chair.jpg")):
        conn.execute(
            "UPDATE calls SET photo = ? WHERE id = ? AND (photo IS NULL OR photo = '')",
            (photo, sid),
        )

    cnt = conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
    if cnt == 0:
        for s in SEED_CALLS:
            conn.execute(
                """
                INSERT INTO calls (
                    id, owner_id, owner_nick, from_loc, to_loc, item, category, photo, pack, weight, mode,
                    price, client_fee, eta, nearby, walk, prepaid_ok,
                    regular, shop, urgent, boost_fee,
                    status, step, picker_id, picker_nick, created_at
                ) VALUES (
                    :id, :owner_id, :owner_nick, :from_loc, :to_loc, :item, :category, :photo, :pack, :weight, :mode,
                    :price, :client_fee, :eta, :nearby, :walk, :prepaid_ok,
                    :regular, :shop, :urgent, :boost_fee,
                    :status, :step, :picker_id, :picker_nick, :created_at
                )
                """,
                {
                    **s,
                    "category": s.get("category", "box"),
                    "photo": s.get("photo"),
                    "pack": s.get("pack", ""),
                    "weight": s.get("weight", ""),
                    "regular": s.get("regular", 0),
                    "shop": s.get("shop", ""),
                    "urgent": s.get("urgent", 0),
                    "boost_fee": s.get("boost_fee", 0),
                },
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
    conn = get_db()
    try:
        calls = serialize_calls(conn)
        return jsonify(calls=calls, recent_done=RECENT_DONE)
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
        return jsonify(user=user, uid=uid, calls=calls, recent_done=RECENT_DONE)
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
        status_label = {"open": "매칭 대기", "active": "진행 중", "done": "완료"}
        for r in conn.execute(
            "SELECT * FROM calls WHERE owner_id = ? ORDER BY created_at DESC", (uid,)
        ).fetchall():
            posted.insert(
                0,
                {
                    "date": "오늘",
                    "from_loc": r["from_loc"],
                    "to_loc": r["to_loc"],
                    "item": r["item"],
                    "price": r["price"],
                    "status": status_label.get(r["status"], r["status"]),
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

        return (
            jsonify(
                ok=True,
                demo=True,
                demo_note="체험 데모용 샘플 기록이에요. 실제 정산·출금과 연결되지 않습니다.",
                profile={
                    "nickname": "김포 번개 픽러너",
                    "level": "Lv.4",
                    "battery": 88,
                    "areas": ["김포", "검단", "서해구"],
                    "verified": True,
                },
                earnings={
                    "month": total["net"],
                    "balance": total["net"] - DEMO_WITHDRAWN,
                    "withdrawn": DEMO_WITHDRAWN,
                    "calls": total["calls"],
                },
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


@app.post("/api/calls")
def create_call():
    uid = current_uid()
    data = request.get_json(silent=True) or {}
    from_loc = (data.get("from_loc") or "").strip()
    to_loc = (data.get("to_loc") or "").strip()
    item = (data.get("item") or "").strip()[:80]
    category = (data.get("category") or "box").strip()[:20]
    pack = (data.get("pack") or "").strip()[:24]
    weight = (data.get("weight") or "").strip()[:24]
    mode = (data.get("mode") or "도어픽(문 앞 비대면) · 픽런페이").strip()
    eta = (data.get("eta") or "방금 등록").strip()[:60]
    try:
        price = int(data.get("price") or 5000)
    except (TypeError, ValueError):
        price = 0
    prepaid_ok = 1 if data.get("prepaid_ok") else 0

    if not from_loc or not to_loc or not item:
        return jsonify(ok=False, error="출발지, 도착지, 물건 내용을 모두 입력해주세요."), 400
    # 손익 안전장치: 5,000원 미만(적자 구간)과 500,000원 초과는 받지 않습니다.
    if price < 5000:
        return jsonify(ok=False, error="최소 심부름비는 5,000원이에요. 5,000원 이상으로 올려 주세요."), 400
    if price > 500000:
        return jsonify(ok=False, error="심부름비는 최대 500,000원까지 올릴 수 있어요."), 400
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
                id, owner_id, owner_nick, from_loc, to_loc, item, category, pack, weight, mode,
                price, client_fee, eta, nearby, walk, prepaid_ok,
                regular, shop, urgent, boost_fee,
                status, step, picker_id, picker_nick, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 500, ?, 1, 1, 1, 0, '', ?, ?, 'open', 0, NULL, NULL, ?)
            """,
            (cid, uid, nick, from_loc, to_loc, item, category, pack, weight, mode, price, eta,
             1 if data.get("urgent") else 0, 1000 if data.get("urgent") else 0, int(time.time())),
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
        nick = u["nickname"] if u else "인증 픽러너"
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        # 자전거래(어뷰징) 방지: 본인이 올린 픽은 본인 세션으로 잡을 수 없습니다.
        if row["owner_id"] == uid:
            return jsonify(ok=False, error="본인이 올린 픽은 직접 잡을 수 없어요. 픽러너에게 맡겨 주세요."), 403
        if row["status"] != "open":
            return jsonify(ok=False, error="이미 다른 픽러너가 수락한 픽이에요."), 409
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
            return jsonify(ok=False, error="픽을 찾을 수 없어요."), 404
        if action == "cancel":
            is_owner = row["owner_id"] == uid
            is_picker = row["picker_id"] == uid
            # 아직 매칭 전(open)이면 요청자가 올린 픽을 바로 내릴 수 있습니다. (결제금 전액 환불)
            if row["status"] == "open":
                if not is_owner:
                    return jsonify(ok=False, error="올린 사람만 취소할 수 있어요."), 403
                conn.execute("UPDATE calls SET status = 'canceled' WHERE id = ?", (cid,))
                conn.commit()
                return jsonify(ok=True, refunded=True, calls=serialize_calls(conn))
            if not (is_owner or is_picker):
                return jsonify(ok=False, error="이 픽을 취소할 권한이 없어요."), 403
            # 매칭 직후라도 픽업 출발(step 1) 전이면 실수 취소를 받아 줍니다.
            if row["step"] >= 1:
                return jsonify(ok=False, error="픽업 출발 이후에는 취소할 수 없어요. 채팅으로 조정해 주세요."), 400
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
