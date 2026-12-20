# -*- coding: utf-8 -*-
"""픽런 v4.5.89 — 실전 카톡/문자 캡처 35종 말투 테스트 세트.

각 항목은 (이름, 원문, 기대값)입니다. 기대값은 `parse_scan_text`(캡처 자동 입력)의
필드별 '포함해야 하는 조각'이며, `parse_voice_pick`(말로 5초 픽)에서도 같은 핵심
출발·도착·물건이 비지 않는지 함께 확인합니다.
"""

CASES = [
    ("01 기본 카톡", "구래역 2번출구에서 마전역 1번출구로 케이크 좀 보내주세요 5000원",
     {"from_loc": "구래역", "to_loc": "마전역", "item": "케이크", "price": 5000, "vehicle": True}),
    ("02 반말·ㅋㅋ·도착지 강조", "야 내일 아침 9시까지 풍무동 푸르지오 102동 1203호로 우유 2팩 사다줘 ㅋㅋ",
     {"to_loc": ["풍무동", "102동"], "item": "우유", "want_time": "내일", "price": 5000}),
    ("03 화살표 주소", "김포시청 → 구래역 이마트 서류봉투 전달 부탁해요",
     {"from_loc": "김포시청", "to_loc": "구래역", "item": "서류"}),
    ("04 문앞·4천원", "인천 서구 검단구 원당동 호반써밋 202동 문앞으로 식빵 2개 갖다주실분 4천원",
     {"to_loc": ["호반써밋", "202동"], "item": "식빵", "price": 4000, "doorpick": True}),
    ("05 말투 줄임", "운양역에서 장기동 한강신도시 우유 6000원",
     {"from_loc": "운양역", "to_loc": "장기동", "item": "우유", "price": 6000}),
    ("06 짧은 동네", "마전동에서 풍무동 케이크 5천원",
     {"from_loc": "마전동", "to_loc": "풍무동", "item": "케이크", "price": 5000}),
    ("07 상호명+동네", "구래동 이마트에서 장기동 한강신도시 우유 6000원",
     {"from_loc": "구래동", "to_loc": "장기동", "item": "우유", "price": 6000}),
    ("08 집→회사", "집에서 회사로 서류 봉투 4천원",
     {"from_loc": "집", "to_loc": "회사", "item": "서류", "price": 4000}),
    ("09 인사·경비실", "안녕하세요 풍무역 1번출구 편의점 앞에서 사우동 아이파크 105동 경비실까지 색연필 1세트 부탁드려요",
     {"from_loc": "풍무역", "to_loc": "사우동", "item": "색연필", "doorpick": True}),
    ("10 약국·ㅠㅠ", "풍무푸르지오 102동 1504호 ㅁㅁ약국에서 처방약 좀 찾아와 주세요ㅠㅠ 오늘 6시까지 4500원",
     {"from_loc": "약국", "item": "약", "want_time": "6시", "price": 4500}),
    ("11 초성+괄호", "ㄱㄹㅇ(구래역) 3번출구에서 ㅁㅈㅇ(마전역)까지 꽃다발 급해요 ㅠㅠ 만원",
     {"from_loc": "구래역", "to_loc": "마전역", "item": "꽃", "price": 10000, "vehicle": True}),
    ("12 물건이 앞에", "수선 맡긴 바지 2벌 풍무동 세탁소에서 구래동 우리집(803동 202호)로 보내주세요",
     {"from_loc": "풍무동", "to_loc": "구래동", "item": "바지"}),
    ("13 화살표 붙여쓰기", "구래역→마전역 서류봉투 부탁해요",
     {"from_loc": "구래역", "to_loc": "마전역", "item": "서류"}),
    ("14 -> 화살표", "마전역 -> 풍무역 우산 하나 전달",
     {"from_loc": "마전역", "to_loc": "풍무역", "item": "우산"}),
    ("15 공항역", "인천검단 이마트에서 김포공항역까지 노트북 충전기 8000원",
     {"from_loc": "이마트", "to_loc": "김포공항역", "item": "노트북 충전기", "price": 8000}),
    ("16 도시락 2개", "발산역에서 등촌역까지 도시락 2개 7천원",
     {"from_loc": "발산역", "to_loc": "등촌역", "item": "도시락", "price": 7000}),
    ("17 마침표 뒤 금액", "김포 사무실에서 검단 병원까지 서류 봉투 전달 부탁드려요. 4,000원",
     {"from_loc": "사무실", "to_loc": "병원", "item": "서류", "price": 4000}),
    ("18 생활용품점·의자", "풍무동 생활용품점에서 산 유아 의자 · 오늘 사우동 아이파크 102동 경비실까지 갖다주실 분 8,000원",
     {"from_loc": "생활용품점", "to_loc": "사우동", "item": "의자", "price": 8000, "doorpick": True}),
    ("19 내일 아무 때나", "내일 아무 때나 구래동에서 풍무동까지 책 한 권 부탁해요",
     {"from_loc": "구래동", "to_loc": "풍무동", "item": "책", "want_time": "아무 때나", "reserve_flex": "any"}),
    ("20 6시 이후 퇴근길", "6시 이후 퇴근길 아무 때나 김포시청에서 마전동으로 서류 봉투 5000원",
     {"from_loc": "김포시청", "to_loc": "마전동", "item": "서류", "want_time": "아무 때나", "reserve_flex": "commute_pm", "price": 5000}),
    ("21 학년·찾아서", "초등학교 앞 문구점에서 2학년 교과서 1권 찾아서 마전동 107동 301호로 와주세요",
     {"from_loc": "문구점", "to_loc": "107동", "item": "교과서"}),
    ("22 픽업해와서", "마전역 1번출구 앞 ㅋㅋㅋㅋ ㅇㅇ빵집에서 케이크 픽업해와서 구래동 3단지 304동 1102호로 와주라 15:00까지",
     {"from_loc": "빵집", "to_loc": ["구래동", "304동"], "item": "케이크", "want_time": "3:00", "want_hhmm": "15:00"}),
    ("23 지금 바로", "지금 바로 서류 좀 보내줘 구래역에서 마전역 15000원",
     {"from_loc": "구래역", "to_loc": "마전역", "item": "서류", "price": 15000, "want_time": "지금"}),
    ("24 출구->사거리", "구래역 1번 출구 -> 검단 사거리 / 작은 박스 하나 전달 6,000원",
     {"from_loc": "구래역", "to_loc": "검단", "item": "박스", "price": 6000}),
    ("25 오후 3시·1kg", "오늘 오후 3시 강남역에서 양재역으로 노트북 충전기 1kg 배송 8000원",
     {"from_loc": "강남역", "to_loc": "양재역", "item": "노트북 충전기", "weight_kg": 1.0, "price": 8000}),
    ("26 목적지만·문 앞", "인천 서구 원당동검단신도시호반써밋 202동 문 앞으로 노트북 충전기",
     {"to_loc": ["호반써밋", "202동"], "item": "노트북 충전기", "doorpick": True}),
    ("27 당근 판 책", "풍무동에서 구래역까지 당근으로 판 책 2권 받아서 가져다주세요 5000원",
     {"from_loc": "풍무동", "to_loc": "구래역", "item": "책", "price": 5000}),
    ("28 슬래시 주소", "주소: 인천광역시 서해구 마전동 560-12 / 풍무동 101동 202호 / 생수 1묶음 / 오후 5시까지",
     {"from_loc": "마전동", "to_loc": "풍무동", "item": "생수", "want_time": "5시"}),
    ("29 이름 줄+본문", "김민지(풍무동)\n풍무역에서 김포시청까지 서류 보내실분 5000원",
     {"from_loc": "풍무역", "to_loc": "김포시청", "item": "서류", "price": 5000}),
    ("30 주소 먼저·빵집에서", "풍무동 푸르지오 102동 1203호\n09:30\n거기 있는 빵집에서 식빵 사다 주세요\n읽음",
     {"from_loc": "빵집", "to_loc": ["풍무동", "102동"], "item": "식빵"}),
    # v4.5.93 ⑧ ‘A에서 B 사서 C에 맡겨줘/갖다줘/와주세요’ 회귀 5문장 — ‘사서’ 뒤에서 물건을 끊고 부탁 표현은 메모·도어픽으로
    ("31 사서→경비실 맡겨줘", "풍무역 1번출구 빵집에서 식빵 2개 사서 풍무푸르지오 102동 경비실에 맡겨줘",
     {"from_loc": "빵집", "to_loc": ["풍무푸르지오", "102동"], "item": "식빵", "memo": "맡겨", "doorpick": True}),
    ("32 사서→후문 맡겨줘", "초등 준비물 문구점에서 연필 3자루 사서 풍무중학교 후문에 맡겨줘",
     {"from_loc": "문구점", "to_loc": "풍무중학교", "item": "연필", "memo": "맡겨", "doorpick": True}),
    ("33 사서→호수 갖다줘", "구래역 2번출구 빵집에서 케이크 사서 풍무동 푸르지오 102동 1203호에 갖다줘",
     {"from_loc": "빵집", "to_loc": ["풍무동", "102동"], "item": "케이크", "memo": "갖다줘"}),
    ("34 사서→아파트 경비실", "풍무동 마트에서 우유 2팩 사서 사우동 아이파크 105동 경비실에 맡겨줘",
     {"from_loc": "마트", "to_loc": ["사우동", "105동"], "item": "우유", "memo": "맡겨", "doorpick": True}),
    ("35 사서→와주세요", "마전역 편의점에서 생수 1묶음 사서 마전동 107동 301호로 와주세요",
     {"from_loc": "편의점", "to_loc": ["마전동", "107동"], "item": "생수", "memo": "와주세요"}),
]


