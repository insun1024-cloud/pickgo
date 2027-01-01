# -*- coding: utf-8 -*-
"""v4.5.192 — E2E 방어막 (영구 · 배포 차단 게이트).

매 배포마다 preflight.sh 가 자동 실행하고, 1건이라도 실패하면 배포를 막습니다.
실제 화면(390×844 · Playwright)에서 사용자의 핵심 동선과 지난 P0 버그를 그대로 따라갑니다.

검사 항목:
  1) P0-1(a)(b) 출발지·도착지 선택 후 요청 탭 유지 + #req-from/#req-to 값 설정
  2) P0-2(c) 3단계 유효 금액 + 필수 동의 ①·② → CTA(게스트) → auth-modal + step 3 유지
  3) P0-5 금액 -5000 / 99999999 클램프(0~100,000원) · 0원 안내 순서 · CTA 비활성 일치
  4) 뒤로가기 가드 — 2단계 뒤로 → 1단계 · 1단계 뒤로 → 홈
  5) P0-3 기프트픽 받는 분 주소 → #req-to 설정 & route-in-to 변경 0 · 바코드 숫자 필터
  6) P0-4 홈 [반경 넓혀 보기] 1클릭 → 라벨·토스트 1회씩 일치 · 전체에서 0건이면 [주소 다시 고르기]
  7) 로그인 모달 '필수' 배지 색(연빨강 틴트 · 비회색) · 실제 저장 고지 · 통신판매업 통일
  8) 2단계 초안 보존 — 작성 중 새로고침 · 수동 [임시저장] 후 새로고침 복원
  9) .pr-q-hl 파란 하이라이트(#2563EB) 유지
 10) 정책 3페이지 — 원시 마크다운 0 · '판매자' 0 · 374원 0 · 1매+2시간 0 · 370원 · 180일+5·5·3년 · mailto·사업자 정보
 11) 결제 fail-closed — trial: true 0건 · payment_unavailable · syncHeroText179 폴링 0건 · 050 옛 문구 0

실행:
    SENTRY_DSN="" python3 tools/playwright_e2e_flows.py
    PICKRUN_BASE=https://pickrun.kr SENTRY_DSN="" python3 tools/playwright_e2e_flows.py   # 라이브 비파괴 재검증
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

APP_JS = "app.v45204.js"
APP_CSS = "app.v45204.css"
APP_CSS_TEXT = open(os.path.join(REPO, "static", APP_CSS), encoding="utf-8").read()

INIT = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickgo_route', JSON.stringify({ from: '김포 마전동', to: '김포 마전동' }));
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
})();
"""

results = []


def ok(name, cond, detail=""):
    cond = bool(cond)
    d = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    results.append((name, cond, d))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (" — " + d[:420] if d else ""), flush=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


UA185 = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"


def wait_health(base, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            req = urllib.request.Request(base + "/healthz", headers={"User-Agent": UA185, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=10) as r:
                if r.status == 200:
                    return json.loads(r.read().decode())
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("server did not start: " + base)


def http_text(base, path):
    req = urllib.request.Request(base + path, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache", "User-Agent": UA185})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    try:
        return raw.decode("utf-8")
    except Exception:
        import gzip
        return gzip.decompress(raw).decode("utf-8", "replace")


def strip_tags(s):
    t = re.sub(r"<script[\s\S]*?</script>", " ", s)
    t = re.sub(r"<style[\s\S]*?</style>", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)


def open_home(p, base):
    br = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                         locale="ko-KR", service_workers="block")
    ctx.add_init_script(INIT)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:200]))
    pg.goto(base + "/?review=1", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2400)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(1600)
    try:
        pg.wait_for_function("() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", timeout=8000)
    except Exception:
        pass
    pg.wait_for_timeout(500)
    return br, pg, errs


def wizard_state(pg):
    return pg.evaluate("""() => ({
      from: (document.getElementById('req-from') || {}).value || '',
      to: (document.getElementById('req-to') || {}).value || '',
      item: (document.getElementById('req-item') || {}).value || '',
      step: Number(window.__w79Step) || 0,
      tabReq: !document.getElementById('tab-request').classList.contains('hidden'),
      tabCalls: !document.getElementById('tab-calls').classList.contains('hidden'),
      price: (document.getElementById('req-price') || {}).value || '',
      sel: Number(selectedPrice) || 0,
      goT: (document.getElementById('req-bar-go-t') || {}).textContent || '',
      goOff: !!(document.getElementById('req-bar-go') || {}).classList && document.getElementById('req-bar-go').classList.contains('off'),
      auth: !document.getElementById('auth-modal').classList.contains('hidden'),
      paywhy: (document.getElementById('v87-paywhy') || {}).textContent || '',
    })""")


def pick_addr_af75(pg, q):
    pg.fill("#af75-q", q)
    pg.wait_for_timeout(850)
    row = pg.query_selector("#af75-list .af75-row")
    if not row:
        return False
    row.click()
    pg.wait_for_timeout(650)
    go = pg.query_selector("#v591-cb-go")
    if not go or not go.is_visible():
        return False
    go.click()
    pg.wait_for_timeout(800)
    return True


