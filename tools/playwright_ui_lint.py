# -*- coding: utf-8 -*-
"""픽런 UI·DOM 자동 린트 게이트 (v4.5.178) — 배포 전마다 자동 검사.

검사 4종 (하나라도 걸리면 FAIL · exit 1):
  1) 모든 입력칸(input/textarea, 화면에 보이는 것) font-size >= 16px  — 모바일 줌·튕김 원천 차단
  2) 픽존 지도 빈 상태(0건)에서 히어로 카드 등 빈 막대기 노출 0건 — TMI 부제 0건
  3) `가는 길` 실도로 선 첫/마지막 점 = 출발·도착 핀 좌표 · 핀 말풍선이 가시 영역(검색창 아래 ~ 시트 위) 안에 포함
  4) 개인번호 010-2715-3499 노출 0건(화면·HTML·JS·CSS) · 바깥 홈 카드 `...` 말줄임 0건

실행:
  SENTRY_DSN="" PICKRUN_BASE=https://pickrun.kr python3 tools/playwright_ui_lint.py
  (로컬: PICKRUN_BASE=http://127.0.0.1:<port>)
"""
import os
import re
import sys

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

BASE = os.environ.get("PICKRUN_BASE", "https://pickrun.kr").rstrip("/")
PHONE = "010-2715-3499"
VIEWPORTS = [(390, 844, "390x844"), (360, 800, "360x800")]

INIT_NEAR = """
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickgo_route', JSON.stringify({ from: '김포 마전동', to: '인천 검단동' }));
    localStorage.setItem('pr_my_dongs_v1', JSON.stringify({ v: 1, active: 1, items: [{ name: '마전동', addr: '경기 김포시 마전동', lat: 37.5981, lng: 126.6665 }, { name: '사우동', addr: '경기 김포시 사우동', lat: 37.6227, lng: 126.628 }] }));
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
  } catch (e) {}
  var mock = { getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 30); }, watchPosition: function () { return 1; }, clearWatch: function () {} };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
})();
"""

INIT_FAR = INIT_NEAR.replace("37.6120, longitude: 126.7326", "37.7500, longitude: 126.6000")

results = []


def ok(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (" — " + str(detail)[:260] if detail else ""), flush=True)


FS_SCAN_JS = r"""() => {
  const out = [];
  const els = document.querySelectorAll('input, textarea');
  for (const el of els) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const t = String(el.getAttribute('type') || 'text').toLowerCase();
    if (t === 'checkbox' || t === 'radio' || t === 'hidden') continue;
    const fs = parseFloat(cs.fontSize) || 0;
    if (fs < 16) out.push({ id: el.id || el.className || el.name || t, fs: Math.round(fs * 10) / 10 });
  }
  return out;
}"""

HOME_ELLIPSIS_JS = r"""() => {
  const cards = [...document.querySelectorAll('#call-list .call-card.v2')];
  const bad = [];
  cards.forEach((c, i) => {
    const all = [c, ...c.querySelectorAll('*')];
    all.forEach(e => {
      if (e.children.length && e.tagName !== 'DIV' && e.tagName !== 'SPAN' && e.tagName !== 'B') return;
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') return;
      if (e.clientWidth < 2) return;
      if (e.scrollWidth > e.clientWidth + 1) bad.push((e.className || e.tagName) + ':' + (e.innerText || '').replace(/\n+/g, ' ').slice(0, 30));
    });
    const tx = (c.innerText || '');
    if (tx.includes('...') || tx.includes('…')) bad.push('text-ellipsis:' + tx.replace(/\n+/g, ' ').slice(0, 40));
  });
  return { n: cards.length, bad: bad.slice(0, 12), nBad: bad.length };
}"""

EMPTY_BARS_JS = r"""() => {
  const sheet = document.getElementById('m46-sheet');
  if (!sheet) return { err: 'no-sheet' };
  const allowed = new Set(['m46-grip', 'm46-tabs', 'boundary-panel', 'map-call-list', 'v85-map-card']);
  const bars = [];
  [...sheet.children].forEach(c => {
    const r = c.getBoundingClientRect();
    const cs = getComputedStyle(c);
    if (cs.display === 'none' || r.height < 1) return;
    if (c.id === 'v85-map-card') {
      const has = (c.innerText || '').trim().length > 0;
      if (!has) bars.push('v85-map-card-empty(h=' + Math.round(r.height) + ')');
      return;
    }
    if (allowed.has(c.id) || c.classList.contains('m46-tabs') || c.classList.contains('m46-grip') || c.id === 'boundary-panel' || c.id === 'map-call-list') return;
    if ((c.innerText || '').trim().length === 0) bars.push((c.id || c.className || 'child') + '(h=' + Math.round(r.height) + ')');
  });
  const card = document.getElementById('v85-map-card');
  const cr = card ? card.getBoundingClientRect() : null;
  const cardVisible = !!(card && getComputedStyle(card).display !== 'none' && cr.height > 2 && cr.width > 2);
  const list = document.getElementById('map-call-list');
  return {
    bars: bars, cardVisible: cardVisible,
    listText: (list ? list.innerText : '').replace(/\n+/g, ' | ').slice(0, 160),
    listSpanN: list ? list.querySelectorAll('.map-radius-empty span').length : 0,
    listHtml: (list ? list.innerHTML : '').slice(0, 400)
  };
}"""

ROUTE_AUDIT_JS = r"""() => {
  try {
    const a = window.__prRouteAudit178 ? window.__prRouteAudit178() : null;
    const list = document.getElementById('map-call-list');
    return {
      aud: a,
      listText: (list ? list.innerText : '').replace(/\n+/g, ' | ').slice(0, 160),
      spanN: list ? list.querySelectorAll('.map-radius-empty span').length : 0,
      card: (() => { const c = document.getElementById('v85-map-card'); if (!c) return null; const r = c.getBoundingClientRect(); return { disp: getComputedStyle(c).display, h: Math.round(r.height) }; })()
    };
  } catch (e) { return { err: String(e) }; }
}"""

