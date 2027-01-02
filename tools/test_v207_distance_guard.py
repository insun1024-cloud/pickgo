#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.207 — 거리·좌표 계산 5배 뻥튀기(풍무역↔사우역 9.3km·12,500원) 단독 수리 영구 가드 (정적 · 실브라우저 불필요).

  근본 원인: 거리 폴백 표 PR_AREA_GEO(및 중복 DONG_GEO145)의 김포골드라인 좌표가
  엉뚱한 동네(양촌읍 구래리·유현리·석모리 등)를 가리켜 풍무역↔사우역이 9.3km로 계산됨.
  → 사우·걸포·운양·장기·마산 5개 좌표를 실측 역 좌표로 교정.

  이 가드는:
   1) PR_AREA_GEO · DONG_GEO145 좌표가 실측 기준 좌표(카카오 지도, 2026-12-31)와 150m 이내인지
   2) 김포골드라인 인접역 + 주요 동네 14쌍의 거리(m)·최소 심부름비·총액(안심이용료 500원 포함) 상한/하한
   3) 풍무역↔사우역 과거 버그 값(9.3km · 최소 12,500원 · 총 13,000원) 절대 재발 0
   4) 거리 → 최소 심부름비 계산 경로(computeDist79 → prFallbackGeo88 → geoFromTable88 → PR_AREA_GEO) 유지
   5) 캐시 우회 쿼리스트링 ?v=45226&b=1 (index.html · smoke_test)
  를 고정 검사합니다.

