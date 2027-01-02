#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 실브라우저 UI 가드 — 2차 QA에서 발견된 P0/P1 회귀 방지.

1) 설정 시트를 5번 열고 닫아도 '친구 초대' 카드는 정확히 1개 · .sheet-body 자식/높이 안정
2) 홈을 끝까지 스크롤한 뒤 '이용·요금·안전 안내' 진입 → 메인 스크롤 0 · H1/뒤로가기 헤더 아래 노출
3) 데스크톱 1920px에서 기프트픽 시트·이용안내가 440px 프레임 안에 중앙 정렬
4) 1~3단계 하단 여백(고정 CTA 바 +24px)으로 요약 카드가 가리지 않음
5) 주소 선택 즉시 요금 재계산 · 경로 바꾸기 양방향 정상
6) 기프트픽 직접 금액: 소수점/0/범위 밖 거절 · 합계·버튼 실시간 동기
7) 번개픽 ↔ 출퇴근·예약 500원 할인 상호 배타
8) 최소 심부름비 미달(0원) CTA 비활성 · 제출 차단
9) 안심이용료 안내 [확인했어요] → 체크박스 자동 체크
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

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = os.environ.get("PICKRUN_BASE", "").rstrip("/")
PROC = None
RESULTS = []


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name, (" — " + str(detail)[:360]) if (detail is not None and not cond) else ""))


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr198-uiguard-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    b = "http://127.0.0.1:%d" % port
    for _ in range(120):
        try:
            urllib.request.urlopen(b + "/healthz", timeout=2).read()
            return b
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


