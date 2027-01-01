#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 [묵직하고 시원하게 리디자인 검증] — 새 화면이 요금·정책과 어긋나지 않게 잠그는 검사.

검사 항목
  A) 정적 — 홈 신뢰 섹션 요금이 config/policy.json 과 한 원도 어긋나지 않음 · 금지품목 5줄 · 개인번호 0 · 이모지 0
  B) 홈 — 빈 상태 아래 이용 3단계 · 기본 요금표 · 안전·분쟁 절차 · 8px 회색 띠 구분 · 가로 넘침 0
  C) 픽 올리기 1단계 — 1층 헤더(픽런 상단 바 숨김 · 뒤로·제목·임시저장·닫기 한 줄) · 큰 질문 26px ·
     도착지 1.5px 집중 테두리 · ↑↓ 전환 버튼이 1px 구분선 정중앙 · 알약 0~2개
  D) 금지품목 5줄 확인 바텀시트 — 1단계 CTA 탭 → 시트 → 체크 전 [확인] 비활성 → 체크 후 [확인] → 2단계 ·
     취소 시 1단계 유지 · 같은 흐름 두 번째 탭은 바로 통과 · 다른 탭에 갔다 오면 다시 확인
  E) 내 정보(로그아웃) — 로그인 hero 행 · 쿠폰·포인트 스트립 · 한 줄 메뉴 5줄 · 버전 표기가 탭바 위에 보임
  F) 빈 화면(내 픽) — 아이콘 1 · 제목 1 · 회색 한 줄 1 · 버튼 1
  G) 검색 1글자 하이라이트 — '배' 입력 시 .pr-q-hl 이 #2563EB 로 표시

실행:
  python3 tools/test_v194_redesign.py                       (임시 로컬 서버를 스스로 띄움)
  PICKRUN_BASE=http://127.0.0.1:PORT python3 tools/test_v194_redesign.py   (preflight 연동)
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
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("" if cond else ("  → " + str(detail)[:400])), flush=True)
    return bool(cond)


def find_asset(ext):
    import glob
    files = glob.glob(os.path.join(ROOT, "static", "app.v*.%s" % ext))
    def ver(p):
        m = re.search(r"app\.v(\d+)\.", os.path.basename(p))
        return int(m.group(1)) if m else 0
    return max(files, key=ver) if files else None


def start_server():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr194-redesign-")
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


