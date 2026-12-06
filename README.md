# 픽고(PickGo) · 무료 배포용 웹앱 패키지

동네 심부름 중개 서비스 **픽고(PickGo)** 를 친구들이 실제 주소로 열어 볼 수 있게 만든
Flask + SQLite 단독 실행 패키지입니다. 돈 0원(Render / Railway 무료 플랜)으로 배포할 수 있습니다.

- 배포 순서: `../무료_배포_가이드.md`
- 약관 원문: `../이용약관_및_개인정보처리방침.md` (웹앱에는 `terms.md`로 복사되어 `/terms`에서 보입니다)

## 폴더 구성

```
webapp/
├─ app.py                 Flask 서버 + API + 약관 렌더링
├─ templates/
│  ├─ index.html          픽고 메인 화면 (PWA)
│  └─ terms.html          약관 전문 화면
├─ static/
│  ├─ logo.png            로고 (512px 최적화)
│  ├─ icon_depart.png     시그니처 상태 아이콘 — 출발
│  ├─ icon_arrive.png     시그니처 상태 아이콘 — 도착
│  ├─ icon_alert.png      시그니처 상태 아이콘 — 경고·안심
│  ├─ logo-192.png, logo-512.png, apple-touch-icon.png, favicon.png
│  ├─ manifest.json       PWA 설치 정보
│  └─ (서비스워커는 app.py 안 SW_JS 상수 → GET /sw.js 로 제공. .js 파일 없음)
├─ terms.md               약관 (배포용 복사본)
├─ requirements.txt       Flask, gunicorn
├─ render.yaml            Render Blueprint
├─ Procfile               Railway/Heroku 형식 실행 명령
├─ .env.example           환경변수 예시
└─ smoke_test.py          동작 확인 테스트
```

## 로컬 실행

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://127.0.0.1:5000
```

테스트: `python3 smoke_test.py` (페이지·API·정적 파일·실서버 기동까지 확인)

## 주요 경로

- `GET /` 메인 화면 · `GET /terms` 약관 전문 · `GET /healthz` 헬스체크 · `GET /sw.js` 서비스워커
- `GET /api/load`, `GET /api/me`, `GET /api/mypickgo`, `POST /api/auth`
- `POST /api/calls`, `POST /api/calls/<id>/accept`, `POST /api/calls/<id>/step`
- `GET|POST /api/calls/<id>/chat` (전화번호·계좌 자동 마스킹)

## 화면 기능 (v4 완전체 · 5탭)

1. **가는 길 콜**: 콜 목록(내 경로 +10분, 도보·자전거, 7,000원 이상 필터), 신뢰 배터리 88%, 실시간 이동 현황(4단계)
2. **픽존 지도**: 김포·검단·서해구 지도 위 실시간 콜 핀(가격 표시) + 안심 픽존(CCTV) 8곳. 핀을 누르면 콜 카드가 강조되고 바로 잡을 수 있습니다.
3. **부탁 올리기**: 집·회사·자주 가는 곳 주소 한 번에 채우기, 사진 AI 판정, 안심 픽존, 안심결제 예치
4. **픽고 톡**: 진행 중·완료된 픽업 대화 목록(안 읽은 배지), 누르면 마스킹 안심 채팅
5. **마이 픽고**: 프로필·수익 잔액·이번 달 누적, 픽고 스탬프(5칸), 내가 뛴 픽·내가 올린 픽·픽고 수익 가계부(월 300건 시뮬)·꿀콜 알림(localStorage), 내 동네 설정·쿠폰함·공지사항·안심·수익 안내·고객안내센터·약관, 사장님 픽고 비즈니스
- 안심 채팅(번호·계좌 자동 차단), 050 안심통화, 안전콜 112
- 하단 **이용약관 및 운영수칙 보기** 모달 → `/terms` 전문(위치기반 서비스 약관·리뷰 및 신뢰 배터리 정책 포함)
- PWA: 홈 화면 설치, 전체화면 실행, 오프라인 시 마지막 화면 표시

## 테스트용이라는 점 (실제 출시 전에 바꿀 것)

- 로그인·본인인증 없음: 브라우저 쿠키(`pickgo_uid`)로 임시 사용자만 구분합니다. 주소를 아는 누구나 접속할 수 있습니다.
- 결제·에스크로 없음: 금액은 화면 표시용이며 실제 결제가 일어나지 않습니다.
- DB는 SQLite 한 파일: 무료 플랜은 재시작·재배포 시 초기화됩니다(처음 시드 3건 + 마이 픽고 데모 활동).
- AI 기능은 화면용 예시입니다(사진 판정·ETA는 고정 문구).
- 실제 출시에 필요한 서류·연동 목록은 `../무료_배포_가이드.md` 7장을 보세요.
