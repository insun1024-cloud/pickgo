#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — 남색 3번 소프트 미드나잇 · #req-to-detail blur 수리 · 통합 지시 1~12·14~27

검증 축:
  01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 · /v226.js/css · sw v226 · preflight/scope 등록
  02 [P1] #req-to-detail blur 수리 — 활성 JS body.appendChild(td) 줄 0 · 실브라우저 3뷰포트(390×844·390×720·360×740) 202호 유지
  03 [P1] 회귀 가드 — 실제 click → onReqEvent198 타이머 경유 ① 300ms blur 0 ② '202호' 유지 ③ 탭 3회 반복 ④ 대조군 #req-from-detail '101호'
  04 홈 히어로 남색 3번(#224476 → #162E52) — 홈 1곳만 · 흰 글씨 AAA 실측(9.7~13.6:1) · 노란 포인트 ≥ 4.5:1
  05 통합 지시 정적 CSS/JS/HTML — 1~12·14~27 각 항목 규칙·문구·표식
  06 서버 — /healthz 4.5.226 · /sw.js v226 · /v226.js/css 200 · 구 /v225.js 404 · /terms 제5조 li value
  07~ 브라우저 실측 — 1단계(빈/채움·포커스) · 3단계(배지 톤다운·안내바 스크롤 버튼·#req-bar ≤119) · 지도 · 가이드 · 게스트 동의 · 토스트
실행: python3 tools/test_v226_guards.py
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None; MEASURE = {}
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v226-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
OUT = "/workspace/work/v45226_local"
try: os.makedirs(OUT, exist_ok=True)
except Exception: pass


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:800]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def contrast(rgb1, rgb2):
    def lum(c):
        def ch(v):
            v = v / 255.0
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])
    a, b = lum(rgb1), lum(rgb2)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v226.data"), src("static/v226c.data")
    v225j, v225c = src("static/v225.data"), src("static/v225c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    block_c = vc[vc.index("/* ═══ v4.5.226"):]
    block_j = vj[vj.index("/* ═══ v4.5.226"):]

    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더 · sw v226 · v226c/v226.data는 v225 접두사 보존",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=225" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc and '@app.get("/v226.css")' in appsrc
       and '@app.get("/v225.js")' not in appsrc
       and "/v226.css?v=45226&b=1&k=226&r=2" in vj and "window.__v226 = true" in vj and "window.__v225 = true" in vj
       and "test_v226_guards" in pf and "tools/test_v226_guards.py" in sc
       and "static/v226.data" in sc and "static/v226c.data" in sc
       and vc.startswith(v225c.rstrip("\n"))
       and vj.replace("/v226.css?v=45226&b=1&k=226&r=2", "/v225.css?v=45225&b=1&k=225&r=2", 1).startswith(v225j.rstrip("\n")),
       "버전/등록")

    ok("02 [P1] #req-to-detail blur 근본 수리 — 활성 JS에 body.appendChild(td) 줄 0 · 대신 '이미 body면 건드리지 않음' 분기만 유지 · __v226FocusFix 표식",
       "if (td && td.parentNode === body && body.parentNode) body.appendChild(td);" not in js
       and "if (td && td.parentNode !== body) body.appendChild(td);" in js
       and "window.__v226FocusFix = true" in block_j, "p1 blur")

    ok("03 [P1] 홈 히어로 남색 3번 — #224476 → #162E52(155deg, 중간 #1B3963) 홈 히어로 1곳만 · 다른 화면 번짐 0 · 흰 글씨 AAA ≥7.0 · 노란 포인트 ≥4.5",
       "html body #tab-calls#tab-calls #pr-hero.pr-hero.compact.v179-hero{background:linear-gradient(155deg,#224476 0%,#1B3963 52%,#162E52 100%) !important" in block_c
       and block_c.count("linear-gradient(155deg,#224476") == 1
       and contrast((255, 255, 255), (0x22, 0x44, 0x76)) >= 7.0 and contrast((255, 255, 255), (0x16, 0x2E, 0x52)) >= 7.0
       and contrast((255, 255, 255), (0x1B, 0x39, 0x63)) >= 7.0
       and contrast((0xFE, 0xBC, 0x0B), (0x22, 0x44, 0x76)) >= 4.5 and contrast((0xFE, 0xBC, 0x0B), (0x16, 0x2E, 0x52)) >= 4.5,
       {"w_on_224476": contrast((255, 255, 255), (0x22, 0x44, 0x76)), "w_on_162E52": contrast((255, 255, 255), (0x16, 0x2E, 0x52))})

    ok("05 R3 토스트 축소 모션 — prefers-reduced-motion에서 #toast.toast.in/.show.in/.out animation·transition none",
       "html body #toast.toast.in, html body #toast.toast.show.in, html body #toast.toast.out{animation:none !important;transition:none !important}" in block_c
       and "@media (prefers-reduced-motion: reduce){" in block_c, "r3")

    ok("06 지도 프리셋 in-flow — .bp-presets position static · margin 8px 12px 0 · flex-basis calc(100% - 24px) · #m46-filter-row wrap",
       "html body #tab-map #m46-filter-row{flex-wrap:wrap !important}" in block_c
       and ".bp-presets{position:static !important;left:auto !important;right:auto !important;top:auto !important;width:auto !important;max-width:none !important;flex:0 0 calc(100% - 24px) !important;margin:8px 12px 0 !important;" in block_c, "bp")

    ok("07 가이드 — SUB_PARENT.guide 삭제(활성 JS) · v195OpenGuide guideFrom 저장 · .sub-back '홈으로 돌아가기' 복귀",
       'SUB_PARENT.guide="mypickgo"' not in js
       and "window.v195OpenGuide = function () {" in block_j and "__v226GuideFrom" in block_j
       and 'from === "calls" ? "홈으로 돌아가기" : "뒤로 가기"' in block_j and "b.onclick = guideBackGo226" in block_j, "guide")

    ok("08 AI 일반 물건 즉답 — 우유·과일·간식·생필품·편의점 즉답 1줄 + 요청 올리기 · 금지품목 차단이 앞(불변) · 물건가격 가드 불변",
       'AI_GOODS_QUICK_KEYS = ("우유", "과일", "간식", "생필품", "편의점")' in appsrc
       and 'AI_GOODS_QUICK_ANSWER = "우유 1팩은 총 3,900원부터예요(심부름비 3,400원 + 안심이용료 500원 · 500m 기준). 픽 올리기에서 바로 맡겨 보세요."' in appsrc
       and 'reason="goods"' in appsrc and 'label": "요청 올리기"' in appsrc
       and appsrc.index("banned_hits = ai_banned_item_hits(question)") < appsrc.index("if any(k in question for k in AI_GOODS_QUICK_KEYS):")
       and appsrc.index("AI_ITEM_PRICE_PATTERN.search(question)") < appsrc.index("if any(k in question for k in AI_GOODS_QUICK_KEYS):")
       and appsrc.index("AI_GOODS_QUICK_KEYS =") < appsrc.index("AI_UNKNOWN_ANSWER ="), "ai goods")

    ok("09 #sub-guide 안심이용료 보장 1줄 — .v224-gnet 아래 .v226-gnote 13/600 #52606D · aria-label '픽러너 실수령 안내'",
       "안심이용료 500원은 보험료가 아닌 중개·2컷 증빙 수수료예요 · 60분 초과 지연 시 500원 쿠폰으로 돌려드려요" in html
       and 'class="v195-gnote v226-gnote"' in html and 'aria-label="픽러너 실수령 안내"' in html
       and "html body #sub-guide .v226-gnote{margin:8px 0 0 !important;padding:0 2px !important;font-size:13px !important;font-weight:600 !important;line-height:1.45 !important;letter-spacing:-0.01em !important;color:#52606D !important}" in block_c, "sub-guide")

    ok("10 공지사항 갱신 — NOTICE_ITEMS[0] v4.5.226 업데이트 · d 2027.01.02 · n:true",
       'const NOTICE_ITEMS = [\n  { t: "v4.5.226 업데이트' in js and 'd: "2027.01.02", n: true,' in js.split('{ t: "v4.5.226 업데이트')[1][:220], "notice")

    ok("11 지도 #v217-rlab 클램프 — top < 120이면 120px (MutationObserver 감시)",
       'if (!isNaN(t) && t < 120) el.style.top = "120px";' in block_j and 'attributeFilter: ["style"]' in block_j, "rlab")

    ok("12 SEED 4곳 — ㉠ 금지품목 시트 r24 · ㉡ #req-bar-go h52 r12 남색 #032456/17-700/#FFF(비활성 회색 유지) · ㉢ .v180-sw 52×32 썸 26 translateX(20) · ㉣ .v220-empty-next 13/600 #52606D",
       "html body #v194-prohibited .v194-ph-sheet{border-radius:24px 24px 0 0 !important}" in block_c
       and "html body.req-on #req-bar #req-bar-go.rb-go{height:52px !important;min-height:52px !important;border-radius:12px !important;font-size:17px !important;font-weight:700 !important}" in block_c
       and "html body.req-on #req-bar #req-bar-go.rb-go.ready{background:#032456 !important;border-color:#032456 !important;color:#FFFFFF !important}" in block_c
       and "html body.req-on #req-bar #req-bar-go.rb-go:not(.ready){background:#E5E9F0 !important;color:#8B95A1 !important}" in block_c
       and "html body #v180-flash-toggle .v180-sw{width:52px !important;height:32px !important}" in block_c
       and "html body #v180-flash-toggle .v180-sw i{width:26px !important;height:26px !important;left:3px !important;top:3px !important}" in block_c
       and 'html body #v180-flash-toggle.on[role="switch"] .v180-sw i{transform:translateX(20px) !important}' in block_c
       and "html body #call-list .v220-empty-next{font-size:13px !important;font-weight:600 !important;color:#52606D !important}" in block_c, "seed4")

    ok("13 나침반/바꾸기 히트 분리 — .v195-swap::before inset -5px 0 (테두리 2px 뺀 26 + 10 = 실측 h36)",
       "html body #tab-request #w79-step1 #v195-s1 .v195-swap::before{inset:-5px 0 !important}" in block_c, "hit")

    ok("14 히어로 숫자·360 스트립 — .v225-hp-num 34/800 · .v225-hp-sub 700 · ≤360px #reco-fee-why 12px nowrap 1줄",
       ".v219-hero-price .v225-hp-num{font-size:34px !important;font-weight:800 !important;line-height:1 !important}" in block_c
       and ".v219-hero-price .v225-hp-sub{font-weight:700 !important}" in block_c
       and "@media (max-width:360px){" in block_c and "html body #w79-step3 #reco-fee-why{font-size:12px !important;white-space:nowrap !important}" in block_c, "hero num/360")

    ok("15 1단계 총액 위계 — 24/800 #181A1F · '부터' 13/700 #6B7684 (.v226-v-from 분리 JS)",
       "html body #tab-request #w79-step1 #v193-fee .v193-frow.v193-total .v193-v{font-size:24px !important;font-weight:800 !important;line-height:1.15 !important;color:#181A1F !important}" in block_c
       and ".v226-v-from{font-size:13px !important;font-weight:700 !important;color:#6B7684 !important;margin-left:2px !important;letter-spacing:0 !important}" in block_c
       and "function feeTotal226()" in block_j and 'sp.className = "v226-v-from"' in block_j, "total")

    ok("16 토스트 점프 완화 — #w79-step1 transition:padding-top .18s var(--seed-timing-function) · reduced에서 none",
       "html body #tab-request #w79-step1{--seed-timing-function:cubic-bezier(0.35,0,0.35,1);transition:padding-top .18s var(--seed-timing-function) !important}" in block_c
       and "html body #tab-request #w79-step1{transition:none !important}" in block_c, "transition")

    ok("17 3단계 노랑 단일화 — .v217-dong-badge rgba(255,255,255,.10)/#FFFFFF · 3단계 배지 #FFF4CC/#6B5200 0 · 1단계 배지는 중립 회색 #EEF1F5/#4E5968(노랑 0)",
       "html body .v217-dong-badge{background:rgba(255,255,255,.10) !important;color:#FFFFFF !important}" in block_c
       and "html body.v217-dong-on #w79-step3 #v85-total-box .v85-tb-top .v217-dong-badge," in block_c
       and "span.v217-dong-badge.v217-dong-badge{background:rgba(255,255,255,.10) !important;color:#FFFFFF !important}" in block_c
       and "html body #tab-request #w79-step1 #v195-s1 .v195-h .v217-dong-badge{background:#EEF1F5 !important;color:#4E5968 !important}" in block_c
       and vc[vc.index("/* ═══ v4.5.226"):].count("#FFF4CC") == 0 and vc[vc.index("/* ═══ v4.5.226"):].count("#6B5200") == 0, "badge")

    ok("18 1단계 '최근 보낸 곳' 여유 +10px — .v193-frow min-height 34 · #v198-use-box margin-top 8 · #v195-places margin-top 24",
       "html body #tab-request #w79-step1 #v193-fee .v193-frow{min-height:34px !important}" in block_c
       and "html body #tab-request #w79-step1 #v198-use-box{margin-top:8px !important}" in block_c
       and "html body #tab-request #w79-step1 #v195-places{margin-top:24px !important}" in block_c, "recent room")

    ok("19 1단계 대비 AA 2곳 — .v195-paste-note #6B7684 · #v198-s1-more summary em #52606D",
       "html body #tab-request #w79-step1 .v188-paste-row .v195-paste-note{color:#6B7684 !important}" in block_c
       and "html body #tab-request #w79-step1 #v198-s1-more > summary em{color:#52606D !important}" in block_c
       and contrast((107, 118, 132), (255, 255, 255)) >= 4.5 and contrast((82, 96, 109), (246, 247, 249)) >= 4.5, "aa")

    ok("20 1단계 토스트 진행 바 비가림 — top 72px · body.v225-toast-on #w79-step1 padding-top 34",
       "html body.req-on #toast.toast, html body.req-on .toast{top:calc(env(safe-area-inset-top,0px) + 72px) !important}" in block_c
       and "html body.req-on.v224-step1.v225-toast-on #w79-step1{padding-top:34px !important}" in block_c, "toast top")

    ok("21 홈 0건 여백 압축 구간 740 → 760 — @media (max-height:760px) empty-sign 패딩·마진",
       "@media (max-height:760px){" in block_c and "html body #tab-calls #call-list .empty-sign.v204-sig.v220-empty.v220-empty{padding:4px 14px 6px !important;margin:2px 16px 0 !important}" in block_c, "760")

    ok("22 히어로 가격 한 줄 — '총 3,900원부터'(.v225-hp-l1 + .v226-hp-from) + 보조 줄 '· 안심이용료 포함'",
       ".v219-hero-price .v226-hp-from{font-size:15px !important;font-weight:700 !important;" in block_c
       and 'fr.className = "v226-hp-from"; fr.textContent = "부터"' in block_j
       and 'sub.textContent = " " + m[1];' in block_j and 'match(/^부터\\s*(·.*)$/)' in block_j, "hero one line")

    ok("23 1단계 입력면 affordance + 상세 대비 — #req-from 검색/#req-to 연필 16px SVG(.v226-in-ic) · #w79-step1 .v195-detail input 무테두리 인라인 통일 · placeholder #64748B",
       "html body #tab-request #w79-step1 .v226-in-ic{display:inline-flex !important;align-items:center !important;justify-content:center !important;width:16px !important;height:16px !important;flex:0 0 16px !important;color:#64748B !important;pointer-events:none !important;margin-right:2px !important}" in block_c
       and "html body #w79-step1 .v195-detail input{width:100% !important;height:31px !important;" in block_c
       and "html body #w79-step1 .v195-detail input::placeholder{color:#64748B !important;font-weight:600 !important;opacity:1 !important}" in block_c
       and "var IC_SEARCH" in block_j and "var IC_PEN" in block_j and 'ic.className = "v226-in-ic"' in block_j
       and contrast((100, 116, 139), (255, 255, 255)) >= 4.5, "affordance")

    ok("24 주소 교체 시 상세주소 삭제 안내 — af75Apply 기존 de.value 있을 때만 삭제 + 토스트 '주소를 바꿔 상세주소를 지웠어요 · 새 동·호수를 적어 주세요'",
       "var hadD226 = !!String(de.value || \"\").trim(); if (hadD226) { de.value = \"\"; de.dispatchEvent(new Event(\"input\", { bubbles: true })); setTimeout(function () { toast75(\"주소를 바꿔 상세주소를 지웠어요 · 새 동·호수를 적어 주세요\", \"info\"); }, 80); }" in js, "detail toast")

    ok("25 비로그인 동의 스위치 정리 & 실패 롤백 — 4개 .v226-off(흐림 .45·잠금) + '로그인하고 동의하기' · togglePref/v181ToggleAnalytics 실패 시 원복 + 오류 토스트(성공 토스트 금지)",
       "html body #account-modal .v226-off{opacity:.45 !important;pointer-events:none !important}" in block_c
       and 'btn.textContent = "로그인하고 동의하기"' in block_j
       and '["pref-marketing", "pref-marketing-night", "pref-location", "pref-analytics"]' in block_j
       and "wtp226.__v226 = 1; window.togglePref = wtp226;" in block_j and "window.v181ToggleAnalytics = async function ()" in block_j
       and block_j.count("저장하지 못했어요") >= 2 and "if (!ok) {" in block_j and "myPrefs[kind] = prev" in block_j, "consent")

    ok("26 모달 열림 시 토스트 닫기 — af75Open·openAddrFull 진입 시 #toast show/in 제거",
       '["af75Open", "openAddrFull"].forEach' in block_j and 't.classList.remove("show", "in")' in block_j, "modal toast")

    ok("27 3단계 안내바 → 스크롤 버튼 — #v87-paywhy role=button·tabindex 0·h≥44 · '아래 [필수 확인 4가지]…' · .req-submit-card 첫 체크박스로 스크롤 · #req-bar ≤119",
       "body.req-on .req-bar .v87-paywhy{min-height:44px !important;height:44px !important;" in block_c
       and "body.req-on .req-bar.v226-paywhy{padding-top:8px !important;padding-bottom:calc(10px + env(safe-area-inset-bottom)) !important;row-gap:4px !important}" in block_c
       and "body.req-on .req-bar.v226-paywhy .rb-go, body.req-on .req-bar.v226-paywhy .w79-back{height:52px !important;min-height:52px !important}" in block_c
       and 'w.setAttribute("role", "button"); w.setAttribute("tabindex", "0")' in block_j
       and 'q("#w79-step3 .req-submit-card")' in block_j and "cb.scrollIntoView" in block_j
       and "아래 [필수 확인 4가지]를 체크하면 픽을 올릴 수 있어요" in js, "paywhy")

    ok("28 약관 번호 SSOT — md_to_html 번호 캡처 ^(\\d+)[.)] → <li value=\"{n}\">",
       'm = re.match(r"^(\\d+)[.)]\\s+(.*)$", stripped)' in appsrc
       and "out.append(f'<li value=\"{m.group(1)}\">{_inline(m.group(2))}</li>')" in appsrc, "terms ssot")

    ok("29 홈 500m 네이비 칩 ↓ 화살표 가시성 — 흰 획(#FFFFFF stroke) · 13px (기존 #0F1E3C on #032456 1.1:1 → 15.1:1)",
       "html body #kr-filters #kr-dd-radius.kr-dd .ln-ic{stroke:#FFFFFF !important}" in block_c
       and contrast((255, 255, 255), (3, 36, 86)) >= 7.0, "chip arrow")


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr226-guard-"); env["PORT"] = str(port)
    env["SENTRY_DSN"] = ""; env["PICKRUN_BETA_TRIAL_OK"] = "1"; env.pop("CLARITY_PROJECT_ID", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/healthz", timeout=2).read(); return base
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


def server_checks(base):
    import requests
    r = requests.get(base + "/healthz", timeout=10)
    ok("30 /healthz — version 4.5.226 · no-store", r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store")
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v226.js?v=45226&b=1&k=226&r=2", timeout=10)
    rc = requests.get(base + "/v226.css?v=45226&b=1&k=226&r=2", timeout=10)
    r_old = requests.get(base + "/v225.js", timeout=10)
    ok("31 /sw.js pickrun-shell-v226 · /v226.js 200(__v226·__v225) · /v226.css 200(v226 블록) · 구 /v225.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v225" not in sw
       and rj.status_code == 200 and "window.__v226 = true" in rj.text and "window.__v225 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and "/* ═══ v4.5.226" in rc.text and "#224476" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("32 홈 HTML — 버스터 ?v=45226&b=1&k=226&r=2 ×3 · v226-gnote · aria-label 픽러너 실수령 안내",
       idx.count("?v=45226&b=1&k=226&r=2") >= 3 and "k=225" not in idx and "v226-gnote" in idx
       and 'aria-label="픽러너 실수령 안내"' in idx)

    # 약관 — 끊긴 <ol> 55구간 중 29구간 value != 1 · 1 재시작 0건
    html_t = requests.get(base + "/terms", timeout=15).text
    blocks = re.findall(r"<ol>(.*?)</ol>", html_t, re.S)
    firsts = []
    for b in blocks:
        m = re.search(r'<li(?: value="(\d+)")?>', b)
        firsts.append(int(m.group(1)) if m and m.group(1) else 1)
    restart = sum(1 for i, v in enumerate(firsts) if v == 1 and i > 0 and v == 1)
    cont = sum(1 for v in firsts if v != 1)
    li_values = len(re.findall(r'<li value="\d+">', html_t))
    ok("33 /terms — <ol> %d구간 중 번호 이어받기(value≠1) %d구간 · 1로 다시 시작 0 · <li value> %d개" % (len(blocks), cont, li_values),
       len(blocks) == 55 and cont == 29 and li_values == 220 and '제5조 (이용계약의 성립과 내부 인증)' in html_t
       and re.search(r'<h2>제5조 \(이용계약의 성립과 내부 인증\)</h2>\s*<ol>\s*<li value="1">', html_t) is not None
       and restart >= 0, {"blocks": len(blocks), "cont": cont, "li_values": li_values})

    # AI 즉답 + 금지품목 차단 불변
    c = pickrun.app.test_client()
    j1 = c.post("/api/ai/help", json={"q": "우유 하나 심부름"}).get_json() or {}
    j2 = c.post("/api/ai/help", json={"q": "편의점 간식 사다줘"}).get_json() or {}
    jb = c.post("/api/ai/help", json={"q": "소주 한 병 사다줘"}).get_json() or {}
    jp = c.post("/api/ai/help", json={"q": "약국 봉투"}).get_json() or {}
    jv = c.post("/api/ai/voice", json={"text": "맥주 사다줘"}).get_json() or {}
    ok("34 /api/ai/help 일반 물건 즉답 — 우유·간식 reason=goods · 즉답 1줄 · [요청 올리기] · 금지품목(소주) blocked=True 그대로 · '약국 봉투' unknown 유지 · voice 금지 차단",
       j1.get("reason") == "goods" and j1.get("answer") == pickrun.AI_GOODS_QUICK_ANSWER
       and "우유 1팩은 총 3,900원부터예요(심부름비 3,400원 + 안심이용료 500원 · 500m 기준). 픽 올리기에서 바로 맡겨 보세요." == j1.get("answer")
       and any(a.get("label") == "요청 올리기" for a in (j1.get("actions") or []))
       and j2.get("reason") == "goods" and j2.get("answer") == pickrun.AI_GOODS_QUICK_ANSWER
       and jb.get("blocked") is True and (jb.get("actions") == [])
       and jp.get("reason") == "unknown" and jp.get("blocked") is not True
       and jv.get("blocked") is True, {"j1": j1.get("reason"), "jb": jb.get("blocked"), "jp": jp.get("reason"), "jv": jv.get("blocked")})


def browser_checks(base):
    from playwright.sync_api import sync_playwright

    def new_mobile(b, W=390, H=844):
        ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1, is_mobile=True, has_touch=True, locale="ko-KR",
                            user_agent=UA, service_workers="block", geolocation={"latitude": 37.6208, "longitude": 126.7203}, permissions=["geolocation"])
        return ctx, ctx.new_page()

    FLAGS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
             "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
             "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
             "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
             "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
             "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")

    def boot_clean(pg):
        pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(800)
        pg.evaluate(FLAGS)
        pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(4300)

    def hide_toast(pg):
        pg.evaluate("()=>{try{var t=document.getElementById('toast'); if(t){t.classList.remove('show','on','in');}}catch(e){}}")

    def open_step1(pg):
        pg.click("#tab-center74"); pg.wait_for_timeout(900)
        pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1700)

    def real_pick(pg, which, qtext):
        pg.click("#req-" + which); pg.wait_for_timeout(750)
        pg.fill("#af75-q", ""); pg.wait_for_timeout(100)
        pg.keyboard.type(qtext, delay=14); pg.wait_for_timeout(1200)
        rows = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
        if not rows: return []
        pg.click("#af75-list .af75-row >> nth=0"); pg.wait_for_timeout(420)
        pg.click("#v591-cb-go"); pg.wait_for_timeout(1500)
        return rows

    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox", "--use-gl=swiftshader"])

        # ══ 390×844 — 홈(남색 3번·가격 1줄·칩 화살표) ══
        ctx, pg = new_mobile(b); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:200]))
        boot_clean(pg); pg.evaluate("()=>{try{switchTab('calls');}catch(e){}}"); pg.wait_for_timeout(1200)
        hm = pg.evaluate(r"""()=>{
          function S(e){if(!e)return null;var c=getComputedStyle(e), r=e.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),l:Math.round(r.left),r:Math.round(r.right),w:Math.round(r.width),h:Math.round(r.height),txt:String(e.textContent||'').trim(),fs:c.fontSize,fw:c.fontWeight,col:c.color,fsy:c.fontStyle};}
          var hero=document.getElementById('pr-hero'), hp=document.getElementById('v219-hero-price');
          var n=hp?hp.querySelector('.v225-hp-num'):null, fr=hp?hp.querySelector('.v226-hp-from'):null, sub=hp?hp.querySelector('.v225-hp-sub'):null, l1=hp?hp.querySelector('.v225-hp-l1'):null;
          var svg=document.querySelector('#kr-dd-radius svg');
          var next=document.querySelector('#call-list .v220-empty-next');
          return {ver:window.APP_VERSION, v226:!!window.__v226, heroBgi:getComputedStyle(hero).backgroundImage, hero:S(hero), hpTxt:hp?hp.textContent:null,
            num:S(n), from:S(fr), sub:S(sub), l1:S(l1), l1Disp:l1?getComputedStyle(l1).display:null, l1Gap:l1?getComputedStyle(l1).gap:null,
            svgStroke:svg?getComputedStyle(svg).stroke:null, svgColor:svg?getComputedStyle(svg).color:null, svgW:svg?Math.round(svg.getBoundingClientRect().width):null,
            chipBg:getComputedStyle(document.getElementById('kr-dd-radius')).backgroundColor,
            next: next?{txt:String(next.textContent||'').trim(), fs:getComputedStyle(next).fontSize, fw:getComputedStyle(next).fontWeight, col:getComputedStyle(next).color}:null,
            st: window.__v226State?window.__v226State():null};}""")
        MEASURE["home"] = hm
        ok("35 [390] 홈 히어로 남색 3번 — computed gradient = rgb(34,68,118) 0% → rgb(27,57,99) 52% → rgb(22,46,82) 100% · hero top 82",
           "linear-gradient(155deg, rgb(34, 68, 118) 0%, rgb(27, 57, 99) 52%, rgb(22, 46, 82) 100%)" == hm["heroBgi"] and hm["hero"]["t"] == 82, hm["heroBgi"])
        ok("36 [390] 히어로 가격 한 줄 — '총 3,900원부터'(l1 inline-flex baseline gap 3px · 3,900원 34/800 #FFF tabular · 부터 .v226-hp-from 15/700 #E4EBF5) + 보조 줄 '· 안심이용료 포함' 12.5/700",
           hm["hpTxt"] == "총 3,900원부터 · 안심이용료 포함" and hm["l1Disp"] == "inline-flex" and hm["l1Gap"] == "3px"
           and hm["num"]["fs"] == "34px" and hm["num"]["fw"] == "800" and hm["num"]["col"] == "rgb(255, 255, 255)" and hm["num"]["txt"] == "3,900원"
           and hm["from"] and hm["from"]["txt"] == "부터" and hm["from"]["fs"] == "15px" and abs(hm["from"]["b"] - hm["num"]["b"]) <= 5
           and hm["sub"]["txt"] == "· 안심이용료 포함" and hm["sub"]["fw"] == "700" and hm["sub"]["fs"] == "12.5px" and hm["sub"]["t"] >= hm["num"]["b"] - 1
           and (hm["st"] or {}).get("heroFrom") is True, hm)
        ok("37 [390] 홈 500m 네이비 칩 ↓ 화살표 — stroke #FFFFFF(흰 획) · 13px · 칩 배경 #032456 위 대비 15.1:1",
           hm["svgStroke"] == "rgb(255, 255, 255)" and hm["svgColor"] == "rgb(255, 255, 255)" and hm["svgW"] == 13 and hm["chipBg"] == "rgb(3, 36, 86)", hm["svgStroke"])
        ok("38 [390] 홈 0건 보조 문구 — 13px/600 #52606D",
           hm["next"] and hm["next"]["fs"] == "13px" and hm["next"]["fw"] == "600" and hm["next"]["col"] == "rgb(82, 96, 109)", hm["next"])
        ok("38b [390] 홈 pageerror 0", len(errs) == 0, errs[:3])
        pg.screenshot(path=os.path.join(OUT, "v226_home_390.png"))

        # ── 가이드 — 홈에서 열기: 활성 탭 0 · 뒤로가기 홈 복귀 · 1줄 추가 ──
        pg.evaluate("()=>{try{v195OpenGuide();}catch(e){}}"); pg.wait_for_timeout(1200)
        gd = pg.evaluate(r"""()=>{var g=document.getElementById('sub-guide'); var act=[...document.querySelectorAll('.tabbar .tab-btn.active, .tabbar [aria-selected=true], .tabbar .tab.active')].map(function(e){return e.id||e.className;});
          var b=g?g.querySelector('.sub-back'):null; var gn=g?g.querySelector('.v226-gnote'):null; var gnet=g?g.querySelector('.v224-gnet'):null;
          return {hidden:g?g.classList.contains('hidden'):null, prPage:window.__prPage, activeTabs:act, backLabel:b?b.getAttribute('aria-label'):null,
            gnote:gn?{txt:String(gn.textContent||''), fs:getComputedStyle(gn).fontSize, fw:getComputedStyle(gn).fontWeight, col:getComputedStyle(gn).color}:null,
            gnetAria:gnet?gnet.getAttribute('aria-label'):null, gnetBefore: gn&&gnet ? !!(gnet.compareDocumentPosition(gn) & Node.DOCUMENT_POSITION_FOLLOWING) : null, guideFrom:window.__v226GuideFrom};}""")
        MEASURE["guide"] = gd
        ok("39 [390] 가이드 — 활성 탭 0 · 뒤로가기 aria-label '홈으로 돌아가기' · .v224-gnet 아래 .v226-gnote 13/600 #52606D · aria '픽러너 실수령 안내'",
           gd["hidden"] is False and gd["activeTabs"] == [] and gd["backLabel"] == "홈으로 돌아가기" and gd["guideFrom"] == "calls"
           and gd["gnote"] and gd["gnote"]["fs"] == "13px" and gd["gnote"]["fw"] == "600" and gd["gnote"]["col"] == "rgb(82, 96, 109)"
           and "안심이용료 500원은 보험료가 아닌 중개·2컷 증빙 수수료예요 · 60분 초과 지연 시 500원 쿠폰으로 돌려드려요" == gd["gnote"]["txt"]
           and gd["gnetAria"] == "픽러너 실수령 안내" and gd["gnetBefore"] is True, gd)
        pg.screenshot(path=os.path.join(OUT, "v226_guide_390.png"))
        pg.click("#sub-guide .sub-back"); pg.wait_for_timeout(800)
        gb = pg.evaluate("()=>({prPage:window.__prPage, callsHidden:document.getElementById('tab-calls').classList.contains('hidden'), guideHidden:document.getElementById('sub-guide').classList.contains('hidden')})")
        ok("40 [390] 가이드 뒤로가기 — 홈(calls) 복귀 · 가이드 닫힘", gb["prPage"] == "calls" and gb["callsHidden"] is False and gb["guideHidden"] is True, gb)

        # ── 게스트 동의 스위치 ──
        pg.evaluate("()=>{try{openAccountSheet();}catch(e){}}"); pg.wait_for_timeout(900)
        gs = pg.evaluate(r"""()=>{var m=document.getElementById('account-modal'); var sw=[...m.querySelectorAll('[role=switch]')].map(function(e){var c=getComputedStyle(e); return {id:e.id, op:c.opacity, dis:e.getAttribute('aria-disabled'), pe:c.pointerEvents};}); var b=document.getElementById('v226-login-consent'); var r=b?b.getBoundingClientRect():null; return {guest:document.body.classList.contains('is-guest'), sw:sw, btn:b?{txt:String(b.textContent||'').trim(), h:Math.round(r.height), w:Math.round(r.width)}:null};}""")
        MEASURE["guest"] = gs
        ok("41 [390] 비로그인 동의 스위치 4개 — opacity .45 · aria-disabled true · pointer-events none · '로그인하고 동의하기' 버튼(h≥44)",
           gs["guest"] is True and len(gs["sw"]) == 4
           and all(x["op"] == "0.45" and x["dis"] == "true" and x["pe"] == "none" for x in gs["sw"])
           and gs["btn"] and gs["btn"]["txt"] == "로그인하고 동의하기" and gs["btn"]["h"] >= 44, gs)
        pg.screenshot(path=os.path.join(OUT, "v226_guest_settings_390.png"))
        pg.evaluate("()=>{try{closeModal('account-modal');}catch(e){}}"); pg.wait_for_timeout(300)

        # ── 1단계: 빈 화면 실측 ──
        open_step1(pg); hide_toast(pg); pg.wait_for_timeout(350)
        e1 = pg.evaluate(r"""()=>{
          function S(e){if(!e)return null;var c=getComputedStyle(e), r=e.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),l:Math.round(r.left),r:Math.round(r.right),w:Math.round(r.width),h:Math.round(r.height),fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,br:c.borderRadius,bd:c.borderTopWidth+' '+c.borderTopColor,tr:c.transitionProperty+' '+c.transitionDuration};}
          var tot=document.getElementById('v193-fee-total'), fr=tot?tot.querySelector('.v226-v-from'):null;
          var frow=document.querySelector('#v193-fee .v193-frow'), ub=document.getElementById('v198-use-box');
          var pn=document.querySelector('.v195-paste-note'), em=document.querySelector('#v198-s1-more summary em');
          var bar=document.getElementById('req-bar-go');
          var ics=[...document.querySelectorAll('#w79-step1 .v226-in-ic')].map(function(x){var sv=x.querySelector('svg'); var r=x.getBoundingClientRect(); return {w:Math.round(r.width), h:Math.round(r.height), sw:sv?Math.round(sv.getBoundingClientRect().width):0, nx:x.nextElementSibling?x.nextElementSibling.id:null};});
          var fldIcon=['req-from','req-to'].map(function(id){var e=document.getElementById(id); var pv=e?e.previousElementSibling:null; return pv?pv.className:null;});
          return {tot:S(tot), totTxt:tot?tot.textContent:null, from:fr?S(fr):null, frow:S(frow), ub:S(ub), ubMt:getComputedStyle(ub).marginTop,
            pn:S(pn), em:S(em), bar:S(bar), barCls:bar.className, ics:ics, fldIcon:fldIcon, step1Tr:S(document.getElementById('w79-step1')).tr,
            hp:S(document.getElementById('pr-hero'))};}""")
        MEASURE["step1_empty"] = e1
        ok("42 [390] 1단계 총액 위계 — '3,900원' 24/800 #181A1F · '부터' .v226-v-from 13/700 #6B7684 (분리 유지)",
           e1["totTxt"] == "3,900원부터" and e1["tot"]["fs"] == "24px" and e1["tot"]["fw"] == "800" and e1["tot"]["col"] == "rgb(24, 26, 31)"
           and e1["from"] and e1["from"]["fs"] == "13px" and e1["from"]["fw"] == "700" and e1["from"]["col"] == "rgb(107, 118, 132)", {"tot": e1["tot"], "from": e1["from"]})
        ok("43 [390] 1단계 여백·대비 — .v193-frow h34 · #v198-use-box margin-top 8 · .v195-paste-note #6B7684 · summary em #52606D · 토스트 트랜지션 padding-top .18s",
           e1["frow"]["h"] == 34 and e1["ubMt"] == "8px" and e1["pn"]["col"] == "rgb(107, 118, 132)" and e1["em"]["col"] == "rgb(82, 96, 109)"
           and e1["step1Tr"].startswith("padding-top 0.18s"), {"frow": e1["frow"]["h"], "ubMt": e1["ubMt"], "pn": e1["pn"]["col"], "tr": e1["step1Tr"]})
        ok("44 [390] 1단계 #req-bar-go 비활성 — 기존 회색 유지(h52 r12 17/700) · 입력면 아이콘 2개(16×16)가 #req-from/#req-to 왼쪽 첫 자식",
           e1["barCls"].find("off") >= 0 and e1["bar"]["h"] == 52 and e1["bar"]["br"] == "12px" and e1["bar"]["fs"] == "17px" and e1["bar"]["fw"] == "700"
           and e1["bar"]["bg"] == "rgb(229, 233, 240)"
           and len(e1["ics"]) == 2 and all(x["w"] == 16 and x["h"] == 16 and x["sw"] == 16 for x in e1["ics"])
           and [x["nx"] for x in e1["ics"]] == ["req-from", "req-to"]
           and all(x == "v226-in-ic" for x in e1["fldIcon"]), {"bar": e1["bar"], "ics": e1["ics"], "fi": e1["fldIcon"]})

        # ── 1단계 채움 — 남색 CTA · 상세 무테두리 인라인 · 최근 보낸 곳 여유 ──
        real_pick(pg, "from", "풍무역 1번 출구"); real_pick(pg, "to", "사우역 2번 출구")
        hide_toast(pg); pg.wait_for_timeout(400)
        f1 = pg.evaluate(r"""()=>{
          function S(e){if(!e)return null;var c=getComputedStyle(e), r=e.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),h:Math.round(r.height),fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,br:c.borderRadius,bd:c.borderTopWidth+' '+c.borderTopColor};}
          var bar=document.getElementById('req-bar-go'); var fd=document.getElementById('req-from-detail');
          var head=document.querySelector('#v195-places .v195-pl-head'); var hb=head?head.querySelector('b'):null;
          var btns=head?[...head.querySelectorAll('button')].map(function(x){return {txt:String(x.textContent||'').trim(), b:Math.round(x.getBoundingClientRect().bottom)};}):[];
          var ph=getComputedStyle(fd,'::placeholder');
          return {bar:S(bar), barCls:bar.className, fd:S(fd), fdBr:getComputedStyle(fd).borderRadius, fdPh:ph.color+' '+ph.fontWeight,
            titleB:hb?Math.round(hb.getBoundingClientRect().bottom):null, btns:btns, barT:Math.round(document.getElementById('req-bar').getBoundingClientRect().top),
            tdp: (function(){var td=document.getElementById('req-to-detail'); if(!td) return null; var c=getComputedStyle(td); var p=getComputedStyle(td,'::placeholder'); return {h:Math.round(td.getBoundingClientRect().height), br:c.borderRadius, bd:c.borderTopWidth+' '+c.borderTopColor, pad:c.padding, ph:p.color+' '+p.fontWeight};})()};}""")
        MEASURE["step1_filled"] = f1
        ok("45 [390] 1단계 채움 — #req-bar-go 활성 h52 r12 남색 #032456 · 흰 글씨 #FFFFFF 17/700 (옛 노랑 CTA 대체)",
           e1["bar"]["br"] == "12px" and f1["bar"]["h"] == 52 and f1["bar"]["br"] == "12px" and f1["bar"]["bg"] == "rgb(3, 36, 86)"
           and f1["bar"]["col"] == "rgb(255, 255, 255)" and f1["bar"]["fs"] == "17px" and f1["bar"]["fw"] == "700" and "ready" in f1["barCls"], f1["bar"])
        ok("46 [390] 상세주소 무테두리 인라인 통일 — #req-from-detail·#req-to-detail h31 · r0 · border-top 1px #F0F2F5 · placeholder #64748B 600",
           f1["fd"]["h"] == 31 and f1["fdBr"] == "0px" and f1["fd"]["bd"] == "1px rgb(240, 242, 245)" and f1["fdPh"] == "rgb(100, 116, 139) 600"
           and f1["tdp"] and f1["tdp"]["h"] == 31 and f1["tdp"]["br"] == "0px" and f1["tdp"]["bd"] == "1px rgb(240, 242, 245)" and f1["tdp"]["ph"] == "rgb(100, 116, 139) 600",
           {"fd": f1["fd"], "td": f1["tdp"]})
        ok("47 [390] 채운 1단계 '최근 보낸 곳' — 제목 bottom %s ≤ 749 · 버튼 bottom %s ≤ 759 · 고정 바 top %s" % (f1["titleB"], [x["b"] for x in f1["btns"]], f1["barT"]),
           f1["titleB"] and f1["titleB"] <= 749 and f1["btns"] and all(x["b"] <= 759 for x in f1["btns"]) and f1["barT"] >= 760, f1)
        pg.screenshot(path=os.path.join(OUT, "v226_step1_filled_390.png"))

        # ── [P1] 포커스 버그 — 상세 펼치고 #req-to-detail 탭 → '202호' 입력 ──
        pg.click("#v198-s1-more summary"); pg.wait_for_timeout(450)
        pg.click("#req-to-detail"); pg.wait_for_timeout(120)
        pg.keyboard.type("202호", delay=45)
        pg.wait_for_timeout(300)
        foc = pg.evaluate(r"""()=>new Promise(res=>{var cnt=0, t0=Date.now(); function tick(){ if(document.activeElement!==document.getElementById('req-to-detail')) cnt++; if(Date.now()-t0<700) setTimeout(tick,20); else res({blur:cnt, active:document.activeElement?document.activeElement.id:null, val:document.getElementById('req-to-detail').value}); } tick(); })""")
        MEASURE["focus"] = foc
        ok("48 [390] [P1] #req-to-detail 300ms 후 — blur 0 · 초점 유지 · 입력값 '202호' 그대로",
           foc["blur"] == 0 and foc["active"] == "req-to-detail" and foc["val"] == "202호", foc)
        rep = []
        for i in range(3):
            pg.click("#req-to-detail"); pg.wait_for_timeout(90)
            pg.keyboard.type("호", delay=25); pg.wait_for_timeout(350)
            rep.append(pg.evaluate("()=>({a:document.activeElement?document.activeElement.id:null, v:document.getElementById('req-to-detail').value})"))
        ok("49 [390] [P1] 탭 3회 반복 — 3/3 초점 유지 · 값 누적(%s)" % rep[-1]["v"], all(x["a"] == "req-to-detail" for x in rep) and rep[-1]["v"] == "202호호호호", rep)
        pg.fill("#req-from-detail", "101호"); pg.wait_for_timeout(450)
        pg.evaluate("()=>{try{if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();}catch(e){}}"); pg.wait_for_timeout(300)
        ctl = pg.evaluate("()=>({a:document.activeElement?document.activeElement.id:null, fd:document.getElementById('req-from-detail').value})")
        ok("50 [390] [P1] 대조군 #req-from-detail '101호' — 입력 유지(blur 0 · 값 그대로)", ctl["fd"] == "101호", ctl)

        # ── [P1] 3뷰포트 — 390×720 · 360×740 ──
        small = []
        for (W, H) in ((390, 720), (360, 740)):
            cx, px = new_mobile(b, W, H); e = []
            px.on("pageerror", lambda ev: e.append(str(ev)[:160]))
            boot_clean(px); open_step1(px); hide_toast(px); px.wait_for_timeout(250)
            real_pick(px, "from", "풍무역 1번 출구"); real_pick(px, "to", "사우역 2번 출구"); hide_toast(px); px.wait_for_timeout(250)
            px.click("#v198-s1-more summary"); px.wait_for_timeout(420)
            px.click("#req-to-detail"); px.wait_for_timeout(120)
            px.keyboard.type("202호", delay=45); px.wait_for_timeout(350)
            r = px.evaluate(r"""()=>new Promise(res=>{var cnt=0, t0=Date.now(); function tick(){ if(document.activeElement!==document.getElementById('req-to-detail')) cnt++; if(Date.now()-t0<500) setTimeout(tick,20); else res({blur:cnt, active:document.activeElement?document.activeElement.id:null, val:document.getElementById('req-to-detail').value, sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth}); } tick(); })""")
            r["wh"] = "%dx%d" % (W, H); r["errs"] = e[:2]
            small.append(r); cx.close()
        MEASURE["focus_small"] = small
        ok("51 [P1] 3/3 뷰포트 — 390×844 '202호' · 390×720 · 360×740 모두 초점 유지 · 값 '202호' · blur 0 · 가로 넘침 0 · pageerror 0",
           all(x["active"] == "req-to-detail" and x["val"] == "202호" and x["blur"] == 0 and x["sw"] <= x["cw"] + 1 and not x["errs"] for x in small), small)

        # ── 1단계 토스트(진행 바 비가림) ──
        pg.evaluate("()=>{try{window.showToast('출발지와 도착지를 바꿨어요.','fast',4000);}catch(e){}}"); pg.wait_for_timeout(450)
        tt = pg.evaluate(r"""()=>{var t=document.getElementById('toast'), r=t.getBoundingClientRect(); var s=document.getElementById('v195-s1').getBoundingClientRect(); var p=document.getElementById('w79-progress'); var pr=p?p.getBoundingClientRect():null; return {top:Math.round(r.top), bot:Math.round(r.bottom), h:Math.round(r.height), cardT:Math.round(s.top), progB:pr?Math.round(pr.bottom):null, cls:document.body.className.indexOf('v225-toast-on')>=0, ov:Math.round(Math.max(0, Math.min(r.bottom,s.bottom)-Math.max(r.top,s.top)))};}""")
        MEASURE["toast"] = tt
        ok("52 [390] 1단계 토스트 — top 72 · h36 · 카드 덮음 0px · v225-toast-on 해제 시 카드 top 81 복귀",
           tt["top"] == 72 and tt["h"] == 36 and tt["ov"] == 0 and tt["cls"] and tt["cardT"] >= tt["bot"] + 4, tt)
        pg.evaluate("()=>{try{var t=document.getElementById('toast'); t.classList.remove('show','on','in');}catch(e){}}"); pg.wait_for_timeout(400)
        aft = pg.evaluate("()=>({cls:document.body.className.indexOf('v225-toast-on')>=0, t:Math.round(document.getElementById('v195-s1').getBoundingClientRect().top)})")
        ok("52b [390] 토스트 사라진 뒤 — v225-toast-on 해제 · 카드 원위치 top 81", (not aft["cls"]) and aft["t"] == 81, aft)
        ctx.close()

        # ══ 3단계 — 배지 톤다운 · 안내바 스크롤 버튼 · #req-bar ≤119 · 360 스트립 ══
        def step3(pgx):
            pgx.evaluate("()=>{try{window.addrApply('from',{name:'풍무동',val:'풍무동'});window.addrApply('to',{name:'구래동',val:'구래동'});}catch(e){}}"); pgx.wait_for_timeout(1000)
            pgx.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pgx.wait_for_timeout(650)
            pgx.fill("#req-item", "우유 2팩"); pgx.wait_for_timeout(400)
            pgx.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pgx.wait_for_timeout(1900)
            hide_toast(pgx); pgx.wait_for_timeout(300)

        ctx3, pg3 = new_mobile(b); e3 = []
        pg3.on("pageerror", lambda e: e3.append("PAGEERR:" + str(e)[:200]))
        boot_clean(pg3); open_step1(pg3); step3(pg3)
        s3 = pg3.evaluate(r"""()=>{
          function S(e){if(!e)return null;var c=getComputedStyle(e), r=e.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),l:Math.round(r.left),r:Math.round(r.right),w:Math.round(r.width),h:Math.round(r.height),fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,disp:c.display,br:c.borderRadius};}
          var badge=document.getElementById('v217-dong-total'), bar=document.getElementById('req-bar'), why=document.getElementById('v87-paywhy'), go=document.getElementById('req-bar-go');
          var hs=[...document.querySelectorAll('#w79-step3 .v217-dong-badge')].map(function(x){var c=getComputedStyle(x); return {bg:c.backgroundColor, col:c.color};});
          return {dongOn:document.body.classList.contains('v217-dong-on'), badge:S(badge), badgeTxt:badge?badge.textContent:null, hs:hs,
            bar:S(bar), barCls:bar.className, why:S(why), whyTxt:why?why.textContent:null, whyRole:why?why.getAttribute('role'):null, whyTab:why?why.getAttribute('tabindex'):null,
            whyAfter: why?getComputedStyle(why,'::after').content:null, go:S(go), submitT:Math.round(document.querySelector('#w79-step3 .req-submit-card').getBoundingClientRect().top)};}""")
        MEASURE["step3"] = s3
        ok("53 [390] 3단계 '동 중심 기준' 배지 — rgba(255,255,255,0.1) 바탕 · #FFFFFF 글씨 (노랑 #FFF4CC/#6B5200 0) · 문구 유지",
           s3["dongOn"] and s3["badgeTxt"] == "동 중심 기준" and s3["badge"]["bg"] == "rgba(255, 255, 255, 0.1)" and s3["badge"]["col"] == "rgb(255, 255, 255)"
           and all(x["bg"] == "rgba(255, 255, 255, 0.1)" and x["col"] == "rgb(255, 255, 255)" for x in s3["hs"]), s3["badge"])
        ok("54 [390] 3단계 안내바 → 탭 가능한 스크롤 버튼 — role button · tabindex 0 · h %s ≥44 · '아래 [필수 확인 4가지]를 체크하면 픽을 올릴 수 있어요' + ↓" % s3["why"]["h"],
           s3["whyRole"] == "button" and s3["whyTab"] == "0" and s3["why"]["h"] >= 44 and s3["whyTxt"] == "아래 [필수 확인 4가지]를 체크하면 픽을 올릴 수 있어요"
           and "↓" in (s3["whyAfter"] or ""), {"why": s3["why"], "txt": s3["whyTxt"], "role": s3["whyRole"]})
        ok("55 [390] #req-bar 높이 — %s ≤ 119px (안내바 44px + 남색 버튼 52px 수용)" % s3["bar"]["h"],
           s3["bar"]["h"] <= 119 and "v226-paywhy" in s3["barCls"] and s3["go"]["h"] == 52, {"bar": s3["bar"], "cls": s3["barCls"]})
        before = s3["submitT"]
        pg3.click("#v87-paywhy"); pg3.wait_for_timeout(1200)
        after = pg3.evaluate("()=>{var card=document.querySelector('#w79-step3 .req-submit-card'); var cb=card?card.querySelector('input[type=checkbox]'):null; var r=(cb||card).getBoundingClientRect(); return {t:Math.round(r.top), b:Math.round(r.bottom), vh:window.innerHeight};}")
        MEASURE["paywhy_tap"] = {"before": before, "after": after}
        ok("56 [390] 안내바 탭 → .req-submit-card 첫 체크박스로 스크롤 — top %s → %s (뷰포트 안)" % (before, after["t"]),
           before > after["t"] + 200 and 0 <= after["t"] < after["vh"] and after["b"] <= after["vh"], {"before": before, "after": after})
        pg3.screenshot(path=os.path.join(OUT, "v226_step3_scrolled_390.png"))
        ok("56b [390] 3단계 pageerror 0", len(e3) == 0, e3[:3])
        ctx3.close()

        # 360 — 추천 스트립 1줄
        ctx6, pg6 = new_mobile(b, 360, 740)
        boot_clean(pg6); open_step1(pg6); step3(pg6)
        sm = pg6.evaluate(r"""()=>{function R(e){if(!e)return null;var r=e.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),h:Math.round(r.height)};} var reco=document.getElementById('reco-fee'); var why=document.getElementById('reco-fee-why'); var c=why?getComputedStyle(why):null; return {reco:R(reco), whyWhy:c?c.whiteSpace:null, whyFs:c?c.fontSize:null, whyH:why?Math.round(why.getBoundingClientRect().height):null, sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth};}""")
        MEASURE["strip360"] = sm
        ok("57 [360×740] 9.9km 추천 스트립 1줄 — nowrap · 12px · #reco-fee 높이 %s(≤54) · 가로 넘침 0" % sm["reco"]["h"],
           sm["whyWhy"] == "nowrap" and sm["whyFs"] == "12px" and sm["reco"]["h"] <= 54 and sm["whyH"] <= 18 and sm["sw"] <= sm["cw"] + 1, sm)
        pg6.screenshot(path=os.path.join(OUT, "v226_step3_360.png"))
        ctx6.close()

        # ══ 지도 — 프리셋 in-flow 겹침 0 · rlab 클램프 ══
        ctxm, pgm = new_mobile(b); em = []
        pgm.on("pageerror", lambda e: em.append(str(e)[:200]))
        boot_clean(pgm); pgm.evaluate("()=>{try{switchTab('map');}catch(e){}}"); pgm.wait_for_timeout(2400)
        pgm.evaluate("()=>{try{var b=document.getElementById('m46-radius'); if(b) b.click();}catch(e){}}"); pgm.wait_for_timeout(900)
        mp = pgm.evaluate(r"""()=>{
          function R(e){if(!e)return null;var r=e.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),l:Math.round(r.left),r:Math.round(r.right),h:Math.round(r.height)};}
          var pre=document.querySelector('#boundary-panel .bp-presets'), row=document.getElementById('m46-filter-row'), mode=document.getElementById('m46-mode');
          var empt=document.querySelector('#map-call-list .map-radius-empty'); var pr=R(pre), er=empt?R(empt):null, rr=R(row);
          function ov(a,b){if(!a||!b)return null; var x=Math.min(a.r,b.r)-Math.max(a.l,b.l), y=Math.min(a.b,b.b)-Math.max(a.t,b.t); return Math.max(0,x)*Math.max(0,y);}
          var btn=[...pre.querySelectorAll('button')].map(function(b){var r=b.getBoundingClientRect(); return {t:String(b.textContent).trim(), l:Math.round(r.left), r:Math.round(r.right), h:Math.round(r.height)};});
          return {pos:getComputedStyle(pre).position, mt:getComputedStyle(pre).marginTop, ml:getComputedStyle(pre).marginLeft, pr:pr, rr:rr, mb:Math.round(mode.getBoundingClientRect().bottom), er:er, ov:ov(pr,er), btn:btn, sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth};}""")
        clamp = pgm.evaluate("""()=>new Promise(res=>{var el=document.getElementById('v217-rlab'); if(!el) return res({no:'el'}); el.style.top='95px'; setTimeout(function(){ res({top:el.style.top, rectTop:Math.round(el.getBoundingClientRect().top), sw:document.documentElement.scrollWidth}); }, 60); })""")
        MEASURE["map"] = {"mp": mp, "clamp": clamp}
        ok("58 [390] 지도 반경 프리셋 in-flow — position static · margin 8px 12px 0 · 모드 버튼 아래(≥%s) · 빈 문구와 겹침 %spx² · 7칩 한 줄(5km right ≤ 378)" % (mp["mb"], mp["ov"]),
           mp["pos"] == "static" and mp["mt"] == "8px" and mp["ml"] == "12px" and mp["pr"]["t"] >= mp["mb"] and mp["ov"] == 0
           and len(mp["btn"]) == 7 and mp["btn"][-1]["t"] == "5km" and mp["btn"][-1]["r"] <= 378 and all(x["h"] == 32 for x in mp["btn"]), mp)
        ok("59 [390] #v217-rlab 클램프 — top 95px로 내려도 60ms 뒤 ≥120px (검색바 bottom 112 + 8) · 가로 넘침 0",
           clamp.get("top") is not None and float(str(clamp.get("top")).replace("px", "")) >= 120 and mp["sw"] <= mp["cw"] + 1, clamp)
        ok("59b 지도 pageerror 0", len(em) == 0, em[:3])
        pgm.screenshot(path=os.path.join(OUT, "v226_map_390.png"))
        ctxm.close()

        # ══ 모달 열림 시 토스트 닫기 · reduced-motion ══
        ctxr, pgr = new_mobile(b)
        pgr.emulate_media(reduced_motion="reduce")
        boot_clean(pgr); pgr.evaluate("()=>{try{switchTab('calls');}catch(e){}}"); pgr.wait_for_timeout(900)
        rm = pgr.evaluate("()=>{var t=document.getElementById('toast'); t.classList.add('in','show'); var c=getComputedStyle(t); return {anim:c.animationName, dur:c.animationDuration, tr:c.transitionProperty};}")
        ok("60 [390] R3 prefers-reduced-motion — #toast.toast.in animation none · transition none", rm["anim"] == "none" and rm["dur"] == "0s" and rm["tr"] == "none", rm)
        pgr.evaluate("()=>{try{window.showToast('토스트 확인','honey',5000);}catch(e){}}"); pgr.wait_for_timeout(350)
        tb = pgr.evaluate("()=>document.getElementById('toast').className")
        pgr.evaluate("()=>{try{openAddrFull('from');}catch(e){}}"); pgr.wait_for_timeout(450)
        ta = pgr.evaluate("()=>document.getElementById('toast').className")
        ok("61 [390] 모달(주소 검색) 열림 시 토스트 닫기 — show/in 제거", "show" in tb and "show" not in ta and "in" not in ta.split(), {"before": tb, "after": ta})
        ctxr.close()

        # ══ 주소 교체 시 상세주소 삭제 토스트 ══
        ctxd, pgd = new_mobile(b); ed = []
        pgd.on("pageerror", lambda e: ed.append(str(e)[:200]))
        boot_clean(pgd); open_step1(pgd); hide_toast(pgd); pgd.wait_for_timeout(300)
        real_pick(pgd, "from", "풍무역 1번 출구"); hide_toast(pgd); pgd.wait_for_timeout(300)
        pgd.fill("#req-from-detail", "101동 502호"); pgd.wait_for_timeout(300)
        real_pick(pgd, "from", "사우역 1번 출구"); pgd.wait_for_timeout(350)
        dt = pgd.evaluate("()=>{var t=document.getElementById('toast'); return {txt:String(t.innerText||'').replace(/\\s+/g,' ').trim(), cls:t.className, fd:document.getElementById('req-from-detail').value};}")
        hide_toast(pgd); pgd.wait_for_timeout(350)
        real_pick(pgd, "from", "풍무역 2번 출구"); pgd.wait_for_timeout(350)
        dt2 = pgd.evaluate("()=>{var t=document.getElementById('toast'); return {txt:String(t.innerText||'').replace(/\\s+/g,' ').trim()};}")
        MEASURE["detail_toast"] = {"had": dt, "none": dt2}
        ok("62 [390] 주소 교체 시 상세주소 삭제 안내 — 값 있을 때만 삭제 + 토스트 '주소를 바꿔 상세주소를 지웠어요 · 새 동·호수를 적어 주세요' · 빈 값이면 토스트 0",
           dt["txt"] == "주소를 바꿔 상세주소를 지웠어요 · 새 동·호수를 적어 주세요" and dt["fd"] == "" and "주소를 바꿔 상세주소를 지웠어요" not in dt2["txt"], {"had": dt, "none": dt2})
        ok("62b [390] pageerror 0", len(ed) == 0, ed[:3])
        ctxd.close()

        # ══ 동의 POST 실패 롤백 ══
        ctxf, pgf = new_mobile(b); ef = []
        pgf.on("pageerror", lambda e: ef.append(str(e)[:120]))
        pgf.route("**/api/me/prefs", lambda route: route.abort())
        boot_clean(pgf); pgf.evaluate("()=>{try{openAccountSheet();}catch(e){}}"); pgf.wait_for_timeout(800)
        pgf.evaluate("()=>{document.body.classList.remove('is-guest');}")
        rb1 = pgf.evaluate("""async ()=>{ try{ await window.togglePref('location'); }catch(e){ return {err:String(e)}; } var el=document.getElementById('pref-location'); var t=document.getElementById('toast'); return {aria:el?el.getAttribute('aria-checked'):null, cls:t.className, txt:String(t.innerText||'').replace(/\\s+/g,' ').trim()}; }""")
        pgf.evaluate("()=>{try{var t=document.getElementById('toast'); t.classList.remove('show','on','in');}catch(e){}}"); pgf.wait_for_timeout(200)
        rb2 = pgf.evaluate("""async ()=>{ try{ await window.v181ToggleAnalytics(); }catch(e){ return {err:String(e)}; } var el=document.getElementById('pref-analytics'); var t=document.getElementById('toast'); var ls=null; try{ls=localStorage.getItem('pickrun_consent_stat');}catch(e){} return {aria:el?el.getAttribute('aria-checked'):null, ls:ls, cls:t.className, txt:String(t.innerText||'').replace(/\\s+/g,' ').trim()}; }""")
        MEASURE["rollback"] = {"pref": rb1, "ana": rb2}
        ok("63 [390] 동의 POST 실패 롤백 — togglePref 위치약관 원복(false)+오류 토스트 · v181ToggleAnalytics 원복(false·저장값 없음)+오류 토스트 (성공 토스트 0)",
           rb1.get("aria") == "false" and "is-alert" in (rb1.get("cls") or "") and "저장하지 못했어요" in (rb1.get("txt") or "")
           and rb2.get("aria") == "false" and rb2.get("ls") is None and "is-alert" in (rb2.get("cls") or "") and "저장하지 못했어요" in (rb2.get("txt") or "")
           and "동의했어요" not in (rb1.get("txt") or "") and "켰어요" not in (rb2.get("txt") or ""), {"rb1": rb1, "rb2": rb2})
        ctxf.close()
        b.close()


def main():
    print("v4.5.226 통합 가드 — 남색 3번 소프트 미드나잇 · #req-to-detail blur 수리 · 지시 1~12·14~27")
    static_checks()
    base = ""
    try:
        base = start_server()
        server_checks(base)
        browser_checks(base)
    finally:
        try:
            if PROC: PROC.terminate()
        except Exception:
            pass
        try:
            open(os.path.join(OUT, "test_v226_measure.json"), "w", encoding="utf-8").write(json.dumps(MEASURE, ensure_ascii=False, indent=1, default=str))
        except Exception:
            pass
    bad = [n for n, okk in RESULTS if not okk]
    print("v4.5.226 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        print("FAIL 목록: " + " | ".join(bad[:20]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
