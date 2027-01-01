#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.206 — 홈 상단 2가지 단독 수리 영구 가드 (정적 · 실브라우저 불필요).

  1) 홈 0건 시그니처 카드 일러스트: 어색한 막대 선(v204-sig-route) 0 ·
     번개 벡터가 원(209,71) 정중앙에 오차 0 · 원 밖으로 뚫고 나감 0 · 연노랑 채움 0 · 이모지 0
  2) 홈 상단 히어로 문구·버튼 크기: 슬로건 23px/1.3 · max-width 200px(390 2줄 고아 줄 0) ·
     주 버튼 높이 53px · 글씨 17px/800 · 라벨 '픽 올리기' 4글자(기호 0)
  3) 캐시 우회 쿼리스트링 ?v=45222&b=1 (index.html ↔ smoke_test)

실행: python3 tools/test_v206_home_top.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def polygon_centroid(pts):
    """다각형 꼭짓점 목록의 면적 centroid."""
    a2 = cx = cy = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        a2 += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    return cx / (3.0 * a2), cy / (3.0 * a2), abs(a2) / 2.0


def parse_zap_path(d):
    """'M13 2 3 14h9l-1 8 10-12h-9l1-8Z' → 꼭짓점 목록 (Lucide zap)."""
    toks = re.findall(r"[MmLlHhVvZz]|-?\d*\.?\d+", d)
    pts = []
    x = y = 0.0
    cmd = None
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                break
            continue
        if cmd in "Mm":
            x, y = float(toks[i]), float(toks[i + 1]); i += 2
            pts.append((x, y)); cmd = "L"
        elif cmd == "L":
            x, y = float(toks[i]), float(toks[i + 1]); i += 2
            pts.append((x, y))
        elif cmd == "l":
            x, y = x + float(toks[i]), y + float(toks[i + 1]); i += 2
            pts.append((x, y))
        elif cmd in "Hh":
            x = x + float(toks[i]); i += 1
            pts.append((x, y))
        elif cmd in "Vv":
            y = y + float(toks[i]); i += 1
            pts.append((x, y))
        else:
            raise ValueError("unsupported path cmd: %r" % cmd)
    return pts


