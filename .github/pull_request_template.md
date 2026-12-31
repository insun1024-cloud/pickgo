<!-- 픽런 PR 규칙: 1지시 = 1수정. 이 체크리스트가 비어 있으면 머지하지 않습니다. -->

## 1. 지시 1건 요약
- 스쿨님 지시(원문): 
- 이 PR 이 고치는 것 딱 1가지: 

## 2. 허용 파일 목록 (`--allow`, 정확한 경로만 · 폴더/글롭 금지)
- 
- 

## 3. 자동 관문 (PR 에 붙여 넣기)
- [ ] `python3 tools/scope_guard.py --base <base> --allow "<위 허용 파일들>"` → **PASS** (허용 목록 밖 변경 0줄)
- [ ] `python3 tools/test_ci_budget.py` → **PASS** (`.ci-budget.json` 예산 초과 0개)

## 4. 시각 비교 Diff 확인
- [ ] `python3 tools/snapshot_diff.py` → **PASS** (또는 변경 화면 390×844 · 360×800 전/후 스크린샷 첨부)
- 바뀐 화면: 
- 안 바뀐 화면: 

## 5. 롤백
- [ ] `git revert <SHA>` 로 5초 안에 되돌릴 수 있음 (버그 수정과 디자인 변경을 한 PR 에 섞지 않음)