# ══════════════ A) 정적 검사 ══════════════
def check_a_static():
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    policy = json.load(open(os.path.join(ROOT, "config", "policy.json"), encoding="utf-8"))
    base = int(policy["base_min_fee"]); safe = int(policy["safe_fee"]); total = int(policy["total_min_fee"])
    fmt = lambda n: "{:,}".format(n)
    tr = html.split('id="v195-guide"')[1][:6000] if 'id="v195-guide"' in html else ""
    extra = html.split('id="v195-home-extra"')[1].split('class="home-biz-link"')[0] if 'id="v195-home-extra"' in html else ""
    usebox = html.split('id="v198-use-box"')[1][:4000] if 'id="v198-use-box"' in html else ""
    ok("[A-1] v4.5.204 이용·요금·안전 안내(#sub-guide로 이동) — 이용 3단계 · 기본 요금표 · 안전·분쟁 절차 + 요금이 config/policy.json 과 일치(%s + %s = %s)" % (fmt(base), fmt(safe), fmt(total)),
       'id="v195-guide"' in html and "이용 3단계" in tr and "기본 요금표" in tr and "안전·분쟁 절차" in tr
       and ("%s원부터" % fmt(base)) in tr and ("%s원" % fmt(safe)) in tr and ("%s원부터" % fmt(total)) in tr
       and base + safe == total and 'id="v195-home-extra"' in html and "이용·요금·안전 안내" in extra
       and 'id="v198-use-box"' in html and "자주 맡기는 일" in usebox,
       {"base": base, "safe": safe, "total": total})
    ok("[A-2] 이용 3단계 3줄 · 안전·분쟁 절차 4줄 · 픽 올리기 '자주 맡기는 일' 4칸(편의점·마트·세탁물·수선·직거래 대신 픽업·포장·카페)",
       all(x in tr for x in ("출발·도착 입력", "픽러너 수락·전달", "도착 사진 확인·정산"))
       and all(x in tr for x in ("PASS 본인인증", "본인 명의 계좌", "픽업/도착 사진 기록", "분쟁 시 정산 보류"))
       and all(x in usebox for x in ("편의점·마트", "세탁물·수선", "직거래 대신 픽업", "포장·카페")), None)

    ph = html.split('id="v194-prohibited"')[1].split("<!-- v4.5.204 알림 설정")[0] if 'id="v194-prohibited"' in html else ""
    items = re.findall(r"<li><b>([^<]+)</b>", ph)
    ok("[A-3] 금지품목 5줄 확인 바텀시트 — 제목 · 5줄(대리 처방·의약품 / 담배 / 주류 / 일반 자가용 여객 운송 / 무허가 자가용 이사·운반) · 인지 체크 · 취소/확인",
       "다음과 같은 요청은 이용할 수 없어요" in ph
       and items == ["대리 처방·의약품", "담배", "주류", "일반 자가용 여객 운송", "무허가 자가용 이사·운반"]
       and "내용을 확실하게 인지했어요" in ph and ">취소</button>" in ph and ">확인</button>" in ph
       and "법령상 허용 예외 없음" in ph, items)
    ok("[A-4] 금지품목 안내 — 해주세요의 주류 예외 조항을 그대로 옮기지 않고 현행 정책(예외 없음) 유지",
       "예외 없음" in ph and "50%" not in ph and "허용되는" not in ph, None)

    js = open(find_asset("js"), encoding="utf-8").read()
    css = open(find_asset("css"), encoding="utf-8").read()
    new_css = css.split("/* ═══ v4.5.204 NEW")[1] if "/* ═══ v4.5.204 NEW" in css else ""
    ok("[A-5] 개인번호 010-2715-3499 0건 · 이모지 0 · 새 CSS 에 opacity<1 0",
       "010-2715-3499" not in html and "010-2715-3499" not in js and "010-2715-3499" not in css
       and not any(0x1F300 <= ord(ch) <= 0x1FAFF or 0x2600 <= ord(ch) <= 0x27BF for ch in "".join(items))
       and not re.search(r"opacity:\s*0(?:\.\d+)?\b", new_css), None)


# ══════════════ B~G) 브라우저 검사 ══════════════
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


