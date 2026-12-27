# 픽런(PickRun) 업데이트 5대 불변 원칙 — 버그 예방 규칙

> 2026-12-23 스쿨님이 5통의 메일로 정한 **어길 수 없는 5가지 규칙**.
> 픽런 코드(`work/repo4549`)를 만지는 모든 AI·개발자는 배포 전에 이 문서를 반드시 따른다.
> 같은 내용을 `CLAUDE.md`에도 똑같이 둔다.

---

## 규칙 1 — 실서버에 눈먼 푸시 금지 (Never push blind to live)
- 코드를 건드리기 **전에** 반드시 롤백 앵커 태그를 먼저 만든다: `v4.5.xxx-stable` (현재 HEAD에 1분 롤백 앵커).
- 로컬(`smoke_test.py` + Playwright 390×844·360×800)에서 **먼저 검증**한 뒤에만 푸시한다.
- 배포 후 `/healthz` 버전·정적 자산·라이브 화면을 확인하고, 장애가 나면 **1~5분 안에** 앵커 태그로 즉시 롤백한다.
- 롤백 명령: `git revert <배포 커밋>` 또는 `git reset --hard v4.5.xxx-stable && git push --force-with-lease origin main`

## 규칙 2 — 최소 단일 범위 변경 (Minimal single-scope changes)
- 편집하기 전에 **정확한 파일과 이유**를 먼저 밝힌다.
- 승인 없이 **무관한 UI·문구·리팩터링을 바꾸지 않는다**. 한 판에는 한 가지 목적만 담는다.
- 기존에 잘 동작하는 화면·기능·문구는 그대로 둔다(회귀 0).

## 규칙 3 — 6대 핵심 흐름 전부 PASS 전에는 배포 금지
배포 전 아래 6가지를 실제로 돌려 **하나라도 FAIL이면 배포를 막는다**:

| # | 핵심 흐름 | PASS 기준 |
|---|---|---|
| 1 | 사용자 입력 금액 보존 | 사용자가 직접 적은 금액이 추천 금액으로 덮어쓰이지 않는다 |
| 2 | 총액(수수료) 계산 | 요청자 부담 총액·수수료·실수령 계산이 한 원도 틀리지 않는다 |
| 3 | 로그인 흐름 | 로그인 시트가 열리고 닉네임으로 시작할 수 있다(버튼·색 일관) |
| 4 | 픽 올리기 흐름 | 1단계(어디서→어디로) → 2단계(무엇을) → 3단계(금액)가 끊김 없이 넘어간다 |
| 5 | 픽 잡기·상세·담기·수락 | 홈 5건 카드 → 상세 시트 → 쓱 담기 → 수락이 동작한다 |
| 6 | KICC 테스트 결제 모달 | 테스트 결제 모달이 정상적으로 열린다 |

## 규칙 4 — 버그 하나 고치면 영구 회귀 검사 1개를 남긴다
- 버그를 고칠 때마다 `smoke_test.py`에 **영구 regression assertion을 1개 이상** 추가한다.
- **1월 정식 출시 1주일 전부터는 기능 동결(Feature freeze)** — 버그 수정·색·문구 다듬기만 허용한다.

