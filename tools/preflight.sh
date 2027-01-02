#!/usr/bin/env bash
# 픽런 배포 전 원클릭 검증 (v4.5.188 — 0~4중 방어막 단일 관문) — 로컬 격리 실행 · SENTRY_DSN="" · 외부 서비스 무접촉
#
# 실행: bash tools/preflight.sh            (저장소 어디서나 OK)
#        KEEP_GOING=1 bash tools/preflight.sh  (실패해도 끝까지 돌려 전체 결과를 볼 때)
#
# 순서
#   0-0) tools/test_ci_budget.py       [다이어트 래칫] .ci-budget.json 예산 초과(증가) 1개라도 있으면 FAIL (v4.5.204 도구 보강)
#   0) tools/test_dead_overlap_audit.py  [0중] 중복 setInterval·CSS·사라진 DOM 참조 감사 + 안전 죽은 CSS 청소 + 번들 상한
#   1) tools/test_invariants.py        돈·보안 불변식 + 987/988 실브라우저
#   2) tools/test_copy_lint.py         오타·금지어 린트
#   2-1) tools/test_property_186.py    P0-1 체크박스 16조합 · 금액 클램프 · 환불 상한 속성 테스트
#   2-2) tools/test_static_guards.py   정적 금지 패턴 스캐너(trial: true · 010- · openModal( 등)
#   2-3) tools/test_sentry_scrub_198.py [P0] Sentry before_send/before_breadcrumb 개인정보 마스킹
#   3) tools/test_ocr_golden.py        OCR 파서 골든
#   4) tools/test_pricing_golden.py    요금 계산 골든
#   5) tools/test_placelabel_golden.py 장소 라벨 골든
#   6) smoke_test.py                   배포 패키지 스모크(자체 5099 포트)
#   7) 임시 로컬 서버(임의 포트 · 임시 DATA_DIR) 위에서
#        tools/playwright_ui_lint.py        UI·터치·16px·개인번호 린트
#        tools/playwright_regression_173.py 회귀 173
#        tools/playwright_e2e_flows.py      E2E 방어막(v4.5.186) — P0 동선·결제 fail-closed·정책 문구 (필수 차단 게이트)
#        tools/test_bug_guards_193.py       버그 차단 검사 3종(깨진 HTML 속성 · 390px 잘림/탭바 가림 · 비로그인 숫자 일치)
#        tools/test_v194_redesign.py        v4.5.197 묵직한 리디자인 검증(홈 신뢰 섹션 · 1층 헤더 · 금지품목 시트 · 한 줄 메뉴 · 빈 화면 · 1글자 검색)
#        (tests/snapshots/*.png 기준선이 있으면) tools/snapshot_diff.py 시각 회귀
#   8) tools/scope_guard.py (선택)     PICKRUN_SCOPE_BASE=v4.5.192-stable 일 때만 — 범위 밖 변경 0줄 확인
#
# 로그: ${PREFLIGHT_LOG_DIR:-/tmp/pickrun_preflight_<시각>}/NN_*.log
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
export SENTRY_DSN=""
unset CLARITY_PROJECT_ID
# v4.5.214 로컬 가드 전용 — PG 미연동 체험 접수(beta_trial) 허용(운영 Render env 와 무관)
export PICKRUN_BETA_TRIAL_OK=1

if [ -z "${PREFLIGHT_LOG_DIR:-}" ]; then
  PREFLIGHT_LOG_DIR="/tmp/pickrun_preflight_$(date +%Y%m%d_%H%M%S)"
fi
mkdir -p "$PREFLIGHT_LOG_DIR"
LOGDIR="$PREFLIGHT_LOG_DIR"
KEEP_GOING="${KEEP_GOING:-0}"
PY="${PYTHON:-python3}"
# v4.5.214 서명 세션 비밀키 — 임시 실행 1회용(서버·가드 테스트가 같은 값을 상속, 외부 노출 0)
export PICKGO_SESSION_SECRET="${PICKGO_SESSION_SECRET:-$(python3 -c 'import secrets;print(secrets.token_hex(32))')}"

PASS=0
FAIL=0
FAILED_LIST=""
declare -a RESULTS=()

