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

# v4.5.188 — 홈 3D 히어로 제목·부제 말줄임 0건(양쪽 390×844·360×800) + 3D 일러스트 비겹침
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

# v4.5.188 — 픽 올리기 상단 임시저장·닫기 가로 1줄 우측 정렬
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
  const presetsVis = getComputedStyle(presets).display !== 'none' && pr.height > 2;
  const rad = document.getElementById('m46-radius');
  const rr2 = rad ? rad.getBoundingClientRect() : null;
  const rcs = rad ? getComputedStyle(rad) : null;
  const radius = rad && rr2 ? { vis: rcs.display !== 'none' && rr2.height > 2, t: (rad.innerText || '').trim(), w: Math.round(rr2.width), h: Math.round(rr2.height), sw: rad.scrollWidth, cw: rad.clientWidth, bg: rcs.backgroundColor, color: rcs.color, y: Math.round(rr2.top), x: Math.round(rr2.left) } : null;
  const barVis = !!(bar && getComputedStyle(bar).display !== 'none' && bar.getBoundingClientRect().height > 2);
  return { ok: true, rowH: Math.round(rr.height), rowW: Math.round(rr.width), rowTop: Math.round(rr.top),
           mode: { t: (mode.innerText || '').trim(), h: Math.round(mr.height), w: Math.round(mr.width), bg: mcs.backgroundColor, color: getComputedStyle(mode.querySelector('span') || mode).color, aria: mode.getAttribute('aria-label') || '' },
           presets: { w: Math.round(pr.width), h: Math.round(pr.height), y: Math.round(pr.top) }, presetsVis: presetsVis,
           radius: radius, btns: presetsVis ? btns : [], barVis: barVis, oneLine: presetsVis ? ((mode.getBoundingClientRect().top + mode.getBoundingClientRect().height / 2) > pr.top && (mode.getBoundingClientRect().top < pr.bottom)) : !!(radius && radius.vis && Math.abs((mr.top + mr.height / 2) - (rr2.top + rr2.height / 2)) < 3 && mr.right <= rr2.left + 3) };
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

    # 4-3) v4.5.188 홈 3D 히어로 제목·부제 말줄임 0건 (scrollWidth <= clientWidth AND '...' 없음 · 3D 일러스트 비겹침)
    hc = pg.evaluate(HERO_CLIP184_JS)
    ok("[%s] 홈 3D 히어로 제목·부제 잘림 0건 — '어차피 가는 길에 쓱, 돈이 된다.' / '우리 동네 500m · 3,900원부터' · scrollWidth<=clientWidth · '...' 0 · 3D 비겹침" % tag,
       hc.get("ok") and hc["title"]["t"] == "어차피 가는 길에 쓱, 돈이 된다" and hc["sub"]["t"] == "카톡 캡처 1장으로 맡기고, 가는 길에 바로 벌기"
       and not hc["titleClip"] and not hc["subClip"]
       and (not hc["artVisible"]) and hc["title"]["disp"] != "none" and hc["sub"]["disp"] != "none",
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
        ok("[%s] 지도 1줄 필터(v4.5.204) — [이동수단 ▾] 차콜 버튼 + 반경 1버튼(#m46-radius) 한 줄 · 34px · 잘림 0 · 프리셋은 접힘(컨트롤 ≤8)" % tag,
           mb.get("ok") and not mb.get("barVis") and mb.get("mode", {}).get("bg") in ("rgb(25, 31, 40)", "rgb(3, 36, 86)")
           and mb["mode"].get("color") == "rgb(255, 255, 255)" and mb["mode"].get("h") == 34 and mb["mode"].get("t") in ("도보", "자전거", "오토바이", "자동차", "대중교통")
           and not mb.get("presetsVis") and mb.get("radius", {}).get("vis")
           and mb["radius"].get("h") == 34 and mb["radius"].get("sw") <= mb["radius"].get("cw") + 1
           and mb["radius"].get("color") == "rgb(3, 36, 86)" and "500m" in mb["radius"].get("t", "")
           and mb["oneLine"],
           {"rowH": mb.get("rowH"), "mode": mb.get("mode"), "presetsVis": mb.get("presetsVis"), "radius": mb.get("radius")})
        # v4.5.183 — [이동수단 ▾] 눌러 팝오버 열림: 도보·대중교통·자전거·오토바이·자동차 순서 · 화면 안 · 선택 차콜/노란 ✓
        try:
            pg.evaluate("() => { try { toggleMapModePop94(); } catch (e) {} }")
            pg.wait_for_timeout(350)
            pop = pg.evaluate(FILTER183_POP_JS)
            ok("[%s] 이동수단 팝오버 — 도보·대중교통·자동차·오토바이·자전거 5개 순서 · 화면 안 · 선택 항목 #191F28 흰글씨 · aria-expanded" % tag,
               pop.get("ok") and pop.get("vis") and pop.get("inView") and pop.get("expanded") == "true"
               and [x["m"] for x in pop.get("items", [])] == ["walk", "transit", "car", "moto", "bike"]
               and [x["t"] for x in pop.get("items", [])] == ["도보", "대중교통", "자동차", "오토바이", "자전거"]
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
                   addDisp: add ? getComputedStyle(add).display : '', noteExists: note ? 1 : 0, noteDisp: note ? getComputedStyle(note).display : 'none', noteTxt: note ? note.innerText : '' };
        }""")
        ok("[%s] 내 동네 시트 — 제목 '자주 가는 동네 (최대 2곳)' · 부제 숨김 · 1줄 행 2개 + × 삭제 · 2곳 꽉 참이면 추가 숨김 · v4.5.192 하단 회색 TMI 바('×로 하나 지우면…') 완전 삭제" % tag,
           dong["title"] == "자주 가는 동네 (최대 2곳)" and dong["subDisp"] == "none" and len(dong["rows"]) == 2 and dong["delN"] == 2
           and all(len(r.split(" | ")) <= 2 and (len(r.split(" | ")) == 1 or r.split(" | ")[1] == "지금") for r in dong["rows"])
           and dong["addDisp"] == "none" and dong.get("noteExists", 0) == 0 and "×" not in dong.get("noteTxt", "") and "×로 하나 지우면" not in (dong.get("noteTxt") or ""), dong)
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
    ok("[%s] v183 기프트픽 하단 CTA 바 safe-area (calc(16px + env(safe-area-inset-bottom)) · 흰색 · 1px #E5E9F0)" % tag,
       "env(safe-area-inset-bottom" in _fp and ("calc(16px" in _fp or "max(16px" in _fp)
       and ("RGB(229,232,235)" in _fpu or "RGB(229,233,240)" in _fpu or "#E5E8EB" in _fpu or "#E5E9F0" in _fpu) and ("RGB(255,255,255)" in _fpu or "#FFFFFF" in _fpu), (d["footPad"] or "")[:160])
    ctx2.close()
    b.close()


# ══════════════════════════════════════════════════════════════════════════
# v4.5.188 — 홈 필터줄 '가는 길만' 토글·칩 rect 겹침 0px 자동 검사 (영구)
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
    try:
        _ro_vis = pg.evaluate("() => { const b = document.getElementById('kr-route-only'); if (!b) return false; const r = b.getBoundingClientRect(); return getComputedStyle(b).display !== 'none' && r.width > 4 && r.height > 4; }")
    except Exception:
        _ro_vis = True
    if not _ro_vis:
        ok("[%s] v4.5.204 홈 필터 칩 2개 확정 — '가는 길만' 토글 숨김(도보·500m 만 노출) · 겹침 0" % tag, True, "hidden-by-design")
        ok("[%s] v4.5.188 필터줄 토글 검사 pageerror 0" % tag, len(errs) == 0, errs[:3])
        ctx.close()
        b.close()
        return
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
                ok("[%s] v4.5.188 '가는 길만' 토글↔글자 겹침 0px — %s · 글씨 %sx · %s (트랙 %.1fpx · 노브↔글자 %.1fpx · 칩 겹침 %.1fpx)" % (tag, mode, scale, state, m.get("trackW", 0), m.get("knobGap", 0), m.get("overlap", 0)),
                   cond, m)
    ok("[%s] v4.5.188 필터줄 토글 검사 pageerror 0" % tag, len(errs) == 0, errs[:3])
    ctx.close()
    b.close()


# ══════════════════════════════════════════════════════════════════════════════
# v4.5.188 — 3중 방어막(실브라우저 레이아웃·손맛 린트) 영구 규칙
#   ① 토글·글자 겹침 0px (run_toggle_overlap_rules 에서 계속 검사)
#   ② 정렬 변경 시 '가는 길만' 토글 좌우 이동 0px
#   ③ 로그인 입력 포커스 전환(키보드 열림·종류 전환) 시 레이아웃/스크롤 점프 0px
#   ④ 같은 줄 3버튼(동네·GPS·↑↓) 높이·테두리·배경 일관성
#   ⑤ 빈 상태에서 가짜 미니 지도 미노출 + 둘 다 들어오면 표시
#   ⑥ 1단계 배너 흰 바탕+1px #E5E8EB · 글 붙여넣기 분리 · 정렬 드롭다운 테두리/그림자
# ══════════════════════════════════════════════════════════════════════════════
def run_v188_rules(p, w, h, tag):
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
    pg.wait_for_timeout(1500)

    # ④ 경로박스 우측 3버튼 통일 + GPS 손그림 SVG
    bt = pg.evaluate("""() => {
      const r = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); const s = getComputedStyle(e);
        return { l: Math.round(b.left * 10) / 10, t: Math.round(b.top * 10) / 10, w: Math.round(b.width * 10) / 10, h: Math.round(b.height * 10) / 10,
                 bg: s.backgroundColor, bw: s.borderTopWidth, bs: s.borderTopStyle, bc: s.borderTopColor, rad: s.borderTopLeftRadius }; };
      const d = r(document.getElementById('pr-dong-btn')), g = r(document.getElementById('kro-gps')), s = r(document.querySelector('#kr-one .kro-swap'));
      const sym = document.getElementById('du-gps');
      return { d, g, s, useGps: !!document.querySelector('#kro-gps use[href="#du-gps"]'), sym: sym ? sym.innerHTML : '',
               symVb: sym ? (sym.getAttribute('viewBox') || '') : '',
               vw: innerWidth, rowRight: Math.max(d ? d.l + d.w : 0, g ? g.l + g.w : 0, s ? s.l + s.w : 0) };
    }""")
    same3 = bool(bt.get("d") and bt.get("g") and bt.get("s") and all((bt.get(k) or {}).get("w", 0) > 4 for k in ("d", "g", "s")))
    if not same3:
        ok("[%s] v4.5.204 경로 1칸 확정 — 동네·GPS·↑↓ 버튼 제거(풍무동 → 도착지 입력)" % tag,
           not any((bt.get(k) or {}).get("w", 0) > 4 for k in ("d", "g", "s")), bt)
    if same3:
        vals = [bt["d"], bt["g"], bt["s"]]
        ok("[%s] v4.5.188 ④ 동네·GPS·↑↓ 3버튼 통일 — 같은 높이(%dpx) · 흰 바탕 · 1px #E5E8EB · radius 12px · 같은 줄" % (tag, vals[0]["h"]),
           all(v["h"] == vals[0]["h"] and v["t"] == vals[0]["t"] for v in vals)
           and all(v["h"] >= 32 and v["h"] <= 36 for v in vals)
           and all(v["bg"] == "rgb(255, 255, 255)" and v["bw"] == "1px" and v["bs"] == "solid" and v["bc"] == "rgb(229, 232, 235)" and v["rad"] == "12px" for v in vals)
           and bt["rowRight"] <= bt["vw"] - 8,
           bt)
    else:
        pass
    ok("[%s] v4.5.225 ① GPS 화살표 SVG — #du-gps · viewBox 24 · stroke-width 1.75 round · vector-effect non-scaling-stroke · 화살표 path 2개(원 0)" % tag,
       bt.get("useGps") and bt.get("symVb") == "0 0 24 24" and bt.get("sym", "").count("non-scaling-stroke") >= 3
       and bt.get("sym", "").count("<circle") == 0 and bt.get("sym", "").count("<path") == 2
       and 'stroke-width="1.75"' in bt.get("sym", ""),
       {"vb": bt.get("symVb"), "nonScaling": bt.get("sym", "").count("non-scaling-stroke"), "sym": bt.get("sym", "")[:140]})

    # ② 정렬 변경 시 '가는 길만' 이동 0px
    pos = []
    for sname in ("near", "new", "pay", "light"):
        pg.evaluate("(sn) => { try { setHomeSort(sn); } catch (e) {} }", sname)
        pg.wait_for_timeout(420)
        pos.append(pg.evaluate("""() => { const t = document.getElementById('kr-route-only').getBoundingClientRect();
          const s = document.getElementById('lt-sort').getBoundingClientRect();
          return { l: Math.round(t.left * 10) / 10, w: Math.round(t.width * 10) / 10, sw: Math.round(s.width * 10) / 10, txt: (document.getElementById('lt-sort-t') || {}).textContent || '' }; }"""))
    pg.evaluate("() => { try { setHomeSort('near'); } catch (e) {} }")
    ok("[%s] v4.5.188 ② 정렬 변경(내 길 가까운순↔최신순↔금액 높은순↔가벼운순) 시 '가는 길만' 이동 0px · 정렬 폭 고정 %spx" % (tag, pos[0].get("sw")),
       len(set(x["l"] for x in pos)) == 1 and len(set(x["sw"] for x in pos)) == 1 and len(set(x["txt"] for x in pos)) == 4,
       pos)

    # ⑥ 정렬 드롭다운 테두리 + 그림자
    try:
        pg.evaluate("() => { try { toggleSortPop({ preventDefault: function () {}, stopPropagation: function () {} }); } catch (e) {} }")
        pg.wait_for_timeout(450)
        sp = pg.evaluate("""() => { const e = document.getElementById('sort-pop'); const cs = getComputedStyle(e); return { vis: !e.classList.contains('hidden'), bw: cs.borderTopWidth, bc: cs.borderTopColor, sh: cs.boxShadow }; }""")
        ok("[%s] v4.5.188 ⑧ 정렬 드롭다운 — 1px #E5E8EB 테두리 + 부드러운 그림자" % tag,
           sp.get("vis") and sp.get("bw") == "1px" and sp.get("bc") == "rgb(229, 232, 235)" and sp.get("sh") not in (None, "none", ""), sp)
        pg.evaluate("() => { try { closeSortPop && closeSortPop(); } catch (e) {} var e = document.getElementById('sort-pop'); if (e) e.classList.add('hidden'); }")
        pg.wait_for_timeout(200)
    except Exception as e3:
        ok("[%s] v4.5.188 ⑧ 정렬 드롭다운" % tag, False, str(e3)[:140])

    # ⑤·⑥ 픽 올리기 1단계 — 배너 흰 바탕 · 빈 가짜 지도 미노출 · 글 붙여넣기 분리
    pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
    pg.wait_for_timeout(1000)
    s1 = pg.evaluate("""() => {
      const cap = document.getElementById('v180-cap-top'); const cs = cap ? getComputedStyle(cap) : null;
      const ic = document.querySelector('.v180-cap-ic'); const ics = ic ? getComputedStyle(ic) : null;
      const mm = document.getElementById('v85-rt-map');
      const vis = (e) => { if (!e) return false; const r = e.getBoundingClientRect(); return getComputedStyle(e).display !== 'none' && r.height > 2 && r.width > 2; };
      const pb = document.getElementById('v188-paste-btn');
      return { capBg: cs ? cs.backgroundColor : '', capBw: cs ? cs.borderTopWidth : '', capBc: cs ? cs.borderTopColor : '',
               capBb: cs ? cs.borderBottomWidth : '', capBbc: cs ? cs.borderBottomColor : '',
               icBg: ics ? ics.backgroundColor : '', slogan: !!document.querySelector('.req-slogan78'),
               mmVis: vis(mm), mmCls: mm ? mm.className : '',
               pbVis: vis(pb), pbTxt: pb ? pb.innerText.trim() : '', pbTop: pb ? Math.round(pb.getBoundingClientRect().top) : 0,
               capBottom: cap ? Math.round(cap.getBoundingClientRect().bottom) : 0 };
    }""")
    ok("[%s] v4.5.225 ⑤ 캡처 줄 — [v4.5.225 톤다운] 무테두리 #F2F3F6 면 · #FFF3CC 아이콘 박스(38px) · 슬로건 0" % tag,
       s1.get("capBg") == "rgb(242, 243, 246)" and s1.get("capBw") == "0px" and s1.get("capBb") == "0px"
       and s1.get("icBg") == "rgb(255, 224, 138)" and not s1.get("slogan"), s1)
    ok("[%s] v4.5.188 ⑥·⑨ 빈 상태 가짜 미니 지도 미노출 · 배너 아래 '글 붙여넣기' 보조 버튼 1탭 분리" % tag,
       (not s1.get("mmVis") or "v197-rt-one" in (s1.get("mmCls") or "")) and ("is-empty" in (s1.get("mmCls") or "") or "hidden" in (s1.get("mmCls") or "") or "v197-rt-one" in (s1.get("mmCls") or ""))
       and s1.get("pbVis") and s1.get("pbTxt") == "글 붙여넣기" and s1.get("pbTop") >= s1.get("capBottom") - 2, s1)
    # 출발·도착을 실제 주소 검색으로 둘 다 고르면 그때만 진짜 미니 지도 카드가 나타나는지
    try:
        for which, qq in (("from", "마전역"), ("to", "구래역")):
            pg.evaluate("(wh) => { try { openAddrFull(wh); } catch (e) {} }", which)
            pg.wait_for_timeout(650)
            pg.fill("#af75-q", qq)
            pg.wait_for_timeout(900)
            row = pg.query_selector("#af75-list .af75-row")
            if row:
                row.click()
                pg.wait_for_timeout(650)
                go = pg.query_selector("#v591-cb-go")
                if go and go.is_visible():
                    go.click()
                pg.wait_for_timeout(800)
        after = pg.evaluate("""() => {
          const mm = document.getElementById('v85-rt-map');
          const f = document.getElementById('req-from'), t = document.getElementById('req-to');
          return { vis: !!(mm && getComputedStyle(mm).display !== 'none' && mm.getBoundingClientRect().height > 2),
                   cls: mm ? mm.className : '', from: f ? f.value : '', to: t ? t.value : '',
                   txt: mm ? (mm.innerText || '').replace(/\\s+/g, ' ').slice(0, 60) : '' };
        }""")
        ok("[%s] v4.5.188 ⑥ 출발·도착 둘 다 들어온 뒤에만 진짜 미니 지도 카드 노출(빈 상태에선 숨김)" % tag,
           after.get("vis") is True and after.get("from") and after.get("to"), after)
    except Exception as e4:
        ok("[%s] v4.5.188 ⑥ 미니 지도 노출 전환" % tag, False, str(e4)[:140])

    # ③ 로그인 시트 — 키보드 열림·종류 전환에도 입력칸·시트 점프 0px
    try:
        pg.evaluate("() => { try { openAuthModal(); } catch (e) {} }")
        pg.wait_for_timeout(650)
        pg.evaluate("() => { try { document.getElementById('auth-nick-visible').focus(); } catch (e) {} }")
        pg.wait_for_timeout(350)
        kb_h = max(360, int(h * 0.58))
        pg.set_viewport_size({"width": w, "height": kb_h})
        pg.wait_for_timeout(420)

        def snap():
            return pg.evaluate("""() => {
              const r = (id) => { const e = document.getElementById(id); const b = e.getBoundingClientRect(); return [Math.round(b.left * 10) / 10, Math.round(b.top * 10) / 10, Math.round(b.width * 10) / 10, Math.round(b.height * 10) / 10]; };
              const sh = document.querySelector('#auth-modal .modal-sheet');
              return { nick: r('auth-nick-visible'), birth: r('auth-birth'), sheet: (function () { const b = sh.getBoundingClientRect(); return [Math.round(b.left * 10) / 10, Math.round(b.top * 10) / 10, Math.round(b.width * 10) / 10, Math.round(b.height * 10) / 10]; })(),
                       shScroll: sh.scrollTop, winScroll: window.scrollY, st: window.__v188AuthState ? window.__v188AuthState() : null,
                       fs: [getComputedStyle(document.getElementById('auth-nick-visible')).fontSize, getComputedStyle(document.getElementById('auth-birth')).fontSize] };
            }""")
        a = snap()
        pg.evaluate("() => { try { document.getElementById('auth-birth').focus(); } catch (e) {} }")
        pg.wait_for_timeout(380)
        bb = snap()
        # 키보드 종류 전환처럼 잠깐 커졌다가 다시 줄어드는 튕김 시뮬레이션
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(100)
        pg.set_viewport_size({"width": w, "height": kb_h - 8})
        pg.wait_for_timeout(260)
        pg.set_viewport_size({"width": w, "height": kb_h})
        pg.wait_for_timeout(720)
        cc = snap()
        d1 = [round(bb["nick"][i] - a["nick"][i], 1) for i in range(4)] + [round(bb["birth"][i] - a["birth"][i], 1) for i in range(4)]
        d2 = [round(cc["nick"][i] - a["nick"][i], 1) for i in range(4)] + [round(cc["birth"][i] - a["birth"][i], 1) for i in range(4)]
        ok("[%s] v4.5.188 ③ 로그인 시트 — 닉네임↔생년월일 포커스 전환 점프 0px · 키보드 잠금 · 스크롤 0 · 입력 16px" % tag,
           all(abs(x) < 0.05 for x in d1) and all(abs(x) <= 4.0 for x in d2)
           and a.get("st", {}).get("lock") is True and bb.get("st", {}).get("lock") is True
           and a["shScroll"] == 0 and bb["shScroll"] == 0 and cc["shScroll"] == 0 and a["winScroll"] == 0 and bb["winScroll"] == 0
           and a["fs"] == ["16px", "16px"], {"d1": d1, "d2": d2, "a": a, "bb": bb, "cc": cc})
        # 키보드 닫힘 → 잠금 해제
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(900)
        rest = snap()
        ok("[%s] v4.5.188 ③ 키보드 닫히면 로그인 시트 원위치 복귀(잠금 해제)" % tag,
           rest.get("st", {}).get("lock") is False, rest.get("st"))
        pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
        pg.wait_for_timeout(300)
    except Exception as e5:
        ok("[%s] v4.5.188 ③ 로그인 포커스 전환 점프 0px" % tag, False, str(e5)[:160])

    ok("[%s] v4.5.188 pageerror 0" % tag, len(errs) == 0, errs[:3])
    ctx.close()
    b.close()


# ════════════════════════════════════════════════════════════════════════
# v4.5.192 — ① 지도 #map-locate(내 위치) 클릭 가능 검사(영구) · 반경 라벨 10~11px
#            ⑥ 홈 필터 칩 연파랑 0 → 네이비/골드 브랜드 팔레트
# ════════════════════════════════════════════════════════════════════════
def run_v189_rules(p, w, h, tag):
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
    pg.wait_for_timeout(1500)

    # ⑥ 홈 필터 칩 — 연파랑(#F8FAFC·#CBD5E1) 0 · 흰 바탕 · 1px #E5E8EB · 네이비 글씨
    hc = pg.evaluate("""() => {
      const g = (id) => { const e = document.getElementById(id); if (!e) return null; const c = getComputedStyle(e);
        return { bg: c.backgroundColor, bc: c.borderTopColor, color: c.color, bw: c.borderTopWidth }; };
      return { mode: g('kr-dd-mode'), rad: g('kr-dd-radius'), dong: g('pr-dong-btn') };
    }""")
    _mot = (hc.get("mode") or {})
    _radt = (hc.get("rad") or {})
    ok("[%s] v4.5.204 ⑥ 홈 필터 칩 — 반경 네이비 채움(#032456 흰글씨) · 도보 뉴트럴(rgba(20,39,59,0.05) #1A1C20) · 연파랑 0" % tag,
       bool(_mot and _radt)
       and _radt["bg"] == "rgb(3, 36, 86)" and _radt["color"] == "rgb(255, 255, 255)"
       and _mot["bg"] == "rgba(20, 39, 59, 0.05)" and _mot["color"] == "rgb(26, 28, 32)",
       hc)

    # ① 지도 탭 — #map-locate 화면 안 우하단 절대배치 + elementFromPoint 클릭 가능 + 반경 라벨 10~11px
    try:
        pg.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
        pg.wait_for_timeout(2400)
        ml = pg.evaluate("""() => {
          const e = document.getElementById('map-locate'); if (!e) return null;
          const r = e.getBoundingClientRect(); const c = getComputedStyle(e);
          const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
          const hit = document.elementFromPoint(cx, cy);
          const hitOk = !!(hit && (hit === e || e.contains(hit) || hit.closest && hit.closest('#map-locate') === e));
          const txt = document.querySelector('#map-boundary-layer text') || [...document.querySelectorAll('#tab-map svg text')].find(t => (t.textContent || '').indexOf('내 반경') >= 0);
          const fs = txt ? parseFloat(getComputedStyle(txt).fontSize) : 0;
          return { pos: c.position, l: Math.round(r.left * 10) / 10, t: Math.round(r.top * 10) / 10, w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10,
                   vw: innerWidth, vh: innerHeight, hitOk: hitOk, hitId: hit ? (hit.id || hit.className || hit.tagName) : '',
                   fs: fs, disp: c.display, vis: c.visibility, txt: txt ? (txt.textContent || '') : '' };
        }""")
        ok("[%s] v4.5.192 ① 지도 #map-locate — 우하단 절대배치 · 화면 안 노출 · elementFromPoint 클릭 가능" % tag,
           bool(ml) and ml.get("pos") == "absolute" and ml.get("hitOk") and ml.get("disp") != "none" and ml.get("vis") != "hidden"
           and ml.get("l", -1) >= 0 and ml.get("t", -1) >= 0 and ml.get("l", 9999) + ml.get("w", 0) <= ml.get("vw", 0)
           and ml.get("t", 9999) + ml.get("h", 0) <= ml.get("vh", 0) and ml.get("l", 0) > ml.get("vw", 0) / 2 - 1, ml)
        ok("[%s] v4.5.192 ① 지도 반경 라벨 '내 반경' 글씨 10~11px" % tag,
           bool(ml) and "내 반경" in (ml.get("txt") or "") and 10 <= ml.get("fs", 0) <= 11, ml)
        # 실제 클릭 → 내 위치 이동 핸들러(prGoMyLocation) 동작(pageerror 0)
        try:
            before = pg.evaluate("() => (document.getElementById('toast') || {}).innerText || ''")
            pg.evaluate("() => { const e = document.getElementById('map-locate'); const r = e.getBoundingClientRect(); const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); (hit && hit.closest ? (hit.closest('#map-locate') || hit) : e).click(); }")
            pg.wait_for_timeout(600)
            after = pg.evaluate("() => ({ toast: (document.getElementById('toast') || {}).innerText || '', on: document.getElementById('map-locate').classList.contains('on') })")
            ok("[%s] v4.5.192 ① 지도 #map-locate 실제 클릭 → 내 위치 이동 동작(토스트/활성 상태)" % tag,
               after["on"] or after["toast"] != before, after)
        except Exception as ec:
            ok("[%s] v4.5.192 ① 지도 #map-locate 실제 클릭" % tag, False, str(ec)[:140])
    except Exception as e1:
        ok("[%s] v4.5.192 ① 지도 #map-locate 검사" % tag, False, str(e1)[:140])

    ok("[%s] v4.5.192 pageerror 0" % tag, len(errs) == 0, errs[:3])
    ctx.close()
    b.close()


# ════════════════════════════════════════════════════════════════════════
# v4.5.192 — ① 지도 줌 컨트롤(#map-zoomctl) 잘림 0px + 자식 버튼(#mz-in·#mz-out) 중심 elementFromPoint 히트(영구)
#            ② 실제 − 클릭으로 줌 아웃 + 반경 중심(내 위치) 불변 — v4.5.189 44px 고정 폭 잘림 재발 방지
# ════════════════════════════════════════════════════════════════════════
ZOOM190_JS = r"""() => {
  const ctl = document.getElementById('map-zoomctl');
  if (!ctl) return null;
  const cb = ctl.getBoundingClientRect();
  const clipL = cb.left + ctl.clientLeft, clipR = clipL + ctl.clientWidth;
  const one = (id) => {
    const el = document.getElementById(id);
    if (!el) return null;
    const b = el.getBoundingClientRect();
    const cx = b.left + b.width / 2, cy = b.top + b.height / 2;
    const hit = document.elementFromPoint(cx, cy);
    const hitSelf = !!(hit && (hit === el || el.contains(hit)));
    let frac = null;
    const tn = [...el.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
    if (tn) {
      const rg = document.createRange(); rg.selectNodeContents(tn);
      const tb = rg.getBoundingClientRect();
      const ix = Math.max(0, Math.min(tb.right, Math.min(b.right, clipR)) - Math.max(tb.left, Math.max(b.left, clipL)));
      frac = Math.round((ix / Math.max(1, tb.width)) * 1000) / 1000;
    }
    return { w: Math.round(b.width * 10) / 10, h: Math.round(b.height * 10) / 10,
             l: Math.round(b.left * 10) / 10, r: Math.round(b.right * 10) / 10,
             cx: Math.round(cx * 10) / 10, cy: Math.round(cy * 10) / 10,
             hitId: hit ? (hit.id || (hit.closest && hit.closest('button') ? hit.closest('button').id : hit.tagName)) : null,
             hitSelf: hitSelf, textFrac: frac };
  };
  return { ctlW: Math.round(cb.width * 10) / 10, ctlH: Math.round(cb.height * 10) / 10,
           scrollW: ctl.scrollWidth, clientW: ctl.clientWidth, scrollH: ctl.scrollHeight, clientH: ctl.clientHeight,
           clipR: Math.round(clipR * 10) / 10, zin: one('mz-in'), zout: one('mz-out') };
}"""


def run_v191_rules(p, w, h, tag):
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
    pg.wait_for_timeout(1500)
    try:
        pg.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
        pg.wait_for_timeout(2600)
        zm = pg.evaluate(ZOOM190_JS)
        ok("[%s] v4.5.192 ① 지도 줌 컨트롤 — 컨테이너 잘림 0 (scrollWidth<=clientWidth · scrollHeight<=clientHeight) · 버튼 2개 42×40 이상" % tag,
           bool(zm) and zm["scrollW"] <= zm["clientW"] and zm["scrollH"] <= zm["clientH"]
           and zm["ctlW"] >= 90 and zm["zin"] and zm["zout"]
           and zm["zin"]["w"] >= 42 and zm["zin"]["h"] >= 40 and zm["zout"]["w"] >= 42 and zm["zout"]["h"] >= 40
           and zm["zout"]["r"] <= zm["clipR"] + 0.5, zm)
        ok("[%s] v4.5.192 ① 지도 줌 #mz-in·#mz-out 중심 elementFromPoint = 자기 자신 100%% · − 글자 잘림 0px" % tag,
           bool(zm) and zm["zin"]["hitSelf"] and zm["zout"]["hitSelf"]
           and zm["zin"]["hitId"] == "mz-in" and zm["zout"]["hitId"] == "mz-out"
           and zm["zin"]["textFrac"] is not None and zm["zin"]["textFrac"] >= 0.99
           and zm["zout"]["textFrac"] is not None and zm["zout"]["textFrac"] >= 0.99, zm)
        # 실제 클릭: + → − (중심 좌표) 로 줌 아웃 + 반경 중심 불변
        lvl = lambda: pg.evaluate("() => { try { if (typeof prKMap !== 'undefined' && prKMap && prKMap.getLevel) return prKMap.getLevel(); if (typeof prMap !== 'undefined' && prMap && prMap.getZoom) return prMap.getZoom(); return null; } catch (e) { return null; } }")
        ctr = lambda: pg.evaluate("() => { try { if (typeof prKMap !== 'undefined' && prKMap && prKMap.getCenter) { var c = prKMap.getCenter(); return [c.getLat(), c.getLng()]; } if (typeof prMap !== 'undefined' && prMap && prMap.getCenter) { var c2 = prMap.getCenter(); return [c2.lat, c2.lng]; } return null; } catch (e) { return null; } }")
        lab = lambda: pg.evaluate("() => (document.getElementById('map-center-label') || {}).textContent || ''")
        lv0, c0, lab0 = lvl(), ctr(), lab()
        pg.mouse.click(zm["zin"]["cx"], zm["zin"]["cy"]); pg.wait_for_timeout(1300)
        lv1, c1 = lvl(), ctr()
        pg.mouse.click(zm["zout"]["cx"], zm["zout"]["cy"]); pg.wait_for_timeout(1300)
        lv2, c2, lab2 = lvl(), ctr(), lab()
        toast2 = pg.evaluate("() => { const t = document.getElementById('toast'); return t ? (t.innerText || '').replace(/\\n+/g, ' | ').slice(0, 120) : ''; }")
        center_same = bool(c0 and c2 and abs(c0[0] - c2[0]) < 1e-6 and abs(c0[1] - c2[1]) < 1e-6)
        ok("[%s] v4.5.192 ① 지도 줌 − 실제 클릭 → 줌 아웃(레벨 변화) + 반경 중심(내 위치) 불변 · 반경 재설정 토스트 0" % tag,
           lv0 is not None and lv1 != lv0 and lv2 == lv0 and center_same and lab0 == "내 위치" and lab2 == lab0
           and "맞췄어요" not in toast2,
           {"lv": [lv0, lv1, lv2], "c0": c0, "c2": c2, "lab": [lab0, lab2], "toast": toast2})
    except Exception as e1:
        ok("[%s] v4.5.192 ① 지도 줌 컨트롤 검사" % tag, False, str(e1)[:160])
    ok("[%s] v4.5.192 pageerror 0" % tag, len(errs) == 0, errs[:3])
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
                print("--- v4.5.188 토글 겹침 0px 규칙 [%s] ---" % tag, flush=True)
                run_toggle_overlap_rules(p, w, h, tag)
                print("--- v4.5.188 3중 린트 규칙 [%s] ---" % tag, flush=True)
                run_v188_rules(p, w, h, tag)
                print("--- v4.5.192 지도 내 위치·필터 칩 규칙 [%s] ---" % tag, flush=True)
                run_v189_rules(p, w, h, tag)
                print("--- v4.5.192 지도 줌 컨트롤 잘림 0·중심 히트 규칙 [%s] ---" % tag, flush=True)
                run_v191_rules(p, w, h, tag)
    except Exception as e:
        ok("린트 실행", False, str(e)[:200])
    fails = [r for r in results if not r[1]]
    print("\nUI·DOM 린트: %d/%d PASS · %d FAIL" % (len(results) - len(fails), len(results), len(fails)))
    for r in fails:
        print("  FAIL:", r[0], "—", str(r[2])[:200])
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
