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
- `GET /api/load`, `GET /api/me`, `POST /api/auth`
- `POST /api/calls`, `POST /api/calls/<id>/accept`, `POST /api/calls/<id>/step`
- `GET|POST /api/calls/<id>/chat` (전화번호·계좌 자동 마스킹)

## 화면 기능

- 가는 길 콜 목록(내 경로 +10분, 도보·자전거, 7,000원 이상 필터) · 콜 잡기
- 실시간 이동 현황(단계 4개: 수락 → 출발 사진 → 이동 중 → 도어픽 완료)
- 부탁 올리기(출발·도착·물건·포장·무게·전달 방식·안심이용료 포함 결제)
- 안심 채팅(번호·계좌 자동 차단), 050 안심통화, 안전콜 112
- 안심·수익 탭: 수수료 수익 계산기, **픽고 소개 & 고객안내센터(FAQ 아코디언)**, **24시간 AI 상담 챗봇**
- 하단 **이용약관 및 운영수칙 보기** 모달 → `/terms` 전문
- PWA: 홈 화면 설치, 전체화면 실행, 오프라인 시 마지막 화면 표시

## 테스트용이라는 점 (실제 출시 전에 바꿀 것)

- 로그인·본인인증 없음: 브라우저 쿠키(`pickgo_uid`)로 임시 사용자만 구분합니다. 주소를 아는 누구나 접속할 수 있습니다.
- 결제·에스크로 없음: 금액은 화면 표시용이며 실제 결제가 일어나지 않습니다.
- DB는 SQLite 한 파일: 무료 플랜은 재시작·재배포 시 초기화됩니다(처음 시드 3건).
- AI 기능은 화면용 예시입니다(사진 판정·ETA는 고정 문구).
- 실제 출시에 필요한 서류·연동 목록은 `../무료_배포_가이드.md` 7장을 보세요.
