#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 실브라우저 검증 — P0 옛 금액 잔존(SSOT) + P1 1~6 + 픽존 지도 긴급 3건.

① 구래역→역삼역(33,500) 확정 후 도착지 장기동(1.4km) 변경 → 요약·경로·CTA·2·3단계 모두 4,500 일치(33,500 잔존 0)
② 장기동→강남역(먼 곳) 반대 방향 즉시 갱신
③ 강남역→구래역→(swap)구래역→풍무동(9.4km) 요약==경로==CTA 13,000
④ 1→2→3→2→1 왕복 후 요약 == CTA == 3단계 총액
⑤ 번개픽 토글 시 요약·경로·CTA 동시 +1,000원
⑥ 최소금 미달(0·100·1000·최소-1) CTA .off + aria-disabled=true + '최소 N원부터' + 클릭해도 로그인/확인 모달 0
⑦ 주소 검색 '강남역' 로딩 중 '진주시 강남동' 미노출 + AbortController·reqId 이전 응답 폐기
⑧ 이용 가이드 1920px 440px 중앙 프레임
⑨ 기프트픽 기본 3,400/3,900 · 추천 칩 3,400/4,900/6,900 · placeholder · 999999→100,000/100,500 clamp · 소수/0/음수 거부
⑩ 예약 선택 시 번개픽 disabled + 안내문
⑪ '현금 봉투' 입력 즉시 경고(+ 오탐 0)
⑫ 픽존 지도 반경 표시 한 번에 1개(중복 0)
⑬ 빈 상태 하단 시트 컴팩트(지도 55%+) · +/−·내 위치 완전 노출
⑭ '가는 길 픽' 탭 모바일 터치로 즉시 전환 + 경로 안내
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

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = os.environ.get("PICKRUN_BASE", "").rstrip("/")
PROC = None
RESULTS = []


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name, (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr199-ssot-")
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


INIT_FLAGS = ("()=>{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');}")

HELPERS = r"""
window.__t199 = {
  setRoute: function(fv, tv){
    var f=document.getElementById('req-from'), t=document.getElementById('req-to');
    if (fv !== null && f) { f.value = fv; f.dispatchEvent(new Event('input', {bubbles:true})); }
    if (tv !== null && t) { t.value = tv; t.dispatchEvent(new Event('input', {bubbles:true})); }
  },
  txt: function(id){ var e=document.getElementById(id); return e ? String(e.textContent||'').trim() : ''; },
  snap: function(){
    var go=document.getElementById('req-bar-go');
    var flashRow=document.getElementById('v199-fee-flash-row');
    var wrapIds=['w79-step1','w79-step2','w79-step3'];
    var body='';
    for (var i=0;i<wrapIds.length;i++){ var el=document.getElementById(wrapIds[i]); if(el) body += ' ' + String(el.innerText||''); }
    var rb=document.getElementById('req-bar'); if(rb) body += ' ' + String(rb.innerText||'');
    var px=document.getElementById('req-price');
    return {
      step: Number(window.__w79Step)||1,
      from: (document.getElementById('req-from')||{}).value||'',
      to: (document.getElementById('req-to')||{}).value||'',
      price: px ? String(px.value||'') : '',
      sel: Number(selectedPrice)||0,
      feeAmt: this.txt('v193-fee-amt'), feeSafe: this.txt('v193-fee-safe'), feeTotal: this.txt('v193-fee-total'),
      goT: this.txt('req-bar-go-t'), goCls: go ? go.className : '', goAria: go ? go.getAttribute('aria-disabled') : null,
      rm: this.txt('v85-rm-main'), rmHidden: document.getElementById('v85-rt-map') ? document.getElementById('v85-rt-map').classList.contains('hidden') : null,
      fs: this.txt('fs-pay'), v85pay: this.txt('v85-total-pay'), v85net: this.txt('v85-total-net'),
      flashRowShown: flashRow ? (!flashRow.hidden && flashRow.style.display !== 'none') : false,
      body: body
    };
  }
};
"""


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
            pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)[:200]) if "Failed to fetch" not in str(e) else None)
            pg.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded")
            pg.wait_for_timeout(1100)
            pg.evaluate(INIT_FLAGS)
            pg.reload(wait_until="networkidle")
            pg.wait_for_timeout(900)
            pg.evaluate(HELPERS)
            pg.evaluate("""()=>{var g=[['구래역',37.6451,126.6287],['장기동',37.6437,126.6125],['역삼역',37.5006,127.0364],['강남역',37.4979,127.0276],['풍무동',37.6120,126.7275]];
              g.forEach(function(x){ try{ if(typeof window.rememberGeo==='function') window.rememberGeo(x[0],x[1],x[2]); }catch(e){} });}""")
            pg.evaluate("switchTab('request')")
            pg.wait_for_timeout(700)
            pg.evaluate(HELPERS)

            # ── ① 구래역→역삼역(33,500) → 도착지 장기동(1.4km) ──
            a0 = pg.evaluate("()=>{ __t199.setRoute('구래역','역삼역'); return __t199.snap(); }")
            pg.wait_for_timeout(380)
            a0b = pg.evaluate("()=>__t199.snap()")
            ok("①-a 구래역→역삼역 — 요약 33,500원(심부름비 33,000) · 350ms 뒤에도 유지",
               "33,500원" in a0["feeTotal"] and a0["price"] == "33,000" and "33,500원" in a0b["feeTotal"] and a0b["price"] == "33,000", a0)
            a1 = pg.evaluate("()=>{ __t199.setRoute(null,'장기동'); return __t199.snap(); }")
            pg.wait_for_timeout(380)
            a1b = pg.evaluate("()=>__t199.snap()")
            ok("①-b 구래역→장기동 변경 직후(동기) — 요약·경로·CTA 모두 1.4km·4,500원 · 33,500 잔존 0",
               a1["feeTotal"] == "4,500원" and a1["feeAmt"] == "4,000원" and a1["price"] == "4,000"
               and "1.4km" in a1["rm"] and "총 4,500원" in a1["rm"]
               and a1["goT"] == "총 4,500원 · 다음" and "ready" in a1["goCls"] and "off" not in a1["goCls"] and a1["goAria"] == "false"
               and "33,500" not in a1["body"] and "33,000" not in a1["body"]
               and a1b["feeTotal"] == "4,500원" and "33,500" not in a1b["body"], a1)
            pg.evaluate("()=>{var i=document.getElementById('req-item'); i.value='서류 봉투'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(120)
            pg.evaluate("w79GoStep(2)"); pg.wait_for_timeout(220)
            s2 = pg.evaluate("()=>__t199.snap()")
            pg.evaluate("w79GoStep(3)"); pg.wait_for_timeout(320)
            s3 = pg.evaluate("()=>__t199.snap()")
            ok("①-c 2단계·3단계도 4,500원 일치 — 33,500·33,000 잔존 0",
               s2["step"] == 2 and s2["fs"] == "4,500원" and "33,500" not in s2["body"] and "33,000" not in s2["body"]
               and s3["step"] == 3 and s3["fs"] == "4,500원" and s3["v85pay"] == "4,500원"
               and s3["goT"] == "총 4,500원 · 픽 올리기" and s3["feeTotal"] == "4,500원"
               and "33,500" not in s3["body"] and "33,000" not in s3["body"], {"s2": s2, "s3": s3})
            pg.evaluate("w79GoStep(1)"); pg.wait_for_timeout(220)

            # ── ② 장기동 → 강남역 반대 방향 ──
            b1 = pg.evaluate("()=>{ __t199.setRoute('장기동','강남역'); return __t199.snap(); }")
            pg.wait_for_timeout(380)
            b1b = pg.evaluate("()=>__t199.snap()")
            ok("② 장기동→강남역 즉시 갱신 — 요약 33,500 · 경로 '서비스 지역 밖' · 4,500원 잔존 0 · 350ms 뒤에도 유지",
               b1["feeTotal"] == "33,500원" and b1["price"] == "33,000" and "서비스 지역" in b1["rm"] and "밖" in b1["rm"]
               and "4,500" not in b1["goT"] and "4,500" not in b1["rm"] and "4,500원" not in b1["feeTotal"]
               and b1b["feeTotal"] == "33,500원" and b1b["price"] == "33,000", {"b1": {k: b1[k] for k in ("price","feeTotal","goT","rm")}, "b1b": {k: b1b[k] for k in ("price","feeTotal","goT","rm","feeAmt","fs")}})

            # ── ③ 강남역→구래역→(swap)→풍무동 9.4km ──
            c1 = pg.evaluate("()=>{ __t199.setRoute('강남역','구래역'); return __t199.snap(); }")
            c2 = pg.evaluate("()=>{ swapRoute(); return __t199.snap(); }")
            c3 = pg.evaluate("()=>{ __t199.setRoute(null,'풍무동'); return __t199.snap(); }")
            pg.wait_for_timeout(380)
            c3b = pg.evaluate("()=>__t199.snap()")
            ok("③ 강남역→구래역(33,500) → swap → 풍무동(9.4km) — 요약·경로·CTA 모두 13,000원",
               "33,500원" in c1["feeTotal"] and "33,500원" in c2["feeTotal"] and c2["from"] == "구래역" and c2["to"] == "강남역"
               and c3["feeTotal"] == "13,000원" and c3["feeAmt"] == "12,500원" and c3["price"] == "12,500"
               and "9.4km" in c3["rm"] and "총 13,000원" in c3["rm"] and c3["goT"] == "총 13,000원 · 다음"
               and "33,500" not in c3["body"] and "33,000" not in c3["body"]
               and c3b["feeTotal"] == "13,000원", {"c1": c1, "c3": c3})

            # ── ④ 1→2→3→2→1 왕복 ──
            pg.evaluate("()=>{var i=document.getElementById('req-item'); i.value='서류 봉투'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(80)
            seq = []
            for st in (2, 3, 2, 1):
                pg.evaluate("w79GoStep(%d)" % st); pg.wait_for_timeout(240)
                seq.append(pg.evaluate("()=>__t199.snap()"))
            s_2a, s_3, s_2b, s_1 = seq
            ok("④ 1→2→3→2→1 왕복 — 매 단계 요약 == CTA == 3단계 총액(13,000원) 일치",
               s_2a["fs"] == "13,000원" and s_3["step"] == 3 and s_3["fs"] == "13,000원" and s_3["v85pay"] == "13,000원"
               and s_3["goT"] == "총 13,000원 · 픽 올리기" and s_3["feeTotal"] == "13,000원"
               and s_2b["fs"] == "13,000원" and s_2b["goT"] == "다음"
               and s_1["step"] == 1 and s_1["feeTotal"] == "13,000원" and s_1["goT"] == "총 13,000원 · 다음"
               and s_1["fs"] == "13,000원" and s_1["v85pay"] == "13,000원" and s_1["feeAmt"] == "12,500원"
               and "12,500" not in s_1["goT"], seq)

            # ── ⑤ 번개픽 토글 +1,000 ──
            pg.evaluate("()=>{ __t199.setRoute('구래역','장기동'); }")
            pg.wait_for_timeout(250)
            f1 = pg.evaluate("()=>{ pickSpeed('flash'); return __t199.snap(); }")
            pg.wait_for_timeout(220)
            f1b = pg.evaluate("()=>__t199.snap()")
            f2 = pg.evaluate("()=>{ pickSpeed('daylong'); return __t199.snap(); }")
            pg.wait_for_timeout(220)
            f2b = pg.evaluate("()=>__t199.snap()")
            ok("⑤ 번개픽 ON — 요약(번개픽 +1,000 행·총 5,500) == 경로 한 줄 == CTA 5,500 동시 일치",
               f1["feeTotal"] == "5,500원" and f1["flashRowShown"] and f1["feeAmt"] == "4,000원"
               and "총 5,500원" in f1["rm"] and f1["goT"] == "총 5,500원 · 다음" and "ready" in f1["goCls"]
               and f1b["feeTotal"] == "5,500원" and f1b["goT"] == "총 5,500원 · 다음", {"on": f1, "on_wait": f1b})
            ok("⑤ 번개픽 OFF — 요약·경로·CTA 4,500원 복귀 · 번개픽 행 숨김",
               f2["feeTotal"] == "4,500원" and not f2["flashRowShown"] and "총 4,500원" in f2["rm"]
               and f2["goT"] == "총 4,500원 · 다음" and f2b["feeTotal"] == "4,500원", {"off": f2, "off_wait": f2b})

            # ── ⑥ P1-1 최소금 미달 CTA off ──
            pg.evaluate("()=>{ __t199.setRoute('구래역','풍무동'); }")
            pg.wait_for_timeout(250)
            pg.evaluate("()=>{var i=document.getElementById('req-item'); i.value='서류 봉투'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(100)
            pg.evaluate("w79GoStep(2)"); pg.wait_for_timeout(150)
            pg.evaluate("w79GoStep(3)"); pg.wait_for_timeout(220)
            pg.evaluate("()=>{ window.v589SetReserve('any','내일 아무 때나'); }")
            pg.wait_for_timeout(220)
            rv0 = pg.evaluate("()=>{ return Object.assign(__t199.snap(), {min: (typeof currentMinFee==='function')?currentMinFee():0}); }")
            pg.evaluate("""()=>{ ['req-prepaid','req-liab-ok','req-high-value'].forEach(function(id){var e=document.getElementById(id); if(e) e.checked=true;});
              var f=document.querySelector('#w79-step3 .v595-fee-ok'); if(f) f.checked=true;
              try{ paintWizard79(); }catch(e){} try{ syncPriceReason87(); }catch(e2){} }""")
            pg.wait_for_timeout(120)
            rv_ok = pg.evaluate("()=>__t199.snap()")
            low_res = []
            for val in ("0", "100", "1000", "11999"):
                pg.evaluate("(v)=>{var i=document.getElementById('req-price'); i.value=v; i.dispatchEvent(new Event('input',{bubbles:true}));}", val)
                pg.wait_for_timeout(40)
                s_low = pg.evaluate("()=>__t199.snap()")
                pg.evaluate("()=>{var g=document.getElementById('req-bar-go'); if(g) g.click();}")
                pg.wait_for_timeout(160)
                after = pg.evaluate("""()=>{var g=document.getElementById('req-bar-go'); return {cls:g?g.className:'', aria:g?g.getAttribute('aria-disabled'):null, goT:__t199.txt('req-bar-go-t'),
                  authHidden: document.getElementById('auth-modal').classList.contains('hidden'), confirmHidden: document.getElementById('confirm-modal').classList.contains('hidden')};}""")
                low_res.append((val, s_low, after))
            ok("⑥-a 예약 할인(9.4km) 최소금 12,000원 · 유효 금액에서는 CTA ready(총 12,500원)",
               rv0["min"] == 12000 and rv0["price"] == "12,000" and rv0["feeTotal"] == "12,500원"
               and rv_ok["goT"] == "총 12,500원 · 픽 올리기" and "ready" in rv_ok["goCls"] and "off" not in rv_ok["goCls"] and rv_ok["goAria"] == "false",
               {"rv0": rv0, "rv_ok": rv_ok})
            all_off = True
            detail_low = []
            for val, s_low, after in low_res:
                good = (s_low["goT"] == "최소 12,000원부터" and "off" in s_low["goCls"] and "ready" not in s_low["goCls"]
                        and s_low["goAria"] == "true" and after["goT"] == "최소 12,000원부터"
                        and "off" in after["cls"] and "ready" not in after["cls"] and after["aria"] == "true"
                        and after["authHidden"] and after["confirmHidden"])
                if not good:
                    all_off = False
                detail_low.append({"v": val, "low": {k: s_low[k] for k in ("goT", "goCls", "goAria", "price", "feeTotal")}, "after": after})
            ok("⑥-b 최소금 미달(0·100·1,000·11,999) — CTA .off + ready 제거 + aria-disabled=true + '최소 12,000원부터' + 클릭해도 로그인/확인 모달 0",
               all_off, detail_low)
            pg.evaluate("()=>{var i=document.getElementById('req-price'); i.value='12000'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(140)
            rv_back = pg.evaluate("()=>__t199.snap()")
            ok("⑥-c 12,000원으로 올리면 CTA ready 복귀(총 12,500원)",
               rv_back["goT"] == "총 12,500원 · 픽 올리기" and "ready" in rv_back["goCls"] and "off" not in rv_back["goCls"] and rv_back["goAria"] == "false", rv_back)
            # 정리: 예약 해제
            pg.evaluate("()=>{ try{ pickReserve89('any'); }catch(e){} }")
            pg.wait_for_timeout(180)

            # ── ⑦ P1-2 주소 검색 로딩 중 진주시 강남동 미노출 + AbortController/reqId ──
            pg.evaluate("()=>{ try{ closeAddrFull(); }catch(e){} }")
            pg.wait_for_timeout(120)
            pg.evaluate("()=>{ window.__af75Skip = true; openAddrFull('to'); }")
            pg.wait_for_timeout(220)
            pg.evaluate("""()=>{
              window.__t199addr = {ps:[], fetchUrls:[], aborted:0, signalSeen:false, defer:null};
              window.__origFetch199 = window.fetch;
              window.prPlacesSearch68 = function(q, cb){ window.__t199addr.ps.push({q:String(q||''), cb:cb}); };
              window.fetch = function(url, opt){
                var u = String(url||'');
                if (u.indexOf('nominatim') >= 0) {
                  var sig = !!(opt && opt.signal);
                  window.__t199addr.fetchUrls.push(u);
                  window.__t199addr.signalSeen = window.__t199addr.signalSeen || sig;
                  if (opt && opt.signal && opt.signal.addEventListener) { opt.signal.addEventListener('abort', function(){ window.__t199addr.aborted++; }); }
                  return new Promise(function(res, rej){ window.__t199addr.defer = {res:res, rej:rej, url:u}; });
                }
                return window.__origFetch199.apply(this, arguments);
              };
              var inp=document.getElementById('addr-full-input'); inp.value=''; inp.dispatchEvent(new Event('input',{bubbles:true}));
            }""")
            pg.evaluate("()=>{var inp=document.getElementById('addr-full-input'); inp.value='강남역'; inp.dispatchEvent(new Event('input',{bubbles:true}));}")
            ld0 = pg.evaluate("""()=>{var box=document.getElementById('addr-full-list'); return {txt:String(box.innerText||box.textContent||''), rows:box.querySelectorAll('.af-row').length, jn:String(box.innerHTML||'').indexOf('진주')>=0};}""")
            pg.wait_for_timeout(170)
            ps_after = pg.evaluate("()=>window.__t199addr.ps.map(function(x){return x.q;})")
            ok("⑦-a '강남역' 입력 직후 — 로딩 문구만 표시 · 진주/강남동·로컬 행 0 (원격 대기)",
               ("주소를 찾고 있어요" in ld0["txt"]) and ld0["rows"] == 0 and (not ld0["jn"]) and ("진주" not in ld0["txt"]) and ("강남동" not in ld0["txt"])
               and len(ps_after) >= 1 and ps_after[-1] == "강남역", {"ld0": ld0, "ps": ps_after})
            # 이전 요청(강남역) 응답을 뒤늦게 주입 → 폐기되어야
            pg.evaluate("()=>{var inp=document.getElementById('addr-full-input'); inp.value='역삼역'; inp.dispatchEvent(new Event('input',{bubbles:true}));}")
            ld1 = pg.evaluate("""()=>{var box=document.getElementById('addr-full-list'); return {txt:String(box.innerText||''), rows:box.querySelectorAll('.af-row').length, html:String(box.innerHTML||'')};}""")
            pg.evaluate("""()=>{ var arr=window.__t199addr.ps; var old=arr[arr.length-1]; old.cb([{name:'진주시 강남동', addr:'경상남도 진주시 강남동', val:'진주시 강남동', kind:'place', lat:35.18, lng:128.1}]); }""")
            pg.wait_for_timeout(70)
            ld2 = pg.evaluate("""()=>{var box=document.getElementById('addr-full-list'); return {txt:String(box.innerText||''), rows:box.querySelectorAll('.af-row').length, html:String(box.innerHTML||'')};}""")
            ok("⑦-b 이전 요청('강남역') 늦은 응답 폐기(새 입력 '역삼역') — '진주시 강남동' 한 프레임도 미노출 · 로딩 유지",
               ("주소를 찾고 있어요" in ld1["txt"]) and ld1["rows"] == 0 and ("진주" not in ld1["html"])
               and ("진주" not in ld2["txt"]) and ("진주" not in ld2["html"]) and ld2["rows"] == 0, {"ld1": ld1["txt"][:120], "ld2": ld2["txt"][:120]})
            pg.wait_for_timeout(160)
            pg.evaluate("""()=>{ var arr=window.__t199addr.ps; var cur=arr[arr.length-1]; cur.cb([{name:'강남역', addr:'서울 강남구 강남대로 396', val:'강남역', kind:'place', lat:37.4979, lng:127.0276}]); }""")
            pg.wait_for_timeout(160)
            ld3 = pg.evaluate("""()=>{var box=document.getElementById('addr-full-list'); return {txt:String(box.innerText||''), rows:box.querySelectorAll('.af-row').length, html:String(box.innerHTML||'')};}""")
            ok("⑦-c 최종(최신) 응답만 표시 — '강남역' 결과 노출 · '진주' 0",
               "강남역" in ld3["txt"] and ld3["rows"] >= 1 and ("진주" not in ld3["html"]) and ("강남동" not in ld3["txt"]), ld3)
            # nominatim 경로: AbortController + reqId 이전 응답 폐기
            pg.evaluate("()=>{var inp=document.getElementById('addr-full-input'); inp.value='테스트주소A'; inp.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(170)
            pg.evaluate("()=>{ var arr=window.__t199addr.ps; arr[arr.length-1].cb(null); }")
            pg.wait_for_timeout(90)
            ab1 = pg.evaluate("()=>{ return {fetchN:window.__t199addr.fetchUrls.length, signalSeen:window.__t199addr.signalSeen, st:window.__v199AddrState(), hasDefer:!!window.__t199addr.defer}; }")
            pg.evaluate("()=>{ window.__oldDefer199 = window.__t199addr.defer; var inp=document.getElementById('addr-full-input'); inp.value='테스트주소B'; inp.dispatchEvent(new Event('input',{bubbles:true})); }")
            pg.wait_for_timeout(40)
            ab2 = pg.evaluate("()=>{ return {aborted:window.__t199addr.aborted, st:window.__v199AddrState()}; }")
            pg.wait_for_timeout(150)
            pg.evaluate("()=>{ var arr=window.__t199addr.ps; arr[arr.length-1].cb(null); }")
            pg.wait_for_timeout(90)
            pg.evaluate("()=>{ window.__oldDefer199.res({json:function(){return Promise.resolve([{display_name:'옛결과, 어딘가', lat:35.0, lon:128.0}]);}}); }")
            pg.wait_for_timeout(90)
            ld4 = pg.evaluate("""()=>{var box=document.getElementById('addr-full-list'); return {txt:String(box.innerText||''), html:String(box.innerHTML||'')};}""")
            pg.evaluate("()=>{ window.__t199addr.defer.res({json:function(){return Promise.resolve([{display_name:'테스트주소B, 서울 강남구', lat:37.5, lon:127.0}]);}}); }")
            pg.wait_for_timeout(180)
            ld5 = pg.evaluate("""()=>{var box=document.getElementById('addr-full-list'); return {txt:String(box.innerText||''), rows:box.querySelectorAll('.af-row').length, html:String(box.innerHTML||'')};}""")
            js_text = urllib.request.urlopen(BASE + "/static/app.v45204.js?v=45204", timeout=15).read().decode("utf-8", "replace")
            ok("⑦-d AbortController + reqId — 새 입력 시 이전 요청 abort · 늦은 응답 폐기 · 최신 응답만 표시",
               ab1["fetchN"] == 1 and ab1["signalSeen"] and ab1["st"]["hasAbort"] and ab1["st"]["abortSupported"]
               and ab2["aborted"] >= 1 and ab2["st"]["reqId"] > ab1["st"]["reqId"]
               and ("옛결과" not in ld4["txt"]) and ("옛결과" not in ld4["html"])
               and ("테스트주소B" in ld5["txt"]) and ("new AbortController()" in js_text) and ("reqId !== V199_ADDR.reqId" in js_text),
               {"ab1": ab1, "ab2": ab2, "ld4": ld4["txt"][:100], "ld5": ld5["txt"][:100]})
            pg.evaluate("""()=>{ try{ window.fetch = window.__origFetch199; }catch(e){} try{ closeAddrFull(); }catch(e2){} }""")
            pg.wait_for_timeout(100)

            # ── ⑧ 이용 가이드 1920px 440px 중앙 프레임 ──
            ctx2 = b.new_context(viewport={"width": 1920, "height": 945}, locale="ko-KR")
            pg2 = ctx2.new_page()
            errs2 = []
            pg2.on("pageerror", lambda e: errs2.append(str(e)[:160]) if "Failed to fetch" not in str(e) else None)
            pg2.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded")
            pg2.wait_for_timeout(1000)
            pg2.evaluate(INIT_FLAGS)
            pg2.reload(wait_until="networkidle")
            pg2.wait_for_timeout(700)
            pg2.evaluate("()=>{ try{ window.prOnboard152.open(); }catch(e){} }")
            pg2.wait_for_timeout(350)
            g1920 = pg2.evaluate("""()=>{
              var fr=document.getElementById('v152-onboard'); if(!fr) return null;
              var r=fr.getBoundingClientRect();
              var top=document.getElementById('v152-ob-top'), foot=document.getElementById('v152-ob-foot'), nx=document.getElementById('v152-ob-next'), view=document.getElementById('v152-ob-view');
              var R=function(e){ if(!e) return null; var b=e.getBoundingClientRect(); return {l:Math.round(b.left), r:Math.round(b.right), w:Math.round(b.width), t:Math.round(b.top), b:Math.round(b.bottom)}; };
              return {vw:innerWidth, hidden:fr.classList.contains('hidden'), fr:R(fr), top:R(top), foot:R(foot), nx:R(nx), view:R(view), shadow:getComputedStyle(fr).boxShadow};
            }""")
            ok("⑧-a 데스크톱 1920px 이용 가이드 — 440px 중앙 프레임(width ≤ 440 · 좌우 대칭)",
               bool(g1920) and not g1920["hidden"] and g1920["fr"]["w"] <= 440 and abs((g1920["fr"]["l"] + g1920["fr"]["r"]) - g1920["vw"]) <= 2, g1920)
            ok("⑧-b 헤더(로고·페이지번호·건너뛰기)·슬라이드·다음 버튼 모두 440px 프레임 안",
               bool(g1920) and all(g1920[k] and g1920[k]["l"] >= g1920["fr"]["l"] - 1 and g1920[k]["r"] <= g1920["fr"]["r"] + 1 for k in ("top", "view", "foot", "nx")), g1920)
            pg2.evaluate("()=>{ try{ window.prOnboard152.close(); }catch(e){} }")
            pg2.wait_for_timeout(100)
            ok("⑧-c 1920px pageerror 0", len(errs2) == 0, errs2[:3])
            ctx2.close()

            # ── ⑨ 기프트픽 기본값·clamp ──
            pg.evaluate("switchTab('calls')"); pg.wait_for_timeout(220)
            pg.evaluate("openGiftpick()"); pg.wait_for_timeout(320)
            gd = pg.evaluate("""()=>{
              var inp=document.getElementById('v197-gp-fee');
              var chips=[].slice.call(document.querySelectorAll('#giftpick-modal .gp68-chip[data-v]'));
              var priceChips=[].slice.call(document.querySelectorAll('#giftpick-modal .gp68-chips:not(.gp165-cond) .gp68-chip[data-v]'));
              if(!priceChips.length){ var c3400=document.querySelector('#giftpick-modal .gp68-chip[data-v="3400"]'); if(c3400 && c3400.parentNode) priceChips=[].slice.call(c3400.parentNode.querySelectorAll('.gp68-chip[data-v]')); }
              return {foot:__t199.txt('v195f-gp-fee'), go:__t199.txt('gp68-go'), ph: inp?inp.getAttribute('placeholder'):null,
                chips:priceChips.map(function(c){return {t:String(c.textContent||'').trim(), on:c.classList.contains('on'), v:c.getAttribute('data-v')};}), gpPrice:(typeof GP68!=='undefined'&&GP68)?GP68.price:null};
            }""")
            ok("⑨-a 기프트픽 기본값 — 3,400원(총 3,900원) · 추천 칩 3,400/4,900/6,900 · placeholder '3,400~100,000원'",
               "3,400원" in gd["foot"] and "3,900원" in gd["foot"] and "3,900원" in gd["go"]
               and [c["t"] for c in gd["chips"]] == ["3,400원", "4,900원", "6,900원"]
               and gd["chips"][0]["on"] and not gd["chips"][1]["on"]
               and gd["ph"] == "3,400~100,000원" and gd["gpPrice"] == 3400, gd)
            def gp_direct(v):
                return pg.evaluate("(v)=>{var i=document.getElementById('v197-gp-fee'); i.value=v; window.v197GpDirect(i); var g=document.getElementById('gp68-go'); var e=document.getElementById('v197-gp-err'); var i2=document.getElementById('v197-gp-fee'); return {iv:i2.value, dis:g.disabled, go:String(g.textContent||''), foot:__t199.txt('v195f-gp-fee'), errHidden:e?e.classList.contains('hidden'):true, err:String(e?e.textContent:''), price:(typeof GP68!=='undefined'&&GP68)?GP68.price:null};}", v)
            gc = gp_direct("999999")
            ok("⑨-b 999999 입력 → 100,000 자동 보정(clamp) · 총 100,500원 · 버튼 활성",
               gc["iv"] == "100,000" and gc["dis"] is False and "100,500원" in gc["go"] and "100,500원" in gc["foot"] and gc["price"] == 100000 and gc["errHidden"], gc)
            gdec = gp_direct("3900.5"); gzero = gp_direct("0"); gneg = gp_direct("-100")
            ok("⑨-c 소수점(3900.5)·0·음수(-100) 거부 유지 — 버튼 비활성 + 오류 표시",
               gdec["dis"] and (not gdec["errHidden"]) and ("숫자만" in gdec["err"])
               and gzero["dis"] and gneg["dis"], {"dec": gdec, "zero": gzero, "neg": gneg})
            pg.evaluate("closeModal('giftpick-modal')"); pg.wait_for_timeout(140)
            pg.evaluate("openGiftpick()"); pg.wait_for_timeout(280)
            gd2 = pg.evaluate("""()=>{ var inp=document.getElementById('v197-gp-fee'); var c=document.querySelector('#giftpick-modal .gp68-chip[data-v="3400"]'); return {foot:__t199.txt('v195f-gp-fee'), go:__t199.txt('gp68-go'), iv:inp?inp.value:null, on3400: c?c.classList.contains('on'):false}; }""")
            ok("⑨-d 모달을 다시 열면 기본 3,400원(총 3,900원) 복원 · 직접입력 비움 · 3,400 칩 on",
               "3,400원" in gd2["foot"] and "3,900원" in gd2["foot"] and "3,900원" in gd2["go"] and gd2["iv"] == "" and gd2["on3400"], gd2)
            pg.evaluate("closeModal('giftpick-modal')"); pg.wait_for_timeout(140)

            # ── ⑩ P1-5 예약 선택 시 번개픽 disabled + 안내문 ──
            pg.evaluate("switchTab('request')"); pg.wait_for_timeout(300)
            pg.evaluate("()=>{ if ((Number(window.__w79Step)||1) !== 2) { try{ w79GoStep(2); }catch(e){} } }")
            pg.wait_for_timeout(300)
            # v4.5.204 — 2단계 '자세히 설정' 기본 접힘: 예약·번개픽 옵션은 펼쳐야 보임
            pg.evaluate("()=>{ var t=document.getElementById('v581-extra-toggle'); var ex=document.getElementById('v581-extra'); if(t && ex && !ex.classList.contains('open')) t.click(); }")
            pg.wait_for_timeout(240)
            pg.evaluate("()=>{ window.v589SetReserve('any','내일 아무 때나'); }")
            pg.wait_for_timeout(240)
            rf = pg.evaluate("""()=>{
              var seg=document.querySelector('#speed-seg .speed-opt[data-speed="flash"]');
              var card=document.getElementById('v180-flash-toggle');
              var note=document.getElementById('v199-reserve-flash-note');
              var nr=note?note.getBoundingClientRect():null;
              var before=!!flashPick;
              if(seg){ try{ seg.click(); }catch(e){} }
              return {segDis: seg?seg.disabled:null, segAria: seg?seg.getAttribute('aria-disabled'):null, segCls: seg?seg.className:'',
                cardDis: card?card.disabled:null, cardAria: card?card.getAttribute('aria-disabled'):null,
                noteTxt: note?String(note.textContent||'').trim():null, noteVis: note?(!note.hidden && nr.width>0 && nr.height>0):false,
                reserveOn: window.__prReserve89, flashBefore: before, flashAfterClick: !!flashPick};
            }""")
            ok("⑩-a 예약 할인 선택 — 번개픽 버튼 2곳 disabled + aria-disabled=true + 안내 1줄 '예약 픽은 번개픽과 함께 쓸 수 없어요'",
               rf["segDis"] is True and rf["segAria"] == "true" and rf["cardDis"] is True and rf["cardAria"] == "true"
               and rf["noteTxt"] == "예약 픽은 번개픽과 함께 쓸 수 없어요" and rf["noteVis"] and rf["reserveOn"] == "any"
               and (not rf["flashBefore"]) and (not rf["flashAfterClick"]), rf)
            pg.evaluate("()=>{ try{ pickReserve89('any'); }catch(e){} }")
            pg.wait_for_timeout(220)
            rf2 = pg.evaluate("""()=>{ var seg=document.querySelector('#speed-seg .speed-opt[data-speed="flash"]'); var card=document.getElementById('v180-flash-toggle'); var note=document.getElementById('v199-reserve-flash-note'); var nr=note?note.getBoundingClientRect():null;
              return {reserve:window.__prReserve89||'', segDis:seg?seg.disabled:null, segAria:seg?seg.getAttribute('aria-disabled'):null, cardDis:card?card.disabled:null, cardAria:card?card.getAttribute('aria-disabled'):null,
                noteVis: note?(!note.hidden && nr.width>0 && nr.height>0):false, noteHidden: note?!!note.hidden:null}; }""")
            ok("⑩-b 예약 해제 — 번개픽 버튼 다시 활성 · 안내문 숨김",
               rf2["reserve"] == "" and rf2["segDis"] is False and rf2["cardDis"] is False
               and rf2["segAria"] != "true" and rf2["cardAria"] != "true" and (not rf2["noteVis"]), rf2)

            # ── ⑪ P1-6 현금 봉투 즉시 경고 ──
            def guard_for(v):
                return pg.evaluate("(v)=>{var i=document.getElementById('req-item'); i.value=v; i.dispatchEvent(new Event('input',{bubbles:true})); var e=document.getElementById('purpose-guard-err'); var r=i.getBoundingClientRect(); return {hidden:e?e.classList.contains('hidden'):true, txt:String(e?e.textContent:''), invalid:i.classList.contains('invalid')};}", v)
            gg1 = guard_for("현금 봉투"); gg2 = guard_for("돈 봉투"); gg3 = guard_for("지폐"); gg4 = guard_for("상품권 봉투"); gg5 = guard_for("생수 2병"); gg6 = guard_for("식빵")
            ok("⑪-a '현금 봉투'·'돈 봉투'·'지폐'·'상품권 봉투' 입력 즉시 경고 노출",
               (not gg1["hidden"]) and "금지 품목" in gg1["txt"] and gg1["invalid"]
               and (not gg2["hidden"]) and (not gg3["hidden"]) and (not gg4["hidden"]), {"현금봉투": gg1, "돈봉투": gg2, "지폐": gg3, "상품권봉투": gg4})
            ok("⑪-b 일반 물건('생수 2병'·'식빵') 오탐 0 — 경고 숨김",
               gg5["hidden"] and gg6["hidden"] and (not gg5["invalid"]) and (not gg6["invalid"]), {"생수": gg5, "식빵": gg6})
            # 서버 금지 목록 == 클라이언트 목록 (같은 순서 · 현금성 6개 포함)
            app_src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
            js_src = open(os.path.join(ROOT, "static", "app.v45204.js"), encoding="utf-8").read()
            m_cli = re.search(r'\["담배·주류·의약품 등 금지 품목", \[(.*?)\]\]', js_src, re.S)
            cli_words = re.findall(r'"([^"]+)"', m_cli.group(1)) if m_cli else []
            cash = ["현금", "현금 봉투", "돈 봉투", "지폐", "수표", "상품권 봉투"]
            ok("⑪-c 서버 PURPOSE_GUARD_GROUPS와 클라이언트 GUARD_WORDS 같은 목록 · 현금성 6개 포함",
               all(w in cli_words for w in cash) and all(('"' + w + '"') in app_src for w in cash) and cli_words[-6:] == cash, {"tail": cli_words[-8:]})

            # ── ⑫⑬⑭ 픽존 지도 (게스트 · 픽 0건 · 390px 모바일 터치) ──
            ctx3 = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1,
                                 is_mobile=True, has_touch=True, locale="ko-KR")
            pg3 = ctx3.new_page()
            errs3 = []
            pg3.on("pageerror", lambda e: errs3.append("pageerror:" + str(e)[:200]) if "Failed to fetch" not in str(e) else None)
            pg3.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded")
            pg3.wait_for_timeout(1000)
            pg3.evaluate(INIT_FLAGS)
            pg3.reload(wait_until="networkidle")
            pg3.wait_for_timeout(1200)
            pg3.evaluate("switchTab('map')")
            pg3.wait_for_timeout(1500)

            MEAS3 = r"""()=>{
              var R=function(e){ if(!e) return null; var b=e.getBoundingClientRect(); return {l:Math.round(b.left), t:Math.round(b.top), r:Math.round(b.right), b:Math.round(b.bottom), w:Math.round(b.width), h:Math.round(b.height)}; };
              var vis=function(e){ if(!e) return false; var cs=getComputedStyle(e); var b=e.getBoundingClientRect(); return cs.display!=='none' && cs.visibility!=='hidden' && b.width>0 && b.height>0; };
              var topmost=function(e){ if(!e) return false; var b=e.getBoundingClientRect(); if(b.width<1||b.height<1) return false; var el=document.elementFromPoint(b.left+b.width/2, b.top+b.height/2); return !!(el && (el===e || e.contains(el) || el.contains(e))); };
              var sheet=document.getElementById('m46-sheet'), map=document.getElementById('m46-map'), tab=document.getElementById('tab-map');
              var filterBtns=[].slice.call(document.querySelectorAll('#m46-filter-row button')).filter(vis).map(function(b){return String(b.textContent||'').trim();}).filter(function(t){return /m$|km$/.test(t);});
              return {
                vh: innerHeight, map:R(map), mapPct: Math.round(R(map).h/innerHeight*1000)/10,
                sheet:R(sheet), sheetPct: Math.round(R(sheet).h/innerHeight*1000)/10, sheetCls: sheet.className, expanded: sheet.classList.contains('expanded'),
                radiusCls: (document.getElementById('boundary-panel')||{}).className||'', radiusOpen: document.getElementById('boundary-panel').classList.contains('radius-open'),
                radiusVis: vis(document.getElementById('m46-radius')), radiusTxt: String((document.getElementById('m46-radius-t')||{}).textContent||'').trim(),
                presetsVis: [].slice.call(document.querySelectorAll('#boundary-panel .bp-presets button')).map(vis),
                filterRadiusTexts: filterBtns,
                zoomIn: R(document.getElementById('mz-in')), zoomOut: R(document.getElementById('mz-out')), locate: R(document.getElementById('map-locate')),
                zoomTop: topmost(document.getElementById('map-zoomctl')), locateTop: topmost(document.getElementById('map-locate')),
                activeTab: (document.querySelector('.m46-tab.active')||{}).dataset ? document.querySelector('.m46-tab.active').dataset.mt : '',
                sheetTab: window.__mapSheetTab||null,
                listTxt: String((document.getElementById('map-call-list')||{}).innerText||'').replace(/\s+/g,' ').trim().slice(0,140),
                routeBtnVis: vis(([].slice.call(document.querySelectorAll('#map-call-list button')).filter(function(b){return String(b.textContent||'').indexOf('경로 넣기')>=0;})||[])[0]),
                sw: document.documentElement.scrollWidth
              };
            }"""
            m0 = pg3.evaluate(MEAS3)
            zoom_clear0 = bool(m0["zoomIn"]) and bool(m0["zoomOut"]) and bool(m0["locate"]) and m0["zoomIn"]["b"] <= m0["sheet"]["t"] and m0["zoomOut"]["b"] <= m0["sheet"]["t"] and m0["locate"]["b"] <= m0["sheet"]["t"]
            ok("⑬-a 빈 상태(픽 0건) — 하단 시트 컴팩트(≤30%vh) · 지도 ≥55%vh(실측 66%)",
               m0["mapPct"] >= 55.0 and m0["sheetPct"] <= 30.0 and not m0["expanded"], {"mapPct": m0["mapPct"], "sheetPct": m0["sheetPct"], "sheetCls": m0["sheetCls"]})
            ok("⑬-b 빈 상태에서도 +/−·내 위치 버튼 3개 모두 시트에 가리지 않고 최상단 노출",
               zoom_clear0 and m0["zoomTop"] and m0["locateTop"], {"zoomIn": m0["zoomIn"], "zoomOut": m0["zoomOut"], "locate": m0["locate"], "sheet": m0["sheet"], "zoomTop": m0["zoomTop"], "locateTop": m0["locateTop"]})
            ok("⑫-a 접힘 상태 — 반경 칩 1개('500m')만 표시 · 프리셋 7개 숨김 · 500m 중복 0",
               m0["radiusVis"] and m0["radiusTxt"] == "500m" and m0["presetsVis"] == [False] * 7
               and m0["filterRadiusTexts"] == ["500m"], {"filterTexts": m0["filterRadiusTexts"], "presets": m0["presetsVis"], "radiusTxt": m0["radiusTxt"]})
            pg3.tap("#m46-radius")
            pg3.wait_for_timeout(420)
            m1 = pg3.evaluate(MEAS3)
            ok("⑫-b 반경 칩 탭 → 펼침 — 100m·300m·500m·1km·2km·3km·5km 프리셋 7개 표시 · 반경 칩 숨김 · '500m' 정확히 1개 · 시트 expanded 0",
               m1["radiusOpen"] and (not m1["radiusVis"]) and m1["presetsVis"] == [True] * 7
               and m1["filterRadiusTexts"] == ["100m", "300m", "500m", "1km", "2km", "3km", "5km"] and m1["filterRadiusTexts"].count("500m") == 1
               and not m1["expanded"] and m1["sheetPct"] <= 30.0 and m1["mapPct"] >= 55.0,
               {"filterTexts": m1["filterRadiusTexts"], "presets": m1["presetsVis"], "radiusVis": m1["radiusVis"], "expanded": m1["expanded"], "mapPct": m1["mapPct"], "sheetPct": m1["sheetPct"]})
            pg3.tap("#boundary-panel .bp-presets button:nth-child(4)")
            pg3.wait_for_timeout(700)
            m2 = pg3.evaluate(MEAS3)
            zoom_clear2 = bool(m2["zoomIn"]) and m2["zoomIn"]["b"] <= m2["sheet"]["t"] and m2["zoomOut"]["b"] <= m2["sheet"]["t"] and m2["locate"]["b"] <= m2["sheet"]["t"]
            ok("⑫-c 1km 프리셋 선택 → 접힘 — '● 1km' 칩 1개만 · 지도 ≥55% · +/−·내 위치 완전 노출",
               (not m2["radiusOpen"]) and m2["radiusVis"] and m2["radiusTxt"] == "1km"
               and m2["presetsVis"] == [False] * 7 and m2["filterRadiusTexts"] == ["1km"]
               and m2["mapPct"] >= 55.0 and m2["sheetPct"] <= 30.0 and zoom_clear2 and m2["zoomTop"] and m2["locateTop"] and not m2["expanded"],
               {"filterTexts": m2["filterRadiusTexts"], "radiusTxt": m2["radiusTxt"], "mapPct": m2["mapPct"], "sheetPct": m2["sheetPct"], "zoomIn": m2["zoomIn"], "locate": m2["locate"], "sheet": m2["sheet"], "zoomTop": m2["zoomTop"], "locateTop": m2["locateTop"]})
            # ⑭ 가는 길 픽 탭 — 실제 모바일 터치 탭
            pg3.tap('.m46-tab[data-mt="route"]')
            pg3.wait_for_timeout(600)
            m3 = pg3.evaluate(MEAS3)
            ok("⑭-a '가는 길 픽' 모바일 터치 → 즉시 전환(활성 탭 route) · 경로 안내 + '경로 넣기' 버튼 노출 · 지도 ≥55%",
               m3["activeTab"] == "route" and m3["sheetTab"] == "route"
               and "가는 길 위 픽을 보려면 출발·도착을 정해 주세요" in m3["listTxt"] and m3["routeBtnVis"]
               and m3["mapPct"] >= 55.0 and m3["sheetPct"] <= 34.0, {"active": m3["activeTab"], "tab": m3["sheetTab"], "listTxt": m3["listTxt"], "routeBtnVis": m3["routeBtnVis"], "mapPct": m3["mapPct"], "sheetPct": m3["sheetPct"]})
            pg3.tap('.m46-tab[data-mt="near"]')
            pg3.wait_for_timeout(500)
            m4 = pg3.evaluate(MEAS3)
            ok("⑭-b '내 주변 픽'으로 다시 터치 복귀 — 활성 near · 빈 상태 안내 · 지도 ≥55%",
               m4["activeTab"] == "near" and m4["sheetTab"] == "near" and "지금은 지도에 뜬 픽이 없어요" in m4["listTxt"] and m4["mapPct"] >= 55.0,
               {"active": m4["activeTab"], "listTxt": m4["listTxt"], "mapPct": m4["mapPct"]})
            ok("픽존 지도 가로 넘침 0 · pageerror 0", m4["sw"] <= 391 and len(errs3) == 0, {"sw": m4["sw"], "errs": errs3[:3]})
            ctx3.close()

            ok("메인 390px 화면 pageerror 0", len(errs) == 0, errs[:5])
            ctx.close(); b.close()
    finally:
        if PROC is not None:
            PROC.terminate()
            try:
                PROC.wait(timeout=6)
            except Exception:
                PROC.kill()

    bad = [r for r in RESULTS if not r[1]]
    print("v4.5.204 가격 SSOT·지도 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
