"""픽고(PickGo) 배포 패키지 스모크 테스트 (외부 의존성 없음)

1) Flask 테스트 클라이언트로 주요 페이지·API·정적 파일 응답 확인
2) 실제 개발 서버를 임시 포트로 띄워 GET / , GET /api/load 가 200인지 확인 후 종료

실행: python3 smoke_test.py
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"

failures = []


def check(name, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        failures.append(name)


def client_checks():
    os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="pickgo-test-")
    sys.path.insert(0, HERE)
    import app as pickgo  # noqa: E402

    pickgo.app.config.update(TESTING=True)
    c = pickgo.app.test_client()

    r = c.get("/")
    body = r.get_data(as_text=True)
    check("GET / → 200", r.status_code == 200, f"{r.status_code}")
    check("메인 화면에 브랜드 표기", "픽고" in body and "PickGo" in body)
    check("로고 경로 /static/logo.png", '/static/logo.png' in body)
    check("PWA manifest 연결", '/static/manifest.json' in body)
    check("apple-mobile-web-app-capable 메타", "apple-mobile-web-app-capable" in body)
    check("이용약관 모달 버튼", "이용약관 및 운영수칙 보기" in body)
    check("픽고 소개 & 고객안내센터", "픽고 소개" in body and "고객안내센터" in body)
    check("FAQ 아코디언 5문항", body.count('class="faq-item"') >= 5, f"{body.count('class=\"faq-item\"')}개")
    check("AI 고객상담 챗봇 위젯", "픽고 24시간 AI 고객상담" in body and 'id="bot-log"' in body)
    check("상태 아이콘 사용(출발/도착/경고)",
          "/static/icon_depart.png" in body and "/static/icon_arrive.png" in body and "/static/icon_alert.png" in body)
    check("시그니처 아이콘 11종 모두 UI에 사용",
          all(f"/static/icon_{n}.png" in body for n in
              ("depart", "arrive", "alert", "fast", "doorpick", "photo", "battery",
               "ledger", "map", "talk", "honey")))
    check("5탭 네비게이션(가는 길 콜·픽존 지도·부탁 올리기·픽고 톡·마이 픽고)",
          all(t in body for t in ("가는 길 콜", "픽존 지도", "부탁 올리기", "픽고 톡", "마이 픽고"))
          and body.count('class="tab-btn') == 5, f"{body.count('class=\"tab-btn')}개")
    check("픽존 지도 화면(핀·안심 픽존·지도 카드)",
          all(k in body for k in ('id="map-canvas"', "안심 픽존", 'id="map-pins"', 'id="map-call-list"')))
    check("픽고 톡 화면(대화 목록)", 'id="talk-list"' in body and "픽고 톡" in body)
    check("마이 픽고 허브(프로필·스탬프·4타일·설정·공지·비즈니스)",
          all(k in body for k in ('id="my-areas"', 'id="stamp-slots"', "픽고 스탬프", "내가 뛴 픽",
                                  "내가 올린 픽", "픽고 수익 가계부", "꿀콜 알림", "공지사항",
                                  "사장님 픽고 비즈니스", "월 300건 수익 시뮬")))
    check("자주 가는 곳 빠른 채우기(집·회사·자주 가는 곳)",
          all(k in body for k in ('id="qf-chips"', "자주 가는 곳", "집", "회사")))
    check("하단 탭 5개 + 가운데 부탁 올리기 버튼", body.count('role="tab"') == 5 and "tab-btn center" in body)
    check("이모지 없는 화면(원문 유니코드 이모지 0개)",
          not any(ord(ch) > 0x1F000 for ch in body))
    check("pickgo_uid 쿠키 발급", "pickgo_uid" in r.headers.get("Set-Cookie", ""), r.headers.get("Set-Cookie", "")[:60])

    r = c.get("/api/load")
    data = r.get_json() or {}
    check("GET /api/load → 200", r.status_code == 200, f"{r.status_code}")
    check("시드 콜 3건", len(data.get("calls", [])) == 3, f"{len(data.get('calls', []))}건")

    r = c.get("/api/me")
    me = r.get_json() or {}
    check("GET /api/me → 200 + 사용자 쿠키 연동", r.status_code == 200 and str(me.get("uid", "")).startswith("u_"),
          str(me.get("uid")))

    r = c.get("/api/mypickgo")
    hub = r.get_json() or {}
    check("GET /api/mypickgo → 200", r.status_code == 200 and hub.get("ok") is True, f"{r.status_code}")
    check("마이 픽고 수익·스탬프·활동 데이터",
          bool(hub.get("earnings", {}).get("balance") is not None)
          and hub.get("stamp", {}).get("goal") == 5
          and len(hub.get("picks", [])) >= 20
          and len(hub.get("posted", [])) >= 3
          and len(hub.get("talk", [])) >= 3
          and len(hub.get("ledger", {}).get("rows", [])) >= 1,
          f"수익 {hub.get('earnings')} · 픽 {len(hub.get('picks', []))}건 · 톡 {len(hub.get('talk', []))}개")
    check("수익 가계부 합계 = 일자별 합계",
          hub.get("ledger", {}).get("total", {}).get("net")
          == sum(r["net"] for r in hub.get("ledger", {}).get("rows", [])),
          str(hub.get("ledger", {}).get("total")))

    r = c.get("/api/calls/demo_talk_1/chat")
    demo_msgs = (r.get_json() or {}).get("messages", [])
    check("픽고 톡 데모 대화 시드", r.status_code == 200 and len(demo_msgs) >= 3, f"{len(demo_msgs)}개")

    r = c.post("/api/calls", json={"from_loc": "김포 풍무역", "to_loc": "사우동 문 앞",
                                   "item": "테스트 물건 · 손잡이 봉투", "price": 5000, "prepaid_ok": True})
    created = r.get_json() or {}
    check("POST /api/calls → 200", r.status_code == 200 and created.get("ok") is True, f"{r.status_code}")
    new_id = created.get("id")
    check("콜 4건으로 증가", len(created.get("calls", [])) == 4, f"{len(created.get('calls', []))}건")

    r = c.post(f"/api/calls/{new_id}/accept")
    check("POST accept → 200 (수락)", r.status_code == 200, f"{r.status_code}")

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
    check("약관에 경쟁 서비스 명칭 없음",
          not any(k in terms for k in ("배민", "당근", "쿠팡", "카카오T", "쿠팡이츠")))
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
        ("/sw.js", "application/javascript"),
        ("/healthz", "application/json"),
    ):
        r = c.get(path)
        check(f"GET {path} → 200", r.status_code == 200 and ctype in r.headers.get("Content-Type", ""),
              f"{r.status_code} {r.headers.get('Content-Type', '')}")

    r = c.get("/sw.js")
    sw_body = r.get_data(as_text=True)
    check("/sw.js 본문 = app.py 내장 SW_JS", sw_body == pickgo.SW_JS and "pickgo-shell-v2" in sw_body,
          f"{len(sw_body)}자")

    # Gmail 첨부 차단 방지: 패키지 안에 .js 등 실행/스크립트 확장자 파일이 하나도 없어야 함.
    blocked = []
    for root, _dirs, files in os.walk(HERE):
        for f in files:
            if os.path.splitext(f)[1].lower() in (".js", ".sh", ".bat", ".exe", ".cmd", ".msi", ".vbs", ".scr"):
                blocked.append(os.path.relpath(os.path.join(root, f), HERE))
    check("패키지에 .js/.sh/.exe 등 차단 확장자 없음", not blocked, ", ".join(blocked) or "없음")

    mf = c.get("/static/manifest.json").get_json() or {}
    check("manifest 이름/시작주소/아이콘",
          mf.get("short_name") == "픽고" and mf.get("start_url") == "/" and len(mf.get("icons", [])) >= 3,
          json.dumps({k: mf.get(k) for k in ("name", "start_url")}, ensure_ascii=False))


def server_checks():
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pickgo-serve-")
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
