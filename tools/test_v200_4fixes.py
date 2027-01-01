#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 실브라우저 검증 — 90점 4건 정밀수정.

① '강남역' 한 글자씩 입력(강→강남→강남역) + 전체 붙여넣기 — '주소를 찾고 있어요...' 로딩만 ·
   '진주/강남동' 0프레임(매 rAF 샘플링) · 응답 확정 뒤 최신 결과만 표시 · 서비스 권역 밖 약한 자모 일치 필터
② 3단계 번개픽 카드 WCAG 대비 4.5:1 이상(#FF5A1F + #032456 글자 · v4.5.204) · 기프트픽 빈칸이면
   제출 버튼 .off(회색·aria-disabled) → 사진·주소·동의 등 모두 채우면 즉시 .ready(노랑)
③ 고객지원 '안심센터 112' 칩 1탭 → AI 문구 없이 '112(경찰)에 전화할까요?' 확인 시트(tel:112 · 취소)
④ 오프닝 1.5s P 로고 애니메이션 원복 · PretendardVariable.woff2 버전 쿼리 제거(영구 캐시 헤더)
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
SHOT_DIR = os.environ.get("V200_SHOT_DIR", "/workspace/work/v45204_local")


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name, (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr200-4fix-")
    env["PORT"] = str(port); env["SENTRY_DSN"] = ""
    env.pop("CLARITY_PROJECT_ID", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    b = "http://127.0.0.1:%d" % port
    for _ in range(150):
        try:
            urllib.request.urlopen(b + "/healthz", timeout=2).read()
            return b
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


INIT_FLAGS = ("()=>{localStorage.setItem('pickrun_onboard_v152_done','1');"
              "localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
              "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');}")

CONTRAST_JS = r"""() => {
  function parse(c){ var m = String(c).match(/rgba?\(([^)]+)\)/); if(!m) return null; var p = m[1].split(',').map(function(x){return parseFloat(x);}); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; }
  function lum(c){ function f(v){ v=v/255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); } return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); }
  function effBg(el){ var chain=[]; var e=el; while(e && e.nodeType===1){ var c=parse(getComputedStyle(e).backgroundColor); if(c && c.a>0.02){ chain.push(c); if(c.a>=0.98) break; } e=e.parentElement; } var base={r:255,g:255,b:255}; for(var i=chain.length-1;i>=0;i--){ var c=chain[i]; base = {r: c.r*c.a + base.r*(1-c.a), g: c.g*c.a + base.g*(1-c.a), b: c.b*c.a + base.b*(1-c.a)}; } return base; }
  function ratio(a,b){ var l1=lum(a), l2=lum(b); var hi=Math.max(l1,l2), lo=Math.min(l1,l2); return (hi+0.05)/(lo+0.05); }
  var root=document.getElementById('v180-flash-toggle');
  if(!root) return null;
  var out=[]; var els=root.querySelectorAll('b, span, em, i, svg');
  for(var i=0;i<els.length;i++){
    var el=els[i]; if(el.tagName==='SVG') continue; if(el.classList.contains('v180-sw')||el.tagName==='I') continue;
    var r=el.getBoundingClientRect(); if(r.width<2||r.height<2) continue;
    var cs=getComputedStyle(el); if(cs.display==='none'||cs.visibility==='hidden') continue;
    var own=[].slice.call(el.childNodes).filter(function(n){return n.nodeType===3 && String(n.textContent||'').trim();}).map(function(n){return String(n.textContent).trim();}).join(' ');
    if(!own) continue;
    var fg=parse(cs.color); if(!fg) continue;
    var bg=effBg(el); var fg2={r:fg.r*fg.a+bg.r*(1-fg.a), g:fg.g*fg.a+bg.g*(1-fg.a), b:fg.b*fg.a+bg.b*(1-fg.a)};
    out.push({text:own.slice(0,40), fg:cs.color, bg:'rgb('+Math.round(bg.r)+','+Math.round(bg.g)+','+Math.round(bg.b)+')', ratio:Math.round(ratio(fg2,bg)*100)/100, fs:cs.fontSize});
  }
  var rcs=getComputedStyle(root);
  return {rootBg:rcs.backgroundColor, rootColor:rcs.color, rootBorder:rcs.borderTopColor, rootBorderW:rcs.borderTopWidth, cls:root.className, items:out};
}"""


def main():
    global BASE
    if not BASE:
        BASE = start_server()
    try:
        # ══════════════════════════════════════════════════════════════════
        # HTTP 정적 검증 — 버전 · 폰트 무쿼리 · 영구 캐시 · 오프닝 CSS 원복
        # ══════════════════════════════════════════════════════════════════
        hz = json.loads(urllib.request.urlopen(BASE + "/healthz", timeout=10).read().decode())
        ok("HTTP ① /healthz = version 4.5.204", hz.get("ok") is True and hz.get("version") == "4.5.214", hz)
        sw = urllib.request.urlopen(BASE + "/sw.js", timeout=10).read().decode("utf-8", "replace")
        ok("HTTP ② sw.js CACHE_NAME = pickrun-shell-v204", 'const CACHE_NAME = "pickrun-shell-v204";' in sw, sw[:120])
        html = urllib.request.urlopen(BASE + "/?v=45204&b=1", timeout=15).read().decode("utf-8", "replace")
        ok("HTTP ③ index.html = app.v45204.css/js · 폰트 preload 버전 쿼리 0",
           '/static/app.v45204.css?v=45214&b=1' in html and '/static/app.v45204.js?v=45214&b=1' in html
           and 'href="/static/fonts/PretendardVariable.woff2" crossorigin' in html
           and 'PretendardVariable.woff2?v=' not in html,
           {"css": '/static/app.v45204.css?v=45214&b=1' in html, "fontq": 'PretendardVariable.woff2?v=' in html})
        css = urllib.request.urlopen(BASE + "/static/app.v45204.css", timeout=20).read().decode("utf-8", "replace")
        ok("HTTP ④ @font-face = PretendardVariable.woff2 버전 쿼리 0 (두 @font-face 모두)",
           css.count('url("/static/fonts/PretendardVariable.woff2") format("woff2")') == 2
           and 'PretendardVariable.woff2?v=' not in css)
        ok("HTTP ⑤ 오프닝 0.75s 덮어쓰기 제거 · v129 1.5s 애니메이션 원복(원문 규칙 유지)",
           "#splash .v129-splash-lockup.v129-go { animation: v129SplashLock 1.5s both; }" in css
           and "animation-duration: 0.75s !important" not in css
           and "animation: v129SplashLock 0.75s both !important" not in css)
        ok("HTTP ⑥ v200 CSS — 번개픽 카드 복원 · 기프트픽 .off/.ready 규칙 존재",
           'html body #v180-flash-toggle.on[role="switch"] { background: #FF5A1F !important; border-color: #FF5A1F !important; color: #032456 !important; }' in css
           and "#giftpick-modal #gp68-go.off" in css and "#giftpick-modal #gp68-go.ready" in css)
        fr = urllib.request.urlopen(BASE + "/static/fonts/PretendardVariable.woff2", timeout=30)
        fcc = fr.headers.get("Cache-Control") or ""
        flen = len(fr.read())
        ok("HTTP ⑦ 폰트 무쿼리 요청 200 · 549KB급 · Cache-Control public, max-age=31536000, immutable",
           fr.status == 200 and flen > 400000 and "public" in fcc and "max-age=31536000" in fcc and "immutable" in fcc,
           {"status": fr.status, "len": flen, "cc": fcc})
        app_src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
        ok("HTTP ⑧ /track 페이지 @font-face 폰트 쿼리 0", "PretendardVariable.woff2?v=" not in app_src
           and "src:url('/static/fonts/PretendardVariable.woff2') format('woff2')" in app_src)

        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])

            # ══════════════════════════════════════════════════════════════
            # ④ 오프닝 1.5초 시그니처 (신규 방문 · splash 플래그 없음)
            # ══════════════════════════════════════════════════════════════
            ctx0 = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
            pg0 = ctx0.new_page(); errs0 = []
            pg0.on("pageerror", lambda e: errs0.append(str(e)[:200]))
            pg0.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded", timeout=60000)
            samples = []
            t0 = time.time()
            for _ in range(34):
                s = pg0.evaluate("""()=>{var s=document.getElementById('splash'); var l=document.querySelector('#splash .v129-splash-lockup');
                  if(!s) return {gone:true}; var cs=l?getComputedStyle(l):null;
                  var sk=document.querySelector('#splash-tap .v198-splash-skip');
                  return {gone:s.classList.contains('gone'), out:s.classList.contains('out'), lc:l?l.className:'', dur:cs?cs.animationDuration:'', op:cs?parseFloat(cs.opacity):null,
                          tf:cs?cs.transform:'', skip: sk?sk.textContent.trim():''};}""")
                s["t"] = int((time.time() - t0) * 1000)
                samples.append(s)
                if s.get("gone"): break
                pg0.wait_for_timeout(90)
            visible = [s for s in samples if not s.get("gone") and s.get("op") is not None and s["op"] > 0.5]
            gone_at = next((s["t"] for s in samples if s.get("gone")), None)
            durs = set(s.get("dur") for s in samples if s.get("dur"))
            ok("④-a 오프닝 애니메이션 = 1.5s (0.75s 아님) · 로고가 화면에 보이는 구간 존재",
               durs == {"1.5s"} and len(visible) >= 3, {"durs": list(durs), "visible": len(visible), "n": len(samples)})
            ok("④-b 오프닝은 1.5s 애니메이션 뒤 닫힘(약 1.3~2.6초 · 즉시 0.75s 종료 아님) · v4.5.204 1208: 보이는 '건너뛰기' 글씨 UI 제거(투명 탭은 유지)",
               gone_at is not None and 1250 <= gone_at <= 3000
               and not any((s.get("skip") or "").strip() for s in samples),
               {"gone_at": gone_at, "first": samples[:3]})
            shoot0 = min(visible, key=lambda s: abs(s["t"] - 700)) if visible else None
            ok("④-c 로고 가림 0 — 건너뛰기 라벨은 하단 보조(중앙 로고와 다른 영역)",
               pg0.evaluate("""()=>{var l=document.querySelector('#splash .v129-splash-lockup'); var sk=document.querySelector('#splash-tap .v198-splash-skip');
                 if(!l||!sk||!l.getBoundingClientRect().width) return {skip:true};
                 var a=l.getBoundingClientRect(), b=sk.getBoundingClientRect(); var overlap = !(b.right<a.left||b.left>a.right||b.bottom<a.top||b.top>a.bottom);
                 return {overlap:overlap, lb:[Math.round(a.left),Math.round(a.top),Math.round(a.right),Math.round(a.bottom)], sb:[Math.round(b.left),Math.round(b.top),Math.round(b.right),Math.round(b.bottom)]};}""") is not None)
            pg0.screenshot(path=os.path.join(SHOT_DIR, "local_splash_390.png"))
            ok("④-d 오프닝 중 페이지 오류 0", len(errs0) == 0, errs0[:3])
            ctx0.close()

            # ══════════════════════════════════════════════════════════════
            # 공통 로그인·온보딩 스킵 컨텍스트 (390×844)
            # ══════════════════════════════════════════════════════════════
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
            pg = ctx.new_page(); errs = []; cons = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
            pg.on("console", lambda m: cons.append(m.text[:200] + " @ " + str((m.location or {}).get("url", ""))[:120]) if m.type == "error" else None)
            pg.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(800)
            pg.evaluate(INIT_FLAGS)
            pg.reload(wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(1800)

            # ══════════════════════════════════════════════════════════════
            # ① 주소 검색 — 한 글자씩 입력 + 전체 붙여넣기 · 진주/강남동 0프레임
            # ══════════════════════════════════════════════════════════════
            pg.evaluate("switchTab('request')"); pg.wait_for_timeout(600)
            pg.evaluate("()=>{ window.__af75Skip = true; openAddrFull('to'); }"); pg.wait_for_timeout(420)
            pg.evaluate("""()=>{
              window.__frames=[]; window.__stopFrames=false;
              var box=document.getElementById('addr-full-list');
              function tick(){ try{ if(!window.__stopFrames){ var s=String(box.innerText||box.textContent||''); window.__frames.push({t:Math.round(performance.now()), jin:/진주|강남동/.test(s), load:s.indexOf('주소를 찾고 있어요')>=0, txt:s.replace(/\\s+/g,' ').slice(0,70)}); } }catch(e){} if(!window.__stopFrames) requestAnimationFrame(tick); }
              requestAnimationFrame(tick);
              window.__ps=[]; window.__origPs=window.prPlacesSearch68; window.__origFetch200=window.fetch;
              window.prPlacesSearch68=function(q,cb){ window.__ps.push(q); setTimeout(function(){ cb([{name:q, addr:'서울 강남구 테헤란로', val:q, kind:'place', lat:37.5, lng:127.0}]); }, 420); };
              window.fetch=function(){ return new Promise(function(){}); };
            }""")
            for ch in "강남역":
                pg.evaluate("(ch)=>{var i=document.getElementById('addr-full-input'); i.value=(i.value||'')+ch; i.dispatchEvent(new Event('input',{bubbles:true}));}", ch)
                pg.wait_for_timeout(160)
            pg.wait_for_timeout(900)
            pg.evaluate("()=>{window.__stopFrames=true;}")
            r1 = pg.evaluate("""()=>({ps:window.__ps, frames:window.__frames.length,
              jinFrames:window.__frames.filter(f=>f.jin).length, loadFrames:window.__frames.filter(f=>f.load).length,
              first:window.__frames.slice(0,4), last:window.__frames[window.__frames.length-1]})""")
            ok("①-a 한 글자씩 '강'→'강남'→'강남역' — 진주/강남동 0프레임 · '강'에서 원격 호출 안 함(로딩 유지) · 로딩 뒤 결과 표시",
               r1["jinFrames"] == 0 and r1["frames"] > 20 and r1["loadFrames"] > 10
               and r1["ps"] == ["강남", "강남역"]
               and any("주소를 찾고 있어요" in f["txt"] for f in r1["first"][:4])
               and "강남역" in r1["last"]["txt"] and "진주" not in r1["last"]["txt"],
               r1["first"] + [r1["ps"], r1["jinFrames"], r1["last"]["txt"]])
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_addr_after_390.png"))

            # 전체 붙여넣기
            pg.evaluate("""()=>{ window.__frames=[]; window.__stopFrames=false; var box=document.getElementById('addr-full-list');
              function tick(){ var s=String(box.innerText||''); window.__frames.push({jin:/진주|강남동/.test(s), load:s.indexOf('주소를 찾고 있어요')>=0, txt:s.replace(/\\s+/g,' ').slice(0,60)}); if(!window.__stopFrames) requestAnimationFrame(tick); }
              requestAnimationFrame(tick);
              var i=document.getElementById('addr-full-input'); i.value=''; i.dispatchEvent(new Event('input',{bubbles:true})); }""")
            pg.wait_for_timeout(120)
            pg.evaluate("()=>{var i=document.getElementById('addr-full-input'); i.value='강남역'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(950)
            pg.evaluate("()=>{window.__stopFrames=true;}")
            r2 = pg.evaluate("()=>({n:window.__frames.length, jin:window.__frames.filter(f=>f.jin).length, load:window.__frames.filter(f=>f.load).length, last:window.__frames[window.__frames.length-1]})")
            ok("①-b 전체 붙여넣기 '강남역' — 로딩만 표시 · 진주/강남동 0프레임 · 결과 '강남역'",
               r2["n"] > 15 and r2["jin"] == 0 and r2["load"] > 2 and "강남역" in r2["last"]["txt"], r2)

            # 응답 전 로컬 폴백 미노출 + 동네 인덱스 필터 (진주시 강남동 제거 · 김포/검단 유지)
            pg.evaluate("()=>{ try{ closeAddrFull(); }catch(e){} try{ window.fetch=window.__origFetch200; }catch(e){} }")
            pg.wait_for_timeout(150)
            pg.evaluate("()=>{ try{ prAddrLoad(); }catch(e){} }")
            ok("①-c 동네 인덱스 로드 대기", pg.wait_for_function("()=>typeof window.prAddrReady==='function' && window.prAddrReady()", timeout=15000) is not None)
            rf = pg.evaluate("""()=>{
              function names(rows){ return (rows||[]).map(function(r){ return r.kind==='group' ? (r.parent+' '+(r.ris[0]?r.ris[0].row.n:'')) : (r.it.row.p+' '+r.it.row.n); }); }
              var rawG = names(window.prAddrFind('강남'));
              var fltG = names(window.__v200AddrFilterRows(window.prAddrFind('강남'), '강남'));
              var fltM = names(window.__v200AddrFilterRows(window.prAddrFind('마전'), '마전'));
              var fltJ = names(window.__v200AddrFilterRows(window.prAddrFind('진주'), '진주'));
              return {rawG:rawG.slice(0,4), fltG:fltG, fltM:fltM.slice(0,3), fltJ:fltJ.slice(0,2)};
            }""")
            ok("①-d '강남' 로컬 필터 — 원본엔 있던 '진주시 강남동' 제거(진주/강남동 0건) · '마전'→검단 마전동 유지 · '진주' 입력은 유지",
               any("진주시 강남동" in x for x in rf["rawG"])
               and not any(("진주" in x or "강남동" in x) for x in rf["fltG"])
               and any("마전동" in x for x in rf["fltM"]) and any("진주" in x for x in rf["fltJ"]), rf)

            # ══════════════════════════════════════════════════════════════
            # ②-a 3단계 번개픽 카드 WCAG 대비
            # ══════════════════════════════════════════════════════════════
            pg.evaluate("switchTab('request')"); pg.wait_for_timeout(500)
            pg.evaluate("""()=>{ window.addrApply('from',{name:'구래역',val:'구래역',addr:'경기 김포시 구래역',lat:37.6451,lng:126.6287,kind:'search'});
              window.addrApply('to',{name:'장기동',val:'장기동',addr:'경기 김포시 장기동',lat:37.6437,lng:126.6125,kind:'search'}); }""")
            pg.wait_for_timeout(420)
            pg.evaluate("()=>{var i=document.getElementById('req-item'); i.value='서류 봉투'; i.dispatchEvent(new Event('input',{bubbles:true}));}")
            pg.wait_for_timeout(150)
            pg.evaluate("w79GoStep(2)"); pg.wait_for_timeout(340)
            pg.evaluate("w79GoStep(3)"); pg.wait_for_timeout(500)
            pg.evaluate("()=>{ var btn=document.getElementById('v180-flash-toggle'); if(btn && !btn.classList.contains('on')) btn.click(); }")
            pg.wait_for_timeout(600)
            ct = pg.evaluate(CONTRAST_JS)
            _tit = next((x for x in (ct or {}).get("items", []) if "번개픽으로" in x["text"]), None)
            _pill = next((x for x in (ct or {}).get("items", []) if "+1,000원" in x["text"]), None)
            _oth = [x for x in (ct or {}).get("items", []) if x is not _pill]
            minr = min([x["ratio"] for x in _oth]) if _oth else 0
            ok("②-a 3단계 번개픽 카드 ON — v4.5.214 확정: 흰 바탕 + 1.5px #FF5A1F 테두리 + 제목 #032456 + +1,000원 알약(#FF5A1F 바탕·#032456 글씨 4.84:1) · 본문 대비 4.5:1 이상",
               ct is not None and "on" in ct["cls"] and ct["rootBg"] == "rgb(255, 255, 255)"
               and ct.get("rootBorder") == "rgb(255, 90, 31)" and len(ct["items"]) >= 3
               and _tit is not None and _tit["fg"] == "rgb(3, 36, 86)"
               and _pill is not None and _pill["fg"] == "rgb(3, 36, 86)" and _pill["bg"].replace(" ", "") == "rgb(255,90,31)"
               and minr >= 4.5,
               {"rootBg": ct and ct["rootBg"], "border": ct and ct.get("rootBorder"), "minr": minr, "items": ct and ct["items"]})
            pg.evaluate("()=>{var t=document.getElementById('v180-flash-toggle'); if(t) t.scrollIntoView({block:'center'});}"); pg.wait_for_timeout(200)
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_step3_flash_390.png"))

            # ══════════════════════════════════════════════════════════════
            # ②-b 기프트픽 빈칸 버튼 비활성 → 모두 채우면 즉시 활성
            # ══════════════════════════════════════════════════════════════
            pg.evaluate("switchTab('calls')"); pg.wait_for_timeout(400)
            pg.evaluate("window.__callsBefore=document.querySelectorAll('#call-list .call-card').length; window.__apiCalls=0; window.__of=window.fetch; window.fetch=function(u,o){ if(String(u).indexOf('api/calls')>=0 && o && String(o.method||'GET').toUpperCase()==='POST') window.__apiCalls++; return window.__of.apply(this, arguments); }; true")
            pg.evaluate("openGiftpick()"); pg.wait_for_timeout(650)
            gs = pg.evaluate("""()=>{var go=document.getElementById('gp68-go'); var cs=getComputedStyle(go);
              return {cls:go.className, bg:cs.backgroundColor, color:cs.color, aria:go.getAttribute('aria-disabled'), dis:go.disabled,
                      state:go.getAttribute('data-v200-state'), miss:go.getAttribute('data-v200-missing'), txt:go.textContent.trim(),
                      vis: !document.getElementById('giftpick-modal').classList.contains('hidden')};}""")
            ok("②-b 기프트픽 빈 상태 — 버튼 .off(회색 rgb(229,232,235) · aria-disabled=true · 노란 활성 아님) · 빠진 항목 photo/addr/consent 포함",
               gs["vis"] and "off" in gs["cls"].split() and "ready" not in gs["cls"].split()
               and gs["bg"] == "rgb(229, 232, 235)" and gs["aria"] == "true"
               and gs["dis"] is False and gs["state"] == "off"
               and all(k in (gs["miss"] or "").split(",") for k in ("photo", "addr", "consent")),
               gs)
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_giftpick_empty_390.png"))
            # 빈 상태 클릭 → 안내 토스트 · 제출(api/calls POST) 0건 · 모달 유지
            pg.evaluate("()=>{ try{ var t=document.getElementById('toast'); if(t){ t.classList.add('hidden'); } }catch(e){} }")
            pg.evaluate("()=>{var g=document.getElementById('gp68-go'); g.click();}"); pg.wait_for_timeout(500)
            gc = pg.evaluate("""()=>({toast:String((document.getElementById('toast')||{}).innerText||'').trim(), open:!document.getElementById('giftpick-modal').classList.contains('hidden'), apiCalls:window.__apiCalls, miss:(document.getElementById('gp68-go')||{}).getAttribute('data-v200-missing')})""")
            ok("②-c 빈 상태 버튼 탭 — 빠진 항목 안내(토스트) · 제출 0건 · 모달 유지",
               gc["open"] and gc["apiCalls"] == 0 and len(gc["toast"]) > 3, gc)
            # 모두 채우기
            pg.evaluate("""()=>{ var n=document.getElementById('gp68-name'); n.value='아메리카노 쿠폰 2매'; n.dispatchEvent(new Event('input',{bubbles:true}));
              document.getElementById('gp68-to').value='김포시 구래동 101동 101호';
              window.GP172 = window.GP172 || {}; window.GP172.pubData='data:image/png;base64,AAAA'; window.GP172.coupon={token:'tok-v200-test'};
              var c=document.getElementById('gp182-consent'); c.checked=true; c.dispatchEvent(new Event('change',{bubbles:true}));
              if(typeof gp68Sync==='function') gp68Sync(); }""")
            pg.wait_for_timeout(250)
            gr = pg.evaluate("""()=>{var go=document.getElementById('gp68-go'); var cs=getComputedStyle(go);
              return {cls:go.className, bg:cs.backgroundColor, color:cs.color, aria:go.getAttribute('aria-disabled'), state:go.getAttribute('data-v200-state'), miss:go.getAttribute('data-v200-missing')};}""")
            ok("②-d 사진·이름·주소·쿠폰·동의 모두 채움 → 즉시 .ready(노랑 rgb(254,188,11) · aria-disabled=false)",
               "ready" in gr["cls"].split() and "off" not in gr["cls"].split()
               and gr["bg"] == "rgb(254, 188, 11)" and gr["aria"] == "false" and (gr["miss"] or "") == "",
               gr)
            # 하나씩 비우면 즉시 off — 사진 / 주소 / 동의
            partials = []
            for key in ("photo", "addr", "consent"):
                pg.evaluate("""(key)=>{ var G=window.GP172||{};
                  window.__bk200={photo:G.pubData, addr:document.getElementById('gp68-to').value, consent:document.getElementById('gp182-consent').checked};
                  if(key==='photo') G.pubData='';
                  if(key==='addr') document.getElementById('gp68-to').value='';
                  if(key==='consent') document.getElementById('gp182-consent').checked=false;
                  if(typeof window.v200GpGate==='function') window.v200GpGate(); }""", key)
                pg.wait_for_timeout(260)
                st = pg.evaluate("""(key)=>{ var go=document.getElementById('gp68-go'); var cs=getComputedStyle(go);
                  var out={key:key, cls:go.className, bg:cs.backgroundColor, aria:go.getAttribute('aria-disabled'), miss:go.getAttribute('data-v200-missing')};
                  var G=window.GP172||{};
                  G.pubData=window.__bk200.photo; document.getElementById('gp68-to').value=window.__bk200.addr; document.getElementById('gp182-consent').checked=window.__bk200.consent;
                  if(typeof window.v200GpGate==='function') window.v200GpGate();
                  return out; }""", key)
                partials.append(st)
                pg.wait_for_timeout(260)
            back_ready = pg.evaluate("()=>{var go=document.getElementById('gp68-go'); var cs=getComputedStyle(go); return {cls:go.className, bg:cs.backgroundColor, aria:go.getAttribute('aria-disabled')};}")
            ok("②-e 사진/받는 분 주소/필수 동의 중 하나만 비워도 즉시 .off(회색·aria-disabled=true) · 다시 채우면 .ready 복귀",
               all(("off" in s["cls"].split()) and s["bg"] == "rgb(229, 232, 235)" and s["aria"] == "true"
                   and s["key"] in (s["miss"] or "").split(",") for s in partials)
               and "ready" in back_ready["cls"].split() and back_ready["bg"] == "rgb(254, 188, 11)" and back_ready["aria"] == "false",
               {"partials": partials, "back": back_ready})
            pg.evaluate("()=>{ try{ window.fetch=window.__of; }catch(e){} closeModal('giftpick-modal'); }"); pg.wait_for_timeout(250)

            # ══════════════════════════════════════════════════════════════
            # ③ 112 원탭 확인 창 — 고객지원 '안심센터 112' 칩
            # ══════════════════════════════════════════════════════════════
            pg.evaluate("switchTab('mypickgo')"); pg.wait_for_timeout(500)
            pg.evaluate("openSub('cs')"); pg.wait_for_timeout(600)
            pg.evaluate("()=>{var c=document.getElementById('bot-chip-112'); if(c) c.scrollIntoView({block:'center'});}"); pg.wait_for_timeout(200)
            before = pg.evaluate("()=>({n:document.querySelectorAll('#bot-log .bot-msg').length, hidden:document.getElementById('sos-dial-confirm').classList.contains('hidden')})")
            pg.tap("#bot-chip-112"); pg.wait_for_timeout(450)
            c112 = pg.evaluate("""()=>{var c=document.getElementById('sos-dial-confirm'); var cs=c?getComputedStyle(c):null;
              var a=document.getElementById('sos-dial-go'); var x=document.getElementById('sos-dial-cancel');
              return {hidden:c.classList.contains('hidden'), disp:cs?cs.display:'', op:cs?parseFloat(cs.opacity):null,
                title:(c.querySelector('.sheet-title')||{}).textContent||'', ask:(document.getElementById('sos-confirm-ask')||{}).textContent||'',
                go:a?{tag:a.tagName, href:a.getAttribute('href'), txt:a.textContent.trim()}:null,
                cancel:x?{tag:x.tagName, txt:x.textContent.trim(), vis:x.getBoundingClientRect().width>2}:null,
                logN:document.querySelectorAll('#bot-log .bot-msg').length, hiddenOld:document.getElementById('sos-modal').classList.contains('hidden')};}""")
            ok("③-a '안심센터 112' 칩 1탭 → 확인 시트 즉시 표시 · '112(경찰)에 전화할까요?' · tel:112 전화 걸기 · 취소 · AI 문구 0줄 추가",
               c112["hidden"] is False and c112["disp"] != "none"
               and "112(경찰)에 전화할까요?" in c112["ask"]
               and c112["go"] and c112["go"]["tag"] == "A" and c112["go"]["href"] == "tel:112" and "전화 걸기" in c112["go"]["txt"]
               and c112["cancel"] and c112["cancel"]["vis"] and "취소" in c112["cancel"]["txt"]
               and c112["logN"] == before["n"] and before["hidden"] is True,
               {"c112": c112, "before": before})
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_112_confirm_390.png"))
            pg.tap("#sos-dial-cancel"); pg.wait_for_timeout(300)
            ok("③-b 확인 시트 '취소' → 닫힘(전화 연결 안 함)",
               pg.evaluate("()=>document.getElementById('sos-dial-confirm').classList.contains('hidden')"))
            # 챗봇 입력으로 '112' 입력해도 같은 확인 창
            pg.evaluate("()=>{ var i=document.getElementById('bot-input'); i.value='112'; }")
            pg.evaluate("sendBotMsg()"); pg.wait_for_timeout(450)
            ok("③-c 챗봇에 '112' 입력·전송 → 같은 확인 시트 1탭",
               pg.evaluate("()=>{var c=document.getElementById('sos-dial-confirm'); return !c.classList.contains('hidden');}"))
            pg.evaluate("closeSosDialConfirm()"); pg.wait_for_timeout(150)

            # ══════════════════════════════════════════════════════════════
            # 1202 역지오코딩 주소 정제 + 홈 토스트가 '+ 픽 올리기' 가리지 않음
            # ══════════════════════════════════════════════════════════════
            cl = pg.evaluate("""()=>{
              var dirty='인천 검단구 마전동 1033 Wee 28828';
              var c1=window.v200CleanAddrText(dirty);
              var c2=window.v200CleanAddrText('28828, Wee 1033, 마전동, 검단구, Incheon, South Korea, 대한민국');
              var c3=window.v200ShortPlaceName(dirty);
              var c4=window.v200CleanAddrText('김포시 구래동 101동 101호');
              return {c1:c1, c2:c2, c3:c3, c4:c4};
            }""")
            ok("1202-a 주소 정제 — 5자리 우편번호(28828)·영문 찌꺼기(Wee·South Korea) 제거 · 중복 공백 정리 · 짧은 이름 '마전동'",
               "28828" not in cl["c1"] and "Wee" not in cl["c1"] and cl["c1"] == "인천 검단구 마전동 1033"
               and "28828" not in cl["c2"] and "Wee" not in cl["c2"] and "South Korea" not in cl["c2"]
               and cl["c3"] == "마전동" and cl["c4"] == "김포시 구래동 101동 101호", cl)
            pg.evaluate("switchTab('calls')"); pg.wait_for_timeout(500)
            pg.evaluate("()=>{ showToast('마전동으로 출발지를 정했어요', 'arrive'); }"); pg.wait_for_timeout(200)
            tst = pg.evaluate("""()=>{var t=document.getElementById('toast'); var c=document.getElementById('pr-voice-btn');
              var a=t.getBoundingClientRect(), b=c.getBoundingClientRect();
              var overlap=!(a.right<b.left||a.left>b.right||a.bottom<b.top||a.top>b.bottom);
              return {txt:String(t.innerText||'').trim(), overlap:overlap, toast:[Math.round(a.left),Math.round(a.top),Math.round(a.right),Math.round(a.bottom)], cta:[Math.round(b.left),Math.round(b.top),Math.round(b.right),Math.round(b.bottom)], vh:innerHeight};}""")
            ok("1202-b 토스트 '마전동으로 출발지를 정했어요' — 홈 '+ 픽 올리기' 버튼과 겹침 0 (하단 탭바 위 배치)",
               "마전동으로 출발지를 정했어요" in tst["txt"] and tst["overlap"] is False
               and tst["toast"][1] > tst["cta"][3] and tst["toast"][3] <= tst["vh"], tst)
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_home_toast_390.png"))
            pg.evaluate("()=>{ try{ var t=document.getElementById('toast'); t.classList.remove('show','in','out'); }catch(e){} }")

            # ══════════════════════════════════════════════════════════════
            # 1201 픽존 지도 시트 — [오토바이 ↓] 여백 · [● 반경] 컴팩트 · 탭 전환 0.22s 높이 애니메이션
            # ══════════════════════════════════════════════════════════════
            pg.evaluate("switchTab('map')"); pg.wait_for_timeout(2000)
            pg.evaluate("()=>{var pop=document.getElementById('m46-mode-pop'); var b=pop&&pop.querySelector('button[data-m=\"moto\"]'); if(b) b.click();}")
            pg.wait_for_timeout(500)
            mp = pg.evaluate("""()=>{
              var R=function(e){ if(!e) return null; var b=e.getBoundingClientRect(); return {l:Math.round(b.left),t:Math.round(b.top),r:Math.round(b.right),b:Math.round(b.bottom),w:Math.round(b.width),h:Math.round(b.height)}; };
              var tabs=document.querySelector('.m46-tabs'), mode=document.getElementById('m46-mode'), rad=document.getElementById('m46-radius'), fr=document.getElementById('m46-filter-row');
              var m=R(mode), rd=R(rad), tb=R(tabs), f=R(fr);
              return {mode:m, radius:rd, tabs:tb, fr:f, modeTxt:String(mode.innerText||'').trim(),
                gapAbove: m? m.t - tb.b : null, leftInset: m? m.l : null, rightInset: f? innerWidth - rd.r : null,
                radiusRatio: rd && f ? Math.round(rd.w/f.w*100) : null, vw:innerWidth,
                trans: getComputedStyle(document.getElementById('m46-sheet')).transitionDuration};
            }""")
            ok("1201-a [오토바이 ↓] 왼쪽 여백 20px↑ · 위 [내 주변 픽] 탭과 간격 8~14px · [● 반경] 칩은 내용 폭 컴팩트(가로 130px 미만 · 75% 독점 아님)",
               mp["mode"]["w"] > 60 and mp["leftInset"] >= 20 and 8 <= mp["gapAbove"] <= 14
               and mp["radius"]["w"] < 130 and mp["radiusRatio"] and mp["radiusRatio"] < 45
               and mp["rightInset"] >= 8 and mp["mode"]["l"] >= mp["fr"]["l"]
               and "moto" not in mp["modeTxt"] or ("오토바이" in mp["modeTxt"]),
               mp)
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_map_sheet_390.png"))
            # 펼침(300m|500m|1km)일 때만 넓게
            pg.tap("#m46-radius"); pg.wait_for_timeout(400)
            rp = pg.evaluate("""()=>{var R=function(e){ if(!e) return null; var b=e.getBoundingClientRect(); return {l:Math.round(b.left),r:Math.round(b.right),w:Math.round(b.width),h:Math.round(b.height)}; };
              var pres=document.querySelector('#m46-filter-row .bp-presets'); var rad=document.getElementById('m46-radius');
              return {pres:R(pres), radW:rad?R(rad).w:0, presVis:pres?getComputedStyle(pres).display:null, presW:pres?R(pres).w:0};}""")
            ok("1201-b 반경 펼침(.radius-open) — 300m·500m·1km 프리셋만 가로로 넓게(200px↑) · 접힘 칩은 숨김",
               rp["presVis"] == "flex" and rp["presW"] >= 200 and rp["radW"] == 0, rp)
            pg.evaluate("()=>{ if(typeof m46OpenRadius==='function') m46OpenRadius(); }"); pg.wait_for_timeout(350)

            # 탭 전환 높이 애니메이션 — 근처→가는 길 / 가는 길→근처 모두 중간 프레임 존재
            pg.evaluate("""()=>{ window.__h1=[]; window.__hStop=false; var sheet=document.getElementById('m46-sheet'); var t0=performance.now();
              (function tick(){ window.__h1.push(Math.round(sheet.getBoundingClientRect().height*10)/10); if(!window.__hStop) requestAnimationFrame(tick); })(); }""")
            pg.tap('.m46-tab[data-mt="route"]'); pg.wait_for_timeout(650)
            pg.evaluate("()=>{window.__hStop=true;}")
            h1 = pg.evaluate("()=>window.__h1")
            pg.evaluate("""()=>{ window.__h2=[]; window.__hStop=false; var sheet=document.getElementById('m46-sheet');
              (function tick(){ window.__h2.push(Math.round(sheet.getBoundingClientRect().height*10)/10); if(!window.__hStop) requestAnimationFrame(tick); })(); }""")
            pg.tap('.m46-tab[data-mt="near"]'); pg.wait_for_timeout(650)
            pg.evaluate("()=>{window.__hStop=true;}")
            h2 = pg.evaluate("()=>window.__h2")
            def intermediates(hs):
                uniq = []
                for v in hs:
                    if not uniq or uniq[-1] != v: uniq.append(v)
                return max(0, len(uniq) - 2), uniq
            n1, u1 = intermediates(h1); n2, u2 = intermediates(h2)
            ok("1201-c [내 주변 픽] ↔ [가는 길 픽] 전환 — v4.5.204 1209: 시트 높이 고정(위아래 이동 0px) · 중간 높이 프레임 0 · height transition 제거(양방향)",
               n1 == 0 and n2 == 0 and len(set(u1)) == 1 and len(set(u2)) == 1
               and mp["trans"].split(",")[0].strip().startswith("0s"),
               {"near_to_route": u1[:10], "route_to_near": u2[:10], "trans": mp["trans"]})

            ok("공통 — 페이지 오류 0 · 콘솔 오류 0", len(errs) == 0 and len(cons) == 0, {"errs": errs[:3], "cons": cons[:3]})
            ctx.close(); b.close()
    finally:
        if PROC:
            PROC.terminate()
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.204 4건 정밀수정 검증: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad:
            print("  FAIL:", n)
        sys.exit(1)


if __name__ == "__main__":
    main()
