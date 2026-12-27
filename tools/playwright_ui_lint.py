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


def prep(pg, base):
    pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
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
        mb = pg.evaluate(MODE_BAR_JS)
        ok("[%s] 이동수단 가로 1줄 알약 바 34px · 5칸 잘림 0" % tag,
           mb.get("ok") and mb.get("h") == 34 and len(mb.get("btns", [])) == 5 and all(x["sw"] <= x["cw"] + 1 and x["h"] == 34 for x in mb["btns"])
           and mb["btns"][0]["on"] and mb["btns"][0]["bg"] == "rgb(25, 31, 40)" and mb["btns"][0]["color"] == "rgb(255, 255, 255)"
           and all(x["bg"] == "rgb(242, 244, 246)" for x in mb["btns"][1:]),
           {"h": mb.get("h"), "btns": [(x["t"], x["w"], x["sw"], x["cw"]) for x in mb.get("btns", [])]})
        pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
        pg.wait_for_timeout(500)
        pg.evaluate("() => { try { w79GoStep(2); } catch (e) {} }")
        pg.wait_for_timeout(900)
        scan_inputs(pg, "step2", collected)
        pg.evaluate("() => { try { w79GoStep(3); } catch (e) {} }")
        pg.wait_for_timeout(900)
        scan_inputs(pg, "step3", collected)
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
    ok("[%s] 가는 길 0건 문구 — '이 경로 주변에 픽이 없어요' + [주변 전체 보기]만 (TMI 부제 0 · 히어로 숨김)" % tag,
       ("이 경로 주변에 픽이 없어요" in ra.get("listText", "")) and ("주변 전체 보기" in ra.get("listText", ""))
       and ra.get("spanN", 1) == 0 and "반경을 넓히거나" not in ra.get("listText", "")
       and (ra.get("card") or {}).get("disp") == "none",
       ra.get("listText"))

    ok("[%s] 콘솔 오류 0 · pageerror 0" % tag, len(errs) == 0, errs[:4])
    ctx2.close()
    b.close()


def main():
    print("UI·DOM 린트 — BASE:", BASE, flush=True)
    try:
        with sync_playwright() as p:
            for (w, h, tag) in VIEWPORTS:
                print("\n=== %s ===" % tag, flush=True)
                run_viewport(p, w, h, tag)
    except Exception as e:
        ok("린트 실행", False, str(e)[:200])
    fails = [r for r in results if not r[1]]
    print("\nUI·DOM 린트: %d/%d PASS · %d FAIL" % (len(results) - len(fails), len(results), len(fails)))
    for r in fails:
        print("  FAIL:", r[0], "—", str(r[2])[:200])
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
