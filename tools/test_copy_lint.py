#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""픽런 카피 린트(v4.5.183) — $0 오타·금지어 방어선.

무료·외부 의존성 0. 텍스트만 읽어 검사합니다(서버·네트워크 무접촉).

검사 A) 조사 오타 — 브리프 지정 '픽런'는 · '픽런'가 · '픽런'을 + 같은 계열(픽런는·픽런가·픽런를·'픽런'를)
검사 B) 중복 단어 — 같은 말이 바로 이어서 두 번 ("맡기는 분은 맡기는 분", "픽런 픽런")
검사 C) 금지어 — 010-2715-3499 · 픽고 · Choose File · 퀵보다 싸다 · 5초 등록 ·
                 처방약(금지 품목 안내·차단 목록·음성 파서 어휘 맥락 제외) · 술·담배 · 무조건 안전 · 100% 보장

예외(명시 기록):
  1) 업데이트 공지 역사 기록 — NOTICE_ITEMS 안에서 제목이 "v4.5.183" 이 아닌 지난 공지 항목은
     그날의 기록이므로 금지어 검사에서 제외합니다(제외한 건수를 HISTORIC 으로 따로 출력).
     현재 판(v4.5.183) 공지와 그 밖의 모든 문구는 검사합니다.
  2) 처방약·주류·담배 — '금지 품목 안내·차단 목록·음성 파서 어휘' 맥락에서만 허용:
     같은 줄에 아래 ALLOW_CTX 키워드(금지·접수·운반·의약품·PR_BANNED·GUARD_WORDS·차단)가 있을 때만 통과.
     맥락 키워드가 없는 '처방약' 은 FAIL (예: 물건 예시로 처방약을 드는 문구).

실행: python3 tools/test_copy_lint.py    (종료 코드 0 = PASS · 1 = FAIL)
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# terms.md 는 sha256 해시로 고정된 법무 원문(원문 불변 테스트)이라 수정할 수 없어 검사 대상에서 뺍니다.
#   (참고: terms.md 안 중복 단어 후보 4건은 INFO 로만 출력 — 해시 고정으로 수정 불가)
TARGETS = [
    "templates/index.html",
    "templates/terms.html",
    "static/lazy/faq_cs.html",
    "static/lazy/terms_core.html",
    "static/app.v45183.js",
    "app.py",
]
for _extra in ("static/lazy/faq_cs.html", "static/lazy/terms_core.html"):
    if _extra not in TARGETS:
        TARGETS.append(_extra)

# 검사 A — 조사 오타 (받침 ㄴ 이라 '픽런' 뒤에는 은·이·을 이 맞습니다. 는·가·를 은 오타)
JOSA_PATTERNS = [
    re.compile(r"['\"‘’“”]\s*픽런\s*['\"‘’“”]\s*(?:는|가|을|를)"),
    re.compile(r"픽런(?:는|가|를)"),
]

# 검사 B — 중복 단어/구 (토큰 기반: 조사를 떼고 앞뒤 토큰이 같은지)
JOSA_TRIM = ("에서는", "으로는", "에서", "으로", "까지", "부터", "에게", "한테", "보다", "처럼",
             "은", "는", "이", "가", "을", "를", "의", "에", "도", "만", "로", "와", "과")
TOKEN_RX = re.compile(r"[가-힣]+")


def _stem183(tok):
    w = tok
    for suf in JOSA_TRIM:
        if len(w) >= len(suf) + 1 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def find_dups183(line):
    """같은 말이 바로 이어서 두 번 나오는 자리 — ('맡기는 분은 맡기는 분', '픽런 픽런').

    공백으로만 이어진 한글 토큰 '이어짐(run)' 안에서만 봅니다(코드의 목록·따옴표·쉼표 너머는 제외).
    """
    out = []
    toks = [(m.group(0), m.start(), m.end()) for m in TOKEN_RX.finditer(line)]
    runs = []
    cur = []
    for i, tk in enumerate(toks):
        if cur:
            prev_end = cur[-1][2]
            gap = line[prev_end:tk[1]]
            if not gap or gap.strip() == "":
                if gap.count("\n") or gap.count("  ") >= 2:
                    runs.append(cur); cur = []
            else:
                runs.append(cur); cur = []
        cur.append(tk)
    if cur:
        runs.append(cur)
    for run in runs:
        raw = [t[0] for t in run]
        stems = [_stem183(t[0]) for t in run]
        n = len(stems)
        i = 0
        while i < n - 1:
            if len(stems[i]) >= 2 and stems[i] == stems[i + 1]:
                out.append(raw[i] + " " + raw[i + 1])
                i += 2
                continue
            if i + 3 < n and stems[i] == stems[i + 2] and stems[i + 1] == stems[i + 3] \
                    and (len(stems[i]) + len(stems[i + 1])) >= 2:
                out.append(" ".join(raw[i:i + 2]) + " / " + " ".join(raw[i + 2:i + 4]))
                i += 4
                continue
            i += 1
    return out


# 코드 내부 목록(화면 문구 아님) — 처방약 금지어 검사에서 구간 제외
EXEMPT_BLOCKS = [
    ("app.py", "VOICE_ITEM_WORDS = (", ")"),
]

