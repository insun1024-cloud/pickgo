#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.203 [엣지 스와이프 뒤로가기 검증] — iOS 감각 왼쪽 끝 24px 스와이프.

검사 항목(사용자 요청 2026-12-30):
  A) 왼쪽 끝 24px 이내에서만 잠금(제스처 락) — 24px 밖(x=100)에서는 절대 안 잡힘
  B) 지도 드래그 영역 · 입력칸에서 시작하면 무시(오작동 0) · 최상위 홈 탭에서는 무시
  C) 짧은 이동은 silk 곡선으로 원위치 복귀 + 인라인 transform/transition/will-change 깨끗이 정리
  D) 화면 폭 30% 이상 스와이프 → 기존 뒤로가기(또는 닫기) 핸들러 실행 · 스타일 잔류 0(빈 화면·멈춤 0)
  E) 상단 뒤로가기·닫기 버튼은 그대로 보이고 그대로 동작

실행:
  python3 tools/test_swipe_back_196.py                 (임시 로컬 서버를 스스로 띄움)
  PICKRUN_BASE=http://127.0.0.1:PORT python3 tools/test_swipe_back_196.py   (preflight 연동)
"""
import json
import os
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
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("" if cond else ("  → " + str(detail)[:400])), flush=True)
    return bool(cond)


def start_server():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr196-swipe-")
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

# 합성 터치 스와이프 — 실제 터치 이벤트(TouchEvent)로 document 캡처 리스너를 그대로 탄다
SWIPE_JS = """
async (o) => {
  const w = window, d = document;
  const target = (o.sel ? d.querySelector(o.sel) : null) || d.elementFromPoint(o.x0, o.y0) || d.body;
  const mk = (x, y) => new Touch({ identifier: o.id || 7001, target: target, clientX: x, clientY: y, pageX: x, pageY: y, screenX: x, screenY: y, radiusX: 2, radiusY: 2, force: 1 });
  const fire = (type, x, y) => {
    const t = mk(x, y);
    const ev = new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === 'touchend' || type === 'touchcancel' ? [] : [t], targetTouches: type === 'touchend' || type === 'touchcancel' ? [] : [t], changedTouches: [t] });
    target.dispatchEvent(ev);
  };
  const raf = () => new Promise(r => requestAnimationFrame(() => r()));
  const x0 = o.x0, y0 = o.y0, x1 = o.x1, y1 = o.y1, steps = o.steps || 6;
  const now0 = performance.now();
  fire('touchstart', x0, y0);
  const locked0 = !!(w.__v196Swipe && w.__v196Swipe.isLocked());
  const tgt0 = (w.__v196Swipe && w.__v196Swipe.target()) || '';
  await raf();
  let sawLock = locked0;
  for (let i = 1; i <= steps; i++) {
    const x = x0 + (x1 - x0) * i / steps, y = y0 + (y1 - y0) * i / steps;
    fire('touchmove', x, y);
    await raf();
    if (w.__v196Swipe && w.__v196Swipe.isLocked()) sawLock = true;
    if (o.delay) await new Promise(r => setTimeout(r, o.delay));
  }
  const mid = o.mid || null;
  const snap = () => { const e = mid ? d.querySelector(mid) : null; if (!e) return null; const cs = getComputedStyle(e); return { tf: e.style.transform, tr: e.style.transition, wc: e.style.willChange, sh: e.style.boxShadow, ctf: cs.transform }; };
  const before = snap();
  const lockedBeforeEnd = !!(w.__v196Swipe && w.__v196Swipe.isLocked());
  fire('touchend', x1, y1);
  await new Promise(r => setTimeout(r, (o.wait == null ? 420 : o.wait)));
  await raf();
  return { locked0, tgt0, sawLock, lockedBeforeEnd, before, after: snap() };
}
"""


def main():
    from playwright.sync_api import sync_playwright
    proc = None
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    if not base:
        proc, base = start_server()
    print("v4.5.203 엣지 스와이프 뒤로가기 검증 — base=%s" % base, flush=True)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                has_touch=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script(INIT_JS)
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
            pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)

            # 0) 정적 — 스와이프 모듈 · 상단 뒤로 버튼 유지
            html = pg.goto(base + "/", wait_until="domcontentloaded", timeout=60000) and pg.content()
            pg.wait_for_timeout(2600)
            pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
            pg.wait_for_timeout(700)
            pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
            pg.wait_for_timeout(600)
            js_ok = pg.evaluate("() => ({ sw: !!(window.__v196Swipe && typeof window.__v196Swipe.isLocked === 'function'), back: !!document.getElementById('v194-req-back'), subback: document.querySelectorAll('.sub-back').length })")
            ok("[S-1] 스와이프 모듈 로드 · 상단 뒤로 버튼(#v194-req-back · .sub-back) 그대로 존재",
               js_ok.get("sw") and js_ok.get("back") and js_ok.get("subback", 0) > 0, js_ok)

            # 1) 홈(최상위 탭)에서는 스와이프 무시
            r_home = pg.evaluate(SWIPE_JS, {"x0": 6, "y0": 420, "x1": 240, "y1": 426, "mid": "#tab-calls"})
            ok("[S-2] 최상위 홈 탭에서는 엣지 스와이프 무시(락 0 · transform 0)",
               (not r_home["sawLock"]) and (not r_home["after"] or (r_home["after"]["tf"] or "") == ""), r_home)

            # 2) 픽 올리기(탭) — 24px 밖(x=100)에서는 락 0
            pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
            pg.wait_for_timeout(900)
            r_far = pg.evaluate(SWIPE_JS, {"x0": 100, "y0": 420, "x1": 260, "y1": 424, "mid": "#tab-request"})
            ok("[S-3] 왼쪽 끝 24px 밖(x=100) 시작 → 스와이프 락 0 (transform 0)",
               (not r_far["sawLock"]) and (not r_far["after"] or (r_far["after"]["tf"] or "") == ""), r_far)

            # 3) 입력칸에서 시작(x=10)하면 무시
            pg.evaluate("() => { try { w79GoStep(2); } catch (e) {} }")
            pg.wait_for_timeout(700)
            r_inp = pg.evaluate(SWIPE_JS, {"x0": 10, "y0": 300, "x1": 200, "y1": 302, "sel": "#req-item", "mid": "#tab-request"})
            ok("[S-4] 입력칸(input)에서 시작한 스와이프 무시(글 입력 방해 0)",
               not r_inp["sawLock"], r_inp)

            # 4) 픽 올리기 2단계 — 엣지(x=8) 짧은 스와이프 = 원위치 복귀 + 인라인 스타일 정리
            pg.evaluate("() => { try { document.activeElement && document.activeElement.blur(); } catch (e) {} }")
            r_snap = pg.evaluate(SWIPE_JS, {"x0": 8, "y0": 300, "x1": 48, "y1": 302, "mid": "#tab-request", "steps": 8, "delay": 12})
            ok("[S-5] 엣지 24px 이내 락 성공 · 이동 1:1 translate3d 추적",
               r_snap["sawLock"] and bool(r_snap["before"]) and "translate3d" in (r_snap["before"]["tf"] or "") and "px" in (r_snap["before"]["tf"] or ""), r_snap)
            ok("[S-6] 30% 미만(40px) → 원위치 복귀 · transform/transition/will-change 잔류 0",
               bool(r_snap["after"]) and (r_snap["after"]["tf"] or "") == "" and (r_snap["after"]["tr"] or "") == ""
               and (r_snap["after"]["wc"] or "") == "" and (r_snap["after"]["sh"] or "") == "", r_snap)
            still_req = pg.evaluate("() => ({ req: !document.getElementById('tab-request').classList.contains('hidden'), step: window.__w79Step })")
            ok("[S-7] 원위치 복귀 뒤 화면 그대로(픽 올리기 열림 유지 · 멈춤 0)",
               still_req.get("req") and still_req.get("step") == 2, still_req)

            # 5) 픽 올리기 2단계 — 화면 폭 30% 이상(>=117px) → 기존 뒤로 핸들러(#v194-req-back) 실행
            r_dis = pg.evaluate(SWIPE_JS, {"x0": 8, "y0": 300, "x1": 208, "y1": 302, "mid": "#tab-request", "steps": 8, "delay": 12, "wait": 520})
            after_step = pg.evaluate("() => ({ step: window.__w79Step, tf: document.getElementById('tab-request').style.transform, tr: document.getElementById('tab-request').style.transition, wc: document.getElementById('tab-request').style.willChange, sh: document.getElementById('tab-request').style.boxShadow, hidden: document.getElementById('tab-request').classList.contains('hidden') })")
            ok("[S-8] 30% 이상 스와이프 → 기존 뒤로 핸들러 실행(2단계 → 1단계)",
               r_dis["sawLock"] and after_step.get("step") == 1 and after_step.get("hidden") is False, after_step)
            ok("[S-9] 닫힘 뒤 인라인 transform/transition/will-change/box-shadow 잔류 0 (멈춤·빈 화면 0)",
               (after_step.get("tf") or "") == "" and (after_step.get("tr") or "") == "" and (after_step.get("wc") or "") == "" and (after_step.get("sh") or "") == "", after_step)

            # 6) 지도 드래그 영역에서 시작(x=10)하면 무시
            pg.evaluate("() => { try { switchTab('map'); } catch (e) {} }")
            pg.wait_for_timeout(1800)
            r_map = pg.evaluate(SWIPE_JS, {"x0": 10, "y0": 260, "x1": 220, "y1": 264, "sel": "#map-canvas", "mid": "#tab-map"})
            ok("[S-10] 지도 드래그 영역에서 시작한 스와이프 무시(지도 이동 방해 0)",
               not r_map["sawLock"], r_map)

            # 7) 모달(로그인 시트) — 엣지 스와이프로 닫힘 + 닫기 버튼 그대로 동작
            pg.evaluate("() => { try { openAuthModal(); } catch (e) {} }")
            pg.wait_for_timeout(700)
            btn_vis = pg.evaluate("""() => { const m = document.getElementById('auth-modal'); const x = m ? m.querySelector('.sheet-x') : null; if (!x) return null; const r = x.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height), open: !m.classList.contains('hidden') }; }""")
            ok("[S-11] 모달 닫기 버튼(.sheet-x) 그대로 보임(열림 상태)", bool(btn_vis) and btn_vis["open"] and btn_vis["w"] >= 30 and btn_vis["h"] >= 30, btn_vis)
            r_mod = pg.evaluate(SWIPE_JS, {"x0": 8, "y0": 600, "x1": 168, "y1": 602, "mid": "#auth-modal .modal-sheet", "steps": 8, "delay": 12, "wait": 520})
            mod_after = pg.evaluate("() => { const m = document.getElementById('auth-modal'); const sh = m.querySelector('.modal-sheet'); return { hidden: m.classList.contains('hidden'), tf: sh.style.transform, tr: sh.style.transition, bg: m.style.backgroundColor }; }")
            ok("[S-12] 모달 시트 엣지 스와이프 30%↑ → 기존 닫기 핸들러 실행(모달 닫힘) · 시트 스타일 정리",
               r_mod["sawLock"] and mod_after.get("hidden") is True and (mod_after.get("tf") or "") == "" and (mod_after.get("tr") or "") == "", mod_after)

            # 8) 상단 뒤로 버튼 클릭은 그대로 동작
            pg.evaluate("() => { try { switchTab('request'); } catch (e) {} }")
            pg.wait_for_timeout(700)
            pg.click("#v194-req-back")
            pg.wait_for_timeout(600)
            back_ok = pg.evaluate("() => ({ step: window.__w79Step, hidden: document.getElementById('tab-request').classList.contains('hidden') })")
            ok("[S-13] 상단 ← 뒤로 버튼 클릭 그대로 동작(픽 올리기 닫힘 또는 1단계)", back_ok.get("hidden") is True or back_ok.get("step") == 1, back_ok)

            ok("[공통] pageerror 0 · 콘솔 오류 0", len(errs) == 0, errs[:4])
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
    print("v4.5.203 엣지 스와이프 검증: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