MODE_BAR_JS = r"""() => {
  const bar = document.getElementById('m46-mode-bar');
  if (!bar) return { ok: false, err: 'no-bar' };
  const r = bar.getBoundingClientRect();
  const btns = [...bar.querySelectorAll('button')].map(b => {
    const br = b.getBoundingClientRect(); const cs = getComputedStyle(b);
    return { t: b.textContent.trim(), h: Math.round(br.height), w: Math.round(br.width), sw: b.scrollWidth, cw: b.clientWidth, on: b.classList.contains('on'), bg: cs.backgroundColor, color: cs.color };
  });
  return { ok: true, h: Math.round(r.height), w: Math.round(r.width), x: Math.round(r.x), btns: btns };
}"""

# v4.5.187 — 홈 3D 히어로 제목·부제 말줄임 0건(양쪽 390×844·360×800) + 3D 일러스트 비겹침
HERO_CLIP184_JS = r"""() => {
  const t = document.getElementById('v179-hero-t');
  const s = document.getElementById('v179-hero-s');
  const art = document.querySelector('#pr-hero .v180-hero-art');
  const copy = document.querySelector('#pr-hero .v179-hero-copy');
  if (!t || !s || !art || !copy) return { ok: false, err: 'no-hero' };
  const R = e => e.getBoundingClientRect();
  const info = e => { const cs = getComputedStyle(e); return { t: (e.innerText || '').trim(), sw: e.scrollWidth, cw: e.clientWidth, right: Math.round(R(e).right * 10) / 10, fs: cs.fontSize, ov: cs.overflow, to: cs.textOverflow, disp: cs.display, vis: cs.visibility }; };
  const ti = info(t), si = info(s), ar = R(art);
  const clip = e => (e.sw > e.cw + 1) || /(\.\.\.|…)/.test(e.t);
  return { ok: true, title: ti, sub: si, artLeft: Math.round(ar.left * 10) / 10, artW: Math.round(ar.width), artH: Math.round(ar.height),
           titleClip: clip(ti), subClip: clip(si), titleOverlap: ti.right > ar.left + 0.5, subOverlap: si.right > ar.left + 0.5,
           artVisible: getComputedStyle(art).display !== 'none' && ar.width > 40 && ar.height > 40 };
}"""

# v4.5.187 — 픽 올리기 상단 임시저장·닫기 가로 1줄 우측 정렬
STEP3_HEAD184_JS = r"""() => {
  const d = document.getElementById('v180-draft-btn'), c = document.getElementById('v84-req-close'), h = document.querySelector('#tab-request .page-head.compact');
  if (!d || !c || !h) return { ok: false, err: 'no-head' };
  const acts = h.querySelector('.v184-head-acts');
  const db = d.getBoundingClientRect(), cb = c.getBoundingClientRect(), hb = h.getBoundingClientRect(), tb = h.querySelector('h1').getBoundingClientRect();
  const cs = acts ? getComputedStyle(acts) : null;
  return { ok: true, sameRow: Math.abs((db.top + db.bottom) / 2 - (cb.top + cb.bottom) / 2) <= 2, gap: Math.round(cb.left - db.right),
           inHead: h.contains(d) && h.contains(c), wrap: cs ? cs.flexWrap : '', rightAlign: Math.abs(cb.right - hb.right) <= 2,
           withTitle: Math.abs((db.top + db.bottom) / 2 - (tb.top + tb.bottom) / 2) <= 3, draftH: Math.round(db.height), closeH: Math.round(cb.height) };
}"""

# v4.5.183 — 지도 1줄 필터: [이동수단 ▾](#m46-mode) + 반경 5칸(.bp-presets) 한 줄 · 상단 mode-bar 제거
FILTER183_JS = r"""() => {
  const row = document.getElementById('m46-filter-row');
  const mode = document.getElementById('m46-mode');
  const presets = row ? row.querySelector('.bp-presets') : null;
  const bar = document.getElementById('m46-mode-bar');
  if (!row || !mode || !presets) return { ok: false, err: 'no-filter-row' };
  const rr = row.getBoundingClientRect();
  const mr = mode.getBoundingClientRect(); const mcs = getComputedStyle(mode);
  const btns = [...presets.querySelectorAll('button')].map(b => {
    const br = b.getBoundingClientRect(); const cs = getComputedStyle(b);
    return { t: b.textContent.trim(), h: Math.round(br.height), w: Math.round(br.width), y: Math.round(br.top), sw: b.scrollWidth, cw: b.clientWidth, on: b.classList.contains('active'), bg: cs.backgroundColor, color: cs.color };
  });
  const pr = presets.getBoundingClientRect();
  const barVis = !!(bar && getComputedStyle(bar).display !== 'none' && bar.getBoundingClientRect().height > 2);
  return { ok: true, rowH: Math.round(rr.height), rowW: Math.round(rr.width), rowTop: Math.round(rr.top),
           mode: { t: (mode.innerText || '').trim(), h: Math.round(mr.height), w: Math.round(mr.width), bg: mcs.backgroundColor, color: getComputedStyle(mode.querySelector('span') || mode).color, aria: mode.getAttribute('aria-label') || '' },
           presets: { w: Math.round(pr.width), h: Math.round(pr.height), y: Math.round(pr.top) },
           btns: btns, barVis: barVis, oneLine: (mode.getBoundingClientRect().top + mode.getBoundingClientRect().height / 2) > pr.top && (mode.getBoundingClientRect().top < pr.bottom) };
}"""

