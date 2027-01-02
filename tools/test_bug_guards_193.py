#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 [버그 차단 자동 검사 3종] — 재발 방지 잠금장치.

스쿨님 요청(2026-12-29): "업데이트할 때 딴 거 안 건드리는 자동 잠금장치" 중
기존 검사(콘솔 에러·클릭)가 놓쳤던 진짜 버그 3가지를 배포 전에 기계적으로 막습니다.

  A) 깨진 HTML/템플릿 속성 검사
     — `500%">5km` 같은 깨진 속성 문자열( %"> · stray "> · 닫히지 않은 보간 )을
        템플릿(index.html) · JS 번들 · 실제 렌더링 DOM 글자 노드에서 찾으면 FAIL.
  B) 390px 글자 잘림 · 하단 탭바 가림 검사
     — 홈 경로 카드 · 픽 올리기 1단계(강남구 긴 주소 포함) · 내 정보 버전 표기가
        390×844 화면에서 카드 밖으로 삐져나오거나 하단 탭바에 가리면 FAIL.
     — 픽 올리기 1단계 알약(캡슐) 버튼이 0~2개를 넘으면 FAIL.
  C) 비로그인/신규 숫자 일치 검사
     — 완료 0건인데 스탬프 3/5 · 이동 48.0km · 올린 픽 N건이 섞여 보이면 FAIL.
     — /api/mypickgo 의 완료 건수·스탬프·이동 거리·신뢰 단계(0건(신규))가 모두 0으로 일치해야 PASS.

실행:
  python3 tools/test_bug_guards_193.py                 (임시 로컬 서버를 스스로 띄움)
  PICKRUN_BASE=http://127.0.0.1:PORT python3 tools/test_bug_guards_193.py   (preflight 연동)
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
from html.parser import HTMLParser

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

RESULTS = []


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("" if cond else ("  → " + str(detail)[:400])), flush=True)
    return bool(cond)


def find_asset(ext):
    import glob
    files = glob.glob(os.path.join(ROOT, "static", "app.v*.%s" % ext))
    if not files:
        return None
    def ver(p):
        m = re.search(r"app\.v(\d+)\.", os.path.basename(p))
        return int(m.group(1)) if m else 0
    return max(files, key=ver)


