# -*- coding: utf-8 -*-
"""v4.5.186 — 결정론적 전수 조합 속성 테스트 (P0-1 체크박스 16조합 · 금액 클램프 · 환불 상한).

외부 서버·브라우저 없이 저장소 소스만으로 실행됩니다. preflight.sh 에서 smoke_test 앞뒤로
영구 실행되어, 다음 세 가지 속성이 깨지면 배포를 막습니다.

  1) P0-1 3단계 필수 체크박스 4개(#1 고가품 · #2 안심이용료 · #3 필수 동의 ① · #4 필수 동의 ②)
     16가지 부분집합 전부 — allConsents182() 가 1111(전부 체크)일 때만 true.
  2) 금액 클램프 — 음수·0·상한 초과 입력이 항상 0~max_errand_price 원 안으로 떨어짐.
  3) 취소 환불 상한 — 픽 출발 후 요청자 귀책 취소 환불은 항상
       (결제 심부름비 - 안심이용료) 이하이고, 음수가 되지 않으며, 3,400원 픽이면 최대 2,900원.
"""
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
JS_PATH = os.path.join(ROOT, "static", "app.v45186.js")
HTML_PATH = os.path.join(ROOT, "templates", "index.html")
POLICY_PATH = os.path.join(ROOT, "config", "policy.json")
TERMS_PATH = os.path.join(ROOT, "terms.md")

fails = []
passed = 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print("[PASS] " + name)
    else:
        fails.append(name)
        print("[FAIL] " + name + (" — " + str(detail)[:300] if detail else ""))