FILTER183_POP_JS = r"""() => {
  const pop = document.getElementById('m46-mode-pop');
  if (!pop) return { ok: false, err: 'no-pop' };
  const cs = getComputedStyle(pop);
  const r = pop.getBoundingClientRect();
  const items = [...pop.querySelectorAll('button')].map(b => ({ m: b.getAttribute('data-m') || '', t: (b.innerText || '').trim(), on: b.classList.contains('on'), bg: getComputedStyle(b).backgroundColor, color: getComputedStyle(b).color, h: Math.round(b.getBoundingClientRect().height) }));
  const btn = document.getElementById('m46-mode');
  const br = btn ? btn.getBoundingClientRect() : null;
  return { ok: true, vis: cs.display !== 'none' && r.height > 2, w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left), top: Math.round(r.top),
           inView: r.left >= 0 && r.right <= (window.innerWidth || 390) + 1 && r.top >= 0 && r.bottom <= (window.innerHeight || 800) + 1,
           items: items, expanded: btn ? btn.getAttribute('aria-expanded') : '', nearBtn: !!(br && Math.abs(r.top - br.bottom) < 120) };
}"""


# ══════════════════ v4.5.179 추가 규칙 (18) ══════════════════
V179_SCAN_JS = r"""() => {
  const vis = e => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return r.width > 2 && r.height > 2 && cs.display !== 'none' && cs.visibility !== 'hidden'; };
  const touchBad = [];
  const els = [...document.querySelectorAll('button, [role="button"], a[href], select, .tab-btn')].filter(vis)
    .filter(e => !e.closest('.leaflet-control-attribution') && !e.classList.contains('m46-grip'));
  for (const e of els) {
    const r = e.getBoundingClientRect();
    if (r.width >= 44 && r.height >= 44) continue;
    const b = getComputedStyle(e, '::before');
    let pseudoOk = false;
    if (b.content && b.content !== 'none' && b.display !== 'none') {
      const pw = parseFloat(b.width) || 0, ph = parseFloat(b.height) || 0;
      if (pw >= 44 && ph >= 44) pseudoOk = true;
    }
    if (!pseudoOk) touchBad.push((e.innerText || e.getAttribute('aria-label') || e.className || e.id || e.tagName).toString().replace(/\s+/g, ' ').slice(0, 16) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  const tabFs = [...document.querySelectorAll('.tabbar .tab-btn, .tabbar button')].filter(vis).map(e => parseFloat(getComputedStyle(e).fontSize));
  const cardFs = [...document.querySelectorAll('#call-list .call-card.v2 .cc-l2, #call-list .call-card.v2 .cc-l3, #call-list .call-card.v2 .cc-title, #call-list .call-card.v2 .cc-net74')].filter(vis).map(e => parseFloat(getComputedStyle(e).fontSize));
  const ctaBad = [...document.querySelectorAll('.btn-primary')].filter(vis).map(e => ({ t: (e.innerText || '').trim().slice(0, 10), fs: parseFloat(getComputedStyle(e).fontSize), fw: parseInt(getComputedStyle(e).fontWeight, 10) })).filter(x => x.fs < 16 || x.fw < 700);
  const ids = {}; document.querySelectorAll('[id]').forEach(e => { ids[e.id] = (ids[e.id] || 0) + 1; });
  const dupIds = Object.keys(ids).filter(k => ids[k] > 1);
  const al = {}; [...document.querySelectorAll('[aria-label]')].filter(vis).forEach(e => { const k = e.getAttribute('aria-label'); al[k] = (al[k] || 0) + 1; });
  const dupAria = Object.keys(al).filter(k => al[k] > 1 && k && k.length > 3).slice(0, 10);
  const tb = [...document.querySelectorAll('a[target="_blank"]')].filter(a => /^\/(privacy|terms|policy\/)/.test(a.getAttribute('href') || '')).length;
  const txt = document.body.innerText || '';
  return { touchBad: touchBad.slice(0, 10), nTouchBad: touchBad.length, tabFs, cardFs, ctaBad, dupIds: dupIds.slice(0, 10), dupAria,
           tb: tb, phone: txt.includes('010-2715-3499'), oldBrand: txt.includes('픽고'),
           netLabels: document.querySelectorAll('#call-list .v179-net').length, cards: document.querySelectorAll('#call-list .call-card.v2').length };
}"""

V179_DEFAULT_JS = r"""() => {
  const body = document.body;
  const exVis = [...document.querySelectorAll('.cc-exchip77')].filter(e => getComputedStyle(e).display !== 'none').length;
  const txt = body.innerText || '';
  let footPad = '';
  for (const sh of document.styleSheets) {
    try { for (const r of sh.cssRules) { if (r.selectorText && r.selectorText.includes('.gp172-foot') && r.cssText && r.cssText.includes('safe-area-inset-bottom')) footPad = r.cssText; } } catch (e) {}
  }
  return { hide: body.classList.contains('v594-hide-ex'), toggle: !!document.getElementById('v594-exhide'), exVis, showsEx: txt.includes('예시 숨기기'),
           cards: document.querySelectorAll('#call-list .call-card.v2').length, footPad };
}"""