def main():
    global BASE
    if not BASE:
        BASE = start_server()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1,
                                is_mobile=True, has_touch=True, locale="ko-KR")
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)[:160]) if "Failed to fetch" not in str(e) else None)
            pg.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded")
            pg.wait_for_timeout(1200)
            pg.evaluate("""()=>{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');}""")
            pg.reload(wait_until="networkidle")
            pg.wait_for_timeout(900)

            # 1) 설정 시트 친구초대 1개 · 5회 개폐 안정
            pg.evaluate("openMySettings()")
            pg.wait_for_timeout(420)
            rows = []
            for _ in range(5):
                rows.append(pg.evaluate("""()=>{let m=document.getElementById('my-settings-modal');let b=m.querySelector('.sheet-body');return {inv:m.querySelectorAll('.v195f-set-inv').length,kids:b?b.children.length:0,sh:b?b.scrollHeight:0};}"""))
                pg.evaluate("closeModal('my-settings-modal')"); pg.wait_for_timeout(100)
                pg.evaluate("openMySettings()"); pg.wait_for_timeout(280)
            ok("설정 시트 — 5회 개폐에도 친구 초대 카드 정확히 1개 · sheet-body 자식/높이 안정",
               all(r["inv"] == 1 for r in rows) and len(set((r["kids"], r["sh"]) for r in rows)) == 1, rows)
            pg.evaluate("closeModal('my-settings-modal')"); pg.wait_for_timeout(100)

            # 2) 스크롤한 홈 → 이용안내 진입 시 맨 위
            pg.evaluate("switchTab('calls')"); pg.wait_for_timeout(250)
            pg.evaluate("()=>{let m=document.getElementById('app-main');m.scrollTop=555;}")
            pg.wait_for_timeout(100)
            pg.evaluate("()=>{let a=[...document.querySelectorAll('#tab-calls a, #tab-calls button')].find(x=>/이용·요금·안전 안내/.test(x.textContent));if(a)a.click();}")
            pg.wait_for_timeout(450)
            sub = pg.evaluate("""()=>{let m=document.getElementById('app-main');let s=document.getElementById('sub-guide');let h=s?s.querySelector('h1'):null;let hd=document.querySelector('.app-header');return {scrollTop:m.scrollTop,hidden:s?s.classList.contains('hidden'):true,h1Top:h?h.getBoundingClientRect().top:0,headerBottom:hd?hd.getBoundingClientRect().bottom:0,pad:getComputedStyle(s).scrollPaddingTop};}""")
            ok("스크롤한 홈에서 서브화면 진입 — scrollTop 0 · H1이 고정 헤더 아래",
               sub["scrollTop"] == 0 and not sub["hidden"] and sub["h1Top"] >= sub["headerBottom"] - 1, sub)
            pg.evaluate("backToMy()"); pg.wait_for_timeout(250)

            # 3) 데스크톱 1920 프레임
            ctx2 = b.new_context(viewport={"width": 1920, "height": 945}, locale="ko-KR")
            pg2 = ctx2.new_page()
            pg2.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded"); pg2.wait_for_timeout(1000)
            pg2.evaluate("""()=>{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');}""")
            pg2.reload(wait_until="networkidle"); pg2.wait_for_timeout(700)
            pg2.evaluate("openGiftpick()"); pg2.wait_for_timeout(250)
            gp = pg2.evaluate("""()=>{let r=document.querySelector('#giftpick-modal .modal-sheet').getBoundingClientRect();return {w:Math.round(r.width),left:Math.round(r.left),right:Math.round(r.right),vw:innerWidth};}""")
            pg2.evaluate("closeModal('giftpick-modal')"); pg2.wait_for_timeout(150)
            pg2.evaluate("openSub('guide')"); pg2.wait_for_timeout(300)
            gd = pg2.evaluate("""()=>{let r=document.getElementById('sub-guide').getBoundingClientRect();return {w:Math.round(r.width),left:Math.round(r.left),right:Math.round(r.right),vw:innerWidth};}""")
            ok("데스크톱 1920px — 기프트픽 시트 440px 중앙", gp["w"] == 440 and abs(gp["left"] + gp["right"] - gp["vw"]) <= 2, gp)
            ok("데스크톱 1920px — 이용안내 440px 중앙", gd["w"] == 440 and abs(gd["left"] + gd["right"] - gd["vw"]) <= 2, gd)
            ctx2.close()

            # 4) 1~3단계 하단 여백 + 주소 선택 즉시 요금 + 바꾸기
            pg.evaluate("switchTab('request')"); pg.wait_for_timeout(500)
            pads = pg.evaluate("""()=>['w79-step1','w79-step2','w79-step3'].map(id=>parseFloat(getComputedStyle(document.getElementById(id)).paddingBottom))""")
            ok("1~3단계 스크롤 컨테이너 하단 여백 ≥ 100px (고정 CTA 가림 방지)", all(x >= 100 for x in pads), pads)
            pg.evaluate("""()=>{let f=document.getElementById('req-from');f.value='김포 사우역 2번 출구';f.dispatchEvent(new Event('input',{bubbles:true}));let t=document.getElementById('req-to');t.value='김포 풍무역 1번 출구';t.dispatchEvent(new Event('input',{bubbles:true}));}""")
            pg.wait_for_timeout(550)
            sync = pg.evaluate("""()=>{let f=document.getElementById('req-from'),t=document.getElementById('req-to');let a=[f.value,t.value];return {fs:document.getElementById('fs-pay').textContent,cta:document.getElementById('req-bar-go-t').textContent,rm:document.getElementById('v85-rm-main').textContent,price:document.getElementById('req-price').value};}""")
            total_txt = sync["cta"].replace("총 ", "").replace(" · 다음", "")
            ok("주소 선택 직후 1단계 — 요금 요약·경로 한 줄·CTA 총액 같은 프레임 일치",
               sync["fs"] == total_txt and ("총 " + total_txt) in sync["rm"] and sync["price"] != "", sync)
            sw = pg.evaluate("""()=>{let f=document.getElementById('req-from'),t=document.getElementById('req-to');swapRoute();return {from:f.value,to:t.value,cta:document.getElementById('req-bar-go-t').textContent,fs:document.getElementById('fs-pay').textContent};}""")
            ok("경로 바꾸기 — 출발·도착 정상 맞바꿈 + 총액 유지",
               sw["from"] == "김포 풍무역 1번 출구" and sw["to"] == "김포 사우역 2번 출구" and sw["fs"] == total_txt, sw)
            pg.evaluate("swapRoute()"); pg.wait_for_timeout(200)

            # 5) 기프트픽 직접 금액
            pg.evaluate("switchTab('calls')"); pg.wait_for_timeout(180)
            pg.evaluate("openGiftpick()"); pg.wait_for_timeout(220)
            gres = []
            for val in ("3900.5", "0", "1000", "999999", "3900"):
                pg.evaluate("(v)=>{let i=document.getElementById('v197-gp-fee');i.value=v;window.v197GpDirect(i);}", val)
                pg.wait_for_timeout(60)
                gres.append((val, pg.evaluate("""()=>{let g=document.getElementById('gp68-go'),f=document.getElementById('v195f-gp-fee'),i=document.getElementById('v197-gp-fee');return {dis:g.disabled,go:g.textContent,tot:f.textContent,iv:i.value};}""")))
            gdict = dict(gres)
            # v4.5.204 P1-4 — 999,999 는 오류 차단 대신 100,000원으로 자동 보정(clamp) · 총 100,500원
            ok("기프트픽 직접 금액 — 3900.5/0/1,000 거절 · 999,999→100,000 자동 보정(총 100,500원) · 3,900 허용(4,400원 동기)",
               gdict["3900.5"]["dis"] and gdict["0"]["dis"] and gdict["1000"]["dis"]
               and gdict["999999"]["dis"] is False and gdict["999999"]["iv"] == "100,000"
               and "100,500원" in gdict["999999"]["go"] and "100,500원" in gdict["999999"]["tot"]
               and gdict["3900"]["dis"] is False and "4,400원" in gdict["3900"]["go"] and "4,400원" in gdict["3900"]["tot"], gres)
            pg.evaluate("closeModal('giftpick-modal')"); pg.wait_for_timeout(120)

            # 6) 번개픽 ↔ 예약 할인 상호 배타
            pg.evaluate("switchTab('request')"); pg.wait_for_timeout(300)
            ex = pg.evaluate("""()=>{window.v589SetReserve('any','내일 아무 때나');let r1=window.__prReserve89||'';pickSpeed('flash');let r2=window.__prReserve89||'';let f1=!!flashPick;pickReserve89('any');let r3=window.__prReserve89||'';let f2=!!flashPick;return {r1,r2,f1,r3,f2};}""")
            ok("번개픽 ↔ 출퇴근·예약 500원 할인 상호 배타",
               ex["r1"] == "any" and ex["r2"] == "" and ex["f1"] and ex["r3"] == "any" and not ex["f2"], ex)

            # 7) 0원 가드
            pg.evaluate("""()=>{let f=document.getElementById('req-from');f.value='김포 구래역 1번 출구';f.dispatchEvent(new Event('input',{bubbles:true}));let t=document.getElementById('req-to');t.value='인천 검단구 원당역 1번 출구';t.dispatchEvent(new Event('input',{bubbles:true}));let i=document.getElementById('req-item');i.value='식빵';i.dispatchEvent(new Event('input',{bubbles:true}));}""")
            pg.wait_for_timeout(500)
            pg.evaluate("w79GoStep(3)"); pg.wait_for_timeout(350)
            fee0 = pg.evaluate("""()=>{let p=document.getElementById('req-price');p.value='0';p.dispatchEvent(new Event('input',{bubbles:true}));if(typeof setCustomPrice==='function')setCustomPrice(p);paintWizard79();let g=document.getElementById('req-bar-go');let before=document.getElementById('confirm-modal').classList.contains('hidden');submitRequest();let after=document.getElementById('confirm-modal').classList.contains('hidden');return {cta:document.getElementById('req-bar-go-t').textContent,aria:g.getAttribute('aria-disabled'),blocked:before&&after,min:currentMinFee()};}""")
            ok("최소 심부름비 미달(0원) — CTA 비활성 · 제출 차단", fee0["aria"] == "true" and "최소 " in fee0["cta"] and fee0["blocked"], fee0)

            # 8) 안심이용료 [확인했어요] 자동 체크
            pg.evaluate("()=>{closeModal('confirm-modal');closeModal('v595-fee-detail');let c=document.querySelector('.v595-fee-ok');if(c)c.checked=false;window.v595OpenFeeDetail();}")
            pg.wait_for_timeout(200)
            fck = pg.evaluate("""()=>{let b=document.querySelector('#v595-fee-detail .v595-btn');if(b)b.click();let c=document.querySelector('.v595-fee-ok');return c?c.checked:false;}""")
            ok("안심이용료 안내 [확인했어요] → 체크박스 자동 체크", bool(fck), fck)

            # 9) 가로 넘침 360/390/430
            ovs = []
            for w in (360, 390, 430):
                pg.set_viewport_size({"width": w, "height": 844}); pg.wait_for_timeout(200)
                ovs.append(pg.evaluate("()=>({w:innerWidth,sw:document.documentElement.scrollWidth})"))
            ok("360/390/430px 가로 넘침 0", all(x["sw"] <= x["w"] + 1 for x in ovs), ovs)
            ok("pageerror 0", len(errs) == 0, errs[:4])
            ctx.close(); b.close()
    finally:
        if PROC is not None:
            PROC.terminate()
            try: PROC.wait(timeout=6)
            except Exception: PROC.kill()

    bad = [r for r in RESULTS if not r[1]]
    print("v4.5.204 UI 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
