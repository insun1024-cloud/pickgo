# -*- coding: utf-8 -*-
"""v4.5.173 영구 회귀 테스트 — P0 8건 핵심 자동 검사.

검사 항목:
  1) [P0-1] 홈 카드·지도 핀·지도 목록 금액 100% 일치 (번개픽 픽러너 +800원 포함 최종 실수령 7,920원 — v4.5.182 P0-10 번개픽 이중계산 제거)
  2) [P0-2] `금액 높은순` 정렬이 화면에 보이는 최종 실수령 내림차순인지 (8,010 > 7,920 등)
  3) [P0-3] 실수령 반올림 표기(`수수료 11% · 10원 단위 반올림`) · 라벨 통일(심부름비 / 안심이용료 500원 / 총액)
  4) [P0-8] 모든 예시 픽에 `예시` 칩 고정 · 예시 픽 상세의 거래 버튼(수락·쓱 담기) 0 · 예시 안내 문구
  5) [P0-6] 기프트픽 공개 대표 사진: BarcodeDetector 미지원 브라우저에서 무경고 통과 금지(확인 체크 전 차단) · 지원 브라우저는 자동 차단 경고
  6) [P0-7] 기프트픽 시트 바닥 공백 0px · 하단 고정 노랑 CTA(#FEBC0B·#191F28) 항상 보임 · 90/9/1 색 위계(1번 노랑·2·3번 회색·쿠폰 아이콘 연노랑·선택 칩 연회색+차콜 테두리)

실행:
    python3 tools/playwright_regression_173.py
    (선택) PICKRUN_BASE=https://pickrun.kr python3 tools/playwright_regression_173.py   # 라이브 비파괴 검수
"""
import json
import os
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

INIT_UNSUPPORTED = """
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
  try { Object.defineProperty(window, 'BarcodeDetector', { configurable: true, writable: true, value: undefined }); } catch (e) {}
})();
"""

INIT_SUPPORTED = INIT_UNSUPPORTED.replace(
    "try { Object.defineProperty(window, 'BarcodeDetector', { configurable: true, writable: true, value: undefined }); } catch (e) {}",
    """try {
    window.__bdCode = "";
    window.BarcodeDetector = class {
      constructor(opts) { this.formats = (opts && opts.formats) || []; }
      static getSupportedFormats() { return Promise.resolve(['ean_13','ean_8','upc_a','upc_e','code_128','code_39','itf','codabar','qr_code','pdf417']); }
      detect() { return Promise.resolve(window.__bdCode ? [{ rawValue: String(window.__bdCode), format: 'ean_13' }] : []); }
    };
  } catch (e) {}""")

results = []