def prep(pg, base):
    # v4.5.179 — 예시 픽은 기본 숨김(?review=1 전용)이라 린트는 심사용 쿼리로 연다
    pg.goto(base + "/?review=1", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    try:
        pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    except Exception:
        pass
    pg.wait_for_timeout(1500)
    try:
        pg.wait_for_function("() => document.querySelectorAll('#call-list .call-card.v2').length >= 3", timeout=9000)
    except Exception:
        pass
    pg.wait_for_timeout(800)


def scan_inputs(pg, tag, collected):
    viol = pg.evaluate(FS_SCAN_JS)
    for v in viol:
        collected.append("%s %s=%spx" % (tag, v.get("id"), v.get("fs")))


def run_viewport(p, w, h, tag):
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    errs = []

    # ── A) 가까운 동네(픽 있음): 입력칸 16px · 홈 카드 말줄임 · 개인번호 0 · 이동수단 바 ──
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True,
                        has_touch=True, locale="ko-KR", service_workers="block")
    ctx.add_init_script(INIT_NEAR)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)
    prep(pg, BASE)

    # 4-2) 바깥 홈 카드 ... 말줄임 0건
    he = pg.evaluate(HOME_ELLIPSIS_JS)
    ok("[%s] 홈 바깥 카드 말줄임 0건 (카드 %d장)" % (tag, he.get("n", 0)), he.get("n", 0) >= 3 and he.get("nBad", 1) == 0, he.get("bad"))

    # 4-3) v4.5.187 홈 3D 히어로 제목·부제 말줄임 0건 (scrollWidth <= clientWidth AND '...' 없음 · 3D 일러스트 비겹침)
    hc = pg.evaluate(HERO_CLIP184_JS)
    ok("[%s] 홈 3D 히어로 제목·부제 잘림 0건 — '택배는 내일, 픽런은 오늘.' / '동네 0~500m · 3,900원부터' · scrollWidth<=clientWidth · '...' 0 · 3D 비겹침" % tag,
       hc.get("ok") and hc["title"]["t"] == "택배는 내일, 픽런은 오늘." and hc["sub"]["t"] == "동네 0~500m · 3,900원부터"
       and not hc["titleClip"] and not hc["subClip"] and not hc["titleOverlap"] and not hc["subOverlap"]
       and hc["artVisible"] and hc["title"]["disp"] != "none" and hc["sub"]["disp"] != "none",
       {"title": hc.get("title"), "sub": hc.get("sub"), "artLeft": hc.get("artLeft"), "clip": [hc.get("titleClip"), hc.get("subClip")], "ov": [hc.get("titleOverlap"), hc.get("subOverlap")]})

    # 1) 입력칸 font-size >= 16px — 홈·지도·올리기 1~3단계·내 정보·로그인 시트·내 동네 시트
    collected = []
    scan_inputs(pg, "home", collected)
    try:
        pg.evaluate("() => { try { openAuthModal(); } catch (e) {} }")
        pg.wait_for_timeout(700)
        scan_inputs(pg, "auth", collected)
        auth_fs = pg.evaluate("""() => [...document.querySelectorAll('#auth-nick-visible,#auth-birth')].map(e => ({id:e.id, fs:getComputedStyle(e).fontSize, bw:getComputedStyle(e.closest('.auth-nick-wrap')).borderTopWidth, os:getComputedStyle(document.querySelector('#auth-modal .modal-sheet')).overscrollBehavior}))""")
        ok("[%s] 로그인 시트 닉네임·생년월일 입력 16px · 테두리 1px · overscroll contain" % tag,
           all(float(x["fs"].replace("px", "")) >= 16 and x["bw"] == "1px" for x in auth_fs) and all(x["os"] in ("contain",) for x in auth_fs), auth_fs)
        pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
        pg.wait_for_timeout(400)
    except Exception as e0:
        ok("[%s] 로그인 시트 입력 16px" % tag, False, str(e0)[:120])

    try:
        pg.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
        pg.wait_for_timeout(3000)
        scan_inputs(pg, "map", collected)
        mb = pg.evaluate(FILTER183_JS)
        # v4.5.183 — 지도 1줄 필터: [이동수단 ▾] 차콜 버튼 + 반경 5칸(200m·300m·500m·1km·2km) 한 줄 · 줄바꿈/잘림 0 · 상단 mode-bar 제거
        ok("[%s] 지도 1줄 필터 — [이동수단 ▾] 차콜 버튼(#191F28 흰글씨) + 반경 5칸 한 줄 · 34px · 잘림 0 · 상단 mode-bar 제거" % tag,
           mb.get("ok") and not mb.get("barVis") and mb.get("mode", {}).get("bg") == "rgb(25, 31, 40)"
           and mb["mode"].get("color") == "rgb(255, 255, 255)" and mb["mode"].get("h") == 34 and mb["mode"].get("t") in ("도보", "자전거", "오토바이", "자동차", "대중교통")
           and len(mb.get("btns", [])) == 5 and all(x["sw"] <= x["cw"] + 1 and x["h"] == 28 for x in mb["btns"])
           and len(set(x["y"] for x in mb["btns"])) == 1 and mb["oneLine"]
           and sum(1 for x in mb["btns"] if x["on"]) == 1 and [x["t"] for x in mb["btns"]] == ["200m", "300m", "500m", "1km", "2km"]
           and any(x["on"] and x["bg"] == "rgb(255, 255, 255)" and x["color"] == "rgb(25, 31, 40)" for x in mb["btns"]),
           {"rowH": mb.get("rowH"), "mode": mb.get("mode"), "btns": [(x["t"], x["w"], x["sw"], x["cw"], x["y"], x["on"], x["bg"]) for x in mb.get("btns", [])]})
        # v4.5.183 — [이동수단 ▾] 눌러 팝오버 열림: 도보·대중교통·자전거·오토바이·자동차 순서 · 화면 안 · 선택 차콜/노란 ✓
        try:
            pg.evaluate("() => { try { toggleMapModePop94(); } catch (e) {} }")
            pg.wait_for_timeout(350)
            pop = pg.evaluate(FILTER183_POP_JS)
            ok("[%s] 이동수단 팝오버 — 도보·대중교통·자전거·오토바이·자동차 5개 순서 · 화면 안 · 선택 항목 #191F28 흰글씨 · aria-expanded" % tag,
               pop.get("ok") and pop.get("vis") and pop.get("inView") and pop.get("expanded") == "true"
               and [x["m"] for x in pop.get("items", [])] == ["walk", "transit", "bike", "moto", "car"]
               and [x["t"] for x in pop.get("items", [])] == ["도보", "대중교통", "자전거", "오토바이", "자동차"]
               and all(x["h"] == 40 for x in pop.get("items", [])) and sum(1 for x in pop.get("items", []) if x["on"]) == 1
               and any(x["on"] and x["bg"] == "rgb(25, 31, 40)" and x["color"] == "rgb(255, 255, 255)" for x in pop.get("items", [])),
               {"vis": pop.get("vis"), "inView": pop.get("inView"), "w": pop.get("w"), "h": pop.get("h"), "items": [(x["m"], x["t"], x["on"], x["bg"]) for x in pop.get("items", [])]})
            pg.evaluate("() => { try { toggleMapModePop94(); } catch (e) {} }")
            pg.wait_for_timeout(250)
        except Exception as e2:
            ok("[%s] 이동수단 팝오버 열림" % tag, False, str(e2)[:140])
        pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
        pg.wait_for_timeout(500)
        pg.evaluate("() => { try { w79GoStep(2); } catch (e) {} }")
        pg.wait_for_timeout(900)
        scan_inputs(pg, "step2", collected)
        pg.evaluate("() => { try { w79GoStep(3); } catch (e) {} }")
        pg.wait_for_timeout(900)
        scan_inputs(pg, "step3", collected)
        hd184 = pg.evaluate(STEP3_HEAD184_JS)
        ok("[%s] 픽 올리기 상단 — 임시저장·닫기 가로 1줄 우측 정렬(같은 행 · gap 8 · flex-wrap nowrap · 제목과도 같은 행)" % tag,
           hd184.get("ok") and hd184["sameRow"] and hd184["inHead"] and hd184["gap"] == 8 and hd184["wrap"] == "nowrap"
           and hd184["rightAlign"] and hd184["withTitle"] and hd184["draftH"] == hd184["closeH"], hd184)
        pg.evaluate("() => { try { switchTab('mypickgo'); } catch (e) {} }")
        pg.wait_for_timeout(800)
        pg.evaluate("() => { try { prDongOpen145(); } catch (e) {} }")
        pg.wait_for_timeout(700)
        scan_inputs(pg, "dong", collected)
        dong = pg.evaluate("""() => {
          const t = document.querySelector('#pr-dong-sheet .pr145-title');
          const sub = document.querySelector('#pr-dong-sheet .pr145-sub');
          const rows = [...document.querySelectorAll('#pr-dong-sheet .pd145-row')];
          const add = document.querySelector('#pr-dong-sheet .pd145-add');
          const note = document.getElementById('pr-dong-full-note');
          return { title: t ? t.innerText.trim() : '', subDisp: sub ? getComputedStyle(sub).display : '', rows: rows.map(r => (r.innerText || '').replace(/\\n+/g, ' | ').trim()), delN: document.querySelectorAll('#pr-dong-sheet .pd145-del').length,
                   addDisp: add ? getComputedStyle(add).display : '', noteDisp: note ? getComputedStyle(note).display : '', noteTxt: note ? note.innerText : '' };
        }""")
        ok("[%s] 내 동네 시트 — 제목 '내 동네 (최대 2곳)' · 부제 숨김 · 1줄 행 2개 + × 삭제 · 2곳 꽉 참 안내 1줄" % tag,
           dong["title"] == "내 동네 (최대 2곳)" and dong["subDisp"] == "none" and len(dong["rows"]) == 2 and dong["delN"] == 2
           and all(len(r.split(" | ")) <= 2 and (len(r.split(" | ")) == 1 or r.split(" | ")[1] == "지금") for r in dong["rows"])
           and dong["addDisp"] == "none" and dong["noteDisp"] != "none" and "×" in dong["noteTxt"], dong)
        pg.evaluate("() => { try { prDongClose145(); } catch (e) {} }")
        pg.wait_for_timeout(200)
    except Exception as e1:
        ok("[%s] 입력칸 16px 스캔(지도·올리기·내 동네)" % tag, False, str(e1)[:120])

    ok("[%s] 보이는 입력칸 font-size >= 16px (위반 0건)" % tag, len(collected) == 0, collected[:8])

    # 4-1) 개인번호 0건 — 화면·HTML·JS·CSS
    ph = pg.evaluate("""async (phone) => {
      const h = await fetch('/').then(r => r.text());
      const m = h.match(/\\/static\\/app\\.v\\d+\\.js/);
      const jurl = m ? m[0] : '/static/app.v45178.js';
      const j = await fetch(jurl).then(r => r.text());
      const cjson = jurl.replace(/\\.js$/, '.css');
      const c = await fetch(cjson).then(r => r.text()).catch(() => '');
      return { body: (document.body.innerText || '').includes(phone), h: h.includes(phone), j: j.includes(phone), c: c.includes(phone), jurl: jurl };
    }""", PHONE)
    ok("[%s] 개인번호 010-2715-3499 노출 0건 (화면·HTML·JS·CSS)" % tag,
       not (ph["body"] or ph["h"] or ph["j"] or ph["c"]), ph)

    # 2-0) 지도(픽 있음)에서도 빈 막대기 0건
    try:
        pg.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
        pg.wait_for_timeout(2600)
        eb_near = pg.evaluate(EMPTY_BARS_JS)
        ok("[%s] 지도(픽 있음) 빈 막대기 0건 · 히어로 카드 내용 있음" % tag, not eb_near.get("bars") and eb_near.get("cardVisible") is True, eb_near.get("bars"))
    except Exception as e2:
        ok("[%s] 지도 빈 막대기 0건" % tag, False, str(e2)[:120])
    ctx.close()

    # ── B) 먼 동네(0건): 빈 상태 빈 막대기 0건 · TMI 부제 0건 · 가는 길 선 끝점=핀 & 가시 영역 포함 ──
    ctx2 = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True,
                         has_touch=True, locale="ko-KR", service_workers="block")
    ctx2.add_init_script(INIT_FAR)
    pg2 = ctx2.new_page()
    pg2.on("pageerror", lambda e: errs.append("PAGEERR2:" + str(e)[:160]))
    pg2.on("console", lambda m: errs.append("console2:" + m.text[:160]) if m.type == "error" else None)
    prep(pg2, BASE)
    pg2.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
    pg2.wait_for_timeout(3400)

    eb = pg2.evaluate(EMPTY_BARS_JS)
    ok("[%s] 지도 0건 — 빈 막대기 0건 · 히어로 카드 숨김" % tag,
       not eb.get("bars") and eb.get("cardVisible") is False, {"bars": eb.get("bars"), "cardVisible": eb.get("cardVisible"), "h": eb.get("listHtml", "")[:120]})
    ok("[%s] 지도 0건 문구 — '300m 안에 픽이 없어요' + [반경 넓히기]만 (TMI 부제 0)" % tag,
       ("안에 픽이 없어요" in eb.get("listText", "")) and ("반경 넓히기" in eb.get("listText", ""))
       and eb.get("listSpanN", 1) == 0 and "반경을 넓히면" not in eb.get("listText", "") and "바로 나타나요" not in eb.get("listText", ""),
       eb.get("listText"))

    # 가는 길 탭
    pg2.evaluate("() => { try { setMapSheetTab('route'); } catch (e) {} }")
    try:
        pg2.wait_for_function("() => { try { const a = window.__prRouteAudit178 && window.__prRouteAudit178(); return !!(a && a.ok); } catch (e) { return false; } }", timeout=12000)
    except Exception:
        pass
    pg2.wait_for_timeout(1200)
    ra = pg2.evaluate(ROUTE_AUDIT_JS)
    a = ra.get("aud") or {}
    ok("[%s] 가는 길 — 선 끝점 = 출발·도착 핀 좌표 일치(단일 소스)" % tag,
       bool(a.get("ok")) and a.get("fromMatch") is True and a.get("toMatch") is True and a.get("pinGapFrom", 99) <= 6 and a.get("pinGapTo", 99) <= 6,
       {"engine": a.get("engine"), "snap": a.get("snap"), "n": a.get("n"), "fromMatch": a.get("fromMatch"), "toMatch": a.get("toMatch"), "gap": (a.get("pinGapFrom"), a.get("pinGapTo"))})
    ok("[%s] 가는 길 — 출발·도착 핀·경로 끝점 모두 가시 영역(검색창 아래 ~ 시트 위) 안 · 확대·이동수단 바와 겹침 0" % tag,
       bool(a.get("ok")) and a.get("inViewFrom") is True and a.get("inViewTo") is True and a.get("pinInViewFrom") is True and a.get("pinInViewTo") is True and a.get("pinClear") is True,
       {"vis": (a.get("visTop"), a.get("visBottom")), "proj": (a.get("projFrom"), a.get("projTo")), "inView": (a.get("inViewFrom"), a.get("inViewTo"), a.get("pinInViewFrom"), a.get("pinInViewTo")), "pinClear": a.get("pinClear")})
    ok("[%s] 가는 길 — 경로선 모든 점이 화면 좌우 16px 안쪽(잘림 0)" % tag,
       bool(a.get("ok")) and a.get("edgeOk") is True, {"ext": a.get("ext"), "W": w})
    ok("[%s] 가는 길 0건 문구 — '이 경로 주변에 픽이 없어요' + [주변 전체 보기]만 (TMI 부제 0 · 히어로 숨김)" % tag,
       ("이 경로 주변에 픽이 없어요" in ra.get("listText", "")) and ("주변 전체 보기" in ra.get("listText", ""))
       and ra.get("spanN", 1) == 0 and "반경을 넓히거나" not in ra.get("listText", "")
       and (ra.get("card") or {}).get("disp") == "none",
       ra.get("listText"))

    ok("[%s] 콘솔 오류 0 · pageerror 0" % tag, len(errs) == 0, errs[:4])
    ctx2.close()
    b.close()


