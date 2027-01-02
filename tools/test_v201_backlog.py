#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.204 백로그 6건 + 실기기 1209·1211·1212~1214·1215·1217 실브라우저·서버 검증.

1) 카카오 로컬 API(무료) 우선 역지오코딩 — 한국 건물명 + 도로명 직결 / 해외 Nominatim 폴백은 최후순위 + 한국어 정제('Wee 28828' 영구 퇴출)
2) 사업자 정보 1줄 통합 — [사업자 정보 ›] 1개 · 공정위 사업자정보확인은 상세 시트 안
3) 내 정보 정성 리뉴얼 — 그룹 카드(내 활동/앱 이용/고객 지원) + 32×32 연한 파스텔 둥근 배경 + 손그림 벡터 SVG(이모지 0) · 기존 메뉴 100% 동작
4) 무엇을 맡길까요? — 사진 아이콘 연회색(#F2F4F6) · '빠름' 배지만 골드(#FEBC0B) 1개
5) 오프닝 — 보이는 '건너뛰기 ›' 글씨 0 · 1.5s P 애니메이션 유지 · 아무 데나 탭 즉시 닫힘
6) 픽존 지도 — 빈 상태 탭 전환 높이 고정(위아래 이동 0px · transition 0s) · 밝은 흰 토스트 · 선택 탭/이동수단/주변 전체 보기 미드나잇 네이비(#032456)
7) 하단 5탭 — 단일 커브 0.26s cubic-bezier(0.34, 1.28, 0.64, 1) (알약·버튼·페이지) · SLIDE_MS 260
8) 주소 검색 — '강남' 2글자에서 '경상남도 진주시 강남동' 0프레임 · 수도권 우선 정렬 · 지역 토큰('진주 강남')은 허용
9) 1217 — localStorage 옛 주소('… 1033 Wee 28828')를 최근/자주 가는 곳/집에 그릴 때 정제 1줄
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
SHOT_DIR = os.environ.get("V201_SHOT_DIR", "/workspace/work/v45204_local")


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def start_server():
    global PROC
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ)
    env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr201-backlog-")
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