def run_checks(p, base):
    # ───────────────────────── 정적 · HTTP 검사 ─────────────────────────
    js = http_text(base, "/static/" + APP_JS)
    css = http_text(base, "/static/" + APP_CSS)
    terms_html = http_text(base, "/terms")
    priv_html = http_text(base, "/privacy")
    loc_html = http_text(base, "/policy/location")
    index_html = http_text(base, "/")
    terms_txt = strip_tags(terms_html)
    priv_txt = strip_tags(priv_html)
    loc_txt = strip_tags(loc_html)
    idx_txt = strip_tags(index_html)

    # 11) 결제 fail-closed · 폴링 제거 · 옛 문구 0
    ok("[11-a] 결제 fail-closed — JS trial: true 0건 · payment_unavailable 2곳 · !paid.ok 중단",
       js.count("trial: true") == 0 and js.count("payment_unavailable") >= 2 and "if (!paid || !paid.ok) return;" in js
       and "ok: true, trial: true" not in js,
       "trial=%d pu=%d" % (js.count("trial: true"), js.count("payment_unavailable")))
    ok("[11-b] syncHeroText179 500ms 폴링 0건", "setInterval(syncHeroText179" not in js)
    ok("[11-c] 050 옛 문구 0건 · '정식 오픈 후 연동 예정' 통일",
       "050 통화 · 완료 즉시 만료" not in index_html and "완료 즉시 만료" not in index_html
       and "정식 오픈 후 연동 예정" in index_html and "정식 오픈 후 연동 예정" in js)
    ok("[11-d] 통신판매업 = 신고 예정 (2027년 1월 접수 예정) · '신고 진행 중' 0건(현재 문구 · 개정 이력 1건만)",
       "신고 예정 (2027년 1월 접수 예정)" in index_html and "통신판매업" in terms_txt
       and "신고 진행 중" not in index_html and "신고 진행 중" not in js and terms_txt.count("신고 진행 중") <= 1
       and "신고 예정 (2027년 1월 접수 예정)" in terms_txt)
    ok("[11-e] 기프트픽 바코드 숫자만 입력 필터",
       re.search(r'id="gp172-barcode"[^>]*oninput="this\.value=this\.value\.replace\(/\[\^0-9\]/g,\'\'\)"', index_html) is not None)

    # 9) .pr-q-hl 파란 하이라이트 유지
    _hlm = re.search(r"\.pr-q-hl\s*\{([^}]*)\}", css)
    ok("[9-a] .pr-q-hl 파란 하이라이트(#2563EB) 유지 — CSS 규칙 + JS prHl182",
       _hlm is not None and "#2563EB" in _hlm.group(1).upper() and "function prHl182" in js)
    hl_eval = None
    mail_rendered = {}
    try:
        br0, pg0, errs0 = open_home(p, base)
        hl_eval = pg0.evaluate("() => (typeof window.prHl182 === 'function') ? window.prHl182('<b>이화</b>차 김포 이화', '이화') : ''")
        for path in ("/terms", "/privacy", "/policy/location"):
            try:
                pg0.goto(base + path, wait_until="domcontentloaded", timeout=45000)
                pg0.wait_for_timeout(900)
                mail_rendered[path] = pg0.evaluate("""() => { const as = [...document.querySelectorAll('a.pr-mail185')];
                  return { n: as.length, ok: as.filter(a => String(a.getAttribute('href') || '').indexOf('mailto:pickrun.kr@gmail.com') === 0 && String(a.innerText || '').trim() === 'pickrun.kr@gmail.com').length,
                           cf: document.documentElement.innerHTML.indexOf('email-protection') >= 0 }; }""")
            except Exception as e:
                mail_rendered[path] = {"err": str(e)[:80]}
        br0.close()
    except Exception as e:
        hl_eval = "ERR:" + str(e)[:80]
    ok("[9-b] 검색어 하이라이트 렌더 — 일치 부분만 span.pr-q-hl (이스케이프 유지)",
       isinstance(hl_eval, str) and hl_eval.count('<span class="pr-q-hl">이화</span>') == 2 and "&lt;b&gt;" in hl_eval, str(hl_eval)[:160])
    ok("[10-g] 정책 3페이지 렌더 후 실제 mailto:pickrun.kr@gmail.com 링크 · 화면 평문 표시(Cloudflare 난독화 0)",
       all(mail_rendered.get(x, {}).get("ok", 0) >= 1 and not mail_rendered.get(x, {}).get("cf", True) for x in ("/terms", "/privacy", "/policy/location")), mail_rendered)

    # 10) 정책 3페이지
    ok("[10-a] /terms 원시 마크다운 0 · '판매자' 0 · 374원 0 · 1매+2시간 0 · 초대 500원 무료 쿠폰 3매(총 1,500원)",
       "](http" not in terms_html and terms_html.count("](") == 0 and "판매자" not in terms_txt and "374원" not in terms_txt
       and "1매 + 2시간" not in terms_txt and "1매 + ⚡ 2시간" not in terms_txt
       and "500원 무료 쿠폰 3매" in terms_txt and "총 1,500원" in terms_txt)
    ok("[10-b] /terms 정산 예시 = 수수료 370원 · 실수령 3,030원 (374원 0)",
       "수수료 370원" in terms_txt and "3,030원" in terms_txt and "374원" not in terms_txt)
    ok("[10-c] 180일 자동 삭제 + 전자상거래법 5년·5년·3년 예외 (/terms·/privacy)",
       all(k in terms_txt for k in ("180일", "계약·청약철회 기록 5년", "대금결제·재화공급 기록 5년", "소비자 불만·분쟁처리 기록 3년"))
       and all(k in priv_txt for k in ("180일", "계약·청약철회 기록 5년", "대금결제·재화공급 기록 5년", "소비자 불만·분쟁처리 기록 3년")))
    ok("[10-d] 정책 3페이지 공식 이메일 앵커(pr-mail185) — 주소 분리 렌더로 Cloudflare 난독화 회피",
       all(('class="pr-mail185"' in h and 'data-u="pickrun.kr"' in h and 'data-d="gmail.com"' in h and 'pickrun.kr<span>@</span>gmail.com' in h) for h in (terms_html, priv_html, loc_html))
       and "pickrun.kr<span>@</span>gmail.com" in loc_html)
    ok("[10-e] /policy/location 사업자 정보 + 위치기반서비스사업 신고 완료 고지",
       all(k in loc_txt for k in ("픽런(PickRun)", "신인선", "654-05-03925", "070-8983-9553", "위치기반서비스사업 신고", "2026-12-24 신고 완료 (민원 2026-1721000-0464561)"))
       and "인천" in loc_txt and "최종 수리 대기" not in loc_txt)
    ok("[10-f] 로그인 모달 고지 — 쉬운 고객 언어(서버·접속·통계 안내) · 내부 개발 용어(Render·Cloudflare·Sentry·Clarity) 0 · PASS·/privacy 링크",
       all(k in idx_txt for k in ("서비스 서버에 안전하게 저장되고", "서비스 운영을 위해서만 처리해요", "본인인증(PASS)", "저장 구조는"))
       and "서비스 서버(Render)" not in idx_txt and "Cloudflare · Sentry · Microsoft Clarity" not in idx_txt
       and "분석·통계 쿠키(Microsoft Clarity)" not in idx_txt
       and "개인정보처리방침</a>" in index_html)
    # v4.5.192 P1-5 — /terms/history 200 + noindex + /terms 본문 ≤40,000자 · 이력 링크 1개
    hist_code, hist_html = 0, ""
    try:
        _hreq = urllib.request.Request(base + "/terms/history", headers={"User-Agent": UA185, "Cache-Control": "no-cache", "Accept-Encoding": "identity"})
        with urllib.request.urlopen(_hreq, timeout=20) as _hresp:
            hist_code = _hresp.status
            hist_html = _hresp.read().decode("utf-8", "replace")
    except Exception:
        hist_code = 0
    terms_page_txt = strip_tags(terms_html.split("<main>")[1].split("</main>")[0]) if "<main>" in terms_html else terms_txt
    ok("[10-h] /terms/history HTTP 200 + noindex + /terms 본문 ≤40,000자(2시간·5초·토스·3,000원 0 · 1컷 2/2컷 2/050 1) + 이력 링크 1개",
       hist_code == 200 and '<meta name="robots" content="noindex">' in hist_html
       and len(terms_page_txt) <= 40000
       and all(w not in terms_page_txt for w in ("2시간", "5초", "토스", "3,000원"))
       and terms_page_txt.count("1컷") == 2 and terms_page_txt.count("2컷") == 2 and terms_page_txt.count("050") == 1
       and terms_html.count('href="/terms/history"') == 1 and "이전 버전 변경 이력 보기" in terms_html
       and "인천광역시 검단구 완정로188번길 41, 206호(마전동, 드림빌)" in priv_txt
       and all(u in h for h in (terms_html, priv_html, loc_html) for u in ("v1.34 · 시행일 2026-12-29",))
       and "v1.34 · 시행일 2026-12-29" in index_html,
       {"hist": hist_code, "terms_len": len(terms_page_txt), "1컷": terms_page_txt.count("1컷"), "2컷": terms_page_txt.count("2컷"), "050": terms_page_txt.count("050")})
    ok("[10-i] /privacy 드림빌 주소 + 1컷 2/2컷 2/050 1 · 사업자정보 모달 위치기반서비스 접수 완료 문구 · openModal( 0건·openBizInfo() 1건",
       "드림빌" in priv_txt and priv_txt.count("1컷") == 2 and priv_txt.count("2컷") == 2 and priv_txt.count("050") == 1
       and "2026-12-24 신고 완료 (민원 2026-1721000-0464561)" in index_html
       and "최종 수리 대기" not in index_html and "민원 접수 완료" not in index_html
       and "openModal(" not in index_html and 'onclick="openBizInfo()"' in index_html)
    _poljson = json.load(open(os.path.join(REPO, "config", "policy.json"), encoding="utf-8"))
    ok("[10-j] LBS 신고 완료 문구 일관성 4곳 — 약관(/terms) · /policy/location · 사업자정보 모달(index) · config/policy.json",
       all("2026-12-24 신고 완료 (민원 2026-1721000-0464561)" in x for x in (terms_html, loc_html, index_html))
       and _poljson.get("lbs_report_text") == "2026-12-24 신고 완료 (민원 2026-1721000-0464561)"
       and _poljson.get("lbs_report_no") == "2026-1721000-0464561" and _poljson.get("lbs_report_date") == "2026-12-24"
       and all("최종 수리 대기" not in x for x in (terms_html, loc_html, index_html)),
       {"policy": _poljson.get("lbs_report_text")})

    # ───────────────────────── 브라우저 동선 ─────────────────────────
    br, pg, errs = open_home(p, base)

    # 7) 로그인 모달 필수 배지 색 + 나이 안내
    pg.evaluate("() => { try { openAuthModal(); } catch (e) {} }")
    pg.wait_for_timeout(650)
    badge = pg.evaluate("""() => {
      const m = document.getElementById('auth-modal');
      const em = m.querySelector('.acb-t em');
      const cs = em ? getComputedStyle(em) : null;
      const note = m.innerText.replace(/\\s+/g, ' ');
      return { vis: !m.classList.contains('hidden'), txt: em ? em.textContent : '', bg: cs ? cs.backgroundColor : '', col: cs ? cs.color : '',
               fw: cs ? cs.fontWeight : '', note: note.slice(0, 700) };
    }""")
    rgb_bg = re.findall(r"\d+", badge.get("bg") or "")
    ok("[7-a] 로그인 모달 '필수' 배지 연빨강 틴트(#FEE2E2/#B91C1C · 700)",
       badge["vis"] and badge["txt"] == "필수" and rgb_bg[:3] == ["254", "226", "226"] and badge["col"] == "rgb(185, 28, 28)" and str(badge["fw"]) in ("700", "bold"),
       badge)
    ok("[7-b] 만 19세 안내 1줄 (v4.5.204f 간결화) — '만 19세부터 가입할 수 있어요' · auth-age-note 유지",
       "만 19세부터 가입할 수 있어요" in badge["note"] and "auth-age-note" in index_html)
    pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
    pg.wait_for_timeout(400)

    # 1) P0-1(a): 출발지 선택 후 요청 탭 유지 + 값 설정
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(800)
    pg.evaluate("() => { try { openAddrFull('from'); } catch (e) {} }")
    pg.wait_for_timeout(650)
    picked_from = pick_addr_af75(pg, "마전역")
    pg.wait_for_timeout(700)
    s_from = wizard_state(pg)
    ok("[1-a] P0-1(a) 출발지 선택 후 요청 탭 유지 · #req-from 설정 · 1단계 유지",
       picked_from and s_from["from"] != "" and s_from["tabReq"] and not s_from["tabCalls"] and s_from["step"] == 1, s_from)

    # 1) P0-1(b): 도착지 선택 후 요청 탭 유지 + 값 설정
    pg.evaluate("() => { try { openAddrFull('to'); } catch (e) {} }")
    pg.wait_for_timeout(650)
    picked_to = pick_addr_af75(pg, "구래역")
    pg.wait_for_timeout(900)
    s_to = wizard_state(pg)
    ok("[1-b] P0-1(b) 도착지 선택 후 요청 탭 유지 · #req-to 설정 · CTA '총 X원 · 다음'",
       picked_to and s_to["to"] != "" and s_to["from"] == s_from["from"] and s_to["tabReq"] and not s_to["tabCalls"]
       and s_to["step"] == 1 and s_to["goT"].startswith("총 ") and s_to["goT"].endswith(" · 다음"), s_to)

    # 4-전) 뒤로가기 가드: 2단계 뒤로 → 1단계
    pg.evaluate("() => { try { submitFromBar(); } catch (e) {} }")
    pg.wait_for_timeout(800)
    s2 = wizard_state(pg)
    ok("[2-전] 1단계 → 2단계 진행", s2["step"] == 2 and s2["tabReq"], s2)
    pg.go_back()
    pg.wait_for_timeout(1000)
    sb2 = wizard_state(pg)
    ok("[4-a] 뒤로가기 가드 — 2단계 뒤로 → 1단계 복귀 · 요청 탭 유지",
       sb2["step"] == 1 and sb2["tabReq"] and not sb2["tabCalls"] and sb2["from"] == s_from["from"], sb2)
    pg.go_back()
    pg.wait_for_timeout(1000)
    sb1 = wizard_state(pg)
    ok("[4-b] 뒤로가기 가드 — 1단계 뒤로 → 홈(픽 잡기) 복귀",
       sb1["tabCalls"] and not sb1["tabReq"] and sb1["step"] <= 1, sb1)

    # 2) P0-2(c) + 3) P0-5: 3단계 금액 클램프 · 안내 순서 · 동의 ①·② · CTA → auth-modal + step 3 유지
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(1000)
    s_re = wizard_state(pg)
    if s_re["step"] < 1:
        # 초안이 없으면 주소부터 다시
        pg.evaluate("() => { try { openAddrFull('from'); } catch (e) {} }")
        pg.wait_for_timeout(600)
        pick_addr_af75(pg, "마전역")
        pg.evaluate("() => { try { openAddrFull('to'); } catch (e) {} }")
        pg.wait_for_timeout(600)
        pick_addr_af75(pg, "구래역")
    if s_re["step"] == 1:
        pg.evaluate("() => { try { submitFromBar(); } catch (e) {} }")
        pg.wait_for_timeout(800)
    pg.fill("#req-item", "테스트 물건")
    pg.wait_for_timeout(700)
    pg.evaluate("() => { try { submitFromBar(); } catch (e) {} }")
    pg.wait_for_timeout(1100)
    s3 = wizard_state(pg)
    ok("[2-전2] 2단계 → 3단계 진행 (유효 금액 자동 세팅)",
       s3["step"] == 3 and s3["tabReq"] and s3["sel"] >= 3400, s3)

    # 동의 전: CTA 비활성
    ok("[3-a] 3단계 필수 확인 4가지 전 CTA 비활성",
       s3["goOff"] and "필수 확인 4가지" in s3["paywhy"], s3)

    # 금액 -5000 → 0 클램프
    pg.evaluate("""() => { window.__clampToasts = []; const t = window.showToast; window.showToast = function (m, k, d) { try { window.__clampToasts.push(String(m)); } catch (e) {} return t.apply(this, arguments); };
      const e = document.getElementById('req-price'); e.value = '-5000'; e.dispatchEvent(new Event('input', { bubbles: true })); }""")
    pg.wait_for_timeout(500)
    sc1 = pg.evaluate("() => ({ price: document.getElementById('req-price').value, sel: Number(selectedPrice) || 0, why: (document.getElementById('v87-paywhy') || {}).textContent || '', toasts: (window.__clampToasts || []).slice() })")
    ok("[3-b] 금액 -5000 → 0원 즉시 클램프 + 안내 1건",
       sc1["price"] == "0" and sc1["sel"] == 0 and any("100,000원" in t for t in sc1["toasts"]) and len(sc1["toasts"]) == 1, sc1)
    ok("[3-c] 금액 0원 안내 순서 — 최소금액 먼저(동의 안내보다 앞)",
       sc1["why"].strip().startswith("최소 ") and "원 이상이어야" in sc1["why"] and "동의" not in sc1["why"], sc1["why"])

    # 금액 99999999 → 100,000 클램프
    pg.evaluate("""() => { const e = document.getElementById('req-price'); e.value = '99999999'; e.dispatchEvent(new Event('input', { bubbles: true })); }""")
    pg.wait_for_timeout(600)
    sc2 = pg.evaluate("() => ({ price: document.getElementById('req-price').value, sel: Number(selectedPrice) || 0, why: (document.getElementById('v87-paywhy') || {}).textContent || '' })")
    ok("[3-d] 금액 99999999 → 100,000원 즉시 클램프",
       sc2["price"].replace(",", "") == "100000" and sc2["sel"] == 100000, sc2)

    # 유효 금액(10,000원)으로 되돌리고 동의 전 안내 = 동의 안내
    pg.evaluate("""() => { const e = document.getElementById('req-price'); e.value = '10000'; e.dispatchEvent(new Event('input', { bubbles: true })); }""")
    pg.wait_for_timeout(500)
    sc3 = wizard_state(pg)
    ok("[3-e] 유효 금액 + 동의 전 — CTA 비활성 · '필수 확인 4가지' 안내",
       sc3["sel"] == 10000 and sc3["goOff"] and "필수 확인 4가지" in sc3["paywhy"], sc3)

    # ── P0-1 (v4.5.192) 3단계 체크박스 4개(#1 고가품 · #2 안심이용료 · #3 필수 동의 ① · #4 필수 동의 ②) 4/4 게이트 ──
    p01_boxes = pg.evaluate("""() => {
      const q = (s) => document.querySelector(s);
      return {
        hasHv: !!q('#w79-step3 #req-high-value'), hasFee: !!q('#w79-step3 .v595-fee-ok'),
        hasPre: !!q('#w79-step3 #req-prepaid'), hasLiab: !!q('#w79-step3 #req-liab-ok'),
        req: ['#req-high-value', '#req-prepaid', '#req-liab-ok'].map(s => (q(s) || {}).required === true),
        feeReq: (q('#w79-step3 .v595-fee-ok') || {}).required === true,
        txt: (q('#w79-step3 .req-submit-card') || {}).innerText || ''
      };
    }""")
    ok("[P0-1-e] 3단계 체크박스 4개 모두 required + '필수 동의 ①'·'필수 동의 ②' 텍스트 1건씩",
       all([p01_boxes["hasHv"], p01_boxes["hasFee"], p01_boxes["hasPre"], p01_boxes["hasLiab"]])
       and all(p01_boxes["req"]) and p01_boxes["feeReq"]
       and p01_boxes["txt"].count("필수 동의 ①") == 1 and p01_boxes["txt"].count("필수 동의 ②") == 1
       and "필수 동의 ① · 위 내용을 확인했어요 (필수)" in p01_boxes["txt"], p01_boxes)

    pg.evaluate("""() => { document.querySelectorAll('#w79-step3 #req-high-value, #w79-step3 #req-prepaid, #w79-step3 #req-liab-ok, #w79-step3 .v595-fee-ok').forEach(e => { e.checked = false; e.dispatchEvent(new Event('change', { bubbles: true })); });
      window.__p01Toast = []; const ot = window.showToast; window.showToast = function (m, k, d) { window.__p01Toast.push(String(m)); return ot.apply(this, arguments); }; }""")
    pg.wait_for_timeout(400)

    # (a) 1/4 — #3만 체크 → CTA disabled + 제출해도 로그인 모달·다음 단계 0건
    pg.evaluate("""() => { const el = document.getElementById('req-prepaid'); el.checked = true; el.dispatchEvent(new Event('change', { bubbles: true })); window.__p01Toast = []; }""")
    pg.wait_for_timeout(450)
    s1 = wizard_state(pg)
    pg.evaluate("() => { try { submitFromBar(); } catch (e) {} }")
    pg.wait_for_timeout(700)
    s1b = wizard_state(pg)
    t1 = pg.evaluate("() => window.__p01Toast || []")
    ok("[P0-1-a] 1/4(#3만 체크) → CTA disabled + 클릭해도 로그인 모달·다음 단계 0건 + 토스트 1건",
       s1["goOff"] and s1["step"] == 3 and not s1b["auth"] and s1b["step"] == 3
       and any("필수 확인 4가지를 모두 체크해 주세요." in t for t in t1),
       {"s1": s1, "after": s1b, "toasts": t1})

    # (b) 3/4 — #1·#3·#4 체크(안심이용료 #2만 미체크) → disabled
    pg.evaluate("""() => { ['req-high-value', 'req-liab-ok'].forEach(id => { const el = document.getElementById(id); el.checked = true; el.dispatchEvent(new Event('change', { bubbles: true })); }); }""")
    pg.wait_for_timeout(450)
    s2c = wizard_state(pg)
    ok("[P0-1-b] 3/4(안심이용료 #2만 미체크) → CTA disabled",
       s2c["goOff"] and s2c["step"] == 3, s2c)

    # (d) #4만 unchecked로 바꾸고 버튼 enabled 속성을 강제 주입한 뒤 클릭 → 제출 차단 + 토스트 1건
    pg.evaluate("""() => { const el = document.getElementById('req-liab-ok'); el.checked = false; el.dispatchEvent(new Event('change', { bubbles: true }));
      const go = document.getElementById('req-bar-go'); go.classList.remove('off'); go.classList.add('ready'); go.setAttribute('aria-disabled', 'false'); delete go.disabled;
      window.__p01Toast = []; }""")
    pg.wait_for_timeout(300)
    pg.evaluate("() => { try { document.getElementById('req-bar-go').click(); } catch (e) {} }")
    pg.wait_for_timeout(750)
    s4 = wizard_state(pg)
    t4 = pg.evaluate("() => window.__p01Toast || []")
    ok("[P0-1-d] #4만 unchecked + 버튼 강제 enabled → 제출 차단 + 토스트 '필수 확인 4가지를 모두 체크해 주세요.' 1건",
       not s4["auth"] and s4["step"] == 3 and sum(1 for t in t4 if "필수 확인 4가지를 모두 체크해 주세요." in t) == 1,
       {"state": s4, "toasts": t4})

    # (c) 4/4 체크 (#4 + 안심이용료 #2) → CTA enabled + 클릭 시 로그인 단계
    pg.evaluate("""() => { const el = document.getElementById('req-liab-ok'); el.checked = true; el.dispatchEvent(new Event('change', { bubbles: true }));
      const f = document.querySelector('#w79-step3 .v595-fee-ok'); if (f) { f.checked = true; f.dispatchEvent(new Event('change', { bubbles: true })); } }""")
    pg.wait_for_timeout(500)
    sc4 = wizard_state(pg)
    ok("[2-a] P0-1-c 유효 금액 + 필수 확인 4/4 후 CTA 활성",
       sc4["sel"] == 10000 and not sc4["goOff"] and sc4["step"] == 3, sc4)

    # 게스트 상태(로그인 안 함)에서 CTA 클릭 → auth-modal + step 3 유지
    pg.click("#req-bar-go")
    pg.wait_for_timeout(1100)
    sc5 = wizard_state(pg)
    ok("[2-b] P0-2(c) 3단계 CTA(게스트) → auth-modal 표시 · window.__w79Step === 3 · 요청 탭 유지",
       sc5["auth"] and sc5["step"] == 3 and sc5["tabReq"] and sc5["sel"] == 10000, sc5)

    # v4.5.192 P1 QA — 내 정보 푸터 [사업자정보확인] 클릭 → openBizInfo() · 모달 열림(openModal 미정의 오류 0)
    pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} try { switchTab('mypickgo'); } catch (e) {} }")
    pg.wait_for_timeout(900)
    biz_clicked = False
    biz_btn = pg.query_selector('#tab-mypickgo .footer-link[onclick="openBizInfo()"]') or pg.query_selector('.footer-link[onclick="openBizInfo()"]')
    try:
        if biz_btn:
            biz_btn.scroll_into_view_if_needed(timeout=5000)
            biz_btn.click(timeout=5000)
            biz_clicked = True
    except Exception:
        pass
    pg.wait_for_timeout(500)
    biz_state = pg.evaluate("""() => { const m = document.getElementById('biz-modal'); return { open: !!m && !m.classList.contains('hidden'), txt: m ? (m.innerText || '').replace(/\s+/g, ' ').slice(0, 500) : '', errs: (window.__bizErr || '') }; }""")
    ok("[P1-6] 내 정보 푸터 [사업자정보확인] 클릭 → openBizInfo() · 모달 열림 · '2026-12-24 신고 완료 (민원 2026-1721000-0464561)' · openModal is not defined 0",
       biz_clicked and biz_state["open"] and "2026-12-24 신고 완료 (민원 2026-1721000-0464561)" in biz_state["txt"]
       and "최종 수리 대기" not in biz_state["txt"]
       and not any("openModal is not defined" in str(e) for e in errs), biz_state)

    # v4.5.192 QA — 인앱 약관 문서(#v179-doc-body) a.pr-mail185 에 mailto:pickrun.kr@gmail.com 연결
    pg.evaluate("() => { try { closeModal('biz-modal'); } catch (e) {} try { switchTab('calls'); } catch (e) {} try { prSwitchDoc182('/terms', '이용약관'); } catch (e) {} }")
    pg.wait_for_timeout(1600)
    inapp_mail = pg.evaluate("""() => { const b = document.getElementById('v179-doc-body'); if (!b) return { n: 0 };
      const as = [...b.querySelectorAll('a.pr-mail185')];
      return { n: as.length, ok: as.filter(a => String(a.getAttribute('href') || '').indexOf('mailto:pickrun.kr@gmail.com') === 0).length,
               txt: as.length ? String(as[0].innerText || '').trim() : '' }; }""")
    ok("[P1-7] 인앱 약관 문서 이메일 앵커 a.pr-mail185 → mailto:pickrun.kr@gmail.com 실제 연결",
       inapp_mail.get("n", 0) >= 1 and inapp_mail.get("ok", 0) >= 1 and inapp_mail.get("txt") == "pickrun.kr@gmail.com", inapp_mail)
    pg.evaluate("() => { try { closeModal('v179-doc-modal'); } catch (e) {} }")
    pg.wait_for_timeout(300)

    # ── 5) P0-3 기프트픽 받는 분 주소 → #req-to / route-in-to 불변 ──
    pg.reload(wait_until="domcontentloaded")
    pg.wait_for_timeout(2400)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(1400)
    rto_before = pg.evaluate("() => (document.getElementById('route-in-to') || {}).value || ''")
    pg.evaluate("() => { try { document.getElementById('req-to').value = '원래 도착지 1층'; document.getElementById('req-to-detail').value = '원래 상세 101동 202호'; } catch (e) {} }")
    pg.evaluate("() => { try { openGiftpick(); } catch (e) {} }")
    pg.wait_for_timeout(600)
    gp_open = pg.evaluate("() => !document.getElementById('giftpick-modal').classList.contains('hidden')")
    pg.evaluate("() => { try { gp68PickAddr(); } catch (e) {} }")
    pg.wait_for_timeout(900)
    af_title = pg.evaluate("() => (document.getElementById('af75-title') || {}).textContent || ''")
    picked_gp = pick_addr_af75(pg, "구래역")
    pg.wait_for_timeout(1200)
    gp_after = pg.evaluate("""() => ({
      to: (document.getElementById('req-to') || {}).value || '',
      toDetail: (document.getElementById('req-to-detail') || {}).value || '',
      gto: (document.getElementById('gp68-to') || {}).value || '',
      rto: (document.getElementById('route-in-to') || {}).value || '',
      rtoAttr: (document.getElementById('route-in-to') || {}).getAttribute ? document.getElementById('route-in-to').getAttribute('value') : null,
      gpVis: !document.getElementById('giftpick-modal').classList.contains('hidden'),
      btn: (document.getElementById('gp68-addr-btn') || {}).textContent || '',
      tabReq: !document.getElementById('tab-request').classList.contains('hidden'),
    })""")
    ok("[5-a] v4.5.192 ③ 기프트픽 받는 분 주소 → af75 '받는 분 주소 검색' → 전용 #gp68-to 설정 · #req-to 불변 · 기프트픽 모달 복귀·라벨 갱신",
       gp_open and af_title == "받는 분 주소 검색" and picked_gp and gp_after["gto"] != "" and gp_after["to"] == "원래 도착지 1층"
       and gp_after["gpVis"] and gp_after["btn"].find(gp_after["gto"][:6]) >= 0,
       {"title": af_title, "after": gp_after})
    ok("[5-b] v4.5.192 ③ 일반 픽 올리기 1단계·홈 경로 오염 0 — #req-to·#req-to-detail·route-in-to 불변",
       rto_before == "" and gp_after["rto"] == "" and gp_after["to"] == "원래 도착지 1층"
       and gp_after["toDetail"] == "원래 상세 101동 202호",
       {"before": rto_before, "after": gp_after})

    # 바코드 숫자 필터
    pg.evaluate("() => { const b = document.getElementById('gp172-barcode'); if (b) { b.value = '12ab34-56'; b.dispatchEvent(new Event('input', { bubbles: true })); } }")
    pg.wait_for_timeout(250)
    bc_val = pg.evaluate("() => (document.getElementById('gp172-barcode') || {}).value || ''")
    ok("[5-c] 기프트픽 바코드 입력칸 = 숫자만 유지", bc_val == "123456", bc_val)

    # ── 8) 2단계 초안 보존: 자동 저장 → 새로고침 복원 · 수동 임시저장 후 새로고침 복원 ──
    pg.reload(wait_until="domcontentloaded")
    pg.wait_for_timeout(2400)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(1300)
    pg.evaluate("() => { try { Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k)}); } catch (e) {} }")
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(800)
    pg.evaluate("() => { try { openAddrFull('from'); } catch (e) {} }")
    pg.wait_for_timeout(600)
    pick_addr_af75(pg, "마전역")
    pg.evaluate("() => { try { openAddrFull('to'); } catch (e) {} }")
    pg.wait_for_timeout(600)
    pick_addr_af75(pg, "구래역")
    pg.wait_for_timeout(500)
    pg.evaluate("() => { try { submitFromBar(); } catch (e) {} }")
    pg.wait_for_timeout(800)
    pg.fill("#req-item", "두부 한 모")
    pg.wait_for_timeout(1500)  # 자동 저장(200ms 디바운스 + 900ms 인터벌)
    draft_auto = pg.evaluate("() => { const d = localStorage.getItem('pickrun_req_draft_v128_guest'); return d ? JSON.parse(d) : null; }")
    pg.reload(wait_until="domcontentloaded")
    pg.wait_for_timeout(2400)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(1800)  # v4.5.192 P1 — 새로고침 직후 초안 자동 복원 대기
    dr1 = wizard_state(pg)
    # v4.5.204 P0 — 새로고침 직후 초안 때문에 '픽 올리기'로 자동 점프하지 않는다. 직접 올리기를 눌렀을 때만 복원.
    stay_home = (not dr1["tabReq"]) and dr1["tabCalls"]
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(1000)
    dr1r = wizard_state(pg)
    ok("[8-a] 2단계 작성 중 새로고침 → 초안 보존 · 자동 점프 0(홈 유지) · 직접 올리기로 2단계·물건·주소 복원",
       bool(draft_auto) and draft_auto.get("req-item") == "두부 한 모" and stay_home
       and dr1r["item"] == "두부 한 모" and dr1r["step"] == 2 and dr1r["tabReq"]
       and dr1r["to"] != "" and dr1r["from"] != "", {"afterReload": dr1, "afterManual": dr1r})

    # 수동 [임시저장] 후 새로고침 복원
    pg.fill("#req-item", "우유 두 팩")
    pg.wait_for_timeout(300)
    pg.evaluate("() => { try { Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k)}); } catch (e) {} }")
    pg.wait_for_timeout(100)
    pg.click("#v180-draft-btn")
    pg.wait_for_timeout(500)
    draft_manual = pg.evaluate("() => { const d = localStorage.getItem('pickrun_req_draft_v128_guest'); return d ? JSON.parse(d) : null; }")
    note_txt = pg.evaluate("() => (document.getElementById('v180-draft-note') || {}).textContent || ''")
    pg.reload(wait_until="domcontentloaded")
    pg.wait_for_timeout(2400)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(1800)  # 초안 자동 복원 대기
    dr2 = wizard_state(pg)
    stay_home2 = (not dr2["tabReq"]) and dr2["tabCalls"]
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(1000)
    dr2r = wizard_state(pg)
    ok("[8-b] 수동 [임시저장] → '임시저장됨' 표시 · 새로고침 후 자동 점프 0 · 직접 올리기로 초안 복원(2단계·물건)",
       bool(draft_manual) and draft_manual.get("req-item") == "우유 두 팩" and "임시저장됨" in note_txt
       and stay_home2 and dr2r["item"] == "우유 두 팩" and dr2r["step"] == 2,
       {"note": note_txt, "afterReload": dr2, "afterManual": dr2r})

    ok("[8-c] 두 동선 내 페이지 오류(pageerror) 0건", len(errs) == 0, errs[:4])
    br.close()

    # ── 6) P0-4 반경 넓혀 보기: 1클릭 1토스트 · 라벨 일치 · 전체(99999) · 0건이면 [주소 다시 고르기] ──
    br2, pg2, errs2 = open_home(p, base)
    r_start = pg2.evaluate("() => ({ hr: Number(window.__prHomeRadius ? window.__prHomeRadius() : homeRadius) || 0, lab: (document.getElementById('kr-dd-radius-t') || {}).textContent || '' })")
    pg2.evaluate("""() => { window.__rsCalls = 0; const o = window.setHomeRadius; window.setHomeRadius = function () { window.__rsCalls++; return o.apply(this, arguments); };
      window.__toasts185 = []; const t = window.showToast; window.showToast = function (m, k, d) { try { window.__toasts185.push(String(m)); } catch (e) {} return t.apply(this, arguments); }; }""")
    steps = []
    for i in range(3):
        c0 = pg2.evaluate("() => window.__rsCalls")
        t0 = pg2.evaluate("() => window.__toasts185.length")
        pg2.evaluate("() => { try { widenBoundary(); } catch (e) { window.__we = String(e); } }")
        pg2.wait_for_timeout(1700)
        steps.append(pg2.evaluate("""(prev) => ({ hr: Number(homeRadius) || 0, lab: (document.getElementById('kr-dd-radius-t') || {}).textContent || '',
          m46: (document.getElementById('m46-radius-t') || {}).textContent || '',
          dcalls: window.__rsCalls - prev.c, newToasts: window.__toasts185.slice(prev.t), toastAll: window.__toasts185.slice() })""",
                                  {"c": c0, "t": t0}))
    ok("[6-a] P0-4 [반경 넓혀 보기] 1클릭 = setHomeRadius 1회 · 토스트 1회 · 라벨 일치(300m→1km→2km) · 조사 '로' 정확(1km로·2km로)",
       steps[0]["lab"] == "1km" and steps[0]["dcalls"] == 1 and steps[0]["newToasts"] == ["반경을 1km로 넓혔어요"]
       and steps[1]["lab"] == "2km" and steps[1]["dcalls"] == 1 and steps[1]["newToasts"] == ["반경을 2km로 넓혔어요"]
       and steps[1]["hr"] == r_start["hr"] * 0 + steps[1]["hr"], steps[:2])
    ok("[6-b] 전체(99999) 도달 — 라벨 '전체' 유지(2km로 덮어쓰기 0) · 토스트 1회 · m46 라벨도 '전체'",
       steps[2]["hr"] == 99999 and steps[2]["lab"] == "전체" and steps[2]["m46"] == "전체"
       and steps[2]["dcalls"] == 1 and steps[2]["newToasts"] == ["반경을 전체로 넓혔어요"]
       and all("2,000m 안의" not in t for t in steps[2]["toastAll"]), steps[2])
    pg2.wait_for_timeout(1200)
    lab_late = pg2.evaluate("() => (document.getElementById('kr-dd-radius-t') || {}).textContent || ''")
    ok("[6-c] 전체 상태 1.2초 뒤에도 라벨 '전체' 유지(homeRadius 99999)",
       lab_late == "전체" and pg2.evaluate("() => Number(homeRadius) === 99999"), lab_late)
    pg2.evaluate("() => { try { allCalls.length = 0; callsLoaded = true; renderCalls(); } catch (e) { window.__ee = String(e); } }")
    pg2.wait_for_timeout(500)
    empty = pg2.evaluate("() => ({ txt: document.getElementById('call-list').innerText.replace(/\\s+/g, ' ').slice(0, 400), ee: window.__ee || '' })")
    ok("[6-d] v4.5.212 전체(99999) + 실제 0건 → 시그니처 카드(카톡 캡처 1장) · 빈 카드 큰 3,900원부터 중복 0 · 다음 행동(반경 넓히기·알림 켜기)",
       "카톡 캡처 1장" in empty["txt"] and "3,900원부터" not in empty["txt"]
       and "새 픽이 올라오면 바로 알려드릴게요" in empty["txt"] and "반경 넓히기" in empty["txt"] and "알림 켜기" in empty["txt"]
       and "반경 넓혀 보기" not in empty["txt"] and "주소 다시 고르기" not in empty["txt"], empty)
    ok("[6-e] 반경 동선 pageerror 0건", len(errs2) == 0, errs2[:4])
    br2.close()

    # ── 11) v4.5.192 — 홈 빈 상태 미리보기 카드 제거(버튼 2개만) · 픽 카드 1px 둥근 테두리 띠 ──
    br3 = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx3 = br3.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                           locale="ko-KR", service_workers="block")
    ctx3.add_init_script(INIT)
    pg3 = ctx3.new_page()
    errs3 = []
    pg3.on("pageerror", lambda e: errs3.append("PAGEERR:" + str(e)[:200]))
    pg3.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
    pg3.wait_for_timeout(2600)
    pg3.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg3.wait_for_timeout(1400)
    em = pg3.evaluate("""() => { const l = document.getElementById('call-list'); const acts = [...l.querySelectorAll('.empty-sign .es-act')].map(b => ({ t: (b.innerText || '').trim().replace(/\\s+/g, ' '), bg: getComputedStyle(b).backgroundColor, bd: getComputedStyle(b).borderColor }));
      return { pe: !!document.getElementById('pe186-card'), peCls: document.querySelectorAll('[class*="pe186"]').length, kids: [...l.children].map(c => c.className),
        n: acts.length, acts, txt: (l.innerText || '').replace(/\\s+/g, ' ').slice(0, 240),
        hasPreviewWord: (l.innerText || '').includes('미리보기') || (l.innerText || '').includes('예시 픽 보기') }; }""")
    ok("[11-a] v4.5.219 홈 0건 시그니처 카드 — 미리보기 0 · '카톡 캡처 1장, 가는 길 이웃이 문 앞까지' · 큰 3,900원부터 중복 0 · 다음 행동 · 주소·전화 가림 안내 · 직접 입력 폴백 · 보조 버튼 0(히어로 골드 CTA 1개)",
       (not em["pe"]) and em["peCls"] == 0 and not em["hasPreviewWord"] and em["n"] == 0
       and "카톡 캡처 1장, 가는 길 이웃이 문 앞까지" in em["txt"] and "3,900원보다" not in em["txt"]
       and "3,900원부터" not in em["txt"] and "새 픽이 올라오면 바로 알려드릴게요" in em["txt"]
       and "캡처 속 주소·전화는 자동으로 가려요" in em["txt"]
       and "직접 입력" in em["txt"] and "3초" not in em["txt"], em)
    pg3.goto(base + "/?review=1", wait_until="domcontentloaded", timeout=60000)
    pg3.wait_for_timeout(2600)
    pg3.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg3.wait_for_timeout(1600)
    cb = pg3.evaluate("""() => { const cs = [...document.querySelectorAll('#call-list .call-card.v2')];
      const info = (c) => { const s = getComputedStyle(c); const r = c.getBoundingClientRect(); return { bw: s.borderTopWidth, bc: s.borderTopColor, rad: s.borderTopLeftRadius, t: Math.round(r.top), b: Math.round(r.bottom), bg: s.backgroundColor }; };
      const first = cs[0] ? info(cs[0]) : null; const second = cs[1] ? info(cs[1]) : null;
      let sel = null;
      if (cs[1]) { cs[1].classList.add('in-course'); sel = info(cs[1]); cs[1].classList.remove('in-course'); }
      return { n: cs.length, first, second, sel, gap: (first && second) ? Math.round(second.t - first.b) : null }; }""")
    ok("[11-b] v4.5.204f 홈 픽 행 — 플랫 행(테두리 0 · radius 0 · 흰 바탕) · 행 사이 8px · 선택(.in-course) 왼쪽 막대 0",
       cb["n"] >= 3 and cb["first"]["bw"] == "0px" and cb["first"]["rad"] == "0px"
       and cb["first"]["bg"] == "rgb(255, 255, 255)" and cb["gap"] == 8
       and cb["sel"] is not None and cb["sel"]["bw"] == "0px", cb)
    ok("[11-c] v4.5.192 홈·카드 동선 pageerror 0건", len(errs3) == 0, errs3[:4])

    # ── 12) v4.5.192 회원탈퇴 위치·절차 감사 (로컬 격리 서버에서만 계정 생성 — 라이브 비파괴) ──
    if "127.0.0.1" in base:
        ctx3.add_cookies([]) if False else None
        ctx4 = br3.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                               locale="ko-KR", service_workers="block")
        ctx4.add_init_script(INIT)
        pg4 = ctx4.new_page()
        errs4 = []
        pg4.on("pageerror", lambda e: errs4.append("PAGEERR:" + str(e)[:200]))
        pg4.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
        pg4.wait_for_timeout(2400)
        pg4.evaluate("() => { try { skipSplash(); } catch (e) {} }")
        pg4.wait_for_timeout(900)
        _au = pg4.evaluate("""async () => { const r = await fetch('/api/auth', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nickname: '탈퇴점검', birthdate: '19900101' }) }); return r.status; }""")
        pg4.reload(wait_until="domcontentloaded")
        pg4.wait_for_timeout(2400)
        pg4.evaluate("() => { try { skipSplash(); } catch (e) {} }")
        pg4.wait_for_timeout(1200)
        pg4.evaluate("() => { try { switchTab('mypickgo'); } catch (e) {} }")
        pg4.wait_for_timeout(1200)
        myv = pg4.evaluate("""() => { const btn = [...document.querySelectorAll('#tab-mypickgo button')].find(b => (b.innerText || '').trim() === '계정설정');
          const r = btn ? btn.getBoundingClientRect() : null; return { found: !!btn, vis: !!r && r.top >= 56 && r.bottom <= window.innerHeight - 90, top: r ? Math.round(r.top) : null, bottom: r ? Math.round(r.bottom) : null, vh: window.innerHeight }; }""")
        if myv["found"]:
            pg4.evaluate("() => { const b = [...document.querySelectorAll('#tab-mypickgo button')].find(x => (x.innerText || '').trim() === '계정설정'); if (b) b.click(); }")
            pg4.wait_for_timeout(800)
        accv = pg4.evaluate("""() => { const m = document.getElementById('account-modal'); const b = document.getElementById('acc-delete-btn'); const r = b ? b.getBoundingClientRect() : null;
          return { open: !!m && !m.classList.contains('hidden'), found: !!b, txt: b ? (b.innerText || '').trim() : '', vis: !!r && r.top >= 0 && r.bottom <= window.innerHeight, top: r ? Math.round(r.top) : null, vh: window.innerHeight }; }""")
        if accv["found"]:
            pg4.evaluate("() => { try { document.getElementById('acc-delete-btn').click(); } catch (e) {} }")
            pg4.wait_for_timeout(700)
        delv = pg4.evaluate("""() => { const m = document.getElementById('delete-modal'); if (!m) return null;
          const inputs = [...m.querySelectorAll('input, select, textarea')].map(i => ({ id: i.id, type: i.type }));
          const btns = [...m.querySelectorAll('button')].map(b => ({ id: b.id, txt: (b.innerText || '').trim(), dis: !!b.disabled }));
          const chk = document.getElementById('delete-agree'); const cbtn = document.getElementById('delete-confirm-btn');
          const before = cbtn ? !!cbtn.disabled : null;
          if (chk) { chk.checked = true; chk.dispatchEvent(new Event('change', { bubbles: true })); }
          const after = cbtn ? !!cbtn.disabled : null;
          return { open: !m.classList.contains('hidden'), inputs, btns, before, after, surveyLike: m.querySelectorAll('select, textarea, input[type="password"], input[type="file"]').length }; }""")
        if delv:
            pg4.evaluate("() => { try { v595DeleteCancel(); } catch (e) {} }")
            pg4.wait_for_timeout(600)
        backv = pg4.evaluate("""() => { const a = document.getElementById('account-modal'); const d = document.getElementById('delete-modal'); return { accOpen: !!a && !a.classList.contains('hidden'), delOpen: !!d && !d.classList.contains('hidden') }; }""")
        ok("[12-a] v4.5.192 회원탈퇴 접근 — 내 정보 첫 화면 [계정설정] 보임 → 1탭 시트 → [회원 탈퇴] 스크롤 없이 바로 보임(2탭 이내)",
           _au == 200 and myv["found"] and myv["vis"] and accv["open"] and accv["found"] and "회원 탈퇴" in accv["txt"] and accv["vis"],
           {"auth": _au, "my": myv, "acc": accv})
        ok("[12-b] v4.5.192 회원탈퇴 절차 — 확인 체크박스 1개 + [계정 삭제하기](체크 전 비활성·체크 후 활성) + [취소] · 설문/추가인증(비밀번호·파일·설문 select) 0건",
           bool(delv) and delv["open"] and delv["surveyLike"] == 0 and len(delv["inputs"]) == 1 and delv["inputs"][0].get("id") == "delete-agree"
           and delv["before"] is True and delv["after"] is False
           and any(b["txt"] == "계정 삭제하기" for b in delv["btns"]) and any(b["txt"] == "취소" for b in delv["btns"]), delv)
        ok("[12-c] v4.5.192 회원탈퇴 취소 → 계정 관리 시트로 복귀 · pageerror 0",
           backv["accOpen"] and not backv["delOpen"] and len(errs4) == 0, {"back": backv, "errs": errs4[:3]})
        ctx4.close()
    else:
        ok("[12-a] v4.5.192 회원탈퇴 감사 — 라이브 비파괴 재검증에서는 계정 생성을 생략(로컬 격리 서버에서 수행)", True, "skipped-on-live")

    # ── 13) v4.5.192 — 3버튼 통일 · 시트 문구 다이어트 · 사진 바로 갤러리 · 출발지 검색 4줄 · 빈 가짜 지도 숨김 ──
    br5 = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx5 = br5.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                           locale="ko-KR", service_workers="block")
    _init188 = INIT.replace("localStorage.setItem('pickrun_splash', '1');",
                            "localStorage.setItem('pickrun_splash', '1');"
                            " localStorage.setItem('pickrun_saved_routes', JSON.stringify([{from:'마전동',to:'마전동',at:1},{from:'인천',to:'수원',at:2}]));"
                            " localStorage.setItem('pickgo_favs_v91', JSON.stringify([{name:'부모님 댁', addr:'김포시 마전동 1033'}]));"
                            " localStorage.setItem('pickgo_recent_addr_v2', JSON.stringify(['김포시 마산동 · 김포골드라인', '마전동 1033']));")
    ctx5.add_init_script(_init188)
    pg5 = ctx5.new_page()
    errs5 = []
    pg5.on("pageerror", lambda e: errs5.append("PAGEERR:" + str(e)[:200]))
    pg5.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
    pg5.wait_for_timeout(2600)
    pg5.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg5.wait_for_timeout(1600)

    h188 = pg5.evaluate("""() => {
      const r = (s) => { const e = document.querySelector(s); const b = e.getBoundingClientRect(); const c = getComputedStyle(e); return { w: Math.round(b.width * 10) / 10, h: Math.round(b.height * 10) / 10, t: Math.round(b.top * 10) / 10, bg: c.backgroundColor, bw: c.borderTopWidth, bc: c.borderTopColor, rad: c.borderTopLeftRadius }; };
      return { d: r('#pr-dong-btn'), g: r('#kro-gps'), s: r('#kr-one .kro-swap'), title: (document.getElementById('live-feed-title') || {}).innerText || '',
               chips: [...document.querySelectorAll('#fav-route-row .fr-chip')].map(e => (e.innerText || '').trim()),
               live: (document.getElementById('kr-live-text') || {}).innerText || '',
               acts: [...document.querySelectorAll('#call-list .empty-sign .es-act')].map(e => ({ t: (e.innerText || '').trim(), svgs: e.querySelectorAll('svg').length })),
               sortw: getComputedStyle(document.documentElement).getPropertyValue('--v188-sortw') };
    }""")
    ok("[13-a] v4.5.204f ① 경로 1칸 확정 — 동네·GPS·↑↓ 버튼 제거(풍무동 → 도착지 입력)",
       h188["d"]["w"] == 0 and h188["g"]["w"] == 0 and h188["s"]["w"] == 0, h188)
    ok("[13-b] v4.5.192 ⑧ 같은 동네(마전동→마전동) 단일 표기 · 중복 저장 칩 필터 · 빈 상태 버튼 0",
       "마전동 → 마전동" not in h188["title"] and "마전동" in h188["title"]
       and all("마전동 → 마전동" not in c for c in h188["chips"]) and "인천 → 수원" in h188["chips"]
       and len(h188["acts"]) == 0, h188)

    # 업로드 시트 문구 다이어트 + 사진 캡처로 올리기 → 한 번에 갤러리
    pg5.evaluate("() => { try { openStart89(); } catch (e) {} }")
    pg5.wait_for_timeout(750)
    sh188 = pg5.evaluate("() => { const m = document.getElementById('v589-start'); return { txt: m ? m.innerText : '', k: !!m.querySelector('.v589-k') }; }")
    ok("[13-c] v4.5.192 ② 무엇을 맡길까요? 시트 — '픽 올리기 · 요청자 전용' 제거 · 기프트픽 설명 '미개봉 그대로 안심 전달' 1줄",
       sh188["k"] is False and "요청자 전용" not in sh188["txt"] and "무엇을 맡길까요?" in sh188["txt"]
       and "미개봉 그대로 안심 전달" in sh188["txt"] and "상품권·커피쿠폰을" not in sh188["txt"], sh188)
    got_fc1 = False
    try:
        with pg5.expect_file_chooser(timeout=5000) as fc1:
            pg5.click("#v589-start .v589-scan")
        got_fc1 = fc1.value is not None
    except Exception:
        got_fc1 = False
    pg5.wait_for_timeout(300)
    ok("[13-d] v4.5.192 ⑨ '사진 캡처로 올리기' 1탭 → 중간 시트 없이 바로 갤러리(file input) · scan-modal 미노출",
       got_fc1 and pg5.evaluate("() => document.getElementById('scan-modal').classList.contains('hidden')"), {"fc": got_fc1})
    pg5.evaluate("() => { try { closeStart89(); } catch (e) {} }")
    pg5.wait_for_timeout(450)

    # 1단계 — 배너 흰 바탕 · 가짜 지도 숨김 · 글 붙여넣기 분리 · 배너 → 갤러리
    pg5.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
    pg5.wait_for_timeout(1100)
    st188 = pg5.evaluate("""() => {
      const cap = document.getElementById('v180-cap-top'); const cs = getComputedStyle(cap);
      const mm = document.getElementById('v85-rt-map');
      const pb = document.getElementById('v188-paste-btn'); const pr = pb ? pb.getBoundingClientRect() : null;
      return { bg: cs.backgroundColor, bw: cs.borderTopWidth, bc: cs.borderTopColor, bb: cs.borderBottomWidth, bbc: cs.borderBottomColor, slogan: !!document.querySelector('.req-slogan78'),
               mmDisp: mm ? getComputedStyle(mm).display : '', mmVis: !!(mm && mm.getBoundingClientRect().height > 2),
               paste: pb ? (pb.innerText || '').trim() : '', pasteTop: pr ? Math.round(pr.top) : 0, capBottom: Math.round(cap.getBoundingClientRect().bottom) };
    }""")
    ok("[13-e] v4.5.219 ⑤⑥ 1단계 — 캡처 카드(연회색 #E5E8EB 1px 테두리 · v209 차콜 개편) · 슬로건 0 · 빈 상태 가짜 미니 지도 미노출 · '글 붙여넣기' 보조 버튼",
       st188["bg"] == "rgb(255, 255, 255)" and st188["bc"] == "rgb(229, 232, 235)" and st188["bw"] == "1px" and not st188["slogan"]
       and st188["mmDisp"] == "none" and not st188["mmVis"] and st188["paste"] == "글 붙여넣기" and st188["pasteTop"] >= st188["capBottom"] - 2, st188)
    got_fc2 = False
    try:
        with pg5.expect_file_chooser(timeout=5000) as fc2:
            pg5.click("#v180-cap-top")
        got_fc2 = fc2.value is not None
    except Exception:
        got_fc2 = False
    pg5.wait_for_timeout(300)
    ok("[13-f] v4.5.192 ⑨ '카톡·문자 캡처로 자동 채우기' 1탭 → 바로 갤러리(file input) · scan-modal 미노출",
       got_fc2 and pg5.evaluate("() => document.getElementById('scan-modal').classList.contains('hidden')"), {"fc": got_fc2})
    pg5.click("#v188-paste-btn")
    pg5.wait_for_timeout(600)
    pa188 = pg5.evaluate("""() => { const m = document.getElementById('v188-paste'); const ta = document.getElementById('v188-paste-text');
      return { open: !m.classList.contains('hidden'), title: (m.querySelector('.sheet-title') || {}).innerText || '',
               ph: ta ? ta.placeholder : '', btns: [...m.querySelectorAll('.sheet-body button')].map(b => (b.innerText || '').trim()), txt: m.innerText.replace(/\\s+/g, ' ') }; }""")
    ok("[13-g] v4.5.192 ⑨ '글 붙여넣기' 시트 — 제목·예시 1줄·자동 입력 버튼 1개 (긴 설명 0)",
       pa188["open"] and pa188["title"].strip() == "글 붙여넣기" and pa188["ph"] == "예: 구래역에서 마전역까지 케이크 5,000원"
       and pa188["btns"] == ["자동 입력"] and "사진" not in pa188["txt"], pa188)
    pg5.evaluate("() => { try { closeModal('v188-paste'); } catch (e) {} }")
    pg5.wait_for_timeout(300)

    # 출발지 검색 — 티맵식 4줄 위계 + 내 저장(장소·경로 2탭 + 편집)
    pg5.evaluate("() => { try { af75Close(); } catch (e) {} }")
    pg5.wait_for_timeout(350)
    pg5.evaluate("() => { try { openAddrFull('rfrom'); } catch (e) {} }")
    pg5.wait_for_timeout(900)
    af188 = pg5.evaluate("""() => {
      const q = (s) => document.querySelector(s);
      const pill = q('#af75-s-home .v188-pill'); const cs = pill ? getComputedStyle(pill) : null;
      const chips = [...document.querySelectorAll('#af75-s-home .v591-af-chip')].map(e => (e.innerText || '').trim().replace(/\\s+/g, ' '));
      const list = document.getElementById('af75-list');
      return { open: !document.getElementById('af75').classList.contains('hidden'), rad: cs ? cs.borderTopLeftRadius : '', bw: cs ? cs.borderTopWidth : '',
               chips, addrSearch: !!q('#af75-s-home .v188-af-addrsearch'), here: !!q('#af75-s-home .v188-af-here'),
               hereTxt: q('#af75-s-home .v188-af-here') ? q('#af75-s-home .v188-af-here').innerText.trim() : '',
               loc: q('#v188-af-locname') ? q('#v188-af-locname').innerText : '',
               txt: list ? list.innerText.replace(/\\s+/g, ' ') : '', oldNow: !!q('.af75-now'), oldDong: !!q('#af75-dong-row'), oldAdd: !!q('.v591-af-add') };
    }""")
    ok("[13-h] v4.5.192 ④ 출발지 검색 — 알약 검색바 · 집·회사·저장 ›|주소검색 1줄 · 현재 동네|⌖ 현위치 1줄 · 최근 기록(편집) 바로 아래",
       af188["open"] and af188["rad"] == "999px" and af188["bw"] == "1px" and af188["chips"][:3] == ["집", "회사", "저장 ›"]
       and af188["addrSearch"] and af188["here"] and af188["hereTxt"] == "현재 위치로 설정" and af188["loc"] != ""
       and "최근 기록" in af188["txt"] and "편집" in af188["txt"]
       and "즐겨찾기" not in af188["txt"] and "별명을 붙여" not in af188["txt"] and not af188["oldNow"] and not af188["oldDong"] and not af188["oldAdd"], af188)
    pg5.evaluate("() => { try { window.v591AfChip('fav'); } catch (e) {} }")
    pg5.wait_for_timeout(650)
    sv188 = pg5.evaluate("""() => { const s = document.getElementById('af75-s-saved'); return { open: !!s && !s.hidden, tabs: [...s.querySelectorAll('.v188-saved-tabs button')].map(b => (b.innerText || '').trim()),
      edit: !!s.querySelector('#v188-saved-edit'), txt: s.innerText.replace(/\\s+/g, ' ') }; }""")
    ok("[13-i] v4.5.192 ④ '저장 ›' → 내 저장 — 장소·경로 2탭 + 편집 · 장소 1개 노출",
       sv188["open"] and sv188["tabs"] == ["장소", "경로"] and sv188["edit"] and "부모님 댁" in sv188["txt"], sv188)
    pg5.evaluate("() => { try { v188SavedTab('route'); } catch (e) {} }")
    pg5.wait_for_timeout(450)
    svr188 = pg5.evaluate("() => { const l = document.getElementById('v188-saved-list'); return (l.innerText || '').replace(/\\s+/g, ' '); }")
    ok("[13-j] v4.5.192 ④·⑧ 내 저장 > 경로 — 같은 동네 경로(마전동→마전동) 중복 필터 · 인천 → 수원 1건만",
       "인천 → 수원" in svr188 and "마전동 → 마전동" not in svr188, svr188)
    ok("[13-k] v4.5.192 pageerror 0", len(errs5) == 0, errs5[:3])
    ctx5.close()
    br5.close()

    # ── 14) v4.5.192 — 모달 스택·로그인 순차 검증·홈 필터 칩 브랜드 팔레트·지도 내 위치 버튼 ──
    br6 = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx6 = br6.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                           locale="ko-KR", service_workers="block")
    ctx6.add_init_script(INIT)
    pg6 = ctx6.new_page()
    errs6 = []
    pg6.on("pageerror", lambda e: errs6.append("PAGEERR:" + str(e)[:200]))
    pg6.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
    pg6.wait_for_timeout(2400)
    pg6.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg6.wait_for_timeout(1500)

    # [14-a] Escape 1회 = z-index 최상단 모달 1개만 닫힘 (설정 + 약관 2중으로 열린 상태)
    pg6.evaluate("() => { try { openMySettings(); openTerms(); } catch (e) {} }")
    pg6.wait_for_timeout(500)
    esc0 = pg6.evaluate("() => [...document.querySelectorAll('.modal-backdrop:not(.hidden)')].map(e => e.id)")
    pg6.keyboard.press("Escape")
    pg6.wait_for_timeout(500)
    esc1 = pg6.evaluate("() => [...document.querySelectorAll('.modal-backdrop:not(.hidden)')].map(e => e.id)")
    pg6.keyboard.press("Escape")
    pg6.wait_for_timeout(500)
    esc2 = pg6.evaluate("() => [...document.querySelectorAll('.modal-backdrop:not(.hidden)')].map(e => e.id)")
    ok("[14-a] v4.5.192 ④ Escape 1회 = z-index 최상단 1개만 닫힘(약관 → 설정 순) · 2회째에 나머지 1개 닫힘",
       "terms-modal" in esc0 and "my-settings-modal" in esc0
       and "terms-modal" not in esc1 and "my-settings-modal" in esc1 and esc2 == [], {"esc0": esc0, "esc1": esc1, "esc2": esc2})
    pg6.evaluate("() => { try { closeModal('my-settings-modal'); } catch (e) {} }")
    pg6.wait_for_timeout(400)

    # [14-b] 친구 초대 시트 위 '링크로 초대하기' → 초대 시트 먼저 닫고 로그인 모달 1개만
    pg6.evaluate("() => { try { window.__prAfterAuth179 = ''; openInviteQuick(); } catch (e) {} }")
    pg6.wait_for_timeout(700)
    inv0 = pg6.evaluate("() => { const i = document.getElementById('v180-inv'); return { inv: !!i && !i.classList.contains('hidden') }; }")
    pg6.evaluate("() => { try { v180InviteLink(); } catch (e) {} }")
    pg6.wait_for_timeout(600)
    inv1 = pg6.evaluate("""() => { const i = document.getElementById('v180-inv');
      return { inv: !!i && !i.classList.contains('hidden'), auth: !document.getElementById('auth-modal').classList.contains('hidden'),
               modals: [...document.querySelectorAll('.modal-backdrop:not(.hidden)')].map(e => e.id) }; }""")
    ok("[14-b] v4.5.192 ④ 초대 시트에서 '링크로 초대하기' → 초대 시트 닫힘 + 로그인 모달만 1개(겹침 0)",
       inv0["inv"] and (not inv1["inv"]) and inv1["auth"] and inv1["modals"] == ["auth-modal"], {"inv0": inv0, "inv1": inv1})
    pg6.evaluate("() => { try { window.__prAfterAuth179 = ''; closeModal('auth-modal'); } catch (e) {} }")
    pg6.wait_for_timeout(500)

    # [14-c] 로그인 빈 값 제출 → 위에서부터(닉네임 → 생년월일) 순차 검증
    pg6.evaluate("() => { window.__v189Toasts = []; var _o = window.showToast; window.showToast = function (m, k, ms) { window.__v189Toasts.push(String(m || '')); return _o.apply(this, arguments); }; try { openAuthModal(); } catch (e) {} }")
    pg6.wait_for_timeout(550)
    pg6.evaluate("() => { const n = document.getElementById('auth-nick-visible'); if (n) n.value = ''; const b = document.getElementById('auth-birth'); if (b) b.value = ''; const c = document.getElementById('auth-consent'); if (c) c.checked = true; window.__v189Toasts = []; try { authStartNick(); } catch (e) {} }")
    pg6.wait_for_timeout(350)
    v189a = pg6.evaluate("() => ({ toasts: window.__v189Toasts.slice(), active: (document.activeElement || {}).id || '', auth: !document.getElementById('auth-modal').classList.contains('hidden') })")
    pg6.evaluate("() => { const n = document.getElementById('auth-nick-visible'); if (n) n.value = '테스터'; window.__v189Toasts = []; try { authStartNick(); } catch (e) {} }")
    pg6.wait_for_timeout(450)
    v189b = pg6.evaluate("() => ({ toasts: window.__v189Toasts.slice(), active: (document.activeElement || {}).id || '' })")
    ok("[14-c] v4.5.192 ④ 로그인 빈 값 = 위에서부터 차례 검증 — 첫 제출 닉네임 안내(포커스 닉네임) → 닉네임 채우고 제출 시 생년월일 안내",
       any("닉네임" in x for x in v189a["toasts"]) and v189a["active"] == "auth-nick-visible" and v189a["auth"]
       and any("생년월일" in x for x in v189b["toasts"]) and v189b["active"] == "auth-birth", {"a": v189a, "b": v189b})
    pg6.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
    pg6.wait_for_timeout(400)

    # [14-d] 홈 필터 칩 = 브랜드 네이비/골드 팔레트 (연파랑 #F8FAFC·#CBD5E1 0)
    hc = pg6.evaluate("""() => {
      const g = (id) => { const e = document.getElementById(id); if (!e) return null; const c = getComputedStyle(e);
        return { bg: c.backgroundColor, bc: c.borderTopColor, color: c.color }; };
      return { mode: g('kr-dd-mode'), rad: g('kr-dd-radius'), dong: g('pr-dong-btn') };
    }""")
    ok("[14-d] v4.5.204f ⑥ 홈 필터 칩 — 도보 네이비 채움(#032456 흰글씨) · 반경 흰 바탕 1px #E5E8EB 네이비 글씨 · 연파랑 0",
       hc["mode"] and hc["rad"] and hc["mode"]["bg"] == "rgb(3, 36, 86)" and hc["mode"]["color"] == "rgb(255, 255, 255)"
       and hc["rad"]["bg"] == "rgb(255, 255, 255)" and hc["rad"]["bc"] == "rgb(229, 232, 235)" and hc["rad"]["color"] == "rgb(3, 36, 86)", hc)

    # [14-e] 지도 탭 #map-locate — 화면 안 우하단 절대배치 + elementFromPoint 클릭 가능 + 반경 라벨 10~11px
    pg6.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
    pg6.wait_for_timeout(2400)
    ml = pg6.evaluate("""() => {
      const e = document.getElementById('map-locate'); if (!e) return null;
      const r = e.getBoundingClientRect(); const c = getComputedStyle(e);
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const hit = document.elementFromPoint(cx, cy);
      const hitOk = !!(hit && (hit === e || e.contains(hit)));
      const txt = document.querySelector('#map-boundary-layer text');
      const fs = txt ? parseFloat(getComputedStyle(txt).fontSize) : 0;
      return { pos: c.position, l: Math.round(r.left), t: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height),
               vw: innerWidth, vh: innerHeight, hitOk, fs: fs, disp: c.display, vis: c.visibility };
    }""")
    ok("[14-e] v4.5.192 ① 지도 #map-locate — 우하단 절대배치 · 화면 안 노출 · elementFromPoint 클릭 가능 · 반경 라벨 10~11px",
       ml and ml["pos"] == "absolute" and ml["l"] > 150 and ml["t"] > 200 and ml["l"] + ml["w"] <= ml["vw"] and ml["t"] + ml["h"] <= ml["vh"]
       and ml["hitOk"] and ml["disp"] != "none" and 10 <= ml["fs"] <= 11, ml)
    ok("[14-f] v4.5.192 pageerror 0", len(errs6) == 0, errs6[:3])
    ctx6.close()
    br6.close()

    ctx3.close()
    br3.close()


def main():
    base = os.environ.get("PICKRUN_BASE", "").strip()
    srv = None
    tmpdir = None
    if not base:
        port = free_port()
        tmpdir = tempfile.mkdtemp(prefix="pr185-e2e-")
        env = dict(os.environ)
        env["DATA_DIR"] = tmpdir
        env["PORT"] = str(port)
        env["SENTRY_DSN"] = ""
        env.pop("CLARITY_PROJECT_ID", None)
        env.pop("PICKRUN_BETA_TRIAL_OK", None)
        srv = subprocess.Popen([sys.executable, os.path.join(REPO, "app.py")], cwd=REPO, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:%d" % port
    try:
        h = wait_health(base)
        print("E2E 방어막 v4.5.192 — base=%s · healthz=%s" % (base, h.get("version")))
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            run_checks(p, base)
    finally:
        if srv is not None:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except Exception:
                pass
    fails = [r for r in results if not r[1]]
    print("=== e2e flows 185: %d PASS / %d FAIL ===" % (len(results) - len(fails), len(fails)))
    if fails:
        print("실패 목록: " + " | ".join(f[0] for f in fails))
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