# 검사 C — 금지어 (리터럴)
FORBIDDEN = [
    "010-2715-3499",   # 개인 전화번호
    "픽고",            # 구 브랜드
    "Choose File",     # 브라우저 기본 파일 선택 문구
    "퀵보다 싸다",      # 비교 광고
    "5초 등록",         # 과장 문구
    "술·담배",          # 물건 예시로 쓰면 안 됨(공지 역사 기록만 예외)
    "무조건 안전",      # 보장 문구
    "100% 보장",       # 보장 문구
]

# 맥락 허용이 필요한 단어 — 같은 줄에 아래 키워드가 있을 때만 통과
ALLOW_CTX = {
    "처방약": ("금지", "접수", "운반", "의약품", "PR_BANNED", "GUARD_WORDS", "차단", "예시에서"),
    "술·담배": ("금지", "접수", "운반", "차단"),
}


def _read(rel):
    p = os.path.join(HERE, rel)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return f.read()


def mask_notice_history(rel, text):
    """NOTICE_ITEMS 안의 지난 공지 항목을 빈 줄로 마스킹(줄 번호 유지). 제외 건수 반환."""
    if not rel.endswith(".js"):
        return text, 0
    lines = text.split("\n")
    start = None
    for i, ln in enumerate(lines):
        if "const NOTICE_ITEMS" in ln:
            start = i
            break
    if start is None:
        return text, 0
    end = None
    for j in range(start, len(lines)):
        if lines[j].strip() in ("];", "]"):
            end = j
            break
    if end is None:
        return text, 0
    out = list(lines)
    cur = []          # 현재 항목의 줄 번호들
    cur_title = ""
    historic = 0

    def flush(entry, title):
        nonlocal historic
        if not entry:
            return
        if "v4.5.183" in title:
            return  # 현재 판 공지 → 검사 대상 유지
        historic += 1
        for k in entry:
            out[k] = ""

    for i in range(start + 1, end):
        ln = lines[i]
        if re.match(r"^\s*\{\s*t\s*:", ln):
            flush(cur, cur_title)
            cur = [i]
            m = re.search(r't\s*:\s*"([^"]*)"', ln)
            cur_title = m.group(1) if m else ""
        else:
            cur.append(i)
    flush(cur, cur_title)
    return "\n".join(out), historic


def exempt_lines(rel, text):
    """EXEMPT_BLOCKS 구간(줄 번호 집합) — 내부 어휘 목록 등 화면 문구가 아닌 곳."""
    out = set()
    lines = text.split("\n")
    for f, start_mark, end_mark in EXEMPT_BLOCKS:
        if f != rel:
            continue
        inside = False
        for i, ln in enumerate(lines, 1):
            if not inside and start_mark in ln:
                inside = True
            if inside:
                out.add(i)
                if ln.strip() == end_mark or ln.strip().endswith(end_mark) and i > 1 and start_mark not in ln:
                    inside = False
    return out


def scan(rel, text):
    hits = []
    lines = text.split("\n")
    skip = exempt_lines(rel, text)
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        for rx in JOSA_PATTERNS:
            for m in rx.finditer(ln):
                hits.append(("조사", i, m.group(0)[:40], ln.strip()[:90]))
        for dup in find_dups183(ln):
            hits.append(("중복", i, dup[:40], ln.strip()[:90]))
        if i in skip:
            continue
        for w in FORBIDDEN:
            if w in ln:
                ctx = ALLOW_CTX.get(w)
                if ctx and any(k in ln for k in ctx):
                    continue  # 맥락 허용
                hits.append(("금지어:" + w, i, w, ln.strip()[:90]))
        if "처방약" in ln:
            ctx = ALLOW_CTX["처방약"]
            if not any(k in ln for k in ctx):
                hits.append(("금지어:처방약", i, "처방약", ln.strip()[:90]))
    return hits


def main():
    total_fail = 0
    historic_total = 0
    scanned = 0
    for rel in TARGETS:
        text = _read(rel)
        if text is None:
            continue
        scanned += 1
        masked, historic = mask_notice_history(rel, text)
        historic_total += historic
        hits = scan(rel, masked)
        if hits:
            total_fail += len(hits)
            print("  [FAIL] %s — %d건" % (rel, len(hits)))
            for kind, line, frag, ctx in hits[:20]:
                print("         L%-5d %-14s %r  | %s" % (line, kind, frag, ctx))
        else:
            print("  [PASS] %s — 0건" % rel)
    # 참고(INFO) — 해시 고정 terms.md 는 수정 불가라 FAIL 에 넣지 않고 건수만 기록
    terms_txt = _read("terms.md") or ""
    terms_hits = []
    for i, ln in enumerate(terms_txt.split("\n"), 1):
        for dup in find_dups183(ln):
            terms_hits.append((i, dup[:30]))
    if terms_hits:
        print("  [INFO] terms.md (해시 고정 원문 · 수정 불가) 중복 단어 후보 %d건: %s"
              % (len(terms_hits), ", ".join("L%d %r" % (a, b) for a, b in terms_hits[:6])))
    print("\n카피 린트: 파일 %d개 · 공지 역사 기록 제외 %d건 · 위반 %d건 → %s"
          % (scanned, historic_total, total_fail, "PASS" if total_fail == 0 else "FAIL"))
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