# ══════════════════════════════════════════════════════════════════════════════
# 1) 서버: 카카오 로컬 API 우선 역지오코딩 + Nominatim 최후순위(한국어 정제) — mock
# ══════════════════════════════════════════════════════════════════════════════
class _FakeResp:
    def __init__(self, data):
        self._d = json.dumps(data).encode("utf-8")

    def read(self):
        return self._d

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def check_server_revgeo():
    os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="pr201-rev-"))
    os.environ["PICKRUN_BETA_TRIAL_OK"] = "1"
    sys.path.insert(0, ROOT)
    import app as pickrun
    import urllib.request as ureq
    import urllib.parse as uparse

    ok("REV-0 정제 헬퍼 — 영문·우편번호 찌꺼기 제거 · 한글 건물명 유지 · 건물명+도로명 우선",
       pickrun._rev_geo_clean_building("Wee 28828") == ""
       and pickrun._rev_geo_clean_building("e편한세상 구래") == "e편한세상 구래"
       and pickrun._rev_geo_clean_building("드림빌") == "드림빌"
       and pickrun._rev_geo_precise("마전동", "드림로", "79", "드림빌", "x") == "드림로 79 드림빌"
       and pickrun._rev_geo_precise("마전동", "", "", "", "마전동 1033") == "마전동 1033",
       (pickrun._rev_geo_clean_building("Wee 28828"), pickrun._rev_geo_precise("마전동", "드림로", "79", "드림빌", "x")))

    orig_open = ureq.urlopen
    orig_key = os.environ.get("KAKAO_REST_API_KEY")
    state = {"mode": "kakao_building"}

    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "coord2address" in url:
            if state["mode"] == "kakao_building":
                return _FakeResp({"documents": [{
                    "road_address": {"road_name": "김포한강3로", "main_building_no": "315", "sub_building_no": "", "building_name": "새솔학교"},
                    "address": {"region_3depth_name": "장기동", "main_address_no": "1123", "sub_address_no": "", "address_name": "경기도 김포시 장기동 1123"}}]})
            if state["mode"] == "kakao_keyword":
                return _FakeResp({"documents": [{
                    "road_address": {"road_name": "김포한강9로", "main_building_no": "81", "sub_building_no": "", "building_name": ""},
                    "address": {"region_3depth_name": "구래동", "main_address_no": "6907", "sub_address_no": "", "address_name": "경기도 김포시 구래동 6907"}}]})
            return _FakeResp({"documents": []})   # kakao_osm_* → 카카오 결과 없음 → OSM 폴백
        if "search/keyword" in url:
            return _FakeResp({"documents": [
                {"place_name": "구래환승센터", "distance": "12"},
                {"place_name": "멀리있는곳", "distance": "80"}]})
        if "nominatim" in url:
            if state["mode"] == "kakao_osm_kr":
                return _FakeResp({"display_name": "마전동, 인천, 인천광역시, 대한민국",
                                  "address": {"suburb": "마전동", "road": "Wee 28828", "house_number": "1033", "city": "Incheon"}})
            return _FakeResp({"display_name": "Wee 28828, Incheon, South Korea",
                              "address": {"suburb": "", "road": "Wee 28828", "house_number": "12", "city": "Incheon"}})
        raise RuntimeError("unexpected url " + url)

    try:
        ureq.urlopen = fake_urlopen
        os.environ["KAKAO_REST_API_KEY"] = "test-key"
        c = pickrun.app.test_client()

        state["mode"] = "kakao_building"
        r = c.get("/api/reverse-geocode?lat=37.6401&lng=126.6561").get_json() or {}
        ok("REV-1 카카오 우선 — 좌표 → 한국 건물명 + 도로명 직결(김포한강3로 315 새솔학교 · source kakao)",
           r.get("ok") is True and r.get("source") == "kakao" and r.get("building") == "새솔학교"
           and r.get("road") == "김포한강3로" and r.get("road_no") == "315"
           and r.get("precise") == "김포한강3로 315 새솔학교",
           r)

        state["mode"] = "kakao_keyword"
        r = c.get("/api/reverse-geocode?lat=37.6402&lng=126.6562").get_json() or {}
        ok("REV-2 도로명에 건물명이 없으면 반경 25m 카카오 장소검색으로 건물명 보강(김포한강9로 81 구래환승센터)",
           r.get("ok") is True and r.get("source") == "kakao" and r.get("building") == "구래환승센터"
           and r.get("precise") == "김포한강9로 81 구래환승센터", r)

        state["mode"] = "kakao_osm_kr"
        r = c.get("/api/reverse-geocode?lat=37.6403&lng=126.6563").get_json() or {}
        ok("REV-3 카카오 결과 없음 → Nominatim 최후순위 · 'Wee 28828' 정제 후 '마전동 1033'(영문·우편번호 찌꺼기 0)",
           r.get("ok") is True and r.get("source") == "osm" and r.get("label") == "마전동 1033"
           and "Wee" not in json.dumps(r, ensure_ascii=False) and "28828" not in json.dumps(r, ensure_ascii=False),
           r)

        state["mode"] = "kakao_osm_en"
        r = c.get("/api/reverse-geocode?lat=37.6404&lng=126.6564").get_json() or {}
        ok("REV-4 Nominatim 이 영문뿐이면 버림(ok false · label 빈값 · 영문 찌꺼기 0)",
           r.get("ok") is False and r.get("label") == "" and "Wee" not in json.dumps(r, ensure_ascii=False), r)

        os.environ.pop("KAKAO_REST_API_KEY", None)
        state["mode"] = "kakao_osm_kr"
        r = c.get("/api/reverse-geocode?lat=37.6405&lng=126.6565").get_json() or {}
        ok("REV-5 키 없음 → Nominatim 폴백(정제 통과분만) · 카카오 없을 때도 영문 찌꺼기 0",
           r.get("source") == "osm" and "Wee" not in json.dumps(r, ensure_ascii=False), r)

        app_src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
        ok("REV-6 app.py — 카카오 coord2address + 반경 25m keyword 보강 + Nominatim 정제 경로 존재",
           "def _rev_geo_kakao(" in app_src and "def _rev_geo_osm(" in app_src and "def _rev_geo_precise(" in app_src
           and "dapi.kakao.com/v2/local/geo/coord2address.json" in app_src
           and "dapi.kakao.com/v2/local/search/keyword.json" in app_src
           and "KAKAO_REST_API_KEY" in app_src)
        js_src = open(os.path.join(ROOT, "static", "app.v45204.js"), encoding="utf-8").read()
        ok("REV-7 JS — hereAddr·af75RevGeo 모두 서버(카카오 REST) 우선 → Kakao JS → Nominatim(한국어 정제) 최후순위",
           'var kakaoJs = function () {' in js_src and 'if (d && d.ok && (d.label || d.precise))' in js_src
           and 'if (!full || !/[가-힣]/.test(full)) { fin(null); return; }' in js_src)
    finally:
        ureq.urlopen = orig_open
        if orig_key is not None:
            os.environ["KAKAO_REST_API_KEY"] = orig_key
        else:
            os.environ.pop("KAKAO_REST_API_KEY", None)