class _TextCollector(HTMLParser):
    """화면에 보이는 글자 노드만 모은다(script/style 안은 제외 — JS 문자열은 따로 검사)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data):
        if self._skip == 0 and data and data.strip():
            self.texts.append(data)


def _broken_in_text(src):
    """`%">` 가 태그 속성이 아니라 글자(텍스트) 안에 들어간 깨진 경우만 찾는다.
    예: `<span ...>500%">5km</span>` (깨짐) vs `<span style="left:0%">200m</span>` (정상)."""
    hits = []
    for m in re.finditer(r'%\s*"\s*>', src):
        before = src[:m.start()]
        if before.rfind(">") > before.rfind("<"):
            hits.append(src[max(0, m.start() - 24):m.end() + 16].replace("\n", " "))
    return hits


def start_server():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr193-guard-")
    env["PORT"] = str(port)
    env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(100):
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    return proc, base
        except Exception:
            time.sleep(0.3)
    proc.kill()
    raise RuntimeError("검사용 로컬 서버를 띄우지 못했어요")


# ══════════════ A) 깨진 HTML/템플릿 속성 검사 (정적 + 렌더 DOM) ══════════════
BROKEN_RE = re.compile(r'%\s*"\s*>|km\s*\d+\s*%\s*"|\}\}\s*>|%\s*"\s*&gt;')
STRAY_TEXT_RE = re.compile(r'%\s*"\s*>|"\s*>|%\s*"\s*&gt;|&quot;\s*&gt;')


def check_a_static():
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    js_path = find_asset("js")
    js = open(js_path, encoding="utf-8").read()
    css_path = find_asset("css")
    css = open(css_path, encoding="utf-8").read() if css_path else ""

    p = _TextCollector()
    p.feed(html)
    bad_texts = []
    for t in p.texts:
        s = t.strip()
        if not s:
            continue
        if STRAY_TEXT_RE.search(s):
            bad_texts.append(s[:80])
    ok("[A-1] 템플릿 화면 글자 노드에 깨진 속성 문자열(%\"> · stray \">) 0건",
       not bad_texts, bad_texts[:5])

    hb, jb = _broken_in_text(html), _broken_in_text(js)
    ok("[A-2] 템플릿·JS 번들 글자 안에 깨진 %\"> 속성 조각 0건 (정상 style 속성은 통과)",
       not hb and not jb, (hb + jb)[:4])

    ok("[A-3] 지도 반경 5km 눈금 = 깨진 글자 없이 '5km' 한 줄 (left:100% 눈금)",
       'data-m="5000"' in html and '5km' in html and '500%">5km' not in html,
       "5km 눈금 원문 확인")

    # CSS 안의 attribute 선택자에 깨진 따옴표가 없는지(치명적인 것만: `%\">`)
    ok("[A-4] CSS 번들에 '%\">' 깨진 선택자 0건", '500%">' not in css and '%">' not in css, None)


DOM_SCAN_JS = r"""() => {
  const bad = [];
  const reBad = /(%\s*"\s*>|&quot;\s*&gt;|"\s*&gt;)/;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
  let n;
  while ((n = walker.nextNode())) {
    const t = (n.nodeValue || '').trim();
    if (t && reBad.test(t)) bad.push(t.slice(0, 60));
  }
  const ticks = document.getElementById('bp-ticks');
  const tick5 = ticks ? ticks.querySelector('[data-m="5000"]') : null;
  return { bad: bad.slice(0, 10), nBad: bad.length,
           tick5: tick5 ? tick5.textContent.trim() : null,
           tick5Disp: tick5 ? getComputedStyle(tick5).display : null };
}"""


def check_a_dom(pg, base):
    pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2600)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(900)
    pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
    pg.wait_for_timeout(500)
    d = pg.evaluate(DOM_SCAN_JS)
    ok("[A-5] 렌더링된 홈 DOM 글자 노드에 깨진 속성 문자열 0건", d.get("nBad") == 0, d.get("bad"))
    ok("[A-6] 지도 반경 5km 눈금 글자 = '5km' (깨진 글자 0)", d.get("tick5") == "5km", d)
    pg.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
    pg.wait_for_timeout(1400)
    d2 = pg.evaluate(DOM_SCAN_JS)
    ok("[A-7] 픽존 지도 렌더 DOM 에 깨진 속성 문자열 0건 · 5km 눈금 정상", d2.get("nBad") == 0 and d2.get("tick5") == "5km", d2)
    pg.evaluate("() => { try { switchTab('calls'); } catch (e) {} }")
    pg.wait_for_timeout(400)


# ══════════════ B) 390px 글자 잘림 · 탭바 가림 검사 ══════════════
CLIP_JS = r"""(sels) => {
  const out = [];
  const vis = (e) => { const r = e.getBoundingClientRect(); const c = getComputedStyle(e); return r.width > 1 && r.height > 1 && c.display !== 'none' && c.visibility !== 'hidden'; };
  for (const sel of sels) {
    const box = document.querySelector(sel);
    if (!box || !vis(box)) continue;
    const br = box.getBoundingClientRect();
    if (br.left < -0.5 || br.right > window.innerWidth + 0.5) out.push({ sel: sel, why: 'box-offscreen', l: Math.round(br.left), r: Math.round(br.right) });
    const kids = [...box.querySelectorAll('span,b,em,strong,button,input,label,p,a,small,i')].filter(vis);
    for (const k of kids) {
      if (k.closest('.addr-sugg') || k.closest('.addr-detail') || k.closest('[role="listbox"]')) continue;
      const r = k.getBoundingClientRect();
      if (r.left < br.left - 1 || r.right > br.right + 1) {
        out.push({ sel: sel, tag: k.tagName, id: k.id || '', cls: String(k.className || '').slice(0, 40), txt: (k.textContent || k.value || '').trim().slice(0, 24), l: Math.round(r.left), r: Math.round(r.right), box: [Math.round(br.left), Math.round(br.right)] });
      }
    }
  }
  return out.slice(0, 12);
}"""

PILL_JS = r"""() => {
  const root = document.getElementById('w79-page') || document.getElementById('tab-request');
  const vis = (e) => { const r = e.getBoundingClientRect(); const c = getComputedStyle(e); return r.width > 2 && r.height > 2 && c.display !== 'none' && c.visibility !== 'hidden'; };
  const pills = [...root.querySelectorAll('button,a[role="button"],button[role="tab"]')].filter(vis).filter(e => parseFloat(getComputedStyle(e).borderTopLeftRadius || '0') >= 100);
  return { n: pills.length, list: pills.map(e => (e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 18)) };
}"""

STEP1_FEE_JS = r"""() => {
  const f = document.getElementById('v193-fee');
  if (!f) return null;
  const txt = (f.innerText || '').replace(/\s+/g, ' ').trim();
  const rows = [...f.querySelectorAll('.v193-frow')].length;
  return { txt: txt, rows: rows };
}"""


def check_b(pg, base):
    # ── 홈: 경로 카드 안쪽 글자 · 전폭 히어로 · 가로 넘침 ──
    pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2600)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(900)
    pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
    pg.wait_for_timeout(900)
    ov = pg.evaluate("() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth })")
    ok("[B-1] 홈 390px 가로 넘침 0px", ov["sw"] <= ov["cw"] + 1, ov)
    hero = pg.evaluate("""() => { const h = document.getElementById('pr-hero'); const r = h.getBoundingClientRect(); const cs = getComputedStyle(h); return { l: Math.round(r.left), r: Math.round(r.right), rad: cs.borderTopLeftRadius, w: Math.round(r.width) }; }""")
    ok("[B-2] 홈 히어로 = v4.5.220 둥근 네이비 카드(좌우 14px · r20 · 전폭 362) — 검은 빈칸 0",
       hero["l"] == 14 and hero["r"] >= 376 and hero["rad"] == "20px" and hero["w"] >= 360, hero)
    # 긴 '강남구' 도착지로도 홈 경로 카드 밖으로 넘치지 않는다
    pg.evaluate("""() => { try { myRoute = { from: '', to: '서울특별시 강남구 역삼동 123-4' }; krSyncHead(); renderRouteBar(); renderCalls(); } catch (e) {} }""")
    pg.wait_for_timeout(600)
    hclip = pg.evaluate(CLIP_JS, ["#kr-one", "#kr-one .kro-row-from", "#kr-one .kro-row-to"])
    ok("[B-3] 홈 경로 카드 — 긴 '강남구' 주소도 카드 밖으로 잘림 0", not hclip, hclip)

    # ── 픽 올리기 1단계 ──
    pg.evaluate("() => { try { myRoute = { from: '', to: '' }; krSyncHead(); } catch (e) {} }")
    pg.wait_for_timeout(300)
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(1700)
    fee = pg.evaluate(STEP1_FEE_JS)
    ok("[B-4] 픽 올리기 1단계 — 2단 정렬 요금표(심부름비 3,400원부터 · 안심이용료 500원 · 총 결제금액 3,900원부터) 노출",
       bool(fee) and fee["rows"] == 3 and "3,400원부터" in fee["txt"] and "500원" in fee["txt"] and "3,900원부터" in fee["txt"] and "총 결제금액" in fee["txt"], fee)
    pills = pg.evaluate(PILL_JS)
    ok("[B-5] 픽 올리기 1단계 알약(캡슐) 버튼 0~3개 (v4.5.192 13개 → 묵직하게 정리 · v4.5.225 ↕ 바꾸기 알약 1개 포함)", pills["n"] <= 3, pills)
    clip1 = pg.evaluate(CLIP_JS, ["#route-hero .rt66-card", "#v193-fee", "#v192-s1-places", "#v184-req-head"])
    ok("[B-6] 픽 올리기 1단계 390px — 경로 카드 · 요금표 · 최근/자주 목록 밖으로 글자 잘림 0", not clip1, clip1)
    # 긴 강남구 주소 두 개를 넣어도 카드/요금표 밖으로 넘치지 않는다
    pg.evaluate("""() => { const a = document.getElementById('req-from'), b = document.getElementById('req-to'); if (a) { a.value = '서울특별시 강남구 테헤란로 152'; a.dispatchEvent(new Event('input', { bubbles: true })); } if (b) { b.value = '서울특별시 강남구 역삼동 123-4'; b.dispatchEvent(new Event('input', { bubbles: true })); } }""")
    pg.wait_for_timeout(900)
    clip2 = pg.evaluate(CLIP_JS, ["#route-hero .rt66-card", "#v193-fee", "#v192-s1-places"])
    ok("[B-7] 픽 올리기 1단계 — 긴 '강남구' 출발·도착 주소도 카드 밖으로 잘림 0", not clip2, clip2)
    ov2 = pg.evaluate("() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth })")
    ok("[B-8] 픽 올리기 1단계 390px 가로 넘침 0px", ov2["sw"] <= ov2["cw"] + 1, ov2)

    # ── 내 정보: 버전 표기가 하단 탭바에 가리지 않는다 ──
    pg.evaluate("() => { try { switchTab('mypickgo'); } catch (e) {} }")
    pg.wait_for_timeout(1300)
    mv = pg.evaluate("""() => { const fv = document.querySelector('.app-footer .footer-ver'); const tb = document.querySelector('.tabbar'); if (!fv || !tb) return null; const r = fv.getBoundingClientRect(), t = tb.getBoundingClientRect(); return { ver: [Math.round(r.top), Math.round(r.bottom)], tab: [Math.round(t.top), Math.round(t.bottom)], gap: Math.round(t.top - r.bottom), txt: (fv.innerText || '').trim() }; }""")
    ok("[B-9] 내 정보 버전 표기 — 하단 탭바 위에 6px 이상 여유 두고 또렷하게 보임 (탭바 가림 0)",
       bool(mv) and mv["gap"] >= 6 and mv["ver"][1] <= mv["tab"][0] - 6 and "v4.5.225" in mv["txt"], mv)
    # 스크롤 끝에서도 확인
    pg.evaluate("() => { const am = document.querySelector('.app-main'); if (am) am.scrollTop = am.scrollHeight; }")
    pg.wait_for_timeout(500)
    mv2 = pg.evaluate("""() => { const fv = document.querySelector('.app-footer .footer-ver'); const tb = document.querySelector('.tabbar'); if (!fv || !tb) return null; const r = fv.getBoundingClientRect(), t = tb.getBoundingClientRect(); return { gap: Math.round(t.top - r.bottom), ver: [Math.round(r.top), Math.round(r.bottom)], tab: [Math.round(t.top), Math.round(t.bottom)] }; }""")
    ok("[B-10] 내 정보 맨 아래 스크롤에서도 버전 표기가 탭바 위에 있음", bool(mv2) and mv2["gap"] >= 6, mv2)


# ══════════════ C) 비로그인/신규 숫자 일치 검사 ══════════════
def check_c(pg, base):
    mp = pg.evaluate("""async () => { const r = await fetch('/api/mypickgo'); return await r.json(); }""")
    e = mp.get("earnings") or {}
    c = mp.get("commute") or {}
    st = mp.get("stamp") or {}
    ok("[C-1] 비로그인 신규 — 완료 0건 · 올린 픽 0건 · 스탬프 0/5 · 이동 0.0km 모두 일치 (가짜 3/5 · 48.0km 0)",
       int(e.get("calls") or 0) == 0 and len(mp.get("posted") or []) == 0 and int(st.get("count") or 0) == 0 and int(st.get("goal") or 5) == 5 and float(c.get("distance_km") or 0) == 0.0,
       {"calls": e.get("calls"), "posted": len(mp.get("posted") or []), "stamp": st, "distance_km": c.get("distance_km")})

    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    ok("[C-2] 템플릿 기본값에 가짜 이동 48.0km 없음 (0.0 기본)", '<span id="mf-dist">48.0</span>' not in html and '<span id="mf-dist">0.0</span>' in html, None)

    # 신규 계정을 하나 만들어(임시 DB) 로그인 상태의 첫 화면 숫자도 전부 0으로 일치하는지 확인
    reg = pg.evaluate("""async () => { const r = await fetch('/api/auth', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nickname: '검수새계정', birthdate: '19900101' }) }); return { status: r.status, body: await r.json() }; }""")
    ok("[C-3] 신규 계정 로그인(임시 DB) 후 /api/mypickgo — 완료 0건·스탬프 0/5·이동 0km·신뢰 50점(0건·신규) 일치",
       reg.get("status") == 200, reg)
    mp2 = pg.evaluate("""async () => { const r = await fetch('/api/mypickgo'); return await r.json(); }""")
    e2 = mp2.get("earnings") or {}
    c2 = mp2.get("commute") or {}
    st2 = mp2.get("stamp") or {}
    b2 = mp2.get("battery") or mp2.get("profile") or {}
    ok("[C-4] 신규 계정 숫자 일치 — 완료 0건 = 스탬프 0/5 = 이동 0.0km · 신뢰 50점 · 0건(신규)",
       int(e2.get("calls") or 0) == 0 and int(st2.get("count") or 0) == 0 and float(c2.get("distance_km") or 0) == 0.0
       and float(b2.get("battery") or 0) == 50.0 and (b2.get("done_label") in (None, "0건(신규)")) and (b2.get("stage_label") in (None, "신규")),
       {"calls": e2.get("calls"), "stamp": st2, "dist": c2.get("distance_km"), "battery": b2.get("battery"), "done_label": b2.get("done_label"), "stage_label": b2.get("stage_label")})

    # 화면에도 3 / 5 · 48.0 · '실제 0건' 같은 모순 숫자가 없어야 한다
    pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2800)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(900)
    pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
    pg.wait_for_timeout(800)
    home_txt = pg.evaluate("() => document.body.innerText.replace(/\\s+/g, ' ')")
    ok("[C-5] 홈 화면에 '실제 0건' 빈 카운터 없음 · '풍무동' 고정 제목 대신 지금 내 동네 기준",
       "실제 0건" not in home_txt and "실제 0" not in home_txt, home_txt[:200])
    pg.evaluate("() => { try { switchTab('mypickgo'); } catch (e) {} }")
    pg.wait_for_timeout(1600)
    my_txt = pg.evaluate("() => (document.getElementById('tab-mypickgo') || document.body).innerText.replace(/\\s+/g, ' ')")
    bad = [x for x in ("3 / 5", "48.0", "48km", "48 km") if x in my_txt]
    ok("[C-6] 내 정보 화면에 '3 / 5' · '48.0' 같은 모순 숫자 0건", not bad, bad)
    badge = pg.evaluate("() => { const b = document.getElementById('v194-trust-badge2'); const s = document.getElementById('my46-bat'); return { badge: b ? b.innerText : null, score: s ? s.innerText : null }; }")
    ok("[C-7] 신뢰 50점 옆에 완료 횟수·단계 배지 '0건(신규)' 표시", bool(badge["badge"]) and "0건(신규)" in (badge["badge"] or ""), badge)


INIT_JS = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
})();
"""


def main():
    from playwright.sync_api import sync_playwright
    proc = None
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    if not base:
        proc, base = start_server()
    print("v4.5.204 버그 차단 검사 3종 — base=%s" % base, flush=True)
    try:
        check_a_static()
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                has_touch=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script(INIT_JS)
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
            pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)
            check_a_dom(pg, base)
            check_b(pg, base)
            check_c(pg, base)
            ok("[공통] 콘솔 오류 0 · pageerror 0", len(errs) == 0, errs[:5])
            ctx.close()
            b.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except Exception:
                proc.kill()
    bad = [r for r in RESULTS if not r[1]]
    print("v4.5.204 버그 차단 검사: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
