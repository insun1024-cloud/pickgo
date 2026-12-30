# -*- coding: utf-8 -*-
"""v4.5.192 — 정적 금지 패턴 스캐너 (배포 차단 가드).

소스만 읽어서 '돈·안전·법무' 직결 금지 패턴이 다시 들어오지 못하게 막습니다.

금지 패턴:
  1) `trial: true`                      — PortOne 결제 Fail-Closed 원칙 위반
  2) 휴대폰 번호(`010-…`)               — 개인 전화번호 노출(사업자 ARS 070만 허용)
  3) `openModal(`                        — 정의 없는 옛 헬퍼(openBizInfo 등으로 교체됨)
  4) `setInterval(syncHeroText`          — 500ms 영구 폴링 재발
  5) `1컷으로 완료`                       — 도어픽 2컷 증빙과 충돌하는 옛 문구
  6) 유니코드 이모지(0x1F300~0x1FAFF · 0x2600~0x27BF) — 0% 원칙(손그림 SVG만)
  7) 숨김 DOM `>874원<` / `>374원<`       — 정산 산수 옛 값 잔존
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

TARGETS = [
    "templates/index.html",
    "templates/terms.html",
    "static/app.v45204.js",
    "static/app.v45204.css",
    "static/lazy/faq_cs.html",
    "static/lazy/terms_core.html",
    "terms.md",
]

RULES = [
    ("trial: true (PortOne Fail-Closed)", re.compile(r"trial\s*:\s*true")),
    ("휴대폰 번호 010- (개인번호 노출)", re.compile(r"010[-.\s]\d{3,4}[-.\s]\d{4}|010\d{8}")),
    ("openModal( (정의 없는 옛 헬퍼)", re.compile(r"openModal\s*\(")),
    ("setInterval(syncHeroText (500ms 영구 폴링)", re.compile(r"setInterval\s*\(\s*syncHeroText")),
    ("1컷으로 완료 (2컷 증빙과 충돌)", re.compile(r"1컷으로\s*완료")),
    ("숨김 DOM 874원/374원 옛 값", re.compile(r">\s*(874|374)원\s*<")),
    # ── v4.5.192 1중 보강: 이중 강조 배너 · 군더더기 · 옛 중간 시트 문구 ──
    ("이중 강조 배너 옛 스타일 (#FFF7D6 + 1.5px #0F1E3C)", re.compile(r"v180-cap-top\s*\{[^}]*#FFF7D6|v180-cap-top\s*\{[^}]*border:\s*1\.5px solid #0F1E3C")),
    ("한 장 시트 군더더기 라벨 '픽 올리기 · 요청자 전용'", re.compile(r"픽 올리기 · 요청자 전용")),
    ("즐겨찾기 긴 설명 옛 문구", re.compile(r"별명을 붙여 저장해 두면 1탭으로 불러와요")),
    ("점선 추가 박스 옛 문구 '+ 즐겨찾기 추가'", re.compile(r"\+ 즐겨찾기 추가")),
    ("입력 화면 슬로건 옛 문구", re.compile(r"가는 길에 이웃 물건 하나")),
    ("기프트픽 중복 설명 옛 문구", re.compile(r"상품권·커피쿠폰을 미개봉 그대로 안심 전달")),
    # ── v4.5.192 P0 재발 방지: 지도 줌 컨트롤 44px 고정 폭(가로 2버튼 잘림) 금지 ──
    ("지도 줌 컨트롤 44px 고정 폭(잘림 재발)", re.compile(r"#tab-map \.map-zoomctl, #tab-map\.map46 \.map-zoomctl \{ box-sizing: border-box !important; width: 44px !important; \}")),
    # ── v4.5.192 재발 방지: 옛 자주 쓰는 물건 4버튼(서류·열쇠·작은 물건·장보기) · 패스트런 버튼 금지 ──
    ("옛 자주 쓰는 물건 4버튼 want 배열(패스트런 6칩으로 교체됨)", re.compile(r'var want = \[\["doc", "서류"\], \["key", "열쇠"\], \["small", "작은 물건"\], \["grocery", "장보기"\]\]')),
    ("옛 자주 쓰는 물건 4버튼 quickItems(케이크·꽃·서류·열쇠)", re.compile(r'var quickItems = \["케이크", "꽃", "서류", "열쇠"\]')),
    ("패스트런 속도 버튼(data-speed=urgent) 재유입", re.compile(r'data-speed="urgent"')),
    ("패스트런 속도 카드 제목(</svg>패스트런</b>)", re.compile(r"</svg>패스트런</b>")),
]

# v4.5.192 1중 보강 — 반드시 있어야 하는 새 가드(하나라도 사라지면 FAIL)
REQUIRED = [
    ("templates/index.html", "id=\"v188-photo-input\"", "사진 바로 갤러리 input"),
    ("templates/index.html", "id=\"v188-paste\"", "글 붙여넣기 시트"),
    ("templates/index.html", "예: 구래역에서 마전역까지 케이크 5,000원", "글 붙여넣기 예시 1줄"),
    ("templates/index.html", "id=\"af75-s-saved\"", "내 저장(장소·경로 2탭)"),
    ("templates/index.html", "vector-effect=\"non-scaling-stroke\"", "100x GPS SVG vector-effect"),
    ("static/app.v45204.js", "window.v188PickPhoto = function", "사진 바로 갤러리 함수"),
    ("static/app.v45204.js", "window.v188OpenPaste = function", "글 붙여넣기 함수"),
    ("static/app.v45204.js", "v188-kblock", "로그인 키보드 고정"),
    ("static/app.v45204.js", "--v188-sortw", "정렬 버튼 폭 고정"),
    ("static/app.v45204.js", "window.v188SavedOpen = function", "내 저장 열기"),
    ("static/app.v45204.js", "function v188MeasureSort()", "정렬 폭 측정"),
    ("static/app.v45204.css", "#v85-rt-map.is-empty { display: none !important; }", "빈 가짜 지도 숨김"),
    ("static/app.v45204.css", "#auth-modal.v188-kblock", "로그인 시트 키보드 잠금 CSS"),
    ("static/app.v45204.css", "#tab-calls #kr-one #kro-gps,", "경로박스 3버튼 통일 대상"),
    # ── v4.5.192 1중 보강 ──
    ("templates/index.html", 'aria-label="주소·장소 검색"', "지도 검색 입력 aria-label"),
    ("templates/index.html", 'type="hidden" id="gp68-to"', "기프트픽 받는 분 주소 전용 슬롯"),
    ("static/app.v45204.js", "function roSuffix189(label)", "조사 로/으로 헬퍼"),
    ("static/app.v45204.js", "var toLabel189 = set ?", "홈 도착지 버튼 aria-label 동적"),
    ("static/app.v45204.js", 'var from = "현재 위치";', "기프트픽 출발지 분리"),
    ("static/app.v45204.js", "if (which === \"gto\") {", "기프트픽 주소 분리 분기"),
    ("static/app.v45204.css", "#tab-calls #kr-filters.one #kr-dd-mode,", "홈 필터 칩 브랜드 팔레트"),
    ("static/app.v45204.css", "top: auto !important; left: auto !important; right: 12px !important;", "지도 내 위치 우하단 절대배치"),
    ("static/lazy/terms_core.html", "맡기는 분 노쇼·헛걸음 시 기본료 2,000원을 픽러너에게 보상", "약관 요약 노쇼 주체 통일"),
    ("terms.md", "**생활픽(원터치 9종)**", "약관 전문 생활픽 9종"),
    # ── v4.5.192 P0 + P1 3건 재발 방지 ──
    ("static/app.v45204.css", "#tab-map .map-zoomctl, #tab-map.map46 .map-zoomctl { box-sizing: border-box !important; width: auto !important; min-width: 44px !important; }", "지도 줌 컨트롤 자연 폭(가로 2버튼 90px)"),
    ("static/app.v45204.css", "#tab-map .map-zoomctl .mz-btn, #tab-map.map46 .map-zoomctl .mz-btn { box-sizing: border-box !important; flex: 0 0 auto !important; width: 42px !important; min-width: 42px !important; max-width: none !important; height: 40px !important; overflow: hidden !important; }", "지도 줌 버튼 42×40 고정(찌그러짐 0)"),
    ("static/app.v45204.js", "const payHit = checkPayKeywords();", "2단계 수금·대납 표현 차단"),
    ("static/app.v45204.js", "const underMin190 = raw > 0 && raw < 0.5;", "무게 0.5kg 미만 오류 표시"),
    ("static/app.v45204.js", "if (allConsents182()) { try { clearConsentError(); } catch (e0) {} }", "동의 4/4 오류문 즉시 제거"),
    ("static/app.v45204.js", "if (/[Mm]$/.test(s)) return \"로\";", "m·km 뒤 조사 '로'"),
    # ── v4.5.192 번개픽 통합 · 자주 쓰는 물건 6칩 필수 ──
    ("templates/index.html", 'data-speed="flash"', "번개픽 속도 카드(2장 통합)"),
    ("templates/index.html", '<em>픽러너 +800원 추가 지급 · 맨 위 우선 노출</em>', "번개픽 카드 한 줄(픽러너 +800원 · 맨 위 우선 노출)"),
    ("static/app.v45204.js", 'var want = [["small", "작은 물건"], ["box", "박스·쇼핑백"], ["doc", "서류·봉투"], ["food", "반찬·음식"], ["cake", "깨짐·케이크"], ["etc", "기타"]];', "자주 쓰는 물건 6칩 목록"),
    ("static/app.v45204.js", "calls = prHoistTop(calls);", "홈 목록 맨 위 우선 정렬(번개픽·금액 올리기)"),
    ("static/app.v45204.js", "shown = prHoistTop(shown);", "지도 목록 맨 위 우선 정렬"),
    ("static/app.v45204.css", "grid-template-columns: repeat(3, minmax(0, 1fr)) !important;", "자주 쓰는 물건 6칩 3+3 2줄"),
    ("app.py", "bumped_at = ?, reopened_at = 0 ", "금액 올리기 bumped_at 갱신(v4.5.204 조건부 UPDATE)"),
    ("app.py", "WHERE id = ? AND owner_id = ? AND status = 'open' AND price = ?", "금액 올리기 원자적 조건부 UPDATE"),
]


EMOJI_RE = re.compile(r"(?![\u2713\u2714])[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def scan_line_no(text, pos):
    return text.count("\n", 0, pos) + 1


def main():
    fails = []
    checks = 0
    for rel in TARGETS:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            fails.append("%s: 파일 없음" % rel)
            continue
        text = open(path, encoding="utf-8").read()
        # terms.md 는 법무 원문이라 이모지·금지어 규칙만 적용(코드 패턴은 JS/HTML 만)
        code_target = rel.endswith((".js", ".html"))
        for label, rx in RULES:
            if not code_target and label not in ("trial: true (PortOne Fail-Closed)", "휴대폰 번호 010- (개인번호 노출)", "1컷으로 완료 (2컷 증빙과 충돌)", "숨김 DOM 874원/374원 옛 값"):
                continue
            checks += 1
            hits = list(rx.finditer(text))
            if hits:
                samples = ["L%d: %s" % (scan_line_no(text, m.start()), text[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")) for m in hits[:3]]
                fails.append("%s [%s] %d건 — %s" % (rel, label, len(hits), " | ".join(samples)))
        checks += 1
        emo = [(scan_line_no(text, m.start()), m.group(0)) for m in EMOJI_RE.finditer(text)]
        if emo:
            fails.append("%s [유니코드 이모지 0%% 원칙] %d건 — %s" % (rel, len(emo), str(emo[:5])))
    for rel, needle, why in REQUIRED:
        path = os.path.join(ROOT, rel)
        checks += 1
        if not os.path.exists(path):
            fails.append("%s: 파일 없음 (%s)" % (rel, why))
            continue
        if needle not in open(path, encoding="utf-8").read():
            fails.append("%s: [v4.5.192 필수] %s — '%s' 없음" % (rel, why, needle[:40]))
    # ── v4.5.192 4중 방어막 — 파일 범위를 좁힌 재발 금지 패턴 ──
    scoped = [
        (["templates/index.html", "static/app.v45204.js", "static/app.v45204.css", "static/lazy/faq_cs.html", "static/lazy/terms_core.html"],
         re.compile(r"3,000원"), "3,000원 옛 최소 금액 노출"),
        (["terms.md", "static/lazy/terms_core.html", "static/lazy/faq_cs.html"],
         re.compile(r"패스트런"), "패스트런 옛 용어"),
        (["terms.md", "static/lazy/terms_core.html", "static/lazy/faq_cs.html", "templates/index.html", "static/app.v45204.js"],
         re.compile(r"픽러너은"), "픽러너은 오타"),
        (["templates/index.html", "static/app.v45204.js", "static/app.v45204.css"],
         re.compile(r"×로 하나 지우면"), "동네 삭제 안내 옛 문구"),
    ]
    for rels, rx, label in scoped:
        for rel in rels:
            path = os.path.join(ROOT, rel)
            if not os.path.exists(path):
                continue
            text = open(path, encoding="utf-8").read()
            checks += 1
            hits = list(rx.finditer(text))
            if hits:
                samples = ["L%d: %s" % (scan_line_no(text, m.start()), text[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")) for m in hits[:3]]
                fails.append("%s [%s] %d건 — %s" % (rel, label, len(hits), " | ".join(samples)))
    print("정적 가드 스캔 대상 %d개 · 규칙 검사 %d건" % (len(TARGETS), checks))
    if fails:
        print("정적 가드 실패 %d건:" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("정적 가드 PASS — 금지 패턴 0건 (trial: true · 010- · openModal( · setInterval(syncHeroText · 1컷으로 완료 · 874/374원 · 3,000원 · 패스트런 · 픽러너은 · ×로 하나 지우면 · 이모지 0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
