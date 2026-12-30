#!/usr/bin/env python3
"""v4.5.202 P0 금액·로직 가드 회귀 테스트.

1) 최소 심부름비 미달(0원·거리 최소 미달) 서버 400 차단
2) 번개픽(+1,000원)과 출퇴근·예약 500원 할인 동시 선택 서버 400 차단
3) 기프트픽 직접 금액: 소수점 문자열 서버 400 + 클라이언트 정수/범위/실시간 동기 가드 존재
"""
import os, sys, tempfile, json

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="pickrun-price198-")
os.environ["PICKRUN_BETA_TRIAL_OK"] = "1"
os.environ["SENTRY_DSN"] = ""
sys.path.insert(0, HERE)
import app as pickrun  # noqa: E402

pickrun.app.config.update(TESTING=True)
c = pickrun.app.test_client()

passed = 0
failed = []


def ok(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed.append(name)
        print(f"[FAIL] {name} — {detail}")


def payload(**kw):
    p = {
        "from_loc": "김포 풍무역", "to_loc": "인천 검단구 원당역",
        "item": "테스트 물건", "price": 5000,
        "weight_kg": 1, "people_needed": 1,
        "prepaid_ok": True, "high_value_ok": True, "beta_trial": True,
        "distance_band": 9, "distance_m": 9200, "speed": "normal",
    }
    p.update(kw)
    return p


# 1) 0원은 최저가로 조용히 대체하지 않고 400
r = c.post("/api/calls", json=payload(price=0, distance_m=9200, distance_band=9))
ok("최소 심부름비 미달 — 9.2km에서 price=0 → 400", r.status_code == 400, f"{r.status_code} {r.get_data(as_text=True)[:160]}")

r = c.post("/api/calls", json=payload(price=1000, distance_m=500, distance_band=0))
ok("최소 심부름비 미달 — 0.5km에서 price=1,000 → 400", r.status_code == 400, f"{r.status_code}")

r = c.post("/api/calls", json=payload(price=-100, distance_m=500, distance_band=0))
ok("최소 심부름비 미달 — 음수 price → 400", r.status_code == 400, f"{r.status_code}")

min_9200 = pickrun.min_fee_for(0, 0, 0, 9, 1, 9200)
ok("서버 9.2km 최소 심부름비 ≥ 12,000원", min_9200 >= 12000, str(min_9200))
r = c.post("/api/calls", json=payload(price=min_9200 - 1, distance_m=9200, distance_band=9))
ok("서버 최소 경계 — min-1 → 400", r.status_code == 400, f"{r.status_code} min={min_9200}")
r = c.post("/api/calls", json=payload(price=min_9200, distance_m=9200, distance_band=9))
ok("서버 최소 경계 — min 정확히 → 200", r.status_code == 200, f"{r.status_code} {r.get_data(as_text=True)[:160]}")

# 2) 번개픽 + 예약 할인 동시 선택 → 400
r = c.post("/api/calls", json=payload(price=min_9200, flash=True, reserve_flex="any"))
j = r.get_json() or {}
ok("번개픽 + 출퇴근·예약 동시 → 400 flash_reserve_conflict",
   r.status_code == 400 and j.get("blocked") == "flash_reserve_conflict",
   f"{r.status_code} {j.get('blocked')}")

r = c.post("/api/calls", json=payload(price=min_9200, flash=True, reserve_flex=""))
ok("번개픽만 선택 → 200", r.status_code == 200, f"{r.status_code} {r.get_data(as_text=True)[:160]}")

# 예약 할인만 선택: 할인 최소가 계산
fx_min = pickrun.min_fee_for(0, 0, 0, 9, 1, 9200)
if pickrun.commute_flex_eligible(9200, 9):
    fx_min = pickrun.commute_flex_min_fee(fx_min, 9200, 9)
r = c.post("/api/calls", json=payload(price=fx_min, flash=False, reserve_flex="any", speed="tomorrow", deadline="내일 아무 때나"))
ok("출퇴근·예약만 선택 → 200", r.status_code == 200, f"{r.status_code} {r.get_data(as_text=True)[:160]}")

# 3) 기프트픽 직접 금액 소수점 문자열 → 400 (9,005원처럼 해석하지 않음)
r = c.post("/api/calls", json=payload(price="3900.5", category="gift"))
ok("서버 비정수 가격 문자열('3900.5') → 400", r.status_code == 400, f"{r.status_code}")
r = c.post("/api/calls", json=payload(price=999999))
ok("서버 상한 초과(999,999) → 400", r.status_code == 400, f"{r.status_code}")

# 클라이언트 가드 존재 확인 (소스 레벨 + 실제 동작은 Playwright 검증)
js = open(os.path.join(HERE, "static", "app.v45202.js"), encoding="utf-8").read()
ok("클라: 기프트픽 소수점 거절 · 정수 범위 · 합계/버튼 동기 함수 존재",
   "숫자만 입력해 주세요 · 소수점·음수는 넣을 수 없어요" in js
   and "function gpFeeValidQ(n)" in js and "function gpSyncQ()" in js
   and "go.disabled = !valid" in js)
ok("클라: 번개픽↔예약 할인 상호 배타 함수 존재",
   "function clearReserveQ()" in js and "function clearFlashQ()" in js
   and "if (mode === \"flash\" || mode === \"urgent\") { clearReserveQ(); }" in js)
ok("클라: 최소 심부름비 미달 CTA·제출·postRequest 차단 가드 존재",
   "function feeCheckQ()" in js and "function blockLowFeeQ()" in js
   and '["submitRequest", "submitFromBar", "postRequest"]' in js)

print(f"\n결과: {passed}/{passed + len(failed)} PASS")
if failed:
    print("실패:", failed)
    sys.exit(1)