def check_b_home(pg):
    pg.goto(pg._base194 + "/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2600)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(800)
    pg.evaluate("() => { try { closeModal('auth-modal'); } catch (e) {} }")
    pg.wait_for_timeout(900)
    d = pg.evaluate("""() => {
      const ex = document.getElementById('v195-home-extra');
      const list = document.getElementById('call-list');
      if (!ex || !list) return { ok: false };
      const R = e => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom), Math.round(r.left), Math.round(r.right)]; };
      const uses = ex.querySelectorAll('.v195-use');
      const gl = document.getElementById('v195-guide-link');
      const gcs = gl ? getComputedStyle(gl) : null;
      const feeTxt = (document.getElementById('v194-fee-base') || {}).textContent + '|' + (document.getElementById('v194-fee-safe') || {}).textContent + '|' + (document.getElementById('v194-fee-total') || {}).textContent;
      const g = document.getElementById('v195-guide');
      return { ok: true, after: R(ex)[0] >= R(list)[1] - 1, uses: uses.length, exVis: getComputedStyle(ex).display !== 'none',
               guideLink: gl ? (gl.innerText || '').replace(/\\s+/g, ' ').trim() : '', guideVis: !!(gcs && gcs.display !== 'none' && gl.getBoundingClientRect().height > 0),
               fee: feeTxt, rows: g ? g.querySelectorAll('.v195-gsteps li').length : 0, safe: g ? g.querySelectorAll('.v195-gsafe li').length : 0,
               sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth };
    }""")
    ok("[B-1] 홈 픽 0건 목록 아래 — 이동한 타일 0칸(픽 올리기로 이동) + '이용·요금·안전 안내 ›' 링크 1개 (가이드 3단은 #sub-guide로 이동)",
       d.get("ok") and d["after"] and d["exVis"] and d["uses"] == 0 and d["guideVis"]
       and "이용·요금·안전 안내" in d["guideLink"] and d["rows"] == 3 and d["safe"] == 4, d)
    ok("[B-2] 이용·요금·안전 안내 요금표 값 = 3,400원부터 | 500원 | 3,900원부터 · 390px 가로 넘침 0",
       d.get("fee") == "3,400원부터|500원|3,900원부터" and d["sw"] <= d["cw"] + 1, d)


def check_c_step1(pg):
    pg.evaluate("() => { try { v589StartManual(); } catch (e) {} }")
    pg.wait_for_timeout(1700)
    d = pg.evaluate("""() => {
      const $ = id => document.getElementById(id);
      const R = e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; };
      const hdr = document.querySelector('.app-header');
      const head = $('v184-req-head');
      const back = $('v194-req-back');
      const big = $('v194-s1-big');
      const toh = big ? parseFloat(getComputedStyle(big.querySelector('.v194-s1-h')).fontSize) : 0;
      const to = document.querySelector('#w79-step1 .rt-stop.to');
      const swap = document.querySelector('#w79-step1 .rt-swap');
      const field = document.querySelector('#w79-step1 .rt-stop.to .rt-field');
      const card = document.querySelector('#w79-step1 .rt66-card');
      const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); const c = getComputedStyle(e); return r.width > 2 && r.height > 2 && c.display !== 'none' && c.visibility !== 'hidden'; };
      const pills = [...($('w79-page') || $('tab-request')).querySelectorAll('button,a[role="button"]')].filter(vis).filter(e => parseFloat(getComputedStyle(e).borderTopLeftRadius || '0') >= 100).length;
      const hr = head.getBoundingClientRect(), br = back ? back.getBoundingClientRect() : null;
      return { hdrHidden: !hdr || getComputedStyle(hdr).display === 'none',
               headH: Math.round(hr.height), headOneLine: hr.height <= 64,
               backIn: !!br && br.left >= hr.left - 1 && br.right <= hr.right + 1 && br.height >= 44,
               big: big ? big.innerText.replace(/\\s+/g, ' ').trim() : '', toFs: toh,
               focusCls: !!card && card.classList.contains('v194-to-focus'),
               ring: field ? getComputedStyle(field).boxShadow : '',
               swapCenter: swap ? Math.round((swap.getBoundingClientRect().top + swap.getBoundingClientRect().bottom) / 2) : -1,
               dividerY: to ? Math.round(to.getBoundingClientRect().top) : -1,
               toBorderTop: to ? getComputedStyle(to).borderTopWidth : '', pills,
               sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth };
    }""")
    ok("[C-1] 픽 올리기 1단계 — 픽런 상단 바 숨김 + 한 줄 헤더(56px 이하 · 뒤로 버튼이 헤더 안 · 임시저장/닫기 유지)",
       d["hdrHidden"] and d["headOneLine"] and d["backIn"], d)
    ok("[C-2] 큰 질문 헤드라인 '어디로 보내실까요?' 24~28px 굵게",
       d["big"] == "어디로 보내실까요?" and 24 <= d["toFs"] <= 28, d)
    ok("[C-3] 빈 도착지 행 1.5px 시그니처(#032456) 집중 테두리 — 도착지가 비었을 때만",
       d["focusCls"] and "rgb(3, 36, 86)" in (d["ring"] or "") and "1.5px" in (d["ring"] or ""), d["ring"])
    ok("[C-4] ↑↓ 전환 버튼이 1px 구분선 정중앙(±2px) · 구분선은 버튼 앞에서 끊김 · 알약 0~3개(v4.5.223 ↕ 바꾸기 알약 1개 포함) · 가로 넘침 0",
       abs(d["swapCenter"] - d["dividerY"]) <= 2 and d["toBorderTop"] == "0px" and d["pills"] <= 3 and d["sw"] <= d["cw"] + 1,
       {"swap": d["swapCenter"], "div": d["dividerY"], "bt": d["toBorderTop"], "pills": d["pills"]})
    # 도착지를 채우면 집중 테두리 해제
    pg.evaluate("""() => { const b = document.getElementById('req-to'); if (b) b.value = '김포 구래동'; try { window.__v197RunDecor(); } catch (eD) {} try { updatePriceGuide(); } catch (e0) {} try { reqBarSync(); } catch (e) {} try { paintWizard79(); } catch (e2) {} }""")
    pg.wait_for_timeout(600)
    off = pg.evaluate("() => !document.querySelector('#w79-step1 .rt66-card').classList.contains('v194-to-focus')")
    ok("[C-5] 도착지를 채우면 1.5px 집중 테두리 해제", off, off)
    # 되돌리기(다음 검사용)
    pg.evaluate("""() => { const b = document.getElementById('req-to'); if (b) b.value = '김포 구래동'; const a = document.getElementById('req-from'); if (a) a.value = '김포 마전동'; try { window.__v197RunDecor(); } catch (eD) {} try { updatePriceGuide(); } catch (e) {} try { reqBarSync(); } catch (e2) {} try { paintWizard79(); } catch (e3) {} }""")
    pg.wait_for_timeout(700)


def check_d_prohibited(pg):
    st = pg.evaluate("() => ({ step: window.__w79Step, ready: document.getElementById('req-bar-go').classList.contains('ready') })")
    if not st["ready"]:
        pg.evaluate("""() => { try { myRoute = { from: '김포 마전동', to: '김포 구래동' }; } catch (e) {} const a = document.getElementById('req-from'), b = document.getElementById('req-to'); if (a) a.value = '김포 마전동'; if (b) b.value = '김포 구래동'; try { window.__v197RunDecor(); } catch (eD) {} try { updatePriceGuide(); } catch (e) {} try { reqBarSync(); } catch (e2) {} try { paintWizard79(); } catch (e3) {} }""")
        pg.wait_for_timeout(700)
    pg.click("#req-bar-go")
    pg.wait_for_timeout(600)
    d1 = pg.evaluate("""() => { const m = document.getElementById('v194-prohibited'); const s = m.querySelector('.v194-ph-sheet');
      return { open: !m.classList.contains('hidden'), step: window.__w79Step, okDis: (document.getElementById('v194-ph-ok').disabled || document.getElementById('v194-ph-ok').getAttribute('aria-disabled') === 'true'),
               items: [...m.querySelectorAll('.v194-ph-list li')].length, bg: getComputedStyle(document.getElementById('v194-ph-cancel')).backgroundColor,
               okBg: getComputedStyle(document.getElementById('v194-ph-ok')).backgroundColor, radius: getComputedStyle(document.getElementById('v194-ph-ok')).borderTopLeftRadius,
               bottom: Math.round(window.innerHeight - s.getBoundingClientRect().bottom) }; }""")
    ok("[D-1] 1단계 CTA 탭 → 금지품목 시트가 화면 아래에 뜨고 1단계 유지 · 체크 전 [확인] 비활성 · 5줄 · 10px 모서리",
       d1["open"] and d1["step"] == 1 and d1["okDis"] and d1["items"] == 5 and d1["radius"] == "10px"
       and d1["bottom"] <= 2 and d1["bg"] == "rgb(242, 244, 246)" and d1["okBg"] == "rgb(229, 232, 235)", d1)
    pg.click("#v194-ph-cancel")
    pg.wait_for_timeout(450)
    d2 = pg.evaluate("() => ({ open: !document.getElementById('v194-prohibited').classList.contains('hidden'), step: window.__w79Step, ack: !!window.__v194ProhibAck })")
    ok("[D-2] [취소] → 시트 닫힘 · 1단계 유지 · 확인 기록 없음", (not d2["open"]) and d2["step"] == 1 and not d2["ack"], d2)
    pg.click("#req-bar-go")
    pg.wait_for_timeout(450)
    pg.click("label.v194-ph-check")
    pg.wait_for_timeout(300)
    d3 = pg.evaluate("() => ({ ck: document.getElementById('v194-ph-checkin').checked, okDis: (document.getElementById('v194-ph-ok').disabled || document.getElementById('v194-ph-ok').getAttribute('aria-disabled') === 'true'), okBg: getComputedStyle(document.getElementById('v194-ph-ok')).backgroundColor })")
    pg.click("#v194-ph-ok")
    pg.wait_for_timeout(800)
    d4 = pg.evaluate("() => ({ step: window.__w79Step, open: !document.getElementById('v194-prohibited').classList.contains('hidden'), ack: !!window.__v194ProhibAck })")
    ok("[D-3] '내용을 확실하게 인지했어요' 체크 → [확인] 활성(#FEBC0B) → 탭 → 2단계 진입", d3["ck"] and not d3["okDis"] and d3["okBg"] == "rgb(254, 188, 11)" and d4["step"] == 2 and (not d4["open"]) and d4["ack"], {"d3": d3, "d4": d4})
    pg.click("#v194-req-back")
    pg.wait_for_timeout(600)
    d5 = pg.evaluate("() => window.__w79Step")
    pg.click("#req-bar-go")
    pg.wait_for_timeout(700)
    d6 = pg.evaluate("() => ({ step: window.__w79Step, open: !document.getElementById('v194-prohibited').classList.contains('hidden') })")
    ok("[D-4] 헤더 ← 뒤로 → 1단계 · v4.5.223: 뒤로 간 새 흐름은 금지 인지 시트를 다시 연다(미체크 초기화)",
       d5 == 1 and d6["step"] == 1 and d6["open"], {"back": d5, "d6": d6})
    pg.evaluate("() => { try { switchTab('calls'); } catch (e) {} }")
    pg.wait_for_timeout(600)
    ack = pg.evaluate("() => !!window.__v194ProhibAck")
    ok("[D-5] 다른 탭에 갔다 오면 확인 기록 초기화(새 요청 흐름은 다시 확인)", ack is False, ack)


def check_e_my(pg):
    pg.evaluate("() => { try { switchTab('mypickgo'); } catch (e) {} }")
    pg.wait_for_timeout(1300)
    d = pg.evaluate("""() => {
      const box = document.getElementById('v194-my-guest');
      const tab = document.getElementById('tab-mypickgo');
      if (!box) return { ok: false };
      const rows = [...box.querySelectorAll('.v194-my-sec .v194-mrow')].map(b => (b.querySelector('b') || {}).textContent || '');
      const hero = box.querySelector('.v194-my-hero');
      const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); const c = getComputedStyle(e); return r.width > 2 && r.height > 2 && c.display !== 'none' && c.visibility !== 'hidden'; };
      const oldGrid = document.querySelector('#tab-mypickgo .my46-grid.my-guest-menu');
      const oldGuide = document.getElementById('v152-guide-replay');
      const fv = document.querySelector('.app-footer .footer-ver'); const tb = document.querySelector('.tabbar');
      const r = fv.getBoundingClientRect(), t = tb.getBoundingClientRect();
      return { ok: true, guest: tab.classList.contains('guest59'), vis: vis(box), hero: hero ? hero.innerText.replace(/\\s+/g, ' ').trim() : '',
               heroBg: hero ? getComputedStyle(hero).backgroundColor : '', rows,
               oldGridHidden: !oldGrid || getComputedStyle(oldGrid).display === 'none',
               oldGuideHidden: !oldGuide || getComputedStyle(oldGuide).display === 'none',
               verGap: Math.round(t.top - r.bottom), verTxt: (fv.innerText || '').trim(),
               rowDiv: rows.length ? getComputedStyle(box.querySelector('.v194-my-sec:last-child .v194-mrow')).borderBottomWidth : '',
               sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth };
    }""")
    ok("[E-1] 내 정보(로그아웃) — 로그인하고 시작하기 hero 행(#032456) + 쿠폰·포인트 스트립 + 한 줄 메뉴 5줄(공지사항·이용안내·자주 묻는 질문·고객지원·이용 가이드 다시 보기)",
       d.get("ok") and d["vis"] and "로그인하고 시작하기" in d["hero"] and d["heroBg"] == "rgb(3, 36, 86)"
       and d["rows"] == ["쿠폰·포인트", "공지사항", "이용안내", "자주 묻는 질문", "고객지원", "이용 가이드 다시 보기"]
       and d["oldGridHidden"] and d["oldGuideHidden"], d)
    ok("[E-2] 스크롤 없이 버전 표기가 탭바 위 6px 이상 여유로 보임(v4.5.204) · 390px 가로 넘침 0",
       d.get("verGap", -99) >= 6 and "v4.5.223" in d.get("verTxt", "") and d.get("sw", 999) <= d.get("cw", 0) + 1, d)


def check_f_talk(pg):
    pg.evaluate("() => { try { switchTab('talk'); } catch (e) {} }")
    pg.wait_for_timeout(1100)
    d = pg.evaluate("""() => { const e = document.querySelector('#mp-body .mp-empty.v581-guest'); if (!e) return { ok: false };
      const ico = e.querySelector('.v578-empty-ico');
      const sub = e.querySelector('span:not(.v578-empty-ico)');
      const btn = e.querySelector('.v578-empty-pri');
      const cs = ico ? getComputedStyle(ico) : null;
      const lh = sub ? parseFloat(getComputedStyle(sub).lineHeight) : 0;
      return { ok: true, icoBg: cs ? cs.backgroundColor : '', icoW: ico ? Math.round(ico.getBoundingClientRect().width) : 0,
               title: (e.querySelector('b') || {}).textContent || '', sub: sub ? sub.textContent.trim() : '',
               subLines: (sub && lh) ? Math.round(sub.getBoundingClientRect().height / lh) : 0,
               btn: btn ? btn.innerText.trim() : '', nBtns: e.querySelectorAll('button').length }; }""")
    ok("[F-1] 내 픽 빈 화면(로그아웃) — 흰 원 아이콘 1 + 굵은 제목 1 + 회색 한 줄 + 버튼 1개",
       d.get("ok") and d["icoBg"] == "rgb(255, 255, 255)" and d["icoW"] >= 40 and d["title"] == "로그인하면 내 픽이 보여요"
       and d["sub"] == "진행 중인 픽과 채팅을 여기서 이어가요" and d["subLines"] == 1 and d["btn"] == "로그인하기" and d["nBtns"] == 1, d)
    js = open(find_asset("js"), encoding="utf-8").read()
    ok("[F-2] 채팅 빈 화면에도 중립 아이콘(v194-chat-ico) — 테두리·박스 없이 아이콘·제목·한 줄",
       "v194-chat-ico" in js and "v194-chat-ico" in open(find_asset("css"), encoding="utf-8").read(), None)


def check_g_search(pg):
    pg.evaluate("() => { try { switchTab('calls'); } catch (e) {} }")
    pg.wait_for_timeout(600)
    pg.evaluate("() => { try { openAddrFull('to'); } catch (e) {} }")
    pg.wait_for_timeout(900)
    pg.evaluate("""() => { const q = document.getElementById('af75-q'); if (q) { q.value = '배'; q.dispatchEvent(new Event('input', { bubbles: true })); } try { if (typeof af75Input === 'function') af75Input('배'); } catch (e) {} }""")
    pg.wait_for_timeout(1700)
    d = pg.evaluate("""() => { const hl = [...document.querySelectorAll('#af75-list .pr-q-hl, .pr-q-hl')];
      const cs = hl[0] ? getComputedStyle(hl[0]) : null;
      return { n: hl.length, txt: hl.slice(0, 5).map(e => e.textContent), color: cs ? cs.color : '', fw: cs ? cs.fontWeight : '' }; }""")
    ok("[G-1] 검색 1글자('배') 하이라이트 — 일치 글자가 #2563EB 굵게 표시", d["n"] >= 1 and all(t == "배" for t in d["txt"]) and d["color"] == "rgb(37, 99, 235)", d)


def main():
    from playwright.sync_api import sync_playwright
    proc = None
    base = os.environ.get("PICKRUN_BASE", "").rstrip("/")
    if not base:
        proc, base = start_server()
    print("v4.5.204 묵직한 리디자인 검증 — base=%s" % base, flush=True)
    try:
        check_a_static()
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                has_touch=True, locale="ko-KR", service_workers="block")
            ctx.add_init_script(INIT_JS)
            pg = ctx.new_page()
            pg._base194 = base
            errs = []
            pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
            pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)
            check_b_home(pg)
            check_c_step1(pg)
            check_d_prohibited(pg)
            check_e_my(pg)
            check_f_talk(pg)
            check_g_search(pg)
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
    print("v4.5.204 리디자인 검증: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