run_step() {
  local name="$1"; shift
  local log="$LOGDIR/$(printf '%02d' $((PASS + FAIL + 1)))_${name}.log"
  echo "── [$((PASS + FAIL + 1))] $name …"
  "$@" >"$log" 2>&1
  local rc=$?
  if [ $rc -eq 0 ]; then
    PASS=$((PASS + 1))
    RESULTS+=("PASS  $name  ($(tail -n 1 "$log" | cut -c1-120))")
    echo "   PASS  $name — $(tail -n 1 "$log" | cut -c1-140)"
  else
    FAIL=$((FAIL + 1))
    FAILED_LIST="$FAILED_LIST $name"
    RESULTS+=("FAIL  $name  → $log")
    echo "   FAIL  $name (exit $rc) — $log"
    echo "   ── 마지막 줄: $(tail -n 3 "$log" | tr '\n' ' ' | cut -c1-260)"
    if [ "$KEEP_GOING" != "1" ]; then
      summary
      exit 1
    fi
  fi
}

summary() {
  echo
  echo "════════ 프리플라이트 결과 ($ROOT) ════════"
  for r in "${RESULTS[@]}"; do echo "  $r"; done
  echo "  ── PASS $PASS · FAIL $FAIL · 로그 $LOGDIR"
}

# ── 0~6: 서버 없이 도는 검사들 (0중 감사가 먼저 안전 청소를 끝냅니다) ────────
run_step "test_ci_budget"       "$PY" tools/test_ci_budget.py
run_step "test_dead_overlap_audit" "$PY" tools/test_dead_overlap_audit.py
run_step "test_invariants"      "$PY" tools/test_invariants.py
run_step "test_copy_lint"       "$PY" tools/test_copy_lint.py
run_step "test_property_186"    "$PY" tools/test_property_186.py
run_step "test_static_guards"   "$PY" tools/test_static_guards.py
run_step "test_sentry_scrub_198" "$PY" tools/test_sentry_scrub_198.py
run_step "test_pricing_guards_198" "$PY" tools/test_pricing_guards_198.py
run_step "test_ocr_golden"      "$PY" tools/test_ocr_golden.py
run_step "test_pricing_golden"  "$PY" tools/test_pricing_golden.py
run_step "test_placelabel_golden" "$PY" tools/test_placelabel_golden.py
run_step "smoke_test"           "$PY" smoke_test.py

# ── 7: 임시 로컬 서버 위에서 Playwright 검사 ────────────────────────────────
BASE_URL="${PICKRUN_BASE:-}"
SERVER_PID=""
PF_PORT_FILE="$(mktemp /tmp/pf_port_XXXXXX)"
if [ -z "$BASE_URL" ]; then
  PF_PORT_FILE="$PF_PORT_FILE" "$PY" - <<'PY' >"$LOGDIR/local_server.log" 2>&1 &
import os, socket, subprocess, sys, tempfile
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ)
env["DATA_DIR"] = tempfile.mkdtemp(prefix="pr183-preflight-")
env["PORT"] = str(port)
env["SENTRY_DSN"] = ""
env.pop("CLARITY_PROJECT_ID", None)
with open(os.environ["PF_PORT_FILE"], "w") as f:
    f.write(str(port))