def run_v179_rules(p, w, h, tag):
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    errs = []
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR", service_workers="block")
    ctx.add_init_script(INIT_NEAR)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)
    prep(pg, BASE)
    r = pg.evaluate(V179_SCAN_JS)
    ok("[%s] v179 터치 타깃 44×44 (::before 허용) 위반 0" % tag, r["nTouchBad"] == 0, r["touchBad"])
    ok("[%s] v179 하단 탭 글씨 ≥12px" % tag, len(r["tabFs"]) >= 4 and all(x >= 12 for x in r["tabFs"]), r["tabFs"])
    ok("[%s] v179 본문(카드) 글씨 ≥13px" % tag, len(r["cardFs"]) > 0 and all(x >= 13 for x in r["cardFs"]), r["cardFs"][:8])
    ok("[%s] v179 주 CTA 16px Bold" % tag, len(r["ctaBad"]) == 0, r["ctaBad"][:4])
    ok("[%s] v179 중복 id 0 · aria-label 중복 0" % tag, not r["dupIds"] and not r["dupAria"], {"ids": r["dupIds"], "aria": r["dupAria"]})
    ok("[%s] v179 내부 문서링크 target=_blank 0" % tag, r["tb"] == 0, r["tb"])
    ok("[%s] v179 개인번호·구브랜드 '픽고' 0" % tag, not r["phone"] and not r["oldBrand"], {"phone": r["phone"], "old": r["oldBrand"]})
    ok("[%s] v179 카드 금액 옆 '실수령' 라벨(모든 카드)" % tag, r["cards"] > 0 and r["netLabels"] >= r["cards"], {"cards": r["cards"], "net": r["netLabels"]})
    # 파랑 0건 · window.open 내부 경로 0건 · 공용 CSS/JS 원문
    src = pg.evaluate(r"""async () => {
      const h = await fetch('/').then(r => r.text());
      const m = h.match(/\/static\/app\.v\d+\.(js)|(\/static\/app\.v\d+\.css)/g) || [];
      const js = (m.find(x => x.endsWith('.js')) || '');
      const css = (m.find(x => x.endsWith('.css')) || js.replace(/\.js$/, '.css'));
      const j = js ? await fetch(js).then(r => r.text()) : '';
      const c = css ? await fetch(css).then(r => r.text()) : '';
      return { h: h, j: j, c: c };
    }""")
    # v4.5.182 P0-20 — 검색어 일치 하이라이트(.pr-q-hl)만 파랑 #2563EB 예외로 허용
    _css_blue = re.sub(r"\.pr-q-hl\s*\{[^}]*\}", "", src["c"], flags=re.S)
    allsrc = (src["h"] + src["j"] + _css_blue).upper()
    ok("[%s] v179 파랑 #1B64DA · #2563EB 0건 (HTML·JS·CSS · .pr-q-hl 검색 하이라이트만 예외)" % tag, "1B64DA" not in allsrc and "2563EB" not in allsrc,
       {"html": src["h"].upper().count("#1B64DA") + src["h"].upper().count("#2563EB"), "js": src["j"].upper().count("#1B64DA") + src["j"].upper().count("#2563EB"), "css": _css_blue.upper().count("#1B64DA") + _css_blue.upper().count("#2563EB"), "hl": src["c"].upper().count("#2563EB")})
    _wo_bad = [x for x in re.findall(r"window\.open\([^)]{0,60}", src["j"]) if x.lstrip("window.open(").lstrip("\"'").startswith("/") and "/shop/qr" not in x]
    ok("[%s] v179 window.open 내부 문서·페이지 0건 (외부 지도·/shop/qr 예외)" % tag, not _wo_bad, _wo_bad[:3])
    ok("[%s] v179 공지·화면 과장 문구 '5초면'·'5초 등록' 0" % tag, ("5초면 올려요" not in src["h"]) and ("5초면 맡겨요" not in src["h"]), "")
    # 고객안내센터 .pay-strip flex 깨짐 제거 + 중복 부제·인용 박스 0
    pg.evaluate("() => { try { openSub('cs'); } catch (e) {} }")
    pg.wait_for_timeout(600)
    cs = pg.evaluate("""() => { const s = document.getElementById('sub-cs'); if (!s || s.classList.contains('hidden')) return null; const ps = s.querySelector('.pay-strip'); const r = ps ? ps.getBoundingClientRect() : null; return { disp: ps ? getComputedStyle(ps).display : '', lines: ps ? Math.round((r.height) / Math.max(12, parseFloat(getComputedStyle(ps).fontSize) * 1.5)) : 0, quote: s.querySelectorAll('.intro-quote').length, txt: ps ? ps.innerText : '' }; }""")
    ok("[%s] v179 고객안내센터 .pay-strip = block 한 문단 · 인용 박스 0" % tag, cs and cs["disp"] == "block" and cs["quote"] == 0 and "맡기는 분" in cs["txt"] and "픽러너" in cs["txt"], cs)
    pg.evaluate("() => { try { backToMy(); } catch (e) {} }")
    pg.wait_for_timeout(300)
    # 게스트도 초대 모달 열람 (로그인 벽 0)
    pg.evaluate("() => { try { openInviteQuick(); } catch (e) {} }")
    pg.wait_for_timeout(600)
    inv = pg.evaluate("() => { const m = document.getElementById('invite-modal'); const p180 = document.getElementById('v180-inv'); const inv180 = !!(p180 && !p180.classList.contains('hidden')); return { open: !!(m && !m.classList.contains('hidden')) || inv180, inv180: inv180, auth: !document.getElementById('auth-modal').classList.contains('hidden') }; }")
    ok("[%s] 초대 게스트 열람 가능(로그인 벽 0) — v4.5.180 풀스크린 포스터 포함" % tag, inv["open"] and not inv["auth"], inv)
    ok("[%s] v179 콘솔 오류 0 · pageerror 0" % tag, len(errs) == 0, errs[:4])
    ctx.close()

    # 기본 화면: 예시 숨김 · 개발 토글 0 · safe-area
    ctx2 = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR", service_workers="block")
    ctx2.add_init_script(INIT_NEAR)
    pg2 = ctx2.new_page()
    pg2.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
    pg2.wait_for_timeout(2500)
    d = pg2.evaluate(V179_DEFAULT_JS)
    ok("[%s] v179 기본 화면 = 예시·배지·토글 숨김 (v594-hide-ex)" % tag, d["hide"] and not d["toggle"] and d["exVis"] == 0 and not d["showsEx"] and d["cards"] == 0, d)
    _fp = (d["footPad"] or "").replace(" ", "")
    _fpu = _fp.upper()
    ok("[%s] v183 기프트픽 하단 CTA 바 safe-area (calc(14px + env(safe-area-inset-bottom)) · 흰색 · 1px #E5E8EB)" % tag,
       "env(safe-area-inset-bottom" in _fp and ("calc(14px" in _fp or "max(16px" in _fp)
       and ("RGB(229,232,235)" in _fpu or "#E5E8EB" in _fpu) and ("RGB(255,255,255)" in _fpu or "#FFFFFF" in _fpu), (d["footPad"] or "")[:160])
    ctx2.close()
    b.close()