## 규칙 5 — CSS 디자인 토큰 단일 진실 원천 (Single source of truth)
- v4.5.165 확정 공식 색 시스템: **무채색 90% · 따뜻한 노랑(#FEBC0B) 9% · 포인트 1%** (연민트·연녹·진녹 0%)
- 브랜드 색·표면·버튼은 `:root` 변수만 쓴다. 임의의 검은 채움(`#0F172A`, `#111827`)이나 중복 칩 스타일을 하드코딩하지 않는다.
- **큰 배경 채움**은 부드러운 차콜 `#191F28` (흰 글씨 유지). 딥 네이비 `#032456`은 로고 P 화살표·얇은 선택 테두리·작은 글씨 등 **1% 마이크로 포인트**에만 남긴다.
- **9% 시그니처 노랑 2단계**
  - 작은 핵심 버튼(`+ 올리기`, `수락하기`, 로고 P): 쨍한 골드 `#FEBC0B` + `#191F28` 차콜 글씨 (흰 글씨 금지)
  - 넓은 면(채팅 내 말풍선, 선택·안내 강조 박스): 연한 버터 노랑 `#FFF4CC` + `#191F28` 글씨 (상대 말풍선은 `#FFFFFF`)
- **홈 픽 카드 배지** (v4.5.165 티맵식 — 본문·거리는 무채색, 핵심 상태 배지만 옅은 틴트 바탕 + 또렷한 글씨)
  - `[⚡ 번개픽]` `#FEE2E2` 바탕 + `#B91C1C` 글씨
  - `[패스트런]` `#FFF4CC` 바탕 + `#191F28` 글씨
  - `[오늘 중]` `#FFF4CC` 바탕 + `#92400E` 글씨
  - `[내일]` · `[진행중]` `#F2F4F6` 바탕 + `#333D4B` 글씨
- **홈 픽 카드 글씨 (v4.5.166 대기업 톤)** — 제목 `16.5px · 650 · #111827 · -0.02em` · 금액 `19px · 800 · #111827 · tabular-nums · -0.03em` + `원` 14px 밀착 · 경로 `#4E5968`(360px에서는 12.5px·-0.03em·gap 2px로 이중 말줄임 0) · 배지 높이 `20px`
- **100%·1000% 확대 선명도 (v4.5.166)** — 글씨 `opacity < 1` 금지(고대비 hex만), `-webkit-font-smoothing: antialiased`, 정지 카드·모달에 `will-change`·`filter` 금지, 탭 슬라이드업은 `animation-fill-mode: backwards`로 종료 뒤 transform 해제
- **공식 은행 로고 10곳 (v4.5.166)** — `static/banks/`는 공식 CI 원본만(벡터 SVG 8 · 공식 고해상도 PNG 2: `tossbank.png`·`saemaul.png`). 손그림·근사치 금지 · 타일에서 둥근 크롭(border-radius) 0
- **메인 탭 전환 모션** 단 하나 (v4.5.171): `@keyframes prPageSlideUp` (`translate3d(0, 34px, 0)` → `translate3d(0, 0, 0)` + opacity) `0.82s cubic-bezier(0.25, 0.85, 0.35, 1)` · 종료 뒤 `animation-fill-mode: backwards`·`will-change: auto`·`transform: none`·`opacity: 1` · `prefers-reduced-motion`이면 none
- **하단 알약 실크 모션 (v4.5.168→v4.5.171)** — `transition: transform 0.62s cubic-bezier(0.32, 0.72, 0, 1), width 0.62s cubic-bezier(0.32, 0.72, 0, 1), opacity 0.28s ease !important` 단일화 · JS `SLIDE_MS 620` · 젤리 `v107Jelly 0.42s cubic-bezier(0.32, 0.72, 0, 1)` · `prefers-reduced-motion`이면 none
- **하단 탭바 토큰 (v4.5.168)** — 탭바 `height 78px · padding 4px 6px 14px · margin 0 12px calc(16px + env(safe-area-inset-bottom, 0px))` · 5개 탭 버튼 `60px · justify-content: flex-end · gap 4px · padding 0` · `[올리기]`(`.fab74-t`) `margin/padding 0 · 14px`로 4개 탭과 같은 기준선 · 바 위 고정 요소 `100px`(지도 FAB `104px`) · 홈 빈 화면 `[반경 넓혀 보기]`는 차콜 배경 + 흰 화살표(`--i1/--i2 #FFFFFF`) 정중앙 · 홈 상단 `#list-tools` 좌우 `16px` 여백
- **홈 픽 카드 장식 단일 쓰기 규칙 (v4.5.169)** — `.v160-r` 배지는 `data-sig`가 바뀔 때만 한 번 쓰고 같으면 DOM을 건드리지 않는다(옛 `.v160-bag` 재삽입 0) · `.v85-tile`·`.v595-fastprice`는 v151 슬림 카드에서 만들지 않는다 · v4.5.168 실크 모션·색·배치·글씨 그대로
- **픽 상세 시트 스크롤 판정 (v4.5.170)** — `bindSheetSwipe()` 는 `.modal-sheet.scrollTop` 이 아니라 터치 지점에서 거슬러 올라가 찾은 실제 스크롤 영역(`overflowY auto/scroll` + `scrollHeight > clientHeight + 1`, 예: `#call-sheet-body`)이 내려가 있으면 닫기 드래그를 시작하지 않는다 · `#call-sheet-body` 에 `overscroll-behavior-y: contain` 유지 · `v135-scrolled` 는 6px 경계를 넘을 때만 토글
- **v4.5.171 8대 디테일** — 알림 설정은 3단 원탭 라디오(알림 받기·소리·진동만 끄기·알림 끄기)+저장 버튼, 방해금지·키워드는 보조 섹션 · 번개픽 배지는 `width: fit-content; justify-self: start;`로 글자 폭에 딱 맞춤 · 당겨서 새로고침은 문구 0자 + #FEBC0B 12갈래 방사형 스피너(손 뗀 뒤 최소 1200ms 회전) · 필터 드롭다운 3개(v162DropIn/DropOut) 열림 0.38s / 닫힘 0.24s `cubic-bezier(0.32, 0.72, 0, 1)` · 상세 마감 시각 = 흰 바탕 + #E5E8EB 테두리 + 좌측 #FEBC0B 4px 띠 · 신뢰 3칸 아이콘 = #F2F4F6 원 + #191F28 선 아이콘(초록 0) · 탭 전환 `prPageSlideUp` 34px · 0.82s `cubic-bezier(0.25, 0.85, 0.35, 1)` + 알약 0.62s/SLIDE_MS 620 · 픽존 지도 `내 주변 픽`은 출발·도착 선/핀 숨김(내 위치 점 + 반경 점선 원만), `가는 길 픽`은 OSRM 실도로 경로(실패 시에만 weight 2.5 · dashArray `4 6` · opacity 0.65 얇은 점선) · 지도 도보 드롭업 `.v594-mode-pop` 슬림(항목 38~40px · 폭 116~124px · 글씨 14px · transform-origin bottom right)
- **v4.5.172 7대 수정** — 픽존 지도 도보 드롭업 `.v594-mode-pop` 초슬림(폭 102px · 항목 31px · 전체 ~160px · bottom right) · 친구 추천 공유 4종만(링크 복사·카톡 Kakao.Share.sendDefault 앱 1687855·문자 sms:·공유 navigator.share) + 주소록 초대, 인스타 DM 제거 · 바텀 시트 열림 `0.56s cubic-bezier(0.16, 1, 0.3, 1)` / 닫힘 `0.32s cubic-bezier(0.4, 0, 0.2, 1)` · 종료 뒤 `transform: none · will-change: auto` · 기프트픽 e쿠폰 4단계(공개 대표 사진 BarcodeDetector 차단 · 비공개 쿠폰·바코드 원본 서버 비공개 보관 `/api/giftpick/coupon` · `****끝4자리 · 완료` 마스킹 · 유효기간 달력) · + 올리기 한 장 시트(사진 캡처 #FEBC0B 아이콘 박스 · 직접 올리기 · 기프트픽 · 빠른 카테고리 4) · `#tab-calls.scrolled` display:none 토글 제거(쓸어올림 드드드드 0) · 픽존 지도 토스트 top 선계산·0.28s opacity+translateY(-6px→0) 고정
- **v4.5.173 P0 8건** — 실수령 단일 계산 `prFinalNet(c)`(번개픽 +800 포함) 홈·지도 핀·지도 목록·상세·집계 공용 · `금액 높은순` 정렬 = 최종 실수령 내림차순 · 실수령 10원 단위 반올림 표기 `수수료 11% · 10원 단위 반올림` · 라벨 통일 `심부름비 / 안심이용료 500원 / 총액 / 실수령` · 결제·인증·사업자 문구는 현재 동작과 정식 오픈 예정 분리 · 할증 단일 기준(패스트런 +1,000원 · 번개픽 +1,000원/픽러너 +800원 · 오늘·내일 중 긴급 할증 없음) · 기프트픽 공개 사진 BarcodeDetector 미지원 시 확인 체크박스 통과 전 차단 · 기프트픽 시트 bottom 0 + 하단 고정 푸터 CTA `#FEBC0B` · 1단계 노랑 원·2·3단계 회색 원 · 쿠폰 아이콘 `#FFF4CC` · 칩 `#F2F4F6`+`1.5px #191F28` · 예시 픽 = 서버 `demo` 플래그(call_seed_·call_pungmu_) 단일화 · 거래 버튼 0
- **v4.5.174 무료 방어막 2종** — 서버 오류 감지 Sentry(v4.5.166) + 가동 감시 UptimeRobot(5분 간격 `/healthz`) · 사용자 행동 분석 Microsoft Clarity는 Render 환경변수 `CLARITY_PROJECT_ID`가 있을 때만 `templates/index.html` 인라인 스크립트로 로드(localhost·127.0.0.1·빈 값이면 0로드 · Clarity 대시보드 마스킹 모드 = 엄격한(Strict) · 민감 영역 `data-clarity-mask="true"`: 로그인·내 계정·채팅·주소·정산 계좌·결제 카드·차량·기프트픽 바코드/쿠폰·`#gp172-body`·`#gp172-coupon`·자유 입력란)
- **v4.5.175 캡처 주소 정확·속도 라디오 카드·오독 감지** — OCR 캡처는 `출발지:`/`도착지:` 라벨 블록 단위로 주소를 뽑고(`_scan_addr_label_parse`), `→`·`…으로 변경` 구문은 변경 후 주소를 도착지로 우선 채택 · 실존 동 이름 1글자 보정(`addr_index.json`) · 지하1증→지하1층 · 속도 선택은 위아래 라디오 카드 3장(오늘 중·내일 중 0원 / 패스트런 +1,000원 / 번개픽 +1,000원, 핵심 1줄만 `#DC2626`) · `캡처에서 읽었어요`는 5칸 `#F2F4F6`·1px `#E5E8EB` 통일 + 1줄 접힘 `읽은 원문 보기` + 노랑 CTA 1개 · 비식별 OCR 신호 `OCR_LOW_CONFIDENCE`·`ocr_field_edited`는 `SENTRY_DSN=""`·localhost에서 차단 · 골든 5장 `tools/test_ocr_golden.py`
- **v4.5.176 설명 다이어트·속도 카드 색 포인트** — 배송 속도 라디오 카드(`#speed-seg.v175-speed`)는 안내 줄·중간 설명 제거(제목·금액·핵심 1줄만: 오늘 중·내일 중 `추가 요금 없음` 연회색 / 패스트런 `맨 위 우선 노출` 빨강 / 번개픽 `픽러너 +800원 추가 지급` 빨강)·선택 카드 굵은 `#191F28` 테두리+노랑 점(`#FEBC0B`)+금액 강조 · 접힘 칸 `상황 설명`(`선택`)·`무게·인원`(`1kg 이하 · 1명`) · `캡처에서 읽었어요` 부제 제거·후보 박스 `위치 확인`·금액 박스 2줄(`예상 N원` + `4.9km · 안심료 500원 포함`)·CTA `맞아요, 올리기` `#FEBC0B` 1개·`자주 가는 곳 저장` 미니멀 링크 · 픽 올리기 1~3단계·시트 중복 부제 제거(돈·법적·결제·OCR 개인정보 1줄은 유지)
- **v4.5.177 개인번호 제거·TOP5 개편** — 개인 전화번호 010-2715-3499 라이브 0건(HTML 3곳·JS 공지 1곳·BUSINESS_INFO phone 빈 값, 사업자 정보는 이메일 pickrun.kr@gmail.com + 앱 내 AI 채팅/메일 상담 1블록) · 내 정보 안내 4칸 아이콘 `#F2F4F6` 원형 + `#191F28` 선 아이콘 단색 통일 · `이용 가이드 다시 보기` 미니멀 텍스트 링크(12.5px·600·#6B7684) · 올리기 3단계 금액 `3,500원` 한 덩어리(input size=글자수, flex 0 0 auto) · 최소 심부름비 회색 안내 1개만(실제 거리 최소금액 기준 · 1km 할인 안내에 3,400 고정값 제거) · 결제 문구 1문장(결제 연동 준비 중이라 실제 청구 없음 · 정식 오픈 후 카드 결제 1종) · 필수 동의 3칸(고가품·안심이용료·위 내용) 단일 카드(.req-submit-card) 동일 폭 정렬 · 하단 req-bar `padding-bottom: max(12px, env(safe-area-inset-bottom))` · 픽존 지도 목록 `#map-call-list` 가시 높이 200px 이상(히어로 카드 슬림 1줄·탭/반경 칩 압축·시트 394px) · 확대·축소 버튼 좌하단 가로 배치 + 핀 배치가 검색창·확대 버튼·내 위치를 피함 · 홈 카드 경로 `OO동 → OO동 · 거리`(읍/면/리·시/구·짧은 1단어, 상세 시트는 전체 이름 유지) · 올리기 2단계 외곽 흰 박스 제거(1겹 카드) · 속도 카드 하단 회색 띠 제거(글자 줄만 남김)·패스트런 번개 숨김으로 제목 시작선 정렬 · 선택 카드 1.5px `#191F28`+`#FFFBEB` 틴트+`#FEBC0B` 점 · 케이크·꽃 칩 `#F2F4F6` 통일 · 자세히 설정 기본 펼침으로 하단 허공 축소
- **v4.5.178 10대 수정·DOM린트·킬스위치** — 픽존 지도 0건이면 히어로 카드 완전 숨김(`:empty`/`v178-hide`) · 가는 길 실도로 선 끝점 = 출발·도착 핀 단일 소스(OSRM·직선 모두) + 경로 전체 `fitBounds` 가시 영역 패딩 · 올리기 2단계 속도 카드 부제 `#6B7684` 통일 · 지도 이동수단 가로 1줄 알약 바(`height 34px` · 선택 `#191F28`/흰 글씨 · 미선택 `#F2F4F6`) · 내 정보 내 쿠폰함만 `#FFF4CC` 원형 + `?`/헤드셋 SVG 구분 · 지도 빈 상태 `300m 안에 픽이 없어요`·`이 경로 주변에 픽이 없어요` TMI 삭제 · 로그인 시트 입력 `font-size 16px`·`overscroll-behavior: contain`·`border-width 1px` 고정·autofill 흰색 · 내 동네 시트 `내 동네 (최대 2곳)` 1줄 + `×` 삭제 + 2곳 꽉 참 안내 1줄 · `tools/playwright_ui_lint.py` UI·DOM 린트 게이트 · `/api/flags` + `PICKRUN_DISABLE_OCR/GIFTPICK/MAP_ROUTE` 킬스위치
- **v4.5.179 버그8·리디자인·방어자동화** — `placeLabel()` 단일 함수(도착지 이름 유실 수정) · 고객안내센터 `.pay-strip` 단일 문장 · 가는 길 경로선 2차 fitBounds(좌우 ≥16px) · 픽 경로 약도 SVG 자식 순서 `[배경 → 격자 → 경로선 → 마커 → 라벨]` + '내 위치'·'출발' 겹침 분리 · 홈 빈 상태 '반경 넓혀 보기' 단일 원본(`state.homeRadius`) · 초대 게스트 열람 허용(링크 생성 시에만 로그인) · SW HTML network-first + `/sw.js` max-age 600 + 버전 불일치 안내 · 빈 초안 오발동 차단 · 홈 슬림 딥네이비 `#0F1E3C` 히어로(118px) + 실수령 라벨 + 예시는 `?review=1` 전용 · 파랑 `#1B64DA`/`#2563EB` 0건 · 44×44 터치 · `pricing` 골든·`placeLabel` 스냅샷·`playwright_ui_lint.py` 규칙 추가
- **v4.5.180 원자적 안정화·$0 7중 보안·3D 히어로·1열 작성·알약 진행바·약관 방어** — `Idempotency-Key` 멱등성 · `WHERE status='open'` 원자적 수락 · 상태 머신(`CALL_STATUS_FLOW180`)·단계 조건 UPDATE · `compute_call_totals` 서버 재계산 · Rate Limit · IDOR 403 · 보안 헤더 5종(CSP·nosniff·DENY·Referrer·HSTS) · Secure 쿠키 · 업로드 검증 · 안전 500 · `tools/backup_db.py` · 3D 히어로 `hero_pickrun_3d.webp` + radial mask · + 올리기 시트 카테고리 4칸 삭제 · 작성 1열(캡처 통합 팝업·러프 6칩·자주 쓰는 문구·번개픽 스위치·임시저장) · 시그니처 물방울 핀 · 새로고침 토스트 '지금 뜬 픽 N건' · 하단 알약 진행바/풀스크린 트래킹/도움말 5선택지 · 내 픽 2탭+실시간 현황 보기 · 마이페이지 오늘|어제+등급 게이지 · 친구 초대 풀스크린 포스터 · 오픈소스 고지 · 약관 v1.30(방어 조항·위치 표·국외이전 표·복사 방지) · `tools/test_security_atomic180.py`
- **구글 설정 스타일 파스텔 원형 아이콘** (작은 원형 아이콘에만 파스텔 바탕 + 같은 계열 진한 아이콘 · 배경·카드·글씨는 100% 무채색)
  - 내 정보 → 안내 4종: 내 쿠폰함 `#FFF4CC`/`#B45309` · 이용안내 `#EFF6FF`/`#1D4ED8` · 자주 묻는 질문 `#ECFDF5`/`#047857` · 고객지원 `#F5F3FF`/`#6D28D9`
  - 상세 화면 신뢰 3종 (v4.5.171 톤 통일): 본인인증 · 안전결제 · 사진 인증 모두 `#F2F4F6` 원형 바탕 + `#191F28` 선 아이콘 (초록 0%) · 상세 마감 시각 = 흰 바탕 + `#E5E8EB` 1px 테두리 + 좌측 `#FEBC0B` 4px 띠 + `#6B7280` 불투명 라벨

```css
:root {
  --pr-charcoal: #191F28;   /* v4.5.165 공식 차콜 — 큰 배경 채움·기본 글씨·큰 버튼 */
  --pr-navy: #032456;       /* 1% 마이크로 포인트 — 로고 P 화살표·얇은 선택 테두리 전용 */
  --pr-gold: #FEBC0B;       /* 시그니처 골드 앰버 — 작은 핵심 버튼·밑줄·도착 핀 */
  --pr-butter: #FFF4CC;     /* 넓은 면 버터 노랑 — 말풍선·안내 강조 박스 */
  --pr-cobalt: #2563EB;     /* 내 위치 점·조용한 안내 링크 전용 */
  --pr-ink: #191F28;        /* 본문·제목 글씨 차콜 */
  --pr-ink-sub: #6B7280;    /* 보조 글씨 */
  --pr-ink-muted: #6B7684;  /* 작은 캡션 최저 대비 */
  --pr-surface: #FFFFFF;
  --pr-surface-2: #F2F4F6;  /* 보조 버튼·비활성 칩 */
  --pr-surface-3: #F8FAFC;  /* 빈 상태 카드 바탕 */
  --pr-line: #E5E8EB;       /* 1px 구분선·옅은 테두리 */
  --pr-badge-fast-bg: #FEE2E2; --pr-badge-fast-ink: #B91C1C;
  --pr-badge-today-bg: #FFF4CC; --pr-badge-today-ink: #92400E;
  --pr-badge-later-bg: #F2F4F6; --pr-badge-later-ink: #333D4B;
}
```

---

## 배포 전/후 보고서 템플릿 (필수 5항목)

```
### 픽런 v4.5.xxx 배포 보고서
1. 변경 파일
   - (파일 경로 · 한 줄 변경 이유)
2. 6대 핵심 흐름 PASS/FAIL 표
   | # | 흐름 | 결과(390×844 / 360×800) | 증거 |
   | 1 | 사용자 입력 금액 보존 | PASS/FAIL | |
   | 2 | 총액(수수료) 계산 정확 | PASS/FAIL | |
   | 3 | 로그인 흐름 | PASS/FAIL | |
   | 4 | 픽 올리기 1→2→3 | PASS/FAIL | |
   | 5 | 픽 잡기·상세·담기·수락 | PASS/FAIL | |
   | 6 | KICC 테스트 결제 모달 | PASS/FAIL | |
3. 로컬 테스트 결과
   - smoke_test.py: N통과 · 0실패 (신규 회귀 검사 N건)
   - 로컬 Playwright 390×844·360×800: N/N 통과 · 콘솔 오류 0 · 가로 넘침 0
4. 롤백 명령
   - 앵커 태그: v4.5.xxx-stable (커밋 <hash>)
   - `git reset --hard v4.5.xxx-stable && git push --force-with-lease origin main`
5. 남은 위험 1가지
   - (배포 후 지켜볼 점 1개 · 확인 방법)
```
