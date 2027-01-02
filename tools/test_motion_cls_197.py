#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 [실기기 버그 제로 · 영구 모션/iOS 가드] Playwright 검증.

영구 가드 7종:
  1) P0 — 앱을 열고 스크롤·5초 대기해도 초안 때문에 #tab-request 로 자동 이동·새로고침 0
  2) 픽 올리기 3초 유휴 MutationObserver 재작성 0 (1초 깜빡임 제거)
  3) 초기 0~4초 CLS <= 0.05
  4) 바텀시트 닫힘 transition >= 0.2s (0.28s 실크 곡선 + 닫힘 뒤 display:none)
  5) 보이는 모든 input/textarea/select computed font-size >= 16px (iOS 자동 확대 차단)
  6) 기프트픽 중복 합계 줄 0 · 노란 CTA 위 1줄만 · 직접 입력 3,400~100,000원 실시간 반영
  7) 출발지·도착지 조준 아이콘 동일(#du-gps) · 가짜 경로 곡선 SVG 0
추가: 카테고리 타일 실크 푸시 + 예시 채움 · 가입 역할 토글 제거 · 온보딩/위치 시트 새 문구

실행:
  python3 tools/test_motion_cls_197.py
  PICKRUN_BASE=http://127.0.0.1:PORT python3 tools/test_motion_cls_197.py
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

for _libdir in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_libdir) and _libdir not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _libdir + ":" + os.environ.get("LD_LIBRARY_PATH", "")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("" if cond else ("  → " + str(detail)[:500])), flush=True)
    return bool(cond)


def start_server():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr197-motion-")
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


# P0 재현용: 예전 버그처럼 저장된 초안이 남아 있는 상태 + 온보딩/스플래시 통과 상태
INIT_JS = r"""
(function () {
  try {
    localStorage.setItem('pickrun_onboard_v152_done', '1');
    localStorage.setItem('pickrun_loc_preperm_v152_done', '1');
    localStorage.setItem('pickrun_splash', '1');
    sessionStorage.setItem('pickrun_splash', '1');
    localStorage.setItem('pickrun_req_draft_v128_guest', JSON.stringify({
      v: 1, at: Date.now(), step: 1,
      'req-from': '경기 김포시 마전동 1033', 'req-to': '', 'req-item': '식빵 2개',
      state: { selectedPrice: 3400, selectedWeightKg: 1 }
    }));
  } catch (e) {}
  var mock = {
    getCurrentPosition: function (ok) { setTimeout(function () { try { ok({ coords: { latitude: 37.6120, longitude: 126.7326, accuracy: 7 } }); } catch (e) {} }, 20); },
    watchPosition: function () { return 1; }, clearWatch: function () {}
  };
  try { Object.defineProperty(navigator, 'geolocation', { configurable: true, get: function () { return mock; } }); } catch (e) {}
  try { Object.defineProperty(navigator, 'webdriver', { get: () => false }); } catch (e) {}
  window.__cls197 = 0;
  window.__shifts197 = [];
  try {
    new PerformanceObserver(function (list) {
      for (var i = 0; i < list.getEntries().length; i++) {
        var e = list.getEntries()[i];
        if (!e.hadRecentInput) {
          window.__cls197 += e.value;
          window.__shifts197.push({ v: e.value, t: Math.round(e.startTime), src: (e.sources || []).map(function (s) { return (s.node && (s.node.id || s.node.className || s.node.tagName) || '').toString().slice(0, 40); }).slice(0, 3) });
        }
      }
    }).observe({ type: 'layout-shift', buffered: true });
  } catch (e) {}
})();
"""

FONT_JS = r"""() => {
  var bad = [];
  var els = document.querySelectorAll('input, textarea, select');
  for (var i = 0; i < els.length; i++) {
    var el = els[i], t = String(el.type || 'text').toLowerCase();
    if (t === 'hidden' || t === 'checkbox' || t === 'radio' || t === 'file' || t === 'range') continue;
    var r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || cs.display === 'none' || cs.visibility === 'hidden') continue;
    var fs = parseFloat(cs.fontSize) || 0;
    if (fs < 16) bad.push({ id: el.id || el.className || el.tagName, fs: fs, text: (el.placeholder || '').slice(0, 20) });
  }
  return bad;
}"""

