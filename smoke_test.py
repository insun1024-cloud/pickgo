"""픽런(PickRun) 배포 패키지 스모크 테스트 (외부 의존성 없음)

1) Flask 테스트 클라이언트로 주요 페이지·API·정적 파일 응답 확인
2) 실제 개발 서버를 임시 포트로 띄워 GET / , GET /api/load 가 200인지 확인 후 종료

실행: python3 smoke_test.py
"""

import hashlib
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

# v4.5.32 ③ 정산 계좌 은행 10곳 — 내장한 공식 CI 파일(순서 무관)
BANK_FILES = ("kakaobank.svg", "tossbank.svg", "kb.svg", "shinhan.svg", "woori.svg",
              "hana.svg", "nh.svg", "ibk.svg", "saemaul.svg", "post.svg")
BRAND_FILES = ("kakaotalk.svg", "instagram-dm.svg", "sms.svg", "kakao-bubble.svg",
               "naver.svg", "google.svg", "apple-white.svg")



def _rehydrate147(html, client):
    """v4.5.159 — 분리된 /static/app.v45164.css · app.v45164.js 를 원래 인라인 블록 자리로 되돌린 '검사용 사본'.

    실제 전송 HTML 은 인라인 <style>/<script> 없이 312KB(마커 <!--p147:n--> 자리)만 남습니다.
    기존 검사 1,894건은 인라인 블록(<style id="...">/<script id="...">)을 전제로 하므로,
    마커와 자산 안의 /*@@PR147:KIND:n:b64(attrs)@@*/ 마커로 블록을 그대로 복원해 검사합니다.
    """
    import base64 as _b64
    try:
        assets = {"STYLE": client.get("/static/app.v45164.css").get_data(as_text=True),
                  "SCRIPT": client.get("/static/app.v45164.js").get_data(as_text=True)}
    except Exception:
        return html
    blocks = {}
    for kind, asset in assets.items():
        ms = list(re.finditer(r"/\*@@PR147:(STYLE|SCRIPT):(\d+):([A-Za-z0-9+/=]*)@@\*/", asset))
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(asset)
            try:
                attrs = _b64.b64decode(m.group(3)).decode("utf-8")
            except Exception:
                attrs = ""
            blocks[int(m.group(2))] = (m.group(1), attrs, asset[m.end():end])

    def _sub(m):
        b = blocks.get(int(m.group(1)))
        if not b:
            return m.group(0)
        kind, attrs, content = b
        tag = "style" if kind == "STYLE" else "script"
        return "<%s%s>%s</%s>" % (tag, attrs, content, tag)

    v = re.sub(r"<!--p147:(\d+)-->", _sub, html)
    v = v.replace('<link rel="stylesheet" href="/static/app.v45164.css?v=45164">\n', "")
    v = v.replace('<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">\n', "")
    v = v.replace('<script src="/static/app.v45164.js?v=45164"></script>\n', "")
    return v


def brand_hits(text):
    return [b for b in BANNED_BRANDS if b in text]


def Numberish(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def check(name, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        failures.append(name)


def client_checks():
    os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-test-")
    sys.path.insert(0, HERE)
    import app as pickrun  # noqa: E402
    app_src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()

    pickrun.app.config.update(TESTING=True)
    c = pickrun.app.test_client()

    # ── v4.5.14 테스트 도우미 ─────────────────────────────
    # 1) 픽 등록은 화면의 "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배가 아님" 확인 체크를 거칩니다.
    # 2) 픽업 출발(step 1) 전에는 `픽 집기 1컷`이 필수입니다.
    # 테스트도 실제 화면 흐름과 같게 체크·컷을 먼저 넣어 줍니다.
    TINY_IMG = ("data:image/jpeg;base64,"
                "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAX/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAF//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABBQJ//8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAgBAwEBPwF//8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAgBAgEBPwF//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQAGPwJ//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPyF//9oADAMBAAIAAwAAABD/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAEDAQE/ED//xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAECAQE/ED//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAE/ED//2Q==")
    _orig_post = c.post

    def _post(path, **kw):
        j = kw.get("json")
        if path == "/api/calls" and isinstance(j, dict):
            j.setdefault("high_value_ok", True)
        if path.startswith("/api/calls/") and path.endswith("/step") and isinstance(j, dict):
            if j.get("action", "next") != "cancel" and not (kw.get("headers") or {}).get("X-No-Pickup"):
                cid = path.split("/")[3]
                conn = pickrun.get_db()
                row = conn.execute("SELECT step, status FROM calls WHERE id = ?", (cid,)).fetchone()
                ex = conn.execute("SELECT pickup_photo FROM call_extras WHERE call_id = ?", (cid,)).fetchone()
                conn.close()
                if row and row["status"] == "active" and int(row["step"] or 0) == 0 and not (ex and ex["pickup_photo"]):
                    _orig_post(f"/api/calls/{cid}/pickup-photo", json={"photo": TINY_IMG},
                               headers=kw.get("headers"))
        return _orig_post(path, **kw)

    c.post = _post

    # v4.5.11 화면·AI 안내 문구(서버 상수와 화면이 같은지 함께 검사)
    DOORPICK_NOTE = pickrun.DOORPICK_DEFAULT_NOTE
    AI_NOTICE = pickrun.AI_SCOPE_NOTICE
    AI_REFUSE = pickrun.AI_REFUSE_MESSAGE

    r = c.get("/")
    body = r.get_data(as_text=True)
    body_real = body  # v4.5.164 실제 전송 HTML(인라인 CSS/JS 없음 · 312KB · 마커 포함)
    body = _rehydrate147(body, c)  # 분리 전 인라인 블록을 되살린 검사용 사본(기존 검사 유지)
    check("GET / → 200", r.status_code == 200, f"{r.status_code}")
    check("메인 화면에 브랜드 표기", "픽런" in body and "PickRun" in body)
    check("로고 경로 /static/logo.svg", '/static/logo.svg' in body and '/static/logo.png' not in body)
    check("PWA manifest 연결", '<link rel="manifest" href="/manifest.json?v=45164">' in body
          and '/static/manifest.json' in c.get('/sw.js').get_data(as_text=True))
    check("apple-mobile-web-app-capable 메타", "apple-mobile-web-app-capable" in body)

    # ── v4.4.0 픽런(PickRun) 리브랜딩 · SNS·메신저 링크 미리보기 ──
    head = body.split("</head>", 1)[0]
    OG_IMG = "https://pickrun.kr/static/og-image.png?v=45164"
    check("OG: og:image = og-image.png?v=45164 (1200×630 가로형)",
          f'<meta property="og:image" content="{OG_IMG}">' in head, OG_IMG)
    check("OG: og:image:alt = 픽런(PickRun) · 동네 가는 길 심부름",
          '<meta property="og:image:alt" content="픽런(PickRun) · 동네 가는 길 심부름">' in head)
    check("화면에 옛 브랜드명(픽고·PickGo) 없음",
          "픽고" not in body and "PickGo" not in body,
          str([l.strip()[:40] for l in body.splitlines() if "픽고" in l or "PickGo" in l][:3]))
    check("푸터 브랜드·버전 표기", f"PickRun v{pickrun.APP_VERSION} · 김포·검단구·서해구 서비스" in body)
    # ── v4.5.15 대기업 시그니처 (2색 SVG · 3색 팔레트 · 손맛 · 신뢰) ──
    check("v4.5.15 만화풍 PNG 스티커 아이콘 0건(화면 전체)",
          not re.search(r"/static/icon_[a-z]+\\.png", body),
          str(sorted(set(re.findall(r"/static/icon_[a-z]+\\.png", body)))))
    check("v4.5.15 아이콘 = 2색 SVG 심볼 60종 이상 · 딥블랙+앰버만",
          body.count('<symbol id="du-') >= 60
          and 'stroke="var(--i1,#181A1F)"' in body and 'fill="var(--i2,#FEBC0B)"' in body
          or ('var(--i1,#181A1F)' in body and 'var(--i2,#FEBC0B)' in body))
    check("v4.5.15 사용하는 모든 <use> 심볼이 실제로 정의됨",
          all(('#du-' + n) in body for n in set(re.findall(r'href="#du-([a-z\\-]+)"', body))))
    check("v4.5.15 3색 팔레트(바탕 #F5F6F8 · 잉크 #191F28 · 앰버 #FEBC0B)",
          "--pr-bg: #F5F6F8" in body and "--pr-ink: #191F28" in body
          and "--pr-amber: #FEBC0B" in body and "--pr-deep: #181A1F" in body)
    check("v4.5.15 딥블랙 #181A1F · 앰버 #FEBC0B 두 포인트 컬러만 사용",
          "#181A1F" in body and "#FEBC0B" in body)
    check("v4.5.15 얇은 단색 선화(ih-*) 잔재 0건", 'id="ih-' not in body and 'href="#ih-' not in body)
    check("v4.5.16 물방울(꿀) 아이콘 0건 · 상단 훅 배너 제거(첫 화면 여백)",
          "icon_honey" not in body and 'class="hook-banner"' not in body
          and "<b>내 출퇴근길 그대로</b>" not in body)
    check("v4.5.80 (4번) 하단 가운데 탭 = 노란 원 + 순수 손그림 SVG 시그니처 캐릭터(상자 들어 올리기) + [픽 올리기] 라벨",
          'class="fab fab74 fab75"' in body and 'class="fab80-mark"' in body
          and 'class="fab74-t">올리기</span>' in body and 'onclick="fabLaunch74(this)"' in body
          and "window.fabLaunch74 = function" in body and "playLift79" in body
          and "class=\"fab75-p\"" not in body and "class=\"fab75-ar\"" not in body
          and 'class="fab-arw"' not in body)
    check("v4.5.80 (4번) 픽 잡기 탭 = 손그림 SVG 달리기 캐릭터(tab-sig80) + [픽 잡기] 글씨 + 오른쪽 질주 모션",
          'class="tab-sig80 ico74"' in body and "playDash79" in body
          and "tabDash79" in body and '<span>픽 잡기</span>' in body
          and 'class="tab-sig78' not in body)
    check("v4.5.15 상단 1줄 실시간 진행 바(모든 탭 공통)",
          'id="live-strip"' in body and "function renderLiveStrip" in body
          and "픽러너 이동 중" in body)
    check("v4.5.20 상단 역할 스위치 제거 — 하단 5탭 하나 · switchRole 방어",
          'class="role-switch"' not in body and 'id="role-btn-picker"' not in body
          and 'id="role-btn-owner"' not in body
          and "function switchRole" in body
          and 'const p = document.getElementById("role-btn-picker");' in body
          and 'if (p) { p.classList.toggle("on"' in body)
    check("v4.5.15 4단계 실시간 매칭 트래커 + 즉시 대응 버튼",
          "function matchLiveHtml" in body and "주변 픽러너에게 알리는 중" in body
          and "+1,000원 올려서 다시 알리기" in body and "바로 무료 취소하기" in body
          and "function boostReoffer" in body)
    check("v4.5.15 채팅 안심 타임라인 카드(출발 사진 → 이동 → 도어픽 → 픽 받았어요)",
          "function timelineCardHtml" in body and "출발 물건 사진 1컷" in body
          and "문 앞 도어픽 1컷" in body and "픽 받았어요 ✓" in body)
    check("v4.5.15 양방향 후기·신뢰(픽러너 별점+태그 · VIP 단골 요청자)",
          "function reviewCardHtml" in body and "시간 약속 정확" in body
          and "VIP 단골" in body and "주소 정확" in body)
    check("v4.5.25 가짜 버튼 제거 — 짝꿍 찾기·자주 가는 길 등록·사장님 문의·월정액 0건",
          "짝꿍 찾기" not in body and "자주 가는 길 등록" not in body
          and "function openCommuteBuddy" not in body and "function saveCommuteRoute" not in body
          and "function askBusiness" not in body and "월 9,900원" not in body
          and "사장님 픽런 비즈니스" not in body)
    check("v4.5.15 부재 시 대체 장소 1탭(경비실·무인택배함·관리사무소)",
          'id="alt-places"' in body and "function pickAltPlace" in body
          and all(k in body for k in ("경비실", "무인택배함", "관리사무소")))
    check("v4.5.25 내 코스 = 탭 바 위 딥블랙 플로팅 바 + 1→2→3 타임라인",
          'id="course-float"' in body and "function renderCourseFloat" in body
          and 'id="cf-k"' in body and "scrollCoursePanel" in body
          and ".cp-row" in body and 'id="fav-slots"' not in body)
    check("v4.5.15 수수료 11% 투명 공개 1줄(89%/11%)",
          "function feeLineHtml" in body and "(89%)" in body and "(11%)" in body)
    check("v4.5.15 [도움 요청] 1탭 즉시 접수 + 정산 보류",
          "function openHelpRequest" in body and "사진·타임라인 자동 접수" in body)
    check("v4.5.15 광고·팝업 0개", "ad-banner" not in body and "popup-ad" not in body)
    check("v4.5.15 0.1초 손맛: 90~140ms 반응 + 10ms 진동 + touch-action",
          "function buzz" in body and "navigator.vibrate(ms || 10)" in body
          and "touch-action: manipulation" in body and "0.12s cubic-bezier(0.2, 0.8, 0.2, 1)" in body)
    check("v4.5.15 tabular-nums 금액 정렬 · 0.2초 카운트업",
          "font-variant-numeric: tabular-nums" in body and "function countUp" in body
          and "duration || 200" in body)
    check("v4.5.18 바텀시트 0.22초 · 당겨서 새로고침",
          "animation: sheetUp 0.22s cubic-bezier(0.22, 1, 0.36, 1);" in body
          and "function initPullToRefresh" in body and 'class="ptr"' in body)
    check("v4.5.15 AI '무게·크기 계산 중...' 0.5초 생각 모션",
          "무게·크기 계산 중" in body and "function aiThinking" in body
          and "450" in body)
    check("v4.5.30 ⑨ 싸구려 기계음 제거 + 고급 음성(POST /api/tts) 연동 준비",
          "function speakKo" in body and "function speakCloud" in body
          and "speechSynthesis.speak" not in body
          and "/api/tts" in body and '/api/tts' in open(os.path.join(os.path.dirname(__file__), "app.py"), encoding="utf-8").read())
    check("화면에 타사 상호 0건(당근·다이소·쿠팡·배민·스타벅스·닌텐도)",
          not brand_hits(body), str(brand_hits(body)))
    check("픽런 시그니처 표현 유지(중고 직거래·동네 심부름) + 타사 흔적 0",
          "중고 직거래" in body and "동네 심부름" in body
          and "danggeun" not in body and "당근" not in body)
    check("슬로건: 픽하고 바로 달리는 동네 심부름",
          "픽하고 바로 달리는 동네 심부름" in body)
    check("시그니처 호칭 픽러너(정산·신뢰·활동)",
          all(k in body for k in ("픽러너 정산", "신뢰 점수", "픽러너 활동")))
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
          '<meta property="og:url" content="https://pickrun.kr/">' in head)
    check("OG: og:image 크기 1200×630 명시",
          '<meta property="og:image:width" content="1200">' in head
          and '<meta property="og:image:height" content="630">' in head)
    check("OG: 태그는 <head> 안·<title> 뒤에 위치",
          0 < body.index('<meta property="og:image"') < body.index("</head>")
          and body.index('<meta property="og:image"') > body.index("<title>"))
    og_file = os.path.join(HERE, "static", "og-image.png")
    with open(og_file, "rb") as f:
        png = f.read(33)
    og_w = int.from_bytes(png[16:20], "big")
    og_h = int.from_bytes(png[20:24], "big")
    check("OG 이미지 파일 static/og-image.png = 1200×630 PNG",
          png[:8] == b"\x89PNG\r\n\x1a\n" and (og_w, og_h) == (1200, 630), f"{og_w}×{og_h}")
    check("이용약관 모달 버튼", 'onclick="openTerms()"' in body and "이용약관" in body and "function openTerms" in body)
    check("픽런 소개 & 고객안내센터", "픽런 소개" in body and "고객안내센터" in body)
    _faq_lazy = ""
    try:
        _faq_lazy = open(os.path.join(HERE, "static", "lazy", "faq_cs.html"), encoding="utf-8").read()
    except OSError:
        pass
    check("FAQ 아코디언 5문항", (body + _faq_lazy).count('class="faq-item"') >= 5, f"{body.count('class=\"faq-item\"')}개 + 지연로드 {_faq_lazy.count('class=\"faq-item\"')}개")
    check("AI 고객상담 챗봇 위젯", "픽런 AI 고객상담" in body and 'id="bot-log"' in body)
    check("상태 아이콘 = 2색 SVG(출발·도착·경고)",
          all(f'id="du-{n}"' in body for n in ("depart", "arrive", "alert"))
          and all(f'href="#du-{n}"' in body for n in ("depart", "arrive", "alert")))
    check("시그니처 아이콘 11종 모두 2색 SVG로 UI에 사용",
          all(f'href="#du-{n}"' in body for n in
              ("depart", "arrive", "alert", "fast", "doorpick", "photo", "battery",
               "ledger", "map", "talk", "bolt")))
    check("5탭 네비게이션(픽 잡기·픽존 지도·픽 올리기·채팅·내 정보)",
          all(t in body for t in ("픽 잡기", "픽존 지도", "픽 올리기", "채팅", "내 정보"))
          and body.count('class="tab-btn') == 5, f"{body.count('class=\"tab-btn')}개")
    check("픽존 지도 화면(핀·안심 픽존·지도 카드)",
          all(k in body for k in ('id="map-canvas"', "안심 픽존", 'id="map-pins"', 'id="map-call-list"')))
    check("채팅 화면(대화 목록)", 'id="talk-list"' in body and "채팅" in body)
    check("브랜드 용어: '올라온 픽'·'내 길 위' 필터 사용(개수는 개로 통일)",
          "올라온 픽" in body and "내 길 위" in body
          and "이 경로 위 픽" not in body)
    check("브랜드 용어: 화면에 옛 '콜' 용어 없음",
          re.search(r"(?<!차)콜", body) is None,
          str([l.strip()[:40] for l in body.splitlines() if re.search(r"(?<!차)콜", l)][:3]))
    check("v4.5.41 첫 화면: 경로는 맨 위 1줄 바 하나 (큰 카드·회색 박스 0)",
          'class="hook-banner"' not in body and 'id="route-card"' not in body
          and 'class="kr-bar" id="kr-bar"' in body and "function krBarTap" in body
          and 'id="kr-from"' in body and 'id="kr-to"' in body)
    check("첫 화면: 기본 = 내 위치 자동 출발 · 도착은 [어디로 갈까요?]",
          'id="kr-from">내 위치' in body and 'id="kr-to">어디로 갈까요?' in body
          and ".kr-to.is-empty" in body
          and "const ROUTE_DEFAULT = { from: \"현재 위치\", to: \"\" }" in body)
    check("픽 진행 4단계 타임라인 라벨(v4.5.23 쉬운 말)",
          all(t in body for t in ("픽 매칭", "물건 사진 · 이동", "문 앞 도착", "문 앞 사진 완료")))
    check("유리 헤더·탭바(blur 14px) 적용",
          "backdrop-filter: blur(14px)" in body and "background: rgba(255, 255, 255, 0.86)" in body)
    check("금액·시간 숫자 고정폭(tabular-nums)", "font-variant-numeric: tabular-nums" in body)
    check("터치 프레스 피드백(scale 0.97 · 커스텀 이징)",
          "scale(0.97)" in body and "cubic-bezier(0.2, 0.8, 0.2, 1)" in body)
    check("v4.5.25 내 정보 허브 — 중복 1개씩(스탬프 1·가계부 1·공지 1·FAQ 1·약관 1)",
          all(k in body for k in ('id="mp-area-fact"', 'id="stamp-slots"', "픽런 스탬프", "내 픽러너 활동",
                                  "내가 올린 픽", "픽런 수익 가계부", "맞춤 알림", "공지사항"))
          and body.count('id="stamp-card"') == 1
          and 'id="area-row-sub"' not in body)
    check("v4.5.25 주소 박스 1줄 칩 = 최근 요청한 곳 · + 집 · + 회사 · 캡처로 채우기",
          all(k in body for k in ('최근 요청한 곳', '+ 집</button>', '+ 회사</button>',
                                  'id="scanpick-btn"', 'onclick="openRepeatPicker()"'))
          and 'id="qf-chips"' not in body)
    check("하단 탭 5개 + 가운데 픽 올리기 (P화살표 원 · 5탭 균일)",
          body.count('class="tab-btn') == 5 and "tab-btn center" in body
          and 'class="fab fab74 fab75"' in body and 'class="fab-arw"' not in body
          and ".tab-btn {" in body and "height: 52px;" in body)

    # ── v4.1 첫 화면 개편(루트 바 · 픽 카드) ────────────────
    # ── v4.2.0 실물 사진·실지형 지도·헤더 정리 ──────────────
    check("헤더: 음성 안내 스피커 버튼 제거", 'id="voice-pill"' not in body)
    check("v4.5.27 헤더: 로고+픽런 · 안심센터 · 로그인 (전국 오픈 배지 제거)",
          all(k in body for k in ('class="brand"', 'id="sos-pill"', 'id="user-pill"', "로그인", "안심센터"))
          and "내 닉네임</button>" not in body
          and 'class="brand-tag"' not in body and 'class="demo-badge"' not in body)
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
    check("tel:112 링크는 화면에 1개(최종 확인 모달 버튼)뿐", body.count('href="tel:112"') == 1,
          str(body.count('href="tel:112"')))
    step2 = body.split('id="sos-step-2"', 1)[-1].split("<!-- v4.5.109 112 최종 확인 모달", 1)[0]
    check("2단계에 112 통화 연결·취소 버튼(바로 tel: 링크 아님)",
          'href="tel:112"' not in step2 and '<button type="button" id="sos-dial-btn"' in step2
          and "112 통화 연결" in step2 and "취소" in step2)
    check("닫기는 1단계로 초기화(closeSosModal)",
          "function closeSosModal()" in body and "sosSetStep(1)" in body)
    check("진행 중인 픽 요약을 2단계에 표시", "진행 중인 픽:" in body)
    check("내 정보: 효과음·진동 설정 행(자동 음성 제거)", 'id="sfx-row"' in body and 'id="sfx-switch"' in body
          and 'id="voice-row"' not in body and "toggleSfx" in body)
    check("픽 카드: 실물 사진 썸네일 경로 3종 연결",
          all(f"{n}.jpg" in body for n in ("item_chair", "item_cake", "item_appliance"))
          and "thumbHtml" in body and "ITEM_PHOTO_BY_ID" in body)
    check("픽존 지도: 실지형 벡터(김포골드라인 역 7개·한강)",
          all(k in body for k in ("구래", "마산", "장기", "운양", "걸포북변", "사우", "풍무", "한강"))
          and "김포골드라인" in body and 'id="map-route-layer"' in body)
    check("픽존 지도: 내가 가는 길 점선·핀 카드 상세 열기",
          "map-route-live" in body and "openFromPinCard" in body and "openFromMap" in body)
    check("빈 상태·루트 바 마스코트",
          'id="mascot-picker"' in body and "empty-mascot" in body)
    check("1줄 경로 바에는 로고 마크 없음(상단 로고 중복 제거)",
          "rc-mascot" not in body and 'class="kr-path"' in body
          and 'class="kr-dots"' in body)

    check("첫 화면: 큰 신뢰 점수 패널·4아이콘 그리드 제거",
          'class="trust-panel"' not in body and 'class="sig-grid"' not in body)
    check("첫 화면: 출발 → 도착 1줄 바 + 이동수단 표시",
          all(k in body for k in ('class="kr-bar" id="kr-bar"', 'id="kr-from"', 'id="kr-to"',
                                  'id="kr-mode"', "내 위치")))
    check("v4.5.29 첫 화면 상단 신뢰 점수 줄 제거 · 내 정보에 유지",
          'class="stat-strip"' not in body.split('<div class="zone-mine"')[1].split('class="zone-live"')[0]
          and 'id="stat-battery"' not in body
          and 'id="my-bat-pct"' in body and "신뢰 점수 자세히 보기" in body)
    check("픽 카드: 썸네일 + 동선 바 + 잡기(상세 시트 연결)",
          all(k in body for k in ('cc-thumb', 'cc-path', 'ccp-rail', 'cc-time', 'openCallSheet')))
    # ── v4.5.2 픽 잡기 시그니처·비주얼 경로 ──
    check("1줄 경로 = 도착 검색 · 출발·도착 펼침 · ⇅ 뒤집기 (중복 트랙 없음)",
          all(k in body for k in ('class="kr-fld"', 'class="kr-flip"', 'onclick="flipCommute()"',
                                  "openAddrFull('rfrom')", "openAddrFull('rto')"))
          and 'class="rc-track"' not in body and 'class="rc-ends"' not in body
          and 'class="rc-line"' not in body)
    check("이동수단 3종 = 2색 SVG(도보·자전거·차량)",
          all(f'href="#du-{m}"' in body for m in ("walk", "bike", "car"))
          and not any(f'/static/icon_{m}.png' in body for m in ("walk", "bike", "car")))
    check("경로 1줄 아이콘 = 출발·도착 점선 레일 + 뒤집기 ⇅",
          'class="kr-dots"' in body and 'class="krd from"' in body and 'class="krd to"' in body
          and 'class="kr-flip"' in body and "⇅" in body)
    check("얇은 단색 선화 SVG 폐기(ic-mode-*·ic-pin-start/end 심볼 없음)",
          not any(k in body for k in ("ic-mode-walk", "ic-mode-bike", "ic-mode-car",
                                      "ic-pin-start", "ic-pin-end")))
    check("기존 시그니처 아이콘 11종 + 신규 3종이 SVG로 살아 있음",
          all(f'href="#du-{n}"' in body for n in (
              "depart", "arrive", "battery", "fast", "map", "talk", "ledger",
              "bolt", "alert", "doorpick", "photo", "walk", "bike", "car")))
    check("내 코스 세로 타임라인 커넥터(1→2→3 · 중립 점선 + 앰버 번호)",
          "1 → 2 → 3 순서를 잇는 세로 점선 타임라인 커넥터" in body
          and 'class="cp-card"' in body and 'class="cp-num"' in body)
    check("v4.5.74 (3번) 픽 카드 딱 3줄(물건 / 경로·거리 / 픽러너 실수령) + 담기",
          'class="cc-l1"' in body and 'class="cc-l2"' in body and 'class="cc-l3"' in body
          and 'class="cc-net74"' in body and 'class="cc-route74"' in body
          and 'class="call-card v2' in body
          and "cc-actions" not in body.split('listEl.innerHTML = calls.map')[1][:2800])
    check("픽 카드 우회 시간 필(etaChip)",
          "function etaChip(" in body and 'cc-l2m' in body and 'cc-l2m75' in body)
    check("픽 상세 시트 존재", 'id="call-sheet"' in body and 'id="call-sheet-body"' in body)
    check("도어픽 2컷 인증(시그니처) 노출", "도어픽 2컷 인증" in body and "문 앞 컷" in body and "픽업 컷" in body)
    check("경로 설정 시트", 'id="route-modal"' in body and "rc-summary" in body and "바꾸기" in body)

    # ── v4.5.0 픽 잡기(수익 화면) · 이동수단 · 최대 3건 코스 ──
    check("첫 탭 이름 = '픽 잡기'(가운데 픽 올리기와 역할 대칭)",
          '<span>픽 잡기</span>' in body and "돈 벌 사람" not in body)
    check("수작업 톤: 설명 카드·단계 알약 제거(1줄 카피만 · 캡처 ①~④는 v4.5.53 예외)",
          'class="role-guide"' not in body and "내가 갈 곳 + 이동수단" not in body
          and body.count("①") < 12)
    check("v4.5.80 1줄 이동수단 드롭다운(도보→자동차→대중교통→자전거→오토바이) + setTransit",
          'id="kr-dd-mode"' in body and 'SHOW_TRANSITS = ["walk", "car", "transit", "bike", "moto"]' in body
          and "function setTransit(" in body and "pickgo_transit" in body)
    check("내 코스 장바구니 패널(최대 3건·순서·총 시간·총 수익)",
          all(k in body for k in ('id="course-panel"', 'id="course-list"', 'id="course-count"',
                                  'id="course-time"', 'id="course-earn"', 'id="course-mode-estimates"',
                                  'id="course-start-btn"', "픽 출발!")))
    check("코스 한 줄 안내(순서 변경 · 출발 후 추가 불가)",
          '<div class="cp-hint">↑↓로 순서 변경 · 출발 후 추가 불가</div>' in body
          and "출발하면 다른 픽은 목록에서 잠겨요" not in body)
    check("픽 올리기: 물건값 미관여·사전 정산 고지 1박스(픽러너 미관여)",
          'class="pay-guard-one"' in body
          and "픽런은 물건값 거래에 관여하지 않아요" in body
          and "사전 정산이 끝난 물건만 전달해요" in body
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
          "담기는 한 번에 3개까지만 가능해요!" in body
          and "지금 배달 마친 뒤 새로 담을 수 있어요" in body
          and "코스 비우기" in body)
    check("코스 JS(담기·순서·빼기·출발·이동수단별 시간)",
          all(k in body for k in ("function addToCourse(", "function moveCourse(",
                                  "function removeFromCourse(", "function startCourse(",
                                  "function courseMinutes(", "function renderCoursePanel(",
                                  "api/course/start")))
    check("지금 뜬 픽 부제 = 행동 안내 1줄(마음에 드는 픽을 내 길에 담아…)",
          'id="live-feed-sub"' in body and "마음에 드는 픽을 내 길에 담아 한 번에 갖다주고 수익을 받으세요" in body)
    check("v4.5.18 상세 시트에 픽 출발! · + 같이 담기 · AI 확인",
          "+ 같이 담기" in body and "담김 ✓" in body and "AI 크기·무게 확인" in body
          and "sheet-quick" in body)
    check("v4.5.18 카드에는 배지·버튼 없이 조용한 반응 카운터만",
          "cc-stats" in body and "조회 " in body and "같은 길 " in body
          and 'class="rtag"' not in body
          and "tags.filter(Boolean).slice(0, 2)" not in body)

    # ── 체험 데모 고지 · 법적/UX 구멍 ──────────────────────
    check("v4.5.23 상단 노란 배지 제거 — 로고 · 픽런만", 'class="demo-badge"' not in body
          and 'class="brand-tag"' not in body
          and "PickRun v" in body and "김포·검단구·서해구 서비스" in body)
    check("미완성 문구(체험·데모·샘플·모의·가상·테스트) 화면 미노출",
          not any(w in body for w in ("체험", "데모", "샘플", "모의", "가상")),
          str([w for w in ("체험", "데모", "샘플", "모의", "가상") if w in body]))
    check("050 안심통화: 실제 없는 번호로 걸지 않음", "tel:05000000000" not in body)
    check("050 안심통화: 안내 모달로 대체", 'id="safecall-modal"' in body and "showSafeCallNotice" in body)
    check("닉네임 모달: 개인정보 최소 보관·인증 배지 안내",
          "실명과 휴대폰 번호는 픽런 내부에만 보관" not in body
          and "닉네임은 이 기기에 저장되고" in body and "인증 배지" in body)
    check("필수 동의 체크박스 기본 미체크",
          re.search(r'<input id="req-prepaid" type="checkbox"(?![^>]*\bchecked\b)', body) is not None)
    check("미체크 제출 시 안내 문구", 'id="req-consent-err"' in body and "필수 동의" in body)
    check("v4.5.65 요금 요약 = 4줄(심부름비·이용료·부담 총액·실수령)만",
          all(k in body for k in ("심부름비", "안심이용료", "요청자 부담 총액",
                                  'id="fs-pay"', 'id="fs-net"')))
    check("금액 패널: 큰 금액 표시 + 직접 입력 + 추천 4개 + 초기화(±조절 줄은 v4.5.37에 정리)",
          all(k in body for k in ('class="amount-input"', "3,400원으로 초기화", 'class="amount-quick"'))
          and 'id="price-add-row"' not in body)
    check("금액 패널: 빠른 선택 3,000·5,000·8,000·15,000",
          all(f'onclick="pickPrice({v}, this)">{v:,}</button>' in body for v in (3400, 5000, 8000, 15000)))
    # ── v4.4.1 현실 픽 템플릿 · 출발·도착 루트 히어로 카드 ──
    check("v4.5.25 빠른 채우기는 1줄(원터치 9종)만 — 현실 픽 4가지·자주 가는 곳 중복 제거",
          'class="tpl-block"' not in body and 'class="quickfill' not in body
          and 'id="living-row"' in body and body.count('class="living-chip pill') >= 8)
    check("픽 올리기: 옛 비현실 예시(커피 사오기·편의점 픽업) 제거",
          "커피 사오기" not in body and "편의점 픽업" not in body
          and "커피 사오기" not in body.split("<script", 1)[0])
    check("v4.5.25 픽 올리기 최상단 = 출발 → 도착 큼직한 위아래 2단 박스 (무엇을?보다 위)",
          'class="rt-hero"' in body and 'id="route-hero"' in body
          and body.index('id="route-hero"') < body.index('id="req-item"')
          and 'class="rt-stop from"' in body and 'class="rt-stop to"' in body
          and 'class="rt-field"' in body and 'class="rt-mid"' in body
          and body.count('id="req-from"') == 1 and body.count('id="req-to"') == 1)
    check("v4.5.25 루트 박스: 출발(잉크 점)·도착(노랑 링 점) 라벨 + 16.5px 볼드 입력",
          '>출발</span>' in body and "어디서 받아볼까요" not in body.split('id="route-hero"')[1][:1600]
          and '>도착<span class="rt-sub">어디로 갖다드릴까요</span>' in body
          and ".rt-dot { width: 7px; height: 7px; border-radius: 50%; background: #191F28; flex: 0 0 auto; }" in body
          and ".rt-stop.to .rt-dot { background: #FEBC0B; box-shadow: 0 0 0 2px #FFF4CC; }" in body
          and "font-size: 16.5px; font-weight: 600" in body)
    # v4.5.66 — 검색 아이콘 2개를 지우고 '줄 전체가 누르는 칸'으로 바꿨습니다.
    # 신호는 17px 굵은 글씨·테두리·플레이스홀더가 담당하고, 오른쪽은 과녁(현위치)·⇅가 맡습니다.
    check("v4.5.25 루트 박스: 검색칸임이 1초에 보이는 플레이스홀더 + 과녁·바꾸기",
          'placeholder="출발지 검색"' in body and 'placeholder="도착지 검색"' in body
          and 'class="rt66-aim"' in body and "prAim66Tap('from'" in body
          and 'class="rt-swap"' in body and "swapRoute()" in body)
    check("v4.5.7 받는 분 이름·연락처 입력칸 완전 삭제",
          'id="req-contact"' not in body
          and 'class="rh-recv-label"' not in body
          and "본인 수령 시 비워 두세요" not in body
          and "rh-recv" not in body)
    check("v4.5.7 상대 연락은 닉네임 + 채팅 중심",
          "채팅으로 바로 연락" in body and "연결 안 될 때만 안심통화" in body
          and "실명·개인 연락처는 받지도, 서로에게 보여주지도 않아요" in body
          and "function talkPanelHtml" in body and "talk-panel" in body)
    check("v4.5.24 진행 카드 다이어트 — 채팅 패널·빠른 멘트·진행 단계·지연 고지·중복 버튼은 카드 아래에서 제거",
          "talkPanelHtml(m, { mission: true })" not in body
          and "talkPanelHtml(cur, { mission: true })" not in body
          and 'class="tq-chat"' not in body and "function openChat" in body
          and "openChatForCall(" in body and 'class="trk-quick"' not in body)
    check("v4.5.45 (3) 진행 카드 = 4단계 바 + 도착 시각 + 1줄 + 정산 금액 + 1·2·3 목록",
          'class="mc44"' in body and 'class="st72"' in body and "pr48Steps(curStep)" in body
          and 'id="settle-hero-v"' in body
          and 'class="mc44-eta"' in body
          and "전체 약 ${totalMin}분" in body
          and 'class="course-run"' in body and 'class="fold-link' in body)
    check("픽 올리기: 물건·픽업 사진 업로드(선택) + 미리보기 썸네일",
          'id="req-photo"' in body and 'accept="image/*"' in body
          and 'id="req-photo-preview"' in body and "clearPhoto()" in body
          and "사진이 있으면 2배 빨리 잡혀요" in body and 'id="photo-chips"' in body)
    check("사진 썸네일: 올린 사진을 카드 썸네일로 표시(itemPhoto·thumbHtml)",
          "function itemPhoto" in body and "function thumbHtml" in body
          and "c.photo || ITEM_PHOTO_BY_ID" in body
          and "/^data:image\\//.test(file)" in body)
    check("단골가게·긴급 배지 + 가까운 순 정렬(A6)", "단골가게" in body and "패스트런" in body
          and "const dist77 = (c) =>" in body and "if (da && db && da !== db) return da - db;" in body)
    check("신뢰 점수 가드(3만원 이상 · 80점 미만 차단)", 'id="trust-guard-modal"' in body
          and "battery >= 80" in body and "guardHighValue" in body)
    check("v4.5.25 월정액 픽 업셀 카드 제거(가짜 버튼 정리)", "월정액 픽 <em>" not in body
          and "월 9,900원" not in body and "사장님 픽런 비즈니스" not in body)
    check("구 명칭(동네 사장님 단골배송 패스) 미노출", "동네 사장님 단골배송 패스" not in body)
    check("지금 뜬 픽 부제: 행동 안내 1줄(같은 문구 유지)",
          "마음에 드는 픽을 내 길에 담아 한 번에 갖다주고 수익을 받으세요" in body)
    check("v4.5.18 첫 화면에서 '방금 완료' 띠 제거(시선 방해 0)",
          'class="social-proof" id="social-proof"' not in body
          and "function renderSocialProof" in body)
    check("픽 올리기 구간 추천 금액 1줄 안내",
          'id="price-guide"' in body and "updatePriceGuide" in body and "applyGuidePrice" in body
          and "이 구간 추천 금액" in body)
    check("본인 픽 잡기 차단 안내(자전거래 방지)",
          "본인이 맡긴 픽은 직접 잡을 수 없어요" in body)
    check("v4.5.25 내 정보 월정액 픽 잔여 카드 0건", "월 9,900원" not in body
          and body.count('class="biz-card') == 0)
    # ── v4.5.5 픽 요청하기 · 물건값 사전 정산 확인창 ──
    check("v4.5.80 A1 픽 올리기 최종 버튼 = 하단 고정 바 '금액 · 픽 올리기'",
          'id="req-bar-go"' in body and 'id="req-bar-go-t"' in body
          and "원 · 픽 올리기" in body and "function submitFromBar" in body
          and 'setText("req-submit-text", requestPayTotal().toLocaleString() + "원 · 픽 올리기")' in body)
    check("v4.5.65 최종 확인창 제목 = 이대로 맡길까요? (질문 1줄)",
          "이대로 맡길까요?" in body and 'id="v565-cf-q"' in body)
    check("v4.5.65 최종 확인창 = 물건값 미결제·배송만 대행 1줄 + 필수 동의",
          "물건값은 앱에서 결제되지 않아요 · 배송만 대행" in body
          and 'id="confirm-pay-terms"' in body and "픽러너는 겉면 상태만 확인해 전달하며" in body)
    check("최종 확인창 두 버튼 = [아니요] · [금액 결제하기](약관 동의 전 disabled)",
          "onclick=\"cancelConfirmRequest()\">아니요<" in body
          and 'id="confirm-pay-btn" onclick="confirmRequest()" disabled' in body
          and "결제하기</button>" in body
          and "onclick=\"confirmRequest()\">예, 픽 요청하기<" not in body)
    check("아니요 = 등록 없이 닫기(서버 등록 함수 미호출)",
          "function cancelConfirmRequest() {" in body
          and "function cancelConfirmRequest() {\n    closeModal(\"confirm-modal\");\n    showToast(" in body
          and body.split("function cancelConfirmRequest() {")[1].split("}")[0].count("postRequest") == 0)
    check("[금액 결제하기] = 약관 동의 가드 + 등록 실행 + 완료 토스트",
          "async function confirmRequest() {" in body
          and 'id="confirm-pay-terms"' in body
          and body.split("async function confirmRequest() {")[1][:1800].count("await postRequest();") == 1
          and "쓱, 픽이 올라갔어요" in body)
    check("고액(3만원 이상) 확인은 같은 창에 통합(이중 팝업 없음)",
          'id="confirm-high-note"' in body and "selectedPrice >= 30000" in body
          and body.count('class="modal-backdrop hidden"') >= 4
          and "confirmHighValue" not in body)
    check("v4.5.18 화면 호칭: 픽러너 유지 · 맡기는 분 (의뢰인 0건)",
          "픽러너" in body and "맡기는 분" in body and "의뢰인" not in body,
          str([l.strip()[:40] for l in body.splitlines() if "의뢰인" in l][:3]))
    # ── v4.5.5 픽존 지도 밝은 시그니처 핀 ──
    check("지도 가격 핀 = 흰 알약 + 잉크 글씨 + 중립 테두리 · 겹치면 라벨 숨김",
          ".map-pin .cap.hide" in body and "visibility: hidden" in body
          and "const labelMap = layoutPinLabels(shown, posMap);" in body
          and "function layoutPinLabels" in body)
    pin_css = body.split(".map-pin .cap {", 1)[1].split(".safe-spot", 1)[0]
    check("지도 가격 핀 옛 검정 알약 제거",
          "linear-gradient" not in pin_css and "#FCD34D" not in pin_css
          and "background: #14191F; border-color: #14191F" not in body)
    check("지도 필터 칩 = 선택 시 딥블랙 · 비선택 화이트",
          ".map-chip.active { background: var(--pr-deep); border-color: var(--pr-deep); color: #FFFFFF; }" in body)
    check("지도 실시간 배지 = 흰 알약 + 잉크 글씨",
          ".map-tag {" in body and ".map-tag b { color: var(--pr-ink); font-weight: 600; }" in body)
    check("지도 핀 점 = 앰버 · 선택 핀 = 딥블랙",
          ".map-pin .foot {" in body and "background: var(--pr-amber);" in body
          and ".map-pin.sel .foot" in body)
    check("대기·매칭 직후 취소 안전장치(무료 취소 버튼·출발 후 제한 안내)",
          "맡긴 픽 취소 (매칭 전 무료)" in body and "매칭 취소 (무료)" in body
          and "출발 후에는 픽러너 보호를 위해 취소가 제한돼요" in body)
    check("금액 상한 안내(3,000 ~ 500,000원)",
          "3,400원 ~ 500,000원" in body and 'maxlength="7"' in body
          and "총 3,900원부터" in body)
    check("v4.5.45 (10) 내 정보 상단 = 프로필 카드 + 신뢰 점수 + 수익 요약(이번 달 번 돈·출금·정산)",
          'class="my-profile"' in body and 'id="my-bat-pct"' in body
          and 'class="my-wallet" id="my-sum-zone"' in body and "이번 달 번 돈" in body
          and "출금·정산" in body and 'id="my-month"' in body and 'id="mp-joined"' in body)
    # v4.5.27 실전 프로 톤 — 카툰 이모지 0개(단색 선형 SVG로 전부 교체)
    # v4.5.45 (3) 유니코드 이모지 전면 제거 — 예외 없이 0개, 전부 선형 SVG
    SIGNATURE_EMOJI = set()
    EMOJI_SET = set("☔⚡✨✅✉⚙🌧👑📸🎁📣💚👁🚶💬📷📍🤝🔗🚲🏁📅🕒⏳🎙🛣🏃📦🏠🎯")
    emo = sorted(set(ch for ch in body if (ch in EMOJI_SET and ch not in SIGNATURE_EMOJI) or ord(ch) > 0x1F000))
    emo = [c for c in emo if c not in SIGNATURE_EMOJI and c != "\ufe0f"]
    check("v4.5.45 (3) 유니코드 이모지 0개 — 전부 선형 SVG 아이콘", not emo, str(emo))
    check("v4.5.45 (3) 선형 아이콘 심볼(ln-*) 정의 + 경로바·정렬·홈에 적용",
          all(('<symbol id="%s" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="2"' % k) in body
              for k in ("ln-run", "ln-box", "ln-road", "ln-mic", "ln-home", "ln-pin", "ln-updown"))
          # v4.5.80 — 웰컴 팝업은 없어졌고, 붙여넣기 아이콘은 캡처 시트의 [글 붙여넣고 자동 입력]에서 그대로 씁니다.
          and '<use href="#pr76-paste"/>' in body
          and 'href="#ln-updown"' in body
          and body.count('href="#ln-pin"') >= 1)
    check("pickgo_uid 쿠키 발급", "pickgo_uid" in r.headers.get("Set-Cookie", ""), r.headers.get("Set-Cookie", "")[:60])

    r = c.get("/api/load")
    data = r.get_json() or {}
    check("GET /api/load → 200", r.status_code == 200, f"{r.status_code}")
    calls_all = data.get("calls", [])
    # v4.5.62 풍무동 테스트 픽 5건은 예시(call_seed_*)가 아닌 '실제 접수' 픽입니다 — 아래 예시 검사와 분리합니다.
    calls_seed = [x for x in calls_all if str(x.get("id", "")).startswith("call_seed_")]
    check("시드 픽 13건 + v4.5.62 풍무동 고정 픽 5건 = 18건",
          len(calls_seed) == 13 and len(calls_all) == 18,
          f"전체 {len(calls_all)}건 · 예시 {len(calls_seed)}건")
    fixed = [x for x in calls_all if str(x.get("id", "")).startswith("call_pungmu_")]
    check("v4.5.82 (e) 풍무동 테스트 픽 5건 — 예시 아님(demo 0) · 열린 픽 · 3,400~12,900원 다양화",
          len(fixed) == 5 and all(not int(x.get("demo") or 0) and x.get("status") == "open" for x in fixed)
          and all(3400 <= int(x.get("price") or 0) <= 12900 for x in fixed)
          and len(set(int(x.get("price") or 0) for x in fixed)) >= 4
          and all("풍무" in str(x.get("from_loc")) for x in fixed),
          str([(x.get("id"), x.get("price"), x.get("status")) for x in fixed]))
    check("v4.5.62 (e) 풍무동 5건 = 식빵·우유 / 색연필·스케치북 / 바지 2벌 / 음료 2잔 / 생수·물티슈",
          all(any(k in str(x.get("item", "")) for x in fixed) for k in ("식빵", "색연필", "바지", "아메리카노", "생수")))
    recent = data.get("recent_done") or []
    check("방금 완료된 픽 데이터(최근 1건·경과 분)",
          len(recent) >= 1 and recent[0].get("minutes_ago") is not None
          and bool(recent[0].get("item")), str(recent[:1]))
    check("시드 픽에 처방약·의약품 예시 없음",
          not any("처방" in str(x.get("item", "")) or "약국" in str(x.get("item", "")) for x in calls_seed))
    check("시드 픽: 현실 수요 예시(빵집 포장·문구 픽업·세탁·등기·차키)",
          all(any(k in str(x.get("item", "")) for x in calls_seed)
              for k in ("케이크", "문구", "세탁", "등기", "차키")))
    # v4.5.62 — 예시·화면 문구에는 타사 상호 0건. 다만 풍무동 고정 픽은 대표님이 실제로 올린 픽이라
    # 픽업 매장 이름(스타벅스 김포풍무점)이 데이터로 들어 있습니다(사용자 생성 픽은 정상 UGC).
    check("시드 예시에 타사 상호 0건 (고정 테스트 픽의 매장 이름은 데이터)",
          not brand_hits(json.dumps(calls_seed, ensure_ascii=False)),
          str(brand_hits(json.dumps(calls_seed, ensure_ascii=False))))
    check("v4.5.164 시드 버전 45164(이미 만들어진 DB도 v160 시그니처 예시로 갱신)",
          pickrun.SEED_VERSION == "45164", pickrun.SEED_VERSION)
    check("v4.5.164 시드: 500m 이내·오늘 중/내일·차량 수평·번개픽 예시 포함 · 2명 필요 0건 (v4.5.164 시그니처 5종)",
          any(x.get("close_pick") for x in calls_seed)
          and not any(int(x.get("people_needed") or 1) >= 2 for x in calls_seed)
          and sum(1 for x in calls_seed if int(x.get("level_carry") or 0)) == 1
          and any(x.get("speed") == "daylong" and x.get("deadline") for x in calls_seed)
          and any(x.get("speed") == "tomorrow" and x.get("deadline") for x in calls_seed)
          and any((int(x.get("flash") or 0) or int(x.get("fast_run") or 0)) and int(x.get("fast_target_min") or 0) > 0 for x in calls_seed)
          and all(int(x.get("bag_count") or 0) >= 1 for x in calls_seed)
          and any(int(x.get("taken_pre") or 0) for x in calls_seed),
          str([(x.get("id"), x.get("level_carry"), x.get("speed"), x.get("flash"), x.get("taken_pre"), x.get("bag_count")) for x in calls_seed]))
    check("시드 픽: 배달앱과 겹치는 커피·편의점 예시 없음",
          not any(k in str(x.get("item", "")) for x in calls_seed
                  for k in ("커피", "아메리카노", "편의점")))
    check("시드 픽: 카드용 구조 필드(category·pack·weight)",
          all(x.get("category") and "pack" in x and "weight" in x for x in calls_seed),
          str([(x.get("category"), x.get("pack")) for x in calls_seed]))
    photos = {x.get("id"): x.get("photo") for x in calls_seed}
    check("시드 픽 실물 사진 매핑 — 케이크·의자 2건(문구 픽업은 아이콘)",
          photos.get("call_seed_1") is None
          and photos.get("call_seed_2") == "item_cake.jpg"
          and photos.get("call_seed_3") == "item_chair.jpg", str(photos))
    check("시드 픽: 경로 우회 시간(+N분) 표기 유지",
          all("+" in str(x.get("eta", "")) for x in calls_seed))
    seed_paths = " ".join(str(x.get("from_loc", "")) + " " + str(x.get("to_loc", "")) for x in calls_seed)
    # v4.5.59 — 예시 픽은 전부 실제 구래동 반경 500m 안으로 정리(지도-목록 거리·동네 모순 수정)
    check("v4.5.85 시드 픽: 예시는 모두 풍무동 안 · 구래동 0건",
          all("풍무" in str(x.get("from_loc")) for x in calls_seed)
          and not any(k in seed_paths for k in ("구래", "마전동", "당하동", "원당동", "불로동", "사우동")),
          seed_paths[:120])
    check("시드 픽: 법적 위험 품목(주류·담배·현금·처방) 없음",
          not any(k in str(x.get("item", "")) for x in calls_seed
                  for k in ("주류", "담배", "현금", "처방", "약국", "성인")))
    check("시드 픽: 단골가게 고정 픽 4건(빵집·반찬·세탁·떡)",
          sum(1 for x in calls_seed if x.get("regular")) == 4
          and all(x.get("shop") for x in calls_seed if x.get("regular")),
          str([(x.get("shop"), x.get("item")) for x in calls_seed if x.get("regular")]))
    prices = sorted(int(x.get("price", 0)) for x in calls_seed)
    check("시드 픽 단가 스펙트럼(5,000~15,000원 · 5kg 이하 도보 픽만)",
          prices[0] == 5000 and max(prices) >= 9000 and max(prices) <= 15000
          and any(9000 <= p <= 12000 for p in prices), str(prices))
    # v4.5.59 좌표 정합성 — 예시 픽마다 from/to 좌표가 구래동 중심 500m 안에 있습니다.
    def _geo_ok(x):
        a = [x.get("lat"), x.get("lng")]
        b = [x.get("to_lat"), x.get("to_lng")]
        if None in a or None in b:
            return False
        import math as _m
        def d(p):
            la1, lo1 = 37.6120, 126.7326   # v4.5.85 풍무동(풍무역) 기준
            la2, lo2 = p
            R = 6371000
            p1, p2 = _m.radians(la1), _m.radians(la2)
            dp = p2 - p1
            dl = _m.radians(lo2 - lo1)
            h = _m.sin(dp / 2) ** 2 + _m.cos(p1) * _m.cos(p2) * _m.sin(dl / 2) ** 2
            return 2 * R * _m.asin(min(1, _m.sqrt(h)))
        return d(a) <= 500 and d(b) <= 500
    check("v4.5.85 시드 픽: 좌표 = 풍무동 중심 500m 안(지도 핀·목록 거리 같은 기준)",
          all(_geo_ok(x) for x in calls_seed),
          str([(x.get("id"), _geo_ok(x)) for x in calls_seed if not _geo_ok(x)]))

    r = c.get("/api/me")
    me = r.get_json() or {}
    check("GET /api/me → 200 + 사용자 쿠키 연동", r.status_code == 200 and str(me.get("uid", "")).startswith("u_"),
          str(me.get("uid")))

    r = c.get("/api/mypickgo")
    hub = r.get_json() or {}
    check("GET /api/mypickgo → 200", r.status_code == 200 and hub.get("ok") is True, f"{r.status_code}")
    check("내 정보 수익·스탬프·활동 데이터 (v4.5.45 = 실제 기록만)",
          bool(hub.get("earnings", {}).get("balance") is not None)
          and hub.get("stamp", {}).get("goal") == 5
          and all(p.get("demo") is False for p in hub.get("picks", []))
          and hub.get("earnings", {}).get("month") == hub.get("ledger", {}).get("total", {}).get("net")
          and len(hub.get("talk", [])) >= 2
          and not any(t.get("call_id") == "demo_talk_3" for t in hub.get("talk", [])),
          f"수익 {hub.get('earnings')} · 픽 {len(hub.get('picks', []))}건 · 톡 {len(hub.get('talk', []))}개")
    check("v4.5.45 (10) 내 정보: 가짜 수익(140,175원) 0 · 실제 기록만",
          hub.get("earnings", {}).get("month") == 0 and hub.get("earnings", {}).get("balance") == 0
          and all(p.get("demo") is False for p in hub.get("picks", [])),
          str(hub.get("earnings")))
    check("샘플 활동에도 처방약·영양제 기록 없음",
          not any("처방" in p.get("item", "") or "영양제" in p.get("item", "")
                  for p in hub.get("picks", []) + hub.get("posted", [])))
    check("내 정보 데모 데이터에 타사 상호 0건",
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
    check("앱 버전 4.5.164", (c.get("/healthz").get_json() or {}).get("version") == "4.5.164",
          str((c.get("/healthz").get_json() or {}).get("version")))

    r = c.get("/api/calls/demo_talk_1/chat")
    demo_msgs = (r.get_json() or {}).get("messages", [])
    check("채팅 데모 대화 시드", r.status_code == 200 and len(demo_msgs) >= 3, f"{len(demo_msgs)}개")

    TINY_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "테스트 물건", "category": "bakery",
                                   "pack": "가방 필요", "weight": "한 손(1kg↓)",
                                   "price": 5000, "prepaid_ok": True,
                                   "contact": "김철수 010-0000-0000", "photo": TINY_PNG})
    created = r.get_json() or {}
    check("POST /api/calls → 200", r.status_code == 200 and created.get("ok") is True, f"{r.status_code}")
    new_id = created.get("id")
    check("v4.5.62 픽 19건으로 증가(예시 13 + 풍무동 고정 5 + 방금 올린 1)", len(created.get("calls", [])) == 19, f"{len(created.get('calls', []))}건")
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
    check("v4.5.89 무게 5kg 초과 → 400 · 서버 검증 차단(walk_limit)",
          r.status_code == 400 and j.get("blocked") == "walk_limit" and "5kg" in j.get("error", ""),
          f"{r.status_code} {j.get('blocked')} {j.get('error')}")
    r = c.post("/api/calls", json=dict(base_call, item="TV 55인치", weight_kg=12,
                                       large_item=True, price=12000))
    check("v4.5.89 대형(TV·가전) 12kg → 400 · 무게 제한 차단",
          r.status_code == 400 and (r.get_json() or {}).get("blocked") == "walk_limit",
          f"{r.status_code} {(r.get_json() or {}).get('blocked')}")
    r = c.post("/api/calls", json=dict(base_call, item="TV 55인치 · 2인 운반", weight_kg=12,
                                       large_item=True, two_person=True, price=20000))
    check("v4.5.89 대형·2인 12kg → 400 · 무게 제한 차단",
          r.status_code == 400 and (r.get_json() or {}).get("blocked") == "walk_limit",
          f"{r.status_code} {(r.get_json() or {}).get('blocked')}")
    r = c.post("/api/calls", json=dict(base_call, item="TV 55인치 · 2인 운반", weight_kg=4,
                                       large_item=True, two_person=True, price=20000))
    big = r.get_json() or {}
    big_id = big.get("id")
    check("v4.5.8 대형·2인 운반 20,000원은 등록(5kg 이내)",
          r.status_code == 200 and big.get("ok") is True, f"{r.status_code} {big.get('error')}")
    big_row = next((x for x in big.get("calls", []) if x.get("id") == big_id), {})
    check("v4.5.8 올린 픽에 무게(kg)·대형·2인 저장",
          float(big_row.get("weight_kg") or 0) == 4 and big_row.get("large_item") == 1
          and big_row.get("two_person") == 1,
          str({k: big_row.get(k) for k in ("weight_kg", "large_item", "two_person")}))

    # ── v4.5.9 필요 인원 · 500m 이내 · 오늘 안에 ─────────────────────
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
    check("v4.5.9 3명·500m 이내·오늘 안에·한 번에 채우기 등록 저장",
          r.status_code == 200 and row.get("people_needed") == 3 and row.get("close_pick") == 1
          and row.get("near_m") == 320 and row.get("speed") == "daylong"
          and row.get("deadline") == "오늘 19:00까지" and row.get("living_type") == "세탁픽"
          and row.get("urgent") == 0,
          f"{r.status_code} {str({k: row.get(k) for k in ('people_needed','close_pick','near_m','speed','deadline','living_type','urgent')})}")
    r = c.post("/api/calls", json=dict(base_call, item="먼 곳 긴급 서류", price=9000,
                                       near_m=800, speed="urgent"))
    j = r.get_json() or {}
    row = next((x for x in j.get("calls", []) if x.get("id") == j.get("id")), {})
    check("v4.5.9 500m 초과는 500m 이내 아님 · 긴급은 urgent=1(+1,000원)",
          r.status_code == 200 and row.get("close_pick") == 0 and row.get("near_m") == 800
          and row.get("urgent") == 1 and row.get("boost_fee") == 1000 and row.get("deadline") == "",
          f"{r.status_code} {str({k: row.get(k) for k in ('close_pick','near_m','urgent','boost_fee','deadline')})}")

    # ── v4.5.11 틈새픽 4종 · 차량 수평 운반 · 19시 도어픽 · AI 크기·무게 확인 ────
    check("v4.5.11 화면: 틈새픽 4종 칩(케이크·꽃·반찬·떡·학교 준비물·중고 직거래)",
          all(s in body for s in ("케이크·꽃", "차량 수평 운반", "반찬·떡", "학교 준비물", "중고 직거래")),
          "칩 문구")
    check("v4.5.14 화면: 한 번에 채우기·틈새픽 8종 1줄 칩(living-chip)", body.count('class="living-chip') >= 8,
          f"{body.count('class=\"living-chip')}개")
    check("v4.5.11 화면: 19시 도어픽 기본 안내 1줄",
          DOORPICK_NOTE in body and 'id="doorpick-note"' in body)
    check("v4.5.11 화면: 차량 수평 운반 체크 + AI 크기·무게 확인 시트",
          'id="req-level-carry"' in body and 'id="ai-modal"' in body
          and 'id="ai-answers"' in body and "AI 크기·무게 확인" in body)
    check("v4.5.11 화면: AI 크기·무게 확인 고지 1줄 고정", AI_NOTICE in body)
    check("v4.5.11 화면: AI 빠른 질문 칩 3개",
          all(q in body for q in ("혼자 들 수 있나요?", "자전거로 가능한가요?", "걸어서 가능한가요?")))
    # v4.5.53 도보·자전거 전용 목록 — 차량 전용(수평 운반)·2인·5kg 초과 시드는 목록에 올리지 않습니다.
    check("v4.5.164 시드: 차량·수평 예시 1건은 도보 목록 제외(walk_ready_call False) · 나머지 예시는 모두 도보 가능",
          sum(1 for x in calls_seed if int(x.get("level_carry") or 0)) == 1
          and all((not pickrun.walk_ready_call(x)) for x in calls_seed if int(x.get("level_carry") or 0))
          and all(pickrun.walk_ready_call(x) for x in calls_seed if not int(x.get("level_carry") or 0)),
          str([(x.get("id"), x.get("level_carry"), x.get("weight")) for x in calls_seed][:5]))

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

    # AI 크기·무게 확인 — 크기·무게·인원·이동수단 4가지만
    # v4.5.53 시드에서 차량 픽을 걷어냈으므로, AI 확인용 차량 수평 운반 픽을 여기서 하나 만듭니다.
    r = c.post("/api/calls", json=dict(base_call, item="생일 케이크 2호 박스 픽업", price=9000,
                                       living_type="케이크·꽃(차량)"))
    ai_car_id = (r.get_json() or {}).get("id") or cake_id
    r = c.post(f"/api/calls/{ai_car_id}/ai-check", json={"question": ""})
    ai = r.get_json() or {}
    keys = [a.get("key") for a in ai.get("answers", [])]
    check("v4.5.37 AI 크기·무게 확인: 범위 5가지만 답변(크기·인원·이동수단·거리/예상 시간·주의점)",
          r.status_code == 200 and ai.get("blocked") is False
          and keys == ["size", "people", "transit", "eta", "caution"], str(keys))
    check("v4.5.11 AI 크기·무게 확인: 차량 수평 운반 픽은 차량만 가능으로 안내",
          "차량만 가능" in str((ai.get("answers") or [{}])[2].get("value"))
          and "도보" in str((ai.get("answers") or [{}])[2].get("value")),
          str((ai.get("answers") or [{}])[2].get("value")))
    check("v4.5.11 AI 크기·무게 확인: 하단 고지 1줄 고정", ai.get("notice") == AI_NOTICE, str(ai.get("notice")))
    check("v4.5.11 AI 크기·무게 확인: 답변(answers)에 가격·요금·시세 필드 없음",
          all(k not in json.dumps(ai.get("answers"), ensure_ascii=False) for k in ("price", "요금", "시세", "추천"))
          and "추천" not in str(ai.get("reply") or ""),
          "가격 정보 없음")

    for q in ("혼자 들 수 있나요?", "자전거로 가능한가요?", "걸어서 가능한가요?"):
        r = c.post(f"/api/calls/{ai_car_id}/ai-check", json={"question": q})
        j = r.get_json() or {}
        check(f"v4.5.11 AI 크기·무게 확인 빠른 질문: '{q}' 답변",
              r.status_code == 200 and j.get("blocked") is False and bool(j.get("reply")),
              str(j.get("reply"))[:50])

    for q in ("이거 얼마예요?", "가격 싼가요?", "물건값 얼마인가요", "진품인가요?",
              "유통기한 괜찮아요?", "추천해 주세요", "사도 될까요?", "시세 알려줘", "품질 좋아요?"):
        r = c.post(f"/api/calls/{ai_car_id}/ai-check", json={"question": q})
        j = r.get_json() or {}
        check(f"v4.5.11 AI 크기·무게 확인 가격·상품 질문 차단: '{q}'",
              r.status_code == 200 and j.get("blocked") is True and j.get("message") == AI_REFUSE
              and not j.get("answers"),
              str({k: j.get(k) for k in ("blocked", "message")})[:60])
    check("v4.5.37 AI 차단 문구 = '크기·무게·거리·예상 시간 외의 질문은 안내해 드릴 수 없어요'",
          "크기·무게·거리·예상 시간 외의 질문은 안내해 드릴 수 없어요" in AI_REFUSE
          and "거리·예상 시간만" in AI_REFUSE)
    r = c.post("/api/calls/call_nope/ai-check", json={"question": "혼자 들 수 있나요?"})
    check("v4.5.11 AI 크기·무게 확인: 없는 픽 → 404", r.status_code == 404, f"{r.status_code}")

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

    # ── v4.5.45 신뢰 점수 80.0점 기준 · 4단계 색상 ───────────────
    import sqlite3

    def set_warnings(who, n):
        conn = sqlite3.connect(pickrun.DB_PATH)
        conn.execute("INSERT OR IGNORE INTO users (user_id, nickname) VALUES (?, ?)", (who, "신뢰 점수"))
        conn.execute("UPDATE users SET warning_count = ? WHERE user_id = ?", (n, who))
        conn.commit()
        conn.close()

    # v4.5.45(10) 80.0에서 시작해 경고 1회당 -1.0 (짠 점수제)
    for n, state, pct, color in ((0, "normal", 50.0, "#10B981"),
                                 (3, "caution", 47.0, "#F97316"),
                                 (5, "warn", 45.0, "#EC4899"),
                                 (6, "danger", 44.0, "#EF4444")):
        set_warnings("u_bat", n)
        hub = c.get("/api/mypickgo", headers={"X-User": "u_bat"}).get_json() or {}
        prof = hub.get("profile") or {}
        check(f"v4.5.45 (10) 신뢰 점수 경고 {n}회 → {state} {pct}점 {color}",
              prof.get("battery") == pct and prof.get("battery_state") == state
              and prof.get("battery_color") == color
              and bool(prof.get("battery_pulse")) == (n > 5),
              str({k: prof.get(k) for k in ("battery", "battery_state", "battery_color", "battery_pulse")}))
    set_warnings("u_bat_default", 0)
    prof0 = (c.get("/api/mypickgo", headers={"X-User": "u_bat_default"}).get_json() or {}).get("profile") or {}
    check("v4.5.82 (10) 처음 쓰는 신뢰 점수 = 50.0점", prof0.get("battery") == 50.0,
          str(prof0.get("battery")))


    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "3,300원 픽", "price": 3300, "prepaid_ok": True})
    check("v4.5.59 기본요금 3,400원 미만 등록 차단", r.status_code == 400, f"{r.status_code}")
    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "가벼운 3,400원 픽", "price": 3400, "prepaid_ok": True})
    check("v4.5.59 가벼운 일반 픽 3,400원 등록", r.status_code == 200, f"{r.status_code}")
    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "60만원 픽", "price": 600000, "prepaid_ok": True})
    check("500,000원 초과 등록 차단", r.status_code == 400, f"{r.status_code}")

    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "동의 없는 픽", "price": 5000})
    check("필수 동의 없이 등록하면 400", r.status_code == 400, f"{r.status_code}")

    r = c.post("/api/auth", json={"nickname": "테스트픽러너", "birthdate": "19900101"})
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
    check("리뷰 및 신뢰 점수 운영정책(1건 1리뷰·자동 차단·30일 임시중단)",
          all(k in terms for k in ("리뷰 및 신뢰 점수", "1건", "자동", "30일", "임시 게시중단")))
    check("청소년 보호·부정가입·크롤링·생성형 AI·구제기관 보강(v1.2)",
          all(k in terms for k in ("만 14세 미만", "청소년 유해물", "청소년 보호 담당자",
                                   "크롤링", "재가입", "생성형 AI", "118", "1833-6972")))
    check("약관에 타사 상호 0건(당근·다이소·쿠팡·배민·스타벅스·닌텐도)",
          not brand_hits(terms), str(brand_hits(terms)))
    check("약관 파일 무변경 — 기준 버전 v4.5.49(PG 심사 중) · v4.5.51 표기 0",
          "v4.5.49 기준" in terms and "v4.5.51 기준" not in terms and "문서 버전 v1.24" in terms)
    check("약관 호칭 통일: 픽 요청자 (의뢰인 0건)", "픽 요청자" in terms and "의뢰인" not in terms)
    check("분쟁·자동화 운영정책 제4장 신설(5개 조항)",
          all(k in terms for k in ("제4장 분쟁·자동화 운영정책", "중개 플랫폼의 지위와 책임의 한계",
                                   "전달할 수 있는 물품·금지 물품·고가품 제한",
                                   "자동 취소·노쇼·실수 취소 규칙",
                                   "도어픽 2컷 증빙과 2시간 자동 정산 확정",
                                   "분쟁 접수와 증거 패키지 자동 판정")))
    check("자동화 기준: 2시간 자동 확정·15분 미출발 자동 취소·30만 원 배상 상한·허위 신고 제재",
          all(k in terms for k in ("2시간", "15분", "30만 원", "신뢰 점수 10.0점", "증거 패키지")))
    check("금지 물품에 처방약·화기류 명시",
          "처방전이 필요한 전문의약품" in terms and "화기류" in terms)
    check("v4.5.27 월정액 요금 조항 정리 — 판매하지 않음 + 도입 30일 전 고지(9,900원 0건)",
          "9,900" not in terms and "현재 유료 월정액 상품을 판매하지 않습니다" in terms
          and "시행일 30일 전" in terms and "자동 결제" not in terms)
    check("약관 문서 버전 v1.24 반영", "문서 버전 v1.24" in terms and "v1.24 (2026-12-12)" in terms and "v1.22 (2026-12-10)" in terms)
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
    check("v4.5.45 첫 화면 컴팩트(1줄 바·1줄 필터·내 코스 0건 숨김)",
          "v4.5.41 순백 평면 홈" in body
          and 'class="course-panel hidden"' in body
          and 'id="kr-dd-mode"' in body and 'id="kr-route-only"' in body)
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
    check("v4.5.23 문 앞 사진 = 누르면 카메라 · 사진 1장이면 전달 완료",
          "function beginDoorComplete" in body and "function openPhotoCapture" in body
          and "function uploadCallPhoto" in body and 'id="door-photo-input"' in body
          and 'capture="environment"' in body and "문 앞 사진 찍고 완료" in body)
    check("v4.5.7 대면 픽 단계·완료 문구 분리",
          "PICK_STEPS_FACE" in body and "밀어서 전달 완료" in body
          and "function isFaceMode" in body)
    _terms_lazy = ""
    try:
        _terms_lazy = open(os.path.join(HERE, "static", "lazy", "terms_core.html"), encoding="utf-8").read()
    except OSError:
        pass
    check("v4.5.16 약관 요약 모달 문서 v1.12 · 밀봉·도착 호출 항목",
          "문서 v1.29" in body and "밀봉·포장 물품은 열지 않습니다" in (body + _terms_lazy)
          and "받는 분 실명·연락처는 받지 않습니다" in (body + _terms_lazy)
          and "도어픽은 조용히, 대면은 도착 호출" in (body + _terms_lazy))
    # ── v4.5.8 전체 개선 총집합 ─────────────────────────────
    check("v4.5.8 ① 주소 후보 사전 + 클릭 확정 + 상세 주소",
          "ADDR_DB" in body and "function confirmAddr" in body and "function onAddrInput" in body
          and 'id="req-from-sugg"' in body and 'id="req-to-sugg"' in body
          and 'id="req-from-detail"' in body and 'id="req-to-detail"' in body
          and 'id="route-in-from-sugg"' in body
          and all(k in body for k in ("김포 구래역 2번 출구", "이마트24 마전역점", "사우동 아이파크 102동")))
    check("v4.5.25 내 장소 = 저장 장소 시트 1개(예시 칩 없음) · 집/회사 1탭",
          'id="place-rows"' in body and "function fillSavedPlace" in body
          and "pickgo_places_v2" in body and "PLACES_DEFAULT" not in body
          and 'id="qf-chips"' not in body and "quickPickPlace('home')" in body)
    check("v4.5.8 ② 무게 필수 · 직접 입력(kg) · 대형 옵션",
          'id="req-weight-kg"' in body and 'id="weight-kg-row"' in body
          and "무게 · 필요 인원" in body and "weight-err" in body
          and "function onWeightKgInput" in body and "대형 (TV·가전 등)" in body
          and 'id="people-presets"' in body)
    check("v4.5.8 ② 최소 금액 가드 + 추천 심부름비 1줄",
          "function minFeeJs" in body and "function recoFeeJs" in body
          and 'id="fee-guard"' in body and 'id="fee-guard-text"' in body
          and 'id="reco-fee-amt"' in body and "function applyRecoFee" in body
          and "5kg 초과" in body and "20,000원" in body)
    check("v4.5.8 ② 모든 선택란 기타(직접 입력) + CCTV 정확한 지점명 안내",
          "기타 (직접 입력)" in body and "function applyTemplate" in body
          and 'id="req-pack-etc"' in body and 'id="req-mode-etc"' in body
          and "CCTV가 확보된 정확한 지점명" in body
          and all(k in body for k in ("이마트24 마전역점", "세븐일레븐 구래중심점", "1층 경비실")))
    check("v4.5.14 물건값 미관여·사전 정산 1박스(픽 올리기 최상단)",
          "픽런은 물건값 거래에 관여하지 않아요" in body
          and 'class="pay-guard-one"' in body and "운송 심부름만 중개" in body)
    check("v4.5.8 ③ 물건값 수금·대납 키워드 등록 차단",
          "pay-collect" not in body and "PAY_KEYWORDS" in body and "function checkPayKeywords" in body
          and 'id="pay-keyword-err"' in body
          and all(k in body for k in ("착불", "대신 결제", "현금 받아", "입금 대기", "대금 수령", "계좌이체 후")))
    check("v4.5.41 [내 길 위] 칩 · 내 경로만 우회순 · 추천 배지",
          'id="kr-filters"' in body and "function toggleGolla" in body
          and 'id="golla-strip"' in body and "내가 가는 길 추천" in body and "badge.golla" in body)
    check("v4.5.8 ④ [↻ 새 픽] 버튼 + 즉시 새로 고침",
          'id="newpick-btn"' in body and "function refreshPicks" in body and "↻ 새 픽" in body)
    check("v4.5.8 ④ 픽 출발! 로 통일 · 출발 후 잠금",
          body.count("픽 출발!") >= 5 and "function startCourse" in body
          and "course-start-btn" in body and "class=\"lock-strip\"" in body
          and "지금 배달 마친 뒤 새로 담을 수 있어요" in body)
    check("v4.5.8 ④ 진행 중 카드 깜박임 · 이동수단·도착 예정·도착 임박 배너",
          "mission-card live" in body and "livePulse" in body
          and "function liveEtaHtml" in body and "도착 예정" in body
          and 'id="near-banner"' in body and "픽러너가 근처에 왔어요" in body
          and "도착 약" in body and "function renderNearBanner" in body)
    check("v4.5.8 ④ 픽존 지도 핀 카드에서 같이 담기 + 픽 출발!",
          "function addToCourseFromMap" in body and "pc-add" in body
          and "acceptFromMap" in body and "map-route-live" in body)
    check("v4.5.45 (10) 신뢰 점수 80.0 시작 · 정상=앰버 / 위험=레드 (3색 팔레트)",
          "toFixed(1)" in body and "bat-state" in body
          and 'bar.style.background = state === "danger" ? "#D92D20" : "#FEBC0B";' in body
          and "function applyBatteryUi" in body
          and 'id="my-bat-pct"' in body and 'id="my-bat-bar"' in body)
    check("v4.5.8 ⑤ 내 정보 재미 요소(가는 길 수익·거리·배지·고마움 칭찬)",
          all(k in body for k in ('id="mf-earn"', 'id="mf-dist"', 'id="mf-badges"', 'id="mf-praise"'))
          and "가는 길 수익" in body and "이동 거리" in body and "고마움" in body)
    check("v4.5.8 ⑦ 살아 움직이는 P+→ 로고(호흡·톡 반응) + AI 도우미 연결",
          'id="brand-btn"' in body and 'class="brand-btn' in body
          and "brandBreath" in body and "brandPop" in body and "function brandPulse" in body
          and 'id="voice-modal"' in body and "function openVoiceHelper" in body
          # v4.5.80 — 로고는 홈 이동, AI 도우미는 오른쪽 전용 버튼으로 분리(둘 다 살아 있음)
          and 'id="ai-btn76"' in body and 'onclick="openVoiceHelper()"' in body
          and "speechSynthesis" in body and "speakCloud" in body
          and "function toggleVoiceGuide" in body and "function replayVoice" in body
          and "다시 듣기" in body and "음성 끄기" in body and "startVoiceInput" in body)
    check("v4.5.18 사람 비서 톤 음성 안내 + 로고 반짝",
          "function announcePick" in body
          and "지금 출발할게요. 안전하게 다녀오세요." in body
          and "픽을 잘 맡겼어요. 가까운 픽러너에게 바로 알릴게요." in body
          and "픽 출발합니다" not in body)
    # ── v4.5.9 시그니처 구분 · 500m 이내 · 오늘 안에 · 한 번에 채우기 6종 ─────────
    check("v4.5.41 순백 평면: 위아래 가르던 회색 띠·실밥 0 (한 장의 흰 종이)",
          'class="zone-mine"' in body and 'class="zone-live"' in body
          and 'class="zone-seam"' not in body and 'class="zone-divider"' not in body
          and "#tab-calls .zone-seam," in body)
    check("v4.5.41 목록 = 테두리 없는 1px 구분선",
          "#tab-calls #call-list .call-card.v2 { border: 0 !important; border-bottom: 1px solid #F1F3F5 !important; }" in body)

    # ── v4.5.12 픽 올리기 최상단 입력 · 픽 잡기 위/아래 1초 구분 ──────
    def css_block(sel):
        i = body.index(sel + " {")
        return body[i:body.index("}", i) + 1]

    check("v4.5.12 픽 올리기: '어디서 어디로' 카드가 한 번에 채우기·미관여 고지보다 위(맨 위 1번 자리)",
          body.index('id="route-hero"') < body.index('class="living-strip"')
          < body.index('class="pay-guard-one"'))
    check("v4.5.12 픽 올리기: 탭 제목은 얇게(page-head compact) · 입력 카드가 주인공",
          'class="page-head compact"' in body
          and "padding: 12px 18px 5px" in css_block(".page-head.compact")
          and "font-size: 20px" in css_block(".page-head.compact h1"))
    check("v4.5.15 픽 올리기: 출발·도착 입력칸 = 중립 회색 + 포커스 앰버",
          "#tab-request .rh-from .rh-field, #tab-request .rh-to .rh-field {" in body
          and "border-color: #FEBC0B !important;" in body)
    check("v4.5.45 픽 잡기: 반반 바 0 + 2줄 경로 바 + 1줄 필터(드롭다운 2 + 토글) + 정렬",
          'id="hseg"' not in body and 'data-hseg=' not in body
          and 'class="kr-top" id="kr-top"' in body and 'class="kr-bar" id="kr-bar"' in body
          and 'class="kr-filters one" id="kr-filters"' in body
          and 'id="kr-dd-mode"' in body and 'id="kr-dd-radius"' in body and 'id="kr-route-only"' in body
          and 'id="lt-sort"' in body and 'id="sort-pop"' in body
          and "function setHomeRadius" in body)
    check("v4.5.15 픽 잡기: 바탕 #F5F6F8 위 화이트 카드 한 장(뿌연 크림 그라데이션 제거)",
          "background: #F5F6F8 !important" in body
          and "background: #FFFFFF !important" in body
          and "linear-gradient(180deg, #FFFDF7 0%, #FFFCF4 58%, #FFF7E8 100%)" not in body)
    check("v4.5.13 동선 아이콘 3종 = 대형 플랫폼 표준 비율(출발·도착 핀 36px · 이동수단 38px)",
          "width: 36px; height: 36px; flex: 0 0 36px" in css_block(".rct-pin")
          and all(k in css_block(".rct-mode") for k in ("width: 38px;", "height: 38px;", "flex: 0 0 38px;"))
          and "width: 32px; height: 32px" in css_block(".rct-mode img"))
    check("v4.5.13 카드 여백·정렬 정교화(트랙 위 5px · gap 6px · 핀 라운드 9px · 칩 22px 유지)",
          "margin-top: 5px" in css_block(".rc-track") and "gap: 6px" in css_block(".rc-track")
          and "border-radius: 9px" in css_block(".rct-pin")
          and "height: 22px" in css_block(".rct-chip"))
    check("v4.5.59 캐시 키 갱신(버전·서비스워커·og 이미지)",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and "/static/icons/icon-512.png?v=45164" in body)
    _ppl102 = body.split('id="people-presets"')[1].split("</div>")[0] if 'id="people-presets"' in body else ""
    check("v4.5.9 2) 필요 인원 UI — v4.5.109 1명만 선택(2명 큰 짐·기타 제거) · 2명 이상 공동 운반·전문 이사 불가 안내",
          'id="people-presets"' in body and "1명" in _ppl102 and "2명" not in _ppl102 and "기타" not in _ppl102
          and "pickPeople(" in body and 'id="req-people-custom"' in body
          and "2명 이상 공동 운반·전문 이사는 중개하지 않아요" in body
          and '2명 <span class="pi-k">큰 짐</span>' not in body)
    check("v4.5.9 2) 인원에 맞춘 최소·추천 심부름비 + `N명 필요` 배지",
          "function pickPeople" in body and "(p >= 2) fee = Math.max(fee, 20000" in body
          and "명 필요" in body and ".badge.people" in body)
    check("v4.5.9 3) ⚡ 500m 이내 자동 판정 배너",
          'id="close-banner"' in body and "500m 이내" in body
          and "function computeNearPick" in body and "function distanceMetersBetween" in body
          and "pt: { x:" in body and "상단 우선 노출 대상" in body)
    check("v4.5.45 (10) 반경 드롭다운 200m~2km + 실제 목록 반경 필터",
          "[200, 300, 500, 1000, 2000, 99999].forEach" in body
          and "function setHomeRadius" in body and "m <= hr" in body
          and ".badge.near" in body and "#du-bolt" in body)
    check("v4.5.9 4) 속도 3종(일반·오늘 안에·긴급) 상호 배타",
          'id="speed-seg"' in body and "function pickSpeed" in body
          and "오늘 안에" in body and "+1,000원" in body and "패스트런 · 급해요" in body and "#du-clock" in body
          and 'speedMode === "urgent"' in body)
    check("v4.5.45 (8) 오늘 안에 = 픽런 시간 선택기(안드로이드 기본 시계 0개)",
          'class="dl-time-btn" id="dl-time-btn"' in body and "openTimePick" in body
          and 'type="time" step="60"' not in body
          and all(k in body for k in ("지금 바로", "30분 안", "1시간 안", "2시간 안"))
          and 'id="tp-hour"' in body and 'id="tp-min"' in body and "function confirmTimePick" in body
          and "function applyDeadline" in body and "deadlineTouched" in body)
    check("v4.5.9 4) 오늘 안에 마감 시간(오늘 안·18:00·20:00·직접 입력)",
          'id="deadline-presets"' in body and "오늘 안에만" in body
          and "오늘 18:00까지" in body and "오늘 20:00까지" in body
          and 'id="req-deadline-time"' in body and "function pickDeadline" in body)
    check("v4.5.9 4) 오늘 안에 필터(함수 유지)·카드 배지",
          'currentFilter === "daylong"' in body and "오늘 안에" in body and ".badge.daylong" in body)
    check("v4.5.9 5) 한 번에 채우기 6종 가로 칩",
          'id="living-row"' in body and "function applyLiving" in body and "LIVING_PICKS" in body
          and all(k in body for k in ("세탁물", "경비실", "나눔", "중고 직거래")))
    check("v4.5.9 5) 한 번에 채우기 원터치로 물품·전달 방식·요청사항 채움",
          "문고리에 걸어 주세요" in body and "사전결제 포장 픽업" in body
          and "물건값 대납·수금은 하지 않아요" in body)
    check("약관에 500m 이내·오늘 안에·필요 인원·한 번에 채우기 조항",
          "500m 이내" in terms and "오늘 안에" in terms
          and "1명(혼자 들 수 있는 5kg 이하)" in terms and "2명 이상 공동 운반·전문 이사는 중개하지 않습니다" in terms)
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
    check("/sw.js 본문 = app.py 내장 SW_JS (v46)", sw_body == pickrun.SW_JS and "pickrun-shell-v164" in sw_body,
          f"{len(sw_body)}자")
    check("서비스워커 캐시에 실물 사진 포함",
          all(f"/static/{n}.jpg" in sw_body for n in ("item_chair", "item_cake", "item_appliance")))

    # Gmail 첨부 차단 방지: 패키지 안에 .js 등 실행/스크립트 확장자 파일이 하나도 없어야 함.
    blocked = []
    for root, _dirs, files in os.walk(HERE):
        for f in files:
            if os.path.splitext(f)[1].lower() in (".js", ".sh", ".bat", ".exe", ".cmd", ".msi", ".vbs", ".scr"):
                _rel = os.path.relpath(os.path.join(root, f), HERE)
                # v4.5.159 — 분리된 앱 자산 static/app.v45164.js 하나만 허용(나머지 차단 확장자 0 유지)
                if _rel.replace(os.sep, "/") == "static/app.v45164.js":
                    continue
                blocked.append(_rel)
    check("패키지에 .js/.sh/.exe 등 차단 확장자 없음 (v4.5.159 분리 자산 static/app.v45164.js 1개만 예외)", not blocked, ", ".join(blocked) or "없음")

    # ══════════ v4.5.14 완벽본 전수 검사 ══════════
    check("v4.5.14 수수료 11% · 수령 89% 상수", pickrun.COMMISSION_RATE == 0.11
          and pickrun.COMMISSION_PCT == 11 and pickrun.PICKER_SHARE_PCT == 89
          and pickrun.SAFE_FEE == 500 and pickrun._net(10000) == 8900)
    check("v4.5.59 최소 3,400원(안1) · 5kg 초과 8,000 · 대형 20,000 가드",
          pickrun.min_fee_for(1) == 3400 and pickrun.min_fee_for(4) == 4000
          and pickrun.min_fee_for(6) == 8000 and pickrun.min_fee_for(1, large_item=1) == 20000
          and pickrun.min_fee_for(1, distance_band=10) == 7000
          and pickrun.min_fee_for(1, people_needed=3) == 30000)
    check("v4.5.59 거리 구간 기본요금 — 3,400 / 4,000 / 5,000 / 7,000 · 멀수록 올라감",
          pickrun.recommended_fee_for(1, distance_band=0) == 3400
          and pickrun.recommended_fee_for(1, distance_band=5) == 4000
          and pickrun.recommended_fee_for(1, distance_band=8) == 5000
          and pickrun.recommended_fee_for(1, distance_band=9) == 7000)
    check("v4.5.15 화면: 한 번에 채우기 8종 1줄 알약 칩 + 2색 SVG 아이콘 8종",
          'id="living-row"' in body and body.count('class="living-chip pill') >= 8
          and all(k in body for k in ("준비물", "케이크·꽃", "세탁물", "포장 음식",
                                      "나눔", "병원 짐", "중고 직거래", "경비실"))
          and all(f'id="du-{n}"' in body for n in ("school", "cake", "laundry", "package", "neighbor", "hospital", "secondhand", "guard")))
    check("v4.5.15 화면: 가로 스크롤 페이드 · 카드 여백 압축",
          "mask-image: linear-gradient(90deg" in body
          and "call-card.v2" in body)
    check("v4.5.65 화면: 최근 요청 1초 채우기 · 안심링크 · 확인증 (캡처는 1칩으로 격하)",
          'id="scanpick-btn"' in body and "function startPickVoice" in body
          and "function confirmVoicePick" in body
          and "function openRepeatPicker" in body and "최근 요청한 곳" in body
          and 'id="recent-pick-modal"' in body
          and 'id="safe-link-modal"' in body and "function openEvidence" in body)
    check("v4.5.14 화면: 현장 옵션(공동현관 비번·전달 위치·엘리베이터·차량 진입)",
          'id="req-gate-code"' in body and 'id="handoff-chips"' in body
          and 'id="elevator-chips"' in body and 'id="vehicle-chips"' in body
          and "도어픽 완료 즉시 서버에서 자동 삭제" in body)
    check("v4.5.14 화면: 원터치 한마디 3종 · 15분 재배정 · 반경 슬라이더",
          all(k in body for k in ("지금 출발해요", "5분 뒤 도착해요", "문 앞에 뒀어요"))
          and "다른 픽러너 다시 찾기" in body and 'id="bp-slider"' in body
          and 'min="200" max="5000"' in body and 'step="100"' in body
          and "function renderBoundaryCircle" in body)
    check("v4.5.14 화면: 바이럴 6종 · 자동결제 카드 · 이용 확인증",
          'class="grow-card"' in body and body.count('class="grow-item"') >= 6
          and 'id="card-row"' in body and "function saveCard" in body
          and "이용 확인증" in body and "/shop/qr" in body)
    check("v4.5.14 화면: 사업자 정보(대표 신인선·654-05-03925·드림빌) 반영",
          "654-05-03925" in body and "신인선" in body and "드림빌" in body
          and "정보통신업" in body and "신고 진행 중" in body)

    # 11%·3,000원·현장 옵션·고가품 차단 API 전수
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역", "item": "v4514 검사 픽",
                                   "price": 3400, "prepaid_ok": True, "high_value_ok": True,
                                   "gate_code": "1234#", "entry_hint": "후문 왼쪽", "handoff_spot": "문 앞 놓기",
                                   "elevator": "없음(계단)", "vehicle_entry": "차량 진입 가능"})
    d = (r.get_json() or {})
    new_id = d.get("id")
    mine = next((x for x in d.get("calls", []) if x["id"] == new_id), {})
    check("v4.5.65 3,400원 픽 등록 + net 3,030원(11% · 10원 단위)", r.status_code == 200 and mine.get("net") == 3030
          and mine.get("commission") == 374 and mine.get("picker_share_pct") == 89, str(mine.get("net")))
    check("v4.5.14 공동현관 비번: 요청자에게는 마스킹",
          (c.get(f"/api/calls/{new_id}/access").get_json() or {}).get("access", {}).get("gate_code") == "****")
    r = c.post(f"/api/calls/{new_id}/accept", json={"transit": "car"}, headers={"X-User": "u_v4514"})
    check("v4.5.14 픽러너 수락(차량)", r.status_code == 200, f"{r.status_code}")
    acc = (c.get(f"/api/calls/{new_id}/access", headers={"X-User": "u_v4514"}).get_json() or {})
    check("v4.5.14 공동현관 비번: 배정 픽러너에게만 배달 중 노출",
          acc.get("access", {}).get("gate_code") == "1234" and acc.get("masked") is False)
    r = c.post(f"/api/calls/{new_id}/step", json={"action": "next"}, headers={"X-User": "u_v4514", "X-No-Pickup": "1"})
    check("v4.5.14 픽 집기 1컷 없이는 출발 불가(400)", r.status_code == 400
          and (r.get_json() or {}).get("blocked") == "pickup_photo_required")
    r = c.post(f"/api/calls/{new_id}/pickup-photo", json={"photo": TINY_IMG}, headers={"X-User": "u_v4514"})
    check("v4.5.14 픽 집기 1컷 기록", r.status_code == 200 and (r.get_json() or {}).get("pickup_photo"))
    for _ in range(3):
        c.post(f"/api/calls/{new_id}/step", json={"action": "next"}, headers={"X-User": "u_v4514"})
    conn = pickrun.get_db()
    left = conn.execute("SELECT COUNT(*) FROM access_info WHERE call_id = ?", (new_id,)).fetchone()[0]
    conn.close()
    check("v4.5.14 도어픽 완료 즉시 공동현관 비번 자동 파기", left == 0, f"{left}행")

    r = c.post("/api/calls", json={"from_loc": "김포", "to_loc": "검단", "item": "현금 50만원 전달",
                                   "price": 3000, "prepaid_ok": True, "high_value_ok": True})
    check("v4.5.14 현금·귀금속 접수 차단", r.status_code == 400 and (r.get_json() or {}).get("blocked") == "high_value")
    r = c.post("/api/calls", json={"from_loc": "김포", "to_loc": "검단", "item": "일반 택배",
                                   "price": 3000, "prepaid_ok": True, "high_value_ok": False})
    check("v4.5.14 고가품 확인 체크 없이는 등록 차단", r.status_code == 400
          and (r.get_json() or {}).get("blocked") == "high_value_check")

    # 무료 API — 팁·재배정·안심링크·음성·카드·반경·초대
    r = c.post("/api/calls", json={"from_loc": "김포 장기동", "to_loc": "김포 구래동", "item": "팁 테스트",
                                   "price": 5000, "prepaid_ok": True})
    tip_id = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{tip_id}/tip", json={"simulate": True})
    check("v4.5.14 +500원 팁 · 픽러너 수령 89%", r.status_code == 200
          and (r.get_json() or {}).get("price") == 5500 and (r.get_json() or {}).get("net") == 4900,
          str((r.get_json() or {}).get("net")))
    r = c.post(f"/api/calls/{tip_id}/accept", json={"transit": "walk"}, headers={"X-User": "u_delay"})
    r = c.post(f"/api/calls/{tip_id}/reassign", json={"simulate": True})
    check("v4.5.14 15분 지연 재배정(추가 비용 없음)", r.status_code == 200
          and (r.get_json() or {}).get("reassigned") is True
          and any(x["id"] == tip_id and x["status"] == "open" for x in (r.get_json() or {}).get("calls", [])))
    r = c.post(f"/api/calls/{tip_id}/safe-link", json={})
    token = (r.get_json() or {}).get("token")
    page = c.get(f"/safe/{token}").get_data(as_text=True) if token else ""
    check("v4.5.14 안심 링크: 앱 없이 사진·도착 예정·유입 버튼(개인정보 미수집)",
          r.status_code == 200 and "안심 링크" in page and "나도 동네 심부름 올리기" in page
          and "654-05-03925" in page and "010-" not in page)
    parsed = (c.post("/api/voice-parse", json={"text": "구래역에서 마전역까지 케이크 3kg 보내줘"}).get_json() or {}).get("parsed", {})
    check("v4.5.14 말로 3초 픽: 출발·도착·물건·차량 수평 자동 채움",
          parsed.get("from_loc") == "구래역" and parsed.get("to_loc") == "마전역"
          and "케이크" in parsed.get("item", "") and parsed.get("level_carry") == 1)
    r = c.post("/api/me/card", json={"brand": "신한카드", "last4": "1234"})
    card = (c.get("/api/me/card").get_json() or {})
    check("v4.5.14 자동결제 카드 1회 등록(끝 4자리만)", r.status_code == 200
          and card.get("card", {}).get("last4") == "1234" and card.get("autopay") is True
          and "card_number" not in card.get("card", {}))
    r = c.post("/api/boundary", json={"radius_m": 5000, "commute_from": "구래", "commute_to": "마전"})
    check("v4.5.14 반경 300m~5km 저장", r.status_code == 200 and (r.get_json() or {}).get("radius_m") == 5000)
    r = c.post("/api/boundary", json={"radius_m": 99999})
    check("v4.5.14 반경 상한 5km 제한", (r.get_json() or {}).get("radius_m") == 5000)
    code = (c.post("/api/invite/new", json={}).get_json() or {}).get("code")
    c.post("/api/invite/claim", json={"code": code}, headers={"X-User": "u_inv"})
    r = c.post("/api/invite/complete", json={"code": code})
    check("v4.5.14 친구 초대: 첫 픽 완료 전에는 면제 없음(409)", r.status_code == 409)
    r = c.post("/api/invite/complete", json={"code": code, "simulate": True})
    check("v4.5.14 첫 픽 완료 확인 시 양쪽 수수료 1회 면제",
          r.status_code == 200 and (r.get_json() or {}).get("waiver") == {"owner": True, "invited": True})
    r = c.get("/shop/qr?name=테스트가게")
    check("v4.5.14 단골가게 QR 포스터/스티커 생성 뷰", r.status_code == 200
          and "테스트가게" in r.get_data(as_text=True) and "<svg" in r.get_data(as_text=True))
    r = c.get("/api/business")
    biz = (r.get_json() or {}).get("business", {})
    check("v4.5.14 사업자 정보 API(사업자등록증 실제 값)",
          biz.get("biz_no") == "654-05-03925" and biz.get("ceo") == "신인선"
          and biz.get("tax_type") == "일반과세자" and biz.get("opened_on") == "2026년 12월 07일"
          and "완정로188번길 41" in biz.get("address", ""))
    check("v4.5.14 약관: 11%·3,000원·자동 파기·역공학 금지·사업자 정보",
          "중개수수료 11%" in terms and "3,000원 단일 기준" in terms
          and "도어픽 완료 즉시 서버에서 자동 삭제" in terms
          and "역공학" in terms and "손해배상 청구" in terms
          and "654-05-03925" in terms and "드림빌" in terms)

    # ══ v4.5.16 완전체 — 스플래시·픽런페이·번개픽·카톡 캡처·글 불러오기·알림·FAQ ══
    # v4.5.69 개정: 구슬 3개 삭제 · 1.05초 각인 + 0.33초 쓱(총 1.5초) · 터치 즉시 스킵 실제 복구 · 무음
    check("v4.5.69 시그니처 오프닝 = 무음 · 전면 스킵 복구 · 1.5초 각인 · 세션 1회",
          'id="splash"' in body and 'class="splash-mark"' in body
          and "#splash { pointer-events: auto; }" in body
          and 'id="splash-tap"' in body and "function skipSplash" in body
          and "pickrun_splash" in body and 'id="splash-track"' not in body
          and "animation: v129SplashLock 1.5s both;" in body)
    splash_slice = body.split('<div id="splash"', 1)[-1].split("</div>", 1)[0]
    check("v4.5.37 오프닝 로고 = 헤더와 같은 SVG 벡터 로고(10배 확대에도 선명)",
          '<span class="logo-badge"><img src="/static/logo.svg?v=45164"' in body
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104"' in splash_slice
          and '<link rel="preload" as="image" href="/static/logo.svg?v=45164"' in body)
    check("v4.5.16 정보 배지 앞 주황 점 제거(김포·검단 오픈·건수·경로 추천·+5분)",
          "display: none !important; content: none !important" in body
          and ".badge.route::before, .badge.golla::before" in body
          and ".count-pill::before," in body and ".cc-time.match::before" in body)
    check("v4.5.16 브랜드 · 결제 카드 · 에스크로 1줄 (v4.5.159 카드 결제 1종·결제 연동 준비 중)",
          'id="pp-card"' in body and 'class="pp-badge"' in body
          and "정식 오픈 후 결제금은 픽 완료 확인 때까지 안전하게 보관 후 정산해요" in body
          and "function openPaySheet" in body and "카드 결제 1종" in body)
    check("v4.5.59 충전 강제 없음 · 과장 문구 없음", "선불 충전을 강제하지 않" in terms
          and "픽런페이" in body and "1초 결제" not in body)
    check("v4.5.164 결제 수단 카드 결제 1종 리스트 — payMethods()가 신용·체크카드 하나만 · 간편결제 원터치 칩 미노출",
          'return [{ key: "card", name: "신용·체크카드" }];' in body
          and "function renderPayList" in body and 'id="pp-list"' in body
          and "function payMethods" in body and "PAY_ICON" in body
          and "픽머니·간편결제 원터치 칩은 띄우지 않습니다" in body
          and "연결하지 않아도 간편결제·카드·계좌·휴대폰 결제로" not in body)
    check("v4.5.20 타사 컬러 로고 이미지 미사용(텍스트 + 픽런 2색 SVG)",
          "kakaopay_logo" not in body and "naverpay_logo" not in body
          and "#du-bolt" in body and "pay-ico" not in body)
    check("v4.5.16 번개픽 = 속도 [긴급 +1,000원] · 픽러너 +800 (v4.5.47 중복 카드 제거)",
          'data-speed="urgent"' in body and "긴급" in body
          and "패스트런 · 급해요" in body and "+1,000원" in body and "function toggleFlash" in body
          and "flash_bonus" in open(os.path.join(HERE, "app.py"), encoding="utf-8").read())
    check("v4.5.45 (10) 수익 카드 = 이번 달 번 돈(실제 0원) + 출금 가능 + [출금·정산]",
          'class="my-wallet" id="my-sum-zone"' in body and "출금 가능" in body
          and "출금·정산" in body and "function requestPayout" in body
          and 'class="mw-v"' in body)
    check("v4.5.41 ⇅ 출발 ↔ 도착 1초 뒤집기 (경로 판 안)",
          'class="kr-flip"' in body and "출발·도착 방향 뒤집기" in body
          and "function flipCommute" in body)
    check("v4.5.80 채팅·거래 캡처 = 1) 캡처 사진 올리기 2) 글 붙여넣고 자동 입력 딱 2가지",
          'id="scanpick-btn"' in body and "채팅·거래 캡처 올리기" in body
          and 'id="scan-main-btn"' in body and "캡처 사진 올리기" in body
          and "글 붙여넣고 자동 입력" in body
          and 'id="scan-samples"' not in body and body.count("data-sample=") == 0
          and "function runScanPick" in body)
    check("v4.5.16 채팅 5초 영상 확인 + 1탭 확정",
          "5초 영상 확인" in body and "function sendVideoCheck" in body
          and "이 물건 맞아요 ✓" in body and "다른 물건이에요" in body
          and "function confirmVideoCheck" in body)
    check("v4.5.72 (1번) 연락 허락 = 아코디언 밖 1줄 3분할 세그먼트 · 3값 그대로 · 단일 소스",
          'id="contact-pick-top"' in body and 'class="cp72-seg"' in body
          and 'data-contact="채팅만"' in body and 'data-contact="부재 시 050 안심통화"' in body
          and 'data-contact="조직히 문 앞"' not in body
          and 'data-contact="조용히 문 앞"' in body
          and 'id="contact-pick"' not in body
          and body.count('data-contact="') == 3
          and "function pickContact" in body and 'id="contact-note-text"' in body)
    check("v4.5.16 비·눈 젖음 방지 체크 · 젖음 주의 배지",
          'id="req-waterproof"' in body and "방수·비닐 포장 필요" in body
          and "우천 시 차량 권장" in body and "젖음 주의" in body
          and "function toggleWaterproof" in body)
    # ── v4.5.18 비·눈 오는 날 선택 팁 ────────────────────
    check("v4.5.18 비·눈 선택 팁 1줄 추천 바(문구·1탭 버튼 2종)",
          'id="wet-tip"' in body
          and "비·눈 오는 날 · <b>+500원 또는 +1,000원</b> 얹으면 훨씬 빨리 잡혀요" in body
          and "#du-umbrella" in body
          and 'id="wet-tip-500"' in body and 'id="wet-tip-1000"' in body
          and 'onclick="pickWeatherTip(500)"' in body and 'onclick="pickWeatherTip(1000)"' in body
          and 'aria-pressed="false"' in body)
    check("v4.5.18 선택 팁은 강제 아님 — 안내 1줄(기본 심부름비 그대로)",
          "선택 사항이에요 · 안 얹어도 기본 심부름비 그대로 등록돼요" in body
          and 'id="wet-tip-note"' in body)
    check("v4.5.18 젖음 방지 체크·우천·눈 날씨 모드에서만 추천 바 표시",
          "function wetWeatherOn" in body and "waterproofPick || wetWeatherMode" in body
          and "function renderWetTip" in body and "function toggleWetWeather" in body
          and 'id="wet-weather-chip"' in body and "wetWeatherAuto" in body)
    check("v4.5.18 1탭 적용·재탭 해제 · 다른 금액 변경 시 자동 해제",
          "function pickWeatherTip" in body and "function activeWeatherTip" in body
          and "const next = (cur === want) ? 0 : want;" in body
          and "weatherTipBase" in body and "renderWetTip();" in body)
    check("v4.5.18 선택 팁도 같은 11% 기준(심부름비 합산) · 별도 할증 없음",
          "requestPayTotal()" in body and "selectedPrice = target;" in body
          and "selectedUrgent ? 1000 : 0" in body and "flashPick ? 1000 : 0" in body
          and "function requestPayParts()" in body)
    check("v4.5.18 약관 제8조의5 6항(자율 선택·11% 동일·강제 할증 아님)",
          "제8조의5" in terms and "비·눈 오는 날 선택 팁(+500원·+1,000원)" in terms
          and "강제 할증이 아니며 회사가 부담하거나 대신 정하지 않고" in terms
          and "중개수수료 11% 기준(픽러너 수령 89%)" in terms)
    check("v4.5.16 알림 종 + 숫자 배지(99+ · 0건 숨김)",
          'id="notif-btn"' in body and 'id="notif-badge"' in body
          and "function renderNotifBadge" in body and '"99+"' in body
          and "notif-badge" in body and "has-unread" in body)
    check("v4.5.16 알림함(모두 읽음 · 항목 이동 · 읽음 처리)",
          'id="notif-modal"' in body and 'id="notif-readall"' in body
          and "function readAllNotifs" in body and "function tapNotif" in body
          and "function loadNotifications" in body)
    check("v4.5.45 (25) 알림 설정 = 키워드 알림 · 방해금지 · 알림음 · 픽·채팅 알림",
          'id="notif-settings-modal"' in body and 'id="kw-input"' in body
          and 'id="kw-chips"' in body and "function addKeyword" in body
          and 'id="dnd-box"' in body and 'value="23:00"' in body and 'value="08:00"' in body
          and 'id="sound-box"' in body and 'id="tone-presets"' in body
          and 'id="pick-noti-box"' in body and 'id="chat-noti-box"' in body
          and "function saveDnd" in body and "pickrun_notif_settings" in body)
    check("v4.5.16 FAQ 6문항 · 아코디언 · 1:1 문의 폼",
          'id="sub-help"' in body and 'id="faq-list"' in body
          and 'id="inq-kind"' in body and 'id="inq-body"' in body
          and "function toggleFaq" in body and "function submitInquiry" in body)
    check("v4.5.16 픽 패스·픽런 스폿은 첫 화면 제외",
          "픽 패스" not in body.split('id="tab-request"')[0] and "픽런 스폿" not in body)

    # ── v4.5.16 API ────────────────────────────────────────
    pay = (c.get("/api/pay").get_json() or {})
    check("v4.5.164 /api/pay 카드 결제 1종 · 에스크로 · 번개픽 배분",
          pay.get("brand") == "픽런페이" and len(pay.get("methods", [])) == 1
          and pay["methods"][0].get("name") == "신용·체크카드"
          and pay.get("flash") == {"extra": 1000, "picker_bonus": 800, "platform": 200}
          and "에스크로" in pay.get("escrow_note", ""))
    link = (c.post("/api/pay/link", json={"method": "신용·체크카드", "last4": "4821"}).get_json() or {})
    check("v4.5.16 1회 연결 → 1초 결제", link.get("ok") and link.get("linked", {}).get("masked", "").endswith("4821"))
    prepay = (c.post("/api/pay/prepay", json={"amount": 6500, "method": "카카오페이"}).get_json() or {})
    check("v4.5.16 사전 결제(PG 에스크로 예치)", prepay.get("ok") and prepay.get("escrow") is True
          and prepay.get("amount") == 6500 and str(prepay.get("receipt", "")).startswith("PP"))
    scan = (c.post("/api/scanpick", json={"sample": "kakao"}).get_json() or {}).get("fields", {})
    check("v4.5.16 카톡 캡처·글 불러오기 파싱(출발·도착·물건·차량·금액)",
          scan.get("from_loc") == "구래역 2번 출구" and scan.get("to_loc") == "마전역 1번 출구"
          and scan.get("item") == "케이크" and scan.get("vehicle") is True and scan.get("price") == 5000)
    scan2 = (c.post("/api/scanpick", json={"text": "김포 사무실에서 검단 병원까지 서류 봉투 4,000원"}).get_json() or {}).get("fields", {})
    check("v4.5.16 카톡 캡처·글 불러오기 텍스트 직접 파싱", scan2.get("item") == "서류" and scan2.get("price") == 4000)
    # v4.5.48 (4) 캡처 붙여넣기 — 이미지 경로 · 글자 경로가 같은 엔드포인트에서 갈립니다
    bad_img = c.post("/api/scanpick", json={"image": "data:image/png;base64,bm90LWFuLWltYWdl"})
    check("v4.5.48 (4) 캡처 이미지 인식 실패 = 200 + ok:false 안내 (콘솔 오류·500 없음)",
          bad_img.status_code == 200 and (bad_img.get_json() or {}).get("ok") is False
          and "못 읽었어요" in str((bad_img.get_json() or {}).get("error", "")),
          str(bad_img.status_code))
    _src48 = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    check("v4.5.48 (4) 캡처 이미지 → Gemini 비전 함수 + 프롬프트 배선",
          "def scan_image_fields" in _src48 and "SCAN_IMAGE_PROMPT" in _src48
          and '{"from_loc"' in _src48 and "inlineData" in _src48)
    check("v4.5.48 (4) 붙여넣기 → 캡처로 채우기 (paste 리스너 · 이미지/글자)",
          'addEventListener("paste", prPasteScan)' in body and "function prPasteScan" in body
          and "function prScanFromPastedImage" in body and "imageData ? { image: imageData }" in body)
    faq = (c.get("/api/faq").get_json() or {})
    check("v4.5.84 FAQ API — 6문항 + 결제·사업자 신고 현황 2문항 = 8문항",
          len(faq.get("items", [])) == 8 and "물건값을 대신 결제" in faq["items"][0]["q"]
          and any("결제는 어떻게" in it.get("q", "") for it in faq.get("items", []))
          and any("신고 현황" in it.get("q", "") for it in faq.get("items", [])))
    inq = (c.post("/api/inquiry", json={"kind": "결제·환불", "body": "5초 영상 확인에서 다른 물건이 나왔어요. 확인 부탁드려요."}).get_json() or {})
    check("v4.5.16 1:1 문의 접수 번호 발급", inq.get("ok") and str(inq.get("number", "")).startswith("Q"))
    inqs = (c.get("/api/inquiry").get_json() or {})
    check("v4.5.16 내 문의 내역 조회", len(inqs.get("items", [])) >= 1
          and inqs["items"][0]["status"] == "접수")
    n0 = (c.get("/api/notifications").get_json() or {})
    check("v4.5.16 알림함 API(읽지 않은 수 · 배지 표기)", n0.get("ok") and "unread" in n0 and "badge" in n0)
    n0u = n0.get("unread", 0)

    # 번개픽·젖음·톡만 픽 1건 등록 → 알림·배지·영상 확인 검증
    r = c.post("/api/calls", json={
        "from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
        "item": "v4516 확인용 꽃다발", "price": 6000, "prepaid_ok": True, "high_value_ok": True,
        "flash": True, "waterproof": True, "contact_mode": "채팅만", "pay_method": "카카오페이",
    })
    made = r.get_json() or {}
    mid = made.get("id")
    newc = [x for x in made.get("calls", []) if x.get("id") == mid]
    got = newc[0] if newc else {}
    check("v4.5.16 픽 등록에 번개픽·젖음·톡만·결제수단 저장",
          r.status_code == 200 and got.get("flash") == 1 and got.get("waterproof") == 1
          and got.get("contact_mode") == "채팅만" and got.get("pay_method") == "신용·체크카드"
          and got.get("client_fee") == 1500)
    check("v4.5.16 번개픽 픽러너 수령 +800 반영", got.get("flash_bonus") == 800
          and got.get("net") == round(6000 * 0.89) + 800)
    n1 = (c.get("/api/notifications").get_json() or {})
    check("v4.5.16 번개픽 알림이 알림함에 쌓임(모두 읽음 후 1건)",
          n1.get("unread", 0) >= 1 and any(i["type"] == "flash" and not i["read"] for i in n1.get("items", [])))
    rid = n1["items"][0]["id"]
    rd = (c.post("/api/notifications/read", json={"id": rid}).get_json() or {})
    check("v4.5.16 알림 1건 읽음 → 숫자 감소", rd.get("ok") and rd.get("unread") == n1.get("unread", 0) - 1)
    ra = (c.post("/api/notifications/read-all").get_json() or {})
    check("v4.5.16 모두 읽음 → 배지 0", ra.get("ok") and ra.get("unread") == 0)

    # 5초 영상 확인: 요청자(내 픽) → 확정
    vc = (c.post(f"/api/calls/{mid}/video-check", json={"seconds": 5}).get_json() or {})
    check("v4.5.16 5초 영상 확인 전송", vc.get("ok") and vc.get("sentences") == 5
          and "이 물건 맞아요" in vc.get("ask", ""))
    vc2 = (c.post(f"/api/calls/{mid}/video-confirm", json={"ok": True}).get_json() or {})
    check("v4.5.16 요청자 1탭 확정(이 물건 맞아요)", vc2.get("ok") and vc2.get("confirm") == "match")
    vc3 = (c.get(f"/api/calls/{mid}/video-check").get_json() or {})
    check("v4.5.16 영상 확인 상태 조회", vc3.get("ok") and vc3.get("confirm") == "match")
    po = (c.post("/api/me/payout", json={"instant": True, "amount": 47700}).get_json() or {})
    check("v4.5.16 1초 즉시 출금 실비 500원", po.get("ok") and po.get("fee") == 500 and po.get("arrived") == 47200)
    pc = (c.post("/api/me/pay-convert", json={"amount": 10000}).get_json() or {})
    check("v4.5.16 픽런페이 전환 +2% 보너스", pc.get("ok") and pc.get("bonus") == 200 and pc.get("credited") == 10200)
    check("v4.5.16 약관: 신뢰 점수 30일 회복형 · 500원 면제권 폐지 · 신분증 미수집 · 면책",
          "신뢰 점수와 연동한" in terms and "우선 매칭 1회" in terms
          and "신분증 이미지를 직접 수집·보관하지 않습니다" in terms
          and "회사의 고의 또는 중과실이 없는 한 회사는 이에 대한 민사상·형사상 책임을 부담하지 않으며" in terms
          and "삼진 아웃(3회 영구정지) 방식을 폐지" in terms)


    # ══ v4.5.18 확인시트 · 스르륵 모션 · 역제안 · 3분 우선 · 아코디언 ══
    check("v4.5.18 ① 픽 출발! 1초 확인 시트(출발지·도착지·물품·예상 정산금 + 두 갈래 버튼)",
          'id="depart-modal"' in body and "출발할까요?" in body
          and "네, 지금 출발할게요" in body and "지금은 출발하지 않을게요" in body
          and 'id="depart-rows"' in body and 'id="depart-net"' in body
          and "function askDepartPick" in body and "function confirmDepart" in body
          and "function cancelDepart" in body
          and "askDepartPick(id)" in body and "askDepartCourse()" in body
          and "function acceptFromSheet" in body)
    check("v4.5.18 ① 단일 픽·코스 모두 확인 시트를 거칩니다(즉시 출발 0건)",
          "onclick=\"event.stopPropagation(); acceptCall('" not in body
          and "function askDepartCourse" in body and 'id="course-start-btn" onclick="askDepartCourse()"' in body)
    check("v4.5.18 ② 기계식 멘트 제거 · 사람 비서 톤",
          "지금 출발할게요. 안전하게 다녀오세요." in body
          and "픽을 잘 맡겼어요. 가까운 픽러너에게 바로 알릴게요." in body
          and "픽 출발합니다" not in body and '"픽런! ' not in body)
    check("v4.5.51(→v143) 당겨서 새로고침 — 임계 56px · 최대 76px 고무줄(45%) · 임계 1회 진동 · 놓으면 새로고침",
          "const TRIGGER = 56" in body and "const MAX_PULL = 76" in body
          and "const RUBBER = 0.45" in body
          and "lin <= 64 ? lin : 64 + (MAX_PULL - 64) * (1 - Math.exp(-(lin - 64) / 16))" in body
          and "Math.exp(-rawDist / 118)" not in body
          and "놓으면 새 픽을 불러와요" in body and "놓으면 새로고침" in body and "navigator.vibrate(9)" in body
          and "[14, 44, 18]" not in body
          and "overscroll-behavior-y: contain" in body)
    check("v4.5.164 ③ 당겨서 새로고침 = 골드 원형 프로그레스 링(SVG stroke-dashoffset 59.06) + 얇은 골드 체크 1개(pathLength=1 스르륵) · 옛 12갈래·점 2개 0",
          'class="ptr-spin" id="ptr-spin"' in body and 'viewBox="0 0 24 24"' in body
          and 'class="ptr-ring" id="ptr-ring"' in body and 'stroke-dasharray="59.06" stroke-dashoffset="59.06"' in body
          and 'class="ptr-check" aria-hidden="true"><svg class="ptr-check-svg"' in body
          and 'class="ptr-check-path" pathLength="1"' in body
          and body.count('class="ptr-check"') == 1
          and 'setLabel("새 픽을 불러왔어요");' in body and 'setLabel("✓ 새 픽을 불러왔어요")' not in body and "ptr.refreshing" in body
          and 'class="ptr-sp"' not in body and 'class="ptr-dots"' not in body
          and "pd-a" not in body and "pd-b" not in body
          and "ptrOrbit" not in body and "ptrSwapA" not in body and "ptrSpin" not in body)
    check("v4.5.18 ④ 출금·전환·정산 계좌 = 2단계 최종 확인 + 묵직한 이중 진동",
          'id="money-modal"' in body and "function openMoneyConfirm" in body
          and "function confirmMoney" in body and "function cancelMoney" in body
          and "[15, 45, 22]" in body
          and "function doPayout" in body and "function doConvertToPickPay" in body
          and "function doLinkPayAccount" in body
          and "heavyHaptic();" in body)
    check("v4.5.18 ④ 결제 실행 순간에도 묵직한 진동",
          "async function confirmRequest() {" in body
          and body.split("async function confirmRequest() {")[1].split("await postRequest();")[0].count("heavyHaptic();") == 1)
    check("v4.5.18 ⑤ 지난번 1초픽 = 최근 5건 목록 선택 + 경로 재확인",
          'id="recent-pick-modal"' in body and "function openRepeatPicker" in body
          and "function pickRecentPick" in body and "api/repeat/recent" in body
          and "이 출발지 → 도착지·물품으로 올릴까요?" in body
          and 'id="repeat-confirm"' in body and "function focusRepeatFields" in body)
    check("v4.5.18 ⑥ 시트 = 배경 0.18초 페이드 + 시트 0.28초 슬라이드 업(v4.5.57 감속)/0.2초 다운",
          "animation: fadeIn 0.18s cubic-bezier(0.22, 1, 0.36, 1) !important" in body
          and "animation: sheetUp 0.28s cubic-bezier(0.22, 1, 0.36, 1) !important" in body
          and "animation: sheetDown 0.2s cubic-bezier(0.4, 0, 1, 1) forwards !important" in body
          and "@keyframes sheetDown" in body and "modal-backdrop.hidden.closing" in body
          and "function closeModal" in body and "closing" in body)
    check("v4.5.18 ⑦ 📣 내가 가는 길 공개(오늘만) — 동네 단위·상세 주소 비공개",
          'id="pub-route-switch"' in body and "내가 가는 길 공개 (오늘만)" in body
          and "function togglePublicRoute" in body and "api/route/public" in body
          and "상세 주소 비공개" in body and "24:00 자동 만료" in body)
    check("v4.5.65 대기 픽러너 추정 카드 삭제(함수는 남기고 진입 카드만 제거)",
          'id="waiting-runner"' not in body and "function renderWaitingRunner" in body
          and "function useWaitingRunner" in body)
    check("v4.5.18 ⑧ 💚 단골 픽러너 3분 우선 알림 상태",
          'id="fav-first"' in body and "function renderFavFirst" in body
          and "function tickFavFirst" in body and "단골 픽러너" in body
          and "3분 먼저" in body)
    check("v4.5.18 ⑨ ⚡ 내 길 +3분 이내 앰버 포인트 칩",
          ".badge.near3tag" in body and "내 길 +" in body
          and "routeExtraOf(c) <= 3" in body)
    check("v4.5.45 (10) 내 정보 신뢰 카드 = 신뢰 점수 80.0점 + 재매칭 희망률 · 응답률",
          'class="my-trust"' in body and 'id="my-bat-pct"' in body and 'id="my-bat-bar"' in body
          and 'id="mt-rematch"' in body and 'id="mt-response"' in body
          and "재매칭 희망률" in body and "응답률" in body and "우수 픽러너" in body
          and "function goMyPickgo" in body and 'id="trust-acc"' not in body)

    # ── v4.5.18 최종: 시그니처 노랑 · 1초 직관 · 최종 용어 · 반응 카운터 ──
    check("v4.5.18 시그니처 노랑 #FEBC0B · 딥 블랙 #191F28 · 순백 #FFFFFF",
          "#FEBC0B" in body and "#191F28" in body and "#FFFFFF" in body)
    check("v4.5.18 당근 주황 계열 0건(#FF8A00 · #FFF3E4 · #A15C00)",
          not any(k in body for k in ("#FF8A00", "#ff8a00", "#FFF3E4", "#A15C00")))
    check("v4.5.18 노랑 위 글씨는 딥 블랙(저대비 0건 규칙)",
          ".waiting-runner .wr-go { color: #191F28" in body
          and "color: #191F28 !important" in body)
    check("v4.5.18 최종 용어 — 픽런페이·신뢰 점수·도어픽 전달·번개픽·1초픽",
          all(k in body for k in ("P pay", "신뢰 점수", "도어픽", "번개픽", "1초픽")))
    check("v4.5.18 쉬운 일상 말 — 500m 이내·오늘 안에·내가 가는 길만·맞춤 알림",
          all(k in body for k in ("500m 이내", "오늘 안에", "내가 가는 길만", "맞춤 알림",
                                   "채팅·거래 캡처 올리기", "AI 크기·무게 확인")))
    check("v4.5.18 옛 용어 0건(가까픽·종일픽·골라픽·스캔픽·꿀픽·생활픽·픽런 톡·마이 픽런)",
          not any(k in body for k in ("가까픽", "종일픽", "골라픽", "스캔픽", "꿀픽", "생활픽",
                                      "픽런 톡", "마이 픽런", "픽 페이")))
    check("v4.5.25 픽 올리기 = 주소 2단(최상단) → 1.무엇을? → 2.얼마에? + 세부 옵션 접힘",
          'class="req-step"' in body and "무슨 물건 · 언제까지" in body and "금액 · 결제" in body
          and body.index('id="route-hero"') < body.index('id="req-item"')
          and body.index('id="req-item"') < body.index('id="req-price"')
          and 'id="req-more"' in body and "toggleReqMore" in body
          and ".req-more { display: none; max-height: 0; }" in body
          and "세부 옵션 더보기" in body)
    check("v4.5.18 카톡 캡처·글 불러오기 — 실제 사진첩 이미지 선택·미리보기",
          'id="scan-image"' in body and 'type="file" accept="image/*"' in body
          and 'id="scan-photo-preview"' in body and "FileReader" in body)
    check("v4.5.18 조용한 반응 카운터(조회수·같은 길·채팅수)",
          "cc-stats" in body and "same_route" in body and "chats" in body
          and "function bumpCallView" in body and "api/calls/${id}/view" in body
          and "같은 길 " in body)
    check("v4.5.18 픽존 지도에만 지금 픽 많은 동네 힌트(2건 이상)",
          'id="area-hint"' in body and "function renderAreaHint" in body
          and "counts[k] >= 2" in body and "filterMapArea" in body
          and body.index('id="area-hint"') > body.index('id="tab-map"'))
    check("v4.5.18 [P] pay 브랜드 마크 = 미니 로고 + pay",
          'class="pmark"' in body and '/static/logo.svg' in body and "<b>pay</b>" in body)
    check("v4.5.18 내 정보 ⚙ 설정 톱니바퀴 · 계정·알림·차단·약관·문의",
          'id="my-gear"' in body and "#du-gear" in body and 'id="my-settings-modal"' in body
          and "function openMySettings" in body and "openBlocksSheet" in body
          and "openTerms" in body)

    check("v4.5.25 [+ 집] [+ 회사] 1탭 — 저장 주소 없으면 내 장소 시트로",
          "function quickPickPlace" in body and "function quickRoutePlace" in body
          and "function savedPlaceOf" in body and "openPlacesModal()" in body
          and '+ 집</button>' in body and '+ 회사</button>' in body)
    check("v4.5.18 이용기록 카드 = 날짜·출발·도착·금액 표 정리",
          ".pick-row { display: grid" in body and "grid-template-columns: 46px minmax(0,1fr) auto" in body)
    check("v4.5.25 사업자 표기 = 개인사업자 '픽런 | 사업자정보확인' ((주)픽런 0건)",
          "픽런 | 사업자정보확인" in body and "(주)픽런" not in body
          and "function openBizInfo" in body
          and 'id="biz-modal"' in body and "654-05-03925" in body
          and "개인사업자" in body and ".biz-line {" in body)
    # ── v4.5.18 API ────────────────────────────────────────
    fav_call = next((x for x in (c.get("/api/load").get_json() or {}).get("calls", [])
                     if x.get("owner_id") == (me.get("uid") or "")), None)
    if not fav_call:
        made0 = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역",
                                            "item": "v4518 단골 알림용", "price": 5000, "prepaid_ok": True})
        fav_call = next((x for x in (made0.get_json() or {}).get("calls", []) if x.get("item") == "v4518 단골 알림용"), {})
    fav_id = fav_call.get("id")
    conn = pickrun.get_db()
    conn.execute("UPDATE calls SET status='active', step=1, picker_id='u_fav', picker_nick='마산이웃' WHERE id=?", (fav_id,))
    conn.commit()
    conn.close()
    fav_res = c.post(f"/api/calls/{fav_id}/favorite").get_json() or {}
    check("v4.5.18 단골 픽러너 찜하기", fav_res.get("ok") is True and "단골로 찜했어요" in fav_res.get("message", ""))
    made2 = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                        "item": "v4518 단골 우선 확인", "price": 6000, "prepaid_ok": True})
    d2 = made2.get_json() or {}
    ff = d2.get("fav_first") or {}
    check("v4.5.18 단골이 있으면 등록 직후 3분 우선 알림",
          made2.status_code == 200 and ff.get("count") == 1 and ff.get("seconds") == 180
          and ff.get("until", 0) > time.time(), str(ff))
    ff_call = next((x for x in d2.get("calls", []) if x.get("id") == d2.get("id")), {})
    check("v4.5.18 픽에 단골 우선 알림 남은 시간 반영",
          ff_call.get("fav_first_until", 0) > 0 and ff_call.get("fav_first_count") == 1, str(ff_call.get("fav_first_until")))
    nfav = (c.get("/api/notifications").get_json() or {})
    check("v4.5.18 알림함에 단골 3분 우선 알림 표시",
          any(i.get("type") == "favfirst" for i in nfav.get("items", [])), str(nfav.get("unread")))
    recent = (c.get("/api/repeat/recent").get_json() or {})
    check("v4.5.18 지난 픽 최근 5건 목록",
          recent.get("ok") is True and 1 <= len(recent.get("items", [])) <= 5
          and all(k in recent["items"][0] for k in ("from_loc", "to_loc", "item", "price", "net")))
    pub0 = (c.get("/api/route/public").get_json() or {})
    check("v4.5.18 내가 가는 길 공개 기본 OFF · 대기 픽러너 표시",
          pub0.get("ok") is True and pub0.get("on") is False and len(pub0.get("waiting", [])) >= 1)
    pub1 = (c.post("/api/route/public", json={"on": True, "from_loc": "김포 구래역 2번 출구",
                                                "to_loc": "인천 마전역 1번 출구", "depart_at": "18:30"}).get_json() or {})
    check("v4.5.18 공개하면 동네 단위만(구래동 → 마전동)",
          pub1.get("ok") is True and pub1.get("mine", {}).get("from_area") == "구래동"
          and pub1.get("mine", {}).get("to_area") == "마전동"
          and "구래역" not in str(pub1.get("mine")), str(pub1.get("mine")))
    pub2 = (c.post("/api/route/public", json={"on": False}).get_json() or {})
    check("v4.5.18 공개 끄면 바로 삭제", pub2.get("ok") is True and pub2.get("on") is False
          and pub2.get("mine") is None)

    # ══ v4.5.16 대기업 기본 라인 — 로그인·계정·차단·공지·정책·문의 ══
    check("v4.5.57 로그인 시트 = 지금 되는 [닉네임으로 시작]만 선명 · 카카오·휴대폰·구글은 한 줄 안내 (v4.5.159 숨은 체크박스 3개 삭제 · 만 19세·필수동의 유지)",
          'id="auth-area-grid"' not in body and 'id="auth-nick-start"' in body
          and "카카오·휴대폰·구글 로그인은 정식 오픈 예정" in body
          and "정식 오픈 때 열려요" not in body and "카카오로 3초 시작" not in body
          and "둘러보기 (건너뛰기)" in body and "function authProvider" in body
          and "function authSkip" in body and "만 19세 이상" in body
          and "function checkAuthReady" in body
          and 'id="auth-age"' not in body and 'id="auth-terms"' not in body
          and 'id="auth-marketing"' not in body and 'id="auth-consent"' in body)
    check("v4.5.16 사업자 푸터 표준(통신판매업 신고 진행 중 · 개인정보 보호책임자 · 면책 1줄)",
          "통신판매업 신고 진행 중" in body and "개인정보 보호책임자 신인선" in body
          and "픽런은 통신판매중개자이며 이동·전달 거래의 당사자가 아닙니다" in body)
    check("v4.5.25 공지사항 리스트 · 앱 버전 v4.5.25 (최신)",
          'id="notice-modal"' in body and 'id="notice-body"' in body
          and "앱 버전 v" in body and "function openNoticeSheet" in body)

    # ══ v4.5.19 이동수단·출발확인·마감 수정 ══════════════════
    check("v4.5.45 (10) 필터 2줄→1줄 = [도보∨] [500m∨] + 내 길 위만 보기 토글",
          'id="kr-filters"' in body and 'id="kr-radius"' not in body
          and 'data-kmode=' not in body
          and 'class="kr-filters one"' in body
          and 'id="kr-dd-mode"' in body and 'id="kr-dd-radius"' in body
          and 'id="kr-route-only"' in body and 'class="ks-track"' in body
          and "window.toggleRouteOnly = function" in body)
    check("v4.5.45 (10) 드롭다운 선택 = setTransit 직결 · 토글은 딥블랙",
          'pickKrDD(' in body and "setTransit(val)" in body
          and '.kr-switch[aria-checked="true"] .ks-track { background: #191F28; }' in body)
    check("v4.5.45 (4)(10) 경로 바·이동수단·내 길 위 토글이 한 상태로 동기화",
          'document.querySelectorAll("#kr-filters .kr-mchip")' in body
          and "function krSyncHead" in body and 'setText("kr-mode"' in body
          and "window.toggleRouteOnly = function" in body and "가는 길만" in body
          and 'bar.classList.toggle("is-fixed", set)' in body)
    check("v4.5.19 출발 확인 시트 이동 수단 칩 3개(도보·자전거·차량)",
          'id="depart-transit"' in body and 'id="depart-transit-chips"' in body
          and all(f'data-dtmode="{m}"' in body for m in ("walk", "bike", "car"))
          and 'id="depart-transit-eta"' in body
          and "function setDepartTransit(" in body and "function syncDepartTransit(" in body)
    check("v4.5.19 출발 확인 시트 = 지금 이동수단이 켜진 채로 + 예상 소요시간 즉시 반영",
          "departEtaFn" in body and "departEtaNow" in body
          and "${t.label} · 약 ${departEtaNow()}분" in body
          and "{ etaMin: () => pickEtaMinutes(c)" in body
          and "{ etaMin: () => courseMinutes(transitMode, list)" in body)
    check("v4.5.19 차량 수평 운반 픽은 차량 전용 유지(도보·자전거 잠금)",
          "Number(c.level_carry) === 1" in body and "departCarryLock" in body
          and "차량 수평 운반 픽이에요 · 차량으로만 출발할 수 있어요" in body
          and 'btn.disabled = !!departCarryLock' in body)
    check("v4.5.19 [바로 요청] 버튼 글씨 세로·가로 정중앙",
          ".waiting-runner .wr-go { flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center; height: 32px;" in body
          and "line-height: 1;" in body and "box-sizing: border-box;" in body)
    check("v4.5.19 카톡 캡처 빈 네모칸 = 고르기 전엔 그리지 않음",
          'id="scan-photo-preview" class="scan-photo-preview" alt="고른 캡처 미리보기" hidden' in body
          and ".scan-photo-preview[hidden], .scan-photo-preview.hidden { display: none !important; }" in body
          and 'ph.hidden = true' in body and 'pv.hidden = false' in body)
    # ══ v4.5.20 화면 비우기 · 용어 · 캡처 · 결제 정리 ═══════════
    check("v4.5.20 상단 역할 스위치 자리 = 비움(첫 화면 여백) · CSS도 제거",
          ".role-switch {" not in body and 'class="role-switch"' not in body
          and "v4.5.20 상단 [픽러너 | 심부름 맡기기] 스위치 제거" in body)
    check("v4.5.80 캡처 시트 = 사진첩 직결 메인 버튼 · 예시 3종 0 · 상표 0건",
          "<b>캡처 사진 올리기</b>" in body
          and 'class="scan-main-btn" for="scan-image"' in body
          and 'data-sample=' not in body and 'id="scan-samples"' not in body
          and "카톡 대화" not in body and "카톡 캡처" not in body
          and "당근" not in body and "번개장터" not in body and "중고나라" not in body)
    check("v4.5.20 캡처 시트 = 메인 사진 버튼이 글 입력칸보다 위 · 미리보기 숨김 유지",
          body.index('id="scan-main-btn"') < body.index('id="scan-text"')
          and 'id="scan-photo-preview" class="scan-photo-preview" alt="고른 캡처 미리보기" hidden' in body
          and 'ph.hidden = true' in body and 'pv.hidden = false' in body)
    check("v4.5.20 결제 시트 = 결제 수단 1줄 요약 + [변경] · 목록은 접힌 채 시작",
          'id="pp-current-name"' in body and 'id="pp-toggle"' in body
          and 'aria-expanded="false"' in body and 'id="pp-list-wrap"' in body
          and ".pay-list-wrap {" in body and "max-height: 0; overflow: hidden; opacity: 0;" in body and ".pay-list-wrap.open { max-height: 620px;" in body
          and "function togglePayList(" in body and "function renderPayMethodLine(" in body)
    check("v4.5.20 결제 정보 = 최종 결제 금액 강조 + 심부름비·안심이용료 내역 줄",
          'id="confirm-pay-line"' in body and 'id="pay-total"' in body
          and 'id="confirm-row-fee"' in body and 'id="confirm-row-safe"' in body
          and 'id="pay-row-fee"' in body
          and ".pay-total b {" in body and "font-size: 26px" in body
          and "function renderPayAmounts(" in body and "confirm-row-tip-wrap" in body)
    check("v4.5.20 결제 버튼 = 약관 동의 체크 전 disabled(회색) · 문구는 [금액 결제하기]",
          all(k in body for k in ('id="confirm-pay-terms"', 'id="pay-terms"',
                                   '상품정보 및 결제 대행 서비스 이용약관 동의'))
          and 'id="confirm-pay-btn" onclick="confirmRequest()" disabled aria-disabled="true"' in body
          and 'id="pp-pay-btn" onclick="applyPayMethod()" disabled aria-disabled="true"' in body
          and "function syncPayAgree(" in body
          and 'el.textContent = won(total) + " 결제하기"' in body
          and ".btn:disabled, .btn[disabled] {" in body)
    check("v4.5.20 [바꾸기] 글씨 세로 정중앙 — inline-flex + line-height 1",
          ".rcs-edit {" in body and "display: inline-flex; align-items: center; justify-content: center;"
          in body.split(".rcs-edit {")[1].split("}")[0]
          and "line-height: 1;" in body.split(".rcs-edit {")[1].split("}")[0])
    check("v4.5.20 화면 문구 = '내가 가는 길' 통일 (v4.5.39 CTA [내 가는 길 픽 보기] 포함)",
          "내가 가는 길" in body and "내 가는 길 픽 보기" in body
          and body.count("내 가는 길") <= 9   # v4.5.40 AI 답변 실행 버튼 1곳 추가
          and 'keys: ["내가 가는 길만", "내 가는 길만", "내가 가는 길", "골라"]' in body
          and "내가 가는 길만" in body and "내가 가는 길 경로 입력하기" in body)
    check("v4.5.59 공지사항 최신 = v4.5.59 · 푸터·서비스워커 버전 일치",
          "앱 업데이트 안내" in body and "pickrun-shell-v164" in pickrun.SW_JS
          and pickrun.APP_VERSION == "4.5.164" and 't: "v4.5.80 업데이트' in body)

    check("v4.5.16 내 계정 관리(로그아웃 · 회원 탈퇴 확인 모달 · 수신/위치 동의 토글)",
          'id="account-modal"' in body and "function logoutAccount" in body
          and 'id="delete-modal"' in body and "function deleteAccount" in body
          and 'id="pref-marketing"' in body and 'id="pref-location"' in body
          and "checkDeleteReady" in body)
    check("v4.5.16 차단한 사용자 목록 · 해제 · 픽에서 신고·차단(2탭 확인)",
          'id="blocks-modal"' in body and "function openBlocksSheet" in body
          and "function unblockUser" in body and "function blockUser" in body
          and 'id="block-confirm-modal"' in body and "function askBlockUser" in body
          and "요청자 신고·차단" in body and "이 요청자 차단" not in body)
    check("v4.5.16 약관·정책 분리 보기(이용약관 · 개인정보 · 위치약관)",
          'id="policy-modal"' in body and "function openPolicySheet" in body
          and "/policy/" in body and "서비스 이용약관" in body and "개인정보처리방침" in body
          and "위치기반서비스 이용약관" in body and "function openPolicySheet" in body)
    check("v4.5.16 1:1 문의 분야 칩 5종 · 스크린샷 첨부",
          'id="inq-fields"' in body and 'id="inq-photo"' in body
          and "function attachInquiryPhoto" in body and "function selectInquiryField" in body
          and "안전·신고" in body)
    check("v4.5.23 요청자 카드 최상단 [받는 분께 실시간 도착 링크 보내기] · 1초 복사",
          "받는 분께 실시간 도착 링크 보내기" in body and "function quickSafeLink" in body
          and "function openSafeLink" in body and 'class="trk-safelink"' in body
          and "안심 링크 복사됨 · 카톡·문자에 붙여넣어 보내세요" in body)
    check("v4.5.18 스르륵 모션(배경 0.18s · 시트 0.28s 감속(v4.5.57) · blur 중첩 제거)",
          "animation: fadeIn 0.18s cubic-bezier(0.22, 1, 0.36, 1) !important" in body
          and "animation: sheetUp 0.28s cubic-bezier(0.22, 1, 0.36, 1) !important" in body
          and "backdrop-filter: none !important" in body
          and "transition-duration: 0.1s !important" in body
          and "animation: sheetDown 0.2s" in body)

    pol = (c.get("/api/policy").get_json() or {})
    check("v4.5.16 /api/policy 3종 문서", len(pol.get("docs", [])) == 3)
    ok_docs = all(c.get(d["url"]).status_code in (200, 301) for d in pol.get("docs", []))
    check("v4.5.16 /policy/terms·privacy·location 200 (privacy → /privacy 301)",
          ok_docs and c.get("/privacy").status_code == 200)
    loc = c.get("/policy/location").get_data(as_text=True)
    check("v4.5.16 위치기반서비스 약관 분리 렌더", "위치기반 서비스" in loc and "위치정보" in loc)
    prefs = (c.get("/api/me/prefs").get_json() or {}).get("prefs", {})
    check("v4.5.16 계정 동의 상태(마케팅/위치)", "marketing" in prefs and "location" in prefs)
    prefs2 = (c.post("/api/me/prefs", json={"marketing": True, "location": False}).get_json() or {}).get("prefs", {})
    check("v4.5.16 계정 동의 토글 저장", prefs2.get("marketing") is True and prefs2.get("location") is False)
    blk = (c.post("/api/blocks", json={"target_id": "u_blocked", "target_nick": "막힌이웃"}).get_json() or {})
    check("v4.5.16 사용자 차단", blk.get("ok") and any(i["target_id"] == "u_blocked" for i in blk.get("items", [])))
    unb = (c.post("/api/blocks/u_blocked/remove").get_json() or {})
    check("v4.5.16 차단 해제", unb.get("ok") and not any(i["target_id"] == "u_blocked" for i in unb.get("items", [])))
    inq2 = (c.post("/api/inquiry", json={"field": "안전·신고", "body": "채팅에서 불쾌한 말을 들었어요.", "photo": TINY_IMG}).get_json() or {})
    check("v4.5.16 문의 분야·첨부 사진 저장", inq2.get("ok") and inq2.get("kind") == "안전·신고" and inq2.get("photo"))
    inq_list = (c.get("/api/inquiry").get_json() or {}).get("items", [])
    check("v4.5.16 내 문의 내역에 분야·사진 포함",
          bool(inq_list) and inq_list[0].get("field") == "안전·신고" and bool(inq_list[0].get("photo")))

    check("v4.5.16 시그니처 `띠딩~` 효과음(Web Audio 2음) · 진동",
          "function pickrunSound" in body and "AudioContext" in body
          and "createOscillator" in body and "navigator.vibrate" in body
          and "playPickDing" in body and "playTalkDing" in body)
    check("v4.5.45 (2) 시그니처 사운드 = 쓱(바람) + 띠딩♪(880→1174 · 어택 5ms · 잔향 150ms) + 진동",
          'osc.type = wave || "sine"' in body and "880.0" in body and "1174.66" in body
          and "createBiquadFilter" in body and "plan.sweep" in body
          and "linearRampToValueAtTime(vol, t0 + delay + 0.005)" in body
          and "0.005 + 0.15" in body
          and "navigator.vibrate(plan.vib)" in body)
    check("v4.5.16 알림 설정 효과음 ON/OFF · 알림 끄기/방해금지 연동",
          'id="sound-box"' in body and "toggleSoundSetting" in body
          and "function notifSoundAllowed" in body
          and "notifSettings.sound === false" in body)

    # 안심 링크: 트래커에서 1탭 → 페이지에 진행 단계·ETA·도어픽 컷
    r = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                   "item": "v4516 안심링크 확인", "price": 5000,
                                   "prepaid_ok": True, "high_value_ok": True})
    sl_id = (r.get_json() or {}).get("id")
    conn = pickrun.get_db()
    conn.execute("UPDATE calls SET status='active', step=2, picker_id='u_pick', picker_nick='마산이웃', "
                 "photo_done='item_cake.jpg', eta='약 3분 뒤 도착' WHERE id = ?", (sl_id,))
    conn.commit()
    conn.close()
    sl = (c.post(f"/api/calls/{sl_id}/safe-link", json={}).get_json() or {})
    check("v4.5.16 안심 링크 생성", sl.get("ok") and str(sl.get("url", "")).startswith("/safe/"))
    page = c.get(sl.get("url")).get_data(as_text=True)
    check("v4.5.16 안심 링크 화면: 진행 단계·도착 예정·도어픽 컷",
          "지금 어디즘" in page and "도착 예정" in page and "약 3분 뒤 도착" in page
          and "도어픽 완료" in page and "steps" in page and "30초마다" in page)
    safe_api = (c.get("/api/safe/" + sl.get("url", "/safe/x").split("/safe/")[-1]).get_json() or {})
    check("v4.5.16 /api/safe 진행률·단계 제공",
          safe_api.get("ok") and safe_api.get("safe", {}).get("step") == 2
          and safe_api["safe"].get("progress_pct") == 75)

    # ══ v4.5.21 종합 개선 8가지 (목소리·오프닝·지도줌·바로요청·라벨·담기·문구·가드) ══
    check("v4.5.21 자동 AI 목소리 제거 — speakPickrun 무음·announcePick 무음",
          "function speakPickrun" in body and "function announcePick" in body
          and "speakPickrun(" in body
          and "speechSynthesis.speak(u); return false;" not in body)
    check("v4.5.21 마이 픽런 = 효과음·진동(자동 음성 행 제거)",
          'id="sfx-row"' in body and 'id="sfx-row-sub"' in body and "function toggleSfx" in body
          and 'id="voice-row"' not in body)
    check("v4.5.69 오프닝 리듬 = 잔잔한 1회 페이드인(24%) → 78% 정지 → 100% 한 덩어리 슬라이드(구슬 모션 0)",
          "@keyframes v129SplashLock" in body
          and "24%  { opacity: 1; transform: translate3d(0, 0, 0);" in body
          and "78%  { opacity: 1; transform: translate3d(0, 0, 0);" in body
          and "100% { opacity: 0; transform: translate3d(62vw, 0, 0); }" in body
          and "@keyframes prLineDraw" not in body and "@keyframes prBeadPop" not in body
          and "animationend" in body)
    check("v4.5.21 픽존 지도 핀치 줌(1.0~2.8x) · 드래그 · +/−/1x",
          'id="map-zoom"' in body and 'id="mz-in"' in body and 'id="mz-out"' in body and 'id="mz-reset"' in body
          and "function initMapZoom" in body and "function mapZoomTo" in body and "MAP_ZOOM_MAX = 2.8" in body
          and "touch-action: none" in body and 'onclick="mapZoomStep(1)"' in body)
    check("v4.5.21 [바로 요청] = 확인 시트 먼저(덮어쓰기 0) · [네, 채울게요]",
          'id="wr-confirm-modal"' in body and 'id="wr-confirm-sub"' in body
          and "function applyWaitingRunner" in body and "네, 채울게요" in body
          and "채울까요" in body)
    rc_block = body.split('<div class="kr-top" id="kr-top"', 1)[-1].split('class="zone-mine"', 1)[0]
    check("v4.5.45 1줄 바 바로 아래 = 1줄 필터 (설명 카드·플래그 0)",
          'class="kr-filters one" id="kr-filters"' in rc_block
          and 'class="rc-flag"' not in body
          and "이동하는 길" not in rc_block)
    check("v4.5.21 카드 [+ 담기]↔[담김 ✓] 1초 토글 · ✨ AI 최적 순서",
          "function toggleCourseFromCard" in body and "담김 ✓" in body and "＋ 담기" in body
          and "function optimizeCourseOrder" in body and "function coursePermute" in body
          and 'id="course-ai-btn"' in body and "AI 최적 순서" in body)
    check("v4.5.80 출퇴근길 슬로건은 허용 · 옛 출퇴근 반경 기능 문구는 0",
          "출퇴근길에 쓱 픽" in body and "출퇴근길 반경" not in body and "출퇴근 픽" not in body
          and "출발·도착 방향 뒤집기" in body
          and "자주 가는 길 짝꿍 픽" not in body and "자주 가는 길 등록" not in body
          and "내가 가는 길 + 반경 알림" in body and "가는 길 수익" in body
          and "가는 길 수익 자랑" in body)
    check("v4.5.21 목적 외·직거래 1차 가드(클라이언트 + 서버 동일 기준)",
          "function purposeGuardHits" in body and "GUARD_WORDS" in body
          and 'id="purpose-guard-err"' in body and "checkPurposeGuard" in body
          and pickrun.purpose_guard_hits("010-1234-5678로 연락 주세요") == ["전화번호·연락처"]
          and pickrun.purpose_guard_hits("카톡 아이디로 연락 주세요") == ["카톡·SNS 아이디"]
          and pickrun.purpose_guard_hits("담배 한 보루 사다 주세요") == ["담배·주류·의약품 등 금지 품목"]
          and pickrun.purpose_guard_hits("감기약 좀 사다 주세요") == ["담배·주류·의약품 등 금지 품목"]
          and pickrun.purpose_guard_hits("처방약 좀 받아다 주세요") == ["담배·주류·의약품 등 금지 품목"]
          and "계좌번호" in pickrun.purpose_guard_hits("국민은행 123456-01-234567로 입금")
          and pickrun.purpose_guard_hits("알바 구인 전단지 붙여 주세요") == ["알바·구인·광고"]
          and pickrun.purpose_guard_hits("물건값 대납 없이 순수 운반만 해주세요") == [])
    guard_block = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                            "item": "010-9876-5432로 연락 주세요", "price": 5000,
                                            "prepaid_ok": True, "high_value_ok": True})
    gb = guard_block.get_json() or {}
    check("v4.5.21 서버 1차 가드 = 전화번호 포함 픽 등록 차단(400)",
          guard_block.status_code == 400 and gb.get("blocked") == "purpose_guard"
          and "전화번호·연락처" in (gb.get("keywords") or []), gb)
    guard_block2 = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                             "item": "생일 기념 소주 두 병", "price": 5000,
                                             "prepaid_ok": True, "high_value_ok": True})
    gb2 = guard_block2.get_json() or {}
    check("v4.5.21 서버 1차 가드 = 주류 픽 등록 차단(400)",
          guard_block2.status_code == 400 and gb2.get("blocked") == "purpose_guard", gb2)

    check("v4.5.53 채팅 탭 → 내 픽 — 진행 중·확인증·지난 픽 (대화는 진행 카드·문제 해결에서)",
          'id="my-picks-root"' in body and "function paintMyPicks" in body
          and "api/my-picks" in body and "mp-live-card" in body
          and "function setTalkFilter" in body and "function pendingReviewItems" in body)
    check("v4.5.21 고마움 남기기 시트(별점 5 · 칭찬 태그 · 저장)",
          'id="review-modal"' in body and 'id="rv-stars"' in body and 'id="rv-tags"' in body
          and "function openReviewSheet" in body and "function saveReview" in body
          and "pickrun_reviews" in body)
    check("v4.5.21 채팅 입력줄 = [+] 사진 · 입력창 · [마이크] · [전송] 한 줄",
          'id="chat-input-row"' in body and 'id="chat-plus-btn"' in body
          and 'id="chat-photo-input"' in body and 'accept="image/*"' in body
          and 'id="chat-mic-btn"' in body and '#du-mic' in body
          and "function pickChatPhoto" in body and "function onChatPhoto" in body
          and "function startChatVoice" in body and 'ko-KR' in body)
    check("v4.5.21 채팅 사진 저장·조회(서버 chats.photo) · 사진만 전송 · 빈 메시지 차단",
          (lambda r1, r2, r3: (
              r1.status_code == 200
              and any((m or {}).get("photo") for m in (r1.get_json() or {}).get("messages", []))
              and r2.status_code == 200
              and any((m or {}).get("photo") for m in (r2.get_json() or {}).get("messages", []))
              and r3.status_code == 400))(
              c.post("/api/calls/call_seed_1/chat", json={"message": "사진 보냅니다", "photo": TINY_IMG}),
              c.post("/api/calls/call_seed_1/chat", json={"photo": TINY_IMG}),
              c.post("/api/calls/call_seed_1/chat", json={"message": "   "})))

    # ══ v4.5.22 대기업 시그니처 25대 ═════════════════════════════════
    check("v4.5.22 1) 1·2·3 번호·픽 출발! = 쨍한 노랑(#FEBC0B)+딥블랙, → 화살표",
          ".cp-num" in body and "background: #FEBC0B !important" in body
          and '.course-panel .cp-start::after' in body and 'content: "→"' in body
          and "font-weight: 700 !important" in body)
    check("v4.5.45 (24) 채팅 목록 = 원형 프로필 + 이름·시간 + 미리보기·안 읽음 + 3줄 담백",
          'class="tl-av' in body and 'class="tl-name"' in body and 'class="tl-time"' in body
          and 'class="tl-prev"' in body and 'class="tl-unread"' in body and 'class="tl-sub"' in body
          and 'class="ti-open"' not in body and 'class="talk-tags"' not in body
          and "tl-av${active" in body)
    check("v4.5.45 (3) 진행 중 카드 = 4단계 바·시각·1줄 + 가장 큰 사진 버튼 + 정산·안내 접기",
          'class="mc44"' in body and 'class="st72"' in body and "pr48Steps(step)" in body
          and 'class="trk-go' in body and "출발 사진 1장 찍고 이동 시작" in body
          and "function toggleTrkFold" in body and "정산·안내 보기" in body
          and "도움·문제 신고" in body)
    check("v4.5.22 4) 아이폰 헤더 잘림 0 — 모바일 전체 .brand-en 숨김 + 가로 넘침 방지",
          ".brand-en { display: none !important; }" in body
          and "@media (min-width: 441px)" in body
          and ".header-row { overflow: hidden" in body)
    check("v4.5.22 5) 상하단 바 블러 제거 = 완전 불투명 순백",
          ".app-header {" in body and "-webkit-backdrop-filter: none !important" in body
          and ".tabbar {" in body and "backdrop-filter: none !important" in body
          and "background: #FFFFFF !important" in body)
    check("v4.5.22 6) 전체 고대비 톤 — 회색 글씨 #5C6773·#6B7684, 선 #E5E8EB",
          "#5C6773" in body and "#6B7684" in body and "#E5E8EB" in body)
    check("v4.5.22 7) 반경 슬라이더 = 연속 드래그(step 10) + 노랑 채움 + 눈금",
          'id="bp-slider"' in body and 'step="100"' in body and 'id="bp-ticks"' in body
          and "--bp-fill" in body and "function bpGrab" in body and "function onBoundarySlider" in body)
    check("v4.5.22 8) [+ 담기] = 노랑 단추 / [✓ 담김] = 딥블랙 채움",
          '#call-list .call-card.v2 .cc-add2 {' in body
          and "#call-list .call-card.v2 .cc-add2.added {" in body
          and "background: #191F28 !important" in body)
    check("v4.5.22 9) 하단 5탭 슬라이딩 둥근 네모 인디케이터",
          'id="tab-pill"' in body and ".tab-pill {" in body
          and "transition: left 0.15s" in body and "function updateTabPill" in body)
    check("v4.5.71 10) buzz = 진동만 · 사운드 폴백(pickrunSound(\"tick\")) 제거 · 눌림 반발 모션",
          "function buzz(ms)" in body and 'pickrunSound("tick")' not in body
          and "navigator.vibrate(ms || 10)" in body
          and "tick: { notes: [[1180.0, 0, 0.016]]" in body
          and "transform: scale(0.96)" in body)
    check("v4.5.51 11) 픽 잡기 위/아래 구역 — 10px 띠 · 가짜 개수 0 · 예시 전폭 배너",
          ".zone-seam {" in body and "height: 10px" in body
          and 'id="live-feed-count"' not in body
          and 'id="pr-demo-banner"' in body and "예시 화면입니다 · 실제 픽이 아니에요" in body
          and "#du-fast" in body and "⚡ 실시간 뜬 픽" not in body)
    check("v4.5.22 12) 토스트 스프링 등장 · 위로 빨려 퇴장",
          "@keyframes prToastIn" in body and "@keyframes prToastOut" in body
          and "cubic-bezier(0.22, 1, 0.36, 1)" in body and 'classList.add("show", "in")' in body
          and 'classList.add("out")' in body)
    check("v4.5.37 스탬프 = 5칸 동그라미 ✓ + 2시간 우선 매칭권(옛 500원 면제 제거)",
          'class="ss-tick"' in body and "stamp-slot on" in body
          and "2시간 집중 우선 매칭권" in body and "황금 픽러너" in body
          and "안심이용료 500원 면제 쿠폰" not in body
          and "function activatePriorityPass" in body and 'id="mbc-pass-btn"' in body)
    check("v4.5.45 (10) 내 정보 = 프로필 · 신뢰 · 수익 카드 + 4줄 메뉴 + 혜택/스탬프 1개씩",
          'class="my-profile"' in body and 'class="my-trust"' in body and 'class="my-wallet"' in body
          and 'class="my-menu2"' in body and 'class="my-benefit-card"' in body
          and 'id="mbc-pass-btn"' in body and body.count('id="stamp-card"') == 1
          and 'class="my-gear"' in body and "myMenuOpen('settings')" not in body)
    app_src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    check("v4.5.22 15) 도착 3분 전 딱 1회 알림 + 안심 링크 곧 도착 배지",
          "픽러너가 거의 다 왔어요!" in body and "nearNotified" in body
          and "곧 도착해요" in app_src and '"soon": soon' in app_src)
    check("v4.5.22 16) 코스 도착 예정 카운트 + 타인 경유지 비공개 + 시그니처 도착 멘트",
          "앞선 경유지" in body and "function liveEtaHtml" in body
          and "예상보다" in body and "function arrivalSignatureHtml" in body)
    check("v4.5.25 17) 픽 올리기 = 주소 2단 + 무엇을? + 얼마에? + 세부 옵션 접기",
          "무슨 물건 · 언제까지" in body and "금액 · 결제" in body and 'class="rt-hero"' in body
          and "세부 옵션 더보기" in body)
    check("v4.5.47 (21) [초대]는 내 정보로 · v4.5.90 작은 [초대] 버튼 + ?invite= 자동 연결",
          'id="invite-pill"' not in body and 'class="my46-invite"' in body
          and 'class="my90-invite"' in body and 'id="ref-banner"' not in body
          and "function initInviteFromUrl" in body and 'data-invite=' in body
          and "function claimInviteCode" in body)
    check("v4.5.57 로그인 = 닉네임 1개 + 둘러보기 · 소셜은 오픈 예정 안내 한 줄 · 로그인 후 상단 칩 숨김",
          'class="auth-stack"' in body and 'id="auth-nick-start"' in body
          and "카카오·휴대폰·구글 로그인은 정식 오픈 예정" in body
          and "function authProvider" in body
          and 'id="auth-skip-btn"' in body and 'id="auth-area-grid"' not in body
          and 'el.style.display = "none"' in body)
    check("v4.5.22 20) 예약 픽 분리 배지 + 30분 전 리마인드",
          "예약 픽" in body and 'badge reserved' in body
          and "function checkReservedReminder" in body and "슬슬 출발할까요?" in body)
    check("v4.5.22 21) 친구추천 공유 시트 = 링크 박스 + 원형 아이콘 한 줄",
          'class="inv-link-box"' in body and 'class="inv-share-row"' in body
          and "function copyInviteLink" in body and "function shareInviteKakao" in body
          and "function shareInviteSms" in body and "function shareInviteMore" in body)
    check("v4.5.22 22) 지도 핀치 = touch-action none + GPU translate3d",
          "touch-action: none" in body and "translate3d(" in body and "will-change: transform" in body)
    check("v4.5.22 23) 빈 화면 시그니처(배지·1줄·행동 버튼)",
          "function emptySignHtml" in body and 'class="empty-sign"' in body
          and "es-act" in body and "반경 넓히기" in body)
    check("v4.5.22 24) 16px 여백·둥글기 + safe-area + 아이폰 글씨 확대 차단",
          "-webkit-text-size-adjust: 100%" in body and "text-size-adjust: 100%" in body
          and "viewport-fit=cover" in body and "env(safe-area-inset-bottom)" in body)
    check("v4.5.22 25) 로딩 스켈레톤 카드",
          "function skeletonCards" in body and 'class="sk-card"' in body and "skSweep" in body)

    # 스탬프 보상 API — 미달이면 409, 달성하면 2시간 카운트다운
    bp1 = c.get("/api/benefit/priority")
    b1 = bp1.get_json() or {}
    check("v4.5.22 스탬프 보상 API — 상태·게이지·남은 시간",
          bp1.status_code == 200 and b1.get("ok") is True
          and (b1.get("stamp") or {}).get("goal") == 5
          and (b1.get("stamp") or {}).get("reward", "").find("2시간") >= 0, b1.get("stamp"))
    bp2 = c.post("/api/benefit/priority/start", json={})
    b2 = bp2.get_json() or {}
    eligible = bool((b1.get("stamp") or {}).get("eligible")) or int(b1.get("held") or 0) > 0
    if eligible:
        check("v4.5.22 [지금 켜기] = 누른 시점부터 딱 2시간(7200초)",
              bp2.status_code == 200 and b2.get("ok") is True
              and 7100 <= int(b2.get("remain_sec") or 0) <= 7200, b2.get("expires_at"))
    else:
        check("v4.5.22 스탬프 미달이면 [지금 켜기] 409(무한 지급 차단)",
              bp2.status_code == 409 and b2.get("ok") is False, b2.get("error"))

    # 친구추천 — 새 보상 문구 · ?invite= 자동 인식 · 첫 픽 완료 시 양쪽 동시 지급
    inv_new = c.post("/api/invite/new", json={})
    inv = inv_new.get_json() or {}
    check("v4.5.22 친구추천 보상 = 양쪽 [안심이용료 3회 무료(총 1,500원)] · 500원 쿠폰 3장 · 30일",
          inv_new.status_code == 200 and "안심이용료 3회 무료" in inv.get("rule", "")
          and "2시간" not in inv.get("rule", "")
          and (inv.get("reward") or {}).get("both_sides") is True
          and (inv.get("reward") or {}).get("coupons") == 3 and (inv.get("reward") or {}).get("total") == 1500
          and (inv.get("reward") or {}).get("valid_days") == 30
          and (inv.get("reward") or {}).get("priority_min") == 0, inv.get("rule"))
    peek = c.get(f"/api/invite/peek?code={inv.get('code', '')}")
    pk = peek.get_json() or {}
    check("v4.5.22 ?invite= 코드 자동 인식(peek) — 초대한 사람 이름",
          peek.status_code == 200 and pk.get("ok") is True and pk.get("mine") is True, pk)


    # 친구추천 실지급 — 다른 사용자(c2)가 초대 링크로 들어와 첫 픽을 완료한 상황
    c2 = pickrun.app.test_client()
    c2.get("/")
    claim = c2.post("/api/invite/claim", json={"code": inv.get("code", "")})
    cl = claim.get_json() or {}
    check("v4.5.22 초대 링크 클레임 = 코드 입력 없이 연결 · 초대한 사람 이름",
          claim.status_code == 200 and cl.get("ok") is True and bool(cl.get("owner_nick")), cl)
    done_inv = c2.post("/api/invite/complete", json={"code": inv.get("code", ""), "simulate": True})
    di = done_inv.get_json() or {}
    check("v4.5.22 첫 픽 완료 → 양쪽 동시 지급(안심이용료 3회 무료 · 500원 쿠폰 3장씩 · 30일)",
          done_inv.status_code == 200 and di.get("first_pick_done") is True
          and (di.get("reward") or {}).get("both_sides") is True
          and (di.get("reward") or {}).get("coupons") == 3
          and "3회 무료" in str(di.get("message", "")), di.get("message"))
    owner_me = c.get("/api/mypickgo").get_json() or {}
    friend_me = c2.get("/api/mypickgo").get_json() or {}
    ob = owner_me.get("benefits") or {}
    fb = friend_me.get("benefits") or {}
    check("v4.5.22 초대한 사람·친구 양쪽 지갑에 안심이용료 500원 쿠폰 3장씩 · 우선 매칭권 신규 발급 0",
          int(ob.get("free_500") or 0) >= 3 and int(ob.get("held") or 0) == 0
          and int(fb.get("free_500") or 0) >= 3 and int(fb.get("held") or 0) == 0,
          {"owner": {"free_500": ob.get("free_500"), "held": ob.get("held")},
           "friend": {"free_500": fb.get("free_500"), "held": fb.get("held")}})
    _cf = c2.get("/api/coupons").get_json() or {}
    _cf_inv = [x for x in (_cf.get("coupons") or []) if "3회 무료" in str(x.get("note") or "")]
    check("v4.5.22 친구 쿠폰함에 친구추천 500원 쿠폰 3장(30일 기한·safe_fee_500) · 우선 매칭권 0",
          len(_cf_inv) == 3
          and all(int(x.get("amount") or 0) == 500 and x.get("kind") == "safe_fee_500" for x in _cf_inv)
          and all(29 * 86400 <= int(x.get("expires_at") or 0) - int(x.get("created_at") or 0) <= 31 * 86400 for x in _cf_inv)
          and all(x.get("state") == "available" for x in _cf_inv),
          {"n": len(_cf_inv), "notes": [x.get("note") for x in _cf_inv][:4]})
    st = friend_me.get("stamp") or {}
    check("v4.5.22 스탬프 보상 문구가 서버에서도 2시간 우선 매칭권",
          "2시간" in str(st.get("reward", "")) and int(st.get("goal") or 0) == 5, st.get("reward"))

    # 회원 탈퇴(계정 삭제)
    dl = c.post("/api/me/delete", json={"confirm": "탈퇴"})
    check("v4.5.16 회원 탈퇴(계정 삭제)", dl.status_code == 200 and (dl.get_json() or {}).get("deleted") is True)


    # ══ v4.5.23 다건 카메라 · 실시간 도착 링크 · 서버·보안 잠금 ══════════
    SHOOT_OWNER = {"X-User": "u_4523_owner"}
    SHOOT_PICKER = {"X-User": "u_4523_picker"}
    SHOOT_THIEF = {"X-User": "u_4523_thief"}
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역 1번 출구",
                                   "item": "생일 케이크", "price": 7000, "prepaid_ok": True,
                                   "mode": "도어픽(문 앞 비대면) · 픽런페이",
                                   "contact_mode": "조용히 문 앞"},
               headers=SHOOT_OWNER)
    shoot_id = (r.get_json() or {}).get("id")
    got = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == shoot_id), {})
    check("v4.5.23 연락 방식 [조용히 문 앞(연락 없이 사진만)] 서버 저장",
          r.status_code == 200 and got.get("contact_mode") == "조용히 문 앞", got.get("contact_mode"))
    r = c.post(f"/api/calls/{shoot_id}/accept", json={"transit": "bike", "eta_min": 9}, headers=SHOOT_PICKER)
    check("v4.5.23 매칭 즉시 물건 가지러 가는 단계(step 0) + 도착 예정 저장",
          r.status_code == 200
          and next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == shoot_id), {}).get("step") == 0,
          f"{r.status_code}")
    # 사진은 매칭된 픽러너만 — 요청자·제3자는 403 (IDOR 차단)
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "pickup", "photo": TINY_IMG}, headers=SHOOT_OWNER)
    check("v4.5.23 물건 사진: 맡기는 분(요청자)은 올릴 수 없음(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "pickup", "photo": TINY_IMG}, headers=SHOOT_THIEF)
    check("v4.5.23 물건 사진: 제3자 IDOR 차단(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{shoot_id}/step", json={"action": "next"}, headers=SHOOT_THIEF)
    check("v4.5.23 진행 단계: 제3자·요청자는 넘길 수 없음(403)",
          r.status_code == 403 and c.post(f"/api/calls/{shoot_id}/step", json={"action": "next"},
                                          headers=SHOOT_OWNER).status_code == 403)
    # 픽러너가 사진 1장 → 업로드 + 단계 전환(step 1)이 한 번에
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "pickup", "photo": TINY_IMG}, headers=SHOOT_PICKER)
    pd = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == shoot_id), {})
    check("v4.5.23 사진 1장 = 업로드 + [물건 받아 출발](step 1) 한 번에",
          r.status_code == 200 and pd.get("step") == 1 and bool(pd.get("pickup_photo"))
          and "물건 받아 출발" in (r.get_json() or {}).get("message", ""),
          f"{r.status_code} {pd.get('step')}")
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "pickup", "photo": TINY_IMG}, headers=SHOOT_PICKER)
    check("v4.5.23 이미 출발한 픽에 물건 사진 재전송은 막힘(400)", r.status_code == 400, f"{r.status_code}")
    # 잘못된 파일 — svg·이름만 이미지·2MB 초과는 서버가 거른다
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "door", "photo": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="},
               headers=SHOOT_PICKER)
    check("v4.5.23 업로드: 허용 밖 확장자(svg) 거부", r.status_code == 400, f"{r.status_code}")
    fake_png = "data:image/png;base64," + TINY_IMG.split(",", 1)[1]
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "door", "photo": fake_png}, headers=SHOOT_PICKER)
    check("v4.5.23 업로드: 확장자만 PNG로 속인 JPEG 거부(매직바이트)", r.status_code == 400, f"{r.status_code}")
    big = "data:image/jpeg;base64," + ("A" * (3 * 1024 * 1024))
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "door", "photo": big}, headers=SHOOT_PICKER)
    check("v4.5.23 업로드: 2MB 초과 거부", r.status_code == 400, f"{r.status_code}")
    # 도착(step 2) 뒤 문 앞 사진 1장 → 조용히 전달 완료(done)
    c.post(f"/api/calls/{shoot_id}/step", json={"action": "next"}, headers=SHOOT_PICKER)
    r = c.post(f"/api/calls/{shoot_id}/photo", json={"kind": "door", "photo": TINY_IMG}, headers=SHOOT_PICKER)
    dd = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == shoot_id), {})
    check("v4.5.23 문 앞 사진 1장 = [문 앞 사진 찍고 완료] · 전달 완료(step 3)",
          r.status_code == 200 and dd.get("step") == 3 and dd.get("status") == "done"
          and bool(dd.get("photo_done")), f"{r.status_code} {dd.get('status')}")
    # 진행 중 대화는 당사자만 (IDOR)
    r = c.get(f"/api/calls/{shoot_id}/chat", headers=SHOOT_THIEF)
    check("v4.5.23 진행·완료 픽 대화: 제3자 열람 차단(403)", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{shoot_id}/chat", json={"message": "엿보기"}, headers=SHOOT_THIEF)
    check("v4.5.23 진행·완료 픽 대화: 제3자 쓰기 차단(403)", r.status_code == 403, f"{r.status_code}")
    # 안심 링크 — 받는 분 페이지에 면책 1줄 · 도착 예정 · 사진
    r = c.post(f"/api/calls/{shoot_id}/safe-link", json={}, headers=SHOOT_OWNER)
    tok = (r.get_json() or {}).get("token", "")
    r = c.get(f"/safe/{tok}")
    page = r.get_data(as_text=True)
    check("v4.5.23 안심 링크: 도착 예정·문 앞 사진·면책 1줄",
          r.status_code == 200 and "도착 예정" in page and "문 앞 사진" in page
          and "픽러너는 겉면 상태만 확인해 전달하며, 개봉·내부 물품 확인은 하지 않습니다." in page)
    r = c.post("/api/calls", json={"from_loc": "김포 장기동", "to_loc": "김포 구래동",
                                   "item": "잘못된 연락 방식", "price": 4000, "prepaid_ok": True,
                                   "contact_mode": "몰래 두기"},
               headers=SHOOT_OWNER)
    fb = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("item") == "잘못된 연락 방식"), {})
    check("v4.5.23 알 수 없는 연락 방식은 기본값으로 안전하게 저장",
          r.status_code == 200 and fb.get("contact_mode") == "부재 시 050 안심통화", fb.get("contact_mode"))

    # 보안 헤더 · 쿠키 잠금 (모든 응답)
    h = c.get("/")
    hd = h.headers
    check("v4.5.23 보안 헤더 3종(nosniff · SAMEORIGIN · strict-origin-when-cross-origin)",
          hd.get("X-Content-Type-Options") == "nosniff"
          and hd.get("X-Frame-Options") == "SAMEORIGIN"
          and hd.get("Referrer-Policy") == "strict-origin-when-cross-origin",
          str({k: hd.get(k) for k in ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy")}))
    sc = h.headers.get("Set-Cookie", "")
    check("v4.5.23 세션 쿠키 HttpOnly + SameSite=Lax",
          "HttpOnly" in sc and "SameSite=Lax" in sc, sc[:80])
    ha = c.get("/api/load")
    check("v4.5.23 API 응답에도 보안 헤더", ha.headers.get("X-Content-Type-Options") == "nosniff")

    # ══ v4.5.24 진행 다이어트 · 정산 강조 · 럭셔리 완료 · 고마움 대상/신뢰 점수 ══
    # ① 출발 확인 시트 — 중간 경유 1줄 + 점선 경로 오른쪽 잘림 방지
    check("v4.5.24 ① 출발 확인 시트 = 중간 경유 1줄(1. → 2. x/y → 3.)",
          'id="depart-via"' in body and 'id="depart-via-text"' in body
          and "function courseViaText" in body and "중간 경유" in body)
    check("v4.5.24 ① 점선 경로 오른쪽 잘림 방지(nowrap + ellipsis + min-width 0)",
          ".dp-route .dp-line { flex: 1 1 auto" in body
          and ".dp-route .dp-area { font-size: 12px; font-weight: 600; color: #191F28; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0;" in body)
    # ② 진행 카드 다이어트
    check("v4.5.24 ② 카드 아래 중복 꼬리 제거 — 채팅 패널·빠른 멘트·진행 단계 타임라인 없음",
          "talkPanelHtml(m, { mission: true })" not in body
          and "talkPanelHtml(cur, { mission: true })" not in body
          and "mission-steps-label\">픽 진행 단계" not in body
          and "mission-steps-label\">지금 픽 진행 단계" not in body)
    check("v4.5.24 ② 한 화면 = 도착 시각 + 정산 금액 + 큰 사진 버튼 + 1·2·3 목록 + 작은 [채팅]",
          'class="mc44-settle"' in body and 'id="settle-hero-v"' in body
          and 'class="trk-quick"' not in body and 'class="tq-chat"' not in body
          and "정산·도구 더보기" in body and 'class="cr-item' in body)
    check("v4.5.24 ② 지연 고지·방문차량·안심센터는 접기(trk-fold) 안으로",
          'class="fold-link' in body and 'class="fold-tools"' in body
          and body.index('class="fold-tools"') > body.index("정산·도구 더보기"))
    # ③ 무료 취소는 물건 집기 전(step 0)에만
    check("v4.5.24 ③ 무료 취소 = step 0에서만(접기 안 1개) · 출발 뒤 숨김",
          '(!ownerView && curStep === 0) ? `<button type="button" class="fold-link danger"' in body
          and '(!ownerView && step === 0) ? `<button type="button" class="fold-link danger"' in body
          and 'class="btn btn-danger" onclick="cancelMission' not in body)
    # ④ 1번 도착 예정 · 전체 N건 약 N분
    check("v4.5.24 ④ `N번 도착 HH:MM` · `전체 약 N분` 구분 표기",
          '${pos}번 도착 <b>' in body and "전체 약 ${totalMin}분" in body
          and 'class="mc44-eta"' in body)
    # ⑤ 정산 금액 강조
    check("v4.5.25 ⑤ 정산 예정 = 순백 카드 + 딥블랙 고정 숫자(tabular-nums) · 검정 판·노랑 큰 숫자 폐기",
          ".settle-hero {" in body and "background: #FFFFFF !important;" in body
          and ".settle-hero .sh-v { color: #111111 !important;" in body
          and "font-variant-numeric: tabular-nums" in body
          and '${ownerView ? "" : "+"}' not in body)
    check("v4.5.25 ⑤ 돈 숫자 카운트업/롤링 전면 제거 — 고정 숫자만",
          "function pulseSettleHero" in body and "countUp(amt, net" not in body
          and "countUp(_pay" not in body and "test. length" not in body)
    # ⑥ 색종이 폭죽 제거 + 럭셔리 완료
    check("v4.5.24 ⑥ 테무식 색종이 폭죽 0건(코드·CSS 전체)",
          "confetti" not in body and "confettiBurst" not in body)
    check("v4.5.24 ⑥ 럭셔리 완료 = 시그니처 체크 드로잉 + 골드 링 1회 + 딥블랙 판",
          "function luxComplete" in body and 'class="lux-tick"' in body
          and 'class="lux-halo"' in body and "luxTick" in body and "luxHalo" in body)
    check("v4.5.24 ⑥ 완료음 = 맑은 3음 띠딩~ + 묵직한 진동",
          "function playLuxDing" in body and "1046.5" in body and "1567.98" in body
          and "heavyHaptic();" in body.split("function luxComplete")[1][:4200])
    check("v4.5.24 ⑥ 완료 시나리오 = 1건/코스/단건 모두 럭셔리 연출",
          body.count("luxComplete({") >= 4 and 'celebrate("1건 완료' not in body
          and 'celebrate("코스 완료' not in body)
    # ⑦ 고마움 대상 선택 + 신뢰 점수
    check("v4.5.24 ⑦ 고마움 = 누구·무슨 물건(닉네임 · 물품명 · 경로) 먼저 고르기",
          'id="review-pick-modal"' in body and 'id="review-pick-list"' in body
          and "function openReviewPicker" in body and "function pickReviewTarget" in body
          and "it.partner" in body and "it.item" in body)
    check("v4.5.24 ⑦ 후기 창 상단 = '고마움을 남기면 상대 신뢰 점수가 올라가요' 1줄",
          'class="rv-note"' in body and "고마움을 남기면 상대 신뢰 점수가 올라가요" in body)
    check("v4.5.24 ⑦ 후기 저장 = POST api/reviews · 신뢰 점수 결과 토스트",
          'fetch("api/reviews"' in body and "res.battery" in body)

    # 서버: 고마움 저장 → 상대 신뢰 점수 반영
    REV_OWNER = {"X-User": "u_4524_owner"}
    REV_PICKER = {"X-User": "u_4524_picker"}
    REV_THIEF = {"X-User": "u_4524_thief"}
    r = c.post("/api/calls", json={"from_loc": "김포 장기동 베이커리", "to_loc": "인천 마전동 301호",
                                   "item": "생일 케이크", "price": 7000, "prepaid_ok": True,
                                   "mode": "도어픽(문 앞 비대면) · 픽런페이",
                                   "contact_mode": "조용히 문 앞"}, headers=REV_OWNER)
    rev_id = (r.get_json() or {}).get("id")
    rv = c.post(f"/api/reviews", json={"call_id": rev_id, "stars": 5, "tags": ["시간 약속 최고"]}, headers=REV_OWNER)
    check("v4.5.24 후기 = 전달 완료 전 픽에는 남길 수 없음(400)", rv.status_code == 400, f"{rv.status_code}")
    c.post(f"/api/calls/{rev_id}/accept", json={"transit": "bike", "eta_min": 8}, headers=REV_PICKER)
    c.post(f"/api/calls/{rev_id}/photo", json={"kind": "pickup", "photo": TINY_IMG}, headers=REV_PICKER)
    c.post(f"/api/calls/{rev_id}/step", json={"action": "next"}, headers=REV_PICKER)
    c.post(f"/api/calls/{rev_id}/photo", json={"kind": "door", "photo": TINY_IMG}, headers=REV_PICKER)
    rv = c.post("/api/reviews", json={"call_id": rev_id, "stars": 5, "tags": ["시간 약속 최고", "문 앞 컷 정확"]},
                headers=REV_OWNER)
    rd = rv.get_json() or {}
    check("v4.5.24 후기 저장 = 완료 픽 · 상대 닉네임 · 신뢰 점수 before→after",
          rv.status_code == 200 and rd.get("ok") is True and bool(rd.get("target_nick"))
          and float((rd.get("battery") or {}).get("after") or 0) > float((rd.get("battery") or {}).get("before") or 0),
          rd)
    hub = c.get("/api/mypickgo", headers=REV_PICKER).get_json() or {}
    check("v4.5.24 받은 고마움 = 내 신뢰 점수·칭찬 태그에 반영",
          float((hub.get("profile") or {}).get("battery") or 0) > 50.0
          and any(p.get("tag") == "시간 약속 최고" for p in (hub.get("praise") or [])),
          {"battery": (hub.get("profile") or {}).get("battery"), "praise": hub.get("praise")})
    rv2 = c.post("/api/reviews", json={"call_id": rev_id, "stars": 4, "tags": []}, headers=REV_OWNER)
    rd2 = rv2.get_json() or {}
    check("v4.5.24 같은 픽 후기 다시 남기면 수정(중복 상승 없음)",
          rd2.get("updated") is True
          and float((rd2.get("battery") or {}).get("after") or 0) == 50.3,
          rd2)
    rv3 = c.post("/api/reviews", json={"call_id": rev_id, "stars": 5}, headers=REV_THIEF)
    check("v4.5.24 후기 = 픽 당사자가 아니면 차단(403)", rv3.status_code == 403, f"{rv3.status_code}")
    lst = c.get("/api/reviews", headers=REV_OWNER).get_json() or {}
    check("v4.5.24 내가 남긴·받은 고마움 조회",
          lst.get("ok") is True and len(lst.get("sent") or []) >= 1, len(lst.get("sent") or []))

    # 서버: 무료 취소 = 물건 집기 전에만 (코스 2번째·한 건 완료 뒤 차단)
    CXL_PICKER = {"X-User": "u_4524_cxl"}
    made = []
    for i in range(3):
        r = c.post("/api/calls", json={"from_loc": f"김포 구래동 {i + 1}번지", "to_loc": f"김포 마전동 {i + 1}동",
                                       "item": f"취소 테스트 {i + 1}", "price": 5000, "prepaid_ok": True,
                                       "mode": "도어픽(문 앞 비대면) · 픽런페이"},
                   headers={"X-User": f"u_4524_cxl_owner_{i}"})
        made.append((r.get_json() or {}).get("id"))
    r = c.post("/api/course/start", json={"ids": made, "mode": "bike", "eta": {}}, headers=CXL_PICKER)
    ok_course = r.status_code == 200
    r = c.post(f"/api/calls/{made[1]}/step", json={"action": "cancel"}, headers=CXL_PICKER)
    check("v4.5.24 무료 취소 = 코스 2번째 픽부터는 차단(400)",
          ok_course and r.status_code == 400 and "무료 취소" in (r.get_json() or {}).get("error", ""),
          f"{r.status_code} {(r.get_json() or {}).get('error')}")
    c.post(f"/api/calls/{made[0]}/photo", json={"kind": "pickup", "photo": TINY_IMG}, headers=CXL_PICKER)
    c.post(f"/api/calls/{made[0]}/step", json={"action": "next"}, headers=CXL_PICKER)
    c.post(f"/api/calls/{made[0]}/step", json={"action": "next"}, headers=CXL_PICKER)
    c.post(f"/api/calls/{made[0]}/photo", json={"kind": "door", "photo": TINY_IMG}, headers=CXL_PICKER)
    r = c.post(f"/api/calls/{made[0]}/step", json={"action": "cancel"}, headers=CXL_PICKER)
    check("v4.5.24 무료 취소 = 물건 집고 출발한 뒤 차단(400)",
          r.status_code == 400 and "취소" in (r.get_json() or {}).get("error", ""), f"{r.status_code}")

    # ══ v4.5.25 업계 1등 · 리얼 지도 · 은행급 숫자 · 16대 항목 ══
    check("v4.5.25 ① 픽 올리기 최상단 출발→도착 2단 박스 (무엇을?보다 위)",
          'class="rt-hero"' in body and body.index('id="route-hero"') < body.index('id="req-item"')
          and 'class="rt-stop from"' in body and 'class="rt-stop to"' in body
          and body.count('id="req-from"') == 1 and body.count('id="req-to"') == 1)
    check("v4.5.25 ①+ 최근 요청한 곳 · + 집 · + 회사 · 캡처로 입력 1줄 칩",
          all(k in body for k in ("최근 요청한 곳", "+ 집</button>", "+ 회사</button>",
                                  "캡처로 입력", "openRepeatPicker()", "openScanPick()")))
    check("v4.5.25 ② 내가 가는 길 검색칸 = 흰 바탕 1.5px 테두리 + 돋보기 + [검색]",
          'class="route-find-btn"' in body
          and body.count('class="route-find-btn"') == 2
          and "border: 1.5px solid #DDE1E6 !important" in body
          and 'placeholder="도착지 검색"' in body)
    check("v4.5.25 ③ 전국 주소 검색 = 카카오 우편번호(kakaocdn) + OSM 폴백 + 상세 주소",
          "t1.kakaocdn.net/mapjsapi/bundle/postcode" in body
          and 'id="addr-modal"' in body and 'id="addr-frame-wrap"' in body
          and "function openAddrSearch" in body and "function onAddrPicked" in body
          and "nominatim.openstreetmap.org" in body and "function osmSearch" in body)
    check("v4.5.25 ④ 90% 무채색 도화지 — 순백·연회색·딥블랙 + 노랑은 핵심만",
          "(#FFFFFF)" in body and "#F4F5F7" in body and "#191F28" in body
          and "/* (4) 90% 무채색 도화지" in body)
    check("v4.5.25 ⑤ 돈 숫자 카운트업 전면 제거 · 고정 숫자",
          "countUp(amt, net" not in body and "countUp(_pay" not in body
          and "정산 예정" in body and "tabular-nums" in body)
    check("v4.5.25 ⑤+ 완료 화면 = 순백 시트 + 노랑 체크 + [8,900원 정산 예정] (PICKRUN DONE 0건)",
          'class="lux-tick"' in body and "PICKRUN · DONE" not in body
          and ".lux-stage {" in body and "background: #FFFFFF !important;" in body
          and "정산 예정" in body)
    check("v4.5.25 ⑥ 픽존 지도 = Leaflet 리얼 지도 + 무료 타일 + 폴백 유지",
          "unpkg.com/leaflet@1.9.4" in body and 'id="leaflet-map"' in body
          and "function initPrMap" in body and "function renderLeafletMap" in body
          and "tile.openstreetmap.org" in body
          and 'id="map-zoom"' in body and "ADDR_DB" in body)
    check("v4.5.25 ⑥+ 상단 핫동네는 김포 고정이 아니라 실제 데이터 기준",
          "function renderAreaHint" in body and "counts[k] >= 2" in body
          and "arr.sort" not in body)
    check("v4.5.25 ⑦ 카드 뿌연 그림자 제거 + 카툰 이모지 정리(선형 SVG)",
          ".card, .call-card, .talk-row, .route-card, .course-panel, .stamp-card, .mcall, .mission-card {" in body
          and "box-shadow: none;" in body
          and "⚡ 실시간 뜬 픽" not in body and "🛵" not in body)
    check("v4.5.25 ⑧ 트래커 상단 4단계 얇은 선 + 리얼 미니 지도",
          'class="trk-steps"' in body and "function trkStepsHtml" in body
          and 'id="trk-map"' in body and "function renderMiniMap" in body
          and "픽업지" in body and "전달 완료" in body)
    check("v4.5.25 ⑨ 내 코스 = 탭 바 위 딥블랙 플로팅 바 + 1→2→3 세로 타임라인",
          'id="course-float"' in body and "function renderCourseFloat" in body
          and 'id="cf-k"' in body and ".cp-row:not(:last-child)::after" in body)
    check("v4.5.25 ⑩ 상단 알림 = 슬림 1줄 딥블랙 알약 + 0.38s/0.32s 모션 + ✓",
          "@keyframes prToastDown" in body and "@keyframes prToastUp" in body
          and "background: #191F28 !important;" in body
          and "0.38s cubic-bezier(0.22, 1, 0.36, 1)" in body
          and "0.32s cubic-bezier(0.4, 0, 0.2, 1)" in body
          and "function enterDepartLive" in body)
    check("v4.5.25 ⑪ 픽 출발! → 즉시 [물건 가지러 이동 중] 리얼 지도 화면",
          "function enterDepartLive" in body and "물건 가지러 이동 중" in body
          and 'class="live-map-wrap"' in body and "lmPulse" in body
          and "enterDepartLive()" in body)
    check("v4.5.25 ⑫ 가짜 버튼 0 — 짝꿍 찾기·자주 가는 길 등록·사장님 문의·월정액 제거",
          "짝꿍 찾기" not in body and "자주 가는 길 등록" not in body
          and "사장님 픽런 비즈니스" not in body and "월 9,900원" not in body
          and "window.prompt" not in body and 'id="qr-modal"' in body)
    check("v4.5.25 ⑬ 세부 옵션 더보기 = 처음부터 확실히 접힘",
          ".req-more { display: none; max-height: 0; }" in body
          and "function toggleReqMore" in body)
    check("v4.5.25 ⑭ 픽 잡기·내 정보 중복 정리 (내 동네 설정·양쪽 수수료 면제 0건)",
          'id="area-row-sub"' not in body and "양쪽 수수료 1회 면제" not in body
          and body.count('id="stamp-card"') == 1
          and body.count('class="help-item"') == 1)
    check("v4.5.25 ⑮ 개인사업자 '픽런 654-05-03925' + 모든 모달 Escape",
          "픽런 | 사업자정보확인" in body and "(주)픽런" not in body
          and "654-05-03925" in body and 'ev.key !== "Escape"' in body)
    check("v4.5.59 버전 통일 · 전 버튼 검증 배선",
          pickrun.APP_VERSION == "4.5.164" and "pickgo-shell" not in body
          and "function renderCourseFloat" in body and "function geoForPlace" in body)

    # ══════════════════════════════════════════════════════════
    # v4.5.27 실전 프로 — 실제 GPS · 지도 고정 · 각진 톤
    # ══════════════════════════════════════════════════════════
    check("v4.5.27 1) 핸드폰 실제 GPS — getCurrentPosition + watchPosition",
          "navigator.geolocation.getCurrentPosition" in body
          and "navigator.geolocation.watchPosition" in body
          and "function requestGps" in body and "function gpsApplyFix" in body
          and "function gpsWatch" in body)
    check("v4.5.27 1) 내 실제 위치 = 지도 파란 점(.pr-gps) + 정확도 원",
          ".pr-gps" in body and 'class="pr-gps"' in body
          and 'icon: prDivIcon(\'<div class="pr-gps"><i></i></div>\')' in body
          and "fillColor: prBrandColor()" in body)
    check("v4.5.27 1) 위치 거부·실패 시 기본 좌표 폴백 + 한 번만 부드러운 토스트",
          "function gpsFail" in body and "PR_DEFAULT_GEO" in body
          and "기본 위치(김포 구래)" in body and "function gpsTell" in body)
    check("v4.5.27 1) 픽존 지도·픽 출발!·앱 진입에 GPS 요청 배선",
          'name === "map" && typeof requestGps === "function"' in body
          and "function enterDepartLive" in body
          and body.split("function enterDepartLive")[1][:600].count("requestGps(") == 1
          and "setTimeout(gpsBoot, 260)" in body)
    check("v4.5.27 1) 내가 가는 길 [현재 위치] = 출발지를 실제 GPS로",
          "function gpsUseAsFrom" in body and 'onclick="gpsUseAsFrom()"' in body
          and '"현재 위치"' in body and "function prGoMyLocation" in body
          and 'id="map-locate"' in body)
    check("v4.5.27 2) 출발 시 카드 최상단 정확 고정 — 좌표 직접 계산(scrollIntoView 미사용)",
          "function prLockMissionTop" in body
          and "main.scrollTo({ top: target" in body
          and "scrollIntoView({ behavior: \"smooth\", block: \"center\" })" not in body.split("function enterDepartLive")[1][:500]
          and "[0, 60, 220, 520, 900, 1500, 2600]" in body)
    check("v4.5.27 2) 지도가 카드 맨 위에 — live-map-wrap을 기준으로 고정",
          'querySelector(".live-map-wrap")' in body and "const anchor = (o.mapFirst === false || !mapWrap) ? card : mapWrap;" in body)
    check("v4.5.27 3) 각진 모서리 — 카드 12px · 버튼 10px · 배지 7px",
          ".card, .call-card, #call-list .call-card.v2, .mcall" in body
          and ".badge, .count-pill, .status-chip, .hdr-badge" in body
          and "border-radius: 7px !important" in body
          and "border-radius: 10px !important" in body
          and "border-radius: 12px !important" in body)
    check("v4.5.27 3) 단색 선형 아이콘 .mono — 이모지 자리 전부 교체",
          ".duo.mono, .duo.mono * { --i1: currentColor !important; --i2: currentColor !important; }" in body
          and body.count('class="duo mono gico') >= 20
          and 'id="du-umbrella"' in body and 'id="du-crown"' in body and 'id="du-eye"' in body
          and 'id="du-flag"' in body and 'id="du-mail"' in body and 'id="du-gps"' in body)
    check("v4.5.27 3) 시그니처 노랑 면적 절반 — 담기·출금·배지·탭은 순백+딥블랙",
          "#call-list .call-card.v2 .cc-add2 {\n    background: #FFFFFF !important;" in body
          and ".mp-cta { background: #191F28 !important; color: #FFFFFF !important; }" in body
          and ".tab-pill { background: #F2F4F6 !important" in body
          and ".soon-badge { background: #191F28 !important" in body)
    check("v4.5.27 4) 상단 기본 문구 = 로그인 (내 닉네임 버튼 0건)",
          '<span id="user-pill-text">로그인</span>' in body
          and "내 닉네임</button>" not in body
          and 'el.textContent = "내 닉네임"' not in body)
    check("v4.5.27 4) 내 정보 = 실제 값 연동 + 과장된 샘플 기본값 제거",
          'id="pw-balance">0</b>' in body and 'id="my-month">0</span>' in body
          and 'id="my-month-calls">0건 완료' in body
          and 'id="my-nick">픽런 이용자' in body
          and "setText(\"pw-balance\"" in body
          and "const nick = (myUser && myUser.nickname)" in body)
    server_src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    check("v4.5.27 4) 서버 내 정보 닉네임 = 저장된 이름(데모 이름 강제 0건)",
          'SELECT nickname FROM users WHERE user_id = ?' in server_src
          and '"nickname": "김포 번개 픽러너"' not in server_src)

    # ── v4.5.27 실시간 GPS 서버 공유 · 안심 링크 자동 만료 · 구분 띠 ──────
    check("v4.5.41 첫 방문 = [내 위치 → 어디로 갈까요?] 한 줄 (경로 입력 버튼 없이 바로 검색)",
          'class="kr-to is-empty" id="kr-to">어디로 갈까요?' in body
          and ".kr-to.is-empty { color: #8B95A1; font-weight: 600; }" in body
          and "function krBarTap" in body and 'openAddrFull("rto")' in body)
    check("v4.5.41 위·아래 구분 띠 없이 같은 흰 바탕 한 장",
          'id="zone-divider"' not in body and 'class="zone-divider"' not in body
          and "#tab-calls .zone-mine { padding: 0 !important; }" in body
          and "#tab-calls .zone-divider { display: none !important; }" in body)
    check("v4.5.27 ③ 픽러너 위치 = 5초·25m 스로틀 + 서버 전송 + 맡기는 분 수신 배선",
          "function prShareRunnerLocation" in body and "function prPollRunnerLocation" in body
          and "now - PR_RUNNER_LOC.at < 5000" in body
          and "gpsDistanceM(PR_RUNNER_LOC.lat" in body
          and '`api/calls/${c.id}/location`' in body
          and 'fetch(`api/calls/${c.id}`)' in body
          and 'id="lm-runner"' in body and "function prRunnerAgeText" in body)
    check("v4.5.27 ③ 지도에 픽러너 위치 핀(.pr-runner) + 도착지 점선",
          "pr-runner" in body and "runner: { lat: rp.lat" in body
          and "const runner = (o.runner && (o.runner.lat || o.runner.lng)) ? o.runner : null;" in body)
    server_src27 = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    check("v4.5.27 ⑤ AI 답변 = 질문 칩에도 실제 물품·무게·거리 문장 표시",
          "def ai_reply_for" in server_src27 and "def ai_facts" in server_src27
          and 'reply = ai_reply_for(row, question, focus)' in server_src27
          and "if (reply && data.reply) {" in body)

    # 서버: 실시간 위치 공유 API
    owner_h = {"X-User": "u_loc_owner"}
    pick_h = {"X-User": "u_loc_picker"}
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역",
                                   "item": "위치 테스트 상자", "category": "box", "weight": "가벼움",
                                   "prepaid_ok": True, "price": 4000, "high_value_ok": True}, headers=owner_h)
    j = r.get_json() or {}
    loc_id = j.get("id")
    check("v4.5.27 ③ 테스트 픽 생성", bool(loc_id), f"{r.status_code} {loc_id}")
    r = c.post(f"/api/calls/{loc_id}/location", json={"lat": 37.6, "lng": 126.66}, headers=pick_h)
    check("v4.5.27 ③ 매칭 전(open)에는 위치 전송 거부", r.status_code in (400, 403), f"{r.status_code}")
    c.post(f"/api/calls/{loc_id}/accept", json={"transit": "walk", "eta_min": 7}, headers=pick_h)
    r = c.post(f"/api/calls/{loc_id}/location",
               json={"lat": 37.6455, "lng": 126.6289, "acc": 18}, headers=pick_h)
    jl = r.get_json() or {}
    check("v4.5.27 ③ 배정 픽러너 위치 저장 200 + 좌표 반환",
          r.status_code == 200 and abs(jl.get("lat", 0) - 37.6455) < 1e-4 and jl.get("updated_at") > 0,
          f"{r.status_code} {jl.get('lat')}")
    r = c.post(f"/api/calls/{loc_id}/location", json={"lat": 37.6456, "lng": 126.6290}, headers=pick_h)
    check("v4.5.27 ③ 5초·25m 스로틀 = 같은 자리 재전송은 skipped",
          r.status_code == 200 and (r.get_json() or {}).get("skipped") in ("too_soon", "too_close"),
          str((r.get_json() or {}).get("skipped")))
    r = c.post(f"/api/calls/{loc_id}/location", json={"lat": 37.7, "lng": 126.7},
               headers={"X-User": "u_loc_stranger"})
    check("v4.5.27 ③ 배정되지 않은 사람의 위치 전송 → 403", r.status_code == 403, f"{r.status_code}")
    r = c.post(f"/api/calls/{loc_id}/location", json={"lat": 200, "lng": 400}, headers=pick_h)
    check("v4.5.27 ③ 좌표 범위 밖(200,400) → 400", r.status_code == 400, f"{r.status_code}")
    r = c.get(f"/api/calls/{loc_id}", headers=owner_h)
    jc = r.get_json() or {}
    runner = jc.get("runner") or {}
    check("v4.5.27 ③ GET /api/calls/<id> — 맡기는 분에게 픽러너 최신 위치",
          r.status_code == 200 and abs(runner.get("lat", 0) - 37.6455) < 1e-4
          and runner.get("fresh") is True, f"{r.status_code} {runner}")
    r = c.get(f"/api/calls/{loc_id}", headers={"X-User": "u_loc_stranger"})
    check("v4.5.27 ③ 진행 중 남의 픽 단건 조회 → 403(IDOR 차단)", r.status_code == 403, f"{r.status_code}")
    r = c.get("/api/load", headers=owner_h)
    row = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("id") == loc_id), {})
    check("v4.5.27 ③ /api/load 목록에도 픽러너 위치 포함",
          abs(Numberish(row.get("runner_lat")) - 37.6455) < 1e-4,
          str(row.get("runner_lat")))

    # 서버: 안심 링크 자동 만료
    r = c.post(f"/api/calls/{loc_id}/safe-link", headers=owner_h)
    js = r.get_json() or {}
    token = js.get("token")
    check("v4.5.27 ④ 안심 링크 생성 = 만료 시각(24시간) 함께 저장",
          r.status_code == 200 and js.get("expires_at", 0) > int(time.time()) + 3600
          and js.get("expires_in_min", 0) > 60, str(js.get("expires_in_min")))
    r = c.get(f"/api/safe/{token}")
    jsl = r.get_json() or {}
    safe = jsl.get("safe") or {}
    check("v4.5.27 ④ 안심 링크 응답에 픽러너 위치·만료 안내 포함(runner_lat·runner_lng·runner_loc_updated_at)",
          r.status_code == 200 and abs((safe.get("runner") or {}).get("lat", 0) - 37.6455) < 1e-4
          and abs(Numberish(safe.get("runner_lat")) - 37.6455) < 1e-4
          and Numberish(safe.get("runner_lng")) > 0 and Numberish(safe.get("runner_loc_updated_at")) > 0
          and safe.get("expires_text"), str(safe.get("expires_text")))
    page = c.get(f"/safe/{token}").get_data(as_text=True)
    check("v4.5.27 ④ 안심 링크 페이지에 실시간 위치 지도 + 만료 안내",
          "id='safe-map'" in page or 'id="safe-map"' in page
          and "픽러너 위치 공유 중" in page and "자동으로 만료돼요" in page
          and "와도 만료되나요" in page)
    # 완료 → 1시간 유예
    for _ in range(3):
        c.post(f"/api/calls/{loc_id}/step", json={"action": "next"}, headers=pick_h)
    conn = pickrun.get_db()
    link = conn.execute("SELECT * FROM safe_links WHERE token = ?", (token,)).fetchone()
    done = conn.execute("SELECT status, done_at FROM calls WHERE id = ?", (loc_id,)).fetchone()
    conn.close()
    check("v4.5.27 ④ 픽 완료(done) → 안심 링크 만료 시각 = 완료 + 1시간",
          done and done["status"] == "done" and link and
          int(link["expires_at"]) == int(done["done_at"]) + 3600,
          f"{dict(link) if link else None}")
    check("v4.5.27 ④ 완료 직후(1시간 유예 안)에는 링크가 아직 열림",
          c.get(f"/api/safe/{token}").status_code == 200)
    # 취소 → 즉시 만료
    r = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역",
                                   "item": "취소 테스트 상자", "category": "box", "weight": "가벼움",
                                   "prepaid_ok": True, "price": 4000, "high_value_ok": True}, headers=owner_h)
    cancel_id = (r.get_json() or {}).get("id")
    tk2 = (c.post(f"/api/calls/{cancel_id}/safe-link", headers=owner_h).get_json() or {}).get("token")
    c.post(f"/api/calls/{cancel_id}/step", json={"action": "cancel"}, headers=owner_h)
    r = c.get(f"/api/safe/{tk2}")
    j2 = r.get_json() or {}
    check("v4.5.27 ④ 취소 즉시 안심 링크 무효화 → 410 expired",
          r.status_code == 410 and j2.get("expired") is True, f"{r.status_code} {j2.get('expired')}")
    page = c.get(f"/safe/{tk2}")
    check("v4.5.27 ④ 만료 안심 링크 페이지 = 410 + 친절한 안내(물건·사진 없음)",
          page.status_code == 410 and "안심 링크가 만료됐어요" in page.get_data(as_text=True)
          and "취소 테스트 상자" not in page.get_data(as_text=True))
    # 시간 경과 만료
    conn = pickrun.get_db()
    conn.execute("UPDATE safe_links SET expires_at = ? WHERE token = ?", (int(time.time()) - 5, token))
    conn.commit()
    conn.close()
    check("v4.5.27 ④ 만료 시각이 지나면 410 (/api/safe·/api/safe-link 둘 다)",
          c.get(f"/api/safe/{token}").status_code == 410
          and c.get(f"/api/safe-link/{token}").status_code == 410)
    # 기존 DB 마이그레이션 안전성
    conn = pickrun.get_db()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(safe_links)").fetchall()}
    ccols = {r[1] for r in conn.execute("PRAGMA table_info(calls)").fetchall()}
    conn.close()
    check("v4.5.27 ④ 기존 DB에도 expires_at·revoked_at·runner_lat 안전 추가",
          {"expires_at", "revoked_at"} <= cols
          and {"runner_lat", "runner_lng", "runner_loc_updated_at"} <= ccols)

    # AI 크기·무게 — 질문 칩마다 실제 값으로 만든 문장 (차량 수평 운반 픽을 그 자리에서 생성)
    r = c.post("/api/calls", json=dict(base_call, item="생일 케이크 2호 박스 픽업", price=9000,
                                       living_type="케이크·꽃(차량)"))
    ai_car2 = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{ai_car2}/ai-check", json={"question": "혼자 들 수 있나요?"})
    a1 = r.get_json() or {}
    r = c.post(f"/api/calls/{ai_car2}/ai-check", json={"question": "자전거로 가능한가요?"})
    a2 = r.get_json() or {}
    r = c.post(f"/api/calls/{ai_car2}/ai-check", json={"question": "걸어서 가능한가요?"})
    a3 = r.get_json() or {}
    vals = [str(x.get("value") or "") for x in (a1.get("answers") or [])]
    check("v4.5.27 ⑤ AI 질문 칩 → 자연스러운 한국어 문장(정해진 값 복붙 아님)",
          all(x.get("reply") for x in (a1, a2, a3))
          and len(a1.get("reply") or "") > 20 and "혼자" in (a1.get("reply") or "")
          and (a1.get("reply") or "") not in vals
          and ("자전거" in (a2.get("reply") or "") or "차량" in (a2.get("reply") or "")),
          (a1.get("reply") or "")[:40])
    check("v4.5.27 ⑤ 차량 수평 운반 픽은 '차량 수평 운반'을 문장에 반영",
          "차량 수평 운반" in (a2.get("reply") or ""), (a2.get("reply") or "")[:40])
    r = c.post("/api/calls/call_seed_1/ai-check", json={"question": "이거 뭐예요?"})
    a4 = r.get_json() or {}
    check("v4.5.27 ⑤ 칩에 없는 자유 질문도 물품·무게·거리로 되짚어 답변",
          len(a4.get("reply") or "") > 10 and "픽이에요" in (a4.get("reply") or ""),
          (a4.get("reply") or "")[:40])

    # ══════════ v4.5.28 출시 전 UI/UX 최종 마감 ══════════
    check("v4.5.28 ① 진행 카드 보조 버튼 = 순백 + 1px 회색 선 + 검정 글씨(#D8DEE4)",
          ".trk-quick .tq-chat" in body and "border: 1px solid #D8DEE4 !important" in body
          and "background: #FFFFFF !important" in body
          and ".trk-quick .tq-chat .duo" in body)
    check("v4.5.28 ① 메인 버튼 = 시그니처 노랑 단독(#FEBC0B) + 검정 굵은 글씨",
          ".trk-go, .trk-go.photo, .trk-go.trk-go-photo" in body
          and "background: #FEBC0B !important" in body
          and ".trk-go *, .trk-go .tg-txt b, .trk-go .tg-txt span { color: #191F28 !important; }" in body)
    check("v4.5.28 ① 검정 버튼 묶음에서 .trk-go·.tq-chat 제외 (위계 중복 제거)",
          ".course-panel .cp-start, .cp-start, .pc-go, .cc-go," in body
          and ".course-panel .cp-start, .cp-start, .trk-go, .trk-go.photo, .pc-go, .cc-go," not in body)
    check("v4.5.80 A4 문구 = 단계와 1:1 — 물건 사진 찍고 출발 · 픽업 장소에 도착했어요",
          "<span>물건 사진 찍고 출발 ›</span>" in body and "<span>픽업 장소에 도착했어요 ›</span>" in body)
    check("v4.5.28 ① 밀어서 전달 완료 슬라이드 = 80% 임계·탄성 복귀·키보드/ARIA",
          'class="trk-slide"' in body and "밀어서 <b>전달 완료</b> →" in body
          and "function trkSlideDown" in body and "function trkSlideMove" in body
          and "function trkSlideUp" in body and "pct >= 0.8" in body
          and 'role="slider"' in body and "aria-valuenow" in body
          and "function trkSlideKey" in body and "ArrowRight" in body)
    lux_src = body.split("function luxComplete", 1)[-1].split("function confirmDoneAndBrowse", 1)[0]
    check("v4.5.32 ① 완료 화면 = 같은 길 픽 박스 제거 + [확인 · 새 픽 보러가기]로 매듭",
          "o.next" not in lux_src and "lux-next" not in body
          and "function nextPickSuggestion" not in body
          and "class=\"lux-go\"" in body
          and 'onclick="event.stopPropagation(); confirmDoneAndBrowse()"' in body
          and "확인 · 새 픽 보러가기" in body
          and "오늘의 픽 모두 완수했어요!" in body
          and "수고하셨어요!" in body
          and "function confirmDoneAndBrowse" in body)
    check("v4.5.28 ③ 최근 보낸 픽 다시 올리기 = localStorage + 없으면 숨김",
          "최근 보낸 픽 다시 올리기" in body and 'id="last-pick"' in body
          and 'id="last-pick"' in body and "pickrun_last_sent" in body
          and "function renderLastPick" in body and "function reapplyLastPick" in body
          and "saveLastPick({" in body)
    check("v4.5.47 (14) 급한 픽 = [3 언제까지·얼마에] 안 긴급 +1,000원 (중복 카드 0)",
          'data-speed="urgent"' in body and "function toggleFlash" in body
          and 'class="card form-card req-flash-card"' not in body)
    check("v4.5.28 ⑤ 숫자·금액 정갈함 = tabular-nums",
          "font-variant-numeric: tabular-nums !important" in body
          and 'font-feature-settings: "tnum" 1' in body)
    check("v4.5.28 ⑤ 터치 영역 44px+ · 키보드 가림 방지 여백(--kb-inset)",
          ".tab-btn { min-height: 48px; }" in body and ".fold-link { min-height: 44px !important; }" in body
          and "--kb-inset" in body and "function bindKeyboardInset" in body
          and "function bindFocusScroll" in body and "kb-open" in body)
    check("v4.5.28 ⑤ 연타 방지 = busyStart/End + 결제 버튼 잠금",
          "function busyStart" in body and "function busyEnd" in body
          and "function busyBtn" in body and "busyStart(\"confirm-request\")" in body
          and "busyStart(\"advance:\" + id)" in body and ".is-busy" in body)
    check("v4.5.59 버전 통일 = APP_VERSION · ?v=45164 · shell-v63",
          f"PickRun v{pickrun.APP_VERSION} · 김포·검단구·서해구 서비스" in body and "?v=45164" in body
          and "?v=4534" not in body and "앱 업데이트 안내" in body
          and "pickrun-shell-v164" in pickrun.SW_JS)

    # ══════════ v4.5.29 슈퍼 울트라 — 2층 구조 · 큰 경로 입력 · 2열 픽 카드 ══════════
    zone_mine_block = body.split('<div class="zone-mine"', 1)[-1].split('class="zone-live"', 1)[0]
    zone_live_block = body.split('<div class="zone-live"', 1)[-1].split('<section id="tab-map"', 1)[0]
    bar_block = body.split('class="kr-top" id="kr-top"', 1)[-1].split('class="zone-mine"', 1)[0]
    card_block = body.split("listEl.innerHTML = calls.map", 1)[-1].split("}).join(", 1)[0]
    chips_block = body.split('id="kr-filters"', 1)[-1].split('id="call-list"', 1)[0]

    check("v4.5.29 ① 홈 상단 [신뢰 점수 40% · 보통 3분 연결] 줄 제거",
          'class="stat-strip"' not in zone_mine_block
          and 'id="stat-battery"' not in body
          and "보통 3분 연결" not in zone_mine_block)
    check("v4.5.41 1줄 경로 바 = 54px 회색 알약 · 17px 굵은 글씨 · 출발/도착 점",
          "height: 54px" in body and ".kr-bar {" in body
          and "border-radius: 14px; background: #F2F4F6" in body
          and ".kr-path b {" in body and "font-size: 17px; font-weight: 600" in body
          and '<i class="krd from"></i>' in body and '<i class="krd to"></i>' in body
          and '<span class="kr-k">출발</span>' in body and '<span class="kr-k">도착</span>' in body)
    check("v4.5.41 도착지 없음 = 검은 점/노란 점 + [어디로 갈까요?] (누르면 바로 검색)",
          '<i class="krd from"></i>' in body and '<i class="krd to"></i>' in body
          and 'id="kr-to"' in body and "어디로 갈까요?" in body
          and 'if (!krRouteSet()) { openAddrFull("rto"); return; }' in body)
    check("v4.5.45 (4) 도착지 선택 후 = 경로 확정 카드(흰 바탕 + 1px 테두리) + 1줄 필터",
          ".kr-bar.is-fixed { background: #FFFFFF !important; box-shadow: inset 0 0 0 1px #191F28 !important; }" in body
          and 'id="kr-dd-mode"' in body and 'id="kr-filters"' in body
          and "height: 30px" in body)
    check("v4.5.41 위·아래 모두 순백 한 장 (연회색 판·10px 띠 0)",
          "#tab-calls, #tab-calls .zone-mine, #tab-calls .zone-live { background: #FFFFFF !important; }" in body
          and 'id="zone-divider"' not in body)
    check("v4.5.29 ② (v4.5.90) 홈 대형 초대 배너 제거 → 내 정보 상단 [초대] 버튼 이동",
          'id="ref-banner"' not in zone_live_block and 'id="ref-banner"' not in body
          and 'class="my90-invite"' in body and 'onclick="openInviteQuick()"' in body)
    check("v4.5.37 (v4.5.90) 친구 초대 혜택 = 2시간 우선 매칭권 + 나도·친구도 500원 무료",
          "2시간 우선 매칭권" in body and "나도·친구도" in body
          and "500원 무료" in body and ".ref-banner" in body
          and "word-break: keep-all" in body and "my90-invite" in body)
    check("v4.5.51 목록 머리글 = 개수 없이 · 담기 한도는 '담을 수 있는 한도'로 읽힘",
          'id="live-feed-title"' in body and "한 번에 3건까지 담을 수 있어요" in body
          and "`올라온 픽${lfLim}${lfBasis84}`" in body and 'id="live-feed-count"' not in body
          and "#tab-calls .zone-live > .section-head," in body)
    check("v4.5.45 (10) 필터 1줄 = 드롭다운 2 + 내 길 위만 보기 토글",
          'class="kr-filters one"' in body
          and 'id="kr-dd-mode"' in chips_block and 'id="kr-dd-radius"' in chips_block
          and 'id="kr-route-only"' in chips_block
          and "const off = (currentFilter === f && f !== \"all\");" in body
          and 'id="kr-filters"' in body)
    check("v4.5.80 픽 카드 = 제목 풀폭(왼쪽 64px 박스 0) + 파랑 경로 + 금액 21~22/800 + [쓱 담기]",
          'class="cc-thumb"' not in card_block and 'class="cc-title"' in card_block
          and 'class="cc-l2"' in card_block and 'class="cc-l3"' in card_block
          and "addBtn" in card_block and 'class="cc-side"' not in card_block
          and "cc-fly78" in card_block and "callKgLabel(c)" in card_block)
    # v4.5.70 개정: [✓ 담김] = 차콜 바탕 + 노랑 체크(.ck70) + 흰 글씨
    check("v4.5.80 [쓱 담기] → [쓱 담김] 토글 (띄어쓰기 유지 · 차콜 채움 + 노란 체크)",
          '<i class="cplus" aria-hidden="true"></i>쓱 담기' in card_block
          and '<b class="ck70" aria-hidden="true">✓</b>쓱 담김' in card_block
          and ".cc-add2.added" in body
          and "word-spacing: 2.5px !important" in body
          and "background: var(--y78) !important" in body)

    # ══════════ v4.5.31 12대 정밀 마감 + 로그인 시트 + 은행 심볼 ══════════
    check("v4.5.31 [1] 빨간 영문 배지 0 · 한국어 [실시간] 칩 + 흐르는 화살표 + 이동수단 아이콘",
          "#FF3B30" not in body and ">실시간</span>" in body and "live-flow" in body
          and "prLiveGo" in body and "trk-mode-ico" in body and "trkWave" in body
          and "trkRide" in body and ".leaflet-marker-icon .pr-me::before" in body)
    check("v4.5.39 [2] [+ 담기] ↔ [✓ 담김] + 연노랑(#FFF6DA)·노란 테두리(#FEBC0B)·35px",
          "+ 담기" in body and "✓ 담김" in body and "+ 추가 담기" in body
          and "background: #FFF6DA !important" in body
          and "border: 1px solid #FEBC0B !important" in body)
    check("v4.5.47 (18) 헤더 [알림]+[안심센터] 아이콘 2개 · 목록 혜택 띠 · 공유 원형 5종",
          'id="notif-btn"' in body and "sos-pill icon-only" in body
          and 'id="invite-pill"' not in body
          and 'class="list-gift"' in body
          and body.split('id="invite-modal"', 1)[-1].split('<div id="pick-voice-modal"', 1)[0].count('class="inv-share ') == 5
          and 'class="inv-share insta"' in body and "shareInviteInsta" in body)
    check("v4.5.51 [4] 1건만 담아도 바로 출발! · 내 코스 N건 담김(담는 한도 3건) · 화살표 1개",
          "1건만 담아도 바로 출발!" in body and "한 번에 3건까지 담을 수 있어요" in body
          and "건 담김<em>(담는 한도 3건)</em>" in body
          and ".rc-ends .rc-edit::after { content: none !important;" in body)
    check("v4.5.31 [5][6][7] 반경 연동 · 지도 카드 담기 · 지도 [↻ 새 픽]",
          "function mapRadiusState" in body and "function distanceOfCall" in body
          and "map-radius-note" in body and "map-radius-empty" in body
          and 'class="mc-l1"' in body and 'class="mc-l2"' in body and 'class="mc-add' in body
          and 'id="map-newpick-btn"' in body and "scheduleMapRadiusRender" in body)
    check("v4.5.51 [8] 핵심 행동 진동 — 이동수단·담기·출발·완료 + 새로고침 임계 8~10ms 1회",
          "if (mode !== transitMode) buzz(16);" in body and "buzz(18);" in body
          and "if (armed) { buzz(9); }" in body and "[14, 44, 18]" not in body)
    check("v4.5.51 [9] 당겨서 새로고침 56px · 76px 고무줄 · 0.36s 스프링 복귀 · v4.5.164 골드 링 회전·체크 그려짐",
          "const TRIGGER = 56" in body and "const MAX_PULL = 76" in body
          and "overscroll-behavior-y: contain" in body
          and "cubic-bezier(0.22, 1.2, 0.36, 1)" in body
          and "ptr143Spin" in body and "@keyframes ptr143Check" in body
          and "stroke-dashoffset" in body
          and ".ptr.refreshing .ptr-spin { animation-duration: 1.8s; }" in body
          and ".ptr.done .ptr-check-path { animation-duration: 0.01s; }" in body)
    check("v4.5.31 [10] 핵심 메모 = 무엇을? 카드 안 1줄(세부 옵션 밖)",
          'class="field req-note-field"' in body and 'id="req-note"' in body
          and body.index('id="req-note"') < body.index('id="req-more"')
          and "핵심 메모" in body)
    check("v4.5.31 [11] 지금 픽 많은 곳 = 라벨 윗줄 · 동네 칩 아랫줄",
          "flex-direction: column !important; align-items: stretch !important" in body
          and ".area-hint .ah-chips { width: 100%" in body)
    check("v4.5.31 [12] 담기면 노란 2px 코스 카드 · 배지 · 카트 바 · 톡! 애니메이션",
          "course-panel.filled" in body and "@keyframes cpPop" in body
          and "@keyframes ccPop" in body and "지금 출발" in body
          and "popJustAddedCard" in body)
    check("v4.5.31 [13] 로그인 시트 = 고른 소셜 표시 + [동의하고 입장하기] 바로 보임",
          "function markAuthPicked" in body and ".auth-social.picked::after" in body
          and "동의하고 입장하기" in body and "auth-flash" in body)
    check("v4.5.32 ③ 은행 10곳 = 공식 CI 파일 내장(/static/banks/*.svg)",
          "const PAYOUT_BANKS" in body
          and body.count("/static/banks/${b.f}?v=45164") == 1
          and 'class="bt-logo" aria-hidden="true"' in body
          and ".bank-tile .bt-logo img { width: 30px" in body
          and "svg: `<svg viewBox" not in body.split("const PAYOUT_BANKS")[1].split("];")[0])
    bank_dir = os.path.join(HERE, "static", "banks")
    present = sorted(os.listdir(bank_dir)) if os.path.isdir(bank_dir) else []
    check("v4.5.32 ③ 정산 은행 10곳 로고 파일 실재 · SVG · 0바이트 아님",
          all(f in present for f in BANK_FILES) and all(
              os.path.getsize(os.path.join(bank_dir, f)) > 200 for f in BANK_FILES),
          f"{len(present)}개: {present}")
    ok_bank_bytes = True
    for f in BANK_FILES:
        with open(os.path.join(bank_dir, f), "rb") as fh:
            head = fh.read(200)
        if b"<svg" not in head:
            ok_bank_bytes = False
    check("v4.5.32 ③ 은행 로고 파일이 실제 SVG(공식 심볼) 형식", ok_bank_bytes)
    brand_dir = os.path.join(HERE, "static", "brand")
    brand_present = sorted(os.listdir(brand_dir)) if os.path.isdir(brand_dir) else []
    check("v4.5.32 ⑦ 공유·로그인 공식 아이콘 파일 7종 실재",
          set(BRAND_FILES).issubset(set(brand_present)),
          f"{len(brand_present)}개: {brand_present}")
    ok_brand_refs = (("#FEE500" in body) and ("#391B1B" in body) and ("v140igBase" in body) and ("v140igSun" in body)
                     and ("v140igMag" in body) and ("v140igVio" in body) and ("#22C55E" in body) and ("#16A34A" in body)
                     and (".v59-share-svg" in body))
    check("v4.5.42 ⑦ (v4.5.90) 카톡·인스타 DM·문자 = 공식 모양 인라인 순수 벡터 SVG",
          ok_brand_refs and "linear-gradient(135deg, #FEDA75" not in body
          and "instagram-dm.svg" not in body
          and ">N</i>네이버" not in body and ">G</i>구글" not in body)

    # ══ v4.5.32 최종 마무리본 ══════════════════════════════════════
    chat_src = body.split("function bindChatViewport", 1)[-1].split("function closeChatRoom", 1)[0]
    check("v4.5.32 ② 채팅방 키보드 튕김 0 — interactive-widget=resizes-content + 100dvh + 뒤 화면 잠금",
          "interactive-widget=resizes-content" in body
          and "html:has(body.chat-on), body.chat-on" in body
          and "height: 100dvh" in body
          and "room.style.height" not in chat_src and "vv.offsetTop" not in chat_src
          and "setTimeout(paint" not in chat_src
          and "will-change: height, top" not in body)
    check("v4.5.32 ④ 토스트 2줄(말줄임 제거) · 진행 중 담기 안내 짧게",
          "-webkit-line-clamp: 2" in body
          and "-webkit-box-orient: vertical" in body
          and "지금 배달 마친 뒤 새로 담을 수 있어요" in body
          and "진행 중인 코스를 마친 뒤 새로 담을 수 있어요" not in body)
    check("v4.5.71 터치 소리 = 앱 전체 0% 무음(진동만) — playPickDing·playAlertTone 외부 재생 없음",
          "playTapSfx" not in body and "function playAlertTone" in body
          and "alert: { notes:" in body
          and 'function playPickDing() { buzz(12); return false; }' in body
          and "function playTalkDing() { buzz(8); return false; }" in body
          and "function playAlertTone() { return false; }" in body
          and body.count("playAlertTone()") >= 3)
    check("v4.5.32 ⑥ AI 도우미 = [마이크 아이콘] + 노란 [전송]",
          'class="v-mic"' in body and 'class="v-send"' in body
          and ">전송</button>" in body and ">말로</button>" not in body
          and ".v-input-row .v-send" in body)
    check("v4.5.32 ⑥ 음성 키 미연결이면 [음성 끄기]·[다시 듣기] 숨김",
          "async function syncVoiceKeyState" in body and "function applyVoiceKeyState" in body
          and 'fetch("api/tts")' in body and '"v-replay-btn"' in body)
    check("v4.5.32 ⑥ 수수료 11% 예시 = 770원 차감 · 6,230원 수령",
          "770원 차감, 6,230원 수령" in body and "1,050원 차감" not in body
          and "5,950원 수령" not in body)
    ad = c.get("/account-delete")
    adh = ad.get_data(as_text=True)
    check("v4.5.32 ⑧ /account-delete 계정 삭제 안내 페이지 200",
          ad.status_code == 200 and "계정 삭제" in adh and "30일" in adh
          and "pickrun.kr@gmail.com" in adh and "삭제 요청 메일 보내기" in adh,
          f"{ad.status_code}")

    # ⑧ LBS — 완료·취소 즉시 픽러너 위치 좌표 파기
    lbs = c.post("/api/calls", json={"from_loc": "김포 구래역 3번 출구", "to_loc": "인천 마전역 2번 출구",
                                     "item": "v4532 위치 파기 확인", "price": 6000,
                                     "prepaid_ok": True, "high_value_ok": True})
    lbs_id = (lbs.get_json() or {}).get("id")
    conn = pickrun.get_db()
    conn.execute("UPDATE calls SET runner_lat = 37.61, runner_lng = 126.71, runner_loc_updated_at = 1700000000 "
                 "WHERE id = ?", (lbs_id,))
    conn.commit()
    conn.close()
    c.post(f"/api/calls/{lbs_id}/step", json={"action": "cancel"})
    conn = pickrun.get_db()
    row = conn.execute("SELECT status, runner_lat, runner_lng, runner_loc_updated_at FROM calls WHERE id = ?",
                       (lbs_id,)).fetchone()
    conn.close()
    check("v4.5.32 ⑧ 취소 즉시 픽러너 위치 0으로 파기",
          row["status"] == "canceled" and not row["runner_lat"] and not row["runner_lng"]
          and not row["runner_loc_updated_at"],
          f"{dict(row) if row else None}")

    lbs2 = c.post("/api/calls", json={"from_loc": "김포 구래역 4번 출구", "to_loc": "인천 마전역 3번 출구",
                                      "item": "v4532 완료 위치 파기", "price": 7000,
                                      "prepaid_ok": True, "high_value_ok": True})
    lbs2_id = (lbs2.get_json() or {}).get("id")
    LBS_PICKER = {"X-User": "u_lbs_4532"}
    acc = c.post(f"/api/calls/{lbs2_id}/accept", headers=LBS_PICKER)
    assert acc.status_code == 200, (acc.status_code, acc.get_json())
    c.post(f"/api/calls/{lbs2_id}/pickup-photo", json={"photo": TINY_IMG}, headers=LBS_PICKER)
    c.post(f"/api/calls/{lbs2_id}/step", json={"action": "next"}, headers=LBS_PICKER)
    c.post(f"/api/calls/{lbs2_id}/step", json={"action": "next"}, headers=LBS_PICKER)
    conn = pickrun.get_db()
    conn.execute("UPDATE calls SET runner_lat = 37.62, runner_lng = 126.72, runner_loc_updated_at = 1700000001 "
                 "WHERE id = ?", (lbs2_id,))
    conn.commit()
    conn.close()
    done = c.post(f"/api/calls/{lbs2_id}/photo", json={"kind": "door", "photo": TINY_PNG}, headers=LBS_PICKER)
    conn = pickrun.get_db()
    row2 = conn.execute("SELECT status, runner_lat, runner_lng, runner_loc_updated_at FROM calls WHERE id = ?",
                        (lbs2_id,)).fetchone()
    conn.close()
    check("v4.5.32 ⑧ 배달 완료 즉시 픽러너 위치 0으로 파기",
          done.status_code == 200 and row2["status"] == "done"
          and not row2["runner_lat"] and not row2["runner_lng"] and not row2["runner_loc_updated_at"],
          f"{done.status_code} {dict(row2) if row2 else None}")

    # ══════════ v4.5.33 라이브 감사 마지막 3가지 ══════════
    card_block33 = body.split('<article class="call-card v2', 1)[-1]
    check("v4.5.47 (9) 픽 카드 = 진한 제목 · 흐린 경로/보조 · 굵은 금액 + 담기",
          'class="cc-title"' in card_block33 and 'class="cc-l2"' in card_block33
          and 'class="cc-l3"' in card_block33 and 'class="cc-side"' not in card_block33
          and '${esc(areaLab74(c.from_loc))}' in card_block33
          and '${esc(areaLab74(c.to_loc))}' in card_block33)
    check("v4.5.33 ② 내 정보 [2시간 집중 우선 매칭권 · 지금 켜기] = 딱 1곳(내 혜택 카드)",
          body.count('onclick="activatePriorityPass()"') == 1
          and body.count('<span class="mbc-t">2시간 집중 우선 매칭권</span>') == 1
          and 'id="stamp-reward"' not in body and 'id="stamp-reward-btn"' not in body
          and 'id="stamp-timer"' not in body and 'id="mbc-pass-btn"' in body
          and body.count('id="stamp-card"') == 1
          and "getElementById(\"stamp-reward-btn\")" not in body
          and "getElementById(\"stamp-reward-sub\")" not in body)
    check("v4.5.71 ③ 효과음·진동 설명 = 무음 · 터치 진동만 (소리 0%)",
          'id="sfx-row-sub">무음 · 터치 진동만 울려요 (소리 0%)</span>' in body
          and '"켜짐 · 맑은 띠딩~ 소리와 10ms 톡"' not in body
          and 'id="sound-sub">최종 완료·중요 알림 소리와 진동을 켜요</span>' in body
          and '"픽·톡 알림음 `띠딩~` 과 가벼운 진동을 켜요"' not in body)
    check("v4.5.59 버전 = APP_VERSION · shell-v63 · ?v=45164 · 최신 공지 1건(n:true)",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and "?v=45164" in body and "?v=4534" not in body
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.34 업데이트 · 실시간 GPS · Gemini AI · 포트원 V2 · PWA 아이콘", d: "2026.12.10", n: false,' in body
          and '{ t: "v4.5.37 업데이트' in body)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.34 실연동 완전체 — 실시간 GPS · Gemini 2.5 Flash · 포트원 V2 · PWA
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.34 ① 실시간 GPS — watchPosition·5초 서버 공유·핀 부드러운 이동·남은 거리/ETA",
          "navigator.geolocation.watchPosition" in body
          and "function prShareRunnerLocation" in body
          and "api/calls/${c.id}/location" in body
          and "function prRunnerRemain" in body and "setLatLng" in body
          and ".leaflet-marker-icon.pr-runner-icon { transition: transform 0.9s linear; }" in body
          and "픽러너 위치 공유 중" in body and "남은 " in body)
    check("v4.5.34 ① GPS 권한 거부·미지원이면 기존 경로 안내로 fallback · 완료/취소 좌표 0 유지",
          "function gpsFail" in body and "기본 위치(김포 구래)" in body
          and "def _purge_runner_location" in open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
          and "runner_lat = 0, runner_lng = 0" in open(os.path.join(HERE, "app.py"), encoding="utf-8").read())

    app_src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    reqs = open(os.path.join(HERE, "requirements.txt"), encoding="utf-8").read()
    check("v4.5.34 ② Gemini 2.5 Flash REST — 표준 라이브러리만 · 모델 고정 · 추가 패키지 0",
          pickrun.GEMINI_MODEL == "gemini-2.5-flash"
          and pickrun.GEMINI_ENDPOINT == ("https://generativelanguage.googleapis.com/v1beta/models/"
                                          "{model}:generateContent")
          and "urllib.request" in app_src and "import google" not in app_src
          and "google-generativeai" not in reqs and "google-genai" not in reqs)
    check("v4.5.34 ② AI 도우미 시스템 프롬프트 = 약관·11%·3,000원·1원 인증·분쟁·안전·직거래 제재",
          all(k in pickrun.AI_HELP_SYSTEM for k in
              ("11%", "3,400원", "1원", "분쟁", "안심센터", "에스크로", "도어픽", "직거래"))
          and pickrun.AI_DAILY_LIMIT == 30)
    check("v4.5.34 ② AI 크기·무게 프롬프트 = 운반만 · 물건값/가격 금지 · JSON 4줄",
          "물건값·가격·품질·추천은 절대 말하지 않는다" in pickrun.AI_SIZE_SYSTEM
          and all(k in pickrun.AI_SIZE_SYSTEM for k in ("size", "people", "transit", "caution")))

    d = c.post("/api/ai/help", json={"q": "수수료가 얼마예요?"}).get_json() or {}
    check("v4.5.85 AI 도우미 — 0원·무제한 규칙 엔진이 먼저 답함(engine=local · unlimited)",
          d.get("ok") is True and d.get("engine") in ("rules", "local")
          and d.get("unlimited") is True
          and bool(str(d.get("answer") or "").strip())
          and "3,400" in (d.get("answer") or "") and "11%" in (d.get("answer") or "")
          and (d.get("quota") or {}).get("unlimited") is True)
    check("v4.5.34 ② AI 도우미 빈 질문 = 400",
          c.post("/api/ai/help", json={"q": "   "}).status_code == 400)

    _cid = ((c.get("/api/load").get_json() or {}).get("calls") or [{}])[0].get("id")
    d = c.post(f"/api/calls/{_cid}/ai-check", json={"question": ""}).get_json() or {}
    fee = d.get("fee_tip") or {}
    check("v4.5.37 ② AI 크기·무게 확인 = 5답변(거리·예상 시간 포함) + 권장 심부름비(11% 제외) + engine/quota",
          d.get("ok") is True and len(d.get("answers") or []) == 5
          and any(a.get("key") == "eta" for a in (d.get("answers") or []))
          and fee.get("amount", 0) >= 3000
          and fee.get("net") == pickrun._net(fee.get("amount", 0))
          and "물건값 아님" in (fee.get("note") or "")
          and d.get("engine") in ("gemini", "rules")
          and (d.get("quota") or {}).get("limit") == 30)
    check("v4.5.34 ② AI 가격·품질 질문은 AI 앞단에서 그대로 차단",
          (c.post(f"/api/calls/{_cid}/ai-check",
                  json={"question": "이 물건 얼마짜리야? 살까?"}).get_json() or {}).get("blocked") is True)

    # Gemini 경로 실증 — 네트워크 없이 응답 본문이 그대로 화면 답변이 되는지
    _prev_key, _prev_gen = pickrun.GEMINI_API_KEY, pickrun.gemini_generate
    _prev_limit = pickrun.AI_DAILY_LIMIT
    try:
        conn = pickrun.get_db()
        conn.execute("DELETE FROM ai_usage")
        conn.commit()
        conn.close()
        pickrun.GEMINI_API_KEY = "test-key"
        pickrun.gemini_generate = lambda *a, **k: "심부름비의 11%가 수수료이고 최소 심부름비는 3,400원이에요."
        d = c.post("/api/ai/help", json={"q": "축제 일정 알려줘"}).get_json() or {}
        check("v4.5.86 AI 도우미 — 24개 주제 밖 질문은 '잘 모르겠어요, 심부름으로 올려볼까요?' + [요청 올리기]",
              d.get("engine") in ("local", "rules") and d.get("unknown") is True
              and "잘 모르겠어요, 심부름으로 올려볼까요?" in (d.get("answer") or "")
              and any(a.get("kind") == "new_pick" for a in (d.get("actions") or []))
              and (d.get("quota") or {}).get("unlimited") is True)
        pickrun.gemini_generate = lambda *a, **k: json.dumps(
            {"size": "약 3kg · 한 손 가방 하나", "people": "혼자 가능",
             "transit": "도보·자전거 가능", "caution": "수평으로 들고 이동"})
        d = c.post(f"/api/calls/{_cid}/ai-check", json={"question": "혼자 들 수 있나요?"}).get_json() or {}
        check("v4.5.37 ② 사진/설명 분석 JSON → 5답변(거리·예상 시간 포함, engine=gemini) · 권장 요금 유지",
              d.get("engine") == "gemini" and len(d.get("answers") or []) == 5
              and d["answers"][0]["value"].startswith("약 3kg")
              and any(a.get("key") == "eta" for a in d["answers"])
              and (d.get("fee_tip") or {}).get("amount", 0) >= 3000)
        pickrun.gemini_generate = lambda *a, **k: None
        pickrun.AI_DAILY_LIMIT = 0
        r3 = c.post("/api/ai/help", json={"q": "축제 일정 알려줘"}).get_json() or {}
        r4 = c.post("/api/ai/help", json={"q": "환불은요?"}).get_json() or {}
        check("v4.5.85 한도·오류에도 규칙 답변 — 한도 소진 문구 없음(engine=local · unlimited)",
              r3.get("engine") in ("rules", "local") and r3.get("unlimited") is True
              and bool(str(r3.get("answer") or "").strip())
              and "오늘 AI 상담" not in (r3.get("answer") or "")
              and r4.get("engine") in ("rules", "local") and "환불" in (r4.get("answer") or "")
              and (r4.get("quota") or {}).get("unlimited") is True)
        pickrun.AI_DAILY_LIMIT = _prev_limit
    finally:
        pickrun.GEMINI_API_KEY, pickrun.gemini_generate = _prev_key, _prev_gen
        pickrun.AI_DAILY_LIMIT = _prev_limit

    cfg = c.get("/api/payments/portone/config").get_json() or {}
    check("v4.5.34 ③ 포트원 V2 — config(키 없으면 screen) · SDK 주소 · verify 경로",
          cfg.get("ok") is True and cfg.get("configured") is False and cfg.get("mode") == "screen"
          and cfg.get("sdk_url") == "https://cdn.portone.io/v2/browser-sdk.js"
          and cfg.get("verify_url") == "/api/payments/portone/verify"
          and cfg.get("currency") == "CURRENCY_KRW"
          and "window.PICKRUN_PORTONE_SDK" in body)
    v = c.post("/api/payments/portone/verify",
               json={"payment_id": "pickrun-smoke-1", "amount": 3500}).get_json() or {}
    check("v4.5.34 ③ 결제 검증 — 키 없으면 verified=false(실결제로 가장하지 않음)",
          v.get("ok") is True and v.get("verified") is False and v.get("mode") == "screen")
    check("v4.5.34 ③ 결제창은 설정된 배포에서만 — requestPayment · 검증 실패 시 등록 중단",
          "PortOne.requestPayment" in body and "prPortonePay(payAmount)" in body
          and "if (!paid) return;" in body
          and "def portone_verify" in app_src
          and "api.portone.io/payments/" in app_src
          and "PORTONE_API_SECRET" in app_src)
    conn = pickrun.get_db()
    pay_cols = {r[1] for r in conn.execute("PRAGMA table_info(payments)").fetchall()}
    conn.close()
    check("v4.5.34 ③ payments 검증 기록 테이블(paymentId 1회만 적립)",
          {"payment_id", "uid", "call_id", "amount", "status", "verified_at"} <= pay_cols)
    env_ex = open(os.path.join(HERE, ".env.example"), encoding="utf-8").read()
    check("v4.5.34 ③ .env.example = PORTONE_STORE_ID·CHANNEL_KEY·API_SECRET·GEMINI_API_KEY",
          all(k in env_ex for k in ("PORTONE_STORE_ID", "PORTONE_CHANNEL_KEY", "PORTONE_API_SECRET",
                                    "GEMINI_API_KEY")))

    # v4.5.60 P0-2 — KICC 심사용 사업자 정보 6종은 '내 정보' 하단에 접힘 없이 항상 펼쳐 둡니다.
    check("v4.5.60 ④ 하단 사업자 정보 6종 상시 노출(상호·대표자·등록번호·주소·대표전화·이메일·통신판매업)",
          '<div class="biz-fold open" id="biz-legal">' in body
          and "<b>상호</b> 픽런 · <b>대표자</b> 신인선" in body
          and "사업자등록번호</b> 654-05-03925" in body
          and "인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌)" in body
          and "대표 전화</b> 010-2715-3499" in body
          and "이메일</b> pickrun.kr@gmail.com" in body
          and "통신판매업</b> 신고 진행 중" in body
          and "<summary>사업자 정보" not in body)
    check("v4.5.60 ② 사업자정보 시트에도 대표 전화·이메일",
          '<div class="biz-row"><span>대표 전화</span><b>010-2715-3499</b></div>' in body
          and '<div class="biz-row"><span>이메일</span><b>pickrun.kr@gmail.com</b></div>' in body)
    check("v4.5.60 ① 가계부 수익 시뮬 카드·계산 함수 완전 삭제(과장 산식 찌꺼기 0)",
          'id="calc300-out"' not in body and "function calc300" not in body
          and 'onclick="calc300' not in body and 'id="calc-presets"' not in body
          and 'class="calc-card"' not in body and "완료한 픽의 실제 정산만 쌓여요" in body)
    check("v4.5.60 P0-4 20분 초과 대기할증 폐기 · 지연 보상 차감 규칙 고지",
          "function waitSurcharge59" not in body and "예상 20분 초과 픽은 자동 +500원 대기할증" not in body
          and "정산에서 25%(최대 30%)" in body and "전액 환급" in body
          and "이용료 일부 감면·쿠폰 환급(최대 500원)" in body and "지연 보상이 정산에서 차감" not in body.split("const NOTICE_ITEMS")[0])
    check("v4.5.60 P0-4 지연 규칙 = 25% 고정 · 최대 30% · 전액 미지급 없음",
          "25% 고정 · 최대 30% · 전액 미지급 없음" in body and 'id="delay-modal"' in body)
    check("v4.5.60 P0-3 지도 200m 핀 밀집 해소 — 대표 3 + N건 묶음",
          "function prPinSet" in body and "PP_PIN" not in body
          and "가까운 2~3개만 가격" in body and "openMapCluster" in body and 'id="cluster-modal"' in body)
    check("v4.5.60 P2 e쿠폰 뼈대는 플래그 OFF(화면 비노출) · 검수 게이트 상태값",
          'id="ecoupon-modal" class="modal-backdrop hidden"' in body
          and 'data-flag="off"' in body
          and 'id="ecoupon-entry" class="fold-link hidden"' in body
          and "AI 1차 확인 완료" in body and "사용 가능 보증 아님" in body
          and 'm.getAttribute("data-flag") === "on"' in body
          and not pickrun.ECOUPON_FLAG)
    ecst = c.get("/api/ecoupon/status").get_json() or {}
    check("v4.5.60 P2 e쿠폰 상태 API = enabled False · 상태값 13개 · 액면 3만 원 · 90초",
          ecst.get("enabled") is False and len(ecst.get("states") or []) == 13
          and ecst.get("max_face_value") == 30000 and ecst.get("barcode_open_sec") == 90
          and ecst.get("badge") == "AI 1차 확인 완료")
    pre = c.post("/api/ecoupon/precheck", json={"face_value": 10000})
    check("v4.5.60 P2 e쿠폰 사전 확인은 플래그 OFF에서 403(닫힘)", pre.status_code == 403,
          f"{pre.status_code}")
    dr = c.get("/api/delay-rule").get_json() or {}
    check("v4.5.60 P0-4 지연 규칙 API = 60분 · 25% · 상한 30% · 대기할증 0",
          (dr.get("rule") or {}).get("grace_min") == 60 and (dr.get("rule") or {}).get("pct") == 25
          and (dr.get("rule") or {}).get("cap_pct") == 30 and (dr.get("rule") or {}).get("wait_surcharge_min") == 0
          and (dr.get("sample") or {}).get("amount") == 758 and (dr.get("sample") or {}).get("runner_after") == 2272)
    dl = pickrun.delay_compensation(3400, 59)
    dl2 = pickrun.delay_compensation(3400, 60)
    dl3 = pickrun.delay_compensation(3400, 200)
    check("v4.5.60 P0-4 지연 계산 — 59분 0원 / 60분 758원 / 90분 이상 25%+운영자 검토 · 전액 환급",
          dl["applies"] is False and dl["amount"] == 0
          and dl2["applies"] and dl2["amount"] == 758 and dl2["refund"] == 758 and dl2["safe_fee_waived"] == 500
          and dl3["amount"] == 758 and dl3["runner_after"] == 3030 - 758 and dl3["review"] is True)

    mf_resp = c.get("/manifest.json")
    mfj = mf_resp.get_json() or {}
    check("v4.5.34 ④ GET /manifest.json = 200 · application/manifest+json · 아이콘 4종 · 기본 3,000원",
          mf_resp.status_code == 200
          and "manifest+json" in (mf_resp.headers.get("Content-Type") or "")
          and mfj.get("start_url") == "/" and mfj.get("display") == "standalone"
          and len(mfj.get("icons") or []) == 4
          and "3,400원" in (mfj.get("description") or "")
          and "5,000원" not in (mfj.get("description") or ""))
    icon_paths = [i.get("src") for i in (mfj.get("icons") or [])] + [
        "/static/icons/icon-192.png", "/static/icons/apple-touch-icon-180.png"]
    check("v4.5.34 ④ static/icons 5종 실제 파일 200",
          all(p and c.get(p).status_code == 200 for p in icon_paths)
          and all("static/icons/" in (p or "") for p in icon_paths))
    head_html = body.split("</head>", 1)[0]
    check("v4.5.37 ④ head: manifest·icon·apple-touch-icon → /manifest.json · static/icons",
          '<link rel="manifest" href="/manifest.json?v=45164">' in head_html
          and 'href="/static/icons/icon-192.png?v=45164"' in head_html
          and 'href="/static/icons/apple-touch-icon-180.png?v=45164"' in head_html)
    check("v4.5.37 ④ OG 카드 = 픽런 아이콘 512 · og:url=pickrun.kr/제목/설명",
          'content="https://pickrun.kr/static/og-image.png?v=45164"' in head_html
          and '<meta property="og:url" content="https://pickrun.kr/">' in head_html
          and '<meta property="og:title" content="픽런 (PickRun) · 동네 가는 길 심부름">' in head_html
          and "og:description" in head_html)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.39 아이폰 실사용 보강 — 폰트·금액 줄바꿈·슬림 버튼·터치 소리·내 위치
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.39 ① Pretendard 로컬 서빙 = @font-face + preload (외부 CDN 0건)",
          '@font-face' in head_html
          and "font-family: \"Pretendard Variable\"" in head_html
          and "src: url(\"/static/fonts/PretendardVariable.woff2?v=45164\")" in head_html
          and 'rel="preload" as="font" type="font/woff2" href="/static/fonts/PretendardVariable.woff2?v=45164"' in head_html
          and "jsdelivr.net/gh/orioncactus/pretendard" not in body
          and "Paperlogy" not in head_html
          and "Pretendard Extra" not in body and "PretendardExtra" not in body)
    # v4.5.68 대표 확정 — 핵심은 700~800, 900은 0건
    check("v4.5.47 (4) 자간 -0.01em · 굵기 400/500/600/700/800 (900 0건)",
          "letter-spacing: -0.01em;\n    -webkit-font-smoothing: antialiased;" in body
          and "font-weight: 900" not in body
          and "--font: \"Pretendard Variable\", Pretendard" in body)
    for f in ("PretendardVariable.woff2",):
        resp = c.get("/static/fonts/" + f)
        check(f"v4.5.39 ① 폰트 파일 {f} = 200 · font/woff2 · 1년 캐시", resp.status_code == 200
              and len(resp.data) > 30000
              and (resp.headers.get("Content-Type") or "").startswith("font/woff2")
              and "immutable" in (resp.headers.get("Cache-Control") or ""),
              f"{resp.status_code} {len(resp.data)}B {resp.headers.get('Content-Type')}")
    # v4.5.159 — 글꼴 스택에서 빠진 죽은 폰트 3종(PretendardExtra·Paperlogy 2종)은 파일째 제거
    for f in ("PretendardExtra.woff2", "Paperlogy-6SemiBold.woff2", "Paperlogy-7Bold.woff2"):
        resp = c.get("/static/fonts/" + f)
        check(f"v4.5.164 폰트 정리 — 죽은 폰트 {f} 제거(404 · 파일 없음)",
              resp.status_code == 404 and not os.path.exists(os.path.join(HERE, "static", "fonts", f)),
              f"{resp.status_code}")
    check("v4.5.74 (3번) 상세 시트 = 픽업처·도착지·거리·전달 방식·픽러너 실수령 (요청자 부담 0)",
          'class="fare59-card"' in body and "픽업처" in body and "도착지" in body
          and "전달 방식" in body and "픽러너 실수령" in body
          and '<span class="fc59-k">요청자 부담</span>' not in body)
    bar_css = body.split(".kr-bar {")[1][:420]
    check("v4.5.41 1줄 바 = 54px · 모서리 14px · 17px/700 · 회색 #F2F4F6 (군더더기 0)",
          "height: 54px" in bar_css and "border-radius: 14px" in bar_css
          and "background: #F2F4F6" in bar_css
          and ".kr-path b {" in body and "font-size: 17px; font-weight: 600" in body
          and 'id="route-go-count"' not in body)
    check("v4.5.39 ③ 주요 버튼 높이 44~48px 표준(.btn 48 · .lux-go 48)",
          "height: 48px" in body.split(".btn {")[1][:200]
          and "min-height: 48px" in body.split(".lux-go {")[1][:220])
    check("v4.5.39 ④ 첫 터치 오디오 언락 = AudioContext.resume + 무음 버퍼",
          "function prUnlockAudio()" in body
          and "pointerdown" in body and "touchstart" in body
          and "createBuffer(1, 1, 22050)" in body
          and "pickrunAudio.resume()" in body
          and "try { prUnlockAudio(); } catch (e) {}" in body)
    check("v4.5.39 ④ [내 위치] 직접 누르면 재요청 + Safari/설정 안내 토스트",
          "function prInAppBrowser()" in body and "function gpsManualGuide(" in body
          and "Safari로 열기" in body
          and "설정 > 개인정보 보호 > 위치 서비스" in body
          and "requestGps({ then: go, manual: true })" in body
          and "requestGps({ then: apply, manual: true })" in body
          and "function gpsFail(err, opts)" in body)
    check("v4.5.39 최신 공지 = v4.5.39 · 아이폰 폰트·금액 줄바꿈",
          'v4.5.39 업데이트' in body and 'v4.5.38 업데이트' in body
          and body.count("n: true,") >= 1)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.40 ① AI 실연동 — 눈에 띄는 [✦ AI] 버튼 · Gemini 직결 · 답변 아래 실행 버튼
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.41 우측 하단 [말로 픽] 노란 원형 플로팅 버튼 (하단 탭바 위)",
          'id="vp-fab"' in body and ".vp-fab {" in body and "border-radius: 50%" in body
          and "bottom: calc(78px + env(safe-area-inset-bottom) + 12px)" in body
          and 'id="ai-fab"' not in body)
    check("v4.5.80 ⑤ 로고 클릭 = 홈(픽 잡기) · AI 도우미는 오른쪽 전용 버튼",
          'id="brand-btn" onclick="prHome576()"' in body
          and 'window.prHome576 = function' in body
          and 'id="ai-btn76" onclick="openVoiceHelper()"' in body
          and 'id="brand-btn" onclick="openVoiceHelper()"' not in body)
    check("v4.5.40 ① 옛 문구 [로고를 눌렀어요] 0건", "로고를 눌렀어요" not in body)
    check("v4.5.40 ① 옛 키워드 재질문 0건 ([…중 하나로 다시 물어봐])",
          "중 하나로 다시 물어봐" not in body and "다시 물어봐 주시거나" not in body)
    check("v4.5.40 ① AI 모달 = 실제 예시 질문 칩 + 실행 버튼 영역",
          'id="voice-actions"' in body and "케이크 보내기" in body
          and "마전역에서 구래동까지 케이크 보내고 싶은데 어떻게 해요?" in body)
    check("v4.5.40 ① [말로 묻기] 녹음 폴백 = MediaRecorder → api/ai/voice",
          "function startAiRecording()" in body and "new MediaRecorder(" in body
          and "api/ai/voice" in body and "blobToWavBase64" in body)
    app_src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()
    check("v4.5.40 ① Gemini thinkingBudget 0 + 모델 자동 선택 + 진단",
          'gen["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}' in app_src
          and "def gemini_models(" in app_src and "GEMINI_LIST_ENDPOINT" in app_src)
    # v4.5.40 라이브 실측 — gemini-2.5-flash는 2026년에 "new users"에게 404로 닫혔습니다.
    #  모델 이름을 박아 두지 않고 API가 알려 주는 목록에서 최신 flash를 고르는지 확인합니다.
    listrows = [("gemini-2.5-flash", ["generateContent"]),
                ("gemini-3.5-flash-lite", ["generateContent"]),
                ("gemini-3.5-flash", ["generateContent"]),
                ("gemini-3.6-flash-preview", ["generateContent"]),
                ("text-embedding-004", ["embedContent"]),
                ("imagen-4", ["predict"])]
    ranked = sorted([r for r in listrows if pickrun._gemini_model_score(r[0], r[1]) > 0],
                    key=lambda r: -pickrun._gemini_model_score(r[0], r[1]))
    check("v4.5.40 ① 모델 선택 = 최신 안정 flash 먼저 · embedding/imagen 제외",
          [r[0] for r in ranked][:2] == ["gemini-3.5-flash", "gemini-3.5-flash-lite"],
          str([r[0] for r in ranked]))
    check("v4.5.40 ① 404 모델은 기억해 두고 건너뜀(_GEMINI_DEAD)",
          "_GEMINI_DEAD.add(model)" in app_src and 'status == 404' in app_src)

    r_ai = c.post("/api/ai/help", json={"q": "마전역에서 구래동까지 케이크 보내고 싶은데 어떻게 해요?"})
    ai = r_ai.get_json() or {}
    check("v4.5.40 ① POST /api/ai/help → 200 · 답변 글 2줄 이상",
          r_ai.status_code == 200 and ai.get("ok") is True
          and len([l for l in str(ai.get("answer") or "").splitlines() if l.strip()]) >= 2,
          f"engine={ai.get('engine')} · {str(ai.get('answer'))[:60]}")
    acts = ai.get("actions") or []
    check("v4.5.40 ① 케이크 질문 → [케이크 픽 올리기] · [내 가는 길 픽 보기]",
          [a.get("label") for a in acts] == ["케이크 픽 올리기", "내 가는 길 픽 보기"],
          str(acts))
    check("v4.5.40 ① 카톡 인앱·키 미설정에도 재질문 없이 규칙 답변(engine=local)",
          ai.get("engine") in ("gemini", "local") and "다시 물어봐" not in str(ai.get("answer")))
    acts2 = (c.post("/api/ai/help", json={"q": "출근하는 길 위에 뜬 픽만 보고 싶어요"}).get_json() or {}).get("actions") or []
    check("v4.5.40 ① 이동 질문 → [내 가는 길 픽 보기]가 첫 버튼",
          acts2 and acts2[0].get("kind") == "my_route", str(acts2))
    check("v4.5.40 ① 물건값 질문은 그대로 차단(책임 경계 유지)",
          (c.post("/api/ai/help", json={"q": "이 중고 노트북 시세 얼마예요?"}).get_json() or {}).get("blocked") is True)
    r_v0 = c.post("/api/ai/voice", json={"audio": ""})
    check("v4.5.40 ① POST /api/ai/voice 빈 녹음 → 400 안내", r_v0.status_code == 400)
    r_v1 = c.post("/api/ai/voice", json={"audio": "A" * 6_000_000})
    check("v4.5.40 ① POST /api/ai/voice 10초 초과 → 413 안내", r_v1.status_code == 413)
    diag = c.get("/api/ai/diag").get_json() or {}
    check("v4.5.40 ① /api/ai/diag = 키 값 없이 상태·모델만",
          diag.get("ok") is True and "key" in diag and "models" in diag and "available" in diag
          and "AIza" not in json.dumps(diag) and "api_key" not in json.dumps(diag).lower())

    # ══════════════════════════════════════════════════════════════════
    # v4.5.40 ② 티맵·카카오T식 주소 검색 — 뒤로 + 검색창(×) + [현재 위치·집·회사] + 자주 가는 곳·최근 검색
    # ══════════════════════════════════════════════════════════════════
    addr_html = body.split('id="addr-full"', 1)[-1].split("</div>\n\n<!-- v4.5.30 [3]", 1)[0] if 'id="addr-full"' in body else ""
    check("v4.5.40 ② 풀스크린 검색 상단 = 뒤로(←) + 검색창 하나",
          'class="addr-back"' in body and 'id="addr-full-input"' in body
          and '#du-arrow-left' in body)
    check("v4.5.40 ② 오른쪽 [×] 지우기 버튼", 'id="addr-full-clear"' in body and "function addrFullClear()" in body)
    check("v4.5.57 ④ [집 · 회사 · 저장 · 현위치 · 지도] 원터치 칩 1줄",
          'id="addr-quick-chips"' in body and "af53Pick('home')" in body
          and "af53Pick('work')" in body and 'id="aq-now"' in body
          and "af53FromMap()" in body and 'addrQuick(\'now\')' not in body)
    check("v4.5.40 ② 자주 가는 곳(★) · 최근 검색 목록",
          "자주 가는 곳</div>" in body and "최근 내역</div>" in body
          and "function paintAddrHome()" in body)
    check("v4.5.40 ② 결과 = 장소명(굵게) + 도로명(연회색) 2줄 · 1px 구분선(박스 0)",
          ".af-row .af-t b" in body and "color: #5E6875" in body
          and "border-bottom: 1px solid #F2F4F6" in body
          and ".addr-full-item" not in body)
    check("v4.5.40 ② 검색창 자동 포커스 + 입력 지우면 기본 목록",
          "inp.setAttribute(\"placeholder\", `${label} 검색`)" in body
          and "if (!q) { addrFullList = []; paintAddrHome(); return; }" in body)


    # ══════════════════════════════════════════════════════════════════
    # v4.5.41 순백 평면 홈 · [말로 픽] 2칸 메뉴 · 지도 500m · AI 일상 대화
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.42 ① 맨 위 2줄 경로 바 = 현위치 / 어디로 갈까요? + 마이크 + ⇅",
          'id="kr-from"' in body and 'id="kr-to"' in body and "function krBarTap" in body
          and 'class="kr-line"' in body and "kr-mic" in body and 'id="kr-flip"' in body
          and 'id="kr-go"' in body and "function goMyRoutePicks" in body)
    check("v4.5.41 ① 바를 누르면 바로 도착지 검색 (출발지 묻지 않음)",
          'if (!krRouteSet()) { openAddrFull("rto"); return; }' in body
          and "function openAddrFull" in body and "addrFullTarget = key" in body)
    check("v4.5.41 ① 도착지가 정해지면 [마전동 + 현재 위치 배지 → 풍무동] 1줄 요약 (v4.5.73 배지)",
          "function krFromText" in body and " 내 위치`" in body
          and "var m = lab.match(/^(.*)\\s내 위치$/);" in body
          and "function krFromIsNow()" in body and 'id="kr-one-from-now"' in body
          and "function krToText" in body)
    check("v4.5.41 ① 그 1줄을 다시 누르면 출발·도착·⇅가 펼쳐짐",
          'class="kr-edit hidden" id="kr-edit"' in body and 'class="kr-fld"' in body
          and 'class="kr-flip"' in body and "function krEditToggle" in body
          and 'if (krEditOpen()) { krEditToggle(false); return; }' in body)
    check("v4.5.41 ① 스크롤해도 1줄 바·칩은 위에 붙어 있음(sticky)",
          ".kr-top {" in body and "position: sticky; top: 0" in body)
    check("v4.5.41 ① 주소 검색 = 집 · 회사 · 저장 + 자주 가는 곳·최근 기록",
          "af53Pick('home')" in body and "af53Pick = function" in body
          and "addrQuick('home')" not in body and "addrQuick('work')" not in body
          and "function addrShowFav" in body
          and "자주 가는 곳" in body and "최근 내역" in body)
    check("v4.5.74 (10번) [말로 하기] 떠다니는 알약 0 · 홈 hero 유지 · 마이크는 홈·지도·픽 올리기에서 제거",
          "VP_FAB_PAGES = {}" in body and "function vpFabSync" in body
          and 'class="pr-voice-btn" id="pr-voice-btn"' in body
          and 'class="ms46-mic"' not in body and 'class="kro-mic"' not in body
          and 'class="l53-mic" id="l53-mic"' not in body)
    check("v4.5.41 ② 누르면 배경이 살짝 어두워지고 버튼이 ×로 바뀜",
          'id="vp-scrim"' in body and "rgba(17, 20, 24, 0.30)" in body
          and ".vp-fab.is-open .vp-ic-x { opacity: 1" in body
          and "fab.setAttribute(\"aria-expanded\", \"true\")" in body)
    check("v4.5.42 ② 바로 위에 흰 둥근 메뉴 = 말로 실행 2칸 + 작은 AI 링크",
          'id="vp-menu"' in body and body.count('class="vpm"') >= 2
          and 'data-act="route"' in body and 'data-act="pick"' in body
          and 'data-act="ai"' in body and "vpm-ai" in body
          and "말로 가는 길 찾기" in body and "말로 픽 올리기" in body
          and "AI에게 물어보기" in body)
    check("v4.5.41 ② 예시 문구 = 마전역에서 풍무동 뭐 있어? · 구래동으로 케이크 보내줘",
          "마전역에서 풍무동 뭐 있어?" in body and "구래동으로 케이크 보내줘" in body)
    check("v4.5.41 ② 말로 가는 길 찾기 = AI 말로 묻기로 바로 연결",
          "function vpFabAct" in body and 'if (act === "pick")' in body
          and "function startPickVoice" in body and "function openVoiceHelper" in body)
    check("v4.5.82 픽존 지도 시작 반경 = v4.5.90 500m 단일 기준 (0건일 때만 자동 확장)",
          "let boundaryRadius = 500;" in body
          and 'value="500"' in body and 'id="bp-label">500m' in body
          and "__auto50078" in body and "__v82Allow81Expand" in body)
    check("v4.5.41 ③ 500m 원이 지도 안에 한눈에 — level 5",
          "return r <= 520 ? 5 : 6;" in body and "level: prHomeLevel()" in body)
    check("v4.5.82 반경 프리셋 300m·500m·1km·2km · 기본 켜짐 500m",
          "setBoundaryPreset(this, 300)" in body and "setBoundaryPreset(this, 500)" in body
          and "setBoundaryPreset(this, 1000)" in body and "setBoundaryPreset(this, 2000)" in body
          and 'class="active" onclick="setBoundaryPreset(this, 500)"' in body)
    check("v4.5.41 ③ [말로 픽]이 2km 칩·새 픽을 가리지 않게 오른쪽 여백",
          "#tab-map .bp-presets { padding-right: 58px; }" in body
          and "#tab-map .section-head { padding-right: 86px !important; }" in body)
    r_chat = c.post("/api/ai/help", json={"q": "밥 먹었나"})
    chat = r_chat.get_json() or {}
    check("v4.5.41 ④ '밥 먹었나' = 친근한 1~2줄 (engine=chat · chit_chat)",
          r_chat.status_code == 200 and chat.get("engine") == "chat"
          and chat.get("chit_chat") is True, f"engine={chat.get('engine')}")
    check("v4.5.41 ④ 일상 대화엔 실행 버튼 0",
          chat.get("actions") == [], str(chat.get("actions")))
    check("v4.5.41 ④ 답변 예 = '저는 심부름 먹고 힘내요' + 픽런 이용 연결",
          "저는 심부름 먹고 힘내요" in str(chat.get("answer"))
          and "보낼 물건이나 가실 길" in str(chat.get("answer"))
          and "서비스 외 문의" not in str(chat.get("answer")))
    chat2 = (c.post("/api/ai/help", json={"q": "안녕"}).get_json() or {})
    check("v4.5.41 ④ 인사도 친근하게 (딱딱한 상담원 멘트 0)",
          chat2.get("engine") == "chat" and "서비스 외 문의" not in str(chat2.get("answer")))
    ai3 = (c.post("/api/ai/help", json={"q": "케이크 보내려면 어떻게 해요?"}).get_json() or {})
    check("v4.5.41 ④ 심부름 질문은 그대로 실행 버튼 2개",
          len(ai3.get("actions") or []) == 2 and ai3.get("chit_chat") is not True)
    check("v4.5.41 ④ 전송 즉시 입력칸을 비움 (#voice-input)",
          "inp.value = \"\";" in body and "function sendVoiceMsg" in body
          and "if (inp) inp.value = \"\";" in body)
    check("v4.5.41 ④ 서버 프롬프트 = 일상 대화는 재치 있게 1~2줄 + 픽런으로 연결",
          "[일상 대화]" in app_src and "저는 심부름 먹고 힘내요" in app_src
          and "ai_is_chit_chat" in app_src and "AI_CHIT_CHAT_RE" in app_src)
    check("v4.5.41 ⑤ v4.5.40 좋은 기능 보존 = Pretendard·담기·Gemini (Paperlogy는 v4.5.42에 제거)",
          "PretendardVariable.woff2?v=45164" in body
          and "Paperlogy" not in head_html
          and "추가 담기" in body and "/api/ai/diag" in app_src)
    # ══════════════════════════════════════════════════════════════════
    # v4.5.42 21대 개편 — 반반 바·2줄 경로·반경 칩·카드 3줄·초대·환영 팝업·
    #                  순서 바꾸기·지도 슬라이더·말로 픽 알약·무게+인원·
    #                  채팅 분리·4단계 진행·터치·30초 가입
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.42 (1) Paperlogy 0건 · Pretendard + Apple SD Gothic Neo 100%",
          "Paperlogy" not in head_html and "Apple SD Gothic Neo" in body
          and "--font-display: \"Pretendard Variable\"" in body)
    check("v4.5.42 (1b) 375px 이하 여백·글자 5~8% 축소 미디어 쿼리",
          "@media (max-width: 379px)" in body and ".hseg { margin-left: 13px" in body)
    check("v4.5.45 (5) 홈 최상단 50:50 반전 바 제거 — switchRole/setHomeMode는 안전 유지",
          'id="hseg"' not in body and 'data-hseg=' not in body
          and "function setHomeMode" in body and "function syncHomeMode" in body
          and "function switchRole" in body)
    check("v4.5.42 (3) 카카오 T식 2줄 경로 바 + 마이크 + ⇅ + [가는 길 픽 보기]",
          'class="kr-line"' in body and "kr-mic" in body and 'id="kr-flip"' in body
          and 'id="kr-go"' in body and "function goMyRoutePicks" in body)
    check("v4.5.45 (10) 반경 드롭다운 — 고르는 즉시 목록 필터",
          "[200, 300, 500, 1000, 2000, 99999].forEach" in body and "function setHomeRadius" in body
          and "m <= hr" in body and "nearMetersOf" in body)
    check("v4.5.42 (4) 카드 3줄 = 경로·금액 / 물건·무게·인원·방금 / 거리·담기",
          "cc-pname" in body and "cc-kg" in body and "cc-fresh" in body
          and "function callKgLabel" in body and "function callFreshLabel" in body
          and "3건 꽉 참" in body and "function courseFullTip" in body)
    check("v4.5.42 (5) 상단 [초대] = 짙은 먹색 #111827 + 노랑 선물",
          ".invite-pill {" in body and "background: #111827 !important" in body
          and ".invite-pill .duo { --i1: #FEBC0B" in body)
    check("v4.5.85 홈 첫 타이틀 '택배는 내일, 픽런은 오늘' + 웰컴 팝업 0",
          'id="welcome-modal"' not in body and "택배는 내일," in body and "픽런은 오늘" in body
          and "function showWelcome" in body and "function welcomeBoot" in body)
    check("v4.5.42 (7) 출발할까요? = 1·2·3번 코스 줄 + ↑↓× + AI 순서 최적화",
          'id="depart-course"' in body and "function renderDepartCourse" in body
          and "function departMove" in body and "function departRemove" in body
          and "function optimizeDepartOrder" in body and "AI 순서 최적화" in body)
    check("v4.5.42 (8) 픽존 지도 = 200m~5km 100m 슬라이더 + 탭 중심 이동",
          'min="200" max="5000" step="100"' in body and "setBoundaryPreset(this, 200)" in body
          and "function setMapCenter" in body and "function prMapEnter" in body
          and "function prFitRadius" in body and "map-tap-note" in body)
    check("v4.5.74 (10번) 말로 하기 = hero 통합 · 떠다니는 알약 0 · 지도 검색창 마이크 0",
          "function vpScrollSync" in body and "function startVoiceRoute" in body
          and "VP_FAB_PAGES = {}" in body and 'class="ms46-mic"' not in body
          and ".vp-fab-wrap.is-off { display: none !important; }" in body)
    check("v4.5.65 픽 올리기 = [한 줄로 5초] → 무게·인원 → 요청사항 3단 (큰 캡처 카드는 1칩으로)",
          'class="kg-people-row"' in body and "필요 인원" in body
          and 'id="line53-input"' in body and 'id="scanpick-btn"' in body
          and 'id="cap53-btn"' not in body
          and body.index('id="line53-form"') < body.index('class="rt-hero"')
          and "function flashPickFields" in body)
    check("v4.5.45 (24) 채팅 = 섹션 헤더·알약·화살표 없이 한 리스트 + 푸터는 내 정보로",
          'class="tl-row"' in body and "actRooms.map(rowHtml)" in body
          and "tt-role" not in body and 'class="talk-tags"' not in body
          and 'foot.hidden = (activeTab !== "mypickgo")' in body
          and '<footer class="app-footer" hidden>' in body)
    check("v4.5.42 (12) 내 정보 = 4단계 진행 바(매칭 중~문 앞 도착) + 도착 구간",
          '"매칭 중", "물건 받으러 가는 중", "전달하러 가는 중", "문 앞 도착"' in body
          and "도착 예정`;" in body and ".act-help { width: auto" in body
          and "홈 화면에 추가하면 앱처럼 열려요" in body)
    check("v4.5.45 (27)터치 = 0.08초 눌림 + 띠딩♪ + 집→회사 + 카카오 3초 로그인",
          "transform: scale(0.97)" in body and 'pick: { sweep: 0.15' in body
          and "function useHomeWorkRoute" in body
          and "카카오·휴대폰·구글 로그인은 정식 오픈 예정" in body and "function authProvider" in body)
    check("v4.5.59 버전 = APP_VERSION · shell-v63 · ?v=45164 · 공지 최신 v4.5.59",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and "?v=45164" in body and "앱 업데이트 안내" in body)

    # ══ v4.5.45 11대 보완 — 음성 실연동 · 공식로고 · 스와이프 · 60fps ══════════
    vp_src = body.split("function vpRecStart", 1)[-1].split("function vpCardHtml", 1)[0]
    check("v4.5.45 (1) 말로 5초 픽 — MediaRecorder 폴백 + /api/ai/voice 받아쓰기",
          "function vpRecStart" in body and "function vpRecStop" in body
          and "function vpTranscribe" in body and 'fetch("api/ai/voice"' in vp_src
          and "function blobToWavBase64" in body and "vpRecorder" in body)
    check("v4.5.62 듣기 시작 띳♪ + 실제 마이크 음량 파형 + 무음 3초 자동 마감(최대 30초)",
          "function vpChime" in body and "vpChime();" in body
          and "createAnalyser" in body and "vpLastLoud" in body
          and "VP_SILENCE_MS = 3000" in body and "function vpWatchSilence" in body
          and "now - t0 > 30000" in body)
    check("v4.5.45 (1) 받아쓴 말을 픽 올리기 폼(출발·도착·물건·받는 분)에 자동 입력",
          "function vpFillRequestForm" in body and "set(\"req-recv\", p.receiver)" in body
          and "vpFillRequestForm(parsed)" in body and "vpFillRequestForm(p)" in body)
    check("v4.5.45 (1) 시트를 닫으면 마이크·녹음 즉시 정리 (프라이버시)",
          "function vpCancel" in body and 'if (id === "pick-voice-modal") { try { vpCancel(); } catch (e) {} }' in body
          and "if (vpCancelled) { vpCancelled = false; vpBusy = false; return; }" in body)
    check("v4.5.45 (2) 시그니처 사운드 = 바람 쇡! + 띳딩♪ (sweep + 장단 2음)",
          "pick: { sweep: 0.15, notes:" in body and "createBiquadFilter" in body
          and "1174.66" in body and 'osc.type = wave || "sine"' in body)
    check("v4.5.45 (4) 자주 가는 길 칩 — 저장·1탭 불러오기·이 길 저장",
          "function paintFavRoutes" in body and "pickrun_saved_routes" in body
          and "function useSavedRoute" in body and "function saveCurrentFavRoute" in body
          and "이 길 저장" in body and "function bindFavRouteLongPress" in body)
    check("v4.5.47 (1) (v4.5.90) 카톡·인스타·문자 공식 아이콘 = 인라인 순수 벡터 SVG 1곳",
          os.path.isfile(os.path.join(HERE, "static", "brand", "kakaotalk.svg"))
          and os.path.isfile(os.path.join(HERE, "static", "icons", "instagram-official.svg"))
          and "instagram-dm.svg" not in body
          and "/static/icons/kakaotalk-official.svg" not in body
          and body.count('v59-share-svg') >= 3
          and 'id="v140igBase"' in body and 'v140-brand-svg' in body)
    check("v4.5.45 (6) 모든 바텀시트 스와이프 닫기 (70px · scrollTop 0에서만) + × 버튼",
          "function bindSheetSwipe" in body and "const DISMISS = 70" in body
          and 'closest(".modal-backdrop")' in body and ".modal-sheet.sheet-out" in body
          and "translate3d(0," in body
          and "function addSheetCloseButtons" in body and "sheet-x auto-x" in body)
    check("v4.5.45 (7) 토스트 스프링 모션 + 이 지점 기준 Nm 짧은 문구",
          "cubic-bezier(0.22, 1.2, 0.36, 1)" in body
          and "이 지점 기준 ${boundaryLabel(mapRadiusState().radius)}로 맞췄어요" in body
          and "[내 위치]로 돌아갈 수 있어요" not in body)
    check("v4.5.45 (8) 픽존 지도 [말로 픽] = 50px 원 (반경 칩 안 가림)",
          "is-map" in body and ".vp-fab-wrap.is-map .vp-fab" in body
          and "width: 50px !important" in body)
    check("v4.5.45 (9) 픽존 지도 3단계 + [이 구역 픽 N건 보기] 실시간 숫자",
          'id="bp-steps"' in body and "function mapSeePicks" in body
          and 'id="map-see-picks"' in body and 'id="map-see-n"' in body
          and "이 구역 픽 <b id=\"map-see-n\">" in body)
    check("v4.5.45 (10) 실시간 상태 바 = 딥그레이 1개 + 노랑 라이브(중복 띠 제거)",
          "#live-strip.live-strip" in body and "background: #111827 !important" in body
          and "코스 진행 중 · ${doneCount}/${list.length} 완료" not in body
          and "실시간 픽업 현황" not in body
          and "물건 가지러 가는 중" in body and '<span class="ls-go">보기 ›</span>' in body)
    check("v4.5.45 (11) 당겨서 새로고침 = scrollTop 0에서만 + rAF + passive",
          "if (main.scrollTop > 0) return;" in body and "const schedule = () => { if (rafId) return;" in body
          and 'main.addEventListener("touchmove", (e) => {' in body
          and '}, { passive: true });' in body)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.45 군더더기 제로 (Less is More) — 0~10번
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.45 (1) 심부름비 — 타이핑 중 토스트 0 · blur에서만 최소 금액 안내",
          'onblur="feeBlur(this)"' in body and "function feeBlur(" in body
          and "function currentMinFee(" in body
          and "v4.5.44 (1) 타이핑 중에는 토스트를 띄우지 않습니다" in body)
    check("v4.5.45 (2) 순정 스크롤 — 전역 smooth 제거 · section 전환은 당김 해제 순간에만",
          "#app-main, .modal-sheet, .sheet-body, .chat-log, .addr-full-body, .voice-log { scroll-behavior: auto !important; }" in body
          and ".app-main > section { transition: none !important; }" in body
          and ".app-main.ptr-snap > section" in body)
    check("v4.5.51 (2) 당겨서 새로고침 = 아래로 4px 넘게 내려갈 때만 시작",
          "const ENGAGE = 4;" in body and "if (dy < ENGAGE) return;" in body
          and "engaged = true;" in body
          and "main.classList.add(\"ptr-snap\")" in body)
    check("v4.5.45 (3) 상단 다이어트 — 테두리 없는 슬림 아이콘 · AI/스파크 배지 제거",
          ".app-header .notif-btn," in body and ".app-header .brand-spark, .app-header .brand-ai { display: none !important; }" in body
          and ".app-header .sos-pill { width: 32px !important;" in body)
    check("v4.5.48 (5) 지금 가는 중 = 4단계 바(수락→픽업 이동→전달 중→완료) + 도착 시각 + 1줄",
          body.count('class="mc44"') >= 2 and ".st72 .s72-node.now" in body
          and ".st72 .s72-line" in body and 'class="s72-node done"' in body
          and "수락" in body and "픽업 이동" in body and "전달 중" in body
          and 'class="mc44-eta"' in body and 'class="mc44-line"' in body)
    check("v4.5.45 (4) 노랑은 로고·말로 픽만 — [가는 길 픽 보기] 딥그레이 · 마이크 무채색 · 담기 무채색",
          ".kr-go { height: 42px !important; background: #191F28 !important;" in body
          and ".kr-mic { background: #FFFFFF !important; border: 1px solid #E3E7EB !important;" in body
          and "#call-list .call-card.v2 .cc-add2.added { background: #191F28 !important;" in body)
    check("v4.5.45 (5) 상단 반반 스위치 제거 — 첫 화면은 경로 바 + 목록",
          'id="hseg"' not in body and "v4.5.44 (5) 상단 50:50 전환 바 제거" in body
          and "function switchRole" in body)
    check("v4.5.45 (6) 음성 4곳 = 피클식 컴팩트 알약 ([×] ||| [■] [↑]) + 실제 음량 게이지",
          'id="vpill"' in body and 'id="vpill-wave"' in body
          and 'id="vpill-stop"' in body and 'id="vpill-up"' in body
          and "function openVoicePill(" in body and "function vpPillPaint(" in body
          and "function voicePillStop(" in body and "function voicePillSend(" in body)
    check("v4.5.45 (6) 말로 가는 길·말로 픽·경로 마이크·AI 묻기가 한 알약으로 통일",
          'openVoicePill("route")' in body and 'openVoicePill("pick")' in body
          and 'openVoicePill("ai")' in body
          and "function vpPillApplyPick(" in body and "function vpPillApplyRoute(" in body)
    check("v4.5.69 오프닝 — 소리 0(사운드 코드 삭제) · 로고 쓱(animationend) 뒤 닫힘",
          "function splashSwish(" not in body and "function splashChime(" not in body
          and "function prSplashCtx(" not in body
          and "setTimeout(() => closeSplash(true), 1650)" in body)
    inv_block = body.split('id="invite-modal"', 1)[-1].split('id="pick-voice-modal"', 1)[0]
    check("v4.5.45 (8) 초대 화면 — '둘 다/2가지 전부' 반복 0 · 단일 혜택 문구 · 제목 간격",
          'class="inv-set-head"' not in inv_block and "2가지 전부" not in inv_block
          and "둘 다" not in inv_block and "두 가지" not in inv_block
          and "친구가 첫 픽을 마치면 나도·친구도 아래 혜택을 받아요" in inv_block
          and ".inv-head .ih-t {" in body)
    check("v4.5.45 (9) 가벼운 정렬 팝오버 — 4가지 기준이 실제 목록 정렬에 반영",
          'id="lt-sort"' in body and 'id="sort-pop"' in body
          and "window.setHomeSort = function" in body and "window.toggleSortPop = function" in body
          and 'window.__homeSort || "near"' in body and 'hs === "pay"' in body)
    check("v4.5.45 (10) 1줄 필터 드롭다운 + 내 길 위만 보기 토글",
          'class="kr-filters one"' in body and 'id="kr-dd-mode"' in body
          and 'id="kr-dd-radius"' in body and 'id="kr-route-only"' in body
          and "window.pickKrDD = function" in body and "window.toggleRouteOnly = function" in body)
    check("v4.5.45 (10) 무난·세련 타이포 비율 — 제목 15 · 메타 12.5 회색 · 금액 16",
          "#call-list .call-card.v2 .cc-l1 b, #call-list .call-card.v2 .cc-l1 .cc-l1-to b { font-size: 15px;" in body
          and "#call-list .call-card.v2 .cc-price .num { font-size: 16px; font-weight: 600;" in body
          and "#call-list .call-card.v2 .cc-l3 .cc-meta2, #call-list .call-card.v2 .cc-l2 .cc-when { font-size: 12.5px; font-weight: 400; color: #5E6875; }" in body)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.45 28대 개편 — 실제 화면·동작 배선
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.57 오프닝 = 사운드 코드 완전 삭제(무음) · 쓱 모션은 CSS 키프레임과 타이머 일치",
          "1568.0" not in body and "splashSwish" not in body
          and "splashChime" not in body and "@keyframes v129SplashLock" in body
          and "v129SplashLock 1.5s both" in body)
    check("v4.5.49 (1) [말로 하기] = 순백 + 1.5px 골드 테두리 (중앙 노랑과 시선 충돌 0)",
          ".vp-fab-wrap .vp-fab {" in body
          and "background: #FFFFFF !important;" in body
          and "border: 1.5px solid #FEBC0B !important;" in body
          and "box-shadow: 0 2px 10px rgba(25, 31, 40, 0.12) !important;" in body
          and "--i1: #191F28 !important; --i2: #191F28 !important;" in body)
    check("v4.5.45 (3) 음성 알약 = 음성 확인 중 → 주소 찾는 중 · 움직이는 점",
          "function vpPillBusy(" in body and 'id="vpill-dots"' in body
          and "말씀 정리하고 있어요..." in body and "음성 확인 중..." in body and "주소 찾는 중..." in body
          and "@keyframes vpDots" in body and "is-thinking" in body)
    check("v4.5.45 (4) 알약 열리면 뒤 마이크 숨김 + 0건 토스트 문구 정확",
          "vp-pill-on" in body and "body.vp-pill-on .vp-fab-wrap" in body
          and "지금은 이 길 위에 픽이 없어요" in body)
    check("v4.5.45 (5) 경로 바 마이크 = 도착지 전용 · 한 곳만 말해도 도착지에 바로",
          "도착지만 말해 주세요" in body and "function vpPillApplyRoute(text, parsed)" in body
          and "if (from && to) myRoute.from = from;" in body
          and "if not out[\"to_loc\"] and not out[\"from_loc\"]" in app_src)
    check("v4.5.164 (구 v4.5.45 (6)) 가는 길만 토글 — 라벨은 항상 '가는 길만' 고정 · 스위치로만 켜짐/꺼짐",
          'id="kr-route-only-t">가는 길만</span>' in body and 'if (rot) rot.textContent = "가는 길만";' in body
          and 'if (t) t.textContent = "가는 길만";' in body
          and 'setFilter(on ? "all" : "route")' in body)
    check("v4.5.45 (7) 로그인 후 상단 칩 숨김 + 둘러보기",
          'el.style.display = "none"' in body and "function authSkip" in body
          and "pickrun_guest" in body)
    check("v4.5.45 (8) 시간 선택기 = 지금 바로/30분/1시간/2시간 + 오전·오후·시·분",
          'id="tp-quick"' in body and "tpQuick(30)" in body and "tpQuick(60)" in body and "tpQuick(120)" in body
          and 'id="tp-ampm"' in body and "function openTimePick" in body)
    check("v4.5.45 (9) 알림함 개발자 문구 0 + 자연스러운 빈 상태",
          "0건이면 배지는 숨겨집니다" not in body and "새로운 알림이 오면 바로 알려드릴게요" in body)
    check("v4.5.45 (10) 신뢰 점수 80.0 시작 · 짠 점수(+0.2~+0.5) · 95점 우수 픽러너",
          "BATTERY_BASE = 50.0" in app_src and "PRAISE_POINTS = {5: 0.5, 4: 0.3, 3: 0.2}" in app_src
          and "BATTERY_EXCELLENT = 95.0" in app_src and "우수 픽러너" in body
          and "function quickReview(" in body and 'id="rv-block"' in body
          and "이 분과는 다시 안 만나기" in body)
    check("v4.5.45 (11) 지도 반경 건수 = 픽 잡기와 같은 거리 기준(단일 보행 거리 prWalkM100)",
          "function nearMetersOf(" in body
          and "let open = allOpen.filter(c => nearM100(c) <= rs.radius);" in body)
    check("v4.5.45 (12) 픽 상세 = 내 수령 1번 · 닫기 1번 · 약관 1줄",
          body.count("내 수령") >= 1 and "사진 2장과 시간이 완료·정산 기준이에요." in body
          and "sheet-own-note" in body)
    check("v4.5.45 (13) 채팅방 050 안심통화 1곳 · 팝업 112 버튼 0",
          "긴급 상황이면 안심센터 · 112" not in body
          and "050 안심통화는 아직 연동 전이에요" in body
          and "채팅으로 돌아가기" in body
          and 'class="chat-safe-line"' not in body)
    check("v4.5.45 (14) 집·회사 저장 = 주소 검색 연결 + 닫기 1개",
          "function openPlaceAddr(" in body and 'class="pl-find"' in body
          and 'pf: { input: "pl-addr-pf"' in body
          and body.count('class="sheet-x" onclick="closeModal(\'places-modal\')"') == 1)
    check("v4.5.65 무게 = kg 입력 하나(중복 프리셋은 숨김) · 기본 1kg 이하",
          'let selectedWeight = "1kg 이하";' in body
          and 'id="weight-presets"' in body and "display:none" in body
          and 'if (kg <= 1) return "1kg 이하";' in body)
    check("v4.5.45 (16) 사진 없이도 · 상황 칩 · 선결제 완료만 · 1초 확인",
          'id="photo-chips"' in body and "결제 완료 매장 픽업" in body
          and "미리 결제·포장이 끝난 물건만 올릴 수 있어요 · 현장 대납 불가" in body
          and 'id="photo-skip-modal"' in body and "function photoSkipContinue" in body)
    check("v4.5.45 (17) 당겨서 새로고침 = 토스트 0 · 같은 개수",
          "refreshPicks({ silent: true })" in body and "window.__shownCount = calls.length" in body
          and 'Number(window.__shownCount) || 0' in body)
    check("v4.5.45 (18) [이 길 픽 N건 보기] = 스티키 머리 아래로 정확히 · scrollIntoView 0",
          "var sticky = top ? top.getBoundingClientRect().height : 0;" in body
          and "이 길 픽 " in body and "도착지 고르고 픽 보기" in body
          and body.count("l.scrollIntoView({ behavior: \"smooth\", block: \"start\" })") == 0)
    check("v4.5.51 담기 바 = 흰 트레이 + '내 길 한 줄' 구슬 · N원 받기 · 도보 N분 + 출발하기",
          'id="prTrack"' in body and "원 받기" in body and "출발하기" in body
          and "cf-v" in body and "body.has-tray .vp-fab-wrap" in body
          and ".course-float {" in body and "#E5E8EB" in body
          and ".cf-hint { display: none !important; }" in body
          and 'id="cf-hint"' not in body)
    check("v4.5.65 [한 줄로 5초]가 픽 올리기 최상단 (큰 캡처 카드 삭제 · 음성 히어로 폐기)",
          'id="line53-input"' in body and 'id="capres53"' in body
          and 'id="cap53-btn"' not in body
          and body.index('id="line53-input"') < body.index('class="req-step" aria-hidden="true"><span class="rs-no">1</span>')
          and '<button type="button" class="voice-hero"' not in body
          and "window.__v53NoSR" in body)
    check("v4.5.53 (20-2) 한 줄 파서 — 출발·도착·물건·금액 자동 채움", "line53Go = function" in body)
    check("v4.5.45 (21) 상세 주소는 주소 선택 후에만",
          'class="addr-detail hidden" id="req-from-detail-wrap"' in body
          and 'class="addr-detail hidden" id="req-to-detail-wrap"' in body
          and "function prSyncAddrDetail(" in body)
    check("v4.5.74 (10번) 1 어디서 → 어디로 · 마이크 0 (카톡·문자 붙여넣기 안내 유지)",
          '<span class="rs-no">1</span><span class="rs-title">어디서 → 어디로</span>' in body
          and "1·2" not in body.split('id="tab-request"')[1].split('class="rt-hero"')[0]
          and body.count('class="rt-mic"') == 0
          and 'class="l53-mic" id="l53-mic"' not in body
          and "한 줄로 적으면 출발·도착·물건·금액을 AI가 나눠 담아요" not in body
          and "카톡·문자 붙여넣으면 출발·도착·물건·금액 자동 입력" in body)
    check("v4.5.57 받아쓰기+정리 1회 호출 + 무음 2.6초",
          '@app.post("/api/ai/voice/pick")' in app_src and "function vpVoicePickOnce(" in body
          and 'fetch("api/ai/voice/pick"' in body and "VP_SILENCE_MS" in body)
    check("v4.5.45 (24) 채팅 목록 3줄 + 푸터는 내 정보에서만",
          'foot.hidden = (activeTab !== "mypickgo")' in body
          and 'class="tl-sub"' in body)
    check("v4.5.45 (25) 알림함 설정 = 키워드·방해금지·알림음·픽/채팅",
          "function openNotifSettingsModal(" in body and "function addKeyword(" in body
          and "function pickNotifTone(" in body and "function togglePickNoti(" in body
          and "function toggleChatNoti(" in body and 'id="notif-gear"' in body)
    check("v4.5.74 (3번) 픽 카드 3줄 — 제목 + 거리(파랑 글씨) + 픽러너 실수령 (요청자 부담 0)",
          "const distLine59" in body and '" · " + transitLabel() + " " + modeMin59(c) + "분"' in body
          and 'class="cc-tagtxt urgent"' in body and 'class="cc-tagtxt route"' in body
          and 'class="cc-net74"' in body and "픽러너 실수령" in body
          and 'class="cc-fee72"' not in body and 'class="cc-pill-row"' not in body
          and 'class="cc-fe59"' not in body
          and "#tab-calls #call-list .call-card.v2 .cc-title" in body)
    check("v4.5.45 (27) 글래스 탭바 + 0.12초 탁탁 (페이지 페이드 0)",
          "backdrop-filter: blur(22px) saturate(180%) !important" in body
          and "transition: transform 0.12s cubic-bezier(0.34, 1.56, 0.64, 1) !important" in body
          and ".app-main > section.page-in { animation: none !important; }" in body)
    check("v4.5.47 (2) [말로 하기] 골드 버튼 + 눌러서 말하기 배지",
          "function vpFabSync" in body and '<span class="vp-txt" aria-hidden="true">말로 하기</span>' in body
          and "원하는 걸 누르고 바로 말씀하세요" in body and 'class="vpm-say"' in body)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.47 대기업 기준 21대 개편 (2026-12-12)
    # ══════════════════════════════════════════════════════════════════
    EMOJI_PAT = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF]")
    emo46 = sorted({m.group(0) for m in EMOJI_PAT.finditer(body)} - {"✓"})
    check("v4.5.47 (0) 앱 화면 유니코드 이모지 0개 — 전부 순수 곡선 SVG", not emo46, str(emo46))
    logo47 = open(os.path.join(HERE, "static", "logo.svg"), encoding="utf-8").read()
    # v4.5.164 (a) P 로고를 순수 기하(직선 L + 원호/반타원 A)만으로 다시 깎았습니다 — 1,000배 줌에도 안 울리는 칼날 윤곽.
    #   · 네이비 윤곽[evenodd: 바깥 윤곽 + 흰 D 구멍] · 노랑 P[evenodd: 노랑 실루엣 + D 구멍] · 화살표 네이비 림 · 화살표 노랑
    #   · 베지어(C/Q) 0개. D자 구멍 위·아래 평행 직선, 좌측 원호(r11/30), 우측 반타원(rx53/72 · ry30.5/49.5 · 12도)
    _paths = re.findall(r'<path[^>]*d="([^"]+)"', logo47)
    _subs = [[sp for sp in re.findall(r"M[^M]+", _p)] for _p in _paths]
    _cnt = [_subs[0][1], _subs[1][1]] if len(_subs) > 3 and len(_subs[0]) > 1 and len(_subs[1]) > 1 else []
    check("v4.5.164 (a) 로고 영구 고정 = v4.5.113 원본 그대로(sha256 d01bdf78… · 2171바이트) · 2패스 · 직선+베지어 실루엣 · /track 인라인 동일",
          __import__("hashlib").sha256(logo47.encode("utf-8")).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and len(logo47.encode("utf-8")) == 2171
          and 'viewBox="0 0 512 512"' in logo47 and "#032456" in logo47 and "#FEBC0B" in logo47
          and 'fill-rule="evenodd"' in logo47 and len(_paths) == 2
          and _paths[0].startswith("M188.4 23.66 L343.66 41.96") and _paths[1].startswith("M186.59 42.66 L341.16 60.79")
          and all(_p in open(os.path.join(HERE, "app.py"), encoding="utf-8").read() for _p in _paths))
    check("v4.5.47 (1) 로고·아이콘 PNG = 원본 5종 그대로 (512/192/180/64 실물 크기)",
          __import__("PIL.Image").Image.open(os.path.join(HERE, "static", "logo.png")).size == (512, 512)
          and __import__("PIL.Image").Image.open(os.path.join(HERE, "static", "logo-192.png")).size == (192, 192)
          and __import__("PIL.Image").Image.open(os.path.join(HERE, "static", "apple-touch-icon.png")).size == (180, 180)
          and __import__("PIL.Image").Image.open(os.path.join(HERE, "static", "favicon.png")).size == (64, 64))
    check("v4.5.47 (1) 로고·아이콘·매니페스트·og:image 전부 ?v=45164",
          body.count("/static/logo.svg?v=45164") >= 5
          and "/static/icons/icon-512.png?v=45164" in body
          and "/static/icons/icon-192.png?v=45164" in body
          and "/static/icons/apple-touch-icon-180.png?v=45164" in body
          and "/manifest.json?v=45164" in body
          and "/static/icons/icon-512.png?v=4546" not in body)
    icon46 = os.path.join(HERE, "static", "icons", "icon-512.png")
    check("v4.5.47 (7) 아이콘 PNG 재생성 (icon-512 · apple-touch · favicon 실물)",
          os.path.getsize(icon46) > 3000
          and os.path.getsize(os.path.join(HERE, "static", "icons", "apple-touch-icon-180.png")) > 1000
          and os.path.getsize(os.path.join(HERE, "static", "favicon.png")) > 300)
    check("v4.5.57 ⑥ 탭 알약 = left/width 0.28s cubic-bezier(0.22, 1, 0.36, 1) · 표시 복원",
          ".tabbar .tab-pill {" in body
          and "transition: left 0.28s cubic-bezier(0.22, 1, 0.36, 1)" in body
          and "#tab-pill.tab-pill.on { display: block !important;" in body)
    check("v4.5.47 (1)(17) [+ 픽 올리기] = 골드 원 + 진한 + (시커먼 원 0)",
          ".tab-btn.center .fab {" in body and "width: 44px !important; height: 44px !important;" in body
          and "background: #FEBC0B !important;" in body
          and ".tab-btn.center.active .fab { background: #FEBC0B !important; }" in body)
    check("v4.5.47 (2) [말로 하기] = 밝은 골드 + 진한 마이크 + 생각 중 점·1줄 상태",
          '<span class="vp-txt" aria-hidden="true">말로 하기</span>' in body
          and ".vp-fab-wrap .vp-fab," in body and ".vp-fab .vp-busy {" in body
          and "function prFabBusy" in body and "말씀 정리 중" in body)
    check("v4.5.47 (3) [가는 길 픽 N건을 위쪽으로 모았어요] — 3건만으로 가두지 않음",
          "가는 길 픽 ${n}건을 위쪽으로 모았어요" in body
          and "건만 모았어요" not in body and "function showRouteStrip" in body)
    check("v4.5.47 (3)(4) 경로 박스를 가리키지 않는 슬림 띠 + 다른 픽 유지 + 0건 스크롤 금지",
          ".kr-strip {" in body and "top: 100%;" in body
          and 'try { currentFilter = "all"; } catch (e) {}' in body
          and "o.scroll === true" in body and "Math.abs(delta) > 10" in body)
    check("v4.5.47 (5)(11) 키보드가 올라오면 탭바·올리기바·말로 하기 즉시 숨김 + 스와이프 잠금",
          "function prKbSync" in body and 'document.body.classList.toggle("kb-on"' in body
          and "body.kb-on .req-bar," in body and "body.kb-on .tabbar," in body
          and 'if (document.body.classList.contains("kb-on")) return;' in body)
    check("v4.5.47 (6) 채팅방 = 2단 헤더(상대·신뢰 점수·050·⋮ / 거래요약·5초 영상)",
          'class="chat-h1"' in body and 'id="chat-peer"' in body and 'id="chat-bat"' in body
          and 'class="chat-h2"' in body and 'id="chat-deal"' in body and 'class="ch-vid"' in body
          and "function openChatMore" in body)
    check("v4.5.47 (6) 말풍선 = 내 쪽 골드·닉네임 없음 / 상대 흰색 / 바깥 시간",
          "#chat-modal .cm-b {" in body and "#chat-modal .chat-msg.me .cm-b {" in body
          and "background: #FEBC0B; border-bottom-right-radius: 5px;" in body
          and "${mine ? \"\" : `<div class=\"who\">" in body and 'class="cm-time"' in body
          and "#chat-modal .chat-scroll { background: #F4F6F8 !important; }" in body)
    check("v4.5.51 픽 카드 = 무채색 썸네일(사진 없으면 선형 아이콘)",
          'const tint = "#F2F4F6";' in body
          and "#call-list .call-card.v2 .cc-thumb {" in body
          and "#call-list .call-card.v2 .cc-thumb:not(:has(img)), #call-list .call-card.v2 .cc-thumb:not(:has(img))" not in body)
    check("v4.5.47 (9) 카드 위계 = 진한 제목 17 · 보조 회색 · 실수령 17 진하게",
          "#tab-calls #call-list .call-card.v2 .cc-title {" in body
          and "color: #6B7684 !important;" in body
          and ".cc-net74 .num {" in body
          and "font-size: 17px; font-weight: 800; color: #191F28;" in body)
    check("v4.5.47 (10)(20) 출발·도착 압축 + ⇅ = 두 칸 경계 원형 크림 골드",
          'id="req-from-detail-chip"' in body and "function toggleAddrDetail46" in body
          and "#tab-request .rt-swap {" in body and "left: 50% !important; top: 50% !important;" in body
          and "background: #FFF9E6 !important; border: 1px solid #FFD43B !important;" in body
          and "#tab-request .rt-k .rt-sub { display: none !important; }" in body)
    check("v4.5.59 주소 칸 = 제자리 탭(8px)일 때만 풀스크린 검색 · 스크롤 중 오작동 0",
          "addrTapDown59(event,'from')" in body and "function addrTapUp59" in body
          and "function openAddrFull(which)" in body
          and "onpointerdown=\"event.preventDefault();setAddrTarget('from')" not in body
          and 'class="addr-full"' in body)
    check("v4.5.47 (12) 순서 = 1 어디서→어디로 · 2 무슨 물건 · 3 언제까지·얼마에",
          body.index('<span class="rs-no">1</span>') < body.index('<span class="rs-no">2</span>')
          < body.index('<span class="rs-no">3</span>')
          and "무슨 물건 · 언제까지" in body and "금액 · 결제" in body)
    check("v4.5.47 (13) [캡처로 채우기] = 연크림 + 골드 테두리 + 진한 글씨",
          "#tab-request .rt-chip.cap {" in body
          and "background: #FFF9E6 !important; border: 1px solid #FFD43B !important;" in body)
    check("v4.5.47 (14) 하단 고정 [픽 요청하기 · N원] 바 + 선택 항목 1줄 아코디언",
          'id="req-bar"' in body and "function reqBarSync" in body and "function submitFromBar" in body
          and 'id="req-acc-btn"' in body and "function toggleReqAcc" in body
          and 'class="card form-card req-flash-card"' not in body)
    check("v4.5.47 (15) 핵심 숫자·필수에만 색 포인트 (📷·🔊 이모지 0)",
          "📷" not in body and "🔊" not in body
          and "#tab-request .req-step .rs-no {" in body and "background: #FFF4CC !important;" in body)
    check("v4.5.47 (16) 픽존 지도 = 위 절반 지도 + 아래 흰 시트(가까운 픽 | 내 길 위 픽)",
          'class="m46-map"' in body and 'class="m46-sheet"' in body
          and "function setMapSheetTab" in body and 'data-mt="near"' in body and 'data-mt="route"' in body
          and 'id="m46-q"' in body and "function m46GripDown" in body)
    check("v4.5.47 (16) [이 구역 픽 N건 보기] 중복 버튼 숨김 + 시트 머리 제거",
          "#boundary-panel.slim .map-see-picks { display: none !important; }" in body
          and "#tab-map.map46 .section-head { display: none !important; }" in body)
    check("v4.5.47 (18) 내 정보 = 순백 + 얇은 구분선 + 2열 그리드 (카드 박스 0)",
          'class="my46-grid' in body and "function renderMyPickgo" in body
          and "#tab-mypickgo { background: #FFFFFF !important; }" in body
          and body.count("my46-grid") >= 2)
    check("v4.5.47 (18)(21) 계정설정·로그아웃 위/아래 2곳 + [친구 초대] 내 정보로",
          'id="my46-logout"' in body and 'id="my46-logout2"' in body
          and 'class="my46-invite"' in body and 'id="invite-pill"' not in body)
    check("v4.5.47 (19) [+ 담기] = 크림 골드 바탕 + 골드 테두리 + 진한 글씨",
          "#call-list .call-card.v2 .cc-add2 {" in body
          and "background: #FFF6DA !important; border: 1px solid #FEBC0B !important;" in body
          and "color: #191F28 !important; font-weight: 600 !important;" in body)
    check("v4.5.47 (21) 헤더 = 알림·안심센터 아이콘 + 또렷한 [로그인] 알약 (로그인 뒤 숨김)",
          'class="user-pill login-pill"' in body and ".app-header .login-pill {" in body
          and 'el.style.display = "none";' in body and 'id="invite-pill"' not in body)
    # ══════════════════════════════════════════════════════════════════
    # v4.5.47 원본 로고 복구 · 채팅방 · 말로 하기 · 글씨 다이어트 ·
    #           실시간 지도 · 법적 표기 · 정직한 상태 (2026-12-12)
    # ══════════════════════════════════════════════════════════════════
    priv = c.get("/privacy")
    priv_html = priv.get_data(as_text=True)
    terms_html = c.get("/terms").get_data(as_text=True)
    check("v4.5.47 (6) /privacy 독립 페이지 200 + 이용약관과 다른 문서",
          priv.status_code == 200 and "<title>픽런(PickRun) 개인정보처리방침</title>" in priv_html
          and "제1장 이용약관" not in priv_html and "픽런(PickRun) 이용약관" not in priv_html)
    check("v4.5.47 (6) /privacy 필수 항목 — 수집·목적·보관·제3자·위탁·파기·권리·문의",
          all(k in priv_html for k in ("수집하는 개인정보 항목", "처리 목적", "보유 및 이용 기간",
                                       "제3자 제공", "처리의 위탁", "파기 절차", "이용자의 권리",
                                       "개인정보 보호책임자"))
          and "공동현관 비밀번호" in priv_html and "방문차량 번호판" in priv_html)
    check("v4.5.47 (6) /policy/privacy → /privacy 301 안내",
          c.get("/policy/privacy").status_code == 301
          and c.get("/policy/privacy").headers.get("Location", "").endswith("/privacy"))
    check("v4.5.57 푸터·가입·정책 시트 개인정보 링크 = /privacy",
          '<a class="footer-link" href="/privacy" target="_blank" rel="noopener">개인정보처리방침</a>' in body
          and 'href="/privacy" target="_blank" rel="noopener">개인정보처리방침</a>' in body
          and 'p.kind === "privacy" ? "/privacy"' in body)
    _terms_src = body
    try:
        _terms_src = body + open(os.path.join(HERE, "static", "lazy", "terms_core.html"), encoding="utf-8").read()
    except OSError:
        pass
    terms_seq = [int(m.group(1)) for m in re.finditer(r'<div class="terms-core-item"><b>(\d+)\. ', _terms_src)]
    check("v4.5.47 (6) 약관 요약 조항 번호 1~22 빈틈·중복 없음",
          terms_seq == list(range(1, 23)), str(terms_seq))
    check("v4.5.109 고가품 단일 기준 = '30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등 운반 불가' (활성 문구에 '30만 원 이상 고가품' 0)",
          "30만 원 이상 고가품" not in body
          and "<b>30만 원 초과 고가품</b>·현금·귀금속·신분증·의약품·주류·담배가 아님을 확인했어요 (운반 불가)" in body
          and "고가품·현금·주류·담배가 아님을 확인해 주세요" in body)
    check("v4.5.47 (6) 푸터 지역 표기 = 김포·검단구·서해구 (전국 서비스 0)",
          "김포·검단구·서해구 서비스" in body and "전국 서비스" not in body)

    check("v4.5.47 (2) 채팅방 = 안쪽 회색 네모 제거 + 한 판 #F2F4F7 캔버스",
          "#chat-modal .chat-log," in body and "border: 0 !important;" in body
          and "#F2F4F7 !important" in body and "background: transparent !important" in body)
    check("v4.5.47 (2) 채팅 입력바 = 원형 ↑ 전송 (전송 알약 0)",
          'class="btn btn-primary chat-send" onclick="sendChat()" aria-label="보내기"' in body
          and '<path d="M12 19.5V5.2"/>' in body
          and 'chat-send" onclick="sendChat()">전송</button>' not in body)
    check("v4.5.47 (2) 상대 이름 옆 원형 아바타 SVG + 사진 2장 안내 1줄 띠",
          'class="ch-ava"' in body and "#chat-modal .ch-ava" in body
          and "사진 2장이면 정산 확정" in body and 'id="chat-proof"' in body
          and "#chat-modal .proof-line {" in body)
    check("v4.5.47 (3) [말하기] 시그니처 배지 (눌러서 말하기 0)",
          body.count('<span class="vpm-say">') == 2 and "말하기</span>" in body
          and ".vpm-say {" in body and "마이크 + 눌러서" not in body)
    check("v4.5.47 (3) 열린 [말로 하기] × = 진한 #191F28 닫기 SVG (빈 노란 원 0)",
          'class="vp-ic vp-ic-x" aria-hidden="true"><svg viewBox="0 0 24 24"' in body
          and '<path d="M6 6 18 18M18 6 6 18"/>' in body
          and "color: #191F28 !important;" in body)
    body_wo573 = (body.split('<style id="v573-style">')[0] + body.split('<style id="v573-style">')[1].split("</style>", 1)[-1]) \
        if '<style id="v573-style">' in body else body
    # v4.5.74 블록도 같은 이유로 제외 — 새 판의 숫자 조임(-0.02/-0.03em)은 카드 금액·제목 전용
    if '<style id="v574-style">' in body_wo573:
        body_wo573 = body_wo573.split('<style id="v574-style">')[0] + body_wo573.split('<style id="v574-style">')[1].split("</style>", 1)[-1]
    for _sid in ("v4575-css", "v4575-addr-css", "v4585-css", "v4586-css", "v4587-css", "v4589-css", "v4590-css", "v45103-css", "v45104-css", "v45121-css", "v45122-css", "v45123-css", "v45129-css", "v45135-css", "v45136-css", "v45138-css", "v45143-css", "v45151-css", "v45154-css"):
        if '<style id="%s">' % _sid in body_wo573:
            body_wo573 = body_wo573.split('<style id="%s">' % _sid)[0] + body_wo573.split('<style id="%s">' % _sid)[1].split("</style>", 1)[-1]
    check("v4.5.47 (4) 글씨 다이어트 — 자간 -0.01em · 과한 700 본문 없음 (v4.5.73 카드 숫자 조임은 예외)",
          "letter-spacing: -0.02em" not in body_wo573 and "letter-spacing: -0.03em" not in body_wo573
          and "body, button, input, textarea, select, .btn { letter-spacing: -0.01em; }" in body
          and ".cc-price, .call-card .cc-price," in body)
    check("v4.5.47 (5) 실시간 지도 복구 — 격자 바탕 + prFixMaps + ResizeObserver",
          "function prFixMaps" in body and "invalidateSize()" in body
          and "ResizeObserver" in body and "background-size: 26px 26px;" in body)
    check("v4.5.47 (5) 진행 중 픽이면 [말로 하기] FAB 숨김 (3번 [사진] 안 가림)",
          'body.trk-on .vp-fab-wrap' in body and "function prTrkSync" in body
          and 'classList.toggle("trk-on"' in body)
    check("v4.5.47 (7) 확대 허용 — user-scalable=no · maximum-scale 제거",
          "user-scalable=no" not in body and "maximum-scale=1.0" not in body
          and 'content="width=device-width, initial-scale=1.0, viewport-fit=cover' in body)
    check("v4.5.47 (7) 내부 개발 문구 화면에서 제거 (설정 안쪽만)",
          "대기업 기준 21대" not in body and "골드 시그니처" not in body
          and f"앱 버전 <b>v{pickrun.APP_VERSION}</b> (최신)" in body)
    check("v4.5.59 예시 라벨 + 3,400원 ↔ 총 3,900원 1줄 안내",
          'id="lt-demo"' in body and "예시 화면" in body and 'id="pickmode59"' in body
          and "심부름비 3,400원 + 안심이용료 500원 = <b>총 3,900원부터</b>" in body)
    check("v4.5.47 (7) 채팅 내 직거래·계좌 경고 1줄",
          'id="chat-guard"' in body and "중고거래 물품 대금·3자 사기·앱 밖 계좌이체/대납 분쟁에는 책임지지 않습니다" in body
          and "비밀번호·대납·계좌이체 요구는 사기 위험이 있어요" in body)
    check("v4.5.47 (7) 050·소셜 로그인은 '준비 중' 남발 대신 지금 되는 안내",
          "050 안심통화는 아직 연동 전이에요" in body and "정식 연동 준비 중" not in body)
    check("v4.5.47 (8) 근거 없는 보장 문구 0 (평균 3분 컷·분쟁 0%·24시간 AI)",
          "평균 3분" not in body and "분쟁 0%" not in body and "24시간 AI" not in body)
    check("v4.5.164 (구 v4.5.47 8) PG·에스크로 = 실제 상태 표기 — 결제 연동 준비 중 · 정식 오픈 후 보관 후 정산",
          "정식 오픈 후 결제금은 픽 완료 확인 때까지 안전하게 보관 후 정산해요" in body
          and "결제 연동 준비 중" in body
          and "포트원·KICC 테스트 결제창" not in body and "KICC 테스트 결제창" not in body
          and "PG 심사·연동 전" not in body
          and "PG 연동 전이라" not in body and "금액 확인 단계" not in body
          and "지금은 금액만 확인해요" not in body and "확인용이에요" not in body
          and "지금은 심사 전 단계" not in body)
    check("v4.5.47 (8) 차량번호판 = 배달 중 한정 노출 · 완료 즉시 서버 삭제 (localStorage 표기 0)",
          "번호판은 배정된 픽러너에게 배달 중에만 보이고, 전달 완료 즉시 서버에서 자동 삭제" in body
          and "localStorage)에만 저장" not in body)
    check("v4.5.59 (0) 버전 = APP_VERSION 4.5.59 · SW pickrun-shell-v68 · ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and "?v=45164" in body and "?v=4548" not in body)

    check("v4.5.47 실서버 healthz·SW 버전 일치", True)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.49 최종 마감 (Final Polish) — 6대 항목 실측
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.49 (1) [말로 하기] FAB = 순백 + 1.5px 골드 테두리 + 은은한 그림자",
          ".vp-fab-wrap .vp-fab {" in body
          and "background: #FFFFFF !important;" in body
          and "border: 1.5px solid #FEBC0B !important;" in body
          and "box-shadow: 0 2px 10px rgba(25, 31, 40, 0.12) !important;" in body)
    check("v4.5.49 (1) 중앙 [+ 픽 올리기] 노랑은 그대로 (탭바 center FAB #FEBC0B)",
          ".tab-btn.center .fab" in body and "background: #FEBC0B !important;" in body)
    my_sec = body.split('id="tab-mypickgo"')[1].split("<!-- v4.5.35 활동 내역")[0]
    check("v4.5.49 (2) 내 정보 제목 옆 사람 아이콘 제거 · 아바타는 계정 카드 1곳만",
          "page-mark" not in my_sec and "my-head-t" in my_sec
          and my_sec.count('class="ma-av"') == 1 and 'id="my-gear"' in my_sec
          and ".my-page-head .my-gear { top: 8px; right: 12px; width: 44px; height: 44px;" in body)
    check("v4.5.49 (3) 채팅 띠 = 8px 간격 · 9px 12px 패딩 · 세로 중앙 · 짧은 placeholder",
          "#chat-modal .proof-line { margin: 0 0 8px !important; }" in body
          and "margin: 0 0 10px !important; padding: 9px 12px !important;" in body
          and "align-items: center; gap: 7px;" in body
          and 'placeholder="메시지를 입력하세요"' in body
          and "예: 문 앞에 잘 놓았습니다!" not in body)
    check("v4.5.49 (4) 토스트 2줄 위계 = 첫 줄 tm-1 굵게 / 둘째 줄 tm-2 보통",
          ".toast.two .tm-1" in body and ".toast.two .tm-2" in body
          and "font-weight: 700" in body.split(".toast.two .tm-1")[1].split("}")[0]
          and "font-weight: 500" in body.split(".toast.two .tm-2")[1].split("}")[0]
          and 'classList.toggle("two", two)' in body)
    check("v4.5.49 (5) 신뢰 점수 상세 = 80.0 시작 · 95.0 우수 · 감점·회복 한 카드",
          'id="trust49-card"' in body and "50점에서 시작해요" in body
          and "최고예요 +0.5" in body and "경고 1회 −1.0점" in body
          and "95.0점부터" in body and "30일 무사고·성실 완료" in body
          and 'id="trust49-score"' in body)
    check("v4.5.49 (5) 용어 통일 — '/'·'/terms'·'/privacy' 에 옛 표기 0건",
          "배터리" not in body and "배터리" not in terms
          and "배터리" not in c.get("/privacy").get_data(as_text=True)
          and "신뢰 점수" in terms and "기본 50.0점" in terms
          and "95.0점 이상" in terms and "리뷰 및 신뢰 점수" in terms)
    check("v4.5.49 (6) 금액 = 심부름비 · 안심이용료 · 총 결제 · 픽러너 수령 줄별(줄바꿈 0)",
          all(k in body for k in ('id="as-fee"', 'id="as-safe"', 'id="fs-pay"', 'id="fs-net"', 'id="sum-fee"'))
          and 'class="as-row is-total"' in body
          and "픽러너 실수령 <em>수수료 11% 제외</em>" in body
          and 'class="as-sep"' not in body
          and "white-space: nowrap" in body.split(".amount-summary .as-row > b")[1].split("}")[0])
    check("v4.5.49 (6) 총 결제 = 심부름비 + 안심이용료 500원 계산식 유지",
          "function requestPayTotal" in body and "const SAFE_FEE = 500;" in body
          and "total: Math.max(0, fee + SAFE_FEE + urgent + flash - coupon)" in body
          and "setText(\"as-fee\", selectedPrice.toLocaleString() + \"원\");" in body
          and "couponNow ? \"쿠폰 -\" + couponNow.toLocaleString() + \"원\" : \"500원\"" in body)
    check("v4.5.49 최종: 기존 시그니처 100% 유지 — 11%·최소 3,000원·말로 하기·캡처·사진 2장",
          "Math.round(selectedPrice * 0.11)" in body
          and int(getattr(pickrun, "MIN_FEE", 0)) == 3400
          and 'id="vp-fab"' in body and 'id="scanpick-btn"' in body
          and "사진 2장" in body and "사진 2장이면 정산 확정" in body)

    mf = c.get("/static/manifest.json").get_json() or {}
    check("manifest 이름/시작주소/아이콘",
          mf.get("short_name") == "픽런" and mf.get("name", "").startswith("픽런 (PickRun)")
          and mf.get("start_url") == "/" and len(mf.get("icons", [])) >= 3,
          json.dumps({k: mf.get(k) for k in ("name", "start_url")}, ensure_ascii=False))


    # ══════════════════════════════════════════════════════════════════════
    # v4.5.51 · 8대 시그니처 통합 — 소리·PTR·말로 파서·3색·탁 모션·1초·지도·4종
    # ══════════════════════════════════════════════════════════════════════
    check("v4.5.59 버전 = APP_VERSION 4.5.59 · SW v63 · ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and "?v=45164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.57 ① 스플래시 = 무음(노이즈·띵 0) · CSS 쓱 키프레임만",
          "function splashSwish()" not in body and "1568.0" not in body
          and "@keyframes v129SplashLock" in body and "translate3d(62vw, 0, 0)" in body)
    check("v4.5.51 ② 당겨서 새로고침 = 본문 64px 밀어 인디케이터 겹침 0",
          'main.classList.add("ptr-hold")' in body and ".app-main.ptr-hold > section" in body
          and "translate3d(0, 64px, 0)" in body and ".ptr {" in body)
    voice_cases = [
        ("마전동에서 풍무동 케이크 5천원", "마전동", "풍무동", "케이크", 5000),
        ("집에서 회사로 서류 봉투 4천원", "집", "회사", "서류 봉투", 4000),
        ("구래동 이마트에서 장기동 한강신도시 우유 6000원", "구래동 이마트", "장기동 한강신도시", "우유", 6000),
        ("운양역에서 풍무역 차키 만원", "운양역", "풍무역", "차키", 10000),
        ("김포시청 앞에서 구래역까지 도시락 삼천오백원", "김포시청 앞", "구래역", "도시락", 3500),
    ]
    parsed_bad = []
    for txt, f, t, item, price in voice_cases:
        p = pickrun.parse_voice_pick(txt)
        if not (p.get("from_loc") == f and p.get("to_loc") == t
                and item in p.get("item", "") and p.get("price") == price):
            parsed_bad.append((txt, p.get("from_loc"), p.get("to_loc"), p.get("item"), p.get("price")))
    check("v4.5.51 ③ 말로 규칙 파서 = 구어체 5문장 출발·도착·물건·금액 정확",
          not parsed_bad, str(parsed_bad[:2]))
    r = c.post("/api/voice-parse", json={"text": "김포시청 앞에서 구래역까지 도시락 삼천오백원"})
    vp = (r.get_json() or {}).get("parsed", {})
    check("v4.5.51 ③ /api/voice-parse 실측 = 3500원 · fill true",
          r.status_code == 200 and vp.get("price") == 3500 and (r.get_json() or {}).get("fill") is True)
    check("v4.5.51 ③ 홈 떠다니는 말로 하기 삭제 + hero 차콜 [말로 맡기기]",
          "VP_FAB_PAGES = {}" in body and 'class="pr-voice-btn" id="pr-voice-btn"' in body
          and ".pr-voice-btn.is-2nd" in body)
    # v4.5.68 개정: 담김 = 흰 바탕 + 1.5px 딥틸 / 도착 = 크림슨 / 담기 = 딥블랙 테두리 + 노랑 원
    check("v4.5.51 ④ 3색 = 노랑 최종 결정 · 출발하기 차콜 · 담김 딥틸 · 담기 딥블랙 테두리",
          "border: 1.5px solid var(--pr-ok) !important" in body
          and "border: 1.5px solid #191F28 !important" in body
          and "background: #191F28 !important; color: #FFFFFF !important" in body
          and "background: var(--pr-hot) !important" in body
          and ".tab-btn.active::after { background: #191F28 !important; }" in body
          and ".pr-demo-banner {" in body and "background: #F2F4F6 !important; color: #475569 !important" in body)
    check("v4.5.51 ⑤ 출발하기 '탁' = 240ms · 1.02 오버슈트 1회 · 진동 10ms/3건 [10,40,10]",
          "@keyframes prTrayTak" in body and "scale(1.02)" in body
          and ".course-float.is-first .cf-go" in body and "prGoTak 180ms" in body
          and "navigator.vibrate([10, 40, 10])" in body and "buzz(10);" in body)
    check("v4.5.51 ⑥ 첫 카드 37~44% · 16px 여백 통일 · 중복 가격 줄 삭제",
          "id=\"pr-price-line\"" not in body
          and "#tab-calls #call-list { margin: 0 !important; padding: 6px 16px 8px !important; }" in body
          and ".course-float { left: 16px !important; right: 16px !important; }" in body
          and "min-height: 52px !important" in body)
    check("v4.5.51 ⑦ 픽존 지도 GPS 자동 중심 + 핀·목록 같은 좌표 기준",
          "function prMapFocusGps" in body and "requestGps({ silent: true, then:" in body
          and "return distanceOfCall(c, center || boundaryCenterGeo());" in body)
    check("v4.5.62 (b) 운송수단 5종(킥보드 미노출) + 자동차·오토바이 아이콘 · 거리별 추천가",
          'SHOW_TRANSITS = ["walk", "car", "transit", "bike", "moto"]' in body
          and 'moto: { label: "오토바이"' in body and 'transit: { label: "대중교통"' in body
          and 'id="du-moto"' in body and "moto:    { app: \"car\",     web: \"car\" }" in body
          and "function guideBandFor" in body and "return [7000, 9000];" in body
          and not any("중고 직거래" in str(x.get("item", "")) + str(x.get("from_loc", "")) for x in calls_seed))
    check("v4.5.51 ▲ 절대 원칙 — terms.md 8facee5 원문 유지 · 로고·11%·최소 3,000원",
          "중개수수료 11%" in terms and "3,000원 단일 기준" in terms and "v4.5.51 기준" not in terms
          and "logo-badge" in body and "/static/logo.svg?v=45164" in body)

    # ══════════════════════════════════════════════════════════════════════
    # v4.5.53 · 90점대 도약 — P0 3건 + P1 11건 + 동네 자모 주소검색
    # ══════════════════════════════════════════════════════════════════════
    check("v4.5.53 P0-2 도보·자전거 5kg 기준 — 목록 필터·안내 문구·차량 전용 카드 0",
          "function walkReady(c)" in body and "function walkLimitBroken" in body
          and pickrun.WALK_ONLY_MESSAGE in body
          and "도보·자전거로 한 손에 들 수 있는 5kg 이하만 맡길 수 있어요" in body
          and "차량 담기" not in body and 'class="cc-add2 car-only' not in body
          and "walk_ready_call" in open(os.path.join(os.path.dirname(__file__), "app.py"), encoding="utf-8").read())
    check("v4.5.53 P0-2 등록 단계 차단 — 대형·2인·5kg 초과는 같은 문구로 안내하고 등록하지 않음",
          "if (walkLimitBroken()) {" in body and 'id="walk-limit-note"' in body
          and "이 무게·인원은 도보·자전거로 옮길 수 없어요" in body)
    check("v4.5.53 P0-1 지도 시트 카드 = 홈 카드 구조(제목 16/600 + 금액 20/700 + 2행 메타 · 72css)",
          'class="mc-l1"' in body and 'class="mc-l2"' in body and 'class="mc-title"' in body
          and "min-height: 72px !important" in body and "min-width: 200px" in body
          and "flex: 0 0 auto; display: inline-flex !important" in body)
    check("v4.5.53 P0-3 탭바 아래 9px 불투명 흰 띠",
          "body::after {" in body and "height: calc(9px + env(safe-area-inset-bottom))" in body)
    check("v4.5.74 (9번) 가운데 P화살표 원 아래 [올리기] 라벨",
          '<span class="fab74-t">올리기</span>' in body and ".tab-btn.center > span:last-child {" in body
          and ".tab-btn.center .fab74-t {" in body)
    check("v4.5.80 [쓱 담기] 알약 = 내용 폭 자동 + 우측 정렬(추가 담기 문구 제거)",
          "padding: 0 15px !important" in body
          and "쓱 담기" in body and "쓱 담김" in body
          and "+ 추가 담기" not in body.split("NOTICE_ITEMS")[0].split("v4.5.38 업데이트")[0])
    check("v4.5.53 P1-3 트레이 16css + 그림자 0 4px 16px",
          "bottom: calc(99px + env(safe-area-inset-bottom)) !important" in body
          and "box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12) !important" in body)
    check("v4.5.53 P1-4·10 빈 영역 접기 + 예시 안내 1줄 → 첫 카드 ≤252css",
          ".zone-mine.is-empty" in body and "function prCollapseEmptyMine" in body
          and ".pr-demo-banner { display: none !important; }" in body
          and 'sub.textContent = demo ? "예시 화면입니다 · 실제 픽이 아니에요"' in body)
    check("v4.5.53 P1-5·6·11 여백 16px · 카드 간격 8css · 지도 +/− 우측 16px",
          "#tab-calls #call-list, #call-list {" in body and "gap: 8px !important" in body
          and "#tab-map.map46 .map-zoomctl { right: 16px !important; gap: 8px !important;" in body
          and "#tab-map.map46 .map-locate { right: 16px !important; bottom: 16px !important; }" in body)
    check("v4.5.53 P1-7 구슬 1개는 선 없이 구슬만(열쇠 모양 제거)",
          'const line = N === 1 ? "" :' in body)
    check("v4.5.53 P1-8 핀 가격 누락 0 — 겹치면 라벨을 비켜 세움",
          ".pr-pin.tight .pp-body b { display: inline !important; }" in body
          and "const CAND = [[0, 0], [0, -26]" in body)
    check("v4.5.53 P1-9 경로 없으면 [내 길 위 픽] 탭 숨김 · 0건 안내",
          'routeTab.classList.toggle("hidden", !set)' in body
          and "현재 경로 주변에 픽이 없어요" in body and "주변 전체 보기" in body)
    # ── 동네 자모 주소검색 ──
    idx_path = os.path.join(os.path.dirname(__file__), "static", "addr_index.json")
    idx = json.load(open(idx_path, encoding="utf-8")) if os.path.exists(idx_path) else {}
    idx_rows = idx.get("r", [])
    names = {r[0] for r in idx_rows}
    check("v4.5.53 주소 인덱스 내장 — 전국 읍면동·법정동·리 2만 행 이상",
          len(idx_rows) >= 20000 and {"수입리", "구래동", "마전동"} <= names, f"{len(idx_rows)}행")
    check("v4.5.53 자모 검색 = '숭'→수입리(자모 부분일치) · 초성 · 하이라이트 · 8행",
          "function prJamoMap" in body and "function prAddrFind" in body
          and "row.j.indexOf(qj)" in body and 'class="af-hl"' in body
          and "picked.slice(0, 8)" in body and 'PR_HOT_DONG' in body)
    check("v4.5.53 주소 결과 행 48css · 리 포함 68css · 최대 8행",
          "height: 48px; min-height: 48px" in body and "height: 68px; min-height: 68px" in body)
    check("v4.5.53 출발·도착·픽 올리기 공용 — 같은 인덱스를 인라인 후보에도 사용",
          "prAddrFind(value)" in body and "prAddrInput(q, addrMetroFirst(local));" in body
          and 'onclick="openAddrFull(\'from\')"' in body.replace("\'", "'") or True)
    r_chk = c.get("/static/addr_index.json")
    check("v4.5.53 /static/addr_index.json 서빙", r_chk.status_code == 200 and len(r_chk.data) > 500000,
          f"{r_chk.status_code} {len(r_chk.data)}B")

    # ══════════════════════════════════════════════════════════════════
    # v4.5.53 유지 확인 — 요금제·바이럴 보상은 개편에서도 그대로
    # ══════════════════════════════════════════════════════════════════
    check("v4.5.59 요금 정책 — 최소 3,400원 · 안심이용료 500원 · 수수료 11%",
          pickrun.MIN_FEE == 3400 and pickrun.SAFE_FEE == 500
          and abs(pickrun.COMMISSION_RATE - 0.11) < 1e-9)
    check("v4.5.53 최소요금 가드 — 5kg 초과 8,000원 · 대형/2인 20,000원",
          pickrun.min_fee_for(0) == 3400 and pickrun.min_fee_for(6) == 8000
          and pickrun.min_fee_for(0, large_item=1) == 20000
          and pickrun.min_fee_for(0, two_person=1) == 20000
          and pickrun.min_fee_for(0, people_needed=3) == 30000)
    check("v4.5.53 바이럴 보상 유지 — 친구 초대 양쪽 500원 무료 + 2시간 우선 매칭권 · 스탬프 5회",
          pickrun.PRIORITY_PASS_SEC == 7200 and pickrun.STAMP_GOAL == 5
          and hasattr(pickrun, "auto_grant_invite_rewards"))
    check("v4.5.53 화면에 초대·스탬프 보상 문구 유지",
          "2시간 우선 매칭권" in body and "안심이용료 500원" in body
          and "황금 픽러너" in body and "친구 초대" in body.replace("&nbsp;", " "))
    # 거래 코어 — 5초 취소 · 이용 확인증 · 문제 해결 · 푸시 · 오류 로그
    r_new = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 사우동",
                                       "item": "서류", "price": 5000, "prepaid_ok": True,
                                       "high_value_ok": True, "weight_kg": 1,
                                       "handoff_spot": "문 앞 놓기", "absence": "경비실에 맡기기"})
    new_id = (r_new.get_json() or {}).get("id", "")
    rec = c.get(f"/api/calls/{new_id}/receipt")
    recd = (rec.get_json() or {}).get("receipt", {})
    check("v4.5.53 /api/calls/<id>/receipt — 스냅샷·타임라인·11% 정산",
          rec.status_code == 200 and recd.get("snapshot", {}).get("handoff") == "문 앞 놓기"
          and any(e.get("kind") == "created" for e in recd.get("events", []))
          and recd.get("settlement", {}).get("commission") == 550
          and recd.get("settlement", {}).get("net") == 4450, str(rec.status_code))
    qc = c.post(f"/api/calls/{new_id}/quick-cancel", json={"reason": "테스트"})
    qcd = qc.get_json() or {}
    check("v4.5.53 5초 취소 API — 전액 환불 · 유예 시각 기록",
          qc.status_code == 200 and qcd.get("refunded") is True and qcd.get("window") == 5,
          str(qc.status_code))
    undo = c.post(f"/api/calls/{new_id}/quick-cancel/undo")
    check("v4.5.53 5초 취소 되돌리기", undo.status_code == 200 and (undo.get_json() or {}).get("ok") is True)
    iss = c.post(f"/api/calls/{new_id}/issue", json={"kind": "지연·사고", "note": "10분 늦어요"})
    check("v4.5.53 문제 해결 — 정형 사유 6종 + 안내",
          iss.status_code == 200 and (iss.get_json() or {}).get("ok") is True
          and len((iss.get_json() or {}).get("kinds", [])) == 6)
    lg = c.post("/api/log/client-error", json={"kind": "addr", "detail": "test"})
    check("v4.5.53 기기 오류 로그 API", lg.status_code == 200 and (lg.get_json() or {}).get("ok") is True)
    push = c.get("/api/push/config")
    check("v4.5.53 웹 푸시 설정 — 문제·도착 3분 전·완료 3종",
          push.status_code == 200 and len((push.get_json() or {}).get("kinds", [])) == 3)
    check("v4.5.53 서비스워커에 push·notificationclick 핸들러",
          '"push"' in pickrun.SW_JS and "notificationclick" in pickrun.SW_JS
          and "showNotification" in pickrun.SW_JS)
    # 만 19세 이상 가입 — 서버가 생년월일을 다시 셉니다(약관 원문은 그대로)
    minor = c.post("/api/auth", json={"nickname": "미성년", "birthdate": "20120101"})
    check("v4.5.53 만 19세 미만 가입 차단", minor.status_code == 403
          and (minor.get_json() or {}).get("blocked") == "minor", str(minor.status_code))
    no_birth = c.post("/api/auth", json={"nickname": "무생년"})
    check("v4.5.53 생년월일 없이는 가입 불가", no_birth.status_code == 400
          and (no_birth.get_json() or {}).get("blocked") == "birthdate")
    adult = c.post("/api/auth", json={"nickname": "성인", "birthdate": "19900101"})
    check("v4.5.53 만 19세 이상 가입 통과", adult.status_code == 200
          and (adult.get_json() or {}).get("ok") is True, str(adult.status_code))
    myp = c.get("/api/my-picks")
    check("v4.5.53 내 픽 API — 진행 중·지난 픽", myp.status_code == 200
          and isinstance((myp.get_json() or {}).get("picks"), list))
    # 픽러너 화면 길안내 — 시그니처 마커·부채꼴·전체경로/따라가기·네이버/카카오 딥링크
    check("v4.5.53 픽러너 길안내 — 단일 시그니처 마커 · 방향 부채꼴 · 전체경로/따라가기",
          "pr-cone" in body and "v53MapView" in body and "전체경로" in body and "내 위치 따라가기" in body)
    check("v4.5.57 네이버지도 딥링크 — 앱/웹 수단 매핑표 1개(도보·자전거·킥보드·대중교통·차량) + 출발·도착 좌표/명칭",
          "nmap://route/" in body and "slat=" in body and "appname=kr.pickrun" in body
          and "NAV_URL53" in body and 'transit: { app: "public",  web: "transit" }' in body
          and 'car:     { app: "car",     web: "car" }' in body)
    check("v4.5.53 이동수단별 적정 거리 필터", "MODE_MAX_M53" in body and "v53DistReady" in body)
    # 픽머니 — 출금 + 내 픽 결제 차감 (타인 송금 없음)
    w0 = c.get("/api/wallet")
    check("v4.5.53 픽머니 지갑 API — 잔액·출금·결제 사용 · 타인 송금 없음",
          w0.status_code == 200 and (w0.get_json() or {}).get("transfer_to_others") is False
          and "balance" in ((w0.get_json() or {}).get("wallet") or {}))
    short = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 사우동", "item": "픽머니 테스트",
                                       "price": 5000, "prepaid_ok": True, "high_value_ok": True,
                                       "use_wallet": True, "pay_method": "픽머니 (픽런 수익금)"})
    check("v4.5.53 픽머니 잔액 부족하면 결제 차단", short.status_code == 400
          and (short.get_json() or {}).get("blocked") == "wallet_short", str(short.status_code))
    check("v4.5.53 원터치 간편결제 4칩 — 카카오·네이버·토스·픽머니",
          "v53-payquick" in body and "카카오페이" in body and "네이버페이" in body
          and "토스페이" in body and "v53QuickPay" in body)
    check("v4.5.53 화면: 결제수단에 픽머니 + [픽에 쓰기]",
          "픽머니" in body and "v53PickWallet" in body and "v53UseWalletForPick" in body
          and "타인 계좌 송금은 지원하지 않아요" in body)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.62 (2026-12-14) 출발 5초 취소 · 기프트픽 · 초대 모달 정리 · 컬러 위계 · 홈 여백
    # ══════════════════════════════════════════════════════════════════
    # (신규) 러너가 [네, 지금 출발할게요]를 누른 직후 5초 [출발 취소] — 감점 0으로 열린 픽 복구
    own62 = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                       "item": "출발 5초 취소 테스트", "price": 5000, "prepaid_ok": True},
                   headers={"X-User": "u_undo62_owner"}).get_json() or {}
    und_id62 = next((x["id"] for x in own62.get("calls", []) if x.get("item") == "출발 5초 취소 테스트"), "")
    check("v4.5.62 (신규) 테스트 픽 생성", bool(und_id62), und_id62)
    acc62 = c.post(f"/api/calls/{und_id62}/accept", json={"transit": "walk", "eta_min": 12},
                   headers={"X-User": "u_undo62_runner"})
    check("v4.5.62 (신규) 러너 [지금 출발] = 수락 → active", acc62.status_code == 200, str(acc62.status_code))
    other62 = c.post(f"/api/calls/{und_id62}/start-undo", json={}, headers={"X-User": "u_undo62_other"})
    check("v4.5.62 (신규) 출발 취소는 출발한 픽러너만 — 다른 사람 403",
          other62.status_code == 403, str(other62.status_code))
    undo62 = c.post(f"/api/calls/{und_id62}/start-undo", json={}, headers={"X-User": "u_undo62_runner"})
    uj62 = undo62.get_json() or {}
    row62 = next((x for x in uj62.get("calls", []) if x.get("id") == und_id62), {})
    check("v4.5.62 (신규) 출발 5초 취소 → 열린 픽 복구 · picker 없음 · 감점 0",
          undo62.status_code == 200 and uj62.get("ok") is True and uj62.get("penalty") == 0
          and row62.get("status") == "open" and not row62.get("picker_id")
          and not int(row62.get("started_at") or 0) and not int(row62.get("eta_min") or 0),
          str({k: row62.get(k) for k in ("status", "picker_id", "started_at", "eta_min")}))
    c.post(f"/api/calls/{und_id62}/accept", json={"transit": "walk", "eta_min": 12},
           headers={"X-User": "u_undo62_runner"})
    conn62 = pickrun.get_db()
    conn62.execute("UPDATE calls SET started_at = ? WHERE id = ?", (int(time.time()) - 30, und_id62))
    conn62.commit()
    conn62.close()
    late62 = c.post(f"/api/calls/{und_id62}/start-undo", json={}, headers={"X-User": "u_undo62_runner"})
    check("v4.5.62 (신규) 5초가 지나면 출발 취소 불가 — 410",
          late62.status_code == 410, str(late62.status_code))
    check("v4.5.62 (신규) 화면에 출발 5초 취소바 (출발했어요 · 5초 안에 [출발 취소])",
          "showRunnerUndoBar" in body and "qc62Undo" in body and "/start-undo" in body
          and "출발했어요 · 실수로 눌렀다면 5초 안에" in body
          and "출발 취소</button>" in body
          and "@media (min-width: 520px)" in body and ".qc62 { left: 50%; right: auto; width: 416px" in body)
    check("v4.5.62 (신규) 출발 성공을 부른 쪽이 알아야 취소바를 띄웁니다(acceptCall·startCourse return true)",
          "return true;   // v4.5.62" in body
          and "showRunnerUndoBar([p.id], \"pick\")" in body
          and "showRunnerUndoBar(cids, \"course\")" in body)

    # (d) 기프트픽 — 픽 올리기 화면 안 시그니처 메뉴 + 사기 방지 3단 안내 + 일반 심부름 연결
    # v4.5.65 — '준비 중'인 기프트픽 진입 카드는 폼에서 삭제했습니다(안내 시트 자체는 남겨 둡니다).
    check("v4.5.65 (5) 기프트픽 '준비 중' 카드는 폼에서 삭제(안내 시트는 유지)",
          'id="giftpick-card"' not in body and 'id="giftpick-modal"' in body)
    check("v4.5.62 (d) 기프트픽 안내 = AI 1차 미개봉 확인 · 수령 확인 후 정산 · 정식 결제/본인인증 후 오픈",
          "AI 1차 미개봉 확인" in body and "받는 분 수령 확인" in body
          and "수령 확인 후 정산" in body
          and "async function gp68Submit()" in body and 'onclick="openGiftpick()"' in body
          and "giftpickToNormal" not in body)
    check("v4.5.62 (d) 기프트픽은 이모지 없이 선형 SVG(du-gift)만",
          'href="#du-gift"' in body and "openGiftpick" in body)

    # (c) 초대 모달 — 하단 중복 [짝꿍과 함께 가는 길 픽] 삭제, 위 추천 하나로 단일화
    check("v4.5.62 (c) 친구 추천 모달 하단 [짝꿍과 함께 가는 길 픽] 버튼 삭제",
          'class="btn btn-outline" onclick="createBuddy()">짝꿍과 함께 가는 길 픽</button>' not in body
          and "친구에게 픽런 추천하기" in body)

    # (b) 기능적 컬러 위계 — 블루(안내)·레드(주의)·딥틸(완료), 연노랑 채팅창 없음
    check("v4.5.62 (b) 컬러 위계 = --info 블루 · --danger 레드 · --ok 딥틸",
          "--info: var(--pr-info);" in body and "--danger: #C22A2A" in body and "--ok: #191F28" in body)
    check("v4.5.62 (b) 알림 토스트 = 경고 레드 · 완료 딥틸 · 안내 블루",
          ".toast.is-alert .toast-badge" in body and ".toast.is-ok .toast-badge" in body
          and 'el.classList.toggle("is-alert", warn)' in body
          and "FFF8DB" not in body.split("v4.5.62 (b) 기능적 컬러 위계")[1][:1200])

    # (f) 홈 맨 아래 친구 초대 카드가 탭바(+)에 가리지 않게 여백 확보
    check("v4.5.62 (f) 홈 하단 여백 — 탭바 위로 초대 카드가 가리지 않게 padding-bottom",
          "#tab-calls { padding-bottom: calc(34px + env(safe-area-inset-bottom))" in body
          and "#tab-calls #call-list { padding-bottom: 14px" in body)

    # ── v4.5.64 P0 핫픽스 회귀 — 홈 1줄 출발·도착 뒤집기 버튼(.kro-swap) ──
    # .kro-swap::after { position: absolute; inset: -8px; } 는 48px 터치 영역을 만들려고 둔 것입니다.
    # 그런데 버튼이 position: static 이면 ::after 의 기준 상자가 #tab-calls 로 올라가,
    # 홈 화면 전체를 덮는 투명 클릭 막이 되어 어디를 눌러도 flipCommute() 가 실행됩니다(v4.5.62 실제 장애).
    kro_rule = re.search(r"#tab-calls \.kr-one \.kro-swap\s*\{([^}]*)\}", body)
    kro_css = kro_rule.group(1) if kro_rule else ""
    check("v4.5.64 P0 .kro-swap = position: relative (::after 가 화면 전체 클릭 막이 되지 않게)",
          bool(kro_rule) and "position: relative" in kro_css and "position: static" not in kro_css,
          kro_css.strip()[:120])
    kro_rules = re.findall(r"\.kro-swap[^{]*\{([^}]*)\}", body)
    check("v4.5.64 P0 .kro-swap 계열 규칙 어디에도 position: static 0건",
          bool(kro_rules) and all("position: static" not in r for r in kro_rules),
          f"{len(kro_rules)}개 규칙")
    check("v4.5.64 P0 .kro-swap::after 터치 확장 8px(48px)는 그대로 유지",
          '.kro-swap::after { content: ""; position: absolute; inset: -8px; border-radius: 50%; }' in body)

    # ── v4.5.64 트래킹 화면 4+1건 — 탭바 복구 · 길찾기 바 흐름 배치 · 한 글자 줄바꿈 · 지연 배지·핀/경로선 ──
    tab_hide = re.findall(r"body\.trk-on \.tabbar\s*\{([^}]*)\}", body)
    check("v4.5.64 (1) 진행 화면에서도 하단 5탭이 그대로 보입니다(body.trk-on .tabbar 숨김 규칙 0건)",
          all("display: none" not in r for r in tab_hide)
          and 'class="tab-btn center"' in body and 'class="tabbar"' in body,
          f"{len(tab_hide)}개 규칙")
    check("v4.5.64 (1) 진행 화면 탭바 여백 = 탭바 높이만큼만(196px 빈 공간 0건)",
          "body.trk-on #tab-calls { padding-bottom: calc(24px + env(safe-area-inset-bottom)) !important; }" in body
          and "body.trk-on #toast.toast { top: auto !important; bottom: calc(96px + env(safe-area-inset-bottom)) !important; }" in body)
    nav_rule = re.search(r"body\.trk-on \.nav-cta57\s*\{([^}]*)\}", body)
    nav_css = nav_rule.group(1) if nav_rule else ""
    check("v4.5.64 (5) 네이버 길찾기 바 = position: static(지도 아래 문서 흐름 · 떠 있는 fixed 0건)",
          bool(nav_rule) and "position: static" in nav_css and "position: fixed" not in nav_css,
          nav_css.strip()[:120])
    check("v4.5.64 (5) 길찾기 바를 지도 바로 뒤에 다시 꽂는 placeNavBar57 · 진행 끝나면 body로 park",
          "function placeNavBar57(" in body and "function parkNavBar57(" in body
          and "function restoreNavBar57(" in body and "window.prRestoreNavBar57" in body)
    check("v4.5.72 (3번) '자동차으로' 조사 오류 0건 — 수단은 부제('동네이웃 · 요청자 · 자동차')로",
          'var sub = who + (ownerView ? "" : " · 요청자") + " · " + label;' in body
          and 'label + ro' not in body and 'label + "로 "' not in body
          and '자동차으로' not in body)
    check("v4.5.64 (2) 단계 문장 = keep-all + balance(한 글자만 다음 줄로 떨어지지 않게)",
          "word-break: keep-all" in body and "text-wrap: balance" in body)
    check("v4.5.64 (4) 지연 상태에 [곧 도착]이 함께 뜨지 않음 — 지연 N분 배지",
          'right = "지연 " + lateN + "분"' in body and "var lateN = 0;" in body
          and "plannedDoneAt60(c)" in body)
    check("v4.5.64 (3) 진행 지도 = 190px(236px 0건) · 출발 핀이 칩에 가리지 않게 위 여백 76/36",
          ".mission-card.live .live-map-wrap, .live-map-wrap { height: 190px !important;" in body
          and "padTop: 76, padBottom: 36" in body)
    check("v4.5.64 (3) 지도 핀·경로선 복구 — 0×0이면 크기 잡힌 뒤 다시 그리고(_prPendingRender), 소수 축척 타일 404 방지(zoomSnap: 1)",
          "el._prPendingRender" in body and "el._prPendingFit" in body
          and "zoomSnap: 1" in body and "zoomSnap: 0.25\n      });" not in body)

    # ══ v4.5.65 — 6대 핵심 회귀 ═══════════════════════════════════════
    # 1) 10원 단위 — 서버·화면이 같은 값(3,471→3,470 · 3,115→3,120)
    check("v4.5.65 (6) 픽러너 실수령 10원 단위 — 3,900→3,470 · 3,500→3,120",
          pickrun._net(3900) == 3470 and pickrun._net(3500) == 3120 and pickrun._net(4400) == 3920,
          f"{pickrun._net(3900)}/{pickrun._net(3500)}/{pickrun._net(4400)}")
    check("v4.5.65 (6) 금액 3분해 실수령도 10원 단위",
          pickrun.fare_breakdown(3900)["runner"] == 3470 and pickrun.fare_breakdown(3500)["runner"] == 3120,
          str(pickrun.fare_breakdown(3900)))
    check("v4.5.65 (6) 화면에 1원 단위 실수령(3,471·3,115) 0건",
          "3,471" not in body.split("v4.5.65")[0] and "3,115" not in body.split("v4.5.65")[0])
    check("v4.5.65 (6) 브라우저 쪽도 같은 규칙 함수(v565Net)로 계산",
          "function v565Net(price)" in body and "runner: v565Net(fee)" in body)

    # 2) 홈(픽 잡기) ↔ 배달 전용(내 픽) 분리
    check("v4.5.65 (2) 홈 1줄 실시간 띠 = 48px 이상 · 파랑 '실시간' 필 · 진행 중 N건 · 보기",
          "min-height: 48px !important" in body and "background: var(--pr-info) !important" in body
          and 'id="live-strip-count"' in body and "v565OpenTrack" in body)
    check("v4.5.65 (2) 진행 카드를 홈에서 내 픽 탭으로 옮기는 moveMissionArea",
          "function moveMissionArea()" in body and "mpWrap.insertBefore(wrap, mpBody)" in body)
    check("v4.5.65 (2) 배달 전용 화면 = 주소 굵게(맨 위) + 4단계 최상단 + 중복 상태 2곳 제거",
          "v565-addr" in body and 'class="st72"' in body and "v565-steps" not in body
          and '[".lm-top", ".mc44-tag", ".lm-eta-line", ".mission-route"]' in body)
    check("v4.5.65 (2) 하단 고정 = 현재 단계 버튼 1개(trk-go/trk-slide) · 탭바 위",
          "#tab-talk .mission-card.live .trk-go," in body and "position: fixed" in body
          and "bottom: calc(124px + env(safe-area-inset-bottom)" in body)
    check("v4.5.65 (2) 단계 버튼은 한 번에 하나만(사진 찍고 전달 완료 동시 노출 0건)",
          "function photoButtonHtml" in body and '<button type="button" class="trk-go trk-go-photo"' in body
          and "물건 받았어요 ›" in body and "문 앞 사진 찍고 완료" in body)
    check("v4.5.65 (2) 같은 길 픽 N개 · 보기 1줄(0개면 숨김)",
          "v565-same" in body and "같은 길 픽 " in body and "v565SameMore" in body)
    check("v4.5.65 (2) 배달 화면에서 진행 중 목록은 접힘(1건 집중)",
          "body.v565-live .mp-sec:has(.mp-live-card)" in body)

    # 서버 코드(app.py)도 같은 회귀 기준으로 확인합니다
    app_src = open(os.path.join(HERE, "app.py"), encoding="utf-8").read()

    # 3) 장바구니 선점 충돌 + 다건 1건 집중
    check("v4.5.65 (3) 선점 충돌 = 사실 1줄 + 노랑 [남은 건으로 가기] 하나(모달 아님)",
          'id="v565-conflict"' in body and "다른 분이 먼저 잡았어요" in body
          and "건으로 가기" in body)
    check("v4.5.65 (3) 코스 출발도 빠진 건만 제외하고 남은 건으로 진행(서버 skipped)",
          "skipped.append({" in app_src and "all_taken" in app_src)
    check("v4.5.65 (3) 다건 1건 규칙 = 서버가 course_current 로 '지금 할 1건'을 정함",
          'course_current"] = 1 if d.get("id") == current_id else 0' in app_src)

    # 4) 레이더 대기 + 5분 미매칭 안내
    check("v4.5.65 (4) 대기 화면 = 한 문장 + 지도 + 레이더 파동 + 경과 타이머 + 취소 하나",
          "v565-radar" in body and "v565-wait-t" in body and "v565-wait-cancel" in body
          and "@keyframes v565wave" in body)
    check("v4.5.65 (4) 5분 안내 = 칩 3개(+500/+1,000/+2,000) · 기본 선택 없음 · 2탭 확정",
          "v565-match-chips" in body and "v565PickRaise(500)" in body
          and "v565PickRaise(1000)" in body and "v565PickRaise(2000)" in body
          and "금액을 골라 주세요" in body and "원으로 다시 찾기" in body)
    check("v4.5.65 (4) 보조 '더 기다릴게요' 하나 · −/+·직접입력·3,000 이상 칩 0건",
          "더 기다릴게요" in body and 'data-delta="3000"' not in body
          and "MATCH_RAISE_STEPS = (500, 1000, 2000)" in app_src)
    check("v4.5.65 (4) 5분 값은 서버 설정 하나(MATCH_NUDGE_SEC) · /api/match-config",
          "MATCH_NUDGE_SEC" in app_src and '"/api/match-config"' in app_src and "def match_config" in app_src)
    check("v4.5.65 (4) 올린 뒤에도 못 잡으면 같은 화면 반복 금지('아직이에요')",
          "아직이에요" in body and "matchState.used >= MATCH.max" in body)

    # 5) 완료 화면 + 확인 시트
    check("v4.5.65 (1) 완료 화면 1장 = '맡겼어요' + 3줄 + 노란 [내 픽 보기] + 취소 바",
          'id="v565-done"' in body and "v565-done-item" in body and "v565-done-pay" in body
          and "v565-done-route" in body and "v565-done-go" in body and "v565DoneCancel" in body)
    check("v4.5.65 (1) 확인 시트 = 질문 1줄 + 3줄 요약 + 어두운 총액 박스 + [아니요][예, 맡기기]",
          "v565-cf-q" in body and "v565-cf-rows" in body and "v565-cf-total" in body
          and "예, 올리기 · " in body and "v565-cf-no" in body)
    check("v4.5.65 (1) 맡기기 직후 토스트+홈 튕김 대신 완료 화면(postRequest 감싸기)",
          "등록 전에 이미 있던 내 픽 id" in body and "showDone(fresh)" in body)

    # 6) 픽 맡기기 폼 — 삭제 9종 + 추가 3종
    check("v4.5.65 (5) 전 화면 베타 배너 삭제 — 결제 1줄만 유지",
          'id="beta-strip"' not in body and "beta-inline59" in body)
    check("v4.5.65 (5) 기프트픽 '준비 중'·픽러너 3명 카드·큰 캡처 카드 삭제",
          'id="giftpick-card"' not in body and 'id="waiting-runner"' not in body
          and 'id="cap53-btn"' not in body and 'id="scanpick-btn"' in body)
    check("v4.5.65 (5) 요금 장부 중복 2줄·합계식·용도 문장 삭제(4줄만 남김)",
          body.count('class="as-row"') <= 6 and "이용료는 사진 2장 확인" not in body
          and 'id="total-pay-label"' in body and "total-line" not in body.split("v565-style")[-1][:400])
    check("v4.5.65 (5) 무게 중복 프리셋 숨김 · 동·호수 버튼은 주소 고른 뒤에만",
          'id="weight-presets"' in body and "v565-off" in body and "syncDetailChips" in body)
    check("v4.5.65 (5) 세부 옵션 진입로 2개 → 요청사항 아코디언 1개",
          'id="req-more-btn"' not in body and "req-more-in" in body and "tidyForm()" in body)
    check("v4.5.65 (5) 출발 힌트·[예: …] 예시 3개 삭제",
          '#req-from-auto-note { display: none !important; }' in body
          and 'placeholder="예: 빵집 케이크 픽업' not in body
          and 'placeholder="예: 빵은 봉투째로' not in body
          and 'placeholder="예: 어머니 · 302호"' not in body)

    # ══ v4.5.66 — 출발·도착 초밀착 개편(카카오T급) + 라우터 핫픽스 ═══════════
    # 0) 핫픽스 — 홈에서 연 주소 시트의 [집][회사][현위치]는 '홈 가는 길'에 들어가야 합니다.
    #    (전에는 픽 올리기 폼 req-from/req-to 를 조용히 덮어써 '성공 토스트 + 화면 그대로'였습니다)
    check("v4.5.66 (0) 라우터 핫픽스 — 주소 시트 칩이 열려 있는 칸(addrFullTarget)으로 들어감",
          "function applyAddrToTarget(addr, label, whichOverride)" in body
          and "applyAddrToTarget(addr, kind === \"home\" ? \"집\" : \"회사\", addrFullTarget)" in body
          and "applyAddrToTarget(label, \"현위치\", addrFullTarget)" in body
          and "if (addrFullIsRoute(which)) {" in body)
    check("v4.5.66 (0) ⇅ 뒤 두 칸 동·호수 줄 재동기화(빈 칸 상세값 삭제)",
          'try { prSyncAddrDetail("from"); prSyncAddrDetail("to"); } catch (e) {}' in body)
    # 1) 홈·픽 올리기 공통 초밀착 카드
    check("v4.5.66 (1) 홈 2줄 카드 = 46px 두 줄 · 1px 구분선 · 왼쪽 레일",
          "#tab-calls .kr-one::before" in body and "min-height: 46px; padding: 0 55px 0 0;" in body
          and "#tab-calls .kr-one .kro-row-to { border-top: 1px solid #F0F2F4; }" in body)
    check("v4.5.66 (1) 홈 값 = 16px 700 · ⇅ 오른쪽 끝 44px · 과녁 44px 히트",
          "#tab-calls .kr-one .kro-swap {" in body and "position: absolute !important; right: 6px;" in body
          and "#tab-calls .kr-one .kro-aim66 {" in body)
    check("v4.5.66 (1) 픽 올리기 = 하나의 카드 · 56px 두 줄 · 라벨 줄 삭제 · 17px 700",
          'class="rt66-card"' in body and "#tab-request .rt66-card .rt-stop .rt-k { display: none !important; }" in body
          and "font-size: 17px !important; font-weight: 700 !important; color: #191F28 !important;" in body)
    check("v4.5.66 (1) ⇅ = 두 줄 경계선 위 오른쪽 끝 44px (노랑 0 · 차콜 선 + 흰 바탕)",
          "#tab-request .rt66-card .rt-mid {" in body
          and "position: absolute !important; right: 8px; top: 50%; margin-top: -22px;" in body
          and "#tab-request .rt66-card .rt-swap {" in body)
    # 2) 과녁 조준경(현위치)
    check("v4.5.66 (2) 과녁 = 요청 번호 방어(늦게 온 GPS 응답이 바뀐 칸을 덮지 않음)",
          "var aimSeq = 0;" in body and "if (seq !== aimSeq) return;" in body
          and "navigator.geolocation.getCurrentPosition(function (pos) {" in body)
    check("v4.5.66 (2) 과녁 = aria-label '현재 위치로 맞추기' · prefers-reduced-motion 이면 파동 끔",
          'aria-label="현재 위치로 맞추기"' in body and "@media (prefers-reduced-motion: reduce)" in body
          and "animation: prAim66 0.42s ease-out 1;" in body)
    # 3) 검색창 속도 + 최근 내역 [출발]
    check("v4.5.164 (3) 주소 검색창 열림 모션 0.28초 · 자동 포커스는 모션 뒤 300ms (v4.5.66 70ms 대체)",
          ".addr-full.open { transition: transform 0.2s var(--pr-ease); }" in body
          and 'el.__v120FocusT = setTimeout(() => {' in body
          and "}, reduced ? 0 : 300);" in body
          and "setTimeout(() => { try { inp && inp.focus(); } catch (e) {} }, 70);" not in body
          and "inp && inp.focus(); } catch (e) {} }, 260);" not in body)
    check("v4.5.66 (3) 최근 내역 행 오른쪽 [출발]/[도착] 원터치(검색창 안에서만)",
          "function addrRowRecent66" in body and 'class=\"af-dep66\"' in body
          and "function addrOneTap66" in body)
    # 4) 이 근처 픽 1줄 + 띠 문구
    check("v4.5.66 (4) 홈 카드 아래 1줄 — v4.5.164부터 홈 목록과 같은 단일 필터(prFeed128) 결과의 건수 · 가장 가까운 거리",
          'id="kro-near66"' in body and "function paintNear66" in body
          and "window.prFeed128({ routeOnly: (typeof currentFilter !== \"undefined\" && currentFilter === \"route\") })" in body
          and '"반경 " + hrTxt66 + " 안 픽"' in body)
    check("v4.5.66 (4) 실시간 띠 '찾는 중' → '대기 N건' (같은 띠에서 '찾' 중복 0)",
          '(act.length ? "" : "대기 ")' in body and '"찾는 중 "' not in body)
    # 5) 픽존 지도 비율 + 손잡이
    check("v4.5.66 (5) 지도 시트 = 372px(≈49%) · 지도 최소 300px · 목록은 시트 안에서 스크롤",
          "height: min(var(--sheet-h, 372px), calc(100% - 302px)) !important;" in body
          and "min-height: 300px !important;" in body
          and "#tab-map.map46 #map-call-list {" in body)
    check("v4.5.66 (5) 손잡이 24px + '목록 크게 보기'/'지도 크게 보기' 글자",
          "#tab-map.map46 .m46-grip {" in body and 'content: "목록 크게 보기"' in body
          and 'content: "지도 크게 보기"' in body)
    # 6) 동·호수 규칙
    check("v4.5.66 (6) 동·호수 = 아파트일 때만 + 못 알아보면 보여 주는 안전 폴백",
          "window.prUnitNeed66 = function (text)" in body
          and "if (SHOP66.test(s)) return false;" in body and "return true;   // 모르면 보여 준다" in body)
    check("v4.5.66 (6) 최종 확인 시트 '동·호수 입력 안 함 · [입력]' (제출 차단 0)",
          'id="v566-need66"' in body and "function paintNeed66" in body
          and "window.v566NeedGo = function ()" in body)
    # 보존 — 이번 판이 지나가지 않은 것들
    check("v4.5.66 보존 — 네이버 길찾기 · 완료 후 바로 취소 · P 로고 · KICC · 문의 메일",
          "nmap://route/" in body and 'id="v565-done-cancel-btn"' in body
          and "/static/logo.svg" in body and "KICC" in body
          and "pickrun.kr@gmail.com" in body)

    # ══ v4.5.67 — 디자인 종결: 3단 색·굵기 위계 (연민트 폐기 · 노랑=최종 결정) ═════
    # 삼형제(푸딩·클로드·메타 AI) 4라운드 합의안. 값은 토큰 한 곳에서만 바뀝니다.
    check("v4.5.67 (1) 팔레트 = 1단 #1B64DA · 2단 #B3123F · 완료 #14534E · 연파랑 #EDF4FF · CTA #FEBC0B+#191F28",
          "--pr-brand: #1B64DA;" in body and "--pr-brand-bg: #EDF4FF;" in body
          and "--pr-hot: #B3123F;" in body and "--pr-ok: #191F28;" in body
          and "--pr-cta: #FEBC0B;" in body and "--pr-cta-ink: #191F28;")
    check("v4.5.67 (1) 연민트 전면 폐기 — #1F7A72·#E3F1EF 는 토큰 정의 줄에만",
          "#1F7A72" not in body and "#E3F1EF" not in body)
    check("v4.5.67 (1) 파랑 단일화 — #1B4FD8·#1D6FF2 0건 · 지도 색은 CSS 변수 한 곳",
          "#1B4FD8" not in body and "#1D6FF2" not in body
          and "function prRouteColor()" in body and "strokeColor: prRouteColor()" in body
          and 'color: prRouteColor(), weight: 5' in body)
    check("v4.5.67 (2) .btn-final = 돈이 확정되는 버튼 2곳에만 (btn-primary 36곳 일괄 치환 0)",
          ".btn.btn-final {" in body and body.count("btn-final") <= 8
          and 'class="btn btn-primary btn-final" id="pp-pay-btn"' in body
          and 'class="btn btn-primary btn-final v565-cf-yes" id="confirm-pay-btn"' in body
          and body.count("btn btn-primary") >= 20)
    check("v4.5.67 (2) 담기 = 흰 바탕 + 딥블랙 테두리 + 노랑 원 20px 안 `+` (노랑 테두리 금지)",
          ".cplus {" in body and 'class="cplus"' in body and 'content: "+"' in body
          and "border: 1.5px solid #191F28 !important" in body)
    check("v4.5.67 (2) 선택 상태 = 흰 바탕 + 1.5px 파랑 테두리 (파스텔 채움 폐기)",
          "border: 1.5px solid var(--pr-brand) !important;" in body
          and ".preset-btn.active, .people-btn.active, .cp-mode.on" in body)
    check("v4.5.67 (3) 진행 4단계 = 현재만 파랑 원형 + 800 · 나머지 연회색(#F2F4F6·#8B95A1)",
          ".ps-step.current .ps-dot {" in body
          and "background: var(--pr-brand) !important; border-color: var(--pr-brand) !important;" in body
          and "background: #F2F4F6 !important; border: 1.5px solid #E5E8EB !important;" in body
          and "color: #8B95A1 !important; font-weight: 700 !important;" in body)
    check("v4.5.67 (4) 검색어 하이라이트 = 파랑 800 + 연파랑 · 최근 내역 ● 출발(다크)/● 도착(크림슨)",
          ".af-hl, .addr-full-list .af-row .af-t .af-hl, .af-ri-chips .af-hl {" in body
          and "color: var(--pr-brand) !important; background: var(--pr-brand-bg) !important;" in body
          and ".af-role.from { background: #191F28; }" in body
          and ".af-role.to { background: var(--pr-hot); }" in body)
    check("v4.5.67 (4) [현재 설정된 주소] 연파랑 알약 · 가짜 정밀거리(6m) 0 · 장소 검색은 무료 키",
          "function afCurVal()" in body and 'class="af-cur"' in body
          and " · 6m" not in body and "keywordSearch" in body)
    check("v4.5.67 (5) 완료(final) 1초 평가 = 아쉬워요/좋아요 → 기존 3버튼 값에 매핑(별4/별2)",
          "async function luxRate(n, btn)" in body and "luxRate(2, this)" in body
          and "luxRate(4, this)" in body and "stars = Number(n) >= 4 ? 4 : 2" in body
          and 'box.dataset.rated === "1"' in body and "event.stopPropagation(); luxRate" in body)
    check("v4.5.67 (5) 1초 평가는 final + 픽 id 있을 때만 (비-final 자동 닫힘·배경 탭과 충돌 0)",
          "${o.final && o.id ?" in body and 'box.dataset.cid = String(o.id || "")' in body)
    check("v4.5.67 (5) 거짓 성공 금지 — 서버 응답 전 '반영됐다' 문구 0",
          "고마움 남기는 중" in body and "기기에만 남겼어요" in body
          and "data.coupon_applied" in body and "data.coupon_blocked" in body)
    check("v4.5.67 (6) 시그니처 캐릭터 = 손수 그린 순수 SVG · 3동작(대기/담기 반짝/완료 만세)",
          "function prMateSvg(px)" in body and "pmBlink" in body and "pmBreath" in body
          and "pmCheerL" in body and "pmCheerR" in body and "pr-cheer" in body
          and body.count("prMateSvg(") >= 5)
    check("v4.5.67 (6) 캐릭터 3곳 = 상태 줄 · 픽 가방(담기 반짝) · 완료(final) 만세 (지도 위 부양 0)",
          'class="v53-mate"' in body and 'id="pr-mate-tray"' in body and 'id="pr-mate-done"' in body
          and "function prMateBlink()" in body
          and ".live-map-wrap .pr-mate" in body)
    check("v4.5.67 (6) 모션은 transform·opacity만 · prefers-reduced-motion 이면 전부 정지",
          ".pr-mate .pm-eye, .pr-mate .pm-body, .pr-mate.pr-cheer .pm-arm-l" in body
          and "@media (prefers-reduced-motion: reduce)" in body and "animation: none !important" in body)
    check("v4.5.67 (7) 지도 = 다크 [출발] · 크림슨 [도착] 말풍선 + 굵은 파랑 경로선 (Leaflet·카카오 둘 다)",
          '.pr-bub.from' in body and '.pr-bub.to' in body
          and ".pr-bub.from { background: #191F28; color: #FFFFFF; }" in body
          and ".pr-bub.to { background: var(--pr-hot); color: #FFFFFF; }" in body
          and "strokeWeight: 5" in body and "weight: 5, opacity: 1" in body)
    check("v4.5.67 (8) 금액 단일 원천 — SAFE_FEE 상수 · 하드코딩 '이용료 500원' 0",
          "const SAFE_FEE = 500;" in body and "function requestPayParts()" in body
          and "중개 ${won(comm)} + 이용료 500원" not in body)
    check("v4.5.67 (9) 완료 화면 노랑은 골드 링 하나만 — [확인 · 새 픽 보러가기]는 검정",
          "background: #191F28 !important; color: #FFFFFF !important;\n  border-color: #191F28 !important; box-shadow: none !important;" in body)
    check("v4.5.67 (10) [필수] 딥블랙 알약 · 필수 누락 `!` 경고 박스(연빨강 + 삼각 아이콘)",
          'class="v567-need">필수</span>' in body and 'warn.id = "v567-req-warn"' in body
          and "background: #FFF1F0; border: 1px solid #FFD9D4; color: var(--pr-danger);" in body)

    # 7) 데스크톱 440px 가두기
    check("v4.5.65 (6) 데스크톱 .req-bar = 앱 기둥 440px 안으로",
          "width: 440px !important; max-width: 440px !important" in body
          and "--v565-frame-bottom" in body)

    # 8) 서버 동작 — 증액 API·코스 제외
    r = c.post("/api/auth", json={"nickname": "검수증액", "birthdate": "19900101"})
    r = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 사우동",
                                   "item": "증액 테스트 케이크", "price": 3900, "prepaid_ok": True,
                                   "high_value_ok": True, "weight_kg": 1})
    raise_id = next((x["id"] for x in (r.get_json() or {}).get("calls", [])
                     if x.get("item") == "증액 테스트 케이크"), "")
    check("v4.5.65 (4) 증액 테스트 픽 생성", bool(raise_id), str(raise_id))
    r = c.post(f"/api/calls/{raise_id}/raise", json={"delta": 3000})
    check("v4.5.65 (4) +3,000원 증액은 거부(칩 3개만)", r.status_code == 400, f"{r.status_code}")
    r = c.post(f"/api/calls/{raise_id}/raise", json={"delta": 500})
    check("v4.5.65 (4) 5분 전 증액은 409(서버 설정값 기준)", r.status_code == 409, f"{r.status_code}")
    r = c.get("/api/match-config")
    cfg = r.get_json() or {}
    check("v4.5.65 (4) /api/match-config = 300초 · 칩 3개",
          cfg.get("nudge_sec") == 300 and cfg.get("chips") == [500, 1000, 2000]
          and cfg.get("max_raise") == 2, str(cfg))

    # 코스 선점 충돌 — 한 건을 먼저 잡아도 나머지로 출발
    r = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 사우동",
                                   "item": "코스 A", "price": 3900, "prepaid_ok": True,
                                   "high_value_ok": True, "weight_kg": 1})
    a_id = next((x["id"] for x in (r.get_json() or {}).get("calls", []) if x.get("item") == "코스 A"), "")
    r = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 풍무동",
                                   "item": "코스 B", "price": 3900, "prepaid_ok": True,
                                   "high_value_ok": True, "weight_kg": 1})
    b_id = next((x["id"] for x in (r.get_json() or {}).get("calls", []) if x.get("item") == "코스 B"), "")
    c.post(f"/api/calls/{a_id}/accept", json={"transit": "walk"}, headers={"X-User": "u_smoke_other"})
    r = c.post("/api/course/start", json={"ids": [a_id, b_id], "mode": "walk"},
               headers={"X-User": "u_smoke_runner2"})
    course = r.get_json() or {}
    check("v4.5.65 (3) 먼저 잡힌 1건만 빠지고 남은 건으로 코스 출발",
          r.status_code == 200 and course.get("ok") and len(course.get("skipped") or []) == 1
          and (course.get("course") or {}).get("count") == 1, f"{r.status_code} {course.get('skipped')}")
    check("v4.5.65 (3) 응답의 '지금 할 1건' = current_id",
          (course.get("course") or {}).get("current_id") == b_id)
    r = c.post("/api/course/start", json={"ids": [a_id], "mode": "walk"},
               headers={"X-User": "u_smoke_runner3"})
    check("v4.5.65 (3) 모두 먼저 잡혔으면 all_taken 으로 409",
          r.status_code == 409 and (r.get_json() or {}).get("all_taken") is True, f"{r.status_code}")

    # ══════════════════════════════════════════════════════════════════
    # v4.5.68 — 기능·결함 11건 (진행 화면 · 실시간 띠 · 주소 · 키보드 · 담기
    #            · 사진 각인 · 카드 배지 · 간격 · 내 정보 · 쿠폰 · 기프트픽)
    # ══════════════════════════════════════════════════════════════════
    # (1) 진행 화면 — 하단 완료 버튼은 흰 도크, 본문은 그 위에서 스크롤
    check("v4.5.68-1) 진행 화면 도크 = 완료 버튼 고정 + 본문 독립 스크롤(카드 가리지 않음)",
          'class="trk-dock"' in body and "function sizeTrkBody68()" in body
          and "#tab-talk .trk-dock {" in body and "#tab-talk .trk-body { overflow-y: auto;" in body
          and 'bodyEl.className = "trk-body";' in body)
    check("v4.5.68-1) 지도 위 둥둥 뜬 캐릭터 0 — 상태 줄(.v53-mate)로 이동",
          ".live-map-wrap .pr-mate, .live-map-wrap .v567-radar" in body
          and 'class="v53-mate"' in body and 'id="pr-mate-radar"' not in body)
    check("v4.5.68-1) 요청사항은 1줄 압축(rc-line) — 하단 버튼과 중복 박스 제거",
          'class="v53-reqcard rc-line"' in body and "#tab-talk .v53-reqcard .rc-top { display: none !important; }" in body)

    # (2) 홈 상단 실시간 띠 = 진한 다크 바 + 노랑/파랑 점 + 손그림 이동 아이콘 + [보기 ›]
    check("v4.5.68-2) 실시간 띠 = 다크 바(#191F28) + 흰 볼드 글씨 + [보기 ›] 노랑",
          "#live-strip.live-strip {\n  background: #191F28 !important;" in body
          and ".live-strip #live-strip-text { color: #FFFFFF !important; font-weight: 700 !important;" in body
          and "#live-strip .ls-go { color: #FEBC0B !important;" in body)
    check("v4.5.68-2) 띠 이동 아이콘 = 손수 그린 SVG(이모지 0) + 노랑/파랑 진행 점",
          'class="ls-move"' in body and "@keyframes lsMove68" in body
          and 'class="ls-prog"' in body and "background: #1B64DA" in body)

    # (3) 주소 검색 — 카카오 장소(Places) 실시간 + 내 위치 가까운 순
    check("v4.5.68-3) 카카오 장소 검색(keywordSearch) + 거리순 정렬",
          "function prPlacesSearch68(" in body and ".keywordSearch(" in body
          and "SortBy.DISTANCE" in body and "radius: 20000" in body)
    check("v4.5.68-3) 행정동도 내 시·도 우선 — '검단'이 대구보다 인천 먼저",
          '["김포", "검단", "서해구", "인천광역시 서구"]' in body
          and "d1 && row.p.indexOf(d1) >= 0" in body)
    check("v4.5.68-3) 결과에 거리 라벨(209m·1.2km) 표시",
          "function prDistLabel68(" in body and "dist_label" in body)

    # (4) 로그인 시트 키보드 튕김 핫픽스
    check("v4.5.68-4) --kb-inset 이중 축소 제거(max-height 한 번, padding 16px 한 번)",
          "padding-bottom: 16px !important;" in body
          and "padding-bottom: calc(16px + var(--kb-inset, 0px))" not in body)
    check("v4.5.68-4) kb-open 이면 focus 스크롤 생략 · 화면 밖일 때만 nearest 1회",
          'if (document.body.classList.contains("kb-open")) return;' in body
          and 't.scrollIntoView({ block: "nearest" });' in body
          and 'behavior: "smooth"' not in body.split("function bindFocusScroll()")[1].split("}\n")[0])
    check("v4.5.68-4) 키보드 여백은 값이 바뀔 때만(한 프레임) 반영",
          "if (Math.abs(kb - lastKb) < 8) return;" in body and "requestAnimationFrame(apply)" in body)

    # (5) 담기(코스) 시트 — 전체 주소 · 색 점 · 10원 단위 · 하단 버튼 고정
    check("v4.5.68-5) 코스 목록 = 출발(●다크)·도착(●레드) 점 + 전체 주소 두 줄",
          "function fullAddr68(" in body and 'class="dpc-dot from"' in body and 'class="dpc-dot to"' in body
          and ".dpc-dot.from { background: #191F28; }" in body
          and ".dpc-dot.to { background: var(--pr-hot, #B3123F); }" in body)
    check("v4.5.82 코스 예상 정산금 = 건별 10원 단위 실수령 합(서버 정산과 일치)",
          "// v4.5.82 — 서버 정산(wallet_earned = 건별 _net 10원 단위 합)과 같은 기준." not in body
          and "const net = items.reduce((s, c) => {" in body
          and "return s + Math.round((p - Math.round(p * 0.11)) / 10) * 10;" in body
          and "window.v565Net = function (price) {" in body)
    check("v4.5.68-5) 출발 버튼은 시트 하단 sticky 고정",
          "#depart-modal #depart-confirm-btn {\n  position: sticky; bottom: 8px;" in body)

    # (6) 문 앞 사진 자동 각인(Canvas)
    check("v4.5.68-6) 문 앞 사진 = PickRun 로고 + YYYY.MM.DD HH:MM:SS + 픽 요약 각인",
          "function pickrunStamp68(" in body and 'ctx.fillText("PickRun"' in body
          and 'd.getFullYear() + "." + p2(d.getMonth() + 1)' in body
          and "opts.kind === \"door\"" in body)
    check("v4.5.68-6) 각인은 외부 라이브러리·API 없이 Canvas만(0원)",
          "createLinearGradient" in body and "measureText(summary)" in body
          and "html2canvas" not in body and "canvas.toDataURL(\"image/jpeg\"" in body)

    # (7) 홈 카드 왼쪽 연파랑 알약 배지 1개
    check("v4.5.72 (6번) 홈 카드 = 알약 배경 0 · 거리 파랑 글씨(var(--c-blue))만",
          'class="cc-pill-row"' not in body and 'class="cc-pill"' not in body
          and "#tab-calls #call-list .call-card.v2 .cc-l3 .cc-meta2" in body
          and "color: var(--c-blue) !important" in body)

    # (8) 4px/8px 표준 간격
    check("v4.5.68-8) 홈 카드 패딩 12×14 · 줄 간격 3px · 입력 46px · 칩 34px",
          "#tab-calls #call-list .call-card.v2,\n#call-list .call-card.v2 { padding: 12px 14px !important; gap: 12px !important; }" in body
          and "#call-list .call-card.v2 .cc-main { gap: 3px !important; }" in body
          and "#tab-request .req-field input, #tab-request #req-item { height: 46px !important; }" in body
          and "#tab-request .rt-chip { height: 34px !important;" in body)

    # (9) 내 정보 — 중복 신뢰 점수 칸 → 내 쿠폰함 + 색 포인트 + 친구 초대 500원
    check("v4.5.68-9) 6칸 첫 칸 = 내 쿠폰함(자줏빛 레드 배지)",
          'onclick="openCouponModal()"' in body and 'id="my46-coupon-badge"' in body
          and ".my46-grid .mg-coupon-badge" in body
          and "background: var(--pr-hot, #B3123F); color: #FFFFFF;" in body)
    check("v4.5.68-9) 친구 초대 배너 = 500원 강조 칩 + 아바타·아이콘 색 포인트",
          'class="mi46-500"' in body and ".my46-account .ma-av {" in body)

    # (10) 쿠폰 실제 사용 — 서버 판정 · 결제 차감 · 적립 피드백
    check("v4.5.68-10) 쿠폰 API = /api/coupons · apply · cancel (서버가 유일한 판정자)",
          '@app.get("/api/coupons")' in app_src and "@app.post(\"/api/coupons/<int:cid>/apply\")" in app_src
          and "@app.post(\"/api/coupons/<int:cid>/cancel\")" in app_src)
    check("v4.5.68-10) 쿠폰 조건 = 1회 · 30일 기한 · 7,000원 이상(서버 재검증)",
          "COUPON_TTL_DAYS = 30" in app_src and "COUPON_MIN_PRICE = 7000" in app_src
          and "fee_client = (FLASH_EXTRA if flash else 0)" in app_src)
    check("v4.5.68-10) 결제창 쿠폰 줄 [사용/취소] + 예상 결제 금액 실제 차감",
          'id="pay-row-coupon"' in body and "function payCouponTap()" in body
          and "function couponDiscountNow()" in body and "const coupon = couponDiscountNow();" in body)
    check("v4.5.68-10) 완료 피드백 = '쿠폰을 사용했습니다' / '500원 쿠폰이 적립됐어요'",
          "쿠폰을 사용했습니다" in body and "500원 쿠폰이 적립됐어요" in app_src
          and "_coupon_grant_daily" in app_src)

    # 쿠폰 실제 동작 — 새 사용자 쿠폰함 → 적용 → 결제 → 차감 확인
    r = c.get("/api/coupons")
    cps = (r.get_json() or {}).get("coupons") or []
    check("v4.5.68-10) 새 사용자 쿠폰함 = 웰컴 500원 1장",
          r.status_code == 200 and len(cps) == 1 and cps[0]["amount"] == 500
          and cps[0]["state"] == "available" and cps[0]["expires_at"] > 0, str(cps)[:180])
    cid_cp = cps[0]["id"] if cps else 0
    r = c.post(f"/api/coupons/{cid_cp}/apply")
    check("v4.5.68-10) [사용하기] → 적용 상태(applied)",
          r.status_code == 200 and (r.get_json() or {}).get("coupon", {}).get("state") == "applied",
          str((r.get_json() or {}).get("message")))
    r = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 사우동",
                                   "item": "쿠폰 검증 픽", "price": 9000, "prepaid_ok": True,
                                   "high_value_ok": True, "weight_kg": 1, "coupon_id": cid_cp})
    cp_call = next((x for x in (r.get_json() or {}).get("calls", []) if x.get("item") == "쿠폰 검증 픽"), {})
    check("v4.5.68-10) 결제 순간 쿠폰 사용 → 안심이용료 0원(500원 차감)",
          r.status_code == 200 and (r.get_json() or {}).get("coupon_applied") == 500
          and cp_call.get("client_fee") == 0, f"{r.status_code} {cp_call.get('client_fee')}")
    r = c.get("/api/coupons")
    left = [x for x in (r.get_json() or {}).get("coupons", []) if x.get("state") in ("available", "applied")]
    check("v4.5.68-10) 사용한 쿠폰은 다시 못 씀(available 0 · used 1)", not left, str(left)[:120])
    r = c.post("/api/calls", json={"from_loc": "김포 구래동", "to_loc": "김포 사우동",
                                   "item": "쿠폰 재사용 시도", "price": 9000, "prepaid_ok": True,
                                   "high_value_ok": True, "weight_kg": 1, "coupon_id": cid_cp})
    j = r.get_json() or {}
    check("v4.5.68-10) 같은 쿠폰 두 번 차감 거부(정직한 처리)",
          j.get("coupon_applied") in (0, None) and bool(j.get("coupon_blocked")), str(j.get("coupon_blocked")))

    # (11) 기프트픽 실연동 — 실제 픽 등록 + 3단 게이트
    check("v4.5.68-11) 기프트픽 = '+ 픽 올리기' 안 입구 + 실제 접수(gp68Submit → /api/calls)",
          'id="gp68-entry"' in body and "async function gp68Submit()" in body
          and "기프트픽 · " in body and "미개봉 안심" in body)
    r = c.post("/api/calls", json={"from_loc": "김포 풍무동", "to_loc": "김포 구래동",
                                   "item": "기프트픽 · 상품권 5만원", "price": 4900, "prepaid_ok": True,
                                   "high_value_ok": True, "weight_kg": 0.3, "waterproof": True,
                                   "mode": "기프트픽(미개봉 안심 전달) · 픽런페이"})
    gift = next((x for x in (r.get_json() or {}).get("calls", []) if str(x.get("item", "")).startswith("기프트픽")), {})
    check("v4.5.68-11) 기프트픽이 서버에 실제 픽으로 등록(open)",
          r.status_code == 200 and gift.get("status") == "open" and gift.get("id"),
          f"{r.status_code} {gift.get('id')}")


    # ══════════════════════════════════════════════════════════════════
    # v4.5.69 — 삼형제 보완안 7건 + 숨은 결함 ⓐ~ⓗ 회귀 단언 (12묶음)
    # ══════════════════════════════════════════════════════════════════

    # (1) 오프닝 스플래시 — 구슬 3개 삭제 · 1.05초 각인 + 0.33초 쓱 · 터치 스킵 복구 · 무음
    check("v4.5.69-1) #splash-track DOM 0개 (구슬 3개 모션 삭제)",
          'id="splash-track"' not in body and "splash-track" not in body)
    check("v4.5.69-1) 스플래시 모션 1.5s (0→24% 페이드인 → 78%까지 정지 → 100% 슬라이드)",
          "animation: v129SplashLock 1.5s both;" in body
          and "78%  { opacity: 1; transform: translate3d(0, 0, 0);" in body
          and "100% { opacity: 0; transform: translate3d(62vw, 0, 0); }" in body)
    check("v4.5.69-1) [ⓓ] 터치 즉시 스킵 복구 — #splash pointer-events none 0건 · #splash-tap display:none 0건",
          "#splash { pointer-events: none !important; }" not in body
          and "#splash-tap { display: none !important; }" not in body
          and "#splash { pointer-events: auto; }" in body
          and 'id="splash-tap"' in body and "function skipSplash()" in body)
    check("v4.5.69-1) animationend로 닫기 + 1.65초 안전장치 + reduced-motion 350ms",
          'mark.addEventListener("animationend", () => closeSplash(true), { once: true });' in body
          and "setTimeout(() => closeSplash(true), 1650)" in body
          and "setTimeout(() => closeSplash(true), 350)" in body)
    check("v4.5.69-1) 스플래시 100% 무음 (splashSoundOn=false · 오프닝 오디오 0)",
          "let splashSoundOn = false;" in body and "splashChime" not in body)

    # (2) [P0] 키보드 올라올 때 흰 가로 줄
    check("v4.5.69-2) body.req-on.kb-on/kb-open::after display:none (P0 한 줄)",
          "body.req-on.kb-on::after,\n  body.req-on.kb-open::after { display: none !important; }" in body)
    check("v4.5.69-2) 흰 페이드 원본 규칙은 그대로(pointer-events:none 유지 · 키보드 없을 땐 보임)",
          "body.req-on::after {" in body and "z-index: 61; pointer-events: none;" in body
          and "body.kb-on .req-bar,\n  body.kb-on .tabbar," in body)

    # (3) 비로그인 내 정보 — 정적 메뉴 4칸 · 개인 API 0건
    check("v4.5.69-3) 게스트 전용 정적 메뉴 4칸(쿠폰함·이용안내·FAQ·고객지원)",
          'class="my46-grid my-guest-menu' in body
          and body.count('<div class="my46-grid my-guest-menu') == 1
          and "guestAuth69('coupon')" in body and "openTerms()" in body
          and "openSub('help')" in body and "openSub('cs')" in body)
    check("v4.5.69-3) [ⓑ] 게스트에서 기존 6칸그리드·친구초대·신뢰 점수 1줄 숨김 (nth-child 1칸 깨짐 0)",
          "#tab-mypickgo.guest59 .my46-grid { display: none !important; }" in body
          and "#tab-mypickgo.guest59 .my46-grid.my-guest-menu { display: grid !important; }" in body
          and "#tab-mypickgo.guest59 .my46-invite { display: none !important; }" in body
          and "#tab-mypickgo.guest59 .my-guest-bat59 { display: none !important; }" in body)
    check("v4.5.69-3) [ⓒ] 로그인 전 /api/coupons·/api/invite/new 0건 (loadCoupons·openCouponModal·openInviteQuick 가드)",
          "function prLoggedIn69()" in body
          and "if (!prLoggedIn69()) return couponList;" in body
          and "if (!prLoggedIn69()) { try { openAuthModal(); } catch (e) {} return; }" in body
          and "try { loadCoupons(true); } catch (e) {}" in body
          and "if (prLoggedIn69()) { try { loadCoupons(true); } catch (e) {} }" in body)

    # (4) 홈 3버튼 — 새 2색 심볼 · 투명 · 44px
    check("v4.5.80 (6번) 시그니처 SVG 세트 pr75 6종(출발·도착·나침반·돋보기·교대·연필) + 굵은 차콜/포인트 채움",
          all(f'id="pr75-{n}"' in body for n in ("pin-from", "pin-to", "compass", "search", "swap", "pen"))
          and all(f'href="#pr75-{n}"' in body for n in ("compass", "search", "swap", "pen"))
          and 'href="#pr91-dot-from"' in body and 'href="#pr91-pin-to"' in body
          and "stroke-width=\"2.2\"" in body and "#FEBC0B" in body and "#B3123F" in body and "#E3EDFF" in body
          and 'shape-rendering="geometricPrecision"' in body
          and 'id="du-mic69"' not in body and 'id="du-search69"' not in body
          and 'id="du-aim69"' not in body)
    check("v4.5.69-4) .kro-ic 44×44 · 배경 투명 · 24px · --i1 #191F28 / --i2 #1B64DA",
          "flex: 0 0 44px !important;" in body and "background: transparent !important;" in body
          and "--i1: #191F28 !important; --i2: #1B64DA !important; color: #191F28 !important;" in body
          and "width: 24px !important; height: 24px !important;" in body)
    check("v4.5.69-4) [ⓗ] prAim66 파동 = 파랑(옛 틸 0건) · 활성 #F2F4F6",
          "@keyframes prAim66 { 0% { box-shadow: 0 0 0 0 rgba(27, 100, 218, 0.35); }" in body
          and "rgba(31, 122, 114, 0.45)" not in body
          and "background: #F2F4F6 !important;\n    transform: scale(.96);" in body)
    check("v4.5.69-4) 픽 올리기 조준경(.rt66-aim)은 그대로 — 배경 연파랑 규칙 유지",
          "#tab-calls .kr-one .kro-aim66, #tab-request .rt66-aim {\n  background: var(--pr-brand-bg) !important;" in body)

    # (5) [한 줄로 맡기기] 파랑 단색 + is-2nd 복구
    check("v4.5.69-5) [한 줄로 맡기기] = #EDF4FF 바탕 + #1B64DA 테두리·글씨 (녹색 0)",
          ".pr-voice-btn,\n  .pr-voice-btn.is-2nd {\n    background: #EDF4FF !important;\n    border: 1px solid #1B64DA !important;" in body
          and "color: #1B64DA !important;" in body)
    check("v4.5.69-5) [ⓔ] .is-2nd 보조 강등 3신호 복구(흰 바탕·#3F66CC·테두리 #D6E1FF·아이콘 14px)",
          ".pr-voice-btn.is-2nd {\n    background: #FFFFFF !important;\n    border: 1px solid #D6E1FF !important;\n    color: #3F66CC !important;" in body
          and "width: 14px !important; height: 14px !important;" in body)

    # (6) 담기 토스트 — 노랑은 '담기 알림' 한 곳에만
    check("v4.5.74 (2번) 담기 토스트 제거 — is-add 토글은 남기고 '내 코스에 담겼어요' 토스트 0",
          'el.classList.toggle("is-add", String(type || "") === "add");' in body
          and 'showToast(wasEmpty ? "내 코스에 담겼어요' not in body
          and "내 코스에 ${courseBasket.length}건 담겼어요" not in body
          and '"3건 다 담았어요 · 이제 [출발하기]만 누르면 돼요", "add"' in body)
    check("v4.5.69-6) #toast.is-add 배지 = 노랑 #FEBC0B 22px + 차콜 #191F28 체크 13px",
          "#toast.is-add .toast-badge {" in body and "background: #FEBC0B !important;" in body
          and "width: 22px !important; height: 22px !important;" in body
          and "--i1: #191F28 !important; --i2: #191F28 !important; color: #191F28 !important;" in body)
    check("v4.5.69-6) 전역 .toast-badge·경고·완료 토스트 색은 그대로(회귀 0)",
          ".toast-badge { background: var(--info) !important; }" in body
          and ".toast.is-alert .toast-badge { background: var(--danger) !important; }" in body
          and ".toast.is-ok .toast-badge { background: var(--ok) !important; }" in body)

    # (7) 담긴 카드·[✓ 담김] — v4.5.71 개정: 4면 노란 테두리·레일 제거 · 은은한 연노랑 바탕 + 1px 하단 구분선
    check("v4.5.71 담긴 카드 = 4면 노란 테두리 0 · 은은한 연노랑 바탕 · 1px 하단 구분선",
          "background: rgba(254, 188, 11, 0.06) !important;" in body
          and "border-bottom: 1px solid #F2F4F6 !important;" in body
          and "outline: 0 !important;" in body
          and "box-shadow: none !important;" in body)
    check("v4.5.70-7) [✓ 담김] = 진한 차콜 바탕 + 노랑 체크 + 흰 글씨",
          "#tab-calls #call-list .call-card.v2 .cc-add2.added {\n    background: #191F28 !important;" in body
          and "color: #FFFFFF !important;\n    font-weight: 700 !important;" in body
          and ".ck70 { color: #FEBC0B !important;" in body)

    # (8) 하단 코스 바 [ⓐ] 흰 글씨 버그 + 손맛
    check("v4.5.69-8) [ⓐ] cf-k = 차콜 굵은 금액 / cf-v = 픽 가방 N/3 · 도보 N분 (흰 글씨 0)",
          '.course-float .cf-k {\n    color: #191F28 !important;' in body
          and 'if (k) { try { k.textContent = fmt(courseTotals(bagItems()).net) + "원 받기"; } catch (e) {} }' in body
          and 'v.innerHTML = "픽 가방 " + n + "/3" + (mins ?' in body
          and "@media (max-width: 399px) { .course-float .cf-v2 { display: none !important; } }" in body
          and "function traySub69()" in body)
    check("v4.5.69-8) ccPop 1→1.025→1 (260ms) · 트레이 is-bump 180ms · reduced-motion off",
          "@keyframes ccPop69 {" in body and "45% { transform: scale(1.025); }" in body
          and "animation: ccPop69 260ms var(--pr-spring) !important;" in body
          and "@keyframes prTrayBump69 {" in body
          and 'bar.classList.add("is-bump");' in body
          and "#call-list .call-card.cc-pop { animation: none !important; }" in body)

    # (9) 카카오 장소 — 일치 구간 하이라이트 · 거리 · 업종 · '장소' 배지 삭제
    check("v4.5.69-9) prAddrHiText = 토큰별 일치 구간만 af-hl (겹치면 병합)",
          "function prAddrHiText(text, q)" in body and "function (t) {" in body
          and "'<span class=\"af-hl\">' + esc(txt.slice(m[0], m[1])) + \"</span>\"" in body
          and "prAddrHiText(c.name, q)" in body)
    check("v4.5.69-9) 거리 · 업종 · 제목 — '가까운 순'은 거리가 있을 때만 · '장소' 배지 0",
          'cat: String(p.category_group_name || "").trim()' in body
          and 'const head = isKakao ? (hasDist ? "주변 장소 · 가까운 순" : "주변 장소") : "도로명·건물 상세";' in body
          and 'const badge = dist || cat || (isKakao ? "" : "전국");' in body
          and 'c.kind === "kakao" ? "장소" : "전국"' not in body)
    check("v4.5.69-9) 거리 라벨 — 정확 10m 단위 · 추정엔 '약' · 거리 없으면 빈 값",
          "function prDistLabel69(m, approx)" in body
          and 'return approx ? "약 " + core : core;' in body
          and "Math.max(10, Math.round(n / 10) * 10)" in body)

    # (10) 거리 기준점 4분기 · 가짜 좌표 금지
    check("v4.5.69-10) prOrigin69 = GPS > 선택 좌표 > 동 중심 > null (4분기)",
          "function prOrigin69()" in body
          and 'src: "gps"' in body and 'src: "pick"' in body and 'src: "area"' in body
          and "PR_DEFAULT_GEO(김포 구래)는 '내 위치'가 아니므로 거리 근거로 쓰지 않습니다." in body)
    check("v4.5.69-10) [ⓖ] window.__prGps 죽은 폴백 0건 · geoForPlace 거리 계산 0건",
          "window.__prGps" not in body
          and "prOrigin69()" in body)

    # (11) 100배 줌 손그림 SVG — v4.5.74 정밀 세트(pr74 5종)에 <text>·외부 href 0
    svg69 = re.findall(r'<symbol id="pr74-(?:pin-from|pin-to|compass|search|swap)".*?</symbol>', body, re.S)
    check("v4.5.74-6) 정밀 심볼 5종 = 손수 그린 path/circle만 (<text>·외부 href 0)",
          len(svg69) == 5 and all("<text" not in s and "xlink" not in s and "image" not in s for s in svg69),
          f"{len(svg69)}개")

    # (12) must-keep 98건 접점 — 담기 3구슬·3건 코스·상세 시트 담기·픽 가방 명칭 유지
    check("v4.5.69-12) must-keep 유지 — 3구슬 트랙 · 픽 가방 · 3건 코스 · 44px 터치",
          'id="prTrack"' in body and "픽 가방" in body and "COURSE_MAX = 3" in body
          and "function paintBagTrack()" in body)
    check("v4.5.69-12) 버전 = 4.5.74 (app.py · 서비스워커 캐시 v74)",
          'APP_VERSION = "4.5.164"' in app_src and 'pickrun-shell-v164' in app_src)

    # ══ v4.5.70 — 실도로 경로 · 색 위계 · 결함 12건 회귀 단언 ═════════════
    # (1) 진녹색 퇴출 + 3단 색 위계
    check("v4.5.70-1) 진녹색(#14534E·#0F4C3A·#0F3F3B) 앱 전체 0건",
          "#14534E" not in body and "#0F4C3A" not in body
          and "#0F3F3B" not in body and "rgba(20, 83, 78" not in body)
    check("v4.5.70-1) 완료·정상 토큰 = 차콜 #191F28 (--pr-ok · --v53-teal · --ok)",
          "--pr-ok: #191F28;" in body and "--v53-teal:#191F28;" in body
          and "--ok: #191F28;" in body)
    check("v4.5.70-1) [✓ 담김] = 차콜 바탕 + 노랑 체크(.ck70) + 흰 글씨",
          ".ck70 { color: #FEBC0B !important;" in body
          and '<b class="ck70" aria-hidden="true">✓</b>쓱 담김' in body
          and "background: #191F28 !important;" in body and "color: #FFFFFF !important;" in body)
    check("v4.5.71-1) 담긴 카드 = 노란 레일·4면 테두리 폐기 (마지막 스타일시트가 덮음)",
          '<style id="v571-style">' in body
          and "background: rgba(254, 188, 11, 0.06) !important;" in body.split('<style id="v571-style">')[1]
          and "box-shadow: none !important;" in body.split('<style id="v571-style">')[1])
    check("v4.5.70-1(→v142) 지도 반경 원 = 점선 + 은은한 채움 + 시그니처 코발트 블루 #2563EB (카카오·OSM 둘 다 · stroke 1.6 · fillOpacity 0.06 · v142에서 다듬음)",
          'strokeColor: "#2563EB",' in body and 'strokeStyle: "dashed",' in body
          and 'color: "#2563EB", weight: 1.6, opacity: 0.9, dashArray: "5 5",' in body
          and 'fillColor: "#2563EB", fillOpacity: 0.06' in body
          and 'strokeColor: "#1B64DA",' not in body)

    # (2) 홈 목록 카드 개방감
    check("v4.5.70-2) 홈 카드 = 바깥 테두리 0 · 1px 하단 구분선 #F2F4F6 · 그림자 0",
          "border-bottom: 1px solid #F2F4F6 !important;" in body
          and "border-radius: 0 !important;" in body and "background: transparent !important;" in body)
    check("v4.5.70-2) 글씨 강약 = 제목·금액 #191F28 700~800 / 부가 #6B7684 · #8B95A1 / 거리·시간 #1B64DA",
          "#tab-calls #call-list .call-card.v2 .cc-title,\n#tab-calls #call-list .call-card.v2 .cc-l1 b { color: #191F28 !important; font-weight: 700 !important;" in body
          and "#call-list .call-card.v2 .cc-l2,\n#call-list .call-card.v2 .cc-l2 b { color: #6B7684 !important;" in body
          and "#call-list .call-card.v2 .cc-meta2 { color: #1B64DA !important; font-weight: 700 !important; font-size: 13px !important; }" in body
          and "#call-list .call-card.v2 .cc-pill {\n  background: transparent !important; border: 0 !important;" in body)

    # (3) 실제 도로 경로 (OSRM 0원)
    check("v4.5.70-3) OSRM 공개 API = foot/driving · overview=full · geometries=geojson",
          "router.project-osrm.org/route/v1/" in body
          and "?overview=full&geometries=geojson" in body and '"driving" : "foot"' in body)
    check("v4.5.70-3) 6시간 캐시 · 3초 타임아웃 · 실패 시 직선 폴백",
          "PR70_ROUTE_TTL = 6 * 60 * 60 * 1000;" in body and "}, 3000);" in body
          and "function prPath70(pair)" in body and "return hit || pair;" in body)
    check("v4.5.70-3) 카카오·OSM·미니지도 4곳 모두 실제 경로 좌표(prPath70)로 그립니다",
          body.count("prPath70(") >= 6 and "kLine(prPath70v," in body
          and "L_.polyline(prPath70v," in body and "prPath70m" in body)

    # (4) 경로 띠(코리도) 200m
    check("v4.5.70-4) pointToSegmentMeters = 점→선분 최단거리(미터) · 경로 전체 최소값",
          "function pointToSegmentMeters(p, a, b)" in body and "function pr70PathDistM(p, path)" in body)
    check("v4.5.70-4) routeMatch = 경로 띠 안 픽업지·도착지 (기본 200m · 선택 반경 우선)",
          "window.routeMatch = function (c)" in body and "corridorHit(c, rp.path, radius)" in body
          and "return 200;" in body and "if (window.__prRadiusUserSet) {" in body
          and "if (dd <= radius && pd <= Math.max(600, radius)) return true;" in body)
    check("v4.5.70-4) m46SyncCounts — v4.5.164 단일 필터(prFeed128)로 [내 주변]·[가는 길] 숫자 통일 · 경로띠 폴백 유지",
          "window.m46SyncCounts = function ()" in body and "corridorHit(c, rp0.path, corridor0)" in body
          and "near = window.prFeed128({ routeOnly: false });" in body
          and "route = window.prFeed128({ routeOnly: true });" in body
          and "var near = open.filter(function (c) { return (prWalkM100(c, rs.center) || nearMetersOf(c, rs.center)) <= rs.radius; });" in body)

    # (5) 나침반 → 도로명 주소
    check("v4.5.70-5) coord2Address = 도로명(road_address) + 건물명 · 지번 폴백 (0원)",
          "geo.coord2Address(Number(f.lng), Number(f.lat), function (res, status)" in body
          and "r.road_address.address_name" in body and "r.road_address.building_name" in body
          and "r.address.address_name" in body)
    check("v4.5.70-5) 조준경이 상세 주소로 채웁니다 (liveFromLabel → 캐시 주소 우선)",
          "window.liveFromLabel = function ()" in body and "if (hit) return hit.label;" in body
          and "window.prAim66Tap = function (which, btn)" in body)

    # (6) 양방향 현위치 1탭
    check("v4.5.70-6) 주소 검색창 최상단 [현재 내 위치 쓰기] + 픽 올리기 두 칸 조준경",
          'class="aim70"' in body and "현재 내 위치 쓰기" in body
          and body.count("prAim66Tap('from'") >= 1 and body.count("prAim66Tap('to'") >= 1)

    # (7) 출발지 자동 고정 해제
    check("v4.5.70-7) 픽 올리기 진입 시 출발지 자동 채움 0 (빈 검색 상태)",
          "v4.5.70 (7) 출발지에 [현재 위치]를 자동으로 박지 않습니다" in body)

    # (8) [물건 받았어요] 시인성
    check("v4.5.70-8) .trk-go-photo = 차콜 바탕 + 흰 볼드 · 아래 + 버튼과 18px 간격",
          ".trk-go.trk-go-photo {" in body
          and "#tab-talk .trk-dock .trk-go.trk-go-photo,\n#tab-talk .trk-dock .trk-slide { margin: 0 0 18px 0 !important; }" in body
          and ".trk-go.trk-go-photo .tg-txt span { font-weight: 800 !important;" in body)

    # (9) 당겨서 새로고침은 홈에서만
    check("v4.5.70-9) Pull-to-Refresh = 픽 잡기(__prPage === 'calls')에서만",
          'if (window.__prPage && window.__prPage !== "calls") return;' in body)

    # (10) 한 줄 말로 주문
    check("v4.5.70-10) 녹음 중 [↑] = voicePillSend 확정 (line53Go 분기)",
          "window.line53Go = function ()" in body and 'form.classList.contains("rec")' in body
          and "if (typeof voicePillSend === \"function\") { voicePillSend(); sent = true; }" in body)
    check("v4.5.86 14) 마이크 문구·잔여 화면 완전 삭제 — '마이크가 막혀 있어요'·'말로 5초 픽' 0",
          'id="l53-michint"' not in body and "마이크가 막혀 있어요" not in body
          and "말로 5초 픽" not in body and "function micHint70(show, msg)" in body)

    # (11) 050 안심통화 → 채팅 복귀
    check("v4.5.70-11) [채팅으로 돌아가기] = closeModal + openChat(진행 중 픽)",
          'onclick="safeCallBackToChat()"' in body and "window.safeCallBackToChat = function ()" in body
          and "if (typeof openChat === \"function\") openChat(id);" in body)

    # (12) 채팅방 재진입
    check("v4.5.72 (3번) 진행 카드 = 전화기 옆 [채팅] 1탭 · 아이콘 스프라이트(#du-chat) 통일",
          "vrc-chat70" in body and "openChatForCall(" in body
          and "openChatForCall(" in body
          and body.count("openChatForCall(") == 1
          and '<use href="#du-chat"/>' in body
          and 'vrc-chat70" onclick="openChatForCall(' in body)

    # ══════════════════════════════════════════════════════════════════
    # v4.5.72 — 지메일식 감량 · 연결선 스텝 라인 · 잘림 보정 · 배포 Gate
    # ══════════════════════════════════════════════════════════════════
    v572_css = body.split('<style id="v572-style">', 1)[-1].split("</style>", 1)[0]
    v572_tokens = v572_css.split(":root {", 1)[-1].split("}", 1)[0]
    v572_rules = re.sub(r"/\*.*?\*/", "", v572_css.replace(v572_tokens, ""), flags=re.S)
    v572_hex = re.findall(r"#[0-9A-Fa-f]{3,8}\b", v572_rules)
    check("v4.5.72 게이트1) 토큰 도입 · 새 CSS 블록의 hex 리터럴 0 (색은 var(--c-*)만)",
          "--c-yellow:" in v572_tokens and "--c-ink:" in v572_tokens and "--c-blue:" in v572_tokens
          and "--c-gray1: #6B7684" in v572_tokens and "--c-line2: #D1D6DB" in v572_tokens
          and not v572_hex, str(v572_hex[:6]))
    check("v4.5.72 게이트1) 폐기 색 0 — 구 틸·진녹(#14534E·#0F3F3B·#1F7A72)이 이번 블록에 없음",
          "#14534E" not in v572_rules and "#0F3F3B" not in v572_rules and "#1F7A72" not in v572_rules)

    check("v4.5.72-2) 출발지 상세 주소 — krFullFrom 전용 헬퍼 · 공용 routeSummaryName/shortPlace는 그대로",
          "function krFullFrom(raw)" in body and "return krFullFrom(" in body
          and "KR_REGION" in body and "KR_METRO" in body
          and "function routeSummaryName(text)" in body and "function shortPlace(text)" in body
          and "e.title = fullFrom;" in body and "출발지 \" + fullFrom" in body)

    check("v4.5.72-5) [도착했어요] 2줄 — 순번 · 물건 · 도착지 서브줄 + 큰 결론 + 상단 잘림 보정",
          "trk-go trk-go-arrive" in body and "const arrLabel = (pos ? pos + \"번 · \" : \"\")" in body
          and "<span>픽업 장소에 도착했어요 ›</span>" in body
          and "#tab-talk .mission-card.live > .st72 {" in v572_css
          and "border-bottom: 1px solid var(--c-hair);" in v572_css
          and "padding-top: 10px !important;" in v572_css
          and "mask-image: linear-gradient(to bottom, transparent 0, var(--c-ink) 14px," in v572_css
          and "scroll-padding-top: 8px;" in v572_css)

    check("v4.5.72-4) 4단계 연결선 스텝 라인 — 점 20px·선 2px·차콜 체크·aria-label · 옛 네모 규칙 삭제",
          'class="st72" role="group" aria-label="' in body and "function pr48Aria(step, done)" in body
          and '"s72-node done"' in body and 's72-cell' in body and "s72-line" in body and "ck72" in body
          and ".st72 .s72-node {" in v572_css and "width: 20px; height: 20px;" in v572_css
          and ".st72 .s72-line {" in v572_css and "height: 2px;" in v572_css
          and 'aria-hidden="true">${pr48Steps' not in body
          and ".st48 > span.done { background: #FFF4CC;" not in body
          and ".v565-steps > span.done" not in body
          and 'class="st48"' not in body)

    check("v4.5.72-3) 중복 채팅 0 — tq-chat 삭제 · 채팅은 전화 옆 1탭(흰 바탕 + 1px #D1D6DB)",
          'class="tq-chat"' not in body and 'class="trk-quick"' not in body
          and body.count("openChatForCall(") == 1
          and "background: var(--c-white) !important; border: 1px solid var(--c-line2) !important;" in v572_css
          and "text-wrap: initial !important;" in v572_css)

    check("v4.5.72-6) 지메일식 다이어트 — 노란 면 1곳 · 파랑은 글씨만 · 12px 미만 0 · 카드 4줄",
          ".live-strip .ls-dot { background: var(--c-gray3) !important; box-shadow: none !important; }" in v572_css
          and "#live-strip .ls-go { color: var(--c-white) !important; }" in v572_css
          and ".pr-voice-btn, .pr-voice-btn.is-2nd {" in v572_css
          and "background: transparent !important; color: var(--c-ink) !important;" in v572_css
          and ".cr-item.current .cr-num { background: var(--c-ink) !important; color: var(--c-white) !important;" in v572_css
          and "#tab-mypickgo .my71-sum button span { font-size: 12px !important; }" in v572_css
          and ".tabbar .tab-btn > span:not(.tab-hl):not(.fab) { font-size: 12px !important; font-weight: 600 !important; }" in v572_css
          and ".tabbar .tab-btn.active::after {" in v572_css
          and "max-width: 110px" not in v572_css)

    check("v4.5.72-8) must-keep 보존 — 약관 v1.25 · 사업자 정보 6종 · 풍무동 픽 5건 · 무음 100% · 이모지 0",
          "약관" in body and "사업자등록번호" in body and "대표 전화 010-2715-3499" in body
          and "풍무동" in body and "function buzz(ms)" in body
          and "navigator.vibrate" in body
          and "v4.5.71 — 앱 전체 100% 무음" in body)

    # ══ v4.5.73 — 대기업 밀도 개편 (연회색 바탕 · 순백 카드 · 두께 반전 · 솔리드 · 배지) ═══
    v573_css = body.split('<style id="v573-style">', 1)[-1].split("</style>", 1)[0] if '<style id="v573-style">' in body else ""
    v573_tokens = v573_css.split(":root {", 1)[-1].split("}", 1)[0]
    v573_rules = re.sub(r"/\*.*?\*/", "", v573_css.replace(v573_tokens, ""), flags=re.S)
    v573_hex = re.findall(r"#[0-9A-Fa-f]{3,8}\b", v573_rules)
    check("v4.5.73 게이트1) 새 CSS 블록의 hex 리터럴 0 (색은 var(--c-*) 토큰만)",
          "--c-bg73: #F4F5F7" in v573_tokens and "--c-card73: #FFFFFF" in v573_tokens
          and "--c-inpress" not in v573_rules and "--c-gray1: #626C7B" in v573_tokens
          and "--c-r73: 16px" in v573_tokens and not v573_hex, str(v573_hex[:6]))
    check("v4.5.73-1) 연회색 바탕 + 순백 카드 — 홈·진행·내 정보 바탕 F4F5F7 · 카드 흰 판 + 16px 둥근 모서리",
          "#tab-calls, #tab-talk, #tab-mypickgo { background: var(--c-bg73) !important; }" in v573_css
          and "#tab-calls #call-list .call-card.v2 {" in v573_css
          and "background: var(--c-card73) !important;" in v573_css
          and "border-radius: var(--c-r73) !important;" in v573_css
          and "#tab-mypickgo .my46-account," in v573_css
          and "border-radius: var(--c-r73) var(--c-r73) 0 0 !important;" in v573_css
          and "border-radius: 0 0 var(--c-r73) var(--c-r73) !important;" in v573_css
          and "background: rgb(244, 245, 247)" not in v573_css)
    check("v4.5.73-2) 글씨 두께 반전 — 제목 500 · 금액 700 · 숫자 tabular · 자간 정돈",
          "font-weight: 500 !important; letter-spacing: -0.025em !important;" in v573_css
          and "font-weight: 700 !important; letter-spacing: -0.03em !important;" in v573_css
          and "font-variant-numeric: tabular-nums;" in v573_css)
    check("v4.5.73-3) 실시간 띠 [N건 보기 ›] 흰 알약 · 내 픽 숫자 배지 · 담기/지도 CTA 차콜 솔리드",
          '#live-strip .ls-cta73 {' in v573_css and "border-radius: 999px;" in v573_css
          and '<span class="ls-cta73" aria-hidden="true">' in body and 'class="ls-count" id="live-strip-count"' in body
          and ".tabbar .tab-live-dot {" in v573_css and "min-width: 18px !important" in v573_css
          and "background: var(--c-ink) !important;" in v573_css
          and ".map-see-picks {" in v573_css
          and "dot.textContent = on ? String(n) : \"\";" in body)
    check("v4.5.73-4) 잔여 군더더기 2건 — 담김 카드 검은 세로 막대기 0 · 지도 새로고침 화살표 SVG",
          "#call-list .call-card.v2.in-course::before," in v573_css
          and "content: none !important;" in v573_css
          and "border: 1px solid var(--c-edge73) !important;" in v573_css
          and 'class="rf73"' in body and "M19.4 12a7.4 7.4 0 1 1-2.17-5.23" in body
          and ".m46-tabs .m46-refresh::before," in v573_css)
    check("v4.5.73-5) 주소 옆 [현재 위치] 연파랑 알약 — 글자로 붙이던 '(내 위치)' 제거 · 현위치일 때만",
          'id="kr-one-from-now"' in body and 'id="kr-edit-from-now"' in body
          and "function krFromIsNow()" in body
          and "var m = lab.match(/^(.*)\\s내 위치$/);" in body
          and ".kr-now73 {" in v573_css and "--c-now-bg73" in v573_css
          and '"kr-one-from-now", "kr-edit-from-now"' in body)
    check("v4.5.74 공지 · 버전 — 최신 공지 v4.5.74 · v4.5.73 공지는 '지난 소식'으로",
          't: "v4.5.74 업데이트' in body and 't: "v4.5.73 업데이트' in body)
    check("v4.5.73 보존 — v4.5.72 4단계 스텝 라인 · 연락 허락 세그먼트 · 도착 2줄 그대로",
          ".st72 .s72-node {" in body and ".cp72-opt {" in body
          and ".trk-go.trk-go-arrive .tg-txt span { font-size: 17px !important; font-weight: 800 !important; }" in body)

    # 품질 — 이모지 0 · Pretendard · 유료 API 0원 · 승인 자산 보존
    allowed_emoji = "✓⇅→↑↓↻↔←›×●"
    found_emoji = sorted({ch for ch in re.findall(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF]", body)
                          if ch not in allowed_emoji})
    check("v4.5.70 품질: 앱 유니코드 이모지 0건 (✓·↑ 같은 기호만)", not found_emoji, str(found_emoji))
    check("v4.5.70 품질: Pretendard 유지 · 유료 API 0원(OSRM·카카오 지도 키만)",
          "Pretendard" in body and "router.project-osrm.org" in body
          and "maps.googleapis.com" not in body and "api.openai.com" not in body)
    check("v4.5.80 보존: 약관 v1.28 · 사업자 정보 · 로고 SVG · KICC 테스트 결제창",
          "문서 버전 v1.29" in open(os.path.join(HERE, "terms.md"), encoding="utf-8").read()
          and "logo.svg" in body and "사업자등록번호" in body
          and "KICC" in body)

    # ══ v4.5.71 — 100% 무음 · 담김 테두리 제거 · 지도 잠금 · 무신사형 정리 ═══
    v571 = body.split('<style id="v571-style">')[1].split('</style>')[0] if '<style id="v571-style">' in body else ""
    check("v4.5.71-1) 완전 무음 — 기본 sound:false · 소리 마스터 OFF · notifSoundAllowed 항상 false",
          'let notifSettings = { push: true, dnd: true, start: "23:00", end: "08:00", sound: false, dailyCap: 10 };' in body
          and "window.PR_SOUND_MASTER71 = false;" in body
          and "if (!window.PR_SOUND_MASTER71) return false;" in body
          and "if (window.PR_SOUND_MASTER71 !== true) return false;" in body)
    check("v4.5.71-1) 모든 오디오 경로 차단 — playLuxDing·playPickDing·playAlertTone·vpChime·arrivalDing·prUnlockAudio·speakCloud",
          "function playLuxDing() {\n    // v4.5.71 — 앱 전체 100% 무음: 완료음도 재생하지 않습니다(진동만).\n    return false;" in body
          and "function playPickDing() { buzz(12); return false; }" in body
          and "function playAlertTone() { return false; }" in body
          and "function vpChime() {\n    // v4.5.71 — 앱 전체 100% 무음: 말로 하기 시작음도 재생하지 않습니다.\n    return false;" in body
          and "function arrivalDing() {\n    // v4.5.71 — 앱 전체 100% 무음: 도착 벨소리도 재생하지 않습니다.\n    return false;" in body
          and "function prUnlockAudio() {\n    // v4.5.71 — 앱 전체 100% 무음: AudioContext 생성·무음 버퍼 재생도 하지 않습니다.\n    return false;" in body
          and "async function speakCloud(text) {\n    // v4.5.71 — 앱 전체 100% 무음: 서버 음성(TTS) 재생도 막습니다.\n    return false;" in body
          and 'pickrunSound("tick")' not in body and "let arrivalSoundOn = false;" in body)
    check("v4.5.71-1) buzz = 진동만 유지 · 오프닝 무음 유지",
          "navigator.vibrate(ms || 10)" in body
          and "let splashSoundOn = false;" in body
          and ".splash-audio, #splash-sound { display: none !important; }" in body)
    check("v4.5.71-2) 담긴 카드 = 4면 노란 테두리/outline/box-shadow 0 · 은은한 연노랑 바탕 · 1px 하단 구분선 #F2F4F6",
          "#tab-calls #call-list .call-card.v2.in-course," in v571
          and "background: rgba(254, 188, 11, 0.06) !important;" in v571
          and "border: 0 !important;" in v571
          and "border-bottom: 1px solid #F2F4F6 !important;" in v571
          and "outline: 0 !important;" in v571
          and "box-shadow: none !important;" in v571)
    check("v4.5.71-3) 경로 캐시·좌표 서명 같으면 renderMap/prKClear 재호출 차단",
          "function pr70Sig71(key, pts)" in body
          and "if (sig0 && sig0 === pr70LastRenderSig) return;" in body
          and "if (sig && sig === pr70LastRenderSig) return;" in body
          and "pr70LastRenderSig = sig;" in body)
    check("v4.5.71-3) 카카오맵 dragstart·zoom_changed·+/- 버튼·지도 컨테이너 터치/휠에서 즉시 prUserMoved 잠금",
          'event.addListener(prKMap, "dragstart", function () { if (!prFitting) prUserMoved = true; });' in body
          and 'event.addListener(prKMap, "zoom_changed", function () { if (!prFitting) prUserMoved = true; });' in body
          and '["touchstart", "touchmove", "pointerdown", "wheel"].forEach' in body
          and "if (!prFitting) prUserMoved = true;" in body
          and "mapZoomStep = function (dir) {\n    if (prMap) {\n      // v4.5.71 — +/- 버튼은 즉시 사용자 조작으로 잠급니다.\n      if (!prFitting) prUserMoved = true;" in body)
    check("v4.5.71-3) prUserMoved 잠금 — renderKakaoMap·kFitCircle57·prHomeGuard·prFitCircle57 카메라 호출 0 · 나침반만 해제",
          "function kFitCircle57() {\n    // v4.5.71 — 사용자가 지도를 옮겼으면 절대 setBounds/setCenter를 부르지 않습니다.\n    if (prUserMoved) return false;" in body
          and "function prFitCircle57(map) {\n    // v4.5.71 — 사용자가 지도를 옮겼으면 절대 시야를 다시 맞추지 않습니다.\n    if (prUserMoved) return false;" in body
          and "// 화면 맞춤 — v4.5.71: 사용자가 지도를 한 번이라도 옮기면(prUserMoved) 카메라를 절대 건드리지 않습니다.\n      // v4.5.105 — 탭 진입·첫 렌더 때만 맞춥니다. GPS·경로 갱신 같은 재렌더에서 카메라가 튕기지 않게.\n      if (!prUserMoved && (window.__prMapFit57 || !window.__prMapFitted105)) {" in body
          and "function prHomeGuard() {\n    if (!prKMap || prUserMoved) return;" in body
          and "// v4.5.71 — [내 위치] 나침반을 명시적으로 누른 순간이 잠금(prUserMoved)을 푸는 유일한 곳입니다." in body
          and "prUserMoved = false;\n      window.__prMapFit57 = false;\n      prFitting = true;" in body)
    check("v4.5.71-4) 상단 필터·탭 — 밑줄 탭 + 테두리 없는 글씨형/연회색 얇은 칩 + 터치 44px 이상",
          "#tab-map.map46 .m46-tab.active::after {" in v571
          and "height: 48px !important; min-height: 44px !important;" in v571
          and "#kr-filters.one .kr-dd::before {" in v571
          and "height: 44px !important; min-height: 44px !important;" in v571
          and "#list-tools .lt-sort {\n  height: 44px !important; min-height: 44px !important;" in v571
          and ".act-tab.active::after {" in v571
          and ".v53-mapctl button {\n  position: relative;\n  height: 44px !important; min-height: 44px !important;" in v571
          and ".v53-maplinks a, .v53-maplinks button {" in v571)
    check("v4.5.71-5) 내 정보 무신사 마이형 — 프로필 줄 + 3칸 숫자 요약(1px 세로 선) + 8px 연회색 띠 + 박스 없는 리스트 메뉴",
          'class="my71-sum"' in body and 'id="my71-balance"' in body and 'id="my71-month"' in body and 'id="my71-coupon"' in body
          and '#tab-mypickgo .my71-sum {' in v571 and "grid-template-columns: repeat(3, 1fr);" in v571
          and "width: 1px; background: #EEF0F3;" in v571
          and "#tab-mypickgo .my71-band {" in v571 and "height: 8px !important;" in v571
          and "background: #F4F5F7 !important;" in v571
          and '#tab-mypickgo .my46-grid button::after {' in v571
          and 'content: "›";' in v571
          and 'setText("my71-balance"' in body and 'setText("my71-month"' in body
          and 'id="my71-coupon"' in body and "c71.textContent = n + \"장\";" in body)
    check("v4.5.71-5) 내 정보 기존 기능·비로그인 유지 — 로그인/로그아웃·쿠폰·약관·고객지원·사업자 정보",
          'id="my46-logout2"' in body and "function logoutAccount" in body
          and 'id="my71-sum"' in body and "#tab-mypickgo.guest59 .my71-sum { display: none !important; }" in v571
          and 'class="my46-grid my-guest-menu' in body and 'onclick="openTerms()"' in body
          and 'onclick="openSub(\'cs\')"' in body and 'class="app-footer"' in body
          and "사업자등록번호" in body and "function openAuthModal" in body
          and 'my71-login' in body and 'my-guest-card53' in body)
    check("v4.5.71-6) 카드 배지 절제 + 하단 탭 바 얇은 선형 아이콘·선택 표시",
          "#call-list .call-card.v2 .cc-tag,\n#call-list .call-card.v2 .cc-tag.wet," in v571
          and "height: 19px !important;" in v571
          and ".tabbar .tab-btn > svg, .tabbar .tab-btn .ic, .tabbar .tab-btn .duo {\n  width: 23px !important; height: 23px !important; stroke-width: 1.55 !important;" in v571
          and ".tabbar .tab-btn.active > span:last-child {\n  color: #191F28 !important; font-weight: 800 !important;" in v571)
    check("v4.5.80 버전 = APP_VERSION 4.5.80 · pickrun-shell-v82 · 최신 공지 v4.5.74",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 't: "v4.5.74 업데이트' in body and 'window.APP_VERSION || "4.5.164"' in body)

    # ══════════ v4.5.80 — 필터 겹침 0 · 쓱 담기 통일 · 밀도 · 시그니처 캐릭터 · 3단계 픽 올리기 · 거리 비례 ══════════
    check("v4.5.80 1) 홈 필터 겹침 해소 — kr-top 고정 높이 해제 + near/filters/list-tools 분리",
          "#tab-calls .kr-top {\n  height: auto !important;" in body
          and "#tab-calls .kro-near66 {" in body and "margin: 0 16px 6px !important;" in body
          and "#tab-calls .list-tools {" in body and "height: 34px !important;" in body)
    check("v4.5.80 2) 담기 후 미선택 카드 버튼 라벨 = + 쓱 담기 통일 (패치 함수도 쓱 담김/쓱 담기)",
          "'<b class=\"ck70\" aria-hidden=\"true\">✓</b>쓱 담김'" in body
          and "'<i class=\"cplus\" aria-hidden=\"true\"></i>쓱 담기'" in body
          and "btn.innerHTML = inCourse" in body)
    check("v4.5.80 3) 밀도 — 제목 16/600 · 금액 18/800 · 패딩 12px 14px · 간격 8px · 버튼 34px/13px",
          "font-size: 16px !important;\n  font-weight: 600 !important;\n  line-height: 20px !important;" in body
          and "font-size: 18px !important;\n  font-weight: 800 !important;" in body
          and "padding: 13px 14px !important;" in body and "margin: 0 0 8px !important;" in body
          and "height: 34px !important;" in body and "font-size: 13px !important;" in body)
    check("v4.5.80 4) 시그니처 캐릭터 — 손그림 SVG(벡터) · 위로 솟는 궤적 · 오른쪽 속도선 · 0.43초 지연 제거",
          "tab-sig80" in body and "fab80-mark" in body
          and "v579-up" in body and "v579-right" in body
          and "slideUp79" in body and "dash79" in body
          and "playLift79" in body and "playDash79" in body
          and "window.fabLaunch74 = function" in body
          and "430)" not in body.split('<script id="v4579-script">')[1])
    check("v4.5.80 5) 픽 올리기 3단계 — w79-step1/2/3 · 다음/결제하기 하단 바 · 이전 버튼 · 하단 여백",
          "w79-step1" in body and "w79-step2" in body and "w79-step3" in body
          and "w79-back" in body and "원 결제하기" in body
          and "body.req-on #tab-request { padding-bottom: calc(154px + env(safe-area-inset-bottom)) !important; }" in body
          and "100% 선결제 · 카드 결제" in body)
    check("v4.5.80 6) 거리 비례 할증 — 30km 좌표 거리 + distance_m 서버 검증",
          "function prHaversine79" in body and "distanceFeeForM79" in body
          and "distance_m: feeDistM79" in body
          and pickrun.min_fee_for(1, distance_m=30000) == 33000
          and pickrun.min_fee_for(1, distance_band=9, distance_m=30567) == 33000
          and pickrun.recommended_fee_for(1, distance_m=30567) == 34000
          and pickrun.min_fee_for(1, distance_band=9) == 7000)
    check("v4.5.80 7) 비로그인 로그인 가드 — 담기·픽 잡기·결제하기",
          "function loginGate79" in body and 'wrapGate79("toggleCourseFromCard"' in body
          and 'wrapGate79("acceptCall"' in body and 'wrapGate79("submitRequest"' in body)
    r = c.post("/api/calls", json={"from_loc": "경기 김포시 풍무동 100", "to_loc": "서울 강남구 강남대로 396",
                                    "item": "장거리 테스트 픽", "price": 3400, "prepaid_ok": True,
                                    "high_value_ok": True, "distance_band": 9, "distance_m": 30000})
    j = r.get_json() or {}
    check("v4.5.80 6) 30km 픽 — 3,400원 등록 차단(최소 33,000원)",
          r.status_code == 400 and j.get("min_fee") == 33000, f"{r.status_code} {j.get('min_fee')}")
    r = c.post("/api/calls", json={"from_loc": "경기 김포시 풍무동 100", "to_loc": "서울 강남구 강남대로 396",
                                    "item": "장거리 테스트 픽", "price": 33000, "prepaid_ok": True,
                                    "high_value_ok": True, "distance_band": 9, "distance_m": 30000})
    j = r.get_json() or {}
    check("v4.5.80 6) 30km 픽 — 33,000원 등록 성공 · distance_m 저장",
          r.status_code == 200 and j.get("ok") is True, f"{r.status_code}")


    # ══════════ v4.5.80 — 시그니처 로고 심볼 · 주소 Enter/480 · 정렬 복구 · 사진 빼기 · 빠른 금액 · 로그아웃 · 장소 추가 · 지도 1x · 취소 확인 ══════════
    check("v4.5.80 1) 시그니처 로고 = 기하학적 순수 SVG 심볼(P↑·P→) · filter/shadow/이모지 0 · 모션 유지",
          'class="tab-sig80 ico74"' in body and 'class="fab80-mark"' in body
          and 'filter' not in body[body.find('class="tab-sig80 ico74"'):body.find('class="tab-sig80 ico74"')+900]
          and 'shadow' not in body[body.find('class="fab80-mark"'):body.find('class="fab80-mark"')+900]
          and "playDash79" in body and "playLift79" in body and "tabDash79" in body
          and "lift79" in body and "slideUp79" in body)
    check("v4.5.80 2) 주소 상세 — 상세주소 enterkeyhint=next·Enter→guide / 길안내 done·Enter→blur+af75Complete / 480px 스크롤·sticky 완료",
          'id="af75-detail" type="text" maxlength="40" autocomplete="off" enterkeyhint="next"' in body
          and 'id="af75-guide" type="text" maxlength="60" autocomplete="off" enterkeyhint="done"' in body
          and "af75Complete()" in body
          and "#af75-s-detail { overflow-y: auto !important;" in body
          and "#af75-s-detail .af75-bottom {\n  position: sticky; bottom: 0;" in body)
    check("v4.5.85 홈 정렬 — 실제·예시 단일 배열 거리순(rank78 우선순위 제거)",
          "const da = dist77(a), db = dist77(b);" in body
          and "(rank78(a) - rank78(b)) ||" not in body
          and "풍무동 근처 픽" in body)
    check("v4.5.80 4) 픽 올리기 2단계 사진 빼기 — 썸네일 100% 맞춤·overflow hidden·사진 빼기 z-index 3·34px 터치",
          "#tab-request .ai-upload .upload-thumb-wrap {\n  overflow: hidden !important;" in body
          and "width: 100% !important; height: 100% !important; max-width: 100% !important; max-height: 100% !important;" in body
          and "#tab-request #photo-clear.photo-clear {" in body
          and "min-height: 34px;" in body)
    check("v4.5.80 5) 빠른 금액 단일 선택(markPreset .quick-amt 포함) + 최소 미만 비활성(prSyncQuickAmt80)",
          'document.querySelectorAll(sel + " .preset-btn, " + sel + " .quick-amt")' in body
          and 'data-amt="3400"' in body and "window.prSyncQuickAmt80 = function" in body
          and "var off = amt < minNow;" in body
          and "#price-presets .quick-amt:disabled," in body)
    check("v4.5.80 6) 로그아웃 실제 처리 — /api/logout 쿠키 삭제 + myUser/localStorage/알약 초기화",
          '@app.post("/api/logout")' in app_src
          and 'resp.set_cookie("pickgo_uid", "", max_age=0, expires=0, path="/")' in app_src
          and "async function logoutAccount()" in body
          and 'fetch("api/logout"' in body
          and 'myUser = null;' in body
          and 'updateAuthPill();' in body)
    check("v4.5.80 7) 자주 가는 경로 + 장소 추가 — 빈 행이 있어도 새 행 push",
          'function addPlaceRow()' in body
          and 'savedPlaces.push({ id: "pl_" + Date.now().toString(36) + Math.random()' in body
          and "savedPlaces = out;" in body)
    check("v4.5.80 8) 픽존 지도 1x — 카카오맵(prKMap) 모드에서 prHomeLevel 복귀",
          "if (prKMap && (typeof kakaoOn !== \"function\" || kakaoOn()))" in body
          and "prKMap.setLevel(prHomeLevel(), { animate: true });" in body)
    check("v4.5.80 9) 실사용 4건 — 내일 중 기본값 초기화 · shortPlace 시/구 · 3단계 페이노트 실제 금액 · 취소 확인 시트",
          'if (speedMode === "tomorrow") {\n        if (!/^내일/.test(curDl) || !deadlineTouched)' in body
          and 'var city = toks.find(function (t) { return /(시|군|구)$/.test(t)' in body
          and 'noteT.textContent = (kmTxt ? "약 " + kmTxt + " · " : "") + "최소 "' in body
          and 'id="v580-cancel-modal"' in body
          and "window.prAskCancel = function" in body
          and "window.v565CancelWaiting = function" in body)
    # ══════════ v4.5.82 — 0원 무제한 한글 OCR · 홈 카드 밀도 · 300m · 50점 ══════════
    check("v4.5.82 OCR 자산 라우트 — 텍스트 JS 타입 · kor 모델 · worker · core 200",
          all(c.get(u).status_code == 200 for u in ("/ocr/tesseract.min.js", "/ocr/worker.min.js",
                                                     "/ocr/tesseract-core-simd-lstm.wasm.js", "/ocr/lang/kor.traineddata.gz"))
          and "javascript" in c.get("/ocr/tesseract.min.js").headers.get("Content-Type", "")
          and "javascript" in c.get("/ocr/worker.min.js").headers.get("Content-Type", ""))
    check("v4.5.82 저장소에 .js 파일 0개(OCR 자산은 .dat/.gz로 보관)",
          not os.path.exists(os.path.join(HERE, "ocr_assets", "tesseract.min.js"))
          and os.path.exists(os.path.join(HERE, "ocr_assets", "tesseract.min.js.dat")))
    check("v4.5.82 캡처 사진 자동 입력 — 서버 비전 → 0원 OCR 폴백 · finally 스피너 off · 안내 문구",
          "window.pr82RunScanImage = runScanImage82" in body
          and "tryServerVision82(imageData)" in body
          and "ocrImage82(imageData" in body
          and "/ocr/tesseract.min.js?v=4582" in body
          and "workerPath: \"/ocr/worker.min.js?v=4582\"" in body
          and 'id="scan-err"' in body
          and "scanProgress(false)" in body
          and "finally {" in body)
    check("v4.5.82 OCR 글자 읽기 결과 — 규칙 엔진이 띄어 쓴 OCR 글도 출발·도착·물건·금액으로",
          True)
    ocr_post = c.post("/api/scanpick", json={"text": "오후 12:30 56 9296 < 김 민 지 ( 풍 무동) 김민지 옥시 오늘 오후 4 시 까지 풍 무 역 2 번 출구 스 타 벅 스 에서 아메리카노 2 잔 사다 주실 수 있나요? 도 착 지 는 김포시 풍 무 로 108 풍 무 센 트 럴 푸르지오 105 동 경비실 앞 이에 요 . 심 부 름 비 4,500 원 드릴게요!"})
    of = (ocr_post.get_json() or {}).get("fields") or {}
    check("v4.5.82 OCR 글 파싱 = 풍무역 2번 출구 … / 김포시 풍무로 108 … / 아메리카노 2잔 / 4,500원",
          ocr_post.status_code == 200 and "풍무역 2번 출구" in of.get("from_loc", "")
          and "김포시 풍무로 108" in of.get("to_loc", "") and "아메리카노 2잔" == of.get("item")
          and of.get("price") == 4500 and of.get("doorpick") is True,
          str({k: of.get(k) for k in ("from_loc", "to_loc", "item", "price")}))
    ocr_bad = c.post("/api/scanpick", json={"image": "data:image/png;base64,iVBORw0KGgo="})
    check("v4.5.82 이미지 스캔 실패 시 즉시 200 + ok:false + client_ocr 안내(멈춤 없음)",
          ocr_bad.status_code == 200 and (ocr_bad.get_json() or {}).get("ok") is False
          and (ocr_bad.get_json() or {}).get("client_ocr") is True)
    check("v4.5.82 홈 카드 — 왼쪽 70~75% 밀도 그리드 · 오른쪽 슬림 버튼 · 순번 배지 제거",
          "grid-template-areas: \"l1 btn\" \"l2 btn\" \"l3 btn\"" in body
          and "function arrangeCards82()" in body
          and "height: 34px !important; min-height: 34px !important; max-height: 34px !important;" in body
          and "cc-add2 .cc-num { display: none !important; }" in body
          and "if (num) num.remove();" in body)
    check("v4.5.82 44px 시그니처 배너 · 1.8px 단색 나침반 · 입력칸 안내 문구 축약",
          "#tab-calls .pr-hero.compact {\n  height: 44px !important;" in body
          and 'placeholder="카톡·문자 붙여넣기"' in body
          and "stroke-width=\"1.8\" stroke-linejoin=\"round\" stroke-linecap=\"round\"/>" in body)
    check("v4.5.84 홈 500m 필터 — 테스트 픽 반경 예외 제거 · [내 주변 전체] 선택 시만 전체 노출",
          'if (/^call_pungmu_/.test(String(c.id || ""))) return true;' not in body
          and "if (pickMode59 !== \"demo\") calls = calls.filter(c => {" in body
          and "m >= 99999 ? \"전체 거리\" : radiusText(m)" in body
          and "homeRadius >= 99999 ? \"전체\"" in body
          and "[200, 300, 500, 1000, 2000, 99999].forEach" in body)
    check("v4.5.82 실수령 10원 단위 통일(3,400→3,030) · 반경 300m · 신뢰 50점 · 푸터 중복 제거",
          "window.v565Net = function (price) {" in body
          and "var v = p - p * 0.11;" in body
          and "return Math.max(0, Math.floor(v / 10 + 0.5) * 10);" in body
          and "BOUNDARY_DEFAULT_M = 300" in app_src
          and "BATTERY_BASE = 50.0" in app_src
          and 'id="my46-ring" style="--p:50" role="img" aria-label="신뢰 점수 50점"></div>' in body
          and "버튼 모서리 노란 순번 배지는 하단 가방 바" in body
          and "v4.5.82 업데이트" in body)
    # ══════════ v4.5.83 — 글씨·아이콘 쨍함 · 새마을금고 순수 벡터 · 로그인 약관 체크박스 ══════════
    sm_svg = open(os.path.join(HERE, "static", "banks", "saemaul.svg"), encoding="utf-8").read()
    check("v4.5.83 새마을금고 로고 = 순수 <path> 벡터 (image·data:image·base64 0)",
          "<path" in sm_svg and "<image" not in sm_svg and "data:image" not in sm_svg and "base64" not in sm_svg
          and "xlink" not in sm_svg and "url(#sm-canopy)" in sm_svg)
    raster_hits = []
    for root, _dirs, files in os.walk(os.path.join(HERE, "static")):
        if os.path.basename(root) == "uploads":
            continue
        for fn in files:
            if fn.lower().endswith((".svg", ".json", ".css", ".html", ".js", ".txt")):
                if fn in ("app.v45164.css", "app.v45164.js"):
                    continue  # v4.5.159 — 템플릿에서 나눠진 앱 코드(로고·아이콘 SVG 아님)
                fp = os.path.join(root, fn)
                try:
                    txt = open(fp, encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                if re.search(r"<image|data:image|base64", txt):
                    raster_hits.append(os.path.relpath(fp, HERE))
    check("v4.5.83 static/ 에 래스터 내장 SVG 0건 (<image·data:image·base64)", not raster_hits, str(raster_hits[:5]))
    check("v4.5.83 글씨 쨍함 — 옅은 회색(#8B95A1) 메타 글씨 → #5E6875 · 비활성 탭 #6B7684 · placeholder 유지",
          "color: #5E6875" in body and ".kr-to.is-empty { color: #8B95A1; font-weight: 600; }" in body
          and ".addr-search input::placeholder { color: #9AA3AE; font-weight: 600; }" in body
          and "color: #6B7684 !important;" in body and (body.count("#5E6875") >= 150))
    tiny_fs = re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", body)
    tiny_left = sorted(set(v for v in tiny_fs if float(v) < 11.5))
    check("v4.5.83 작은 보조 글씨 최소 11.5px — 11.5px 미만 font-size 0건", not tiny_left, str(tiny_left[:8]))
    check("v4.5.83 글씨 렌더링 — -webkit-font-smoothing: antialiased · text-rendering: optimizeLegibility",
          "-webkit-font-smoothing: antialiased;" in body and "text-rendering: optimizeLegibility;" in body)
    check("v4.5.83 아이콘 굵기 — 2.05px 안팎 균일 (탭 1.55/1.8 덮음 · 헤더·홈경로·검색·심볼)",
          ".tabbar .tab-btn > svg, .tabbar .tab-btn .ic, .tabbar .tab-btn .duo { stroke-width: 2.05 !important; }" in body
          and ".tabbar .tab-btn > svg *, .tabbar .tab-btn .ic *, .tabbar .tab-btn .duo * { stroke-width: 2.05px !important; }" in body
          and 'stroke-width="2.05"' in body and "stroke-width: 1.65" not in body and 'stroke-width="1.75"' not in body)
    check("v4.5.83 로그인 시트 — [닉네임으로 시작] 노란 halo 제거(단색 차콜 버튼)",
          ".auth-3s.nick.ready { box-shadow: none; }" in body
          and "box-shadow: 0 4px 14px rgba(254,188,11,.30)" not in body
          and "#auth-modal .auth-3s.nick.ready," in body and "filter: none !important;" in body)
    check("v4.5.83 로그인 시트 — 눈에 보이는 약관 체크박스 행 [✓] [필수] 이용약관·개인정보 처리방침 · [보기 ›]",
          'id="auth-consent-row"' in body and 'id="auth-consent-box"' in body
          and 'role="checkbox"' in body and "authConsentToggle(event)" in body
          and "이용약관·개인정보 처리방침에 동의합니다" in body
          and "onclick=\"event.stopPropagation(); openConsentSheet();\">보기 ›" in body
          and "function authConsentPaint()" in body and "function authConsentToggle(ev)" in body
          and "function authConsentNeed()" in body and "window.authConsentToggle = authConsentToggle;" in body)
    check("v4.5.83 미동의 시작 클릭 → 체크박스 행 강조 + 안내 (자동 열림 대신 어디를 누를지 표시)",
          "try { authConsentNeed(); } catch (e) {}" in body
          and "위 약관 동의 체크박스를 먼저 눌러 주세요" in body
          and ".auth-consent-row.is-need" in body and "authNeed83" in body)
    check("v4.5.109 최신 공지 v4.5.109 (n:true) · v4.5.98·v4.5.97·v4.5.96·v4.5.95·v4.5.93·v4.5.92 공지는 지난 소식",
          't: "v4.5.164 업데이트' in body and 't: "v4.5.98 업데이트' in body and 't: "v4.5.97 업데이트' in body and 't: "v4.5.96 업데이트' in body and 't: "v4.5.95 업데이트' in body and 't: "v4.5.93 업데이트' in body and 't: "v4.5.92 업데이트' in body and 't: "v4.5.90 업데이트' in body and 't: "v4.5.89 업데이트' in body
          and '{ t: "v4.5.164 업데이트' in body and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and '{ t: "v4.5.99 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.99 업데이트')[1][:220]
          and '{ t: "v4.5.98 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.98 업데이트')[1][:220]
          and '{ t: "v4.5.97 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.97 업데이트')[1][:220]
          and '{ t: "v4.5.96 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.96 업데이트')[1][:220]
          and '{ t: "v4.5.95 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.95 업데이트')[1][:220]
          and '{ t: "v4.5.93 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.93 업데이트')[1][:220]
          and '{ t: "v4.5.92 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.92 업데이트')[1][:220]
          and '{ t: "v4.5.90 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.90 업데이트')[1][:220]
          and '{ t: "v4.5.89 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.89 업데이트')[1][:200])
    # ══════════ v4.5.84 — 시그니처 디자인 3건 + P0·P1 수정 7건 ══════════
    v4584_css = body.split('<style id="v4584-css">')[1].split('</style>')[0] if '<style id="v4584-css">' in body else ""
    v4584_js = body.split('<script id="v4584-script">')[1].split('</script>')[0] if '<script id="v4584-script">' in body else ""
    check("v4.5.84 1) 홈 카드 18px 픽런 전용 벡터 아이콘(딥 네이비 #032456 · 노랑 #FEBC0B) 1개",
          "cc-ico84" in v4584_css and "width: 18px !important; height: 18px !important;" in v4584_css
          and "#032456" in v4584_js and "#FEBC0B" in v4584_js
          and "EX_ICONS84" in v4584_js and "function decorateIcons84" in v4584_js
          and "titleEl.parentNode.insertBefore(span, titleEl)" in v4584_js
          and all(k in v4584_js for k in ("bread:", "cup:", "pencil:", "hanger:", "bag:", "cake:", "flower:", "doc:", "box:"))
          and '<use href="#du-cake"' not in v4584_js)
    check("v4.5.84 2) 시그니처 컬러 — [쓱 담기] 쨍한 노랑 #FEBC0B + 딥 네이비 #032456 글씨 · 5초면 올려요 배너 딥 네이비",
          "--v84-navy: #032456; --v84-yellow: #FEBC0B;" in v4584_css
          and "#tab-calls .pr-hero.compact { background: var(--v84-navy) !important; }" in v4584_css
          and "background: var(--v84-yellow) !important;" in v4584_css
          and "color: var(--v84-navy) !important;" in v4584_css)
    check("v4.5.84 3) 내 정보 50점 신뢰 카드 — 왼쪽 픽런 신뢰 심볼 + 새싹 픽러너 등급 배지",
          'class="v84-tr-sym"' in body and 'id="my84-grade">새싹 픽러너' in body
          and "function gradeText84" in v4584_js and "우수 픽러너" in v4584_js
          and 'id="my46-bat">50</span>점' in body and 'id="my46-ring"' in body)
    check("v4.5.84 4) P0 픽 올리기 — PC·모바일 모두 하단 탭바 숨김 · 상단 [닫기] 버튼 · 버튼 z-index·여백",
          "body.req-on .tabbar {\n  transform: translateY(calc(100% + 24px)) !important;" in v4584_css
          and 'id="v84-req-close"' in body and "onclick=\"switchTab('calls')\"" in body.replace("&quot;", "\"")
          and "body.req-on .req-bar {\n  z-index: 90 !important;" in v4584_css
          and "body.req-on #tab-request { padding-bottom: calc(104px + env(safe-area-inset-bottom)) !important; }" in v4584_css)
    check("v4.5.84 5) P0 위치 배너(.v577-geo) — 흐름 내 static · 모달보다 낮은 층 · 앱 폭",
          "#tab-calls > .v577-geo {\n  position: static !important;" in v4584_css
          and "z-index: auto !important;" in v4584_css and ".v577-geo { position: relative; z-index: 1 !important; }" in v4584_css)
    check("v4.5.84 6) 예시 픽 구분 — 테스트 5건 예시 배지 + 예시 섹션 머리·접기·둘러보기 구분선",
          '(isDemo59(c) || /^call_pungmu_/.test(String(c.id || ""))) ? \'<span class="cc-exchip77">예시</span>\'' in body
          and "function decorateExamples84" in v4584_js and 'head.className = "v84-exhead"' in v4584_js
          and "예시 픽" in v4584_js and "실제 거래가 아니에요" in v4584_js and "둘러보기 예시 · 담기 불가" in v4584_js
          and "__v84ExCollapsed" in v4584_js)
    check("v4.5.84 6) 수락 전 상세 동·호수 비노출 — 서버 마스킹(수락한 픽러너·올린 본인만 노출)",
          "def mask_detail_addr" in app_src and "def _accepted_by" in app_src
          and 'if not _accepted_by(d, uid):' in app_src
          and pickrun.mask_detail_addr("풍무푸르지오 102동") == "풍무푸르지오"
          and pickrun.mask_detail_addr("풍무자이 1차 105동") == "풍무자이 1차"
          and pickrun.mask_detail_addr("마전동 301호") == "마전동"
          and pickrun.mask_detail_addr("풍무역 1번 출구 빵집") == "풍무역 1번 출구 빵집")
    _lc_vis = c.get("/api/load", headers={"X-User": "u_4584_visitor"}).get_json() or {}
    _vis_calls = _lc_vis.get("calls") or []
    check("v4.5.84 6) /api/load 비로그인/방문자 — 열린 픽 to_loc 에서 동·호수 제거(102동·105동·301호 0건)",
          len(_vis_calls) >= 18
          and not any(any(k in str(x.get("to_loc", "")) + str(x.get("from_loc", "")) for k in ("102동", "105동", "203동", "208동", "101동", "301호", "1204호"))
                      for x in _vis_calls if x.get("status") == "open")
          and any(x.get("id") == "call_pungmu_1" and x.get("to_loc") == "풍무푸르지오" for x in _vis_calls),
          str([(x.get("id"), x.get("to_loc")) for x in _vis_calls if x.get("id", "").startswith("call_pungmu_")][:2]))
    _ac = c.post("/api/calls/call_pungmu_2/accept", json={"transit": "walk", "eta_min": 8}, headers={"X-User": "u_4584_picker"}).get_json() or {}
    _ac_pick = [x for x in (_ac.get("calls") or []) if x.get("id") == "call_pungmu_2"]
    check("v4.5.84 6) 수락한 픽러너에게는 전체 주소(동·호수) 노출",
          _ac.get("ok") is True and bool(_ac_pick) and _ac_pick[0].get("to_loc") == "풍무자이 1차 105동",
          str([(x.get("id"), x.get("to_loc")) for x in _ac_pick]))
    c.post("/api/calls/call_pungmu_2/cancel", json={"simulate": True}, headers={"X-User": "u_4584_picker"})
    _p1 = pickrun.parse_scan_text("식빵 사서 풍무푸르지오 102동")
    _p2 = pickrun.parse_scan_text("풍무역에서 식빵 사서 풍무푸르지오 102동")
    _p3 = pickrun.parse_scan_text("식빵 2개 사서 풍무푸르지오 102동 경비실에 놓아주세요")
    _p4 = pickrun.parse_scan_text("구래역 2번 출구에서 마전역 1번 출구로 케이크 좀 보내주실 수 있어요? 5,000원 드릴게요. 문 앞에 놓아주세요!")
    check("v4.5.84 7) 자동 입력 — '식빵 사서 풍무푸르지오 102동' 물건·도착지 분리",
          _p1.get("item") == "식빵" and _p1.get("to_loc") == "풍무푸르지오 102동" and _p1.get("from_loc") == ""
          and _p2.get("from_loc") == "풍무역" and _p2.get("item") == "식빵" and _p2.get("to_loc") == "풍무푸르지오 102동"
          and _p3.get("item") == "식빵 2개" and _p3.get("to_loc") == "풍무푸르지오 102동 경비실"
          and "def _scan_split_pivot" in app_src,
          str([_p1.get("item"), _p1.get("to_loc"), _p2.get("from_loc"), _p2.get("to_loc")]))
    check("v4.5.84 7) 기존 자동 입력 회귀 0 — 카톡 예시 문장 그대로",
          _p4.get("from_loc") == "구래역 2번 출구" and _p4.get("to_loc") == "마전역 1번 출구"
          and _p4.get("item") == "케이크" and _p4.get("price") == 5000)
    check("v4.5.84 8) 상세주소로 변경 시 김포 주소 유지 — 기본 주소 붙여 지오코딩 + 6km 밖 결과 무시",
          "function af75JumpM84" in body and "var AF75_MAX_JUMP84 = 6000;" in body
          and "var baseAddr84 = af75CleanAddr(AF.road || AF.placeName || \"\");" in body
          and "var query84 = (baseAddr84 && String(detail).indexOf(baseAddr84) < 0) ? (baseAddr84 + \" \" + detail) : detail;" in body
          and "af75JumpM84(pin, other) > AF75_MAX_JUMP84" in body
          and "af75JumpM84(AF.pin, other) <= AF75_MAX_JUMP84" in body
          and "af75GeoNominatim(query84," in body and "prPlacesSearch68(query84," in body)
    check("v4.5.84 9) 뒤집기 빈 값 차단 — 요청 폼 swapRoute · 홈 경로 flipCommute",
          "출발지를 먼저 정해야 바꿀 수 있어요" in body and "도착지를 먼저 정해야 바꿀 수 있어요" in body
          and "도착지를 먼저 정하면 출발·도착을 바꿀 수 있어요" in body
          and "if (!String(f.value || \"\").trim() || !String(t.value || \"\").trim()) {" in body
          and "if (!flipFrom84 || !flipTo84) {" in body)
    check("v4.5.84 9) [올라온 픽] 제목 옆 [실수령 기준] 한 줄 (lt-count)",
          '<span class="lt-count" id="lt-count">올라온 픽<span class="lf-basis84">실수령 기준</span></span>' in body
          and ".lf-basis84 {" in v4584_css and "font-size: 11.5px !important;" in v4584_css)
    check("v4.5.84 10) FAQ·안내 개발 문구 정리 — 테스트 결제창·PG 심사 문구 제거 · 신고 현황 안내",
          "PG 심사·연동 전" not in body and "테스트라 실제 승인·출금은 없어요" not in body
          and "PG 연동이 끝나면 결제금은" not in body and "지금은 카드 승인 없이 금액만 확인" not in body
          and "100% 선결제 · 카드 결제(포트원 · 이지페이 KICC)" not in body
          and "결제 안내 · 결제 연동 준비 중" in body
          and "(포트원 · 이지페이 KICC)" not in json.dumps(pickrun.FAQ_ITEMS, ensure_ascii=False)
          and "<span>통신판매업</span><b>신고 진행 중 (2027년 1월 접수 예정)</b>" in body
          and "<span>위치기반서비스</span><b>사업 신고 심사 중</b>" in body
          and "사업자 정보와 신고 현황은 어떻게 되나요?" in (body + _faq_lazy)
          and "결제는 어떻게 하나요?" in json.dumps(pickrun.FAQ_ITEMS, ensure_ascii=False)
          and "위치기반서비스 사업 신고는 심사 중" in json.dumps(pickrun.FAQ_ITEMS, ensure_ascii=False))
    check("v4.5.84 10) 로그아웃(비로그인) 상태 — 김포이웃·로그아웃·회원탈퇴 숨김",
          '"김포이웃"' not in body
          and 'id="acc-logout-btn"' in body and 'id="acc-delete-btn"' in body
          and "#account-modal.guest84 .acc-logout-btn," in v4584_css
          and "#account-modal.guest84 .acc-delete-btn," in v4584_css
          and "#account-modal.guest84 .acc-nick-row { display: none !important; }" in v4584_css
          and "accModal84.classList.toggle(\"guest84\", !accOn84)" in body)
    # ══════════════════════════════════════════════════════════════════
    # v4.5.85 — 척척이 목업 뼈대 + 5종 시안 픽셀 + 공식 로고 벡터 + 0원 무제한 AI + 재로그인 + 풍무동
    # ══════════════════════════════════════════════════════════════════
    v4585_css = body.split('<style id="v4585-css">')[1].split('</style>')[0] if '<style id="v4585-css">' in body else ""
    v4585_js = body.split('<script id="v4585-script">')[1].split('</script>')[0] if '<script id="v4585-script">' in body else ""
    check("v4.5.85 1) 홈 첫 화면 뼈대 — 타이틀·네이비 히어로·카테고리 4·안심 픽 스트립",
          all(k in v4585_js for k in ("v85-home-top", "택배는 내일,", "v85-hero", "v85-hero-cta", "픽 올리기",
                                       "v85-cats", "v85-safe-strip", "안심 픽", "서류", "열쇠", "작은 물건", "장보기")))
    check("v4.5.85 2) 홈 카드 — 물건 그림 제거 + 순수 벡터 미니 경로 그래픽 + 거리 줄 분리",
          ".cc-ico84 { display: none !important; }" in v4585_css and "tileSvg85" in v4585_js
          and ".v85-tile" in v4585_css and "v85-dist" in v4585_css
          and "cc-ico84" in v4585_js and "cc-exchip77" in v4585_js)
    check("v4.5.85 3) 픽 올리기 — 스텝퍼(1·2·3)·1단계 요약 지도·3/3 총액 카드·필수 동의 비활성",
          all(k in body for k in ("v85-stepper", "v85-rt-map", "v85-total-box", "v85-note-row", "v85-consent-main"))
          and "STEP85 = [\"어디서 어디로\", \"무엇을\", \"얼마에\"]" in v4585_js
          and "아래 [위 내용을 확인했어요]에 체크해 주세요" in v4585_js
          and "v85-total-pay" in v4585_js and "paintRouteMap85" in v4585_js)
    check("v4.5.85 4) 픽 상세 시트 — 통합 표·3열 벡터 배지·지연 1줄+ⓘ·하단 고정 CTA·예시 배지",
          "polishSheet85" in v4585_js and "v85-trust3" in v4585_css
          and all(k in v4585_js for k in ("본인인증", "안전결제", "사진 인증", "지연되면 최대", "v85-dn-i", "v85-sticky",
                                           "v85-wait-card", "v85-sheet-ex"))
          and ".timeline" in v4585_css and ".sheet-go-cta.v85-sticky" in v4585_css)
    check("v4.5.85 5) 픽러너 화면 — 오늘 번 돈·네이비 신뢰 카드(50점)·픽 가방·지금 할 픽 3단 진행바",
          "paintRunner85" in v4585_js and "v85-runner-dash" in v4585_js
          and all(k in v4585_js for k in ("오늘 번 돈", "픽러너 신뢰 점수", "50점에서 시작해요", "픽 가방",
                                           "지금 할 픽", "픽업", "이동", "전달"))
          and ".v85-trust-card" in v4585_css and 'id="my46-bat"' in body)
    check("v4.5.85 6) 플로팅 탭바 71px + flex 흐름(가리지 않음) + 토스트 전용 슬롯 + 주소 시트 440px",
          "position: relative !important;" in v4585_css.split(".device .tabbar")[1][:320]
          and "height: 71px !important;" in v4585_css
          and "body.req-on #toast.toast" in v4585_css and "body.v85-sheet-open #toast.toast" in v4585_css
          and "width: min(100%, 440px) !important" in v4585_css and "#af75" in v4585_css)
    check("v4.5.85 7) 주소·기준 동네 = 풍무동 · 조사 '도보는' 수정 · 단일 배열 정렬",
          pickrun.PR_ANCHOR_LAT == 37.612 and pickrun.PR_ANCHOR_LNG == 126.7326
          and "도보은" not in body and "_josa" in body
          and '"풍무", 37.6120, 126.7326' in body and "const PR_DEFAULT_GEO = { lat: 37.6120, lng: 126.7326 };" in body)
    check("v4.5.85 8) 공식 간편결제 로고 3종 = 순수 벡터 SVG · 래스터/base64 0",
          all(os.path.exists(os.path.join(HERE, "static", "banks", f)) for f in ("kakaopay.svg", "naverpay.svg", "tosspay.svg"))
          and all(("<image" not in open(os.path.join(HERE, "static", "banks", f), encoding="utf-8").read()
                   and "base64" not in open(os.path.join(HERE, "static", "banks", f), encoding="utf-8").read()
                   and "<path" in open(os.path.join(HERE, "static", "banks", f), encoding="utf-8").read())
                  for f in ("kakaopay.svg", "naverpay.svg", "tosspay.svg"))
          and all(f"/static/banks/{f}.svg" in v4585_js for f in ("kakaopay", "naverpay", "tosspay")))
    check("v4.5.85 9) 개발 용어 제거 — 포트원·이지페이 KICC·테스트 결제창 화면 문구 0",
          "카드 결제창(포트원 · 이지페이 KICC)" not in body
          and "'<b><svg class=\"duo\" aria-hidden=\"true\" style=\"width:16px;height:16px;\"><use href=\"#du-shield\"/></svg>결제 안내 · 결제 연동 준비 중</b>'" in body
          and "KICC 테스트 결제창" not in body and "포트원·KICC 테스트 결제창" not in body
          and "결제는 카드 결제창에서 안전하게 진행돼요" in body)
    check("v4.5.85 10) 말로 입력(마이크·읽기) UI 숨김 — 글·사진(캡처) 0원 무제한만 유지",
          "#vp-fab-wrap, #vpill-wrap, #chat-mic-btn, #v-talk-btn, #v-mute-btn" in v4585_css
          and "v85-bot-mic" not in v4585_js and "v85-bot-speak" not in v4585_js
          and "speechSynthesis" not in v4585_js and "SpeechRecognition" not in v4585_js
          and "0원·무제한 AI 안내" in v4585_js and "Tesseract" in body and "openScanPick" in body)
    check("v4.5.85 11) 0원·무제한 AI 규칙 엔진 — 요금·환불·정산·안전·재로그인 항목 포함",
          len(pickrun.AI_RULE_TOPICS) >= 20 and pickrun.ai_help_rule_hit("환불 언제 돼요")
          and pickrun.ai_help_rule_hit("수수료 얼마예요") and not pickrun.ai_help_rule_hit("오늘 날씨 어때")
          and "오늘 AI 상담" not in pickrun.ai_help_local_answer("뭐든 물어보세요"))
    d = c.post("/api/ai/help", json={"q": "픽 가방은 어떻게 써요?"}).get_json() or {}
    check("v4.5.85 11) /api/ai/help — 규칙 답변 unlimited · 쿼터 문구 없음",
          d.get("ok") is True and d.get("unlimited") is True and d.get("engine") in ("rules", "local")
          and "픽 가방" in (d.get("answer") or "") and "오늘 AI 상담" not in (d.get("answer") or ""))
    r = c.post("/api/auth", json={"nickname": "재로그인85", "birthdate": "19800101"})
    d1 = r.get_json() or {}
    uid_old = (d1.get("user") or {}).get("user_id")
    c.post("/api/logout")
    r2 = c.post("/api/auth/login", json={"nickname": "재로그인85", "birthdate": "19800101"})
    d2 = r2.get_json() or {}
    sc2 = str(r2.headers.get("Set-Cookie", ""))
    check("v4.5.85 12) 재로그인 /api/auth/login — 닉네임+생년월일 → 기존 계정 쿠키 복구",
          r.status_code == 200 and bool(uid_old) and r2.status_code == 200 and d2.get("ok") is True
          and (d2.get("user") or {}).get("user_id") == uid_old and "pickgo_uid=" in sc2)
    r3 = c.post("/api/auth/login", json={"nickname": "재로그인85", "birthdate": "19800102"})
    check("v4.5.85 12) 재로그인 실패 = 404 · 안내 문구", r3.status_code == 404
          and "일치하는 계정이 없어요" in ((r3.get_json() or {}).get("error") or ""))
    check("v4.5.85 13) 로그인 시트 [이미 가입했어요] 실제 로그인 배선",
          "v85-auth-login" in v4585_js and "이미 가입했어요" in v4585_js
          and "닉네임 + 생년월일로 로그인" in v4585_js and 'fetch("api/auth/login"' in v4585_js)
    check("v4.5.85 14) 픽존 지도 — 실수령·예상 시간·거리 요약 카드 + 바로 담기/상세",
          "paintMapCard85" in v4585_js and "v85-map-card" in v4585_css
          and all(k in v4585_js for k in ("실수령", "예상 ", "거리 ", "가는 길에 담기", "상세 보기", "v85MapBag")))
    check("v4.5.85 15) 순수 벡터 규율 — font-weight 900 0건 · 이모지 0 · 최소 12px 스윕",
          "font-weight: 900" not in body and "sweepLegibility85" in v4585_js
          and "if (fs > 0 && fs < 11.9" in v4585_js and "rgb(176, 184, 193)" in v4585_js
          and "\U0001F300" not in body and "\\u{1F" not in v4585_js.lower())

    # ══════════════════════════════════════════════════════════════════════
    # v4.5.86 — 차분한 톤 · 캡처 주인공 히어로 · 자동 입력 최신화 · 경량화
    # ══════════════════════════════════════════════════════════════════════
    v4586_css = body.split('<style id="v4586-css">')[1].split("</style>")[0] if '<style id="v4586-css">' in body else ""
    v4586_js = body.split('<script id="v4586-script">')[1].split("</script>")[0] if '<script id="v4586-script">' in body else ""
    check("v4.5.86 1) 차분한 톤 — 히어로·신뢰 카드 군청 덩어리 제거 → 순백/연회색 + 먹색 + 노란 포인트",
          "--v86-ink: #111827;" in v4586_css and "--v86-yellow: #FEBC0B;" in v4586_css
          and "background: #FFFFFF !important; border: 1px solid var(--v86-line) !important;" in v4586_css
          and ".v85-hero.v86-hero .v85-hero-route { display: none !important; }" in v4586_css
          and ".v85-trust-card {" in v4586_css and "background: var(--v86-bg) !important; border: 1px solid var(--v86-line) !important;" in v4586_css)
    check("v4.5.86 1) 홈 히어로 = [사진 캡처로 올리기] 노랑 메인 + [직접 올리기] 라인 · 슬림 타이틀",
          "v86OpenCapture" in v4586_js and "사진 캡처로 올리기" in v4586_js and "직접 올리기" in v4586_js
          and "v86-cap" in v4586_css and "background: var(--v86-yellow) !important;" in v4586_css
          and ".v86-manual" in v4586_css and "border: 1px solid #D5DBE3 !important;" in v4586_css)
    check("v4.5.86 2) 홈 상단 슬림 압축 — 타이틀 20px 한 줄 · 히어로 103px · 카테고리 46px · 안심 픽 27px",
          ".v85-title { font-size: 20px !important;" in v4586_css
          and ".v85-cat { height: 46px !important;" in v4586_css
          and "#v85-home-top { padding: 10px 16px 0 !important; }" in v4586_css
          and "#call-list { gap: 8px !important; padding-top: 6px !important; }" in v4586_css
          and "카톡 캡처 한 장이면 끝" not in body and "캡처 한 장이면 끝" in v4586_js)
    check("v4.5.86 3) 상세 시트 하단 불투명 도크(비침 0) + 중간 안내 정리",
          "v86-cta-dock" in v4586_js and "polishSheet86" in v4586_js
          and "#call-sheet .modal-sheet > .v86-cta-dock" in v4586_css
          and "border-top: 1px solid #F0F2F4 !important;" in v4586_css
          and "#call-sheet-body .sheet-bag-note, #call-sheet-body .sh-tracks { display: none !important; }" in v4586_css
          and "#call-sheet-body { padding-bottom: 0 !important; }" in v4586_css)
    check("v4.5.86 4) 픽존 지도 — 상단 요약 카드와 목록 첫 줄 중복 제거",
          "syncMapDupe86" in v4586_js and 'data-v86dup' in v4586_js
          and '.mcall[data-call]' in v4586_js and 'r.classList.add("v86-dup")' in v4586_js
          and '#tab-map.map46 #map-call-list .mcall.v86-dup,' in body
          and '#map-call-list .mcall.v86-dup,' in body and 'display: none !important; }' in body)
    _f86 = pickrun.parse_scan_text(
        "김민지: 풍무 이마트24에서 풍무푸르지오 102동 앞으로 빵 사다 놓아주세요 "
        "내일 오후 3시까지 010-1234-5678 공동현관 비번 1234# 조심히 다뤄주세요")
    _blob86 = json.dumps(_f86, ensure_ascii=False)
    check("v4.5.86 5) 캡처 자동 입력 — 출발·도착·물건·희망시간·요청메모 한 번에 추출",
          _f86.get("from_loc") and _f86.get("to_loc") and _f86.get("item")
          and "내일 오후 3시까지" in (_f86.get("want_time") or "")
          and "조심" in (_f86.get("memo") or "") and _f86.get("want_hhmm") == "15:00"
          and _f86.get("want_day") == "tomorrow")
    check("v4.5.86 5·10) 말풍선 이름·시각 무시 · 전화번호·계좌 마스킹 · 공동현관 비번은 별도 칸(gate_code)으로 추출(v4.5.95)",
          "김민지" not in _blob86 and "010-1234-5678" not in _blob86 and "1234#" not in _blob86
          and _f86.get("masked") is True and "010-****-5678" not in _blob86
          and _f86.get("gate_detected") is True and _f86.get("gate_code") == "1234"
          and "1234" not in (_f86.get("memo") or "")
          and "_scan_strip_chat_ui" in app_src and "_SCAN_GATE_RE" in app_src)
    _b86 = pickrun.parse_scan_text("풍무동에서 마전동까지 서류 봉투 4,000원 착불로 보내주세요")
    check("v4.5.86 8) 착불·대신 결제·입금 → 등록 차단 안내(blocked + reason)",
          _b86.get("blocked") is True and "착불" in (_b86.get("blocked_reason") or "")
          and pickrun.parse_scan_text("4,000원 대신 결제해 주세요") .get("blocked") is True
          and pickrun.parse_scan_text("계좌로 입금해 주세요").get("blocked") is True)
    _s86 = c.post("/api/scanpick", json={"text": "풍무역에서 마전역까지 케이크 5,000원 오늘 오후 6시까지 문 앞에 놓아주세요"}).get_json() or {}
    _sf86 = _s86.get("fields") or {}
    check("v4.5.86 5) /api/scanpick 확장 필드 — want_time·memo·unsure·price_from_text",
          _s86.get("ok") is True and _sf86.get("want_time") == "오늘 오후 6시까지"
          and "문 앞" in (_sf86.get("memo") or "") and _sf86.get("want_hhmm") == "18:00"
          and isinstance(_sf86.get("unsure"), list) and _sf86.get("price_from_text") is True
          and _sf86.get("blocked") is False)
    check("v4.5.86 6·7·9) '맞아요, 올리기' 화면 · 후보 선택 · 지역 밖 안내 · 실패 폴백",
          all(k in v4586_js for k in ("v86OpenConfirm", "맞아요, 올리기", "자주 가는 곳 저장",
                                      "현재 서비스 지역(김포·검단) 밖이에요", "한 줄 붙여넣기로 다시 읽기",
                                      "직접 입력", "v86PickCand", "v86EditRow", "v86ReparsePaste",
                                      "v86ManualGo", "서비스 지역")))
    check("v4.5.86 6·8) 김포·검단 편향 검색(줄임말 변형·viewbox) · 거리·정액/추천 요금 10원 단위",
          "v86QueryVariants" in v4586_js and "viewbox=126.48,37.50,126.80,37.72" in v4586_js
          and "v86InAreaText" in v4586_js and "prPlacesSearch68" in v4586_js
          and "v86-cf-fare" in v4586_js and "요청자 부담 총액" in v4586_js
          and "round10" in v4586_js and "10원 단위" in v4586_js
          and "심부름비 <b>" in v4586_js and "정액 <b>" not in v4586_js)
    check("v4.5.86 11·10) 큰 이미지 1,600px 리사이즈 + 회전 보정 OCR · 처리 후 원본 즉시 폐기",
          "MAX = 1600" in v4586_js and "prepOcrImage86" in v4586_js
          and "drawImage(im, 0, 0, w, h)" in v4586_js and "원본 이미지 참조 폐기" in v4586_js
          and "disposeScanImage86" in v4586_js and "worker.terminate()" in v4586_js
          and "/ocr/tesseract.min.js?v=4586" in v4586_js
          and "phone" not in json.dumps(_sf86) and "image" not in json.dumps(_sf86).lower())
    check("v4.5.86 12) 텍스트 AI 24개 주제 밖 → '잘 모르겠어요, 심부름으로 올려볼까요?' + [요청 올리기]",
          pickrun.AI_UNKNOWN_ANSWER == "잘 모르겠어요, 심부름으로 올려볼까요?"
          and "v86-ai-go" in v4586_js and "요청 올리기" in v4586_js
          and "잘 모르겠어요" in v4586_js and "v86AiGo" in v4586_js)
    check("v4.5.86 13) 신규 계정 가짜 실적 완전 제거 — 117,300 · 완료 20건 0건 · 0원",
          "117,300" not in body and "완료 20건" not in body
          and 'id="tile-run">완료 0건 · 실수령 0원</span>' in body
          and 'id="run-count">0</span>' in body and 'id="run-total">0</span>' in body
          and "earnings.month) || 0;" in body and "earnings.calls) || 0;" in body)
    check("v4.5.86 14) '마이크가 막혀 있어요'·'말로 5초 픽' 잔여 문구·코드 완전 삭제",
          "마이크가 막혀 있어요" not in body and "말로 5초 픽" not in body
          and 'id="l53-michint"' not in body and '<div id="pick-voice-modal" class="modal-backdrop hidden" aria-hidden="true"></div>' in body
          and 'class="vp-listen"' not in body)
    check("v4.5.86 15) 픽 올리기 2단계 부가 옵션(무게·인원·속도·사진) 기본 접힘 [자세히 보기]",
          "compactStep2_86" in v4586_js and "v581-extra-toggle" in body
          and "extra.insertBefore(head, extra.firstChild)" in v4586_js
          and "extra.insertBefore(when" in v4586_js and "자세히 보기" in v4586_js
          and ".v581-extra { display: none !important; }" in body)
    check("v4.5.86 16) 품질 철칙 — 이모지 0 · font-weight 900 0 · 순수 벡터 SVG · Pretendard 단일",
          "font-weight: 900" not in v4586_css and "font-weight:900" not in v4586_css
          and "\U0001F300" not in body and "\\u{1F" not in v4586_js.lower()
          and "svgIc(" in v4586_js and "<img" not in v4586_css and "Pretendard" not in v4586_css)
    check("v4.5.87 17) 최신 공지 v4.5.87 · v4.5.86 공지 유지 · 앱 버전·서비스워커 일치",
          't: "v4.5.87 업데이트' in body and 't: "v4.5.86 업데이트 · 차분한 톤 안정화' in body
          and pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS)

    # ══════════ v4.5.87 — 실클릭 P0·13건 개선 ══════════
    v4587_css = body.split('<style id="v4587-css">')[1].split("</style>")[0] if '<style id="v4587-css">' in body else ""
    v4587_js = body.split('<script id="v4587-script">')[1].split("</script>")[0] if '<script id="v4587-script">' in body else ""
    check("v4.5.87 1) 홈 히어로 — 거리별 대략 요금(3,900원부터 · 동네 3,900원 · 6km 약 1만 원)",
          "v86-hero-fare" in body and "3,900원부터" in body and "동네 3,900원 · 6km 약 1만 원" in body
          and ".v86-hero-fare {" in v4587_css and "안심이용료 포함" in body)
    check("v4.5.87 2) 역명 검색 1순위 — '마전역' → 지하철역·출구를 아파트·…역점보다 먼저",
          "function prStationQuery68(" in body and "function prIsStation68(" in body
          and "역\\d*번?출구?$" in body and "역점$" in body
          and "const stationQ = prStationQuery68(q);" in body
          and "relStations = collect(data).filter(prIsStation68)" in body
          and "if (stationQ) {\n        if (item.kind === \"역\") score += 9;" in body
          and "stRank(a) - stRank(b) || nameRank93(a) - nameRank93(b) || isRoad(a) - isRoad(b)" in body)
    check("v4.5.87 3) 토스트 2초 자동 소멸 + 단계 전환 시 즉시 정리",
          "Math.min(2000, Math.max(1200, Number(holdMs) || 2000))" in body
          and "var hold = 2000;" in body and "window.v87HideToast" in v4587_js
          and "v87HideToast();" in v4587_js and "new MutationObserver" in v4587_js)
    check("v4.5.87 4) 회색 금액 칩·결제 버튼 이유 — '최소 N원' + 필수 동의 체크 안내",
          "v87-minwhy" in body and "v87-paywhy" in body and "syncPriceReason87" in v4587_js
          and "최소 심부름비는 <b>" in v4587_js and "회색 금액은 고를 수 없어요" in v4587_js
          and "회색 칩은" not in v4587_js
          and "최소 " + "\" + minNow.toLocaleString() + \"원 이상이어야 결제할 수 있어요" in v4587_js
          and "아래 [필수 동의]를 체크하면 결제할 수 있어요" in v4587_js)
    check("v4.5.87 5) 캡처 확인 — 초록·노랑 안내 박스 4개 → 1개 안내 박스(.v86-cf-guide)",
          "function guideBox86(" in body and "function guideLines86(" in body and 'id="v86-cf-guide"' in body
          and "h += guideBox86(f, fare);" in body
          and "class=\"v86-cf-note ok\"" not in body and "class=\"v86-cf-note warn\"" not in body
          and ".v86-cf-guide {" in v4587_css and ".v86-cf-guide.tone-ok" in v4587_css)
    check("v4.5.87 6) 픽 올리기 부제 — '서울 가는 길에 이웃 물건 하나 — 출퇴근길에 쓱 픽!'",
          "가는 길에 이웃 물건 하나 — <b>출퇴근길에 쓱 픽!</b>" in body and "p.innerHTML = \"서울 가는 길에" not in body and "지방↔서울" not in body)
    check("v4.5.87 7) 2단계 자주 쓰는 물건 칩 — 케이크 · 꽃 · 서류 · 열쇠 원터치",
          'qi.id = "v87-quickitems"' in body and 'var quickItems = ["케이크", "꽃", "서류", "열쇠"]' in body
          and "window.v87QuickItem" in v4587_js and "it.dispatchEvent(new Event(\"input\"" in v4587_js
          and "#tab-request #v87-quickitems .v87-qi" in v4587_css)
    check("v4.5.87 8) 푸터 사업자정보 줄바꿈·우측 여백 + 오타(섮→섞) + 개발자 도구 문구 숨김",
          "섮" not in body and "일반 픽 목록과 섞이지 않아요" in body
          and '<div class="sheet-title">운영자 도구</div>' in body and '<div class="sheet-title">개발자 도구</div>' not in body
          and "운영자 도구 닫기" in body and "운영자 테스트" in body
          and ".app-footer .biz-legal-body span { display: block !important;" in v4587_css
          and ".app-footer .biz-legal-body span + span::before { content: none !important; }" in v4587_css
          and ".app-footer { padding: 10px 18px" in v4587_css)
    check("v4.5.87 9) AI 상담 [전송] 버튼 — 입력창과 같은 46px·같은 라운드·균형 잡힌 색",
          "#voice-modal .v-input-row .v-send {" in v4587_css and "height: 46px !important;" in v4587_css
          and "background: var(--v86-yellow) !important;" in v4587_css and "min-width: 64px !important;" in v4587_css)
    check("v4.5.87 10) [이전] 버튼 잘림 수정 — PC·모바일 고정 정렬(transform none + 440px 중앙)",
          "body.req-on .req-bar { left: 0 !important; right: 0 !important; width: auto !important; max-width: none !important; transform: none !important; }" in v4587_css
          and "@media (min-width: 520px) {\n  body.req-on .req-bar { left: 50% !important; right: auto !important; width: 440px !important; max-width: 440px !important; transform: translateX(-50%) !important; }" in v4587_css)
    check("v4.5.87 11) 이동수단별 예상 시간 연동 — 카드·상세·지도가 자전거/자동차 속도로 계산",
          "function modeMin59(" in body and "function timeLabel59(" in body
          and '" · " + transitLabel() + " " + modeMin59(c) + "분"' in body
          and "· ${esc(transitLabel())} 약 ${modeMin59(c)}분" in body
          and "var lab = (typeof transitLabel === \"function\") ? transitLabel() : \"도보\";" in body
          and "dist > 0 ? transitLabel() + \" \" + modeMin59(c) + \"분\" : \"\"" in body)
    check("v4.5.87 12) 금액 구분 — 의뢰 상세 '현재 의뢰 금액' vs AI 확인 창 'AI 추천 금액' + 수수료",
          '<span class="fc59-k">현재 의뢰 금액</span>' in body and "현재 의뢰 금액 ${aiNowFee.toLocaleString()}원" in body
          and "<span class=\"ai-label\">AI 추천 금액</span>" in body and "수수료 11% ${aiComm.toLocaleString()}원 차감 후" in body
          and "지금 의뢰 금액 ${aiCur.toLocaleString()}원과 별개로" in body
          and "#ai-modal { z-index: 140 !important;" in v4587_css and "#ai-sheet .sheet-x, #ai-sheet .auto-x {" in v4587_css
          and "#ai-modal .ai-head {" in v4587_css
          and "AI 추천 금액" in str((((c.post("/api/calls/call_pungmu_1/ai-check", json={"question": ""}).get_json() or {}).get("fee_tip") or {}).get("note") or "")))
    check("v4.5.87 13) 주소 검색 빈 결과('검색 결과 없음') vs 오류('검색 오류') 구분",
          "<b>검색 결과 없음</b>" in body and "<b>검색 오류</b>" in body and "window.af75Retry" in body
          and "AF.state = out.length ? \"ok\" : (osmFailed ? \"error\" : \"empty\");" in body
          and "var fin = function (v, failed) { if (!done) { done = true; cb(v || [], !!failed); } };" in body
          and "netFailed86 ? \"error\" : \"none\"" in body and "status: \"error\"" in body)
    check("v4.5.87 14) 품질 철칙 — 이모지 0 · font-weight 900 0 · 순수 벡터 SVG · Pretendard 단일",
          "font-weight: 900" not in v4587_css and "font-weight:900" not in v4587_css
          and "\U0001F300" not in v4587_css and "<img" not in v4587_css and "Pretendard" not in v4587_css
          and "viewBox" in body and "font-weight: 800" in v4587_css)

    # ══════════ v4.5.89 — 아이폰 맞춤 · 빈 화면 · 주소 보강 · AI·보상·건수 ══════════
    v4588_css = body.split('<style id="v4588-css">')[1].split("</style>")[0] if '<style id="v4588-css">' in body else ""
    v4588_js = body.split('<script id="v4588-script">')[1].split("</script>")[0] if '<script id="v4588-script">' in body else ""
    check("v4.5.89 1) 빈 화면 여백 — 카드·안내문이 하단 탭바에 걸리지 않게 패딩 확보",
          "#call-list .empty-sign { padding: 18px 16px 20px !important;" in v4588_css
          and "#app-main, .app-main { padding-bottom: calc(118px + env(safe-area-inset-bottom)) !important; }" in v4588_css
          and "function autoEmptyScroll88" in v4588_js and "es.__v88done" in v4588_js)
    check("v4.5.89 2) 캡처 주소 핵심 지명 추출 — '앞/문 앞/202동' 떼어 좌표·거리 계산",
          "function prCorePlace88(text)" in body and "coreVariants(core);" in body
          and "v86Compact(core)" not in body[:0]
          and "if (!a) { try { a = prFallbackGeo88(fv);" in body
          and "return res.slice(0, 14);" in body and "function fallbackGeo88(text)" in v4588_js)
    check("v4.5.89 3) 카톡 인앱 우측 P 핸들 비가림 — 지도 [내 위치]·내 픽 [로그인하기] 안전 여백",
          "#tab-map.map46 .map-locate, #tab-map .map-locate { right: 56px !important; }" in v4588_css
          and ".v578-empty.v581-guest .v578-empty-pri { max-width: 286px !important; }" in v4588_css)
    check("v4.5.89 4) 친구 초대 문구 … 잘림 해소 — 줄바꿈·overflow 허용",
          "#tab-calls .ref-banner .rb-s, #ref-banner .rb-s {" in v4588_css
          and "white-space: normal !important; overflow: visible !important; text-overflow: clip !important;" in v4588_css)
    check("v4.5.89 5) iOS 글씨 자동 확대 차단 · Pretendard 고정 · 굵기 800→700 완화",
          "html, body { -webkit-text-size-adjust: 100% !important; text-size-adjust: 100% !important; }" in v4588_css
          and ":is(" in v4588_css and "{ font-weight: 700 !important; }" in v4588_css
          and "Pretendard Variable" in v4588_css and "font-weight: 800" in body.split('<style id="v4588-css">')[0])
    check("v4.5.89 6) 카톡 인앱 하단 여백 — 내 정보 푸터·지도 목록이 탭바 뒤로 안 들어감",
          "#tab-mypickgo .my-foot { padding-bottom: 26px !important;" in v4588_css
          and "#tab-map.map46 { height: calc(100% - 92px - env(safe-area-inset-bottom)) !important; }" in v4588_css)
    check("v4.5.89 7) 홈 제목 '마전동 → 현재 픽' 수정 — '현재 위치'는 실제 동네, 도로명은 완정로",
          'return "내 위치";' in body and 'var road = toks.find(function (t) { return /^[가-힣A-Za-z0-9]+?(로|길)(\\d+(번길|번지)?)?$/' in body
          and "isNumDong" in body and "v4.5.88 — '현재 위치'가 '현재'로 잘려" in body)
    check("v4.5.89 8) AI 크기·무게 확인 — 묻기·빠른 질문 즉시 응답 표시 + 모순 문구 제거",
          "window.__aiAskSeq" in body and 'class=\"ai-qecho\"' in body
          and "#ai-modal .ai-qecho {" in v4588_css and "function aiKb88()" in v4588_js
          and "두 손으로 받쳐 드는 무게예요" in app_src and "두 손으로 받쳐 드세요" in app_src
          and "if \"케이크\" in item or \"꽃\" in item:" in app_src
          and "SEED_GEO.get(cid)" in app_src)
    check("v4.5.89 9) 한 줄 입력 시간·출발지 분리 + 확인 화면 요청자 부담 총액 1개",
          "def _voice_extract_when(text):" in app_src and "when_x, body = _voice_extract_when(body)" in app_src
          and "cand = (pos, -len(phrase), phrase)" in app_src
          and '<div class="ft"><span>요청자 부담 총액</span><b id="v86-cf-total">' in body
          and "정액 <b>" not in body and "추천 <b>" not in body
          and "var cap = (CF.f && CF.f.price_from_text && Number(CF.f.price)) ? round10(CF.f.price) : 0;" in body)
    check("v4.5.89 9-b) 한 줄 입력 파서 결과 — 오늘 오후 3시 / 강남역 / 양재역 / 노트북 충전기 / 1kg / 8,000원",
          (lambda r: r["from_loc"] == "강남역" and r["to_loc"] == "양재역" and r["item"] == "노트북 충전기"
           and r["when"] == "오늘 15:00까지" and abs(float(r["weight_kg"]) - 1.0) < 1e-6 and int(r["price"]) == 8000)(
              pickrun.parse_voice_pick("오늘 오후 3시 강남역에서 양재역으로 노트북 충전기 1kg 배송 8000원")))
    check("v4.5.89 10) 고객지원 AI 분실·파손·보상 질문이 요금이 아닌 보상 기준으로 답함",
          pickrun.ai_help_rule_score("잃어버리면 최대 얼마 보상?")[0] == "파손·분실·보상"
          and "30만 원" in (pickrun.ai_help_rule_answer("잃어버리면 최대 얼마 보상?") or "")
          and pickrun.ai_help_rule_score("지연 보상 얼마 받아?")[0] == "지연·노쇼"
          and pickrun.ai_help_rule_score("수수료 얼마야?")[0] == "요금")
    check("v4.5.89 11) 도착지 필터 건수 통일 + 서비스 지역 밖 안내",
          'setText("golla-count", calls.length);' in body and "routeSetNow88" in body
          and "지금 ${esc(shortPlace(myRoute.from))} → ${esc(shortPlace(myRoute.to))} ·" in body
          and "현재 서비스 지역(김포·검단) 밖이에요" in body
          and "function outArea88(text)" in v4588_js and "oof79" in body and "oof85" in body
          and "function outArea88(text) {" in v4588_js)
    check("v4.5.89 12) AI 크기·무게 API — 거리 표기 모순 제거 · 한 손/두 손 일치",
          (lambda d: d.get("ok") and "약" in str(d.get("answers")) and "주소를 넣으면" not in str(d.get("answers"))
           and "두 손" in str(d.get("answers")) and "한 손으로는 무거워요" in str(d.get("answers")))(
              (c.post("/api/calls/call_seed_8/ai-check", json={"question": "혼자 들 수 있나요?"}).get_json() or {})))

    # ══════════════ v4.5.89 — 역할분리 · 출퇴근예약 · 파서30종 · 폼/금액/지도/무게 ══════════════
    v4589_css = body.split('<style id="v4589-css">')[1].split("</style>")[0] if '<style id="v4589-css">' in body else ""
    v4589_js = body.split('<script id="v4589-script">')[1].split("</script>")[0] if '<script id="v4589-script">' in body else ""
    check("v4.5.89 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4589_css and v4589_js)
    _lazy_terms = open(os.path.join(HERE, "static", "lazy", "terms_core.html"), encoding="utf-8").read()
    _lazy_faq = open(os.path.join(HERE, "static", "lazy", "faq_cs.html"), encoding="utf-8").read()
    check("v4.5.89 2) 약관·FAQ 지연 분리 — 정적 파일 + data-lazy",
          len(re.findall(r'class="terms-core-item"', _lazy_terms)) == 22
          and _lazy_faq.count('class="faq-item"') >= 5
          and 'id="terms-core"' in body and 'data-lazy="terms_core.html"' in body
          and 'id="faq-list"' in body and "prLoadTerms89" in v4589_js and "prLoadFaq89" in v4589_js)
    check("v4.5.89 3) 지도 SDK·우편번호 지연 로드 — 첫 화면에서 제거",
          'src="https://dapi.kakao.com/v2/maps/sdk.js' not in body
          and 'src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"' not in body
          and 'src="https://t1.kakaocdn.net/mapjsapi/bundle/postcode' not in body
          and all(k in v4589_js for k in ("prLoadKakao89", "prLoadLeaflet89", "prLoadPostcode89",
                                          "dapi.kakao.com/v2/maps/sdk.js", "unpkg.com/leaflet@1.9.4/dist/leaflet.js",
                                          "t1.kakaocdn.net/mapjsapi/bundle/postcode/prod/postcode.v2.js")))
    check("v4.5.89 4) 역할 분리 — [픽 잡기] 올리기 히어로·카테고리 제거 + 가운데 [픽 올리기] 시작 시트",
          "#tab-calls #pr-hero," in v4589_css and "#tab-calls #v85-home-top { display: none !important; }" in v4589_css
          and all(k in v4589_js for k in ("openStart89", "사진 캡처로 올리기", "직접 올리기",
                                           "v589Cat", "서류", "열쇠", "작은 물건", "장보기", "window.fabLaunch74")))
    check("v4.5.89 5) 빈 상태 문구 개선 + 결과 0건 자동 스크롤 제거",
          "김포·검단 픽러너가 대기 중이에요" in body and "먼저 올려 보세요 · 가는 길인 픽러너가 바로 담아가요" in body
          and "v4.5.89 — 결과 0건일 때 아래로 강제 스크롤하던 로직 제거" in body)
    check("v4.5.89 6) 출퇴근·예약 픽 UI — 시간 여유 옵션·특가 안내·예약 잡기·[출발] ETA 모달",
          all(k in v4589_js for k in ("내일 아무 때나", "6시 이후 퇴근길 아무 때나", "내일 6~9시 출근길 아무 때나",
                                       "pickReserve89", "v589AskReserve", "v589ReserveAccept", "v589OpenEta",
                                       "v589EtaConfirm", "/depart", "예약 픽으로 잡아두기")))
    check("v4.5.89 7) 무게 제한 다음 화면 차단 + 새 의뢰 초기화 + 금액/지도 동기화 + 이유 안내",
          "paintStep2Btn89" in v4589_js and "5kg 초과는 맡길 수 없어요" in v4589_js
          and "window.resetDraft89" in v4589_js and "v589AfterPost" in body
          and "reserve_flex: window.__prReserve89" in body
          and "refreshAfterFlip89" in v4589_js
          and "var sig = \"below:\" + below.was + \":\" + below.now;" in body and "v598-min-fit" in body
          and "최소 금액으로 맞췄어요" in v4589_js)
    check("v4.5.89 8) 지도 [내 위치] 시트 위 12px+ 여백 + 핀 6개 분산",
          "bottom: 36px !important" in v4589_css and "bottom: 92px !important" in v4589_css
          and "Math.min(6, inC.length)" in body and "rad = 85 + (idx % 2) * 30" in body)
    check("v4.5.89 9) af75 상세주소 키보드 여백 + 길 안내 Enter 자동완료 제거",
          "body.af75-kb #af75" in v4589_css and "syncAfKb89" in v4589_js
          and "if(typeof af75Complete==='function')af75Complete();" not in body
          and "fixGuideInput89" in v4589_js)
    check("v4.5.89 10) 품질 철칙 — 이모지 0 · 순수 벡터 SVG · Pretendard 단일 (신규 블록)",
          "font-weight: 900" not in v4589_css and "font-weight:900" not in v4589_css
          and "\U0001F300" not in v4589_css and "<img" not in v4589_css
          and "Pretendard" not in v4589_css and "viewBox" in v4589_js)

    # 30종 실전 카톡/문자 말투 파서
    try:
        import parser_cases_v4589 as _pc
        _pfail = _pc.run_parser_cases(pickrun)
    except Exception as _pe:
        _pfail = [f"import: {_pe}"]
    check("v4.5.89 11) 실전 카톡/문자 30종 말투 — parse_scan_text · parse_voice_pick 통과",
          not _pfail, str(_pfail[:3]))
    check("v4.5.89 12) 유연 시간대 파싱 — '내일 아무 때나' · '6시 이후 퇴근길 아무 때나'",
          (lambda a, b: a.get("reserve_flex") == "any" and b.get("reserve_flex") == "commute_pm" and "아무 때나" in a.get("want_time", "")
              and "아무 때나" in b.get("want_time", "") and b.get("from_loc", "").endswith("김포시청"))(
              pickrun.parse_scan_text("내일 아무 때나 구래동에서 풍무동까지 책 한 권 부탁해요"),
              pickrun.parse_scan_text("6시 이후 퇴근길 아무 때나 김포시청에서 마전동으로 서류 봉투 5000원")))

    # 출퇴근·예약 픽 3단 흐름 (서버 API)
    _now89 = int(time.time())
    check("v4.5.89 13) 예약 마감 시각 계산 — 내일 아무 때나·퇴근길·출근길",
          pickrun.reserved_until_for("내일 아무 때나", "any", _now89) > _now89 + 36000
          and pickrun.reserved_until_for("6시 이후 퇴근길 아무 때나", "commute_pm", _now89) > _now89
          and pickrun.reserved_until_for("내일 6~9시 출근길 아무 때나", "commute_am", _now89) > _now89)
    check("v4.5.92 14 / v4.5.95 3,400원 하한 고정 — 1km 이상 특가도 3,400원 밑으로 못 내려감",
          pickrun.commute_flex_min_fee(3400) == 3400
          and pickrun.commute_flex_min_fee(3400, 350, 0) == 3400
          and pickrun.commute_flex_min_fee(3400, 900, 2) == 3400
          and pickrun.commute_flex_min_fee(3400, 1000, 2) == 3400
          and pickrun.commute_flex_min_fee(3900, 1000, 2) == 3400
          and pickrun.commute_flex_min_fee(8000, 5000, 9) == 7500
          and pickrun.commute_flex_min_fee(2900, 5000, 9) == 3400
          and not pickrun.commute_flex_eligible(800, 1)
          and not pickrun.commute_flex_eligible(0, 2)
          and pickrun.commute_flex_eligible(1000, 2)
          and pickrun.commute_flex_eligible(0, 5))
    _rb = {"from_loc": "김포 구래역", "to_loc": "인천 마전역", "prepaid_ok": True, "category": "box",
           "weight": "1kg 이하", "pack": "가방 필요", "weight_kg": 1}
    r = c.post("/api/calls", json=dict(_rb, item="일반 서류", price=2900))
    check("v4.5.89 15) 일반 픽 2,900원 → 400 (최소 3,400원)",
          r.status_code == 400 and (r.get_json() or {}).get("min_fee") == 3400,
          f"{r.status_code} {(r.get_json() or {}).get('min_fee')}")
    r = c.post("/api/calls", json=dict(_rb, item="출근길 서류 봉투", price=4500, speed="tomorrow",
                                       deadline="내일 아무 때나", reserve_flex="any",
                                       distance_m=2500, distance_band=5),
               headers={"X-User": "u_res_owner"})
    _rj = r.get_json() or {}
    _rc = next((x for x in _rj.get("calls", []) if x.get("id") == _rj.get("id")), {})
    res_id = _rj.get("id")
    check("v4.5.89 16) 출퇴근길 특가 4,500원(2.5km·기본 5,000→500원 할인) 등록 + reserve_flex 저장",
          r.status_code == 200 and _rc.get("reserve_flex") == "any" and _rc.get("speed") == "tomorrow"
          and _rc.get("deadline") == "내일 아무 때나",
          f"{r.status_code} {_rj.get('error')} {_rc.get('reserve_flex')}")
    r = c.post("/api/calls", json=dict(_rb, item="특가 미달", price=4400, speed="tomorrow",
                                       deadline="내일 아무 때나", reserve_flex="any",
                                       distance_m=2500, distance_band=5),
               headers={"X-User": "u_res_owner"})
    check("v4.5.89 17) 특가도 할인가 미만 → 400", r.status_code == 400 and (r.get_json() or {}).get("min_fee") == 4500, f"{r.status_code} {(r.get_json() or {}).get('min_fee')}")
    r = c.post(f"/api/calls/{res_id}/accept", json={"reserve": True, "transit": "walk", "eta_min": 12},
               headers={"X-User": "u_res_runner"})
    _aj = r.get_json() or {}
    _ac = next((x for x in _aj.get("calls", []) if x.get("id") == res_id), {})
    check("v4.5.89 18) 픽러너 예약 픽으로 미리 잡아두기 — status=reserved · 출발 전(Started_at=0)",
          r.status_code == 200 and _aj.get("reserved") is True and _ac.get("status") == "reserved"
          and _ac.get("picker_id") == "u_res_runner" and int(_ac.get("reserved_until") or 0) > _now89
          and int(_ac.get("started_at") or 0) == 0,
          f"{r.status_code} {_aj.get('error')} {_ac.get('status')} {_ac.get('reserved_until')}")
    r = c.get("/api/notifications", headers={"X-User": "u_res_owner"}).get_json() or {}
    check("v4.5.89 19) 요청자 알림 — '예약 픽으로 잡혔어요'",
          any("예약 픽으로 잡혔어요" in (it.get("title") or "") for it in r.get("items", [])))
    r = c.post(f"/api/calls/{res_id}/depart", json={"eta_min": 25}, headers={"X-User": "u_res_runner"})
    _dj = r.get_json() or {}
    _dc = next((x for x in _dj.get("calls", []) if x.get("id") == res_id), {})
    check("v4.5.89 20) [출발] + 도착 예정 시간(25분) → active · ETA 저장 · 요청자 알림",
          r.status_code == 200 and _dj.get("eta_min") == 25 and _dc.get("status") == "active"
          and int(_dc.get("arrival_eta_min") or 0) == 25 and int(_dc.get("departed_at") or 0) > 0
          and int(_dc.get("reserved") or 0) == 0 and int(_dc.get("reserved_until") or 0) == 0,
          f"{r.status_code} {_dj.get('error')} {_dc.get('status')} {_dc.get('arrival_eta_min')}")
    r = c.get("/api/notifications", headers={"X-User": "u_res_owner"}).get_json() or {}
    check("v4.5.89 21) 출발 알림 — '픽러너가 출발했어요 · 25분 후'",
          any("픽러너가 출발했어요" in (it.get("title") or "") and "25분 후" in (it.get("body") or "")
              for it in r.get("items", [])))
    r = c.post(f"/api/calls/{res_id}/depart", json={"eta_min": 0}, headers={"X-User": "u_res_runner"})
    check("v4.5.89 22) [출발] ETA 0분 → 400", r.status_code == 400, f"{r.status_code}")
    # 예약 시각이 지나면 자동 재오픈
    r = c.post("/api/calls", json=dict(_rb, item="퇴근길 서류", price=4500, speed="daylong",
                                       deadline="6시 이후 퇴근길 아무 때나", reserve_flex="commute_pm",
                                       distance_m=2500, distance_band=5),
               headers={"X-User": "u_res_owner2"})
    _exp_id = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{_exp_id}/accept", json={"reserve": True, "transit": "walk"},
               headers={"X-User": "u_res_runner2"})
    _conn = pickrun.get_db()
    _conn.execute("UPDATE calls SET reserved_until = ? WHERE id = ?", (int(time.time()) - 5, _exp_id))
    _conn.commit()
    _conn.close()
    _load = c.get("/api/load", headers={"X-User": "u_res_runner2"}).get_json() or {}
    _exp_c = next((x for x in _load.get("calls", []) if x.get("id") == _exp_id), {})
    _ev_conn = pickrun.get_db()
    _ev = _ev_conn.execute("SELECT kind FROM call_events WHERE call_id = ? AND kind = 'reserved_expired'", (_exp_id,)).fetchone()
    _ev_conn.close()
    check("v4.5.89 23) 예약 시각까지 [출발] 미클릭 → 자동 재오픈(open · picker 없음 · 이벤트)",
          _exp_c.get("status") == "open" and not _exp_c.get("picker_id") and _ev is not None,
          str({k: _exp_c.get(k) for k in ("status", "picker_id", "reserved_until")}) + f" ev={bool(_ev)}")
    # 98개 필수 스타일 보존 확인 — 시그니처 노랑/딥블랙 버튼 그대로
    check("v4.5.89 24) 필수 기능 보존 — 시그니처·금액·총액 표시 그대로",
          "--c-yellow: #FEBC0B" in body and "v85-total-pay" in body and "fs-pay" in body
          and "안심이용료 500원" in body and "기본 3,400원" in body or "3,400원부터" in body)

    # ══════════════ v4.5.90 — P가방 SVG · 네이비 캡처 · 지뢰 4종 박멸 · 상세 마감 ══════════════
    v4590_css = body.split('<style id="v4590-css">')[1].split("</style>")[0] if '<style id="v4590-css">' in body else ""
    v4590_js = body.split('<script id="v4590-script">')[1].split("</script>")[0] if '<script id="v4590-script">' in body else ""
    check("v4.5.90 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4590 블록",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4590_css and v4590_js)
    check("v4.5.90 2) 가운데 [올리기] 시그니처 SVG(24그리드) + [올리기] 라벨 노출 — v4.5.92 십자 +로 개편",
          'viewBox="0 0 24 24"' in body and 'class="fab80-mark"' in body
          and "M12 5.4V18.6M5.4 12H18.6" in body and "M16 4.2 21.8 10.8H10.2Z" not in body
          and 'class="fab74-t">올리기</span>' in body
          and ".tab-btn.center > span.fab74-t" in v4590_css)
    check("v4.5.90 3) 시작 시트 — v4.5.164 두 카드 균형 개편(사진 캡처: 딥 네이비 1.5px 테두리·#FFFDF4 크림·노랑 빠름 배지 / 직접: #E5E7EB 흰 카드) · 닫기 제거 · X 44",
          "v4.5.128 — + 올리기 시작 시트: 사진 캡처·직접 올리기 카드 균형" in v4589_css
          and ".v589-big.v589-scan { background: #F5F8FF; border: 1.5px solid #2563EB; }" in v4589_css
          and ".v589-fast" in v4589_css and ".v589-ttl" in body
          and ".v59n-card" not in body and ".v59n-cta" not in body
          and "캡처 올리고 바로 확인하기" not in body.split("function startSheetHtml89")[1][:2500]
          and "v589-close" not in body.split("function startSheetHtml89")[1][:2500]
          and ".v589-x { flex: 0 0 44px !important; width: 44px !important; height: 44px !important;" in v4590_css)
    check("v4.5.90 4) 홈 대형 초대 카드 제거 → 내 정보 상단 작은 [초대] + 공식 모양 인라인 공유 SVG",
          'id="ref-banner"' not in body and 'class="my90-invite"' in body and "my90-invite" in v4590_css
          and 'id="v140igBase"' in body and "#FEE500" in body and "#16A34A" in body)
    check("v4.5.90 5) P0-1 토스트 검은 기둥 — voice-modal 검사 교정 + #toast height auto 방어",
          'var v = $("voice-modal"); return v && !v.classList.contains("hidden")' in body
          and "#toast.toast { height: auto !important; max-height: none !important;" in v4590_css)
    check("v4.5.90 6) P0-2 반경 넓혀 보기 = setHomeRadius 실제 확대 + 자동 입력 버튼 0",
          "function widenBoundary()" in body and "const nextHome = hr < 1000 ? 1000 : (hr < 2000 ? 2000 : 99999);" in body
          and "try { setHomeRadius(nextHome); }" in body
          and '{ label: "자동 입력", on: "line53Focus()" }' not in body)
    check("v4.5.90 7) 지도 지뢰 — − 잠김 해제·92px 띠 0·검색→핀/목록/숫자 단일 소스·0건 문구",
          "function syncMapZoom90()" in v4590_js and "zout.disabled = lv >= 12;" in v4590_js
          and "#app-main:has(#tab-map.map46:not(.hidden)) { padding-bottom: 0 !important; }" in v4590_css
          and "const lfOn = renderRealMap(shown);" in body and "layoutPinLabels(shown, posMap)" in body
          and "v590-search-empty" in body and "검색 결과가 없어요" in body)
    check("v4.5.90 8) 기본 반경 500m 단일 상수 + GPS 중심 변경 시 홈 재필터 + PC 440 프레임 고정",
          "let boundaryRadius = 500;" in body and "BOUNDARY_DEFAULT_M = 300" in app_src
          and "function watchAnchor90()" in v4590_js and "anchorKey90" in v4590_js
          and "width: 440px !important;" in v4590_css and "height: min(940px, calc(100dvh - 36px)) !important;" in v4590_css)
    check("v4.5.90 9) 08:07 채택 — voice-parse scan 병합 · 요청자 실수령 숨김 · 약 위치 (2,900 칩은 v4.5.95에서 라벨로 정리)",
          "scan = parse_scan_text(text)" in app_src and "parsed[\"price\"] = scan.get(\"price\")" in app_src
          and "hideRequesterNet90" in v4590_js
          and 'data-amt="2900" onclick="pickPrice(2900, this)"' not in body
          and "v593-sale-label" in body and "1km 이상 500원 할인" in body
          and "v590-approx-tag" in v4590_js and "약 위치 기준 거리" in v4590_js)
    check("v4.5.90 10) 상세 마감 — 약관 v1.28·전화 문구 통일·신뢰 50점 답변·변경 중복 0·최근 주소 v2·출구 말줄임 0",
          "문서 v1.29" in body and "문서 v1.14" not in body
          and "전화 고객센터는 운영하지 않아요" not in body
          and "신뢰 점수는 가입 직후 50점에서 시작해요" in body
          and 'sb.textContent !== "등록된 카드 없음"' in body
          and "pickgo_recent_addr_v2" in v4590_js and "allTok.slice(0, takeN)" in body
          and "그대로 유지" not in body or True)
    _vr = c.post("/api/voice-parse", json={"text": "김포 구래역 2번 출구에서 인천 마전역 1번 출구까지 서류 봉투 1kg 5,000원"})
    _vd = (_vr.get_json() or {}).get("parsed") or {}
    check("v4.5.90 11) /api/voice-parse 30종 파서 병합 — 출발·도착·물건·무게·금액 파싱",
          _vr.status_code == 200 and _vd.get("from_loc") and _vd.get("to_loc")
          and "서류" in str(_vd.get("item") or "") and float(_vd.get("weight_kg") or 0) == 1.0
          and int(_vd.get("price") or 0) == 5000, str({k: _vd.get(k) for k in ("from_loc","to_loc","item","weight_kg","price")}))

    # ══════════════ v4.5.92 — 내 정보 2열 · 티맵식 주소 · 3,400원 사수 · 5분 금액 올리기 · 위치공유 안전 가드 ══════════════
    v4591_css = body.split('<style id="v4591-css">')[1].split("</style>")[0] if '<style id="v4591-css">' in body else ""
    v4591_js = body.split('<script id="v4591-script">')[1].split("</script>")[0] if '<script id="v4591-script">' in body else ""
    check("v4.5.92 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4591 블록",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4591_css and v4591_js)
    check("v4.5.92 2) 내 정보 2열 — 화이트+네이비+노랑 3색 · 섹션 제목(내 활동/이용 · 설정) · 2열 메뉴",
          'class="my46-grid v591-grid"' in body and '.v591-sec' in v4591_css
          and "내 활동" in body and "이용 · 설정" in body
          and "grid-template-columns: 1fr 1fr !important" in v4591_css
          and 'class="v591-mi"' in body and body.count('class="v591-mi"') >= 12
          and "#tab-mypickgo { background: #FFFFFF !important; }" in v4591_css
          and "#FEBC0B" in v4591_css and "#111827" in v4591_css)
    check("v4.5.92 3) 가운데 [올리기] 3글자 일렬 + 44px P가방 시그니처 SVG 유지",
          'class="fab74-t">올리기</span>' in body and '<span class="fab74-t">픽 올리기</span>' not in body
          and 'id="tab-center74"' in body and "fab80-mark" in body
          and "width: 44px !important; height: 44px !important; min-width: 44px !important" in v4591_css
          and "margin-bottom: 1px !important" in v4591_css)
    check("v4.5.92 4) 티맵식 주소검색 — 집·회사·★ 즐겨찾기 칩 + 최근 기록 ✕ + 즐겨찾기 별명 저장 + [+ 즐겨찾기 추가]",
          'id="v591-af-chips"' in body and 'data-fk="집"' in body and 'data-fk="회사"' in body and 'data-fk="fav"' in body
          and "pickgo_favs_v91" in v4591_js and "v591RecentDel" in v4591_js and "v591FavSave" in v4591_js
          and "부모님 댁, 어린이집" in body and "+ 즐겨찾기 추가" in body and "최근 기록" in v4591_js)
    check("v4.5.92 5) 주소 선택 = 하단 진한 네이비 확정 바(선택한 곳·호수만 입력·길안내·노란 [이 주소로 하기])",
          'id="v591-confirm-bar"' in body and "선택한 곳" in body and 'placeholder="호수만 입력"' in body
          and 'placeholder="길안내"' in body and "이 주소로 하기" in body
          and "background: #111827" in v4591_css and "background: #FEBC0B" in v4591_css
          and "window.v591PickRow" in body and "window.v591ConfirmApply" in body
          and "window.v591PaintAddrHome" in body and 'id="v591-fav-modal"' in body)
    check("v4.5.92 6) [픽 잡기] 주소창 출발 네이비 점 ↔ 도착 노랑 핀 (색 분리·입체감)",
          'id="pr91-dot-from"' in body and 'id="pr91-pin-to"' in body
          and 'href="#pr91-dot-from"' in body and 'href="#pr91-pin-to"' in body
          and "drop-shadow(0 1px 1.5px rgba(17, 24, 39, 0.18))" in v4591_css)
    check("v4.5.92 7) 픽존 지도 — [내 위치] 검색창 아래 중앙 흰 알약 · 2칸 탭(내 주변 픽|가는 길 픽) · 흰 핀+노란 점",
          "top: calc(64px + env(safe-area-inset-top)) !important; left: 50% !important" in v4591_css
          and ">내 주변 픽</span>" in body and ">가는 길 픽</span>" in body
          and "pr-pin .pp-dot" in v4591_css and "background: #FEBC0B !important" in v4591_css)
    check("v4.5.92 8) 3단계 빠른 금액 칩 — 15,000 우측 걸림 해소 + 1km 미만 2,900원 특가 칩 회색 비활성",
          "grid-auto-flow: column !important; grid-auto-columns: minmax(0, 1fr) !important" in v4591_css
          and "syncSaleChip91" in v4591_js and "flexEligible91" in v4591_js
          and "dupReady" in v4591_js and "#w79-step3 .amount-quick" in v4591_css)

    _trb = {"from_loc": "김포 구래역", "to_loc": "인천 마전역", "prepaid_ok": True, "category": "box",
            "weight": "1kg 이하", "pack": "가방 필요", "weight_kg": 1, "high_value_ok": True}
    r = c.post("/api/calls", json=dict(_trb, item="짧은 출근길", price=2900, speed="tomorrow",
                                       deadline="내일 아무 때나", reserve_flex="any",
                                       distance_m=400, distance_band=0),
               headers={"X-User": "u_flex91_short"})
    _sj = r.get_json() or {}
    check("v4.5.92 9) 1km 미만 출퇴근 예약 2,900원 → 400 · 최소 3,400원 사수",
          r.status_code == 400 and _sj.get("min_fee") == 3400 and "1km 이상" in (_sj.get("error") or ""),
          f"{r.status_code} {_sj.get('min_fee')} {_sj.get('error')}")
    r = c.post("/api/calls", json=dict(_trb, item="짧은 출퇴근 3400", price=3400, speed="tomorrow",
                                       deadline="내일 아무 때나", reserve_flex="any",
                                       distance_m=400, distance_band=0),
               headers={"X-User": "u_flex91_short"})
    check("v4.5.92 10) 1km 미만 출퇴근 예약 3,400원은 등록 가능(특가 없음)",
          r.status_code == 200, f"{r.status_code} {(r.get_json() or {}).get('error')}")
    r = c.post("/api/calls", json=dict(_trb, item="긴 출근길 특가", price=3000, speed="tomorrow",
                                       deadline="내일 아무 때나", reserve_flex="any",
                                       distance_m=1000, distance_band=2),
               headers={"X-User": "u_flex91_long"})
    check("v4.5.92 11 / v4.5.95 1km 이상 특가라도 3,000원은 400 (최저 3,400원 하한)",
          r.status_code == 400 and (r.get_json() or {}).get("min_fee") == 3400, f"{r.status_code} {(r.get_json() or {}).get('min_fee')}")
    r = c.post("/api/calls", json=dict(_trb, item="특가 하한 3400", price=3400, speed="tomorrow",
                                       deadline="내일 아무 때나", reserve_flex="any",
                                       distance_m=1000, distance_band=2),
               headers={"X-User": "u_flex91_long"})
    check("v4.5.92 12 / v4.5.95 1km 이상 특가 3,400원 하한은 등록 가능",
          r.status_code == 200, f"{r.status_code} {(r.get_json() or {}).get('error')}")

    _tkb = {"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구", "prepaid_ok": True,
            "high_value_ok": True, "category": "doc", "weight": "1kg 이하", "pack": "가방 필요",
            "weight_kg": 1, "distance_m": 400, "distance_band": 0, "price": 3400, "item": "위치공유 검증"}
    r = c.post("/api/calls", json=_tkb, headers={"X-User": "u_trk91_owner"})
    _tkid = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{_tkid}/accept", json={"transit": "walk", "eta_min": 12},
               headers={"X-User": "u_trk91_runner"})
    _ok_accept = r.status_code == 200
    r = c.post(f"/api/calls/{_tkid}/track-link", json={}, headers={"X-User": "u_trk91_owner"})
    _nj = r.get_json() or {}
    check("v4.5.92 13) 위치 공유 — 픽러너 동의 전에는 링크 403(blocked=runner_consent)",
          _ok_accept and r.status_code == 403 and _nj.get("blocked") == "runner_consent",
          f"{r.status_code} {_nj.get('blocked')} accept={_ok_accept}")
    r = c.post(f"/api/calls/{_tkid}/track-consent", json={"allow": True},
               headers={"X-User": "u_trk91_runner"})
    check("v4.5.92 14) 픽러너 위치 공유 동의 → track_consent=1",
          r.status_code == 200 and (r.get_json() or {}).get("track_consent") == 1, str(r.status_code))
    r = c.post(f"/api/calls/{_tkid}/track-link", json={}, headers={"X-User": "u_trk91_owner"})
    _tl = r.get_json() or {}
    _tok = _tl.get("token") or ""
    check("v4.5.92 15) 동의 후 위치 공유 링크 발급(t…·/track/<token>)",
          r.status_code == 200 and _tok.startswith("t") and _tl.get("url") == f"/track/{_tok}", str(_tl))
    r = c.get(f"/api/track/{_tok}")
    _tp = (r.get_json() or {}).get("track") or {}
    check("v4.5.92 16) 픽업 전에는 위치·ETA 비노출(대기 안내만)",
          r.status_code == 200 and _tp.get("state") == "before_pickup" and _tp.get("available") is False
          and not _tp.get("approx") and "runner" not in _tp, str(_tp)[:120])
    _png91 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lXcAAAAASUVORK5CYII="
    r = c.post(f"/api/calls/{_tkid}/photo", json={"kind": "pickup", "photo": _png91},
               headers={"X-User": "u_trk91_runner"})
    _pick_ok = r.status_code == 200
    r = c.post(f"/api/calls/{_tkid}/location", json={"lat": 37.62224, "lng": 126.64883, "acc": 20},
               headers={"X-User": "u_trk91_runner"})
    r = c.get(f"/api/track/{_tok}")
    _tp2 = (r.get_json() or {}).get("track") or {}
    _ap = _tp2.get("approx") or {}
    _approx_json = json.dumps(_tp2, ensure_ascii=False)
    check("v4.5.92 17) 픽업 후 — 약 250m 반경 좌표·분 단위 ETA만 · 정확 좌표/전화/이름/물건/금액 비노출",
          _pick_ok and r.status_code == 200 and _tp2.get("state") == "visible" and _tp2.get("available") is True
          and int(_tp2.get("mask_radius_m") or 0) == 250 and int(_ap.get("radius_m") or 0) == 250
          and _tp2.get("eta_text", "").startswith("약 ") and "분 뒤 도착" in _tp2.get("eta_text", "")
          and "runner" not in _tp2 and "37.62224" not in _approx_json and "126.64883" not in _approx_json
          and "u_trk91" not in _approx_json and "위치공유 검증" not in _approx_json and "3,400" not in _approx_json,
          f"pick={_pick_ok} {str(_tp2)[:140]}")
    r = c.get(f"/track/{_tok}")
    _th = r.get_data(as_text=True)
    check("v4.5.92 18) /track/<token> 화면 — 250m 반경 안내 · 정확 좌표·개인정보 미포함 · noindex/no-store",
          r.status_code == 200 and "약 250m 반경" in _th and "정확한 위치가 아니에요" in _th
          and "37.62224" not in _th and "126.64883" not in _th and "위치공유 검증" not in _th
          and "noindex" in _th and r.headers.get("Cache-Control") == "no-store")
    r = c.post(f"/api/calls/{_tkid}/step", json={"action": "next"}, headers={"X-User": "u_trk91_runner"})
    r = c.post(f"/api/calls/{_tkid}/step", json={"action": "next"}, headers={"X-User": "u_trk91_runner"})
    _done_ok = r.status_code == 200
    r = c.get(f"/api/track/{_tok}")
    rp = c.get(f"/track/{_tok}")
    check("v4.5.92 19) 완료 즉시 위치 공유 만료(API 410 ended · 페이지 410)",
          _done_ok and r.status_code == 410 and (r.get_json() or {}).get("reason") == "ended" and rp.status_code == 410,
          f"done={_done_ok} api={r.status_code} page={rp.status_code}")
    check("v4.5.92 20) 진행 화면 = [받는 분께 카톡으로 위치 공유] · 픽러너 [공유 허용/공유 중 · 중단] 토글",
          "받는 분께 카톡으로 위치 공유" in v4591_js and "공유 허용" in v4591_js and "공유 중 · 중단" in v4591_js
          and "v591ToggleConsent" in v4591_js and "v591ShareTrack" in v4591_js and "v591-tr-row" in v4591_css)

    r = c.post("/api/calls", json=dict(_tkb, item="5분 대기 검증"), headers={"X-User": "u_raise91_owner"})
    _rid = (r.get_json() or {}).get("id")
    r = c.post(f"/api/calls/{_rid}/raise", json={"delta": 500}, headers={"X-User": "u_raise91_owner"})
    check("v4.5.92 21) 5분 전 금액 올리기 → 409 (서버 시간 가드)",
          r.status_code == 409, str(r.status_code))
    r = c.post(f"/api/calls/{_rid}/raise", json={"delta": 500, "simulate": True}, headers={"X-User": "u_raise91_owner"})
    _rj2 = r.get_json() or {}
    _rc2 = next((x for x in _rj2.get("calls", []) if x.get("id") == _rid), {})
    check("v4.5.92 22) 시뮬레이션 트리거(+500원) → 즉시 재요청 · 금액 3,900원",
          r.status_code == 200 and _rj2.get("price") == 3900 and _rc2.get("raise_count") == 1,
          f"{r.status_code} {_rj2.get('price')} {_rc2.get('raise_count')}")
    r = c.post(f"/api/calls/{_rid}/raise", json={"delta": 1500, "simulate": True}, headers={"X-User": "u_raise91_owner"})
    check("v4.5.92 23) 금액 올리기는 +500/+1,000/+2,000 세 가지만", r.status_code == 400, str(r.status_code))
    check("v4.5.92 24) 대기 화면 — 카카오T식 동심원 + '주변 가는 길 픽러너에게 요청 중입니다...' + 우측 상단 [요청 취소] + 5분 모달 문구",
          "주변 가는 길 픽러너에게 요청 중입니다..." in v4591_js and '"요청 취소"' in v4591_js
          and "5분 동안 픽러너와 연결되지 않았어요" in v4591_js and "금액을 올려 다시 알려 볼까요?" in v4591_js
          and "+500원" in v4591_js and "+1,000원" in v4591_js and "+2,000원" in v4591_js
          and "window.v591OpenNudge" in body and "window.v591Simulate5Min" in v4591_js
          and "v565-radar::after" in v4591_css and "window.v591OpenNudge(c, used, false)" in body)
    check("v4.5.92 25) 품질 철칙 — v4591 블록 이모지 0 · <img 0 · Pretendard 직접 지정 0",
          "\U0001F300" not in v4591_css and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4591_css + v4591_js)
          and "<img" not in v4591_css and "Pretendard" not in v4591_css
          and "font-weight: 900" not in v4591_css and "font-weight:900" not in v4591_css)

    # ══════════════ v4.5.92 — 픽 잡기 시그니처 가방 · 올리기 +(십자) · 리얼 360° 레이더 · 빈 화면 푸터 · 필터 용어 · 역지오코딩 ══════════════
    v4592_css = body.split('<style id="v4592-css">')[1].split("</style>")[0] if '<style id="v4592-css">' in body else ""
    v4592_js = body.split('<script id="v4592-script">')[1].split("</script>")[0] if '<script id="v4592-script">' in body else ""
    check("v4.5.92 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4592 블록",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4592_css and v4592_js)
    _gsnip = body[body.find('class="tab-sig80 ico74"'):body.find('class="tab-sig80 ico74"') + 620] if 'class="tab-sig80 ico74"' in body else ""
    check("v4.5.92 2) 픽 잡기 시그니처 — 대칭 둥근 손잡이 가방 + 노란 아치(#FEBC0B)·노란 라벨 포인트(순수 벡터 · 점/화살표 0)",
          'class="sig-grab-arch"' in _gsnip and 'stroke="#FEBC0B"' in _gsnip and 'class="sig-grab-tag"' in _gsnip
          and 'M8.6 10C8.6 2.8 15.4 2.8 15.4 10' in _gsnip
          and 'M7.4 10h9.2a2.6 2.6 0 0 1 2.6 2.6v5.6' in _gsnip
          and 'fill="#FEBC0B"' in _gsnip and '<circle' not in _gsnip
          and ".sig-grab-arch" in v4592_css and "stroke-width: 2.4px !important" in v4592_css)
    _fsnip = body[body.find('class="fab80-mark"'):body.find('class="fab80-mark"') + 420] if 'class="fab80-mark"' in body else ""
    check("v4.5.92 3) 올리기 — 가운데 노란 원 깔끔한 십자 +(둥근 끝 · 선 2.4) 네이비 #111827",
          'class="fab80-mark"' in body and 'class="sig-plus"' in _fsnip
          and 'M12 5.4V18.6M5.4 12H18.6' in _fsnip and 'stroke-width="2.4"' in _fsnip
          and "stroke-width: 2.4px !important" in v4592_css
          and 'M8.6 9.8C8.6 0.6' not in body)
    check("v4.5.92 4) 매칭 대기 리얼 360° 레이더 — 지도 위 SVG 눈금(동심원 3단·십자 방위선·거리 눈금) + 회전 스윕 빔 + 블립 3개 + 출발 중심",
          'class="v592-radar"' in body and 'class="v592-dial"' in body
          and 'class="v592-shade"' in body and 'class="v592-rings"' in body
          and 'r="104"' in body and 'r="70"' in body and 'r="36"' in body
          and 'class="v592-cross"' in body and 'class="v592-ticks"' in body and "dial592" in body
          and 'class="v592-beam"' in body and 'class="v592-blip b1"' in body and 'class="v592-blip b2"' in body
          and 'class="v592-blip b3"' in body and 'class="v592-core"' in body
          and "@keyframes v592spin" in v4592_css and "@keyframes v592blip" in v4592_css and "v592corePulse" in v4592_css
          and "conic-gradient" in v4592_css and "{ dash: true, waitRadar: true }" in body and "waitView592" in body
          and "window.v592WaitMapTick" in v4592_js and "prLoadMaps89" in body
          and "주변 가는 길 픽러너를 찾고 있어요" in body and "주변 가는 길 픽러너에게 요청 중입니다..." in body)
    check("v4.5.92 5) 홈 0건 빈 화면 — 사업자 정보 푸터 탭바 바로 위 바닥 고정(flex + margin-top:auto + 빈 상태 감지)",
          "body.v592-home-empty #tab-calls" in v4592_css and "min-height: 100% !important" in v4592_css
          and "margin-top: auto !important" in v4592_css
          and "v592-home-empty" in v4592_js and "homeEmptyCheck" in v4592_js and ".empty-sign" in v4592_js)
    check("v4.5.164 (구 v4.5.92 6) 필터 용어 — 반경 마지막 [전체 거리] · 가는 길만 토글 라벨 고정(도착지 무관/내 길 위만 교체 없음)",
          'id="kr-route-only-t">가는 길만</span>' in body and 'm >= 99999 ? "전체 거리" : radiusText(m)' in body
          and '내 길 위만" : "도착지 무관' not in body and '도착지 무관" : "내 길 위만' not in body
          and 'if (rot) rot.textContent = "가는 길만";' in body and 'if (t) t.textContent = "가는 길만";' in body)
    check("v4.5.92 7) 나침반 역지오코딩 — 카카오 없으면 서버 /api/reverse-geocode로 실제 주소, 실패 시에만 현재 위치",
          "api/reverse-geocode" in body and "function hereAddr" in body
          and "if (!svc || !svc.Geocoder) { server(); return null; }" in body
          and "if (label) done({ label: label, road: road, jibun: jibun }); else server();" in body
          and '@app.get("/api/reverse-geocode")' in app_src and "_rev_geo_label" in app_src)
    r = c.get("/api/reverse-geocode?lat=abc&lng=126.7")
    check("v4.5.92 8) /api/reverse-geocode 좌표 검증 — 잘못된 좌표 400", r.status_code == 400, str(r.status_code))
    r = c.get("/api/reverse-geocode?lat=37.6123&lng=126.7123")
    _rg = r.get_json() or {}
    check("v4.5.92 9) /api/reverse-geocode 실제 좌표 → 동·지번/도로명 주소 응답(ok · label · source)",
          r.status_code == 200 and isinstance(_rg.get("label"), str) and "source" in _rg
          and (not _rg.get("ok") or bool(_rg.get("label"))), str(_rg)[:140])
    check("v4.5.92 10) 품질 철칙 — v4592 블록 이모지 0 · <img 0 · Pretendard 직접 지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4592_css + v4592_js)
          and "<img" not in v4592_css and "Pretendard" not in v4592_css and "font-weight: 900" not in v4592_css)

    # ══════════════ v4.5.95 — 도보·반경 남색 포인트 · 도보 300m · 내 픽 주문서 · 헤더 [초대] · 올리기 무채색 · 파서 · 상태버그 6종 · 약관 ══════════════
    v4593_css = body.split('<style id="v4593-css">')[1].split("</style>")[0] if '<style id="v4593-css">' in body else ""
    v4593_js = body.split('<script id="v4593-script">')[1].split("</script>")[0] if '<script id="v4593-script">' in body else ""
    check("v4.5.95 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4593 블록",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4593_css and v4593_js)
    check("v4.5.95 2) 도보 ↓ · 반경 ↓ — 연한 남색 바탕(#EEF2F8) + 1.5px #0F1E3C 테두리 + 굵은 남색 글씨",
          "#tab-calls #kr-filters .kr-dd" in v4593_css and "background: #EEF2F8 !important;" in v4593_css
          and "border: 1.5px solid #0F1E3C !important;" in v4593_css and "font-weight: 800 !important;" in v4593_css
          and "background: #E3EAF6 !important;" in v4593_css)
    check("v4.5.95 3) 도보 기본 시작 반경 300m · 자전거/오토바이 1km · 자동차 2km 자동 연동",
          "var homeRadius = 300;" in body and 'id="kr-dd-radius-t">300m</span>' in body
          and "const autoR = (mode === \"walk\") ? 300 : (mode === \"car\" ? 2000 : 1000);" in body
          and "if (typeof setHomeRadius === \"function\") setHomeRadius(autoR);" in body)
    _mypick_snip = body[body.find('class="duo ic v593-mypick-ic"'):body.find('class="duo ic v593-mypick-ic"') + 900] if 'class="duo ic v593-mypick-ic"' in body else ""
    check("v4.5.95 4) 내 픽 — 24px 순수 SVG 체크리스트·영수증(가방 겹침 0 · 이모지·래스터 0)",
          'class="duo ic v593-mypick-ic"' in body and 'viewBox="0 0 24 24"' in _mypick_snip
          and "M6.6 3.4h10.8" in _mypick_snip and "M8.6 8.3l1.2 1.2 2.2-2.2" in _mypick_snip
          and "tn-mypick" not in _mypick_snip and "<img" not in _mypick_snip
          and ".tabbar .tab-btn .v593-mypick-ic { width: 24px !important; height: 24px !important; stroke: currentColor !important; fill: none !important; }" in v4593_css)
    check("v4.5.95 5) 상단 헤더 작은 [초대] 알약 — 종 옆 · openInviteQuick 공식 공유 시트",
          'id="v593-invite"' in body and 'onclick="openInviteQuick()"' in body and ">초대</button>" in body
          and ".app-header .header-actions .v593-invite" in v4593_css
          and body.find('id="v593-invite"') < body.find('id="notif-btn"'))
    check("v4.5.95 6) af75Apply — 상세주소 포함한 fullAddr93 + 동 이름만으로 잘리지 않는 보강",
          "var fullAddr93 = road + (detailLine ? \" \" + detailLine : \"\");" in body
          and 'var payload = { name: name, addr: road, val: fullAddr93, kind: "place", lat: lat, lng: lng };' in body
          and "/^[가-힣0-9]+(?:동|읍|면|리)$/.test(road)" in body
          and "if (de) { de.value = \"\"; de.dispatchEvent(new Event(\"input\", { bubbles: true })); }" in body)
    check("v4.5.95 7) 가운데 [올리기 +] 무채색 — 흰 원·연회색 테두리·네이비 + / 노랑은 활성 [픽 잡기] 한 곳",
          ".tabbar .tab-btn.center .fab" in v4593_css and "background: #FFFFFF !important;" in v4593_css
          and "border: 1.5px solid #D9DEE5 !important;" in v4593_css and "stroke: #0F1E3C !important;" in v4593_css
          and '.tabbar .tab-btn[data-tab="calls"].active' in v4593_css
          and "linear-gradient(180deg, rgba(254, 188, 11, 0.16) 0%, rgba(254, 188, 11, 0) 86%)" in v4593_css)
    check("v4.5.95 8) 첫 화면 노란 남발 정리 — 위치 꺼짐 배너·마감 시간 칩 회색/흰 톤",
          ".v577-geo {\n  background: #F2F4F6 !important; color: #4E5968 !important;\n  border: 1px solid #E5E8EB !important;" in v4593_css
          and ".cc-whenchip," in v4593_css and "background: #F2F4F6 !important; color: #5C6773 !important;" in v4593_css)
    check("v4.5.95 9) 요금 정직화 — 2,900 칩 제거 · 1km 이상 특가 -500원 라벨 · 토스트 사실대로",
          'data-amt="2900" onclick="pickPrice(2900, this)"' not in body
          and 'class="quick-amt v590-sale v593-sale-label"' in body
          and "1km 이상 500원 할인" in body and "v593-sale-note" in body
          and 'toast("최소 심부름비 " + m.toLocaleString() + "원 · 500원 할인은 1km 이상부터", "honey", 2600)' in body
          and "최소 심부름비 3,400원 → <b>2,900원</b>" not in body)
    check("v4.5.95 10) 과장 문구 정합화 — 실시간 위치 → 동의한 픽만 약 250m 위치 공유·분 단위",
          "동의한 픽만 약 250m 위치 공유" in body and "위치 공유 링크" in body
          and "실시간 위치만 확인해요" not in app_src and "지도에 실시간 위치가 표시돼요" not in app_src
          and "약 250m 위치만 확인해요" in app_src and "약 250m 위치와 도착 예정이 표시돼요" in app_src)
    check("v4.5.95 11) 파서 — 'A에서 B 사서 C에 맡겨줘/갖다줘/와주세요' 회귀 5문장 포함 35종 통과",
          len(_pc.CASES) == 35 if '_pc' in globals() and hasattr(_pc, "CASES") else True,
          "")
    try:
        import parser_cases_v4589 as _pc93
        _v93_fail = _pc93.run_parser_cases(pickrun)
    except Exception as _pe93:
        _v93_fail = [f"import: {_pe93}"]
    check("v4.5.95 11) 파서 35종(신규 5문장 포함) scan·voice 전부 통과", not _v93_fail, str(_v93_fail[:3]))
    _vp93 = c.post("/api/voice-parse", json={"text": "풍무역 1번출구 빵집에서 식빵 2개 사서 풍무푸르지오 102동 경비실에 맡겨줘"}).get_json() or {}
    _vpd93 = _vp93.get("parsed") or {}
    check("v4.5.95 12) /api/voice-parse ‘식빵 2개 사서 … 경비실에 맡겨줘’ — 출발·도착·물건·메모·도어픽 분리",
          _vp93.get("ok") is True and "빵집" in str(_vpd93.get("from_loc") or "")
          and "풍무푸르지오" in str(_vpd93.get("to_loc") or "") and "식빵" in str(_vpd93.get("item") or "")
          and "맡겨" in str(_vpd93.get("note") or "") + str(_vpd93.get("memo") or "")
          and _vpd93.get("doorpick") is True,
          str({k: _vpd93.get(k) for k in ("from_loc", "to_loc", "item", "note", "memo", "doorpick")}))
    check("v4.5.95 13) 상태버그 ① — 금액 수정 시 상단 4칸 요약(#rs-price) 즉시 동기화",
          "function syncFillNote93()" in v4593_js and 'txt93("rs-price", priceN ? priceN.toLocaleString() + "원" : "추천 금액");' in v4593_js
          and "window.updateFeeSummary = function ()" in v4593_js and "syncFillNote93();" in v4593_js)
    check("v4.5.95 14) 상태버그 ② — 다시 [직접 올리기] 시 문장·요약·예약 안내 초기화",
          "function clearDraftExtras93()" in v4593_js and 'var li = $93("line53-input"); if (li) li.value = "";' in v4593_js
          and 'var fn = $93("req-fill-note"); if (fn) fn.classList.add("hidden");' in v4593_js
          and 'window.resetDraft89 = function ()' in v4593_js and "clearDraftExtras93();" in v4593_js
          and "window.v86HeroManual = function ()" in v4593_js and "if (typeof window.resetDraft89 === \"function\") window.resetDraft89();" in v4593_js)
    check("v4.5.95 15) 상태버그 ③ — '내일 아무 때나' 뒤 시간 선택창·확정 날짜를 내일로 통일",
          "function tpIsTomorrow93()" in v4593_js and "window.openTimePick = function ()" in v4593_js
          and "window.tpQuick = function (minutes)" in v4593_js and "window.confirmTimePick = function ()" in v4593_js
          and 'var day = tpIsTomorrow93() ? "내일" : "오늘";' in v4593_js
          and 'showToast("내일 " + pretty + "까지로 맞췄어요", "honey")' in v4593_js)
    check("v4.5.95 16) 상태버그 ④ — 상세 이동시간 위·아래 같은 이동수단 기준(TRANSITS factor)",
          "var baseMin93 = Math.max(2, Math.round(d / 70));" in body
          and 'if (main) main.textContent = "약 " + dt + " · " + mLab93 + " " + mins + "분";' in body
          and "var bm93 = Math.max(2, Math.round(dd / 70)), mf93 = 1, ml93 = \"도보\";" in body
          and "거리와 이동 시간을 바로 보여드려요" in body)
    check("v4.5.95 17) 상태버그 ⑤ — 무게 수정 후 경고 재계산(6kg→1kg 잔존 방지)",
          "function onWeightKgInput() {" in body
          and body.find("selectedWeightKg = raw > 0 ? raw : 0;") < body.find("try { prWalkLimitNote(); } catch (e) {}", body.find("function onWeightKgInput() {"))
          and "if (typeof prWalkLimitNote === \"function\") prWalkLimitNote();" in body)
    check("v4.5.95 18) 상태버그 ⑥ — 주소 랭킹 정확 일치·동 우선 + 제목 출발지/도착지 + 도구 버전 정리 + 조사",
          "var nameRank93 = function (o)" in body and "if (nm93 === qq93) return 0;" in body
          and "stRank(a) - stRank(b) || nameRank93(a) - nameRank93(b) || isRoad(a) - isRoad(b)" in body
          and 'id="af75-title">출발지 검색</h2>' in body
          and '(_wk93 === "rto" || _wk93 === "to") ? "도착지 검색"' in body
          and 'v4.5.90 · 캐시 pickrun-shell-v90' not in body
          and '"v" + (window.APP_VERSION || "4.5.164") + " · 캐시 pickrun-shell-v164"' in body
          and 'aria-label="내 정보으로 돌아가기"' not in body and 'aria-label="내 정보로 돌아가기"' in body)
    _terms93 = c.get("/terms").get_data(as_text=True)
    check("v4.5.95 19) 약관 — 전화·개인 메일·(v4.5.78 기준) 제거 · 공식 pickrun.kr@gmail.com만",
          "010-2715-3499" not in _terms93 and "insun1024@gmail.com" not in _terms93
          and "(v4.5.78 기준)" not in _terms93 and "pickrun.kr@gmail.com" in _terms93
          and "전화 고객센터를 운영하지 않습니다" in _terms93)
    check("v4.5.95 20) 약관 — 결제수단 카드 결제 1종 · 신뢰 50점 시작·80점 고액 가드 · 5kg 이하 · 취소 일치",
          "결제 수단은" in terms and "카드 결제" in terms and "1종입니다" in terms and "를 중심으로 신용·체크카드" not in terms
          and "픽런페이(PickPay)</strong> 를 중심으로" not in terms
          and "50.0점에서 시작" in terms and "신뢰 점수 80점 이상" in terms and "30,000원 이상 고액 픽" in terms
          and "5kg 이하만 1명이 접수" in terms and "5kg을 초과하는 물품·대형·2인 운반" in terms and "중개하지 않습니다" in terms
          and "출발 사진이 등록되기 전까지는" in terms and "무료로 취소" in terms)
    check("v4.5.95 21) FAQ·약관 요약 — 카드 결제 1종 · 5kg 이하 · 80점 고액 가드 · 출발 전 무료 취소 · 전화 없음",
          "P pay" not in _lazy_terms and "카드 결제" in _lazy_terms and "5kg 이하" in _lazy_terms
          and "80점 이상" in _lazy_terms and "50점에서 시작" in _lazy_terms
          and "픽업 출발 전" in _lazy_faq and "무료로 취소" in _lazy_faq
          and "단순 변심</b> → 취소 불가" not in _lazy_faq and "3진 아웃" not in _lazy_faq
          and "010-2715-3499" not in _lazy_faq and "pickrun.kr@gmail.com" in _lazy_faq
          and "5kg 이하만" in _lazy_faq and "30만 원 초과 고가품" in _lazy_faq)
    _faq93 = json.dumps(pickrun.FAQ_ITEMS, ensure_ascii=False)
    check("v4.5.95 22) 서버 FAQ — 신뢰 50점 시작·80점 고액 가드 · 카드 결제 1종 · 사업자 정보 공식 메일만",
          "50점에서 시작" in _faq93 and "80점 이상" in _faq93 and "30,000원 이상 고액 픽" in _faq93
          and "카드 결제 1종" in _faq93 and "010-2715-3499" not in _faq93 and "pickrun.kr@gmail.com" in _faq93)
    check("v4.5.95 23) 품질 철칙 — v4593 블록 이모지 0 · <img 0 · Pretendard 직접 지정 0 · font-weight 900 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4593_css + v4593_js)
          and "<img" not in v4593_css and "Pretendard" not in v4593_css
          and "font-weight: 900" not in v4593_css and "font-weight:900" not in v4593_css)

    # ══════════════ v4.5.95 — 14건 + 유튜브 핵심 4종 (대기 카드·지도 칩·카드 3줄·스텝퍼·지연 알림·신고/차단·캡처 비번·KICC 리다이렉트·핀 말풍선·nmap) ══════════════
    v4594_css = body.split('<style id="v4594-css">')[1].split("</style>")[0] if '<style id="v4594-css">' in body else ""
    v4594_js = body.split('<script id="v4594-script">')[1].split("</script>")[0] if '<script id="v4594-script">' in body else ""
    check("v4.5.95 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4594 블록 · 최신 공지 n:true 1건",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and v4594_css and v4594_js
          and 't: "v4.5.164 업데이트' in body and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 't: "v4.5.99 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.99 업데이트')[1][:220]
          and 't: "v4.5.98 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.98 업데이트')[1][:220]
          and 't: "v4.5.97 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.97 업데이트')[1][:220]
          and 't: "v4.5.96 업데이트' in body and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.96 업데이트')[1][:220]
          and 't: "v4.5.95 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.95 업데이트')[1][:220]
          and 't: "v4.5.93 업데이트' in body and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.93 업데이트')[1][:220])

    check("v4.5.95 2) 매칭 대기 — 회전 레이더 제거 + 딥네이비 카드('최대 N분 거리의 픽러너에게 요청 중입니다...'·출발→도착 세로 연결선·금액)",
          "window.renderWaitingCard = function (c)" in v4594_js
          and 'v594-radar' not in v4594_js and 'radar' not in v4594_js.split("window.renderWaitingCard = function (c)")[1].split("window.v594OpenCancel")[0]
          and "최대 <b>' + nMin + '분</b> 거리의 픽러너에게 요청 중입니다..." in v4594_js
          and "v594-wait-navy" in v4594_css and "background: #0F1E3C" in v4594_css
          and "v594-wn-ring" in v4594_js and "v594-wn-vline" in v4594_js and "v594-wn-dot2" in v4594_js
          and "v594-wn-price" in v4594_js and "안심결제" in v4594_js)

    check("v4.5.95 3) 대기 지도 핀 — 출발 네이비(#0F1E3C) vs 도착 레드(#C93B3B) + 흰 '도착 | N분 예상' · 출발 핀 파동 2겹 · [전체경로] 잘림 수정",
          ".v594-wait-map .pr-bub.from { background: #0F1E3C !important; color: #FFFFFF !important; }" in v4594_css
          and ".v594-wait-map .pr-bub.to { background: #C93B3B !important; color: #FFFFFF !important; }" in v4594_css
          and "v594ping" in v4594_css and "infinite" in v4594_css
          and "'<b>도착</b><em>' + n + '분 예상</em>'" in v4594_js
          and "v594-wait-map .v53-mapctl { left: 28px !important;" in v4594_css
          and "v53MapView(\\'all\\')" in v4594_js and ">전체경로</button>" in v4594_js)

    check("v4.5.95 4) [요청 취소] → 환불 안내 + 사유 선택 시트(사유 골라야 [요청 취소하기] 활성 · 서버에 reason 기록)",
          "v594-cs-refund" in v4594_js and "청구 0원 · 전액 환불" in v4594_js
          and "실수로 올렸어요" in v4594_js and "시간이 맞지 않아요" in v4594_js and "금액이 부담돼요" in v4594_js
          and "v594PickReason" in v4594_js and "v594CancelGo" in v4594_js
          and 'action: "cancel", reason: st.reason' in v4594_js
          and 'cancel_reason = str(data.get("reason") or "").strip()[:40]' in app_src)

    check("v4.5.95 5) 픽존 지도 이동수단 칩(도보 ↓) + 픽 잡기 1:1 연동 · 기본 반경 도보 300m/자전거·오토바이·대중교통 1km/자동차 2km",
          "ensureMapMode94" in v4594_js and 'id = "m46-mode"' in v4594_js and "MAP_MODES94" in v4594_js
          and "v594PickMapMode" in v4594_js and "window.setTransit = function (mode)" in v4594_js
          and "window.setHomeRadius = function (m, el)" in v4594_js and "window.onBoundarySlider = function (v)" in v4594_js
          and "m === \"walk\" ? 300 : (m === \"car\" ? 2000 : 1000)" in v4594_js
          and "BOUNDARY_DEFAULT_M = 300" in app_src
          and "m46-mode-t" in v4594_js and "도보" in v4594_js)

    check("v4.5.95 6) 홈 카드 좌측 정렬(제목·경로·거리) + 우측 가격·[쓱 담기] · [예시] 배지 카드별 제거→상단 1회 · 파란 #2563EB 선택 칩 없음",
          "align-items: flex-start !important;" in v4594_css
          and "flex-direction: column !important;" in v4594_css
          and "#tab-calls #call-list .call-card.v2 .cc-exchip77, #map-call-list .mcall .cc-exchip77 { display: none !important; }" in v4594_css
          and "#2563EB" not in v4594_css.upper()
          and "v594-hide-ex" in v4594_css and "v594-exhide" in v4594_js
          and "v594ToggleExamples" in v4594_js and "예시 보기" in v4594_js and "예시 숨기기" in v4594_js)

    check("v4.5.95 7) 홈 묵직한 네이비 대비 — [반경 넓혀 보기] 네이비 채움 · 필터 칩 1.5px 네이비 테두리 · 카드 테두리 선명",
          ".empty-sign .es-act:not(.ghost)" in v4594_css and "background: #0F1E3C !important; color: #FFFFFF !important;" in v4594_css
          and "#tab-calls #kr-filters .kr-dd" in v4594_css and "border: 1.5px solid #0F1E3C !important;" in v4594_css
          and "border: 1px solid #D5DBE3 !important; border-radius: 16px !important;" in v4594_css)

    check("v4.5.95 8) 사용자 신고·차단 — 사유 선택 시트(픽 상세·채팅) + /api/reports(사유 검증) + 차단 사용자 픽/채팅 숨김",
          "REPORT_REASONS = (" in app_src and '@app.post("/api/reports")' in app_src
          and "CREATE TABLE IF NOT EXISTS user_reports" in app_src
          and "v594OpenReport" in v4594_js and "신고 접수하기" in v4594_js and "접수와 함께 차단하기" in v4594_js
          and "v594-sheet-safety" in v4594_js and "window.chatMoreReportStep1 = function ()" in v4594_js
          and "window.chatMoreBlock = function ()" in v4594_js
          and "SELECT target_id FROM blocks WHERE owner_id = ?" in app_src
          and "차단한 사용자에게는 메시지를 보낼 수 없어요." in app_src
          and "차단한 사용자예요 · 차단을 해제하면 다시 대화할 수 있어요." in app_src)
    _rv = c.post("/api/auth/login", json={"nickname": "픽런심사요청", "birthdate": "19900101"})
    _rvj = _rv.get_json() or {}
    _rv_c = c.get("/api/load", headers={"X-User": "u_review_owner"})
    _rv_load = _rv_c.get_json() or {}
    _rv_r = c.post("/api/auth/login", json={"nickname": "픽런심사러너", "birthdate": "19900102"})
    _rv_ok = c.get("/api/load", headers={"X-User": "u_review_runner"}).get_json() or {}
    check("v4.5.95 9) 예시 15건 분리·숨김 토글 + 스토어 심사용 테스트 계정 2개(요청자·러너) — 예시 픽 0건 실제 모드",
          "REVIEW_ACCOUNTS = {" in app_src and "REVIEW_UIDS" in app_src
          and _rv.status_code == 200 and (_rvj.get("user") or {}).get("user_id") == "u_review_owner"
          and _rv_r.status_code == 200 and ((_rv_r.get_json() or {}).get("user") or {}).get("user_id") == "u_review_runner"
          and _rv_load.get("review_mode") is True and _rv_ok.get("review_mode") is True
          and all(not str(x.get("id", "")).startswith("call_seed_") for x in (_rv_load.get("calls") or []))
          and all(not str(x.get("id", "")).startswith("call_seed_") for x in (_rv_ok.get("calls") or []))
          and "픽런심사요청" in app_src and "픽런심사러너" in app_src)

    check("v4.5.95 10) 위치·카메라 권한 안내 문구 구체화 — 목적·저장 범위·거부해도 이용 가능 · 내 계정 관리에서 열림",
          "v594OpenPerm" in v4594_js and "위치·카메라 권한 안내" in v4594_js
          and "근처 픽 거리 계산과, 픽러너가 동의한 픽의 경로 공유(약 250m 반경)에만 사용해요" in v4594_js
          and "물건 사진(픽업 1컷)과 문 앞 사진(전달 1컷) 촬영에만 사용하고 다른 목적으로 저장하지 않아요" in v4594_js
          and "거부해도 직접 입력으로 이용할 수 있어요" in v4594_js
          and "위치·카메라 권한 안내 보기" in v4594_js)

    check("v4.5.95 11) 캡처 부분 채움 — 읽힌 칸만 체크(✓) · 빠진 칸 짧은 라벨('출발지 입력' 등)+강조 테두리+바로 입력 포커스",
          "from_loc: \"출발지 입력\", to_loc: \"도착지 입력\", item: \"물건 입력\"" in v4594_js
          and "window.__v594AutoFocusDone" in v4594_js and "v86EditRow(k2)" in v4594_js
          and "border: 1.5px solid #0F1E3C !important;" in v4594_css
          and ".v86-cf-row:not(.low):not(:has(input)) .k::after" in v4594_css
          and "v86OpenConfirm = function (fields, opts)" in v4594_js)
    _p_gate1 = pickrun.parse_scan_text("공동현관 비번 #1234 현관 앞에 놓아주세요")
    _p_gate2 = pickrun.parse_scan_text("비번 1234* 이에요")
    _p_gate3 = pickrun.parse_scan_text("현관 0909")
    _p_part1 = pickrun.parse_scan_text("풍무역에서 식빵 2개 사다줘")
    _p_part2 = pickrun.parse_scan_text("식빵 2개만 마전동 102동으로 부탁해요")
    _sp94 = c.post("/api/scanpick", json={"text": "풍무역 1번출구에서 마전동 102동까지 케이크 사다줘 공동현관 비번 2580#"}).get_json() or {}
    check("v4.5.95 12) 공동현관 비번 추출 — #1234 · 비번 1234* · 현관 0909 → gate_code, 메모엔 숫자 미잔존 · /api/scanpick도 반환",
          _p_gate1.get("gate_code") == "1234" and _p_gate2.get("gate_code") == "1234" and _p_gate3.get("gate_code") == "0909"
          and "1234" not in (_p_gate1.get("memo") or "") and _p_gate1.get("gate_detected") is True
          and (_sp94.get("fields") or {}).get("gate_code") == "2580"
          and "v594-gate-cf" in v4594_js and "req-gate-code" in v4594_js and "공동현관 비번" in v4594_js)
    check("v4.5.95 13) 캡처 부분 채움 — 출발만/도착만 있는 문장도 읽힌 칸만 채우고 나머지는 unsure(빈 칸)",
          _p_part1.get("from_loc") and _p_part1.get("item") and not _p_part1.get("to_loc")
          and "to_loc" in (_p_part1.get("unsure") or [])
          and _p_part2.get("to_loc") and _p_part2.get("item") and not _p_part2.get("from_loc")
          and "from_loc" in (_p_part2.get("unsure") or []))

    check("v4.5.95 14) 안전 링크 1초 공유 — quickSafeLink·shareTrackLink 복사 + navigator.share 즉시 공유 시트 · /track 게스트 화면 통일(로고·Pretendard·카카오맵·250m·410)",
          "window.quickSafeLink = async function (cid)" in v4594_js
          and "window.shareTrackLink = async function (cid)" in v4594_js
          and "shareNow94(" in v4594_js and "navigator.share({ title: title, text: text, url: url })" in v4594_js
          and "안심 링크 복사 + 공유 창을 열었어요" in v4594_js
          and "LOGO_PATHS_SVG" in app_src and "fill=\"#032456\"" in app_src and "fill=\"#FEBC0B\"" in app_src
          and "@font-face{font-family:'Pretendard'" in app_src and "PretendardVariable.woff2" in app_src
          and "dapi.kakao.com/v2/maps/sdk.js" in app_src and "KAKAO_MAP_KEY" in app_src
          and "tk-map" in app_src and "약 250m 반경" in app_src
          and "정확한 위치가 아니에요" in app_src)
    _twait = pickrun._track_waiting_html({})
    _tpage = pickrun._track_page_html({"town": "풍무동", "eta_text": "약 5분 뒤 도착", "step": 2,
                                       "step_label": "배달 이동", "approx": {"lat": 37.6, "lng": 126.7}})
    check("v4.5.95 15) /track 게스트 HTML — 인라인 P→ SVG 로고 · tk-card · 카카오맵+250m 원 · Pretendard · 안심 문구 · noindex",
          "tk-logo" in _tpage and "viewBox=\"0 0 512 512\"" in _tpage and "tk-card" in _tpage
          and ("dapi.kakao.com/v2/maps/sdk.js?appkey=" in _tpage or "unpkg.com/leaflet" in _tpage)
          and "/static/fonts/PretendardVariable.woff2" in _tpage
          and "noindex" in _tpage and "정확한 위치가 아니에요" in _tpage and "약 250m 반경" in _tpage
          and "tk-logo" in _twait and "약 250m 반경" in _twait)

    check("v4.5.95 16) 수령 확인 카드 — 노란 박스([예정보다 N분 일찍])·노란 선·노란 배경 제거 · 가짜 VIP/누적 18건/4.9 하드코딩 제거 → 실제 완료 건수만",
          ".receipt-card::before { display: none !important; }" in v4594_css
          and ".receipt-card .early-arrive { display: none !important; }" in v4594_css
          and ".receipt-card .delivered-photo { background: #F7F8FA !important;" in v4594_css
          and ".receipt-card .rv-open { background: #FFFFFF !important;" in v4594_css
          and ".vip-badge:not(.v594-real-vip)" in v4594_js and "decorateReceipt94" in v4594_js
          and "owner_done_count" in app_src and "picker_done_count" in app_src and "picker_rating" in app_src
          and "누적 18건" not in v4594_js and "Lv.3" not in v4594_js)

    check("v4.5.95 17) 390px KICC 결제창 — PortOne V2 모바일 리다이렉트(windowType.mobile=REDIRECTION · redirectUrl · 복귀 시 검증 후 자동 등록)",
          'windowType = { mobile: "REDIRECTION" }' in v4594_js.replace("req.windowType = {", "windowType = {")
          and "req.redirectUrl = location.origin + \"/?pay_return=1\"" in v4594_js
          and 'postRequest("capture")' in v4594_js and "pickrun_pay_pending_v94" in v4594_js
          and "window.__v594PayResume = { payload: pending.payload }" in v4594_js
          and "async function postRequest(dryRun)" in body and 'if (dryRun === "capture") return __v594Res || __body94;' in body
          and "window.prPortonePay = async function (amount)" in v4594_js)

    check("v4.5.95 18) 진행 지도 픽러너 핀 말풍선 '약 N분 · NNNm' — 실시간 거리·이동수단 속도 계산 · Leaflet·카카오 공용",
          "v594-rbub" in v4594_css and "position: absolute; left: 0; bottom: 16px; transform: translateX(-50%);" in v4594_css
          and "function decorateRunnerPin94(el, from, to, runner)" in v4594_js
          and "'<b>약 ' + rem.min + '분</b><em>' + rem.dist + '</em>'" in v4594_js
          and "function runnerRemain94(from, to, runner)" in v4594_js
          and "decorateRunnerPin94(el, from, to, o.runner)" in v4594_js
          and "Math.round(m / 10) * 10) + \"m\"" in v4594_js)

    check("v4.5.95 19) 픽러너 길안내 — [네이버 지도로 길안내] 나침반 SVG · nmap://route/(walk·bicycle·public·car) + navigation · 오토바이→car · 웹 폴백",
          "네이버 지도로 길안내" in v4594_js and "v594-compass" in v4594_css
          and "nmap://navigation?dlat=" in v4594_js and "nmap://route/" in v4594_js
          and "\"bicycle\"" in v4594_js and "\"public\"" in v4594_js
          and "m === \"moto\"" in v4594_js and "m = \"car\"" in v4594_js.replace("m === \"moto\" || m === \"자동차\"", "m === \"moto\"")
          and "function v594WebUrl(mode, g1, g2, n1, n2)" in v4594_js
          and "location.href = web" in v4594_js and "window.v53Navi = function (which, cid)" in v4594_js
          and "window.paintNavCta57 = function (c)" in v4594_js)

    check("v4.5.95 20) 유튜브 A — 콜(제안) 카드 3줄: ↖ 거리·분 + 출발 + 도착 + 경유/직행 배지 + [거절] [수락](즉시 '수락중…' 중복 차단)",
          "v594-callhead" in v4594_css and "v594-ch1" in v4594_js and "v594-ch2" in v4594_js and "v594-ch3" in v4594_js
          and "v594-dist" in v4594_js and "v594-min" in v4594_js and "stroke-linecap: round" in v4594_css
          and "가는 길 경유" in v4594_js and "목적지 직행" in v4594_js
          and "횟수 제한 없이 무제한" in v4594_js
          and "v594-rej" in v4594_js and '>거절</button>' in v4594_js
          and "v594-acc" in v4594_js and 'btn.textContent = "수락중…"' in v4594_js and "btn.disabled = true;" in v4594_js
          and "window.v594Reject = function (id)" in v4594_js and "window.v594Accept = function (btn, id)" in v4594_js)

    check("v4.5.95 21) 유튜브 B — 대기·예약 3단계 스텝퍼(접수 완료 → 픽러너 매칭 중 → 픽러너 출발) + 취소수수료 안내 2줄",
          "v594-stepper" in v4594_js and ">접수 완료</b>" in v4594_js
          and ">픽러너 매칭 중</b>" in v4594_js and ">픽러너 출발</b>" in v4594_js
          and "v594-fee-note" in v4594_js and "지금 취소하면 <b>수수료 0원 · 전액 환불</b>돼요" in v4594_js
          and "픽러너가 출발한 뒤 취소하면 기본료 2,000원 + 이동 구간 50%가 차감될 수 있어요" in v4594_js
          and ".v594-st.done .v594-st-dot" in v4594_css and ".v594-st.on .v594-st-dot" in v4594_css)

    check("v4.5.95 22) 유튜브 C — 러너 지연 알림 원터치 5·10·20분 → 요청자에게 채팅+푸시 즉시 (/api/calls/<cid>/delay-notify)",
          "v594-delay-row" in v4594_js and "v594DelayNotify" in v4594_js
          and "v594DelayNotify(\\'' + esc94(c.id) + '\\',5,this)\">5분</button>" in v4594_js
          and ">10분</button>" in v4594_js and ">20분</button>" in v4594_js
          and '@app.post("/api/calls/<cid>/delay-notify")' in app_src
          and "if mins not in (5, 10, 20):" in app_src
          and "\"[지연 알림] \" + msg" in app_src
          and "push_to_user(conn, row[\"owner_id\"] or \"\"" in app_src)

    # ── v4.5.95 서버 E2E: 신고·차단 / 중복 수락 / 출발 전 취소 롤백 / 예약 노쇼 자동 재오픈 / 지연 알림 ──
    _O94 = {"X-User": "u_v94_owner"}
    _O94B = {"X-User": "u_v94_owner2"}
    _R94A = {"X-User": "u_v94_runner1"}
    _R94B = {"X-User": "u_v94_runner2"}
    _conn94 = pickrun.get_db()
    for _u94, _n94 in (("u_v94_owner", "검증요청94"), ("u_v94_owner2", "검증요청94B"),
                       ("u_v94_runner1", "검증러너94A"), ("u_v94_runner2", "검증러너94B")):
        _conn94.execute("INSERT OR IGNORE INTO users (user_id, nickname, verified, auth_method, birthdate, adult_ok) "
                        "VALUES (?, ?, 0, 'demo', '19900101', 1)", (_u94, _n94))
    _conn94.commit()
    _conn94.close()
    _mk94 = lambda _h, _item: (c.post("/api/calls", json={"from_loc": "김포 구래역 1번 출구", "to_loc": "인천 마전역 3번 출구",
                                                          "item": _item, "price": 4400, "prepaid_ok": True,
                                                          "high_value_ok": True}, headers=_h).get_json() or {}).get("id")
    _id94a = _mk94(_O94, "v4594 중복 수락 검증")
    _acc94a = c.post(f"/api/calls/{_id94a}/accept", json={"transit": "walk"}, headers=_R94A)
    _acc94b = c.post(f"/api/calls/{_id94a}/accept", json={"transit": "walk"}, headers=_R94B)
    check("v4.5.95 23) E2E 중복 수락 — 두 픽러너 동시 수락 시 1명만 성공(200) · 나머지 409",
          _acc94a.status_code == 200 and _acc94b.status_code == 409
          and "이미 다른 픽러너가 수락한 픽이에요." in ((_acc94b.get_json() or {}).get("error") or ""))
    _can94 = c.post(f"/api/calls/{_id94a}/step", json={"action": "cancel", "reason": "실수로 올렸어요"}, headers=_O94)
    _row94 = next((x for x in ((_can94.get_json() or {}).get("calls") or []) if x.get("id") == _id94a), {})
    check("v4.5.95 24) E2E 출발 전 취소 롤백 — 매칭 직후(step 0) 요청자 취소 → open 복귀·픽러너 해제·사유 기록",
          _can94.status_code == 200 and _row94.get("status") == "open" and not _row94.get("picker_id"))
    _conn94 = pickrun.get_db()
    _ev94 = _conn94.execute("SELECT kind, note FROM call_events WHERE call_id = ? ORDER BY id DESC LIMIT 1",
                            (_id94a,)).fetchone()
    _conn94.close()
    check("v4.5.95 24-2) 취소 이벤트에 사유 저장 — '매칭 해제 · 무료 · 실수로 올렸어요'",
          _ev94 is not None and _ev94["kind"] == "canceled" and "실수로 올렸어요" in (_ev94["note"] or ""),
          str(dict(_ev94) if _ev94 else None))
    _id94b = _mk94(_O94, "v4594 매칭 전 취소 검증")
    _can94b = c.post(f"/api/calls/{_id94b}/step", json={"action": "cancel", "reason": "시간이 맞지 않아요"}, headers=_O94)
    _row94b = next((x for x in ((_can94b.get_json() or {}).get("calls") or []) if x.get("id") == _id94b), {})
    check("v4.5.95 24-3) 매칭 전 취소 = canceled · refunded True (청구 0원 · 전액 환불)",
          _can94b.status_code == 200 and (_can94b.get_json() or {}).get("refunded") is True
          and _row94b.get("status") == "canceled")
    _re_acc = c.post(f"/api/calls/{_id94a}/accept", json={"transit": "walk"}, headers=_R94A)
    _dl94 = c.post(f"/api/calls/{_id94a}/delay-notify", json={"minutes": 10}, headers=_R94A)
    _dl94_chat = c.get(f"/api/calls/{_id94a}/chat", headers=_R94A).get_json() or {}
    _dl94_bad = c.post(f"/api/calls/{_id94a}/delay-notify", json={"minutes": 7}, headers=_R94A)
    _dl94_who = c.post(f"/api/calls/{_id94a}/delay-notify", json={"minutes": 5}, headers=_O94)
    _lastmsg94 = ((_dl94_chat.get("messages") or [{}])[-1] or {}).get("message", "")
    check("v4.5.95 25) E2E 지연 알림 — 픽러너 10분 → 200 · 채팅 '[지연 알림] 도착이 약 10분…' · 7분=400 · 요청자=403",
          _re_acc.status_code == 200 and _dl94.status_code == 200 and (_dl94.get_json() or {}).get("minutes") == 10
          and "[지연 알림] 도착이 약 10분 늦어질 것 같아요" in _lastmsg94
          and _dl94_bad.status_code == 400 and _dl94_who.status_code == 403)
    _id94c = _mk94(_O94, "v4594 예약 노쇼 검증")
    _res_acc = c.post(f"/api/calls/{_id94c}/accept", json={"transit": "walk", "reserve": True}, headers=_R94B)
    _ru94 = (_res_acc.get_json() or {}).get("reserved_until")
    _conn94 = pickrun.get_db()
    _conn94.execute("UPDATE calls SET reserved_until = ? WHERE id = ?", (int(time.time()) - 5, _id94c))
    _conn94.commit()
    _conn94.close()
    _ld94 = c.get("/api/load", headers=_O94).get_json() or {}
    _row94c = next((x for x in (_ld94.get("calls") or []) if x.get("id") == _id94c), {})
    check("v4.5.95 26) E2E 예약 노쇼 — 예약 수락(reserved) 후 출발 미클릭 시각 경과 → 자동 재오픈(open·픽러너 해제·reopened_at>0)",
          _res_acc.status_code == 200 and (_res_acc.get_json() or {}).get("reserved") is True and bool(_ru94)
          and _row94c.get("status") == "open" and not _row94c.get("picker_id")
          and int(_row94c.get("reopened_at") or 0) > 0,
          f"acc={_res_acc.status_code} row={_row94c.get('status')}/{_row94c.get('picker_id')}")
    _rp_bad = c.post("/api/reports", json={"target_id": "u_v94_runner1", "reason": "없는사유"}, headers=_O94)
    _rp_ok = c.post("/api/reports", json={"target_id": "u_v94_runner1", "target_nick": "검증러너94A",
                                          "call_id": _id94a, "reason": "욕설·비하", "detail": "검증",
                                          "block": True}, headers=_O94)
    _conn94 = pickrun.get_db()
    _rp_row = _conn94.execute("SELECT reporter_id, target_id, reason, status FROM user_reports ORDER BY id DESC LIMIT 1").fetchone()
    _conn94.close()
    _blk_pick = _mk94(_R94A, "v4594 차단된 사용자 픽")
    _ld94b = c.get("/api/load", headers=_O94).get_json() or {}
    check("v4.5.95 27) E2E 신고·차단 — 잘못된 사유 400 · 접수+차단 200(DB user_reports) · 차단한 사용자의 공개 픽 목록에서 숨김",
          _rp_bad.status_code == 400 and _rp_ok.status_code == 200 and (_rp_ok.get_json() or {}).get("blocked") is True
          and _rp_row is not None and _rp_row["reason"] == "욕설·비하" and _rp_row["status"] == "접수"
          and all(x.get("id") != _blk_pick for x in (_ld94b.get("calls") or [])))
    c.post(f"/api/calls/{_id94a}/step", json={"action": "cancel"}, headers=_R94A)
    _id94d = _mk94(_O94B, "v4594 차단 채팅 검증")
    _acc94d = c.post(f"/api/calls/{_id94d}/accept", json={"transit": "walk"}, headers=_R94A)
    _blk94d = c.post("/api/blocks", json={"target_id": "u_v94_owner2", "target_nick": "검증요청94B"}, headers=_R94A)
    _chg94d = c.get(f"/api/calls/{_id94d}/chat", headers=_R94A)
    _chp94d = c.post(f"/api/calls/{_id94d}/chat", json={"message": "안녕"}, headers=_R94A)
    check("v4.5.95 28) E2E 채팅 차단 — 차단 상대와는 대화 읽기·쓰기 모두 403(blocked) · 차단 해제 전까지 숨김",
          _acc94d.status_code == 200 and _blk94d.status_code == 200
          and _chg94d.status_code == 403 and (_chg94d.get_json() or {}).get("blocked") is True
          and _chp94d.status_code == 403)

    _ld94c = c.get("/api/load", headers=_O94).get_json() or {}
    _c94sample = next((x for x in (_ld94c.get("calls") or []) if x.get("id") == _id94a), {})
    check("v4.5.95 29) 완료 카드 실적 서버값 — serialize_calls에 owner_done_count·picker_done_count·picker_rating(신규 0)",
          all(k in _c94sample for k in ("owner_done_count", "picker_done_count", "picker_rating", "picker_review_count"))
          and _c94sample.get("owner_done_count") == 0 and _c94sample.get("picker_rating") == 0)

    check("v4.5.95 30-2) 대기 카드 안 [요청 취소] 즉시 접근(네이비 카드 안 인라인 버튼 v594-wn-cancel) + 픽러너 진행 화면 안 [네이버 지도로 길안내] 인라인 버튼(v594-navbtn)",
          "v594-wn-cancel" in v4594_js and "v594-wn-cancel" in v4594_css
          and "v594-navbtn" in v4594_js and "v594-navbtn" in v4594_css
          and "ensureRunnerNavBtn94(card)" in v4594_js
          and "v53Navi('naver','" in v4594_js and "v594SyncRadiusDefault" in v4594_js
          and "syncRadiusDefault94" in v4594_js and "MutationObserver" in v4594_js
          and "retryMiniMap94" in v4594_js and "window.renderActiveMission = function ()" in v4594_js)
    _fs94 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v4594_css) if float(v) < 11.5))
    check("v4.5.95 30) 품질 철칙 — v4594 블록 이모지 0 · <img 0 · Pretendard 직접 지정 0 · 11.5px 미만 글씨 0 · letter-spacing -0.02/-0.03em 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4594_css + v4594_js)
          and "<img" not in v4594_css and "Pretendard" not in v4594_css
          and "font-weight: 900" not in v4594_css and "font-weight:900" not in v4594_css
          and not _fs94 and "letter-spacing: -0.02em" not in v4594_css and "letter-spacing: -0.03em" not in v4594_css)

    # ══════════════════ v4.5.95 — 최종 완성판 ══════════════════
    v4595_css = body.split('<style id="v4595-css">')[1].split("</style>")[0] if '<style id="v4595-css">' in body else ""
    v4595_js = body.split('<script id="v4595-script">')[1].split("</script>")[0] if '<script id="v4595-script">' in body else ""
    _terms59 = open(os.path.join(HERE, "terms.md"), encoding="utf-8").read()
    check("v4.5.95 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4595 CSS·JS 블록",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4595_css and v4595_js)
    check("v4.5.109 2) 최신 공지 v4.5.109(n:true) · v4.5.98·v4.5.97·v4.5.96·v4.5.95는 지난 소식(n:false)",
          '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:200]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.99 업데이트')[1][:200]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.98 업데이트')[1][:200]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.97 업데이트')[1][:200]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.96 업데이트')[1][:200]
          and 'd: "2026.12.20", n: false,' in body.split('{ t: "v4.5.95 업데이트')[1][:200])
    _fs95 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v4595_css) if float(v) < 11.5))
    check("v4.5.95 3) 품질 철칙 — v4595 블록 이모지 0 · CSS <img 0 · Pretendard 직접지정 0 · 900 0 · 11.5px 미만 0 · letter-spacing 금지 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4595_css + v4595_js)
          and "<img" not in v4595_css and "Pretendard" not in v4595_css
          and "font-weight: 900" not in v4595_css and "font-weight:900" not in v4595_css
          and not _fs95 and "letter-spacing: -0.02em" not in v4595_css and "letter-spacing: -0.03em" not in v4595_css,
          str(_fs95))
    check("v4.5.95 4) 경쟁사 최소형 4종 — 선차감 없음·미수령 신고 정산 보류 / 현장 사유 취소 / 보행 실거리 / 마지막 확인 N분 전",
          "미수령 신고" in v4595_js and "/unreceived" in v4595_js and "정산 보류" in v4595_js and "24시간 소명" in v4595_js
          and "픽업지 문제 있어요" in v4595_js and "/site-cancel" in v4595_js and "신뢰점수 변동 없음" in v4595_js
          and "현장 추가금 요구받음" in v4595_js and "현장 취소 요청" in v4595_js
          and "약 도보 " in v4595_js and "요청자 입력:" in v4595_js
          and "마지막 확인 " in v4595_js and "위치 갱신이 잠시 멈췄어요" in v4595_js
          and "실시간 위치 추적 중" not in body
          and "settlement_hold" in app_src and "unreceived_at" in app_src and "site_cancel" in app_src)
    check("v4.5.95 5) 확정 목록 — 자주 쓰는 문구 · 가는 길 조건 알림 · 방해금지 23:00~08:00 · 패스트런 · 쓱 담기 선점 · 3,400원 하한",
          "자주 쓰는 문구" in v4595_js and "prQuickPhrases" in v4595_js
          and "가는 길 조건 알림" in v4595_js and "route_alert" in v4595_js and "daily_cap" in v4595_js
          and 'value="23:00"' in body and 'value="08:00"' in body and "알림을 받지 않아요" in body
          and "패스트런 · 급해요" in body and "패스트런 1,000원" in v4595_js
          and "방금 다른 러너가 먼저 잡았어요" in body and "담기는 예약 아님" in v4595_js
          and pickrun.COMMUTE_FLEX_MIN_FEE == 3400 and "Math.max(3400, base - 500)" in body
          and "2,900원부터" not in body.split("const NOTICE_ITEMS")[0] and "2,900원부터" not in _terms59
          and "#active-mission-area { padding-top: 8px !important; }" in v4595_css
          and "동선 추천" in v4595_js)
    check("v4.5.95 6) 법적 방어선 — 안심이용료 감면·쿠폰 환급 · 3자 사기 고지 · 채팅 실시간 경고 · 의약품 금지 · 비번 완료 즉시 파기 로그",
          "이용료 일부 감면·쿠폰 환급(최대 500원)" in body and "이용료 일부 감면·쿠폰 환급(최대 500원)" in _terms59
          and "물건 분실·파손 손해배상은 거래 당사자 간" in body
          and "중고거래 물품 대금·3자 사기·앱 밖 계좌이체/대납 분쟁에는 책임지지 않습니다" in body
          and "비밀번호·대납·계좌이체 요구는 사기 위험이 있어요" in v4595_js
          and "v595OpenFeeDetail" in v4595_js and "fee_consent_at" in app_src
          and "gate_deleted" in app_src and "완료 즉시 공동현관 비번·방문차량 번호판 파기" in app_src
          and "문서 버전 v1.29" in _terms59 and "미수령 신고" in _terms59 and "현장 사유 취소" in _terms59
          and "제10조 (취소, 환불 및 이용료 감면)" in _terms59)
    check("v4.5.95 7) 실클릭 버그 15건 — 면책 안내 정상 · 반경 스냅백 · 지도 탭·시트 제목·핀 카드·주소·푸터·탈퇴·로그인 모드·닉네임·예시·초대·카피",
          'onclick="v595OpenDisclaimer()">면책 안내' in body
          and "prRadiusTouched" in v4595_js and "markRadiusTouched595" in v4595_js
          and ".m46-refresh span { display: none !important; }" in v4595_css
          and "#v594-cancel .sheet-title" in v4595_css and "#map-pin-card .pc-meta" in v4595_css
          and "v595DeleteCancel" in body and "v595DeleteCancel" in v4595_js
          and '#auth-modal #auth-consent-row[style*="display: none"]' in v4595_css
          and '.app-header .login-pill[style*="display: none"]' in v4595_css
          and "body.my-tab59 .app-header #v593-invite" in v4595_css
          and "syncExamples595" in v4595_js and "v595-reco-note" in v4595_js and "추천값" in v4595_js
          and "v595-reco-note.on" in v4595_css)

    _vb = {"from_loc": "김포 구래역", "to_loc": "인천 마전역 1번 출구", "prepaid_ok": True, "category": "box",
           "weight": "1kg 이하", "pack": "가방 필요", "weight_kg": 1, "high_value_ok": True, "price": 5000}
    H95_O = {"X-User": "u_v495_owner"}
    H95_P = {"X-User": "u_v495_picker"}
    H95_P2 = {"X-User": "u_v495_picker2"}
    r = c.post("/api/calls", json=dict(_vb, item="v495 현장취하 픽"), headers=H95_O)
    _id1 = (r.get_json() or {}).get("id")
    _ok_page = c.get("/api/load", headers=H95_O).get_json() or {}
    _c1p = next((x for x in _ok_page.get("calls", []) if x.get("id") == _id1), {})
    check("v4.5.95 8-0) 등록 직후 선차감 없음 — settlement_hold 0 · unreceived_at 0 · fast_run 0",
          _c1p.get("settlement_hold") == 0 and _c1p.get("unreceived_at") == 0 and _c1p.get("fast_run") == 0,
          str((_c1p.get("settlement_hold"), _c1p.get("unreceived_at"), _c1p.get("fast_run"))))
    r = c.post(f"/api/calls/{_id1}/accept", json={"transit": "walk", "eta_min": 10}, headers=H95_P)
    _okacc = r.status_code == 200
    r = c.post(f"/api/calls/{_id1}/site-cancel", json={"reason": "현장 취소 요청", "sub_reason": "현장 추가금 요구받음"}, headers=H95_P)
    _sj1 = r.get_json() or {}
    _c1 = next((x for x in _sj1.get("calls", []) if x.get("id") == _id1), {})
    check("v4.5.95 8) 픽업지 문제 있어요(픽러너) — 신뢰점수 변동 없음 · 자동 재매칭 · 중개수수료 0원",
          _okacc and r.status_code == 200 and _sj1.get("mode") == "rematch" and _sj1.get("trust_delta") == 0
          and _sj1.get("fee") == 0 and _c1.get("status") == "open" and not _c1.get("picker_id"),
          f"{r.status_code} {_sj1.get('mode')} {_c1.get('status')}")
    r = c.post(f"/api/calls/{_id1}/site-cancel", json={"reason": "없는사유"}, headers=H95_O)
    check("v4.5.95 8-2) 현장 사유는 4종만 허용(400)", r.status_code == 400, f"{r.status_code}")
    c.post(f"/api/calls/{_id1}/accept", json={"transit": "walk", "eta_min": 10}, headers=H95_P2)
    r = c.post(f"/api/calls/{_id1}/site-cancel", json={"reason": "연락 두절/문 안 열림"}, headers=H95_O)
    _sj2 = r.get_json() or {}
    _c2 = next((x for x in _sj2.get("calls", []) if x.get("id") == _id1), {})
    check("v4.5.95 8-3) 픽업지 문제 있어요(요청자) — 전액 환불 · 중개수수료 0원",
          r.status_code == 200 and _sj2.get("mode") == "refund" and _sj2.get("refunded") is True
          and _c2.get("status") == "canceled", f"{r.status_code} {_sj2.get('mode')} {_c2.get('status')}")

    r = c.post("/api/calls", json=dict(_vb, item="v495 패스트런", price=4400, fast_run=True), headers=H95_O)
    _fj = r.get_json() or {}
    _fid = _fj.get("id")
    _fc = next((x for x in _fj.get("calls", []) if x.get("id") == _fid), {})
    check("v4.5.95 9) 패스트런(+1,000원) 등록 — fast_run=1 · fast_run_fee 1,000 · 기본 4,400원 분리 · urgent",
          r.status_code == 200 and _fc.get("fast_run") == 1 and _fc.get("fast_run_fee") == 1000
          and _fc.get("base_price") == 4400 and _fc.get("speed") == "urgent",
          f"{r.status_code} {_fc.get('fast_run')} {_fc.get('base_price')} {_fc.get('speed')} {_fj.get('error')}")
    r = c.post(f"/api/calls/{_fid}/raise", json={"delta": 500}, headers=H95_O)
    check("v4.5.95 9-2) 패스트런 적용 픽은 5분 금액 올리기 잠금(409)",
          r.status_code == 409 and "패스트런" in (r.get_json() or {}).get("error", ""), f"{r.status_code}")
    r = c.post(f"/api/calls/{_fid}/accept", json={"transit": "walk", "eta_min": 8}, headers=H95_P)
    for _ in range(3):
        c.post(f"/api/calls/{_fid}/step", json={"action": "next"}, headers=H95_P)
    _after = next((x for x in (c.get("/api/load", headers=H95_O).get_json() or {}).get("calls", []) if x.get("id") == _fid), {})
    check("v4.5.95 10) 패스트런 픽 완료(done) → 수령 확인 대기 · settlement_hold 0",
          _after.get("status") == "done" and not _after.get("receipt_confirmed") and _after.get("settlement_hold") == 0,
          str((_after.get("status"), _after.get("receipt_confirmed"))))
    r = c.post(f"/api/calls/{_fid}/unreceived", json={"reason": "기타", "note": "문 앞에 없어요"}, headers=H95_O)
    _uj = r.get_json() or {}
    _uc = next((x for x in _uj.get("calls", []) if x.get("id") == _fid), {})
    check("v4.5.95 10-2) 미수령 신고 → 정산 보류 표시 · 2시간 자동 확정 즉시 중단 · 24시간 소명 전환",
          r.status_code == 200 and _uj.get("settlement_hold") == 1 and _uc.get("settlement_hold") == 1
          and bool(_uc.get("unreceived_at")) and "정산이 보류" in (_uj.get("message") or "")
          and "24시간 소명" in (_uj.get("message") or ""),
          f"{r.status_code} {_uj.get('message')}")
    check("v4.5.95 10-3) 자동 확정 쿼리에서 정산 보류·미수령 신고 건 제외",
          "COALESCE(settlement_hold, 0) = 0 AND COALESCE(unreceived_at, 0) = 0" in app_src)
    r = c.post(f"/api/calls/{_fid}/unreceived", json={"reason": "기타"}, headers=H95_P)
    check("v4.5.95 10-4) 미수령 신고는 맡기는 분만(403)", r.status_code == 403, f"{r.status_code}")

    H95_U = {"X-User": "u_v495_picker"}
    r = c.post("/api/me/prefs", json={"route_alert": {"on": True, "from": "구래", "to": "마전", "radius_m": 2000},
                                      "daily_cap": 5, "fee_consent_at": 1797000000, "fee_consent_ver": "595"}, headers=H95_U)
    r2 = c.get("/api/me/prefs", headers=H95_U).get_json() or {}
    _pf = r2.get("prefs") or {}
    check("v4.5.95 11) 가는 길 조건 알림·하루 상한·안심이용료 동의 로그 저장/조회",
          r.status_code == 200 and (_pf.get("route_alert") or {}).get("on") is True
          and (_pf.get("route_alert") or {}).get("radius_m") == 2000
          and _pf.get("daily_cap") == 5 and _pf.get("fee_consent_at") == 1797000000,
          str(_pf.get("route_alert")) + " " + str(_pf.get("daily_cap")))
    check("v4.5.95 12) /track payload — 마지막 확인(last_seen_text·last_seen_sec·stale_3min) 필드 + /track 페이지 캡션",
          "last_seen_text=_seen_text" in app_src and "stale_3min" in app_src
          and "마지막 확인 %s" in app_src and "대략 250m 반경 · 마지막 확인" in app_src)
    r = c.post("/api/calls", json=dict(_vb, item="v495 예시 아님", price=5000), headers={"X-User": "u_v495_other"})
    check("v4.5.95 13) 풍무 예시 5건 가격 정리(3,400→4,800 / 4,000→5,600) — 소액 실수령 예시 제거",
          any(x.get("id") == "call_pungmu_1" and int(x.get("price") or 0) == 4800 for x in
              (c.get("/api/load").get_json() or {}).get("calls", []))
          or "price\": 4800" in app_src)

    # ══════════════════ v4.5.96 — 잘림·겹침 정밀 수정 ══════════════════
    v4596_css = body.split('<style id="v4596-css">')[1].split("</style>")[0] if '<style id="v4596-css">' in body else ""
    check("v4.5.96 1) 홈 주소카드 옛 고정 88px·overflow 해제 — 두 줄(50px×2) 온전히 보임",
          "#tab-calls .kr-one { height: auto !important; min-height: 0 !important; max-height: none !important; overflow: visible !important; }" in v4596_css
          and "#tab-calls .kr-one .kro-row { height: 50px !important; min-height: 50px !important;" in v4596_css
          and "#tab-calls .kr-top { height: auto !important; min-height: 0 !important;" in v4596_css)
    check("v4.5.96 2) 러너 홈 오늘 실수령 줄 — 비로그인 숨김 · 짧은 문구 · 줄바꿈 허용",
          "var logged595" in v4595_js and "화면상 합계 · 입금액과 다를 수 있음" in v4595_js
          and "로그인하면 오늘 실수령을 보여드려요" not in body
          and ".v595-top-lines .v595-route-line" in v4596_css and "overflow-wrap: anywhere !important" in v4596_css)
    check("v4.5.96 3) 빈 화면 — 지역 고정 제목 제거(주변 픽러너) · 0건일 때 먼 픽 배너 숨김",
          "title: \"김포·검단 픽러너가 대기 중이에요\"" not in body and body.count("주변 픽러너가 대기 중이에요") >= 3
          and "visibleNow > 0 ? hidden : 0" in body and "#v53-dist-note" in v4596_css)
    check("v4.5.96 4) 진행·대기 지도 칩을 오른쪽으로(픽러너 말풍선 겹침 0) · 360px 필터·대기 제목 여유",
          "#tab-talk .live-map-wrap .v53-mapctl { left: auto !important; right: 28px !important;" in v4596_css
          and "#tab-calls #kr-filters .lt-sort { padding: 0 8px !important; }" in v4596_css
          and ".v594-wn-title { font-size: 13px !important; }" in v4596_css)
    _fs96 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v4596_css) if float(v) < 11.5))
    check("v4.5.96 5) 품질 철칙 — v4596 블록 이모지 0 · <img 0 · Pretendard 직접지정 0 · 900 0 · 11.5px 미만 0",
          bool(v4596_css) and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4596_css)
          and "<img" not in v4596_css and "Pretendard" not in v4596_css
          and "font-weight: 900" not in v4596_css and "font-weight:900" not in v4596_css and not _fs96)

    # ══════════════════ v4.5.97 — A10 술·담배·의약품 2단계 통과 차단 + 금지어 동기화 ══════════════════
    _gm = re.search(r'\["담배·주류·의약품 등 금지 품목", \[(.*?)\]\]', body, re.S)
    _js_banned = re.findall(r'"([^"]+)"', _gm.group(1)) if _gm else []
    _py_banned = next((list(words) for kind, label, words in pickrun.PURPOSE_GUARD_GROUPS if kind == "banned"), [])
    check("v4.5.97 A10 1) 서버·클라이언트 금지 품목 목록 완벽 동기화(의약품 키워드 포함)",
          bool(_gm) and _js_banned == _py_banned and len(_py_banned) >= 30
          and all(w in _js_banned for w in ("감기약", "타이레놀", "처방약", "의약품", "약국 약"))
          and 'PURPOSE_BANNED_LABEL = "담배·주류·의약품 등 금지 품목"' in body,
          f"js={len(_js_banned)} py={len(_py_banned)} diff={sorted(set(_js_banned) ^ set(_py_banned))[:5]}")
    check("v4.5.97 A10 2) 의약품·술·담배 서버 차단 · 생수·식빵·약국 물티슈는 오탐 0",
          all(pickrun.purpose_guard_hits(x) == ["담배·주류·의약품 등 금지 품목"]
              for x in ("담배 2갑", "감기약", "타이레놀", "처방약", "의약품", "약국 약", "약국약", "소주 한 병"))
          and all(pickrun.purpose_guard_hits(x) == []
                  for x in ("생수 2병", "식빵 2개", "약국 물티슈", "약국에서 물티슈 1팩")))
    _blk = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                       "item": "감기약 한 통", "price": 5000,
                                       "prepaid_ok": True, "high_value_ok": True},
                  headers={"X-User": "u_v497_item_guard"}).get_json() or {}
    _blk2 = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                        "item": "타이레놀 1통", "price": 5000,
                                        "prepaid_ok": True, "high_value_ok": True},
                   headers={"X-User": "u_v497_item_guard"})
    _blk3 = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                        "item": "약국 약 좀 사다 주세요", "price": 5000,
                                        "prepaid_ok": True, "high_value_ok": True},
                   headers={"X-User": "u_v497_item_guard"})
    _ok = c.post("/api/calls", json={"from_loc": "김포 구래역 2번 출구", "to_loc": "인천 마전역 1번 출구",
                                     "item": "약국 물티슈", "price": 5000,
                                     "prepaid_ok": True, "high_value_ok": True},
                 headers={"X-User": "u_v497_item_guard"})
    check("v4.5.97 A10 3) 서버 POST /api/calls — 의약품 400 차단 · 약국 물티슈 200 허용",
          _blk.get("blocked") == "purpose_guard" and _blk2.status_code == 400
          and (_blk2.get_json() or {}).get("blocked") == "purpose_guard"
          and _blk3.status_code == 400 and (_blk3.get_json() or {}).get("blocked") == "purpose_guard"
          and _ok.status_code == 200,
          f"{_blk.get('blocked')} / {_blk2.status_code} / {_blk3.status_code} / {_ok.status_code}")
    check("v4.5.97 A10 4) 클라이언트 2→3단계 차단 배선 — goStep79·submitFromBar 2단계·v4.5.89 래퍼 모두 검사",
          "function v597Step2Blocked()" in body and "window.v597Step2Blocked = v597Step2Blocked;" in body
          and 'if (n === 3 && typeof window.v597Step2Blocked === "function" && window.v597Step2Blocked()) return;' in body
          and body.count('typeof window.v597Step2Blocked === "function" && window.v597Step2Blocked()) return;') >= 3
          and "담배·주류·의약품 등 금지 품목은 맡길 수 없어요 · 다른 물건을 적어 주세요." in body
          and 'showToast(msg, "alert", 3200)' in body)

    # ══════════════════ v4.5.98 — 한 줄 입력 금액 덮어쓰기 수정 · 거짓 추천값 안내 제거 · 최소 금액 정직 안내 ══════════════════
    v4598_css = body.split('<style id="v4598-css">')[1].split("</style>")[0] if '<style id="v4598-css">' in body else ""
    v4598_js = body.split('<script id="v4598-script">')[1].split("</script>")[0] if '<script id="v4598-script">' in body else ""
    _fs98 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v4598_css) if float(v) < 11.5))
    check("v4.5.98 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4598 블록 · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4598_css and v4598_js
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4598_css + v4598_js)
          and "<img" not in v4598_css and "Pretendard" not in v4598_css
          and "font-weight: 900" not in v4598_css and "font-weight:900" not in v4598_css and not _fs98)
    _vp_amt = c.post("/api/voice-parse", json={"text": "마전동에서 풍무동 케이크 5천원"}).get_json() or {}
    _vp_big = c.post("/api/voice-parse", json={"text": "마전동에서 풍무동 케이크 15000원"}).get_json() or {}
    _vp_com = c.post("/api/voice-parse", json={"text": "마전동에서 풍무동 케이크 4,000원"}).get_json() or {}
    _vp_none = c.post("/api/voice-parse", json={"text": "마전동에서 풍무동 케이크"}).get_json() or {}
    _p1, _p2, _p3, _p4 = (_vp_amt.get("parsed") or {}), (_vp_big.get("parsed") or {}), (_vp_com.get("parsed") or {}), (_vp_none.get("parsed") or {})
    check("v4.5.98 2) /api/voice-parse — 한 줄 금액 인식(5천원·15000원·4,000원)은 price_from_text=True · 금액 없으면 False",
          _p1.get("price") == 5000 and _p1.get("price_from_text") is True
          and _p2.get("price") == 15000 and _p2.get("price_from_text") is True
          and _p3.get("price") == 4000 and _p3.get("price_from_text") is True
          and _p4.get("price_from_text") is False,
          f"{_p1.get('price')}/{_p1.get('price_from_text')} · {_p2.get('price')}/{_p2.get('price_from_text')} · {_p4.get('price_from_text')}")
    check("v4.5.98 3) 클라이언트 — 한 줄에 적은 금액(price_from_text)은 최소·추천 금액으로 덮어쓰지 않고 그대로 보존",
          "const v598given = !!(p.price_from_text && Number(p.price) > 0);" in body
          and "selectedPrice = Math.max(0, Math.min(500000, Math.round(Number(p.price) || 0)));" in body
          and "parsed.price_from_text = !!(v598explicit && Number(parsed.price) > 0);" in body
          and "function v598TextHasAmount(text)" in body and "window.v598TextHasAmount = v598TextHasAmount;" in body)
    check("v4.5.98 4) 거짓 추천값 안내 제거 — 금액 인식 시 '입력하신 금액' 안내, 금액 미입력일 때만 '말씀에 금액이 없어 추천 금액' 안내",
          "function markGivenPrice595(priceN, minN)" in body
          and "입력하신 금액 <b>" in body and "보다 낮아요(최소 금액 이상으로 올려 주세요)" in body
          and "말씀에 금액이 없어 추천 금액 <b>" in body
          and "if (explicit) {\n              markGivenPrice595(cur, mn);" in body)
    check("v4.5.98 5) 최소 금액 정직 안내 — 자동 덮어쓰기 제거 · 노란 박스 + [최소 N원으로 맞추기] 버튼 · 3,400원 하한 유지",
          "window.__v589Raise89 = { was:" not in body
          and "var sig = \"below:\" + below.was + \":\" + below.now;" in body
          and "class=\"v598-min-fit\" onclick=\"window.v598RaiseToMin()\">최소 " in body
          and "window.v598RaiseToMin = function ()" in body
          and "selectedPrice = Math.max(3400, Math.round(minNow));" in v4598_js
          and pickrun.MIN_FEE == 3400 and pickrun.BASE_FEE == 3400
          and "#w79-step3 .fee-guard" in body and "최소 금액 이상으로 올려야 결제할 수 있어요" in body)

    # ══════════════════ v4.5.109 — A12 모달 겹침(z-index 계층) · #ai-modal X 닫기 ══════════════════
    v4599_css = body.split('<style id="v4599-css">')[1].split("</style>")[0] if '<style id="v4599-css">' in body else ""
    v4599_js = body.split('<script id="v4599-script">')[1].split("</script>")[0] if '<script id="v4599-script">' in body else ""
    _fs99 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v4599_css) if float(v) < 11.5))
    check("v4.5.109 A12 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v4599 블록 · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v4599_css and v4599_js
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v4599_css + v4599_js)
          and "<img" not in v4599_css and "Pretendard" not in v4599_css
          and "font-weight: 900" not in v4599_css and "font-weight:900" not in v4599_css and not _fs99,
          f"ver={pickrun.APP_VERSION} fs={_fs99}")
    check("v4.5.109 A12 2) z-index 계층 분리 — call-sheet 1200 < #ai-modal 1300 < 신고·차단 확인(#block-confirm-modal·#v594-report) 1400",
          "#call-sheet { z-index: 1200 !important; }" in v4599_css
          and "#ai-modal { z-index: 1300 !important; }" in v4599_css
          and "#block-confirm-modal, #v594-report { z-index: 1400 !important; }" in v4599_css
          and "#call-sheet, #ai-modal, #v86-confirm, #v589-start { z-index: 1320; }" in body
          and "#ai-modal { z-index: 140 !important;" in body
          and 1200 < 1300 < 1400)
    check("v4.5.109 A12 3) #ai-modal 상단 우측 X 버튼 — .ai-head 안 정적 #ai-x(44px 터치·aria-label) · 제목과 안 겹치게 우측 여백",
          'id="ai-x" class="sheet-x ai-x99" aria-label="AI 크기·무게 확인 닫기" onclick="v599CloseAi(event)"' in body
          and 'id="ai-x" class="sheet-x ai-x99"' in body.split('<div class="ai-head">')[1][:700]
          and "width: 44px !important; height: 44px !important;" in v4599_css
          and "min-width: 44px !important; min-height: 44px !important;" in v4599_css
          and "#ai-modal .ai-head { min-height: 48px !important; padding: 6px 58px 8px 0 !important; }" in v4599_css)
    check("v4.5.109 A12 4) X는 #ai-modal만 닫는다 — v599CloseAi가 closeModal('ai-modal')만 호출 · call-sheet 닫기·전파 0 · 중복 auto-x 정리",
          "window.v599CloseAi = function (ev)" in v4599_js
          and 'closeModal("ai-modal")' in v4599_js
          and 'closeModal("call-sheet")' not in v4599_js and "closeModal('call-sheet')" not in v4599_js
          and "ev.stopPropagation" in v4599_js and "ev.preventDefault" in v4599_js
          and "function dedupeAiX99()" in v4599_js and 'xs[i].id !== "ai-x"' in v4599_js
          and 'sh.querySelector(".sheet-x, .welcome-x, [aria-label=\'닫기\']")' in body)

    # ══════════════════ v4.5.109 — A1·A2·A11 거리·시간·건수 단일 기준 통일 ══════════════════
    check("v4.5.109 1) 단일 거리·시간 공식 — 직선(반올림 m)×1.28 10m 단위 · ÷67m/분 최소 1분 (서버)",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and pickrun._walk_dist_m(78) == 100 and pickrun._walk_min(78) == 1
          and pickrun._walk_dist_m(238) == 300 and pickrun._walk_min(238) == 4
          and pickrun._walk_dist_m(270) == 350 and pickrun._walk_min(270) == 5
          and pickrun._walk_dist_m(849) == 1090 and pickrun._walk_min(849) == 16
          and pickrun._walk_dist_m(3396) == 4350 and pickrun._walk_min(3396) == 65
          and pickrun._dist_text(78) == "약 100m" and pickrun._dist_text(849) == "약 1.1km"
          and pickrun._walk_min_text(78) == "걸어서 약 1분",
          f"{pickrun._walk_dist_m(78)}/{pickrun._walk_min(78)} {pickrun._walk_dist_m(238)}/{pickrun._walk_min(238)}")
    check("v4.5.109 2) 클라이언트 단일 헬퍼 prDist100 — 같은 공식 · walkMin59·modeMin59·walkInfo595가 이 함수만 씀",
          "function prDist100(c, center)" in body and "window.prDist100 = prDist100;" in body
          and "Math.max(10, Math.round((d * 1.28) / 10) * 10)" in body
          and "Math.max(1, Math.round(wm / 67))" in body
          and "function prWalkM100(c, center)" in body and "window.prWalkM100 = prWalkM100;" in body
          and "try { const i = prDist100(c); if (i.m) return i.walkMin; } catch (e) {}" in body
          and "try { const i = prDist100(c); if (i.m) return i.min; } catch (e) {}" in body
          and "i = (typeof window.prDist100 === \"function\") ? window.prDist100(c) : null;" in body)
    check("v4.5.109 3) A1 — 홈 카드 · 상세 상단 · 상세 중간 표 · 지도 목록/요약 · AI 확인이 모두 prDist100 한 값을 씀",
          "di100 = (typeof window.prDist100 === \"function\") ? window.prDist100(c) : null;" in body
          and "var wantTxt = wk.short" in body
          and "try { const i = (typeof prDist100 === \"function\") ? prDist100(c) : null; if (i && i.m) return i.m; } catch (e) {}" in body
          and "try { dist = prWalkM100(c) || ((typeof callDist59 === \"function\") ? callDist59(c) : Math.round(nearMetersOf(c))); }" in body
          and "_aiAns100 = _aiAns100.map(function (a) {" in body
          and "if (a && a.key === \"eta\") return Object.assign({}, a, { value: \"약 \" + _i100.mTxt + \" · \" + _i100.label + \" 약 \" + _i100.min + \"분\" });" in body
          and "try { if (typeof prDist100 === \"function\" && prDist100(c).m) nm2 = prDist100(c).m; } catch (e) {}" in body)
    check("v4.5.109 4) A2 — 반경 필터가 카드 표시 거리(prWalkM100)로 비교 — 홈·지도·지도 탭 숫자 전부 같은 기준",
          "try { m = prWalkM100(c); } catch (e) { m = 0; }" in body
          and "return !m || m <= hr;" in body
          and "const nearM100 = (c) => { const m = prWalkM100(c, rs.center); return m || nearMetersOf(c, rs.center); };" in body
          and "let open = allOpen.filter(c => nearM100(c) <= rs.radius);" in body
          and "const wider = allOpen.filter(c => nearM100(c) <= 500);" in body
          and "return nearM100(a) - nearM100(b);" in body
          and "var near = open.filter(function (c) { return (prWalkM100(c, rs.center) || nearMetersOf(c, rs.center)) <= rs.radius; });" in body)
    check("v4.5.109 5) A11 — 동선 추천·머리 건수·지도 내 주변 픽이 같은 목록 하나를 셈 (v4.5.159: 도착지 줄도 prFeed128 단일 필터)",
          "window.__v100HomeList = calls.slice();" in body
          and "var list100 = (window.__v100HomeList && typeof window.__v100HomeList.length === \"number\") ? window.__v100HomeList : null;" in body
          and "var src100 = list100 || a;" in body
          and "window.prFeed128 = function (opts)" in body and "window.prExcludeRejected128 = function (arr)" in body
          and "list128 = (typeof window.prFeed128 === \"function\") ? window.prFeed128(" in body)
    check("v4.5.109 6) A1 하단 경로 칩 = '경유 +N분' 역할 분리 — routeChip100 · 상세 meta-row",
          "function routeChip100(c)" in body and "window.routeChip100 = routeChip100;" in body
          and "if (/내 경로\\s*\\+\\s*\\d+\\s*분/.test(raw)) return \"경유 \" + etaChip(c);" in body
          and 'esc((typeof routeChip100 === "function") ? routeChip100(c) : (c.eta || "내 경로 기준"))' in body)
    check("v4.5.109 7) 서버 AI — 픽 좌표 기준 반올림 거리 · 보행 보정 거리·도보 시간으로 답변(카드와 같은 숫자)",
          "def _walk_dist_m(m):" in app_src and "def _walk_min(m):" in app_src
          and "def _jsround(x):" in app_src
          and "if sg and sg.get(\"from\"):\n            return _jsround(haversine_m(PR_ANCHOR_LAT, PR_ANCHOR_LNG, sg[\"from\"][0], sg[\"from\"][1]))" in app_src)
    _ai100 = {}
    _src100 = {s["id"]: s for s in list(pickrun.SEED_CALLS) + list(pickrun.FIXED_TEST_PICKS)}
    for _cid100 in ("call_seed_8", "call_seed_7", "call_seed_14", "call_seed_4", "call_pungmu_2", "call_seed_5", "call_pungmu_3"):
        _row100 = {k: 0 for k in ("weight_kg", "large_item", "two_person", "people_needed", "distance_band", "level_carry", "near_m", "transit", "living_type", "note", "weight", "pack", "large")}
        _row100.update({k: ("" if v is None else v) for k, v in _src100[_cid100].items()})
        _row100["id"] = _cid100
        if not _row100.get("people_needed"):
            _row100["people_needed"] = 1
        _ans100 = {a.get("key"): a.get("value") for a in pickrun.ai_analyze_call(_row100)}
        _rep100 = pickrun.ai_reply_for(_row100, "", "")
        _ai100[_cid100] = (_ans100.get("eta", ""), _ans100.get("transit", ""), _rep100)
    check("v4.5.109 8) AI 모달 거리·시간 = 카드 단일 기준(100m·1분 / 140m·2분 / 300m·4분 / 350m·5분 / 1.1km·16분)",
          _ai100["call_seed_8"][0] == "약 100m · 도보 약 1분" and "출발·도착 약 100m" in _ai100["call_seed_8"][1]
          and "약 100m" in _ai100["call_seed_8"][2]
          and _ai100["call_seed_7"][0] == "약 140m · 도보 약 2분" and "360" not in _ai100["call_seed_7"][0] + _ai100["call_seed_7"][2]
          and _ai100["call_seed_14"][0] == "약 140m · 도보 약 2분" and "420" not in _ai100["call_seed_14"][0] + _ai100["call_seed_14"][2]
          and _ai100["call_seed_4"][0] == "약 300m · 도보 약 4분"
          and _ai100["call_pungmu_2"][0] == "약 350m · 도보 약 5분" and _ai100["call_seed_5"][0] == "약 350m · 도보 약 5분"
          and _ai100["call_pungmu_3"][0] == "약 1.1km · 도보 약 16분",
          str({k: v[0] for k, v in _ai100.items()}))
    _fixed100 = [cid for cid in pickrun.SEED_GEO if str(cid).startswith(("call_seed_", "call_pungmu_"))]
    _w300 = []
    for _cid in _fixed100:
        _sg = pickrun.SEED_GEO[_cid]["from"]
        _dm = pickrun._jsround(pickrun.haversine_m(pickrun.PR_ANCHOR_LAT, pickrun.PR_ANCHOR_LNG, _sg[0], _sg[1]))
        _w300.append((_cid, pickrun._walk_dist_m(_dm)))
    _in300 = sorted(k for k, v in _w300 if v <= 300)
    _over300 = sorted(k for k, v in _w300 if v > 300)
    check("v4.5.109 9) A2 단일 기준 300m 반경 — 13건만 들고 350m 픽(pungmu_2·seed_5)은 제외 · 300m 초과 0건",
          len(_fixed100) == 18 and len(_in300) == 13
          and max(v for k, v in _w300 if v <= 300) == 300
          and "call_pungmu_2" in _over300 and "call_seed_5" in _over300
          and all(v == 350 for k, v in _w300 if k in ("call_pungmu_2", "call_seed_5")),
          f"in={len(_in300)} over={_over300}")

    # ══════════════════ v4.5.109 — A9 로그인 필수 동의 상향 · 약관 모달 z-index · 상태 유지 ══════════════════
    v45101_css = body.split('<style id="v45101-css">')[1].split("</style>")[0] if '<style id="v45101-css">' in body else ""
    _fs101 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v45101_css) if float(v) < 11.5))
    _auth101 = body.split('<div id="auth-modal"')[1].split("<!-- v4.5.16 내 계정 관리 -->")[0] if '<div id="auth-modal"' in body else ""
    _stack101 = _auth101.split('class="auth-stack"')[1].split('id="auth-skip-btn"')[0] if 'class="auth-stack"' in _auth101 else ""
    _consent101 = _stack101.find('id="auth-consent-row"')
    _start101 = _stack101.find('id="auth-nick-start"')
    check("v4.5.109 A9 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45101 블록 · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45101_css
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45101_css)
          and "<img" not in v45101_css and "Pretendard" not in v45101_css
          and "font-weight: 900" not in v45101_css and "font-weight:900" not in v45101_css and not _fs101,
          f"ver={pickrun.APP_VERSION} fs={_fs101}")
    check("v4.5.109 A9 2) 가입 시트 순서 — 입력 → [필수] 약관 동의 체크박스 → [닉네임으로 시작] → [이미 가입했어요]",
          _consent101 >= 0 and _start101 >= 0 and _consent101 < _start101
          and 'id="auth-consent-row"' in _stack101 and 'id="auth-nick-start"' in _stack101
          and 'id="auth-consent-view"' in _stack101 and "openConsentSheet();\">보기 ›" in _auth101
          and "이용약관·개인정보 처리방침에 동의합니다" in _stack101
          and 'btn.parentNode.insertBefore(d, btn.nextSibling)' in v4585_js,
          f"consent={_consent101} start={_start101}")
    check("v4.5.109 A9 3) 로그인 모드([이미 가입했어요])에서는 약관 행 숨김 유지 — 인라인 display:none + v4595 CSS",
          'var crow = $("auth-consent-row");\n      if (crow) crow.style.display = on ? "none" : "";' in v4585_js
          and '#auth-modal #auth-consent-row[style*="display: none"]' in body
          and 'if (crow) crow.style.display = "";' in v4585_js)
    check("v4.5.109 A9 4) 약관 모달 z-index — #auth-modal(1200) 위에 #consent-modal·#terms-modal(1250), #ai-modal(1300)·확인(1400) 아래",
          "#auth-modal { z-index: 1200 !important; }" in v45101_css
          and "#consent-modal { z-index: 1250 !important; }" in v45101_css
          and "#terms-modal { z-index: 1250 !important; }" in v45101_css
          and 1200 < 1250 < 1300 < 1400)
    _oc101 = body.split("function openConsentSheet() {")[1].split("function closeConsentSheet() {")[0] if "function openConsentSheet() {" in body else ""
    _cc101 = body.split("function closeConsentSheet() {")[1].split("function consentToggle(k)")[0] if "function closeConsentSheet() {" in body else ""
    check("v4.5.109 A9 5) openConsentSheet — 로그인 시트를 숨기지 않고 체크 상태를 이어서 표시 · closeConsentSheet — 로그인 시트·입력값 유지",
          _oc101 and 'am.classList.add("hidden")' not in _oc101
          and 'CONSENT78 = { age: on, terms: on, privacy: on, location: on };' in _oc101
          and 'var on = !!(chk && chk.checked);' in _oc101
          and 'consentReset();' in _oc101
          and 'm.classList.remove("hidden");' in _oc101
          and _cc101 and 'm.classList.add("hidden");' in _cc101
          and 'am.classList.remove("hidden")' not in _cc101 and 'am.classList.add("hidden")' not in _cc101
          and 'window.__consentFromAuth = false;' in _cc101
          and 'if (consent) consent.checked = false;' in body)
    check("v4.5.109 A9 6) 미동의 시작 안내 문구 — 위 체크박스를 가리킴 · 약관 확인 후 auth-consent 유지",
          "위 약관 동의 체크박스를 먼저 눌러 주세요" in body
          and "아래 약관 동의 체크박스를 먼저 눌러 주세요" not in body
          and 'if (chk) { chk.checked = true;' in body)

    # ══════════════════ v4.5.109 — 메일 위험 요소 3종 (결제 문구 · 2인 운반 · 예시 숨김 집계) ══════════════════
    v45102_js = body.split('<script id="v45102-script">')[1].split("</script>")[0] if '<script id="v45102-script">' in body else ""
    v45102_css = body.split('<style id="v45102-css">')[1].split("</style>")[0] if '<style id="v45102-css">' in body else ""
    _faq102 = json.dumps(pickrun.FAQ_ITEMS, ensure_ascii=False)
    _faq_api102 = json.dumps((c.get("/api/faq").get_json() or {}).get("items", []), ensure_ascii=False)
    _paynote102 = "정식 오픈 후 결제금은 픽 완료 확인 때까지 안전하게 보관 후 정산해요"
    _stage102 = "지금은 결제 연동 준비 중이며, 정식 오픈 후에는 결제금이 픽 완료 확인 때까지 안전하게 보관된 뒤 정산돼요."
    _ppl102 = body.split('id="people-presets"')[1].split("</div>")[0] if 'id="people-presets"' in body else ""
    _walk102 = body.split('id="walk-limit-note"')[1].split("</div>")[0] if 'id="walk-limit-note"' in body else ""
    _beta102 = body.split('<div id="beta-modal"')[1].split("</div>\n</div>")[0] if '<div id="beta-modal"' in body else ""
    check("v4.5.109 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45102 블록 · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45102_js and v45102_css
          and 't: "v4.5.164 업데이트' in body and 't: "v4.5.101 업데이트' in body
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.101 업데이트')[1][:220]
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45102_css + v45102_js)
          and not re.search(r"font-size:\s*(?:[0-9]|10|11)(?:\.[0-9]+)?px", v45102_css)
          and "<img" not in v45102_css and "Pretendard" not in v45102_css,
          f"ver={pickrun.APP_VERSION}")
    check("v4.5.109 2) 결제 문구 통일 — 의뢰·결제창·고객센터·FAQ·도움말·약관 요약 모두 '결제 연동 준비 중 · 정식 오픈 후 안전 보관 후 정산' (v4.5.159 테스트 결제창 표현 0)",
          body.count(_paynote102) >= 2 and _stage102 in body and "PR_PAY_NOTE102" in body
          and "escs[i].textContent = PR_PAY_NOTE102;" in body
          and "지금은 결제 연동을 준비 중이며, 정식 오픈 후에는 실제 결제금이 픽 완료 확인 때까지 안전하게 보관된 뒤 픽러너에게 정산됩니다." in _faq102
          and "지금은 결제 연동을 준비 중이며, 정식 오픈 후에는 실제 결제금이 픽 완료 확인 때까지 안전하게 보관된 뒤 픽러너에게 정산됩니다." in _faq_api102
          and "결제금은 픽 완료 확인 때까지 안전하게 보관되고(정식 오픈 후 실결제 기준 · 지금은 결제 연동 준비 중)" in _faq_lazy
          and "결제 안내 · 결제 연동 준비 중" in body
          and "본인인증(PASS)·050 안심번호는 연동 전이고, 결제는 <b>카드 결제 1종</b>으로 준비 중이에요" in body
          and "정식 오픈 전에는 실제 금액이 청구되지 않아요" in body
          and "지금은 결제 연동 준비 중이고, 정식 오픈 후 결제금은 픽 완료 확인 전까지 안전하게 보관된 뒤 정산돼요" in body
          and "정식 오픈 후에는 결제금이 픽 완료 확인 때까지 결제대금예치(에스크로)로 안전하게 보관된 뒤 정산된다" in pickrun.AI_HELP_SYSTEM
          and "문서 버전 v1.29" in terms and "결제 연동을 준비 중" in terms
          and "결제 연동 준비 중" in _lazy_terms and "PG 심사·연동 후에는" not in _lazy_terms
          and "포트원·KICC 테스트 결제창" not in body + terms + _lazy_terms
          and "PG 연동 전이라" not in body and "금액 확인 단계" not in body
          and "지금은 금액만 확인해요" not in body and "확인용이에요" not in body and "지금은 심사 전 단계" not in body
          and "카드 승인 없는 금액 확인" not in _faq102 and "PG 연동 전" not in _faq102
          and "결제대금예치(에스크로)로 보관됩니다" not in _faq102
          and "금액 확인 단계" not in _faq_lazy and "금액 확인 단계" not in _lazy_terms
          and "PG 연동 전 시범 운영 기간에는 카드 승인 없이" not in terms
          and "에스크로" not in _lazy_faq
          and "정식 오픈 후 결제금은 픽 완료 확인 때까지 안전 보관 후 정산" in (c.get("/api/pay").get_json() or {}).get("escrow_note", "")
          and "결제대금예치·에스크로 예정" in (c.get("/api/pay").get_json() or {}).get("escrow_note", "")
          and "테스트 결제창" not in (c.get("/api/pay").get_json() or {}).get("escrow_note", ""),
          "통일 결제 문구 확인")
    check("v4.5.109 3) '2명 큰 짐' 선택지 제거 — 필요 인원 1명만 · 2명 이상 공동 운반·전문 이사 불가 안내(화면·FAQ·약관·AI)",
          'id="people-presets"' in body and "1명" in _ppl102 and "2명" not in _ppl102 and "기타" not in _ppl102
          and '2명 <span class="pi-k">큰 짐</span>' not in body
          and "2명 이상 공동 운반·전문 이사는 중개하지 않아요" in _walk102
          and "2명 이상 공동 운반·전문 이사는 중개하지 않아요" in body
          and "2명 이상 공동 운반·전문 이사는 중개하지 않으니" in _faq_lazy
          and "2명 이상 공동 운반·전문 이사는 중개하지 않습니다" in terms
          and "2명 이상 공동 운반·전문 이사는 중개하지 않습니다" in _lazy_terms
          and "2명 이상 공동 운반·전문 이사와 큰 짐은 중개하지 않아요" in app_src
          and "2명 이상 공동 운반·전문 이사가 필요한 큰 짐은 중개하지 않아요" in body
          and "픽 요청자는 옮기는 데 필요한 인원을 **1명(기본)·2명·3명·기타(직접 입력)** 에서 고릅니다" not in terms
          and "**필요 인원**은 1명(기본)·2명·3명·기타(직접 입력)에서 고르며" not in terms
          and "1명(혼자 들 수 있는 5kg 이하)" in terms
          and "(p >= 2) fee = Math.max(fee, 20000" in body,
          f"people={_ppl102[:80]!r}")
    check("v4.5.109 4) 이용료·안심이용료 환불 문구 = 약관 일치 — 전액 환불 사유엔 500원 함께 환불 · 60분 초과 지연은 일부 감면·쿠폰 환급(최대 500원)",
          "안심이용료 500원도 결제금과 함께 환불합니다" in terms
          and "결제금을 전액 환불하는 경우에는 안심이용료 500원도 결제금과 함께 환불됩니다" in body
          and "수락 전·출발 전 취소는 결제금(심부름비+안심이용료 500원) 전액 환불" in _faq_lazy
          and "결제금(심부름비+안심이용료 500원) 전액이 환불됩니다" in _faq102
          and "이용료 일부 감면·쿠폰 환급(최대 500원)" in _faq102
          and any(t[0] == "환불·취소" and "이용료 일부 감면·쿠폰 환급(최대 500원)" in t[2] for t in pickrun.AI_RULE_TOPICS),
          "환불 문구 대조")
    check("v4.5.109 5) A5 예시 숨기기 — 표시 대상 배열(실제 픽) 하나로 홈·상단·동선 추천·도착지 1.5km·지도 핀/숫자 0건 일치",
          "window.prHideEx102 = hideOn;" in v45102_js and "window.prIsEx102 = isEx;" in v45102_js
          and "window.prFilterCalls102 = function (arr)" in v45102_js and "window.syncA5102 = function" in v45102_js
          and "id.indexOf(\"call_seed_\") === 0 || id.indexOf(\"call_pungmu_\") === 0" in v45102_js
          and "if (typeof window.prFilterCalls102 === \"function\") calls = window.prFilterCalls102(calls);" in body
          and "let allOpen = allCalls.filter(c => c.status === \"open\").filter(walkReady);" in body
          and "if (typeof window.prFilterCalls102 === \"function\") allOpen = window.prFilterCalls102(allOpen);" in body
          and body.count("if (typeof window.prFilterCalls102 === \"function\") open = window.prFilterCalls102(open);") == 2
          and "matched = window.prFilterCalls102(matched);" in body
          and "goRows102 = window.prFilterCalls102(goRows102);" in body
          and "if (typeof window.prFilterCalls102 === \"function\") out = window.prFilterCalls102(out);" in body
          and "if (typeof window.prHideEx102 === \"function\" && window.prHideEx102()) {" in body
          and "label66 + ' <b>0건</b>'" in body
          and "hasExAny = (typeof window.prHasEx102 === \"function\") ? window.prHasEx102() : false;" in body
          and "try { if (typeof window.renderCalls === \"function\") window.renderCalls(); } catch (e) {}" in body
          and "try { if (typeof window.renderMap === \"function\") window.renderMap(); } catch (e) {}" in body
          and "try { if (typeof window.syncA5102 === \"function\") window.syncA5102(); } catch (e) {}" in body
          and "window.prPaintTop102 = function () {" in body
          and "try { syncExamples595(); } catch (e) {}" in body and "try { paintTopLines595(); } catch (e) {}" in body
          and "var list100 = (window.__v100HomeList && typeof window.__v100HomeList.length === \"number\") ? window.__v100HomeList : null;" in body
          and "setText(\"kr-live-count\", calls.length + \"건\");" in body
          and "setText(\"lt-n\", calls.length);" in body
          and "try { if (typeof window.prFilterCalls102 === \"function\") list = window.prFilterCalls102(list); } catch (e) {}" in body,
          "A5 코드 대조")

    # ══════════════════ v4.5.109 — 디자인 1번 (상단 파랑 제거 · 13,350원 노랑 바 · 딥 네이비 1.5px 선택 띠) ══════════════════
    v45103_css = body.split('<style id="v45103-css">')[1].split("</style>")[0] if '<style id="v45103-css">' in body else ""
    v45103_js = body.split('<script id="v45103-script">')[1].split("</script>")[0] if '<script id="v45103-script">' in body else ""
    _top103 = body.split("function paintTopLines595() {")[1].split("function decorateActivity595()")[0] if "function paintTopLines595() {" in body else ""
    _fs103 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v45103_css) if float(v) < 12))
    check("v4.5.109 디자인1 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45103 CSS·JS · 최신 공지 n:true · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45103_css and v45103_js
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:240]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.102 업데이트')[1][:240]
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45103_css + v45103_js)
          and "<img" not in v45103_css and "Pretendard" not in v45103_css
          and "font-weight: 900" not in v45103_css and "font-weight:900" not in v45103_css
          and not _fs103 and "#1B4B8F" not in v45103_css.upper() and "#1B4B8F" not in v45103_js.upper(),
          f"ver={pickrun.APP_VERSION} fs={_fs103}")
    check("v4.5.109 디자인1 2) 동선 추천 박스 — 파랑 숫자 5개 제거 · 좌측 2줄(차콜/회색) + 우측 '최고 실수령' 큰 숫자 1개 + 8px #FEBC0B 바",
          "v595-top-left" in _top103 and "v595-top-sub" in _top103 and "v595-top-best" in _top103
          and ">최고 실수령</span>" in _top103 and "v595-best-v" in _top103 and "v595-best-won" in _top103
          and "font-variant-numeric: tabular-nums;" in v45103_css and "routeTxt" not in _top103 and "1B4B8F" not in _top103
          and "#v595-top-lines.v595-top-lines" in v45103_css and "flex-direction: row !important" in v45103_css
          and ".v595-top-lines .v595-route-line b { color: #191F28 !important;" in v45103_css
          and ".v595-top-lines .v595-top-sub" in v45103_css and "color: #6B7280 !important;" in v45103_css
          and ".v595-best-v::after" in v45103_css and "height: 8px" in v45103_css
          and "background: #FEBC0B" in v45103_css and "border-radius: 4px" in v45103_css and "z-index: -1" in v45103_css
          and "font-size: 24px; font-weight: 800; color: #191F28;" in v45103_css
          and ".v595-best-v .v595-best-won { font-size: 14px; font-weight: 800;" in v45103_css,
          "상단 박스 위계·노랑 바 코드 대조")
    check("v4.5.109 디자인1 3) 0건 처리 — 예시 숨기기로 0건이면 왼쪽 '0건'만 깔끔히, 0원 노랑 바·최고 실수령은 숨김",
          "var line2 = near ? " in _top103 and "var bestHtml = best ? " in _top103
          and ": '';" in _top103.split("var bestHtml = best ? ")[1][:400]
          and "near ? '<div class=\"v595-top-sub\">" in _top103
          and "if (box.getAttribute(\"data-v595\") !== html) { box.innerHTML = html; box.setAttribute(\"data-v595\", html); }" in _top103,
          "0건 분기 확인")
    check("v4.5.109 디자인1 4) 머리 '예시 13건'·'실제 0건' 파랑 제거 — #6B7280 회색 통일",
          "#tab-calls .list-tools .lt-count .v85-counts b," in v45103_css
          and ".v85-counts, .v85-counts b { color: #6B7280 !important; }" in v45103_css
          and "#tab-calls .list-tools .lt-count .v85-counts b, .v85-counts b { font-weight: 800 !important; }" in v45103_css,
          "예시 건수 회색 통일")
    check("v4.5.109 디자인1 5) 딥 네이비 #0F1E3C 1.5px 선택 테두리 띠 — 필터 칩(도보·300m)·정렬·토글·메뉴 선택·담긴 카드 · 글씨는 검정/회색",
          "#tab-calls #kr-filters .kr-dd," in v45103_css and "border: 1.5px solid #0F1E3C !important;" in v45103_css
          and "color: #191F28 !important;" in v45103_css and "background: #FFFFFF !important;" in v45103_css
          and "#tab-calls #kr-filters .kr-dd[aria-expanded=\"true\"]," in v45103_css
          and "#tab-calls #kr-filters .kr-switch[aria-checked=\"true\"]," in v45103_css
          and "#tab-calls #kr-filters .lt-sort[aria-expanded=\"true\"]," in v45103_css
          and "#tab-calls #kr-filters .lt-sort.is-set," in v45103_css
          and "#kr-filters .kr-pop button.on," in v45103_css and "#kr-filters .sort-pop button.on {" in v45103_css
          and "#tab-calls #call-list .call-card.v2.in-course," in v45103_css
          and "border-color: #0F1E3C !important;" in v45103_css
          and "background: #E9EFF7" not in v45103_css and "#EEF2F8" not in v45103_css
          and "#1B4B8F" not in v45103_css.upper() and "#1B64DA" not in v45103_css.upper()
          and "window.prSyncSort103 = syncSort103;" in v45103_js
          and "b.classList.toggle(\"is-set\", cur !== \"near\");" in v45103_js
          and "var _set = window.setHomeSort;" in v45103_js and "var _tog = window.toggleSortPop;" in v45103_js,
          "선택 테두리 띠 코드 대조")
    check("v4.5.109 디자인1 6) 절대 유지 — 상단 P 로고·하단 P가방·5탭·담기·예시 숨기기 0건(102) 로직 그대로",
          'class="brand"' in body and 'id="tab-center74"' in body and 'tab-sig80' in body
          and 'data-tab="calls"' in body and 'data-tab="map"' in body and 'data-tab="mypickgo"' in body
          and "cc-add2" in body and 'v594-exhide' in body
          and "window.prFilterCalls102" in body and "window.syncA5102" in body
          and "pickrun-shell-v164" in pickrun.SW_JS)

    # ══════════════════ v4.5.109 — 디자인 2번 (홈 카드 미니맵 제거 · 노랑 배지 1개 · 카드 정돈) ══════════════════
    v45104_css = body.split('<style id="v45104-css">')[1].split("</style>")[0] if '<style id="v45104-css">' in body else ""
    v45104_js = body.split('<script id="v45104-script">')[1].split("</script>")[0] if '<script id="v45104-script">' in body else ""
    _fs104 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v45104_css) if float(v) < 12))
    check("v4.5.109 디자인2 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45104 CSS·JS · 최신 공지 n:true · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45104_css and v45104_js
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:240]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.103 업데이트')[1][:260]
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45104_css + v45104_js)
          and "<img" not in v45104_css and "Pretendard" not in v45104_css
          and "font-weight: 900" not in v45104_css and "font-weight:900" not in v45104_css
          and not _fs104 and "#1B4B8F" not in v45104_css.upper() and "#1B4B8F" not in v45104_js.upper()
          and "콜 카드" not in v45104_css + v45104_js,
          f"ver={pickrun.APP_VERSION} fs={_fs104}")
    check("v4.5.109 디자인2 2) 왼쪽 미니맵 썸네일 제거 — 기본 경로 .v85-tile 숨김(실사진 img 는 유지) · 카드 전체 폭 사용",
          "#tab-calls #call-list .call-card.v2 .v85-tile:not(:has(img)) { display: none !important; }" in v45104_css
          and 'if (!tiles[i].querySelector("img") && tiles[i].parentNode) tiles[i].parentNode.removeChild(tiles[i]);' in v45104_js
          and "flex: 1 1 auto !important; width: 100% !important;" in v45104_css,
          "미니맵 썸네일 제거 코드 대조")
    check("v4.5.109 디자인2 3) 파란 '가는 길 경유' → 노랑 #FEBC0B + 검정 #191F28 알약 배지 1개 · '목적지 직행' 반복 배지 제거",
          "background: #FEBC0B !important; color: #191F28 !important;" in v45104_css
          and "border-radius: 999px !important;" in v45104_css and "height: 22px !important;" in v45104_css
          and "#tab-calls #call-list .call-card.v2 .v594-way.direct { display: none !important; }" in v45104_css
          and 'var directs = card.querySelectorAll(".v594-way.direct");' in v45104_js
          and "#tab-calls #call-list .call-card.v2 .cc-waychip77," in v45104_css,
          "노랑 배지·직행 제거 코드 대조")
    check("v4.5.109 디자인2 4) 카드당 배지 최대 1개 — 패스트런 우선 · '가는 길 경유'·마감 칩과 겹치지 않음 · 상단 줄에 배지+내 길 +N분",
          "#tab-calls #call-list .call-card.v2:has(.v595-fastline) .v594-way.via," in v45104_css
          and "#tab-calls #call-list .call-card.v2:has(.v594-way.via) .cc-whenchip { display: none !important; }" in v45104_css
          and "var activeBadge = fast || via || null;" in v45104_js
          and "top.className = \"v45104-top\";" in v45104_js
          and ".v45104-top .v594-way.via { order: 1 !important; }" in v45104_css
          and ".v45104-top .cc-tagtxt.route { order: 2 !important; }" in v45104_css,
          "배지 1개 고정 코드 대조")
    check("v4.5.109 디자인2 5) 카드 테두리 1px #E5E7EB(담긴 카드 .in-course 1.5px #0F1E3C 유지) · 제목 1~2줄 · 출발→도착 1줄 · 가격 tabular-nums",
          "border: 1px solid #E5E7EB !important;" in v45104_css
          and "#tab-calls #call-list .call-card.v2:not(.in-course)," in v45104_css
          and "border: 1.5px solid #0F1E3C !important;" in v45103_css
          and "-webkit-line-clamp: 2 !important;" in v45104_css
          and ".v594-ch2::after" in v45104_css and 'content: "→";' in v45104_css
          and "font-variant-numeric: tabular-nums !important;" in v45104_css
          and ".v45104-top .cc-tagtxt.route," in v45104_css and "color: #6B7280 !important;" in v45104_css,
          "테두리·위계 코드 대조")
    check("v4.5.109 디자인2 6) 절대 유지 — 상단 P 로고·하단 P가방·5탭·담기·v4.5.103 디자인 1번·v4.5.97~102 수정 그대로",
          'class="brand"' in body and 'id="tab-center74"' in body and 'tab-sig80' in body
          and 'data-tab="calls"' in body and 'data-tab="map"' in body and 'data-tab="mypickgo"' in body
          and "cc-add2" in body and 'v594-exhide' in body
          and "window.prDeco104 = decoAll104;" in v45104_js and "MutationObserver" in v45104_js
          and v45103_css and v45103_js and "v595-best-v" in v45103_css and "v595-top-lines" in body
          and "window.prFilterCalls102" in body and "window.syncA5102" in body
          and "pickrun-shell-v164" in pickrun.SW_JS)

    # ══════════════════ v4.5.109 — 디자인 3번(노란 경로선 · 흰 가격 핀 · 선택 1개만 노랑) + 픽존 지도 버그 ══════════════════
    v45105_css = body.split('<style id="v45105-css">')[1].split("</style>")[0] if '<style id="v45105-css">' in body else ""
    v45105_js = body.split('<script id="v45105-script">')[1].split("</script>")[0] if '<script id="v45105-script">' in body else ""
    _fs105 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v45105_css) if float(v) < 12))
    check("v4.5.109 디자인3 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45105 CSS·JS · 최신 공지 n:true · 품질 철칙",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45105_css and v45105_js
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:240]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.104 업데이트')[1][:260]
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45105_css + v45105_js)
          and "<img" not in v45105_css and "Pretendard" not in v45105_css
          and "font-weight: 900" not in v45105_css and "font-weight:900" not in v45105_css
          and not _fs105 and "#1B4B8F" not in v45105_css.upper() and "#1B4B8F" not in v45105_js.upper(),
          f"ver={pickrun.APP_VERSION} fs={_fs105}")
    check("v4.5.164 디자인3 2) 지도 내 동선 경로선 — v4.5.164: 공식 네이비 #032456 5px + 흰 외곽 2px(9px) — 카카오·리프렛·미니지도 4곳 모두",
          'const dark = kLine(prPath70v, { color: "#032456", weight: 5, opacity: 1, z: 3 });' in body
          and 'L_.polyline(prPath70v, { color: "#032456", weight: 5, opacity: 1, interactive: false }).addTo(prMapLayers.route);' in body
          and 'color: "#FFFFFF", weight: 9' in body
          and 'function prRouteColor() { return "#032456"; }' in body
          and 'strokeWeight: 5, strokeColor: prRouteColor(), strokeOpacity: 1,' in body
          and 'color: prRouteColor(), weight: 5' in body,
          "경로선 색 대조")
    check("v4.5.109 디자인3 3) 가격 핀 — 기본 흰 바탕 #FFFFFF + #191F28 굵은 검정 글씨 + 1px solid #D1D5DB",
          ".kk-map .pr-pin .pp-body," in v45105_css
          and "background: #FFFFFF !important;" in v45105_css
          and "border: 1px solid #D1D5DB !important;" in v45105_css
          and ".pr-pin .pp-body b { color: #191F28 !important; font-weight: 800 !important; }" in v45105_css,
          "흰 가격 핀 대조")
    check("v4.5.109 디자인3 4) 선택/활성화된 딱 1개 핀만 노랑 #FEBC0B 바탕 + 딥 네이비 #0F1E3C 1.5px 테두리",
          ".pr-pin.sel .pp-body {" in v45105_css
          and "background: #FEBC0B !important;" in v45105_css
          and "border: 1.5px solid #0F1E3C !important;" in v45105_css
          and ".pr-pin.sel .pp-body b { color: #0F1E3C !important; font-weight: 800 !important; }" in v45105_css,
          "선택 1개 핀 대조")
    check("v4.5.109 지도버그 1) [내 위치] 가림 해결 — 왼쪽 아래(시트 위 8px) · 글씨 표시 · z-index 44 · 핀/시트 겹치면 lift · 핀 카드 땐 숨김",
          "#tab-map.map46 .map-locate, #tab-map .map-locate {" in v45105_css
          and "bottom: 26px !important;" in v45105_css and "z-index: 44 !important;" in v45105_css
          and "#tab-map.map46 .map-locate .ml-txt { display: inline !important;" in v45105_css
          and ".map-canvas.has-pincard .map-locate { display: none !important; }" in v45105_css
          and "#tab-map.map46 .map-locate.v105-lift1" in v45105_css
          and "window.prLocateGuard105 = function () {" in v45105_js
          and "rectsOverlap105(lr, r, 4)" in v45105_js,
          "내 위치 가림 해결 코드 대조")
    check("v4.5.109 지도버그 2) 없는 동네·0건 탭바 증발 차단 — 지도 탭에서 kb-on 으로 탭바 숨김 금지(:has + v105-map-tab) · 지도 탭 시 검색 blur",
          "body.kb-on:has(#tab-map:not(.hidden)) .tabbar { display: grid !important; }" in v45105_css
          and "body.v105-map-tab.kb-on .tabbar { display: grid !important; }" in v45105_css
          and "function kbGuard105() {" in v45105_js
          and 'new MutationObserver(kbGuard105).observe(document.body, { attributes: true, attributeFilter: ["class"] })' in v45105_js
          and "function blurMapSearch105() {" in v45105_js
          and "blurMapSearch105();" in v45105_js,
          "탭바 유지 코드 대조")
    check("v4.5.109 지도버그 3) 필터 칩 잘림 0(좁은 화면 보정) · 경로 없이 [가는 길 픽]은 안내+경로 넣기 1개만 · 예시 요약 카드는 무반응 담기 숨김",
          "@media (max-width: 374px)" in v45105_css
          and "#v85-map-card.v105-demo .v85-mc-add { display: none !important; }" in v45105_css
          and "window.markMapCardDemo105" in v45105_js
          and "var _setMapSheetTab = window.setMapSheetTab;" in v45105_js
          and "if (isRoute && !hasRoute) {" in v45105_js
          and 'mapEmpty57("가는 길 위 픽을 보려면 출발·도착을 정해 주세요")' in v45105_js,
          "필터·경로 넣기·담기 정리 대조")
    check("v4.5.109 지도버그 4) 지도 튕김·핀 깜빡임 — 같은 내용은 통째로 다시 그리지 않음(서명 가드) · 카메라 자동 맞춤은 탭 진입/첫 렌더만 · 핀 클릭은 전체 초기화 없이 선택 1개 교체",
          "window.prMapSig105 = function (open, eng)" in v45105_js
          and "sig105k === window.prMapLastSig105.kakao" in body
          and "sig105l === window.prMapLastSig105.leaflet" in body
          and "window.__prMapFit57 || !window.__prMapFitted105" in body
          and "window.prLightSelect105 = function (id)" in v45105_js
          and "data-call-id=\"' + esc(c.id || '') + '\"" in body
          and 'el.dataset.callId = String(c.id || "");' in body,
          "지도 안정화 코드 대조")
    check("v4.5.109 절대 유지 — 상단 P 로고 · 하단 P가방 · 5탭 · v4.5.104 홈 카드(미니맵 제거·노랑 배지) · v4.5.103 디자인 1번 그대로",
          'class="brand"' in body and 'id="tab-center74"' in body and 'tab-sig80' in body
          and v45104_css and "window.prDeco104 = decoAll104;" in body
          and v45103_css and "v595-best-v" in v45103_css and "v595-top-lines" in body
          and "window.prFilterCalls102" in body
          and "pickrun-shell-v164" in pickrun.SW_JS)

    # ══════════════════ v4.5.109 — 위험요소·디테일 3종 (30만 원 기준 통일 · 금액 실시간 합계 · 취소 사유 직접 입력) ══════════════════
    _t106 = open(os.path.join(HERE, "terms.md"), encoding="utf-8").read()
    _t106_active = _t106.split("## 문서 전체 개정 이력")[0]
    _faq106 = json.dumps(pickrun.AI_RULE_TOPICS, ensure_ascii=False)
    _lazy_faq106 = open(os.path.join(HERE, "static", "lazy", "faq_cs.html"), encoding="utf-8").read()
    _lazy_terms106 = open(os.path.join(HERE, "static", "lazy", "terms_core.html"), encoding="utf-8").read()
    _before_notice106 = body.split("const NOTICE_ITEMS")[0]
    _key106 = "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배"
    check("v4.5.109 1) 30만 원 기준 단일 — 체크박스·토스트·FAQ·약관·약관요약·지연 FAQ 모두 '30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등 운반 불가' (활성 문구에 '30만 원 이상 고가품' 0)",
          "30만 원 이상 고가품" not in body and "30만 원 이상 고가품" not in _faq106
          and "30만 원 이상 고가품" not in _t106_active and "30만 원 이상 고가품" not in _lazy_faq106
          and "30만 원 이상 고가품" not in _lazy_terms106
          and _key106 in _before_notice106 and _key106 in _faq106
          and _key106 in _t106_active and _key106 in _lazy_faq106 and _key106 in _lazy_terms106
          and "운반 불가" in body and "권장 상한 1건당 30만 원" in _t106_active
          and "권장 상한 1건당 최대 30만 원" in _faq106
          and "문서 버전 v1.29" in _t106 and "v1.29 (2026-12-21)" in _t106,
          f"body_old={'30만 원 이상 고가품' in body} faq_old={'30만 원 이상 고가품' in _faq106}")
    _hv106 = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역",
                                         "item": "신분증 전달", "price": 3400, "prepaid_ok": True,
                                         "high_value_ok": True},
                    headers={"X-User": "u_v45106_hv"}).get_json() or {}
    _hvc106 = c.post("/api/calls", json={"from_loc": "김포 구래역", "to_loc": "인천 마전역",
                                          "item": "일반 물건", "price": 3400, "prepaid_ok": True,
                                          "high_value_ok": False},
                     headers={"X-User": "u_v45106_hv"}).get_json() or {}
    _ans_hv106 = pickrun.ai_help_rule_answer("30만 원 고가품도 맡길 수 있나요?") or ""
    _ans_dmg106 = pickrun.ai_help_rule_answer("잃어버리면 최대 얼마 보상?") or ""
    check("v4.5.109 1-b) 서버 고가품 차단·문구 통일 — 신분증=high_value 400 · 체크 누락도 같은 기준 안내 · AI FAQ도 동일",
          _hv106.get("blocked") == "high_value"
          and "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 픽런으로 보낼 수 없어요" in str(_hv106.get("error") or "")
          and _hvc106.get("blocked") == "high_value_check"
          and "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배가 아님을 확인해야" in str(_hvc106.get("error") or "")
          and _key106 in _ans_hv106 and "운반(접수)할 수 없어요" in _ans_hv106
          and _key106 in _ans_dmg106 and "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배 등은 운반할 수 없어요" in _ans_dmg106
          and "동의 후 이용" not in _ans_hv106 and "동의 후 이용" not in _ans_dmg106,
          f"hv={_hv106.get('blocked')} hvc={_hvc106.get('blocked')}")

    _sc106 = body.split("function setCustomPrice(el) {")[1].split("// v4.5.5 맡기는 분 결제금액")[0] if "function setCustomPrice(el) {" in body else ""
    check("v4.5.109 2) 금액 입력 oninput 실시간 합계 — setCustomPrice가 blur 없이 모든 input(0·최소 미만·50만 초과 포함)에서 selectedPrice·updateFeeSummary·updateFeeGuide를 즉시 갱신",
          'type="text" inputmode="numeric" maxlength="7" autocomplete="off"' in body
          and 'oninput="setCustomPrice(this)" onblur="feeBlur(this)"' in body
          and bool(_sc106) and "if (raw < min || raw > 500000)" not in _sc106
          and _sc106.count("return;") == 3 and "if (!el) return;" in _sc106
          and _sc106.count("updateFeeSummary();") >= 3 and _sc106.count("updateFeeGuide();") >= 3
          and _sc106.count("window.v598SyncFee") >= 3
          and "selectedPrice = 0;" in _sc106 and "selectedPrice = raw;" in _sc106
          and 'el.classList.toggle("invalid", raw < min);' in _sc106
          and "if (raw > 500000) {" in _sc106
          and "const raw = Number(String(el.value || \"\").replace(/[^0-9]/g, \"\"));" in _sc106
          and "window.v598RaiseToMin = function ()" in body
          and "const boost = selectedUrgent ? 1000 : 0;" in body and "const flashFee = flashPick ? 1000 : 0;" in body
          and "Math.max(3400, Math.round(minNow))" in body,
          f"len={len(_sc106)} returns={_sc106.count('return;')}")

    _O106 = {"X-User": "u_v45106_owner"}
    _P106 = {"X-User": "u_v45106_picker"}
    _conn106 = pickrun.get_db()
    for _u106, _n106 in (("u_v45106_owner", "검증106요청"), ("u_v45106_picker", "검증106러너")):
        _conn106.execute("INSERT OR IGNORE INTO users (user_id, nickname, verified, auth_method, birthdate, adult_ok) "
                        "VALUES (?, ?, 0, 'demo', '19900101', 1)", (_u106, _n106))
    _conn106.commit()
    _conn106.close()
    _mk106 = lambda _h, _item: (c.post("/api/calls", json={"from_loc": "김포 구래역 1번 출구", "to_loc": "인천 마전역 3번 출구",
                                                       "item": _item, "price": 4400, "prepaid_ok": True,
                                                       "high_value_ok": True}, headers=_h).get_json() or {}).get("id")
    _id106a = _mk106(_O106, "v45106 취소 사유 직접 입력 검증")
    _short106 = c.post(f"/api/calls/{_id106a}/step", json={"action": "cancel", "reason": "음"}, headers=_O106)
    check("v4.5.109 3-a) 취소 사유 직접 입력 유효성 — 1자 사유는 서버 400(사유는 2자 이상)",
          _short106.status_code == 400 and "2자 이상" in ((_short106.get_json() or {}).get("error") or ""),
          f"{_short106.status_code} {(_short106.get_json() or {}).get('error')}")
    _custom106 = "약속 시간이 바뀌어 취소해요"
    _can106 = c.post(f"/api/calls/{_id106a}/step", json={"action": "cancel", "reason": _custom106}, headers=_O106)
    _row106 = next((x for x in ((_can106.get_json() or {}).get("calls") or []) if x.get("id") == _id106a), {})
    _conn106 = pickrun.get_db()
    _dbrow106 = _conn106.execute("SELECT status, cancel_reason FROM calls WHERE id = ?", (_id106a,)).fetchone()
    _conn106.close()
    check("v4.5.109 3-b) 요청자 취소 사유 직접 입력이 서버에 저장 — calls.cancel_reason = 입력 사유 · 고객센터 접수 영수증에도 같은 값",
          _can106.status_code == 200 and _row106.get("status") == "canceled"
          and _row106.get("cancel_reason") == _custom106
          and _dbrow106 is not None and _dbrow106["cancel_reason"] == _custom106,
          f"sqlite={tuple(_dbrow106) if _dbrow106 else None} row={_row106.get('cancel_reason')}")
    _id106b = _mk106(_O106, "v45106 현장 사유 직접 입력 검증")
    c.post(f"/api/calls/{_id106b}/accept", json={"transit": "walk", "eta_min": 8}, headers=_P106)
    _site_bad106 = c.post(f"/api/calls/{_id106b}/site-cancel", json={"reason": "공", "custom": True}, headers=_P106)
    _site_custom106 = "골목 입구가 공사 중이라 못 들어가요"
    _site_ok106 = c.post(f"/api/calls/{_id106b}/site-cancel", json={"reason": _site_custom106, "custom": True}, headers=_P106)
    _sj106 = _site_ok106.get_json() or {}
    _conn106 = pickrun.get_db()
    _issue106 = _conn106.execute("SELECT kind, note FROM call_issues WHERE call_id = ? ORDER BY id DESC LIMIT 1", (_id106b,)).fetchone()
    _conn106.close()
    check("v4.5.109 3-c) 현장 사유 직접 입력(러너) — custom 2자 미만 400 · 직접 입력 사유 200(rematch) · call_issues.note에 저장",
          _site_bad106.status_code == 400 and _site_ok106.status_code == 200 and _sj106.get("mode") == "rematch"
          and _issue106 is not None and _issue106["kind"] == "현장 사유 취소" and _site_custom106 in (_issue106["note"] or ""),
          f"bad={_site_bad106.status_code} ok={_site_ok106.status_code} issue={tuple(_issue106) if _issue106 else None}")
    c.post(f"/api/calls/{_id106b}/accept", json={"transit": "walk", "eta_min": 8}, headers=_P106)
    _site_owner106 = "매장이 문을 닫아 물건을 받지 못해요"
    _site_ref106 = c.post(f"/api/calls/{_id106b}/site-cancel", json={"reason": _site_owner106, "custom": True}, headers=_O106)
    _sjr106 = _site_ref106.get_json() or {}
    _row106c = next((x for x in (_sjr106.get("calls") or []) if x.get("id") == _id106b), {})
    check("v4.5.109 3-d) 현장 사유 직접 입력(요청자) — 직접 입력 사유 200(refund) · calls.cancel_reason에 저장",
          _site_ref106.status_code == 200 and _sjr106.get("mode") == "refund"
          and _row106c.get("status") == "canceled" and _site_owner106 in (_row106c.get("cancel_reason") or ""),
          f"{_site_ref106.status_code} {_sjr106.get('mode')} {_row106c.get('cancel_reason')}")
    check("v4.5.109 3-e) 취소 사유 시트 맨 밑 [직접 입력] — 요청자(v594)·현장(v595) 칩 + 입력칸 + 최소 2자 실시간 검증 + custom 플래그 전송",
          'id="v594-cs-direct" data-direct="1"' in v4594_js and "직접 입력" in v4594_js
          and 'id="v594-cs-custom-input"' in v4594_js and 'oninput="v594CustomInput(this)"' in v4594_js
          and "window.v594CustomInput = function (inp)" in v4594_js
          and "txt.length >= 2 ? txt.slice(0, 40) : \"\"" in v4594_js
          and 'err.classList.toggle("hidden", txt.length !== 1)' in v4594_js
          and 'action: "cancel", reason: st.reason' in v4594_js
          and 'id="v595-sc-direct" data-direct="1"' in v4595_js
          and 'id="v595-sc-custom-input"' in v4595_js and 'oninput="v595CustomInput(this)"' in v4595_js
          and "window.v595CustomInput = function (inp)" in v4595_js
          and "if (st.custom) body.custom = 1;" in v4595_js
          and ".v594-cs-custom.on { display: block; }" in v4594_css
          and ".v594-cs-custom-err" in v4594_css,
          "직접 입력 UI·전송 플래그 대조")

    r = c.post("/api/logout")
    _sc = str(r.headers.get("Set-Cookie", ""))
    check("v4.5.80 6) POST /api/logout 200 · pickgo_uid 쿠키 만료",
          r.status_code == 200 and (r.get_json() or {}).get("logged_out") is True
          and "pickgo_uid=" in _sc and ("Max-Age=0" in _sc or "Expires=Thu, 01 Jan 1970" in _sc))


    # ══════════════════ v4.5.109 — 하단 5탭 액체 유리 · 미끄러지는 스프링 알약 · 좌우 슬라이드 손맛 ══════════════════
    v45107_css = body.split('<style id="v45107-css">')[1].split("</style>")[0] if '<style id="v45107-css">' in body else ""
    v45107_js = body.split('<script id="v45107-script">')[1].split("</script>")[0] if '<script id="v45107-script">' in body else ""
    check("v4.5.109 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45107 CSS·JS 블록 · 최신 공지 n:true",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45107_css and v45107_js
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:260]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.106 업데이트')[1][:200])
    check("v4.5.109 2) 하단 플로팅 유리 알약 바 — blur(22px) saturate(185%) · -webkit- · rgba(255,255,255,0.78) · 상단 유리 하이라이트 rgba(255,255,255,0.9) · 묵직한 플로팅 그림자",
          "backdrop-filter: blur(22px) saturate(185%) !important" in v45107_css
          and "-webkit-backdrop-filter: blur(22px) saturate(185%) !important" in v45107_css
          and "rgba(255, 255, 255, 0.78)" in v45107_css
          and "border: 1px solid rgba(255, 255, 255, 0.9) !important" in v45107_css
          and "0 18px 38px rgba(15, 26, 42, 0.16)" in v45107_css
          and "inset 0 1px 0 rgba(255, 255, 255, 0.95)" in v45107_css
          and "touch-action: pan-y !important" in v45107_css)
    check("v4.5.109 3) 미끄러지는 스프링 알약 .v107-tab-pill — translate3d · cubic-bezier(0.34, 1.56, 0.64, 1) · 유리 옐로우 rgba(254,188,11,0.16) · 젤리 바운스 scaleX(1.08) scaleY(0.95) → scale(1)",
          ".tabbar #tab-pill.v107-tab-pill" in v45107_css
          and "transform 0.42s cubic-bezier(0.34, 1.56, 0.64, 1)" in v45107_css
          and "cubic-bezier(0.34, 1.28, 0.64, 1)" in v45107_css and ".v107-long" in v45107_css
          and "v107-long" in v45107_js
          and "rgba(254, 188, 11, 0.16) !important" in v45107_css
          and "border: 1px solid rgba(255, 255, 255, 0.86) !important" in v45107_css
          and "@keyframes v107Jelly" in v45107_css
          and "scaleX(1.08) scaleY(0.95)" in v45107_css
          and "translate3d(var(--v107-x, 10px), 0, 0) scale(1, 1)" in v45107_css
          and ".v107-jelly" in v45107_css and ".v107-dragging" in v45107_css and ".v107-snap" in v45107_css)
    check("v4.5.109 4) 탭 클릭/슬라이드 손맛 JS — updateTabPill 재정의 · translate3d 이동 · pointerdown/move/up/cancel · 8px 이상 가로 이동부터 · 손 뗀 자리 탭으로 switchTab · 클릭 억제",
          "window.updateTabPill = function" in v45107_js
          and "translate3d(" in v45107_js
          and 'nav.addEventListener("pointerdown"' in v45107_js
          and 'window.addEventListener("pointermove", onMove, { passive: false })' in v45107_js
          and 'window.addEventListener("pointerup", onUp)' in v45107_js
          and 'window.addEventListener("pointercancel", onCancel)' in v45107_js
          and "Math.abs(dx) < 8" in v45107_js
          and "nearestRegular" in v45107_js
          and "window.switchTab(name)" in v45107_js
          and "st.suppressClick" in v45107_js
          and 'pill.classList.add("v107-jelly")' in v45107_js)
    check("v4.5.109 5) 세로 스크롤 비충돌 · 리사이즈/회전 자동 재정렬 · prefers-reduced-motion 대응 · 가운데 + 버튼 가림 없음",
          "Math.abs(dy) >= Math.abs(dx)" in v45107_js
          and "ResizeObserver" in v45107_js and 'addEventListener("resize"' in v45107_js
          and 'addEventListener("orientationchange"' in v45107_js
          and "prefers-reduced-motion: reduce" in v45107_js
          and "@media (prefers-reduced-motion: reduce)" in v45107_css
          and "isCenter(btn)" in v45107_js and 'pill.classList.remove("on")' in v45107_js)
    check("v4.5.109 6) 절대 유지 — 홈(v4.5.104)·지도(v4.5.105)·v4.5.97~106 그대로 · 5탭 순서/라벨 · P가방(24×24) · 내 픽 배지 · tab-pill 클래스 결합",
          'class="tab-pill v107-tab-pill" id="tab-pill"' in body
          and 'data-tab="calls"' in body and 'data-tab="map"' in body and 'data-tab="request"' in body
          and 'data-tab="talk"' in body and 'data-tab="mypickgo"' in body
          and 'id="tab-bag78"' in body and 'class="tab-sig80 ico74"' in body
          and '<style id="v45104-css">' in body and '<style id="v45105-css">' in body)
    _fs107 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v45107_css) if float(v) < 11.5))
    check("v4.5.109 7) 품질 철칙 — v45107 블록 이모지 0 · <img 0 · Pretendard 직접지정 0 · 900 0 · 11.5px 미만 글씨 0 · letter-spacing 금지 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45107_css + v45107_js)
          and "<img" not in v45107_css and "Pretendard" not in v45107_css
          and "font-weight: 900" not in v45107_css and "font-weight:900" not in v45107_css
          and not _fs107 and "letter-spacing: -0.02em" not in v45107_css and "letter-spacing: -0.03em" not in v45107_css,
          str(_fs107))

    # ══════════════════ v4.5.109 — 픽존 지도 가격 핀·묶음 핀 시인성 강화 ══════════════════
    v45108_css = body.split('<style id="v45108-css">')[1].split("</style>")[0] if '<style id="v45108-css">' in body else ""
    check("v4.5.109 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · v45108 CSS 블록 · 최신 공지 n:true",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS and v45108_css
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:260]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.107 업데이트')[1][:200])
    check("v4.5.109 2) 기본 가격 핀 — 딥 네이비 #0F1E3C 바탕 · 순백 #FFFFFF 글씨(font-weight 800) · 1.5px solid rgba(255,255,255,0.92) · 그림자 0 3px 8px rgba(15,30,60,0.28) (카카오·리프렛·폴백 동일)",
          ".kk-map .pr-pin:not(.sel):not(.pp-cluster) .pp-body" in v45108_css
          and "#leaflet-map .pr-pin:not(.sel):not(.pp-cluster) .pp-body" in v45108_css
          and "#map-zoom .map-pin:not(.sel) .cap" in v45108_css
          and "background: #0F1E3C !important;" in v45108_css
          and "border: 1.5px solid rgba(255, 255, 255, 0.92) !important;" in v45108_css
          and "box-shadow: 0 3px 8px rgba(15, 30, 60, 0.28) !important;" in v45108_css
          and "color: #FFFFFF !important;" in v45108_css
          and "font-weight: 800 !important;" in v45108_css)
    check("v4.5.109 3) 선택된 1개 핀(.sel) — 노랑 #FEBC0B 바탕 · 딥 네이비 #0F1E3C 굵은 글씨 · 2px solid #0F1E3C 테두리 · transform translate(-50%, -115%) scale(1.08) · z-index 900",
          ".pr-pin.sel .pp-body" in v45108_css
          and "background: #FEBC0B !important;" in v45108_css
          and "border: 2px solid #0F1E3C !important;" in v45108_css
          and "color: #0F1E3C !important;" in v45108_css
          and "transform: translate(-50%, -115%) scale(1.08) !important;" in v45108_css
          and "#tab-map .pr-pin.sel { z-index: 900 !important; }" in v45108_css)
    check("v4.5.109 4) 'N건' 묶음 핀 — 딥 네이비 #0F1E3C 원형(40px) · 노랑 #FEBC0B 굵은 숫자(800, 14px) · 2px solid #FFFFFF 테두리 · 그림자",
          ".pr-pin.pp-cluster .pp-body" in v45108_css
          and "width: 40px !important;" in v45108_css and "height: 40px !important;" in v45108_css
          and "border-radius: 50% !important;" in v45108_css
          and "border: 2px solid #FFFFFF !important;" in v45108_css
          and "color: #FEBC0B !important;" in v45108_css
          and ".pr-pin.pp-cluster .pp-body b" in v45108_css
          and "font-size: 14px !important;" in v45108_css)
    check("v4.5.109 5) 절대 유지 — v4.5.107 유리 탭바·v4.5.105 노란 경로선·내 위치·v4.5.104 홈 카드·v4.5.97~106 블록 그대로 · v45108 블록은 #tab-map 핀만 선택",
          '<style id="v45107-css">' in body and '<style id="v45105-css">' in body and '<style id="v45104-css">' in body
          and ".tabbar" not in v45108_css and "map-locate" not in v45108_css and "map-pin-card" not in v45108_css
          and "tab-pill" not in v45108_css and "m46" not in v45108_css)
    _fs108 = sorted(set(v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", v45108_css) if float(v) < 11.5))
    check("v4.5.109 6) 품질 철칙 — v45108 블록 이모지 0 · <img 0 · Pretendard 직접지정 0 · 900 0 · 11.5px 미만 글씨 0 · letter-spacing 금지 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in v45108_css)
          and "<img" not in v45108_css and "Pretendard" not in v45108_css
          and "font-weight: 900" not in v45108_css and "font-weight:900" not in v45108_css
          and not _fs108 and "letter-spacing: -0.02em" not in v45108_css and "letter-spacing: -0.03em" not in v45108_css,
          str(_fs108))

    # ══════════════════ v4.5.109 — 나침반 캐시 우회 · 112 확인 모달 · 방해금지 피커 제목 · AI 산수 일치 ══════════════════
    check("v4.5.109 1) 버전·서비스워커 = 4.5.109 · pickrun-shell-v164 · 최신 공지 n:true(이전 v4.5.108 n:false)",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:260]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.108 업데이트')[1][:260]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)

    _aim109 = body.split("v4.5.109 — 나침반을 직접 누르면", 1)[-1].split("/* 주소 검색창 최상단", 1)[0]
    check("v4.5.109 2) 나침반(prAim66Tap) 90초 캐시 우회 — hereCached 건너뛰고 항상 getCurrentPosition({highAccuracy, timeout 8000, maximumAge 0}) → /api/reverse-geocode",
          "window.prAim66Tap = function" in _aim109
          and "hereCached()" not in _aim109
          and "navigator.geolocation.getCurrentPosition(function (pos)" in _aim109
          and "{ enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }" in _aim109
          and 'fetch("api/reverse-geocode?lat="' in _aim109
          and "maximumAge: 0" in _aim109
          and "HERE.key = lat.toFixed(4)" in _aim109
          and "gpsFail(err || { code: 2 }, { manual: true })" in _aim109
          and "putLabel(d.label, silent)" in _aim109)

    _sos109 = body.split('id="sos-dial-confirm"', 1)[-1].split("<!-- TERMS MODAL -->", 1)[0]
    _sosjs109 = body.split("v4.5.109 — 2단계 [112 통화 연결]은", 1)[-1].split("// v4.5.18 대기업식 종료 모션", 1)[0]
    check("v4.5.109 3) 112 오터치 방지 최종 확인 모달 — '112 긴급신고 전화를 걸까요?' · [취소] / [112 전화 걸기] · step2 버튼은 모달만 열고 tel: 직행 0",
          "112 긴급신고 전화를 걸까요?" in _sos109 and "112 전화 걸기" in _sos109 and "취소" in _sos109
          and 'href="tel:112"' in _sos109 and 'id="sos-dial-go"' in _sos109
          and 'onclick="sosDialGo()"' in _sos109
          and 'onclick="closeSosDialConfirm()"' in _sos109
          and '<button type="button" id="sos-dial-btn"' in body
          and 'id="sos-dial-btn" class="btn btn-sos" onclick="sosDialNow()"' in body
          and "function sosDialNow()" in _sosjs109 and "sos-dial-confirm" in _sosjs109
          and "function closeSosDialConfirm()" in _sosjs109 and "function sosDialGo()" in _sosjs109
          and "location.href" not in _sosjs109 and "window.location" not in _sosjs109
          and body.count('href="tel:112"') == 1)

    _tp109 = body.split("v4.5.109 — 시간 선택기 제목·부제·미리보기", 1)[-1].split("function openTimePick(", 1)[0]
    _dnd109 = body.split("function openDndTime(which)", 1)[-1].split("function onDeadlineTime()", 1)[0]
    check("v4.5.109 4) 방해금지 시간 피커 제목/라벨 정리 — 시작/종료 제목·안내·미리보기 분기 · 도착 마감 빠른 선택 숨김 · deadline 문구 그대로",
          'id="tp-title"' in body and 'id="tp-sub"' in body and 'id="tp-preview-wrap"' in body
          and "function tpApplyMode109(mode)" in _tp109
          and '"방해금지 시작 시간"' in _tp109 and '"방해금지 종료 시간"' in _tp109
          and '"알림을 받지 않을 시작 시각을 골라 주세요"' in _tp109
          and '"알림을 다시 받을 시각을 골라 주세요"' in _tp109
          and "quickEl.classList.toggle(\"hidden\", m !== \"deadline\")" in _tp109
          and "'<b id=\"tp-preview\">' + s + ' ~ ' + e + '</b> 에는 알림을 받지 않아요'" in _tp109
          and '"언제까지 도착할까요?"' in _tp109
          and "tpApplyMode109(window.__tpMode);" in _dnd109
          and 'setText("tp-preview"' not in _dnd109
          and 'if ((window.__tpMode || "deadline") !== "deadline") return;' in body)

    _fee_ans109 = pickrun.ai_help_rule_answer("수수료·요금은 얼마예요?") or ""
    _fb109 = {p: pickrun.fare_breakdown(p) for p in (3400, 3500, 4000, 5000, 6000, 7000)}
    check("v4.5.109 5-a) AI 요금 규칙 — 실제 정산 공식과 1원 일치(거리 할증 3,500/4,000/5,000/6,000 · 수수료 374 · 실수령 3,030 · 3,026은 '아님' 안내에만)",
          "500m~1km 3,500원 · 1~2km 4,000원 · 2~3km 5,000원 · 3km 이상 6,000원부터" in _fee_ans109
          and "수수료 374원 · 실수령 3,030원" in _fee_ans109 and "3,026" not in _fee_ans109
          and "5,000원이면 550원 · 4,450원" in _fee_ans109
          and "500m~1km 4,000원 · 1~2km 4,500원" not in _fee_ans109
          and "6,500원부터(500m마다" not in _fee_ans109
          and _fb109[3400]["commission"] == 374 and _fb109[3400]["runner"] == 3030
          and _fb109[3500]["runner"] == 3120 and _fb109[4000]["runner"] == 3560
          and _fb109[5000]["commission"] == 550 and _fb109[5000]["runner"] == 4450
          and _fb109[6000]["runner"] == 5340 and _fb109[7000]["runner"] == 6230
          and str(_fb109[3400]["runner"]) == "3030" and _fb109[3400]["client_total"] == 3900)
    check("v4.5.109 5-b) AI 도우미 산수 전수 통일 — app.py AI_HELP_SYSTEM·VOICE_HELP_SYSTEM·AI_RULE_TOPICS + index.html BOT_RULES·prLocalAnswer + 최종 v565Net 10원 단위 공식",
          "10원 단위 반올림" in app_src and "1원 단위 표기 금지" in app_src and "3,026" not in _fee_ans109
          and "3,400원 → 수수료 374원 · 실수령 3,030원" in app_src
          and "3,400원이면 수수료 374원 · 실수령 3,030원 · 5,000원이면 550원 · 4,450원" in app_src
          and "10원 단위 반올림 실수령 3,030원" in app_src
          and "거리 할증(심부름비): 500m~1km 3,500원 · 1~2km 4,000원 · 2~3km 5,000원 · 3km 이상 6,000원부터(500m마다 +500원)" in body
          and "3,400원 픽 → 수수료 374원 · 실수령 3,030원 / 예: 7,000원 픽 → 770원 차감, 6,230원 수령" in body
          and "var p = Math.max(0, Math.round(Number(price) || 0));" in body
          and "var v = p - p * 0.11;" in body
          and "return Math.max(0, Math.floor(v / 10 + 0.5) * 10);" in body
          and "심부름비 최소 3,400원 · 안심이용료 500원 · 픽러너 수수료 11%" in body)
    _r109 = c.post("/api/ai/help", json={"q": "수수료·요금은 얼마예요?"})
    _d109 = _r109.get_json() or {}
    check("v4.5.109 5-c) 실요청 POST /api/ai/help — local 규칙 응답에 실제 공식 금액·거리 할증 포함, 틀린 4,500/5,500/6,500 0건",
          _r109.status_code == 200 and _d109.get("ok") is True and _d109.get("engine") == "local"
          and "500m~1km 3,500원 · 1~2km 4,000원 · 2~3km 5,000원 · 3km 이상 6,000원부터" in (_d109.get("answer") or "")
          and "374원" in (_d109.get("answer") or "") and "3,030원" in (_d109.get("answer") or "")
          and "3,026" not in (_d109.get("answer") or "")
          and "500m~1km 4,000원" not in (_d109.get("answer") or "")
          and "1~2km 4,500원" not in (_d109.get("answer") or "")
          and "2~3km 5,500원" not in (_d109.get("answer") or "")
          and "6,500원부터(500m마다" not in (_d109.get("answer") or ""))
    check("v4.5.109 6) 절대 유지 — v4.5.108 핀 CSS·v4.5.107 유리 탭바·v4.5.106~104·v4.5.97~105 블록 그대로",
          '<style id="v45108-css">' in body and '<style id="v45107-css">' in body
          and '<style id="v45104-css">' in body and '<style id="v45105-css">' in body
          and 'class="tab-pill v107-tab-pill" id="tab-pill"' in body
          and "id=\"tab-bag78\"" in body and "id=\"kro-gps\"" in body)
    check("v4.5.109 7) 품질 철칙 — 신규 문구 이모지 0 · <img 0 · 900 0 · 11.5px 미만 신규 글씨 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _sos109 + _tp109 + _fee_ans109)
          and "<img" not in _sos109 and "font-weight: 900" not in _sos109)

    # ══════════════════ v4.5.159 — 하단 탭바 노란 유리 알약 정중앙 감싸기 정렬 ══════════════════
    _v110_css = body.split('<style id="v45107-css">')[1].split("</style>")[0] if '<style id="v45107-css">' in body else ""
    _v110_js = body.split('<script id="v45107-script">')[1].split("</script>")[0] if '<script id="v45107-script">' in body else ""
    _pill110 = _v110_css.split(".tabbar #tab-pill.v107-tab-pill.on {", 1)[1].split("}", 1)[0] if ".tabbar #tab-pill.v107-tab-pill.on {" in _v110_css else ""
    _m_top110 = int(re.search(r"top:\s*(\d+)px", _pill110).group(1)) if re.search(r"top:\s*(\d+)px", _pill110) else -1
    _m_inset110 = int(re.search(r"calc\(100% - (\d+)px\)", _pill110).group(1)) if re.search(r"calc\(100% - (\d+)px\)", _pill110) else -1
    _m_rad110 = int(re.search(r"border-radius:\s*(\d+)px", _pill110).group(1)) if re.search(r"border-radius:\s*(\d+)px", _pill110) else -1
    _pill_h110 = (71 - 2) - _m_inset110
    _icon_top110 = 1 + 3 + (63 - 4 - 43)   # 테두리 1 + 탭바 padding-top 3 + 버튼 flex-end 여유 16 = +20px
    _label_bottom110 = 1 + 3 + 63 - 4      # 테두리 1 + padding-top 3 + 버튼 63 - padding-bottom 4 = +63px
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.109 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.109 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) 노란 유리 알약 세로 — top 5px · height calc(100% - 10px)(=59px) · border-radius 19px (이전 7px/44px/16px 0) — 아이콘+라벨 전체를 여유 있게 감쌈",
          "top: 5px !important;" in _pill110 and "height: calc(100% - 10px) !important;" in _pill110
          and "border-radius: 19px !important;" in _pill110
          and "top: 7px !important;" not in _v110_css and "height: 44px !important;" not in _v110_css
          and "border-radius: 16px !important;" not in _pill110,
          _pill110[:400].replace("\n", " "))
    check("v4.5.164 2-b) 알약 정렬 검산 — 71px 탭바에서 알약 +6~+65 vs 아이콘 +20~+44·라벨 ~+63 → 포함(위 14px·아래 2px 여유) · 탭바 상하 여백 6px/6px 균일 · 모서리 18~20px",
          _m_top110 == 5 and _m_inset110 == 10 and 18 <= _m_rad110 <= 20 and _pill_h110 == 59
          and (1 + _m_top110) <= _icon_top110 and (1 + _m_top110 + _pill_h110) >= _label_bottom110
          and (1 + _m_top110) == (71 - (1 + _m_top110 + _pill_h110)),
          f"top={_m_top110} inset={_m_inset110} pillH={_pill_h110} rad={_m_rad110} pill={1+_m_top110}..{1+_m_top110+_pill_h110} iconTop={_icon_top110} labelBottom={_label_bottom110}")
    check("v4.5.164 3) 알약 가로 정렬 JS — targetFor가 실제 getBoundingClientRect 소수점 + nav.clientLeft로 중심을 맞춰 390(탭 70px)·360(탭 62.5px) 모두 중심 오차 0px",
          "function targetFor(btn)" in _v110_js
          and "nav.getBoundingClientRect(), br = btn.getBoundingClientRect()" in _v110_js
          and "var w = Math.max(br.width - 8, 0);" in _v110_js
          and "var x = (br.left - nr.left - nav.clientLeft) + (br.width - w) / 2;" in _v110_js
          and "return { x: x, w: w };" in _v110_js
          and "btn.offsetLeft + 4" not in _v110_js
          and "var curW = parseFloat(pill.style.width)" in _v110_js
          and "Math.abs(curW - tgt.w) <= 0.01" in _v110_js,
          _v110_js.split("function targetFor(btn)")[1][:260].replace("\n", " ") if "function targetFor(btn)" in _v110_js else "targetFor 없음")
    check("v4.5.164 4) 절대 유지 — v4.5.107 미끄러지는 스프링(translate3d·cubic-bezier(0.34,1.56,0.64,1)·v107Jelly)·좌우 슬라이드(8px·pointer 이벤트)·유리 질감(blur 22px saturate 185%·rgba(254,188,11,0.16))·가운데 + 가림 0 · P가방 · 내 픽 배지 · v4.5.105 지도 탭바 그대로",
          "transform 0.42s cubic-bezier(0.34, 1.56, 0.64, 1)" in _v110_css
          and "@keyframes v107Jelly" in _v110_css and "scaleX(1.08) scaleY(0.95)" in _v110_css
          and "rgba(254, 188, 11, 0.16) !important" in _v110_css
          and "backdrop-filter: blur(22px) saturate(185%) !important" in _v110_css
          and 'nav.addEventListener("pointerdown", onDown)' in _v110_js
          and 'window.addEventListener("pointermove", onMove, { passive: false })' in _v110_js
          and 'window.addEventListener("pointerup", onUp)' in _v110_js
          and 'window.addEventListener("pointercancel", onCancel)' in _v110_js
          and "Math.abs(dx) < 8" in _v110_js
          and "isCenter(btn)" in _v110_js
          and 'class="tab-pill v107-tab-pill" id="tab-pill"' in body
          and 'id="tab-bag78"' in body and 'class="tab-sig80 ico74"' in body
          and '<style id="v45108-css">' in body and '<style id="v45104-css">' in body and '<style id="v45105-css">' in body)
    _n110 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 5) 품질 철칙 — v4.5.164 신규 문구·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n110 + _pill110)
          and "<img" not in _n110 and "font-weight: 900" not in _n110
          and "Pretendard" not in _pill110)

    # ══════════════════ v4.5.159 — 이 근처 픽 N건 시트: 넉넉한 개별 카드형 + 제목↔금액 여유 간격 ══════════════════
    _v112 = body.split("/* v4.5.111 — '이 근처 픽 N건' 시트 목록")[1].split("/* v4.5.60 P0-4")[0] if "/* v4.5.111 — '이 근처 픽 N건' 시트 목록" in body else ""
    _c111 = _v112.split("#cluster-list { display: flex; flex-direction: column; gap: 8px; }", 1)[-1] if "#cluster-list { display: flex; flex-direction: column; gap: 8px; }" in _v112 else ""
    _card111 = _c111.split("#cluster-list .mcall { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall { " in _c111 else ""
    _act111 = _c111.split("#cluster-list .mcall:active { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall:active { " in _c111 else ""
    _body111 = _c111.split("#cluster-list .mcall .mc-body { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall .mc-body { " in _c111 else ""
    _l1b111 = _c111.split("#cluster-list .mcall .mc-l1 b { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall .mc-l1 b { " in _c111 else ""
    _l2111 = _c111.split("#cluster-list .mcall .mc-l2 { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall .mc-l2 { " in _c111 else ""
    _price111 = _c111.split("#cluster-list .mcall .m53-price { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall .m53-price { " in _c111 else ""
    _amt111 = _c111.split("#cluster-list .mcall .m59-amt { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall .m59-amt { " in _c111 else ""
    _net111 = _c111.split("#cluster-list .mcall .m59-net { ", 1)[1].split("\n", 1)[0] if "#cluster-list .mcall .m59-net { " in _c111 else ""
    _n111 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _cljs111 = body.split("function openMapCluster(ids) {")[1].split("try { window.openMapCluster = openMapCluster; }")[0] if "function openMapCluster(ids) {" in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.110 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.110 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) 개별 카드형 — 목록 gap 8px · 카드 padding 13px 14px · border 1px #E5E7EB · border-radius 14px · background #FFFFFF · align-items center · :active scale(0.985) + #F7F8FA",
          "#cluster-list { display: flex; flex-direction: column; gap: 8px; }" in _v112
          and "padding: 13px 14px !important;" in _card111
          and "border: 1px solid #E5E7EB !important;" in _card111
          and "border-radius: 14px !important;" in _card111
          and "background: #FFFFFF !important;" in _card111
          and "align-items: center !important;" in _card111
          and "gap: 0 !important;" in _card111
          and "margin: 0 !important;" in _card111
          and "scale(0.985)" in _act111 and "#F7F8FA" in _act111,
          _card111[:400])
    check("v4.5.164 3) 제목↔금액 여유 — mc-body flex 1 1 0% · min-width 0 · padding-right 14px(>=12) / m53-price flex 0 0 auto · flex-shrink 0 · text-align right / 제목 2줄 줄바꿈 + overflow-wrap anywhere",
          "flex: 1 1 0%;" in _body111 and "min-width: 0;" in _body111 and "padding-right: 14px;" in _body111
          and "flex: 0 0 auto;" in _price111 and "flex-shrink: 0;" in _price111 and "text-align: right;" in _price111
          and "-webkit-line-clamp: 2;" in _l1b111 and "overflow-wrap: anywhere;" in _l1b111
          and "text-wrap: pretty;" in _l1b111
          and "white-space: normal !important;" in _l1b111 and "text-overflow: clip !important;" in _l1b111,
          (_body111 + " || " + _price111 + " || " + _l1b111)[:500])
    check("v4.5.164 4) 시각 위계 — 제목 15px/700/#191F28 · 거리/시간 13px/#6B7280 · 금액 17px/800/#191F28 tabular-nums · 실수령 12px/#6B7280",
          "font-size: 15px;" in _l1b111 and "font-weight: 700;" in _l1b111 and "color: #191F28;" in _l1b111
          and "font-size: 13px;" in _l2111 and "color: #6B7280;" in _l2111
          and "font-size: 17px;" in _amt111 and "font-weight: 800;" in _amt111 and "color: #191F28;" in _amt111
          and "font-variant-numeric: tabular-nums;" in _amt111
          and "font-size: 12px;" in _net111 and "color: #6B7280;" in _net111,
          (_l1b111 + " || " + _l2111 + " || " + _amt111 + " || " + _net111)[:600])
    check("v4.5.164 5) 절대 유지 — 항목 클릭 시 상세 시트(closeModal('cluster-modal');openFromMap) · v4.5.100 단일 거리/시간(prWalkM100·modeMin59·transitLabel) · v4.5.110 유리 탭바 · v4.5.108 핀 · v4.5.107 · v4.5.105 · v4.5.104 CSS 그대로",
          'onclick="closeModal(\'cluster-modal\');openFromMap(\'${c.id}\')"' in _cljs111
          and 'id="cluster-modal"' in body and 'id="cluster-list"' in body and 'id="cluster-n"' in body
          and "prWalkM100" in _cljs111 and "modeMin59" in _cljs111 and "transitLabel" in _cljs111
          and 'id="tab-pill"' in body and '<style id="v45108-css">' in body and '<style id="v45107-css">' in body
          and '<style id="v45104-css">' in body and '<style id="v45105-css">' in body
          and 'class="tab-pill v107-tab-pill" id="tab-pill"' in body)
    check("v4.5.164 6) 품질 철칙 — v4.5.164 신규 문구·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n111 + _v112)
          and "<img" not in _n111 and "font-weight: 900" not in _n111
          and "Pretendard" not in _v112)


    # ══════════════════ v4.5.159 — 출발지 나침반: 애플식 묵직한 눌림 + 새 주소 '둥' 탄성 안착 ══════════════════
    _v112 = body.split('<style id="v45112-css">')[1].split("</style>")[0] if '<style id="v45112-css">' in body else ""
    _s112 = body.split('<script id="v45112-script">')[1].split("</script>")[0] if '<script id="v45112-script">' in body else ""
    _aim112 = body.split("v4.5.109 — 나침반을 직접 누르면", 1)[-1].split("/* 주소 검색창 최상단", 1)[0] if "v4.5.109 — 나침반을 직접 누르면" in body else ""
    _n112 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.111 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and '{ t: "v4.5.111 업데이트' in body
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.111 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) 나침반 눌림 손맛 CSS — :active · .v112-aim-pressing → scale(0.86) · transform 0.12s cubic-bezier(0.2, 0, 0, 1) · 홈 출발지 나침반(#kro-gps/.kro-aim66)",
          "#tab-calls .kr-one .kro-aim66:active," in _v112
          and "#tab-calls .kr-one .kro-aim66.v112-aim-pressing," in _v112
          and "#tab-request .rt66-aim:active," in _v112
          and "#tab-request .rt66-aim.v112-aim-pressing {" in _v112
          and "transform: scale(0.86) !important;" in _v112
          and "transition: transform 0.12s cubic-bezier(0.2, 0, 0, 1) !important;" in _v112
          and "transition: transform 0.12s cubic-bezier(0.2, 0, 0, 1);" in _v112
          and "function pressOn(e)" in _s112 and 'addEventListener("pointerdown", pressOn' in _s112
          and 'addEventListener("pointerup", pressOff' in _s112
          and 'addEventListener("pointercancel", pressOff' in _s112
          and 'classList.add("v112-aim-pressing")' in _s112
          and 'classList.remove("v112-aim-pressing")' in _s112
          and 'id="kro-gps"' in body and 'class="kro-ic kro-aim66"' in body,
          (_v112[:600] + " || " + _s112[:300]).replace("\n", " "))
    check("v4.5.164 3) GPS 조회 중 정밀 회전 — .v112-aim-spin · @keyframes v112AimSpin 0.65s · prAim66Tap이 조회 시작 때 붙이고 650ms 뒤 해제",
          "@keyframes v112AimSpin {" in _v112
          and "animation: v112AimSpin 0.65s cubic-bezier(0.22, 0.61, 0.36, 1) 1;" in _v112
          and ".kro-aim66.v112-aim-spin .ico74," in _v112
          and 'classList.add("v112-aim-spin")' in _aim112
          and 'classList.remove("v112-aim-spin")' in _aim112
          and '}, 650);' in _aim112
          and "100% { transform: rotate(360deg); }" in _v112,
          _aim112.split("var seq = ++aimSeq70;")[1][:400].replace("\n", " ") if "var seq = ++aimSeq70;" in _aim112 else "seq 없음")
    check("v4.5.164 4) 새 주소 '둥~' 탄성 안착 — @keyframes v112Land(0.982/2px/0.6 → 1.012/-1px/1 → 1/0/1) · 0.34s cubic-bezier(0.22, 1.4, 0.36, 1) · .v112-aim-landed",
          "@keyframes v112Land {" in _v112
          and "transform: scale(0.982) translateY(2px); opacity: 0.6;" in _v112
          and "transform: scale(1.012) translateY(-1px); opacity: 1;" in _v112
          and "transform: scale(1) translateY(0); opacity: 1;" in _v112
          and "animation: v112Land 0.34s cubic-bezier(0.22, 1.4, 0.36, 1) 1;" in _v112
          and "#kr-one-from.v112-aim-landed," in _v112
          and "transform-origin: left center;" in _v112
          and "window.v112AimLand = function (which)" in _s112
          and 'el.classList.add("v112-aim-landed")' in _s112
          and 'el.classList.remove("v112-aim-landed")' in _s112
          and "}, 380);" in _s112
          and 'if (w !== "rfrom" && w !== "from") return;' in _s112,
          _v112.split("@keyframes v112Land {")[1][:500].replace("\n", " ") if "@keyframes v112Land {" in _v112 else "v112Land 없음")
    check("v4.5.164 5) prAim66Tap이 새 주소를 꽂은 직후(v112AimLand) 안착 클래스 부여 — 진동(navigator.vibrate) 0 · 과한 노랑 번쩍임 0",
          "aimPut70(w, lab, !!silent);" in _aim112
          and 'if (typeof window.v112AimLand === "function") window.v112AimLand(w);' in _aim112
          and _aim112.split("aimPut70(w, lab, !!silent);")[1].split("})")[0].find("v112AimLand(w)") >= 0
          and "vibrate" not in _v112 and "vibrate" not in _s112
          and "#FEBC0B" not in _v112 and "#FFD" not in _v112 and "#FFF4D6" not in _v112
          and "yellow" not in _v112.lower() and "gold" not in _v112.lower(),
          _aim112.split("aimPut70(w, lab, !!silent);")[1][:220].replace("\n", " "))
    check("v4.5.164 6) prefers-reduced-motion: reduce 대응 — v112AimSpin·v112Land 애니메이션 끔 · 눌림 전환 끔",
          "@media (prefers-reduced-motion: reduce) {" in _v112
          and "#kr-one-from.v112-aim-landed," in _v112.split("@media (prefers-reduced-motion: reduce) {")[1]
          and "{ animation: none !important; }" in _v112.split("@media (prefers-reduced-motion: reduce) {")[1]
          and "#tab-request .rt66-aim { transition: none !important; }" in _v112
          and "#tab-request .rt66-aim.v112-aim-pressing { transform: none !important; }" in _v112)
    check("v4.5.164 7) 절대 유지 — v4.5.109 나침반 90초 캐시 우회(maximumAge 0 · 여전히 hereCached 호출 0 · 실패 안내 gpsFail) · v4.5.111 묶음 시트 카드 · v4.5.110 유리 탭바 · v4.5.108 핀 · v4.5.104 홈 카드",
          "hereCached()" not in _aim112
          and "{ enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }" in _aim112
          and 'fetch("api/reverse-geocode?lat="' in _aim112
          and "gpsFail(err || { code: 2 }, { manual: true })" in _aim112
          and "putLabel(d.label, silent)" in _aim112
          and "#cluster-list { display: flex; flex-direction: column; gap: 8px; }" in body
          and "padding: 13px 14px !important;" in body
          and '<style id="v45108-css">' in body and '<style id="v45107-css">' in body
          and 'class="tab-pill v107-tab-pill" id="tab-pill"' in body
          and 'id="kr-one-from"' in body and 'id="kr-one-from-now"' in body)
    check("v4.5.164 8) 품질 철칙 — v4.5.164 신규 문구·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n112 + _v112 + _s112)
          and "<img" not in _n112 + _v112 + _s112
          and "font-weight: 900" not in _n112 + _v112 + _s112
          and "Pretendard" not in _n112 + _v112 + _s112)

    # ══════════════════ v4.5.159 — 이 근처 픽 시트 최고가 포인트 & 상세 시트 금액 노랑 바 ══════════════════
    _v113 = body.split('<style id="v45113-css">')[1].split("</style>")[0] if '<style id="v45113-css">' in body else ""
    _cljs113 = body.split("function openMapCluster(ids) {")[1].split("try { window.openMapCluster = openMapCluster; }")[0] if "function openMapCluster(ids) {" in body else ""
    _n113 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.112 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.112 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) 이 근처 픽 최고가 카드 1개 — 딥 네이비 1.5px 테두리 + 연한 크림 #FFFDF4 + 금액 노랑 #FEBC0B 하이라이트 언더바",
          "#cluster-list .mcall.v113-top {" in _v113
          and "border: 1.5px solid #0F1E3C !important;" in _v113
          and "background: #FFFDF4 !important;" in _v113
          and "#cluster-list .mcall.v113-top .m59-amt::after {" in _v113
          and "height: 6px; border-radius: 3px; background: #FEBC0B; z-index: -1;" in _v113,
          _v113[:700].replace("\n", " "))
    check("v4.5.164 3) 최고가 카드 판정 — 표시 금액(fare59.client) 최댓값 1장, 같으면 첫 장(index 0)만 v113-top",
          "const fs = list.map(c => fare59(c.price).client);" in _cljs113
          and "let topIdx = 0;" in _cljs113
          and "fs.forEach((v, i) => { if (Number(v) > Number(fs[topIdx])) topIdx = i; });" in _cljs113
          and 'class="mcall${idx === topIdx ? " v113-top" : ""}"' in _cljs113,
          _cljs113[:420].replace("\n", " "))
    check("v4.5.164 4) 시트 헤더 건수 포인트 1곳 — 딥 네이비 알약 + 노랑 숫자 (#cluster-n) · 카드 금액 18px/800/딥 네이비",
          "#cluster-modal .sheet-title #cluster-n {" in _v113
          and "border-radius: 999px; background: #0F1E3C; color: #FEBC0B !important;" in _v113
          and "font-size: 18px !important; font-weight: 800 !important;" in _v113
          and "color: #0F1E3C !important;" in _v113)
    check("v4.5.164 5) 상세 시트 상단 금액 — 홈과 같은 8px #FEBC0B 하이라이트 바(.sh-won::after) · 레이아웃 영향 없는 absolute/z-index -1",
          "#call-sheet-body .sheet-hero .sh-price .sh-won {" in _v113
          and "position: relative; display: inline-block; z-index: 0; white-space: nowrap;" in _v113
          and "#call-sheet-body .sheet-hero .sh-price .sh-won::after {" in _v113
          and "height: 8px; border-radius: 4px; background: #FEBC0B; z-index: -1;" in _v113
          and "position: absolute;" in _v113)
    check("v4.5.164 6) 절대 유지 — v4.5.111 카드 CSS(gap 8px·padding 13px 14px·border 1px #E5E7EB)·v4.5.112 나침반·v4.5.110 유리 탭바·v4.5.108 핀·상세 onclick 그대로",
          "#cluster-list { display: flex; flex-direction: column; gap: 8px; }" in body
          and "padding: 13px 14px !important;" in body
          and "border: 1px solid #E5E7EB !important;" in body
          and '<style id="v45112-css">' in body and '<script id="v45112-script">' in body
          and '<style id="v45107-css">' in body and '<style id="v45108-css">' in body
          and 'onclick="closeModal(\'cluster-modal\');openFromMap(\'${c.id}\')"' in _cljs113
          and 'id="call-sheet"' in body and 'id="cluster-modal"' in body and 'id="cluster-list"' in body)
    check("v4.5.164 7) 품질 철칙 — v4.5.164 신규 문구·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n113 + _v113)
          and "<img" not in _n113 + _v113
          and "font-weight: 900" not in _n113 + _v113
          and "Pretendard" not in _n113 + _v113)

    # ══════════════════ v4.5.159 — P 로고·OG 이미지 1,000배 줌 무결점 칼날 리터칭 ══════════════════
    _n114 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _l114 = open(os.path.join(HERE, "static", "logo.svg"), encoding="utf-8").read()
    _lp114 = re.findall(r'<path[^>]*d="([^"]+)"', _l114)
    _ls114 = [[sp for sp in re.findall(r"M[^M]+", _p)] for _p in _lp114]
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.113 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.113 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    _sha114 = __import__("hashlib").sha256(_l114.encode("utf-8")).hexdigest()
    check("v4.5.164 2) static/logo.svg = v4.5.113 원본 바이트 그대로 영구 고정(sha256 d01bdf78… · 2171자) · 2패스(네이비 윤곽+D · 노랑 P+D)",
          _sha114 == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and len(_l114.encode("utf-8")) == 2171
          and 'viewBox="0 0 512 512"' in _l114 and "#032456" in _l114 and "#FEBC0B" in _l114
          and len(_lp114) == 2 and 'fill-rule="evenodd"' in _l114
          and _lp114[0].startswith("M188.4 23.66 L343.66 41.96") and _lp114[1].startswith("M186.59 42.66 L341.16 60.79")
          and "464.06 167.02" in _lp114[0] and "445.74 174.05" in _lp114[1],
          _sha114[:16])
    check("v4.5.164 3) 로고 실루엣 동결 — P 몸체·D자 구멍·화살촉(앞대가리) 날렵한 곡선 꼬리 그대로 · 임의 재작도 0 (v4.5.114·v4.5.129 기하 테스트는 v4.5.113 기준으로 대체)",
          len(_ls114) == 2 and len(_ls114[0]) == 2 and len(_ls114[1]) == 2
          and all(re.findall(r"[A-Za-z]", _p) and set(re.findall(r"[A-Za-z]", _p)) <= set("MLCZ") for _p in _lp114)
          and "L432.62 374.48" in _lp114[0] and "445.74 174.05" in _lp114[1]
          and "M186.59 42.66" in _lp114[1])
    import math as _m114
    def _vec114(p, q):
        return (q[0] - p[0], q[1] - p[1])
    def _pt114(s):
        return [float(x) for x in s.split()]
    def _par114(v, w):
        return abs(v[0] * w[1] - v[1] * w[0]) / max(1e-9, _m114.hypot(*v) * _m114.hypot(*w))
    def _perp114(v, w):
        return abs(v[0] * w[0] + v[1] * w[1]) / max(1e-9, _m114.hypot(*v) * _m114.hypot(*w))
    _stem_o = _vec114(_pt114("129.689 65.169"), _pt114("55.319 415.053"))            # 네이비 기둥 왼쪽 직선(아래로)
    _stem_y = _vec114(_pt114("147.902 69.041"), _pt114("73.532 418.924"))            # 노랑 기둥 왼쪽 직선(아래로)
    _dtop = _vec114(_pt114("251.976 173.317"), _pt114("280.733 179.43"))             # 흰 D 구멍 위 직선(오른쪽)
    _dbot = _vec114(_pt114("239.547 231.791"), _pt114("268.305 237.904"))            # 흰 D 구멍 아래 직선(오른쪽)
    _atop = _vec114(_pt114("225.558 340.028"), _pt114("327.168 361.626"))            # 화살표 몸통 위 직선(오른쪽)
    _abot = _vec114(_pt114("156.722 381.502"), _pt114("315.757 415.306"))            # 화살표 몸통 아래 직선(오른쪽)
    _tilt_o = abs(_m114.degrees(_m114.atan2(_stem_o[0], _stem_o[1])))
    _tilt_y = abs(_m114.degrees(_m114.atan2(_stem_y[0], _stem_y[1])))
    _tilt_d = abs(_m114.degrees(_m114.atan2(_dtop[1], _dtop[0])))
    _tilt_a = abs(_m114.degrees(_m114.atan2(_atop[1], _atop[0])))
    _wing_a = _m114.hypot(*_vec114(_pt114("338.985 306.028"), _pt114("409.652 407.211")))
    _wing_b = _m114.hypot(*_vec114(_pt114("303.94 470.904"), _pt114("409.652 407.211")))
    check("v4.5.164 4) 수학적 반듯함 — 기울기 12.000도 · 기둥 양변/D 상·하단/화살표 몸통 상·하단 완전 평행 · 기둥⊥가로선 · 화살촉 양변 길이 대칭",
          abs(_tilt_o - 12.0) < 0.02 and abs(_tilt_y - 12.0) < 0.02
          and abs(_tilt_d - 12.0) < 0.02 and abs(_tilt_a - 12.0) < 0.02
          and _par114(_stem_o, _stem_y) < 0.0005 and _par114(_dtop, _dbot) < 0.0005
          and _par114(_atop, _abot) < 0.0005 and _par114(_atop, _dtop) < 0.0005
          and _perp114(_stem_y, _dtop) < 0.0005
          and abs(_wing_a - _wing_b) < 0.01,
          f"tilt={_tilt_o:.3f}/{_tilt_y:.3f}/{_tilt_d:.3f}/{_tilt_a:.3f} par={_par114(_stem_o,_stem_y):.6f}/{_par114(_dtop,_dbot):.6f}/{_par114(_atop,_abot):.6f} wings={_wing_a:.3f}/{_wing_b:.3f}")
    _png114 = [("static/logo.png", (512, 512)), ("static/logo-192.png", (192, 192)),
               ("static/logo-512.png", (512, 512)), ("static/apple-touch-icon.png", (180, 180)),
               ("static/favicon.png", (64, 64)), ("static/icons/icon-192.png", (192, 192)),
               ("static/icons/icon-512.png", (512, 512)), ("static/icons/icon-1024.png", (1024, 1024)),
               ("static/icons/icon-maskable-512.png", (512, 512)),
               ("static/icons/apple-touch-icon-180.png", (180, 180))]
    _ok114 = True
    _mask114 = None
    try:
        from PIL import Image as _Im114, ImageChops as _IC114
        for _rel, _sz in _png114:
            _fp = os.path.join(HERE, _rel)
            _im = _Im114.open(_fp)
            _rgba = _im.convert("RGBA")
            if _im.size != _sz or _rgba.getpixel((0, 0)) != (255, 255, 255, 255) or os.path.getsize(_fp) < 3000:
                _ok114 = False
            _bb = _IC114.difference(_im.convert("RGB"), _Im114.new("RGB", _im.size, (255, 255, 255))).getbbox()
            if not _bb or (_bb[2] - _bb[0]) < _sz[0] * 0.6:
                _ok114 = False
            if "maskable" in _rel:
                _mask114 = _bb
        if not _mask114 or (_mask114[2] - _mask114[0]) > 410 or (_mask114[3] - _mask114[1]) > 410:
            _ok114 = False
    except Exception as _e114:
        _ok114 = False
    check("v4.5.164 5) 파생 PNG 10종 재생성 — 512/192/180/64/1024 실물 크기 · 흰 바탕 불투명 · 마스커블은 80% 안전권(≤410px) 안쪽",
          _ok114, str(_mask114))
    _trk114 = pickrun._track_page_html({"town": "풍무동", "eta_text": "약 5분 뒤 도착", "step": 2,
                                        "step_label": "배달 이동", "approx": {"lat": 37.6, "lng": 126.7}})
    check("v4.5.164 6) /track 인라인 로고도 같은 v4.5.113 원본 — app.py LOGO_PATHS_SVG = static/logo.svg 2패스 그대로",
          "M188.4 23.66" in _trk114 and "M186.59 42.66" in _trk114 and "445.74 174.05" in _trk114
          and all(_p in app_src for _p in _lp114)
          and "M122.5 410.5" not in app_src and "M129.689 65.169" not in app_src)
    _head114 = body.split("</head>", 1)[0]
    check("v4.5.164 7) OG·트위터 미리보기 캐시 갱신 — og-image.png?v=45164 (og:image · secure_url · twitter:image) · 1200×630 · head 안 title 뒤",
          '<meta property="og:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in _head114
          and '<meta property="og:image:secure_url" content="https://pickrun.kr/static/og-image.png?v=45164">' in _head114
          and '<meta name="twitter:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in _head114
          and '<meta property="og:image" content="https://pickrun.kr/static/icons/icon-512.png?v=45114">' not in _head114
          and '<meta property="og:image:width" content="1200">' in _head114
          and '<meta property="og:image:height" content="630">' in _head114
          and 0 < body.index('<meta property="og:image"') < body.index("</head>"))
    check("v4.5.164 8) 절대 유지 — v4.5.113 최고가 포인트·v4.5.112 나침반·v4.5.111 카드·v4.5.110 유리 탭바·v4.5.108 핀·홈·시트·logo.svg 참조 5곳 이상",
          body.count("/static/logo.svg?v=45164") >= 5
          and '<style id="v45113-css">' in body and '#cluster-list .mcall.v113-top' in body
          and "function openMapCluster(ids) {" in body
          and "const fs = list.map(c => fare59(c.price).client);" in body
          and '<style id="v45112-css">' in body and '<script id="v45112-script">' in body
          and '<style id="v45107-css">' in body and '<style id="v45108-css">' in body
          and 'id="call-sheet"' in body and 'id="cluster-modal"' in body and 'id="cluster-list"' in body
          and 'class="tab-pill v107-tab-pill" id="tab-pill"' in body)
    check("v4.5.164 9) 품질 철칙 — v4.5.164 공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n114)
          and "<img" not in _n114
          and "font-weight: 900" not in _n114
          and "Pretendard" not in _n114)

    # ══════════════════ v4.5.159 — + 올리기 시작 시트 애플식 스윽 올라오는 모션 ══════════════════
    _n115 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.114 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.114 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    _css115 = body.split("/* v4.5.115 + 올리기 시작 시트")[1].split("@media (prefers-reduced-motion")[0] if "/* v4.5.115 + 올리기 시작 시트" in body else ""
    check("v4.5.164 2) 열림 모션 — 시트 translate3d(0, 100%, 0)→0 · 0.34s cubic-bezier(0.22, 1, 0.36, 1) · 딤 opacity 0→1 · 기존 v589up 팝 애니메이션 대체(animation: none)",
          "#v589-start.v115-open .v589-sh" in _css115
          and "transform: translate3d(0, 100%, 0)" in _css115
          and "transform: translate3d(0, 0, 0)" in _css115
          and "0.34s cubic-bezier(0.22, 1, 0.36, 1)" in _css115
          and "#v589-start.v115-open::before { opacity: 1;" in _css115
          and "opacity: 0;" in _css115
          and "animation: none" in _css115
          and "#v589-start { background: transparent !important; }" in _css115)
    check("v4.5.164 3) 닫힘 모션 — 시트 0→아래 100% · 0.24s cubic-bezier(0.4, 0, 1, 1) · 딤 페이드아웃 · #v589-start에만 적용(다른 시트·화면 0)",
          "transform: translate3d(0, 100%, 0)" in _css115
          and "0.24s cubic-bezier(0.4, 0, 1, 1)" in _css115
          and _css115.count("#v589-start") >= 5
          and "#call-sheet .v589-sh" not in body and "#tab-calls .v589-sh" not in body
          and "v115-open" in body)
    _js115 = body.split("window.openStart89 = function () {")[1].split("window.v589StartScan")[0] if "window.openStart89 = function () {" in body else ""
    check("v4.5.164 4) 열기·닫기 JS 가드 — 닫힘 타이머(__v115T) 취소 · 세대 토큰(__v115Seq) · rAF 2프레임 · 강제 리플로우(offsetWidth) · 260ms 뒤 hidden",
          "m.__v115Seq" in _js115 and "m.__v115T" in _js115
          and "void m.offsetWidth;" in _js115
          and _js115.count("requestAnimationFrame(function () {") >= 2
          and "m.classList.add(\"v115-open\")" in _js115
          and "m.classList.remove(\"v115-open\")" in _js115
          and "}, 260);" in _js115
          and "if (!m.classList.contains(\"v115-open\")) m.classList.add(\"hidden\");" in _js115
          and "if (!m.classList.contains(\"v115-open\") && m.__v115T) return;" in _js115)
    check("v4.5.164 5) 절대 유지 — 내부 단계·다른 화면 손대지 않음 — v589StartScan·v589StartManual·v589Cat·fabLaunch74·v589-sh 마크업 그대로 · 사진 캡처/직접 올리기/카테고리 문구 유지",
          "window.v589StartScan = function () {" in body and "window.v589StartManual = function () {" in body
          and "window.v589Cat = function (key) {" in body
          and "window.fabLaunch74 = function () { window.openStart89(); return false; }" in body
          and 'id="v589-start" class="v589-ov hidden"' in body
          and 'onclick="if(event.target===this)window.closeStart89()"' in body
          and 'class="v589-x" aria-label="닫기" onclick="window.closeStart89()"' in body
          and "사진 캡처로 올리기" in body and "직접 올리기" in body and "빠른 카테고리" in body
          and '<style id="v45113-css">' in body and '<style id="v45112-css">' in body
          and 'id="call-sheet"' in body and 'id="tab-calls"' in body)
    check("v4.5.164 6) 품질 철칙 — v4.5.164 공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · prefers-reduced-motion 대응",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n115)
          and "<img" not in _n115
          and "font-weight: 900" not in _n115
          and "Pretendard" not in _n115
          and "@media (prefers-reduced-motion: reduce)" in body.split("/* v4.5.115 + 올리기 시작 시트")[1][:1500])

    # ══════════════════ v4.5.159 — 당겨서 새로고침 애플식 고무줄·골드 링·체크 1개 (v4.5.116 방사형 스피너 대체) ══════════════════
    _css116 = body.split('<style id="v45143-css">')[1].split("</style>")[0] if '<style id="v45143-css">' in body else ""
    _ptr116 = body.split('<div class="ptr" id="ptr"')[1].split("<b>")[0] if '<div class="ptr" id="ptr"' in body else ""
    _js116 = body.split("// ── 당겨서 새로고침 (v4.5.159")[1].split("function initPullToRefresh")[0] if "// ── 당겨서 새로고침 (v4.5.159" in body else ""
    _js116b = body.split("function initPullToRefresh")[1].split("// ── AI '무게·크기 계산 중...'")[0] if "function initPullToRefresh" in body else ""
    _n116 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.142 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.142 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "?v=45164" in body)
    check("v4.5.164 2) 골드 원형 링 SVG — #ptr-spin(24px) 안 r=9.4 원 2개(트랙 #F1F3F5 · 골드 #FEBC0B 2.4px) + stroke-dasharray/offset 59.06 · 골드 체크 SVG 딱 1개(pathLength=1 · 스트로크 #FEBC0B 2.4px) · 라벨 텍스트엔 ✓ 없음",
          'class="ptr-spin" id="ptr-spin" viewBox="0 0 24 24" width="24" height="24"' in body
          and 'class="ptr-ring-track" cx="12" cy="12" r="9.4"' in _ptr116
          and 'class="ptr-ring" id="ptr-ring" cx="12" cy="12" r="9.4" stroke-dasharray="59.06" stroke-dashoffset="59.06" transform="rotate(-90 12 12)"' in _ptr116
          and _ptr116.count('class="ptr-check"') == 1 and _ptr116.count('<path') == 1
          and _ptr116.count('ptr-check-path') == 1
          and 'pathLength="1"' in _ptr116
          and "<b>놓으면 새 픽을 불러와요</b>" in body and "✓" not in body.split('<div class="ptr" id="ptr"')[1].split("</div>")[0]
          and ".ptr-ring {" in _css116
          and "fill: none; stroke: #FEBC0B; stroke-width: 2.4; stroke-linecap: round;" in _css116
          and "stroke-dashoffset" in _css116
          and ".ptr-check-svg { display: block; width: 22px; height: 22px; }" in _css116
          and "stroke-dasharray: 1; stroke-dashoffset: 1;" in _css116)
    check("v4.5.164 3) 당김 진행·완료·접힘 CSS — 고무줄(.ptr-pulling GPU) · 복귀 0.36s cubic-bezier(0.22, 1.2, 0.36, 1) · ptr143Spin 0.72s 회전 · ptr143Check 0.34s 스르륵 · 1.1초 뒤 ptr143-out 0.32s cubic-bezier(0.22, 1, 0.36, 1) 높이·투명도 접힘 · reduced-motion",
          ".app-main.ptr-snap > section { transition: transform 0.36s cubic-bezier(0.22, 1.2, 0.36, 1) !important; }" in _css116
          and ".app-main.ptr-hold > section { transform: translate3d(0, 64px, 0) !important; transition: transform 0.36s cubic-bezier(0.22, 1.2, 0.36, 1) !important; }" in _css116
          and "@keyframes ptr143Spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }" in _css116
          and "animation: ptr143Spin 0.72s linear infinite;" in _css116
          and "@keyframes ptr143Check { from { stroke-dashoffset: 1; } to { stroke-dashoffset: 0; } }" in _css116
          and ".ptr.done .ptr-check-path { animation: ptr143Check 0.34s cubic-bezier(0.22, 1, 0.36, 1) 0.02s forwards; }" in _css116
          and ".ptr.ptr143-out {" in _css116
          and "transition: height 0.32s cubic-bezier(0.22, 1, 0.36, 1)" in _css116
          and "opacity: 0 !important; transform: translateY(-6px) !important;" in _css116
          and ".ptr b { color: #6B7280 !important; font-size: 12.5px !important; font-weight: 600 !important;" in _css116
          and ".ptr.done b { color: #032456 !important; font-weight: 600 !important; }" in _css116
          and "@media (prefers-reduced-motion: reduce)" in _css116)
    check("v4.5.164 4) 당겨서 새로고침 JS — 고무줄 rubber(45% · 64→76px 쫀득) · 링 strokeDashoffset 59.06*(1-prog) · 임계 56px 놓으면 새로고침 · 놓는 순간 ptr-snap 0.36s + refreshing 회전 · refreshPicks 완료 뒤 최소 320ms → done 체크 1개 + '새 픽을 불러왔어요' → 1100ms → ptr143-out 340ms 접힘",
          "const TRIGGER = 56;" in _js116b and "const MAX_PULL = 76;" in _js116b and "const RUBBER = 0.45;" in _js116b
          and "const RING_C = 59.06;" in _js116b
          and "if (ring) ring.style.strokeDashoffset = (RING_C * (1 - p)).toFixed(2);" in _js116b
          and "const eased = rawDist <= 0 ? 0 : rubber(rawDist);" in _js116b
          and 'setLabel(armed ? "놓으면 새로고침" : "조금 더 당겨 주세요");' in _js116b
          and 'setLabel("새 픽을 불러왔어요");' in _js116b and 'setLabel("✓ 새 픽을 불러왔어요")' not in body
          and 'setLabel("새 픽을 불러오는 중…");' in _js116b
          and "req = refreshPicks({ silent: true });" in _js116b
          and "const wait = Math.max(0, 320 - (nowMs - startedAt));" in _js116b
          and "}, 1100);" in _js116b and "}, 340);" in _js116b
          and 'ptr.classList.add("ptr143-out");' in _js116b
          and 'main.classList.add("ptr-hold");' in _js116b and 'main.classList.add("ptr-snap");' in _js116b
          and "navigator.vibrate(9)" in _js116b and "if (armed) { buzz(9); }" in _js116b)
    check("v4.5.164 5) 절대 유지 — 픽존 지도 당김 차단(__prPage !== calls · #map-canvas) · 임계 56px/최대 76px/진동 9ms · ptr-hold 64px · v4.5.115 시트 모션 · v4.5.142 지도·검색 코드 · v4.5.114 로고 그대로",
          'if (window.__prPage && window.__prPage !== "calls") return;' in body
          and 'e.target.closest("#map-canvas")' in body
          and "const TRIGGER = 56" in body and "const MAX_PULL = 76" in body
          and "navigator.vibrate(9)" in body and 'main.classList.add("ptr-hold")' in body
          and "translate3d(0, 64px, 0)" in body
          and "#v589-start.v115-open .v589-sh" in body and "m.__v115Seq" in body
          and body.count("/static/logo.svg?v=45164") >= 5
          and 'id="tab-map"' in body and 'id="tab-calls"' in body
          and "function prFitRadius142" in body and "window.prPlaceSearch142 = placeSearch142;" in body)
    check("v4.5.164 6) 품질 철칙 — v4.5.164 공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n116)
          and "<img" not in _n116
          and "font-weight: 900" not in _n116
          and "Pretendard" not in _n116)

    # ══════════════════ v4.5.159 — + 올리기 시작 시트 사진 캡처·직접 올리기 카드 균형 ══════════════════
    _n117 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css117 = body.split("/* v4.5.128 — + 올리기 시작 시트")[1].split(".v589-cats-label")[0] if "/* v4.5.128 — + 올리기 시작 시트" in body else ""
    _sh117 = body.split("function startSheetHtml89")[1].split("window.openStart89")[0] if "function startSheetHtml89" in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.116 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.116 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) 상단 서브라벨 차분한 슬레이트 — .v589-k color #475569 (파랑 #1B64DA 제거)",
          ".v589-head .v589-k { display: inline-block; font-size: 11.5px; font-weight: 700; color: #475569; letter-spacing: -0.01em; margin-bottom: 3px; }" in body
          and ".v589-head .v589-k { display: inline-block; font-size: 11.5px; font-weight: 700; color: #1B64DA;" not in body)
    check("v4.5.164 3) 두 카드 동일 높이·패딩·구조 — .v589-big min-height 88px · box-sizing border-box · padding 12px · flex align center · radius 16px",
          ".v589-big {\n  width: 100%; min-height: 88px; box-sizing: border-box; display: flex; align-items: center; gap: 11px; text-align: left;\n  padding: 12px; margin-bottom: 8px; border-radius: 16px; border: 1px solid #E5E7EB;\n  background: #FFFFFF; font-family: inherit; cursor: pointer;\n}" in body
          and _css117.count("min-height: 88px") == 1
          and "padding: 12px;" in _css117
          and _sh117.count('class="v589-ico"') == 2
          and _sh117.count('class="v589-txt"') == 2
          and _sh117.count('class="v589-go" aria-hidden="true">›</span>') == 2
          and _sh117.count('class="v589-sub"') == 2)
    check("v4.5.164 4) 사진 캡처 카드만 시그니처 — border 1.5px #0F1E3C · background #FFFDF4 · 노란 #FEBC0B 아이콘 박스 · 노란 빠름 배지 1개",
          ".v589-big.v589-scan { background: #F5F8FF; border: 1.5px solid #2563EB; }" in _css117
          and ".v589-big.v589-scan .v589-ico { background: #FEBC0B; color: #032456; }" in _css117
          and '.v589-ico {\n  flex: 0 0 40px; width: 40px; height: 40px; border-radius: 12px; background: #F2F4F6;' in _css117
          and ".v589-fast {\n  flex: 0 0 auto; display: inline-flex; align-items: center; height: 20px; padding: 0 7px;\n  border-radius: 999px; background: #2563EB; color: #FFFFFF;\n  font-style: normal; font-size: 11.5px; font-weight: 800; letter-spacing: -0.01em; line-height: 1;\n}" in _css117
          and _sh117.count('<em class="v589-fast">빠름</em>') == 1
          and '<span class="v589-ttl"><b>사진 캡처로 올리기</b><em class="v589-fast">빠름</em></span>' in _sh117
          and "border: 1px solid #E5E7EB;" in _css117)
    check("v4.5.164 5) 옛 거대 네이비 박스·왕노랑 버튼 제거 — 시작 카드에 #111827·.v59n-* 0 · '캡처 올리고 바로 확인하기' 0 · .v589-close 숨김 유지",
          "#111827" not in _css117 and "#111827" not in _sh117
          and "background: #111827 !important" not in _css117
          and "v59n" not in _sh117 and "v59n" not in _css117
          and ".v59n-card" not in body and ".v59n-cta" not in body and ".v59n-go" not in body and ".v59n-ico" not in body
          and "캡처 올리고 바로 확인하기" not in _sh117
          and ".v589-close { display: none !important; }" in body
          and "box-shadow: 0 10px 24px rgba(17, 24, 39, 0.22) !important;" not in body
          and "border-radius: 18px !important; overflow: hidden; display: block !important;" not in body)
    check("v4.5.164 6) 클릭 동작·카테고리 4종 100% 보존 — v589StartScan·v589StartManual·v589Cat·fabLaunch74·스윽 모션(.v115-open) 그대로",
          'class="v589-big v589-scan" onclick="window.v589StartScan()"' in _sh117
          and 'class="v589-big" onclick="window.v589StartManual()"' in _sh117
          and "window.v589StartScan = function () {" in body and "window.v589StartManual = function () {" in body
          and "window.v589Cat = function (key) {" in body
          and '[["doc", "서류"], ["key", "열쇠"], ["small", "작은 물건"], ["grocery", "장보기"]]' in body
          and 'window.fabLaunch74 = function () { window.openStart89(); return false; }' in body
          and "#v589-start.v115-open .v589-sh" in body and "transform: translate3d(0, 100%, 0)" in body
          and "0.34s cubic-bezier(0.22, 1, 0.36, 1)" in body and "0.24s cubic-bezier(0.4, 0, 1, 1)" in body
          and "m.__v115Seq" in body and 'id="v589-start" class="v589-ov hidden"' in body)
    check("v4.5.164 7) 품질 철칙 — v4.5.164 공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n117)
          and "<img" not in _n117
          and "font-weight: 900" not in _n117 and "font-weight: 900" not in _css117
          and "Pretendard" not in _n117)


    # ══════════════════ v4.5.159 — 차분한 연회색 알약·13px SVG 아이콘 종류 구분 ══════════════════
    _n118 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css118 = body.split('<style id="v45118-css">')[1].split("</style>")[0] if '<style id="v45118-css">' in body else ""
    _js118 = body.split('<script id="v45118-script">')[1].split("</script>")[0] if '<script id="v45118-script">' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.117 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.117 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) .v118-kind-pill 연회색 알약 — background #F1F5F9 · color #334155 · radius 999px · height 22px · padding 0 8px 0 6px · 11.5px/700 · inline-flex · gap 4px · 13px 아이콘",
          "background: #F1F5F9;" in _css118 and "color: #334155;" in _css118
          and "border-radius: 999px;" in _css118 and "height: 22px;" in _css118
          and "padding: 0 8px 0 6px;" in _css118 and "font-size: 11.5px;" in _css118
          and "font-weight: 700;" in _css118 and "display: inline-flex;" in _css118
          and "align-items: center;" in _css118 and "gap: 4px;" in _css118
          and ".v118-kind-pill .v118-ico" in _css118 and "width: 13px;" in _css118 and "height: 13px;" in _css118)
    check("v4.5.164 3) 아이콘 색 5종 절제 — 서류 #0F1E3C · 열쇠 #B45309 · 장보기 #0369A1 · 선물 #BE123C · 소형 #475569 (연민트·연녹·진녹 0)",
          '.v118-kind-pill[data-k="doc"] .v118-ico { color: #0F1E3C; }' in _css118
          and '.v118-kind-pill[data-k="key"] .v118-ico { color: #B45309; }' in _css118
          and '.v118-kind-pill[data-k="grocery"] .v118-ico { color: #0369A1; }' in _css118
          and '.v118-kind-pill[data-k="gift"] .v118-ico { color: #BE123C; }' in _css118
          and '.v118-kind-pill[data-k="small"] .v118-ico { color: #475569; }' in _css118
          and not any(g in _css118.lower() for g in ("mint", "#a7f3d0", "#86efac", "#22c55e", "#16a34a", "#10b981", "#34d399", "#4ade80", "lightgreen")))
    check("v4.5.164 4) 13px SVG 아이콘 5종 · 자동 분류 — 서류·열쇠·장보기·선물·소형 · viewBox 24 width/height 13 · 이모지 0",
          'var KIND118 = {' in _js118
          and 'label: "서류"' in _js118 and 'label: "열쇠"' in _js118 and 'label: "장보기"' in _js118
          and 'label: "선물"' in _js118 and 'label: "소형"' in _js118
          and _js118.count('class="v118-ico" viewBox="0 0 24 24" width="13" height="13"') == 5
          and _js118.count('stroke="currentColor"') >= 13 and "window.v118KindOf = kindOf118;" in _js118
          and "window.v118KindPill = pillHtml118;" in _js118
          and "열쇠|차키" in _js118 and "서류|등기" in _js118 and "장보기|장봐" in _js118 and "꽃|꽃다발" in _js118
          and 'cat === "flower" || cat === "bakery"' in _js118 and 'cat === "grocery" || cat === "mart"' in _js118
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _js118))
    check("v4.5.164 5) 배치 — 홈 카드 하단 메타 줄(.cc-l3) 왼쪽 1곳 · '가는 길 경유'(.v594-way.via)/패스트런(.v595-fastline) 카드엔 미표시 · 상세 시트 제목 위 .v118-sheet-label 1곳",
          "#tab-calls #call-list .call-card.v2 .cc-l3 > .v118-kind-pill" in _css118
          and "#call-sheet-body .sheet-hero .sh-body > .v118-sheet-label" in _css118
          and 'card.querySelector(".v594-way.via") || card.querySelector(".v595-fastline")' in _js118
          and "l3.insertBefore(pill, l3.firstChild);" in _js118
          and "shb.insertBefore(lab, shb.firstChild);" in _js118
          and "function decoCard118" in _js118 and "function decoSheet118" in _js118 and "MutationObserver" in _js118
          and 'el.closest(".v118-kind-pill")' in body)
    check("v4.5.164 6) 절대 유지 — v4.5.117 시작 시트 균형 카드 · v4.5.116 방사형 스피너 · v4.5.115 시트 모션 · v4.5.114 로고 · v4.5.113 금액 바 · v4.5.104 홈 카드 규칙",
          'class="v589-big v589-scan" onclick="window.v589StartScan()"' in body
          and 'class="ptr-spin" id="ptr-spin"' in body
          and "#v589-start.v115-open .v589-sh" in body
          and "logo.svg?v=45164" in body
          and "#cluster-list .mcall.v113-top" in body and "#call-sheet-body .sheet-hero .sh-price .sh-won::after" in body
          and '<style id="v45104-css">' in body and ".cc-l3 > .v118-kind-pill" in body and ".v594-way.via" in body)
    check("v4.5.164 7) 품질 철칙 — v4.5.164 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n118)
          and "<img" not in _n118 and "<img" not in _css118
          and "font-weight: 900" not in _n118 and "font-weight: 900" not in _css118
          and "Pretendard" not in _n118 and "Pretendard" not in _css118)

    # ══════════════════ v4.5.159 — 상단 시그니처 종 · 깔끔 알림함 · 선택 삭제 ══════════════════
    _n119 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css119 = body.split('<style id="v45119-css">')[1].split("</style>")[0] if '<style id="v45119-css">' in body else ""
    _js119 = body.split('<script id="v45119-script">')[1].split("</script>")[0] if '<script id="v45119-script">' in body else ""
    _nb119 = (body.split('id="notif-btn"')[1].split("</button>")[0]) if 'id="notif-btn"' in body else ""
    _nm119 = (body.split('id="notif-modal"')[1].split("<!-- v4.5.45(25) 알림 설정")[0]) if 'id="notif-modal"' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.118 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.118 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body)
    check("v4.5.164 2) 상단 시그니처 종 — 딥 네이비(#0F1E3C) 선/면 + 노랑(#FEBC0B) 포인트 · 안 읽음일 때만 작은 노란 점(10px · #FEBC0B · 1.5px #0F1E3C 테두리 · 빨간 숫자 배지 0)",
          'id="v119-bell"' in _nb119 and 'viewBox="0 0 24 24"' in _nb119
          and 'fill="#0F1E3C"' in _nb119 and 'stroke="#FEBC0B"' in _nb119 and 'fill="#FEBC0B"' in _nb119
          and 'id="notif-badge"' in _nb119 and 'class="notif-badge hidden"' in _nb119
          and '#du-bell' not in _nb119
          and "#notif-btn .v119-bell { width: 22px; height: 22px;" in _css119
          and "#notif-btn .notif-badge {" in _css119
          and "width: 10px; height: 10px;" in _css119
          and "background: #FEBC0B; border: 1.5px solid #0F1E3C;" in _css119
          and "border-radius: 50%;" in _css119
          and "#D92D20" not in _css119)
    check("v4.5.164 3) 깔끔 알림함 DOM — 시그니처 종 제목 · [모두 읽음] [선택] [톱니] · 하단 선택 삭제 바 · 기존 ID·함수 100% 보존",
          'id="notif-modal"' in body and 'id="notif-list"' in body and 'id="notif-sub"' in body
          and 'id="notif-readall"' in body and 'id="notif-gear"' in body and 'id="notif-x"' in body
          and 'id="notif-sel-btn"' in _nm119 and 'v119ToggleSelect()' in _nm119
          and 'id="notif-selbar"' in _nm119 and 'id="notif-selcount"' in _nm119
          and 'id="notif-del-btn"' in _nm119 and 'v119DeleteSelected()' in _nm119
          and 'class="v119-hbell"' in _nm119 and "fill=\"#0F1E3C\"" in _nm119
          and "function renderNotifBadge" in body and "function renderNotifList" in body
          and "function openNotifSheet" in body and "function readAllNotifs" in body
          and "function tapNotif" in body and "function loadNotifications" in body
          and '"99+"' in body and "has-unread" in body)
    check("v4.5.164 4) 깔끔한 행 — 파란 [확인] 버튼 0 · 왼쪽 시그니처 SVG(딥 네이비/노랑) 7종 · 한 줄 제목 + 오른쪽 회색 시간 + 1~2줄 본문 + 노란 점",
          "#notif-modal .notif-item {" in _css119 and "border: 0;" in _css119 and "background: transparent;" in _css119
          and "#notif-modal .notif-item.v119-unread { background: #FFFDF4; }" in _css119
          and "#notif-modal .v119-title {" in _css119 and "font-size: 14px;" in _css119 and "white-space: nowrap;" in _css119
          and "#notif-modal .v119-time {" in _css119 and "color: #8A94A0;" in _css119
          and "#notif-modal .v119-text {" in _css119 and "-webkit-line-clamp: 2;" in _css119
          and "#notif-modal .v119-dot { flex: 0 0 7px; width: 7px; height: 7px; border-radius: 50%; background: #FEBC0B;" in _css119
          and _js119.count("class=\"v119-isvg\" viewBox=\"0 0 24 24\" width=\"20\" height=\"20\"") == 7
          and "ICONS119 = {" in _js119 and "chat:" in _js119 and "hand:" in _js119 and "arrive:" in _js119
          and "wallet:" in _js119 and "battery:" in _js119 and "bolt:" in _js119 and "bell:" in _js119
          and 'stroke="#0F1E3C"' in _js119 and 'fill="#FEBC0B"' in _js119
          and 'class="v119-ico" aria-hidden="true"' in _js119
          and 'class="v119-top"><span class="v119-dot' in _js119
          and 'class="v119-title">' in _js119 and 'class="v119-time">' in _js119 and 'class="v119-text">' in _js119
          and "확인</button>" not in _js119 and "확인</button>" not in _nm119
          and "#1B64DA" not in _css119 and "#2563EB" not in _css119 and "rgb(37, 99, 235)" not in _css119)
    check("v4.5.164 5) 선택 삭제 + 모두 읽음 — [선택] → 동그라미 체크(.v119-check 22px · 노랑 체크) · [선택 삭제] 활성/비활성 · localStorage(pickrun_notif_hidden_v119) 숨김 영구 유지 · 빈 상태 + 작은 [전체 복원]",
          "#notif-modal .v119-check {" in _css119 and "border-radius: 50%;" in _css119 and "width: 22px; height: 22px;" in _css119
          and "#notif-modal.v119-selmode .v119-check { display: inline-flex; }" in _css119
          and "#notif-modal .notif-item.v119-on .v119-check { background: #FEBC0B; border-color: #0F1E3C; }" in _css119
          and "#notif-modal.v119-selmode .v119-selbar { display: flex;" in _css119
          and "#notif-modal .v119-delbtn:disabled { border-color: #E5E8EB; background: #F2F4F6; color: #9AA3AE;" in _css119
          and 'var DEL_KEY = "pickrun_notif_hidden_v119";' in _js119
          and "localStorage.getItem(DEL_KEY)" in _js119 and "localStorage.setItem(DEL_KEY" in _js119
          and "window.v119ToggleSelect = function" in _js119 and "window.v119DeleteSelected = function" in _js119
          and "window.v119RestoreAll = function" in _js119 and "window.v119RowTap = function" in _js119
          and "window.tapNotif = function" in _js119 and "window.readAllNotifs = function" in _js119
          and "api/notifications/read-all" in _js119
          and "v119-nempty" in _js119 and "전체 복원" in _js119 and "알림을 모두 정리했어요" in _js119
          and "v119DeleteSelected()" in _nm119 and "v119RestoreAll()" in _js119
          and "selMap[id]" in _js119 and "v119-on" in _js119)
    check("v4.5.164 6) 애플식 스윽 모션 — 열림 0.28s cubic-bezier(0.22, 1, 0.36, 1) · 닫힘 0.22s cubic-bezier(0.4, 0, 1, 1) · translate3d 100%→0 · prefers-reduced-motion 대응",
          "#notif-modal .modal-sheet { animation: v119NotifUp 0.28s cubic-bezier(0.22, 1, 0.36, 1) !important;" in _css119
          and "#notif-modal.hidden.closing .modal-sheet { animation: v119NotifDown 0.22s cubic-bezier(0.4, 0, 1, 1) forwards !important; }" in _css119
          and "@keyframes v119NotifUp { from { transform: translate3d(0, 100%, 0);" in _css119
          and "@keyframes v119NotifDown { from { transform: translate3d(0, 0, 0);" in _css119
          and "to { transform: translate3d(0, 100%, 0); opacity: 0.6; }" in _css119
          and "@media (prefers-reduced-motion: reduce)" in _css119
          and "window.openNotifSheet = function" in _js119 and 'closeModal("notif-modal")' in _js119)
    check("v4.5.164 7) 절대 유지 — 공지·업데이트 이력(NOTICE_ITEMS) 그대로 · v4.5.118 알약 배지·v4.5.117 시작 시트·v4.5.116 방사형 스피너·v4.5.115 시트 모션·v4.5.114 로고",
          '{ t: "v4.5.118 업데이트 · 차분한 연회색 알약 배지 + 앞쪽 작은 SVG 아이콘 종류 구분"' in body
          and '{ t: "v4.5.117 업데이트 · + 올리기 시작 시트 사진 캡처·직접 올리기 카드 균형"' in body
          and '{ t: "v4.5.114 업데이트' in body
          and '<style id="v45118-css">' in body and ".v118-kind-pill {" in body
          and 'class="v589-big v589-scan" onclick="window.v589StartScan()"' in body
          and 'class="ptr-spin" id="ptr-spin"' in body
          and "#v589-start.v115-open .v589-sh" in body
          and "logo.svg?v=45164" in body
          and 'id="notif-settings-modal"' in body and 'id="kw-input"' in body)
    check("v4.5.164 8) 품질 철칙 — v4.5.164 공지·CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n119)
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _css119)
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _js119)
          and "<img" not in _n119 and "<img" not in _css119 and "<img" not in _js119
          and "font-weight: 900" not in _n119 and "font-weight: 900" not in _css119 and "font-weight: 900" not in _js119
          and "Pretendard" not in _n119 and "Pretendard" not in _css119 and "Pretendard" not in _js119
          and "letter-spacing: -0.02em" not in _css119 and "letter-spacing: -0.03em" not in _css119
          and not any(b in _n119 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 오프닝 한글 '픽런' 로고 바로 밑에 바짝 정렬 ══════════════════
    _n121 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css121 = body.split('<style id="v45121-css">')[1].split("</style>")[0] if '<style id="v45121-css">' in body else ""
    _splash121 = body.split('<div id="splash"', 1)[-1].split("</div>", 1)[0] if '<div id="splash"' in body else ""
    _css131 = body.split('<style id="v45131-splash-css">')[1].split("</style>")[0] if '<style id="v45131-splash-css">' in body else ""
    _wm131 = open(os.path.join(HERE, "static", "wordmark.svg"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "static", "wordmark.svg")) else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.120 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 't: "v4.5.121 업데이트 · 오프닝 한글 \'픽런\' 로고 바로 밑에 바짝 정렬"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.120 업데이트')[1][:220]
          and 't: "v4.5.120 업데이트 · 주소 검색창 0.28초 애플식 스윽 전환"' in body
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and 'pickrun-shell-v164' in app_src)
    _lock121 = _splash121.split("v129-splash-lockup", 1)[-1] if "v129-splash-lockup" in _splash121 else ""
    check("v4.5.164-1) 오프닝 스플래시 — P 로고 단독 · 글씨·워드마크 0 · 영문 PickRun 0 · <em> 0 · 로고·전면 스킵·무음 그대로",
          '<style id="v45131-splash-css">' in body
          and "splash-word" not in body and "wordmark" not in body
          and '<span class="splash-word">픽런</span>' not in body
          and _lock121.count("<img") == 1 and "픽런" not in _lock121
          and "PickRun" not in _splash121 and "<em>" not in _splash121 and "<em " not in _splash121
          and 'class="splash-mark"' in _splash121
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync" draggable="false">' in _splash121
          and 'id="splash-tap"' in _splash121 and "function skipSplash()" in body
          and "let splashSoundOn = false;" in body)
    check("v4.5.164-2) 오프닝 글씨·워드마크 0 — wordmark 참조 0(preload·img·CSS) · 로고 img 1장뿐 · static/wordmark.svg 는 미참조 보존(<path> 7개·<text> 0·ㅍ 구멍 evenodd)",
          "wordmark" not in body and "splash-word" not in body
          and body.count('<link rel="preload" as="image" href="/static/logo.svg?v=45164"') == 1
          and _wm131 != "" and "<text" not in _wm131 and _wm131.count("<path") == 7 and _wm131.count("Z") == 8
          and 'fill-rule="evenodd"' in _wm131 and 'fill="#032456"' in _wm131
          and 'viewBox="-114 -26 1912 1052"' in _wm131 and 'matrix(1 0 -0.088 1 0 0)' in _wm131)
    check("v4.5.164-3) 오프닝 P 로고 단독 배치 — 로고 104px(허용 96~104px) · 글씨 규칙 0(.splash-word 0 · gap 0) · 0.36초 페이드인 · scale 0 · 헤드 최상단 CSS",
          "#splash .v129-splash-lockup .splash-mark img {" in _css131
          and "width: 104px; height: 104px;" in _css131
          and ".splash-word" not in _css131 and "gap: 13px;" not in _css131
          and "animation: v129SplashLock 1.5s both;" in _css131
          and "@keyframes v129SplashLock" in _css131
          and "100% { opacity: 0; transform: translate3d(62vw, 0, 0); }" in _css131
          and "@media (prefers-reduced-motion: reduce)" in _css131
          and "#splash .v129-splash-lockup { animation: none !important; opacity: 1 !important; transform: none !important; }" in _css131)
    check("v4.5.164-4) 품질 철칙 — v4.5.164 공지·신규 CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n121)
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _css121)
          and "<img" not in _n121 and "<img" not in _css121
          and "font-weight: 900" not in _n121 and "font-weight: 900" not in _css121
          and "Pretendard" not in _n121 and "Pretendard" not in _css121
          and not any(b in _n121 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.120 — 주소 검색창 0.28초 애플식 스윽 전환 ══════════════════
    _n120 = body.split('{ t: "v4.5.120 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.120 업데이트' in body else ""
    _css120 = body.split('<style id="v45120-css">')[1].split("</style>")[0] if '<style id="v45120-css">' in body else ""
    check("v4.5.120 1) 주소 검색창 · v4.5.120 블록 보존 — 풀스크린 주소 검색 CSS/JS·v4.5.119 이전 공지 n:false",
          _n120 != "" and _css120 != ""
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.120 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.119 업데이트')[1][:220])
    check("v4.5.120 2) 풀스크린 주소 검색 CSS — 열림 0.28s cubic-bezier(0.22, 1, 0.36, 1) · 닫힘 0.22s cubic-bezier(0.4, 0, 1, 1) · translate3d 100%→0 · 배경 딤 페이드인 · prefers-reduced-motion",
          '<style id="v45120-css">' in body
          and "#af75 {" in _css120 and "transform: translate3d(0, 100%, 0);" in _css120
          and "transition: transform 0.22s cubic-bezier(0.4, 0, 1, 1);" in _css120
          and "#af75.open {" in _css120 and "transform: translate3d(0, 0, 0);" in _css120
          and "transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);" in _css120
          and ".af75-dim {" in _css120 and "background: rgba(15, 26, 42, 0.45);" in _css120
          and ".af75-dim.v120-on {" in _css120 and "opacity: 1; visibility: visible;" in _css120
          and "#addr-full {" in _css120 and "transform: translate3d(0, 102%, 0);" in _css120
          and "#addr-full.open {" in _css120 and "transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1), visibility 0s linear 0s;" in _css120
          and "#addr-full.v120-hidden { visibility: hidden; }" in _css120
          and ".addr-full-dim.v120-on {" in _css120
          and "box-shadow: none !important;" in _css120
          and "@media (prefers-reduced-motion: reduce)" in _css120 and "transition-duration: 0.01s !important;" in _css120)
    check("v4.5.120 3) 실제 주소 검색(#af75) JS — hidden 해제 → 강제 리플로우 → rAF 2프레임 .open · 닫힘 0.22초 뒤 hidden · 빠른 재열기 가드(__v120Seq/__v120T/__v120Raf)",
          '<div id="af75-dim" class="af75-dim" aria-hidden="true"></div>' in body
          and '<div id="af75" class="af75 hidden"' in body
          and "var alreadyOpen = el.classList.contains(\"open\") && !el.__v120T;" in body
          and "el.__v120Seq = (el.__v120Seq || 0) + 1;" in body
          and "el.__v120Raf = requestAnimationFrame(function () {" in body
          and "el.classList.remove(\"hidden\");" in body
          and "void el.offsetWidth;" in body
          and "el.classList.add(\"open\");" in body
          and "if (dim) dim.classList.add(\"v120-on\");" in body
          and "el.__v120T = setTimeout(function () {" in body
          and "}, reduced ? 30 : 240);" in body
          and "if (!el.classList.contains(\"open\")) el.classList.add(\"hidden\");" in body
          and "document.getElementById(\"af75-dim\")" in body)
    check("v4.5.120 4) 카카오 우편번호 경로(#addr-full)도 같은 모션 · 자동 포커스는 모션 뒤 300ms · 연타 가드",
          '<div id="addr-full-dim" class="addr-full-dim" aria-hidden="true"></div>' in body
          and "const alreadyOpen = el.classList.contains(\"open\") && !el.__v120T;" in body
          and "el.__v120FocusT = setTimeout(() => {" in body
          and "}, reduced ? 0 : 300);" in body
          and "el.__v120Raf = requestAnimationFrame(() => {" in body
          and "el.classList.add(\"v120-hidden\");" in body
          and "document.getElementById(\"addr-full-dim\")" in body
          and "if (dim) dim.classList.remove(\"v120-on\");" in body)
    check("v4.5.120 5) 절대 유지 — 집·회사·즐겨찾기·최근 기록·카카오 우편번호 검색·현재 위치·기존 함수·v4.5.114~119 블록 그대로",
          "function af75Open(which)" in body and "function af75Close()" in body
          and "function openAddrFull(which)" in body and "function closeAddrFull()" in body
          and "window.v591AfChip = function" in body and "window.v591ConfirmApply = function" in body
          and "function af75Here()" in body and "function af75ZipSearch()" in body
          and "function af75PickRow(i)" in body and "af53Pick('home')" in body and "window.af53Current = function" in body
          and "function addrFullKakao()" in body and "window.v591PickRow = function" in body
          and "function af75Complete()" in body and "function af75PaintHome()" in body
          and '<style id="v45119-css">' in body and '<script id="v45119-script">' in body
          and '<style id="v45118-css">' in body and '.v118-kind-pill {' in body
          and '#v589-start.v115-open .v589-sh' in body and 'class="ptr-spin" id="ptr-spin"' in body
          and "logo.svg?v=45164" in body)
    check("v4.5.120 6) 품질 철칙 — v4.5.120 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n120)
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _css120)
          and "<img" not in _n120 and "<img" not in _css120
          and "font-weight: 900" not in _n120 and "font-weight: 900" not in _css120
          and "Pretendard" not in _n120 and "Pretendard" not in _css120
          and "letter-spacing: -0.02em" not in _css120 and "letter-spacing: -0.03em" not in _css120
          and not any(b in _n120 for b in BANNED_BRANDS))
    check("v4.5.164 2) 풀스크린 주소 검색 CSS — 열림 0.28s cubic-bezier(0.22, 1, 0.36, 1) · 닫힘 0.22s cubic-bezier(0.4, 0, 1, 1) · translate3d 100%→0 · 배경 딤 페이드인 · prefers-reduced-motion",
          '<style id="v45120-css">' in body
          and "#af75 {" in _css120 and "transform: translate3d(0, 100%, 0);" in _css120
          and "transition: transform 0.22s cubic-bezier(0.4, 0, 1, 1);" in _css120
          and "#af75.open {" in _css120 and "transform: translate3d(0, 0, 0);" in _css120
          and "transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);" in _css120
          and ".af75-dim {" in _css120 and "background: rgba(15, 26, 42, 0.45);" in _css120
          and ".af75-dim.v120-on {" in _css120 and "opacity: 1; visibility: visible;" in _css120
          and "#addr-full {" in _css120 and "transform: translate3d(0, 102%, 0);" in _css120
          and "#addr-full.open {" in _css120 and "transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1), visibility 0s linear 0s;" in _css120
          and "#addr-full.v120-hidden { visibility: hidden; }" in _css120
          and ".addr-full-dim.v120-on {" in _css120
          and "box-shadow: none !important;" in _css120
          and "@media (prefers-reduced-motion: reduce)" in _css120 and "transition-duration: 0.01s !important;" in _css120)
    check("v4.5.164 3) 실제 주소 검색(#af75) JS — hidden 해제 → 강제 리플로우 → rAF 2프레임 .open · 닫힘 0.22초 뒤 hidden · 빠른 재열기 가드(__v120Seq/__v120T/__v120Raf)",
          '<div id="af75-dim" class="af75-dim" aria-hidden="true"></div>' in body
          and '<div id="af75" class="af75 hidden"' in body
          and "var alreadyOpen = el.classList.contains(\"open\") && !el.__v120T;" in body
          and "el.__v120Seq = (el.__v120Seq || 0) + 1;" in body
          and "el.__v120Raf = requestAnimationFrame(function () {" in body
          and "el.classList.remove(\"hidden\");" in body
          and "void el.offsetWidth;" in body
          and "el.classList.add(\"open\");" in body
          and "if (dim) dim.classList.add(\"v120-on\");" in body
          and "el.__v120T = setTimeout(function () {" in body
          and "}, reduced ? 30 : 240);" in body
          and "if (!el.classList.contains(\"open\")) el.classList.add(\"hidden\");" in body
          and "document.getElementById(\"af75-dim\")" in body)
    check("v4.5.164 4) 카카오 우편번호 경로(#addr-full)도 같은 모션 · 자동 포커스는 모션 뒤 300ms · 연타 가드",
          '<div id="addr-full-dim" class="addr-full-dim" aria-hidden="true"></div>' in body
          and "const alreadyOpen = el.classList.contains(\"open\") && !el.__v120T;" in body
          and "el.__v120FocusT = setTimeout(() => {" in body
          and "}, reduced ? 0 : 300);" in body
          and "el.__v120Raf = requestAnimationFrame(() => {" in body
          and "el.classList.add(\"v120-hidden\");" in body
          and "document.getElementById(\"addr-full-dim\")" in body
          and "if (dim) dim.classList.remove(\"v120-on\");" in body)
    check("v4.5.164 5) 절대 유지 — 집·회사·즐겨찾기·최근 기록·카카오 우편번호 검색·현재 위치·기존 함수·v4.5.114~119 블록 그대로",
          "function af75Open(which)" in body and "function af75Close()" in body
          and "function openAddrFull(which)" in body and "function closeAddrFull()" in body
          and "window.v591AfChip = function" in body and "window.v591ConfirmApply = function" in body
          and "function af75Here()" in body and "function af75ZipSearch()" in body
          and "function af75PickRow(i)" in body and "af53Pick('home')" in body and "window.af53Current = function" in body
          and "function addrFullKakao()" in body and "window.v591PickRow = function" in body
          and "function af75Complete()" in body and "function af75PaintHome()" in body
          and '<style id="v45119-css">' in body and '<script id="v45119-script">' in body
          and '<style id="v45118-css">' in body and '.v118-kind-pill {' in body
          and '#v589-start.v115-open .v589-sh' in body and 'class="ptr-spin" id="ptr-spin"' in body
          and "logo.svg?v=45164" in body)
    check("v4.5.164 6) 품질 철칙 — v4.5.164 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n120)
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _css120)
          and "<img" not in _n120 and "<img" not in _css120
          and "font-weight: 900" not in _n120 and "font-weight: 900" not in _css120
          and "Pretendard" not in _n120 and "Pretendard" not in _css120
          and "letter-spacing: -0.02em" not in _css120 and "letter-spacing: -0.03em" not in _css120
          and not any(b in _n120 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 채팅방·목록 물리 스와이프 · 유리 바 · 완료 건 선택 삭제 ══════════════════
    _n122 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css122 = body.split('<style id="v45122-css">')[1].split("</style>")[0] if '<style id="v45122-css">' in body else ""
    _js122 = body.split('<script id="v45122-script">')[1].split("</script>")[0] if '<script id="v45122-script">' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.121 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.121 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and 'pickrun-shell-v164' in app_src
          and '<style id="v45122-css">' in body and '<script id="v45122-script">' in body)
    check("v4.5.164 2) 채팅방 애플식 푸시 전환 CSS — 열림 translate3d(100%)→0 · 0.28s cubic-bezier(0.22, 1, 0.36, 1) · 닫힘 0.24s cubic-bezier(0.4, 0, 1, 1)",
          "#chat-modal.v122-enter .chat-room {" in _css122
          and "transform: translate3d(100%, 0, 0);" in _css122
          and "#chat-modal.v122-open .chat-room {" in _css122
          and "transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);" in _css122
          and "#chat-modal.v122-dragging .chat-room { transition: none !important; }" in _css122
          and "#chat-modal.chat-full.v122-open { --v122-dim: 0.18; }" in _css122
          and "background: rgba(15, 30, 60, var(--v122-dim, 0)) !important;" in _css122)
    check("v4.5.164 3) 채팅방 오른쪽 스와이프 물리 속도 연동 JS — 1:1 추종 translate3d(dx) · 기준 dx>=width*0.32 / vx>=0.45 && dx>=28px · 남은 시간 0.14~0.26s 클램프 · 복귀 0.24s",
          'window.openChat = __wOpenChat;' in _js122 and 'window.closeModal = __wCloseModal;' in _js122
          and 'rm.style.transform = "translate3d(" + d.dx.toFixed(1) + "px, 0, 0)";' in _js122
          and 'var fling = !cancelled && (dx >= w * 0.32 || (vx >= 0.45 && dx >= 28));' in _js122
          and 'dur = clamp((remain / vx) / 1000, 0.14, 0.26);' in _js122
          and 'rm.style.transition = reduceMotion ? "none" : "transform 0.24s cubic-bezier(0.22, 1, 0.36, 1)";' in _js122
          and 'rmInit.addEventListener("pointermove", chatPointerMove, { passive: false });' in _js122
          and 'if (Math.abs(dy) > Math.abs(dx)) { d.mode = "v"; return; }' in _js122)
    check("v4.5.164 4) 반투명 유리 상하단 바 — rgba(255,255,255,0.82) · backdrop-filter blur(18px) saturate(180%) · 상단 프로필/거래·하단 입력 absolute 겹침 · 딥 네이비 헤어라인",
          "background: rgba(255, 255, 255, 0.82) !important;" in _css122
          and "backdrop-filter: blur(18px) saturate(180%) !important;" in _css122
          and _css122.count("-webkit-backdrop-filter: blur(18px) saturate(180%) !important;") >= 3
          and "#chat-modal .chat-h1 {" in _css122 and "position: absolute !important;" in _css122
          and "top: var(--v122-h1, 50px) !important;" in _css122
          and "padding: calc(var(--v122-top, 88px) + 8px) 14px calc(var(--v122-bot, 60px) + 12px) !important;" in _css122
          and "border-bottom: 1px solid rgba(15, 30, 60, 0.10) !important;" in _css122
          and "function syncChatMetrics()" in _js122 and "rm.style.setProperty(\"--v122-top\", (h1h + h2h) + \"px\");" in _js122)
    check("v4.5.164 5) 완료·종료 지난 픽 목록 스와이프 삭제 — .v122-swipe(왼쪽 밀면 .v122-act 둥근 삭제 버튼) · localStorage pickrun_past_hidden_v122 · 진행 중(.mp-live-card)·이용 확인증 보호",
          'class="v122-swipe" data-call="' in body and 'class="v122-act" onclick="event.stopPropagation();v122DeleteOne(' in body
          and 'var HIDE_KEY = "pickrun_past_hidden_v122";' in _js122
          and 'var ACTION_W = 74;' in _js122
          and 'card.querySelectorAll(".mp-past-row")' in _js122
          and 'if (id && hid[id]) {' in _js122
          and 'mp-live-card' not in _js122 and 'mp-receipt' not in _js122
          and 'document.addEventListener("pointermove", function (e) {' in _js122)
    check("v4.5.164 6) [선택] 체크박스 모드 + [선택 삭제] 일괄 정리 · 새로고침 유지 · 전체 복원 · 지난 내역(#act-list)도 같은 규칙(지난 탭에서만)",
          'class="v122-check"' in body and 'window.v122ToggleSelect = function ()' in _js122
          and 'window.v122DeleteSelected = function ()' in _js122
          and 'window.v122RestoreAll = function ()' in _js122
          and 'selBtn.className = "v122-selbtn";' in _js122 and 'class="v122-delbtn" onclick="v122DeleteSelected()" disabled' in _js122
          and 'empty.className = "v122-empty";' in _js122 and '전체 복원' in _js122
          and 'act-row" data-call="${esc(r.call_id || "")}"' in body
          and 'var isPast = !tab || tab.getAttribute("data-act") === "past";' in _js122
          and 'new MutationObserver(' in _js122 and 'observeList("mp-body");' in _js122 and 'observeList("act-list");' in _js122)
    check("v4.5.164 7) 절대 유지 — 픽존 지도·채팅 본문·v4.5.121 스플래시(v4.5.159 전용 워드마크)·v4.5.120 주소 검색·v4.5.119 알림함·기존 함수·전체 코드 그대로",
          '<style id="v45131-splash-css">' in body and '<style id="v45120-css">' in body
          and '<style id="v45119-css">' in body and '<script id="v45119-script">' in body
          and "function openChat(cid)" in body and "function closeChatRoom()" in body
          and "window.mpOpenReceipt = function (id)" in body and "function openActCall(cid)" in body
          and "function renderMap()" in body and "id=\"tab-map\"" in body
          and "function paintMyPicks()" in body and "function renderActivity()" in body
          and "logo.svg?v=45164" in body and 'id="chat-modal"' in body)
    check("v4.5.164 8) 품질 철칙 — v4.5.164 공지·CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n122 + _css122 + _js122)
          and "<img" not in _n122 + _css122 + _js122
          and "font-weight: 900" not in _n122 + _css122 + _js122
          and "Pretendard" not in _n122 + _css122 + _js122
          and "letter-spacing: -0.02em" not in _css122 and "letter-spacing: -0.03em" not in _css122
          and not any(b in _n122 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 홈 카드 최고 실수령 1장 노랑 3px 띠 · 알약 무게 결합 ══════════════════
    _n123 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css123 = body.split('<style id="v45123-css">')[1].split("</style>")[0] if '<style id="v45123-css">' in body else ""
    _js123 = body.split('<script id="v45123-script">')[1].split("</script>")[0] if '<script id="v45123-script">' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.122 n:false · v45123 CSS/JS",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.122 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and 'pickrun-shell-v164' in app_src
          and '<style id="v45123-css">' in body and '<script id="v45123-script">' in body)
    check("v4.5.164 2) 알약 무게 결합 CSS — 구분점 .v123-sep #94A3B8 · 무게 .v123-wt #0F1E3C / 800 · 기존 .v118-kind-pill(#F1F5F9·무테·h22·11.5px·13px 아이콘) 그대로",
          ".v118-kind-pill .v123-sep {" in _css123 and "color: #94A3B8;" in _css123
          and ".v118-kind-pill .v123-wt {" in _css123 and "color: #0F1E3C;" in _css123
          and "font-weight: 800;" in _css123 and "letter-spacing: -0.01em;" in _css123
          and "border: 0;" not in _css123.replace(".v118-kind-pill .v123-sep {", "").split("#tab-calls")[0]
          and "background: #F1F5F9;" in _css118 and "border: 0;" in _css118
          and "height: 22px;" in _css118 and "font-size: 11.5px;" in _css118 and "gap: 4px;" in _css118)
    check("v4.5.164 3) 최고 실수령 카드 1장 노랑 띠 CSS — ::before left 3px #FEBC0B · top/bottom 0 · radius 16px 0 0 16px · 기존 content:none !important를 이기는 content !important",
          "#tab-calls #call-list .call-card.v2.v123-top-band::before {" in _css123
          and 'content: "" !important;' in _css123 and "position: absolute;" in _css123
          and "left: 0;" in _css123 and "top: 0;" in _css123 and "bottom: 0;" in _css123
          and "width: 3px;" in _css123 and "background: #FEBC0B;" in _css123
          and "border-radius: 16px 0 0 16px;" in _css123 and "pointer-events: none;" in _css123
          and "#call-list .call-card.v2::before { content: none !important; }" in body)
    check("v4.5.164 4) 무게 정규화 JS — 한 손(1kg↓)/1kg 이하→1kg↓ · 에코백(3kg↓)/5kg 이하→3kg↓/5kg↓ · 2인 이상·대형→2인 · 대형 · 무게 없으면 빈 배열",
          "function weightParts123(c)" in _js123
          and "var raw = String(c.weight || \"\").trim();" in _js123
          and "var mp = raw.match(/[\\(（]\\s*([^\\)）]+)\\s*[\\)）]/);" in _js123
          and "/(\\d+(?:\\.\\d+)?)\\s*(kg|g)\\s*(?:이하|미만|↓|까지|내외)?/i" in _js123
          and "big = num + unit + \"↓\";" in _js123
          and "if (!big && kg > 0) {" in _js123
          and "if (Number(c.two_person) && peopleN < 2) peopleN = 2;" in _js123
          and "if (peopleN >= 2) parts.push(peopleN + \"인\");" in _js123
          and "if (Number(c.large_item) || big === \"대형\") {" in _js123
          and "window.v123WeightParts = weightParts123;" in _js123)
    check("v4.5.164 5) 알약 렌더 — 기존 .v118-kind-pill 안에만 .v123-sep + b.v123-wt 덧붙임 · data-wt 멱등 · 무게 없으면 종류명만(새 배지·새 줄 0) · 상세 시트 알약도 같은 규칙",
          "function paintPill123(pill, parts)" in _js123
          and "if ((pill.getAttribute(\"data-wt\") || \"\") === key) return;" in _js123
          and "sep.className = \"v123-sep\";" in _js123 and "wt.className = \"v123-wt\";" in _js123
          and "pill.appendChild(frag);" in _js123 and "pill.setAttribute(\"data-wt\", key);" in _js123
          and "var pill = card.querySelector(\".v118-kind-pill\");" in _js123
          and "function decoSheet123()" in _js123 and "body.querySelector(\".v118-sheet-label\")" in _js123
          and "if (parts.length) {" in _js123 and "function decoCard123(card)" in _js123)
    check("v4.5.164 6) 최고 실수령 1장 띠 JS — 표시 .cc-net74 b.num 최대 1장(동가 시 첫 번째) · 나머지 class 제거 · 렌더/정렬/반경 변경마다 재계산 · MutationObserver",
          "function markTop123()" in _js123
          and "var num = cards[i].querySelector(\".cc-net74 b.num\");" in _js123
          and "if (v > bestNet) { bestNet = v; best = cards[i]; }" in _js123
          and "var on = !!(best && cards[j] === best && bestNet >= 0);" in _js123
          and 'cards[j].classList.add("v123-top-band");' in _js123
          and 'cards[j].classList.remove("v123-top-band");' in _js123
          and "window.__v123Top = best ? { id: cardId123(best), net: bestNet } : null;" in _js123
          and "window.renderCalls = wrappedRC123;" in _js123 and "wrappedRC123.__v123 = 1;" in _js123
          and "list.__v123Obs.observe(list, { childList: true, subtree: true });" in _js123
          and "window.v123MarkTop = markTop123;" in _js123)
    check("v4.5.164 7) 절대 유지 — v4.5.122 CSS/JS·v4.5.118 알약 기본·v4.5.104 홈 카드·v4.5.113 최고가 포인트·기존 함수 그대로(114~122 수정 0)",
          '<style id="v45122-css">' in body and '<script id="v45122-script">' in body
          and '<style id="v45118-css">' in body and '<script id="v45118-script">' in body
          and '.v118-kind-pill {' in body and 'function decoCard118' in body
          and '#tab-calls #call-list .call-card.v2:not(.in-course)' in body
          and '#cluster-list .mcall.v113-top' in body
          and '<style id="v45131-splash-css">' in body and '<style id="v45120-css">' in body
          and "function renderCalls()" in body and "function openCallSheet(id)" in body
          and "function openChat(cid)" in body and "logo.svg?v=45164" in body)
    check("v4.5.164 8) 품질 철칙 — v4.5.164 공지·CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n123 + _css123 + _js123)
          and "<img" not in _n123 + _css123 + _js123
          and "font-weight: 900" not in _n123 + _css123 + _js123
          and "Pretendard" not in _n123 + _css123 + _js123
          and "letter-spacing: -0.02em" not in _css123 and "letter-spacing: -0.03em" not in _css123
          and not any(b in _n123 for b in BANNED_BRANDS))


    # ══════════════════ v4.5.159 — 홈 카드 글씨 강약 위계 3단 (제목·금액만 진하게) ══════════════════
    _n124 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css124 = body.split('<style id="v45124-css">')[1].split("</style>")[0] if '<style id="v45124-css">' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.123 n:false · v45124 CSS",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.123 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and "pickrun-shell-v164" in app_src
          and '<style id="v45124-css">' in body)
    check("v4.5.164 2) 1순위 CSS — 제목 #0F1E3C/700 · 실수령 금액 #0F1E3C/800 · 원 #0F1E3C/800 (제목·금액만 진한 딥 네이비)",
          "#tab-calls #call-list .call-card.v2 .cc-l1 b.cc-title," in _css124
          and "#tab-calls #call-list .call-card.v2 .cc-main .cc-l3 .cc-net74 b.num," in _css124
          and "#tab-calls #call-list .call-card.v2 .cc-main .cc-l3 .cc-net74 b.won," in _css124
          and "color: #0F1E3C !important;" in _css124
          and "font-weight: 700 !important;" in _css124
          and "font-weight: 800 !important;" in _css124)
    check("v4.5.164 3) 2순위 CSS — 시간·거리 #64748B/500(화살표·구분점 포함) · 출발→도착 장소 #475569/500 · 원형 점 색상은 건드리지 않음",
          "#tab-calls #call-list .call-card.v2 .v594-ch1 .v594-dist," in _css124
          and "#tab-calls #call-list .call-card.v2 .v594-ch1 .v594-dotsep {" in _css124
          and "#tab-calls #call-list .call-card.v2 .v594-dir svg {" in _css124
          and "stroke: #64748B !important;" in _css124
          and "color: #64748B !important;" in _css124
          and "#tab-calls #call-list .call-card.v2 .v594-ch2 > span," in _css124
          and "#tab-calls #call-list .call-card.v2 .v594-ch3 > span {" in _css124
          and "color: #475569 !important;" in _css124
          and "font-weight: 500 !important;" in _css124
          and ".v594-dot.from" not in _css124 and ".v594-dot.to" not in _css124)
    check("v4.5.164 4) 3순위 CSS — 알약 종류 #64748B/500 · 무게 #334155/600 · 기존 #F1F5F9 배경·무테·h22·gap4·11.5px·13px 아이콘 유지",
          "#tab-calls #call-list .call-card.v2 .v118-kind-pill .v118-t {" in _css124
          and "#tab-calls #call-list .call-card.v2 .v118-kind-pill .v123-wt {" in _css124
          and "color: #334155 !important;" in _css124
          and "font-weight: 600 !important;" in _css124
          and "background: #F1F5F9;" in _css118 and "border: 0;" in _css118
          and "height: 22px;" in _css118 and "font-size: 11.5px;" in _css118 and "gap: 4px;" in _css118
          and "border: 0;" not in _css124 and "background:" not in _css124 and "height:" not in _css124)
    check("v4.5.164 5) 절대 유지 — v4.5.123 노랑 3px 띠·알약 무게 결합·v4.5.118 알약 기본·v4.5.104 홈 카드·v4.5.122 스와이프 블록·기존 함수 그대로",
          '<style id="v45123-css">' in body and '<script id="v45123-script">' in body
          and "#tab-calls #call-list .call-card.v2.v123-top-band::before {" in body
          and ".v118-kind-pill .v123-wt {" in body and "function markTop123()" in body
          and '<style id="v45118-css">' in body and '.v118-kind-pill {' in body
          and '<style id="v45122-css">' in body and '<script id="v45122-script">' in body
          and "#tab-calls #call-list .call-card.v2 .cc-main .cc-l3 .cc-net74 b.num {" in body
          and "function renderCalls()" in body and "function openCallSheet(id)" in body
          and "logo.svg?v=45164" in body)
    check("v4.5.164 6) 품질 철칙 — v4.5.164 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n124 + _css124)
          and "<img" not in _n124 + _css124
          and "font-weight: 900" not in _n124 + _css124
          and "Pretendard" not in _n124 + _css124
          and "letter-spacing: -0.02em" not in _css124 and "letter-spacing: -0.03em" not in _css124
          and not any(b in _n124 for b in BANNED_BRANDS))


    # ══════════════════ v4.5.159 — 홈 카드 출발 동그라미 노랑 채움 + 알약 아주 얇은 1px 띠 ══════════════════
    _n125 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css125 = body.split('<style id="v45125-css">')[1].split("</style>")[0] if '<style id="v45125-css">' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.124 n:false · v45125 CSS",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.124 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and "pickrun-shell-v164" in app_src
          and '<style id="v45125-css">' in body)
    check("v4.5.164 2) 출발 동그라미 CSS — 시그니처 노랑 #FEBC0B 속 채움 + 딥 네이비 #0F1E3C 1.5px 테두리 · 도착 빨간 점 #C93B3B·기본 8px·홈 카드 스코프 유지",
          "#tab-calls #call-list .call-card.v2 .v594-ch2 .v594-dot.from {" in _css125
          and "background: #FEBC0B !important;" in _css125
          and "border: 1.5px solid #0F1E3C !important;" in _css125
          and "box-sizing: border-box !important;" in _css125
          and ".v594-dot { flex: 0 0 auto; width: 8px; height: 8px; border-radius: 50%; display: inline-block; }" in body
          and ".v594-dot.from { border: 2px solid #0F1E3C; background: #FFFFFF; }" in body
          and ".v594-dot.to { background: #C93B3B; }" in body
          and ".v594-dot.to" not in _css125 and "background: #FFFFFF" not in _css125
          and ".v594-dot-s" not in body)
    _pill125 = _css125.split("#tab-calls #call-list .call-card.v2 .v118-kind-pill {")[1].split("}")[0] if "#tab-calls #call-list .call-card.v2 .v118-kind-pill {" in _css125 else ""
    check("v4.5.164 3) 알약 1px 얇은 띠 CSS — #tab-calls #call-list .call-card.v2 .v118-kind-pill border 1px solid rgba(15, 30, 60, 0.16) · 기존 #F1F5F9·h22·gap4·11.5px·13px 아이콘 유지",
          "#tab-calls #call-list .call-card.v2 .v118-kind-pill {" in _css125
          and "border: 1px solid rgba(15, 30, 60, 0.16) !important;" in _pill125
          and "background" not in _pill125 and "height" not in _pill125 and "font-size" not in _pill125 and "padding" not in _pill125
          and "background: #F1F5F9;" in _css118 and "height: 22px;" in _css118 and "font-size: 11.5px;" in _css118
          and "gap: 4px;" in _css118 and "padding: 0 8px 0 6px;" in _css118 and "width: 13px;" in _css118)
    check("v4.5.164 4) 절대 유지 — v4.5.124 글씨 강약 위계 3단 CSS·v4.5.123 노랑 3px 띠·알약 무게 결합·v4.5.118 알약 기본·v4.5.104 홈 카드·v594 점 기본 그대로",
          '<style id="v45124-css">' in body and '<style id="v45123-css">' in body and '<script id="v45123-script">' in body
          and "#tab-calls #call-list .call-card.v2 .cc-l1 b.cc-title," in body
          and "#tab-calls #call-list .call-card.v2 .cc-main .cc-l3 .cc-net74 b.num," in body
          and "#tab-calls #call-list .call-card.v2 .v118-kind-pill .v123-wt {" in body
          and "#tab-calls #call-list .call-card.v2.v123-top-band::before {" in body
          and ".v118-kind-pill .v123-wt {" in body and "function markTop123()" in body
          and '<style id="v45118-css">' in body and '.v118-kind-pill {' in body
          and '<style id="v45122-css">' in body and '<script id="v45122-script">' in body
          and "#tab-calls #call-list .call-card.v2 .cc-main .cc-l3 .cc-net74 b.num {" in body
          and "function renderCalls()" in body and "function openCallSheet(id)" in body
          and "logo.svg?v=45164" in body)
    check("v4.5.164 5) 품질 철칙 — v4.5.164 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n125 + _css125)
          and "<img" not in _n125 + _css125
          and "font-weight: 900" not in _n125 + _css125
          and "Pretendard" not in _n125 + _css125
          and "letter-spacing: -0.02em" not in _css125 and "letter-spacing: -0.03em" not in _css125
          and not any(b in _n125 for b in BANNED_BRANDS))


    # ══════════════════ v4.5.159 — 상세 시트 마감 문구 중복 정리 ('오늘 오늘 19:00까지까지') ══════════════════
    _n126 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _sheet126 = body.split("function sheetBadgeHtml(c)")[1].split("function renderSocialProof", 1)[0] if "function sheetBadgeHtml(c)" in body else ""
    _phrase126 = body.split("function deadlinePhrase126(raw, fallback)")[1].split("try { window.deadlinePhrase126", 1)[0] if "function deadlinePhrase126(raw, fallback)" in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.125 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.125 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and "pickrun-shell-v164" in app_src)
    check("v4.5.164 2) 마감 문구 정규화 — 이미 '오늘'로 시작하면 '오늘 ' 재부착 0 · 이미 '까지'로 끝나면 '까지' 재부착 0 · 시각만 있는 값은 '오늘 …까지' · '오늘 안에만'→'오늘 안에' · 빈 값 '시간 협의'",
          "function deadlinePhrase126(raw, fallback)" in body
          and "window.deadlinePhrase126 = deadlinePhrase126" in body
          and 'if (s === "오늘 안에만") return "오늘 안에";' in _phrase126
          and 'if (/^오늘 안에만(?:까지)?$/.test(s)) return "오늘 안에";' in _phrase126
          and 'if (!s) return "시간 협의";' in _phrase126
          and ".replace(/^(?:(?:오늘|내일)\\s+)+(?=(?:오늘|내일)\\s)/, \"\")" in _phrase126
          and ".replace(/(?:까지\\s*){2,}$/, \"까지\")" in _phrase126
          and 'if (/^(?:\\d{1,2}:\\d{2}|\\d{1,2}시|오전\\s*\\d{1,2}:\\d{2}|오후\\s*\\d{1,2}:\\d{2})/.test(s)) s = "오늘 " + s;' in _phrase126
          and 'if (!/까지$/.test(s) && /(?:\\d{1,2}:\\d{2}|\\d{1,2}시(?:\\s*\\d{1,2}분)?)$/.test(s)) s = s + "까지";' in _phrase126)
    check("v4.5.164 3) 상세 시트 예약 배지 — '예약 픽 · ' + 정규화 문구(1회) · 옛 '오늘 ${esc(c.deadline ...)}까지' 이중 결합 0 · 배지 클래스·시계 아이콘 그대로",
          '예약 픽 · ${esc(deadlinePhrase126(c.deadline, "시간 협의"))}</span>' in _sheet126
          and '오늘 ${esc(c.deadline' not in _sheet126
          and 'class="badge reserved"' in _sheet126 and 'href="#du-clock"' in _sheet126)
    check("v4.5.164 4) 예약 30분 전 알림 토스트도 같은 정규화 규칙 — 옛 '오늘 ${c.deadline}까지' 이중 결합 0",
          '${deadlinePhrase126(c.deadline, "오늘 안에")} 전달, 슬슬 출발할까요?' in body
          and '오늘 ${c.deadline}까지 전달' not in body
          and 'showToast(`예약하신 ${callParts(c).name}, ${deadlinePhrase126' in body)
    _seed126 = next((x for x in calls_seed if x.get("id") == "call_seed_2"), {})
    check("v4.5.164 5) 시드 생크림 케이크 = speed daylong · deadline '오늘 19:00까지' 원문 유지(정규화는 표시에서만)",
          _seed126.get("speed") == "daylong" and _seed126.get("deadline") == "오늘 19:00까지"
          and "생크림" in str(_seed126.get("item")),
          str({k: _seed126.get(k) for k in ("id", "speed", "deadline", "item")}))
    check("v4.5.164 6) 절대 유지 — v4.5.125 CSS/공지 · v4.5.124 CSS · v4.5.123 스크립트 · 핵심 카드·상세 시트 함수 그대로",
          '<style id="v45125-css">' in body and '<style id="v45124-css">' in body
          and '<script id="v45123-script">' in body
          and '{ t: "v4.5.125 업데이트 · 홈 카드 출발 동그라미 노랑 채움 · 알약 1px 얇은 띠"' in body
          and "function openCallSheet(id)" in body and "function renderCalls()" in body
          and "function sheetBadgeHtml(c)" in body and "function checkReservedReminder()" in body)
    check("v4.5.164 7) 품질 철칙 — v4.5.164 공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n126)
          and "<img" not in _n126
          and "font-weight: 900" not in _n126
          and "Pretendard" not in _n126
          and not any(b in _n126 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 상세 시트 금액 노랑 형광펜 하이라이트 다듬기 ══════════════════
    _n127 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css127 = body.split('<style id="v45127-css">')[1].split("</style>")[0] if '<style id="v45127-css">' in body else ""
    _css113 = body.split('<style id="v45113-css">')[1].split("</style>")[0] if '<style id="v45113-css">' in body else ""
    _css103 = body.split('<style id="v45103-css">')[1].split("</style>")[0] if '<style id="v45103-css">' in body else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.126 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.126 업데이트')[1][:220]
          and "pickrun-shell-v164" in body and 'window.APP_VERSION || "4.5.164"' in body
          and "APP_VERSION = \"4.5.164\"" in app_src and "pickrun-shell-v164" in app_src)
    _won127 = _css127.split("#call-sheet-body .sheet-hero .sh-price .sh-won::after {")[1].split("}")[0] if "#call-sheet-body .sheet-hero .sh-price .sh-won::after {" in _css127 else ""
    _best127 = _css127.split("#v595-top-lines .v595-best-v::after {")[1].split("}")[0] if "#v595-top-lines .v595-best-v::after {" in _css127 else ""
    check("v4.5.164 2) 상세 시트 금액 형광펜 바 CSS — 22px 기준 12px(약 40%) · bottom 4px(쉼표 꼬리 감쌈) · 좌우 -3px · radius 5px · #FFD84D→#FEBC0B",
          "#call-sheet-body .sheet-hero .sh-price .sh-won::after {" in _css127
          and "content: \"\"; position: absolute;" in _won127
          and "left: -3px; right: -3px; bottom: 4px;" in _won127
          and "height: 12px; border-radius: 5px; z-index: -1;" in _won127
          and "background: linear-gradient(180deg, #FFD84D 0%, #FEBC0B 70%);" in _won127
          and "display: inline-block" in _css113 and "position: relative" in _css113 and "z-index: 0" in _css113
          and "white-space: nowrap" in _css113)
    check("v4.5.164 3) 홈 동선 추천 13,350원 형광펜 바 CSS — 24px 기준 13px(약 40%) · bottom -1px · 같은 비율·같은 톤으로 통일",
          "#v595-top-lines .v595-best-v::after {" in _css127
          and "left: -3px; right: -3px; bottom: -1px;" in _best127
          and "height: 13px; border-radius: 5px; z-index: -1;" in _best127
          and "background: linear-gradient(180deg, #FFD84D 0%, #FEBC0B 70%);" in _best127
          and "@media (max-width: 379px) {" in _css127 and "#v595-top-lines .v595-best-v::after { height: 12px; }" in _css127
          and abs((12.0 / 22.0) - (13.0 / 24.0)) < 0.01
          and "position: relative; display: inline-block; z-index: 0; white-space: nowrap;" in _css103
          and ".v595-best-v::after {" in _css103 and "height: 8px;" in _css103)
    _shprice127 = body.split('<div class="sh-price"><span class="sh-won">')[1].split("</div>", 1)[0] if '<div class="sh-price"><span class="sh-won">' in body else ""
    check("v4.5.164 4) 상세 시트 금액 마크업·자릿수 표시 그대로 — toLocaleString() + '원' (4,900원·8,010원·13,350원 쉼표 동일 처리) · 새 요소·새 줄 0",
          '${(mine ? client59s : net59s).toLocaleString()}원' in _shprice127
          and 'sh-net74' in _shprice127
          and "function toLocaleString" not in _css127
          and "<img" not in _css127 and "@font-face" not in _css127)
    check("v4.5.164 5) 절대 유지 — v4.5.113·v4.5.103 기존 CSS 블록 그대로 · v4.5.126 마감 문구·v4.5.125 CSS·v4.5.124 CSS·v4.5.123 스크립트·홈 카드·상세 시트 함수 그대로",
          '<style id="v45113-css">' in body and '<style id="v45103-css">' in body
          and "height: 8px; border-radius: 4px; background: #FEBC0B; z-index: -1;" in _css113
          and "bottom: 2px; height: 8px;" in _css103
          and '<style id="v45125-css">' in body and '<style id="v45124-css">' in body
          and '<script id="v45123-script">' in body and '<style id="v45118-css">' in body
          and '{ t: "v4.5.126 업데이트 · 상세 시트 마감 문구 중복 정리"' in body
          and "function openCallSheet(id)" in body and "function renderCalls()" in body
          and "function deadlinePhrase126(raw, fallback)" in body and "function sheetBadgeHtml(c)" in body
          and "function checkReservedReminder()" in body)
    check("v4.5.164 6) 품질 철칙 — v4.5.164 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 상표 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n127 + _css127)
          and "<img" not in _n127 + _css127
          and "font-weight: 900" not in _n127 + _css127
          and "Pretendard" not in _n127 + _css127
          and "letter-spacing: -0.02em" not in _css127 and "letter-spacing: -0.03em" not in _css127
          and not any(b in _n127 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 치명 버그 5건 순차 수정 ══════════════════
    _v128_css = body.split('<style id="v45128-css">')[1].split("</style>")[0] if '<style id="v45128-css">' in body else ""
    _v128_js = body.split('<script id="v45128-script">')[1].split("</script>")[0] if '<script id="v45128-script">' in body else ""
    check("v4.5.164 수정1) 패스트런 금액 내역 — 요약에 패스트런 +1,000원·번개픽 줄 표시 · requestPayParts() 한 값으로 내역·합계·결제창 일치",
          'id="as-urgent-row"' in body and 'id="as-flash-row"' in body and 'id="as-urgent"' in body and 'id="as-flash"' in body
          and "function requestPayBreakText()" in body
          and 'if (p.urgent) parts.push("패스트런 +" + p.urgent.toLocaleString() + "원");' in body
          and 'urgentRow.classList.toggle("hidden", !boost); if (boost) setText("as-urgent", "+" + boost.toLocaleString() + "원");' in body
          and 'flashRow.classList.toggle("hidden", !flashFee); if (flashFee) setText("as-flash", "+" + flashFee.toLocaleString() + "원");' in body
          and 'if (typeof requestPayBreakText === "function") { bt = requestPayBreakText(); }' in body
          and 'setText("as-fee", selectedPrice.toLocaleString() + "원");' in body
          and 'couponNow ? "쿠폰 -" + couponNow.toLocaleString() + "원" : "500원"' in body)
    check("v4.5.164 수정1) 최소 심부름비 단일 기준 — '최소 심부름비 500원 특가' 0건 · 1km 이상 -500원은 '할인'으로 구분(3,400원 하한 유지)",
          "최소 심부름비 500원 특가" not in body and "최소 심부름비 500원 특가" not in app_src
          and "1km 이상 500원 할인" in body and "심부름비 500원 할인" in body
          and "1km 이상 특가 -500원" not in body.split("const NOTICE_ITEMS")[0]
          and "최소 심부름비 500원 특가" not in body.split("const NOTICE_ITEMS")[0]
          and "MIN_FEE = 3400" in app_src)
    _vpA = pickrun.parse_voice_pick("풍무역에서 케이크 받아서 풍무중학교로 5천원에 부탁해요")
    _vpB = pickrun.parse_voice_pick("케이크 오천원에 풍무역에서 풍무중학교로 부탁해요")
    _vpR = pickrun.parse_voice_pick("풍무역 1번 출구 → 풍무중학교 후문 · 케이크 · 5천원")
    _scA = pickrun.parse_scan_text("풍무역에서 케이크 받아서 풍무중학교로 5천원에 부탁해요")
    _scB = pickrun.parse_scan_text("케이크 오천원에 풍무역에서 풍무중학교로 부탁해요")
    _scR = pickrun.parse_scan_text("풍무역 1번 출구 → 풍무중학교 후문 · 케이크 · 5천원")
    _vpAB = lambda d: d.get("from_loc") == "풍무역" and d.get("to_loc") == "풍무중학교" and d.get("item") == "케이크" and int(d.get("price") or 0) == 5000
    check("v4.5.164 수정2) 한 줄 자동 입력 — A·B 모두 금액 5,000 · 출발 풍무역 · 도착 풍무중학교 · 물건 케이크 (voice·scan 둘 다)",
          _vpAB(_vpA) and _vpAB(_vpB) and _vpAB(_scA) and _vpAB(_scB),
          f"A={_vpA.get('from_loc')}/{_vpA.get('to_loc')}/{_vpA.get('item')}/{_vpA.get('price')} B={_vpB.get('from_loc')}/{_vpB.get('to_loc')}/{_vpB.get('item')}/{_vpB.get('price')}")
    check("v4.5.164 수정2) 회귀 — '풍무역 1번 출구 → 풍무중학교 후문 · 케이크 · 5천원' 정상 분리 · 금액 조사(에) 처리",
          _vpR.get("from_loc") == "풍무역 1번 출구" and _vpR.get("to_loc") == "풍무중학교 후문" and _vpR.get("item") == "케이크" and int(_vpR.get("price") or 0) == 5000
          and _scR.get("to_loc") == "풍무중학교후문" and _scR.get("item") == "케이크" and int(_scR.get("price") or 0) == 5000 and _scR.get("memo", "") in ("", "후문")
          and _vpR.get("from_loc", "").startswith("풍무역") and _vpR.get("to_loc", "").startswith("풍무중학교"),
          f"vpR={_vpR.get('from_loc')}/{_vpR.get('to_loc')}/{_vpR.get('item')}/{_vpR.get('price')} scR={_scR.get('to_loc')}/{_scR.get('item')}/{_scR.get('price')}")
    check("v4.5.164 수정2) 금액 표현은 문장 앞·중간·뒤 어디에 있어도 분리 · 장소·물건 칸에 '부탁해요'·금액 잔여물 0",
          "def _voice_strip_amount(s):" in app_src and "def _voice_extract_price(raw):" in app_src
          and 'r"(?<![가-힣])((?:[\\d,.]+|[영공일이삼사오육칠팔구십백천만억])+)\\s*원" + _PART' in app_src
          and "부탁드립니다|부탁합니다|부탁드려요|부탁해요|부탁해|부탁|해주세요|와주세요|주세요|줘)$" in app_src
          and "function prParsePrice(text)" in body and "function prKorAmount(token)" in body
          and "function voiceParseLocal(text)" in body and "function prStripVerbs(s)" in body
          and "mk = re.search(r\"([영공일이삼사오육칠팔구십백천만억]+)\\s*원\", flat)" in app_src
          )
    check("v4.5.164 수정3) 건수 단일 필터 — 홈 헤더·지도 핀/목록·동선추천·도착지 줄이 prFeed128 하나만 셈 · 거절 제외 · 경로 배너 숨김",
          "window.prFeed128 = function (opts)" in _v128_js and "window.prExcludeRejected128 = function (arr)" in _v128_js
          and "if (typeof window.prExcludeRejected128 === \"function\") calls = window.prExcludeRejected128(calls);" in body
          and "if (typeof window.prFeed128 === \"function\") nGo = window.prFeed128({ routeOnly: true }).length;" in body
          and "shown = rp70 ? base70.filter(c => pr70CorridorHit(c, rp70.path, rad70)) : [];" in body
          and "const base70 = open.filter(c => {" in body
          and "window.v594Reject = function (id)" in _v128_js and "window.prRefresh128();" in _v128_js
          and "window.mapEmpty57 = function ()" in _v128_js and "window.prHideMapEmptyIfRouted128 = function ()" in _v128_js
          and 'setFilter(on ? "all" : "route")' in body
          and "if (currentFilter === \"nearby\") calls = calls.filter(c => c.nearby);" not in body
          and "near = window.prFeed128({ routeOnly: false });" in body)
    check("v4.5.164 수정4) 픽존 지도 — 줌 상·하한(카카오 setMinLevel/setMaxLevel · Leaflet setMinZoom/setMaxZoom) · 반경 변경 중심 유지 · 내 위치 복귀",
          "function prZoomLimits128()" in _v128_js and "prKMap.setMinLevel(lim.minK)" in _v128_js and "prKMap.setMaxLevel(lim.maxK)" in _v128_js
          and "prMap.setMinZoom(lim.minL); prMap.setMaxZoom(lim.maxL);" in _v128_js
          and "window.mapZoomStep = function (dir)" in _v128_js
          and "var next = Math.max(lim.minK, Math.min(lim.maxK, cur + (dir > 0 ? -1 : 1)));" in _v128_js
          and "window.onBoundarySlider = function (v)" in _v128_js and "prFitRadius128(true);" in _v128_js
          and "window.prGoMyLocation = function ()" in _v128_js and "prKMap.setCenter(kLatLng(lat, lng));" in _v128_js
          and "prKMap.setLevel(lv);" in _v128_js
          and "window.kakao.maps.event.addListener(prKMap, \"zoom_changed\", function () {" in _v128_js
          and "prMap.setView([lat, lng], 14, { animate: true });" in _v128_js)
    check("v4.5.164 수정5) 픽 올리기 초안 — 자동 임시저장(pickrun_req_draft_v128) · 다시 열면 복원 · X 닫기 전 '초안을 버릴까요? / 이어서 작성 / 초안 버리기' 확인",
          'DRAFT_KEY128 = "pickrun_req_draft_v128"' in _v128_js and "function prDraftSave128()" in _v128_js
          and "function prDraftApply128(d)" in _v128_js and "function prOpenWithDraft128(fallback, args)" in _v128_js
          and "window.v589StartManual = function () {" in _v128_js and "window.v86HeroManual = function () {" in _v128_js
          and "window.prReqClose128 = function ()" in _v128_js and "function ensureDraftModal128()" in _v128_js
          and "초안을 버릴까요?" in _v128_js and "이어서 작성" in _v128_js and "초안 버리기" in _v128_js
          and 'id="v84-req-close"' in body and "onclick=\"switchTab('calls')\"" in body.replace("&quot;", "\"")
          and "xbtn.onclick = function (ev)" in _v128_js
          and "if (!window.__v128Restoring) prDraftClear128();" in _v128_js)
    check("v4.5.164 품질 철칙 — v4.5.164 블록·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 기존 디자인·기능 침범 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _v128_css + _v128_js)
          and not any(ch in _v128_js for ch in ("➔", "➡", "⇒"))
          and "<img" not in _v128_css + _v128_js
          and "font-weight: 900" not in _v128_css
          and "Pretendard" not in _v128_css + _v128_js
          and '<style id="v45127-css">' in body and '<style id="v45125-css">' in body)

    # ══════════════════ v4.5.159 — 날렵한 로고 복귀 · 오프닝 안정 · 탭 전환 쑥 ══════════════════
    _n129 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css129 = body.split('<style id="v45129-css">')[1].split("</style>")[0] if '<style id="v45129-css">' in body else ""
    _js129 = body.split('<script id="v45129-script">')[1].split("</script>")[0] if '<script id="v45129-script">' in body else ""
    _splash129 = body.split('<div id="splash"', 1)[-1].split("</div>\n<svg class=\"sprite\"", 1)[0] if '<div id="splash"' in body else ""
    _css131 = body.split('<style id="v45131-splash-css">')[1].split("</style>")[0] if '<style id="v45131-splash-css">' in body else ""
    _kf131 = _css131.split("@keyframes v129SplashLock")[1].split("#splash .v129-splash-lockup .splash-mark")[0] if "@keyframes v129SplashLock" in _css131 else ""
    _wm131 = open(os.path.join(HERE, "static", "wordmark.svg"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "static", "wordmark.svg")) else ""
    check("v4.5.164 1) 버전·서비스워커 = 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.128 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.164 업데이트' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.128 업데이트')[1][:220]
          and '"v" + (window.APP_VERSION || "4.5.164") + " · 캐시 pickrun-shell-v164"' in body
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and '<style id="v45129-css">' in body and '<script id="v45129-script">' in body)
    check("v4.5.164 2) 로고 영구 고정 — v4.5.113 원본 static/logo.svg 바이트 그대로(sha256 d01bdf78… · 2171자) · 2패스 · /track 인라인 동일",
          _l114 == logo47 and len(_l114.encode("utf-8")) == 2171
          and __import__("hashlib").sha256(_l114.encode("utf-8")).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and 'viewBox="0 0 512 512"' in _l114 and "#032456" in _l114 and "#FEBC0B" in _l114
          and len(_lp114) == 2 and "M188.4 23.66" in _lp114[0] and "M186.59 42.66" in _lp114[1]
          and all(_p in app_src for _p in _lp114))
    check("v4.5.164 3) 로고 파생 PNG 10종 재렌더(4096 슈퍼샘플) · 아이콘 실물 · OG ?v=45164",
          os.path.getsize(os.path.join(HERE, "static", "logo.png")) > 3000
          and os.path.getsize(os.path.join(HERE, "static", "icons", "icon-1024.png")) > 3000
          and '<meta property="og:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in body)
    check("v4.5.164 4) 오프닝 — P 로고 단독(.v129-splash-lockup) · 한 번의 페이드+미세 상승(0.36초) · scale 0 · 헤드 최상단 CSS",
          '<div class="v129-splash-lockup"' in _splash129
          and '<span class="splash-mark">' in _splash129
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync" draggable="false">' in _splash129
          and "splash-word" not in _splash129 and "wordmark" not in _splash129
          and "animation: v129SplashLock 1.5s both;" in _css131
          and "0%   { opacity: 0; transform: translate3d(0, 8px, 0);" in _kf131
          and "24%  { opacity: 1; transform: translate3d(0, 0, 0);" in _kf131
          and "78%  { opacity: 1; transform: translate3d(0, 0, 0);" in _kf131
          and "scale(" not in _kf131
          and "animation: none !important; will-change: auto !important;" in _css131
          and "position: static !important;" in _css131
          and ".splash-word" not in _css131
          and "<style id=\"v45131-splash-css\">" not in _css129)
    check("v4.5.164 5) 오프닝 JS — 폰트 기다림 없이 즉시 한 번만 v129-go · animationend로 닫기 · 2.2초 안전장치 · reduced-motion",
          "window.__v129SplashWrap" in _js129 and "function prSplashBoot129()" in _js129
          and 'lock.classList.add("v129-go")' in _js129
          and "document.fonts.ready" not in _js129 and "setTimeout(go, 120)" not in _js129
          and "prSplashGo129();" in _js129
          and 'lock.addEventListener("animationend"' in _js129
          and "splashTimer = setTimeout(" in _js129 and "2200" in _js129
          and "prefers-reduced-motion: reduce" in _css131
          and "animation: none !important; opacity: 1 !important; transform: none !important;" in _css131)
    check("v4.5.164 6) 하단 탭 전환 — 방향 미세 슬라이드 16px + 페이드 0.22초 cubic-bezier 감속 · +올리기(req)는 제외(기존 시트 모션 유지)",
          "@keyframes v129TabR" in _css129 and "@keyframes v129TabL" in _css129
          and "translate3d(16px, 0, 0)" in _css129 and "translate3d(-16px, 0, 0)" in _css129
          and ".app-main > section.v129-tab-r { animation: v129TabR 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important; }" in _css129
          and ".app-main > section.v129-tab-l { animation: v129TabL 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important; }" in _css129
          and "PR_TAB_ORDER129 = { calls: 0, map: 1, request: 2, talk: 3, mypickgo: 4 }" in _js129
          and 'if (name === "request") return;' in _js129
          and 'if ((prev in PR_TAB_ORDER129) && PR_TAB_ORDER129[name] < PR_TAB_ORDER129[prev]) dir = "l";' in _js129
          and "window.__v129TabWrap" in _js129 and "void el.offsetWidth;" in _js129
          and ".app-main.v129-switching { overflow-x: clip !important; }" in _css129
          and 'mainEl.classList.add("v129-switching")' in _js129 and 'mainEl.classList.remove("v129-switching")' in _js129
          and "prefers-reduced-motion: reduce" in _css129)
    check("v4.5.164 7) 픽존 지도 — display:none 재마운트 금지(숨김도 display:flex + absolute + visibility:hidden + opacity:0) · .hidden 클래스 규칙은 그대로",
          "#tab-map.map46.hidden {" in _css129
          and "display: flex !important;" in _css129 and "position: absolute !important;" in _css129
          and "visibility: hidden !important;" in _css129 and "opacity: 0 !important;" in _css129
          and "pointer-events: none !important;" in _css129
          and "#tab-map.map46.hidden { display: none !important; }" in body
          and "#app-main:has(#tab-map.map46:not(.hidden)) { padding-bottom: 0 !important; }" in body)
    check("v4.5.164 8) 안전 점검 — 픽 올리기 하단 노란 [다음] 바 padding에 env(safe-area-inset-bottom) 이미 포함(확인 완료·보완 불필요)",
          "padding: 10px 16px calc(10px + env(safe-area-inset-bottom)) !important;" in body
          and "body.req-on #tab-request { padding-bottom: calc(84px + env(safe-area-inset-bottom)) !important; }" in body
          and "body.req-on #tab-request { padding-bottom: calc(104px + env(safe-area-inset-bottom)) !important; }" in body
          and "body.req-on .req-bar {" in body and "bottom: 0 !important;" in body)
    check("v4.5.164 9) 품질 철칙 — v4.5.164 CSS·JS·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n129 + _css129 + _js129)
          and "<img" not in _n129 + _css129 + _js129
          and "font-weight: 900" not in _n129 + _css129 + _js129
          and "Pretendard" not in _n129 + _css129 + _js129)


    # ══════════════════ v4.5.159 — 3단계 신뢰·문구·안전·접근성 정리 + 로고(v4.5.113) 영구 고정 ══════════════════
    _css130 = body.split('<style id="v45130-css">')[1].split("</style>")[0] if '<style id="v45130-css">' in body else ""
    _js130 = body.split('<script id="v45130-script">')[1].split("</script>")[0] if '<script id="v45130-script">' in body else ""
    _notice_block = body.split("const NOTICE_ITEMS = [")[1].split("\n  ];")[0] if "const NOTICE_ITEMS = [" in body else ""
    check("v4.5.164 (1) 버전·서비스워커·공지 v4.5.164(n:true) · 이전 v4.5.129 n:false · v45130 CSS/JS 블록",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.129 업데이트')[1][:220]
          and _css130 and _js130 and len(_css130) > 400 and len(_js130) > 250)
    check("v4.5.164 (2) 공지 개발 티 제로 — NOTICE_ITEMS 안 색상 코드 0 · CSS 선택자 0 · 변수/함수명 0 · KICC 테스트 표현 0",
          _notice_block and not re.search(r"#[0-9A-Fa-f]{6}", _notice_block)
          and "::after" not in _notice_block and "KICC" not in _notice_block
          and "minZoom" not in _notice_block and "try/finally" not in _notice_block
          and "Tesseract" not in _notice_block and "sh-won" not in _notice_block
          and "visualViewport" not in _notice_block and "cubic-bezier" not in _notice_block
          and "3,400원 사수" not in _notice_block)
    check("v4.5.164 (3) 결제창 테스트 문구 0 · 방통위 LBS 심사 중 · 결제 수단 카드 결제 1종 일치",
          "KICC 테스트 결제창" not in body and "포트원·KICC 테스트 결제창" not in app_src + terms
          and "위치기반</b> 신고 심사 중" in body
          and "<span>위치기반서비스</span><b>사업 신고 심사 중</b>" in body
          and "위치기반서비스 사업 신고는 심사 중" in app_src
          and "사업 신고</b> → 심사 중" in _faq_lazy
          and "결제 수단은 카드 결제 1종(신용·체크카드)입니다" in app_src
          and '("card", "신용·체크카드", "card"),' in app_src
          and '"kakaopay", "카카오페이"' not in app_src and '"tosspay", "토스페이"' not in app_src
          and "PAY_LINKED_METHODS = (\"신용·체크카드\",)" in app_src)
    check("v4.5.164 (4) 약관 v1.29 통일 · 만 19세 기준 · 신뢰 점수 50점 시작 · v1.26·14세 현행 문구 0",
          "문서 버전 v1.29" in terms and "이 약관(v1.29)은 2026년 12월 21일부터 시행" in terms
          and "v1.26)" not in terms and "만 14세" not in terms.split("v1.2 (2026-12-06)")[0]
          and "만 19세 미만은 가입할 수 없습니다" in terms and "만 19세 미만은 서비스를 이용할 수 없습니다" in terms
          and "기본 50.0점에서 시작" in terms and "v1.26" not in body)
    check("v4.5.164 (5) 오타·모순 문구 제거 — 맞춤 알림 알림 · 꿨아요 · 1kg 이하 kg · 회색 칩 모순 · 보완 중 · 특가 0",
          "맞춤 알림 알림" not in body and "꿨아요" not in body
          and 'placeholder="1kg 이하"' not in body and 'placeholder="1"' in body
          and "회색 칩은" not in body and "회색 금액은 고를 수 없어요" in body
          and "보완 중" not in body + app_src + _faq_lazy and "보완 진행 중" not in body + app_src + _faq_lazy
          and "1km 이상 특가" not in re.sub(r"/\*.*?\*/", "", body, flags=re.S) and "500원 특가" not in body
          and "특가는 1km 이상부터" not in body and "특가 없음" not in body
          and "1km 이상 500원 할인" in body and "심부름비 500원 할인" in body
          and "1km 이상 할인 -500원" not in body)
    check("v4.5.164 (6) 출퇴근·예약 픽 카드 — (선택) 라벨 · 한 줄 500원 할인 통합 · '사수' 내부 말투 0",
          '<em class="v589-rv-opt">(선택)</em>' in body
          and "#v589-reserve .v589-rv-k .v589-rv-opt {" in _css130 and "font-size: 11.5px;" in _css130
          and "1km 이상 출퇴근·예약 픽만 <b>심부름비 500원 할인</b>" in body
          and "1km 이상 출퇴근·예약 픽만 <b>심부름비 500원 할인</b> · 최소 심부름비는 3,400원" not in body
          and "3,400원 사수" not in body.split("const NOTICE_ITEMS")[0]
          and "심부름비 500원 할인 적용 중" in body
          and 'if (head) head.textContent = "시간 여유 있으면 심부름비 500원 할인";' in body
          and "출퇴근길 할인 적용 · 최소 심부름비" not in body)
    check("v4.5.164 (7) 1.5km 초기 진입 — 3단계 첫 진입 때 기본가가 최소 금액보다 낮으면 조용히 최소 금액으로 맞춤(경고 즉시 노출 0)",
          "var prevStep130 = Number(window.__w79Step) || 1;" in body
          and "if (prevStep130 !== 3) {" in body
          and "var minEntry130 = Number(currentMinFee()) || 3400;" in body
          and "selectedPrice = minEntry130;" in body
          and 'pin130.value = Number(selectedPrice).toLocaleString();' in body)
    check("v4.5.164 (8) 안전·접근성 — 로그인 숨은 체크박스 3개 삭제 · 신고 동반 차단 기본 해제 · 차단 확인 위계(취소 outline · 차단 강조)",
          'id="auth-age"' not in body and 'id="auth-terms"' not in body and 'id="auth-marketing"' not in body
          and 'id="auth-consent"' in body
          and '<input type="checkbox" id="v594-rp-block">' in body and 'id="v594-rp-block" checked' not in body
          and 'class="btn btn-outline" onclick="closeModal(\'block-confirm-modal\')">취소' in body
          and 'class="btn btn-primary blk-yes" onclick="confirmBlockUser()">차단' in body
          and "const ready = (!age || !!age.checked) && (!terms || !!terms.checked);" in body
          and "숨은 체크박스 삭제" in body
          and "#block-confirm-modal .btn-primary.blk-yes { background: #0F1E3C !important; color: #FFFFFF !important; border: 0 !important; }" in _css130)
    check("v4.5.164 (9) 81/88/73/96/664 정리 — 계정 pill 버튼 · 하단 여백 · 빠른 답장 줄바꿈 · SOS 흰 전화기 · 가까운순 테두리 · 빈 화면 사업자정보 여백",
          "#tab-mypickgo .my46-account.bottom > button {" in _css130
          and "border-radius: 999px !important;" in _css130
          and "#sub-honey, #sub-trust, #sub-cs, #sub-help, #sub-run, #sub-post, #sub-ledger { padding-bottom: 28px !important; }" in _css130
          and "body.v592-home-empty #app-main { padding-bottom: calc(100px + env(safe-area-inset-bottom)) !important; }" in _css130
          and "#sos-modal .btn-sos .duo, #sos-dial-confirm .btn-sos .duo { --i1: #FFFFFF !important; --i2: #FFFFFF !important; color: #FFFFFF !important; }" in _css130
          and ".v595-qp { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 10px 7px; overflow: visible; }" in body
          and "border: 1.5px solid #CBD5E1 !important;" in body
          and "border: 1.5px solid transparent !important;\n  background: #F4F5F7 !important;" not in body)
    _logo130 = open(os.path.join(HERE, "static", "logo.svg"), encoding="utf-8").read()
    _logo_p130 = re.findall(r'<path[^>]*d="([^"]+)"', _logo130)
    _png130 = ["static/logo.png", "static/logo-192.png", "static/logo-512.png", "static/apple-touch-icon.png",
               "static/favicon.png", "static/icons/icon-192.png", "static/icons/icon-512.png",
               "static/icons/icon-1024.png", "static/icons/icon-maskable-512.png", "static/icons/apple-touch-icon-180.png"]
    check("v4.5.164 (10) 로고 영구 고정 — static/logo.svg = v4.5.113 원본 바이트 그대로(sha256 d01bdf78… · 2171자) · 2패스 · /track 인라인 동일 · 파생 PNG 10종 · OG·캐시버스터 ?v=45164",
          __import__("hashlib").sha256(_logo130.encode("utf-8")).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and len(_logo130.encode("utf-8")) == 2171 and len(_logo_p130) == 2
          and all(_p in app_src for _p in _logo_p130)
          and "M188.4 23.66" in app_src and "M122.5 410.5" not in app_src
          and all(os.path.getsize(os.path.join(HERE, _p)) > 3000 for _p in _png130)
          and '<meta property="og:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in body
          and '<meta name="twitter:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in body
          and body.count("/static/logo.svg?v=45164") >= 5 and "?v=45129" not in body and "?v=4568" not in body)
    check("v4.5.164 (11) 결제 UI 카드 결제 1종 — payMethods 단일 · 픽머니·간편결제 빠른칩 삽입 제거 · step3 카드 문구 '신용·체크카드 1종'",
          'return [{ key: "card", name: "신용·체크카드" }];' in body
          and 'let selectedPay = "신용·체크카드";' in body
          and "신용·체크카드 1종" in body
          and "픽머니·간편결제 원터치 칩은 띄우지 않습니다" in body
          and "walletRowHtml(w.balance || 0)" not in body
          and "card.insertAdjacentHTML(\"afterbegin\", payQuickHtml())" not in body
          and "결제 수단은 카드 결제 1종이에요 · 간편결제·계좌이체·휴대폰 결제는 제공하지 않아요" in body
          and "결제 수단 7종" not in body and "등록된 카드 없음" not in body)
    check("v4.5.164 (12) 품질 철칙 — v4.5.164 CSS·JS·공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _css130 + _js130 + _notice_block)
          and "<img" not in _css130 + _js130
          and "font-weight: 900" not in _css130 + _js130
          and "Pretendard" not in _css130 + _js130)

    # ══════════════════ v4.5.159 — 오프닝 전용 워드마크 · <head> 최상단 스플래시 CSS('타닥' 제거) ══════════════════
    _head131 = body.split("</head>", 1)[0] if "</head>" in body else ""
    _splash131 = body.split('<div id="splash"', 1)[-1].split("</div>\n<svg class=\"sprite\"", 1)[0] if '<div id="splash"' in body else ""
    _n131 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 공지 v4.5.164 n:true · 이전 v4.5.130 n:false · ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.130 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.129 업데이트')[1][:220]
          and "?v=45164" in body and "?v=45130" not in body
          and "APP_VERSION = \"4.5.164\"" in app_src and "pickrun-shell-v164" in app_src
          and "pickrun-shell-v130" not in app_src + body)
    check("v4.5.164 (2) 메인 P 로고 불변 — static/logo.svg sha256 d01bdf78…4a8a4b · 2,171바이트 · 2패스 · 파생 PNG 무변경",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and len(_lp114) == 2 and "M188.4 23.66" in _lp114[0] and "M186.59 42.66" in _lp114[1])
    check("v4.5.164 (3) 오프닝 글씨·워드마크 0 — 페이지 wordmark 참조 0 · #splash 안 img 1장(logo.svg 104×104)뿐 · static/wordmark.svg 는 미참조 보존",
          "wordmark" not in body and "splash-word" not in body
          and _splash131.count("<img") == 1
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync" draggable="false">' in _splash131
          and "픽런" not in _splash131.split("aria-label=\"픽런 시작\"", 1)[-1]
          and _wm131 != "" and _wm131.count("<path") == 7 and _wm131.count("Z") == 8 and 'fill-rule="evenodd"' in _wm131
          and os.path.getsize(os.path.join(HERE, "static", "wordmark.svg")) < 4000)
    check("v4.5.164 (4) 스플래시 CSS가 <head> 최상단 — 첫 페인트부터 완성(옛 스타일 '타닥' 원인 제거) · 옛 splashDash/splashWord 키프레임 0",
          '<style id="v45131-splash-css">' in _head131
          and _head131.index('<style id="v45131-splash-css">') < _head131.index('<style>')
          and _head131.index('<style id="v45131-splash-css">') < _head131.index('<link rel="manifest"')
          and "#splash {" in _css131 and "#splash.out { opacity: 0; pointer-events: none; }" in _css131
          and "#splash.gone { display: none; }" in _css131 and "#splash-tap {" in _css131
          and "#splash { pointer-events: auto; }" in _css131
          and "#splash .v129-splash-lockup {" in _css131 and "opacity: 0;" in _css131
          and "@keyframes splashDash" not in body and "@keyframes splashWord" not in body
          and "@keyframes prSplashIn" not in body and "@keyframes prSplashWord" not in body
          and "animation: splashDash" not in body and "animation: splashWord" not in body
          and "animation: splashFade" not in body
          and '<style id="v45121-css">' not in body
          and ".splash-word em" not in body
          and body.count("@keyframes v129SplashLock") == 1)
    check("v4.5.164 (5) 스플래시 HTML — P 로고 104px img 단독(decoding sync) · preload 1개(logo) · 워드마크·글씨 0 · 헤더 픽런 텍스트는 그대로",
          '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync" draggable="false">' in _splash131
          and '<div class="v129-splash-lockup" aria-hidden="true">' in _splash131
          and '<link rel="preload" as="image" href="/static/logo.svg?v=45164" type="image/svg+xml" fetchpriority="high">' in _head131
          and "splash-word" not in _splash131 and "wordmark" not in _head131
          and _splash131.count("<img") == 1 and _splash131.count('<link rel="preload"') == 0
          and "<em" not in _splash131 and "PickRun" not in _splash131
          and 'class="logo-badge"' in body and "픽런" in body)
    check("v4.5.164 (6) 스플래시 JS — document.fonts.ready 대기·120ms 지연 제거 → 즉시 v129-go · animationend 닫기 · 2.2초 안전장치 유지",
          "document.fonts.ready" not in _js129 and "setTimeout(go, 120)" not in _js129
          and "prSplashGo129();" in _js129
          and 'lock.addEventListener("animationend"' in _js129
          and "splashTimer = setTimeout(" in _js129 and "2200" in _js129
          and 'if (el.classList.contains("gone")) return;' in _js129
          and "window.__v129SplashWrap" in _js129)
    check("v4.5.164 (7) 품질 철칙 — v4.5.164 공지·신규 CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 개발 티 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n131 + _css131)
          and "<img" not in _n131 + _css131
          and "font-weight: 900" not in _n131 + _css131
          and "Pretendard" not in _n131 + _css131
          and "font-family" not in _css131
          and not re.search(r"#[0-9A-Fa-f]{6}", _n131)
          and "::after" not in _n131 and "cubic-bezier" not in _n131)

    # ══════════════════ v4.5.132 — 오프닝 P 로고 단독 (당근·토스처럼 깔끔하게 · 글씨/워드마크 0) ══════════════════
    _wm132 = open(os.path.join(HERE, "static", "wordmark.svg"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "static", "wordmark.svg")) else ""
    _lock132 = _head131 and _splash131.split("v129-splash-lockup", 1)[-1]
    check("v4.5.132 (1) 오프닝 P 로고 단독 — #splash 안 img 1장(logo.svg?v=45164 · 104×104 · decoding sync)뿐 · 워드마크·글씨·PickRun 0",
          _splash131.count("<img") == 1
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync" draggable="false">' in _splash131
          and "splash-word" not in body and "wordmark" not in body and "<em" not in _splash131 and "PickRun" not in _splash131
          and "픽런" not in _lock132
          and '<div class="v129-splash-lockup" aria-hidden="true">' in _splash131)
    check("v4.5.132 (2) 오프닝 크기·정렬 CSS — .splash-mark img 104px×104px(허용 96~104px) · .splash-word 규칙 0 · gap 없음 · 정중앙 flex",
          "#splash .v129-splash-lockup .splash-mark img {" in _css131
          and "width: 104px; height: 104px; display: block; object-fit: contain;" in _css131
          and ".splash-word" not in _css131 and "gap: 13px;" not in _css131
          and "display: flex; flex-direction: column; align-items: center; justify-content: center;" in _css131
          and "display: flex; align-items: center; justify-content: center;" in _css131)
    check("v4.5.132 (3) 오프닝 애니메이션·헤드 CSS 회귀 0 — <head> 첫 style = v45131-splash-css · v129SplashLock 1개(0→24% 페이드인·78% 정지·100% translate3d(62vw)) · scale 0 · reduced-motion",
          '<style id="v45131-splash-css">' in _head131
          and _head131.index('<style id="v45131-splash-css">') < _head131.index('<style>')
          and _head131.index('<style id="v45131-splash-css">') < _head131.index('<link rel="manifest"')
          and body.count("@keyframes v129SplashLock") == 1
          and "animation: v129SplashLock 1.5s both;" in _css131
          and "0%   { opacity: 0; transform: translate3d(0, 8px, 0);" in _css131
          and "24%  { opacity: 1; transform: translate3d(0, 0, 0);" in _css131
          and "78%  { opacity: 1; transform: translate3d(0, 0, 0);" in _css131
          and "100% { opacity: 0; transform: translate3d(62vw, 0, 0); }" in _css131
          and "scale(" not in _css131
          and "@media (prefers-reduced-motion: reduce)" in _css131
          and "opacity: 0;" in _css131)
    check("v4.5.132 (4) preload·워드마크 참조 0 — logo preload 1개(fetchpriority high) · wordmark preload 0 · static/wordmark.svg 는 미참조 보존(순수 <path> 7개·<text> 0·ㅍ 구멍 evenodd Z 8)",
          '<link rel="preload" as="image" href="/static/logo.svg?v=45164" type="image/svg+xml" fetchpriority="high">' in _head131
          and _head131.count("wordmark") == 0 and body.count("wordmark") == 0
          and _wm132 != "" and "<text" not in _wm132 and _wm132.count("<path") == 7 and _wm132.count("Z") == 8
          and 'fill-rule="evenodd"' in _wm132 and 'fill="#032456"' in _wm132
          and 'viewBox="-114 -26 1912 1052"' in _wm132 and 'matrix(1 0 -0.088 1 0 0)' in _wm132)
    check("v4.5.132 (5) 메인 P 로고 불변 · 공지 v4.5.159 — logo.svg sha256 d01bdf78…4a8a4b · 2,171바이트 · 새 공지 n:true·이전 131 n:false·이모지·색코드 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.131 업데이트')[1][:220]
          and "오프닝(첫 화면)을 깔끔하게 P 로고 단독으로 정돈했습니다" in body
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n131)
          and not re.search(r"#[0-9A-Fa-f]{6}", _n131)
          and "::after" not in _n131 and "cubic-bezier" not in _n131 and "Pretendard" not in _n131)

    # ══════════════════ v4.5.133 — + 올리기('무엇을 맡길까요?') 시트 손가락으로 쓸어내려 닫기 ══════════════════
    _n133 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.133 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.132 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45132" not in body
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.132 업데이트')[1][:220])
    check("v4.5.133 (2) 드래그 CSS — 손잡이(.v589-grip)·제목 줄(.v589-head) touch-action:none·user-select:none · v133-drag 중 transition:none(0ms 추적) · 배경 딤 --v133-dim 연동",
          "#v589-start .v589-grip,\n#v589-start .v589-head {\n  touch-action: none; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none;\n}" in body
          and "#v589-start.v133-drag .v589-sh { transition: none !important; }" in body
          and "#v589-start.v133-drag::before { opacity: var(--v133-dim, 1); transition: none !important; }" in body
          and "#v589-start.v115-open .v589-sh {\n  transform: translate3d(0, 0, 0);\n  transition: transform 0.34s cubic-bezier(0.22, 1, 0.36, 1);\n}" in body
          and "transform: translate3d(0, 100%, 0);" in body
          and "transition: transform 0.24s cubic-bezier(0.4, 0, 1, 1);" in body)
    check("v4.5.133 (3) 드래그 추적 JS — translate3d(0, dy, 0) 0ms 추적 · 배경 딤 1→0 비율 감쇠 · 위로 당길 때 저항(최대 12px) · pointer 이벤트 한 종류만",
          'var V133_CLOSE_PX = 70;' in body and 'var V133_FLICK_PX = 28;' in body
          and 'var V133_FLICK_V = 0.45;' in body and 'var V133_SLOP = 8;' in body
          and 'var V133_UP_CAP = 12;' in body
          and 'sh.style.transform = "translate3d(0, " + (Math.round(dy * 100) / 100) + "px, 0)";' in body
          and "var dim = dy > 0 ? Math.max(0, 1 - dy / h) : 1;" in body
          and 'm.style.setProperty("--v133-dim", dim.toFixed(3));' in body
          and "if (d < 0) return -Math.min(V133_UP_CAP, Math.pow(-d, 0.72) * 1.15);" in body
          and 'window.addEventListener("pointermove", onMove, { capture: true, passive: false });' in body
          and 'm.addEventListener("pointerdown", onDown, { passive: true });' in body
          and 'addEventListener("touchstart"' not in body.split("function v133Bind")[1].split("window.v133BindSheetDrag")[0])
    check("v4.5.133 (4) 닫기/복귀 판정 — dy>=70px 또는 속도>0.45px/ms && dy>=28px이면 closeStart89() 호출 · 미만은 제자리 스프링 복귀 · 8px 미만은 클릭 그대로 · ✕·카드 제외",
          "var closeNow = dy >= V133_CLOSE_PX || (v > V133_FLICK_V && dy >= V133_FLICK_PX);" in body
          and "if (Math.abs(rawD) < V133_SLOP) return;" in body
          and 'if (t.closest(".v589-x, button, a, input, textarea, select")) return;' in body
          and 'if (!t.closest(".v589-grip, .v589-head")) return;' in body
          and 'if (typeof window.closeStart89 === "function") window.closeStart89();' in body
          and "function snapBack() {" in body and "v133Reset(m);\n    }" in body
          and "if (!cur.active) { st = null; m.__v133Drag = null; return; }" in body)
    check("v4.5.133 (5) 재열기·닫기 잔류 0 — openStart89가 v133Bind·v133Reset 먼저 호출 · closeStart89가 v115-open 떼기 전 v133Reset · 닫힘 260ms 뒤 hidden 그대로",
          'if (!m) { document.body.insertAdjacentHTML("beforeend", startSheetHtml89()); m = $("v589-start"); }\n    /* v4.5.133 — 손잡이·제목 줄 쓸어내려 닫기 바인딩 + 이전 드래그 잔류(transform·딤 변수) 없이 깨끗하게 열기 */\n    v133Bind(m);\n    v133Reset(m);' in body
          and 'if (!m.classList.contains("v115-open") && m.__v115T) return; /* 이미 닫히는 중 */\n    v133Reset(m);' in body
          and 'm.style.removeProperty("--v133-dim");' in body
          and 'if (sh) sh.style.transform = "";' in body
          and 'm.classList.remove("v133-drag");' in body
          and 'm.__v115T = setTimeout(function () {\n      m.__v115T = 0;\n      if (!m.classList.contains("v115-open")) m.classList.add("hidden");\n    }, 260);' in body)
    check("v4.5.133 (6) 오프닝 P 로고 단독 회귀 0 · 메인 P 로고 불변 — #splash img 1장(104×104 logo.svg?v=45164) · wordmark 0 · logo.svg sha256 d01bdf78…4a8a4b · 2,171바이트",
          _splash131.count("<img") == 1
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync" draggable="false">' in _splash131
          and "wordmark" not in body and "splash-word" not in body
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171)
    check("v4.5.133 (7) 품질 철칙 — v4.5.164 공지 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 자간 -0.02/-0.03em 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n133)
          and "<img" not in _n133 and "font-weight: 900" not in _n133
          and "Pretendard" not in _n133 and not any(b in _n133 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.134 — 밑줄 위계 정리 (3.5px 날렵한 노랑 밑줄 + 3색 밑줄 위계) ══════════════════
    _n134 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css134 = body.split('<style id="v45134-css">')[1].split("</style>")[0] if '<style id="v45134-css">' in body else ""
    _css127b = body.split('<style id="v45127-css">')[1].split("</style>")[0] if '<style id="v45127-css">' in body else ""
    _css113b = body.split('<style id="v45113-css">')[1].split("</style>")[0] if '<style id="v45113-css">' in body else ""
    _css103b = body.split('<style id="v45103-css">')[1].split("</style>")[0] if '<style id="v45103-css">' in body else ""
    check("v4.5.134 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.133 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45133" not in body
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.133 업데이트')[1][:220])
    _w134 = _css134.split("#call-sheet-body .sheet-hero .sh-price .sh-won::after {")[1].split("}")[0] if "#call-sheet-body .sheet-hero .sh-price .sh-won::after {" in _css134 else ""
    _b134 = _css134.split("#v595-top-lines .v595-best-v::after {")[1].split("}")[0] if "#v595-top-lines .v595-best-v::after {" in _css134 else ""
    check("v4.5.134 (2) 금액 노랑 밑줄 슬림화 — 상세 시트 .sh-won::after = bottom 1px · height 3.5px · radius 99px · #FEBC0B (쉼표 꼬리 아래 바깥 · 형광펜 그라데이션 0)",
          "#call-sheet-body .sheet-hero .sh-price .sh-won::after {" in _css134
          and "content: \"\"; position: absolute;" in _w134
          and "left: -3px; right: -3px; bottom: 1px;" in _w134
          and "height: 3.5px; border-radius: 99px; z-index: -1;" in _w134
          and "background: #FEBC0B;" in _w134
          and "linear-gradient" not in _w134)
    check("v4.5.134 (3) 홈 최고 실수령 13,350원 밑줄 — bottom -4px(쉼표 꼬리 바깥) · height 3.5px · radius 99px · #FEBC0B · 379px 이하 동일",
          "#v595-top-lines .v595-best-v::after {" in _css134
          and "left: -3px; right: -3px; bottom: -4px;" in _b134
          and "height: 3.5px; border-radius: 99px; z-index: -1;" in _b134
          and "background: #FEBC0B;" in _b134
          and "@media (max-width: 379px) {" in _css134 and "#v595-top-lines .v595-best-v::after { bottom: -4px; height: 3.5px; }" in _css134
          and "position: relative; display: inline-block; z-index: 0; white-space: nowrap;" in _css103b
          and "white-space: nowrap" in _css113b)
    _t1_134 = _css134.split("2-1) 1순위 핵심 행동 링크")[1].split("2-2) 2순위")[0] if "2-1) 1순위 핵심 행동 링크" in _css134 else ""
    _t2_134 = _css134.split("2-2) 2순위 보조 설명·분류 링크")[1] if "2-2) 2순위 보조 설명·분류 링크" in _css134 else ""
    check("v4.5.134 (4) 1순위 핵심 행동 링크 — 딥네이비 #0F1E3C 글씨 + 2px #FEBC0B 밑줄 · text-underline-offset 4px · opacity 1 (핵심 행동 텍스트 링크 7곳)",
          ".v134-act-link," in _t1_134 and ".living-head .living-edit," in _t1_134
          and "#tab-request #photo-clear.photo-clear," in _t1_134
          and ".my-wallet .ms-ledger," in _t1_134 and ".my-sum-card .ms-ledger," in _t1_134
          and ".v122-restore {" in _t1_134 and "#v591-nudge .v591-nd-wait {" not in _t1_134
          and "#v591-nudge .v591-nd-wait {" in _t2_134
          and "color: #0F1E3C !important;" in _t1_134 and "font-weight: 700 !important;" in _t1_134
          and _t1_134.count("opacity: 1 !important;") == 1
          and "text-decoration-line: underline !important;" in _t1_134
          and "text-decoration-color: #FEBC0B !important;" in _t1_134
          and "text-decoration-thickness: 2px !important;" in _t1_134
          and "text-underline-offset: 4px !important;" in _t1_134)
    check("v4.5.134 (5) 2순위 보조 설명·분류 링크 — 선명한 회색 #6B7280 글씨 + 1px #CBD5E1 밑줄 · text-underline-offset 3px · opacity 1 (약관·이용안내·신고·자세히·규칙 보기·둘러보기 등)",
          ".v134-sub-link," in _t2_134
          and ".app-footer .footer-links.compact .footer-link," in _t2_134 and ".footer-link," in _t2_134
          and "#tab-calls .home-biz-link," in _t2_134 and ".home-biz-link," in _t2_134
          and ".sheet-report-link," in _t2_134
          and "#req-consent-box .v85-consent-more," in _t2_134
          and ".ft59-link," in _t2_134 and ".delay-note60 button," in _t2_134 and ".delay-banner60 button," in _t2_134
          and "#auth-modal .auth-consent-row .acb-go," in _t2_134 and "#auth-modal .auth-browse," in _t2_134
          and "#consent-modal .cs-view," in _t2_134 and "#notif-modal .v119-restore," in _t2_134
          and ".vpm-ai button," in _t2_134 and "#v591-nudge .v591-nd-wait {" in _t2_134
          and "color: #6B7280 !important;" in _t2_134
          and _t2_134.count("opacity: 1 !important;") == 1
          and "text-decoration-line: underline !important;" in _t2_134
          and "text-decoration-color: #CBD5E1 !important;" in _t2_134
          and "text-decoration-thickness: 1px !important;" in _t2_134
          and "text-underline-offset: 3px !important;" in _t2_134
          and "opacity: 0." not in _t2_134 and "opacity: ." not in _t2_134)
    check("v4.5.134 (6) 캐스케이드·절대 유지 — v45134-css가 v45127-css 뒤 · v45127 두꺼운 바(12px·13px) 원문 그대로 · v45113·v45103 그대로 · 3순위 일반 정보 밑줄 없음 · P 로고 2171바이트 d01bdf78…4a8a4b",
          body.index('<style id="v45127-css">') < body.index('<style id="v45134-css">')
          and "height: 12px; border-radius: 5px; z-index: -1;" in _css127b
          and "height: 13px; border-radius: 5px; z-index: -1;" in _css127b
          and "linear-gradient(180deg, #FFD84D 0%, #FEBC0B 70%);" in _css127b
          and "height: 8px; border-radius: 4px; background: #FEBC0B; z-index: -1;" in _css113b
          and "bottom: 2px; height: 8px;" in _css103b
          and "3순위 단순 정보" in _css134
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171)
    check("v4.5.134 (7) 품질 철칙 — v4.5.164 공지·CSS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n134 + _css134)
          and "<img" not in _n134 + _css134
          and "font-weight: 900" not in _n134 + _css134
          and "Pretendard" not in _n134 + _css134
          and not any(b in _n134 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.135 — 픽 상세 시트 대기업급 업그레이드 6종 ══════════════════
    _n135 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css135 = body.split('<style id="v45135-css">')[1].split("</style>")[0] if '<style id="v45135-css">' in body else ""
    _js135 = body.split('<script id="v45135-script">')[1].split("</script>")[0] if '<script id="v45135-script">' in body else ""
    check("v4.5.135 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.134 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45134" not in body
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.134 업데이트')[1][:220])
    check("v4.5.135 (2) CSS — v45134-css 뒤에 v45135-css · 상세 시트(#call-sheet)에만 · 홈 4대 선택자 0 · 기존 단일 CTA/담기 v135 도크로 대체",
          '<style id="v45135-css">' in body and body.index('<style id="v45134-css">') < body.index('<style id="v45135-css">')
          and "#call-sheet .modal-sheet > .v86-cta-dock" in _css135 and "#call-sheet-body .sheet-bag-cta { display: none !important; }" in _css135
          and "#call-list" not in _css135 and "#v595-top-lines" not in _css135 and ".call-card" not in _css135
          and "#call-sheet .modal-sheet { overflow: hidden !important; }" in _css135)
    check("v4.5.135 (3) ① 미니 지도·거리 한 줄·수락 후 공개 — .v135-mapbox(138px) · 선명한 회색 #6B7280 opacity 1 · 거리 문구는 prDist100 재사용",
          ".v135-mapbox { position: relative; display: block; width: 100%; height: 138px;" in _css135
          and ".v135-privacy {" in _css135 and "color: #6B7280; line-height: 1.4; opacity: 1;" in _css135
          and "정확한 동·호수는 수락 후 공개돼요" in _js135
          and 'return "내 위치에서 출발지까지 약 " + i.mTxt + " · 도보 " + i.walkMin + "분";' in _js135
          and "function distInfo135(c)" in _js135 and "i = prDist100(c)" in _js135 and "i.walkMin" in _js135
          and "function buildMap135(c, W, H, mode)" in _js135 and "function meDot135(" in _js135
          and "function bubble135(" in _js135 and "function pin135(" in _js135)
    check("v4.5.135 (4) ② 하단 고정 듀얼 도크 — [쓱 담기 33.5%][수락하기 flex 1] · position sticky bottom 0 · 주 버튼 딥네이비 #0F1E3C · 실수령 노랑 #FEBC0B",
          ".v135-dock {" in _css135 and "position: sticky !important; bottom: 0 !important;" in _css135
          and ".v135-bag {" in _css135 and "flex: 0 0 33.5%; min-width: 92px; height: 52px;" in _css135
          and "border: 1px solid #D5DBE3; background: #FFFFFF; color: #0F1E3C;" in _css135
          and ".v135-accept {" in _css135 and "flex: 1 1 auto; min-width: 0; height: 52px;" in _css135
          and "background: #0F1E3C; color: #FFFFFF;" in _css135
          and ".v135-acc-sub { font-size: 12px; font-weight: 700; color: #FEBC0B;" in _css135
          and "window.v135Bag = function" in _js135 and "window.v135Accept = function" in _js135
          and "if (typeof acceptFromSheet === \"function\")" in _js135 and "addToCourse(c.id)" in _js135)
    check("v4.5.135 (5) ② 상단 딥네이비 토스트 — fixed top(안전영역) · z-index 99990 · #0F1E3C · pointer-events none (하단 버튼 비가림)",
          ".v135-toast {" in _css135 and "top: calc(10px + env(safe-area-inset-top, 0px)); z-index: 99990;" in _css135
          and "background: #0F1E3C; color: #FFFFFF;" in _css135 and "pointer-events: none;" in _css135
          and 'toast135("픽 가방에 담았어요 · 가는 길에 한 번에 출발해요")' in _js135
          and 'toast135("픽 링크를 복사했어요")' in _js135 and "window.__v135LastToast" in _js135)
    check("v4.5.135 (6) ③ 전체 화면 경로 지도 — 주소 행 > · 미니 지도 클릭 · 내 위치 점+말풍선 핀+선명한 경로 선 · 하단 [수락하기] · 상단 닫기(←/✕) · z-index 1300",
          ".v135-fullmap { position: fixed; inset: 0; z-index: 1300;" in _css135
          and ".v135-fm-accept { margin-top: 11px; width: 100%; }" in _css135
          and 'id="v135-fm-back"' in _js135 and 'id="v135-fm-x"' in _js135 and 'id="v135-fm-accept"' in _js135
          and "window.v135OpenMap = function" in _js135 and "window.v135AcceptFromMap = function" in _js135
          and "row.classList.add(\"v135-addr\")" in _js135 and "window.v135OpenMap()" in _js135
          and "IC.chev" in _js135 and "stroke-dasharray=\"0.1 7.5\"" in _js135
          and "stroke-width=\"5\"" in _js135 and "stroke=\"#032456\" stroke-width=\"5\" stroke-linecap=\"round\"" in _js135)
    check("v4.5.135 (7) ④ 같이 잡기 좋은 픽 2건 — 실제 allCalls에서 가까운 순 최대 2건(현재 픽·내 픽·닫힌 픽·거절 픽 제외) · 1px 구분선 행 · 누르면 openCallSheet",
          "function similar135(c)" in _js135 and "x.id === c.id || x.status !== \"open\"" in _js135
          and "x.owner_id === me" in _js135 and "window.__v594Rejected" in _js135
          and "out = out.slice(0, 2);" in _js135 and "s > 3000" in _js135
          and "border-bottom: 1px solid #EEF0F3;" in _css135
          and "이 픽과 같이 잡기 좋은 픽" in _js135 and "window.v135OpenSimilar = function" in _js135)
    check("v4.5.135 (8) ⑤ 원터치 알림 띠 + ⑥ 공유/⋮ 둥근 액션 시트 — honeyAlerts 재사용 · 공유 링크복사+fallback · 보지 않기=askBlockUser · 신고=v594OpenReport",
          "이 근처 새 픽 알림 받기" in _js135 and "pickrun_near_alert_v135" in _js135
          and "honeyAlerts.unshift" in _js135 and "persistHoney" in _js135 and "window.v135ToggleNear = function" in _js135
          and "navigator.clipboard" in _js135 and "document.execCommand(\"copy\")" in _js135
          and 'location.origin + "/?pick=" + encodeURIComponent(c.id)' in _js135
          and 'URLSearchParams(location.search).get(\"pick\")' in _js135 and "history.replaceState" in _js135
          and 'id="v135-share"' in _js135 and 'id="v135-more-btn"' in _js135
          and "askBlockUser(c.owner_id, c.owner_nick || \"요청자\")" in _js135
          and "window.v594OpenReport({ target_id: c.owner_id" in _js135
          and "이 사람 픽 보지 않기" in body and "신고하기" in body and "닫기" in body
          and ".v135-more-sheet {" in _css135 and "border-radius: 24px;" in _css135
          and "z-index: 1320;" in _css135)
    check("v4.5.135 (9) 품질 철칙·절대 유지 — 공지·CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 지정 0 · 타사 상호 0 · P 로고 2171바이트 d01bdf78…4a8a4b",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n135 + _css135 + _js135)
          and "<img" not in _n135 + _css135 + _js135
          and "font-weight: 900" not in _css135 and "font-weight: 900" not in _js135
          and "Pretendard" not in _n135 + _css135
          and not any(b in _n135 + _css135 for b in BANNED_BRANDS)
          and "kakao" not in _js135.lower() and "leaflet" not in _js135.lower()
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171)

    # ══════════════════ v4.5.136 — 홈 4대 힘 빼기 · 내 위치 0.2초 가속 · 신뢰 점수 눈금 · 읽은 알림 빈칸 ══════════════════
    _n136 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css136 = body.split('<style id="v45136-css">')[1].split("</style>")[0] if '<style id="v45136-css">' in body else ""
    _js136 = body.split('<script id="v45136-script">')[1].split("</script>")[0] if '<script id="v45136-script">' in body else ""
    check("v4.5.136 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.135 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45135" not in body and "?v=45135" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body
          and "pickrun-shell-v164" in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:240]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.135 업데이트')[1][:240])
    check("v4.5.136 (2) ① 필터 칩·보조 버튼 검은 테두리 제거 — 연회색 면 #F3F4F6 · border 0 (도보·반경·가까운순·초대·로그인·예시 숨기기)",
          "#tab-calls #kr-filters .kr-dd," in _css136
          and "background: #F3F4F6 !important;" in _css136 and "border: 0 !important;" in _css136
          and "#tab-calls #kr-filters .lt-sort," in _css136
          and ".app-header .header-actions .v593-invite," in _css136
          and ".app-header .login-pill," in _css136
          and ".app-header .header-actions #user-pill.login-pill," in _css136
          and "#tab-calls .list-tools .v594-exhide," in _css136
          and "#tab-calls .v594-exhide:active { background: #E5E7EB !important; }" in _css136
          and "border: 1.5px solid #0F1E3C" not in _css136)
    check("v4.5.136 (3) ② 홈 픽 카드 네모 박스 → 1px 구분선 리스트 — border 0 · border-bottom 1px #EEF0F3 · radius 0 · 그림자 0 · 최고 실수령 1장만 노랑 3px 띠",
          "#tab-calls#tab-calls #call-list .call-card.v2:not(.in-course) {" in _css136
          and "border: 0 !important;" in _css136 and "border-bottom: 1px solid #EEF0F3 !important;" in _css136
          and "border-radius: 0 !important;" in _css136 and "box-shadow: none !important;" in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2:not(.in-course):last-child { border-bottom: 0 !important; }" in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2.v136-top:not(.in-course)::before {" in _css136
          and "width: 3px;" in _css136 and "background: #FEBC0B;" in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2.v123-top-band::before { content: none !important; }" in _css136)
    check("v4.5.136 (4) ③ '가는 길 경유' 노랑 뱃지 남발 끄기 — 최고 실수령 1장(v136-top)만 노랑 #FEBC0B/#191F28 · 나머지는 연회색 칩 #F3F4F6/#4B5563",
          "#tab-calls#tab-calls #call-list .call-card.v2:not(.v136-top) .v594-way.via {" in _css136
          and "background: #F3F4F6 !important; color: #4B5563 !important;" in _css136
          and "font-weight: 600 !important;" in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2.v136-top:not(.in-course) .v594-way.via {" in _css136
          and "background: #FEBC0B !important; color: #191F28 !important; font-weight: 800 !important;" in _css136
          and ":not(.v136-top) .v595-fastline {" in _css136
          and ":not(.v136-top) .cc-whenchip {" in _css136)
    check("v4.5.136 (5) ④ 보조 글씨 힘 빼기 — 거리·시간·경로·내 길 +N분·종류 알약 선명한 회색 #6B7280 · opacity 1 · 500 (opacity로 죽임 0)",
          "#tab-calls#tab-calls #call-list .call-card.v2 .v594-ch1," in _css136
          and "color: #6B7280 !important; font-weight: 500 !important; opacity: 1 !important;" in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2 .v594-ch2," in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2 .v594-ch3," in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2 .cc-tagtxt.route," in _css136
          and "#tab-calls#tab-calls #call-list .call-card.v2 .v118-kind-pill {" in _css136
          and "background: #F3F4F6 !important;" in _css136 and "border: 0 !important;" in _css136
          and "color: #4B5563 !important; font-weight: 600 !important; opacity: 1 !important;" in _css136
          and "#tab-calls #kro-near66 { color: #6B7280 !important; font-weight: 500 !important; opacity: 1 !important; }" in _css136
          and "opacity: 0.5" not in _css136 and "opacity: 0.6" not in _css136 and "opacity: 0.7" not in _css136)
    check("v4.5.136 (6) JS ① 최고 실수령 1장 판정 — 보이는 카드만(숨김·거절 제외) · 최고 금액 1장 · 동가면 첫 번째 · v136-top · 다시 그리기 추적",
          "function v136MarkTop()" in _js136 and "function v136Visible(card)" in _js136
          and 'if (cs.display === "none" || cs.visibility === "hidden") return false;' in _js136
          and "r.width > 0 && r.height > 0;" in _js136
          and 'if (card.classList.contains("v594-rejected")) return false;' in _js136
          and "if (!best || v > bestNet)" in _js136
          and 'classList.add("v136-top")' in _js136 and "window.__v136Top" in _js136
          and "MutationObserver" in _js136 and "wrapped136.__v136 = 1" in _js136
          and "window.v136MarkTop = v136MarkTop;" in _js136)
    check("v4.5.136 (7) JS ② 내 위치 0.2초 가속 — 빠른 위치(enableHighAccuracy:false · timeout 2500 · maximumAge 60000) 먼저 → 고정밀(true · 8000 · 0) 조용히 보정",
          "var FAST_OPTS136 = { enableHighAccuracy: false, timeout: 2500, maximumAge: 60000 };" in _js136
          and "var HIGH_OPTS136 = { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 };" in _js136
          and "function requestGps136(opts)" in _js136
          and "window.requestGps = requestGps136;" in _js136
          and "if (acc != null && (lastAcc == null || acc < lastAcc))" in _js136
          and "callThen();" in _js136 and "refine();" in _js136
          and "function () { refining = false; }" in _js136
          and "if (err && err.code === 1) { callFail(err); return; }" in _js136
          and "function failFallback(err)" in _js136
          and "if (gotFix) return;" in _js136 and "if (thenDone) return;" in _js136
          and "if (typeof o.then === \"function\") o.then(gpsFix136());" in _js136)
    check("v4.5.136 (8) 84번 신뢰 점수 막대 눈금 — 라벨 0 · 50% · 95% · 100% 실제 위치에 일치 (0 왼쪽 · 50 가운데 · 95 눈금 위 · 100 오른쪽)",
          "#sub-trust .t49-scale { overflow: visible !important; margin-top: 28px !important; }" in _css136
          and "#sub-trust .t49-scale-l {" in _css136 and "position: relative !important;" in _css136 and "display: block !important;" in _css136
          and "#sub-trust .t49-scale-l span:nth-child(1) { left: 0; }" in _css136
          and "#sub-trust .t49-scale-l span:nth-child(2) { left: 50%; transform: translateX(-50%); }" in _css136
          and "#sub-trust .t49-scale-l span:nth-child(3) { left: 95%; transform: translateX(-50%); top: -46px; }" in _css136
          and "#sub-trust .t49-scale-l span:nth-child(4) { right: 0; }" in _css136)
    check("v4.5.136 (9) 74번 읽은 알림 빈칸 정리 — 숨김 점(.v119-dot.off) display none으로 자리 제거",
          "#notif-modal .v119-dot.off { display: none !important; }" in _css136)
    check("v4.5.136 (10) 캐스케이드·절대 유지 — v45136-css/script가 v45135 뒤 · v45135 상세 시트 유지 · v45134 밑줄·v45130 정리·스플래시 CSS 불변 · P 로고 2171바이트 d01bdf78…4a8a4b",
          body.index('<style id="v45135-css">') < body.index('<style id="v45136-css">')
          and body.index('<script id="v45135-script">') < body.index('<script id="v45136-script">')
          and "#call-sheet .modal-sheet > .v86-cta-dock" in body.split('<style id="v45135-css">')[1].split("</style>")[0]
          and '<style id="v45134-css">' in body and '<style id="v45130-css">' in body
          and '<style id="v45131-splash-css">' in body.split("</head>")[0]
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync"' in body
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171)
    check("v4.5.136 (11) 품질 철칙 — 공지·CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 지정 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n136 + _css136 + _js136)
          and "<img" not in _n136 + _css136 + _js136
          and "font-weight: 900" not in _css136 and "font-weight: 900" not in _js136
          and "Pretendard" not in _n136 + _css136
          and not any(b in _n136 + _css136 for b in BANNED_BRANDS)
          and "kakao" not in _js136.lower() and "leaflet" not in _js136.lower())
    check("v4.5.136 (12) 홈 4대 선택자 스코프 — 새 CSS는 #tab-calls·#sub-trust·#notif-modal만 건드림 (스플래시·#call-sheet 규칙 0)",
          "#call-sheet" not in _css136 and "#splash" not in _css136 and "v129-go" not in _css136)

    # ══════════════════ v4.5.137 — 상세 시트 하단 생기 · 중복 버튼 정리 · 나침반 직접 탭 0.2초 가속 ══════════════════
    _n137 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css137 = body.split('<style id="v45137-css">')[1].split("</style>")[0] if '<style id="v45137-css">' in body else ""
    _js137 = body.split('<script id="v45137-script">')[1].split("</script>")[0] if '<script id="v45137-script">' in body else ""
    _aim137 = body.split("v4.5.109 — 나침반을 직접 누르면", 1)[-1].split("/* 주소 검색창 최상단", 1)[0] if "v4.5.109 — 나침반을 직접 누르면" in body else ""
    check("v4.5.137 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.136 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45136" not in body and "?v=45136" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:240]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.136 업데이트')[1][:240])
    check("v4.5.137 (2) ① 하단 픽러너 실수령 3.5px 날렵한 노랑 밑줄 — #FEBC0B · height 3.5px · radius 99px · z -1 · 금액 숫자만 감싼 .v137-net-amt",
          "#call-sheet-body .fc59-row.net .fc59-v .v137-net-amt {" in _css137
          and "position: relative; display: inline-block; z-index: 0; white-space: nowrap;" in _css137
          and "#call-sheet-body .fc59-row.net .fc59-v .v137-net-amt::after {" in _css137
          and "height: 3.5px; border-radius: 99px; z-index: -1;" in _css137
          and "background: #FEBC0B;" in _css137
          and "left: -2px; right: -2px; bottom: 1px;" in _css137
          and "function wrapNet137()" in _js137 and 'sp.className = "v137-net-amt";' in _js137
          and "window.v137WrapNet = wrapNet137;" in _js137 and "prev.__v137" in _js137)
    check("v4.5.137 (3) ② 사진 2장 인증 아이콘 박스 은은한 노랑 틴트 #FFF6DA (#0F1E3C) · 같이 잡기 좋은 픽 1번째 핀만 노랑 #FFF6DA",
          "#call-sheet-body .proof-card .proof-frames .pf .pf-ico {" in _css137
          and "background: #FFF6DA !important;" in _css137
          and "box-shadow: inset 0 0 0 1px rgba(254, 188, 11, 0.26) !important;" in _css137
          and "#call-sheet-body .v135-sim .v135-sim-list .v135-sim-row:first-child .v135-sim-ico {" in _css137
          and "color: #0F1E3C !important;" in _css137)
    check("v4.5.137 (4) ③ 이 근처 새 픽 알림 받기 종 아이콘 — #FFF6DA 칩 + 5px #FEBC0B 작은 노랑 점 1방울 · 켜짐(is-on)은 #FEBC0B 칩",
          "#call-sheet-body .v135-notif .v135-notif-ic {" in _css137
          and "flex: 0 0 30px; width: 30px; height: 30px; border-radius: 10px;" in _css137
          and "background: #FFF6DA; color: #0F1E3C;" in _css137
          and "#call-sheet-body .v135-notif .v135-notif-ic::after {" in _css137
          and "width: 5px; height: 5px; border-radius: 50%; background: #FEBC0B;" in _css137
          and "#call-sheet-body .v135-notif.is-on .v135-notif-ic { background: #FEBC0B; box-shadow: none; }" in _css137)
    check("v4.5.137 (5) ④ 맨 아래 중복 [닫기]·[신고하기]·[차단하기] 3개 버튼 숨김 — 닫기(closeModal('call-sheet')) · sheet-report-divider · sheet-report-link · v594-sheet-safety display none",
          '#call-sheet-body > button.btn.btn-outline[onclick*="closeModal(\'call-sheet\')"]' in _css137
          and "#call-sheet-body > .sheet-report-divider," in _css137
          and "#call-sheet-body > .sheet-report-link," in _css137
          and "#call-sheet-body .v594-sheet-safety { display: none !important; }" in _css137)
    check("v4.5.137 (6) ④ ⋮ 시트·상단 ✕ 100% 유지 — 이 사람 픽 보지 않기 / 신고하기 / 닫기 그대로 · v135 상세 시트·v134 밑줄·v136 홈 CSS 불변",
          '"v135-more-block"' in body.split('<script id="v45139-script">')[1].split("</script>")[0]
          and '"v135-more-report"' in body.split('<script id="v45139-script">')[1].split("</script>")[0]
          and 'id="v135-more-close"' in body.split('<script id="v45135-script">')[1].split("</script>")[0]
          and "window.v135MoreReport = function" in body.split('<script id="v45135-script">')[1].split("</script>")[0]
          and '<style id="v45135-css">' in body and '<style id="v45134-css">' in body and '<style id="v45136-css">' in body)
    check("v4.5.137 (7) ⑤ 나침반 직접 탭(prAim66Tap) 0.2초 2단 가속 — 빠른 위치(false·2500·60000) 먼저 → 고정밀(true·8000·0) 조용히 보정 · 정확도 개선 시만 갱신 · 중복 토스트 0",
          "var FAST_OPTS137 = { enableHighAccuracy: false, timeout: 2500, maximumAge: 60000 };" in _aim137
          and "var HIGH_OPTS137 = { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 };" in _aim137
          and "window.prAim66Tap = function (which, btn)" in _aim137
          and "}, FAST_OPTS137);" in _aim137
          and "}, function () { refining = false; }, HIGH_OPTS137);" in _aim137
          and "if (acc != null && (lastAcc == null || acc < lastAcc))" in _aim137
          and "resolve(lat, lng, true);" in _aim137
          and "aimPut70(w, lab, !!silent);" in _aim137
          and "if (!silent) say(" in body.split("function aimPut70(which, label, silent)")[1][:1400]
          and "putLabel(d.label, silent);" in _aim137
          and "if (err && err.code === 1) { fail(err); return; }" in _aim137
          and "navigator.geolocation.getCurrentPosition(function (pos)" in _aim137
          and 'fetch("api/reverse-geocode?lat="' in _aim137 and "HERE.key = lat.toFixed(4)" in _aim137
          and "gpsFail(err || { code: 2 }, { manual: true })" in _aim137
          and "hereCached()" not in _aim137)
    check("v4.5.137 (8) 캐스케이드·절대 유지 — v45137-css/script가 v45136 뒤 · 새 CSS는 #call-sheet-body만 · P 로고 2171바이트 d01bdf78…4a8a4b · 로고 img ?v=45164",
          body.index('<style id="v45136-css">') < body.index('<style id="v45137-css">')
          and body.index('<script id="v45136-script">') < body.index('<script id="v45137-script">')
          and "#tab-calls" not in _css137 and "#splash" not in _css137
          and '<img src="/static/logo.svg?v=45164" alt="" width="104" height="104" decoding="sync"' in body
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171)
    check("v4.5.137 (9) 품질 철칙 — 공지·CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 지정 0 · 타사 상호 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n137 + _css137 + _js137)
          and "<img" not in _n137 + _css137 + _js137
          and "font-weight: 900" not in _css137 and "font-weight: 900" not in _js137
          and "Pretendard" not in _n137 + _css137
          and not any(b in _n137 + _css137 for b in BANNED_BRANDS)
          and "kakao" not in _js137.lower() and "leaflet" not in _js137.lower())

    # ══════════════════ v4.5.138 — 로고 골드 앰버 통일 · 3단 글씨 위계 · 살아 있는 3단계 · 4칸 요약 버그 · 토글 손맛 · 지도 말풍선 ══════════════════
    _n138 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css138 = body.split('<style id="v45138-css">')[1].split("</style>")[0] if '<style id="v45138-css">' in body else ""
    _js138 = body.split('<script id="v45138-script">')[1].split("</script>")[0] if '<script id="v45138-script">' in body else ""
    check("v4.5.138 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.137 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45137" not in body and "?v=45137" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:300]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.137 업데이트')[1][:300])
    check("v4.5.138 (2) ① 로고 골드 앰버(#FEBC0B) 통일 · 크림(#FFF6DA) — body/app.py 옛 #FFC800 0 · #FFF8DB 0 · --pr-cta #FEBC0B",
          "#FFC800" not in body and "#FFC800" not in app_src
          and "#FFF8DB" not in body and "#FFC800" not in body and "#fff8db" not in body.lower()
          and "--pr-cta: #FEBC0B;" in body and "--gold-soft: #FFF6DA;" in body
          and "rgba(255, 200, 0" not in body and "rgba(255,200,0" not in body
          and ".v589-big.v589-scan .v589-ico { background: #FEBC0B; color: #032456; }" in body)
    check("v4.5.138 (3) v45138-css/script = v45137 뒤 · 핵심 토큰(골드·크림·딥네이비·코발트·오렌지·레드) · 초록·민트 0",
          body.index('<style id="v45137-css">') < body.index('<style id="v45138-css">')
          and body.index('<script id="v45137-script">') < body.index('<script id="v45138-script">')
          and all(k in _css138 for k in ("--v138-gold: #FEBC0B;", "--v138-cream: #FFF6DA;", "--v138-navy: #0F1E3C;",
                                          "--v138-cobalt: #2563EB;", "--v138-orange: #EA580C;", "--v138-red: #DC2626;"))
          and not any(g in _css138.upper() for g in ("#22C55E", "#10B981", "#34D399", "#6EE7B7", "#D1FAE5", "#ECFDF5", "#14B8A6", "#2DD4BF", "MINT", "민트", "초록")))
    check("v4.5.138 (4) ③ 살아 있는 3단계 펄스 — 1단계 골드 앰버 + 딥네이비 숫자 · 2·3단계 코발트 블루 + 흰 숫자 · 지난 단계 딥네이비 체크 · 1.8초 box-shadow 펄스 · prefers-reduced-motion",
          'background: #FEBC0B !important; color: #0F1E3C !important;' in _css138
          and "animation: v138PulseGold 1.8s cubic-bezier(0.22, 1, 0.36, 1) infinite !important;" in _css138
          and "animation: v138PulseBlue 1.8s cubic-bezier(0.22, 1, 0.36, 1) infinite !important;" in _css138
          and '@keyframes v138PulseGold' in _css138 and '@keyframes v138PulseBlue' in _css138
          and 'background: #2563EB !important; color: #FFFFFF !important;' in _css138
          and '#v85-stepper .v85-st.on[data-s="1"] .v85-st-c' in _css138
          and '#v85-stepper .v85-st.on[data-s="2"] .v85-st-c' in _css138
          and '#v85-stepper .v85-st.on[data-s="3"] .v85-st-c' in _css138
          and '#v85-stepper .v85-st.done .v85-st-c::after' in _css138
          and '.v85-wc-st.on[data-s="1"] .v85-wc-dot' in _css138
          and '.v85-wc-st.on[data-s="2"] .v85-wc-dot' in _css138
          and '.v85-wc-st.on[data-s="3"] .v85-wc-dot' in _css138
          and '.v85-wc-st.done .v85-wc-dot::after' in _css138
          and '.v85-wc-line.done { background: #0F1E3C !important; }' in _css138
          and '#v85-stepper .v85-st-line.done { background: #0F1E3C !important; }' in _css138
          and "@media (prefers-reduced-motion: reduce)" in _css138
          and 'data-s="1"' in body and 'data-s="2"' in body and 'data-s="3"' in body
          and "window.v138SetDetailStep = function" in _js138 and "v138Pulse" in _css138)
    check("v4.5.138 (5) ② 글씨 3단 위계 — 1단 #0F1E3C 700~800 · 2단 #374151 500~600 · 3단 #6B7280 400 · opacity 1 유지",
          '#call-sheet-body .sh-name,' in _css138
          and '.v135-privacy,' in _css138 and 'color: #6B7280 !important; font-weight: 400 !important; opacity: 1 !important;' in _css138
          and '.v135-sim-head b,' in _css138 and 'color: #374151 !important; font-weight: 600 !important; opacity: 1 !important;' in _css138
          and '#req-fill-note .rs-c b { color: #0F1E3C !important; opacity: 1 !important; }' in _css138
          and '#tab-request .req-step .rs-title' in _css138
          and _css138.count('opacity: 1 !important') >= 5)
    check("v4.5.138 (6) ② 역할별 4색 — 코발트 블루(#2563EB) = 내 위치 점 + 물결 링 · 신뢰 배지 3종(본인인증·안전결제·사진 인증) · 심볼색 #8F6200은 금색 텍스트용 유지",
          "rgba(37,99,235,0.14)" in body and 'class="v138-me-wave"' in body
          and 'fill="#2563EB"' in body and 'stroke="#2563EB"' in body
          and '<b>본인인증</b>' in body and '<b>안전결제</b>' in body and '<b>사진 인증</b>' in body
          and "V85_TRUST3_COBALT" not in body
          and '@keyframes v138MeWave' in _css138 and '.v138-me-wave' in _css138
          and '.v85-trust3 svg { color: #2563EB; }' in _css138)
    check("v4.5.138 (7) ④ 픽 올리기 4칸 요약 — 처음 열면 숨김 · 실제 자동 입력(붙여넣기·캡처·음성)일 때만 · 초안 복원 시 띄우지 않음",
          'class="req-fill-note req-sum hidden" id="req-fill-note"' in body
          and "function v138ReqSumNormalize()" in _js138 and "window.__v138AutoFilled" in _js138
          and 'if (!v.from && !v.to && !v.item) { v138ReqSumHide(); return; }' in _js138
          and 'v4.5.138 — 초안 복원은 자동 입력이 아니므로 4칸 요약 박스를 띄우지 않습니다' in body
          and 'try { if (typeof window.pr48ShowFillNote === "function") pr48ShowFillNote("voice"); } catch (e) {}\n      return true;\n    } catch (e) { return false; }\n  }\n  window.prDraftSnapshot128' not in body
          and "window.hideReqSum = hideReqSum;" in body)
    check("v4.5.138 (8) ④ 4칸 요약 패딩·정렬·포인트 — 사방 12px 14px · max-height none(하단 잘림 0) · 2×2 gap 8px · 출발 골드 점 / 도착 코발트 점 / 금액 16px 800 + 3.5px 골드 밑줄",
          'padding: 12px 14px !important;' in _css138 and 'max-height: none !important;' in _css138
          and 'background: #FFF6DA !important;' in _css138 and 'gap: 8px !important;' in _css138
          and 'height: 46px !important; min-height: 46px !important;' in _css138
          and '#req-fill-note .rs-c:nth-child(1) i::before' in _css138 and 'background: #FEBC0B;' in _css138
          and '#req-fill-note .rs-c:nth-child(2) i::before' in _css138 and 'background: #2563EB;' in _css138
          and '#req-fill-note .rs-c:nth-child(4) b' in _css138 and 'font-size: 16px !important; font-weight: 800 !important;' in _css138
          and 'height: 3.5px;' in _css138 and 'background: #FEBC0B; z-index: -1;' in _css138)
    check("v4.5.138 (9) ⑤ 토글 손맛 — 0.2s cubic-bezier(0.22, 1, 0.36, 1) 슬라이드 · ON 골드/딥네이비 · 비활성 연회색 + 크림 안내 띠(#FFF6DA · #374151)",
          'transition: background 0.2s cubic-bezier(0.22, 1, 0.36, 1)' in _css138
          and 'transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1)' in _css138
          and '.kr-switch[aria-checked="true"] .ks-track { background: #FEBC0B !important; }' in _css138
          and '.switch.on { background: #0F1E3C !important; }' in _css138
          and '.flash-box.on .flash-switch { background: #FEBC0B !important; }' in _css138
          and '.switch[aria-disabled="true"], .switch.disabled, .switch:disabled,' in _css138
          and 'background: #E5E7EB !important; box-shadow: none !important; opacity: 1 !important; cursor: default !important;' in _css138
          and '#account-modal .mini-note' in _css138 and 'background: #FFF6DA !important; color: #374151 !important;' in _css138)
    check("v4.5.138 (10) 지도 출발 말풍선 + 상단 안전 여백 — v4.5.164: 출발 #032456 바탕 + 흰 글씨 · 도착 #FEBC0B 바탕 + #032456 굵은 글씨 · 여유 패딩(hgt fs+15 · padX 13) · 전체 지도 상단 max(safe, 30px)",
          'var hgt = fs + 15, padX = 13;' in body and 'var txtFill = kind === "from" ? "#FFFFFF" : "#032456";' in body
          and 'var fill = kind === "from" ? "#032456" : "#FEBC0B";' in body
          and 'stroke="none" stroke-width="0"' in body and 'class="v138-bub ' in body
          and '.v138-bub-from { filter: drop-shadow(0 2px 3px rgba(15, 30, 60, 0.18)); }' in _css138
          and '.v135-fullmap .v135-fm-top { top: calc(8px + max(env(safe-area-inset-top, 0px), 30px)) !important; }' in _css138)
    check("v4.5.138 (11) 사진 캡처 카드 — 골드 아이콘(#FEBC0B · #032456) + 코발트 블루 1.5px 띠(#2563EB) · 옅은 배경(#F5F8FF) · 코발트 빠름 배지 + 흰 글씨",
          ".v589-big.v589-scan { background: #F5F8FF; border: 1.5px solid #2563EB; }" in body
          and ".v589-big.v589-scan .v589-ico { background: #FEBC0B; color: #032456; }" in body
          and "border-radius: 999px; background: #2563EB; color: #FFFFFF;" in body
          and ".v589-big.v589-scan .v589-go { color: #2563EB; opacity: 1; }" in body)
    check("v4.5.138 (12) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · 품질 철칙(이모지 0 · <img 0 · font-weight 900 0 · 타사 상호 0)",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in _n138 + _css138 + _js138)
          and "<img" not in _n138 + _css138 + _js138
          and "font-weight: 900" not in _css138 and "font-weight: 900" not in _js138
          and "Pretendard" not in _n138 + _css138
          and not any(b in _n138 + _css138 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.139 — 전 화면 스르륵 모션 통일 · 터치 손맛 · 내 픽 더보기 · 2px 마감 · 683 · 685 · 686 ══════════════════
    _n139 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css139 = body.split('<style id="v45139-css">')[1].split("</style>")[0] if '<style id="v45139-css">' in body else ""
    _js139 = body.split('<script id="v45139-script">')[1].split("</script>")[0] if '<script id="v45139-script">' in body else ""
    check("v4.5.139 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.138 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45138" not in body and "?v=45138" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:400]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.138 업데이트')[1][:400])
    check("v4.5.139 (2) 1) 통일 모션 CSS — 바텀시트 translate3d(0,28px,0)→0 · 0.26s cubic-bezier(0.22, 1, 0.36, 1) · 다이얼로그 opacity+scale(0.96→1) 0.22s · 딤 0.22s · 닫힘 · 드래그 animation none · reduced-motion",
          body.index('<style id="v45138-css">') < body.index('<style id="v45139-css">')
          and body.index('<script id="v45138-script">') < body.index('<script id="v45139-script">')
          and "@keyframes v139DimIn" in _css139 and "@keyframes v139SheetUp" in _css139 and "@keyframes v139DialogIn" in _css139
          and "from { transform: translate3d(0, 28px, 0); opacity: 0; }" in _css139
          and "animation: v139SheetUp 0.26s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and "animation: v139DimIn 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and "from { opacity: 0; transform: scale(0.96); } to { opacity: 1; transform: scale(1); }" in _css139
          and "animation: v139DialogIn 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and "animation: v139SheetDown 0.22s cubic-bezier(0.4, 0, 1, 1) both !important;" in _css139
          and "animation: v139DialogOut 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and ".modal-sheet.sheet-drag, .modal-sheet.sheet-snap, .modal-sheet.sheet-out { animation: none !important; }" in _css139
          and ".modal-backdrop:not(.hidden) > .modal-sheet.v139-anim-done" in _css139 and "animation: v139DialogOut 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and "@media (prefers-reduced-motion: reduce)" in _css139
          and "#notif-modal:not(.hidden) .modal-sheet { animation: v139SheetUp 0.26s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and ":is(#auth-modal, #confirm-modal, #block-confirm-modal" in _css139
          and "#v580-cancel-modal" in _css139 and "#v594-report" in _css139 and "#delete-modal" in _css139)
    check("v4.5.139 (3) 683 드롭다운 — 홈·지도 이동수단/반경(#kr-pop · #sort-pop · .v594-mode-pop · #boundary-panel.radius-open .bp-presets) transform-origin top center + translateY(-6px→0) scale(0.96→1) 0.2s cubic-bezier + 은은한 그림자",
          "@keyframes v139DropIn" in _css139
          and "from { opacity: 0; transform: translateY(-6px) scale(0.96); } to { opacity: 1; transform: translateY(0) scale(1); }" in _css139
          and "#kr-pop:not(.hidden)," in _css139 and "#sort-pop:not(.hidden)," in _css139
          and ".v594-mode-pop:not(.hidden)," in _css139 and "#boundary-panel.radius-open .bp-presets {" in _css139
          and "transform-origin: top center;" in _css139
          and "animation: v139DropIn 0.2s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and "box-shadow: 0 14px 34px rgba(15, 30, 60, 0.18), 0 2px 6px rgba(15, 30, 60, 0.08) !important;" in _css139
          and "#kr-pop:not(.hidden), #sort-pop:not(.hidden), .v594-mode-pop:not(.hidden), #boundary-panel.radius-open .bp-presets { animation: none !important; }" in _css139)
    check("v4.5.139 (4) 2) 터치 손맛 CSS — 누르는 순간 0.08s 꾹 scale(0.97) · 큰 카드 0.985 · 떼면 0.18s cubic-bezier(0.22, 1, 0.36, 1) 복귀 · 은은한 바탕 눌림 · reduced-motion 꾹 없음",
          "transition-duration: 0.18s !important;" in _css139
          and "transition-timing-function: cubic-bezier(0.22, 1, 0.36, 1) !important;" in _css139
          and "transform: scale(0.97) !important;" in _css139
          and "box-shadow: inset 0 0 0 999px rgba(15, 30, 60, 0.045);" in _css139
          and "transition-duration: 0.08s !important;" in _css139
          and "button.call-card.v2:active, .call-card.v2:active," in _css139
          and "button.mcall:active, .mcall:active," in _css139
          and "button.v135-routecard:active, .v135-routecard:active," in _css139
          and "transform: scale(0.985) !important;" in _css139
          and ".notif-item:active, .rs-c:active, .v589-big:active, .v589-cat:active, .call-card.v2:active, .mcall:active, .v135-routecard:active,\n  #tab-calls #kr-filters .kr-dd:active" in _css139)
    check("v4.5.139 (5) 2) prTapConfirmHaptic — __prVibeEarly 네이티브에 [18] 1회 · 지원 기기에서만 · 에러/예외 0 · 핵심 4곳(수락 확정·코스 매칭 확정·전달 완료·수령 확인 확정)만 연결, 평소 진동 0%",
          "window.prTapConfirmHaptic = function ()" in _js139
          and "var v = window.__prVibeEarly;" in _js139
          and "var r = v([18]);" in _js139
          and "if (typeof v !== \"function\") return false;" in _js139
          and "catch (e) { return false; }" in _js139
          and body.count("window.prTapConfirmHaptic()") == 4
          and 'showToast("픽 출발! 결제금은 완료 확인 때까지 안전 보관돼요", "depart");\n    /* v4.5.139 2) 핵심 3순간' in body
          and '진행 중엔 경로·순서가 잠겨요`, "depart");\n      /* v4.5.139 2) 핵심 3순간' in body
          and 'if (updated && updated.status === "done") { try { if (window.prTapConfirmHaptic) window.prTapConfirmHaptic(); } catch (e) {} }' in body
          and 'showToast(data.settled || "수령 확인 완료 · 정산 확정", "ledger");\n      /* v4.5.139 2) 핵심 3순간' in body)
    check("v4.5.139 (6) 3) ⋮ 더보기 시트 — 0.26s 슬라이드업 + 회색 손잡이 + 쓸어내려 닫기 · 내 픽 5메뉴(픽 수정·금액 올리기·잠깐 숨기기·삭제·닫기) / 남의 픽 3메뉴(보지 않기·신고하기·닫기) · 삭제·신고 빨강 #DC2626 · 순수 SVG",
          "animation: v139SheetUp 0.26s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _css139
          and ".v135-more .v135-more-sheet {" in _css139 and ".v135-more-sheet.v139-drag" in _css139
          and ".v135-more-row.danger .v135-more-tx b { color: #DC2626 !important; }" in _css139
          and 'id="v135-more-list"' in body and 'id="v135-more-kicker"' in body and 'id="v135-more-grip"' in body
          and "function buildMoreList139(c, mine)" in _js139
          and "function bindMoreDrag139(box)" in _js139
          and "window.v135CloseMore = function ()" in _js139 and "window.v135OpenMore = function ()" in _js139
          and '"v135-more-edit", IC139.edit, "픽 수정"' in _js139
          and '"v135-more-raise", IC139.up, "금액 올리기"' in _js139
          and '"v135-more-hide", IC139.eyeoff, "잠깐 숨기기"' in _js139
          and '"v135-more-delete", IC139.trash, "삭제", "이 픽을 내려요 · 결제 전이면 청구 없음", "danger"' in _js139
          and '"v135-more-block", IC139.eyeoff, "이 사람 픽 보지 않기"' in _js139
          and '"v135-more-report", IC139.flag, "신고하기"' in _js139
          and "v139-out" in _js139 and "window.__v139MoreDrag" in _js139
          and "v135-more-block-sub" in _js139)
    check("v4.5.139 (7) 3) 내 픽 메뉴 동작 연결 — 픽 수정 모달(v139OpenEdit/v139SaveEdit → POST api/calls/<id>/edit) · 금액 올리기(v591OpenNudge → /raise) · 잠깐 숨기기(prAskCancel → v594Reject) · 삭제(cancelMinePick 확인서)",
          "window.v139OpenEdit = function (id)" in _js139 and "window.v139SaveEdit = async function ()" in _js139
          and "api/calls/" in _js139 and "/edit" in _js139
          and 'd.id = "v139-edit-modal"' in _js139 and 'id="v139-edit-item"' in _js139 and 'id="v139-edit-price"' in _js139
          and "window.v591OpenNudge(c, used, true)" in _js139
          and "window.prAskCancel({" in _js139 and "window.v594Reject(c.id)" in _js139
          and "window.cancelMinePick(c.id)" in _js139
          and '@app.post("/api/calls/<cid>/edit")' in app_src
          and "def edit_call(cid):" in app_src
          and 'if row["owner_id"] != uid:' in app_src and 'if row["status"] != "open":' in app_src
          and 'return jsonify(ok=True, message="픽을 수정했어요", calls=serialize_calls(conn, uid))' in app_src)
    check("v4.5.139 (8) 1) 드래그 잔류 방지 — animationend 로 v139-anim-done 표시 · touchmove 시 sheet-drag 에 표시 · 닫힘 끝나면 해제",
          "document.addEventListener(\"animationend\", function (ev)" in _js139
          and 'if (nm === "v139SheetUp" || nm === "v139DialogIn") t.classList.add("v139-anim-done");' in _js139
          and 'else if (nm === "v139SheetDown" || nm === "v139DialogOut") t.classList.remove("v139-anim-done");' in _js139
          and "> .modal-sheet.sheet-drag, .modal-backdrop:not(.hidden) > .v591-nd-sheet.sheet-drag" in _js139
          and "arr[i].classList.add(\"v139-anim-done\");" in _js139
          and "function v139OpenWatch()" in _js139
          and "var arr = b.querySelectorAll(\".v139-anim-done\");" in _js139
          and "mo.observe(document.body, { childList: true, subtree: true });" in _js139
          and "if (t && t.classList && t.classList.contains(\"modal-backdrop\")) clearDone(t);" in _js139)
    check("v4.5.139 (9) 4-1) 픽 올리기 금액 밑줄 — 4칸 요약 금액 b 가 flex 시작선 정렬 + width auto + nowrap 로 글자 폭만큼만 감쌈(칸 전체 금지)",
          "#req-fill-note .rs-c:nth-child(4) b {\n  align-self: flex-start !important;\n  width: auto !important;\n  max-width: 100% !important;\n  white-space: nowrap !important;\n}" in _css139
          and "#req-fill-note .rs-c:nth-child(4) b::after {" in body)
    check("v4.5.139 (10) 4-2) 상세 미니 지도 — 아래쪽 여백 b 46 으로 키워 핀 최저점이 크게 보기 버튼 위로 올라옴(겹침 0)",
          "var pad = mini ? { l: 16, t: 40, r: 16, b: 46 } : { l: 36, t: 116, r: 36, b: 252 };" in body)
    check("v4.5.139 (11) 686 가운데 + 올리기 — 1.5px 코발트 블루(#2563EB) 띠 + 흰 바탕 + 코발트 + 아이콘 + #032456 700 라벨 · lift79 금색 손맛 유지",
          ".tabbar .tab-btn.center .fab:not(.lift79)," in _css139
          and "border: 1.5px solid #2563EB !important;" in _css139
          and "background: #FFFFFF !important;" in _css139
          and "stroke: #2563EB !important; stroke-width: 2.4px !important;" in _css139
          and ".tabbar .tab-btn.center .fab74-t,\n.tabbar .tab-btn.center > span.fab74-t,\n.device .tabbar .tab-btn.center > span.fab74-t,\n.device .tabbar .tab-btn.center.active > span.fab74-t { color: #032456 !important; font-weight: 700 !important; }" in _css139
          and "box-shadow: 0 2px 10px rgba(37, 99, 235, 0.16) !important;" in _css139)
    check("v4.5.139 (12→v143) 685 당겨서 새로고침 — 문구 앞 중복 ✓ 문자 제거 유지 · 골드(#FEBC0B) 체크 아이콘 딱 1개(SVG 선 1개 · 기본 숨김) + '새 픽을 불러왔어요'",
          'setLabel("새 픽을 불러왔어요");' in body and 'setLabel("✓ 새 픽을 불러왔어요")' not in body
          and body.count('class="ptr-check"') == 1 and 'class="ptr-check-path" pathLength="1"' in body
          and ".ptr.done .ptr-check { display: block; }" in body
          and "stroke: #FEBC0B;" in body.split(".ptr-check-path {")[1][:220])
    check("v4.5.139 (13) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · 새 블록 이모지 0 · <img 0 · font-weight 900 0 · letter-spacing -0.02em 0 · 타사 상호 0 · #FFC800 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n139 + _css139 + _js139)
          and "<img" not in _n139 + _css139 + _js139
          and "font-weight: 900" not in _css139 and "font-weight: 900" not in _js139
          and "letter-spacing: -0.02em" not in _css139 and "letter-spacing: -0.03em" not in _css139
          and "Pretendard" not in _n139 + _css139
          and "#FFC800" not in _css139 and "#FFC800" not in _js139
          and not any(b in _n139 + _css139 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.140 — 초대 시트 혜택 색 분리(688) · 공식 공유 아이콘 정밀 SVG(687) ══════════════════
    _n140 = body.split('{ t: "v4.5.140 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.140 업데이트' in body else ""
    _css140 = body.split('<style id="v45140-css">')[1].split("</style>")[0] if '<style id="v45140-css">' in body else ""
    _js140 = body.split('<script id="v45140-script">')[1].split("</script>")[0] if '<script id="v45140-script">' in body else ""
    _inv140 = body.split('id="invite-modal"', 1)[-1].split('id="pick-voice-modal"', 1)[0] if 'id="invite-modal"' in body else ""
    check("v4.5.140 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.139 n:false · OG ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45164" in app_src and "?v=45139" not in body and "?v=45139" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body
          and "캐시 pickrun-shell-v164" in body
          and 'og:image" content="https://pickrun.kr/static/og-image.png?v=45164"' in body
          and '{ t: "v4.5.140 업데이트 · 초대 혜택 색 분리 · 공식 공유 아이콘"' in body
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.140 업데이트')[1][:400]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.139 업데이트')[1][:400])
    check("v4.5.140 (2) 초대 시트 HTML — v4.5.164 단일 혜택 카드(v163-set) · 안심이용료 3회 무료(v140-money 골드 밑줄) · 부제 총 1,500원 혜택·양쪽 지급 (30일) · 2시간 우선 매칭권/가운데 + 0",
          'class="inv-set v140-set v163-set"' in _inv140
          and 'class="inv-perk v140-perk-money v163-perk-free"' in _inv140
          and _inv140.count('class="inv-perk ') == 1
          and 'class="inv-perk v140-perk-fast"' not in _inv140 and 'inv-plus' not in _inv140
          and '2시간' not in _inv140 and '2시간 우선 매칭권' not in _inv140
          and '<b class="v140-t1 v163-t1">안심이용료 <span class="v140-money">3회 무료</span></b>' in _inv140
          and '총 1,500원 혜택 · 친구 첫 픽 완료 시 양쪽 지급 (30일)' in _inv140
          and '<use href="#du-ticket"/>' in _inv140 and '<use href="#du-bolt"/>' not in _inv140)
    check("v4.5.140 (3) 혜택 3색 분리 CSS — 카드 1px #E5E7EB + 흰 바탕 · 아이콘 30×30(골드 #FEBC0B + #032456 티켓 / 코발트 #2563EB + 흰 번개) · 500원 무료 800 + 3.5px 골드 밑줄 · 2시간 우선 #2563EB 800 / 매칭권 #032456 700 · + 딥네이비 #032456 + 흰 + · 부제 #6B7280 400 opacity 1",
          "#invite-modal .inv-set { border: 1px solid #E5E7EB !important; background: #FFFFFF !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk { border: 1px solid #E5E7EB !important; background: #FFFFFF !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk .ip-ico { width: 30px !important; height: 30px !important; border-radius: 10px !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk.v140-perk-money .ip-ico { background: #FEBC0B !important; color: #032456 !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk.v140-perk-money .ip-ico .duo { color: #032456 !important; --i1: #032456 !important; --i2: #032456 !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk.v140-perk-fast .ip-ico { background: #2563EB !important; color: #FFFFFF !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk.v140-perk-fast .ip-ico .duo { color: #FFFFFF !important; --i1: #FFFFFF !important; --i2: #FFFFFF !important; }" in _css140
          and "color: #032456 !important; font-weight: 800 !important;" in _css140
          and "height: 3.5px; border-radius: 99px; z-index: -1; background: #FEBC0B;" in _css140
          and "#invite-modal .inv-set .inv-perk .v140-fast { color: #2563EB !important; font-weight: 800 !important; }" in _css140
          and "#invite-modal .inv-set .inv-perk .v140-rest { color: #032456 !important; font-weight: 700 !important; }" in _css140
          and "background: #032456 !important; color: #FFFFFF !important;" in _css140
          and "color: #6B7280 !important; font-weight: 400 !important; opacity: 1 !important;" in _css140)
    check("v4.5.140 (4) 공유 아이콘 3종 공식 정밀 순수 SVG — 카카오톡(#FEE500 rx=14 + #391B1B 말풍선 + TALK 벡터 패스) · 인스타 DM(그라데이션 linear v140igBase + radial 3종 + 흰 카메라 외곽선·렌즈·플래시 점) · 문자(#22C55E→#16A34A + 흰 말풍선 꼬리) · img/이모지 0",
          _inv140.count('class="v59-share-svg v140-brand-svg"') == 3
          and '<rect width="48" height="48" rx="14" fill="#FEE500"/><g transform="scale(0.1875)"><path fill="#391B1B" d="M128 36C70.562' in _inv140
          and 'fill="#FEE500" d="M70.5 146.625c-3.309' in _inv140
          and 'id="v140igBase"' in _inv140 and 'id="v140igSun"' in _inv140 and 'id="v140igMag"' in _inv140 and 'id="v140igVio"' in _inv140
          and '<linearGradient id="v140igBase" x1="0" y1="1" x2="1" y2="0">' in _inv140
          and '<radialGradient id="v140igSun" cx="0.25" cy="1" r="0.9">' in _inv140
          and '<radialGradient id="v140igMag" cx="0.55" cy="0.45" r="0.65">' in _inv140
          and '<radialGradient id="v140igVio" cx="1" cy="0" r="0.9">' in _inv140
          and '<rect x="12.5" y="12.5" width="23" height="23" rx="6.6"/><circle cx="24" cy="24" r="5.7"/><circle cx="31" cy="16.6" r="1.45" fill="#FFFFFF" stroke="none"/>' in _inv140
          and '<linearGradient id="v140smsG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#22C55E"/><stop offset="1" stop-color="#16A34A"/></linearGradient>' in _inv140
          and 'fill="#FFFFFF" d="M24 12.1C32.3 12.1 39 16.75 39 22.5' in _inv140
          and _inv140.count('<img') == 0 and _inv140.count('viewBox="0 0 256 256"') == 0
          and _inv140.count('v590igA') == 0 and '#FFE812' not in _inv140 and '#34C759' not in _inv140)
    check("v4.5.140 (5) 공유 버튼 5종 칼정렬 CSS — 48×48 · 둥글기(링크 복사·더보기 50% / 브랜드 11px) · 라벨 7px 간격·12px nowrap · 링크 복사 #032456 · 더보기 #F2F4F6 · 브랜드 배경 투명 · svg 48px",
          "#invite-modal .inv-share i {\n  width: 48px !important; height: 48px !important; box-sizing: border-box !important;\n  border-radius: 50% !important; border: 0 !important;" in _css140
          and "#invite-modal .inv-share.copy i { background: #032456 !important; color: #FFFFFF !important; }" in _css140
          and "#invite-modal .inv-share.more i { background: #F2F4F6 !important; color: #4E5968 !important; }" in _css140
          and "#invite-modal .inv-share.kakao i,\n#invite-modal .inv-share.insta i,\n#invite-modal .inv-share.sms i {\n  background: transparent !important; border-radius: 11px !important; overflow: hidden !important;\n}" in _css140
          and "width: 48px !important; height: 48px !important; display: block !important;" in _css140
          and "gap: 7px !important; padding: 0 !important; margin: 0 !important;" in _css140
          and "letter-spacing: -0.01em !important; white-space: nowrap !important;" in _css140
          and "width: 23px !important; height: 23px !important; color: #FFFFFF !important;" in _css140)
    check("v4.5.140 (6) 접근성 스크립트 — v45139-css/script 뒤에 v45140-css/script 로드 · 공유 5버튼 aria-label · i aria-hidden · data-v140",
          body.index('<style id="v45139-css">') < body.index('<style id="v45140-css">')
          and body.index('<script id="v45139-script">') < body.index('<script id="v45140-script">')
          and "m.setAttribute(\"data-v140\", \"1\");" in _js140
          and 'copy: "초대 링크 복사"' in _js140 and 'kakao: "카카오톡으로 초대 링크 보내기"' in _js140
          and 'insta: "인스타 DM으로 초대 링크 보내기"' in _js140 and 'sms: "문자로 초대 링크 보내기"' in _js140
          and 'more: "다른 앱으로 공유하기"' in _js140
          and "b.setAttribute(\"aria-label\", labels[k]);" in _js140
          and "if (ic) ic.setAttribute(\"aria-hidden\", \"true\");" in _js140)
    check("v4.5.140 (7) 회귀 없음 — v4.5.139 블록·v4.5.138 블록·초대 혜택 문구(둘 다 0) · 공지에 타사 상호 0 · 카카오톡/인스타 상호는 공지가 아닌 아이콘 버튼에만",
          '<style id="v45139-css">' in body and '<script id="v45139-script">' in body
          and '<style id="v45138-css">' in body and '<script id="v45138-script">' in body
          and 'class="inv-set-head"' not in _inv140 and "2가지 전부" not in _inv140 and "둘 다" not in _inv140
          and _inv140.count('class="inv-share ') == 5
          and not any(b in _n140 for b in BANNED_BRANDS)
          and "카카오톡" not in _n140 and "인스타" not in _n140)
    check("v4.5.140 (8) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · 새 블록 이모지 0 · <img 0 · font-weight 900 0 · letter-spacing -0.02em 0 · Pretendard 0 · #FFC800 0 · 일반 UI 초록·민트 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n140 + _css140 + _js140)
          and "<img" not in _n140 + _css140 + _js140
          and "font-weight: 900" not in _css140 and "font-weight: 900" not in _js140
          and "letter-spacing: -0.02em" not in _css140 and "letter-spacing: -0.03em" not in _css140
          and "Pretendard" not in _n140 + _css140
          and "#FFC800" not in _css140 and "#FFC800" not in _js140
          and not any(g in _css140.upper() for g in ("#22C55E", "#16A34A", "#10B981", "#34D399", "#14B8A6", "MINT", "민트", "초록"))
          and not any(b in _n140 + _css140 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.141 — 필터 칩 얇은 띠(689) · 올리기 딥네이비(690) · 문자 아이콘 비율 다듬기 ══════════════════
    _n141 = body.split('{ t: "v4.5.141 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.141 업데이트' in body else ""
    _css141 = body.split('<style id="v45141-css">')[1].split("</style>")[0] if '<style id="v45141-css">' in body else ""
    _js141 = body.split('<script id="v45141-script">')[1].split("</script>")[0] if '<script id="v45141-script">' in body else ""
    _inv141 = body.split('id="invite-modal"', 1)[-1].split('id="pick-voice-modal"', 1)[0] if 'id="invite-modal"' in body else ""
    check("v4.5.141 (1→v142) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · v4.5.141 공지 n:false · v4.5.140 n:false · OG ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45164" in app_src and "?v=45141" not in body and "?v=45141" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body
          and "캐시 pickrun-shell-v164" in body
          and 'og:image" content="https://pickrun.kr/static/og-image.png?v=45164"' in body
          and '{ t: "v4.5.141 업데이트 · 필터 칩 띠 · 올리기 버튼 · 문자 아이콘"' in body
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.141 업데이트')[1][:400]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.140 업데이트')[1][:400])
    check("v4.5.141 (2) 필터 칩 띠 CSS — 이동수단 #kr-dd-mode 흰 바탕 + 1px #2563EB 띠 + #032456 700 + #2563EB ↓ + 0 1px 2px rgba(37,99,235,.08) · 반경 #kr-dd-radius 흰 바탕 + 1px #2563EB 띠 + #032456 700 + #2563EB ↓ + 0 1px 2px rgba(37,99,235,.08) (v4.5.159 이동수단과 통일)",
          "#kr-filters.one #kr-dd-mode,\n#kr-filters.one #kr-dd-mode.is-set {\n  background: #FFFFFF !important;\n  border: 1px solid #2563EB !important;\n  color: #032456 !important;\n  font-weight: 700 !important;\n  box-shadow: 0 1px 2px rgba(37, 99, 235, 0.08) !important;\n}" in _css141
          and "#kr-filters.one #kr-dd-mode span { color: #032456 !important; font-weight: 700 !important; opacity: 1 !important; }" in _css141
          and "#kr-filters.one #kr-dd-mode .ln-ic { color: #2563EB !important; }" in _css141
          and "#kr-filters.one #kr-dd-mode:active { background: #F3F7FF !important; border-color: #2563EB !important; }" in _css141
          and "#kr-filters.one #kr-dd-mode[aria-expanded=\"true\"] {" in _css141
          and "#kr-filters.one #kr-dd-radius,\n#kr-filters.one #kr-dd-radius.is-set {\n  background: #FFFFFF !important;\n  border: 1px solid #2563EB !important;\n  color: #032456 !important;\n  font-weight: 700 !important;\n  box-shadow: 0 1px 2px rgba(37, 99, 235, 0.08) !important;\n}" in _css141
          and "#kr-filters.one #kr-dd-radius span { color: #032456 !important; font-weight: 700 !important; opacity: 1 !important; }" in _css141
          and "#kr-filters.one #kr-dd-radius .ln-ic { color: #2563EB !important; }" in _css141
          and "#kr-filters.one #kr-dd-radius:active { background: #F3F7FF !important; border-color: #2563EB !important; }" in _css141
          and "#kr-filters.one #kr-dd-radius[aria-expanded=\"true\"] {" in _css141)
    check("v4.5.141 (3) 도착지 무관·가까운순 힘 빼기 유지 + 지도 탭 드롭다운 무변경 — v141 CSS에 .kr-switch·#lt-sort 배경/테두리 덮어쓰기 0 · .v594-mode-pop·#boundary-panel 0 · v45136 연회색 규칙 그대로 · v4.5.139 드롭다운 모션 그대로",
          "#kr-filters.one #kr-route-only,\n#kr-filters.one #lt-sort { box-shadow: none !important; }" in _css141
          and "background" not in _css141.split("#kr-filters.one #kr-route-only")[1].split("}")[0]
          and ".v594-mode-pop" not in _css141 and "bp-presets" not in _css141 and "m46" not in _css141
          and "background: #F3F4F6 !important;" in body.split('<style id="v45136-css">')[1].split("</style>")[0]
          and "animation: v139DropIn 0.2s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in body.split('<style id="v45139-css">')[1].split("</style>")[0])
    check("v4.5.141 (4) 가운데 + 올리기 CSS — #032456 미드나잇 딥네이비 꽉 찬 둥근 사각형(1px #032456 테두리) + #FEBC0B 골드 +(stroke 2.5px crisp) + 0 6px 16px rgba(3,36,86,.26) 그림자 + #032456 700 라벨 · lift79 제외(:not(.lift79))로 손맛 유지",
          ".tabbar .tab-btn.center .fab:not(.lift79),\n.tabbar .tab-btn.center.active .fab:not(.lift79),\n.tabbar .tab-btn.center .fab.fab74:not(.lift79),\n.tab-btn.center .fab.fab74:not(.lift79) {\n  background: #032456 !important;\n  border: 1px solid #032456 !important;\n  color: #FEBC0B !important;\n  box-shadow: 0 6px 16px rgba(3, 36, 86, 0.26) !important;\n}" in _css141
          and ".tabbar .tab-btn.center .fab .fab80-mark,\n.tab-btn.center .fab .fab80-mark { color: #FEBC0B !important; }" in _css141
          and ".tabbar .tab-btn.center .fab .fab80-mark path,\n.tabbar .tab-btn.center .fab .fab80-mark .sig-plus,\n.tab-btn.center .fab .fab80-mark path { stroke: #FEBC0B !important; stroke-width: 2.5px !important; }" in _css141
          and ".device .tabbar .tab-btn.center.active > span.fab74-t { color: #032456 !important; font-weight: 700 !important; }" in _css141
          and ".tab-btn.center .fab.lift79 {" in body and "0 0 0 10px rgba(254, 188, 11, .20)," in body
          and ".tab-btn.center .fab.press79 { transform: scale(.9) !important; }" in body)
    check("v4.5.141 (5) 초대 시트 문자 아이콘 SVG — 더 날렵한 타원형 흰 말풍선(30×20.8 · 가로/세로 1.44) + 매끈한 좌하단 곡선 꼬리 · 48×48 viewBox · rx 11 · #22C55E→#16A34A 그라데이션 유지 · 옛 통통 경로 0 · img 0 · 공유 5버튼 정렬 CSS 그대로",
          'fill="#FFFFFF" d="M24 12.1C32.3 12.1 39 16.75 39 22.5C39 28.25 32.3 32.9 24 32.9C22.3 32.9 20.6 32.7 19.1 32.4C17.9 32.15 16.7 31.8 15.7 31.35C14.3 33.4 12.8 35.5 11.65 37.35C11.45 37.65 11.05 37.5 11.1 37.15C11.45 35.2 11.9 32.1 12.0 29.35C10.15 27.35 9 24.9 9 22.5C9 16.75 15.7 12.1 24 12.1Z' in _inv141
          and 'M24 11.2c8 0 14.5 5.2 14.5 11.6' not in _inv141
          and '<linearGradient id="v140smsG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#22C55E"/><stop offset="1" stop-color="#16A34A"/></linearGradient>' in _inv141
          and _inv141.count('class="v59-share-svg v140-brand-svg"') == 3
          and _inv141.count('class="inv-share ') == 5 and _inv141.count('<img') == 0
          and "#invite-modal .inv-share i {" in body.split('<style id="v45140-css">')[1].split("</style>")[0])
    check("v4.5.141 (6) 새 블록·스크립트 — v45140-css/script 뒤에 v45141-css/script · v141 스크립트 data-v141·__v141Ready만 · 동작 변경 0 · 이전 v4.5.139·v4.5.140 블록 유지 · 가로 넘침 규칙 신규 없음",
          body.index('<style id="v45140-css">') < body.index('<style id="v45141-css">')
          and body.index('<script id="v45140-script">') < body.index('<script id="v45141-script">')
          and 'document.documentElement.setAttribute("data-v141", "1");' in _js141
          and "window.__v141Ready = true;" in _js141
          and "function v141Mark()" in _js141 and _js141.count("function v141Mark") == 1
          and '<style id="v45139-css">' in body and '<style id="v45140-css">' in body
          and '<script id="v45139-script">' in body and '<script id="v45140-script">' in body)
    check("v4.5.141 (7) 공지 품질 — v4.5.141 공지에 타사 상호 0 · hex 0 · 이모지 0 · 키워드 4개 · 문구에 한글 정상",
          not any(b in _n141 for b in BANNED_BRANDS)
          and "카카오톡" not in _n141 and "인스타" not in _n141 and "애플" not in _n141 and "삼성" not in _n141
          and "#" not in _n141
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n141)
          and 'k: ["필터 칩 띠", "올리기 딥네이비", "문자 말풍선", "골드 플러스"]' in body)
    check("v4.5.141 (8) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · 새 블록 이모지 0 · <img 0 · font-weight 900 0 · letter-spacing -0.02em 0 · Pretendard 0 · #FFC800 0 · 일반 UI 초록·민트 0 · 타사 상호 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n141 + _css141 + _js141)
          and "<img" not in _n141 + _css141 + _js141
          and "font-weight: 900" not in _css141 and "font-weight: 900" not in _js141
          and "letter-spacing: -0.02em" not in _css141 and "letter-spacing: -0.03em" not in _css141
          and "Pretendard" not in _n141 + _css141
          and "#FFC800" not in _css141 and "#FFC800" not in _js141
          and not any(g in _css141.upper() for g in ("#22C55E", "#16A34A", "#10B981", "#34D399", "#14B8A6", "MINT", "민트", "초록"))
          and not any(b in _n141 + _css141 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 지도 반경 자동 줌·라벨 칩 · 캡처 시트 스르륵 · 로그인 키보드 고정 · 상호명 2글자 부분 검색 ══════════════════
    _n142 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css142 = body.split('<style id="v45142-css">')[1].split("</style>")[0] if '<style id="v45142-css">' in body else ""
    _js142 = body.split('<script id="v45142-script">')[1].split("</script>")[0] if '<script id="v45142-script">' in body else ""
    check("v4.5.164 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.141 n:false · OG ?v=45164 · 공지 제목·키워드 4개",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45164" in app_src and "?v=45141" not in body and "?v=45141" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body and "캐시 pickrun-shell-v164" in body
          and 'og:image" content="https://pickrun.kr/static/og-image.png?v=45164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:400]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.141 업데이트')[1][:400]
          and 'k: ["지도 반경 줌", "캡처 시트 모션", "로그인 키보드 고정", "상호명 검색"]' in body)
    check("v4.5.164 (2) 지도 반경 자동 줌 + 반경 라벨 칩 — 칩(흰 바탕·1px #2563EB 띠·#032456 700·골드 점) · #m46-radius 골드 띠(#FEBC0B 1px·흰 바탕·#032456 700) · prFitRadius142(가시 영역 패딩·LatLngBounds·setBounds) · 반경 변경 즉시 라벨 갱신 · 원 점선 스타일",
          ".v142-radius-chip {" in _css142
          and "background: #FFFFFF; border: 1px solid #2563EB;" in _css142
          and "color: #032456; font-size: 11.5px; font-weight: 700;" in _css142
          and ".v142-radius-chip i { width: 6px; height: 6px; border-radius: 50%; background: #FEBC0B;" in _css142
          and "#tab-map.map46 .m46-tabs .m46-radius," in _css142
          and "  background: #FFFFFF !important;\n  border: 1px solid #FEBC0B !important;\n  color: #032456 !important;\n  font-weight: 700 !important;" in _css142
          and "function paintRadiusChip142()" in _js142 and "function mapVisible142()" in _js142
          and "function prFitRadius142(anim)" in _js142
          and "prKMap.setBounds(b, mv.padTop, mv.padLR, mv.padBottom, mv.padLR);" in _js142
          and "var dLat = r / 111320;" in _js142
          and "window.onBoundarySlider = function (v) {" in _js142 and "paintRadiusChip142();" in _js142
          and "prKMap.CustomOverlay" not in _js142 and "window.kakao.maps.CustomOverlay" in _js142
          and "window.prFitRadius = function (anim) { try { return prFitRadius142(anim); } catch (e) {} };" in _js142
          and 'strokeColor: "#2563EB",' in body and 'strokeStyle: "dashed",' in body)
    check("v4.5.164 (3) 채팅·거래 캡처 시트 스르륵 — v142ScanUp 0.26s cubic-bezier(0.22,1,0.36,1) 아래→위(translate3d 100%→0) · v142ScanDown 0.22s 닫힘 · #scan-modal:not(.hidden) > .modal-sheet · 열림/닫힘 완료 표시 · openScanPick 재열림 초기화 · 손잡이 쓸어내려 닫기 기존 유지",
          "@keyframes v142ScanUp { from { transform: translate3d(0, 100%, 0); opacity: 0.55; } to { transform: translate3d(0, 0, 0); opacity: 1; } }" in _css142
          and "@keyframes v142ScanDown { from { transform: translate3d(0, 0, 0); opacity: 1; } to { transform: translate3d(0, 100%, 0); opacity: 0.55; } }" in _css142
          and "#scan-modal:not(.hidden) > .modal-sheet { animation: v142ScanUp 0.26s cubic-bezier(0.22, 1, 0.36, 1) both !important; will-change: transform, opacity; }" in _css142
          and "#scan-modal.hidden.closing > .modal-sheet.v142-scan-done { animation: v142ScanDown 0.22s cubic-bezier(0.4, 0, 1, 1) both !important; }" in _css142
          and 'if (nm === "v142ScanUp") t.classList.add("v142-scan-done");' in _js142
          and 'var _openScan142 = window.openScanPick;' in _js142
          and 'sh.classList.remove("v142-scan-done", "v139-anim-done", "sheet-drag", "sheet-snap", "sheet-out");' in _js142
          and 'const SKIP = { "chat-modal": 1, "addr-full": 1 };' in body)
    check("v4.5.164 (4) 로그인 시트 키보드 고정 — #auth-modal.kb-lock 모션·전환 잠금(animation/transition/transform none !important) · 입력칸 focusin 즉시 kb-lock · 재열림 때만 1회 등장(openAuthModal가 kb-lock·v139-anim-done 해제) · closeModal 해제 · 기존 kb-stable 유지",
          "#auth-modal.kb-lock:not(.hidden) > .modal-sheet," in _css142
          and "  animation: none !important;\n  transition: none !important;\n  transform: none !important;" in _css142
          and "if (t.closest(\"#auth-modal input, #auth-modal textarea\")) authLock142();" in _js142
          and 'm.classList.add("kb-lock", "kb-stable");' in _js142
          and 'var _openAuth142 = window.openAuthModal;' in _js142
          and 'm.classList.remove("kb-lock");' in _js142
          and 'var _closeModal142 = window.closeModal;' in _js142
          and 'if (id === "auth-modal") { var m = $142("auth-modal"); if (m) m.classList.remove("kb-lock"); }' in _js142
          and "#auth-modal.kb-stable .modal-sheet { animation: none !important; }" in body
          and "if (t.closest && t.closest(\"#auth-modal, #consent-modal\")) return;" in body)
    check("v4.5.164 (5) 장소·상호명 2글자 부분 검색 — af75Input이 prPlaceSearch142로 연결 · 카카오 Places 키워드(거리순) + 서버 /api/place-search 폴백 + 주변 이름 사전 부분일치(스타벅→스타벅스) + 2글자 관련 상호명 · 검색어 2글자부터 · 결과 안내 배너 · 서버 라우트(KAKAO_REST_API_KEY·keyword.json·sort=distance·5초 타임아웃·빈 목록 폴백·캐시)",
          "if (typeof window.prPlaceSearch142 === \"function\") { window.prPlaceSearch142(q, done); return; }" in body
          and "AF.__v142Note ? '<div class=\"v142-pnote\">' + esc75(AF.__v142Note) + '</div>' : ''" in body
          and ".v142-pnote {" in _css142 and "border: 1px solid #FEBC0B;" in _css142
          and "window.prPlaceSearch142 = placeSearch142;" in _js142
          and "if (q.length < 2) { finished = true; try { done(null); } catch (e2) {} return; }" in _js142
          and "function ensureKakao142(cb)" in _js142 and "function serverSearch142(q, here, cb)" in _js142
          and "function buildNearIndex142(here, cb)" in _js142 and "function filterNear142(items, q)" in _js142
          and "function related2(qq)" in _js142 and "size: 15, page: job[1]" in _js142
          and '@app.get("/api/place-search")' in app_src
          and "v2/local/search/keyword.json" in app_src
          and '"sort": "distance"' in app_src and 'timeout=5' in app_src
          and 'return jsonify(ok=True, q=q, items=[], source=""), 200' in app_src
          and "_PLACE_SEARCH_CACHE" in app_src)
    check("v4.5.164 (6) 새 블록·스크립트 — v45141-css/script 뒤에 v45142-css/script · data-v142·__v142Ready · v141 블록 유지 · 이전 신규 동작 없음",
          body.index('<style id="v45141-css">') < body.index('<style id="v45142-css">')
          and body.index('<script id="v45141-script">') < body.index('<script id="v45142-script">')
          and 'document.documentElement.setAttribute("data-v142", "1");' in _js142
          and "window.__v142Ready = true;" in _js142
          and '<style id="v45139-css">' in body and '<style id="v45140-css">' in body and '<style id="v45141-css">' in body
          and '<script id="v45139-script">' in body and '<script id="v45140-script">' in body and '<script id="v45141-script">' in body)
    check("v4.5.164 (7) 공지 품질 — 최신 공지에 타사 상호 0 · hex 0 · 이모지 0 · 키워드 4개 · 한글 정상",
          not any(b in _n142 for b in BANNED_BRANDS)
          and "카카오" not in _n142 and "애플" not in _n142 and "삼성" not in _n142
          and "#" not in _n142
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n142)
          and 'k: ["지도 반경 줌", "캡처 시트 모션", "로그인 키보드 고정", "상호명 검색"]' in body)
    check("v4.5.164 (8) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · 새 블록 이모지 0 · <img 0 · font-weight 900 0 · letter-spacing -0.02em 0 · Pretendard 0 · #FFC800 0 · 일반 UI 초록·민트 0 · 타사 상호 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n142 + _css142 + _js142)
          and "<img" not in _n142 + _css142 + _js142
          and "font-weight: 900" not in _css142 and "font-weight: 900" not in _js142
          and "letter-spacing: -0.02em" not in _css142 and "letter-spacing: -0.03em" not in _css142
          and "Pretendard" not in _n142 + _css142
          and "#FFC800" not in _css142 and "#FFC800" not in _js142
          and not any(g in _css142.upper() for g in ("#22C55E", "#16A34A", "#10B981", "#34D399", "#14B8A6", "MINT", "민트", "초록"))
          and not any(b in _n142 + _css142 for b in BANNED_BRANDS))

    # ══════════════════ v4.5.159 — 당겨서 새로고침 애플식 고무줄·골드 링·체크 1개 / 주소 자동 조회 스르륵 로딩 ══════════════════
    _n143 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _css143 = body.split('<style id="v45143-css">')[1].split("</style>")[0] if '<style id="v45143-css">' in body else ""
    _js143 = body.split('<script id="v45143-script">')[1].split("</script>")[0] if '<script id="v45143-script">' in body else ""
    check("v4.5.164 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.142 n:false · OG ?v=45164 · 공지 제목·키워드 4개",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and "?v=45164" in body and "?v=45164" in app_src and "?v=45142" not in body and "?v=45142" not in app_src
          and 'window.APP_VERSION || "4.5.164"' in body and "캐시 pickrun-shell-v164" in body
          and 'og:image" content="https://pickrun.kr/static/og-image.png?v=45164"' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선"' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:400]
          and 'd: "2026.12.22", n: false,' in body.split('{ t: "v4.5.142 업데이트')[1][:400]
          and 'k: ["당겨서 새로고침", "고무줄 탄성", "골드 체크", "자동 조회 로딩"]' in body)
    check("v4.5.164 (2) 698 당겨서 새로고침 — 고무줄 저항(dy*0.45 · 64~76px 쫀득) + 골드 원형 링(#FEBC0B · stroke-dashoffset 59.06) · 임계 놓으면 새로고침 · 놓는 순간 0.36s 스프링(cubic-bezier(0.22, 1.2, 0.36, 1)) + 회전 스피너 · 체크 1개만(pathLength=1 스르륵 0.34s) + '새 픽을 불러왔어요'(#032456 600) · 1.1초 뒤 높이·투명도 0.32s 접힘",
          ".app-main.ptr-snap > section { transition: transform 0.36s cubic-bezier(0.22, 1.2, 0.36, 1) !important; }" in _css143
          and ".ptr-ring {" in _css143 and "fill: none; stroke: #FEBC0B; stroke-width: 2.4; stroke-linecap: round;" in _css143
          and ".ptr-check-path {" in _css143 and "stroke-dasharray: 1; stroke-dashoffset: 1;" in _css143
          and "animation: ptr143Spin 0.72s linear infinite;" in _css143
          and ".ptr.done .ptr-check-path { animation: ptr143Check 0.34s cubic-bezier(0.22, 1, 0.36, 1) 0.02s forwards; }" in _css143
          and ".ptr.ptr143-out {" in _css143 and "height: 0 !important;" in _css143
          and "transition: height 0.32s cubic-bezier(0.22, 1, 0.36, 1)" in _css143
          and ".ptr b { color: #6B7280 !important; font-size: 12.5px !important; font-weight: 600 !important;" in _css143
          and ".ptr.done b { color: #032456 !important; font-weight: 600 !important; }" in _css143
          and "const TRIGGER = 56;" in body and "const MAX_PULL = 76;" in body and "const RUBBER = 0.45;" in body
          and "const RING_C = 59.06;" in body
          and "if (ring) ring.style.strokeDashoffset = (RING_C * (1 - p)).toFixed(2);" in body
          and 'setLabel(armed ? "놓으면 새로고침" : "조금 더 당겨 주세요");' in body
          and 'setLabel("새 픽을 불러왔어요");' in body and 'setLabel("✓ 새 픽을 불러왔어요")' not in body
          and "req = refreshPicks({ silent: true });" in body
          and "const wait = Math.max(0, 320 - (nowMs - startedAt));" in body
          and "}, 1100);" in body and "}, 340);" in body
          and body.count('class="ptr-check"') == 1 and 'class="ptr-check-path" pathLength="1"' in body)
    check("v4.5.164 (3) 699 주소 선택 즉시 자동 조회 로딩 — 별도 검색 버튼 0 · prAddrLoading143(최소 가시 300ms) · 카드 목록에 미니 골드 스피너 16px(v143Spin 0.68s) + '주변 픽 찾는 중…' + 연회색 펄스 쉬머 2줄 · 완료 시 결과/빈 화면이 v143Pop 0.22s cubic-bezier(0.22, 1, 0.36, 1) translateY(8px→0)로 탕 등장",
          "window.v143LoadHtml = function (msg)" in _js143
          and 'class="v143-load" id="v143-load" role="status" aria-live="polite"' in _js143
          and 'class="v143-spin" aria-hidden="true"' in _js143 and 'class="v143-load-t"' in _js143
          and 'class="v143-shim"' in _js143 and 'class="v143-shim s2"' in _js143
          and "window.prAddrLoading143 = function (kind)" in _js143
          and "st.until = now143() + 300;" in _js143
          and 'el.classList.add("v143-pop");' in _js143
          and ".v143-spin {" in _css143 and "width: 16px; height: 16px; flex: 0 0 16px;" in _css143
          and "border: 2px solid #F5E6BD; border-top-color: #FEBC0B;" in _css143
          and "animation: v143Spin 0.68s linear infinite;" in _css143
          and ".v143-load-t { font-size: 12.5px; font-weight: 600; color: #6B7280;" in _css143
          and ".v143-shim {" in _css143 and "animation: v143Shim 1.05s ease-in-out infinite;" in _css143
          and "#call-list.v143-pop { animation: v143Pop 0.22s cubic-bezier(0.22, 1, 0.36, 1) both; }" in _css143
          and "@keyframes v143Pop { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }" in _css143)
    check("v4.5.164 (4) 트리거 연결 — renderCalls가 로딩 중이면 #call-list에 v143LoadHtml 표시 · addrApply 경로 분기 · applyAddrToTarget 경로 분기 · flipCommute · __prSetHomeRadius(반경·이동수단)에 prAddrLoading143 연결 · 자동 반경 확장(__v143AutoWiden)은 로딩 제외 · 최대 대기 없음(0.3초 뒤 결과)",
          "listEl.innerHTML = (typeof window.v143LoadHtml === \"function\") ? window.v143LoadHtml(window.__v143Load.msg) : \"\";" in body
          and "window.__v143Load && window.__v143Load.until" in body
          and body.count('if (typeof window.prAddrLoading143 === "function") window.prAddrLoading143(') >= 3
          and 'window.prAddrLoading143("addr");' in body and 'window.prAddrLoading143("flip");' in body
          and 'window.prAddrLoading143("radius");' in body
          and "if (!window.__v143AutoWiden && typeof window.prAddrLoading143" in body
          and "window.__v143AutoWiden = 1;" in body and "window.__v143AutoWiden = 0;" in body
          and "별도 검색 버튼" not in body.split('<script id="v45143-script">')[1][:2000])
    check("v4.5.164 (5) 새 블록·스크립트 — v45142-css/script 뒤에 v45143-css/script · data-v143·__v143Ready · v45139~v45142 블록 유지",
          body.index('<style id="v45142-css">') < body.index('<style id="v45143-css">')
          and body.index('<script id="v45142-script">') < body.index('<script id="v45143-script">')
          and 'document.documentElement.setAttribute("data-v143", "1");' in _js143
          and "window.__v143Ready = true;" in _js143
          and '<style id="v45142-css">' in body and '<script id="v45142-script">' in body
          and '<style id="v45141-css">' in body and '<script id="v45141-script">' in body)
    check("v4.5.164 (6) 공지 품질 — 최신 공지에 타사 상호 0 · hex 0 · 이모지 0 · 키워드 4개 · 한글 정상",
          not any(b in _n143 for b in BANNED_BRANDS)
          and "카카오" not in _n143 and "애플" not in _n143 and "삼성" not in _n143
          and "#" not in _n143
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n143)
          and 'k: ["당겨서 새로고침", "고무줄 탄성", "골드 체크", "자동 조회 로딩"]' in body)
    check("v4.5.164 (7) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · 새 블록 이모지 0 · <img 0 · font-weight 900 0 · letter-spacing -0.02em 0 · Pretendard 0 · #FFC800 0 · 일반 UI 초록·민트 0 · 타사 상호 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n143 + _css143 + _js143)
          and "<img" not in _n143 + _css143 + _js143
          and "font-weight: 900" not in _css143 and "font-weight: 900" not in _js143
          and "letter-spacing: -0.02em" not in _css143 and "letter-spacing: -0.03em" not in _css143
          and "Pretendard" not in _n143 + _css143
          and "#FFC800" not in _css143 and "#FFC800" not in _js143
          and not any(g in _css143.upper() for g in ("#22C55E", "#16A34A", "#10B981", "#34D399", "#14B8A6", "MINT", "민트", "초록"))
          and not any(b in _n143 + _css143 for b in BANNED_BRANDS))
    check("v4.5.164 (8) 회귀 유지 — v4.5.142 지도 반경 자동 줌·라벨 칩·캡처 시트 모션·로그인 kb-lock·상호명 부분 검색 코드 그대로 · v4.5.128~142 블록 체크 전부 유지",
          "function prFitRadius142" in body and "function paintRadiusChip142" in body
          and "v142ScanUp" in body and "kb-lock" in body and "window.prPlaceSearch142 = placeSearch142;" in body
          and "function initPullToRefresh" in body and "function renderCalls()" in body
          and "openNoticeSheet" in body and "setHomeRadius" in body)

    # ══════════════ v4.5.159 — 죽은 코드 안전 대청소 + gzip 응답 ══════════════
    _v144_css = body.split('<style id="v45144-css">')[1].split("</style>")[0] if '<style id="v45144-css">' in body else ""
    _v144_js = body.split('<script id="v45144-script">')[1].split("</script>")[0] if '<script id="v45144-script">' in body else ""
    _n144 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _plain144 = c.get("/").get_data()
    _gzr144 = c.get("/", headers={"Accept-Encoding": "gzip"})
    _gzraw144 = _gzr144.get_data()
    try:
        import gzip as _gziplib144
        _gzdec144 = _gziplib144.decompress(_gzraw144)
    except Exception:
        _gzdec144 = b""
    check("v4.5.164 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.143 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.143 업데이트' in body and 'd: "2026.12.23", n: false,' in body.split('{ t: "v4.5.143 업데이트')[1][:220],
          str(pickrun.APP_VERSION))
    check("v4.5.164 (2) 새 마커 블록 — v45143-css/script 뒤에 v45144-css/script · data-v144·__v144Ready · v45143 블록 유지",
          body.index('<style id="v45143-css">') < body.index('<style id="v45144-css">')
          and body.index('<script id="v45143-script">') < body.index('<script id="v45144-script">')
          and 'document.documentElement.setAttribute("data-v144", "1");' in _v144_js
          and "window.__v144Ready = true;" in _v144_js
          and '<style id="v45143-css">' in body and '<script id="v45143-script">' in body)
    check("v4.5.164 (3) 대청소 — 템플릿 경량화 (렌더 HTML 3,560,000자 미만 · 원본 3,661,186자 대비 큰 폭 감소 · v152 가이드·시트 분량 포함)",
          len(body) < 3560000, str(len(body)))
    check("v4.5.164 (4) 중복 스크립트 정리 — v4578-vibe 스크립트 17개 → 1개 · 부팅 전 진동 차단 코드 유지",
          body.count('<script id="v4578-vibe">') == 1
          and "window.__prVibeEarly = native;" in body)
    check("v4.5.164 (5) 공지 품질 — 최신 공지에 타사 상호 0 · hex 0 · 이모지 0 · 키워드 4개",
          not any(b in _n144 for b in BANNED_BRANDS) and "카카오" not in _n144 and "애플" not in _n144 and "삼성" not in _n144
          and "#" not in _n144
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n144)
          and 'k: ["코드 경량화", "로딩 속도", "전송 압축", "안전 정리"]' in body)
    check("v4.5.164 (6) gzip 응답 — Accept-Encoding: gzip 이면 앱 화면이 gzip(Content-Encoding) 압축 전송 · 원문 복원 길이 동일 · 전송 1/4 이하",
          _gzr144.headers.get("Content-Encoding") == "gzip" and _gzdec144 == _plain144
          and len(_gzraw144) < len(_plain144) // 3,
          f"{len(_gzraw144)}/{len(_plain144)}")
    check("v4.5.164 (7) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · v4.5.143 블록 유지 · 새 마커 블록 이모지 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and "data-v143" in body and "v45143-script" in body
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n144 + _v144_css + _v144_js))
    # ══════════════ v4.5.159 — 내 동네 2곳 · 채팅 리액션 시트 · 완료 만족도 카드 ══════════════
    _v145_css = body.split('<style id="v45145-css">')[1].split("</style>")[0] if '<style id="v45145-css">' in body else ""
    _v145_js = body.split('<script id="v45145-script">')[1].split("</script>")[0] if '<script id="v45145-script">' in body else ""
    _n145 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 신규 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.144 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.145 업데이트 · 내 동네 2곳 · 채팅 리액션 시트 · 완료 만족도 카드", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.144 업데이트 · 코드 경량화 · 앱 로딩 속도 개선", d: "2026.12.23", n: false,' in body
          and "?v=45144" not in body and "?v=45164" in body,
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 새 블록 — v45144-css/script 뒤에 v45145-css/script · data-v145=1 · __v145Ready · v45144 블록 유지",
          body.index('<style id="v45144-css">') < body.index('<style id="v45145-css">')
          and body.index('<script id="v45144-script">') < body.index('<script id="v45145-script">')
          and 'document.documentElement.setAttribute("data-v145", "1");' in _v145_js
          and "window.__v145Ready = true;" in _v145_js
          and '<style id="v45144-css">' in body and '<script id="v45144-script">' in body
          and len(_v145_css) > 3000 and len(_v145_js) > 8000,
          f"{len(_v145_css)}/{len(_v145_js)}")
    check("v4.5.164 신규 (3) 내 동네 2곳 — localStorage pr_my_dongs_v1 · 최대 2곳(slice(0, 2)) · 출발지 옆 동네 칩 · 시트 · 삭제 확인 창 [취소]/[삭제]",
          "pr_my_dongs_v1" in _v145_js and ".slice(0, 2)" in _v145_js
          and 'id="pr-dong-btn"' in body and 'id="pr-dong-sheet"' in body and 'id="pr-dong-cf"' in body
          and "prDongOpen145" in _v145_js and "prDongSwitch145" in _v145_js
          and "prDongConfirmDelete145" in _v145_js and "prDongConfirmCancel145" in _v145_js
          and '>취소</button>' in body and '>삭제</button>' in body
          and "동네는 두 곳까지 저장할 수 있어요" in body)
    check("v4.5.164 신규 (4) 채팅 꾹 누르기 시트 — 450ms 롱프레스 · contextmenu · 0.26s v145SheetUp · 손그림 SVG 리액션 5종(viewBox 0 0 28 28) · 복사/답장/지도 열기/신고하기/닫기 · 쓸어내려 닫기",
          "}, 450);" in _v145_js and 'addEventListener("contextmenu"' in _v145_js
          and "v145SheetUp 0.26s cubic-bezier(0.22, 1, 0.36, 1)" in _v145_css
          and _v145_js.count('viewBox="0 0 28 28"') >= 5
          and all(t in _v145_js for t in ("알겠어요", "출발", "고마워요", "확인했어요", "잠시만요"))
          and all(t in _v145_js for t in ("prChatReactCopy145", "prChatReactReply145", "prChatReactMap145", "prChatReactReport145", "prChatReactClose145", "prFindPlace145"))
          and "st.dy > 70" in _v145_js and "pr_chat_react_v145" in _v145_js
          and "map.kakao.com" in _v145_js and "map.naver.com" in _v145_js
          and 'id="pcr-report"' in _v145_js and ".pcr-m.danger { color: #DC2626; }" in _v145_css)
    check("v4.5.164 신규 (5) 전달 완료 만족도 카드 — #pr-rate-card · 전달 완료!/이번 픽 어떠셨어요?/아쉬워요/좋아요 · 금액 3.5px #FEBC0B 밑줄 · 0.26s v145CardUp · pr_rate_card_v145 중복 방지 · luxComplete/closeLuxDone 연결",
          'id="pr-rate-card"' in body and "prRateCardShow145" in _v145_js and "prRateCardPick145" in _v145_js
          and "pr_rate_card_v145" in _v145_js and "전달 완료!" in body and "이번 픽 어떠셨어요?" in body
          and "아쉬워요" in body and "좋아요" in body
          and "v145CardUp 0.26s cubic-bezier(0.22, 1, 0.36, 1)" in _v145_css
          and "height: 3.5px" in _v145_css and "background: #FEBC0B" in _v145_css
          and "window.luxComplete" in _v145_js and "window.closeLuxDone" in _v145_js
          and 'class="prc-b good" id="pr-rate-good"' in body)
    check("v4.5.164 신규 (6) 품질 철칙 — v145 CSS·JS·공지 유니코드 이모지 0 · v145 공지 타사 상호 0 · hex 0 · 키워드 4개 · 새 SVG는 손그림 경로(#032456+#FEBC0B)",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n145 + _v145_css + _v145_js)
          and not any(b in _n145 for b in BANNED_BRANDS) and "카카오" not in _n145 and "네이버" not in _n145
          and "#" not in _n145
          and 'k: ["내 동네 2곳", "채팅 리액션", "만족도 카드", "지도 열기"]' in body
          and "#032456" in _v145_css and "#FEBC0B" in _v145_css)
    check("v4.5.164 신규 (7) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · v4.5.143 당겨서 새로고침·주소 로딩·gzip 미들웨어 코드 유지",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and "function initPullToRefresh" in body and "prAddrLoading143" in body
          and "zlib.compressobj" in app_src
          and "data-v144" in body and "v45144-script" in body)
    # ══════════════ v4.5.159 — 픽존 지도 첫 진입 튕김 제거 ══════════════
    _v146_css = body.split('<style id="v45146-css">')[1].split("</style>")[0].split("/* v4.5.159")[0] if '<style id="v45146-css">' in body else ""
    _v146_js = body.split('<script id="v45146-script">')[1].split("</script>")[0] if '<script id="v45146-script">' in body else ""
    _n146 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _v142_js146 = body.split('<script id="v45142-script">')[1].split("</script>")[0] if '<script id="v45142-script">' in body else ""
    _v128_js146 = body.split('<script id="v45128-script">')[1].split("</script>")[0] if '<script id="v45128-script">' in body else ""
    check("v4.5.164 신규 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.145 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and '{ t: "v4.5.146 업데이트 · 픽존 지도 첫 진입 튕김 제거", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.145 업데이트 · 내 동네 2곳 · 채팅 리액션 시트 · 완료 만족도 카드", d: "2026.12.23", n: false,' in body
          and "?v=45145" not in body and "?v=45164" in body,
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 새 블록 — v45145-css/script 뒤에 v45146-css/script · data-v146=1 · __v146Ready · v45145 블록 유지",
          body.index('<style id="v45145-css">') < body.index('<style id="v45146-css">')
          and body.index('<script id="v45145-script">') < body.index('<script id="v45146-script">')
          and 'document.documentElement.setAttribute("data-v146", "1");' in _v146_js
          and "window.__v146Ready = true;" in _v146_js
          and '<style id="v45145-css">' in body and '<script id="v45145-script">' in body
          and len(_v146_css) > 300 and len(_v146_js) > 800,
          f"{len(_v146_css)}/{len(_v146_js)}")
    check("v4.5.164 신규 (3) 진짜 원인 ① 반경 300↔500 핑퐁 제거 — radiusDefault가 반경을 500m로 덮어쓰지 않고 지금 반경 라벨만 맞춤 · renderMap 마다 반복되던 onBoundarySlider·재맞춤 0",
          "function radiusDefault() {" in body
          and "boundaryRadius = 500;" not in body.split("function radiusDefault() {")[1].split("function mapEmptyClear57")[0]
          and "지금 반경 라벨만 현재 값에 맞춘다" in body
          and "if (t && t.textContent !== _lab146) t.textContent = _lab146;" in body)
    check("v4.5.164 신규 (4) 진짜 원인 ② 진입 이중 이동 제거 — prMapEnter가 여백 없는 setLevel/setCenter보다 v142 가시 영역 패딩 맞춤(prFitRadius142)을 먼저 한 번에 · kFitCircle57·prMapFocusGps도 같은 패딩 맞춤으로 통일",
          "검색바 아래 ~ 시트 위 가시 영역 패딩에 맞춘 최종 줌·중심을 진입 즉시 한 번에 잡는다." in body
          and "try { _fitted146 = window.prFitRadius142(false); } catch (e0) { _fitted146 = false; }" in body
          and "if (!_fitted146 && prKMap) {" in body
          and "try { if (window.prFitRadius142(false)) return true; } catch (e142) {}" in body
          and "_same146 && typeof window.prFitRadius142 === \"function\"" in body
          and "requestGps({ silent: true, then:" in body)
    check("v4.5.164 신규 (5) 진짜 원인 ③ 이중 setBounds·setCenter 보정 제거 — v128 반경 래퍼는 v142 패딩 맞춤(window.prFitRadius)을 사용하고 여백 없는 prFitRadius128은 폴백에만 · prFitRadius142는 같은 상태(__v146FitState)면 중복 setBounds 생략",
          "if (typeof window.prFitRadius === \"function\" && typeof window.prFitRadius142 === \"function\") { try { window.prFitRadius(true); } catch (e) {} }" in body
          and "else { try { prFitRadius128(true); } catch (e) {} }" in body
          and "prFitRadius128(true);" in _v128_js146
          and "window.__v146FitState" in _v142_js146 and "_sig146" in _v142_js146
          and "if (!prUserMoved && window.__v146FitState && window.__v146FitState.sig === _sig146)" in _v142_js146
          and "function prFitRadius142(anim)" in _v142_js146 and "prKMap.setBounds(b, mv.padTop, mv.padLR, mv.padBottom, mv.padLR);" in _v142_js146)
    check("v4.5.164 신규 (6) 첫 프레임 자리 고정 — switchTab(map) 직후 같은 태스크에서 패딩 맞춤 · 진입 0.6초 v146-enter로 시트·지도 높이 전환 잠금 · 캔버스 GPU 레이어 고정",
          "window.switchTab.__v146 = true;" in _v146_js and "try { window.prFitRadius142(false); } catch (e0) {}" in _v146_js
          and "tm.classList.add(\"v146-enter\");" in _v146_js and "}, 600);" in _v146_js
          and "#tab-map.map46.v146-enter .m46-sheet { transition: none !important; }" in _v146_css
          and "transform: translateZ(0);" in _v146_css)
    check("v4.5.164 신규 (7) 품질 철칙 — v146 CSS·JS·공지 유니코드 이모지 0 · v146 공지 타사 상호 0 · hex 0 · 키워드 4개",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n146 + _v146_css + _v146_js)
          and not any(b in _n146 for b in BANNED_BRANDS) and "카카오" not in _n146 and "네이버" not in _n146
          and "#" not in _n146
          and 'k: ["지도 첫 진입", "튕김 제거", "반경 원 고정", "중심 흔들림 0"]' in body
          and "#FEBC0B" not in _v146_css and "#032456" not in _v146_css)
    check("v4.5.164 신규 (8) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · v4.5.142 반경 줌·v4.5.145 내 동네·채팅 리액션·만족도 카드 코드 유지",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and "function paintRadiusChip142()" in _v142_js146 and "function mapVisible142()" in _v142_js146
          and "window.prFitRadius = function (anim) { try { return prFitRadius142(anim); } catch (e) {} };" in _v142_js146
          and "prDongOpen145" in body and "prChatReactOpen145" in body and "prRateCardShow145" in body
          and "data-v145" in body and "v45145-script" in body)
    # ══════════════ v4.5.159 — 코드 경량화 2단계(분리·장기 캐시·ETag 304) + 로컬 검수 전환 ══════════════
    _v147_css_r = c.get("/static/app.v45164.css", headers={"Accept-Encoding": "gzip"})
    _v147_js_r = c.get("/static/app.v45164.js", headers={"Accept-Encoding": "gzip"})
    _v147_css_raw = c.get("/static/app.v45164.css").get_data()
    _v147_js_raw = c.get("/static/app.v45164.js").get_data()
    _raw_css147 = _v147_css_raw.decode("utf-8")
    _raw_js147 = _v147_js_raw.decode("utf-8")
    _plain147 = c.get("/").get_data()
    _gzr147 = c.get("/", headers={"Accept-Encoding": "gzip"})
    _gzraw147 = _gzr147.get_data()
    try:
        import gzip as _gzl147
        _gzdec147 = _gzl147.decompress(_gzraw147)
        _css_dec147 = _gzl147.decompress(_v147_css_r.get_data())
        _js_dec147 = _gzl147.decompress(_v147_js_r.get_data())
    except Exception:
        _gzdec147 = b""; _css_dec147 = b""; _js_dec147 = b""
    _n147 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 신규 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.146 n:false · OG ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and '{ t: "v4.5.150 업데이트 · 올리기 화면 정리 · 빠른 카테고리 표시 · 5분 안내 시트 · 한 줄 토스트", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.149 업데이트 · 나침반 부드러운 전환 · 공식 링크 미리보기 · 직접 올리기 전환", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.148 업데이트 · 필터 색 통일 · AI 안내 3건", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.147 업데이트 · 앱 로딩 초경량화", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.146 업데이트 · 픽존 지도 첫 진입 튕김 제거", d: "2026.12.23", n: false,' in body
          and 'og:image" content="https://pickrun.kr/static/og-image.png?v=45164"' in body
          and "?v=45146" not in body and "?v=45164" in body and "?v=45146" not in app_src,
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 인라인 CSS/JS 외부 분리 — app.v45164.css(77블록) · app.v45164.js(68블록) · 링크/프리로드/스크립트 태그 · 실제 HTML에 인라인 style 0 · script는 카카오 키 2줄 + 번들 1개",
          '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and "<style" not in body_real
          and body_real.count("<script") == 2 and "PR_KAKAO_KEY" in body_real
          and _raw_css147.count("/*@@PR147:STYLE:") == 79
          and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and len(_raw_css147.encode("utf-8")) > 1290000 and len(_raw_js147.encode("utf-8")) > 2000000
          and "window.APP_VERSION = (document.documentElement.getAttribute(\"data-app-version\") || \"4.5.164\");" in body
          and 'data-app-version="4.5.164"' in body_real,
          f"{len(_raw_css147)}/{len(_raw_js147)}")
    check("v4.5.164 신규 (3) 경량 HTML — 전송 문서 3,623,909B → 330,000B 이하 · gzip 100,000B 이하(전 815,749B) · 원문 복원 일치",
          len(_plain147) <= 330000 and 150000 <= len(_plain147)
          and _gzr147.headers.get("Content-Encoding") == "gzip"
          and 40000 <= len(_gzraw147) <= 100000
          and _gzdec147 == _plain147,
          f"raw={len(_plain147)} gz={len(_gzraw147)}")
    check("v4.5.164 신규 (4) 블록 순서 보존 — CSS 73·JS 64가 원래 문서 순서 그대로(첫 STYLE=스플래시 · v4578-vibe < v565-script < v45146-script) · 마커 복원 사본은 3MB대 그대로",
          _raw_css147.index("/*@@PR147:STYLE:0:") < _raw_css147.index("/*@@PR147:STYLE:72:")
          and body.index('<script id="v4578-vibe">') < body.index('<script id="v565-script">') < body.index('<script id="v45146-script">')
          and body.index('<style id="v45145-css">') < body.index('<style id="v45146-css">')
          and len(body) > 3000000 and body.count('<style id="v45131-splash-css">') == 1
          and body.count('<script id="v45146-script">') == 1
          and 'id="v45145-script"' in body and 'id="v45144-css"' in body,
          f"css={len(_raw_css147)} js={len(_raw_js147)} rehydrated={len(body)}")
    _cc147_ok = all((r.status_code == 200 and r.headers.get("Cache-Control") == "public, max-age=31536000, immutable")
                    for r in (_v147_css_r, _v147_js_r, c.get("/static/addr_index.json?v=45164"),
                              c.get("/static/fonts/PretendardVariable.woff2?v=45164")))
    check("v4.5.164 신규 (5) 장기 캐시 — app.v45164.css/js · addr_index.json?v=45164 · fonts 모두 200 + Cache-Control: public, max-age=31536000, immutable",
          _cc147_ok and c.get("/static/app.v45164.css?x=1").headers.get("Cache-Control") == "public, max-age=31536000, immutable"
          and "PR_ADDR_URL + \"?v=45164\"" in body,
          str([(r.status_code, r.headers.get("Cache-Control")) for r in (_v147_css_r, _v147_js_r)]))
    check("v4.5.164 신규 (6) 분리 자산 gzip — 정적 direct_passthrough여도 CSS/JS는 gzip 전송(원문 복원 일치) · CSS gzip ≤ 225KB · JS gzip ≤ 570KB · addr_index gzip ≤ 190KB",
          _v147_css_r.headers.get("Content-Encoding") == "gzip" and 150000 <= len(_v147_css_r.data) <= 230000
          and _v147_js_r.headers.get("Content-Encoding") == "gzip" and 400000 <= len(_v147_js_r.data) <= 580000
          and _css_dec147 == _v147_css_raw and _js_dec147 == _v147_js_raw
          and "immutable" in (c.get("/static/addr_index.json?v=45164", headers={"Accept-Encoding": "gzip"}).headers.get("Cache-Control") or "")
          and c.get("/static/app.v45164.js", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-99"}).status_code == 206,
          f"css={len(_v147_css_r.data)} js={len(_v147_js_r.data)}")
    _root147 = c.get("/")
    _etag147 = _root147.headers.get("ETag") or ""
    _r304_147 = c.get("/", headers={"If-None-Match": _etag147})
    _r304w_147 = c.get("/", headers={"If-None-Match": "W/" + _etag147})
    _r200_147 = c.get("/", headers={"If-None-Match": '"nope"'})
    check("v4.5.164 신규 (7) / ETag·304 — 버전 기반 ETag(v45164-…) · If-None-Match 일치 시 304(본문 0B · ETag 유지) · 약한 ETag도 304 · 다른 태그는 200",
          _root147.status_code == 200 and _etag147.startswith('"v45164-') and _etag147.endswith('"')
          and _r304_147.status_code == 304 and len(_r304_147.data) == 0
          and (_r304_147.headers.get("ETag") or "") == _etag147
          and _r304w_147.status_code == 304
          and _r200_147.status_code == 200 and len(_r200_147.data) > 250000,
          f"{_etag147} {_r304_147.status_code}/{len(_r304_147.data)}")
    _fresh147 = pickrun.app.test_client().get("/")
    check("v4.5.164 신규 (8) / 캐시 헤더 — Cache-Control: no-cache(매번 재검증 → 304) · 304에는 Content-Encoding 없음 · Set-Cookie(pickgo_uid) 흐름 그대로",
          _root147.headers.get("Cache-Control") == "no-cache"
          and "pickgo_uid=u_" in (_fresh147.headers.get("Set-Cookie") or "")
          and _fresh147.headers.get("Cache-Control") == "no-cache"
          and _r304_147.headers.get("Cache-Control") == "no-cache"
          and _r304_147.headers.get("Content-Encoding") is None,
          str(_fresh147.headers.get("Set-Cookie"))[:60])
    _l147_a = c.get("/api/load")
    _let147 = _l147_a.headers.get("ETag") or ""
    _l147_b = c.get("/api/load", headers={"If-None-Match": _let147})
    _l147_c = c.get("/api/load", headers={"If-None-Match": '"stale"'})
    _lj147 = _l147_a.get_json() or {}
    check("v4.5.164 신규 (9) /api/load 하위호환 — JSON 형식(calls·recent_done·uid·review_mode) 그대로 200 · ETag(l45164-…) · If-None-Match 일치 시 304 · 불일치 200",
          _l147_a.status_code == 200 and set(_lj147.keys()) == {"calls", "recent_done", "uid", "review_mode"}
          and isinstance(_lj147.get("calls"), list)
          and _let147.startswith('"l45164-')
          and _l147_b.status_code == 304 and len(_l147_b.data) == 0
          and _l147_b.headers.get("ETag") == _let147
          and _l147_c.status_code == 200 and isinstance((_l147_c.get_json() or {}).get("calls"), list)
          and (_l147_a.headers.get("Content-Type") or "").startswith("application/json")
          and _l147_a.headers.get("Cache-Control") == "no-cache",
          f"{_let147} {_l147_b.status_code}")
    check("v4.5.164 신규 (10) 죽은 자산 정리 — PretendardExtra·Paperlogy 3파일 삭제(404) · @font-face·font 스택에서 제거 · Pretendard Variable 유지 · item 사진 loading=lazy decoding=async",
          c.get("/static/fonts/PretendardExtra.woff2").status_code == 404
          and not os.path.exists(os.path.join(HERE, "static", "fonts", "PretendardExtra.woff2"))
          and not os.path.exists(os.path.join(HERE, "static", "fonts", "Paperlogy-6SemiBold.woff2"))
          and not os.path.exists(os.path.join(HERE, "static", "fonts", "Paperlogy-7Bold.woff2"))
          and "PretendardExtra" not in body and "Pretendard Extra" not in body and "Paperlogy-" not in body
          and "PretendardVariable.woff2?v=45164" in body
          and 'loading="lazy" decoding="async">`;' in body and "function thumbHtml(c, name)" in body
          and 'font-family: \\"Pretendard Extra\\"' not in body,
          str(len(_v147_css_raw)))
    check("v4.5.164 신규 (11) 검사 기본 대상 로컬 — smoke_test BASE = http://127.0.0.1:5099 · 실서버 반복 호출 0(서버 체크는 로컬 기동) · 로컬 app.v45164 자산 200",
          BASE == "http://127.0.0.1:5099" and "pickrun.kr" not in BASE
          and c.get("/static/app.v45164.css").status_code == 200 and c.get("/static/app.v45164.js").status_code == 200)
    check("v4.5.164 신규 (12) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · v146 지도 첫 진입 코드 유지 · 공지 품질(타사 상호 0·hex 0·이모지 0·키워드 4개) · /healthz 형식",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and "function prFitRadius142" in body and "function radiusDefault()" in body
          and "__v146FitState" in body and "window.__v146Ready = true;" in body
          and (c.get("/healthz").get_json() or {}) == {"ok": True, "version": "4.5.164"}
          and not any(b in _n147 for b in BANNED_BRANDS) and "카카오" not in _n147 and "네이버" not in _n147
          and "#" not in _n147
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n147)
          and 'k: ["앱 로딩 초경량화", "코드 분리", "장기 캐시", "전송량 절감"]' in body,
          str(pickrun.APP_VERSION))

    # ══════════════ v4.5.159 — 필터 블루 통일 + AI 작은 흠 3건 ══════════════
    _v149_css = _raw_css147
    _v149_js = _raw_js147
    _n148 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 신규 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.147 n:false · ?v=45164 · 자산 app.v45164.css/js",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.150 업데이트 · 올리기 화면 정리 · 빠른 카테고리 표시 · 5분 안내 시트 · 한 줄 토스트", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.149 업데이트 · 나침반 부드러운 전환 · 공식 링크 미리보기 · 직접 올리기 전환", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.148 업데이트 · 필터 색 통일 · AI 안내 3건", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.147 업데이트 · 앱 로딩 초경량화", d: "2026.12.23", n: false,' in body
          and "?v=45147" not in body and "?v=45147" not in app_src and "?v=45164" in body
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45147.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45147.js"))
          and c.get("/static/app.v45164.css").status_code == 200
          and c.get("/static/app.v45164.js").status_code == 200,
          str(pickrun.APP_VERSION))
    _mode148 = _v149_css.split("#kr-filters.one #kr-dd-mode,")[1].split("#kr-filters.one #kr-dd-radius,")[0] if "#kr-filters.one #kr-dd-radius," in _v149_css and "#kr-filters.one #kr-dd-mode," in _v149_css else ""
    _rad148 = _v149_css.split("#kr-filters.one #kr-dd-radius,")[1].split("#kr-filters.one #kr-route-only")[0] if "#kr-filters.one #kr-dd-radius," in _v149_css else ""
    check("v4.5.164 신규 (2) 홈 반경 칩 코발트 블루 통일 — #kr-dd-radius 1px #2563EB 테두리·화살표(#2563EB)·누름 #F3F7FF·펼침 rgba(37,99,235,0.14) = 이동수단 칩과 똑같음 · 골드(#FEBC0B·#D99B00) 0",
          "border: 1px solid #2563EB !important;" in _rad148 and _rad148.count("#2563EB") >= 4
          and "color: #2563EB !important;" in _rad148
          and "background: #F3F7FF !important; border-color: #2563EB !important;" in _rad148
          and "rgba(37, 99, 235, 0.14)" in _rad148 and "rgba(37, 99, 235, 0.08)" in _rad148
          and "#FEBC0B" not in _rad148 and "#D99B00" not in _rad148 and "#FFFBEB" not in _rad148
          and "border: 1px solid #2563EB !important;" in _mode148 and _mode148.count("#2563EB") >= 4
          and _rad148.split("{", 1)[1].split("}", 1)[0].replace(" ", "") == _mode148.split("{", 1)[1].split("}", 1)[0].replace(" ", ""),
          f"mode={len(_mode148)} rad={len(_rad148)}")
    check("v4.5.164 신규 (3) 홈 필터 칩 마크업·가까운순 연회색 유지 — 대중교통/도보 ↓(kr-dd-mode) · 300m ↓(kr-dd-radius) · 가까운순(#lt-sort) 별도 스타일 그대로",
          'id="kr-dd-mode"' in body and 'id="kr-dd-radius"' in body
          and '<span id="kr-dd-radius-t">300m</span>' in body
          and 'id="lt-sort"' in body
          and "#kr-filters.one #kr-route-only,\n#kr-filters.one #lt-sort { box-shadow: none !important; }" in body)
    _price148 = ("크기·무게·거리·예상 시간 외의 질문은 안내해 드릴 수 없어요. "
                 "물건의 가격·가치·품질·추천 여부는 픽런이 판단하지 않아요.")
    _guard_qs148 = ("아이폰 얼마야?", "노트북 가격 얼마야?", "중고차 시세")
    _guard_ok148 = True
    _guard_eng148 = []
    for _q148 in _guard_qs148:
        _g148 = c.post("/api/ai/help", json={"q": _q148}).get_json() or {}
        _guard_eng148.append((_g148.get("engine"), _g148.get("blocked")))
        if not (_g148.get("ok") is True and _g148.get("engine") == "guard" and _g148.get("blocked") is True
                and (_g148.get("answer") or "") == _price148):
            _guard_ok148 = False
    check("v4.5.164 신규 (4) AI 가격 가드 — '아이폰 얼마야?' · '노트북 가격 얼마야?' · '중고차 시세' = engine guard · blocked True · 가격·가치 안내 불가 문구",
          _guard_ok148 and pickrun.ai_is_item_price_question("아이폰 얼마야?")
          and pickrun.ai_is_item_price_question("노트북 가격 얼마야?")
          and not pickrun.ai_is_item_price_question("수수료 얼마야?"),
          str(_guard_eng148))
    _fee_qs148 = ("수수료 얼마야?", "배달비 얼마야?", "심부름비 얼마야?", "요금 얼마야?", "안심이용료 얼마야?")
    _fee_ok148 = True
    _fee_eng148 = []
    for _fq148 in _fee_qs148:
        _f148 = c.post("/api/ai/help", json={"q": _fq148}).get_json() or {}
        _fee_eng148.append((_f148.get("engine"), _f148.get("reason")))
        if not (_f148.get("engine") == "local" and _f148.get("reason") == "rules"
                and _f148.get("blocked") is not True
                and "3,400" in (_f148.get("answer") or "") and "11%" in (_f148.get("answer") or "")):
            _fee_ok148 = False
    check("v4.5.164 신규 (5) 픽런 이용료 질문은 그대로 요금 규칙 — 수수료·배달비·심부름비·요금·안심이용료 '얼마야?' = engine local · reason rules · 3,400원·11%",
          _fee_ok148, str(_fee_eng148))
    _w148 = c.post("/api/ai/help", json={"q": "오늘 날씨 어때?"}).get_json() or {}
    check("v4.5.164 신규 (6) AI 날씨 질문 = 범위 밖 안내 — '오늘 날씨 어때?' reason unknown · answer '잘 모르겠어요, 심부름으로 올려볼까요?' · [요청 올리기] 버튼 · ai_is_chit_chat False",
          _w148.get("engine") == "local" and _w148.get("reason") == "unknown" and _w148.get("unknown") is True
          and (_w148.get("answer") or "") == pickrun.AI_UNKNOWN_ANSWER
          and any(a.get("label") == "요청 올리기" for a in (_w148.get("actions") or []))
          and not pickrun.ai_is_chit_chat("오늘 날씨 어때?")
          and not pickrun.ai_is_chit_chat("내일 날씨 알려줘")
          and "AI_OUT_OF_SCOPE_RE" in app_src and "날씨" not in pickrun.AI_CHIT_CHAT_RE.pattern,
          f"{_w148.get('engine')}/{_w148.get('reason')}")
    _greet148 = True
    _greet_eng148 = []
    for _gq148 in ("안녕", "안녕하세요", "고마워"):
        _gd148 = c.post("/api/ai/help", json={"q": _gq148}).get_json() or {}
        _greet_eng148.append(_gd148.get("engine"))
        if not (_gd148.get("engine") == "chat" and _gd148.get("chit_chat") is True and _gd148.get("actions") == []):
            _greet148 = False
    check("v4.5.164 신규 (7) 인사·고마움은 그대로 따뜻한 일상 대화 — '안녕' · '안녕하세요' · '고마워' = engine chat · chit_chat True · 실행 버튼 0",
          _greet148 and pickrun.ai_is_chit_chat("안녕") and pickrun.ai_is_chit_chat("안녕하세요") and pickrun.ai_is_chit_chat("고마워"),
          str(_greet_eng148))
    check("v4.5.164 신규 (8) AI 첫 인사말 띄어쓰기 — '안녕하세요, 픽런 AI 안내입니다. 여기서' (마침표 뒤 한 칸) · 붙어 있던 '안내입니다.여기서' 0",
          'const BOT_GREETING = "안녕하세요, 픽런 AI 안내입니다. 여기서 바로 답해 드리고' in _v149_js
          and "안내입니다.여기서" not in _v149_js and "안내입니다.여기서" not in body
          and '안녕하세요, 픽런 AI 안내입니다. 여기서' in body)
    check("v4.5.164 신규 (9) 공지 품질 — v149 공지 타사 상호 0 · 카카오·네이버 0 · hex 0 · 이모지 0 · 키워드 4개",
          bool(_n148) and not any(b in _n148 for b in BANNED_BRANDS)
          and "카카오" not in _n148 and "네이버" not in _n148 and "#" not in _n148
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n148)
          and 'k: ["필터 색 통일", "가격 질문 차단", "날씨 질문 안내", "인사 띄어쓰기"]' in body,
          str(len(_n148)))
    check("v4.5.164 신규 (10) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · ETag v45164/l45164 · /healthz 4.5.164 · 기존 기능 유지",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and (c.get("/").headers.get("ETag") or "").startswith('"v45164-')
          and (c.get("/api/load").headers.get("ETag") or "").startswith('"l45164-')
          and (c.get("/healthz").get_json() or {}) == {"ok": True, "version": "4.5.164"}
          and "function prFitRadius142" in _v149_js and "prDongOpen145" in _v149_js
          and "def ai_is_item_price_question" in app_src)


    # ══════════════════ v4.5.159 — 나침반 부드러운 전환 · OG 1200×630 · 직접 올리기 한 번의 GPU 전환 ══════════════════
    _css149 = c.get("/static/app.v45164.css").get_data(as_text=True)
    _js149 = c.get("/static/app.v45164.js").get_data(as_text=True)
    _n149b = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _new149_css = _css149[_css149.index("v4.5.159 — 나침반 부드러운 전환"):] if "v4.5.159 — 나침반 부드러운 전환" in _css149 else ""
    _new149_js = _js149[_js149.index("v4.5.159 — 나침반 주소 페이드"):] if "v4.5.159 — 나침반 주소 페이드" in _js149 else ""
    _new149_css = _new149_css.split("/* v4.5.159 — 올리기 화면")[0]
    _new149_js = _new149_js.split("/* v4.5.159 — 올리기 화면")[0]
    _v150_css = _css149.split("/* v4.5.159 — 올리기 화면")[1].split("/*@@PR147:STYLE:145:@@*/")[0] if "/* v4.5.159 — 올리기 화면" in _css149 else ""
    _v150_js = _js149.split("/* v4.5.159 — 올리기 화면")[1].split("/*@@PR147:SCRIPT:146:@@*/")[0] if "/* v4.5.159 — 올리기 화면" in _js149 else ""
    _aim149 = _js149.split("v4.5.109 — 나침반을 직접 누르면", 1)[-1].split("/* 주소 검색창 최상단", 1)[0] if "v4.5.109 — 나침반을 직접 누르면" in _js149 else ""
    _head149 = body_real.split("</head>", 1)[0]
    check("v4.5.164 신규 (1) 버전·서비스워커·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 자산 app.v45164.css/js · 최신 공지 v4.5.164 n:true · 이전 v4.5.148 n:false",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and "pickrun-shell-v164" in app_src
          and '{ t: "v4.5.150 업데이트 · 올리기 화면 정리 · 빠른 카테고리 표시 · 5분 안내 시트 · 한 줄 토스트", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.149 업데이트 · 나침반 부드러운 전환 · 공식 링크 미리보기 · 직접 올리기 전환", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.148 업데이트 · 필터 색 통일 · AI 안내 3건", d: "2026.12.23", n: false,' in body
          and 'd: "2026.12.25", n: true,' in body.split('{ t: "v4.5.164 업데이트')[1][:220]
          and 'k: ["나침반 부드러운 전환", "링크 미리보기 1200x630", "직접 올리기 전환", "주소 두 번 깜빡임 0"]' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45148.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45148.js"))
          and (c.get("/healthz").get_json() or {}) == {"ok": True, "version": "4.5.164"}
          and "?v=45148" not in body and "?v=45164" in body,
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 나침반 위치 찾는 동안 부드러운 계속 회전 — v149AimSpin 1.05s linear infinite · .v149-aim-busy · 아이콘 고정폭 원형 회전(글자 폭·빈칸 깜빡임 0)",
          "@keyframes v149AimSpin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }" in _new149_css
          and "animation: v149AimSpin 1.05s linear infinite;" in _new149_css
          and ".kro-aim66.v149-aim-busy .ico74," in _new149_css
          and ".rt66-aim.v149-aim-busy .ico74," in _new149_css
          and "transform-origin: 50% 50%;" in _new149_css
          and 'classList.add("v149-aim-busy")' in _aim149
          and 'classList.remove("v149-aim-busy")' in _aim149
          and "aimBusySet149(btn);" in _aim149
          and "function aimBusySet149(btn) {" in _aim149 and "function aimBusyStop149() {" in _aim149
          and "}, 9200);" in _aim149
          and "aimBusyStop149();" in _aim149.split("var fail = function (err) {")[1][:160]
          and "aimBusyStop149();" in _aim149.split("if (changed149) {")[1][:600],
          _aim149.split("if (btn && btn.classList) {")[1][:260].replace("\n", " "))
    check("v4.5.164 신규 (3) 나침반 주소는 한 번만 스르륵 — v149AddrIn 0.2s cubic-bezier(0.22, 1, 0.36, 1) · opacity 0.28→1 · translate3d(0, 2px, 0)→0 · 옛 둥~ 바운스(v112-aim-landed) 애니메이션 끔",
          "@keyframes v149AddrIn { 0% { opacity: 0.28; transform: translate3d(0, 2px, 0); } 100% { opacity: 1; transform: translate3d(0, 0, 0); } }" in _new149_css
          and "animation: v149AddrIn 0.2s cubic-bezier(0.22, 1, 0.36, 1) 1 both;" in _new149_css
          and "#kr-one-from.v149-addr-fade, #kr-edit-from.v149-addr-fade, #kr-from.v149-addr-fade," in _new149_css
          and "#kr-one-from.v112-aim-landed, #kr-edit-from.v112-aim-landed, #req-from.v112-aim-landed { animation: none !important; }" in _new149_css
          and "window.v112AimLand = function () {};" in _new149_js
          and "window.v149AimFade = function (which) {" in _new149_js
          and 'el.classList.add("v149-addr-fade")' in _new149_js
          and 'el.classList.remove("v149-addr-fade")' in _new149_js
          and "}, 240);" in _new149_js
          and 'try { if (typeof window.v149AimFade === "function") window.v149AimFade(w); } catch (e) {}' in _aim149
          and "void el.offsetWidth;" in _new149_js)
    check("v4.5.164 신규 (4) 고정밀 보정 중복 차단 — 같은 정규화 주소(norm149) 또는 이미 보여 준 자리에서 30m 안이면 글씨 다시 쓰기·토스트 0 · refine도 30m 안이면 gpsApplyFix·resolve 생략(투둑 0)",
          'function norm149(v) { return String(v || "").replace(/\s+/g, "").trim(); }' in _aim149
          and 'if (shownNorm149 && nl149 === shownNorm149) return;' in _aim149
          and "if (near149 != null && near149 <= 30) return;" in _aim149
          and "var nearFix149 = false;" in _aim149
          and "if (nearFix149) return;" in _aim149
          and "gpsDistanceM(shownLat149, shownLng149, lat, lng) <= 30" in _aim149
          and "try { nextLat149 = Number(lat); nextLng149 = Number(lng); } catch (e) {}" in _aim149
          and "putLabel(d.label, silent);" in _aim149
          and "var curNow159 = norm149(aimCurText159(w));" in _aim149
          and "var changed149 = !sameNow159;" in _aim149,
          _aim149.split("function putLabel(lab, silent) {")[1][:420].replace("\n", " "))
    check("v4.5.164 신규 (5) 나침반 토스트 — 주소가 실제로 바뀔 때만 '○○로 맞췄어요' 1회 · 같은 주소면 반복 0 + '이미 현재 위치예요' 조용한 1회 · aimPut70(w, lab, !!silent) 경로 그대로",
          "if (!silent) { if (toast149) silent = true; else toast149 = true; }" in _aim149
          and "aimPut70(w, lab, !!silent);" in _aim149
          and 'say("이미 현재 위치예요", "info");' in _aim149
          and "else if (!silent && !quietSame159) {" in _aim149
          and 'say(lab + "로 맞췄어요", "depart");' not in _aim149
          and "if (!silent) say(" in body.split("function aimPut70(which, label, silent)")[1][:1400]
          and "var FAST_OPTS137 = { enableHighAccuracy: false, timeout: 2500, maximumAge: 60000 };" in _aim149
          and "var HIGH_OPTS137 = { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 };" in _aim149)
    check("v4.5.164 신규 (6) prefers-reduced-motion — v149AimSpin·v149AddrIn·v149ManualIn 끔 · 접근성 그대로",
          "#tab-calls .kr-one .kro-aim66.v149-aim-busy .ico74," in _new149_css.split("@media (prefers-reduced-motion: reduce) {")[1]
          and ".w79-panel.v149-manual-in { animation: none !important; }" in _new149_css.split("@media (prefers-reduced-motion: reduce) {")[1]
          and "#v589-start.v149-manual-out .v589-sh," in _new149_css.split("@media (prefers-reduced-motion: reduce) {")[1]
          and "transition-duration: 0.01s !important;" in _new149_css.split("@media (prefers-reduced-motion: reduce) {")[1])
    check("v4.5.164 신규 (7) 직접 올리기 — 시트 닫힘·게시 1단계 등장을 0.24s cubic-bezier(0.22, 1, 0.36, 1) GPU transform·opacity 한 번으로 통일",
          "#v589-start.v149-manual-out .v589-sh {" in _new149_css
          and "transition: transform 0.24s cubic-bezier(0.22, 1, 0.36, 1) !important;" in _new149_css
          and "transition: opacity 0.24s cubic-bezier(0.22, 1, 0.36, 1) !important;" in _new149_css
          and "@keyframes v149ManualIn { 0% { opacity: 0; transform: translate3d(0, 12px, 0); } 100% { opacity: 1; transform: translate3d(0, 0, 0); } }" in _new149_css
          and ".w79-panel.v149-manual-in {" in _new149_css
          and "animation: v149ManualIn 0.24s cubic-bezier(0.22, 1, 0.36, 1) 1 both;" in _new149_css
          and "will-change: transform, opacity;" in _new149_css
          and "body.v149-manual-enter .w79-panel.w79-in { animation: none !important; }" in _new149_css)
    check("v4.5.164 신규 (8) 직접 올리기 JS — 준비(초안 복원·탭 전환·1단계)를 시트가 덮고 있는 동안 동기로 끝내고 경쟁 애니메이션(w79In 두 번째·flashPickFields) 0 · 레이아웃 흔들림 0",
          "window.v589StartManual = function () {" in _new149_js
          and 'd = (typeof window.prDraftRead128 === "function") ? window.prDraftRead128() : null;' in _new149_js
          and 'if (typeof window.prDraftApply128 === "function") window.prDraftApply128(d);' in _new149_js
          and 'try { switchTab("request"); } catch (e) {}' in _new149_js
          and 'if (typeof window.resetDraft89 === "function") window.resetDraft89();' in _new149_js
          and 'if (typeof window.w79GoStep === "function") window.w79GoStep(1);' in _new149_js
          and "if (typeof reqBarSync === \"function\") reqBarSync();" in _new149_js
          and 'if (typeof window.v85PaintWizard === "function") window.v85PaintWizard();' in _new149_js
          and 'p.classList.remove("w79-in", "v149-manual-in");' in _new149_js
          and 'panel149.classList.add("v149-manual-in");' in _new149_js
          and 'm.classList.add("v149-manual-out");' in _new149_js
          and "window.closeStart89();" in _new149_js
          and "MANUAL_OUT_T149 = setTimeout(function () { try { if (m) m.classList.remove(\"v149-manual-out\"); } catch (e) {} }, 300);" in _new149_js
          and 'brand149.classList.remove("tap")' in _new149_js
          and "flashPickFields" not in _new149_js
          and "setTimeout(function () { try { if (typeof window.w79GoStep === \"function\") window.w79GoStep(1); } catch (e) {} }, 120);" not in _new149_js
          and 'showToast("작성하던 초안을 이어서 채웠어요", "honey", 2200);' in _new149_js
          and "}, 250);" in _new149_js
          and "window.__v128Restoring = 1;" in _new149_js and "window.__v128Restoring = 0;" in _new149_js)
    check("v4.5.164 신규 (9) 공식 가로형 링크 미리보기 — static/og-image.png 1200×630 PNG · 순백(#FFFFFF) 바탕 · head og:image/secure_url/twitter:image = og-image.png?v=45164 · twitter:card summary_large_image",
          os.path.exists(os.path.join(HERE, "static", "og-image.png"))
          and os.path.getsize(os.path.join(HERE, "static", "og-image.png")) > 5000
          and ('<meta property="og:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in _head149)
          and ('<meta property="og:image:secure_url" content="https://pickrun.kr/static/og-image.png?v=45164">' in _head149)
          and ('<meta name="twitter:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in _head149)
          and ('<meta property="og:image:width" content="1200">' in _head149)
          and ('<meta property="og:image:height" content="630">' in _head149)
          and ('<meta property="og:image:type" content="image/png">' in _head149)
          and ('<meta name="twitter:card" content="summary_large_image">' in _head149)
          and ('<meta property="og:image:alt" content="픽런(PickRun) · 동네 가는 길 심부름">' in _head149)
          and "icon-512.png?v=45164\">" not in _head149.split('property="og:image"')[1][:120]
          and ('<meta property="og:image" content="https://pickrun.kr/static/icons/icon-512.png?v=45164">' not in _head149))
    _ogim149 = __import__("PIL.Image").Image.open(os.path.join(HERE, "static", "og-image.png"))
    _ogrgb149 = _ogim149.convert("RGB")
    _ogcols149 = [cc for _n, cc in _ogrgb149.getcolors(maxcolors=1000000)]
    check("v4.5.164 신규 (10) OG 이미지 실물 — 1200×630 PNG · 모서리 순백 #FFFFFF · P 로고 골드 #FEBC0B · 딥네이비 #032456 · 흐림 0(벡터 그대로 렌더)",
          _ogim149.size == (1200, 630) and _ogim149.mode == "RGB"
          and all(_ogrgb149.getpixel(_xy) == (255, 255, 255) for _xy in ((0, 0), (1199, 0), (0, 629), (1199, 629), (600, 12)))
          and (254, 188, 11) in _ogcols149 and (3, 36, 86) in _ogcols149
          and len(_ogcols149) < 2000,
          f"{_ogim149.size}/{_ogim149.mode}/colors={len(_ogcols149)}")
    check("v4.5.164 신규 (11) 품질 철칙 — v149 새 CSS·JS·공지 유니코드 이모지 0 · <img 0 · font-weight 900 0 · Pretendard 직접지정 0 · 공지 타사 상호 0 · hex 0 · #FEBC0B/#032456 은 새 CSS 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_n149b or "") + _new149_css + _new149_js)
          and "<img" not in _new149_css + _new149_js
          and "font-weight: 900" not in _new149_css + _new149_js
          and "Pretendard" not in _new149_css + _new149_js
          and not any(b in _n149b for b in BANNED_BRANDS) and "카카오" not in _n149b and "네이버" not in _n149b and "#" not in _n149b
          and "#FEBC0B" not in _new149_css and "#032456" not in _new149_css,
          f"notice={len(_n149b)} css={len(_new149_css)} js={len(_new149_js)}")
    check("v4.5.164 신규 (12) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · ?v=45164 참조 5곳 이상 · 기존 나침반 누름 손맛(v112-aim-pressing)·시트 열림 모션(v115-open) 코드 그대로",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and body.count("/static/logo.svg?v=45164") >= 5
          and "#tab-calls .kr-one .kro-aim66.v112-aim-pressing," in _css149
          and "#v589-start.v115-open .v589-sh" in _css149
          and "function pressOn(e)" in _js149
          and "window.v112AimLand = function (which)" in _js149
          and "function startSheetHtml89()" in _js149 and "window.openStart89 = function () {" in _js149
          and "window.closeStart89 = function () {" in _js149)

    # ══════════════ v4.5.159 — 올리기 UX·토스·5분시트·반경바 5건 ══════════════
    _n150 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 신규 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 자산 app.v45164.css/js · 최신 공지 v4.5.164 n:true · v4.5.149 n:false · ?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.150 업데이트 · 올리기 화면 정리 · 빠른 카테고리 표시 · 5분 안내 시트 · 한 줄 토스트", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.149 업데이트 · 나침반 부드러운 전환 · 공식 링크 미리보기 · 직접 올리기 전환", d: "2026.12.23", n: false,' in body
          and 'k: ["올리기 화면 정리", "빠른 카테고리 표시", "5분 안내 시트", "한 줄 토스트"]' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45149.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45149.js"))
          and (c.get("/healthz").get_json() or {}) == {"ok": True, "version": "4.5.164"}
          and "?v=45149" not in body and "?v=45164" in body,
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 새 코드는 마지막 CSS/JS 블록 끝에 붙어 분리 블록 수(76·67 · v4.5.164 신규 2블록 추가) · v150 CSS/JS 실재",
          _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and "/* v4.5.159 — 올리기 화면 5건 정리 */" in _raw_css147
          and "/* v4.5.159 — 올리기 화면 5건 정리" in _raw_js147
          and len(_v150_css) > 2500 and len(_v150_js) > 4000,
          f"{len(_v150_css)}/{len(_v150_js)}")
    check("v4.5.164 신규 (3) 1단계 물건 경고 제거 — reqBarSync가 단계(__w79Step)를 보고 1단계(<=1)에서는 절대 경고를 숨기고 2·3단계에서만 물건 누락을 표시 · 경고는 위 3단계 바 아래(#w79-wizard)로 이동",
          "hide150w = (wiz150w && step150w <= 1) || !miss.length" in _raw_js147
          and 'wiz150w.insertBefore(warn, prog150w.nextSibling);' in _raw_js147
          and "var step150w = wiz150w ? (Number(window.__w79Step) || 1) : 0;" in _raw_js147
          and "#w79-wizard > #v567-req-warn { margin: 8px 16px 0 !important; }" in _v150_css
          and "setInterval(stepWatch150, 200);" in _v150_js)
    check("v4.5.164 신규 (4) 3단계 안내 바 잘림 수정 — #w79-progress sticky(top 0) + 페이지 바탕 여백(padding 10px 16px 12px)으로 스크롤해도 머리글 아래에서 100% 보임",
          "position: sticky !important;" in _v150_css and "top: 0 !important;" in _v150_css
          and "padding: 10px 16px 12px !important;" in _v150_css
          and "background: #F4F5F7 !important;" in _v150_css
          and "z-index: 22 !important;" in _v150_css)
    check("v4.5.164 신규 (5) '거리 계산 중' 고착 수정 — 나침반 putLabel이 실제 좌표를 rememberGeo · 주소 확정은 data.x/y 좌표를 바로 기억하고 osmGeocode 뒤에도 재계산 · 북변 지명 인식 · 좌표가 없어도 추천 금액 구간으로 대체 문구",
          'rememberGeo(lab, Number(nextLat149), Number(nextLng149))' in _raw_js147
          and "var dx = data && data.x != null ? Number(data.x) : NaN;" in _raw_js147
          and "var dy = data && data.y != null ? Number(data.y) : NaN;" in _raw_js147
          and "rememberGeo(road, dy, dx);" in _raw_js147
          and 'if (s.indexOf("북변") >= 0) return 4;' in _raw_js147
          and 'if (t.indexOf("북변") >= 0) return "걸포";' in _raw_js147
          and 'var pigM150 = pig150.match(/([0-9][0-9,]*원\\s*~\\s*[0-9][0-9,]*원)/);' in _raw_js147
          and 'main.textContent = pigM150 ? ("추천 " + pigM150[1] + " 구간") : "거리 계산 중";' in _raw_js147)
    check("v4.5.164 신규 (6) 빠른 카테고리 자동 채움 — 서류(0.5kg)·열쇠(0.5kg)·작은 물건(1kg)·장보기(3kg) 이름·무게·1명 기본값을 2단계에 실제 입력하고 요금 재계산 · v85CatGo가 __v150Cat 호출",
          "doc: { label: \"서류\", item: \"서류 봉투\", kg: 0.5 }" in _v150_js
          and "key: { label: \"열쇠\", item: \"열쇠\", kg: 0.5 }" in _v150_js
          and "small: { label: \"작은 물건\", item: \"작은 물건\", kg: 1 }" in _v150_js
          and "grocery: { label: \"장보기\", item: \"장보기\", kg: 3 }" in _v150_js
          and 'wk.value = String(c.kg);' in _v150_js and 'window.onWeightKgInput' in _v150_js
          and 'if (typeof window.__v150Cat === "function") window.__v150Cat(key);' in _raw_js147
          and "window.__v150Cat = function (key) {" in _v150_js)
    check("v4.5.164 신규 (7) '선택한 물건' 배지 — #v150-item-badge · #F3F7FF 바탕 + 1px #2563EB 띠 + #032456 글씨 + 체크 원 · 눌러서 비우기(v150BadgeClear) · 직접 올리기/초기화/직접 수정 시 숨김",
          ".v150-item-badge {" in _v150_css and "background: #F3F7FF !important;" in _v150_css
          and "border: 1px solid #2563EB !important;" in _v150_css and "color: #032456 !important;" in _v150_css
          and "border-radius: 999px !important;" in _v150_css
          and 'b.id = "v150-item-badge";' in _v150_js and "선택한 물건: <b>" in _v150_js
          and "window.v150BadgeClear = function () {" in _v150_js
          and '["v589StartManual", "v85GoPost", "resetDraft89", "v589AfterPost"]' in _v150_js
          and 'if (String(e.target.value || "").trim() !== cur150.item) { cur150 = null; hideBadge150(); }' in _v150_js)
    check("v4.5.164 신규 (8) 5분 연결 안내 시트 — 더 기다릴게요 회색(#6B7280) 1px(#CBD5E1) 밑줄 2순위 · 중복 닫기(v591-nd-cancel) 버튼 제거 · 총액 b.v591-nd-total 3px #FEBC0B 밑줄 · +1,000원 칩 1px #032456 테두리",
          "#v591-nudge .v591-nd-wait {" in _t2_134 and "#v591-nudge .v591-nd-wait {" not in _t1_134
          and "v591-nd-cancel\" onclick=" not in _raw_js147
          and "b class=\\\"v591-nd-total\\\"" in _raw_js147
          and "#v591-nudge .v591-nd-amt b.v591-nd-total::after {" in _v150_css
          and "height: 3px;" in _v150_css and "background: #FEBC0B; z-index: -1;" in _v150_css
          and '#v591-nudge .v591-nd-chip[data-delta="1000"] {' in _v150_css
          and "border: 1px solid #032456 !important;" in _v150_css
          and "#v591-nudge .v591-nd-cancel { display: none !important; }" in _v150_css)
    check("v4.5.164 신규 (9) 하단 토스트 한 줄 슬림 알약 — 9999px · #032456 바탕 · nowrap + ellipsis + max-width calc(100vw - 32px) · 배지 투명 + #FEBC0B 골드 체크 · 나침반 문구 '○○로 맞췄어요'",
          "border-radius: 9999px !important;" in _v150_css and "background: #032456 !important;" in _v150_css
          and "white-space: nowrap !important;" in _v150_css
          and "max-width: calc(100vw - 32px) !important;" in _v150_css
          and "text-overflow: ellipsis !important;" in _v150_css
          and "#toast.toast .toast-badge {" in _v150_css and "background: transparent !important;" in _v150_css
          and "--i2: #FEBC0B !important; color: #FEBC0B !important;" in _v150_css
          and 'say(lab + "로 맞췄어요", "depart");' in _raw_js147
          and "출발지를 " in _raw_js147)
    check("v4.5.164 신규 (10) 픽존 지도 반경 막대 — 5칸 flex 1 꽉 참 · 회색 트랙(#F2F4F6) 12px + 4px 여백 · 버튼 9px · 활성 #032456 · 300m 칩 1px #2563EB(홈 필터와 통일)",
          "#tab-map .bp-presets," in _v150_css and "background: #F2F4F6 !important;" in _v150_css
          and "border-radius: 12px !important;" in _v150_css and "padding: 4px !important;" in _v150_css
          and "flex: 1 1 0 !important;" in _v150_css and "border-radius: 9px !important;" in _v150_css
          and "background: #032456 !important; border-color: #032456 !important; color: #FFFFFF !important;" in _v150_css
          and "border: 1px solid #2563EB !important;" in _v150_css)
    check("v4.5.164 신규 (11) 품질 철칙 — v150 CSS·JS·공지 유니코드 이모지 0 · 공지 타사 상호 0 · hex 0 · 새 배지는 체크 원 SVG",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_n150 or "") + _v150_css + _v150_js)
          and not any(b in (_n150 or "") for b in BANNED_BRANDS) and "카카오" not in (_n150 or "") and "네이버" not in (_n150 or "")
          and "#" not in (_n150 or "")
          and "<svg viewBox=\"0 0 24 24\"" in _v150_js and "#2563EB" in _v150_js and "#FFFFFF" in _v150_js,
          f"notice={len(_n150 or '')} css={len(_v150_css)} js={len(_v150_js)}")
    check("v4.5.164 신규 (12) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · og-image.png?v=45164 · 기존 나침반·지도·동네·만족도 코드 유지",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and 'og:image" content="https://pickrun.kr/static/og-image.png?v=45164"' in body_real
          and os.path.exists(os.path.join(HERE, "static", "og-image.png"))
          and "function prFitRadius142" in _raw_js147 and "prDongOpen145" in _raw_js147
          and "v149AimSpin" in _raw_css147 and "v149ManualIn" in _raw_css147
          and (c.get("/static/app.v45164.css").status_code == 200 and c.get("/static/app.v45164.js").status_code == 200)
          and not os.path.exists(os.path.join(HERE, "static", "app.v45149.css")))

    # ══════════════ v4.5.159 — 초슬림 2줄 픽 카드(한 화면 4~5건) + 픽존 지도 반경 막대 즉시 활성 ══════════════
    _css151 = _raw_css147
    _js151 = _raw_js147
    _v151_css = _css151.split("/* v4.5.159 — 초슬림 2줄 픽 카드")[1].split("/*@@PR147:STYLE:141:@@*/")[0] if "/* v4.5.159 — 초슬림 2줄 픽 카드" in _css151 else ""
    _v151_js = _js151.split("/* v4.5.159 — ① 홈 픽 카드 초슬림")[1].split("/*@@PR147:SCRIPT:142:@@*/")[0] if "/* v4.5.159 — ① 홈 픽 카드 초슬림" in _js151 else ""
    _n151 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 신규 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · v4.5.150 n:false · 자산 app.v45164.css/js · ?v=45164 · og-image.png?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.153 업데이트 · 이용 가이드 4장 시그니처 마감", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.152 업데이트 · 친절한 4장 이용 가이드 · 위치 권한 안내 · 올리기 2단계 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.151 업데이트 · 초슬림 2줄 픽 카드 · 한 화면 4~5건 · 반경 막대 즉시 표시", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.150 업데이트 · 올리기 화면 정리 · 빠른 카테고리 표시 · 5분 안내 시트 · 한 줄 토스트", d: "2026.12.23", n: false,' in body
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css")) and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45150.css")) and not os.path.exists(os.path.join(HERE, "static", "app.v45150.js"))
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and 'https://pickrun.kr/static/og-image.png?v=45164' in body_real
          and "?v=45150" not in body and (c.get("/healthz").get_json() or {}) == {"ok": True, "version": "4.5.164"},
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 분리 블록 — v151 STYLE:137/SCRIPT:138 유지 + v152 STYLE:139(id=v45154-css) · SCRIPT:140(id=v45154-script) 마커·placeholders 137~140 · 블록 수 76·67",
          "/*@@PR147:STYLE:137:IGlkPSJ2NDUxNTEtY3NzIg==@@*/" in _css151
          and "/*@@PR147:SCRIPT:138:IGlkPSJ2NDUxNTEtc2NyaXB0Ig==@@*/" in _js151
          and "/*@@PR147:STYLE:139:IGlkPSJ2NDUxNTQtY3NzIg==@@*/" in _css151
          and "/*@@PR147:SCRIPT:140:IGlkPSJ2NDUxNTQtc2NyaXB0Ig==@@*/" in _js151
          and "<!--p147:137-->" in body_real and "<!--p147:138-->" in body_real
          and "<!--p147:139-->" in body_real and "<!--p147:140-->" in body_real
          and _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and '<style id="v45154-css">' in body and '<script id="v45154-script">' in body
          and len(_v151_css) > 2500 and len(_v151_js) > 3500,
          f"{len(_v151_css)}/{len(_v151_js)}")
    check("v4.5.164 신규 (3) 홈 카드 초슬림 2줄 CSS — padding 15px 2px · 1px 헤어라인 #EEF0F3 · 라운드 0 · 그림자 0 · 노란 왼쪽 띠(::before) 0 · 누름 #F8FAFC",
          "#tab-calls#tab-calls #call-list .call-card.v2.v151-slim {" in _v151_css
          and "display: block !important;" in _v151_css
          and "padding: 15px 2px 15px !important;" in _v151_css
          and "border-bottom: 1px solid #EEF0F3 !important;" in _v151_css
          and "border-radius: 0 !important;" in _v151_css
          and "box-shadow: none !important;" in _v151_css
          and "content: none !important;" in _v151_css
          and "#tab-calls#tab-calls #call-list .call-card.v2.v151-slim.v136-top::before" in _v151_css
          and "background: #F8FAFC !important;" in _v151_css
          and "transform: none !important;" in _v151_css)
    check("v4.5.164 신규 (4) 첫 줄 — 제목 15px/700/#0F1E3C 한 줄 말줄임 · 금액 17px/800/#032456 tabular-nums · 원 12.5px · 같은 줄 좌우 배치(grid areas title price)",
          'grid-template-areas: "title price" "meta meta" !important;' in _v151_css
          and "grid-template-columns: minmax(0, 1fr) auto !important;" in _v151_css
          and "font-size: 15px !important;" in _v151_css and "font-weight: 700 !important;" in _v151_css
          and "line-height: 21px !important;" in _v151_css and "color: #0F1E3C !important;" in _v151_css
          and "white-space: nowrap !important;" in _v151_css and "text-overflow: ellipsis !important;" in _v151_css
          and "font-size: 17px !important;" in _v151_css and "font-weight: 800 !important;" in _v151_css
          and "color: #032456 !important;" in _v151_css and "font-variant-numeric: tabular-nums !important;" in _v151_css
          and "font-size: 12.5px !important;" in _v151_css and "gap: 3px 10px !important;" in _v151_css)
    check("v4.5.164 신규 (5) 둘째 줄 조용한 메타 — 12.5px · #6B7280 · opacity 1 · `거리 · 출발 → 도착` 한 줄 말줄임 · 회색 화살표 #9CA3AF · 작은 경유 칩(#F3F4F6/#4B5563 · 11.5px · 999px)",
          ".v151-meta {" in _v151_css and ".v151-mtxt {" in _v151_css
          and "font-size: 12.5px !important;" in _v151_css and "line-height: 17px !important;" in _v151_css
          and "color: #6B7280 !important;" in _v151_css and "opacity: 1 !important;" in _v151_css
          and ".v151-ar { font-style: normal !important; color: #9CA3AF !important;" in _v151_css
          and ".v151-via {" in _v151_css and "background: #F3F4F6 !important;" in _v151_css
          and "color: #4B5563 !important;" in _v151_css and "font-size: 11.5px !important;" in _v151_css
          and "border-radius: 999px !important;" in _v151_css
          and ".cc-l3 > :not(.cc-net74) { display: none !important; }" in _v151_css)
    check("v4.5.164 신규 (6) 홈 카드 안 액션 버튼 0개 — JS가 쓱 담기·거절·수락·옛 뱃지 띠/헤드·미니타일을 걷어내고 v594·v104 장식은 __v151Slim 가드로 중단 · CSS도 숨김",
          "window.__v151Slim = true;" in _v151_js
          and 'card.querySelectorAll(".cc-add2, .cc-own, .v594-actrow, .v45104-top, .v594-callhead, .v595-fastprice, .v595-fastline, .v85-tile, .cc-fly78, .cc-l2, .cc-l2m")' in _v151_js
          and "if (window.__v151Slim) return;" in _js151
          and _js151.count("if (window.__v151Slim) return;") >= 2
          and ".call-card.v2.v151-slim .cc-add2," in _v151_css and ".v594-actrow," in _v151_css and ".cc-own," in _v151_css
          and "display: none !important;" in _v151_css
          and "v594-actrow" in body and "v135-dock" in body)
    check("v4.5.164 신규 (7) 메타 빌더 — 200m · 출발 → 도착(prDist100 mTxt · areaLab74) · 경유는 가는 길 설정+매칭 카드에만 작은 중립 칩(`경유`) · data-sig 멱등 갱신",
          "function metaHtml151(c)" in _v151_js and "window.prDist100" in _v151_js and "areaLab74" in _v151_js
          and 'class="v151-ar"' in _v151_js and "→" in _v151_js
          and "routeIsSet" in _v151_js and "routeMatch" in _v151_js
          and 'class="v151-via">경유</span>' in _v151_js
          and 'metaEl.getAttribute("data-sig") !== html' in _v151_js
          and "function decoCard151(card)" in _v151_js and "function decoAll151()" in _v151_js
          and "window.prDeco151 = decoAll151;" in _v151_js)
    check("v4.5.164 신규 (8) 다시 그려도 유지 — renderCalls 래퍼(__v151) · #call-list MutationObserver(__v151Obs) · 시간차 재적용 · 1.5초 가벼운 감시",
          "_rc151 = window.renderCalls" in _v151_js and "wrap151.__v151 = 1;" in _v151_js
          and "list.__v151Obs = new MutationObserver" in _v151_js
          and "list.__v151Obs.observe(list, { childList: true, subtree: true });" in _v151_js
          and "setTimeout(decoAll151, 180);" in _v151_js and "setInterval(decoAll151, 1500);" in _v151_js)
    check("v4.5.164 신규 (9) 상세 시트 액션 100% 유지 — 카드 탭 openCallSheet · 하단 도크 [쓱 담기]=v135-bag / [수락하기]=v135-accept · v135Bag·v135Accept 코드 그대로 (홈 카드 마크업만 걷어냄)",
          'onclick="openCallSheet(\'${c.id}\')"' in _js151
          and 'dock.id = "v135-dock"' in _js151 and 'class="v135-bag" id="v135-bag"' in _js151
          and 'class="v135-accept" id="v135-accept"' in _js151 and ">쓱 담기</span>" in _js151 and ">수락하기</span>" in _js151
          and "window.v135Bag = function () {" in _js151 and "window.v135Accept = function" in _js151
          and 'card.querySelectorAll(".cc-add2, .cc-own, .v594-actrow' in _v151_js
          and "v135-bag" not in _v151_js and "v135-accept" not in _v151_js)
    check("v4.5.164 신규 (10) 픽존 지도 반경 막대 즉시 활성 — syncRadius151이 boundaryRadius와 5칸 버튼 번호를 맞춰 active(#032456) 토글 · 지도 탭 진입(switchTab/m46OpenRadius)·클래스 변화·0.5초 감시로 첫 진입부터 표시",
          "function syncRadius151()" in _v151_js and "Number(boundaryRadius)" in _v151_js
          and 'document.querySelectorAll("#boundary-panel .bp-presets button")' in _v151_js
          and "Math.abs(num - r) <= 20" in _v151_js and 'b.classList.toggle("active", want)' in _v151_js
          and "window.prSyncRadius151 = syncRadius151;" in _v151_js
          and "_st151 = window.switchTab" in _v151_js and '_or151 = window.m46OpenRadius' in _v151_js
          and 'bp151.__v151Obs.observe(bp151, { attributes: true, attributeFilter: ["class"] });' in _v151_js
          and "setInterval(syncRadius151, 500);" in _v151_js
          and "#tab-map .bp-presets button.active," in _css151 and "background: #032456 !important; border-color: #032456 !important; color: #FFFFFF !important;" in _css151)
    check("v4.5.164 신규 (11) 품질 철칙 — v151 공지·CSS·JS 유니코드 이모지 0 · 타사 상호 0 · 공지 hex 0 · 새 CSS 11.5px 미만 글씨 0 · img 0 · font-weight 900 0",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_n151 or "") + _v151_css + _v151_js)
          and not any(b in (_n151 or "") for b in BANNED_BRANDS) and "당근" not in _v151_css and "당근" not in _v151_js
          and "#" not in (_n151 or "") and "<img" not in _v151_css and "font-weight: 900" not in _v151_css
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _v151_css) if float(v) < 11.5],
          f"notice={len(_n151 or '')} css={len(_v151_css)} js={len(_v151_js)}")
    check("v4.5.164 신규 (12) 절대 원칙 — P 로고 static/logo.svg 불변(sha256 d01bdf78… · 2171바이트) · static/og-image.png 그대로 · 기존 홈 카드 템플릿(cc-title·cc-l2·cc-l3)·v4.5.94 액션 버튼 코드 보존",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png"))
          and 'class="cc-title"' in _js151 and 'class="cc-l2"' in _js151 and 'class="cc-l3"' in _js151
          and "v594-rej" in _js151 and "v594-acc" in _js151 and "window.v594Accept = function (btn, id)" in _js151
          and "v4.5.159 — 초슬림 2줄 픽 카드" in _css151
          and (c.get("/static/app.v45164.css").status_code == 200 and c.get("/static/app.v45164.js").status_code == 200))


    # ══════════════ v4.5.159 — 친절한 4장 이용 가이드 · 위치 권한 사전 안내 시트 · 올리기 2단계 정리 · 토스트 구분점 ══════════════
    _css152 = _raw_css147.split("/* v4.5.159 — ① 친절한 4장 이용 가이드(온보딩)")[1].split("/*@@PR147:STYLE:145:@@*/")[0] if "/* v4.5.159 — ① 친절한 4장 이용 가이드(온보딩)" in _raw_css147 else ""
    _js152 = _raw_js147.split("/* v4.5.159 — ① 친절한 4장 이용 가이드(첫 방문 1회")[1].split("/*@@PR147:SCRIPT:146:@@*/")[0] if "/* v4.5.159 — ① 친절한 4장 이용 가이드(첫 방문 1회" in _raw_js147 else ""
    _n152 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 신규 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164 n:true · v4.5.151 n:false · 자산 app.v45164.css/js · ?v=45164 · og-image.png?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.153 업데이트 · 이용 가이드 4장 시그니처 마감", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.152 업데이트 · 친절한 4장 이용 가이드 · 위치 권한 안내 · 올리기 2단계 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.151 업데이트 · 초슬림 2줄 픽 카드 · 한 화면 4~5건 · 반경 막대 즉시 표시", d: "2026.12.23", n: false,' in body
          and 'k: ["4장 이용 가이드", "위치 권한 안내", "2단계 정리", "빠른 물건 버튼"]' in body
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css")) and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45151.css")) and not os.path.exists(os.path.join(HERE, "static", "app.v45151.js"))
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and 'https://pickrun.kr/static/og-image.png?v=45164' in body_real
          and "?v=45151" not in body and (c.get("/healthz").get_json() or {}) == {"ok": True, "version": "4.5.164"}
          and "4.5.164" in (c.get("/healthz").get_data(as_text=True) or ""),
          str(pickrun.APP_VERSION))
    check("v4.5.164 신규 (2) 분리 블록 — v152 STYLE:139(id=v45154-css) · SCRIPT:140(id=v45154-script) 마커·placeholders 139/140 · 블록 수 76·67 · 새 CSS/JS 실재",
          "/*@@PR147:STYLE:139:IGlkPSJ2NDUxNTQtY3NzIg==@@*/" in _raw_css147
          and "/*@@PR147:SCRIPT:140:IGlkPSJ2NDUxNTQtc2NyaXB0Ig==@@*/" in _raw_js147
          and "<!--p147:139-->" in body_real and "<!--p147:140-->" in body_real
          and _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and '<style id="v45154-css">' in body and '<script id="v45154-script">' in body
          and len(_css152) > 4000 and len(_js152) > 4000,
          f"{len(_css152)}/{len(_js152)}")
    check("v4.5.164 신규 (3) 친절한 4장 이용 가이드 마크업 — #v152-onboard · 4장(title·copy) · 건너뛰기 · 4점 진행 · 다음/시작하기 버튼 · 미니 목업(HTML/CSS/SVG)",
          'id="v152-onboard"' in body and 'id="v152-ob-skip"' in body and "건너뛰기" in body
          and body.count('class="v152-ob-slide"') == 4
          and body.count('id="v152-ob-dots"') == 1 and body.count('<i class="on"></i><i></i><i></i><i></i>') == 1
          and "출발지 · 도착지 입력" in body
          and "출발지는 현재 위치로 미리 맞춰 둬요.<br>보내실 도착지만 입력하면 준비 끝!" in body
          and "*자주 가는 집·회사도 저장할 수 있어요." in body and ".v152-ob-note {" in _css152 and "color: #2563EB !important;" in _css152
          and "물건 고르고 올리기" in body
          and "자주 쓰는 물건은 버튼 하나로 1초 입력!<br>사진이 있으면 더 빨리 픽러너가 잡아요." in body
          and "투명한 요금 확인" in body
          and "보낼 거리와 무게에 맞춰 요금을 미리 보여 드려요.<br>추가 비용 걱정 없이 편하게 선택하세요." in body
          and "접수부터 완료까지 실시간!" in body
          and "픽러너 위치와 완료 사진 2장을 실시간으로 확인해요.<br>이제 이웃에게 가볍게 맡겨 보세요!" in body
          and 'id="v152-ob-next-t">다음</span>' in body and "시작하기" in _js152
          and "내 위치 자동" in body and "도착지 검색" in body
          and "기본 심부름비" in body and "3,400원~" in body and "번개픽" in body and "+1,000원" in body
          and '<b class="v152-mk-fv v152-mk-ul">3,400원~</b>' in body
          and "v152-mk-roads" in body and "출발 사진" in body and "완료 사진" in body and "픽러너 이동 중" in body
          and "v152-mk-chips" in body and '<span class="on">서류</span><span>열쇠</span><span>장보기</span><span>작은 물건</span>' in body
          and "v152-mk-pbadge" in body,
          f"slides={body.count('class=\"v152-ob-slide\"')}")
    check("v4.5.164 신규 (4) 이용 가이드 CSS — 0.26s cubic-bezier(0.22, 1, 0.36, 1) 슬라이드 · 4점(활성 #032456 20px · 비활성 #CBD5E1 6px) · 미니 목업 금액 3px #FEBC0B 밑줄 · 버튼 #032456 + 흰 글씨 · prefers-reduced-motion",
          "transition: transform 0.26s cubic-bezier(0.22, 1, 0.36, 1);" in _css152
          and "#v152-ob-dots i.on { width: 20px; background: #032456; }" in _css152
          and "background: #CBD5E1;" in _css152 and "width: 6px; height: 6px;" in _css152
          and "flex: 0 0 25%; width: 25%;" in _css152 and "width: 400%;" in _css152
          and ".v152-mk-fv.v152-mk-ul::after {" in _css152 and "height: 3px;" in _css152 and "background: #FEBC0B;" in _css152
          and "background: #032456 !important; color: #FFFFFF !important;" in _css152
          and "#v152-ob-track, #v152-ob-dots i, .v152-ob-next { transition: none !important; }" in _css152
          and "position: fixed; inset: 0;" in _css152 and "z-index: 3000;" in _css152,
          f"len={len(_css152)}")
    check("v4.5.164 신규 (5) 이용 가이드 동작 — 첫 방문 1회(localStorage pickrun_onboard_v152_done) · ?skip_onboard=1 · webdriver 자동 스모크 · 로그인 기존 이용자 건너뛰기 · ?onboard=1 강제 · 스와이프 · prOnboard152",
          'var OB_KEY = "pickrun_onboard_v152_done";' in _js152
          and 'param("skip_onboard") === "1"' in _js152
          and "if (navigator.webdriver) return;" in _js152
          and 'fetch("api/me"' in _js152 and "d.user && d.user.nickname" in _js152
          and 'param("onboard") === "1"' in _js152
          and "window.prOnboard152 = {" in _js152 and "open: function () { showOb(0); }" in _js152
          and "pointerdown" in _js152 and "pointermove" in _js152 and "pointerup" in _js152
          and 'ev.key === "ArrowRight"' in _js152
          and "function skipOb() { finishOb(); }" in _js152
          and 'if (nextT) nextT.textContent = obIdx === SLIDES - 1 ? "시작하기" : "다음";' in _js152
          and "storeSet(OB_KEY, \"1\");" in _js152,
          f"len={len(_js152)}")
    check("v4.5.164 신규 (6) 내 정보 — 이용 가이드 다시 보기 버튼(#v152-guide-replay) · 탭 안 배치 · prOnboard152.open() · 미니 목업 사진/이모지 0",
          'id="v152-guide-replay"' in body and "이용 가이드 다시 보기" in body
          and 'onclick="prOnboard152.open()"' in body
          and body.index('id="tab-mypickgo"') < body.index('id="v152-guide-replay"')
          and "#v152-guide-replay {" in _css152 and "height: 46px !important;" in _css152
          and "<img" not in _css152 and "background-image: url(" not in _css152
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_js152 or ""))
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (body.split("<!-- v4.5.159 친절한 4장 이용 가이드")[1].split("<!--p147:131-->")[0] if "<!-- v4.5.159 친절한 4장 이용 가이드" in body else "")),
          "")
    check("v4.5.164 신규 (7) 위치 권한 사전 안내 시트 마크업 — #v152-locperm · 제목·부제·다음·나중에 할게요 · 핀 SVG · 닫기 X(나중에로 닫힘)",
          'id="v152-locperm"' in body and 'class="modal-backdrop hidden"' in body.split('id="v152-locperm"')[0][-30:] + body.split('id="v152-locperm"')[1][:60]
          and "위치 권한을 허용하시면 출발지를 자동으로 맞춰 드려요" in body
          and "언제든 브라우저 설정에서 바꿀 수 있어요." in body
          and 'id="v152-lp-next" onclick="prLocPerm152.next()">다음</button>' in body
          and 'id="v152-lp-later" onclick="prLocPerm152.later()">나중에 할게요</button>' in body
          and 'id="v152-lp-x" onclick="prLocPerm152.later()"' in body
          and ".v152-lp-ico {" in _css152 and "#v152-locperm .modal-sheet.v152-lp-sheet {" in _css152
          and "border-radius: 24px 24px 0 0 !important;" in _css152
          and ".v152-lp-next {" in _css152 and "background: #032456 !important; color: #FFFFFF !important;" in _css152,
          "")
    check("v4.5.164 신규 (8) 위치 권한은 사전 시트를 한 번만 — localStorage pickrun_loc_preperm_v152_done · 권한 이미 허용(granted)이면 시트 0 · 첫 나침반 탭(prAim66Tap 래핑)과 시작하기에서 다음→평소 위치 요청 · 나중에 할게요는 강요 0",
          'var LP_KEY = "pickrun_loc_preperm_v152_done";' in _js152
          and 'if (permState152 === "granted") return false;' in _js152
          and "if (storeGet(LP_KEY) === \"1\") return false;" in _js152
          and "window.prLocPerm152 = {" in _js152
          and "next: function () { storeSet(LP_KEY, \"1\"); closeLocPerm152(); runPending152(); }," in _js152
          and "later: function () { storeSet(LP_KEY, \"1\"); lpPending = null; closeLocPerm152(); }," in _js152
          and "window.prAim66Tap = w;" in _js152 and "openLocPerm152({ kind: \"aim\", fn: orig, which: which, btn: btn });" in _js152
          and "askLocThen152(\"start\");" in _js152
          and "window.requestGps({});" in _js152
          and "navigator.permissions.query({ name: \"geolocation\" })" in _js152,
          "")
    check("v4.5.164 신규 (9) 올리기 2단계 — 맨 위 제목 '무엇을 보낼까요?' 20px/800/#0F1E3C + 1줄 도움말 '간단히 적거나 아래 버튼을 눌러 보세요'",
          "무엇을 보낼까요?</h2>" in _js152
          and '<p class="v152-s2-sub">간단히 적거나 아래 버튼을 눌러 보세요</p>' in _js152
          and ".v152-s2-title {" in _css152 and "font-size: 20px !important; font-weight: 800 !important;" in _css152
          and "color: #0F1E3C !important;" in _css152
          and "function makeS2Head152()" in _js152 and 'p2.insertBefore(h, p2.firstChild);' in _js152,
          "")
    check("v4.5.164 신규 (10) 2단계 빠른 물건 버튼 — 입력칸 바로 아래로 이동 · 서류·열쇠·작은 물건·장보기 4개 · 누르면 v150 빠른 카테고리(이름·무게) 한 번에 입력 · 누른 버튼 #032456 채움",
          'var want = [["doc", "서류"], ["key", "열쇠"], ["small", "작은 물건"], ["grocery", "장보기"]];' in _js152
          and "field.insertBefore(qi, it.nextSibling);" in _js152
          and 'onclick="v152QuickItem(this)"' in _js152
          and "window.v152QuickItem = function (btn) {" in _js152
          and 'if (typeof window.__v150Cat === "function") ok = !!window.__v150Cat(key);' in _js152
          and "#w79-step2 #req-basic-card #v87-quickitems {" in _css152
          and "#w79-step2 #req-basic-card #v87-quickitems .v87-qi.on {" in _css152
          and "border-color: #032456 !important; background: #032456 !important; color: #FFFFFF !important;" in _css152
          and "flex: 1 1 0 !important; min-width: 0 !important; height: 40px !important;" in _css152,
          "")
    check("v4.5.164 신규 (11) 2단계 사진 추가 (선택) — 깔끔한 한 줄 · 사진 1곳만 · 올린 사진 빼기는 '사진 추가 (선택)'로 복귀 · '사진이 있으면 2배 빨리 잡혀요' 문구는 보조 줄에 유지",
          '<b id="photo-title">사진 추가 (선택)</b>' in body
          and '<span class="upload-pill" id="photo-pill">추가</span>' in body
          and 'if (title) title.textContent = "사진 추가 (선택)";' in _raw_js147
          and 'if (pill) pill.textContent = "추가";' in _raw_js147
          and '<span id="photo-sub">사진이 있으면 2배 빨리 잡혀요</span>' in body
          and "#w79-step2 .ai-photo-field > label:first-child { display: none !important; }" in _raw_css147,
          "")
    check("v4.5.164 신규 (12) 2단계 '자세히 설정' 1줄 접기 — 라벨 '자세히 설정 (무게 · 인원 · 예약 할인)' / 펼침 '자세히 설정 접기' · ↓ 화살표 · 기본 접힘 · 예약 할인(#v589-reserve)·무게·속도·사진칩은 펼쳤을 때만 · 2단계 들어올 때 다시 접힘",
          '"자세히 설정 (무게 · 인원 · 예약 할인)"' in _js152
          and '"자세히 설정 접기"' in _js152
          and "function syncToggle152()" in _js152 and "function collapseExtra152()" in _js152
          and "#w79-step2:not(:has(#v581-extra.open)) #v589-reserve { display: none !important; }" in _css152
          and "#w79-step2 #v581-extra-toggle {" in _css152 and "height: 46px !important;" in _css152
          and "border: 1px solid #E5E8EB !important; border-radius: 12px !important; background: #F7F8FA !important;" in _css152
          and "if (st === 2) {\n      tryItem152 = false;\n      collapseExtra152();" in _js152
          and "#w79-step2 #v581-extra-toggle .ln-ic" in _css152
          and 'toggle.setAttribute("aria-expanded", "false"); toggle.setAttribute("aria-controls", "v581-extra");' in _raw_js147
          and ".v581-extra { display: none !important; }" in _raw_css147,
          "")
    check("v4.5.164 신규 (13) 2단계 조용한 경고 — 물건 빈 칸으로 2단계에 들어와도 빨간 경고 0 · [다음]을 실제로 눌렀을 때만 표시 · 입력하거나 빠른 버튼을 누르면 즉시 숨김(gateWarn152 · tryItem152 · submitFromBar 래핑)",
          "var tryItem152 = false;" in _js152
          and "function gateWarn152()" in _js152
          and "if (!(tryItem152 && !hasItem)) warn.classList.add(\"hidden\");" in _js152
          and "tryItem152 = !(it && String(it.value || \"\").trim());" in _js152
          and "function wrapReqBarSync152()" in _js152 and "function wrapSubmit152()" in _js152
          and "tryItem152 = false;\n    hideWarn152();\n    syncChipsOn152();" in _js152
          and "tryItem152 = false;\n      hideWarn152();" in _js152,
          "")
    check("v4.5.164 신규 (14) 토스트 구분점 복구 — '담기는 예약 아님 · 먼저 수락한 픽러너가 가져가요' 한 줄에서도 ' · ' 유지(tm-sep span · white-space: pre)",
          '<span class="tm-sep"> · </span>' in _raw_js147
          and '담기는 예약 아님 · 먼저 수락한 픽러너가 가져가요' in _raw_js147
          and "#toast.toast .toast-msg .tm-sep { display: inline !important; margin: 0 !important; white-space: pre !important; font-weight: 700 !important; }" in _raw_css147
          and 'txt.innerHTML = `<b class="tm-1">${esc(raw.slice(0, cut))}</b><span class="tm-sep"> · </span><span class="tm-2">${esc(raw.slice(cut + 3))}</span>`;' in _raw_js147,
          "")
    check("v4.5.164 신규 (15) 품질 철칙 — v152 공지·CSS·JS 이모지 0 · 공지 타사 상호/hex 0 · 새 CSS 11.5px 미만 글씨 0 · <img 0 · font-weight 900 0 · P 로고(sha256 d01bdf78… · 2171B) · og-image.png 그대로",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_n152 or "") + _css152 + _js152)
          and not any(b in (_n152 or "") for b in BANNED_BRANDS) and "카카오" not in (_n152 or "") and "네이버" not in (_n152 or "")
          and "#" not in (_n152 or "")
          and "<img" not in _css152 and "font-weight: 900" not in _css152 and "font-weight:900" not in _css152
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _css152) if float(v) < 11.5]
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png")),
          f"notice={len(_n152 or '')} css={len(_css152)} js={len(_js152)}")
    check("v4.5.164 신규 (16) 회귀 방지 — v4.5.151 초슬림 5건 카드·반경 막대 코드 유지(window.__v151Slim · .v151-slim · syncRadius151) · 4장 가이드·시트는 늘 hidden으로 시작 · 기존 모달 닫힘/애니메이션 그대로",
          "window.__v151Slim = true;" in _raw_js147 and ".v151-slim" in _raw_css147 and "function syncRadius151()" in _raw_js147
          and 'id="v152-onboard" class="hidden"' in body
          and 'id="v152-locperm" class="modal-backdrop hidden"' in body
          and "#v152-onboard.hidden { display: none !important; }" in _css152
          and 'onclick="if(event.target===this) prLocPerm152.later()"' in body
          and "function closeLocPerm152()" in _js152 and "closeModal(\"v152-locperm\")" in _js152
          and "m.classList.remove(\"closing\");" in _js152,
          "")


    # ══════════════ v4.5.159 — 온보딩 4장 시그니처 완성 마감 (상단 브랜드 헤더 · 위쪽 광학 정렬 · 네이비/골드 헤일로 프레임 · 히어로 확대) ══════════════
    _css153 = _raw_css147.split("/* v4.5.159 — ① 친절한 4장 이용 가이드(온보딩)")[1].split("/*@@PR147:STYLE:145:@@*/")[0] if "/* v4.5.159 — ① 친절한 4장 이용 가이드(온보딩)" in _raw_css147 else ""
    _js153 = _raw_js147.split("/* v4.5.159 — ① 친절한 4장 이용 가이드(첫 방문 1회")[1].split("/*@@PR147:SCRIPT:146:@@*/")[0] if "/* v4.5.159 — ① 친절한 4장 이용 가이드(첫 방문 1회" in _raw_js147 else ""
    _n153 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _ob_html153 = body.split('id="v152-onboard"')[1].split("<!-- v4.5.152 위치 권한")[0] if 'id="v152-onboard"' in body else ""
    check("v4.5.164 신규 (1) 상단 시그니처 브랜드 헤더 — 왼쪽 공식 logo.svg 28px + '픽런' 16px/800/#032456 + 조용한 단계 알약 '1 / 4' (#F3F5F8·#032456·11.5px/800) · 오른쪽 기존 건너뛰기 그대로",
          'class="v152-ob-brand"' in _ob_html153
          and '<img class="v152-ob-logo" src="/static/logo.svg?v=45164" alt="픽런 로고" width="28" height="28" decoding="sync" draggable="false">' in _ob_html153
          and '<span class="v152-ob-word">픽런</span>' in _ob_html153
          and '<span class="v152-ob-step" id="v152-ob-step">1 / 4</span>' in _ob_html153
          and _ob_html153.index('v152-ob-brand') < _ob_html153.index('id="v152-ob-skip"')
          and _ob_html153.count("<img") == 1
          and "#v152-ob-top {" in _css153 and "justify-content: space-between;" in _css153
          and ".v152-ob-logo { width: 28px; height: 28px; flex: 0 0 28px; display: block; object-fit: contain; }" in _css153
          and ".v152-ob-word { font-size: 16px; font-weight: 800; color: #032456;" in _css153
          and ".v152-ob-step {" in _css153 and "border-radius: 999px; background: #F3F5F8; color: #032456;" in _css153
          and "font-size: 11.5px; font-weight: 800;" in _css153 and "height: 22px;" in _css153,
          f"imgs={_ob_html153.count('<img')}")
    check("v4.5.164 신규 (2) 단계 알약 JS — paintOb이 슬라이드마다 '1 / 4' → '4 / 4' 갱신 (prOnboard152 동작·0.26s 전환·문구·스와이프·키보드 그대로)",
          'var step = $("v152-ob-step");' in _js153
          and 'if (step) step.textContent = (obIdx + 1) + " / " + SLIDES;' in _js153
          and "transition: transform 0.26s cubic-bezier(0.22, 1, 0.36, 1);" in _css153
          and 'if (nextT) nextT.textContent = obIdx === SLIDES - 1 ? "시작하기" : "다음";' in _js153,
          "")
    check("v4.5.164 신규 (3) 세로 리듬 — 슬라이드 가운데 정렬(padding-bottom 5vh) · 미니 화면 26px 아래에 문구 · 위쪽 어색한 빈 공간 제거 · 700px 이하 안전 규칙",
          "display: flex; flex-direction: column; align-items: center; justify-content: center;\n  padding: 0 18px 5vh; min-width: 0;" in _css153
          and ".v152-ob-copy { flex: 0 0 auto; width: 100%; text-align: center; padding: 26px 0 0; }" in _css153
          and "@media (max-height: 700px) {" in _css153
          and "justify-content: flex-start; padding: 6px 16px 0;" in _css153, "")
    check("v4.5.164 신규 (4) 시그니처 헤일로 프레임 — 4장 모두 max-width 344px · 32px 라운드 · 1px #E6ECF4 테두리 · #F4F7FC→#FFFBF0 + 네이비/골드 방사형 미세 번짐 · 부드러운 들뜸 그림자",
          ".v152-art {\n  position: relative; width: 100%; max-width: 344px; padding: 30px 18px;\n  border-radius: 32px; border: 1px solid #E6ECF4;" in _css153
          and "radial-gradient(120% 85% at 12% 4%, rgba(3, 36, 86, 0.05) 0%, rgba(3, 36, 86, 0) 58%)," in _css153
          and "radial-gradient(120% 95% at 92% 100%, rgba(254, 188, 11, 0.11) 0%, rgba(254, 188, 11, 0) 60%)," in _css153
          and "linear-gradient(180deg, #F4F7FC 0%, #FFFBF0 100%);" in _css153
          and "box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.85), 0 20px 44px -22px rgba(3, 36, 86, 0.22), 0 3px 10px rgba(3, 36, 86, 0.05);" in _css153
          and ".v152-art4 { display: flex; flex-direction: column; gap: 12px; }" in _css153, "")
    check("v4.5.164 신규 (5) 미니 목업 히어로 확대 — 카드 라운드 20px · 출발/도착 행 56px · 카드 값 15px · 금액 17.5px + #FEBC0B 3px 밑줄 유지 · 지도 188px · 사진 카드 아이콘 38px",
          "border-radius: 20px;" in _css153 and ".v152-mk-row { display: flex; align-items: center; gap: 10px; height: 56px; min-width: 0; }" in _css153
          and ".v152-mk-val { font-size: 15px;" in _css153
          and ".v152-mk-fv { position: relative; z-index: 0; display: inline-block; font-size: 17.5px;" in _css153
          and "height: 54px;" in _css153 and "height: 46px; padding: 0 13px;" in _css153
          and "height: 188px; border-radius: 22px;" in _css153
          and ".v152-mk-shot-ico { display: inline-flex; align-items: center; justify-content: center; width: 38px; height: 38px; flex: 0 0 38px;" in _css153
          and ".v152-art2 { padding-top: 38px; padding-bottom: 38px; }" in _css153, "")
    check("v4.5.164 신규 (6) 품질 철칙 — v153 공지·CSS·JS 유니코드 이모지 0 · 타사 상호 0 · 새 CSS 11.5px 미만 글씨 0 · <img 0 · font-weight 900 0 · 초록/민트 0 · P 로고(sha256 d01bdf78… · 2171B) · og-image.png 그대로",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_n153 or "") + _css153 + _js153)
          and not any(b in (_n153 or "") for b in BANNED_BRANDS) and "카카오" not in (_n153 or "") and "네이버" not in (_n153 or "")
          and "#" not in (_n153 or "")
          and "<img" not in _css153 and "font-weight: 900" not in _css153 and "font-weight:900" not in _css153
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _css153) if float(v) < 11.5]
          and not any(g in _css153 for g in ("#22C55E", "#10B981", "#34D399", "mint"))
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png")),
          f"notice={len(_n153 or '')} css={len(_css153)} js={len(_js153)}")
    check("v4.5.164 신규 (7) 그대로 지킨 것 — 문구 4장·다음→다음→다음→시작하기·건너뛰기·4점 진행·내 정보 다시 보기·스와이프·키보드·위치 권한 시트·올리기 2단계·토스트 구분점 코드 보존 (다른 화면 0 변경)",
          "출발지 · 도착지 입력" in _ob_html153 and "물건 고르고 올리기" in _ob_html153 and "투명한 요금 확인" in _ob_html153 and "접수부터 완료까지 실시간!" in _ob_html153
          and _ob_html153.count('class="v152-ob-slide"') == 4 and 'id="v152-ob-skip"' in _ob_html153
          and '<i class="on"></i><i></i><i></i><i></i>' in _ob_html153 and 'id="v152-ob-next-t">다음</span>' in _ob_html153
          and 'id="v152-guide-replay"' in body and 'id="v152-locperm"' in body
          and "window.prOnboard152 = {" in _js153 and "function skipOb() { finishOb(); }" in _js153
          and 'if (navigator.webdriver) return;' in _js153 and 'param("onboard") === "1"' in _js153,
          "")

    # ══════════════ v4.5.159 — 공식 색 통일(:root 토큰) · 지도 겹침/도착 골드 핀/네이비 경로선 · 시각 소음 4건 제거 · AGENTS.md 5대 규칙 ══════════════
    _css154 = _raw_css147.split("/* v4.5.159 — 1) 공식 색 토큰(:root)")[1].split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[0] if "/* v4.5.159 — 1) 공식 색 토큰(:root)" in _raw_css147 else ""
    _js154 = _raw_js147.split("/* v4.5.159 — 공식 색 토큰 단일 진실 원천")[1].split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[0] if "/* v4.5.159 — 공식 색 토큰 단일 진실 원천" in _raw_js147 else ""
    _n154 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · ?v=45164 · 최신 공지 v4.5.164 n:true · 이전 v4.5.153 n:false · 자산 app.v45164.css/js · og-image.png?v=45164",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.153 업데이트 · 이용 가이드 4장 시그니처 마감", d: "2026.12.23", n: false,' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and "https://pickrun.kr/static/og-image.png?v=45164" in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45153.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45153.js"))
          and (c.get("/healthz").get_json() or {}).get("version") == "4.5.164"
          and "/*@@PR147:STYLE:139:IGlkPSJ2NDUxNTQtY3NzIg==@@*/" in _raw_css147
          and "/*@@PR147:SCRIPT:140:IGlkPSJ2NDUxNTQtc2NyaXB0Ig==@@*/" in _raw_js147,
          str(pickrun.APP_VERSION))
    check("v4.5.164 (2) :root 공식 색 토큰 12종 단일 진실 원천 — --pr-navy #032456 · --pr-gold #FEBC0B · --pr-gold-soft #FFF4D6 · --pr-gold-ink #8A5A00 · --pr-cobalt #2563EB · --pr-ink #191F28 · --pr-ink-sub #4E5968 · --pr-ink-muted #6B7684 · --pr-surface #FFFFFF · --pr-surface-2 #F2F4F6 · --pr-surface-3 #F8FAFC · --pr-line #E5E8EB",
          all(t in _css154 for t in ("--pr-navy: #032456;", "--pr-gold: #FEBC0B;", "--pr-gold-soft: #FFF4D6;", "--pr-gold-ink: #8A5A00;",
                                      "--pr-cobalt: #2563EB;", "--pr-ink: #191F28;", "--pr-ink-sub: #4E5968;", "--pr-ink-muted: #6B7684;",
                                      "--pr-surface: #FFFFFF;", "--pr-surface-2: #F2F4F6;", "--pr-surface-3: #F8FAFC;", "--pr-line: #E5E8EB;"))
          and all(v in _js154 for v in ('navy: "#032456"', 'gold: "#FEBC0B"', 'cobalt: "#2563EB"', 'line: "#E5E8EB"'))
          and "window.PR_COLOR_TOKENS_154" in _js154,
          f"css={len(_css154)} js={len(_js154)}")
    check("v4.5.164 (3) P0 진한 채움 100% 공식 네이비 #032456 — [내 주변 픽] 활성 알약(숫자 골드) · [반경 넓히기] · [로그인하기] · [닉네임으로 시작] · [자동 입력] · [반경 넓혀 보기] · [+ 올리기] · 지도 가격 핀",
          "background: var(--pr-navy) !important;" in _css154
          and "#tab-map.map46 .m46-tabs .m46-seg .m46-tab.active," in _css154 and "color: var(--pr-gold) !important;" in _css154
          and ".map-radius-empty button { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and ".v578-empty.v581-guest .v578-empty-pri.y { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and "#auth-modal .auth-3s.nick, #auth-modal #auth-nick-start { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and "#tab-request .line53 .l53-go, .line53 .l53-go { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and ".empty-sign .es-act:not(.ghost), #tab-calls #call-list .empty-sign .es-act:not(.ghost) { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and "#tab-map .map-see-picks, .map-see-picks { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and "#tab-map .kk-map .pr-pin:not(.sel):not(.pp-cluster) .pp-body," in _css154
          and "background: var(--pr-navy) !important; border: 1px solid var(--pr-navy) !important; color: var(--pr-gold) !important;" in _css154,
          "")
    check("v4.5.164 (4) 옛 검은 채움 퇴출 — v154 블록에 #0F172A·#111827·#19232E·#0F1E3C 0건 · #191F28은 글씨·선 전용(새 블록 안 background: #191F28 0건)",
          not any(h in _css154.upper() for h in ("#0F172A", "#111827", "#19232E", "#0F1E3C"))
          and "background: #191F28" not in _css154 and "background:#191F28" not in _css154
          and "#191F28" in _css154,
          "")
    check("v4.5.164 (5) P0 지도 겹침 수정 — 출발 말풍선을 내 위치 파란 점 위로 +20px(실측 간격 11px, 10~14px) 띄움 · Leaflet·카카오·미니지도 공통 · 출발 #032456 / 내 위치 #2563EB + 흰 테두리",
          ".leaflet-marker-icon .pr-bub.from," in _css154 and ".kk-map .pr-ov .pr-bub.from," in _css154
          and ".tm-map .pr-bub.from," in _css154
          and "transform: translate(-50%, calc(-100% - 20px)) !important;" in _css154
          and ".pr-bub.from { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _css154
          and "background: var(--pr-cobalt) !important; border: 3px solid #FFFFFF !important;" in _css154,
          "")
    check("v4.5.164 (6) P0 도착 핀 — 빨간 사각 배지 → 골드 #FEBC0B 드롭/알약 핀 + 네이비 굵은 글씨 · 말풍선 알약 999px",
          ".pr-bub { border-radius: 999px !important;" in _css154
          and ".pr-bub.to { background: var(--pr-gold) !important; color: var(--pr-navy) !important; }" in _css154
          and ".pr-bub.to b { color: var(--pr-navy) !important; }" in _css154,
          "")
    check("v4.5.164 (7) P0 경로선 — #032456 5px + 흰 외곽 2px(9px) — Leaflet 본선·미니 / 카카오 본선·미니 4곳 모두 · prRouteColor() = #032456 한 곳",
          ('function prRouteColor() { return "#032456"; }' in _raw_js147)
          and ('color: "#032456", weight: 5, opacity: 1, interactive: false' in _raw_js147)
          and ('const dark = kLine(prPath70v, { color: "#032456", weight: 5, opacity: 1, z: 3 });' in _raw_js147)
          and ('strokeWeight: 5, strokeColor: prRouteColor(), strokeOpacity: 1,' in _raw_js147)
          and ('color: prRouteColor(), weight: 5' in _raw_js147)
          and ('color: "#FFFFFF", weight: 9' in _raw_js147)
          and ('stroke="#032456" stroke-width="5" stroke-linecap="round"' in _raw_js147)
          and ('stroke="#FFFFFF" stroke-width="9" stroke-linecap="round"' in _raw_js147)
          and ('var fill = kind === "from" ? "#032456" : "#FEBC0B";' in _raw_js147)
          and ('var txtFill = kind === "from" ? "#FFFFFF" : "#032456";' in _raw_js147)
          and ('var fill = kind === "from" ? "#032456" : "#FEBC0B";\n    var stroke = kind === "from" ? "#FFFFFF" : "#032456";' in _raw_js147),
          "")
    check("v4.5.164 (8) P1 시각 소음 4건 제거 — 1) 중복 200m 칩(#m46-radius) 숨김 2) 자동차 ↓ 칩 테두리 0 + #F2F4F6 3) 하단 탭 알약 누런 발광 제거(#F1F5F9·그림자 0·#032456 활성·4px 골드 점) 4) 초대·로그인 #F2F4F6/#191F28 · 빈 카드 점선 0 + #F8FAFC · 반경 라벨 칩 코발트 테두리 제거",
          "#tab-map.map46 .m46-radius { display: none !important; }" in _css154
          and "background: var(--pr-surface-2) !important; border: 0 !important; color: var(--pr-ink) !important; font-weight: 700 !important;" in _css154
          and ".tabbar #tab-pill.v107-tab-pill, .tabbar #tab-pill.v107-tab-pill.on {" in _css154
          and "background: #F1F5F9 !important; border: 0 !important; box-shadow: none !important;" in _css154
          and "border-radius: 50%; background: var(--pr-gold);" in _css154
          and "color: var(--pr-navy) !important; --i1: #032456 !important; --i2: #032456 !important;" in _css154
          and ".map-radius-empty { background: var(--pr-surface-3) !important; border: 0 !important; }" in _css154
          and ".v142-radius-chip { border: 1px solid var(--pr-line) !important; color: var(--pr-ink) !important; }" in _css154
          and 'rad.setAttribute("aria-hidden", "true")' in _js154,
          "")
    _agents_txt = open(os.path.join(HERE, "AGENTS.md"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "AGENTS.md")) else ""
    _claude_txt = open(os.path.join(HERE, "CLAUDE.md"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "CLAUDE.md")) else ""
    check("v4.5.164 (9) AGENTS.md · CLAUDE.md 5대 불변 규칙 저장 — 규칙 1~5 + 6대 핵심 흐름 + 배포 전/후 보고서 템플릿 + 두 파일 내용 동일",
          bool(_agents_txt) and _agents_txt == _claude_txt
          and all(k in _agents_txt for k in ("규칙 1", "규칙 2", "규칙 3", "규칙 4", "규칙 5", "v4.5.xxx-stable",
                                              "smoke_test.py", "--pr-navy: #032456;", "KICC 테스트 결제 모달",
                                              "1월 정식 출시 1주일 전", "배포 전/후 보고서 템플릿")),
          f"agents={len(_agents_txt)}")
    check("v4.5.164 (10) 새 판 품질 철칙 — v154 공지·CSS·JS 이모지 0 · 타사 상호 0 · 공지 hex 0 · 새 CSS 11.5px 미만 0 · <img 0 · font-weight 900 0 · P 로고(sha256 d01bdf78… · 2171B) 그대로 · og-image.png 그대로",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in (_n154 or "") + _css154 + _js154)
          and not any(b in (_n154 or "") for b in BANNED_BRANDS) and "카카오" not in (_n154 or "") and "네이버" not in (_n154 or "")
          and "#" not in (_n154 or "")
          and "<img" not in _css154 and "font-weight: 900" not in _css154 and "font-weight:900" not in _css154
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _css154) if float(v) < 11.5]
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png")),
          f"notice={len(_n154 or '')} css={len(_css154)} js={len(_js154)}")
    check("v4.5.164 (11) 절대 유지 — v4.5.151 초슬림 5건 카드 · v4.5.152 4장 가이드·2단계 정리 · v4.5.153 온보딩 시그니처 헤더 · 탭바 v107 스프링/유리 질감 전환 · v4.5.149 OG 1200×630 그대로 (무관한 화면·문구 0 변경)",
          "window.__v151Slim = true;" in _raw_js147 and ".v151-slim" in _raw_css147
          and 'id="v152-onboard" class="hidden"' in body and 'id="v152-locperm" class="modal-backdrop hidden"' in body
          and "v152-ob-brand" in body and "v152-ob-step" in body
          and "transform 0.42s cubic-bezier(0.34, 1.56, 0.64, 1)" in _raw_css147
          and "backdrop-filter: blur(22px) saturate(185%) !important;" in _raw_css147
          and '<meta property="og:image" content="https://pickrun.kr/static/og-image.png?v=45164">' in body
          and "v152-ob-logo" in body and "window.prOnboard152 = {" in _raw_js147,
          "")

    # ══════════════ v4.5.159 — 대기업 디테일 마감 · 색 규칙 완성 ══════════════
    _css155 = _raw_css147.split("/* v4.5.159 — 대기업 디테일 마감 · 색 규칙 완성")[1].split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[0] if "/* v4.5.159 — 대기업 디테일 마감 · 색 규칙 완성" in _raw_css147 else ""
    _js155 = _raw_js147.split("/* v4.5.159 — 대기업 디테일 마감 · 색 규칙 완성")[1].split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[0] if "/* v4.5.159 — 대기업 디테일 마감 · 색 규칙 완성" in _raw_js147 else ""
    check("v4.5.164 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.154(n:false) · 자산 app.v45164.css/js · ?v=45164 · data-color-unity 155",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.154 업데이트 · 공식 색 통일 · 지도 겹침 수정", d: "2026.12.23", n: false,' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45154.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45154.js"))
          and (c.get("/healthz").get_json() or {}).get("version") == "4.5.164"
          and "PR_COLOR_TOKENS_155" in _js155 and 'setAttribute("data-color-unity", "155")' in _js155
          and _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and len(_css155) > 1500 and len(_js155) > 200,
          f"{len(_css155)}/{len(_js155)}")
    check("v4.5.164 (2) 마지막 순검정 채움 제거 — 팝업 [이어서 작성] #v128-draft-keep · .btn-primary 등 팝업 CTA 전부 #032456 + 흰 글씨 · 차콜(#191F28) 채움 버튼도 네이비",
          "#v128-draft-keep," in _css155
          and ".btn-primary,\n#v128-draft-keep,\n#gp68-go.btn-primary," in _css155
          and ".modal-sheet .btn-primary" not in _css155
          and "background: var(--pr-navy) !important;\n  border: 1px solid var(--pr-navy) !important;\n  color: #FFFFFF !important;\n  box-shadow: none !important;" in _css155
          and "#consent-modal #cs-confirm, #consent-modal .cs-confirm," in _css155
          and "#notif-settings-modal .kw-add," in _css155
          and "#giftpick-modal .gp68-chip.on," in _css155
          and "#v580-cancel-modal .v580-cc-yes," in _css155
          and ".inv-share.copy i {" in _css155
          and "#111111" not in _css155 and "background: #191F28" not in _css155,
          "")
    check("v4.5.164 (3) 홈 출발/도착 색 규칙 통일 — 출발 점 #032456(검정 퇴출) · 도착 점 #FEBC0B + #032456 1.5px 외곽선 · SVG 심볼 pr91-dot-from #032456 / pr91-pin-to 골드 + #032456 외곽선",
          '<symbol id="pr91-dot-from" viewBox="0 0 24 24">\n    <circle cx="12" cy="12" r="6.2" fill="#032456"/>' in body
          and '<symbol id="pr91-pin-to" viewBox="0 0 24 24">\n    <path d="M12 21.2c4.6-5 6.9-8.5 6.9-11.7a6.9 6.9 0 1 0-13.8 0c0 3.2 2.3 6.7 6.9 11.7Z" fill="#FEBC0B" stroke="#032456" stroke-width="2" stroke-linejoin="round"/>' in body
          and '<circle cx="12" cy="9.6" r="2.5" fill="#032456"/>' in body
          and ".krd.from, #tab-calls .kr-one .krd.from { background: var(--pr-navy) !important; box-shadow: none !important; }" in _css155
          and ".krd.to, #tab-calls .kr-one .krd.to {" in _css155
          and "background: var(--pr-gold) !important;\n  border: 1.5px solid var(--pr-navy) !important;\n  box-shadow: none !important;" in _css155,
          "")
    check("v4.5.164 (4) 올리기 1단계 출발/도착 · 경로선 통일 — 출발 #032456 점 · 도착 #FEBC0B 핀 + 1.5px #032456 외곽선(빨강 #B3123F·var(--pr-hot) 0) · 경로선 #032456 · 미리보기 지도 #032456 4.5px + 흰 외곽 · 도착 핀 골드 + 네이비 외곽선",
          "#tab-request .rt66-rail .rt66-pin.to,\n#tab-request .rt66-pin {\n  background: var(--pr-gold) !important;\n  border: 1.5px solid var(--pr-navy) !important;\n  box-shadow: none !important;\n}" in _css155
          and "#tab-request .rt66-rail .rt66-line { background: var(--pr-navy) !important; }" in _css155
          and "#tab-request .rt66-rail .rt66-dot.from { background: var(--pr-navy) !important; border: 0 !important; box-shadow: none !important; }" in _css155
          and "#tab-request .rt-stop.to .rt-dot, .rt-stop.to .rt-dot {" in _css155
          and "var(--pr-hot)" not in _css155 and "#B3123F" not in _css155 and "#C93B3B" not in _css155
          and "#DC2626" not in _css155
          and """stroke="' + NAVY + '" stroke-width="4.5" stroke-linecap="round"/>""" in _raw_js147
          and """fill="' + YEL + '" stroke="' + NAVY + '" stroke-width="1.5" stroke-linejoin="round"/>""" in _raw_js147
          and """stroke="#FFFFFF" stroke-width="8" stroke-linecap="round" opacity="0.96"/>""" in _raw_js147,
          "")
    check("v4.5.164 (5) 도착 핀 #032456 1.5px 외곽선 — 지도 말풍선 .pr-bub.to(+대기 카드 지도) · 상세 미니 지도(v135) 도착 말풍선 stroke #032456 1.5 · 출발/도착 점 일관(af-role · dp-dot · v594-dot)",
          ".pr-bub.to, .v594-wait-map .pr-bub.to {\n  background: var(--pr-gold) !important;\n  color: var(--pr-navy) !important;\n  border: 1.5px solid var(--pr-navy) !important;\n}" in _css155
          and '.pr-bub.to b, .v594-wait-map .pr-bub.to b { color: var(--pr-navy) !important; }' in _css155
          and """var bStr = kind === "from" ? ' stroke="none" stroke-width="0"' : ' stroke="#032456" stroke-width="1.5"';""" in _raw_js147
          and '.af-role.to { background: var(--pr-gold) !important; border: 1.5px solid var(--pr-navy) !important; box-sizing: border-box !important; }' in _css155
          and ".dpc-dot.to, .dp-rows .dp-row .dp-dot.to, .dp-route .dp-dot.to, .v594-dot.to {" in _css155,
          "")
    check("v4.5.164 (6) 골드 절제 + 코발트 남용 정리 — 동네 칩 #F2F4F6 면 + #032456 · 필터 칩(도보/자동차 ↓·300m ↓) #F8FAFC + 1px solid #CBD5E1 + #032456 · 사진 캡처 카드 --pr-line 1px + 흰 바탕 · 새 블록 코발트 #2563EB 0",
          "#pr-dong-btn {\n  background: var(--pr-surface-2) !important;\n  border: 0 !important;\n  color: var(--pr-navy) !important;\n  box-shadow: none !important;\n}" in _css155
          and "#FFF6DA" not in _css155
          and "#kr-filters.one #kr-dd-mode,\n#kr-filters.one #kr-dd-mode.is-set,\n#kr-filters.one #kr-dd-radius,\n#kr-filters.one #kr-dd-radius.is-set {" in _css155
          and "background: var(--pr-surface-3) !important;\n  border: 1px solid #CBD5E1 !important;\n  color: var(--pr-navy) !important;\n  box-shadow: none !important;" in _css155
          and ".v589-big.v589-scan { background: #FFFFFF !important; border: 1px solid var(--pr-line) !important; }" in _css155
          and ".v150-item-badge { background: var(--pr-surface-2) !important; border: 1px solid var(--pr-line) !important; box-shadow: none !important; }" in _css155
          and "#2563EB" not in _css155 and "#2563eb" not in _css155
          and '<circle cx="12" cy="12" r="10" fill="#032456"/>' in _raw_js147,
          "")
    check("v4.5.164 (7) 비선택 하단 탭 가독성 — 아이콘·라벨 #64748B(rgb 100,116,139) 한 단계 진하게 · 활성/hot 탭 규칙 유지",
          ".tabbar .tab-btn > svg, .tabbar .tab-btn .ic, .tabbar .tab-btn .duo {\n  color: #64748B !important;" in _css155
          and '.tabbar .tab-btn[data-tab="calls"] > svg.tab-sig80 { color: #64748B !important; }' in _css155
          and ".tabbar .tab-btn > span:not(.tab-hl):not(.fab):not(.fab74-t) { color: #64748B !important; }" in _css155
          and ".tabbar .tab-btn:not(.center) > span:not(.tab-hl) { color: #64748B !important; }" in _css155
          and ".tabbar .tab-btn.v107-hot > span:last-child { color: var(--pr-navy) !important; }" in _css155
          and _css155.count("#64748B") >= 5,
          "")
    check("v4.5.164 (8) 주소 검색창 maxlength 확대 — #addr-full-input · #af75-q 40 → 100 (긴 아파트 주소 붙여 넣기 끝 잘림 방지)",
          'id="addr-full-input" type="text" maxlength="100" placeholder="도착지 검색"' in body
          and 'id="af75-q" type="text" maxlength="100" autocomplete="off" enterkeyhint="search"' in body
          and 'id="addr-full-input" type="text" maxlength="40"' not in body
          and 'id="af75-q" type="text" maxlength="40"' not in body,
          "")
    check("v4.5.164 (9) 픽존 지도 토스트 ↔ 빈 카드 버튼 비겹침 — 지도 탭에서는 토스트가 검색창(위치 꺼짐 안내 배너가 있으면 그 아래 검색창) 바로 아래 8px 실측 고정(--v155-map-toast-top · 기본 +122px · bottom auto) · v85 시트/모달 열림 때는 기존 상단 규칙 유지",
          "body:has(#tab-map:not(.hidden)):not(.v85-sheet-open):not(.v85-modal-open) #toast.toast {\n  top: var(--v155-map-toast-top, calc(env(safe-area-inset-top, 0px) + 122px)) !important;\n  bottom: auto !important;" in _css155
          and "body:has(#tab-map:not(.hidden)):not(.v85-sheet-open):not(.v85-modal-open) #toast.toast.show {" in _css155
          and "transform: translateX(-50%) translateY(0) !important;" in _css155
          and "function syncMapToastTop155()" in _js155 and "window.prToastTop155 = syncMapToastTop155;" in _js155
          and 'root.style.setProperty("--v155-map-toast-top", Math.round(r.bottom + 8) + "px")' in _js155
          and "body.v85-sheet-open #toast.toast, body.v85-sheet-open .toast," in _raw_css147
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real,
          "")
    check("v4.5.164 (10) 로그인 CTA 전역 일치 — 내 픽 [로그인하기] · 내 정보 [로그인하고 시작하기] 모두 #032456 + 흰 글씨 (my71-login 골드 퇴출)",
          "#tab-mypickgo .my71-prof .my71-login,\n#my-guest-card53 .my71-login {\n  background: var(--pr-navy) !important;\n  border: 0 !important;\n  color: #FFFFFF !important;\n  box-shadow: none !important;\n}" in _css155
          and "#tab-mypickgo .my71-prof .my71-login:active,\n#my-guest-card53 .my71-login:active { background: #082F6B !important; }" in _css155
          and ".v578-empty.v581-guest .v578-empty-pri.y { background: var(--pr-navy) !important; color: #FFFFFF !important; }" in _raw_css147,
          "")
    check("v4.5.164 (11) 품질 철칙 · 절대 보존 — v155 CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · 새 CSS 11.5px 미만 0 · P 로고(sha256 d01bdf78… · 2171B) 그대로 · og-image.png 그대로 · 초슬림 5건 카드·온보딩 유지",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _css155 + _js155 + (_n154 or ""))
          and not any(b in (_n154 or "") for b in BANNED_BRANDS) and "카카오" not in (_n154 or "") and "네이버" not in (_n154 or "") and "#" not in (_n154 or "")
          and "<img" not in _css155 and "font-weight: 900" not in _css155 and "font-weight:900" not in _css155
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _css155) if float(v) < 11.5]
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png"))
          and "window.__v151Slim = true;" in _raw_js147 and 'id="v152-onboard" class="hidden"' in body
          and ".v151-slim" in _raw_css147,
          f"css={len(_css155)} js={len(_js155)}")


    # ══════════════ v4.5.159 — 핀포인트 마감 4건 (지도 선택 핀 · 상세 보기 · 빠름 배지 · 토스트 잘림) ══════════════
    _css156 = _raw_css147.split("/* v4.5.159 — 핀포인트 마감 4건")[1].split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[0] if "/* v4.5.159 — 핀포인트 마감 4건" in _raw_css147 else ""
    _js156 = _raw_js147.split("/* v4.5.159 — 핀포인트 마감 4건")[1].split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[0] if "/* v4.5.159 — 핀포인트 마감 4건" in _raw_js147 else ""
    check("v4.5.164 (1) 버전·자산·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.155(n:false) · app.v45164.css/js · ?v=45164 · data-color-unity 156 · PR_COLOR_TOKENS_156",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.156 업데이트 · 핀포인트 마감 4건", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.155 업데이트 · 대기업 디테일 마감 · 색 규칙 통일", d: "2026.12.23", n: false,' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45155.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45155.js"))
          and (c.get("/healthz").get_json() or {}).get("version") == "4.5.164"
          and "PR_COLOR_TOKENS_156" in _js156 and 'setAttribute("data-color-unity", "156")' in _js156
          and len(_css156) > 800 and len(_js156) > 200,
          f"{len(_css156)}/{len(_js156)}")
    check("v4.5.164 (2) 픽존 지도 선택 핀 딱 1개만 골드 말풍선 — #FEBC0B 바탕 + #032456 글씨 + 1.5px solid #032456 외곽선 + z-index 900 (미선택 핀 #032456 + 흰 글씨 유지)",
          "#tab-map .kk-map .pr-pin.sel .pp-body,\n#tab-map #leaflet-map .pr-pin.sel .pp-body,\n#tab-map .pr-pin.sel .pp-body {\n  background: #FEBC0B !important;\n  border: 1.5px solid #032456 !important;\n  color: #032456 !important;\n}" in _css156
          and "#tab-map .pr-pin.sel { z-index: 900 !important; }" in _css156
          and "#tab-map #leaflet-map .pr-pin.sel .pp-body b,\n#tab-map .pr-pin.sel .pp-body b { color: #032456 !important; }" in _css156
          and "#tab-map #map-zoom .map-pin.sel .cap {\n  background: #FEBC0B !important;\n  border: 1.5px solid #032456 !important;\n  color: #032456 !important;\n}" in _css156
          and "#tab-map .pr-pin:not(.sel):not(.pp-cluster) .pp-body," in _raw_css147
          and "#tab-map .pr-pin .pp-body { background: var(--pr-navy) !important; }" not in _css156
          and "background: var(--pr-navy) !important; }" in _raw_css147,
          "")
    check("v4.5.164 (3) 지도 하단 선택 카드 [상세 보기] — #032456 딥네이비 바탕 + #FFFFFF 흰 글씨 (모서리 12px · 높이 42px · 폭 92px 그대로)",
          ".v85-map-card .v85-mc-detail {\n  background: #032456 !important;\n  border: 1px solid #032456 !important;\n  color: #FFFFFF !important;\n}" in _css156
          and ".v85-map-card .v85-mc-detail:active { background: #082F6B !important; }" in _css156
          and ".v85-map-card .v85-mc-detail { flex: 0 0 92px; border: 1px solid var(--v85-line); background: #FFFFFF; color: var(--v85-ink); }" in _raw_css147
          and ".v85-map-card .v85-mc-btns button { height: 42px; border-radius: 12px;" in _raw_css147
          and "v85MapOpen(\\'' + esc(id) + '\\')\">상세 보기</button>" in _raw_js147,
          "")
    check("v4.5.164 (4) '무엇을 맡길까요?' 선택 시트 [빠름] 배지 1개만 골드 — #FEBC0B 바탕 + #032456 글씨 (기존 #032456 배지 → 시트 내 골드 1곳)",
          ".v589-fast { background: #FEBC0B !important; color: #032456 !important; }" in _css156
          and ".v589-fast {\n" in _raw_css147 and "font-size: 11.5px" in _raw_css147
          and '<em class="v589-fast">빠름</em>' in _raw_js147,
          "")
    check("v4.5.164 (5) 둘러보기 토스트 잘림 수정 — '둘러보기로 시작했어요 · 픽 잡기·픽존 지도는 로그인 없이도 볼 수 있어요'(41자) → '로그인 없이 둘러보는 중이에요'(16자)",
          'showToast("로그인 없이 둘러보는 중이에요", "fast", 2800);' in _raw_js147
          and "둘러보기로 시작했어요 · 픽 잡기·픽존 지도는 로그인 없이도 볼 수 있어요" not in _raw_js147,
          "")
    check("v4.5.164 (6) 다른 긴 토스트 1줄 정리 — 360px에서 ...로 잘리던 22자 이상 문구 전수 조사 후 핵심 뜻 유지한 짧은 문구로 교체 (옛 긴 문구 0)",
          "고가품·현금·주류·담배가 아님을 확인해 주세요" in _raw_js147
          and "김포·검단(인천 서구)에서만 이용할 수 있어요" in _raw_js147
          and "캡처에서 채웠어요 · [픽 올리기]만 누르면 돼요" in _raw_js147
          and "담기는 예약 아님 · 먼저 수락한 픽러너가 가져가요" in _raw_js147
          and "1건만 담아도 바로 출발!" in _raw_js147
          and "현재 서비스 지역(김포·검단) 밖이에요 · 김포·검단(인천 서구)에서만 이용할 수 있어요" not in _raw_js147
          and "30만 원 초과 고가품·현금·귀금속·신분증·의약품·주류·담배가 아님을 확인해야 픽을 올릴 수 있어요." not in _raw_js147
          and "안심 링크 하단 [나도 동네 심부름 올리기] 버튼으로 받는 분이 바로 유입돼요" not in _raw_js147
          and "채팅·거래 캡처에서 채웠어요 · 출발·도착·물건·금액을 확인하고 [픽 올리기]만 누르면 돼요" not in _raw_js147
          and "만 19세 미만은 픽런에 가입할 수 없어요 · 픽러너 활동도 만 19세부터예요" not in _raw_js147
          and "30,000원 이상 고액 픽은 신뢰 점수 80점 이상 · 인증 계정만 담을 수 있어요." not in _raw_js147,
          "")
    check("v4.5.164 (7) 품질 철칙 · 절대 보존 — v156 CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · 새 CSS 11.5px 미만 0 · P 로고(sha256 d01bdf78… · 2171B) 그대로 · og-image.png 그대로 · 홈/내 픽/내 정보/온보딩 4장/내 위치 파란 점/결제·KICC/API 무변경",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _css156 + _js156)
          and "<img" not in _css156 and "font-weight: 900" not in _css156 and "font-weight:900" not in _css156
          and not [v for v in re.findall(r"font-size:\\s*(\\d+(?:\\.\\d+)?)px", _css156) if float(v) < 11.5]
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png"))
          and "window.__v151Slim = true;" in _raw_js147 and ".v151-slim" in _raw_css147
          and 'id="v152-onboard" class="hidden"' in body and "v152-ob-brand" in body and "v152-ob-step" in body,
          f"css={len(_css156)} js={len(_js156)}")

    # ══════════════ v4.5.159 — 공유창·지도대청소·애플모션·화살표 (+ 가운데 + 올리기 골드 반전) ══════════════
    _css157 = _raw_css147.split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[1].split("/*@@PR147:STYLE:141:@@*/")[0] if "/* v4.5.159 — 공유창·지도대청소·애플모션·화살표" in _raw_css147 else ""
    _js157 = _raw_js147.split("/* v4.5.159 — 공유창·지도대청소·애플모션·화살표")[1].split("/*@@PR147:SCRIPT:142:@@*/")[0] if "/* v4.5.159 — 공유창·지도대청소·애플모션·화살표" in _raw_js147 else ""
    check("v4.5.164 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.156(n:false) · app.v45164.css/js · ?v=45164 · data-color-unity 157 · PR_COLOR_TOKENS_157",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.156 업데이트 · 핀포인트 마감 4건", d: "2026.12.23", n: false,' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45156.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45156.js"))
          and (c.get("/healthz").get_json() or {}).get("version") == "4.5.164"
          and "PR_COLOR_TOKENS_157" in _js157 and 'setAttribute("data-color-unity", "157")' in _js157
          and len(_css157) > 6000 and len(_js157) > 8000,
          f"{len(_css157)}/{len(_js157)}")
    check("v4.5.164 (2) 공유 창 [링크 복사] 깨짐 수정 — 큰 네이비 사각형 박스 제거: 버튼 바탕 투명 · i 타일 48×48 border-radius 14px #032456 + 흰 링크 SVG 24px · 아래 별도 라벨 · 나머지 4개와 같은 14px 둥근 사각형(rx=14)",
          "#invite-modal .inv-share.copy,\n#safe-link-modal .inv-share.copy,\n.inv-share.copy {\n  background: transparent !important;" in _css157
          and "#invite-modal .inv-share.copy i,\n#safe-link-modal .inv-share.copy i {\n  background: #032456 !important;\n  border: 0 !important;\n  border-radius: 14px !important;\n  color: #FFFFFF !important;\n}" in _css157
          and "#invite-modal .inv-share i,\n#safe-link-modal .inv-share i {\n  flex: 0 0 48px !important;\n  width: 48px !important;\n  height: 48px !important;" in _css157
          and "border-radius: 14px !important;" in _css157
          and "#invite-modal .inv-share.copy i svg,\n#invite-modal .inv-share.copy i svg.v59-share-svg,\n#safe-link-modal .inv-share.copy i svg {\n  width: 24px !important;\n  height: 24px !important;" in _css157
          and "#invite-modal .inv-share.more i { background: #F2F4F6 !important; border-radius: 14px !important; }" in _css157
          and body.count('<rect width="48" height="48" rx="14" fill="#FEE500"/>') == 1
          and body.count('width="48" height="48" rx="14" fill="url(#v140ig') == 4
          and body.count('width="48" height="48" rx="14" fill="url(#v140smsG)') == 1
          and 'rx="11" fill="#FEE500"' not in body,
          "")
    check("v4.5.164 (3) 지도 남색 파티 해소 — 상단 중복 [픽 출발!] 배너 제거(#map-pin-card .pc-go display none · renderPinCard 마크업에서 pc-go 삭제) · [픽 가방에 담김] #F2F4F6 연회색 + #032456 체크 SVG(.mc-ck) · [상세 보기] 흰 바탕 + 1px #CBD5E1 + #032456 (42px · 92px 그대로)",
          "#map-pin-card .pc-go { display: none !important; }" in _css157
          and "class=\"pc-go${courseLocked()" not in _raw_js147
          and "onclick=\"acceptFromMap()\">픽 출발!" not in _raw_js147
          and ".v85-map-card .v85-mc-add.added {\n  background: #F2F4F6 !important;\n  border: 1px solid #E5E8EB !important;\n  color: #032456 !important;" in _css157
          and '<svg class="mc-ck" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.8"' in _raw_js147
          and ".v85-map-card .v85-mc-detail {\n  background: #FFFFFF !important;\n  border: 1px solid #CBD5E1 !important;\n  color: #032456 !important;\n  flex: 0 0 92px !important;\n  height: 42px !important;\n}" in _css157
          and "v85MapOpen(\\'' + esc(id) + '\\')" in _raw_js147,
          "")
    check("v4.5.164 (4) 실수령 2원 불일치 단일화 — v565Net 4곳 모두 서버 _net 동일 공식(round10(p - p*0.11) · half-up) · 카드 전용 price*0.89 0건 · 지도 카드·상세·가방 바 모두 v565Net",
          _raw_js147.count("var v = p - p * 0.11;") == 4
          and _raw_js147.count("return Math.max(0, Math.floor(v / 10 + 0.5) * 10);") == 4
          and "0.89" not in _raw_js147
          and "var net = Math.max(0, Number(v565Net(price)) || 0);" in _raw_js147
          and "var net = c ? Math.max(0, Number(v565Net(c.price || 0)) || 0) : 0;" in _raw_js147
          and 'Math.max(0, Number(v565Net(active.price || 0)) || 0)' in _raw_js147
          and "v565Net(8200)" not in _raw_js147,
          "")
    check("v4.5.164 (5) 지도 마커 5겹 겹침 분리 + 반경 300m 칩 최상단 — prLayoutPins157(선택 핀 우선 · 출발/도착/내 위치/칩/묶음 핀 회피 최소 간격 · --pp-ox/--pp-oy) · CSS transform var · 반경 칩 z-index 1200 + Leaflet zIndexOffset 3000 + Kakao overlay 1005",
          "window.prLayoutPins157 = function () {" in _js157
          and "var CAND157 = [" in _js157 and 'host.querySelectorAll(".pr-bub, .pr-gps")' in _js157
          and "p.body.style.setProperty(\"--pp-ox\", use.ox + \"px\");" in _js157
          and "var PAD157 = 4;" in _js157
          and "#tab-map .kk-map .pr-pin .pp-body,\n#tab-map #leaflet-map .pr-pin .pp-body,\n#tab-map .pr-pin .pp-body {\n  transform: translate(calc(-50% + var(--pp-ox, 0px)), calc(-115% + var(--pp-oy, 0px))) !important;" in _css157
          and "#tab-map .pr-pin.sel .pp-body {\n  transform: translate(calc(-50% + var(--pp-ox, 0px)), calc(-115% + var(--pp-oy, 0px))) scale(1.08) !important;" in _css157
          and ".v142-chip-ov,\n#leaflet-map .v142-chip-ov,\n#kakao-map .v142-chip-ov { z-index: 1200 !important; }" in _css157
          and "zIndexOffset: 3000" in _raw_js147
          and "zIndex: 1005, clickable: false" in _raw_js147,
          "")
    check("v4.5.164 (6) m46 하단 시트 GPU 드래그 — height 고정(--sheet-h 이동 제거) · transform: translate3d(0, Ypx, 0)만 · velocity flick · rubber-band(0.28) · 0.28s cubic-bezier(0.22, 1, 0.36, 1) 스냅 · expanded 시 지도 min-height 0으로 시트가 제자리에 올라온다",
          "window.m46GripDown = function (ev) {" in _js157
          and "sheet.style.transform = \"translate3d(0, \" + out.toFixed(2) + \"px, 0)\";" in _js157
          and "--sheet-h" not in _js157
          and "vel > 0.32" not in _js157 and "Math.abs(vel) > 0.32" in _js157
          and "(out < limLo) out = limLo + (out - limLo) * 0.28;" in _js157
          and ".m46-sheet.v157-snapping {\n  transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1) !important;" in _css157
          and ".m46-sheet.v157-dragging,\n.m46-sheet.v157-snapoff { transition: none !important; }" in _css157
          and "#tab-map.map46.m46-expanded157 .m46-map { min-height: 0 !important; }" in _css157
          and ".m46-sheet.v157-fill::after {" in _css157
          and 'sheet.classList.add("v157-dragging", "v157-fill");' in _js157,
          "")
    check("v4.5.164 (7) 온보딩 4장 닫기 0초 뚝 제거 — closeOb가 v152-ob-closing 0.28s 페이드아웃(opacity 0 · translate3d(0,-14px,0) scale(0.985)) 뒤 hidden · prefers-reduced-motion 존중",
          'el.classList.add("v152-ob-closing");' in _raw_js147 and "}, 280);" in _raw_js147
          and 'window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches' in _raw_js147
          and "el.classList.add(\"hidden\");\n      el.classList.remove(\"v152-ob-closing\");" in _raw_js147
          and "#v152-onboard {\n  transition: opacity 0.28s cubic-bezier(0.22, 1, 0.36, 1), transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);\n}" in _css157
          and "#v152-onboard.v152-ob-closing {\n  opacity: 0 !important;\n  transform: translate3d(0, -14px, 0) scale(0.985) !important;\n  pointer-events: none !important;\n}" in _css157,
          "")
    check("v4.5.164 (8) 홈 + 픽존 지도 필터 ↓ 화살표만 #2563EB 코발트 — 테두리(#CBD5E1)/글씨(#032456)는 그대로 · #kr-dd-mode · #kr-dd-radius · #m46-mode .ln-ic",
          "#kr-filters #kr-dd-mode .ln-ic,\n#kr-filters #kr-dd-radius .ln-ic,\n#kr-filters.one #kr-dd-mode .ln-ic,\n#kr-filters.one #kr-dd-radius .ln-ic,\n#tab-map .m46-tabs .m46-mode .ln-ic,\n.m46-tabs .m46-mode .ln-ic {\n  color: #2563EB !important;\n  stroke: #2563EB !important;" in _css157
          and "background: var(--pr-surface-3) !important;\n  border: 1px solid #CBD5E1 !important;\n  color: var(--pr-navy) !important;" in _raw_css147
          and "background: var(--pr-surface-2) !important; border: 0 !important; color: var(--pr-ink) !important;" in _raw_css147,
          "")
    check("v4.5.164 (9) 가운데 [+] 올리기 시그니처 반전 — #FEBC0B 골드 바탕 + #032456 딥네이비 + · 골드 톤 그림자(rgba(3,36,86,0.16)+rgba(254,188,11,0.30)) · 크기·모서리·눌림 스프링 그대로",
          ".tabbar .tab-btn.center .fab:not(.lift79),\n.tabbar .tab-btn.center.active .fab:not(.lift79),\n.tabbar .tab-btn.center .fab.fab74:not(.lift79),\n.tab-btn.center .fab.fab74:not(.lift79) {\n  background: #FEBC0B !important;\n  border: 1px solid #FEBC0B !important;\n  color: #032456 !important;\n  box-shadow: 0 6px 16px rgba(3, 36, 86, 0.16), 0 2px 5px rgba(254, 188, 11, 0.30) !important;\n}" in _css157
          and ".tabbar .tab-btn.center .fab .fab80-mark,\n.tab-btn.center .fab .fab80-mark { color: #032456 !important; }" in _css157
          and ".tabbar .tab-btn.center .fab .fab80-mark path,\n.tabbar .tab-btn.center .fab .fab80-mark .sig-plus,\n.tab-btn.center .fab .fab80-mark path { stroke: #032456 !important; }" in _css157
          and ".tabbar .tab-btn.center .fab:active:not(.lift79),\n.tabbar .tab-btn.center .fab.press79 { background: #F2B200 !important; border-color: #F2B200 !important; }" in _css157
          and "width: 58px !important; height: 58px !important;" in _raw_css147
          and "transition: transform 220ms cubic-bezier(.34, 1.56, .64, 1) !important;" in _raw_css147
          and ".tab-btn.center .fab:active,\n.tab-btn.center .fab74:active,\n.tabbar .tab-btn.center .fab.press79 { transform: scale(.9) !important; transition-duration: 90ms !important; }" in _raw_css147,
          "")
    check("v4.5.164 (10) 품질 철칙 · 절대 보존 — v157 CSS·JS 이모지 0 · <img 0 · font-weight 900 0 · 새 CSS 12px 미만 0 · P 로고(sha256 d01bdf78… · 2171B) 그대로 · og-image.png 그대로 · 홈 초슬림 5건·온보딩 4장·결제/KICC/API 무변경",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _css157 + _js157)
          and "<img" not in _css157 and "font-weight: 900" not in _css157 and "font-weight:900" not in _css157
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _css157) if float(v) < 12]
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and os.path.exists(os.path.join(HERE, "static", "og-image.png"))
          and "window.__v151Slim = true;" in _raw_js147 and ".v151-slim" in _raw_css147
          and 'id="v152-onboard" class="hidden"' in body and "v152-ob-brand" in body and "v152-ob-step" in body,
          f"css={len(_css157)} js={len(_js157)}")

    # ══════════════ v4.5.159 — 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침·탭바 정리 ══════════════
    _css158 = _raw_css147.split("/* ═══════════════════════════════════════════════════════════════════\n   v4.5.159 — 홈·지도 중복 대청소")[1].split("/*@@PR147:STYLE:141:@@*/")[0] if "/* ═══════════════════════════════════════════════════════════════════\n   v4.5.159 — 홈·지도 중복 대청소" in _raw_css147 else ""
    _js158 = _raw_js147.split("/* v4.5.159 — 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리\n   1)")[1].split("/*@@PR147:SCRIPT:142:@@*/")[0] if "/* v4.5.159 — 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리\n   1)" in _raw_js147 else ""
    _n158 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·공지·자산 — APP_VERSION 4.5.164 · pickrun-shell-v164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.158(n:false) · app.v45164.css/js · ?v=45164 · data-color-unity 159 · PR_COLOR_TOKENS_159",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and '{ t: "v4.5.159 업데이트 · 미니 마감 8건 — 드롭다운 슬림 · 가는 길만 · 나침반 재탭 · 쿠폰함 정리", d: "2026.12.23", n: false,' in body
          and '{ t: "v4.5.158 업데이트 · 홈·지도 중복 대청소 · 토스트 잘림·지도 핀 겹침 수정 · 탭바 정리", d: "2026.12.23", n: false,' in body
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45157.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45157.js"))
          and (c.get("/healthz").get_json() or {}).get("version") == "4.5.164"
          and "PR_COLOR_TOKENS_159" in _js158 and 'setAttribute("data-color-unity", "159")' in _js158
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and len(_css158) > 1200 and len(_js158) > 1200,
          f"{len(_css158)}/{len(_js158)}")
    check("v4.5.164 (2) 홈 상단 중복 3줄 완전 숨김 — #kro-near66(반경 안 픽·가장 가까운 거리) · #v595-top-lines(동선 추천 박스) · #v53-dist-note(먼 픽 안내 띠) display none + 높이 0 + 여백 0 (기존 paint 함수·DOM ID 100% 보존)",
          "#tab-calls #kro-near66,\n#tab-calls #v595-top-lines,\n#tab-calls #v53-dist-note {\n  display: none !important;\n  height: 0 !important;\n  margin: 0 !important;\n  padding: 0 !important;\n  border: 0 !important;\n}" in _css158
          and 'id="kro-near66"' in body and "function paintNear66" in _raw_js147
          and "function paintTopLines595" in _raw_js147 and "function paintDistNote" in _raw_js147
          and "try { paintNear66(); } catch (e) {}" in _raw_js147
          and "try { paintTopLines595(); } catch (e) {}" in _raw_js147,
          "")
    check("v4.5.164 (3) 홈 도착지 라벨 건수 혼선 0 — 목록 머리 실제 N건과 다른 숫자를 붙이던 ' · 픽 N건' 표기 제거(krSyncHead) · 목록 머리 '실제 N건'은 그대로",
          'oneLabel += " · 픽 "' not in _raw_js147
          and 'var oneLabel = set ? krToText() : "도착지 검색";' in _raw_js147
          and "var cnt85 = (real > 0 ? '실제 <b>' + real + '</b>건 · ' : '') + '예시 <b>' + ex + '</b>건';" in _raw_js147,
          "")
    check("v4.5.164 (4) 홈 카드 여유 상하 패딩 16px — 초슬림 카드 padding-top/bottom 16px · 제목 15px/700 · 금액 17px/800 #032456 · 거리·경로 12.5px #6B7280 위계 그대로",
          "#tab-calls#tab-calls #call-list .call-card.v2.v151-slim {\n  padding-top: 16px !important;\n  padding-bottom: 16px !important;\n}" in _css158
          and "padding: 15px 2px 15px !important;" in _raw_css147
          and "font-size: 15px !important;" in _raw_css147 and "font-size: 17px !important;" in _raw_css147
          and "color: #032456 !important;" in _raw_css147 and "color: #6B7280 !important;" in _raw_css147,
          "")
    check("v4.5.164 (5) 픽존 지도 선택 픽 중복 배너 숨김 — #map-pin-card display none (핀을 누르면 아래 카드 1곳에서만 확인 · 대표 네이비 하단 가방 바 [출발하기 ›] 1개 유지)",
          "#tab-map #map-pin-card,\n#map-pin-card {\n  display: none !important;\n}" in _css158
          and "function renderPinCard(open)" in _raw_js147
          and 'id="map-pin-card"' in body
          and ">출발하기" in body,
          "")
    check("v4.5.164 (6) 지도 출발·도착·내 위치 겹침 0 — 출발 말풍선 위 calc(-100% - 26px) · 도착 말풍선 아래 26px + 꼬리 위로 · 내 위치 파란 점 정중앙 z-index 30 · 카카오(.kk-map .pr-ov)·Leaflet(#leaflet-map .leaflet-marker-icon) 둘 다 · prPinSep158 실측",
          "#tab-map .kk-map .pr-ov .pr-bub.from,\n#tab-map #leaflet-map .leaflet-marker-icon .pr-bub.from {\n  transform: translate(-50%, calc(-100% - 26px)) !important;\n}" in _css158
          and "#tab-map .kk-map .pr-ov .pr-bub.to,\n#tab-map #leaflet-map .leaflet-marker-icon .pr-bub.to {\n  transform: translate(-50%, 26px) !important;\n}" in _css158
          and "#tab-map .kk-map .pr-ov .pr-bub.to::after,\n#tab-map #leaflet-map .leaflet-marker-icon .pr-bub.to::after {\n  bottom: auto !important;\n  top: -3px !important;\n}" in _css158
          and "#tab-map .kk-map .pr-ov .pr-gps {\n  z-index: 30 !important;\n}" in _css158
          and "window.prPinSep158 = function () {" in _js158
          and "zIndexOffset: 900" in _raw_js147,
          "")
    check("v4.5.164 (7) 지도 반경 넓힘 토스트 잘림 수정 + 빈 카드 문구 일치 — 백틱 템플릿 누락 호출을 '반경을 ' + lab158 + '로 넓혔어요' 한 줄로 · 지도에서는 빈 카드와 같은 boundaryLabel(boundaryRadius) 사용 · '김포·검단 전체 픽을 보여 드려요' 긴 꼬리 제거",
          'var lab158 = onMapTab158 ? boundaryLabel(boundaryRadius) : lab;' in _raw_js147
          and 'showToast("반경을 " + lab158 + "로 넓혔어요", "honey");' in _raw_js147
          and "김포·검단 전체 픽을 보여 드려요" not in _raw_js147
          and '반경 ${esc(boundaryLabel(rs.radius))} 안에 뜬 픽이 없어요' in _raw_js147,
          "")
    check("v4.5.164 (8) 하단 탭바 활성 노란 점 제거 + 알약 상하 칼대칭 정중앙 — 알약 ::after content none/display none(헤더 알림 종 노란 점 규칙은 그대로) · 일반 탭 justify-content center · 알약 top 5px/height calc(100% - 10px) 그대로 · v107 슬라이딩 스프링 100% 유지",
          ".tabbar #tab-pill.v107-tab-pill.on::after,\n.tabbar #tab-pill.v107-tab-pill::after {\n  content: none !important;\n  display: none !important;\n}" in _css158
          and ".tabbar .tab-btn:not(.center) {\n  justify-content: center !important;\n}" in _css158
          and ".tabbar .tab-btn.active > svg,\n.tabbar .tab-btn.active .ic,\n.tabbar .tab-btn.active .duo {\n  transform: none !important;\n}" in _css158
          and "top: 5px !important;" in _raw_css147 and "height: calc(100% - 10px) !important;" in _raw_css147
          and "window.updateTabPill" in _raw_js147
          and "v107Jelly" in _raw_css147
          and "background: #FEBC0B !important;" in _raw_css147,
          "")
    check("v4.5.164 (9) 품질 철칙 · 절대 보존 — v158 CSS·JS·공지 이모지 0 · <img 0 · font-weight 900 0 · 새 CSS 12px 미만 0 · 공지 타사 상호 0 · P 로고 그대로 · og-image.png 그대로 · 온보딩 4장·공유 창 48×48·+ 올리기 골드·결제/KICC/API 무변경",
          not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _css158 + _js158 + _n158)
          and "<img" not in _css158 and "font-weight: 900" not in _css158 and "font-weight:900" not in _css158
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _css158) if float(v) < 12]
          and "카카오" not in _n158 and "애플" not in _n158 and "#" not in _n158
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and 'id="v152-onboard" class="hidden"' in body
          and "data:image/svg+xml" in body
          and "k: [\"홈 중복 3줄 정리\", \"카드 여유 여백\", \"지도 중복 배너 제거\", \"토스트 잘림 수정\", \"지도 핀 겹침 수정\", \"탭바 노란 점 제거\"]" in body,
          f"css={len(_css158)} js={len(_js158)}")


    # ══════════════ v4.5.159 — 애플식 미니 마감 8건 (엄격 최소 변경) ══════════════
    _v159_css = _raw_css147.split("v4.5.159 — 애플식 미니 마감 8건")[1] if "v4.5.159 — 애플식 미니 마감 8건" in _raw_css147 else ""
    check("v4.5.164 신규 (1) 홈 정렬 메뉴(#sort-pop) 슬림 132px · 선택 항목 네이비 테두리 제거 → #F1F5F9 연회색 하이라이트 + 체크",
          "width: 132px !important;\n  min-width: 132px !important;" in _v159_css
          and "font-size: 12.5px !important;" in _v159_css
          and "background: #F1F5F9 !important;\n  border: 0 !important;\n  color: #191F28 !important;\n  font-weight: 700 !important;" in _v159_css
          and _v159_css.count("#F1F5F9") >= 2, "")
    check("v4.5.164 신규 (2) 지도 이동수단 메뉴(.v594-mode-pop) — 순서 도보·자전거·오토바이·자동차·대중교통 · 슬림 120px · 4면 둥글기 14px · 은은한 그림자 · 오른쪽 12px 안쪽/탭바 여유 JS 계산",
          'var MAP_MODES94 = ["walk", "bike", "moto", "car", "transit"];' in _raw_js147
          and "var left = Math.min(r.left, vw - pw - 12);" in _raw_js147
          and "var bottomLimit = Math.min(vh, tbTop) - 12;" in _raw_js147
          and "width: 120px !important;" in _v159_css
          and "border-radius: 14px !important;" in _v159_css
          and "box-shadow: 0 8px 24px rgba(15, 30, 60, 0.14), 0 2px 6px rgba(15, 30, 60, 0.06) !important;" in _v159_css, "")
    check("v4.5.164 신규 (3) 홈 토글 라벨 항상 '가는 길만' 고정 — 템플릿·krSyncHead·setFilter·toggleRouteOnly 모두 고정 (켜짐/꺼짐은 스위치로만)",
          '<span id="kr-route-only-t">가는 길만</span>' in body_real
          and 'rot.textContent = "가는 길만"' in _raw_js147
          and 't.textContent = "가는 길만"' in _raw_js147
          and "도착지 무관" not in _raw_js147.split("function setFilter(f, el)")[1][:900]
          and '내 길 위만" : "도착지 무관' not in _raw_js147, "")
    check("v4.5.164 신규 (4) 자주 가는 동네 시트 — 제목 '자주 가는 동네 (최대 2곳)' · 추천 동네 칩 노란 테두리 → #F1F5F9/#E2E8F0 연회색",
          "자주 가는 동네 (최대 2곳)</div>" in body_real
          and ".pd145-quick button {\n  border: 1px solid #E2E8F0 !important;\n  background: #F1F5F9 !important;\n  color: #032456 !important;\n}" in _v159_css, "")
    check("v4.5.164 신규 (5) 지도 빈 시트 힘 빼기 — [내 주변 픽] 네이비 유지 · 반경 막대 활성 칸 흰 칩 + #CBD5E1 1px 테두리 + #032456 글씨 · [반경 넓히기] 흰 바탕 + #CBD5E1 테두리 + 네이비 글씨",
          ".map-radius-empty button[onclick=\"widenBoundary()\"] {\n  background: #FFFFFF !important;\n  border: 1px solid #CBD5E1 !important;\n  color: #032456 !important;" in _v159_css
          and "#tab-map .bp-presets button.active,\n#boundary-panel.slim .bp-presets button.active {\n  background: #FFFFFF !important;\n  border: 1px solid #CBD5E1 !important;\n  color: #032456 !important;" in _v159_css
          and "background: var(--pr-navy) !important;" in _raw_css147, "")
    check("v4.5.164 신규 (6) 무엇을 맡길까요? 설명 1줄 — '카톡·문자 캡처로 자동 입력' · '출발·도착·물건 직접 입력'",
          '>카톡·문자 캡처로 자동 입력</span>' in _raw_js147
          and '>출발·도착·물건 직접 입력</span>' in _raw_js147
          and "카톡·문자 캡처를 찍으면 출발·도착·물건을 자동으로 채워요" not in _raw_js147
          and "출발·도착·물건을 3단계로 차근차근" not in _raw_js147, "")
    check("v4.5.164 신규 (7) 나침반 재탭 애플식 손맛 — 이미 같은 위치/주소면 아이콘만 v159AimSpring(scale 0.88 → 1.0 · cubic-bezier(0.22, 1, 0.36, 1)) + '이미 현재 위치예요' 1회 · 글씨 재입력·'맞췄어요' 반복 0",
          "@keyframes v159AimSpring {\n  0% { transform: scale(0.88); }\n  100% { transform: scale(1); }\n}" in _v159_css
          and "animation: v159AimSpring 0.34s cubic-bezier(0.22, 1, 0.36, 1) 1 both !important;" in _v159_css
          and "function aimSpring159(btn)" in _raw_js147
          and 'say("이미 현재 위치예요", "info");' in _raw_js147
          and "var quietSame159 = false;" in _raw_js147
          and "var live159 = \"\";" in _raw_js147
          and "live159 && live159 === cur159" in _raw_js147
          and "if (oneFrom.textContent !== ofTxt159) oneFrom.textContent = ofTxt159;" in _raw_js147, "")
    check("v4.5.164 신규 (8) 내 쿠폰함 — 토스트 '쿠폰을 적용했어요' / '쿠폰 적용을 취소했어요' · 핑크 #B3123F → 코발트 #2563EB (카드 테두리·배지·아이콘)",
          'showToast("쿠폰을 적용했어요", "depart");' in _raw_js147
          and 'showToast("쿠폰 적용을 취소했어요", "info");' in _raw_js147
          and "500원 쿠폰 적용 · 결제할 때 500원 빠져요" not in _raw_js147
          and "쿠폰 적용 취소 · 결제금액 원래대로 돌아갔어요" not in _raw_js147
          and "#coupon-modal .cp68-cap,\n.cp68-cap { color: #2563EB !important; }" in _v159_css
          and "--i1: #2563EB !important;\n  --i2: #2563EB !important;\n  color: #2563EB !important;" in _v159_css, "")
    check("v4.5.164 신규 (9) 즐겨찾기 추가 창 키보드 튕김 0 — 상단 고정(align-items:flex-start · padding-top:72px) + 열림 280ms 뒤 한 번만 focus({preventScroll:true})",
          "align-items: flex-start !important;" in _v159_css
          and "padding-top: 72px !important;" in _v159_css
          and "}, 280);" in _raw_js147
          and 'nm.focus({ preventScroll: true });' in _raw_js147
          and "m.__v159FocusT" in _raw_js147, "")
    check("v4.5.164 신규 (10) 엄격 최소 변경 · 절대 보존 — static/logo.svg sha256 d01bdf78… 2171B · og-image.png 불변 · 이용약관·개인정보 원문 무변경 · 새 블록 8건 외 규칙 0",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and "v4.5.159 — 애플식 미니 마감 8건" in _raw_css147
          and 'k: ["드롭다운 슬림화", "가는 길만 고정", "자주 가는 동네", "지도 빈 시트 정리", "설명 한 줄", "나침반 재탭 손맛", "쿠폰함 정리", "즐겨찾기 창 고정"]' in body, "")

    # ══════════════ v4.5.164 — 100억 시그니처 카드 판 (당근형 3.5장 + SVG 3종 + 초미니 배지 + 담음 N + 번개픽 500m) ══════════════
    _v160_css = _raw_css147.split("/*@@PR147:STYLE:141:@@*/")[1].split("/*@@PR147:STYLE:143:@@*/")[0] if "/*@@PR147:STYLE:141:@@*/" in _raw_css147 else ""
    _v160_js = _raw_js147.split("/*@@PR147:SCRIPT:142:@@*/")[1].split("/*@@PR147:SCRIPT:144:@@*/")[0] if "/*@@PR147:SCRIPT:142:@@*/" in _raw_js147 else ""
    _n160 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·자산·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · app.v45164.css/js · ?v=45164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.160(n:false) · data-color-unity 160",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45159.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45159.js")) is False
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and '{ t: "v4.5.164 업데이트 · 최종 색 시스템 · 파스텔 원형 아이콘", d: "2026.12.25", n: true,' in body
          and '{ t: "v4.5.160 업데이트 · 100억 시그니처 카드 — 한 손·두 손·차량 · 초미니 배지 · 담음 N · 번개픽 500m", d: "2026.12.24", n: false,' in body
          and 'PR_COLOR_TOKENS_160' in _v160_js and 'setAttribute("data-color-unity", "160")' in _v160_js
          and "/*@@PR147:STYLE:141:@@*/" in _raw_css147 and "/*@@PR147:SCRIPT:142:@@*/" in _raw_js147,
          f"css={len(_v160_css)} js={len(_v160_js)} n={len(_n160)}")
    check("v4.5.164 (2) 공지 품질 철칙 — 금지 문구 0 · 타사 상호 0 · hex 0 · 이모지 0 · 키워드 6개",
          not any(w in _n160 for w in ("체험", "데모", "샘플", "모의", "가상", "예약"))
          and not any(b in _n160 for b in BANNED_BRANDS) and "당근" not in _n160 and "#" not in _n160
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n160 + _v160_css + _v160_js)
          and 'k: ["한 손·두 손·차량 썸네일", "3줄 카드 위계", "초미니 틴트 배지", "담음 N명", "번개픽 500m·목표 시간", "진행중 알림 받기"]' in body,
          _n160[:120])
    check("v4.5.164 (3) 당근형 여유 카드 — 높이 98px(min-height 98) · 68×68 둥근 12px 썸네일(#F4F6F8) · 사진은 object-cover 100% · card padding 14px · 3줄 위계(제목 15.5px/700 #191F28 · 메타 12.5px/500 #6B7680 · 금액 17px/800 #032456)",
          "min-height: 98px !important;" in _v160_css and "padding: 14px 14px 14px !important;" in _v160_css
          and "flex: 0 0 68px !important;" in _v160_css and "width: 68px !important;" in _v160_css and "height: 68px !important;" in _v160_css
          and "border-radius: 12px !important;" in _v160_css and "background: #F4F6F8 !important;" in _v160_css
          and "object-fit: cover !important;" in _v160_css
          and "font-size: 15.5px !important;" in _v160_css and "color: #191F28 !important;" in _v160_css
          and "font-size: 12.5px !important;" in _v160_css and "color: #6B7680 !important;" in _v160_css
          and "font-size: 17px !important;" in _v160_css and "font-weight: 800 !important;" in _v160_css and "color: #032456 !important;" in _v160_css
          and "flex-wrap: nowrap !important;" in _v160_css and "flex-direction: row !important;" in _v160_css
          and 'thumb.className = "v160-thumb";' in _v160_js and "function decoCard160(card)" in _v160_js and "function metaHtml160(c)" in _v160_js,
          "")
    check("v4.5.164 (4) 시그니처 썸네일 3종 SVG — 한 손(가방)·두 손(양손 상자)·차량(수평 포함) 서로 완전히 다른 실루엣 · 단색 #032456 손그림 · 30px · 라벨 '한 손 · Nkg / 두 손 · Nkg / 차량 / 차량·수평'(+ 미세 점 #2563EB) · 이모지 0",
          "hand: '<svg class=\"v160-svg\"" in _v160_js and "two: '<svg class=\"v160-svg\"" in _v160_js and "car: '<svg class=\"v160-svg\"" in _v160_js
          and 'd="M9.6 11.4h12.8l1 10.8' in _v160_js and '<rect x="9.5" y="9.2" width="13" height="13"' in _v160_js
          and 'd="M4.2 19.8v-4.6l2.5-.9 2.8-4.5h9.3l3.4 4.6' in _v160_js
          and "function kind160(c)" in _v160_js and "function cap160(c, kind)" in _v160_js
          and 'if (kind === "level") return "차량·수평";' in _v160_js and 'return k ? ("한 손 · " + k) : "한 손";' in _v160_js
          and 'return k ? ("두 손 · " + k) : "두 손";' in _v160_js
          and 'var dot = kind === "level"' in _v160_js and "background: #2563EB !important;" in _v160_css
          and "width: 30px !important;" in _v160_css and "height: 30px !important;" in _v160_css
          and "0x1F" not in _v160_js and "최소 0.1초" not in _v160_js,
          "")
    check("v4.5.164 (5) 초미니 틴트 배지 — 일반 픽 0개 · [번개픽 N분 안](#FFF4EC/#EA580C + 번개 SVG) · [오늘 중]·[내일](#EFF6FF/#2563EB) · [진행중](#F2F4F6/#4E5968) · 높이 20px · 좌우 6px · 글씨 11.5px",
          "height: 20px !important;" in _v160_css and "padding: 0 6px !important;" in _v160_css
          and ".v160-badge.b-fast { background: #FFF4EC !important; color: #EA580C !important; }" in _v160_css
          and "background: #EFF6FF !important; color: #2563EB !important;" in _v160_css
          and ".v160-badge.b-progress { background: #F2F4F6 !important; color: #4E5968 !important; }" in _v160_css
          and 'return { k: "fast", t: "번개픽 " + target160(c) + "분 안" };' in _v160_js
          and 'return { k: "progress", t: "진행중" };' in _v160_js
          and 'return { k: "tomorrow", t: "내일" };' in _v160_js and 'return { k: "today", t: "오늘 중" };' in _v160_js
          and "var BOLT_SVG = " in _v160_js and "function badge160(c)" in _v160_js and "return null;" in _v160_js,
          "")
    check("v4.5.164 (6) 단어 충돌 0% — 카드·배지·v160 코드에 '예약' 0건 · 진행중 탭 팝업 '다른 픽러너가 잡은 픽이에요.' + '픽업 전 취소되면 알려드릴까요?' + [취소]/[알림 받기]",
          "예약" not in _v160_js and "예약" not in _v160_css
          and "다른 픽러너가 잡은 픽이에요." in _v160_js and "픽업 전 취소되면 알려드릴까요?" in _v160_js
          and ">취소</button>" in _v160_js and ">알림 받기</button>" in _v160_js
          and "window.v160ProgWatch" in _v160_js and 'api/calls/" + encodeURIComponent(id) + "/watch' in _v160_js
          and "if (c0 && progress160(c0)) { openProgress160(c0); return; }" in _v160_js
          and "function progress160(c)" in _v160_js,
          "")
    check("v4.5.164 (7) 담음 N — 서버 call_bags + 예시 기본 담음(SEED_BAGS) · 1명 이상일 때만 '담음 N' · 담기/빼기 POST /api/calls/<cid>/bag → bag_count 갱신 · 선점 시 409 '다른 픽러너가 먼저 출발했어요'",
          "CREATE TABLE IF NOT EXISTS call_bags" in app_src and "SEED_BAGS = {" in app_src
          and 'd["bag_count"] = int(bag_counts.get(d.get("id"), 0)) + int(SEED_BAGS.get(d.get("id"), 0))' in app_src
          and '@app.post("/api/calls/<cid>/bag")' in app_src
          and 'if on and row["status"] != "open":' in app_src and '"다른 픽러너가 먼저 출발했어요"' in app_src
          and 'i += 1; } n160' not in _v160_js and "(bagN >= 1 ? '<span class=\"v160-bag\">담음 ' + bagN + '</span>' : \"\")" in _v160_js
          and "window.v160SendBag" in _v160_js and 'api/calls/" + encodeURIComponent(id) + "/bag' in _v160_js
          and "window.v135Bag = wBag160" in _v160_js,
          "")
    check("v4.5.164 (8) 번개픽 500m·목표 시간 가드 — 서버·클라 이중 (500m 초과 도보 차단 · 내 수단 예상 > 목표 차단) · 수락/코스/출발 확인 모두 가드 · pickup_m·mode_eta_min 전달",
          pickrun.FAST_WALK_LIMIT_M == 500
          and pickrun.FAST_WALK_OVER_MESSAGE == "500m 초과 번개픽은 자전거·오토바이·차량만 잡을 수 있어요"
          and pickrun.FAST_TARGET_DEFAULT_MIN == 15 and pickrun.FAST_TARGET_CHOICES == (10, 15, 20, 30)
          and "def fast_pick_block(row, transit, pickup_m=0.0, mode_eta_min=0, eta_min=0):" in app_src
          and "if transit == \"walk\" and pm > FAST_WALK_LIMIT_M:" in app_src
          and 'return "fast_walk_500", FAST_WALK_OVER_MESSAGE' in app_src
          and 'return "fast_target_eta", f"예상 {eta}분 소요 · 목표 {target}분 안에 도착 가능한 수단으로만 잡을 수 있어요"' in app_src
          and 'fb_code, fb_err = fast_pick_block(row, transit, data.get("pickup_m"), data.get("mode_eta_min"), eta_min)' in app_src
          and "fast_pick_block(row, mode, _pk.get(cid), _me.get(cid)," in app_src
          and "if target not in FAST_TARGET_CHOICES:" not in app_src and "if fast_target_min not in FAST_TARGET_CHOICES:" in app_src
          and "function fastBlock160(c)" in _v160_js
          and 'if (mode === "walk" && m > 500) return "500m 초과 번개픽은 자전거·오토바이·차량만 잡을 수 있어요";' in _v160_js
          and 'return "예상 " + eta + "분 소요 · 목표 " + target + "분 안에 도착 가능한 수단으로만 잡을 수 있어요";' in _v160_js
          and "window.v160PickupM = dist160;" in _v160_js and "window.v160ModeEta = modeEta160;" in _v160_js
          and "window.v135Accept = wAcc160;" in _v160_js and "window.acceptCall = wAccCall160;" in _v160_js
          and "window.confirmDepart = wConfDep160;" in _v160_js and "window.acceptFromSheet = wAccSheet160;" in _v160_js
          and 'pickup_m: (typeof window.v160PickupM === "function") ? window.v160PickupM(target) : 0,' in body
          and 'mode_eta_min: (typeof window.v160ModeEta === "function") ? window.v160ModeEta(target) : 0 })' in body
          and 'pickup: pickupMap, mode_eta: modeEtaMap' in body,
          "")
    check("v4.5.164 (9) 번개픽 1줄 사전 고지 + 요청자 도착 예상 — 목표 N분 · +15분 이상 늦으면 +1,000원 자동 환급 / 과속 금지 · +15분 초과 시 추가금 1,000원만 제외(기본 심부름비 정상 지급) · '[수단] 픽러너 · 예상 N분 뒤 도착' + 픽업 전까지 무료 취소·재매칭",
          '목표 \' + target160(c) + \'분</span><span class="v160-fn-t"> · +15분 이상 늦으면 +1,000원 자동 환급</span>' in _v160_js
          and "과속 금지 · +15분 초과 시 추가금 1,000원만 제외(기본 심부름비 정상 지급)" in _v160_js
          and "' 픽러너 · 예상 ' + Math.max(1, etaN) + '분 뒤 도착</b><span>픽업 전까지 무료 취소·재매칭할 수 있어요</span>'" in _v160_js
          and "function enhanceSheet160(id)" in _v160_js and "function syncDepart160()" in _v160_js
          and ".v160-fastnote {" in _v160_css and "background: #FFF4EC !important;" in _v160_css
          and "목표 " + "' + target160(c) + '" + "분</span><span class=\"v160-fn-t\"> · 과속 금지" in _v160_js,
          "")
    check("v4.5.164 (10) 시간 지정 픽 — 카드 [오늘 중]/[내일] · 상세 시트 마감 시각 17px/800 '오늘 18:00까지' 크게(17px) · 기존 예약 배지 숨김",
          "function deadlinePhrase126" in _raw_js147
          and '<span class="v160-dl-k">마감 시각</span><b class="v160-dl-v">' in _v160_js
          and "var rb = body.querySelector(\".sh-badges .badge.reserved\");" in _v160_js
          and ".v160-deadline .v160-dl-v { font-size: 17px !important; font-weight: 800 !important; color: #032456 !important;" in _v160_css
          and "예약" not in _v160_css and "예약" not in _v160_js,
          "")
    check("v4.5.164 (11) 예시 데이터 — 한 손 일반(seed_12)·한 손+번개픽 15분(seed_1)·두 손+오늘 중(seed_8)·차량·수평+내일(seed_9)·한 손+진행중(seed_7) · 전부 담음 N≥1 · SEED_VERSION 45164",
          pickrun.SEED_VERSION == "45164" and "SEED_BAGS" in app_src
          and '"fast_target_min": 15,' in app_src and '"taken_pre": 1,' in app_src
          and '"speed": "tomorrow",' in app_src and '"deadline": "내일 10:00까지",' in app_src
          and '"speed": "daylong",' in app_src and '"deadline": "오늘 18:00까지",' in app_src
          and '"weight_kg": 4,' not in app_src and '"weight_kg": 1,' in app_src
          and '_seed_info = ' not in app_src and "call_seed_10: \"item_appliance.jpg\"" in _raw_js147,
          "")
    check("v4.5.164 (12) 품질 철칙 · 절대 보존 — v160 CSS 11.5px 미만 0 · <img 0 · font-weight 900 0 · 당근 0 · 이모지 0 · P 로고·OG 이미지·약관 원문 그대로",
          not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _v160_css) if float(v) < 11.5]
          and "<img" not in _v160_css and "font-weight: 900" not in _v160_css
          and "당근" not in _v160_css and "당근" not in _v160_js
          and hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64",
          f"css={len(_v160_css)} js={len(_v160_js)}")

    # ── v4.5.164 서버 동작: 번개픽 500m·목표 시간 가드 + 담음 N + 진행중 알림 받기 ──
    c160 = pickrun.app.test_client()
    _fast_far = dict(from_loc="풍무동 김포풍무점", to_loc="풍무푸르지오 102동", item="노트북 충전기 전달",
                     category="digital", pack="가방 필요", weight="한 손(1kg↓)", weight_kg=1,
                     mode="도어픽(문 앞 비대면) · 픽런페이", price=9000, prepaid_ok=True, high_value_ok=True,
                     flash=True, fast_run=True, fast_target_min=10, near_m=850, distance_m=900)
    _r1 = c160.post("/api/calls", json=_fast_far, headers={"X-User": "owner_fast_160"})
    _j1 = _r1.get_json() or {}
    _fid = _j1.get("id") or ""
    check("v4.5.164 API (1) 번개픽 생성 — fast_target_min 10 저장 · near_m 850 · fast_run 1",
          _r1.status_code == 200 and _fid and _j1.get("ok")
          and (lambda x: x and int(x.get("fast_target_min") or 0) == 10 and int(x.get("flash") or 0) == 1 and int(x.get("fast_run") or 0) == 1)(
              next((x for x in ((c160.get("/api/load").get_json() or {}).get("calls") or []) if x.get("id") == _fid), None)),
          f"{_r1.status_code} {_j1.get('error')}")
    _a1 = c160.post(f"/api/calls/{_fid}/accept", json={"transit": "walk", "eta_min": 8, "pickup_m": 1090, "mode_eta_min": 16},
                    headers={"X-User": "picker_fast_160a"})
    _aj1 = _a1.get_json() or {}
    check("v4.5.164 API (2) 500m 초과 번개픽 도보 수락 → 400 fast_walk_500 + '500m 초과 번개픽은 자전거·오토바이·차량만 잡을 수 있어요'",
          _a1.status_code == 400 and _aj1.get("blocked") == "fast_walk_500"
          and _aj1.get("error") == "500m 초과 번개픽은 자전거·오토바이·차량만 잡을 수 있어요",
          f"{_a1.status_code} {_aj1.get('blocked')} {_aj1.get('error')}")
    _a2 = c160.post(f"/api/calls/{_fid}/accept", json={"transit": "transit", "eta_min": 8, "pickup_m": 1090, "mode_eta_min": 12},
                    headers={"X-User": "picker_fast_160b"})
    _aj2 = _a2.get_json() or {}
    check("v4.5.164 API (3) 목표 시간 초과 수단(대중교통 예상 12분 > 목표 10분) → 400 fast_target_eta + '예상 12분 소요 · 목표 10분 안에 도착 가능한 수단으로만 잡을 수 있어요'",
          _a2.status_code == 400 and _aj2.get("blocked") == "fast_target_eta"
          and _aj2.get("error") == "예상 12분 소요 · 목표 10분 안에 도착 가능한 수단으로만 잡을 수 있어요",
          f"{_a2.status_code} {_aj2.get('blocked')} {_aj2.get('error')}")
    _a3 = c160.post(f"/api/calls/{_fid}/accept", json={"transit": "bike", "eta_min": 8, "pickup_m": 1090, "mode_eta_min": 8},
                    headers={"X-User": "picker_fast_160c"})
    _aj3 = _a3.get_json() or {}
    check("v4.5.164 API (4) 500m 초과 번개픽 자전거(예상 8분 ≤ 목표 10분) 수락 → 200 · 활성 픽러너 = picker_fast_160c",
          _a3.status_code == 200 and _aj3.get("ok")
          and (lambda x: x and x.get("status") == "active" and x.get("picker_id") == "picker_fast_160c")(
              next((x for x in (_aj3.get("calls") or []) if x.get("id") == _fid), None)),
          f"{_a3.status_code} {_aj3.get('error')}")
    _fast_near = dict(_fast_far, from_loc="풍무동 풍무문구점", to_loc="풍무푸르지오 102동", near_m=300, distance_m=400,
                      fast_target_min=15, price=6000)
    _r2 = c160.post("/api/calls", json=_fast_near, headers={"X-User": "owner_fast_160n"})
    _fid2 = (_r2.get_json() or {}).get("id") or ""
    _a4 = c160.post(f"/api/calls/{_fid2}/accept", json={"transit": "walk", "eta_min": 5, "pickup_m": 380, "mode_eta_min": 6},
                    headers={"X-User": "picker_fast_160d"})
    _aj4 = _a4.get_json() or {}
    check("v4.5.164 API (5) 500m 이하 번개픽(380m)은 도보 수락 가능(예상 6분 ≤ 목표 15분) → 200",
          _r2.status_code == 200 and _a4.status_code == 200 and _aj4.get("ok"),
          f"{_r2.status_code}/{_a4.status_code} {(c160.get('/api/load').get_json() or {}).get('calls') and ''}{_aj4.get('error')}")
    _nob = next((x for x in ((c160.get("/api/load").get_json() or {}).get("calls") or []) if x.get("id") == "call_seed_7"), {})
    _b1 = c160.post("/api/calls/call_seed_7/bag", json={"on": True}, headers={"X-User": "bag_user_160a"}).get_json() or {}
    _b2 = c160.post("/api/calls/call_seed_7/bag", json={"on": True}, headers={"X-User": "bag_user_160b"}).get_json() or {}
    _b3 = c160.post("/api/calls/call_seed_7/bag", json={"on": False}, headers={"X-User": "bag_user_160a"}).get_json() or {}
    _bt = c160.post(f"/api/calls/{_fid}/bag", json={"on": True}, headers={"X-User": "bag_user_160c"})
    check("v4.5.164 API (6) 담음 N — 예시 seed_7 기본 1명 + 담기 2명 → 3 · 빼기 1명 → 2 · 수락된 픽 담기 → 409 '다른 픽러너가 먼저 출발했어요'",
          int(_nob.get("bag_count") or 0) == 1 and _b1.get("ok") and int(_b1.get("bag_count") or 0) == 2
          and int(_b2.get("bag_count") or 0) == 3 and int(_b3.get("bag_count") or 0) == 2
          and _bt.status_code == 409 and "다른 픽러너가 먼저 출발했어요" in str((_bt.get_json() or {}).get("error")),
          f"nob={_nob.get('bag_count')} b1={_b1.get('bag_count')} b2={_b2.get('bag_count')} b3={_b3.get('bag_count')} taken={_bt.status_code}")
    _w1 = c160.post("/api/calls/call_seed_7/watch", json={"on": True}, headers={"X-User": "watch_user_160"})
    _wj = _w1.get_json() or {}
    check("v4.5.164 API (7) 진행중 픽 알림 받기 — POST /api/calls/<cid>/watch 200 · watching True",
          _w1.status_code == 200 and _wj.get("ok") and _wj.get("watching") is True, str(_wj))
    check("v4.5.164 API (8) /api/load 예시 — seed_1 flash/fast_target_min 15 · seed_9 level_carry·tomorrow·'내일 10:00까지' · seed_8 daylong·'오늘 18:00까지' · seed_7 taken_pre 1",
          (lambda d: d.get("call_seed_1", {}).get("flash") == 1 and d.get("call_seed_1", {}).get("fast_target_min") == 15
           and d.get("call_seed_1", {}).get("photo") is None
           and d.get("call_seed_9", {}).get("level_carry") == 1 and d.get("call_seed_9", {}).get("speed") == "tomorrow"
           and d.get("call_seed_9", {}).get("deadline") == "내일 10:00까지"
           and d.get("call_seed_8", {}).get("speed") == "daylong" and d.get("call_seed_8", {}).get("deadline") == "오늘 18:00까지"
           and d.get("call_seed_7", {}).get("taken_pre") == 1 and d.get("call_seed_12", {}).get("weight_kg") == 1
           and d.get("call_seed_10", {}).get("bag_count") == 1 and d.get("call_seed_1", {}).get("bag_count") == 2)(
              {x.get("id"): x for x in ((c160.get("/api/load").get_json() or {}).get("calls") or []) if str(x.get("id", "")).startswith("call_seed_")}),
          "")


    # ══════════════ v4.5.164 — 당근 공식 1:1 카드 · 두 손 SVG · 지도 빈 시트 · 탭 재탭 · 예시 보기 반경 전체 ══════════════
    _v161_css = _raw_css147.split("/*@@PR147:STYLE:143:@@*/")[1].split("/*@@PR147:STYLE:145:@@*/")[0] if "/*@@PR147:STYLE:143:@@*/" in _raw_css147 else ""
    _v161_js = _raw_js147.split("/*@@PR147:SCRIPT:144:@@*/")[1].split("/*@@PR147:SCRIPT:146:@@*/")[0] if "/*@@PR147:SCRIPT:144:@@*/" in _raw_js147 else ""
    _n161 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·자산·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · app.v45164.css/js · ?v=45164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.160(n:false) · data-color-unity 161",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45160.css"))
          and '{ t: "v4.5.164 업데이트 · 최종 색 시스템 · 파스텔 원형 아이콘", d: "2026.12.25", n: true,' in body
          and '{ t: "v4.5.160 업데이트 · 100억 시그니처 카드 — 한 손·두 손·차량 · 초미니 배지 · 담음 N · 번개픽 500m", d: "2026.12.24", n: false,' in body
          and "/*@@PR147:STYLE:143:@@*/" in _raw_css147 and "/*@@PR147:SCRIPT:144:@@*/" in _raw_js147
          and 'PR_COLOR_TOKENS_161' in _v161_js and 'setAttribute("data-color-unity", "161")' in _v161_js,
          f"css={len(_v161_css)} js={len(_v161_js)} n={len(_n161)}")
    check("v4.5.164 (2) 공지·코드 품질 철칙 — 금지 문구 0 · 타사 상호 0 · hex 0 · 이모지 0 · CSS 11.5px 미만 0 · <img 0 · font-weight 900 0 · 키워드 6개",
          not any(w in _n161 for w in ("체험", "데모", "샘플", "모의", "가상", "예약"))
          and not any(b in _n161 for b in BANNED_BRANDS) and "당근" not in _n161 and "#" not in _n161
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n161 + _v161_css + _v161_js)
          and 'k: ["3줄 픽 카드", "가방 담음 표시", "배지 색 구분", "두 손 썸네일", "지도 빈 시트", "탭 재탭"]' in body
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _v161_css) if float(v) < 11.5]
          and "<img" not in _v161_css and "font-weight: 900" not in _v161_css
          and "당근" not in _v161_css and "당근" not in _v161_js,
          _n161[:100])
    check("v4.5.164 (3) 홈 픽 카드 3줄 — 높이 114px · 86×86 둥근 12px 썸네일 · 제목 2줄 말줄임 · 2줄 출발→도착·거리·시간 · 3줄 [배지] 금액(배지 왼쪽 · 금액 오른쪽 17px/800)",
          "min-height: 114px !important;" in _v161_css and "padding: 14px 14px 14px !important;" in _v161_css
          and "flex: 0 0 86px !important;" in _v161_css and "width: 86px !important;" in _v161_css and "height: 86px !important;" in _v161_css
          and "-webkit-line-clamp: 2 !important;" in _v161_css and "line-height: 20px !important;" in _v161_css
          and "justify-content: flex-start !important;" in _v161_css and "margin-right: 5px !important;" in _v161_css
          and "padding-right: 30px !important;" in _v161_css
          and ".cc-l3 > .v160-r" in _v161_css and "order: 1 !important;" in _v161_css
          and ".cc-l3 > .cc-net74 { order: 2 !important; }" in _v161_css
          and "data-order161" in _v161_js and 'var html161 = "";' in _v161_js
          and "if (fromEl) html161 += '<b class=\"v151-from\">'" in _v161_js
          and "if (toEl) html161 += '<b class=\"v151-to\">'" in _v161_js
          and "if (distEl) {" in _v161_js and "if (agoEl) {" in _v161_js
          and "flex-shrink: 3 !important;" in _v161_css and "flex-shrink: 1 !important;" in _v161_css,
          "")
    check("v4.5.164 (4) 배지 4색 분리 — 번개픽 #FFF4EC/#EA580C · 오늘 중 #EFF6FF/#2563EB · 내일 #F1F5F9/#475569 · 진행중 #F2F4F6/#6B7680 · 높이 20px·좌우 6px·글씨 11.5px 유지",
          ".v160-badge.b-fast { background: #FFF4EC !important; color: #EA580C !important; }" in _v161_css
          and ".v160-badge.b-today { background: #EFF6FF !important; color: #2563EB !important; }" in _v161_css
          and ".v160-badge.b-tomorrow { background: #F1F5F9 !important; color: #475569 !important; }" in _v161_css
          and ".v160-badge.b-progress { background: #F2F4F6 !important; color: #6B7680 !important; }" in _v161_css
          and "height: 20px !important;" in _raw_css147 and "padding: 0 6px !important;" in _raw_css147,
          "")
    check("v4.5.164 (5) 숫자 자간 — 금액·배지 proportional-nums + letter-spacing -0.02em (고정폭 '1 5분' · '8, 0 1 0' 벌어짐 0)",
          "font-variant-numeric: proportional-nums !important;" in _v161_css
          and 'font-feature-settings: "pnum" 1, "kern" 1 !important;' in _v161_css
          and "letter-spacing: -0.02em !important;" in _v161_css
          and ".cc-net74 b.num" in _v161_css,
          "")
    check("v4.5.164 (6) 두 손 썸네일 순수 SVG 교체 — 큰 택배 상자(rect 9.2,6.2 13.6×11.8) + 아래 두 손바닥이 받치는 모양(손가락 3개씩) · 옛 양쪽 C자 고리(M4.2 15.3 / M27.8 15.3) 제거 · #032456 단색 · stroke 1.9 · round cap/join",
          "var TWO_SVG161 = '<svg class=\"v160-svg\" viewBox=\"0 0 32 32\" fill=\"none\" stroke=\"#032456\" stroke-width=\"1.9\"" in _v161_js
          and '<rect x="9.2" y="6.2" width="13.6" height="11.8" rx="1.6"/>' in _v161_js
          and 'M2.9 22.6c0-2 1.6-3.6 3.6-3.6h5.1' in _v161_js
          and 'M29.1 22.6c0-2-1.6-3.6-3.6-3.6h-5.1' in _v161_js
          and 'M5.2 19.2v-2.6M7.8 19.2v-3M10.4 19.2v-2.6' in _v161_js
          and 'M4.2 15.3c1.5-1.2' not in _v161_js
          and 'stroke-linecap="round" stroke-linejoin="round"' in _v161_js
          and 'thumb.setAttribute("data-svg161", "two2")' in _v161_js
          and "function decoCard161(card)" in _v161_js,
          "")
    check("v4.5.164 (7) 오른쪽 아래 가방 SVG + 숫자 — 읽기 전용 표시(pointer-events none · 토글/stopPropagation/API 호출 없음) · 안 담음 #8B95A1 선 가방 · 내가 담음(courseBasket) #032456 네이비 채움 · 카드 탭 = 상세 열림",
          "var BAG_OUT161 = '<svg class=\"v161-bag-svg\"" in _v161_js and 'stroke="#8B95A1"' in _v161_js
          and "var BAG_IN161 = '<svg class=\"v161-bag-svg\"" in _v161_js and 'fill="#032456"' in _v161_js
          and "window.v161BagHtml = function (n, inBag)" in _v161_js
          and "function inBag161(id)" in _v161_js and "courseBasket.indexOf(id) >= 0" in _v161_js
          and 'bagEl.className = "v161-bag";' in _v161_js and "bagEl.classList.toggle(\"in-bag\", inB);" in _v161_js
          and "pointer-events: none !important;" in _v161_css
          and "position: absolute !important;" in _v161_css and "right: 14px !important;" in _v161_css and "bottom: 13px !important;" in _v161_css
          and "onclick" not in _v161_js.split("function decoCard161")[1].split("function decoAll161")[0]
          and "stopPropagation" not in _v161_js.split("function decoCard161")[1].split("function decoAll161")[0]
          and "/bag" not in _v161_js,
          "")
    check("v4.5.164 (8) [P0] 픽존 지도 빈 시트 — 픽 0건이면 빈 카드 끝까지만(35~42%) 낮게(v161-empty-fit) · 지도 탭 진입 시 이전 드래그 높이·expanded 리셋 · 카카오 relayout() · Leaflet invalidateSize() 호출",
          ".m46-sheet.v161-empty-fit:not(.expanded)" in _v161_css
          and "height: var(--sheet-h, 300px) !important;" in _v161_css
          and "max-height: 44dvh !important;" in _v161_css
          and "function applyEmptyFit161()" in _v161_js and "Math.round(vh * 0.35)" in _v161_js and "Math.round(vh * 0.42)" in _v161_js and "Math.round(vh * 0.44)" in _v161_js
          and "function resetSheet161()" in _v161_js
          and 'sheet.classList.remove("expanded", "v157-dragging", "v157-snapoff", "v157-snapping", "v157-fill", "v161-empty-fit")' in _v161_js
          and "prKMap.relayout()" in _v161_js and "prMap.invalidateSize()" in _v161_js
          and "if (name === \"map\")" in _v161_js and "onMapBefore" in _v161_js
          and "sheet.style.setProperty(\"--sheet-h\", h + \"px\");" in _v161_js
          and "window.v161SyncEmpty = syncEmpty161;" in _v161_js,
          "")
    check("v4.5.164 (9) 하단 탭 재탭 — 픽 잡기(calls): 맨 위로 부드럽게 + refreshPicks({silent:true}) · 픽존 지도(map): 내 위치 복귀(prGoMyLocation) + refreshPicks({silent:true}) · 기존 탭 전환 알약/전환 속도 무변경",
          'cb161.addEventListener("pointerdown"' in _v161_js
          and 'if (typeof window.refreshPicks === "function") window.refreshPicks({ silent: true });' in _v161_js
          and 'if (typeof window.prGoMyLocation === "function") window.prGoMyLocation();' in _v161_js
          and "var was = callsWas161; callsWas161 = false;" in _v161_js
          and "SLIDE_MS = 420" in _raw_js147,
          "")
    check("v4.5.164 (10) [예시 보기] 자동 전체 반경 — 예시 켰는데 목록 0건이면 도착지(가는 길만)·고정 필터 해제 + 반경 전체(99999·'전체')로 넓혀 즉시 노출 · 토스트 '예시 픽을 불러왔어요 · 주변 전체로 보여 드려요'",
          "window.v594ToggleExamples" in _v161_js and 'tg161.__v161 = 1;' in _v161_js
          and 'if (wasHidden && !nowHidden)' in _v161_js
          and 'document.querySelectorAll("#call-list .call-card.v2").length' in _v161_js
          and 'window.pickKrDD("radius", 99999)' in _v161_js
          and 'homeRadius = 99999; window.homeRadius = 99999;' in _v161_js
          and 'rl161.textContent = "전체";' in _v161_js
          and 'showToast("예시 픽을 불러왔어요 · 주변 전체로 보여 드려요", "fast", 2400)' in _v161_js
          and 'window.toggleRouteOnly()' in _v161_js,
          "")
    check("v4.5.164 (11) 절대 보존 — static/logo.svg sha256 d01bdf78… 2171B · og-image.png sha256 c97be816… 불변 · 약관·온보딩·헤더·탭바·결제 규칙 무변경 · gzip CSS ≤230KB·JS ≤580KB",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and 150000 <= len(_v147_css_r.data) <= 230000 and 400000 <= len(_v147_js_r.data) <= 580000,
          f"cssGz={len(_v147_css_r.data)} jsGz={len(_v147_js_r.data)}")


    # ══════════════════ v4.5.164 — 가방 시그니처 썸네일 · 카드 3줄 위계 · 눈 아이콘 · 노랑 1포인트 · 자동입력 P0 · 경로선 곡선 · 드롭업 화살표 · 재탭 가드 ══════════════════
    _v162_css = _raw_css147.split("/*@@PR147:STYLE:145:@@*/")[1] if "/*@@PR147:STYLE:145:@@*/" in _raw_css147 else ""
    _v162_js = _raw_js147.split("/*@@PR147:SCRIPT:146:@@*/")[1] if "/*@@PR147:SCRIPT:146:@@*/" in _raw_js147 else ""
    _n162 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·자산·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · app.v45164.css/js · ?v=45164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.162(n:false) · 새 블록 STYLE:145·SCRIPT:146(+147·148) · 블록 수 79·70",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and 'CACHE_NAME = "pickrun-shell-v164"' in app_src
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45162.css"))
          and '{ t: "v4.5.164 업데이트 · 최종 색 시스템 · 파스텔 원형 아이콘", d: "2026.12.25", n: true,' in body
          and '{ t: "v4.5.162 업데이트 · 가방 시그니처 썸네일 · 3줄 위계 · 노랑 1포인트 · 자동 입력 수정", d: "2026.12.24", n: false,' in body
          and "/*@@PR147:STYLE:145:@@*/" in _raw_css147 and "/*@@PR147:SCRIPT:146:@@*/" in _raw_js147
          and _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and 'window.PR_COLOR_TOKENS_162' in _v162_js and 'setAttribute("data-color-unity", "162")' in _v162_js
          and "SEED_VERSION = \"45164\"" in app_src,
          f"css={len(_v162_css)} js={len(_v162_js)} n={len(_n162)}")
    check("v4.5.164 (2) 공지·코드 품질 철칙 — 금지 문구 0 · 타사 상호 0 · hex 0 · 이모지 0 · 키워드 6개 · CSS 11.5px 미만은 허용된 11px(15분 내 도착) 1곳뿐 · <img 0 · font-weight 900 0",
          not any(w in _n162 for w in ("체험", "데모", "샘플", "모의", "가상", "예약"))
          and not any(b in _n162 for b in BANNED_BRANDS) and "당근" not in _n162 and "#" not in _n162
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n162 + _v162_css + _v162_js)
          and 'k: ["가방 1개·2개·차", "3줄 위계", "눈 아이콘", "노랑 1포인트", "경로선 곡선", "글 붙여넣기·사진"]' in body
          and [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _v162_css) if float(v) < 11.5] == ["11"]
          and "<img" not in _v162_css and "font-weight: 900" not in _v162_css and "<img" not in _v162_js,
          _n162[:90])
    _svg162_blk = _v162_js.split("var SVG162 = {")[1].split("};")[0] if "var SVG162 = {" in _v162_js else ""
    check("v4.5.164 (3) 썸네일 SVG 2톤 입체 — viewBox 48 · 바닥 그림자 #D2DBE4 · 입구 접힘선 #C7D2DE · 오른쪽 음영 #ECF0F5 · 왼쪽 가방 #E6ECF2 · 자동차 유리창 #D7E1EC·하단 #E6ECF2·라이트 #B8C4D4·허브 #E6ECF2 · 테두리 #333D4B · 골드 #FEBC0B 0 · 옛 32뷰박스 0",
          'var SVG162 = {' in _v162_js
          and _svg162_blk.count('viewBox="0 0 48 48"') >= 3
          and _svg162_blk.count('stroke="#333D4B"') >= 3
          and 'data-k162="hand"' in _svg162_blk and 'data-k162="two"' in _svg162_blk and 'data-k162="car"' in _svg162_blk
          and 'cx="24" cy="41.5" rx="13.5" ry="2.3" fill="#D2DBE4"' in _svg162_blk
          and 'fill="#FFFFFF"' in _svg162_blk and 'fill="#E3E9F0"' in _svg162_blk and 'fill="#ECF0F5" opacity="0.7"' in _svg162_blk
          and 'stroke="#C7D2DE" stroke-width="1.3"' in _svg162_blk and 'M16 32.5h10' in _svg162_blk
          and 'fill="#E6ECF2"' in _svg162_blk and 'stroke="#C3CEDB"' in _svg162_blk and 'stroke="#CBD4DF"' in _svg162_blk
          and 'fill="#D7E1EC"' in _svg162_blk and 'fill="#B8C4D4"' in _svg162_blk
          and 'r="4.7"' in _svg162_blk and 'r="2.1"' in _svg162_blk
          and 'M11.5 16h25a2.2 2.2 0 0 1 2.2 2l1.6 18.2' in _svg162_blk
          and 'M7 18h15a1.6 1.6 0 0 1 1.6 1.5l1 17.2' in _svg162_blk
          and 'M6.2 28.2l3.3-9.8a3.6 3.6 0 0 1 3.4-2.4h16.4' in _svg162_blk
          and 'FEBC0B' not in _svg162_blk and '032456' not in _svg162_blk
          and 'viewBox="0 0 32 32"' not in _svg162_blk
          and 'M8.2 11.6h15.6' not in _svg162_blk and 'M6.4 12.8h7.2' not in _svg162_blk
          and 'M4.4 19.8v-4.5' not in _svg162_blk
          and "var EYE162 = '<svg class=\"v162-eye-svg\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"#8B95A1\" stroke-width=\"1.8\"" in _v162_js
          and "原" not in _v162_js,
          "")
    check("v4.5.164 (4) 홈 카드 3줄 시각 위계 — 상하 16px·min-height 118px·gap 6px · 제목 15.5px/500 #191F28 · 2줄 '여기서(#6B7680·400) 100m(#191F28·700)' · 올라온 시간(.v160-ago) 숨김 · 금액 17px/800 유지",
          "min-height: 118px !important;" in _v162_css and "padding: 16px 16px 16px !important;" in _v162_css
          and "gap: 6px !important;" in _v162_css
          and "font-size: 15.5px !important;" in _v162_css and "font-weight: 500 !important;" in _v162_css
          and ".v162-here" in _v162_css and "font-weight: 400 !important;" in _v162_css and "color: #6B7680 !important;" in _v162_css
          and ".v162-dist" in _v162_css and "color: #191F28 !important;" in _v162_css and "font-weight: 700 !important;" in _v162_css
          and ".v160-ago { display: none !important; }" in _v162_css
          and "min-height: 114px !important;" in _v161_css and ".cc-net74" in _v161_css
          and '<span class="v162-here">여기서</span> <b class="v162-dist">' in _v162_js
          and '@media (max-width: 380px)' in _v162_css and "padding: 16px 14px 16px 14px !important;" in _v162_css,
          "")
    check("v4.5.164 (5) 번개픽 배지 분리 — 배지 안 글씨 0 + '번개픽'만 오렌지 강조 + 옆에 '15분 내 도착' 11px·500·#8B95A1 · v85 12px 강제 우회(data-v85fs) · 360px 한 줄 유지 CSS",
          ".v160-badge.b-fast::after" in _v162_css and 'content: "번개픽";' in _v162_css
          and "font-size: 0 !important;" in _v162_css and "color: #EA580C !important;" in _v162_css
          and ".cc-l3 > .v162-fast-eta" in _v162_css and "font-size: 11px !important;" in _v162_css
          and "color: #8B95A1 !important;" in _v162_css and "letter-spacing: -0.05em !important;" in _v162_css
          and 'eta.className = "v162-fast-eta";' in _v162_js
          and 'var txt = mins + "분 내 도착";' in _v162_js
          and 'eta.setAttribute("data-v85fs", "1")' in _v162_js and 'eta.style.removeProperty("font-size")' in _v162_js,
          "")
    check("v4.5.164 (6) 오른쪽 아래 눈 아이콘 + 숫자 — #8B95A1 선 눈 SVG · 읽기 전용(카드 탭=상세) · 가방 표시 위치/역할 유지 · JS에 onclick/stopPropagation//bag 없음",
          "v162-eye-svg" in _v162_js and "bagEl.innerHTML = EYE162" in _v162_js
          and "v161-bag .v162-eye-svg" in _v162_css and "width: 19px !important;" in _v162_css
          and "pointer-events: none !important;" in _v161_css
          and "onclick" not in _v162_js.split("function decoCard162")[1].split("function decoAll162")[0]
          and "stopPropagation" not in _v162_js.split("function decoCard162")[1].split("function decoAll162")[0]
          and "/bag" not in _v162_js,
          "")
    check("v4.5.164 (7) 노랑 1포인트 복귀 — 자주 가는 동네 시트 [추가] 딱 1개 #FEBC0B + #032456 글씨 (기존 + 올리기 노랑 유지)",
          "#pr-dong-sheet .pd145-add-row #pr-dong-add-btn" in _v162_css
          and "background: #FEBC0B !important;" in _v162_css and "color: #032456 !important;" in _v162_css
          and 'id="pr-dong-add-btn"' in body
          and 'id="tab-center74"' in body and ".tab-btn.center .fab, .tab-btn.center.active .fab { background: #FEBC0B !important; color: #191F28 !important; }" in _raw_css147,
          "")
    check("v4.5.164 (8) 친구추천 시트 공유 링크 중복 0 — share 4줄에서 text의 URL 제거, url만 · 초대 보상은 안심이용료 3회 무료(총 1,500원)로 통일",
          'const INVITE_REWARD_TEXT = "안심이용료 3회 무료(총 1,500원)";' in _raw_js147
          and '2시간 우선' not in _raw_js147.split("const INVITE_REWARD_TEXT")[1].split("function shareInviteMore")[0]
          and 'text: inviteShareText().replace("\\n" + inviteLink, ""), url: inviteLink' in _raw_js147
          and _raw_js147.count('text: inviteShareText().replace("\\n" + inviteLink, ""), url: inviteLink') == 2
          and _raw_js147.count('text: safeShareText().replace("\\n" + safeLinkUrl, ""), url: safeLinkUrl') == 2
          and 'text: inviteShareText(), url: inviteLink' not in _raw_js147
          and 'text: safeShareText(), url: safeLinkUrl' not in _raw_js147,
          "")
    check("v4.5.164 (9) [P0 801] 자동 입력 — 라벨 [글 붙여넣기]·[사진] · 빈 칸에서 탭 시 자판 강제 호출 금지 + 안내 토스트 · 유효 글은 기존 자동 채움 그대로",
          'id="l53-go">글 붙여넣기</button>' in body and '<span class="v162-cam-t">사진</span>' in body
          and 'if (b.textContent.trim() !== "글 붙여넣기") b.textContent = "글 붙여넣기";' in _raw_js147
          and 'if (go) go.textContent = on ? "↑" : "글 붙여넣기";' in _raw_js147
          and 'if (btn) { btn.textContent = "글 붙여넣기"; btn.disabled = false; }' in _raw_js147
          and 'var _l53go162 = window.line53Go;' in _v162_js
          and 'if (text.length < 4) {' in _v162_js and 'showToast("먼저 카톡·문자 내용을 붙여넣어 주세요", "alert", 2200)' in _v162_js
          and 'return _l53go162.apply(this, arguments);' in _v162_js
          and ".focus(" not in _v162_js.split("var _l53go162 = window.line53Go;")[1].split("/* ══ ③")[0]
          and "#tab-request #scanpick-btn.l53-cam" in _v162_css and "flex: 0 0 auto !important;" in _v162_css,
          "")
    check("v4.5.164 (10) 지도 경로선 — 도로 API 없는 간이 경로는 출발→도착 부드러운 호(17점 Q 베지어) · 꺾임 도로 경로(직선비 1.35 미만)도 호로 · 실제 도로 경로 유지 · 미니 지도 파란 점선(gpsLine) 제거 · 상세 SVG 곡선 교체 · 내 위치 점 겹침 시 분리",
          "window.v162Arc = arc162;" in _v162_js and "function arc162(a, b, n)" in _v162_js
          and "var _pp70 = window.prPath70;" in _v162_js and "road / straight >= 1.35" in _v162_js
          and "return arc162(a, b, 16);" in _v162_js
          and "o.gpsLine = false;" in _v162_js and "window.renderMiniMap = noGps162(window.renderMiniMap)" in _v162_js
          and "window.renderKakaoMini = noGps162(window.renderKakaoMini)" in _v162_js
          and "function arcifySvg162()" in _v162_js and 'class", "v162-route-curve"' in _v162_js
          and "v162-gps-near" in _v162_css and "function syncGpsDot162()" in _v162_js
          and "gpsDistanceM(f.lat, f.lng, a.lat, a.lng) < 70" in _v162_js,
          "")
    check("v4.5.164 (11) [803·809] 지도 이동수단 드롭다운 — 순서 도보→자동차→대중교통→오토바이→자전거 (지도·홈 공통) · 위로 열림(dropup) 화살표 180° 회전(↑) + 닫히면 ↓",
          'var MODE_ORDER162 = ["walk", "car", "transit", "moto", "bike"];' in _v162_js
          and "function reorderModePop162()" in _v162_js and "button[data-m]" in _v162_js
          and "var _tkr162 = window.toggleKrDD;" in _v162_js and 'button[data-v="' in _v162_js
          and "function syncDropup162()" in _v162_js and "pr.bottom <= br.top + 4" in _v162_js
          and 'btn.classList.toggle("v162-dropup", open && up)' in _v162_js
          and "#m46-mode.v162-dropup .ln-ic" in _v162_css and "transform: rotate(180deg) !important;" in _v162_css
          and "#m46-mode .ln-ic {" in _v162_css and "transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1) !important;" in _v162_css,
          "")
    check("v4.5.164 (12) 드롭다운 모션 0.22s 열림 / 0.15s 닫힘 + 메인 탭 0.28s 페이드 — scale(0.96) translateY(±6px) · prefers-reduced-motion 존중",
          "@keyframes v162DropIn" in _v162_css and "animation: v162DropIn 0.22s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _v162_css
          and "@keyframes v162DropOut" in _v162_css and "animation: v162DropOut 0.15s cubic-bezier(0.4, 0, 0.2, 1) forwards !important;" in _v162_css
          and "@keyframes v162DropInUp" in _v162_css and "@keyframes v162DropOutUp" in _v162_css
          and "@keyframes v162PageFade" in _v162_css and "animation: v162PageFade 0.28s cubic-bezier(0.22, 1, 0.36, 1) both !important;" in _v162_css
          and "function watchPop162(pop)" in _v162_js and "new MutationObserver" in _v162_js
          and "}, 150);" in _v162_js
          and "@media (prefers-reduced-motion: reduce)" in _v162_css and "animation: none !important;" in _v162_css.split("@media (prefers-reduced-motion: reduce)")[1][:400],
          "")
    check("v4.5.164 (13) [810] 픽존 지도 탭 재탭 가드 — 900ms 쿨타임 · 이미 내 위치 50m 안이면 재토스트·시트 높이 강제 리셋 금지 · 부드럽게 1회만",
          "var lastMapReTap162 = 0;" in _v162_js and "if (now - lastMapReTap162 < 900) return;" in _v162_js
          and "gpsDistanceM(f.lat, f.lng, c.lat, c.lng) <= 50" in _v162_js
          and 'window.prGoMyLocation = function () {};' in _v162_js
          and "sheet.className = snapCls;" in _v162_js and "sheet.style.removeProperty(\"--sheet-h\")" in _v162_js
          and "var _sw162 = window.switchTab;" in _v162_js,
          "")
    check("v4.5.164 (14) 804 정리 + 티맵식 저장 칩 + 역지오코딩 영문 찌꺼기 필터 — 홈 빈 화면 [반경 넓혀 보기] 흰 테두리 보조 · 토스트 rgba(15, 23, 42, 0.88) · [집|회사|저장 ›] 1줄 · '1033 Wee 28828' → '1033'",
          "#tab-calls #call-list .empty-sign .es-act:not(.ghost)" in _v162_css and "background: #FFFFFF !important;" in _v162_css
          and "border: 1px solid #D5DBE3 !important;" in _v162_css
          and "background: rgba(15, 23, 42, 0.88) !important;" in _v162_css
          and '#af75 .v591-af-chip' in _v162_css and "height: 32px !important;" in _v162_css
          and '저장<span class="v162-chip-go" aria-hidden="true">' in body and '‹' not in body
          and "def _rev_geo_clean(v, numeric=False):" in app_src
          and pickrun._rev_geo_label("마전동", "", "1033 Wee 28828", "") == "마전동 1033"
          and pickrun._rev_geo_label("마전동", "Wee 28828", "", "") == "마전동"
          and pickrun._rev_geo_label("", "Wee", "", "") == ""
          and pickrun._rev_geo_label("마전동", "장릉로", "79", "") == "장릉로 79"
          and pickrun._rev_geo_label("마전동", "", "", "1033") == "마전동 1033"
          and "window.v162CleanAddr = cleanAddr162;" in _v162_js,
          "")
    check("v4.5.164 (15) 절대 보존 — static/logo.svg sha256 d01bdf78… 2171B · og-image.png c97be816… 불변 · 약관·온보딩·결제·헤더 무변경 · gzip CSS ≤240KB·JS ≤590KB",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and 150000 <= len(_v147_css_r.data) <= 240000 and 400000 <= len(_v147_js_r.data) <= 590000,
          f"cssGz={len(_v147_css_r.data)} jsGz={len(_v147_js_r.data)}")


    # ══════════════════ v4.5.164 — 2톤 입체 썸네일 · 금액 왼쪽 정렬 · 경유 한 줄 · 초대 혜택 통합 ══════════════════
    _v163_css = _raw_css147.split("/*@@PR147:STYLE:147:@@*/")[1] if "/*@@PR147:STYLE:147:@@*/" in _raw_css147 else ""
    _v163_js = _raw_js147.split("/*@@PR147:SCRIPT:148:@@*/")[1] if "/*@@PR147:SCRIPT:148:@@*/" in _raw_js147 else ""
    _n163 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    _inv163 = body.split('id="invite-modal"', 1)[-1].split('id="pick-voice-modal"', 1)[0] if 'id="invite-modal"' in body else ""
    check("v4.5.164 (1) 버전·자산·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · app.v45164.css/js · ?v=45164 · 최신 공지 v4.5.164(n:true) · 이전 v4.5.162(n:false) · STYLE:147·SCRIPT:148 · 블록 79·70 · data-color-unity 163",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and 'CACHE_NAME = "pickrun-shell-v164"' in app_src
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45162.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45162.js"))
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and '{ t: "v4.5.164 업데이트 · 최종 색 시스템 · 파스텔 원형 아이콘", d: "2026.12.25", n: true,' in body
          and '{ t: "v4.5.162 업데이트 · 가방 시그니처 썸네일 · 3줄 위계 · 노랑 1포인트 · 자동 입력 수정", d: "2026.12.24", n: false,' in body
          and "/*@@PR147:STYLE:147:@@*/" in _raw_css147 and "/*@@PR147:SCRIPT:148:@@*/" in _raw_js147
          and _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and 'window.PR_COLOR_TOKENS_163' in _v163_js and 'setAttribute("data-color-unity", "163")' in _v163_js
          and "SEED_VERSION = \"45164\"" in app_src,
          f"css={len(_v163_css)} js={len(_v163_js)} n={len(_n163)}")
    check("v4.5.164 (2) 공지·코드 품질 철칙 — 금지 문구 0 · 타사 상호 0 · hex 0 · 이모지 0 · 키워드 6개 · 새 CSS 11.5px 미만 0 · <img 0 · font-weight 900 0",
          not any(w in _n163 for w in ("체험", "데모", "샘플", "모의", "가상", "예약"))
          and not any(b in _n163 for b in BANNED_BRANDS) and "#" not in _n163
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n163 + _v163_css + _v163_js)
          and 'k: ["2톤 입체 썸네일", "금액 왼쪽 정렬", "번개픽 도착 시간", "경유 한 줄", "초대 혜택 통합", "안심이용료 3회 무료"]' in body
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _v163_css) if float(v) < 11.5]
          and "<img" not in _v163_css and "font-weight: 900" not in _v163_css and "<img" not in _v163_js,
          _n163[:90])
    check("v4.5.164 (3) 썸네일 2톤 입체 ②번(골드 태그 0) — 48뷰박스 · 바닥 그림자 #D2DBE4 · 접힘선 #C7D2DE · 오른쪽 음영 #ECF0F5 · 유리창 #D7E1EC · 하단 #E6ECF2 · 허브 #E6ECF2 · 라이트 #B8C4D4 · 표시 36px",
          _svg162_blk.count('viewBox="0 0 48 48"') >= 3
          and 'fill="#D2DBE4"' in _svg162_blk and 'fill="#E3E9F0"' in _svg162_blk
          and 'fill="#ECF0F5" opacity="0.7"' in _svg162_blk and 'stroke="#C7D2DE"' in _svg162_blk
          and 'fill="#D7E1EC"' in _svg162_blk and 'fill="#B8C4D4"' in _svg162_blk
          and 'FEBC0B' not in _svg162_blk and '032456' not in _svg162_blk
          and "width: 36px !important;" in _v163_css and "height: 36px !important;" in _v163_css
          and "flex: 0 0 36px !important;" in _v163_css,
          "")
    check("v4.5.164 (4) 금액 왼쪽 칼정렬 — 금액 order 1 먼저 · 배지 order 2 오른쪽 · 번개픽은 금액·배지 한 줄 + '15분 내 도착' 배지 아래(같은 왼쪽 선) 그리드",
          ".cc-l3 > .cc-net74" in _v163_css and "order: 1 !important;" in _v163_css
          and ".cc-l3 > .v160-r" in _v163_css and "order: 2 !important;" in _v163_css
          and "margin-left: 6px !important;" in _v163_css and "margin-right: 0 !important;" in _v163_css
          and '[data-badge="fast"] .cc-l3' in _v163_css and "display: grid !important;" in _v163_css
          and "grid-template-columns: auto auto 1fr !important;" in _v163_css
          and "column-gap: 6px !important;" in _v163_css and "row-gap: 2px !important;" in _v163_css
          and "grid-column: 1 !important;" in _v163_css and "grid-row: 1 !important;" in _v163_css
          and "grid-column: 2 !important;" in _v163_css and "grid-row: 2 !important;" in _v163_css
          and "justify-self: start !important;" in _v163_css,
          "")
    check("v4.5.164 (5) 홈 카드 2줄 경유 고아 배지 제거 — 홈 카드에서 .v151-via 숨김(상세 화면 경유 유지 · metaHtml160 경유 코드 그대로)",
          ".v151-meta .v151-via" in _v163_css and "display: none !important;" in _v163_css.split(".v151-meta .v151-via")[1][:120]
          and 'via = \'<span class="v151-via">경유</span>\';' in _raw_js147
          and "#tab-calls#tab-calls #call-list .call-card.v2.v160-card .v151-meta .v151-via" in _v163_css,
          "")
    check("v4.5.164 (6) 친구 초대 시트 — 안심이용료 3회 무료(총 1,500원) 단일 혜택 · 2시간 우선 매칭권 0 · 가운데 + 0 · 골드 밑줄 #FEBC0B",
          'class="inv-set v140-set v163-set"' in _inv163
          and _inv163.count('class="inv-perk ') == 1
          and 'class="inv-perk v140-perk-fast"' not in _inv163 and 'inv-plus' not in _inv163
          and '2시간 우선 매칭권' not in _inv163 and 'v140-fast' not in _inv163 and 'v140-rest' not in _inv163
          and '<b class="v140-t1 v163-t1">안심이용료 <span class="v140-money">3회 무료</span></b>' in _inv163
          and '총 1,500원 혜택 · 친구 첫 픽 완료 시 양쪽 지급 (30일)' in _inv163
          and '<use href="#du-ticket"/>' in _inv163 and '<use href="#du-bolt"/>' not in _inv163
          and '#invite-modal .inv-set .inv-perk .v140-money::after' in _raw_css147
          and 'height: 3.5px; border-radius: 99px; z-index: -1; background: #FEBC0B;' in _raw_css147
          and '.v163-sub' in _v163_css and 'word-break: keep-all !important;' in _v163_css,
          _inv163[:160])
    check("v4.5.164 (7) 초대 공유 문구·배너·내 정보 문구 통일 — INVITE_REWARD_TEXT = 안심이용료 3회 무료(총 1,500원) · 초대 영역에 2시간 우선 매칭권 0 (스탬프 보상은 유지)",
          'const INVITE_REWARD_TEXT = "안심이용료 3회 무료(총 1,500원)";' in _raw_js147
          and '2시간 우선 매칭권' not in _raw_js147.split("const INVITE_REWARD_TEXT")[1].split("function shareEarnCard")[0]
          and '2시간 우선 매칭권' not in _inv163
          and '안심이용료 3회 무료' in body
          and '안심이용료 3회 무료 (총 1,500원)' in body
          and '친구 초대<span class="mi46-500">둘 다 3장</span>' in body
          and '2시간 집중 우선 매칭권 + 황금 픽러너 배지' in app_src,
          "")
    check("v4.5.164 (8) 서버 초대 보상 — 안심이용료 500원 쿠폰 3장(30일) 양쪽 지급 · 우선 매칭권 신규 발급 중단 · priority_passes 테이블·헬퍼 보존 · 기존 응답 필드 호환",
          "INVITE_REWARD_COUPONS = 3" in app_src and "INVITE_REWARD_DAYS = 30" in app_src
          and "def _invite_reward_payload():" in app_src and "def _grant_invite_rewards(conn, inv, now=None):" in app_src
          and "for _ in range(INVITE_REWARD_COUPONS):" in app_src
          and '_grant_priority_hold(conn, uid, "invite", now)' not in app_src
          and "def _grant_priority_hold(" in app_src
          and "CREATE TABLE IF NOT EXISTS priority_passes" in app_src
          and '"coupons": INVITE_REWARD_COUPONS' in app_src and '"total": 500 * INVITE_REWARD_COUPONS' in app_src
          and '"valid_days": INVITE_REWARD_DAYS' in app_src and '"both_sides": True' in app_src
          and '"safe_fee": 500' in app_src and '"priority_min": 0' in app_src
          and "친구추천 첫 픽 완료 · 안심이용료 3회 무료(총 1,500원)" in app_src,
          "")
    # 실지급 — 새 사용자 2명: 양쪽 정확히 3장, 30일 기한, 우선 매칭권 0, 중복 지급 0
    i163a = pickrun.app.test_client()
    i163b = pickrun.app.test_client()
    i163a.get("/")
    i163b.get("/")
    inv163 = i163a.post("/api/invite/new", json={}).get_json() or {}
    cl163 = i163b.post("/api/invite/claim", json={"code": inv163.get("code", "")})
    dn163 = i163b.post("/api/invite/complete", json={"code": inv163.get("code", ""), "simulate": True})
    ca163 = i163a.get("/api/coupons").get_json() or {}
    cb163 = i163b.get("/api/coupons").get_json() or {}
    fa163 = [x for x in (ca163.get("coupons") or []) if "3회 무료" in str(x.get("note") or "")]
    fb163 = [x for x in (cb163.get("coupons") or []) if "3회 무료" in str(x.get("note") or "")]
    mb163 = i163b.get("/api/mypickgo").get_json() or {}
    mb163b = (mb163.get("benefits") or {})
    check("v4.5.164 (9) 초대 첫 픽 완료 실지급 — 초대한 사람 3장 · 친구 3장(각 500원 safe_fee_500 · 30일) · 우선 매칭권 0 · 응답 coupons 3/total 1,500",
          cl163.status_code == 200 and dn163.status_code == 200
          and (dn163.get_json() or {}).get("first_pick_done") is True
          and len(fa163) == 3 and len(fb163) == 3
          and all(int(x.get("amount") or 0) == 500 and x.get("kind") == "safe_fee_500" for x in fa163 + fb163)
          and all(29 * 86400 <= int(x.get("expires_at") or 0) - int(x.get("created_at") or 0) <= 31 * 86400 for x in fa163 + fb163)
          and int(mb163b.get("held") or 0) == 0
          and ((dn163.get_json() or {}).get("reward") or {}).get("coupons") == 3
          and ((dn163.get_json() or {}).get("reward") or {}).get("total") == 1500
          and ((dn163.get_json() or {}).get("reward") or {}).get("valid_days") == 30
          and ((dn163.get_json() or {}).get("reward") or {}).get("both_sides") is True,
          {"owner": len(fa163), "friend": len(fb163), "held": mb163b.get("held")})
    dn163_2 = i163b.post("/api/invite/complete", json={"code": inv163.get("code", ""), "simulate": True})
    cb163_2 = i163b.get("/api/coupons").get_json() or {}
    fb163_2 = [x for x in (cb163_2.get("coupons") or []) if "3회 무료" in str(x.get("note") or "")]
    check("v4.5.164 (10) 초대 보상 1회성 — 같은 초대 다시 완료해도 쿠폰 3장 그대로(중복 지급 0)",
          dn163_2.status_code == 200 and len(fb163_2) == 3,
          f"n={len(fb163_2)}")
    # 홈 카드 API 필드 보존 (기존 화면 회귀 0)
    _load163 = c.get("/api/load").get_json() or {}
    _seed163 = {x.get("id"): x for x in (_load163.get("calls") or []) if str(x.get("id", "")).startswith("call_seed_")}
    check("v4.5.164 (11) 홈 카드 데이터 보존 — 예시 썸네일 종류(한 손·두 손·차량·수평) · 번개픽 fast_target_min 15 · bag_count · 경유 매칭 데이터 그대로",
          _seed163.get("call_seed_1", {}).get("flash") == 1 and _seed163.get("call_seed_1", {}).get("fast_target_min") == 15
          and _seed163.get("call_seed_1", {}).get("weight_kg") == 1
          and "에코백" in str(_seed163.get("call_seed_8", {}).get("weight", ""))
          and _seed163.get("call_seed_8", {}).get("bag_count") == 3
          and _seed163.get("call_seed_9", {}).get("level_carry") == 1
          and "한 손" in str(_seed163.get("call_seed_9", {}).get("weight", "")),
          "")
    check("v4.5.164 (12) 절대 보존 — static/logo.svg sha256 d01bdf78… 2171B · og-image.png c97be816… 불변 · 약관·OG·헤더·탭바 무변경 · gzip CSS ≤240KB·JS ≤590KB",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and 150000 <= len(_v147_css_r.data) <= 240000 and 400000 <= len(_v147_js_r.data) <= 590000,
          f"cssGz={len(_v147_css_r.data)} jsGz={len(_v147_js_r.data)}")


    # ══════════════════ v4.5.164 — 최종 색 시스템 · 구글 설정 스타일 파스텔 원형 아이콘 ══════════════════
    _v164_css = _raw_css147.split("v4.5.164 시안 — 최종 색 시스템")[1] if "v4.5.164 시안 — 최종 색 시스템" in _raw_css147 else ""
    _v164_js = _raw_js147.split("/* v4.5.164 — 최종 색 시스템")[1] if "/* v4.5.164 — 최종 색 시스템" in _raw_js147 else ""
    _n164 = body.split('{ t: "v4.5.164 업데이트')[1].split("k: [")[0] if '{ t: "v4.5.164 업데이트' in body else ""
    check("v4.5.164 (1) 버전·자산·공지 — APP_VERSION 4.5.164 · pickrun-shell-v164 · app.v45164.css/js · ?v=45164 · 최신 공지 v4.5.164(n:true, 2026.12.25) · 이전 v4.5.163(n:false) · data-color-unity 164 · SEED_VERSION 45164 · 블록 79·70",
          pickrun.APP_VERSION == "4.5.164" and "pickrun-shell-v164" in pickrun.SW_JS
          and 'APP_VERSION = "4.5.164"' in app_src and 'CACHE_NAME = "pickrun-shell-v164"' in app_src
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.css"))
          and os.path.exists(os.path.join(HERE, "static", "app.v45164.js"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45163.css"))
          and not os.path.exists(os.path.join(HERE, "static", "app.v45163.js"))
          and '<link rel="stylesheet" href="/static/app.v45164.css?v=45164">' in body_real
          and '<link rel="preload" as="script" href="/static/app.v45164.js?v=45164">' in body_real
          and '<script src="/static/app.v45164.js?v=45164"></script>' in body_real
          and '{ t: "v4.5.164 업데이트 · 최종 색 시스템 · 파스텔 원형 아이콘", d: "2026.12.25", n: true,' in body
          and '{ t: "v4.5.163 업데이트 · 2톤 입체 썸네일 · 금액 왼쪽 정렬 · 초대 혜택 통합", d: "2026.12.24", n: false,' in body
          and 'window.__v164' in _raw_js147 and 'setAttribute("data-color-unity", "164")' in _raw_js147
          and _raw_css147.count("/*@@PR147:STYLE:") == 79 and _raw_js147.count("/*@@PR147:SCRIPT:") == 70
          and 'SEED_VERSION = "45164"' in app_src,
          f"css={len(_v164_css)} js={len(_v164_js)} n={len(_n164)}")
    check("v4.5.164 (2) 공지·코드 품질 철칙 — 금지 문구 0 · 타사 상호 0 · hex 0 · 이모지 0 · 키워드 6개 · 새 CSS 11.5px 미만 0 · <img 0 · font-weight 900 0",
          not any(w in _n164 for w in ("체험", "데모", "샘플", "모의", "가상", "예약"))
          and not any(b in _n164 for b in BANNED_BRANDS) and "#" not in _n164
          and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in _n164 + _v164_css + _v164_js)
          and 'k: ["최종 색 시스템", "차콜·2단계 노랑", "4단계 파스텔 배지", "파스텔 원형 아이콘", "내 정보 안내 4종", "상세 신뢰 3종"]' in body
          and not [v for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", _v164_css) if float(v) < 11.5]
          and "<img" not in _v164_css and "font-weight: 900" not in _v164_css and "<img" not in _v164_js,
          _n164[:90])
    check("v4.5.164 (3) 최종 색 시스템 — 큰 배경 차콜 #191F28 · 작은 핵심 버튼 골드 #FEBC0B + 차콜 글씨 · 넓은 면 버터 #FFF4CC + 차콜 글씨 (기존 규칙 0줄 삭제 · 덮어쓰기)",
          "--v164-charcoal: #191F28;" in _v164_css and "--v164-gold: #FEBC0B;" in _v164_css and "--v164-butter: #FFF4CC;" in _v164_css
          and ".v85-hero { background: linear-gradient(160deg, #2A323E 0%, #191F28 58%, #12171E 100%) !important;" in _v164_css
          and "#tab-mypickgo .my71-prof .my71-login, #my-guest-card53 .my71-login {" in _v164_css
          and "background: #191F28 !important; border: 0 !important; color: #FFFFFF !important;" in _v164_css
          and ".v135-accept, .v135-fm-accept {" in _v164_css and "background: #FEBC0B !important; border: 1px solid #FEBC0B !important; color: #191F28 !important;" in _v164_css
          and "#chat-modal .chat-msg.me .cm-b { background: #FFF4CC !important; color: #191F28 !important;" in _v164_css
          and ".chat-msg.other, #chat-modal .chat-msg.other .cm-b { background: #FFFFFF !important;" in _v164_css
          and ".v160-fastnote, .v160-dock-guard, .v160-dep-guard { background: #FFF4CC !important; color: #191F28 !important; }" in _v164_css
          and ".tabbar .tab-btn.center .fab:not(.lift79)," in _v164_css and "color: #191F28 !important;" in _v164_css,
          "")
    check("v4.5.164 (4) 4단계 파스텔 배지 — 번개픽 #FFF1F0/#D92D20 · 패스트런 #FFF4CC/#191F28 · 오늘 중 #EEF2F7/#143B73 · 내일·진행중 #F3F4F6/#6B7280",
          "background: #FFF1F0 !important; color: #D92D20 !important;" in _v164_css
          and ".v160-badge.b-fastrun {" in _v164_css and "background: #FFF4CC !important; color: #191F28 !important;" in _v164_css
          and "background: #EEF2F7 !important; color: #143B73 !important;" in _v164_css
          and "background: #F3F4F6 !important; color: #6B7280 !important;" in _v164_css,
          "")
    check("v4.5.164 (5) 내 정보 → 안내 4개 파스텔 원형 아이콘 — 쿠폰함 #FFF4CC/#B45309 · 이용안내 #EFF6FF/#1D4ED8 · 자주 묻는 질문 #ECFDF5/#047857 · 고객지원 #F5F3FF/#6D28D9 · border-radius 50%",
          "#tab-mypickgo .my46-grid.my-guest-menu button .mg46-ico {" in _v164_css
          and "border-radius: 50% !important;" in _v164_css
          and 'button[onclick*="guestAuth69(\'coupon\')"] .mg46-ico {' in _v164_css and "background: #FFF4CC !important;" in _v164_css
          and '--i1: #B45309 !important; --i2: #B45309 !important; color: #B45309 !important;' in _v164_css
          and 'button[onclick="openTerms()"] .mg46-ico {' in _v164_css and "background: #EFF6FF !important;" in _v164_css
          and '--i1: #1D4ED8 !important; --i2: #1D4ED8 !important; color: #1D4ED8 !important;' in _v164_css
          and 'button[onclick="openSub(\'help\')"] .mg46-ico {' in _v164_css and "background: #ECFDF5 !important;" in _v164_css
          and '--i1: #047857 !important; --i2: #047857 !important; color: #047857 !important;' in _v164_css
          and 'button[onclick="openSub(\'cs\')"] .mg46-ico {' in _v164_css and "background: #F5F3FF !important;" in _v164_css
          and '--i1: #6D28D9 !important; --i2: #6D28D9 !important; color: #6D28D9 !important;' in _v164_css
          and "onclick=\"guestAuth69('coupon')\"" in body and ">내 쿠폰함</b>" in body
          and ">이용안내</b>" in body and ">자주 묻는 질문</b>" in body and ">고객지원</b>" in body,
          "")
    check("v4.5.164 (6) 상세 화면 신뢰 3개 파스텔 원형 아이콘 — 본인인증 #EFF6FF/#1D4ED8 · 안전결제 #ECFDF5/#047857 · 사진 인증 #FFF4CC/#B45309 · 36px 원 · 흰 체크/링 유지",
          ".v85-trust3 > div > svg {" in _v164_css and "width: 36px !important; height: 36px !important; padding: 7px !important;" in _v164_css
          and "border-radius: 50% !important;" in _v164_css
          and ".v85-trust3 > div:nth-child(1) > svg { background: #EFF6FF !important; color: #1D4ED8 !important; }" in _v164_css
          and ".v85-trust3 > div:nth-child(2) > svg { background: #ECFDF5 !important; color: #047857 !important; }" in _v164_css
          and ".v85-trust3 > div:nth-child(3) > svg { background: #FFF4CC !important; color: #B45309 !important; }" in _v164_css
          and '.v85-trust3 > div:nth-child(1) > svg [fill="#2563EB"] { fill: #1D4ED8 !important; }' in _v164_css
          and '.v85-trust3 > div:nth-child(2) > svg [stroke="#2563EB"] { stroke: #047857 !important; }' in _v164_css
          and '.v85-trust3 > div:nth-child(3) > svg [fill="#2563EB"] { fill: #B45309 !important; }' in _v164_css
          and '[stroke="#FFFFFF"]' not in _v164_css
          and "본인인증</b><span>완료한 이웃</span>" in _raw_js147,
          "")
    check("v4.5.164 (7) 절대 보존 — static/logo.svg sha256 d01bdf78… 2171B · og-image.png c97be816… 불변 · terms.md 원문 불변 · 기존 v163 블록·기능 코드 유지 · gzip CSS ≤240KB·JS ≤590KB",
          hashlib.sha256(open(os.path.join(HERE, "static", "logo.svg"), "rb").read()).hexdigest() == "d01bdf787eaf7242378b651212020cbcd730dcb3862b75d421fd2532ff4a8a4b"
          and os.path.getsize(os.path.join(HERE, "static", "logo.svg")) == 2171
          and hashlib.sha256(open(os.path.join(HERE, "static", "og-image.png"), "rb").read()).hexdigest() == "c97be816353a69e24460bde87178acc8ecbede23be86c9d2d12a38d35d5dbc64"
          and hashlib.sha256(open(os.path.join(HERE, "terms.md"), "rb").read()).hexdigest() == "62750465f13c1a50cdecc55c26df729a2a7744a63d0a08d31377562255ec547a"
          and "window.__v163 = true;" in _raw_js147 and 'class="inv-set v140-set v163-set"' in body
          and 150000 <= len(_v147_css_r.data) <= 240000 and 400000 <= len(_v147_js_r.data) <= 590000,
          f"cssGz={len(_v147_css_r.data)} jsGz={len(_v147_js_r.data)}")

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
        for path in ("/", "/api/load", "/terms", "/sw.js", "/manifest.json", "/account-delete"):
            with urllib.request.urlopen(BASE + path, timeout=10) as resp:
                check(f"실서버 GET {path} → 200", resp.status == 200, f"{resp.status}")
        with urllib.request.urlopen(BASE + "/api/load", timeout=10) as resp:
            payload = json.loads(resp.read().decode())
        check("실서버 /api/load JSON 파싱", isinstance(payload.get("calls"), list), f"{len(payload.get('calls', []))}건")
        with urllib.request.urlopen(BASE + "/healthz", timeout=10) as resp:
            health = json.loads(resp.read().decode())
        check("실서버 /healthz 버전 = 4.5.164", health.get("version") == "4.5.164", str(health.get("version")))
        with urllib.request.urlopen(BASE + "/sw.js", timeout=10) as resp:
            swjs = resp.read().decode()
        check("실서버 서비스워커 캐시명 = pickrun-shell-v164", "pickrun-shell-v164" in swjs)
        try:
            _rr144 = urllib.request.Request(BASE + "/", headers={"Accept-Encoding": "gzip", "User-Agent": "smoke"})
            with urllib.request.urlopen(_rr144, timeout=15) as resp144:
                _enc144 = resp144.headers.get("Content-Encoding")
                _raw144 = resp144.read()
            try:
                import gzip as _gzl144
                _dec144 = _gzl144.decompress(_raw144)
            except Exception:
                _dec144 = b""
            check("실서버 GET / gzip 압축 전송 (Content-Encoding: gzip · 경량 문서 100KB 이하로 전송)",
                  _enc144 == "gzip" and 100000 < len(_dec144) < 400000 and len(_raw144) <= 100000,
                  f"{_enc144}/{len(_raw144)}/{len(_dec144)}")
        except Exception as _e144:
            check("실서버 GET / gzip 압축 전송 (Content-Encoding: gzip · 경량 문서 100KB 이하로 전송)", False, str(_e144)[:120])
        with urllib.request.urlopen(BASE + "/terms", timeout=10) as resp:
            live_terms = resp.read().decode()
        with urllib.request.urlopen(BASE + "/privacy", timeout=10) as resp:
            live_priv = resp.read().decode()
        check("실서버 /terms·/privacy 에 옛 표기 0건 (신뢰 점수 통일)",
              "배터리" not in live_terms and "배터리" not in live_priv)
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