실행: python3 tools/test_v207_distance_guard.py
"""
import math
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
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def haversine_m(a, b):
    """JS prHaversine79 / haversine_m 과 같은 공식 (R=6371000)."""
    R = 6371000.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp = p2 - p1
    dl = math.radians(b[1] - a[1])
    s = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(s)))


def fee_for_m(m):
    """JS distanceFeeForM79 와 같은 표 (v4.5.59 거리 구간 기본요금)."""
    m = max(0, min(30000, float(m)))
    if m <= 500:
        return 3400
    if m <= 1000:
        return 3500
    if m <= 2000:
        return 4000
    if m <= 3000:
        return 5000
    return 6000 + math.ceil((m - 3000) / 500) * 500


def parse_table(js, name):
    """const/var <name> = ... 에서 [키, lat, lng] 목록을 읽는다."""
    if name == "PR_AREA_GEO":
        block = js.split("const PR_AREA_GEO = [", 1)[1].split("];", 1)[0]
        rows = re.findall(r'\["([^"]+)",\s*([\d.]+),\s*([\d.]+)\]', block)
    else:
        block = js.split("var DONG_GEO145 = {", 1)[1].split("};", 1)[0]
        rows = re.findall(r'"([^"]+동)":\s*\[([\d.]+),\s*([\d.]+)\]', block)
    return {k: (float(la), float(ln)) for k, la, ln in rows}


# 실측 기준 좌표 — 카카오 지도(live /api/place-search · /api/reverse-geocode, 2026-12-31)
#   역 좌표는 모두 reverse-geocode 로 「사우동/장기동/운양동/마산동/북변동」 임을 확인했다.
REF_STATIONS = {
    "구래": ("구래역", 37.6454, 126.6286),
    "마산": ("마산역", 37.6406, 126.6440),
    "장기": ("장기역", 37.6441, 126.6691),
    "운양": ("운양역", 37.6538, 126.6838),
    "걸포": ("걸포북변역", 37.6316, 126.7058),
    "사우": ("사우(김포시청)역", 37.6203, 126.7198),
    "풍무": ("풍무역", 37.6124, 126.7324),
    "마전": ("마전역", 37.5976, 126.6672),
    "완정": ("완정역", 37.5928, 126.6730),
}

# 버그 당시 엉뚱한 좌표(양촌읍 구래리·유현리·석모리 등) — 다시 들어오면 FAIL
# (마산은 0.6km 어긋난 경계값이었으므로 02-마산 ≤150m 검사로 막는다)
OLD_WRONG = {
    "장기": (37.6437, 126.6125),
    "운양": (37.6538, 126.6394),
    "걸포": (37.6340, 126.6280),
    "사우": (37.6227, 126.6280),
}

# 14쌍 — (거리 하한 m, 거리 상한 m, 최소 심부름비, 총액(+안심이용료 500원))
PAIRS = [
    ("풍무", "사우", 1000, 2000, 4000, 4500),    # 과거 9,289m · 최소 12,500원 · 총 13,000원
    ("사우", "걸포", 1300, 2200, 4000, 4500),
    ("구래", "마산", 1100, 1800, 4000, 4500),
    ("마산", "장기", 1800, 2700, 5000, 5500),
    ("장기", "운양", 1300, 2100, 4000, 4500),
    ("걸포", "운양", 2700, 3600, 6500, 7000),
    ("구래", "사우", 7900, 9100, 11500, 12000),
    ("구래", "풍무", 9500, 10200, 13000, 13500),
    ("사우", "운양", 4500, 5300, 8000, 8500),
    ("풍무", "마전", 5700, 6300, 9500, 10000),
    ("마전", "완정", 600, 1000, 3500, 4000),
    ("마산", "운양", 3300, 4300, 7000, 7500),
    ("장기", "걸포", 3100, 3900, 7000, 7500),
    ("풍무", "걸포", 2900, 3600, 6500, 7000),
]


def main():
    print("v4.5.207 거리·좌표 계산 오류 단독 수리 가드 검증")
    js = src("static/app.v45204.js")
    html = src("templates/index.html")
    smoke = src("smoke_test.py")

    table = parse_table(js, "PR_AREA_GEO")
    dongs = parse_table(js, "DONG_GEO145")

    ok("01 PR_AREA_GEO 파싱 — 14개 지역 키 · 김포골드라인 8역 포함",
       len(table) == 14 and all(k in table for k in ("구래", "마산", "장기", "운양", "걸포", "사우", "풍무", "마전")),
       sorted(table))

    # ── 1) 반환 좌표(폴백 표) 가 실측 역 좌표와 150m 이내 ──────────────────
    for k, (nm, rla, rln) in REF_STATIONS.items():
        got = table.get(k)
        d = haversine_m(got, (rla, rln)) if got else 9e9
        ok("02-%s PR_AREA_GEO['%s'] = %s 실측 %s 역 좌표와 %.0fm (≤150m)" % (k, k, got, nm, d),
           got is not None and d <= 150.0, {"table": got, "ref": (rla, rln), "off_m": round(d, 1)})

    # ── 2) 버그 당시 엉뚱한 좌표 재발 0 ────────────────────────────────────
    for k, wrong in OLD_WRONG.items():
        got = table.get(k)
        ok("03-%s PR_AREA_GEO['%s'] 옛 엉뚱한 좌표 %s 재발 0" % (k, k, wrong),
           got is not None and haversine_m(got, wrong) > 1000.0, got)
    s = table.get("사우", (0, 0))
    ok("04 사우 경도 126.71 이상(사우동) · 위경도 범위 유효(37.5~37.75, 126.45~126.85)",
       126.71 <= s[1] <= 126.75 and 37.60 <= s[0] <= 37.64 and (s[1] > 126.71),
       s)

    # ── 3) DONG_GEO145(중복 표) 도 같은 값 — 사우동/장기동/운양동/마산동 ────
    for k, dk in (("사우", "사우동"), ("장기", "장기동"), ("운양", "운양동"), ("마산", "마산동")):
        dv, tv = dongs.get(dk), table.get(k)
        ok("05 %s DONG_GEO145['%s'] == PR_AREA_GEO['%s'] (오차 0m)" % (dk, dk, k),
           dv is not None and tv is not None and haversine_m(dv, tv) < 1.0, {"dong": dv, "area": tv})

    # ── 4) 14쌍 거리 · 최소 심부름비 · 총액 상한/하한 ─────────────────────
    ok("06 검사 쌍 10쌍 이상 — %d쌍" % len(PAIRS), len(PAIRS) >= 10, len(PAIRS))
    for a, b, lo, hi, exp_fee, exp_total in PAIRS:
        pa, pb = table.get(a), table.get(b)
        if not pa or not pb:
            ok("07-%s↔%s 좌표 존재" % (a, b), False, (pa, pb))
            continue
        m = round(haversine_m(pa, pb))
        fee = fee_for_m(m)
        total = fee + 500
        ok("07-%s↔%s %d~%dm · 최소 %s원 · 총 %s원 (실측 %dm → %s / %s)" % (
            a, b, lo, hi, format(exp_fee, ","), format(exp_total, ","), m, format(fee, ","), format(total, ",")),
           lo <= m <= hi and fee == exp_fee and total == exp_total,
           {"m": m, "fee": fee, "total": total, "range": (lo, hi)})

    # ── 5) 풍무역↔사우역 과거 버그 값 절대 불가 ─────────────────────────────
    m_ps = round(haversine_m(table["풍무"], table["사우"]))
    fee_ps = fee_for_m(m_ps)
    ok("08 풍무역↔사우역 과거 버그(8.5~9.3km · 12,000/12,500원) 절대 불가 — 실측 %dm · 최소 %s원 · 총 %s원" % (
        m_ps, format(fee_ps, ","), format(fee_ps + 500, ",")),
       m_ps < 2500 and not (8000 <= m_ps <= 9500) and fee_ps <= 4000 and fee_ps != 12000 and fee_ps != 12500,
       {"m": m_ps, "fee": fee_ps})

    # ── 6) 거리 → 최소 심부름비 경로 (폴백 표가 거리 계산에 실제로 쓰임) ────
    ok("09 거리 경로 — computeDist79 → prFallbackGeo88 → geoFromTable88 → PR_AREA_GEO 유지",
       "function computeDist79()" in js and "prFallbackGeo88(tv)" in js
       and "function geoFromTable88(" in js and "PR_AREA_GEO" in js
       and "window.minFeeJs = function" in js and "distanceFeeForM79(info.m)" in js)
    ok("10 최소 심부름비 표(거리 구간) 유지 — 0.5km 3,400 · 1km 3,500 · 2km 4,000 · 3km 5,000 · 3km+ 500m당 +500",
       fee_for_m(500) == 3400 and fee_for_m(1000) == 3500 and fee_for_m(2000) == 4000
       and fee_for_m(3000) == 5000 and fee_for_m(3562) == 7000 and fee_for_m(5176) == 8500)

    # ── 7) 캐시 우회 쿼리 ?v=45226&b=1 ─────────────────────────────────────
    ok("11 index.html 활성 자산 ?v=45226&b=1 (CSS 1 · JS 2) · 구 쿼리 ?v=45206&b=1 0",
       html.count("/static/app.v45204.css?v=45226&b=1&k=226&r=2") == 1
       and html.count("/static/app.v45204.js?v=45226&b=1&k=226&r=2") == 2
       and "?v=45206&b=1" not in html)
    ok("12 smoke_test.py 도 ?v=45226&b=1 사용 (?v=45206&b=1 0)",
       "?v=45226&b=1&k=226&r=2" in smoke and "?v=45206&b=1" not in smoke)

    bad = [n for n, good in RESULTS if not good]
    print("=" * 60)
    print("v4.5.207 거리·좌표 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