# ══════════════════════════════════════════════════════════════════════════════
# 2) 실브라우저 — 390×844
# ══════════════════════════════════════════════════════════════════════════════
def check_browser(b):
    global BASE
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                        has_touch=True, locale="ko-KR", service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERR:" + str(e)[:160]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)
    pg.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(700)
    pg.evaluate(INIT_FLAGS)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2100)

    # ── HTTP/버전 ──
    hz = json.loads(urllib.request.urlopen(BASE + "/healthz", timeout=10).read().decode())
    ok("HTTP — /healthz 4.5.204 · sw.js pickrun-shell-v224",
       hz.get("ok") is True and hz.get("version") == "4.5.224"
       and 'CACHE_NAME = "pickrun-shell-v224"' in urllib.request.urlopen(BASE + "/sw.js", timeout=10).read().decode("utf-8", "replace"), hz)

    # ── ③ 사업자 정보 1줄 통합 ──
    pg.evaluate("()=>{ try{ switchTab('mypickgo'); }catch(e){} }")
    pg.wait_for_timeout(900)
    biz = pg.evaluate(r"""()=>{var bl=document.getElementById('biz-legal'); if(!bl) return null;
      var single=bl.querySelector('.v201-biz-single');
      var links=[...document.querySelectorAll('.app-footer .footer-link, #biz-legal .footer-link')].filter(function(e){var r=e.getBoundingClientRect(); return r.height>2 && r.width>2;}).map(function(e){return e.innerText.replace(/\s+/g,' ').trim();});
      var dupCheck=[...document.querySelectorAll('.app-footer a, .app-footer button')].filter(function(e){var r=e.getBoundingClientRect(); return r.height>2 && /^사업자정보확인$/.test(e.innerText.trim());}).length;
      return {singleTxt: single?single.innerText.replace(/\s+/g,' ').trim():'', onclick: single?single.getAttribute('onclick'):'', links: links, dup: dupCheck, det: !!bl.querySelector('details'), row: !!bl.querySelector('.v196-biz-row')};}""")
    ok("③ 사업자 정보 1줄 통합 — 외부 노출 [사업자 정보 ›] 1개(중복 사업자정보확인 0) · details/별도링크 제거 · onclick=openBizInfo()",
       biz and biz["singleTxt"] == "사업자 정보 ›" and biz["onclick"] == "openBizInfo()"
       and biz["dup"] == 0 and not biz["det"] and not biz["row"]
       and biz["links"] == ["이용약관", "개인정보처리방침", "면책 안내", "사업자 정보 ›"], biz)
    pg.evaluate("()=>{var s=document.querySelector('#biz-legal .v201-biz-single'); if(s) s.click();}")
    pg.wait_for_timeout(500)
    bm = pg.evaluate(r"""()=>{var m=document.getElementById('biz-modal'); if(!m) return null; var open=!m.classList.contains('hidden') && getComputedStyle(m).display!=='none';
      var ftc=m.querySelector('a[href*="ftc.go.kr"]');
      return {open: open, ftcTxt: ftc?ftc.innerText.trim():'', ftcHref: ftc?ftc.getAttribute('href'):'', txt: (m.innerText||'')};}""")
    ok("③-2 상세 시트 — 탭하면 사업자 정보 시트 열림 · 안에 공정거래위원회 '사업자정보확인' 링크(전자상거래법 제10조 접근성 유지)",
       bm and bm["open"] and bm["ftcTxt"] == "공정거래위원회 사업자정보확인 ›"
       and "ftc.go.kr" in (bm["ftcHref"] or "") and "사업자정보확인" in bm["txt"] and "654-05-03925" in bm["txt"], bm)
    if SHOT_DIR:
        try:
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_biz_sheet_390.png"))
        except Exception:
            pass
    pg.evaluate("()=>{ try{ closeModal('biz-modal'); }catch(e){} }")
    pg.wait_for_timeout(350)

    # ── ④ 내 정보 정성 리뉴얼 (게스트) ──
    my = pg.evaluate(r"""()=>{var box=document.getElementById('v194-my-guest'); var tb=document.querySelector('.tabbar'); var fv=document.querySelector('.app-footer .footer-ver');
      if(!box) return null;
      var rows=[...box.querySelectorAll('.v194-my-sec .v194-mrow')].map(function(b){return (b.querySelector('b')||{}).textContent||'';});
      var grps=[...box.querySelectorAll('.v201-grp-t')].map(function(e){return e.textContent;});
      var icons=[...box.querySelectorAll('.v201-ic')].map(function(e){var r=e.getBoundingClientRect(); var cs=getComputedStyle(e); return {w:Math.round(r.width),h:Math.round(r.height),bg:cs.backgroundColor, svg: !!e.querySelector('svg'), img: !!e.querySelector('img'), txt: (e.innerText||'').trim()};});
      var hero=box.querySelector('.v194-my-hero');
      return {rows: rows, grps: grps, icons: icons, heroBg: hero?getComputedStyle(hero).backgroundColor:'', heroTxt: hero?hero.innerText.replace(/\s+/g,' ').trim():'',
        verGap: fv&&tb? Math.round(tb.getBoundingClientRect().top - fv.getBoundingClientRect().bottom) : -999,
        sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
        emoji: /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(box.innerText||'')};}""")
    def _sat(bg):
        import re as _re
        m = _re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", bg or "")
        if not m:
            return (0, 999)
        r, g, b2 = [int(x) for x in m.groups()]
        return (max(r, g, b2), max(r, g, b2) - min(r, g, b2))
    ok("④ 내 정보(게스트) — 그룹 카드 3개(내 활동/앱 이용/고객 지원) · 메뉴 6개 순서 그대로",
       my and my["grps"] == ["내 활동", "앱 이용", "고객 지원"]
       and my["rows"] == ["쿠폰·포인트", "공지사항", "이용안내", "자주 묻는 질문", "고객지원", "이용 가이드 다시 보기"], my)
    ok("④-2 아이콘 — 6개 모두 32×32 연한 파스텔 둥근 배경(채도 낮음·흰색 아님) + 순수 벡터 SVG(이모지·img 0) · 로그인 hero 네이비 유지",
       my and len(my["icons"]) == 6 and all(i["w"] == 32 and i["h"] == 32 and i["svg"] and not i["img"] and not i["txt"] and _sat(i["bg"])[0] >= 225 and _sat(i["bg"])[1] <= 56 and i["bg"] != "rgb(255, 255, 255)" for i in my["icons"])
       and my["heroBg"] == "rgb(3, 36, 86)" and "로그인하고 시작하기" in my["heroTxt"] and not my["emoji"]
       and len(set(i["bg"] for i in my["icons"])) == 6, my["icons"] if my else None)
    ok("④-3 스크롤 없이 버전 표기 보임(탭바 위 6px 여유) · 가로 넘침 0",
       my and my["verGap"] >= 6 and my["sw"] == my["cw"], {"gap": my["verGap"] if my else None})
    if SHOT_DIR:
        try:
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_my_390.png"))
        except Exception:
            pass
    # 게스트 메뉴 6개 클릭 → 기존 기능 100% 동작
    click_expect = [("쿠폰·포인트", "auth-modal"), ("공지사항", "v181-notice"), ("이용안내", "sub-guide"),
                    ("자주 묻는 질문", "sub-help"), ("고객지원", "sub-cs"), ("이용 가이드 다시 보기", "v152-onboard")]
    click_ok = []
    for lab, target in click_expect:
        pg.evaluate("(lab)=>{ var b=[...document.querySelectorAll('#v194-my-guest .v201-row')].find(function(e){return e.innerText.indexOf(lab)>=0;}); if(b) b.click(); }", lab)
        pg.wait_for_timeout(650)
        vis = pg.evaluate("(id)=>{var e=document.getElementById(id); if(!e) return false; var cs=getComputedStyle(e); var r=e.getBoundingClientRect(); return cs.display!=='none' && cs.visibility!=='hidden' && r.width>40 && r.height>40;}", target)
        click_ok.append((lab, bool(vis)))
        pg.evaluate("""()=>{ document.querySelectorAll('.modal-backdrop').forEach(function(m){ m.classList.add('hidden'); });
          ['v181-notice','auth-modal','v152-onboard'].forEach(function(id){ var e=document.getElementById(id); if(e) e.classList.add('hidden'); });
          try{ switchTab('mypickgo'); }catch(e){} }""")
        pg.wait_for_timeout(450)
    ok("④-4 기존 메뉴 클릭 6개 모두 100% 동작(로그인·공지·약관·FAQ·고객지원·가이드)", all(v for _, v in click_ok), click_ok)

    # ── ⑤ 무엇을 맡길까요 — 노랑 중복 제거 ──
    pg.evaluate("()=>{ try{ switchTab('calls'); }catch(e){} }"); pg.wait_for_timeout(500)
    pg.evaluate("()=>{ try{ if(typeof window.openStart89==='function') window.openStart89(); }catch(e){} }"); pg.wait_for_timeout(650)
    sh = pg.evaluate(r"""()=>{var scan=document.querySelector('.v589-big.v589-scan'); if(!scan) return null;
      var ico=scan.querySelector('.v589-ico'), fast=scan.querySelector('.v589-fast');
      var others=[...document.querySelectorAll('.v589-big:not(.v589-scan) .v589-ico')].map(function(e){return getComputedStyle(e).backgroundColor;});
      var golds=[...document.querySelectorAll('.v589-big .v589-fast, .v589-big .v589-ico')].filter(function(e){return getComputedStyle(e).backgroundColor==='rgb(254, 188, 11)';}).map(function(e){return e.className;});
      return {icoBg: getComputedStyle(ico).backgroundColor, fastBg: getComputedStyle(fast).backgroundColor, others: others, golds: golds};}""")
    ok("⑤ 무엇을 맡길까요? — 사진 아이콘 연회색(#F2F4F6) · '빠름' 배지 딱 1개만 골드(#FEBC0B)",
       sh and sh["icoBg"] == "rgb(242, 244, 246)" and sh["fastBg"] == "rgb(254, 188, 11)"
       and all(o == "rgb(242, 244, 246)" for o in sh["others"]) and len(sh["golds"]) == 1, sh)
    if SHOT_DIR:
        try:
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_what_sheet_390.png"))
        except Exception:
            pass
    pg.evaluate("()=>{ try{ if(typeof window.closeStart89==='function') window.closeStart89(); }catch(e){} document.querySelectorAll('.modal-backdrop').forEach(function(m){m.classList.add('hidden');}); }")
    pg.wait_for_timeout(350)

    # ── ⑥ 픽존 지도 (1209/1211/1212~1214) ──
    pg.evaluate("()=>{ try{ switchTab('map'); }catch(e){} }"); pg.wait_for_timeout(2200)
    mn = pg.evaluate(r"""()=>{var sh=document.getElementById('m46-sheet'); var t=document.querySelector('.m46-tab[data-mt="near"]'); var md=document.getElementById('m46-mode'); var mp=document.querySelector('.m46-map');
      var cs=getComputedStyle(sh); var mdc=md?getComputedStyle(md):null; var arr=md&&md.querySelector('.ln-ic')?getComputedStyle(md.querySelector('.ln-ic')):null;
      return {sheetH: Math.round(sh.getBoundingClientRect().height), trans: cs.transitionDuration, mapTop: Math.round(mp.getBoundingClientRect().top), mapH: Math.round(mp.getBoundingClientRect().height),
        tabBg: getComputedStyle(t).backgroundColor, tabColor: getComputedStyle(t).color, tabB: t.querySelector('b')?getComputedStyle(t.querySelector('b')).color:'',
        pillBg: (function(){var pl=document.querySelector('.m46-seg .v204-seg-pill'); return pl?getComputedStyle(pl).backgroundColor:'';})() , pillTx: (function(){var pl=document.querySelector('.m46-seg .v204-seg-pill'); return pl?getComputedStyle(pl).transform:'';})(),
        modeBg: mdc?mdc.backgroundColor:'', modeColor: mdc?mdc.color:'', arrow: arr?arr.color:''};}""")
    ok("⑥-1209/1212~1214 지도 [내 주변 픽] — 시트 높이 고정·height transition 0s · v4.5.204 슬라이딩 알약 미드나잇 네이비(#032456) · 글씨 흰색 · 탭 숫자·이동수단 화살표 골드",
       mn and mn["trans"].split(",")[0].strip().startswith("0s") and mn.get("pillBg") == "rgb(3, 36, 86)" and "matrix(1, 0, 0, 1, 0, 0)" == mn.get("pillTx") and mn["tabColor"] == "rgb(255, 255, 255)"
       and mn["tabB"] == "rgb(254, 188, 11)" and mn["modeBg"] == "rgb(3, 36, 86)" and mn["modeColor"] == "rgb(255, 255, 255)"
       and mn["arrow"] == "rgb(254, 188, 11)", mn)
    pg.evaluate(r"""()=>{ window.__h201=[]; window.__mT201=[]; window.__stop201=false; var sh=document.getElementById('m46-sheet'); var mp=document.querySelector('.m46-map');
      (function tick(){ window.__h201.push(Math.round(sh.getBoundingClientRect().height*10)/10); window.__mT201.push(Math.round(mp.getBoundingClientRect().top)); if(!window.__stop201) requestAnimationFrame(tick); })(); }""")
    pg.tap('.m46-tab[data-mt="route"]'); pg.wait_for_timeout(600)
    pg.evaluate("()=>{window.__stop201=true;}")
    sw1 = pg.evaluate("()=>({h:window.__h201, mt:window.__mT201})")
    mr = pg.evaluate(r"""()=>{var sh=document.getElementById('m46-sheet'); var rt=document.querySelector('.m46-tab[data-mt="route"]'); var l=document.getElementById('map-call-list'); var gb=l.querySelector('.v199-route-noroute button');
      var pl=document.querySelector('.m46-seg .v204-seg-pill');
      return {sheetH: Math.round(sh.getBoundingClientRect().height), tabBg: getComputedStyle(rt).backgroundColor, tabColor: getComputedStyle(rt).color,
        pillBg: pl?getComputedStyle(pl).backgroundColor:'', pillTx: pl?getComputedStyle(pl).transform:'', pillTrans: pl?getComputedStyle(pl).transitionDuration:'',
        goBg: gb?getComputedStyle(gb).backgroundColor:'', txt: (l.innerText||'').replace(/\s+/g,' ').slice(0,80)};}""")
    ok("⑥-1209 [내 주변 픽] ↔ [가는 길 픽] — 두 탭 빈 상태 시트 높이 동일 고정(위아래 이동 0px·지도 top 변동 0px·중간 높이 프레임 0)",
       sw1 and len(set(sw1["h"])) == 1 and len(set(sw1["mt"])) == 1 and set(sw1["h"]) == {mn["sheetH"]} and mr["sheetH"] == mn["sheetH"],
       {"near": mn["sheetH"], "route": mr["sheetH"], "hs": sorted(set(sw1["h"])) if sw1 else None, "mt": sorted(set(sw1["mt"])) if sw1 else None})
    ok("⑥-1212~1214 [가는 길 픽] 선택 시 알약 translateX(100%) 슬라이드(SEED 0.2s) · 미드나잇 네이비 · 글씨 흰색 · [경로 넣기] 골드는 그대로",
       mr and mr.get("pillBg") == "rgb(3, 36, 86)" and mr.get("pillTx", "").startswith("matrix(1, 0, 0, 1, ") and mr.get("pillTx") != "matrix(1, 0, 0, 1, 0, 0)"
       and "0.2s" in (mr.get("pillTrans") or "") and mr["tabColor"] == "rgb(255, 255, 255)" and mr["goBg"] == "rgb(254, 188, 11)", mr)
    css_txt = urllib.request.urlopen(BASE + "/static/app.v45204.css", timeout=20).read().decode("utf-8", "replace")
    ok("⑥-1212~1214 CSS — [주변 전체 보기] 포함 .map-radius-empty 버튼 미드나잇 네이비(#032456) 통일 규칙 존재",
       'body #tab-map .map-radius-empty:not(.v199-route-noroute) button:not([onclick="widenBoundary()"]){background:#032456!important' in css_txt, None)
    # 1211 지도 토스트 — 밝은 흰색 알약
    pg.evaluate("()=>{ try{ showToast('현재 위치로 이동했어요', 'fast'); }catch(e){} }"); pg.wait_for_timeout(350)
    to = pg.evaluate(r"""()=>{var t=document.getElementById('toast'); var cs=getComputedStyle(t); return {bg:cs.backgroundColor, color:cs.color, border:cs.borderTopWidth+' '+cs.borderTopColor, shadow:cs.boxShadow, txt:(t.innerText||'').trim()};}""")
    ok("⑥-1211 지도 토스트 — 밝은 흰색 알약(#FFFFFF · 글씨 #191F28 · 1px #E5E8EB · 옅은 그림자) · 문구 '현재 위치로 이동했어요'(정확도 수치 0)",
       to and to["bg"] == "rgb(255, 255, 255)" and to["color"] == "rgb(25, 31, 40)" and "1px" in to["border"] and "229, 232, 235" in to["border"]
       and "rgba(15, 23, 42, 0.12)" in to["shadow"] and to["txt"] == "현재 위치로 이동했어요", to)
    if SHOT_DIR:
        try:
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_map_390.png"))
        except Exception:
            pass
    # 다른 화면 토스트는 기존 그대로(검정)
    pg.evaluate("()=>{ try{ switchTab('calls'); }catch(e){} }"); pg.wait_for_timeout(500)
    pg.evaluate("()=>{ try{ showToast('확인했어요', 'fast'); }catch(e){} }"); pg.wait_for_timeout(300)
    to2 = pg.evaluate("()=>{var cs=getComputedStyle(document.getElementById('toast')); return cs.backgroundColor;}")
    ok("⑥-1211 지도 밖 토스트는 브랜드 네이비 유지(다른 화면 미접촉)", to2 == "rgb(3, 36, 86)", to2)
    pg.evaluate("()=>{ var t=document.getElementById('toast'); if(t) t.classList.remove('show','in','out'); }")

    # ── ⑦ 하단 5탭 단일 커브(1215) ──
    tb = pg.evaluate(r"""()=>{var pill=document.getElementById('tab-pill'); var btn=document.querySelector('.tabbar .tab-btn:not(.center)'); var pf=getComputedStyle(pill), bf=getComputedStyle(btn); return {pill: pf.transition, btn: bf.transition};}""")
    ok("⑦-1215 하단 5탭 — 알약(indicator)·탭 버튼 transition 모두 SEED 토큰 단일 커브(알약 0.2s · 버튼 0.15s cubic-bezier(0.35, 0, 0.35, 1))",
       tb and tb["pill"].count("cubic-bezier(0.35, 0, 0.35, 1)") >= 2 and "0.2s" in tb["pill"]
       and "cubic-bezier(0.35, 0, 0.35, 1)" in tb["btn"] and "0.15s" in tb["btn"], tb)
    js_txt = urllib.request.urlopen(BASE + "/static/app.v45204.js", timeout=20).read().decode("utf-8", "replace")
    ok("⑦-1215 JS SLIDE_MS = 260 · CSS prPageSlideUp 0.26s 단일 커브 · 하단 5탭 디자인/배치 규칙 무변경",
       "var SLIDE_MS = 260;" in js_txt and "animation:prPageSlideUp 0.26s cubic-bezier(0.34,1.28,0.64,1) both!important" in css_txt)

    # ── ⑧ '강남' 2글자 — 진주시 강남동 0프레임 ──
    pg.evaluate("()=>{ try{ af75Open('pf'); }catch(e){} }"); pg.wait_for_timeout(700)
    seq = []
    for ch in ["강", "남"]:
        pg.evaluate("(ch)=>{var i=document.getElementById('af75-q'); i.value=(i.value||'')+ch; i.dispatchEvent(new Event('input',{bubbles:true}));}", ch)
        pg.wait_for_timeout(350)
        t1 = pg.evaluate("()=>String(document.getElementById('af75-list').innerText||'').replace(/\\s+/g,' ').slice(0,200)")
        pg.wait_for_timeout(900)
        t2 = pg.evaluate("()=>String(document.getElementById('af75-list').innerText||'').replace(/\\s+/g,' ').slice(0,200)")
        seq.append((ch, t1, t2))
    ok("⑧ '강' → '강남' 한 글자씩 입력 — 진주시 강남동(비수도권) 단독·첫 결과 0프레임(입력 직후·확정 후 모두) · 수도권 결과 표시",
       all("진주" not in t1 and "진주" not in t2 for _, t1, t2 in seq)
       and ("강남" in seq[1][1]) and ("서울" in seq[1][2] or "강남구" in seq[1][2] or "강남" in seq[1][2]), seq)
    flt = pg.evaluate(r"""()=>{var rows=prAddrFind('강남')||[]; var a=window.v201AddrRows(rows,'강남'); var b=window.v201AddrRows(rows,'진주 강남');
      var c=window.v201MetroFilter([{name:'강남동',addr:'경상남도 진주시'},{name:'역삼동',addr:'서울특별시 강남구'}],'강남');
      return {a: a.map(function(r){return (r.it&&r.it.row? r.it.row.p:r.parent)||'';}), b_len: b.length, b_has_jinju: b.some(function(r){return String((r.it&&r.it.row? r.it.row.p:r.parent)||'').indexOf('진주')>=0;}), c: c.map(function(x){return x.name;})};}""")
    ok("⑧-2 필터 단위 — '강남' 동네 행은 수도권만 · '진주 강남'처럼 지역 토큰을 넣으면 진주 유지 · 비수도권 동네 단독 차단",
       flt and len(flt["a"]) > 0 and all(("서울" in x or "경기" in x or "인천" in x) for x in flt["a"])
       and flt["b_len"] > 0 and flt["b_has_jinju"] and flt["c"] == ["역삼동"], flt)
    pg.evaluate("()=>{ try{ if(typeof af75Close==='function') af75Close(); else document.getElementById('af75').classList.add('hidden'); }catch(e){} }")

    # ── ⑨ 1217 localStorage 옛 주소 정제 ──
    junk = "인천 검단구 마전동 1033 Wee 28828"
    pg.evaluate("(junk)=>{ localStorage.setItem('pickgo_recent_addr_v2', JSON.stringify([junk, '김포 구래동 1234'])); localStorage.setItem('pickrun_fav_places', JSON.stringify([{name:'집', addr:junk}])); localStorage.setItem('pickgo_places_v2', JSON.stringify([{id:'pl_1', name:'집', addr:junk}])); localStorage.setItem('pickgo_favs_v91', JSON.stringify([{name:'집', addr:junk, lat:37.6, lng:126.7}])); }", junk)
    pg.reload(wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(1600)
    st = pg.evaluate(r"""()=>({rec: (typeof recentAddrs!=='undefined'? recentAddrs[0]:''), fav: (typeof favPlaces!=='undefined'&&favPlaces[0]? favPlaces[0].addr:''), sav: (typeof savedPlaces!=='undefined'&&savedPlaces[0]? savedPlaces[0].addr:''), f91: (window.__v591Favs&&window.__v591Favs[0]? window.__v591Favs[0].addr:'')})""")
    ok("⑨-1217 localStorage 옛 주소 — 최근 기록·자주 가는 곳(집)·저장 장소·v591 즐겨찾기 모두 '인천 검단구 마전동 1033'으로 정제(디자인 변경 0)",
       st and st["rec"] == "인천 검단구 마전동 1033" and st["fav"] == "인천 검단구 마전동 1033"
       and st["sav"] == "인천 검단구 마전동 1033" and st["f91"] == "인천 검단구 마전동 1033", st)
    pg.evaluate("()=>{ try{ af75Open('pf'); }catch(e){} }"); pg.wait_for_timeout(800)
    lst = pg.evaluate("()=>String(document.getElementById('af75-list').innerText||'').replace(/\\s+/g,' ')")
    ok("⑨-1217 화면 — 주소 검색 '최근 기록' 줄에도 'Wee 28828' 0건 · '인천 검단구 마전동 1033' 표시",
       "Wee" not in lst and "28828" not in lst and "인천 검단구 마전동 1033" in lst, lst[:160])
    ok("공통 — pageerror 0 · console error 0", len(errs) == 0, errs[:4])
    ctx.close()


def check_splash(b):
    # 오프닝: 보이는 '건너뛰기' 글씨 0 · 1.5s P 애니메이션 그대로 · 아무 데나 탭 즉시 닫힘
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
    pg = ctx.new_page()
    pg.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded", timeout=60000)
    t0 = time.time(); samples = []
    for _ in range(34):
        s = pg.evaluate(r"""()=>{var s=document.getElementById('splash'); if(!s) return {gone:true};
          var l=document.querySelector('#splash .v129-splash-lockup'); var cs=l?getComputedStyle(l):null; var tap=document.getElementById('splash-tap');
          var sk=document.querySelector('#splash-tap .v198-splash-skip');
          return {gone:s.classList.contains('gone'), dur: cs?cs.animationDuration:'', op: cs?parseFloat(cs.opacity):null,
            tapText: tap? (tap.innerText||'').replace(/\s+/g,' ').trim():'', tapW: tap?Math.round(tap.getBoundingClientRect().width):0,
            skipDisp: sk? getComputedStyle(sk).display : 'none'};}""")
        s["t"] = int((time.time() - t0) * 1000)
        samples.append(s)
        if s.get("gone"):
            break
        pg.wait_for_timeout(80)
    durs = set(x.get("dur") for x in samples if x.get("dur"))
    visible = sum(1 for x in samples if not x.get("gone") and (x.get("op") or 0) > 0.5)
    gone_at = next((x["t"] for x in samples if x.get("gone")), None)
    ok("⑤/⑥ 오프닝 — 1.5s P 애니메이션 그대로(애니메이션 시간 1.5s · 로고 보이는 구간 존재) · 보이는 '건너뛰기 ›' 글씨 0",
       durs == {"1.5s"} and visible >= 3 and gone_at is not None and 1250 <= gone_at <= 3000
       and all(not (x.get("tapText") or "") for x in samples) and all(x.get("skipDisp") == "none" for x in samples),
       {"durs": list(durs), "visible": visible, "gone_at": gone_at, "txt": samples[2].get("tapText") if len(samples) > 2 else None})
    if SHOT_DIR:
        try:
            pg.screenshot(path=os.path.join(SHOT_DIR, "local_splash_390.png"))
        except Exception:
            pass
    ctx.close()
    # 아무 데나 탭 → 즉시 닫힘
    ctx2 = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True, locale="ko-KR")
    pg2 = ctx2.new_page()
    pg2.goto(BASE + "/?v=45204&b=1", wait_until="domcontentloaded", timeout=60000)
    pg2.wait_for_timeout(250)
    pg2.tap("#splash")
    pg2.wait_for_timeout(400)
    tp = pg2.evaluate("()=>{var s=document.getElementById('splash'); return s? {gone:s.classList.contains('gone')||s.classList.contains('out')} : {gone:true};}")
    ok("⑤/⑥ 오프닝 — 투명 탭 유지(아무 데나 탭하면 즉시 닫힘)", tp and tp.get("gone"), tp)
    ctx2.close()


def main():
    global BASE
    check_server_revgeo()
    if not BASE:
        BASE = start_server()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=["--no-sandbox"])
            check_browser(b)
            check_splash(b)
            b.close()
    finally:
        if PROC:
            PROC.terminate()
            try:
                PROC.wait(timeout=8)
            except Exception:
                PROC.kill()
    bad = [n for n, c in RESULTS if not c]
    print("=" * 60)
    print("v4.5.204 백로그 6건+실기기 검증: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        for n in bad:
            print("  FAIL:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