p = subprocess.Popen([sys.executable, "app.py"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
p.wait()
PY
  SERVER_PID=$!
  for _ in $(seq 1 100); do
    if [ -s "$PF_PORT_FILE" ]; then break; fi
    sleep 0.3
  done
  PORT_NUM="$(cat "$PF_PORT_FILE" 2>/dev/null || true)"
  if [ -n "$PORT_NUM" ]; then BASE_URL="http://127.0.0.1:$PORT_NUM"; fi
  # 헬스체크 대기
  for _ in $(seq 1 100); do
    if "$PY" -c "import urllib.request,sys; urllib.request.urlopen('${BASE_URL}/healthz', timeout=2).read()" >/dev/null 2>&1; then break; fi
    sleep 0.4
  done
fi

cleanup() {
  if [ -n "$SERVER_PID" ]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -f "$PF_PORT_FILE"
}
trap cleanup EXIT

if [ -z "$BASE_URL" ]; then
  echo "   FAIL  로컬 임시 서버를 띄우지 못했어요 — $LOGDIR/local_server.log"
  FAIL=$((FAIL + 1))
  FAILED_LIST="$FAILED_LIST local_server"
else
  export PICKRUN_BASE="$BASE_URL"
  echo "── 로컬 임시 서버: $PICKRUN_BASE"
  run_step "playwright_ui_lint"      "$PY" tools/playwright_ui_lint.py
  run_step "playwright_regression_173" "$PY" tools/playwright_regression_173.py
  run_step "playwright_e2e_flows"    "$PY" tools/playwright_e2e_flows.py
  run_step "test_bug_guards_193"     "$PY" tools/test_bug_guards_193.py
  run_step "test_v194_redesign"      "$PY" tools/test_v194_redesign.py
  run_step "test_swipe_back_196"     "$PY" tools/test_swipe_back_196.py
  run_step "test_motion_cls_197"     "$PY" tools/test_motion_cls_197.py
  run_step "test_ui_guards_198"      "$PY" tools/test_ui_guards_198.py
  run_step "test_price_ssot_199"     "$PY" tools/test_price_ssot_199.py
  run_step "test_v200_4fixes"       "$PY" tools/test_v200_4fixes.py
  run_step "test_v201_backlog"      "$PY" tools/test_v201_backlog.py
  run_step "test_v202_guards"       "$PY" tools/test_v202_guards.py
  run_step "test_critical3_203"     "$PY" tools/test_critical3_203.py
  run_step "test_v204_guards"       "$PY" tools/test_v204_guards.py
  run_step "test_v205_ai_guard"     "$PY" tools/test_v205_ai_guard.py
  run_step "test_v206_home_top"     "$PY" tools/test_v206_home_top.py
  run_step "test_v207_distance_guard" "$PY" tools/test_v207_distance_guard.py
  run_step "test_v208_step2_guard"  "$PY" tools/test_v208_step2_guard.py
  run_step "test_v209_step1_polish" "$PY" tools/test_v209_step1_polish.py
  run_step "test_v210_final_guards" "$PY" tools/test_v210_final_guards.py
  run_step "test_v211_guards"       "$PY" tools/test_v211_guards.py
  run_step "test_v212_guards"       "$PY" tools/test_v212_guards.py
  run_step "test_v213_guards"       "$PY" tools/test_v213_guards.py
  run_step "test_v214_guards"       "$PY" tools/test_v214_guards.py
  run_step "test_v215_guards"       "$PY" tools/test_v215_guards.py
  run_step "test_v216_guards"       "$PY" tools/test_v216_guards.py
  run_step "test_v217_guards"       "$PY" tools/test_v217_guards.py
  run_step "test_v218_guards"       "$PY" tools/test_v218_guards.py
  run_step "test_v219_guards"       "$PY" tools/test_v219_guards.py
  run_step "test_v220_guards"       "$PY" tools/test_v220_guards.py
  run_step "test_v221_guards"       "$PY" tools/test_v221_guards.py
  run_step "test_v222_guards"       "$PY" tools/test_v222_guards.py
  run_step "test_v223_guards"       "$PY" tools/test_v223_guards.py
  run_step "test_v224_guards"       "$PY" tools/test_v224_guards.py
  run_step "test_v225_guards"       "$PY" tools/test_v225_guards.py
  run_step "test_v226_guards"       "$PY" tools/test_v226_guards.py
  if [ -f tests/snapshots/home.png ] && [ "${PICKRUN_SKIP_SNAPSHOT:-0}" != "1" ]; then
    run_step "snapshot_diff" "$PY" tools/snapshot_diff.py
  fi
fi

# ── 8: 범위 잠금장치(선택) — PICKRUN_SCOPE_BASE=v4.5.192-stable 처럼 기준 커밋을 주면 실행 ──
if [ -n "${PICKRUN_SCOPE_BASE:-}" ]; then
  run_step "scope_guard" "$PY" tools/scope_guard.py --base "$PICKRUN_SCOPE_BASE"
fi

cleanup
trap - EXIT

summary
if [ "$FAIL" -ne 0 ]; then
  echo "실패:$FAILED_LIST"
  exit 1
fi
echo "전체 통과 — 배포 가능."
exit 0