# ══════════════════════════════════════════════════════════════════════════
# v4.5.187 — 홈 필터줄 '가는 길만' 토글·칩 rect 겹침 0px 자동 검사 (영구)
#   ON(노랑)·OFF(흰) × 도보·대중교통 × 글씨 1.0x·1.15x — 스위치 트랙·노브가
#   라벨('가는 길만')을 절대 덮지 않는지 getBoundingClientRect()로 실측.
#   (실폰 360px 캡처: 토글 동그라미가 '가'를 덮어 '는 길만'으로 잘려 보이던 버그)
# ══════════════════════════════════════════════════════════════════════════
TOGGLE_SCALE_JS = r"""(scale) => {
  const row = document.getElementById('kr-filters');
  if (!row) return;
  const els = [...row.querySelectorAll('*')].filter(e => !e.closest('svg'));
  els.forEach(e => {
    if (!e.dataset.prOrigFs) e.dataset.prOrigFs = getComputedStyle(e).fontSize;
    if (scale === 1) e.style.removeProperty('font-size');
    else e.style.setProperty('font-size', (parseFloat(e.dataset.prOrigFs) * scale) + 'px', 'important');
  });
}"""

TOGGLE_MEASURE_JS = r"""() => {
  const q = (s) => document.querySelector(s);
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
  const sw = q('#kr-route-only'), tr = sw && sw.querySelector('.ks-track'), kn = tr && tr.querySelector('i'), lb = q('#kr-route-only-t');
  if (!sw || !tr || !kn || !lb) return { ok: false, missing: true };
  const row = q('#kr-filters');
  const items = [q('#kr-dd-mode'), q('#kr-dd-radius'), sw, q('#lt-sort')].filter(Boolean);
  const rs = items.map(R);
  let overlap = 0, overlapPair = '';
  for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) {
    const a = rs[i], b = rs[j];
    const sameLine = a.t < b.b - 1 && b.t < a.b - 1;
    if (!sameLine) continue;
    const ov = Math.min(a.r, b.r) - Math.max(a.l, b.l);
    if (ov > overlap) { overlap = ov; overlapPair = (items[i].id || 'chip') + '↔' + (items[j].id || 'chip'); }
  }
  const trR = R(tr), knR = R(kn), lbR = R(lb), swR = R(sw);
  return {
    ok: true, checked: sw.getAttribute('aria-checked'),
    trackW: Math.round(trR.w * 100) / 100, trackGap: Math.round((lbR.l - trR.r) * 100) / 100,
    knobGap: Math.round((lbR.l - knR.r) * 100) / 100, knobInsideTrack: knR.l >= trR.l - 0.6 && knR.r <= trR.r + 0.6,
    labelTxt: (lb.textContent || '').trim(), labelOverflow: lb.scrollWidth - lb.clientWidth,
    overlap: Math.round(overlap * 100) / 100, overlapPair,
    rowOverflow: row.scrollWidth - row.clientWidth, rightMost: Math.round(Math.max(...rs.map(r => r.r)) * 10) / 10, vw: window.innerWidth,
    itemsW: rs.map(r => Math.round(r.w * 10) / 10),
  };
}"""