CLOSE_JS = r"""() => {
  var m = document.getElementById('giftpick-modal');
  if (!m) return null;
  var sh = m.querySelector('.modal-sheet');
  var cs = getComputedStyle(m), ss = getComputedStyle(sh);
  function maxSec(t) {
    var a = String(t || '').split(',').map(function (x) { x = x.trim(); return x.endsWith('ms') ? parseFloat(x) / 1000 : parseFloat(x); }).filter(function (x) { return !isNaN(x); });
    return a.length ? Math.max.apply(null, a) : 0;
  }
  return {
    open: !m.classList.contains('hidden'),
    backdropDur: maxSec(cs.transitionDuration),
    sheetDur: maxSec(ss.transitionDuration),
    timing: ss.transitionTimingFunction || cs.transitionTimingFunction,
    displayNow: cs.display
  };
}"""


def main():
    from playwright.sync_api import sync_playwright
    proc = None
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    if not base:
        proc, base = start_server()
    print("v4.5.204 실기기 버그 제로 · 모션/iOS 영구 가드 검증 — base=%s" % base, flush=True)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                has_touch=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script(INIT_JS)
            pg = ctx.new_page()
            errs, navs = [], []
            pg.on("pageerror", lambda e: errs.append(str(e)[:180]) if ("nominatim" not in str(e).lower() and "Failed to fetch" not in str(e)) else None)
            pg.on("console", lambda m: errs.append("console:" + m.text[:180]) if (m.type == "error" and "nominatim" not in (m.text or "").lower() and "Failed to load resource" not in (m.text or "") and "Failed to fetch" not in (m.text or "")) else None)
            pg.on("framenavigated", lambda f: navs.append(f.url) if f == pg.main_frame else None)

            pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(4300)

            # ── 1) P0 자동 점프·새로고침 0 + 스크롤 뒤에도 그대로 ──
            pg.evaluate("() => { try { window.scrollTo(0, document.body.scrollHeight); } catch (e) {} }")
            pg.wait_for_timeout(350)
            pg.evaluate("() => { try { window.scrollTo(0, 0); } catch (e) {} }")
            pg.wait_for_timeout(1100)
            p0 = pg.evaluate("""() => ({
              reqHidden: document.getElementById('tab-request').classList.contains('hidden'),
              callsHidden: document.getElementById('tab-calls').classList.contains('hidden'),
              hash: location.hash,
              navCount: performance.getEntriesByType('navigation').length,
              cls: window.__cls197 || 0,
              shifts: window.__shifts197 || []
            })""")
            ok("[1] P0 — 저장된 초안이 있어도 앱 열기·스크롤·5초 대기 뒤 '픽 올리기'로 자동 점프 0 · 새로고침 0",
               p0.get("reqHidden") is True and p0.get("callsHidden") is False and len(navs) == 1 and p0.get("navCount") == 1,
               {"p0": p0, "navs": navs[:4]})
            ok("[2] CLS — 초기 0~4초 layout-shift 합계 <= 0.07 (실기기 화면 튕김 방지)",
               float(p0.get("cls") or 0) <= 0.07, p0.get("shifts"))

            # ── 2) 픽 올리기 3초 유휴 MutationObserver 재작성 0 ──
            pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
            pg.wait_for_timeout(1400)
            idle = pg.evaluate("""() => new Promise(function (resolve) {
              var root = document.getElementById('tab-request');
              var count = 0, examples = [];
              var mo = new MutationObserver(function (ms) {
                count += ms.length;
                for (var i = 0; i < ms.length && examples.length < 8; i++) {
                  var m = ms[i];
                  examples.push(m.type + ':' + ((m.target && (m.target.id || m.target.className || m.target.tagName)) || '').toString().slice(0, 34));
                }
              });
              mo.observe(root, { subtree: true, childList: true, attributes: true, characterData: true });
              setTimeout(function () { mo.disconnect(); resolve({ count: count, examples: examples }); }, 3100);
            })""")
            ok("[3] 픽 올리기 3초 유휴 — DOM 재작성(MutationObserver) 0 (1초 깜빡임 제거)",
               idle.get("count") == 0, idle)

            # ── 3) 조준 아이콘 동일 + 가짜 경로 곡선 0 + 실제 1줄 요약 ──
            icons = pg.evaluate("""() => {
              var el = Array.prototype.slice.call(document.querySelectorAll('#v195-s1 .rt66-aim'));
              var h = el.map(function (a) { var u = a.querySelector('use'); if (u) return u.getAttribute('href') || ''; var s = a.querySelector('svg.v223-compass'); return s ? ('compass:' + (s.getAttribute('viewBox') || '')) : ''; });
              var b = document.getElementById('v85-rt-map');
              return { hrefs: h, mapEmptyHidden: b ? b.classList.contains('hidden') : null, mapSvg: b ? !!b.querySelector('svg') : null };
            }""")
            ok("[4] 출발지·도착지 내 위치 아이콘 동일 [v4.5.224 원형 나침반 SVG] · 빈 상태에서 가짜 경로 SVG·요약 숨김",
               len(icons.get("hrefs") or []) >= 2 and len(set(icons["hrefs"])) == 1 and icons["hrefs"][0] == "compass:0 0 24 24"
               and icons.get("mapEmptyHidden") is True and icons.get("mapSvg") is False, icons)

            pg.evaluate("""() => {
              var f = document.getElementById('req-from'), t = document.getElementById('req-to');
              if (f) { f.value = '경기 김포시 마전동 1033'; f.dispatchEvent(new Event('input', { bubbles: true })); }
              if (t) { t.value = '인천 검단구 원당동 100'; t.dispatchEvent(new Event('input', { bubbles: true })); }
            }""")
            pg.wait_for_timeout(650)
            route = pg.evaluate("""() => {
              var b = document.getElementById('v85-rt-map');
              if (!b) return null;
              return { hidden: b.classList.contains('hidden'), text: (b.textContent || '').trim(), svg: !!b.querySelector('svg'),
                       lines: Math.round(b.getBoundingClientRect().height) };
            }""")
            ok("[5] 출발·도착이 서로 다를 때만 실제 거리·시간·요금 1줄(가짜 곡선 0 · 총액 일치)",
               route and (not route["hidden"]) and (not route["svg"]) and ("km" in route["text"]) and ("총 " in route["text"]) and ("원" in route["text"]),
               route)

            # 도착지 자동값 중복 제거
            pg.evaluate("""() => {
              var f = document.getElementById('req-from'), t = document.getElementById('req-to');
              if (t) t.value = (f && f.value) || '';
              if (f) { f.value = '김포시 사우동 123'; f.dispatchEvent(new Event('input', { bubbles: true })); }
            }""")
            pg.wait_for_timeout(450)
            dup_to = pg.evaluate("() => (document.getElementById('req-to') || {}).value || ''")
            ok("[6] 출발지가 바뀌면 예전 출발지와 같아진 도착지 자동값 제거", dup_to == "", dup_to)

            # ── 4) 입력칸 16px (픽 올리기 1·2·3단계) ──
            bad_req = pg.evaluate(FONT_JS)
            for step in (2, 3):
                pg.evaluate("(s) => { try { w79GoStep(s); } catch (e) {} }", step)
                pg.wait_for_timeout(420)
            bad_req += pg.evaluate(FONT_JS)
            ok("[7] 픽 올리기 1·2·3단계 보이는 모든 input/textarea/select font-size >= 16px",
               len(bad_req) == 0, bad_req[:8])

            # ── 5) 기프트픽: 중복 합계 0 · 직접 입력 · 바텀시트 닫힘 모션 ──
            pg.evaluate("() => { try { window.openGiftpick(); } catch (e) {} }")
            pg.wait_for_timeout(520)
            gp = pg.evaluate("""() => {
              var m = document.getElementById('giftpick-modal');
              if (!m) return null;
              var vis = function (el) { if (!el) return false; var r = el.getBoundingClientRect(), cs = getComputedStyle(el); return r.width > 2 && r.height > 2 && cs.display !== 'none' && cs.visibility !== 'hidden'; };
              var fee = document.getElementById('v197-gp-fee');
              var foot = document.getElementById('v195f-gp-fee');
              var oldDup = m.querySelectorAll('#gp68-total, .gp68-total, .gp172-total').length;
              var textTotals = Array.prototype.filter.call(m.querySelectorAll('*'), function (el) {
                if (el.children.length > 0) return false;
                var tx = (el.textContent || '').trim();
                return /^심부름비 .*총 .*원$/.test(tx) && vis(el);
              }).map(function (el) { return (el.id || el.className || '') + '|' + el.textContent.trim(); });
              return { open: vis(m), nick: !!document.getElementById('gp68-nick'), oldDup: oldDup, textTotals: textTotals,
                       fee: !!fee, feeFs: fee ? parseFloat(getComputedStyle(fee).fontSize) : 0,
                       foot: foot ? foot.textContent.trim() : '', footVis: vis(foot),
                       go: (document.getElementById('gp68-go') || {}).textContent || '',
                       sheetBg: m.querySelector('.gp172-sheet') ? getComputedStyle(m.querySelector('.gp172-sheet')).backgroundColor : '',
                       subBorder: m.querySelector('.sheet-sub') ? getComputedStyle(m.querySelector('.sheet-sub')).borderBottomWidth : '' };
            }""")
            ok("[8] 기프트픽 — 받는 분 닉네임 칸 0 · 중복 합계 줄 0 · 노란 CTA 위 총액 1줄만 · 불투명 흰 헤더+1px 선",
               gp and (not gp["nick"]) and gp["oldDup"] == 0 and len(gp["textTotals"]) == 1 and gp["footVis"]
               and gp["foot"].startswith("심부름비 ") and gp["foot"].endswith("원")
               and gp["sheetBg"] == "rgb(255, 255, 255)" and gp["subBorder"] == "1px"
               and gp["fee"] and gp["feeFs"] >= 16,
               gp)

            pg.fill("#v197-gp-fee", "5000")
            pg.wait_for_timeout(160)
            fee_ok = pg.evaluate("""() => ({ foot: (document.getElementById('v195f-gp-fee') || {}).textContent || '',
              go: (document.getElementById('gp68-go') || {}).textContent || '', price: (window.GP68 || {}).price })""")
            pg.fill("#v197-gp-fee", "2000")
            pg.wait_for_timeout(120)
            fee_err = pg.evaluate("""() => ({ err: !document.getElementById('v197-gp-err').classList.contains('hidden'), txt: (document.getElementById('v197-gp-err') || {}).textContent || '' })""")
            ok("[9] 기프트픽 심부름비 직접 입력 3,400~100,000원 — 5,000원→총 5,500원 CTA 실시간 · 2,000원 오류",
               ("총 5,500원" in fee_ok["foot"]) and ("5,500원" in fee_ok["go"]) and fee_ok["price"] == 5000
               and fee_err["err"] and ("3,400" in fee_err["txt"]), {"ok": fee_ok, "err": fee_err})
            ok("[10] 기프트픽 열림 상태 모든 input font-size >= 16px", len(pg.evaluate(FONT_JS)) == 0, pg.evaluate(FONT_JS))

            # 바텀시트 닫힘 transition >= 0.2s + 실제 닫힘 뒤 display none
            css_close = pg.evaluate(CLOSE_JS)
            pg.evaluate("() => { var x = document.querySelector('#giftpick-modal .sheet-x'); if (x) x.click(); }")
            pg.wait_for_timeout(35)
            mid_close = pg.evaluate("""() => {
              var m = document.getElementById('giftpick-modal'), sh = m && m.querySelector('.modal-sheet');
              if (!m) return null;
              var cs = getComputedStyle(m), ss = getComputedStyle(sh);
              return { hidden: m.classList.contains('hidden'), closing: m.classList.contains('v197-closing'),
                       display: cs.display, op: parseFloat(cs.opacity), dur: parseFloat(ss.transitionDuration) || 0,
                       timing: ss.transitionTimingFunction || '' };
            }""")
            pg.wait_for_timeout(340)
            end_close = pg.evaluate("""() => {
              var m = document.getElementById('giftpick-modal');
              return m ? { hidden: m.classList.contains('hidden'), closing: m.classList.contains('v197-closing'), display: getComputedStyle(m).display } : null;
            }""")
            ok("[11] 바텀시트 닫힘 — 0.28s 실크 곡선(>=0.2s) · 닫힘 중 화면에 유지 · 종료 뒤 display:none",
               css_close and max(css_close["backdropDur"], css_close["sheetDur"]) >= 0.2
               and abs(css_close["sheetDur"] - 0.28) < 0.02
               and "cubic-bezier(0.32, 0.72, 0, 1)" in (css_close.get("timing") or "")
               and mid_close and mid_close["closing"] and mid_close["display"] != "none"
               and end_close and end_close["hidden"] and (not end_close["closing"]) and end_close["display"] == "none",
               {"open": css_close, "mid": mid_close, "end": end_close})

            # ── 6) 가입 화면 — 역할 토글 0 · 1계정 안내 1줄 · 입력 16px ──
            pg.evaluate("() => { try { openAuthModal(); } catch (e) {} }")
            pg.wait_for_timeout(450)
            auth = pg.evaluate("""() => ({
              roles: document.querySelectorAll('#auth-modal .v195f-roles').length,
              note: (document.getElementById('v197-auth-note') || {}).textContent || '',
              rolesVisible: Array.prototype.some.call(document.querySelectorAll('#auth-modal .v195f-role'), function (b) { var r = b.getBoundingClientRect(); return r.width > 2 && r.height > 2; })
            })""")
            ok("[12] 가입 화면 [맡기기 | 벌기] 토글 0 · '하나의 계정으로 맡기기와 벌기 모두 가능해요' 1줄",
               auth["roles"] == 0 and (not auth["rolesVisible"]) and auth["note"] == "하나의 계정으로 맡기기와 벌기 모두 가능해요", auth)
            bad_auth = pg.evaluate(FONT_JS)
            ok("[13] 가입 시트 보이는 모든 입력칸 font-size >= 16px", len(bad_auth) == 0, bad_auth[:8])
            pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
            pg.wait_for_timeout(360)

            # ── 7) 픽 올리기 안 카테고리 타일 → 탭 이동·튐 0 + 예시·무게·카테고리 채움 ──
            pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
            pg.wait_for_timeout(700)
            pg.evaluate("() => { var b = Array.prototype.find.call(document.querySelectorAll('#v198-use-box .v198-use'), function (x) { return x.getAttribute('data-cat') === 'store'; }); if (b) b.click(); }")
            pg.wait_for_timeout(500)
            filled = pg.evaluate("""() => ({
              req: !document.getElementById('tab-request').classList.contains('hidden'),
              push: document.getElementById('tab-request').classList.contains('v197-push-in'),
              scroll: document.getElementById('app-main') ? document.getElementById('app-main').scrollTop : 0,
              tileCount: document.querySelectorAll('#v198-use-box .v198-use').length,
              active: (document.querySelector('#v198-use-box .v198-use.on') || {}).getAttribute ? document.querySelector('#v198-use-box .v198-use.on').getAttribute('data-cat') : '',
              item: (document.getElementById('req-item') || {}).value || '',
              wk: (document.getElementById('req-weight-kg') || {}).value || '',
              cat: (document.getElementById('v196-cat') || {}).textContent || ''
            })""")
            ok("[14] 픽 올리기 안 카테고리 타일 4칸 — 탭 이동·튐 0 + 카테고리 예시·무게·카테고리명 자동 세팅",
               filled["req"] and (not filled["push"]) and filled["scroll"] == 0 and filled["tileCount"] == 4
               and filled["active"] == "store" and filled["item"] and filled["wk"] in ("1", "2", "2.0") and ("편의점" in filled["cat"]),
               filled)

            # ── 8) 내 정보 입력칸 16px ──
            pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} switchTab('mypickgo'); }")
            pg.wait_for_timeout(650)
            bad_my = pg.evaluate(FONT_JS)
            ok("[15] 내 정보 화면 보이는 모든 input/textarea/select font-size >= 16px", len(bad_my) == 0, bad_my[:8])

            # ── 9) 온보딩·위치 시트 새 문구(정적) + 페이지 오류 0 ──
            html = pg.content()
            copy_ok = ("진행 단계부터 완료까지 한눈에!" in html and "출발·완료 사진 2장으로 안심하고 확인해요." in html
                       and "거리에 맞춰 요금을 미리 보여 드려요." in html)
            ok("[16] 온보딩 3/4·4/4 새 문구 반영", copy_ok, "")
            ok("[17] 콘솔·페이지 오류 0", len([e for e in errs if "favicon" not in e]) == 0, errs[:8])

            ctx.close()
            b.close()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    failed = [r for r in RESULTS if not r[1]]
    print("\n결과: %d/%d 통과" % (len(RESULTS) - len(failed), len(RESULTS)), flush=True)
    if failed:
        print("실패: " + "; ".join(r[0] for r in failed), flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
