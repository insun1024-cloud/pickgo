#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.226 영구 가드 — 대기업 마감(중소앱 티 제거 + 대기업 1:1 비교)

검증 축:
  01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 · /v226.js/css · sw v226 · preflight/scope
  02 1단계 무테두리 면 분리 CSS — 경로 카드 rgba(15,23,42,0.06) r20 · 구분선 #F0F2F5 · 상세주소 #F6F7F9 r14 · 자주 맡기는 일 박스 0 + 칩 #F4F5F7 r14
  03 1단계 문구 다이어트 — '누르면 물건 예시' 제거 · '즉시 파기' · '정하면 요금이 확정돼요' 숨김 · 요금 3줄 #F0F2F5
  04 3단계 배지 윗줄 CSS — .v85-tb-top grid · 배지 row1 col2 · 금액 row2 · 반올림 normal · 심부름비 카드 #F6F7F9 무테두리
  05 서버 — /healthz 4.5.226 · /sw.js v226 · /v226.js/css 200 · 구 /v224.js 404 · 홈 버스터
  06~ [390×844] 1단계 빈/채움 실측 — 카드 148~156px · 레일 0 · 44px 터치 · 상세주소/칩 무테두리 · '즉시 파기' · 요금 3줄 · 최근 보낸 곳 미잘림 · 스왑 보존
  10~ [390×844] 3단계 동 중심 기준 — 배지 윗줄 · 어떤 금액(최소~100,000원)에서도 겹침 0px · 다크 카드 위계 · 거리 1줄 · 안내 4군데 · 법정 고지 유지
  16~ [390×844] 3단계 심부름비 카드 — border 0 · #F6F7F9 r20 · 추천 스트립 부착
  18~ [360] 가로 넘침 0 · pageerror 0