def run_toggle_overlap_rules(p, w, h, tag):
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        locale="ko-KR", service_workers="block")
    ctx.add_init_script(INIT_NEAR)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2600)
    try:
        pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    except Exception:
        pass
    pg.wait_for_timeout(1300)
    for mode in ("walk", "transit"):
        pg.evaluate("(m) => { try { setTransit(m); } catch (e) {} }", mode)
        pg.wait_for_timeout(350)
        for scale in (1, 1.15):
            pg.evaluate(TOGGLE_SCALE_JS, scale)
            pg.wait_for_timeout(200)
            pg.evaluate("() => { const b = document.getElementById('kr-route-only'); if (b && b.getAttribute('aria-checked') === 'true') b.click(); }")
            pg.wait_for_timeout(350)
            off = pg.evaluate(TOGGLE_MEASURE_JS)
            pg.evaluate("() => { const b = document.getElementById('kr-route-only'); if (b && b.getAttribute('aria-checked') !== 'true') b.click(); }")
            pg.wait_for_timeout(520)
            on = pg.evaluate(TOGGLE_MEASURE_JS)
            pg.evaluate("() => { const b = document.getElementById('kr-route-only'); if (b && b.getAttribute('aria-checked') === 'true') b.click(); }")
            pg.wait_for_timeout(250)
            for state, m, want in (("OFF", off, "false"), ("ON", on, "true")):
                cond = (m.get("ok") and m.get("checked") == want and m.get("labelTxt") == "가는 길만"
                        and m.get("trackW", 0) >= 24 and m.get("trackGap", -1) >= 0 and m.get("knobGap", -1) >= 0
                        and m.get("knobInsideTrack") and m.get("labelOverflow", 1) <= 0
                        and m.get("overlap", 1) <= 0 and m.get("rowOverflow", 1) <= 0
                        and m.get("rightMost", 9999) <= m.get("vw", 0) - 8)
                ok("[%s] v4.5.187 '가는 길만' 토글↔글자 겹침 0px — %s · 글씨 %sx · %s (트랙 %.1fpx · 노브↔글자 %.1fpx · 칩 겹침 %.1fpx)" % (tag, mode, scale, state, m.get("trackW", 0), m.get("knobGap", 0), m.get("overlap", 0)),
                   cond, m)
    ok("[%s] v4.5.187 필터줄 토글 검사 pageerror 0" % tag, len(errs) == 0, errs[:3])
    ctx.close()
    b.close()


def main():
    print("UI·DOM 린트 — BASE:", BASE, flush=True)
    try:
        with sync_playwright() as p:
            for (w, h, tag) in VIEWPORTS:
                print("\n=== %s ===" % tag, flush=True)
                run_viewport(p, w, h, tag)
                print("--- v4.5.179 규칙 [%s] ---" % tag, flush=True)
                run_v179_rules(p, w, h, tag)
                print("--- v4.5.187 토글 겹침 0px 규칙 [%s] ---" % tag, flush=True)
                run_toggle_overlap_rules(p, w, h, tag)
    except Exception as e:
        ok("린트 실행", False, str(e)[:200])
    fails = [r for r in results if not r[1]]
    print("\nUI·DOM 린트: %d/%d PASS · %d FAIL" % (len(results) - len(fails), len(results), len(fails)))
    for r in fails:
        print("  FAIL:", r[0], "—", str(r[2])[:200])
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