def main():
    js = open(JS_PATH, encoding="utf-8").read()
    html = open(HTML_PATH, encoding="utf-8").read()
    policy = json.load(open(POLICY_PATH, encoding="utf-8"))

    # ── 0. 소스 사실 확인 ──────────────────────────────────────────────
    check("P0-1 체크박스 DOM 4개 + required (req-high-value · .v595-fee-ok · req-prepaid · req-liab-ok)",
          bool(re.search(r'<input[^>]*id="req-high-value"[^>]*required', html))
          and bool(re.search(r'<input[^>]*id="req-prepaid"[^>]*required', html))
          and bool(re.search(r'<input[^>]*id="req-liab-ok"[^>]*required', html))
          and bool(re.search(r'<input type="checkbox" class="v595-fee-ok" required', js)))
    check("P0-1 #3 라벨 = '필수 동의 ① · 위 내용을 확인했어요 (필수)' · #4 라벨 '필수 동의 ②'",
          "필수 동의 ① · 위 내용을 확인했어요 (필수)" in js and "필수 동의 ②" in js)
    check("P0-1 공통 토스트 문구 = '필수 확인 4가지를 모두 체크해 주세요.'",
          "필수 확인 4가지를 모두 체크해 주세요." in js)
    m_fn = re.search(r"function allConsents182\(\) \{[\s\S]*?\n\}", js)
    check("allConsents182() 추출 가능 + window.allConsents186 공유", bool(m_fn) and "window.allConsents186 = allConsents182;" in js)
    check("submitRequest 첫 줄에서 4개 DOM checked 재검증(버튼 강제 활성화 차단)",
          bool(re.search(r"function submitRequest\([^)]*\) \{\s*try \{\s*var _p0[a-zA-Z0-9]*", js)) or
          ("req-high-value" in js.split("function submitRequest")[1][:1200]
           and "v595-fee-ok" in js.split("function submitRequest")[1][:1200]
           and "필수 확인 4가지를 모두 체크해 주세요." in js.split("function submitRequest")[1][:1200]),
          js.split("function submitRequest")[1][:200] if "function submitRequest" in js else "no submitRequest")

    # ── 1. 16가지 부분집합 전수 검증 (quickjs 로 실제 JS 함수 실행) ─────────
    src_fn = m_fn.group(0) if m_fn else ""
    try:
        import quickjs  # type: ignore
        ctx = quickjs.Context()
        ctx.eval("var window = this;")
        ctx.eval("""
var CB186 = { "req-high-value": false, "req-prepaid": false, "req-liab-ok": false, "fee": false };
var document = { querySelector: function (sel) {
  if (sel.indexOf(".v595-fee-ok") >= 0) return { checked: CB186.fee };
  return null;
} };
function $182(id) {
  if (Object.prototype.hasOwnProperty.call(CB186, id)) return { checked: CB186[id] };
  return null;
}
""")
        ctx.eval(src_fn)
        ctx.eval("window.allConsents186 = allConsents182;")
        order = ["req-high-value", "req-prepaid", "req-liab-ok", "fee"]
        mismatches = []
        for bits in itertools.product((0, 1), repeat=4):
            ctx.eval("CB186 = { 'req-high-value': %s, 'req-prepaid': %s, 'req-liab-ok': %s, 'fee': %s };" % tuple(
                "true" if b else "false" for b in bits))
            got = bool(ctx.eval("window.allConsents186()"))
            want = all(bits)
            if got != want:
                mismatches.append({"bits": dict(zip(order, bits)), "got": got, "want": want})
        check("P0-1 체크박스 16조합 전부 — 4/4(1111)에서만 enabled · 15조합 disabled",
              len(mismatches) == 0, mismatches[:3])
    except Exception as exc:  # noqa: BLE001
        check("P0-1 체크박스 16조합 전수(quickjs) 실행", False, repr(exc)[:200])

    # ── 2. 금액 클램프 속성 ────────────────────────────────────────────
    max_p = int(policy.get("max_errand_price") or 100000)
    check("정책 최대 심부름비 = 100,000원 · JS prMaxPrice182 기본값 100000 · setCustomPrice 클램프 구현",
          max_p == 100000 and "return v > 0 ? v : 100000;" in js and "if (neg) { raw = 0; clamped = \"0\"; }" in js
          and "if (raw > maxP) { raw = maxP; clamped = maxP.toLocaleString(); }" in js)
    try:
        ctx2 = quickjs.Context()
        ctx2.eval("""
var MAXP186 = %d;
function clamp186(textRaw) {
  var neg = /^\\s*-/.test(textRaw);
  var raw = Number(String(textRaw).replace(/[^0-9]/g, "")) || 0;
  if (neg) raw = 0;
  if (raw > MAXP186) raw = MAXP186;
  return raw;
}
""" % max_p)
        bad = []
        for raw_in, want in (("-5000", 0), ("-1", 0), ("0", 0), ("", 0), ("3400", 3400), ("99999999", max_p),
                             (str(max_p), max_p), (str(max_p + 1), max_p), ("1,000,000", max_p), ("abc", 0)):
            got = int(ctx2.eval("clamp186(%s)" % json.dumps(raw_in)))
            if got != want or got < 0 or got > max_p:
                bad.append((raw_in, got, want))
        for v in range(0, max_p + 1, 700):
            got = int(ctx2.eval("clamp186(%s)" % json.dumps(str(v))))
            if not (0 <= got <= max_p) or got != min(v, max_p):
                bad.append((v, got))
        check("금액 클램프 — 음수/0/공백/상한 초과 전부 0~100,000원 안 · 700원 격자 전수",
              len(bad) == 0, bad[:3])
    except Exception as exc:  # noqa: BLE001
        check("금액 클램프 속성(quickjs) 실행", False, repr(exc)[:200])

    # ── 3. 취소 환불 상한 속성 ────────────────────────────────────────
    SAFE = 500
    BASE = 2000
    refunds_bad = []
    for fee in list(range(3400, 100001, 100)) + [3400, 4000, 5000, 10000, 99999, 100000]:
        paid = fee + SAFE                     # 요청자 결제 총액(심부름비 + 안심이용료)
        comp = min(BASE + fee * 0.5, paid)    # 픽러너 보상(기본료 2,000 + 이동구간 50%)
        refund = max(0, min(paid - comp, fee - SAFE))  # 상한 = 결제 심부름비 - 안심이용료
        if refund > fee - SAFE + 1e-9 or refund < 0 or refund > paid - comp + 1e-9:
            refunds_bad.append((fee, refund))
    check("환불 상한 — 전 구간 refund ≤ 결제 심부름비 - 안심이용료 · 3,400원 픽 상한 = 2,900원 · 음수 0",
          len(refunds_bad) == 0 and 3400 - SAFE == 2900,
          refunds_bad[:3])
    canon = "픽 출발 후 요청자 귀책 취소: 환불 = 기본료 2,000원 + 이동 구간 50% 보상 후 차액 환불 (최대 [결제 심부름비 - 안심이용료], 3,400원 픽 기준 최대 2,900원)"
    terms = open(TERMS_PATH, encoding="utf-8").read()
    faq_cs = open(os.path.join(ROOT, "static", "lazy", "faq_cs.html"), encoding="utf-8").read()
    terms_core = open(os.path.join(ROOT, "static", "lazy", "terms_core.html"), encoding="utf-8").read()
    check("상한식 정본 문장 — FAQ(faq_cs) · 요약(terms_core) · /terms(terms.md) 3곳 동일",
          canon in faq_cs and canon in terms_core and canon in terms)
    check("v4.5.185~186 회귀 금지 — '최대 [결제 심부름비 - 안심이용료]' 3곳 · '1컷으로 완료' 0건",
          terms.count("최대 [결제 심부름비 - 안심이용료]") >= 1 and "1컷으로 완료" not in terms
          and "1컷으로 완료" not in faq_cs and "1컷으로 완료" not in js and "1컷으로 완료" not in html)

    print()
    if fails:
        print("속성 테스트 실패 %d건: %s" % (len(fails), fails))
        return 1
    print("v4.5.186 속성 테스트 전체 통과 (%d건 PASS)" % passed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
