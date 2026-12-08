"""픽런(PickRun) 배포 패키지 스모크 테스트 (외부 의존성 없음)

1) Flask 테스트 클라이언트로 주요 페이지·API·정적 파일 응답 확인
2) 실제 개발 서버를 임시 포트로 띄워 GET / , GET /api/load 가 200인지 확인 후 종료

실행: python3 smoke_test.py
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"

failures = []

# 금지 상호 목록 — 화면·시드·약관에 이 이름이 한 건도 나오면 실패입니다.
# (앱의 화면 문구에는 쓰지 않고, 검사 기준으로만 쓰는 값입니다.)
BANNED_BRANDS = ("당근", "다이소", "쿠팡", "배민", "스타벅스", "닌텐도")


def brand_hits(text):
    return [b for b in BANNED_BRANDS if b in text]


def check(name, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        failures.append(name)


def client_checks():
    os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-test-")
    sys.path.insert(0, HERE)
    import app as pickrun  # noqa: E402

    pickrun.app.config.update(TESTING=True)
    c = pickrun.app.test_client()

    # v4.5.11 화면·AI 안내 문구(서버 상수와 화면이 같은지 함께 검사)
    DOORPICK_NOTE = pickrun.DOORPICK_DEFAULT_NOTE
    AI_NOTICE = pickrun.AI_SCOPE_NOTICE
    AI_REFUSE = pickrun.AI_REFUSE_MESSAGE

    r = c.get("/")
    body = r.get_data(as_text=True)
    check("GET / → 200", r.status_code == 200, f"{r.status_code}")
    check("메인 화면에 브랜드 표기", "픽런" in body and "PickRun" in body)
    check("로고 경로 /static/logo.png", '/static/logo.png' in body)
    check("PWA manifest 연결", '/static/manifest.json' in body)
    check("apple-mobile-web-app-capable 메타", "apple-mobile-web-app-capable" in body)

    # ── v4.4.0 픽런(PickRun) 리브랜딩 · SNS·메신저 링크 미리보기 ──
    head = body.split("</head>", 1)[0]
    OG_IMG = "https://pickgo-3pb1.onrender.com/static/logo-512.png?v=4513"
    check("OG: og:image = P+→ 로고 + 캐시버스터 v=4513",
          f'<meta property="og:image" content="{OG_IMG}">' in head, OG_IMG)
    check("OG: og:image:alt = 픽런(PickRun) 로고",
          '<meta property="og:image:alt" content="픽런 P + → 로고">' in head)
    check("화면에 옛 브랜드명(픽고·PickGo) 없음",
          "픽고" not in body and "PickGo" not in body,
          str([l.strip()[:40] for l in body.splitlines() if "픽고" in l or "PickGo" in l][:3]))
    check("푸터 브랜드·버전 표기", "PickRun v4.5.13 · 김포·검단·서해구" in body)
    check("화면에 타사 상호 0건(당근·다이소·쿠팡·배민·스타벅스·닌텐도)",
          not brand_hits(body), str(brand_hits(body)))
    check("픽런 시그니처 표현으로 교체(중고 직거래·동네 직거래)",
          "중고 직거래" in body and "중고 직거래</b><span>9,000원" in body
          and "applyTemplate('junggo'" in body and "danggeun" not in body)
    check("슬로건: 픽하고 바로 달리는 동네 심부름",
          "픽하고 바로 달리는 동네 심부름" in body)
    check("시그니처 호칭 픽러너(정산·신뢰·활동)",
          all(k in body for k in ("픽러너 정산", "픽러너 신뢰", "픽러너 활동")))
    check("화면에 옛 호칭(픽커) 없음", "픽커" not in body,
          str([l.strip()[:40] for l in body.splitlines() if "픽커" in l][:3]))
    check("PWA 홈화면 이름 = 픽런",
          '<meta name="apple-mobile-web-app-title" content="픽런">' in head)
    check("OG: 필수 5종(og:type·title·description·url·image)",
          all(f'<meta property="og:{k}"' in head for k in
              ("type", "title", "description", "url", "image")),
          str([k for k in ("type", "title", "description", "url", "image")
               if f'<meta property="og:{k}"' not in head]))
    check("OG: og:title = 화면 제목",
          '<meta property="og:title" content="픽런 (PickRun) · 동네 가는 길 심부름">' in head)
    check("OG: og:url = 라이브 주소",
          '<meta property="og:url" content="https://pickgo-3pb1.onrender.com/">' in head)
    check("OG: og:image 크기 512×512 명시",
          '<meta property="og:image:width" content="512">' in head
          and '<meta property="og:image:height" content="512">' in head)
    check("OG: 태그는 <head> 안·<title> 뒤에 위치",
          0 < body.index('<meta property="og:image"') < body.index("</head>")
          and body.index('<meta property="og:image"') > body.index("<title>"))
    og_file = os.path.join(HERE, "static", "logo-512.png")
    with open(og_file, "rb") as f:
        png = f.read(33)
    og_w = int.from_bytes(png[16:20], "big")
    og_h = int.from_bytes(png[20:24], "big")
    check("OG 이미지 파일 static/logo-512.png = 512×512 PNG",
          png[:8] == b"\x89PNG\r\n\x1a\n" and (og_w, og_h) == (512, 512), f"{og_w}×{og_h}")
    check("이용약관 모달 버튼", "이용약관 및 운영수칙 보기" in body)
    check("픽런 소개 & 고객안내센터", "픽런 소개" in body and "고객안내센터" in body)
    check("FAQ 아코디언 5문항", body.count('class="faq-item"') >= 5, f"{body.count('class=\"faq-item\"')}개")
    check("AI 고객상담 챗봇 위젯", "픽런 24시간 AI 고객상담" in body and 'id="bot-log"' in body)
    check("상태 아이콘 사용(출발/도착/경고)",
          "/static/icon_depart.png" in body and "/static/icon_arrive.png" in body and "/static/icon_alert.png" in body)
    check("시그니처 아이콘 11종 모두 UI에 사용",
          all(f"/static/icon_{n}.png" in body for n in
              ("depart", "arrive", "alert", "fast", "doorpick", "photo", "battery",
               "ledger", "map", "talk", "honey")))
    check("5탭 네비게이션(픽 잡기·픽존 지도·픽 올리기·픽런 톡·마이 픽런)",
          all(t in body for t in ("픽 잡기", "픽존 지도", "픽 올리기", "픽런 톡", "마이 픽런"))
          and body.count('class="tab-btn') == 5, f"{body.count('class=\"tab-btn')}개")
    check("픽존 지도 화면(핀·안심 픽존·지도 카드)",
          all(k in body for k in ('id="map-canvas"', "안심 픽존", 'id="map-pins"', 'id="map-call-list"')))
    check("픽런 톡 화면(대화 목록)", 'id="talk-list"' in body and "픽런 톡" in body)
    check("브랜드 용어: '지금 뜬 픽'·'이 경로 위 픽' 사용",
          "지금 뜬 픽" in body and "이 경로 위 픽" in body)
    check("브랜드 용어: 화면에 옛 '콜' 용어 없음",
          "콜" not in body,
          str([l.strip()[:40] for l in body.splitlines() if "콜" in l][:3]))
    check("첫 화면: 1줄 정체성 훅 배너",
          'class="hook-banner"' in body and "픽하고 바로 달리는 동네 심부름" in body)
    check("첫 화면: 기본 루트 김포 구래역 → 인천 마전역",
          'id="route-from">김포 구래역' in body and 'id="route-to">인천 마전역' in body)
    check("픽 진행 4단계 타임라인 라벨",
          all(t in body for t in ("픽 매칭", "픽업 이동 중", "문 앞 도착", "도어픽 2컷 완료")))
    check("유리 헤더·탭바(blur 14px) 적용",
          "backdrop-filter: blur(14px)" in body and "background: rgba(255, 255, 255, 0.86)" in body)
    check("금액·시간 숫자 고정폭(tabular-nums)", "font-variant-numeric: tabular-nums" in body)
    check("터치 프레스 피드백(scale 0.97 · 커스텀 이징)",
          "scale(0.97)" in body and "cubic-bezier(0.2, 0.8, 0.2, 1)" in body)
    check("마이 픽런 허브(프로필·스탬프·4타일·설정·공지·비즈니스)",
          all(k in body for k in ('id="my-areas"', 'id="stamp-slots"', "픽런 스탬프", "내 픽러너 활동",
                                  "내가 올린 픽", "픽런 수익 가계부", "꿀픽 알림", "공지사항",
                                  "사장님 픽런 비즈니스", "월 300건 수익 시뮬")))
    check("자주 가는 곳 빠른 채우기(집·회사·자주 가는 곳)",
          all(k in body for k in ('id="qf-chips"', "자주 가는 곳", "집", "회사")))
    check("하단 탭 5개 + 가운데 픽 올리기 버튼", body.count('role="tab"') == 5 and "tab-btn center" in body)

    # ── v4.1 첫 화면 개편(루트 바 · 픽 카드) ────────────────
    # ── v4.2.0 실물 사진·실지형 지도·헤더 정리 ──────────────
    check("헤더: 음성 안내 스피커 버튼 제거", 'id="voice-pill"' not in body)
    check("헤더: 로고+지역 배지·안심센터·내 닉네임",
          all(k in body for k in ('class="brand"', 'class="demo-badge"', "김포·검단 오픈",
                                  'id="sos-pill"', 'id="user-pill"', "내 닉네임", "안심센터")))
    check("헤더: 빨간 112 상시 노출 없음",
          'aria-label="안전콜 112"' not in body and "<span>112</span>" not in body)

    # ── v4.3.2 안심센터(112) 2단계 오터치 방지 ─────────────
    step1 = body.split('id="sos-step-1"', 1)[-1].split('id="sos-step-2"', 1)[0]
    check("안심센터 1단계: 왜 있는 기능인지 안내",
          "픽런 안심 보호 안내" in step1
          and "대면 전달 중 위협·사고 등 만일의 위급 상황에 대비해 즉시 도움을 요청할 수 있는 보호 기능입니다" in step1)
    check("안심센터 1단계: 위급 여부 확인 문구·두 버튼",
          "정말 급박한 위급 상황인가요?" in step1
          and "네, 위급 상황입니다" in step1 and "실수로 눌렀어요" in step1)
    check("안심센터 1단계: tel: 링크 없음(오터치 방지)",
          'href="tel:' not in step1 and "onclick=\"sosToStep2()\"" in step1)
    check("안심센터 2단계: 최종 확인 문구",
          "112 긴급 신고 통화로 연결할까요?" in body and 'id="sos-step-2"' in body)
    check("안심센터 2단계: 오신고 주의 1줄", "오신고" in body and "과태료" in body)
    check("tel:112 링크는 화면에 1개(2단계 버튼)뿐", body.count('href="tel:112"') == 1,
          str(body.count('href="tel:112"')))
    step2 = body.split('id="sos-step-2"', 1)[-1]
    check("2단계에 112 통화 연결·취소 버튼",
          'href="tel:112"' in step2 and "112 통화 연결" in step2 and "취소" in step2)
    check("닫기는 1단계로 초기화(closeSosModal)",
          "function closeSosModal()" in body and "sosSetStep(1)" in body)
    check("진행 중인 픽 요약을 2단계에 표시", "진행 중인 픽:" in body)
    check("마이 픽런: AI 음성 안내 설정 행", 'id="voice-row"' in body and 'id="voice-switch"' in body)
    check("픽 카드: 실물 사진 썸네일 경로 3종 연결",
          all(f"{n}.jpg" in body for n in ("item_chair", "item_cake", "item_appliance"))
          and "thumbHtml" in body and "ITEM_PHOTO_BY_ID" in body)
    check("픽존 지도: 실지형 벡터(김포골드라인 역 7개·한강)",
          all(k in body for k in ("구래", "마산", "장기", "운양", "걸포북변", "사우", "풍무", "한강"))
          and "김포골드라인" in body and 'id="map-route-layer"' in body)
    check("픽존 지도: 내 루트 점선·핀 카드 상세 열기",
          "map-route-live" in body and "openFromPinCard" in body and "openFromMap" in body)
    check("빈 상태·루트 바 마스코트",
          'id="mascot-picker"' in body and "empty-mascot" in body)
    check("루트 바 제목에는 로고 마크 없음(상단 로고 중복 제거)",
          "rc-mascot" not in body and 'class="rc-title"' in body)

    check("첫 화면: 큰 신뢰 배터리 패널·4아이콘 그리드 제거",
          'class="trust-panel"' not in body and 'class="sig-grid"' not in body)
    check("첫 화면: 내 가는 길 설정 루트 바(출발·도착·매치 수)",
          all(k in body for k in ('class="route-card"', 'id="route-from"', 'id="route-to"',
                                  'id="route-match-count"', "내 가는 길 설정")))
    check("첫 화면: 신뢰 요약 한 줄 바", 'class="stat-strip"' in body and 'id="stat-battery"' in body)
    check("픽 카드: 썸네일 + 동선 바 + 잡기(상세 시트 연결)",
          all(k in body for k in ('cc-thumb', 'cc-path', 'ccp-rail', 'cc-time', 'openCallSheet')))
    # ── v4.5.2 픽 잡기 시그니처·비주얼 경로 ──
    check("내 가는 길 미니 경로 트랙(출발핀·이동수단·경로 위 N건 칩·도착핀)",
          all(k in body for k in ('class="rc-track"', 'rct-pin from', 'rct-pin to',
                                  'id="route-mode-badge"', 'id="route-track-count"',
                                  '경로 위 ', 'id="route-extra"')))
    check("이동수단 3종 = 시그니처 컬러 PNG(도보·자전거·차량)",
          all(f'/static/icon_{m}.png' in body for m in ("walk", "bike", "car"))
          and all(f'<img src="/static/icon_{m}.png"' in body for m in ("walk", "bike", "car")))
    check("경로 핀 2종 = 기존 시그니처 컬러 PNG(출발·도착)",
          '<img class="rct-pin from" src="/static/icon_depart.png"' in body
          and '<img class="rct-pin to" src="/static/icon_arrive.png"' in body)
    check("얇은 단색 선화 SVG 폐기(ic-mode-*·ic-pin-start/end 심볼 없음)",
          not any(k in body for k in ("ic-mode-walk", "ic-mode-bike", "ic-mode-car",
                                      "ic-pin-start", "ic-pin-end")))
    check("기존 시그니처 아이콘 11종 + 신규 3종이 픽 잡기 화면에 살아 있음",
          all(f'/static/icon_{n}.png' in body for n in (
              "depart", "arrive", "battery", "fast", "map", "talk", "ledger",
              "honey", "alert", "doorpick", "photo", "walk", "bike", "car")))
    check("내 코스 세로 타임라인 커넥터(1→2→3 · 블루 점선 + 앰버 번호)",
          "1 → 2 → 3 순서를 잇는 세로 점선 타임라인 커넥터" in body
          and "#A9C4F7 0 4px, transparent 4px 9px" in body and 'class="cp-card"' in body)
    check("픽 카드 수익 우측 정렬 위계(금액 + 내 수령)",
          'class="cc-amt"' in body and 'class="cc-net"' in body and "내 수령 " in body)
    check("픽 카드 우회 시간 필(etaChip)",
          "function etaChip(" in body and 'class="ccp-rail"' in body)
    check("픽 상세 시트 존재", 'id="call-sheet"' in body and 'id="call-sheet-body"' in body)
    check("도어픽 2컷 인증(시그니처) 노출", "도어픽 2컷 인증" in body and "문 앞 컷" in body and "픽업 컷" in body)
    check("경로 설정 시트", 'id="route-modal"' in body and "경로 변경" in body)

    # ── v4.5.0 픽 잡기(수익 화면) · 이동수단 · 최대 3건 코스 ──
    check("첫 탭 이름 = '픽 잡기'(가운데 픽 올리기와 역할 대칭)",
          '<span>픽 잡기</span>' in body and "돈 벌 사람" not in body)
    check("수작업 톤: 설명 카드·단계 알약 제거(1줄 카피만)",
          'class="role-guide"' not in body and not any(k in body for k in ("①", "②", "③"))
          and "내가 갈 곳 + 이동수단" not in body)
    check("이동수단 3종 칩(도보·자전거·차량) + setTransit",
          body.count('class="rc-mode') >= 3
          and all(f'data-mode="{m}"' in body for m in ("walk", "bike", "car"))
          and "function setTransit(" in body and "pickgo_transit" in body)
    check("내 코스 장바구니 패널(최대 3건·순서·총 시간·총 수익)",
          all(k in body for k in ('id="course-panel"', 'id="course-list"', 'id="course-count"',
                                  'id="course-time"', 'id="course-earn"', 'id="course-mode-estimates"',
                                  'id="course-start-btn"', "픽 출발!")))
    check("코스 한 줄 안내(순서 변경 · 출발 후 추가 불가)",
          '<div class="cp-hint">↑↓로 순서 변경 · 출발 후 추가 불가</div>' in body
          and "출발하면 다른 픽은 목록에서 잠겨요" not in body)
    check("픽 올리기: 물품 대금 사전 정산 안내(픽러너 미관여)",
          'class="pay-guard"' in body
          and "픽러너는 물품 대금(송금·수금·입금 확인·흥정)에 일절 관여하지 않으며, 사전 정산이 끝난 물건만 전달합니다" in body
          and "물품 대금 사전 정산 완료(현장 수금·입금 대기 없음)" in body)
    check("진행 카드·픽 상세: '배송만 대행 · 물품 대금·미입금 분쟁 무관' 1줄",
          body.count("배송만 대행 · 물품 대금·미입금 분쟁 무관(사전 정산 원칙)") >= 3)
    check("시그니처 수령 확인 [픽 받았어요 ✓] 버튼·API",
          "픽 받았어요 ✓" in body and "confirm-receipt" in body
          and "function confirmReceipt(" in body and "수령 확인 완료 · 정산 확정" in body)
    check("문 앞 도착 → 첫 화면 수령 확인 카드(2시간 안내)",
          "문 앞 도착 · 수령 확인 대기" in body and "function getMyReceiptCall(" in body
          and "누르지 않아도 2시간 뒤 자동 확정됩니다" in body)
    check("코스 최대 3건·잠금 안내 문구",
          "안전과 정시 도착을 위해 코스는 최대 3건까지만 담을 수 있어요" in body
          and "진행 중인 코스를 마친 뒤 새로 담을 수 있어요 — 정시 도착 보호" in body
          and "출발 중 추가 불가" in body)
    check("코스 JS(담기·순서·빼기·출발·이동수단별 시간)",
          all(k in body for k in ("function addToCourse(", "function moveCourse(",
                                  "function removeFromCourse(", "function startCourse(",
                                  "function courseMinutes(", "function renderCoursePanel(",
                                  "api/course/start")))
    check("지금 뜬 픽 부제 = 1줄(내 경로 위 픽 · 최대 3건)",
          '<p class="section-note">내 경로 위 픽 · 최대 3건</p>' in body)
    check("카드에 + 코스 담기 · 경로 추천 배지",
          "+ 코스 담기" in body and "담김 ✓" in body and "경로 추천" in body)
    check("카드 내 중복 배지 제거(사진 2장·안심 88%는 상세로 이동)",
          'class="review-tags"' not in body and 'class="rtag"' not in body)

    # ── 체험 데모 고지 · 법적/UX 구멍 ──────────────────────
    check("상단 지역(김포·검단 오픈) 배지", 'class="demo-badge"' in body and "김포·검단 오픈" in body)
    check("미완성 문구(체험·데모·샘플·모의·가상·테스트) 화면 미노출",
          not any(w in body for w in ("체험", "데모", "샘플", "모의", "가상", "테스트")),
          str([w for w in ("체험", "데모", "샘플", "모의", "가상", "테스트") if w in body]))
    check("050 안심통화: 실제 없는 번호로 걸지 않음", "tel:05000000000" not in body)
    check("050 안심통화: 안내 모달로 대체", 'id="safecall-modal"' in body and "showSafeCallNotice" in body)
    check("닉네임 모달: 개인정보 최소 보관·인증 배지 안내",
          "실명과 휴대폰 번호는 픽런 내부에만 보관" not in body
          and "닉네임은 이 기기에 저장되고" in body and "인증 배지" in body)
    check("필수 동의 체크박스 기본 미체크",
          re.search(r'<input id="req-prepaid" type="checkbox"(?![^>]*\bchecked\b)', body) is not None)
    check("미체크 제출 시 안내 문구", 'id="req-consent-err"' in body and "필수 동의" in body)
    check("요금 요약: 총 결제금액 vs 픽러너 정산(85%) vs 플랫폼 몫",
          all(k in body for k in ("총 결제금액", "픽러너 정산", "플랫폼 수수료·이용료",
                                  'id="fs-pay"', 'id="fs-net"', 'id="sum-fee"', "안심이용료 500원")))
    check("금액 패널: 큰 금액 표시 + 직접 입력 + 누적 버튼 4종 + 초기화",
          all(k in body for k in ('class="amount-input"', ">+1,000원<", ">+5,000원<",
                                  ">+10,000원<", ">+50,000원<", "5,000원으로 초기화")))
    check("금액 패널: 빠른 선택 5,000·8,000·15,000·25,000",
          all(f'onclick="pickPrice({v}, this)">{v:,}</button>' in body for v in (5000, 8000, 15000, 25000)))
    # ── v4.4.1 현실 픽 템플릿 · 출발·도착 루트 히어로 카드 ──
    check("원터치 추천 템플릿 4종(중고 9,000·빵집·반찬 5,500·차키 10,000·세탁 7,000)",
          all(k in body for k in ("중고 직거래</b><span>9,000원", "단골 빵집·반찬</b><span>5,500원",
                                  "차키·서류 급전</b><span>10,000원", "세탁·등기</b><span>7,000원",
                                  "applyTemplate")))
    check("픽 올리기: 옛 비현실 예시(커피 사오기·편의점 픽업) 제거",
          "커피 사오기" not in body and "편의점 픽업" not in body
          and "커피 사오기" not in body.split("<script", 1)[0])
    check("출발·도착 루트 히어로 카드(첫 화면 상단 · 대형 2단)",
          'class="route-hero"' in body and 'id="route-hero"' in body
          and body.index('id="route-hero"') < body.index('class="card form-card"')
          and 'class="rh-stop rh-from"' in body and 'class="rh-stop rh-to"' in body
          and 'class="rh-field"' in body and 'class="rh-line"' in body)
    check("루트 카드: 출발·도착 컬러 라벨 뱃지 + 17px 볼드 입력",
          '>출발<span class="rh-sub"' in body and '>도착<span class="rh-sub"' in body
          and ".rh-from .rh-label .dot { background: #FF6B4A" in body
          and ".rh-to .rh-label .dot { background: #10B981" in body
          and "font-size: 17px" in body and "font-weight: 800" in body
          and "border: 1.5px solid #E9EEF3" in body)
    check("루트 카드: 보기 쉬운 플레이스홀더 + 출발·도착 바꾸기",
          'placeholder="예: 풍무동 중고 직거래 장소"' in body
          and 'placeholder="예: 사우동 아이파크 102동 문 앞"' in body
          and "swapRoute()" in body)
    check("v4.5.7 받는 분 이름·연락처 입력칸 완전 삭제",
          'id="req-contact"' not in body
          and 'class="rh-recv-label"' not in body
          and "본인 수령 시 비워 두세요" not in body
          and "rh-recv" not in body)
    check("v4.5.7 상대 연락은 닉네임 + 픽런 톡 중심",
          "픽런 톡으로 바로 연락" in body and "연결 안 될 때만 안심통화" in body
          and "실명·개인 연락처는 받지도, 서로에게 보여주지도 않아요" in body
          and "function talkPanelHtml" in body and "talk-panel" in body)
    check("v4.5.7 진행 중 미션 카드에도 픽런 톡 패널",
          "talkPanelHtml(m, { mission: true })" in body
          and "talkPanelHtml(cur, { mission: true })" in body)
    check("픽 올리기: 물건·픽업 사진 업로드(선택) + 미리보기 썸네일",
          'id="req-photo"' in body and 'accept="image/*"' in body
          and 'id="req-photo-preview"' in body and "clearPhoto()" in body
          and "사진을 올리면 픽러너가 물건 크기를 보고 더 빨리 잡아요" in body)
    check("사진 썸네일: 올린 사진을 카드 썸네일로 표시(itemPhoto·thumbHtml)",
          "function itemPhoto" in body and "function thumbHtml" in body
          and "c.photo || ITEM_PHOTO_BY_ID" in body
          and "/^data:image\\//.test(file)" in body)
    check("단골가게·긴급 배지 + 긴급 우선 정렬", "단골가게" in body and "긴급 우선 노출" in body
          and "(b.urgent ? 1 : 0) - (a.urgent ? 1 : 0)" in body)
    check("신뢰 배터리 가드(3만원 이상 · 80% 미만 차단)", 'id="trust-guard-modal"' in body
          and "battery >= 80" in body and "guardHighValue" in body)
    check("월정액 픽 안내(구 패스 명칭 제거)", "월정액 픽" in body and "월 9,900원" in body)
    check("구 명칭(동네 사장님 단골배송 패스) 미노출", "동네 사장님 단골배송 패스" not in body)
    check("지금 뜬 픽 부제: 1줄(내 경로 위 픽 · 최대 3건)",
          '<p class="section-note">내 경로 위 픽 · 최대 3건</p>' in body)
    check("방금 완료된 동네 픽 소셜 프루프 1줄",
          'id="social-proof"' in body and "방금 완료" in body and 'id="social-proof-text"' in body
          and "renderSocialProof" in body)
    check("픽 올리기 구간 추천 금액 1줄 안내",
          'id="price-guide"' in body and "updatePriceGuide" in body and "applyGuidePrice" in body
          and "이 구간 추천 금액" in body)
    check("본인 픽 잡기 차단 안내(자전거래 방지)",
          "본인이 올린 픽은 직접 잡을 수 없어요" in body)
    check("마이 픽런 월정액 픽 안내", "월정액 픽" in body and "월 9,900원" in body)
    # ── v4.5.5 픽 요청하기 · 물건값 사전 정산 확인창 ──
    check("픽 올리기 최종 버튼 = '픽 요청하기 · 금액'",
          'id="req-submit-btn"' in body and "픽 요청하기 · " in body
          and 'id="req-submit-text"' in body and 'setText("req-submit-text", "픽 요청하기 · "' in body)
    check("최종 확인창 제목 = 잠깐! 물건값은 미리 정산하셨나요?",
          "잠깐! 물건값은 미리 정산하셨나요?" in body)
    check("최종 확인창 본문 = 픽러너 미관여 · 현장 착불/입금 대기 금지 고지",
          "픽러너는 물건 배달만 수행하며, 물건값 수금·입금 확인·거래 대금 분쟁에는 일절 관여하지 않습니다."
          " 현장 착불이나 입금 대기를 요구하지 않으시겠습니까?" in body)
    check("최종 확인창 두 버튼 = [아니요] · [예, 픽 요청하기]",
          "onclick=\"cancelConfirmRequest()\">아니요<" in body
          and "onclick=\"confirmRequest()\">예, 픽 요청하기<" in body)
    check("아니요 = 등록 없이 닫기(서버 등록 함수 미호출)",
          "function cancelConfirmRequest() {" in body
          and "function cancelConfirmRequest() {\n    closeModal(\"confirm-modal\");\n    showToast(" in body
          and body.split("function cancelConfirmRequest() {")[1].split("}")[0].count("postRequest") == 0)
    check("예, 픽 요청하기 = 등록 실행 + 완료 토스트",
          "function confirmRequest() {" in body
          and "await postRequest();" in body.split("function confirmRequest() {")[1].split("}")[0]
          and "픽 요청이 완료됐어요! 지금 뜬 픽에 올라갔습니다." in body)
    check("고액(3만원 이상) 확인은 같은 창에 통합(이중 팝업 없음)",
          'id="confirm-high-note"' in body and "selectedPrice >= 30000" in body
          and body.count('class="modal-backdrop hidden"') >= 4
          and "confirmHighValue" not in body)
    check("화면·약관 호칭 통일: 픽 요청자 (의뢰인 0건)",
          "픽 요청자" in body and "의뢰인" not in body,
          str([l.strip()[:40] for l in body.splitlines() if "의뢰인" in l][:3]))
    # ── v4.5.5 픽존 지도 밝은 시그니처 핀 ──
    check("지도 가격 핀 = 흰 카드 + 네이비 글씨 + 앰버 테두리",
          ".map-pin .cap {" in body and "background: #FFFFFF;" in body
          and "border: 1.5px solid #FEBC0B;" in body and "color: #032456;" in body)
    pin_css = body.split(".map-pin .cap {", 1)[1].split(".safe-spot", 1)[0]
    check("지도 가격 핀 옛 검정 알약 제거",
          "linear-gradient" not in pin_css and "#FCD34D" not in pin_css
          and "background: #14191F; border-color: #14191F" not in body)
    check("지도 탭 인기 필터 = 밝은 화이트 + 앰버 테두리",
          ".map-chip.active {\n    background: #FFFFFF;\n    border: 1.5px solid #FEBC0B;" in body)
    check("지도 실시간 배지 = 흰 알약 + 네이비 글씨",
          ".map-tag {\n    display: inline-flex;" in body
          and ".map-tag b { font-weight: 800; color: #032456; }" in body)
    check("지도 핀 포인트 컬러(에메랄드·코랄) + 선택 앰버",
          ".map-pin.acc-emerald .cap { border-color: #10B981; }" in body
          and ".map-pin.acc-coral .cap { border-color: #F97316; }" in body
          and ".map-pin.sel .cap {\n    background: #FEBC0B;" in body)
    check("대기·매칭 직후 취소 안전장치(무료 취소 버튼·출발 후 제한 안내)",
          "올린 픽 취소 (매칭 전 무료)" in body and "매칭 취소 (무료)" in body
          and "출발 후에는 픽러너 보호를 위해 취소가 제한돼요" in body)
    check("금액 상한 안내(5,000 ~ 500,000원)",
          "5,000원 ~ 500,000원" in body and 'maxlength="7"' in body)
    check("마이 픽런 이번 달 활동 요약 안내", "이번 달 픽러너 활동 요약" in body)
    check("이모지는 시그니처 배지(⚡·🕒)만 — 장식용 이모지 0개",
          set(ch for ch in body if ord(ch) > 0x1F000) <= {"\U0001F552"},
          str(sorted(set(ch for ch in body if ord(ch) > 0x1F000))))
    check("pickgo_uid 쿠키 발급", "pickgo_uid" in r.headers.get("Set-Cookie", ""), r.headers.get("Set-Cookie", "")[:60])

    r = c.get("/api/load")
    data = r.get_json() or {}
    check("GET /api/load → 200", r.status_code == 200, f"{r.status_code}")
    check("시드 픽 14건", len(data.get("calls", [])) == 14, f"{len(data.get('calls', []))}건")
    recent = data.get("recent_done") or []
    check("방금 완료된 픽 데이터(최근 1건·경과 분)",
          len(recent) >= 1 and recent[0].get("minutes_ago") is not None
          and bool(recent[0].get("item")), str(recent[:1]))
    calls_seed = data.get("calls", [])
    check("시드 픽에 처방약·의약품 예시 없음",
          not any("처방" in str(x.get("item", "")) or "약국" in str(x.get("item", "")) for x in calls_seed))
    check("시드 픽: 현실 수요 예시(빵집 포장·중고 직거래·이불·등기·차키)",
          all(any(k in str(x.get("item", "")) for x in calls_seed)
              for k in ("케이크", "중고", "이불", "등기", "차키")))
    check("시드 데이터 전체에 타사 상호 0건",
          not brand_hits(json.dumps(data, ensure_ascii=False)),
          str(brand_hits(json.dumps(data, ensure_ascii=False))))
    check("시드 버전 4511(이미 만들어진 DB도 새 문구로 갱신)",
          pickrun.SEED_VERSION == "4511", pickrun.SEED_VERSION)
    check("v4.5.9 시드에 가까픽·2명 필요·종일픽 예시 포함",
          any(x.get("close_pick") for x in calls_seed)
          and any(int(x.get("people_needed") or 1) >= 2 for x in calls_seed)
          and any(x.get("speed") == "daylong" and x.get("deadline") for x in calls_seed),
          str([(x.get("id"), x.get("close_pick"), x.get("people_needed"), x.get("speed")) for x in calls_seed]))
    check("시드 픽: 배달앱과 겹치는 커피·편의점 예시 없음",
          not any(k in str(x.get("item", "")) for x in calls_seed
                  for k in ("커피", "아메리카노", "편의점")))
    check("시드 픽: 카드용 구조 필드(category·pack·weight)",
          all(x.get("category") and "pack" in x and "weight" in x for x in calls_seed),
          str([(x.get("category"), x.get("pack")) for x in calls_seed]))
    photos = {x.get("id"): x.get("photo") for x in calls_seed}
    check("시드 픽 3건 실물 사진 매핑",
          photos.get("call_seed_1") == "item_appliance.jpg"
          and photos.get("call_seed_2") == "item_cake.jpg"
          and photos.get("call_seed_3") == "item_chair.jpg", str(photos))
    check("시드 픽: 경로 우회 시간(+N분) 표기 유지",
          all("+" in str(x.get("eta", "")) for x in calls_seed))
    seed_paths = " ".join(str(x.get("from_loc", "")) + " " + str(x.get("to_loc", "")) for x in calls_seed)
    check("시드 픽: 검단(마전·당하·원당·불로) + 김포(구래·운양·풍무·사우) 고루 배치",
          all(k in seed_paths for k in ("마전", "당하", "원당", "불로", "구래", "운양", "풍무", "사우")),
          seed_paths[:120])
    check("시드 픽: 법적 위험 품목(주류·담배·현금·처방) 없음",
          not any(k in str(x.get("item", "")) for x in calls_seed
                  for k in ("주류", "담배", "현금", "처방", "약국", "성인")))
    check("시드 픽: 단골가게 고정 픽 5건(빵집·반찬·세탁·케이크·떡)",
          sum(1 for x in calls_seed if x.get("regular")) == 5
          and all(x.get("shop") for x in calls_seed if x.get("regular")),
          str([(x.get("shop"), x.get("item")) for x in calls_seed if x.get("regular")]))
    prices = sorted(int(x.get("price", 0)) for x in calls_seed)
    check("시드 픽 단가 스펙트럼(5,000~25,000원 · 중거리·원거리 포함)",
          prices[0] == 5000 and max(prices) == 25000
          and any(9000 <= p <= 12000 for p in prices)
          and sum(1 for p in prices if p >= 15000) >= 3, str(prices))
    check("시드 픽: 기본 루트(구래역→마전역) 위 픽 5건",
          sum(1 for x in calls_seed if ("구래" in str(x.get("from_loc")) + str(x.get("to_loc"))
                                        or "마전" in str(x.get("from_loc")) + str(x.get("to_loc")))) == 5,
          str([x.get("id") for x in calls_seed
               if "구래" in str(x.get("from_loc")) + str(x.get("to_loc"))
               or "마전" in str(x.get("from_loc")) + str(x.get("to_loc"))]))

    r = c.get("/api/me")
    me = r.get_json() or {}
    check("GET /api/me → 200 + 사용자 쿠키 연동", r.status_code == 200 and str(me.get("uid", "")).startswith("u_"),
          str(me.get("uid")))

    r = c.get("/api/mypickgo")
    hub = r.get_json() or {}
    check("GET /api/mypickgo → 200", r.status_code == 200 and hub.get("ok") is True, f"{r.status_code}")
    check("마이 픽런 수익·스탬프·활동 데이터",
          bool(hub.get("earnings", {}).get("balance") is not None)
          and hub.get("stamp", {}).get("goal") == 5
          and len(hub.get("picks", [])) >= 20
          and len(hub.get("posted", [])) >= 3
          and len(hub.get("talk", [])) >= 3
          and len(hub.get("ledger", {}).get("rows", [])) >= 1,
          f"수익 {hub.get('earnings')} · 픽 {len(hub.get('picks', []))}건 · 톡 {len(hub.get('talk', []))}개")
    check("마이 픽런: 샘플 기록 구분(demo 플래그·안내문)",
          hub.get("demo") is True and bool(hub.get("demo_note"))
          and bool(hub.get("picks")) and hub["picks"][0].get("demo") is True,
          str(hub.get("demo_note")))
    check("샘플 활동에도 처방약·영양제 기록 없음",
          not any("처방" in p.get("item", "") or "영양제" in p.get("item", "")
                  for p in hub.get("picks", []) + hub.get("posted", [])))
    check("마이 픽런 데모 데이터에 타사 상호 0건",
          not brand_hits(json.dumps(hub, ensure_ascii=False)),
          str(brand_hits(json.dumps(hub, ensure_ascii=False))))
    check("수익 가계부 합계 = 일자별 합계",
          hub.get("ledger", {}).get("total", {}).get("net")
          == sum(r["net"] for r in hub.get("ledger", {}).get("rows", [])),
          str(hub.get("ledger", {}).get("total")))

    r = c.get("/api/integrations")
    integ = r.get_json() or {}
    items = integ.get("items") or {}
    check("연동 준비 API: PG·지도·PASS·050 4종(키 없으면 미연동)",
          r.status_code == 200 and set(items) == {"portone", "kakao_map", "pass_auth", "safe_number"}
          and all(v.get("configured") is False for v in items.values()), str(items))
    check("앱 버전 4.5.13", (c.get("/healthz").get_json() or {}).get("version") == "4.5.13",
          str((c.get("/healthz").get_json() or {}).get("version")))

    r = c.get("/api/calls/demo_talk_1/chat")
    demo_msgs = (r.get_json() or {}).get("messages", [])
    check("픽런 톡 데모 대화 시드", r.status_code == 200 and len(demo_msgs) >= 3, f"{len(demo_msgs)}개")

    TINY_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "테스트 물건", "category": "bakery",
                                   "pack": "가방 필요", "weight": "한 손(1kg↓)",
                                   "price": 5000, "prepaid_ok": True,
                                   "contact": "김철수 010-0000-0000", "photo": TINY_PNG})
    created = r.get_json() or {}
    check("POST /api/calls → 200", r.status_code == 200 and created.get("ok") is True, f"{r.status_code}")
    new_id = created.get("id")
    check("픽 15건으로 증가", len(created.get("calls", [])) == 15, f"{len(created.get('calls', []))}건")
    mine = next((x for x in created.get("calls", []) if x.get("id") == new_id), {})
    check("내가 올린 픽: 구조 필드 저장(카테고리·포장·무게)",
          mine.get("category") == "bakery" and mine.get("pack") == "가방 필요"
          and mine.get("weight") == "한 손(1kg↓)" and mine.get("item") == "테스트 물건",
          str({k: mine.get(k) for k in ("item", "category", "pack", "weight")}))
    check("올린 픽: 물건 사진 저장(static/uploads) + 카드 썸네일 경로",
          str(mine.get("photo", "")).startswith("uploads/"), str(mine.get("photo")))
    if str(mine.get("photo", "")).startswith("uploads/"):
        rp = c.get("/static/" + mine["photo"])
        check("올린 픽 사진 GET /static/uploads → 200", rp.status_code == 200
              and rp.headers.get("Content-Type", "").startswith("image/"), f"{rp.status_code}")
    check("v4.5.7 올린 픽: 받는 분 연락처를 보내도 저장·표시하지 않음",
          "contact" not in mine and "contact_masked" not in mine,
          str({k: mine.get(k) for k in ("contact", "contact_masked")}))
    other = c.get("/api/load", headers={"X-User": "u_other_guest"}).get_json() or {}
    other_mine = next((x for x in other.get("calls", []) if x.get("id") == new_id), {})
    check("공개 목록(다른 사용자)에 연락처·마스킹 필드 없음",
          "contact" not in other_mine and "contact_masked" not in other_mine,
          str((other_mine.get("contact"), other_mine.get("contact_masked"))))

    # ── v4.5.8 최소 금액 가드 · 물건값 수금 차단 ─────────────────
    base_call = {"from_loc": "김포 구래역", "to_loc": "인천 마전역", "prepaid_ok": True,
                 "category": "box", "weight": "직접 입력 7kg", "pack": "가방 필요"}
    r = c.post("/api/calls", json=dict(base_call, item="겨울 이불 7kg", weight_kg=7, price=5000))
    j = r.get_json() or {}
    check("v4.5.8 5kg 초과 5,000원 → 400 · 최소 8,000원 안내",
          r.status_code == 400 and j.get("min_fee") == 8000, f"{r.status_code} {j.get('min_fee')}")
    r = c.post("/api/calls", json=dict(base_call, item="TV 55인치", weight_kg=12,
                                       large_item=True, price=12000))
    check("v4.5.8 대형(TV·가전) 12,000원 → 400 · 최소 20,000원",
          r.status_code == 400 and (r.get_json() or {}).get("min_fee") == 20000,
          f"{r.status_code} {(r.get_json() or {}).get('min_fee')}")
    r = c.post("/api/calls", json=dict(base_call, item="TV 55인치 · 2인 운반", weight_kg=12,
                                       large_item=True, two_person=True, price=20000))
    big = r.get_json() or {}
    big_id = big.get("id")
    check("v4.5.8 대형·2인 운반 20,000원은 등록",
          r.status_code == 200 and big.get("ok") is True, f"{r.status_code} {big.get('error')}")
    big_row = next((x for x in big.get("calls", []) if x.get("id") == big_id), {})
    check("v4.5.8 올린 픽에 무게(kg)·대형·2인 저장",
          float(big_row.get("weight_kg") or 0) == 12 and big_row.get("large_item") == 1
          and big_row.get("two_person") == 1,
          str({k: big_row.get(k) for k in ("weight_kg", "large_item", "two_person")}))

    # ── v4.5.9 필요 인원 · 가까픽 · 종일픽 ─────────────────────
    check("v4.5.9 최소 금액: 2명 20,000 · 3명 30,000 · 4명 40,000",
          pickrun.min_fee_for(people_needed=2) == 20000
          and pickrun.min_fee_for(people_needed=3) == 30000
          and pickrun.min_fee_for(people_needed=4) == 40000,
          str([pickrun.min_fee_for(people_needed=n) for n in (1, 2, 3, 4)]))
    check("v4.5.9 추천 심부름비가 인원에 맞춰 상향",
          pickrun.recommended_fee_for(people_needed=2) >= 20000
          and pickrun.recommended_fee_for(people_needed=3) > pickrun.recommended_fee_for(people_needed=2))
    r = c.post("/api/calls", json=dict(base_call, item="2명 이사 박스", weight_kg=4,
                                       people_needed=2, price=15000))
    j = r.get_json() or {}
    check("v4.5.9 2명 필요 15,000원 → 400 · 최소 20,000원",
          r.status_code == 400 and j.get("min_fee") == 20000, f"{r.status_code} {j.get('min_fee')}")
    r = c.post("/api/calls", json=dict(base_call, item="3명 이불·박스 운반", weight_kg=4,
                                       people_needed=3, price=30000, near_m=320,
                                       speed="daylong", deadline="오늘 19:00까지",
                                       living_type="세탁픽"))
    j = r.get_json() or {}
    row = next((x for x in j.get("calls", []) if x.get("id") == j.get("id")), {})
    check("v4.5.9 3명·가까픽·종일픽·생활픽 등록 저장",
          r.status_code == 200 and row.get("people_needed") == 3 and row.get("close_pick") == 1
          and row.get("near_m") == 320 and row.get("speed") == "daylong"
          and row.get("deadline") == "오늘 19:00까지" and row.get("living_type") == "세탁픽"
          and row.get("urgent") == 0,
          f"{r.status_code} {str({k: row.get(k) for k in ('people_needed','close_pick','near_m','speed','deadline','living_type','urgent')})}")
    r = c.post("/api/calls", json=dict(base_call, item="먼 곳 긴급 서류", price=9000,
                                       near_m=800, speed="urgent"))
    j = r.get_json() or {}
    row = next((x for x in j.get("calls", []) if x.get("id") == j.get("id")), {})
    check("v4.5.9 500m 초과는 가까픽 아님 · 긴급은 urgent=1(+1,000원)",
          r.status_code == 200 and row.get("close_pick") == 0 and row.get("near_m") == 800
          and row.get("urgent") == 1 and row.get("boost_fee") == 1000 and row.get("deadline") == "",
          f"{r.status_code} {str({k: row.get(k) for k in ('close_pick','near_m','urgent','boost_fee','deadline')})}")

    # ── v4.5.11 틈새픽 4종 · 차량 수평 운반 · 19시 도어픽 · AI 가능픽 ────
    check("v4.5.11 화면: 틈새픽 4종 칩(케이크·꽃·반찬·떡·학교 준비물·중고 직거래)",
          all(s in body for s in ("케이크·꽃", "차량 수평 운반", "반찬·떡", "학교 준비물", "중고 직거래")),
          "칩 문구")
    check("v4.5.11 화면: 생활픽 칩 10종(living-chip)", body.count('class="living-chip') >= 10,
          f"{body.count('class=\"living-chip')}개")
    check("v4.5.11 화면: 19시 도어픽 기본 안내 1줄",
          DOORPICK_NOTE in body and 'id="doorpick-note"' in body)
    check("v4.5.11 화면: 차량 수평 운반 체크 + AI 가능픽 시트",
          'id="req-level-carry"' in body and 'id="ai-modal"' in body
          and 'id="ai-answers"' in body and "AI 가능픽" in body)
    check("v4.5.11 화면: AI 가능픽 고지 1줄 고정", AI_NOTICE in body)
    check("v4.5.11 화면: AI 빠른 질문 칩 3개",
          all(q in body for q in ("혼자 들 수 있나요?", "자전거로 가능한가요?", "걸어서 가능한가요?")))
    seed_cake = next((x for x in calls_seed if x.get("id") == "call_seed_13"), {})
    check("v4.5.11 시드: 케이크 픽 = 차량 수평 운반(level_carry=1)",
          int(seed_cake.get("level_carry") or 0) == 1
          and seed_cake.get("living_type") == "케이크·꽃(차량)",
          str({k: seed_cake.get(k) for k in ("level_carry", "living_type")}))

    r = c.post("/api/calls", json=dict(base_call, item="생일 케이크 2호 픽업", price=9000,
                                       living_type="케이크·꽃(차량)"))
    j = r.get_json() or {}
    cake_row = next((x for x in j.get("calls", []) if x.get("id") == j.get("id")), {})
    check("v4.5.11 케이크·꽃(차량) 등록 → level_carry 자동 부여",
          r.status_code == 200 and int(cake_row.get("level_carry") or 0) == 1,
          f"{r.status_code} {cake_row.get('level_carry')}")
    cake_id = j.get("id")
    r2 = c.post("/api/calls", json=dict(base_call, item="중고 책상 픽업", price=9000, level_carry=True))
    j2 = r2.get_json() or {}
    lvl_row = next((x for x in j2.get("calls", []) if x.get("id") == j2.get("id")), {})
    check("v4.5.11 수평 운반 직접 체크 → level_carry=1",
          r2.status_code == 200 and int(lvl_row.get("level_carry") or 0) == 1,
          f"{r2.status_code} {lvl_row.get('level_carry')}")

    r = c.post(f"/api/calls/{cake_id}/accept", json={"transit": "walk", "eta_min": 8},
               headers={"X-User": "u_cake_picker"})
    check("v4.5.11 차량 수평 운반 픽 도보 수락 → 400 차단",
          r.status_code == 400 and (r.get_json() or {}).get("blocked") == "level_carry",
          f"{r.status_code} {(r.get_json() or {}).get('blocked')}")
    r = c.post(f"/api/calls/{cake_id}/accept", json={"transit": "bike", "eta_min": 8},
               headers={"X-User": "u_cake_picker"})
    check("v4.5.11 차량 수평 운반 픽 자전거 수락 → 400 차단", r.status_code == 400, f"{r.status_code}")
    r = c.post(f"/api/calls/{cake_id}/accept", json={"transit": "car", "eta_min": 8},
               headers={"X-User": "u_cake_picker"})
    acc = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == cake_id), {})
    check("v4.5.11 차량 수평 운반 픽은 차량 수락 가능",
          r.status_code == 200 and acc.get("transit") == "car", f"{r.status_code} {acc.get('transit')}")

    # AI 가능픽 — 크기·무게·인원·이동수단 4가지만
    r = c.post("/api/calls/call_seed_13/ai-check", json={"question": ""})
    ai = r.get_json() or {}
    keys = [a.get("key") for a in ai.get("answers", [])]
    check("v4.5.11 AI 가능픽: 4가지만 답변(크기·인원·이동수단·주의점)",
          r.status_code == 200 and ai.get("blocked") is False
          and keys == ["size", "people", "transit", "caution"], str(keys))
    check("v4.5.11 AI 가능픽: 차량 수평 운반 픽은 차량만 가능으로 안내",
          "차량만 가능" in str((ai.get("answers") or [{}])[2].get("value"))
          and "도보" in str((ai.get("answers") or [{}])[2].get("value")),
          str((ai.get("answers") or [{}])[2].get("value")))
    check("v4.5.11 AI 가능픽: 하단 고지 1줄 고정", ai.get("notice") == AI_NOTICE, str(ai.get("notice")))
    check("v4.5.11 AI 가능픽: 답변에 가격·요금·시세 필드 없음",
          all(k not in json.dumps(ai, ensure_ascii=False) for k in ("price", "요금", "시세", "추천")),
          "가격 정보 없음")

    for q in ("혼자 들 수 있나요?", "자전거로 가능한가요?", "걸어서 가능한가요?"):
        r = c.post("/api/calls/call_seed_13/ai-check", json={"question": q})
        j = r.get_json() or {}
        check(f"v4.5.11 AI 가능픽 빠른 질문: '{q}' 답변",
              r.status_code == 200 and j.get("blocked") is False and bool(j.get("reply")),
              str(j.get("reply"))[:50])

    for q in ("이거 얼마예요?", "가격 싼가요?", "물건값 얼마인가요", "진품인가요?",
              "유통기한 괜찮아요?", "추천해 주세요", "사도 될까요?", "시세 알려줘", "품질 좋아요?"):
        r = c.post("/api/calls/call_seed_13/ai-check", json={"question": q})
        j = r.get_json() or {}
        check(f"v4.5.11 AI 가능픽 가격·상품 질문 차단: '{q}'",
              r.status_code == 200 and j.get("blocked") is True and j.get("message") == AI_REFUSE
              and not j.get("answers"),
              str({k: j.get(k) for k in ("blocked", "message")})[:60])
    check("v4.5.11 AI 가능픽 차단 문구: 범위 한정 1문장",
          "가격·가치·상품 품질·추천 여부" in AI_REFUSE and "운반 가능한지만" in AI_REFUSE)
    r = c.post("/api/calls/call_nope/ai-check", json={"question": "혼자 들 수 있나요?"})
    check("v4.5.11 AI 가능픽: 없는 픽 → 404", r.status_code == 404, f"{r.status_code}")

    for label, patch in (
        ("물건 설명", {"item": "중고 이불 · 착불로 보내 주세요"}),
        ("요청사항", {"item": "중고 이불", "note": "대신 결제해 주세요"}),
        ("기타 전달 방식", {"item": "중고 이불", "mode": "기타(직접 입력) · 현금 받아 주세요"}),
    ):
        r = c.post("/api/calls", json=dict(base_call, price=9000, **patch))
        j = r.get_json() or {}
        check(f"v4.5.8 물건값 수금·대납 표현({label}) → 등록 차단",
              r.status_code == 400 and j.get("blocked") == "pay_collect",
              f"{r.status_code} {j.get('blocked')} {j.get('error', '')[:40]}")

    # ── v4.5.8 진행 중 픽 제3자 비공개 ────────────────────────
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역 정문",
                                   "item": "진행 중 비공개 확인 픽", "price": 9000,
                                   "prepaid_ok": True}, headers={"X-User": "u_priv_owner"})
    priv_id = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{priv_id}/accept",
               json={"transit": "bike", "eta_min": 11},
               headers={"X-User": "u_priv_picker"})
    priv_row = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == priv_id), {})
    check("v4.5.8 픽 출발! 시 이동수단·도착 예정 시간 저장",
          r.status_code == 200 and priv_row.get("status") == "active"
          and priv_row.get("transit") == "bike" and priv_row.get("eta_min") == 11
          and int(priv_row.get("started_at") or 0) > 0,
          str({k: priv_row.get(k) for k in ("status", "transit", "eta_min", "started_at")}))
    third = c.get("/api/load", headers={"X-User": "u_priv_third"}).get_json() or {}
    check("v4.5.8 제3자 공개 목록에 진행 중 픽 없음",
          not any(x.get("id") == priv_id for x in third.get("calls", [])))
    check("v4.5.8 공개 목록은 open 픽만",
          all(x.get("status") == "open" for x in third.get("calls", [])))
    owner_view = c.get("/api/load", headers={"X-User": "u_priv_owner"}).get_json() or {}
    owner_row = next((x for x in owner_view.get("calls", []) if x.get("id") == priv_id), {})
    check("v4.5.8 픽 요청자는 진행 중 픽·도착 예정 시간 조회 가능",
          owner_row.get("status") == "active" and owner_row.get("eta_min") == 11
          and owner_row.get("transit") == "bike", str(owner_row.get("eta_min")))
    picker_view = c.get("/api/load", headers={"X-User": "u_priv_picker"}).get_json() or {}
    check("v4.5.8 픽러너 본인은 진행 중 픽 조회 가능",
          any(x.get("id") == priv_id for x in picker_view.get("calls", [])))

    # ── v4.5.8 신뢰 배터리 40% 기준 · 4단계 색상 ───────────────
    import sqlite3

    def set_warnings(who, n):
        conn = sqlite3.connect(pickrun.DB_PATH)
        conn.execute("INSERT OR IGNORE INTO users (user_id, nickname) VALUES (?, ?)", (who, "배터리"))
        conn.execute("UPDATE users SET warning_count = ? WHERE user_id = ?", (n, who))
        conn.commit()
        conn.close()

    for n, state, pct, color in ((0, "normal", 40, "#10B981"),
                                 (3, "caution", 30, "#F97316"),
                                 (5, "warn", 26, "#EC4899"),
                                 (6, "danger", 20, "#EF4444")):
        set_warnings("u_bat", n)
        hub = c.get("/api/mypickgo", headers={"X-User": "u_bat"}).get_json() or {}
        prof = hub.get("profile") or {}
        check(f"v4.5.8 배터리 경고 {n}회 → {state} {pct}% {color}",
              prof.get("battery") == pct and prof.get("battery_state") == state
              and prof.get("battery_color") == color
              and bool(prof.get("battery_pulse")) == (n > 5),
              str({k: prof.get(k) for k in ("battery", "battery_state", "battery_color", "battery_pulse")}))
    set_warnings("u_bat_default", 0)
    prof0 = (c.get("/api/mypickgo", headers={"X-User": "u_bat_default"}).get_json() or {}).get("profile") or {}
    check("v4.5.8 처음 쓰는 픽러너 신뢰 배터리 = 40%", prof0.get("battery") == 40,
          str(prof0.get("battery")))


    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "3천원 픽", "price": 3000, "prepaid_ok": True})
    check("5,000원 미만 등록 차단(적자 방지)", r.status_code == 400, f"{r.status_code}")
    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "60만원 픽", "price": 600000, "prepaid_ok": True})
    check("500,000원 초과 등록 차단", r.status_code == 400, f"{r.status_code}")

    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "동의 없는 픽", "price": 5000})
    check("필수 동의 없이 등록하면 400", r.status_code == 400, f"{r.status_code}")

    r = c.post("/api/auth", json={"nickname": "테스트픽러너"})
    authed = r.get_json() or {}
    check("닉네임 저장은 실제 인증을 켜지 않음(데모)",
          r.status_code == 200 and (authed.get("user") or {}).get("verified") == 0
          and (authed.get("user") or {}).get("auth_method") == "demo",
          str(authed.get("user")))

    PICKER = {"X-User": "u_test_picker"}
    r = c.post(f"/api/calls/{new_id}/accept")
    check("본인 픽 자전거래 차단(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{new_id}/accept", headers=PICKER)
    check("POST accept → 200 (다른 픽러너 수락)", r.status_code == 200, f"{r.status_code}")
    picker_load = c.get("/api/load", headers=PICKER).get_json() or {}
    picker_pick = next((x for x in picker_load.get("calls", []) if x.get("id") == new_id), {})
    check("수락한 픽러너 응답에 수신자 연락처 필드 없음",
          "contact" not in picker_pick and "contact_masked" not in picker_pick,
          str((picker_pick.get("contact"), picker_pick.get("contact_masked"))))
    check("픽러너 응답 JSON 어디에도 전체 전화번호 없음",
          "010-0000-0000" not in json.dumps(picker_load, ensure_ascii=False)
          and "0000-0000" not in json.dumps(picker_load, ensure_ascii=False))

    # 오입력 안전장치 — 매칭 직후 취소 / 출발 후 취소 차단 / 대기 픽 철회
    r = c.post(f"/api/calls/{new_id}/step", json={"action": "cancel"})
    after = r.get_json() or {}
    check("매칭 직후(출발 전) 취소 → 다시 대기로 복귀",
          r.status_code == 200 and any(x["id"] == new_id and x["status"] == "open" for x in after.get("calls", [])),
          f"{r.status_code}")
    c.post(f"/api/calls/{new_id}/accept", headers=PICKER)
    c.post(f"/api/calls/{new_id}/step", json={"action": "next"}, headers=PICKER)
    r = c.post(f"/api/calls/{new_id}/step", json={"action": "cancel"})
    check("픽업 출발 이후 취소 차단(픽러너 보호)", r.status_code == 400, f"{r.status_code}")

    # ── v4.5.7 도어픽은 조용한 사진 전송 · 대면만 [도착 호출] ──
    r = c.post(f"/api/calls/{new_id}/arrival-ping", headers=PICKER)
    check("도어픽 픽에는 도착 호출 불필요(400)",
          r.status_code == 400 and "도착 호출이 필요 없어요" in (r.get_json() or {}).get("error", ""),
          f"{r.status_code} {(r.get_json() or {}).get('error')}")
    c.post(f"/api/calls/{new_id}/step", json={"action": "next"}, headers=PICKER)
    r = c.post(f"/api/calls/{new_id}/door-photo", json={"photo": TINY_PNG})
    check("문 앞 컷: 픽 요청자는 올릴 수 없음(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{new_id}/door-photo", json={"photo": TINY_PNG}, headers=PICKER)
    shot = r.get_json() or {}
    check("문 앞 컷 사진 전송 → static/uploads 저장",
          r.status_code == 200 and str(shot.get("photo_done", "")).startswith("uploads/")
          and bool(shot.get("photo_done_at")), str(shot.get("photo_done")))
    if str(shot.get("photo_done", "")).startswith("uploads/"):
        rp = c.get("/static/" + shot["photo_done"])
        check("문 앞 컷 GET /static/uploads → 200", rp.status_code == 200
              and rp.headers.get("Content-Type", "").startswith("image/"), f"{rp.status_code}")
    owner_after = c.get("/api/load").get_json() or {}
    owner_new = next((x for x in owner_after.get("calls", []) if x["id"] == new_id), {})
    check("픽 요청자 화면에 문 앞 컷 사진 전달(photo_done)",
          owner_new.get("photo_done") == shot.get("photo_done"), str(owner_new.get("photo_done")))

    FACE_PICKER = {"X-User": "u_face_picker"}
    r = c.post("/api/calls", json={"from_loc": "김포 구래역 1번 출구", "to_loc": "인천 마전역 편의점 앞",
                                   "item": "대면 전달 픽", "price": 9000, "prepaid_ok": True,
                                   "mode": "직접 대면(안전장치 적용) · 편의점 앞(CCTV) · 픽런페이"})
    face_id = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{face_id}/accept", headers=FACE_PICKER)
    check("대면 픽 수락", r.status_code == 200, f"{r.status_code}")
    r = c.post(f"/api/calls/{face_id}/arrival-ping", headers=FACE_PICKER)
    check("픽업 이동 전에는 도착 호출 불가(400)", r.status_code == 400, f"{r.status_code}")
    for _ in range(2):
        c.post(f"/api/calls/{face_id}/step", json={"action": "next"}, headers=FACE_PICKER)
    r = c.post(f"/api/calls/{face_id}/arrival-ping")
    check("픽 요청자는 도착 호출을 보낼 수 없음(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{face_id}/arrival-ping", headers=FACE_PICKER)
    pinged = r.get_json() or {}
    check("픽러너 도착 호출 기록(arrival_ping_at · 5분 대기)",
          r.status_code == 200 and pinged.get("wait_sec") == 300
          and int(pinged.get("remaining") or 0) > 0
          and bool(pinged.get("arrival_ping_at")), str({k: pinged.get(k) for k in ("wait_sec", "remaining", "arrival_ping_at")}))
    owner_load = c.get("/api/load").get_json() or {}
    owner_face = next((x for x in owner_load.get("calls", []) if x["id"] == face_id), {})
    check("요청자 화면에 도착 호출 노출(arrival_ping_at · 미확인)",
          bool(owner_face.get("arrival_ping_at")) and not owner_face.get("arrival_ack_at"),
          str((owner_face.get("arrival_ping_at"), owner_face.get("arrival_ack_at"))))
    r = c.post(f"/api/calls/{face_id}/arrival-resolve", json={"action": "doorpick_switch"}, headers=FACE_PICKER)
    check("5분 전에는 대체 전달을 고를 수 없음(409)",
          r.status_code == 409 and "5분 대기" in (r.get_json() or {}).get("error", ""),
          f"{r.status_code} {(r.get_json() or {}).get('error')}")
    r = c.post(f"/api/calls/{face_id}/arrival-ack", headers=FACE_PICKER)
    check("픽러너는 도착 호출을 확인 처리할 수 없음(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{face_id}/arrival-ack")
    acked = r.get_json() or {}
    check("픽 요청자 [확인했어요] → arrival_ack_at 기록",
          r.status_code == 200 and acked.get("already") is False and bool(acked.get("arrival_ack_at")),
          f"{r.status_code} {acked.get('arrival_ack_at')}")
    r = c.post(f"/api/calls/{face_id}/arrival-resolve", json={"action": "doorpick_switch", "simulate": True}, headers=FACE_PICKER)
    resolved = r.get_json() or {}
    resolved_call = next((x for x in resolved.get("calls", []) if x["id"] == face_id), {})
    check("5분 경과 시뮬레이션 → 도어픽 전환으로 완료",
          r.status_code == 200 and resolved.get("resolved") == "doorpick_switch"
          and resolved_call.get("status") == "done" and resolved_call.get("step") == 3
          and "도어픽 전환" in str(resolved_call.get("mode", ""))
          and resolved.get("simulated") is True,
          str((resolved.get("resolved"), resolved_call.get("status"), resolved_call.get("mode"))))

    r = c.post("/api/calls", json={"from_loc": "김포 사우동", "to_loc": "김포 구래역 로비",
                                   "item": "미응답 증빙 픽", "price": 8000, "prepaid_ok": True,
                                   "mode": "직접 대면(안전장치 적용) · 건물 로비·경비실(CCTV) · 픽런페이"})
    silent_id = (r.get_json() or {}).get("id")
    c.post(f"/api/calls/{silent_id}/accept", headers=FACE_PICKER)
    for _ in range(2):
        c.post(f"/api/calls/{silent_id}/step", json={"action": "next"}, headers=FACE_PICKER)
    c.post(f"/api/calls/{silent_id}/arrival-ping", headers=FACE_PICKER)
    r = c.post(f"/api/calls/{silent_id}/arrival-resolve", json={"action": "unanswered", "simulate": True}, headers=FACE_PICKER)
    silent = next((x for x in (r.get_json() or {}).get("calls", []) if x["id"] == silent_id), {})
    check("5분 무응답 → 미응답 증빙 완료로 정리",
          r.status_code == 200 and silent.get("status") == "done"
          and silent.get("arrival_resolved") == "unanswered",
          str((silent.get("status"), silent.get("arrival_resolved"))))
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역 1번 출구",
                                   "item": "취소 테스트 픽", "price": 25000, "prepaid_ok": True})
    cancel_id = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{cancel_id}/step", json={"action": "cancel"})
    cancelled = r.get_json() or {}
    check("매칭 전 올린 픽 즉시 취소·전액 환불",
          r.status_code == 200 and cancelled.get("refunded") is True
          and any(x["id"] == cancel_id and x["status"] == "canceled" for x in cancelled.get("calls", [])),
          f"{r.status_code}")

    # ── v4.5.0 최대 3건 코스 일괄 수락 · 순서 · 출발 후 잠금 ──
    COURSE_PICKER = {"X-User": "u_course_picker"}
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역 1번 출구",
                                   "item": "코스 테스트 본인 픽", "price": 9000,
                                   "prepaid_ok": True}, headers=COURSE_PICKER)
    own_course_id = (r.get_json() or {}).get("id")
    r = c.post("/api/course/start", json={"ids": [own_course_id]}, headers=COURSE_PICKER)
    check("코스: 본인이 올린 픽은 담기/출발 차단(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post("/api/course/start", json={"ids": [], "mode": "walk"}, headers=COURSE_PICKER)
    check("코스: 빈 코스 검증(400)", r.status_code == 400, f"{r.status_code}")

    r = c.post("/api/course/start", json={"ids": ["call_seed_1", "call_seed_2",
                                                   "call_seed_3", "call_seed_4"],
                                          "mode": "bike"}, headers=COURSE_PICKER)
    check("코스: 4건은 최대 3건 안내와 함께 거절(400)",
          r.status_code == 400 and "최대 3건까지만" in (r.get_json() or {}).get("error", ""),
          f"{r.status_code} {(r.get_json() or {}).get('error')}")

    r = c.post("/api/course/start", json={"ids": ["call_seed_1", "call_seed_2", "call_seed_3"],
                                          "mode": "bike"}, headers=COURSE_PICKER)
    course_data = r.get_json() or {}
    course_calls = course_data.get("calls", [])
    picked = [x for x in course_calls if x.get("id") in ("call_seed_1", "call_seed_2", "call_seed_3")]
    picked_sorted = sorted(picked, key=lambda x: x.get("course_pos") or 0)
    check("POST /api/course/start → 200 · 3건 일괄 수락",
          r.status_code == 200 and course_data.get("ok") is True
          and (course_data.get("course") or {}).get("count") == 3,
          f"{r.status_code} {course_data.get('course')}")
    check("코스: 담은 순서대로 1·2·3 저장 · 이동수단 저장",
          [x["id"] for x in picked_sorted] == ["call_seed_1", "call_seed_2", "call_seed_3"]
          and all(x.get("status") == "active" and x.get("step") == 0 for x in picked_sorted)
          and all(x.get("course_mode") == "bike" for x in picked_sorted)
          and len({x.get("course_id") for x in picked_sorted}) == 1,
          str([(x["id"], x.get("course_pos"), x.get("status")) for x in picked_sorted]))
    load_course = c.get("/api/load", headers=COURSE_PICKER).get_json() or {}
    check("코스: 다시 불러와도 순서·이동수단 유지",
          all(any(x["id"] == cid and x.get("course_pos") == pos and x.get("course_mode") == "bike"
                  for x in load_course.get("calls", []))
              for cid, pos in (("call_seed_1", 1), ("call_seed_2", 2), ("call_seed_3", 3))))

    r = c.post("/api/course/start", json={"ids": ["call_seed_4"]}, headers=COURSE_PICKER)
    check("코스: 출발 후 새 코스 시작 차단(409)",
          r.status_code == 409 and "진행 중인 코스를 마친 뒤 새로 담을 수 있어요" in (r.get_json() or {}).get("error", ""),
          f"{r.status_code} {(r.get_json() or {}).get('error')}")
    r = c.post("/api/calls/call_seed_4/accept", headers=COURSE_PICKER)
    check("코스: 진행 중 단건 잡기도 같은 잠금 안내(409)",
          r.status_code == 409 and "진행 중인 코스" in (r.get_json() or {}).get("error", ""),
          f"{r.status_code}")

    # 첫 번째 코스 취소 → 순서 필드 정리, 나머지 2건은 코스로 계속 진행
    r = c.post("/api/calls/call_seed_1/step", json={"action": "cancel"}, headers=COURSE_PICKER)
    after_cancel = r.get_json() or {}
    canceled_seed = next((x for x in after_cancel.get("calls", []) if x["id"] == "call_seed_1"), {})
    check("코스: 출발 전 1번 취소 → 대기 복귀·코스에서 제외",
          r.status_code == 200 and canceled_seed.get("status") == "open"
          and not canceled_seed.get("course_id") and not canceled_seed.get("course_pos"),
          str((canceled_seed.get("status"), canceled_seed.get("course_id"))))
    for cid in ("call_seed_2", "call_seed_3"):
        for _ in range(3):
            c.post(f"/api/calls/{cid}/step", json={"action": "next"}, headers=COURSE_PICKER)
    r = c.post("/api/course/start", json={"ids": ["call_seed_4", "call_seed_5"],
                                          "mode": "car"}, headers=COURSE_PICKER)
    check("코스: 모두 완료하면 새 코스 시작 가능(잠금 해제)", r.status_code == 200,
          f"{r.status_code} {(r.get_json() or {}).get('error')}")

    # ── v4.5.4 시그니처 수령 확인 [픽 받았어요] ──
    RECEIPT_PICKER = {"X-User": "u_receipt_picker"}
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역 1번 출구",
                                   "item": "수령 확인 픽", "price": 9000, "prepaid_ok": True})
    receipt_id = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{receipt_id}/confirm-receipt")
    check("수령 확인: 도어픽 2컷 완료 전에는 누를 수 없음(400)", r.status_code == 400, f"{r.status_code}")
    r = c.post(f"/api/calls/{receipt_id}/accept", headers=RECEIPT_PICKER)
    check("수령 확인: 픽러너 수락", r.status_code == 200, f"{r.status_code}")
    r = c.post(f"/api/calls/{receipt_id}/confirm-receipt", headers=RECEIPT_PICKER)
    check("수령 확인: 물건 받는 요청자만 누를 수 있음(403)", r.status_code == 403, f"{r.status_code}")
    for _ in range(3):
        c.post(f"/api/calls/{receipt_id}/step", json={"action": "next"}, headers=RECEIPT_PICKER)
    before = next((x for x in (c.get("/api/load").get_json() or {}).get("calls", [])
                   if x["id"] == receipt_id), {})
    check("도어픽 2컷 완료 → 수령 확인 대기(미확정)",
          before.get("status") == "done" and not before.get("receipt_confirmed")
          and bool(before.get("done_at")), str((before.get("status"), before.get("receipt_confirmed"))))
    hub_wait = c.get("/api/mypickgo").get_json() or {}
    posted_wait = next((p for p in hub_wait.get("posted", []) if p.get("call_id") == receipt_id), {})
    check("내가 올린 픽: 버튼 노출 상태(수령 확인 대기)",
          posted_wait.get("status") == "수령 확인 대기" and posted_wait.get("receipt_ready") is True,
          str(posted_wait.get("status")))
    r = c.post(f"/api/calls/{receipt_id}/confirm-receipt")
    data = r.get_json() or {}
    check("POST confirm-receipt → 2시간 대기 없이 즉시 정산 확정",
          r.status_code == 200 and data.get("receipt_confirmed") == 1
          and data.get("already") is False and data.get("settled") == "수령 확인 완료 · 정산 확정",
          f"{r.status_code} {data.get('settled')}")
    confirmed = next((x for x in data.get("calls", []) if x["id"] == receipt_id), {})
    check("수령 확인 시각 기록", bool(confirmed.get("receipt_confirmed")) and bool(confirmed.get("receipt_at")),
          str(confirmed.get("receipt_at")))
    r = c.post(f"/api/calls/{receipt_id}/confirm-receipt")
    check("수령 확인 두 번 눌러도 한 번만 확정(already)", (r.get_json() or {}).get("already") is True)
    hub_done = c.get("/api/mypickgo").get_json() or {}
    posted_done = next((p for p in hub_done.get("posted", []) if p.get("call_id") == receipt_id), {})
    check("내가 올린 픽: 정산 확정 표시",
          posted_done.get("status") == "정산 확정" and posted_done.get("receipt_confirmed") == 1,
          str(posted_done.get("status")))
    check("수령 확인 자동 확정 기준 = 2시간(7,200초)", pickrun.RECEIPT_AUTO_CONFIRM_SEC == 7200,
          str(pickrun.RECEIPT_AUTO_CONFIRM_SEC))

    r = c.post(f"/api/calls/{new_id}/chat", json={"message": "010-1234-5678 계좌 110-123-456789"})
    chat = r.get_json() or {}
    msg = (chat.get("messages") or [{}])[-1].get("message", "")
    check("채팅 연락처·계좌 자동 마스킹", chat.get("masked") is True and "010-1234-5678" not in msg, msg)

    r = c.get("/terms")
    terms = r.get_data(as_text=True)
    check("GET /terms → 200", r.status_code == 200, f"{r.status_code}")
    check("약관 3장 구성", all(k in terms for k in ("제1장 이용약관", "제2장 개인정보처리방침", "제3장 운영정책")))
    check("약관 핵심 조항(5,000원·500원·15%·24시간)",
          all(k in terms for k in ("5,000원", "500원", "15%", "24시간")))
    check("위치기반 서비스 이용약관 보강(오차 면책·제3자 제공 금지·분쟁조정)",
          all(k in terms for k in ("위치기반 서비스 이용약관", "오차", "제3자", "위치정보 분쟁조정위원회", "위치정보 관리책임자")))
    check("리뷰 및 신뢰 배터리 운영정책(1건 1리뷰·자동 차단·30일 임시중단)",
          all(k in terms for k in ("리뷰 및 신뢰 배터리", "1건", "자동", "30일", "임시 게시중단")))
    check("청소년 보호·부정가입·크롤링·생성형 AI·구제기관 보강(v1.2)",
          all(k in terms for k in ("만 14세 미만", "청소년 유해물", "청소년 보호 담당자",
                                   "크롤링", "재가입", "생성형 AI", "118", "1833-6972")))
    check("약관에 타사 상호 0건(당근·다이소·쿠팡·배민·스타벅스·닌텐도)",
          not brand_hits(terms), str(brand_hits(terms)))
    check("약관 기준 버전 v4.5.11", "v4.5.11 기준" in terms and "문서 버전 v1.10" in terms)
    check("약관 호칭 통일: 픽 요청자 (의뢰인 0건)", "픽 요청자" in terms and "의뢰인" not in terms)
    check("분쟁·자동화 운영정책 제4장 신설(5개 조항)",
          all(k in terms for k in ("제4장 분쟁·자동화 운영정책", "중개 플랫폼의 지위와 책임의 한계",
                                   "전달할 수 있는 물품·금지 물품·고가품 제한",
                                   "자동 취소·노쇼·실수 취소 규칙",
                                   "도어픽 2컷 증빙과 2시간 자동 정산 확정",
                                   "분쟁 접수와 증거 패키지 자동 판정")))
    check("자동화 기준: 2시간 자동 확정·15분 미출발 자동 취소·30만 원 배상 상한·허위 신고 제재",
          all(k in terms for k in ("2시간", "15분", "30만 원", "신뢰 배터리 10점", "증거 패키지")))
    check("금지 물품에 처방약·화기류 명시",
          "처방전이 필요한 전문의약품" in terms and "화기류" in terms)
    check("월정액 픽 상품 조항(월 9,900원·30일·자동 갱신·해지·7일 전액 환불·일할 계산)",
          all(k in terms for k in ("월정액 픽", "9,900원", "30일", "자동 결제", "해지",
                                   "7일 이내", "일할 계산")))
    check("약관 문서 버전 v1.10 반영", "문서 버전 v1.10" in terms and "v1.10 (2026-12-08)" in terms)
    check("v4.5.7 받는 분 실명·연락처 별도 수집 안 함 명시(제2장·제7조·제13조)",
          all(k in terms for k in ("받는 분의 실명과 개인 연락처를 별도로 수집하지 않습니다",
                                   "받는 분의 실명·휴대폰 번호를 입력받지 않으며",
                                   "받는 분의 실명·개인 연락처를 별도로 입력받지 않습니다")))
    check("v4.5.7 도어픽 조용한 사진 전송·대면 도착 호출 약관 반영",
          all(k in terms for k in ("도어픽의 조용한 사진 전송", "벨소리·호출 없이 즉시",
                                   "[도착 호출]", "반복 알림음", "5분 대기", "도어픽·경비실 전환",
                                   "미응답 증빙")))
    check("코스 운영 기준(최대 3건·순서·출발 후 추가 금지) 약관 명시",
          all(k in terms for k in ("코스(최대 3건 묶음 픽)", "도보·자전거·차량",
                                   "출발 후에는 안전과 정시 도착을 위해", "최대 3건까지")))
    check("약관 제17조 물품 대금 미관여·현장 대리 수금 금지 신설",
          all(k in terms for k in ("제17조 (물품 대금 미관여 및 현장 대리 수금 금지)",
                                   "픽러너는 운송 심부름만 수행합니다",
                                   "현장 착불·입금 확인 대기 금지",
                                   "현장 대리 수금", "정상 수수료를 정산",
                                   "이동 제한·책임 추궁 금지", "사전 정산 원칙")))
    check("약관 제17조 뒤 조항 번호 정리(지식재산권=제18조·문의=제21조)",
          "제18조 (지식재산권)" in terms and "제17조 (지식재산권)" not in terms
          and "제21조 (문의)" in terms)
    check("약관 수령 확인: [픽 받았어요] 즉시 확정 + 2시간 자동 확정",
          "[픽 받았어요]" in terms and "즉시 정산이 확정" in terms and "2시간" in terms)

    # ── v4.5.6 방어·보호 조항 8종 (약관 본문) ──
    check("v4.5.6 ① 파손·분실 배상 주체 = 픽러너 본인(회사 직접 배상 아님)",
          all(k in terms for k in ("직접 배상 의무자가 아니며 자기 자금으로 배상하지 않습니다",
                                   "픽러너 본인",
                                   "정산 보류·증거 패키지 제공·분쟁 중재",
                                   "권장 상한 1건당 30만 원")))
    check("v4.5.6 ② 결제대금 = PG사 결제대금예치(에스크로) 위탁",
          all(k in terms for k in ("전자지급결제대행사(PG사)의 결제대금예치(에스크로)",
                                   "전자금융업자로서 예치금을 직접 보유하지 않으며",
                                   "PG사에 정산을 지시")))
    check("v4.5.6 ③ 회사 비용 부담 제한(수익 세금만·실수 취소 보상 월 2회 한정)",
          all(k in terms for k in ("중개수수료 및 안심이용료 수익에 해당하는 세금에 한해 부담",
                                   "거래 전체 금액에 대한 세금을 대신 부담하지 않습니다",
                                   "PG 수수료 정책은 변경 시 7일 전 공지합니다",
                                   "월 2회 한정 안심이용료(500원) 면제권 또는 우선배차 혜택",
                                   "취소 수수료를 부과하거나 이용을 제한")))
    check("v4.5.6 ④ 반송 시 왕복 반송 비용 = 픽 요청자 부담",
          all(k in terms for k in ("왕복 반송 비용(추가 심부름비)은 픽 요청자 부담입니다",
                                   "결제금에서 공제하거나 픽 요청자에게 추가 청구")))
    check("v4.5.6 ⑤ 교통사고·제3자 손해·법령 위반 책임 = 픽러너 본인",
          all(k in terms for k in ("교통사고, 제3자에 대한 인적·물적 손해",
                                   "「도로교통법」 등 관계 법령 위반에 대한 모든 민·형사상 책임",
                                   "회사는 이에 대해 책임을 지지 않습니다")))
    check("v4.5.6 ⑥ 밀봉·포장 내부 미확인 + 임의 개봉 절대 금지",
          all(k in terms for k in ("내부를 개봉하여 내용물의 진위·수량·작동 상태·내부 파손 여부를 확인할 의무와 권한이 없으며",
                                   "외관상 이상 유무만을 기준으로",
                                   "임의로 절대 개봉하거나 훼손할 수 없으며",
                                   "무단 개봉이 확인되면 제15조(이용 제한·블랙리스트)의 제재와 손해배상 책임을 집니다")))
    check("v4.5.6 ⑦ 근거 없는 일방 보류·제재 금지 + 사유 공개·소명 보장",
          all(k in terms for k in ("근거 기록 없이 일방적으로 정산을 보류하거나 계정을 정지하지 않으며",
                                   "구체적 사유와 근거 자료를 앱 내 채팅으로 즉시 공개",
                                   "이의 제기(7일 이내) 및 소명 절차를 보장")))
    check("v4.5.6 ⑧ 수수료·안심이용료 변경 30일 전 공지 + 소급 적용 금지",
          all(k in terms for k in ("최소 30일 전에 앱 공지로 알리며",
                                   "변경된 요금을 소급 적용하지 않습니다")))
    check("v4.5.6 첫 화면 컴팩트 개편(경로 카드 축소·내 코스 0건 숨김)",
          "v4.5.6 첫 화면 컴팩트" in body
          and 'class="course-panel hidden"' in body
          and all(f'data-mode="{m}"' in body for m in ("walk", "bike", "car")))
    # ── v4.5.7 대면 도착 호출 · 도어픽 조용한 전송 ──
    check("v4.5.7 픽러너 [도착 호출] 카드·API 연결",
          "function arrivalPickerPanelHtml" in body and "function sendArrivalPing" in body
          and "arrival-ping" in body and 'id="arrival-call-btn"' in body
          and "상대가 안 나오나요?" in body)
    check("v4.5.7 요청자 반복 벨소리 배너(확인·소리 끄기·5분 카운트다운)",
          'id="arrival-banner"' in body and 'id="arrival-time"' in body
          and "확인했어요" in body and "소리 끄기" in body
          and "function arrivalDing" in body and "AudioContext" in body
          and "function ackArrivalCall" in body and "arrival-ack" in body)
    check("v4.5.7 5분 뒤 대체 전달 선택(도어픽·경비실 전환 / 미응답 증빙)",
          "도어픽·경비실로 전환" in body and "미응답 증빙 완료" in body
          and "function resolveArrival" in body and "arrival-resolve" in body
          and "5분 경과 시뮬레이션" in body and "ARRIVAL_WAIT_SEC = 300" in body)
    check("v4.5.7 도어픽은 벨소리 없이 문 앞 컷 사진 도착 알림",
          "문 앞 컷 사진이 도착했어요" in body and "벨소리·호출 없이 조용히 전달됐어요" in body
          and "function getIncomingArrivalCall" in body)
    check("v4.5.7 도어픽 문 앞 컷 사진 올려 전송",
          "function doorCutHtml" in body and "function pickDoorPhoto" in body
          and "function sendDoorPhotoAndComplete" in body and "door-photo" in body
          and "문 앞 컷 사진 올리기" in body and "벨소리 없이 조용히 전달돼요" in body)
    check("v4.5.7 대면 픽 단계·완료 문구 분리",
          "PICK_STEPS_FACE" in body and "대면 전달 완료 처리" in body
          and "function isFaceMode" in body)
    check("v4.5.6 약관 요약 모달 문서 v1.10 · 밀봉·도착 호출 항목",
          "문서 v1.10" in body and "밀봉·포장 물품은 열지 않습니다" in body
          and "받는 분 실명·연락처는 받지 않습니다" in body
          and "도어픽은 조용히, 대면은 도착 호출" in body)
    # ── v4.5.8 전체 개선 총집합 ─────────────────────────────
    check("v4.5.8 ① 주소 후보 사전 + 클릭 확정 + 상세 주소",
          "ADDR_DB" in body and "function confirmAddr" in body and "function onAddrInput" in body
          and 'id="req-from-sugg"' in body and 'id="req-to-sugg"' in body
          and 'id="req-from-detail"' in body and 'id="req-to-detail"' in body
          and 'id="route-in-from-sugg"' in body
          and all(k in body for k in ("김포 구래역 2번 출구", "이마트24 마전역점", "사우동 아이파크 102동")))
    check("v4.5.8 ① 자주 가는 곳 = 내 저장 장소 + 최근 사용 주소(예시 칩 제거)",
          'id="qf-chips"' in body and 'id="qf-recent"' in body
          and "내 저장 장소" in body and "최근 사용한 주소" in body
          and "function fillSavedPlace" in body and "pickgo_places_v2" in body
          and "PLACES_DEFAULT" not in body)
    check("v4.5.8 ② 무게 필수 · 직접 입력(kg) · 대형/2인 옵션",
          'id="req-weight-kg"' in body and "직접 입력 ( ___ kg )" in body
          and "대형 (TV·가전 등)" in body and "2인 운반 필요" in body
          and "무게 · 크기" in body and "weight-err" in body
          and "function onWeightKgInput" in body and 'id="weight-kg-row"' in body)
    check("v4.5.8 ② 최소 금액 가드 + 추천 심부름비 1줄",
          "function minFeeJs" in body and "function recoFeeJs" in body
          and 'id="fee-guard"' in body and 'id="fee-guard-text"' in body
          and 'id="reco-fee-amt"' in body and "function applyRecoFee" in body
          and "5kg 초과" in body and "20,000원" in body)
    check("v4.5.8 ② 모든 선택란 기타(직접 입력) + CCTV 정확한 지점명 안내",
          "기타 (직접 입력)" in body and "function applyTemplate" in body and 'id="item-etc"' in body
          and 'id="req-pack-etc"' in body and 'id="req-mode-etc"' in body
          and "CCTV가 확보된 정확한 지점명" in body
          and all(k in body for k in ("이마트24 마전역점", "세븐일레븐 구래중심점", "1층 경비실")))
    check("v4.5.8 ③ 물건값·선입금 미관여 고정 고지(픽 올리기 최상단)",
          "픽런은 물건값·선입금 거래에 전혀 관여하지 않습니다" in body
          and 'class="pay-guard-fixed"' in body and "운송 심부름만 중개" in body)
    check("v4.5.8 ③ 물건값 수금·대납 키워드 등록 차단",
          "pay-collect" not in body and "PAY_KEYWORDS" in body and "function checkPayKeywords" in body
          and 'id="pay-keyword-err"' in body
          and all(k in body for k in ("착불", "대신 결제", "현금 받아", "입금 대기", "대금 수령", "계좌이체 후")))
    check("v4.5.8 ④ 골라픽 버튼 · 내 경로만 우회순 · 추천 배지",
          'id="golla-btn"' in body and "function toggleGolla" in body
          and 'id="golla-strip"' in body and "골라픽 추천" in body and "badge.golla" in body)
    check("v4.5.8 ④ [↻ 새 픽] 버튼 + 즉시 새로 고침",
          'id="newpick-btn"' in body and "function refreshPicks" in body and "↻ 새 픽" in body)
    check("v4.5.8 ④ 픽 출발! 로 통일 · 출발 후 잠금",
          body.count("픽 출발!") >= 5 and "function startCourse" in body
          and "course-start-btn" in body and "class=\"lock-strip\"" in body
          and "진행 중인 코스를 마친 뒤" in body)
    check("v4.5.8 ④ 진행 중 카드 깜박임 · 이동수단·도착 예정·도착 임박 배너",
          "mission-card live" in body and "livePulse" in body
          and "function liveEtaHtml" in body and "도착 예정" in body
          and 'id="near-banner"' in body and "픽러너가 근처에 왔어요" in body
          and "도착 약" in body and "function renderNearBanner" in body)
    check("v4.5.8 ④ 픽존 지도 핀 카드에서 코스 담기 + 픽 출발!",
          "function addToCourseFromMap" in body and "pc-add" in body
          and "acceptFromMap" in body and "map-route-live" in body)
    check("v4.5.8 ⑤ 신뢰 배터리 40% 시작 · 4단계 색상(초록·주황·핑크·빨강 깜박임)",
          "기본 40%에서 시작" in body and "bat-state" in body
          and all(c in body for c in ("#10B981", "#F97316", "#EC4899", "#EF4444"))
          and "batDanger" in body and "function applyBatteryUi" in body
          and 'id="my-bat-state"' in body and 'id="stat-battery"' in body)
    check("v4.5.8 ⑤ 마이 픽런 재미 요소(출퇴근길 수익·거리·배지·고마움 칭찬)",
          all(k in body for k in ('id="mf-earn"', 'id="mf-dist"', 'id="mf-badges"', 'id="mf-praise"'))
          and "출퇴근길 수익" in body and "이동 거리" in body and "고마움" in body)
    check("v4.5.8 ⑦ 살아 움직이는 P+→ 로고(호흡·톡 반응) + 클릭 시 음성 AI",
          'id="brand-btn"' in body and 'class="brand-btn"' in body
          and "brandBreath" in body and "brandPop" in body and "function brandPulse" in body
          and 'id="voice-modal"' in body and "function openVoiceHelper" in body
          and "speechSynthesis" in body and 'u.lang = "ko-KR"' in body
          and "function toggleVoiceGuide" in body and "function replayVoice" in body
          and "다시 듣기" in body and "음성 끄기" in body and "startVoiceInput" in body)
    check("v4.5.8 ⑦ 픽 출발·픽 요청 완료 순간 로고 반짝 + 짧은 음성 안내",
          "function announcePick" in body
          and "픽 출발이 시작됐어요. 안전하게 이동하세요." in body
          and "픽 요청이 등록됐어요. 주변 픽러너에게 알렸습니다." in body)
    # ── v4.5.9 시그니처 구분 · 가까픽 · 종일픽 · 생활픽 6종 ─────────
    check("v4.5.9 1) 위(내 영역)·아래(실시간 픽) 구역 분리 + 경계 라벨",
          'class="zone-mine"' in body and 'class="zone-live"' in body
          and 'class="zone-seam"' in body and "실시간 픽 목록" in body)
    check("v4.5.9 1) 경계는 1px 구분선 + P + → 미니 심볼(회색 막대 아님)",
          "zs-rule" in body and "background: #DDE4ED" in body
          and '<svg viewBox="0 0 30 12"' in body and "zs-mark" in body)

    # ── v4.5.12 픽 올리기 최상단 입력 · 픽 잡기 위/아래 1초 구분 ──────
    def css_block(sel):
        i = body.index(sel + " {")
        return body[i:body.index("}", i) + 1]

    check("v4.5.12 픽 올리기: '어디서 어디로' 카드가 생활픽·미관여 고지보다 위(맨 위 1번 자리)",
          body.index('id="route-hero"') < body.index('class="living-strip"')
          < body.index('class="pay-guard-fixed"'))
    check("v4.5.12 픽 올리기: 탭 제목은 얇게(page-head compact) · 입력 카드가 주인공",
          'class="page-head compact"' in body
          and "padding: 12px 18px 5px" in css_block(".page-head.compact")
          and "font-size: 20px" in css_block(".page-head.compact h1"))
    check("v4.5.12 픽 올리기: 출발(코랄)·도착(에메랄드) 입력칸이 입력 전에도 구분",
          "background: #FFF8F5" in css_block(".rh-from .rh-field")
          and "background: #F6FCF9" in css_block(".rh-to .rh-field")
          and "border-color: #FF6B4A" in css_block(".rh-from .rh-field:focus-within")
          and "border-color: #10B981" in css_block(".rh-to .rh-field:focus-within"))
    check("v4.5.12 픽 잡기: 상단 = 내 가는 길 설정 패널(제목 + 1줄 서브카피)",
          'class="rc-title"' in body and "내 가는 길 설정" in body
          and 'class="rc-sub"' in body and "이 경로로 맞는 픽만 골라줘요" in body)
    check("v4.5.12 픽 잡기: 위는 크림·앰버 1px 패널, 아래 지금 뜬 픽은 화이트",
          "border: 1px solid #F0E0C2" in css_block(".zone-mine .route-card")
          and "#FFF8E9" in css_block(".zone-mine .route-card")
          and "background: #FFFFFF" in css_block(".zone-live"))
    check("v4.5.13 동선 아이콘 3종 = 대형 플랫폼 표준 비율(출발·도착 핀 36px · 이동수단 38px)",
          "width: 36px; height: 36px; flex: 0 0 36px" in css_block(".rct-pin")
          and all(k in css_block(".rct-mode") for k in ("width: 38px;", "height: 38px;", "flex: 0 0 38px;"))
          and "width: 32px; height: 32px" in css_block(".rct-mode img"))
    check("v4.5.13 카드 여백·정렬 정교화(트랙 위 5px · gap 6px · 핀 라운드 9px · 칩 22px 유지)",
          "margin-top: 5px" in css_block(".rc-track") and "gap: 6px" in css_block(".rc-track")
          and "border-radius: 9px" in css_block(".rct-pin")
          and "height: 22px" in css_block(".rct-chip"))
    check("v4.5.13 캐시 키 갱신(버전·서비스워커·og 이미지)", pickrun.APP_VERSION == "4.5.13"
          and "pickrun-shell-v16" in pickrun.SW_JS and "logo-512.png?v=4513" in head)
    check("v4.5.9 2) 필요 인원 1·2·3·기타 UI",
          'id="people-presets"' in body and "1명 (기본)" in body
          and "pickPeople(" in body and 'id="req-people-custom"' in body
          and "2명 20,000원" in body and "3명 30,000원" in body)
    check("v4.5.9 2) 인원에 맞춘 최소·추천 심부름비 + `N명 필요` 배지",
          "function pickPeople" in body and "(p >= 2) fee = Math.max(fee, 20000" in body
          and "명 필요" in body and ".badge.people" in body)
    check("v4.5.9 3) ⚡ 가까픽 500m 자동 판정 배너",
          'id="close-banner"' in body and "500m 이내 가까픽" in body
          and "function computeNearPick" in body and "function distanceMetersBetween" in body
          and "pt: { x:" in body and "상단 우선 노출 대상" in body)
    check("v4.5.9 3) 지금 뜬 픽 `가까픽` 필터 + 배지",
          "setFilter('nearpick'" in body and "⚡ 가까픽" in body and ".badge.near" in body)
    check("v4.5.9 4) 속도 3종(일반·종일픽·긴급) 상호 배타",
          'id="speed-seg"' in body and "function pickSpeed" in body
          and "🕒 종일픽" in body and "+1,000원 상단" in body
          and 'speedMode === "urgent"' in body)
    check("v4.5.10 4) 종일픽 시간 입력칸이 처음부터 펽침(숨김 컨테이너 없음)",
          'class="dl-time-row" id="deadline-custom-row"' in body
          and 'class="kg-row hidden" id="deadline-custom-row"' not in body
          and 'class="dl-label" for="req-deadline-time"' in body
          and "원하는 도착 마감 시간" in body
          and 'type="time" step="60"' in body
          and "function applyDeadline" in body and "deadlineTouched" in body)
    check("v4.5.9 4) 종일픽 마감 시간(오늘 안·18:00·20:00·직접 입력)",
          'id="deadline-presets"' in body and "오늘 안에만" in body
          and "오늘 18:00까지" in body and "오늘 20:00까지" in body
          and 'id="req-deadline-time"' in body and "function pickDeadline" in body)
    check("v4.5.9 4) 종일픽 필터·카드 배지",
          "setFilter('daylong'" in body and "🕒 종일픽" in body and ".badge.daylong" in body)
    check("v4.5.9 5) 생활픽 6종 가로 칩",
          'id="living-row"' in body and "function applyLiving" in body and "LIVING_PICKS" in body
          and all(k in body for k in ("세탁픽", "수선픽", "경비실픽", "빵·반찬픽", "깜빡픽", "우산픽")))
    check("v4.5.9 5) 생활픽 원터치로 물품·전달 방식·요청사항 채움",
          "문고리에 걸어 주세요" in body and "사전결제 포장 픽업" in body
          and "물건값 대납·수금은 하지 않아요" in body)
    check("v4.5.9 약관 v1.9 가까픽·종일픽·필요 인원·생활픽 조항",
          "제8조의3 (가까픽·종일픽·필요 인원·생활픽)" in terms
          and "가까픽(500m 이내)" in terms and "2명 20,000원" in terms)
    check("약관 서비스명·상호 = 픽런(PickRun)", "서비스명: 픽런 (PickRun)" in terms
          and "운영자(이하 \"회사\"): 픽런(PickRun)" in terms)
    check("약관에 픽러너 호칭 명시", "픽러너(PickRunner)" in terms and "픽러너 수수료" in terms)
    check("약관에 옛 호칭(픽커) 없음", "픽커" not in terms)
    check("약관에 옛 브랜드명(픽고·PickGo) 없음", "픽고" not in terms and "PickGo" not in terms,
          str([l.strip()[:40] for l in terms.splitlines() if "픽고" in l or "PickGo" in l][:3]))
    check("마크다운 → HTML 변환(제목 태그)", "<h1>" in terms and "<h2>" in terms)

    for path, ctype in (
        ("/static/manifest.json", "application/json"),
        ("/static/logo.png", "image/png"),
        ("/static/logo-192.png", "image/png"),
        ("/static/logo-512.png", "image/png"),
        ("/static/apple-touch-icon.png", "image/png"),
        ("/static/icon_depart.png", "image/png"),
        ("/static/icon_arrive.png", "image/png"),
        ("/static/icon_alert.png", "image/png"),
        ("/static/icon_fast.png", "image/png"),
        ("/static/icon_doorpick.png", "image/png"),
        ("/static/icon_photo.png", "image/png"),
        ("/static/icon_battery.png", "image/png"),
        ("/static/icon_ledger.png", "image/png"),
        ("/static/icon_map.png", "image/png"),
        ("/static/icon_talk.png", "image/png"),
        ("/static/icon_honey.png", "image/png"),
        ("/static/icon_walk.png", "image/png"),
        ("/static/icon_bike.png", "image/png"),
        ("/static/icon_car.png", "image/png"),
        ("/static/item_chair.jpg", "image/jpeg"),
        ("/static/item_cake.jpg", "image/jpeg"),
        ("/static/item_appliance.jpg", "image/jpeg"),
        ("/sw.js", "application/javascript"),
        ("/healthz", "application/json"),
    ):
        r = c.get(path)
        check(f"GET {path} → 200", r.status_code == 200 and ctype in r.headers.get("Content-Type", ""),
              f"{r.status_code} {r.headers.get('Content-Type', '')}")

    r = c.get("/sw.js")
    sw_body = r.get_data(as_text=True)
    check("/sw.js 본문 = app.py 내장 SW_JS", sw_body == pickrun.SW_JS and "pickrun-shell-v16" in sw_body,
          f"{len(sw_body)}자")
    check("서비스워커 캐시에 실물 사진 포함",
          all(f"/static/{n}.jpg" in sw_body for n in ("item_chair", "item_cake", "item_appliance")))

    # Gmail 첨부 차단 방지: 패키지 안에 .js 등 실행/스크립트 확장자 파일이 하나도 없어야 함.
    blocked = []
    for root, _dirs, files in os.walk(HERE):
        for f in files:
            if os.path.splitext(f)[1].lower() in (".js", ".sh", ".bat", ".exe", ".cmd", ".msi", ".vbs", ".scr"):
                blocked.append(os.path.relpath(os.path.join(root, f), HERE))
    check("패키지에 .js/.sh/.exe 등 차단 확장자 없음", not blocked, ", ".join(blocked) or "없음")

    mf = c.get("/static/manifest.json").get_json() or {}
    check("manifest 이름/시작주소/아이콘",
          mf.get("short_name") == "픽런" and mf.get("name", "").startswith("픽런 (PickRun)")
          and mf.get("start_url") == "/" and len(mf.get("icons", [])) >= 3,
          json.dumps({k: mf.get(k) for k in ("name", "start_url")}, ensure_ascii=False))


def server_checks():
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-serve-")
    env["PORT"] = str(PORT)
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "app.py")],
                            cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.time() + 20
        ok = False
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(BASE + "/healthz", timeout=2) as resp:
                    if resp.status == 200:
                        ok = True
                        break
            except Exception:
                time.sleep(0.4)
        check("실제 서버 기동 (python app.py)", ok)
        for path in ("/", "/api/load", "/terms", "/sw.js"):
            with urllib.request.urlopen(BASE + path, timeout=10) as resp:
                check(f"실서버 GET {path} → 200", resp.status == 200, f"{resp.status}")
        with urllib.request.urlopen(BASE + "/api/load", timeout=10) as resp:
            payload = json.loads(resp.read().decode())
        check("실서버 /api/load JSON 파싱", isinstance(payload.get("calls"), list), f"{len(payload.get('calls', []))}건")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("— 테스트 서버 종료 —")


if __name__ == "__main__":
    client_checks()
    server_checks()
    print()
    if failures:
        print(f"실패 {len(failures)}건: {failures}")
        sys.exit(1)
    print("전체 통과: 배포 패키지가 정상 동작합니다.")