실행: python3 tools/test_v226_guards.py
"""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
for _d in ("/workspace/.tmp/playlibs/usr/lib/x86_64-linux-gnu", "/workspace/build/syslibs/usr/lib/x86_64-linux-gnu"):
    if os.path.isdir(_d) and _d not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = _d + ":" + os.environ.get("LD_LIBRARY_PATH", "")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
RESULTS = []; PROC = None; MEASURE = {}
os.environ.setdefault("SENTRY_DSN", ""); os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.setdefault("PICKGO_SESSION_SECRET", "v226-guard-local-secret")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)
sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
URLQ = "/?v=45226&b=1&k=226&r=2"
UA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
OUT = "/workspace/work/v45226_local"
try: os.makedirs(OUT, exist_ok=True)
except Exception: pass


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:800]) if (detail is not None and not cond) else ""), flush=True)


def src(rel): return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def static_checks():
    js, html, appsrc = src("static/app.v45204.js"), src("templates/index.html"), src("app.py")
    vj, vc = src("static/v226.data"), src("static/v226c.data")
    v224j, v224c = src("static/v224.data"), src("static/v224c.data")
    pf, sc = src("tools/preflight.sh"), src("tools/scope.txt")
    block_c = vc[vc.index("/* ═══ v4.5.225"):]
    block_j = vj[vj.index("/* ═══ v4.5.225"):]

    ok("01 버전·캐시 범프 — APP_VERSION 4.5.226 · ?v=45226&b=1&k=226&r=2 ×3 · /v226.js 로더 · sw v226 · v225c는 v224c 접두사 보존",
       pickrun.APP_VERSION == "4.5.226" and 'APP_VERSION = "4.5.226"' in appsrc
       and html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2 and "k=224" not in html
       and 'window.APP_VERSION || "4.5.226"' in js and 's.src="/v226.js?v=45226&b=1&k=226&r=2"' in js
       and 'CACHE_NAME = "pickrun-shell-v226"' in appsrc and '@app.get("/v226.js")' in appsrc and '@app.get("/v226.css")' in appsrc
       and '@app.get("/v224.js")' not in appsrc
       and "/v226.css?v=45226&b=1&k=226&r=2" in vj and "window.__v225 = true" in vj and "window.__v224 = true" in vj
       and "test_v226_guards" in pf and "tools/test_v226_guards.py" in sc
       and "static/v226.data" in sc and "static/v226c.data" in sc
       and vc.startswith(v224c.rstrip("\n"))
       and vj.replace("/v226.css?v=45226&b=1&k=226&r=2", "/v224.css?v=45224&b=1&k=224&r=2", 1).startswith(v224j.rstrip("\n")),
       "버전/등록")

    ok("02 1단계 무테두리 면 분리 CSS — 경로 카드 rgba(15,23,42,0.06) r20 · 구분선 #F0F2F5 · 상세주소 #F6F7F9 r14 border 0 · 자주 맡기는 일 박스 border 0 + 칩 #F4F5F7 r14 border 0",
       "html body #tab-request #w79-step1 #v195-s1{border:1px solid rgba(15,23,42,0.06) !important;border-radius:20px !important;box-shadow:0 2px 10px rgba(15,23,42,0.04) !important}" in block_c
       and "#v195-s1 .v223-divider::before{background:#F0F2F5 !important}" in block_c
       and "#v195-s1 .v195-detail input{border-top-color:#F0F2F5 !important}" in block_c
       and "#v198-s1-more{margin:8px 16px 0 !important;border:0 !important;border-radius:14px !important;background:#F6F7F9 !important" in block_c
       and "#v198-use-box{margin:12px 16px 0 !important;padding:0 !important;border:0 !important;border-radius:0 !important;background:transparent !important;box-shadow:none !important}" in block_c
       and "html body #tab-request #w79-step1 #v198-use-box .v198-use{height:48px !important;min-height:48px !important;margin:0 !important;padding:6px 10px !important;border:0 !important;border-radius:14px !important;background:#F4F5F7 !important;box-shadow:none !important}" in block_c
       and "html body #tab-request #w79-step1 #v198-use-box .v198-use.on{background:#FFFFFF !important;box-shadow:inset 0 0 0 1.5px #032456 !important}" in block_c, "step1 css")

    ok("03 1단계 문구 다이어트 — '누르면 물건 예시가 채워져요' 0(HTML·JS) · '즉시 파기' 축소 · '요금이 확정돼요' 숨김 · 요금 3줄 #F0F2F5 1px 구분선",
       "누르면 물건 예시가 채워져요" not in html
       and '<div class="v198-use-head"><h2 id="v198-use-h">자주 맡기는 일</h2></div>' in html
       and "note.textContent !== \"즉시 파기\"" in block_j and "window.__v225 = true" in vj and "diet225" in block_j
       and "#v195-fee-note{display:none !important}" in block_c
       and "#v193-fee{margin:12px 16px 0 !important;padding:0 !important;border:0 !important;border-top:1px solid #F0F2F5 !important;border-radius:0 !important;background:transparent !important}" in block_c
       and "#v193-fee .v193-frow{min-height:36px !important;padding:0 2px !important;border-top:1px solid #F0F2F5 !important}" in block_c
       and "#v193-fee .v193-frow:first-child{border-top:0 !important}" in block_c, "copy diet")

    ok("04 3단계 CSS — 배지 윗줄 grid(row1 col2) · 금액 row2 · 반올림 normal 11px · 안내 1줄 nowrap · 심부름비 카드 #F6F7F9 r20 border 0 · 추천 스트립 #ECEFF2",
       "#v85-total-box .v85-tb-top{display:grid !important;grid-template-columns:auto auto !important" in block_c
       and ".v85-tb-top > .v217-dong-badge{grid-column:2 !important;grid-row:1 !important" in block_c
       and ".v85-tb-top > b#v85-total-pay{grid-column:1 / span 2 !important;grid-row:2 !important" in block_c
       and ".v85-tb-sub .v85-tb-round{display:inline !important;margin-left:4px !important;font-style:normal !important;font-size:11px !important" in block_c
       and ".v579-paynote b{white-space:nowrap !important" in block_c
       and "html body #tab-request #w79-step3 .price-field > .amount-card{border:0 !important;border-radius:20px 20px 0 0 !important;background:#F6F7F9 !important;box-shadow:none !important}" in block_c
       and "html body #tab-request #w79-step3 #reco-fee{border:0 !important;border-top:1px solid #ECEFF2 !important;border-radius:0 0 20px 20px !important;background:#F6F7F9 !important}" in block_c, "step3 css")

    ok("05 3단계 문구 정규식 JS — '예상 약 N분(도보 기준 참고)' → '도보 약 N분' · '심부름비 최소' → '최소' · '~ 추천 N원' 제거",
       'replace(/예상\\s*약\\s*(\\d+분)\\s*\\(도보 기준 참고\\)/, "도보 약 $1")' in block_j
       and '.replace(/심부름비 최소\\s*/, "최소 ")' in block_j
       and '.replace(/\\s*~\\s*추천\\s*[\\d,]+원\\s*$/, "")' in block_j, "paynote js")
    ok("05b 검수 회신 CSS/JS — [P2-1] 토스트 h36·v225-toast-on 여백 26px · [P2-2] 680/660/620 미디어(아트·부제·키커·리스트 헤더 숨김) · [P2-3] 히어로 .v225-hp-num 30/800 #FFFFFF tabular · [P3-1] reco-fee-why 앞 구분점 제거",
       "html body.req-on.v224-step1 #toast.toast, html body.req-on.v224-step1 .toast{min-height:36px !important;height:36px !important" in block_c
       and "html body.req-on.v224-step1.v225-toast-on #w79-step1{padding-top:26px !important}" in block_c
       and "@media (max-height:680px)" in block_c and ".v220-empty-art{display:none !important}" in block_c and ".v220-empty-next{display:none !important}" in block_c
       and "@media (max-height:660px)" in block_c and ".v220-empty-kicker{display:none !important}" in block_c
       and "@media (max-height:620px)" in block_c and "html body #tab-calls .list-tools{display:none !important}" in block_c
       and ".v219-hero-price .v225-hp-num{font-size:30px !important;font-weight:800 !important;line-height:1.02 !important;letter-spacing:-0.035em !important;color:#FFFFFF !important;font-variant-numeric:tabular-nums !important" in block_c
       and ".v219-hero-price .v225-hp-sub{display:block !important;margin-top:1px !important;font-size:12.5px !important;font-weight:600 !important" in block_c
       and "#reco-fee-why::before{content:\" · \";font-weight:inherit;color:inherit;white-space:pre}" in block_c and "v225-toast-on" in block_j and "v225-hp-num" in block_j and "v225-hp-sub" in block_j and 'replace(/^\\s*·\\s*/, "")' in block_j, "steering static")


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ); env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr225-guard-"); env["PORT"] = str(port)
    env["SENTRY_DSN"] = ""; env["PICKRUN_BETA_TRIAL_OK"] = "1"; env.pop("CLARITY_PROJECT_ID", None)
    PROC = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/healthz", timeout=2).read(); return base
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("local server boot failed")


def server_checks(base):
    import requests
    r = requests.get(base + "/healthz", timeout=10)
    ok("06 /healthz — version 4.5.226 · no-store", r.json().get("version") == "4.5.226" and r.headers.get("Cache-Control") == "no-store")
    sw = requests.get(base + "/sw.js", timeout=10).text
    rj = requests.get(base + "/v226.js?v=45226&b=1&k=226&r=2", timeout=10)
    rc = requests.get(base + "/v226.css?v=45226&b=1&k=226&r=2", timeout=10)
    r_old = requests.get(base + "/v224.js", timeout=10)
    ok("07 /sw.js pickrun-shell-v226 · /v226.js 200(__v225·__v224·__v223) · /v226.css 200(v226 블록·#F4F5F7) · 구 /v224.js 404 · no-store",
       "pickrun-shell-v226" in sw and "pickrun-shell-v224" not in sw
       and rj.status_code == 200 and "window.__v225 = true" in rj.text and "window.__v224 = true" in rj.text and "window.__v223 = true" in rj.text and rj.headers.get("Cache-Control") == "no-store"
       and rc.status_code == 200 and "#F4F5F7 !important" in rc.text and "/* ═══ v4.5.226" in rc.text and rc.headers.get("Cache-Control") == "no-store"
       and r_old.status_code == 404, (rj.status_code, rc.status_code, r_old.status_code))
    idx = requests.get(base + URLQ, timeout=10).text
    ok("08 홈 HTML — 버스터 ?v=45226&b=1&k=226&r=2 ×3 · '누르면 물건 예시' 0 · 자주 맡기는 일 제목만",
       idx.count("?v=45226&b=1&k=226&r=2") >= 3 and "k=224" not in idx
       and "누르면 물건 예시가 채워져요" not in idx and "자주 맡기는 일</h2></div>" in idx)


FLAGS_JS = ("()=>{try{localStorage.setItem('pickrun_onboard_v152_done','1');localStorage.setItem('pickrun_loc_preperm_v152_done','1');"
            "localStorage.setItem('pickrun_splash','1');sessionStorage.setItem('pickrun_splash','1');"
            "localStorage.removeItem('pickgo_route');localStorage.removeItem('pickrun_geo_cache');localStorage.removeItem('pickrun_last_geo');"
            "localStorage.removeItem('pickrun_from_lock217');localStorage.removeItem('prRadiusTouched');localStorage.removeItem('pickrun_radius219');"
            "Object.keys(localStorage).forEach(function(k){if(k.indexOf('pickrun_req_draft_v128')===0)localStorage.removeItem(k);});"
            "localStorage.removeItem('pickrun_draft_v180');}catch(e){}}")


def new_mobile(b, base, w=390, h=844, dpr=2, geo=True):
    kw = dict(viewport={"width": w, "height": h}, device_scale_factor=dpr, is_mobile=True, has_touch=True,
              locale="ko-KR", user_agent=UA, service_workers="block")
    if geo:
        kw["geolocation"] = {"latitude": 37.6208, "longitude": 126.7203}; kw["permissions"] = ["geolocation"]
    ctx = b.new_context(**kw)
    return ctx, ctx.new_page()


def boot_clean(pg, base):
    pg.goto(base + URLQ, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(700)
    pg.evaluate(FLAGS_JS)
    pg.reload(wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(3300)


def open_step1(pg):
    pg.click("#tab-center74"); pg.wait_for_timeout(750)
    pg.click("#v589-start .v589-big:not(.v589-scan):not(.v589-gift)"); pg.wait_for_timeout(1500)


def hide_toast(pg):
    try:
        pg.evaluate("()=>{try{var t=document.getElementById('toast'); if(t){t.classList.remove('show','on'); t.style.display='none';}}catch(e){}}")
    except Exception:
        pass


def real_pick(pg, which, qtext, row_index=0):
    pg.click("#req-" + which); pg.wait_for_timeout(750)
    pg.fill("#af75-q", ""); pg.wait_for_timeout(100)
    pg.keyboard.type(qtext, delay=14); pg.wait_for_timeout(1150)
    rows = pg.evaluate("()=>[...document.querySelectorAll('#af75-list .af75-row')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
    if not rows:
        return []
    pg.click("#af75-list .af75-row >> nth=%d" % row_index); pg.wait_for_timeout(420)
    pg.click("#v591-cb-go"); pg.wait_for_timeout(1500)
    return rows


S1_JS = r"""()=>{
  function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top*10)/10,b:Math.round(b.bottom*10)/10,l:Math.round(b.left*10)/10,r:Math.round(b.right*10)/10,w:Math.round(b.width*10)/10,h:Math.round(b.height*10)/10};}
  function S(e,pseudo){if(!e)return null;var c=getComputedStyle(e,pseudo);return {fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,disp:c.display,bd:c.borderTopWidth+' '+c.borderTopColor,bt:c.borderTopWidth,bb:c.borderBottomWidth,br:c.borderRadius,sh:c.boxShadow,ws:c.whiteSpace,w:c.width,h:c.height};}
  var card=document.getElementById('v195-s1'), cap=document.getElementById('v180-cap-top');
  var line=card.querySelector('.v223-rail-line'), fd=card.querySelector('.v195-dot.from'), td=card.querySelector('.v195-dot.to');
  var lr=line.getBoundingClientRect(), fr=fd.getBoundingClientRect(), tr=td.getBoundingClientRect();
  var fcy=fr.top+fr.height/2, tcy=tr.top+tr.height/2;
  var railErr=Math.max(Math.abs(lr.top-fcy),Math.abs((lr.top+lr.height)-tcy));
  var aim=card.querySelector('.rt66-aim.v195-aim'), swap=card.querySelector('.v195-swap');
  var div=card.querySelector('.v223-divider');
  var more=document.getElementById('v198-s1-more'), sum=more?more.querySelector('summary'):null;
  var box=document.getElementById('v198-use-box'), head=box?box.querySelector('.v198-use-head'):null;
  var chips=[].slice.call(document.querySelectorAll('#w79-step1 .v198-use'));
  var pen=document.querySelector('.v195-paste-note'), pbtn=document.querySelector('.v188-paste-btn');
  var prow=document.querySelector('.v188-paste-row');
  var fn=document.getElementById('v195-fee-note'), fee=document.getElementById('v193-fee');
  var frows=[].slice.call(document.querySelectorAll('#v193-fee .v193-frow'));
  var recb=[].map.call(document.querySelectorAll('#tab-request *'), function(e){return e.children.length===0 && /최근 보낸 곳/.test(e.textContent||'') ? R(e) : null;}).filter(Boolean)[0];
  var bar=document.getElementById('req-bar'), places=document.getElementById('v195-places');
  return {card:R(card), cardS:S(card), cardRoute:card.classList.contains('v223-route'),
    railErr:railErr, aimBefore:S(aim,'::before'), aimR:R(aim), aimS:S(aim), swapBefore:S(swap,'::before'), swapR:R(swap), swapS:S(swap),
    divBefore:S(div,'::before'), cap:S(cap), capR:R(cap),
    more:R(more), moreS:S(more), sumR:R(sum), sumS:S(sum), sumTxt:sum?String(sum.textContent||'').replace(/\s+/g,' ').trim():null,
    box:R(box), boxS:S(box), headTxt:head?String(head.textContent||'').replace(/\s+/g,' ').trim():null,
    chips:chips.map(function(c){var ic=c.querySelector('.v198-use-ic'); return {r:R(c), s:S(c), icBg:getComputedStyle(ic).backgroundColor, icCol:getComputedStyle(ic).color, txt:String(c.textContent||'').trim(), on:c.classList.contains('on')};}),
    penTxt:pen?String(pen.textContent||''):null, penS:S(pen), penR:R(pen), pbtnR:R(pbtn), prowR:R(prow),
    fnDisp:fn?getComputedStyle(fn).display:null, fee:R(fee), feeS:S(fee),
    frows:frows.map(function(r){return {r:R(r), bt:getComputedStyle(r).borderTopWidth+' '+getComputedStyle(r).borderTopColor, txt:String(r.innerText||'').replace(/\s+/g,' ').trim()};}),
    recb:recb, bar:R(bar), places:R(places), placesPadB:places?getComputedStyle(places).paddingBottom:null,
    sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth,
    v226:!!window.__v225, st225:window.__v225State?window.__v225State():null};
}"""

S3_JS = r"""()=>{
  function R(e){if(!e)return null;var b=e.getBoundingClientRect();return {t:Math.round(b.top*10)/10,b:Math.round(b.bottom*10)/10,l:Math.round(b.left*10)/10,r:Math.round(b.right*10)/10,w:Math.round(b.width*10)/10,h:Math.round(b.height*10)/10};}
  function S(e,pseudo){if(!e)return null;var c=getComputedStyle(e,pseudo);return {fs:c.fontSize,fw:c.fontWeight,col:c.color,bg:c.backgroundColor,disp:c.display,bd:c.borderTopWidth+' '+c.borderTopColor,bt:c.borderTopWidth,bb:c.borderBottomWidth,btr:c.borderTopRightRadius,br:c.borderRadius,sh:c.boxShadow,ws:c.whiteSpace,fsy:c.fontStyle,lh:c.lineHeight,txt:String(e.textContent||'').replace(/\s+/g,' ').trim()};}
  var box=document.getElementById('v85-total-box'), top=box.querySelector('.v85-tb-top');
  var lab=top.querySelector('span'), pay=document.getElementById('v85-total-pay'), badge=document.getElementById('v217-dong-total');
  var sub=box.querySelector('.v85-tb-sub'), brk=document.getElementById('v85-total-break'), net=document.getElementById('v85-total-net');
  var round=box.querySelector('.v85-tb-round'), info=document.getElementById('v85-tb-info');
  var pn=document.querySelector('#w79-step3 .v579-paynote'), pnt=document.getElementById('v579-paynote-t'), pns=document.getElementById('v579-paynote-s');
  var amt=document.querySelector('#w79-step3 .amount-card'), reco=document.getElementById('reco-fee');
  var legal=document.getElementById('v181-paynote'), minwhy=document.getElementById('v87-minwhy'), guard=document.getElementById('fee-guard');
  return {box:R(box), boxS:S(box), top:R(top), topS:S(top), lab:R(lab), labS:S(lab), pay:R(pay), payS:S(pay), payPre:getComputedStyle(pay,'::before').content,
    badge:badge?{r:R(badge), s:S(badge), hidden:badge.hidden, disp:getComputedStyle(badge).display}:null,
    sub:R(sub), subS:S(sub), brk:R(brk), brkS:S(brk), net:R(net), netS:S(net), round:R(round), roundS:S(round), info:R(info), infoS:S(info),
    pn:R(pn), pnS:S(pn), pnt:R(pnt), pntS:S(pnt), pns:R(pns), pnsS:S(pns),
    amt:R(amt), amtS:S(amt), reco:R(reco), recoS:S(reco),
    legal:{r:R(legal), s:S(legal)}, minwhy:{r:R(minwhy), s:S(minwhy)}, guard:{r:R(guard), s:S(guard), disp:getComputedStyle(guard).display},
    dongOn:document.body.classList.contains('v217-dong-on'),
    sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth,
    v226:!!window.__v225, st225:window.__v225State?window.__v225State():null};
}"""


def overlap(a, b):
    if not a or not b:
        return 0
    x = min(a["r"], b["r"]) - max(a["l"], b["l"])
    y = min(a["b"], b["b"]) - max(a["t"], b["t"])
    return max(0, x) * max(0, y)


def browser_checks(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox", "--use-gl=swiftshader"])
        ctx, pg = new_mobile(b, base); errs = []
        pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:260]))
        pg.on("console", lambda m: errs.append("CONSOLE:" + m.text[:200]) if m.type == "error" else None)
        boot_clean(pg, base)
        open_step1(pg)
        hide_toast(pg); pg.wait_for_timeout(250)
        d = pg.evaluate(S1_JS); MEASURE["step1_empty"] = d
        c = d["cardS"]

        ok("09 [390] 1단계 경로 카드 — 흰 바탕 · 1px rgba(15,23,42,0.06) · r20 · 미세 그림자 · v223-route · 높이 148~156px(실측 %s) · 레일 오차 %.2fpx" % (d["card"]["h"], d["railErr"]),
           d["v226"] and d["cardRoute"] and c["bg"] == "rgb(255, 255, 255)" and c["bd"] == "1px rgba(15, 23, 42, 0.06)"
           and c["br"] == "20px" and "rgba(15, 23, 42, 0.04) 0px 2px 10px" in c["sh"]
           and 148 <= d["card"]["h"] <= 156 and d["railErr"] <= 0.5
           and d["divBefore"]["bg"] == "rgb(240, 242, 245)" and d["divBefore"]["h"] == "1px",
           {"card": d["card"], "s": c, "div": d["divBefore"], "railErr": d["railErr"]})
        ok("10 [390] 나침반 ::before 44×44 · 바꾸기 ::before 높이 36(v4.5.226 히트 분리) · 캡처 배너 #F2F3F6 r14 h58 · 카드와 전체폭 일치(358)",
           d["aimBefore"]["w"] == "44px" and d["aimBefore"]["h"] == "44px"
           and float(str(d["swapBefore"]["h"]).replace("px", "")) == 36
           and d["cap"]["bg"] == "rgb(242, 243, 246)" and d["cap"]["br"] == "14px" and d["capR"]["h"] == 58
           and d["capR"]["w"] == d["card"]["w"] and d["card"]["w"] == 358,
           {"aim": d["aimBefore"], "swap": d["swapBefore"], "cap": d["cap"]})
        m = d["moreS"]
        ok("11 [390] '상세주소 · 전달 방법' 무테두리 연회색 면 — border 0 · #F6F7F9 · r14 · 라벨 #181A1F 13.5/700 · 한 줄 46px",
           m["bt"] == "0px" and m["bg"] == "rgb(246, 247, 249)" and m["br"] == "14px"
           and d["sumS"]["fs"] == "13.5px" and d["sumS"]["fw"] == "700" and d["sumS"]["col"] == "rgb(24, 26, 31)"
           and d["sumR"]["h"] == 46 and "상세주소 · 전달 방법" in (d["sumTxt"] or ""),
           {"more": d["moreS"], "sum": d["sumS"], "r": d["sumR"]})
        bx = d["boxS"]
        ok("12 [390] '자주 맡기는 일' 큰 박스 테두리 0 — bg 투명 · border 0 · shadow none · 제목 15/800 · 부제 문구 0(제목만)",
           bx["bt"] == "0px" and bx["bg"] == "rgba(0, 0, 0, 0)" and bx["sh"] == "none"
           and d["headTxt"] == "자주 맡기는 일",
           {"box": bx, "head": d["headTxt"]})
        ch = d["chips"]
        ok("13 [390] 자주 맡기는 일 칩 4개 — border 0 · #F4F5F7 · r14 · h48 · 라벨 순서 유지 · 아이콘 상자 투명/차콜",
           len(ch) == 4 and all(x["s"]["bt"] == "0px" and x["s"]["bg"] == "rgb(244, 245, 247)" and x["s"]["br"] == "14px" and x["r"]["h"] == 48 for x in ch)
           and [x["txt"] for x in ch] == ["직거래 대신 픽업", "편의점·마트", "포장·카페", "세탁물·수선"]
           and all(x["icBg"] == "rgba(0, 0, 0, 0)" and x["icCol"] == "rgb(24, 26, 31)" for x in ch),
           [{"t": x["txt"], "s": x["s"], "ic": x["icBg"]} for x in ch])
        # 타일 클릭 — top 이동 0(CLS 0) · .on 표시 유지
        before_tops = [x["r"]["t"] for x in ch]
        pg.click('#w79-step1 .v198-use[data-cat="store"]'); pg.wait_for_timeout(550)
        d2 = pg.evaluate(S1_JS)
        after_tops = [x["r"]["t"] for x in d2["chips"]]
        ok("14 [390] 칩 클릭 — 타일 top 이동 0px(CLS 0) · .on 선택 상태 흰 바탕 + 네이비 1.5px inset 유지 · 활성 1개",
           before_tops == after_tops and sum(1 for x in d2["chips"] if x["on"]) == 1
           and [x for x in d2["chips"] if x["on"]][0]["s"]["bg"] == "rgb(255, 255, 255)"
           and "inset" in [x for x in d2["chips"] if x["on"]][0]["s"]["sh"],
           {"before": before_tops, "after": after_tops, "on": [x for x in d2["chips"] if x["on"]][0]["s"]})
        pg.click('#w79-step1 .v198-use[data-cat="store"]'); pg.wait_for_timeout(450)

        ok("15 [390] '글 붙여넣기' 옆 문구 다이어트 — '즉시 파기' (붙여넣기 완료 후 즉시 파기 0) · 12px #6B7684(v4.5.226 AA)",
           d["penTxt"] == "즉시 파기" and d["penS"]["fs"] == "12px" and d["penS"]["col"] == "rgb(107, 118, 132)"
           and (d["st225"] or {}).get("pasteNote") == "즉시 파기",
           {"txt": d["penTxt"], "s": d["penS"]})
        fr = d["frows"]
        ok("16 [390] 1단계 요금 3줄 — '정하면 요금이 확정돼요' 숨김 · #F0F2F5 1px 구분선(첫 줄 0) · 3줄 내용 유지",
           d["fnDisp"] == "none"
           and d["feeS"]["bt"] == "1px" and d["feeS"]["bb"] == "0px" and d["feeS"]["bd"] == "1px rgb(240, 242, 245)"
           and len(fr) == 3 and fr[0]["bt"].startswith("0px") and fr[1]["bt"] == "1px rgb(240, 242, 245)" and fr[2]["bt"] == "1px rgb(240, 242, 245)"
           and fr[0]["txt"] == "심부름비 3,400원부터" and fr[1]["txt"] == "안심이용료 500원" and fr[2]["txt"] == "총 결제금액 3,900원부터",
           {"fn": d["fnDisp"], "fee": d["feeS"], "rows": fr})
        ok("17 [390] '최근 보낸 곳' 안내문 고정 버튼에 안 잘림 — 안내 하단 %s < 버튼 상단 %s · 하단 여백 %s" % ((d["recb"] or {}).get("b"), d["bar"]["t"], d["placesPadB"]),
           d["recb"] and d["recb"]["b"] <= d["bar"]["t"] - 16 and d["placesPadB"] == "8px",
           {"recent": d["recb"], "bar": d["bar"]})
        ok("18 [390] 1단계 가로 넘침 0 · pageerror 0", d["sw"] <= d["cw"] + 1 and len(errs) == 0, {"sw": d["sw"], "cw": d["cw"], "errs": errs[:3]})
        pg.screenshot(path=os.path.join(OUT, "v226_step1_empty_390.png"))

        # ── 1단계 채움 + 상세 + 왕복 스왑 (v224 스왑 보존 회귀) ──
        real_pick(pg, "from", "풍무역 1번 출구")
        real_pick(pg, "to", "사우역 2번 출구")
        pg.fill("#req-from-detail", "101동 502호"); pg.wait_for_timeout(350)
        hide_toast(pg); pg.wait_for_timeout(200)
        pg.click(".v195-swap"); pg.wait_for_timeout(900); hide_toast(pg)
        f1 = pg.evaluate(r"""()=>{var fd=document.getElementById('req-from-detail'), td=document.getElementById('req-to-detail');
          var fw=document.getElementById('req-from-detail-wrap'), tw=document.getElementById('req-to-detail-wrap');
          var c=getComputedStyle(fd), card=document.getElementById('v195-s1'); var r=card.getBoundingClientRect();
          return {f:document.getElementById('req-from').value, t:document.getElementById('req-to').value, fd:fd.value, td:td.value,
            fwDisp:getComputedStyle(fw).display, twDisp:getComputedStyle(tw).display, fwInCard:card.contains(fw),
            fdBd:c.borderTopWidth+' '+c.borderTopColor, fdH:Math.round(fd.getBoundingClientRect().height), fdBr:c.borderRadius, cardH:Math.round(r.height)};}""")
        pg.click(".v195-swap"); pg.wait_for_timeout(900); hide_toast(pg)
        f2 = pg.evaluate(r"""()=>{var fd=document.getElementById('req-from-detail'), td=document.getElementById('req-to-detail');
          return {f:document.getElementById('req-from').value, t:document.getElementById('req-to').value, fd:fd.value, td:td.value,
            fwDisp:getComputedStyle(document.getElementById('req-from-detail-wrap')).display, twDisp:getComputedStyle(document.getElementById('req-to-detail-wrap')).display};}""")
        ok("19 [390] 주소 채움·스왑 — 출발 상세 카드 안 h31 · border-top 1px #F0F2F5 · 스왑 후 상세값 맞바뀜 · 왕복 원위치(101동 502호)",
           f1["fd"] == "" and f1["td"] == "101동 502호" and f2["fd"] == "101동 502호" and f2["td"] == ""
           and f1["fwInCard"] and f1["fdH"] == 31 and f1["fdBd"] == "1px rgb(240, 242, 245)" and f1["fdBr"] == "0px"
           and 185 <= f1["cardH"] <= 200, {"f1": f1, "f2": f2})
        pg.screenshot(path=os.path.join(OUT, "v226_step1_filled_390.png"))
        ctx.close()

        # ══ 3단계 — 동 중심 기준 배지 윗줄 · 겹침 0 ══
        ctx3, pg3 = new_mobile(b, base); errs3 = []
        pg3.on("pageerror", lambda e: errs3.append("PAGEERR:" + str(e)[:260]))
        boot_clean(pg3, base)
        open_step1(pg3)
        pg3.evaluate("()=>{try{window.addrApply('from',{name:'풍무동',val:'풍무동'});window.addrApply('to',{name:'구래동',val:'구래동'});}catch(e){}}"); pg3.wait_for_timeout(1000)
        pg3.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg3.wait_for_timeout(600)
        pg3.fill("#req-item", "우유 2팩"); pg3.wait_for_timeout(400)
        pg3.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg3.wait_for_timeout(1600)
        hide_toast(pg3); pg3.wait_for_timeout(300)
        s3 = pg3.evaluate(S3_JS); MEASURE["step3"] = s3
        ok("20 [390] 3단계 '동 중심 기준' 배지 — 금액 윗줄(요청자 부담 총액 옆) · 라벨·배지 한 줄 · 금액은 다음 줄 · 배지/금액 겹침 0px",
           s3["dongOn"] and s3["badge"] and not s3["badge"]["hidden"] and s3["badge"]["s"]["txt"] == "동 중심 기준"
           and s3["badge"]["s"]["col"] == "rgb(255, 255, 255)" and s3["badge"]["s"]["bg"] == "rgba(255, 255, 255, 0.1)"
           and abs(s3["lab"]["t"] - s3["badge"]["r"]["t"]) <= 4
           and s3["lab"]["r"] + 8 <= s3["badge"]["r"]["l"] + 0.5
           and s3["badge"]["r"]["b"] <= s3["pay"]["t"] + 0.5
           and overlap(s3["badge"]["r"], s3["pay"]) == 0
           and s3["pay"]["b"] <= s3["box"]["b"],
           {"lab": s3["lab"], "badge": s3["badge"], "pay": s3["pay"], "box": s3["box"]})
        ok("21 [390] 다크 카드 위계 — '요청자 부담 총액' 13/700 #C9D1DB · 큰 금액 34/800 #FEBC0B nowrap · r20 · 2줄(심부름비+안심이용료 / 픽러너 실수령)",
           s3["labS"]["fs"] == "13px" and s3["labS"]["fw"] == "700" and s3["labS"]["col"] == "rgb(201, 209, 219)"
           and s3["payS"]["fs"] == "34px" and s3["payS"]["fw"] == "800" and s3["payS"]["col"] == "rgb(254, 188, 11)" and s3["payS"]["ws"] == "nowrap"
           and s3["boxS"]["br"] == "20px"
           and s3["brk"]["b"] <= s3["net"]["t"] + 1 and s3["brk"]["t"] >= s3["pay"]["b"]
           and s3["netS"]["fs"] == "12.5px" and s3["roundS"]["fsy"] == "normal" and s3["roundS"]["fs"] in ("11px", "12px")
           and s3["roundS"]["col"] == "rgb(140, 150, 163)"
           and s3["info"]["r"] >= s3["box"]["r"] - 46 and s3["info"]["r"] <= s3["box"]["r"] - 10,
           {"lab": s3["labS"], "pay": s3["payS"], "brk": s3["brk"], "net": s3["net"], "round": s3["roundS"], "info": s3["info"], "box": s3["box"]})
        pn = s3["st225"]["paynote"] or ""
        ok("22 [390] 3단계 거리·최소 안내 1줄 — '%s' (약 Nkm · 도보 약 N분 · 최소 N원) · 높이 1줄(≤20) · nowrap" % pn,
           re.match(r"^약 [\d.]+km · 도보 약 \d+분 · 최소 [\d,]+원$", pn) is not None
           and s3["pnt"]["h"] <= 20 and s3["pntS"]["ws"] == "nowrap" and s3["pntS"]["fs"] == "12.5px"
           and "총 " in s3["pnsS"]["txt"] and "안심이용료 500원" in s3["pnsS"]["txt"],
           {"pn": pn, "pnt": s3["pnt"], "pntS": s3["pntS"], "pns": s3["pnsS"]})
        ok("23 [390] 심부름비 카드 무테두리 연회색 면 — border 0 · #F6F7F9 · r20 20 0 0 · 추천 스트립 부착(t==amount.b) · border-top #ECEFF2 · r0 0 20 20 · 폭 358",
           s3["amtS"]["bt"] == "0px" and s3["amtS"]["bg"] == "rgb(246, 247, 249)" and s3["amtS"]["br"] == "20px 20px 0px 0px"
           and s3["recoS"]["bt"] == "1px" and s3["recoS"]["bg"] == "rgb(246, 247, 249)" and s3["recoS"]["bd"] == "1px rgb(236, 239, 242)"
           and s3["reco"]["t"] == s3["amt"]["b"] and s3["amt"]["l"] == 16 and s3["amt"]["w"] == 358, {"amt": s3["amtS"], "reco": s3["recoS"], "r": s3["reco"], "a": s3["amt"]})
        ok("24 [390] 법정·정책 고지 유지 — 최소 안내 · 안심이용료 500원 중개·2컷 증빙 수수료 · 번개픽 +1,000원(픽러너 +800원) · 동일 가드 숨김",
           "최소 심부름비는" in s3["minwhy"]["s"]["txt"] and s3["minwhy"]["s"]["bg"] == "rgba(0, 0, 0, 0)"
           and "안심이용료 500원" in s3["legal"]["s"]["txt"] and "중개·2컷 증빙 수수료" in s3["legal"]["s"]["txt"]
           and "번개픽 +1,000원(픽러너 +800원)" in s3["legal"]["s"]["txt"] and s3["legal"]["s"]["bg"] == "rgba(0, 0, 0, 0)"
           and s3["guard"]["disp"] == "none", {"legal": s3["legal"], "minwhy": s3["minwhy"]})

        # 금액별 겹침 0 — 최소(3,400대) ~ 최대 100,000원
        cases = []
        for amt in ("1000", "5000", "12345", "50000", "100000"):
            pg3.click("#req-price"); pg3.wait_for_timeout(140)
            pg3.keyboard.press("Control+a"); pg3.keyboard.type(amt); pg3.wait_for_timeout(220)
            pg3.keyboard.press("Tab"); pg3.wait_for_timeout(420)
            m = pg3.evaluate(S3_JS)
            cases.append({"in": amt, "pay": m["payS"]["txt"], "payPre": m.get("payPre"), "badge": m["badge"]["r"], "payR": m["pay"], "box": m["box"], "lab": m["lab"],
                          "ovBadgePay": overlap(m["badge"]["r"], m["pay"]), "ovLabBadge": overlap(m["lab"], m["badge"]["r"])})
        MEASURE["amounts"] = cases
        extremes = pg3.evaluate("""()=>{var pay=document.getElementById('v85-total-pay'), box=document.getElementById('v85-total-box'), badge=document.getElementById('v217-dong-total'), lab=document.querySelector('#v85-total-box .v85-tb-top > span');
          var orig=pay.textContent, out=[];
          ['3,900원','12,500원','99,900원','999,999원'].forEach(function(t){ pay.textContent=t; var pr=pay.getBoundingClientRect(), br=badge.getBoundingClientRect(), lr=lab.getBoundingClientRect(), bx=box.getBoundingClientRect();
            function ov(a,b){var x=Math.min(a.right,b.right)-Math.max(a.left,b.left), y=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top); return Math.max(0,x)*Math.max(0,y);}
            out.push({t:t, w:Math.round(pr.width), r:Math.round(pr.right), boxR:Math.round(bx.right), ovBP:ov(pr,br), ovLB:ov(lr,br)}); });
          pay.textContent=orig; return out;}""")
        MEASURE["extremes"] = extremes
        ok("25 [390] 금액 3,900~999,999원 — 배지↔금액 겹침 0px · 라벨↔배지 겹침 0px · 금액이 카드 안(nowrap, box.r 안) · 실입력 5종(최소~100,000원)도 겹침 0",
           all(c["ovBadgePay"] == 0 and c["ovLabBadge"] == 0 and c["payR"]["r"] <= c["box"]["r"] - 10 and c["payR"]["l"] >= c["box"]["l"] + 10 for c in cases)
           and cases[-1]["pay"] == "100,500원" and cases[-1]["payPre"] == '"약 "'
           and all(e["ovBP"] == 0 and e["ovLB"] == 0 and e["r"] <= e["boxR"] - 10 for e in extremes), {"cases": cases, "ext": extremes})

        # 동일 주소 회귀 — v217-dong-on 해제 · v215-same · 총액 0원
        pg3.evaluate("()=>{try{window.addrApply('to',{name:'풍무동',val:'풍무동'});}catch(e){}}"); pg3.wait_for_timeout(900)
        hide_toast(pg3); pg3.wait_for_timeout(200)
        same = pg3.evaluate("()=>{return {dongOn:document.body.classList.contains('v217-dong-on'), cls:document.getElementById('v85-total-box').className, pay:String((document.getElementById('v85-total-pay')||{}).textContent||''), sub:String((document.getElementById('v85-total-break')||{}).textContent||'')};}")
        ok("26 [390] 동일 주소 회귀 — v217-dong-on 해제 · v215-same · 총액 0원 유지", (not same["dongOn"]) and "v215-same" in same["cls"] and same["pay"] == "0원", same)
        why3 = (s3["st225"] or {}).get("recoWhy") or ""
        whyPre = pg3.evaluate("()=>getComputedStyle(document.getElementById('reco-fee-why'),'::before').content")
        ok("27 [390] [P3-1] #reco-fee-why 앞 공백·구분점 제거 — '%s'(앞 ' · ' 0) · 구분점은 CSS ::before '%s' 로만" % (why3, whyPre),
           why3 != "" and why3 == why3.strip() and not why3.startswith("·") and not why3.startswith(" ") and "·" in whyPre and "·" not in why3[:2], {"why": why3, "pre": whyPre})
        ok("27b [390] 3단계 가로 넘침 0 · pageerror 0", s3["sw"] <= s3["cw"] + 1 and len(errs3) == 0, {"sw": s3["sw"], "cw": s3["cw"], "errs": errs3[:3]})
        pg3.screenshot(path=os.path.join(OUT, "v226_step3_dong_390.png"))
        ctx3.close()

        # ══ 360px — 가로 넘침 0 · 안내 1줄 ══
        ctx4, pg4 = new_mobile(b, base, 360, 800); errs4 = []
        pg4.on("pageerror", lambda e: errs4.append("PAGEERR:" + str(e)[:260]))
        boot_clean(pg4, base)
        open_step1(pg4); hide_toast(pg4)
        e1 = pg4.evaluate("()=>{var c=document.getElementById('v195-s1').getBoundingClientRect(); return {sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth, cardW:Math.round(c.width)};}")
        pg4.evaluate("()=>{try{window.addrApply('from',{name:'풍무동',val:'풍무동'});window.addrApply('to',{name:'구래동',val:'구래동'});}catch(e){}}"); pg4.wait_for_timeout(900)
        pg4.evaluate("()=>{try{window.w79GoStep(2);}catch(e){}}"); pg4.wait_for_timeout(500)
        pg4.fill("#req-item", "우유 2팩"); pg4.wait_for_timeout(300)
        pg4.evaluate("()=>{try{window.w79GoStep(3);}catch(e){}}"); pg4.wait_for_timeout(1500); hide_toast(pg4)
        e3 = pg4.evaluate(r"""()=>{var p=document.getElementById('v579-paynote-t'), r=p.getBoundingClientRect(), c=getComputedStyle(p);
          return {sw:document.documentElement.scrollWidth, cw:document.documentElement.clientWidth, h:Math.round(r.height), ws:c.whiteSpace, txt:p.textContent};}""")
        ok("28 [360] 가로 넘침 0 · 거리 안내 1줄 유지 · pageerror 0",
           e1["sw"] <= e1["cw"] + 1 and e3["sw"] <= e3["cw"] + 1 and e3["h"] <= 20 and len(errs4) == 0, {"e1": e1, "e3": e3, "errs": errs4[:3]})
        ctx4.close()

        # ══ [P2-1] 1단계 확정 토스트 — h36 컴팩트 + 카드 여백 확보(가림 0px) ══
        ctx5, pg5 = new_mobile(b, base); errs5 = []
        pg5.on("pageerror", lambda e: errs5.append("PAGEERR:" + str(e)[:260]))
        boot_clean(pg5, base)
        open_step1(pg5); hide_toast(pg5); pg5.wait_for_timeout(250)
        c0 = pg5.evaluate("()=>Math.round(document.getElementById('v195-s1').getBoundingClientRect().top)")
        pg5.evaluate("()=>{try{window.showToast('출발지와 도착지를 바꿨어요.','fast',4000);}catch(e){}}"); pg5.wait_for_timeout(400)
        tt = pg5.evaluate("""()=>{var t=document.getElementById('toast'), r=t.getBoundingClientRect(); var c=document.getElementById('v195-s1').getBoundingClientRect(); var cs=getComputedStyle(t);
          return {top:Math.round(r.top), bot:Math.round(r.bottom), h:Math.round(r.height), cardT:Math.round(c.top), ov:Math.round(Math.max(0, Math.min(r.bottom,c.bottom)-Math.max(r.top,c.top))), cls:document.body.className.indexOf('v225-toast-on')>=0, br:cs.borderRadius};}""")
        ok("29 [390] [P2-1] 1단계 확정 토스트 — h36 컴팩트 · top 72(v4.5.226 진 바 비가림) · 카드 여백 확보(v225-toast-on) · 카드 덮음 0px (카드 top %d → %d)" % (c0, tt["cardT"]),
           tt["h"] == 36 and tt["top"] == 72 and tt["ov"] == 0 and tt["cls"] and tt["cardT"] >= tt["bot"] + 4 and c0 == 81, {"c0": c0, "tt": tt})
        pg5.evaluate("()=>{try{var t=document.getElementById('toast'); t.classList.remove('show','on','in');}catch(e){}}"); pg5.wait_for_timeout(350)
        aft = pg5.evaluate("()=>({cls:document.body.className.indexOf('v225-toast-on')>=0, t:Math.round(document.getElementById('v195-s1').getBoundingClientRect().top)})")
        ok("30 [390] [P2-1] 토스트 사라진 뒤 — v225-toast-on 해제 · 카드 원위치 top 81", (not aft["cls"]) and aft["t"] == 81, aft)

        # ══ [P2-3] 홈 히어로 가격 — 3,900원 메인 숫자 ══
        pg5.evaluate("()=>{try{switchTab('calls');}catch(e){}}"); pg5.wait_for_timeout(1300)
        hp = pg5.evaluate("""()=>{function S(e){var c=getComputedStyle(e), r=e.getBoundingClientRect(); return {fs:c.fontSize,fw:c.fontWeight,col:c.color,fvn:c.fontVariantNumeric,fsy:c.fontStyle,t:Math.round(r.top),b:Math.round(r.bottom),h:Math.round(r.height),txt:String(e.textContent||'').trim()};}
          var p=document.getElementById('v219-hero-price'), n=p?p.querySelector('.v225-hp-num'):null, s=p?p.querySelector('.v225-hp-sub'):null, cap=p?p.querySelector('.v225-hp-cap'):null, fr=p?p.querySelector('.v226-hp-from'):null;
          var hero=document.getElementById('pr-hero').getBoundingClientRect();
          return {p:p?{txt:p.textContent, rich:!!n}:null, num:n?S(n):null, sub:s?S(s):null, cap:cap?S(cap):null, fr:fr?S(fr):null, heroT:Math.round(hero.top), heroH:Math.round(hero.height), st:window.__v225State?window.__v225State():null};}""")
        ok("31 [390] [P2-3] 홈 히어로 가격(v4.5.226 한 줄) — '총 3,900원부터' 한 줄(3,900원 34/800 #FFFFFF tabular · 부터 .v226-hp-from) + 보조 줄 '· 안심이용료 포함' 12.5/700 #E4EBF5 · textContent '총 3,900원부터 · 안심이용료 포함' · hero top 82",
           hp["p"] and hp["p"]["rich"] and hp["p"]["txt"] == "총 3,900원부터 · 안심이용료 포함"
           and hp["num"]["fs"] == "34px" and hp["num"]["fw"] == "800" and hp["num"]["col"] == "rgb(255, 255, 255)" and "tabular-nums" in hp["num"]["fvn"]
           and hp["num"]["txt"] == "3,900원"
           and hp["fr"] and hp["fr"]["txt"] == "부터" and abs(hp["fr"]["b"] - hp["num"]["b"]) <= 5
           and hp["sub"]["txt"] == "· 안심이용료 포함" and hp["sub"]["fs"] == "12.5px" and hp["sub"]["fw"] == "700" and hp["sub"]["col"] == "rgb(228, 235, 245)"
           and hp["sub"]["t"] >= hp["num"]["b"] - 1 and hp["heroT"] == 82 and (hp["st"] or {}).get("heroRich") is True,
           hp)
        pg5.wait_for_timeout(1500)
        hp2 = pg5.evaluate("()=>({rich:!!document.querySelector('#v219-hero-price .v225-hp-num'), txt:String((document.getElementById('v219-hero-price')||{}).textContent||'')})")
        ok("31b [390] [P2-3] 1.5초 뒤에도 메인 숫자 유지(되돌림 0)", hp2["rich"] and hp2["txt"] == "총 3,900원부터 · 안심이용료 포함", hp2)
        ok("31c [390] pageerror 0 (홈·토스트)", len(errs5) == 0, errs5[:3])
        pg5.screenshot(path=os.path.join(OUT, "v226_home_390.png"))
        ctx5.close()

        # ══ [P2-2] 작은 화면 홈 0건 — 버튼 2개 탭 바 위 온전 ══
        sm_res = []
        for (W, H) in ((390, 664), (360, 640), (390, 600)):
            cx, px = new_mobile(b, base, W, H); e = []
            px.on("pageerror", lambda ev: e.append(str(ev)[:160]))
            boot_clean(px, base)
            px.evaluate("()=>{try{switchTab('calls');}catch(e){}}"); px.wait_for_timeout(1100)
            m = px.evaluate("""()=>{function R(s){var el=document.querySelector(s); if(!el) return null; var r=el.getBoundingClientRect(); return {t:Math.round(r.top),b:Math.round(r.bottom),h:Math.round(r.height)};}
              var bar=R('.tabbar'); var bs=[].slice.call(document.querySelectorAll('#call-list .v204-sig-act')).map(function(x){var r=x.getBoundingClientRect(); return {txt:String(x.textContent||'').trim(), t:Math.round(r.top), b:Math.round(r.bottom)};});
              var art=document.querySelector('#call-list .v220-empty-art'); var nxt=document.querySelector('#call-list .v220-empty-next');
              return {bar:bar, btns:bs, artDisp:art?getComputedStyle(art).display:null, nextDisp:nxt?getComputedStyle(nxt).display:null};}""")
            sm_res.append({"wh": "%dx%d" % (W, H), "bar": m["bar"], "btns": m["btns"], "artDisp": m["artDisp"], "nextDisp": m["nextDisp"], "errs": e[:2]})
            px.screenshot(path=os.path.join(OUT, "v226_home_%dx%d.png" % (W, H)))
            cx.close()
        MEASURE["small"] = sm_res
        ok("32 [P2-2] 작은 화면 홈 0건 — 664·640·600 모두 '반경 넓히기'·'알림 켜기' 버튼 2개가 탭 바 위 온전(하단 ≤ 탭바 top − 4) · 아트·부제 숨김 · pageerror 0",
           all(len(x["btns"]) == 2 and all(b["b"] <= x["bar"]["t"] - 4 for b in x["btns"]) and x["artDisp"] == "none" and x["nextDisp"] == "none" and not x["errs"] for x in sm_res), sm_res)
        b.close()


def main():
    print("v4.5.226 대기업 마감(중소앱 티 제거 + 대기업 1:1 비교) 영구 가드 검증")
    static_checks()
    base = ""
    try:
        base = start_server()
        server_checks(base)
        browser_checks(base)
    finally:
        try:
            if PROC: PROC.terminate()
        except Exception:
            pass
        try:
            open(os.path.join(OUT, "test_v225_measure.json"), "w", encoding="utf-8").write(json.dumps(MEASURE, ensure_ascii=False, indent=1, default=str))
        except Exception:
            pass
    bad = [n for n, okk in RESULTS if not okk]
    print("v4.5.226 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        print("FAIL 목록: " + " | ".join(bad[:20]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