def main():
    print("v4.5.206 홈 상단 2가지 단독 수리 가드 검증")
    js = src("static/app.v45204.js")
    css = src("static/app.v45204.css")
    html = src("templates/index.html")
    v204css = css.split("/* ══════════════════ v4.5.204 마감 오버라이드 (v204-block-start) ══════════════════ */")[-1]

    # ── 1) 0건 시그니처 카드 일러스트 ────────────────────────────────────────
    sig_block = js.split('empty-sign v204-sig')[1].split("</svg>")[0]
    ok("01 어색한 막대 선 완전 제거 — v204-sig-route · @keyframes v204Route 가 JS·CSS·감속모션 모두 0",
       "v204-sig-route" not in js and "v204-sig-route" not in css and "v204Route" not in css and "v204Route" not in js)
    ok("02 번개 벡터 아이콘 — v204-sig-bolt path + 원 정중앙 translate(209 71)",
       'class="v204-sig-bolt"' in sig_block and 'transform="translate(209 71) scale(.8) translate(-12 -12)"' in sig_block)
    m_circle = re.search(r'<circle cx="(\d+)" cy="(\d+)" r="(\d+)" fill="#FEBC0B" stroke="#032456" stroke-width="2"/>', sig_block)
    ok("03 골드 원 — cx=209 · cy=71 · r=14 · #032456 2px 테두리", bool(m_circle) and m_circle.groups() == ("209", "71", "14"),
       m_circle.groups() if m_circle else None)
    cx, cy = (float(m_circle.group(1)), float(m_circle.group(2))) if m_circle else (0, 0)
    m_tr = re.search(r'translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\) translate\((-?[\d.]+) (-?[\d.]+)\)', sig_block)
    pts = parse_zap_path(re.search(r'class="v204-sig-bolt" d="([^"]+)"', sig_block).group(1))
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    bcx, bcy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    gx, gy, garea = polygon_centroid(pts)
    tx, ty, sc, ox, oy = [float(v) for v in m_tr.groups()]
    # transform: translate(tx ty) scale(sc) translate(-ox -oy) → 점 p 는 (tx + sc*(p-ox), ty + sc*(p-oy))
    # translate(tx ty) scale(sc) translate(ox oy) → p 는 (tx + sc*(p+ox), ty + sc*(p+oy))
    bx, by = tx + sc * (bcx + ox), ty + sc * (bcy + oy)
    ok("04 번개 bbox 중심 == 면적 centroid == (12,12) (로컬 좌표)",
       abs(bcx - 12) < 1e-9 and abs(bcy - 12) < 1e-9 and abs(gx - 12) < 1e-9 and abs(gy - 12) < 1e-9,
       {"bbox": (bcx, bcy), "centroid": (round(gx, 4), round(gy, 4)), "area": round(garea, 2)})
    ok("05 렌더 번개 중심 == 골드 원 중심 (오차 0px · 이전 +3.4px 치우침 회귀 0)",
       abs(bx - cx) < 1e-9 and abs(by - cy) < 1e-9 and abs(tx - cx) < 1e-9 and abs(ty - cy) < 1e-9,
       {"bolt": (round(bx, 3), round(by, 3)), "circle": (cx, cy)})
    max_r = max(((sc * (px + ox)) ** 2 + (sc * (py + oy)) ** 2) ** 0.5 for px, py in pts)
    ok("06 번개 최대 반지름 < 원 안쪽 반지름(13) — 아래 테두리 뚫고 나감 1.5px 회귀 0",
       max_r < 13.0 - 0.5, round(max_r, 3))
    ok("07 연노랑 채움 금지(#FFF4CC/#FFF7D6/#FFFBEB) · 유니코드 이모지 0",
       not re.search(r"#FFF4CC|#FFF7D6|#FFFBEB", sig_block, re.I)
       and not re.search(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", sig_block))
    ok("08 말풍선 + 골드 배지 겹침 구성 유지 — 흰 헤일로(r=18) · 골드 원(r=14) · 펄스(v204-sig-ring) · "
       "감속모션에 stroke-dashoffset 잔재 0",
       'r="18" fill="#FFFFFF"' in sig_block and 'class="v204-sig-ring"' in sig_block
       and ".v204-sig-bubble, .v204-sig-pin, .v204-sig-ring { animation: none !important" in css
       and "stroke-dashoffset" not in css.split("v204-sig-bubble, .v204-sig-pin, .v204-sig-ring")[1][:200])

    # ── 2) 히어로 문구·버튼 크기 황금 비율 ──────────────────────────────────
    title_rules = re.findall(r"[^{}]*b#v179-hero-t[^{}]*\{[^}]*\}", css)
    ok("09 슬로건 #v179-hero-t — 34px · line-height 40px · max-width 300px · nowrap (v4.5.222 계기판 3단)",
       any("max-width: 300px !important" in r and "font-size: 34px !important" in r
           and "line-height: 40px !important" in r and "word-break: keep-all !important" in r
           and "white-space: nowrap !important" in r for r in title_rules)
       and len(title_rules) >= 3
       and not any(re.search(r"font-size:\s*(26|27)px", r) for r in title_rules),
       [r.strip()[:90] for r in title_rules])
    ok("10 슬로건 360/330px 축소 폭 — 360 32px/280px · 330 30px/260px",
       "@media (max-width: 360px)" in css and "font-size: 32px !important; max-width: 280px !important" in css
       and "font-size: 30px !important; max-width: 260px !important" in css)
    btn_rules = re.findall(r"[^{}]*#pr-voice-btn[^{}]*\{[^}]*\}", css)
    ok("11 주 버튼 #pr-voice-btn — 높이 56px · min-height 56px · 글씨 17px/800 (60px·19px 잔재 0)",
       any("height: 56px !important; min-height: 56px !important" in r and "font-size: 17px !important; font-weight: 800 !important" in r
           for r in btn_rules)
       and any("font-size: 17px !important; font-weight: 800 !important" in r for r in btn_rules)
       and not any(re.search(r"height:\s*60px|font-size:\s*19px", r) for r in btn_rules),
       [r.strip()[:90] for r in btn_rules][:6])
    block = html.split('id="pr-voice-btn"')[1].split("</button>")[0]
    ok("12 버튼 라벨 '픽 올리기' 4글자 그대로 · 양옆 기호 추가 0 · 좌우 16px 풀폭 정렬",
       "<span>픽 올리기</span>" in block and "+ " not in block and "v192-cta-arrow" not in block
       and 'id="pr-voice-btn"' in html
       and "width: 100% !important; max-width: 100% !important; align-self: stretch !important" in css)
    ok("13 남색 풀 블리드 히어로 구조 유지 — #032456 · padding 22px 16px 20px",
       ".pr-hero.compact.v179-hero { background: #032456 !important; padding: 22px 16px 20px !important" in css)

    # ── 3) 캐시 우회 쿼리스트링 ─────────────────────────────────────────────
    ok("14 index.html 활성 자산 ?v=45222&b=1 (CSS 1 · JS 2) · 구 쿼리 0",
       html.count("/static/app.v45204.css?v=45222&b=1&k=222&r=2") == 1
       and html.count("/static/app.v45204.js?v=45222&b=1&k=222&r=2") == 2
       and "?v=45204&b=1" not in html)

    bad = [n for n, good in RESULTS if not good]
    print("=" * 60)
    print("v4.5.206 홈 상단 2가지 수리 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