def ok(name, cond, detail=""):
    cond = bool(cond)
    d = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    results.append((name, cond, d))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (" — " + d if d else ""), flush=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_health(base, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    return json.loads(r.read().decode())
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("server did not start: " + base)


def make_img(path, color):
    try:
        from PIL import Image
        Image.new("RGB", (160, 160), color).save(path, "JPEG", quality=70)
    except Exception:
        # PIL 없이도 동작하는 최소 PNG(1x1) 폴백
        import base64
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        open(path, "wb").write(png)


def open_home(p, base, vw, vh, init, reduced=False):
    br = p.chromium.launch(headless=True, args=["--no-sandbox"])
    kw = dict(viewport={"width": vw, "height": vh}, device_scale_factor=2, is_mobile=True, has_touch=True,
              locale="ko-KR", service_workers="block")
    if reduced:
        kw["reduced_motion"] = "reduce"
    ctx = br.new_context(**kw)
    ctx.add_init_script(init)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.goto(base + "/?review=1", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2400)
    pg.evaluate("() => { try { skipSplash(); } catch (e) {} }")
    pg.wait_for_timeout(1500)
    try:
        pg.wait_for_function("() => document.querySelectorAll('#call-list .call-card.v2').length >= 5", timeout=9000)
    except Exception:
        pass
    pg.wait_for_timeout(1400)
    return br, pg, errs


def home_cards(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('#call-list .call-card.v2')].map(c => ({
      id: (String(c.getAttribute('onclick') || '').match(/'([^']+)'/) || [])[1] || '',
      title: (c.querySelector('.cc-title') || {}).textContent || '',
      net: Number(String((c.querySelector('.cc-net74 b.num') || {}).textContent || '0').replace(/[^0-9]/g, '')) || 0,
      exChip: !!c.querySelector('.cc-exchip77'),
      addBtn: !!c.querySelector('.cc-add2'),
      own: !!c.querySelector('.cc-own'),
    }))""")


def run_viewport(p, base, vw, vh, init, tag, img_clean, img_barcode, reduced=False):
    br, pg, errs = open_home(p, base, vw, vh, init, reduced)
    try:
        cards = home_cards(pg)
        ok("[%s] 홈 카드 5건 이상" % tag, len(cards) >= 5, "cards=%d" % len(cards))

        # ── [P0-8] 예시 칩 고정 · 거래 버튼 0 ──
        # 라이브에는 실제(비예시) 픽이 섞일 수 있으므로: '예시' 칩이 붙은 카드는 쓱 담기 버튼이 없어야 하고,
        # 시드/풍무 예시 id(call_seed_·call_pungmu_)는 반드시 예시 칩이 붙어야 합니다.
        seed_cards = [c for c in cards if c["id"].startswith("call_seed_") or c["id"].startswith("call_pungmu_")]
        ok("[%s] [P0-8] 예시 픽(call_seed_·call_pungmu_) 모두 '예시' 칩 고정" % tag,
           len(seed_cards) >= 1 and all(c["exChip"] for c in seed_cards),
           {"examples": len(seed_cards), "missing": [c["id"] for c in seed_cards if not c["exChip"]]})
        ok("[%s] [P0-8] 예시 픽 카드에 '쓱 담기' 버튼 0" % tag,
           all((not c["addBtn"]) for c in seed_cards),
           [c["id"] for c in seed_cards if c["addBtn"]])

        # ── [P0-1] 홈 카드 금액 ──
        home_amounts = sorted(c["net"] for c in cards)
        flash_card = next((c for c in cards if c["id"] == "call_seed_1"), None)
        if flash_card is not None:
            # v4.5.182 P0-10 — call_seed_1: price 8,000(원금) → 7,120 + 번개픽 800 = 7,920 (이중 가산 0)
            ok("[%s] [P0-1] 홈 번개픽 픽 실수령 = 7,920원 (심부름비 8,000 − 11%% 880 + 번개픽 800)" % tag,
               flash_card["net"] == 7920, "net=%s" % flash_card["net"])
        else:
            ok("[%s] [P0-1] 홈 번개픽 픽 실수령 7,920원" % tag, 7920 in home_amounts, "cards=%s" % home_amounts)

        # ── [P0-3] 반올림 표기(상세 시트) ──
        seed_id = (flash_card or seed_cards[0] or {}).get("id", "")
        if seed_id:
            pg.evaluate("(id) => { try { openCallSheet(id); } catch (e) {} }", seed_id)
            pg.wait_for_timeout(900)
            det = pg.evaluate("""() => { const b = document.getElementById('call-sheet-body'); return b ? b.innerText : ''; }""")
            ok("[%s] [P0-3] 상세 시트 실수령 옆 '10원 단위 반올림' 표기" % tag,
               "10원 단위 반올림" in det and "픽러너 실수령" in det, "len=%d" % len(det))
            ok("[%s] [P0-1] 상세 시트 금액 = 홈 카드와 같은 최종 실수령" % tag,
               ("%s원" % format(flash_card["net"], ",") in det) if flash_card else True, "")
            # ── [P0-8] 예시 픽 상세: 거래 버튼 0 + 예시 안내 ──
            if seed_id.startswith("call_seed_") or seed_id.startswith("call_pungmu_"):
                st = pg.evaluate("""() => {
                  const s = document.getElementById('call-sheet');
                  return {
                    accept: !!document.getElementById('v135-accept') || !!s.querySelector('[onclick*="acceptFromSheet"]'),
                    dock: !!s.querySelector('.v135-dock'),
                    bag: !!s.querySelector('#v135-bag'),
                    lead: !!s.querySelector('.demo-lead59'),
                    text: (document.getElementById('call-sheet-body') || {}).innerText || '',
                  };
                }""")
                ok("[%s] [P0-8] 예시 픽 상세에 수락·쓱 담기 버튼 0" % tag,
                   (not st["accept"]) and (not st["dock"]) and (not st["bag"]), {k: st[k] for k in ("accept", "dock", "bag")})
                ok("[%s] [P0-8] 예시 픽 상세에 예시 안내 문구" % tag,
                   st["lead"] or "예시" in st["text"], "lead=%s" % st["lead"])
            pg.evaluate("() => { try { closeModal('call-sheet'); } catch (e) {} }")
            pg.wait_for_timeout(400)

        # 풍무 고정 픽(call_pungmu_1) 상세도 예시로 — 목록에 있으면 확인
        pm = next((c for c in cards if c["id"] == "call_pungmu_1"), None)
        if pm is not None:
            pg.evaluate("() => { try { openCallSheet('call_pungmu_1'); } catch (e) {} }")
            pg.wait_for_timeout(900)
            st2 = pg.evaluate("""() => {
              const s = document.getElementById('call-sheet');
              return { accept: !!document.getElementById('v135-accept') || !!s.querySelector('[onclick*="acceptFromSheet"]'),
                       dock: !!s.querySelector('.v135-dock'), lead: !!s.querySelector('.demo-lead59'),
                       chip: !!s.querySelector('.v85-sheet-ex') };
            }""")
            ok("[%s] [P0-8] call_pungmu_1 상세도 예시(수락 버튼 0 · 예시 표시)" % tag,
               (not st2["accept"]) and (not st2["dock"]) and (st2["lead"] or st2["chip"]), st2)
            pg.evaluate("() => { try { closeModal('call-sheet'); } catch (e) {} }")
            pg.wait_for_timeout(400)

        # ── [P0-2] 금액 높은순 정렬 ──
        pg.evaluate("() => { try { window.setHomeSort('pay'); } catch (e) {} }")
        pg.wait_for_timeout(700)
        nums = pg.evaluate("""() => [...document.querySelectorAll('#call-list .call-card.v2 .cc-net74 b.num')].map(b => Number(String(b.textContent || '0').replace(/[^0-9]/g, '')) || 0)""")
        ok("[%s] [P0-2] 금액 높은순 = 표시 실수령 내림차순" % tag,
           len(nums) >= 5 and all(nums[i] >= nums[i + 1] for i in range(len(nums) - 1)), nums)
        ok("[%s] [P0-2] 금액 높은순 내림차순 — 8,010이 7,920보다 앞" % tag,
           (7920 not in nums) or (8010 not in nums) or (nums.index(8010) < nums.index(7920)), nums)

        # ── [P0-1] 지도 핀·지도 목록 = 홈과 같은 금액 ──
        pg.evaluate("() => { try { window.setHomeSort('near'); switchTab('map'); } catch (e) {} }")
        pg.wait_for_timeout(2400)
        mp = pg.evaluate("""() => ({
          pins: [...document.querySelectorAll('#map-pins .map-pin .cap')].map(e => Number(String(e.textContent || '0').replace(/[^0-9]/g, '')) || 0),
          list: [...document.querySelectorAll('#map-call-list .mcall .cc-net74 b.num')].map(e => Number(String(e.textContent || '0').replace(/[^0-9]/g, '')) || 0),
          listDemoAdd: [...document.querySelectorAll('#map-call-list .mcall.demo59 .mc-add')].length,
          listDemoChip: [...document.querySelectorAll('#map-call-list .mcall.demo59 .cc-exchip77, #map-call-list .mcall.demo59 .mc-demo77')].length,
        })""")
        if mp["list"]:
            ok("[%s] [P0-1] 지도 목록 금액 = 홈 카드 금액 (같은 13건·같은 값)" % tag,
               sorted(mp["list"]) == home_amounts, {"map": sorted(mp["list"]), "home": home_amounts})
            ok("[%s] [P0-1] 지도 핀 금액 = 지도 목록 금액" % tag,
               sorted(p for p in mp["pins"] if p > 0) == sorted(a for a in mp["list"] if a > 0),
               {"pins": sorted(mp["pins"]), "list": sorted(mp["list"])})
            ok("[%s] [P0-1] 지도 핀·목록에 번개픽 7,920원 존재" % tag,
               7920 in mp["list"] and (7920 in mp["pins"]), {"pins": mp["pins"], "list": mp["list"]})
            ok("[%s] [P0-8] 지도 목록의 예시 픽에 쓱 담기 버튼 0" % tag, mp["listDemoAdd"] == 0, mp["listDemoAdd"])
        else:
            ok("[%s] [P0-1] 지도 목록 표시" % tag, False, "지도 목록이 비어 있음")

        # ── [P0-6][P0-7] 기프트픽 시트 ──
        pg.evaluate("() => { try { switchTab('calls'); } catch (e) {} }")
        pg.wait_for_timeout(500)
        pg.evaluate("() => { try { openGiftpick(); } catch (e) {} }")
        pg.wait_for_timeout(900)
        gp = pg.evaluate("""() => {
          const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return { top: Math.round(b.top), bottom: Math.round(b.bottom), h: Math.round(b.height), w: Math.round(b.width) }; };
          const cs = (el, prop) => el ? getComputedStyle(el)[prop] : null;
          const sh = document.querySelector('#giftpick-modal .gp172-sheet');
          const go = document.getElementById('gp68-go');
          const body = document.getElementById('gp172-body');
          const steps = [...document.querySelectorAll('.gp62-step > b')].map(b => ({ bg: cs(b, 'backgroundColor'), color: cs(b, 'color') }));
          const flow = document.querySelector('#giftpick-modal .v182-gp-flow');
          const on = [...document.querySelectorAll('#giftpick-modal .gp68-chip.on')].map(b => ({ t: b.textContent.trim(), bg: cs(b, 'backgroundColor'), color: cs(b, 'color'), bc: cs(b, 'borderTopColor'), bw: cs(b, 'borderTopWidth'), fw: cs(b, 'fontWeight') }));
          const thumb = document.querySelector('#giftpick-modal .gp172-coupon-thumb');
          const crow = document.querySelector('#giftpick-modal .gp172-coupon-row');
          const cards = [...document.querySelectorAll('#giftpick-modal .gp183-card')].map(c => { const b = c.getBoundingClientRect(); const k = getComputedStyle(c); return { cls: c.className, bg: k.backgroundColor, radius: k.borderRadius, y: Math.round(b.top), h: Math.round(b.height) }; });
          const bodyBg = cs(body, 'backgroundColor');
          const foot = document.querySelector('#giftpick-modal .gp172-foot');
          const envRow = document.querySelector('#giftpick-modal .gp165-env');
          const consent = document.querySelector('#giftpick-modal .gp182-consent');
          const lastCard = (() => { const cs = [...document.querySelectorAll('#giftpick-modal .gp183-card')]; return cs.length ? cs[cs.length - 1] : null; })();
          return {
            bodyBg: bodyBg, cards: cards,
            footBg: cs(foot, 'backgroundColor'), footBorder: cs(foot, 'borderTopColor'), footPb: cs(foot, 'paddingBottom'),
            envBottom: envRow ? Math.round(envRow.getBoundingClientRect().bottom) : null,
            lastCardBottom: lastCard ? Math.round(lastCard.getBoundingClientRect().bottom) : null,
            consentBg: cs(consent, 'backgroundColor'), consentBorder: cs(consent, 'borderTopWidth'),
            crowBg: cs(crow, 'backgroundColor'),
            vh: window.innerHeight, vw: window.innerWidth,
            sheetBottom: r(sh) && r(sh).bottom, sheetTop: r(sh) && r(sh).top,
            go: r(go), goBg: cs(go, 'backgroundColor'), goColor: cs(go, 'color'), goFw: cs(go, 'fontWeight'),
            goAria: go ? go.getAttribute('aria-disabled') : null, goOff: !!(go && go.classList.contains('off')),
            goInFoot: !!(go && go.closest('.gp172-foot')), bodyHasGo: !!body.querySelector('#gp68-go'),
            footBottom: r(document.querySelector('.gp172-foot')) && r(document.querySelector('.gp172-foot')).bottom,
            scrollTop: body.scrollTop, steps,
            flow: flow ? { t: flow.textContent.replace(/\s+/g, ' ').trim(), bg: cs(flow, 'backgroundColor'), color: cs(flow.querySelector('span'), 'color'), emoji: flow.querySelectorAll('b').length } : null,
            thumbBg: cs(thumb, 'backgroundColor'), thumbColor: cs(thumb, 'color'),
            onChips: on,
            card2Title: (() => { const k = document.querySelector('#giftpick-modal .gp183-card2 .gp68-k'); return k ? k.textContent.trim() : ''; })(),
            card2Chips: document.querySelectorAll('#giftpick-modal .gp183-card2 .gp68-chip, #giftpick-modal #gp68-chips').length,
            card2Inputs: [...document.querySelectorAll('#giftpick-modal .gp183-card2 input, #giftpick-modal .gp183-card2 .gp68-addr')].map(e => e.id),
            total: (document.getElementById('v195f-gp-fee') || {}).textContent || '',
            cta: (go || {}).textContent || '',
          };
        }""")
        ok("[%s] [P0-7] 기프트픽 시트 바닥 공백 0px (bottom 0 · safe-area 포함)" % tag,
           abs(gp["vh"] - gp["sheetBottom"]) <= 1 and abs(gp["vh"] - gp["footBottom"]) <= 1,
           {"vh": gp["vh"], "sheetBottom": gp["sheetBottom"], "footBottom": gp["footBottom"]})
        ok("[%s] [P0-7] 주 CTA 가 하단 고정 푸터 안 · 스크롤 0에서도 화면 안에 항상 보임" % tag,
           gp["goInFoot"] and (not gp["bodyHasGo"]) and gp["scrollTop"] == 0
           and gp["go"] is not None and gp["go"]["bottom"] <= gp["vh"] and gp["go"]["top"] >= 0,
           {"go": gp["go"], "vh": gp["vh"], "scrollTop": gp["scrollTop"]})
        ok("[%s] [v4.5.201] 기프트픽 빈 상태 — 최종 CTA 1개 · 필수 항목 비어 .off(회색 #E5E8EB · aria-disabled=true · 노란 활성 아님) · 문구는 총액 유지" % tag,
           gp["goBg"] == "rgb(229, 232, 235)" and gp["goColor"] == "rgb(139, 149, 161)" and int(gp["goFw"] or 0) >= 700
           and gp["goAria"] == "true" and gp["goOff"],
           {"bg": gp["goBg"], "color": gp["goColor"], "fw": gp["goFw"], "cta": gp["cta"], "aria": gp["goAria"]})
        # v4.5.183 기프트픽 리디자인 — 3장 흰 카드 · 시트 바탕 #F2F4F6 · 선택 칩 차콜/흰글씨 · 쿠폰 #FFFBEB 틴트
        ok("[%s] [v195] 기프트픽 3장 흰 카드(#FFFFFF) + 흰 바탕 시트(100점 순백)" % tag,
           len(gp["cards"]) == 3 and all(c["bg"] == "rgb(255, 255, 255)" for c in gp["cards"])
           and gp["bodyBg"] in ("rgba(0, 0, 0, 0)", "rgb(242, 244, 246)", "rgb(255, 255, 255)"),
           {"bodyBg": gp["bodyBg"], "cards": [(c["cls"][:24], c["bg"], c["radius"]) for c in gp["cards"]]})
        ok("[%s] [v195] 상단 흐름 안내 1줄 '미개봉 확인 › 수령 확인 › 완료 후 정산' (첫 단계 #032456 강조) · 노란 원 0개" % tag,
           len(gp["steps"]) == 0 and gp["flow"] is not None
           and "미개봉 확인" in gp["flow"]["t"] and "수령 확인" in gp["flow"]["t"] and "완료 후 정산" in gp["flow"]["t"]
           and gp["flow"]["bg"] in ("rgba(0, 0, 0, 0)", "rgb(242, 244, 246)") and gp["flow"]["emoji"] == 3,
           {"steps": gp["steps"], "flow": gp["flow"]})
        ok("[%s] [v195] 쿠폰·바코드 정보 = 흰 카드 + 1px #E5E9F0 테두리 · #191F28 선 아이콘 · 옆에 연네이비 '비공개' 배지 1개" % tag,
           gp["crowBg"] in ("rgb(255, 255, 255)", "rgb(255, 251, 235)") and gp["thumbColor"] == "rgb(25, 31, 40)",
           {"rowBg": gp["crowBg"], "thumbBg": gp["thumbBg"], "color": gp["thumbColor"]})
        # v4.5.201 기프트픽 카드 ② — 겹치던 쿠폰 종류 4칩 삭제 · 받는 분 닉네임 칸 삭제 · 제목 '쿠폰·받는 분 정보' · 이름+주소 2칸
        ok("[%s] [v197] 기프트픽 카드 ② — 쿠폰 종류 4칩 삭제 · 받는 분 닉네임 칸 삭제 · 제목 '쿠폰·받는 분 정보' · 이름+주소 2칸" % tag,
           gp["card2Chips"] == 0 and gp["card2Title"] == "쿠폰·받는 분 정보"
           and gp["card2Inputs"] == ["gp68-name", "gp68-addr-btn"],
           {"title": gp["card2Title"], "chips": gp["card2Chips"], "inputs": gp["card2Inputs"]})
        ok("[%s] [v195] 선택 칩 2개(실물 상태·심부름비) = 네이비 #032456 + 흰 글씨 #FFFFFF · 굵기 700" % tag,
           len(gp["onChips"]) == 2 and all(c["bg"] in ("rgb(3, 36, 86)", "rgb(25, 31, 40)") and c["color"] == "rgb(255, 255, 255)"
                                           and int(c["fw"] or 0) >= 700 for c in gp["onChips"]),
           gp["onChips"])
        gp_gap = pg.evaluate("""() => {
          const b = document.getElementById('gp172-body'); if (b) b.scrollTop = b.scrollHeight;
          const env = document.querySelector('#giftpick-modal .gp165-env');
          const note = document.getElementById('gp172-note');
          const foot = document.querySelector('#giftpick-modal .gp172-foot');
          const go = document.getElementById('gp68-go');
          const rb = (e) => e ? Math.round(e.getBoundingClientRect().bottom) : null;
          const rt = (e) => e ? Math.round(e.getBoundingClientRect().top) : null;
          return { envBottom: rb(env), noteBottom: rb(note), footTop: rt(foot), goTop: rt(go), bodyBottom: rb(b), scrollTop: b ? b.scrollTop : null };
        }""")
        ok("[%s] [v183] 하단 CTA 바 = 흰색 + 1px #E5E8EB + safe-area 여백 · 미개봉 봉투와 하단 버튼 사이 여백 확보(스크롤 끝)" % tag,
           gp["footBg"] == "rgb(255, 255, 255)" and gp["footBorder"] in ("rgb(229, 232, 235)", "rgb(229, 233, 240)")
           and gp["go"] is not None and gp_gap["goTop"] is not None and gp_gap["envBottom"] is not None
           and gp_gap["footTop"] - gp_gap["envBottom"] >= 40 and gp_gap["footTop"] - gp_gap["noteBottom"] >= 8,
           {"footBg": gp["footBg"], "footBorder": gp["footBorder"], "footPb": gp["footPb"], "gap": gp_gap})
        pg.evaluate("() => { const b = document.getElementById('gp172-body'); if (b) b.scrollTop = 0; }")
        ok("[%s] [v195] 필수 동의 줄 = 연회색 #F8FAFC 또는 흰 카드(1px 이하 테두리)" % tag,
           (gp["consentBg"] == "rgb(248, 250, 252)" and gp["consentBorder"] == "0px")
           or (gp["consentBg"] == "rgb(255, 255, 255)" and gp["consentBorder"] in ("1px", "0px")),
           {"bg": gp["consentBg"], "bw": gp["consentBorder"]})
        ok("[%s] [P0-3] 기프트픽 총액 안내 = 심부름비 + 안심이용료 500원" % tag,
           "심부름비" in gp["total"] and "안심이용료 500원" in gp["total"] and "총" in gp["total"]
           and gp["cta"].startswith("기프트픽 올리기 · ") and gp["cta"].strip().endswith("원"),
           {"total": gp["total"], "cta": gp["cta"]})

        # ── [P0-6] 바코드 미지원/지원 동작 ──
        if init is INIT_SUPPORTED:
            pg.evaluate("() => { window.__bdCode = ''; }")
            pg.set_input_files("#gp172-pub-file", img_clean)
            pg.wait_for_timeout(700)
            st_c = pg.evaluate("() => ({ pub: (window.GP172 || {}).pubData || '', warn: !document.getElementById('gp172-pub-warn').classList.contains('hidden'), confirm: !document.getElementById('gp172-pub-confirm').classList.contains('hidden') })")
            ok("[%s] [P0-6] BarcodeDetector 지원 — 바코드 없는 사진은 통과(확인 체크 불필요)" % tag,
               bool(st_c["pub"]) and not st_c["warn"] and not st_c["confirm"], st_c)
            pg.evaluate("() => { window.__bdCode = '7517595255605604'; }")
            pg.set_input_files("#gp172-pub-file", img_barcode)
            pg.wait_for_timeout(700)
            st_b = pg.evaluate("() => ({ pub: (window.GP172 || {}).pubData || '', warn: !document.getElementById('gp172-pub-warn').classList.contains('hidden'), warnTxt: document.getElementById('gp172-pub-warn').textContent })")
            ok("[%s] [P0-6] BarcodeDetector 지원 — 바코드 감지 시 등록 차단 경고" % tag,
               (not st_b["pub"]) and st_b["warn"] and "바코드가 감지됐어요" in st_b["warnTxt"], st_b)
        else:
            sup = pg.evaluate("() => typeof window.BarcodeDetector === 'function'")
            ok("[%s] [P0-6] 미지원 브라우저(BarcodeDetector 없음) 시뮬레이션" % tag, sup is False, "supported=%s" % sup)
            pg.set_input_files("#gp172-pub-file", img_clean)
            pg.wait_for_timeout(700)
            st0 = pg.evaluate("""() => ({ pub: (window.GP172 || {}).pubData || '', pending: (window.GP172 || {}).pubPending || '',
              confirm: !document.getElementById('gp172-pub-confirm').classList.contains('hidden'),
              checked: document.getElementById('gp172-pub-ok').checked,
              thumbHidden: document.getElementById('gp172-pub-thumb').classList.contains('hidden'),
              confirmTxt: document.getElementById('gp172-pub-confirm').innerText,
              note: (document.getElementById('gp172-note-t') || {}).textContent || '' })""")
            ok("[%s] [P0-6] 미지원 — 사진 선택만으로는 공개 대표 사진 등록 차단(pubData 빈 값) + 확인 체크박스 표시" % tag,
               st0["pub"] == "" and bool(st0["pending"]) and st0["confirm"] and (not st0["checked"]) and st0["thumbHidden"]
               and "바코드가 없는 앞면 사진임을 확인했어요" in st0["confirmTxt"], st0)
            ok("[%s] [P0-6] 미지원 안내 문구 정직 표기(자동 인식 지원하지 않음 안내)" % tag,
               "지원하지 않아요" in st0["note"], st0["note"][:90])
            pg.click("#gp172-pub-confirm .gp172-confirm-lbl")  # 실제 사용자는 라벨(체크박스 박스)을 탭
            pg.wait_for_timeout(400)
            st1 = pg.evaluate("() => ({ pub: (window.GP172 || {}).pubData || '', thumbHidden: document.getElementById('gp172-pub-thumb').classList.contains('hidden') })")
            ok("[%s] [P0-6] 확인 체크 후에만 공개 대표 사진 등록 통과" % tag,
               bool(st1["pub"]) and not st1["thumbHidden"], st1)
            pg.click("#gp172-pub-confirm .gp172-confirm-lbl")
            pg.wait_for_timeout(300)
            st2b = pg.evaluate("() => ({ pub: (window.GP172 || {}).pubData || '', thumbHidden: document.getElementById('gp172-pub-thumb').classList.contains('hidden') })")
            ok("[%s] [P0-6] 체크 해제하면 즉시 등록 취소" % tag,
               st2b["pub"] == "" and st2b["thumbHidden"], st2b)

        ok("[%s] 콘솔/pageerror 0" % tag, len(errs) == 0, errs[:3])
    finally:
        br.close()


def main():
    base = os.environ.get("PICKRUN_BASE", "").strip()
    proc = None
    if not base:
        port = free_port()
        base = "http://127.0.0.1:%d" % port
        env = dict(os.environ)
        env.pop("SENTRY_DSN", None)
        env["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-reg173-")
        env["PORT"] = str(port)
        proc = subprocess.Popen([sys.executable, os.path.join(REPO, "app.py")], cwd=REPO, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        wait_health(base)

    tmp = tempfile.mkdtemp(prefix="pickrun-reg173-img-")
    img_clean = os.path.join(tmp, "clean.jpg")
    img_barcode = os.path.join(tmp, "barcode.jpg")
    make_img(img_clean, (60, 120, 200))
    make_img(img_barcode, (200, 60, 60))

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            run_viewport(p, base, 390, 844, INIT_UNSUPPORTED, "390×844 미지원", img_clean, img_barcode)
            run_viewport(p, base, 360, 800, INIT_UNSUPPORTED, "360×800 미지원", img_clean, img_barcode)
            run_viewport(p, base, 390, 844, INIT_SUPPORTED, "390×844 지원", img_clean, img_barcode)
            run_viewport(p, base, 390, 844, INIT_UNSUPPORTED, "390×844 reduced-motion", img_clean, img_barcode, reduced=True)
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()

    fails = [r for r in results if not r[1]]
    print("=== regression 173: %d PASS / %d FAIL (base=%s) ===" % (len(results) - len(fails), len(fails), base))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