def _hit(val, exp):
    if isinstance(exp, (list, tuple)):
        return all(str(e) in str(val or "") for e in exp)
    if isinstance(exp, bool):
        return bool(val) is exp
    if isinstance(exp, (int, float)):
        try:
            return abs(float(val or 0) - float(exp)) < 0.01
        except (TypeError, ValueError):
            return False
    return str(exp) in str(val or "")


def run_parser_cases(mod):
    """35종 세트를 scan/voice 파서에 돌려 결과 목록을 돌려줍니다."""
    failures = []
    for name, text, exp in CASES:
        sc = mod.parse_scan_text(text)
        for k, v in exp.items():
            if not _hit(sc.get(k, ""), v):
                failures.append(f"scan {name}: {k}={sc.get(k)!r} (기대 {v!r})")
        vc = mod.parse_voice_pick(text)
        # 말로 5초 픽은 물건·출발·도착 핵심이 비지 않는지 느슨하게 확인
        if not str(vc.get("item") or "").strip():
            failures.append(f"voice {name}: item 비었음")
        if any(k in exp for k in ("from_loc",)) and not str(vc.get("from_loc") or "").strip():
            failures.append(f"voice {name}: from_loc 비었음")
        if any(k in exp for k in ("to_loc",)) and not str(vc.get("to_loc") or "").strip():
            failures.append(f"voice {name}: to_loc 비었음")
    return failures


if __name__ == "__main__":
    import sys, os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import app
    fails = run_parser_cases(app)
    print(f"30종 검사 실패 {len(fails)}건")
    for f in fails:
        print(" -", f)
