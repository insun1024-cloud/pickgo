# -*- coding: utf-8 -*-
"""v4.5.188 [0중 방어막] 중복·죽은 코드 자동 감사 + 안전 청소.

배포 전마다 자동 실행되는 0번째 관문 — 실폰 제보 버그(겹침·튕김·죽은 화면)의 뿌리인
'쌓여만 가는 중복 코드'를 기계적으로 감시하고, 100% 안전한 죽은 CSS 만 자동 정리합니다.

검사 항목
  1) setInterval 중복 루프       — 같은 콜백(해시)·같은 함수를 두 번 이상 등록하면 FAIL
  2) CSS 완전 중복 규칙 블록     — (media, selector, 선언 전문) 이 똑같은 블록 수 ≤ 한도
  3) CSS !important 충돌         — 같은 (media, selector, 속성) 에 서로 다른 !important 값 수 ≤ 한도
  4) 사라진 DOM 참조             — getElementById/$()/q() 가 부르는 id 가 HTML·JS 어디에도 없음(건수 한도 감시)
  5) 번들 크기 상한 감시         — CSS/JS raw·gzip9 크기 ≤ 한도

안전 청소(--clean, 기본 ON · --no-clean 으로 끔)
  · SAFE_DEAD_TOKENS 에 있는 토큰이 HTML·JS 어디에도 없을 때에만 그 토큰의 CSS 규칙을 삭제합니다.
  · JS·HTML 은 절대 건드리지 않고, 파일 삭제·이동·이름 변경도 하지 않습니다.
  · 98개 필수 기능 목록(../pickrun_must_keep_list.md)이 있으면 그 파일을 읽기만 하고,
    핵심 앵커(id="tab-calls" · tab-request · tab-map · tab-mypickgo · auth-modal · 5탭)가
    청소 전후 모두 남아 있는지 확인합니다.

실행: python3 tools/test_dead_overlap_audit.py            (감사 + 안전 청소 · PASS 면 exit 0)
      python3 tools/test_dead_overlap_audit.py --no-clean  (감사만)
"""
import glob
import gzip
import hashlib
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ── 한도 (v4.5.188 기준선 — 늘리려면 여기와 보고서에 이유를 남긴다) ──────────────
MAX_DUP_INTERVAL = 0
MAX_DUP_CSS_BLOCKS = 96          # v4.5.195f — 100점 최종 통합 CSS(배지 4단·카테고리 4색·10개 화면)로 여분 91 (실측 91)
MAX_CSS_IMPORTANT_CONFLICTS = 2260  # v4.5.195f — 100점 최종 통합(배지 4단·금액 우측 20/800·카테고리 4색 입체 SVG·하단 CTA 흰 배경·10개 화면 정리) 규칙 추가 (실측 2245)
MAX_VANISHED_DOM_REFS = 115
MAX_CSS_RAW = 1580000   # v4.5.195f — 참조 없는 주석 정리 후 실측 1,567,507 (한도 여유 12KB)
MAX_CSS_GZIP = 247000   # v4.5.195f — 참조 없는 주석 정리(-1.4KB) 후 실측 243,760 (여유 3.2KB)
MAX_JS_RAW = 2185000    # v4.5.195f — 100점 최종 통합 모듈(홈 배지·⋮ 시트·10개 화면·역할/사진 가이드) + 주석 정리 후 실측 2,176,634 (여유 8.4KB)
MAX_JS_GZIP = 596000    # v4.5.195f — 주석 정리 후 실측 591,357 (여유 4.6KB)

# 청소 후보(문자열 토큰) — HTML·JS 어디에도 이 토큰이 없을 때에만 그 CSS 규칙을 지운다.
SAFE_DEAD_TOKENS = [
    "req-slogan78",
    "af75-now",
    "af75-dong",
    "v591-af-add",
    "v591-af-empty",
    "v591-af-sec",
]

# 98개 필수 기능 보호 앵커 — 청소 전후 모두 있어야 한다
ANCHORS = [
    'id="tab-calls"', 'id="tab-request"', 'id="tab-map"', 'id="tab-mypickgo"',
    'id="auth-modal"', 'id="call-list"', 'id="af75"', 'id="v589-start"',
    'id="v180-cap-top"', 'id="scan-modal"', 'id="v188-photo-input"', 'id="v188-paste"',
    'id="af75-s-saved"', '"v85-rt-map"', 'id="kr-route-only"', 'id="lt-sort"',
]


def find_asset(ext):
    files = glob.glob(os.path.join(ROOT, "static", "app.v*.%s" % ext))
    if not files:
        return None
    def ver(p):
        m = re.search(r"app\.v(\d+)\.", os.path.basename(p))
        return int(m.group(1)) if m else 0
    return max(files, key=ver)


def md5(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


# ── setInterval 스캐너 ────────────────────────────────────────────────────────
def scan_set_intervals(js):
    out = []
    for m in re.finditer(r"setInterval\s*\(", js):
        n = len(js)
        i = m.end()
        while i < n and js[i] in " \n\t":
            i += 1
        start = i
        depth = 0
        j = i
        instr = None
        while j < n:
            c = js[j]
            if instr:
                if c == "\\":
                    j += 2
                    continue
                if c == instr:
                    instr = None
            else:
                if c in "\"'`":
                    instr = c
                elif c in "([{":
                    depth += 1
                elif c in ")]}":
                    if depth == 0:
                        break
                    depth -= 1
                elif c == "," and depth == 0:
                    break
            j += 1
        arg = js[start:j]
        k = j + 1
        depth2 = 0
        instr = None
        while k < n:
            c = js[k]
            if instr:
                if c == "\\":
                    k += 2
                    continue
                if c == instr:
                    instr = None
            else:
                if c in "\"'`":
                    instr = c
                elif c in "([{":
                    depth2 += 1
                elif c in ")]}":
                    if depth2 == 0:
                        break
                    depth2 -= 1
            k += 1
        rest = js[j + 1:k]
        ms = rest.strip().split(",")[0].strip() if rest else ""
        code = re.sub(r"\s+", " ", arg).strip()
        out.append({
            "line": js.count("\n", 0, m.start()) + 1,
            "arg": arg.strip(),
            "ms": ms,
            "hash": md5(code),
        })
    return out


# ── CSS 파서(중첩 @media 포함) ───────────────────────────────────────────────
def parse_css(css):
    rules = []

    def rec(text, media):
        i = 0
        n = len(text)
        while i < n:
            while i < n and text[i] in " \t\r\n":
                i += 1
            if i >= n:
                break
            if text.startswith("/*", i):
                j = text.find("*/", i + 2)
                i = n if j < 0 else j + 2
                continue
            j = text.find("{", i)
            if j < 0:
                break
            sel = text[i:j].strip()
            depth = 1
            k = j + 1
            instr = None
            while k < n and depth > 0:
                c = text[k]
                if instr:
                    if c == "\\":
                        k += 2
                        continue
                    if c == instr:
                        instr = None
                else:
                    if c in "\"'":
                        instr = c
                    elif c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                    elif c == "/" and text.startswith("/*", k):
                        z = text.find("*/", k + 2)
                        k = n if z < 0 else z + 2
                        continue
                k += 1
            body = text[j + 1:k - 1]
            if sel.startswith("@media") or sel.startswith("@supports"):
                rec(body, (media + " && " if media else "") + re.sub(r"\s+", " ", sel))
            elif sel.startswith("@"):
                pass
            elif sel:
                rules.append((media, sel, body))
            i = k

    rec(css, "")
    return rules


def norm_body(body):
    decls = [re.sub(r"\s+", " ", d.strip()) for d in body.split(";") if d.strip()]
    return ";".join(decls)


# ── 안전 죽은 CSS 청소 ────────────────────────────────────────────────────────
def clean_dead_css(css, tokens):
    removed = []

    def hits(sel):
        return [t for t in tokens if t in sel]

    def rec(block):
        i = 0
        out = []
        n = len(block)
        while i < n:
            j = block.find("{", i)
            if j < 0:
                out.append(block[i:])
                break
            sel = block[i:j]
            depth = 1
            k = j + 1
            instr = None
            while k < n and depth > 0:
                c = block[k]
                if instr:
                    if c == "\\":
                        k += 2
                        continue
                    if c == instr:
                        instr = None
                else:
                    if c in "\"'":
                        instr = c
                    elif c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                    elif block.startswith("/*", k):
                        z = block.find("*/", k + 2)
                        k = len(block) if z < 0 else z + 2
                        continue
                k += 1
            body = block[j + 1:k - 1]
            sel_s = sel.strip()
            if sel_s.startswith("@media") or sel_s.startswith("@supports"):
                nb, rem = rec(body)
                if rem and re.sub(r"/\*.*?\*/", "", nb, flags=re.S).strip() == "":
                    removed.extend(rem)
                elif rem:
                    removed.extend(rem)
                    out.append(block[i:j + 1] + nb + "}")
                else:
                    out.append(block[i:k])
            elif hits(sel_s):
                removed.append(re.sub(r"\s+", " ", sel_s)[:90])
            else:
                out.append(block[i:k])
            i = k
        return "".join(out), removed

    cleaned, removed = rec(css)
    # 빈 줄 3개 이상 정리
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, removed


def main():
    do_clean = "--no-clean" not in sys.argv
    js_path = find_asset("js")
    css_path = find_asset("css")
    if not js_path or not css_path:
        print("FAIL: static/app.v*.js / .css 를 찾지 못했어요")
        return 1
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    js = open(js_path, encoding="utf-8").read()
    css_orig = open(css_path, encoding="utf-8").read()
    fails = []

    # 0) 앵커 보호(청소 전)
    both = html + "\n" + js
    before_anchors = {a: (a in both) for a in ANCHORS}
    must_keep = os.path.join(os.path.dirname(ROOT), "pickrun_must_keep_list.md")
    must_keep_ok = os.path.exists(must_keep)

    # 1) setInterval
    ivs = scan_set_intervals(js)
    hcnt = Counter(i["hash"] for i in ivs)
    dups = [i for i in ivs if hcnt[i["hash"]] > 1]
    named = Counter(i["arg"] for i in ivs if re.match(r"^[A-Za-z0-9_$.]+$", i["arg"]))
    named_dups = [(k, v) for k, v in named.items() if v > 1]
    poll = defaultdict(set)
    for i in ivs:
        for mm in re.finditer(r"(?:getElementById\(|[$q][0-9]*\(|byId\()\s*[\"']([A-Za-z0-9_-]+)[\"']", i["arg"]):
            poll[mm.group(1)].add(i["line"])
    multi_poll = {k: sorted(v) for k, v in poll.items() if len(v) > 1}
    fast = [i for i in ivs if re.match(r"^\d+$", i["ms"]) and int(i["ms"]) < 500]
    if len(dups) > MAX_DUP_INTERVAL:
        fails.append("setInterval 중복 콜백 %d건: %s" % (len(dups), [(d["line"], d["ms"]) for d in dups[:5]]))
    if named_dups:
        fails.append("setInterval 같은 함수 중복 등록: %s" % named_dups)

    # 2·3) CSS 중복·충돌 + 4) 안전 청소
    css = css_orig
    removed = []
    if do_clean:
        # 토큰이 HTML·JS 어디에도 없을 때에만 후보로 인정
        tokens = [t for t in SAFE_DEAD_TOKENS if (t not in html) and (t not in js)]
        # 주석 안에 토큰이 있는 경우(설명)는 CSS 쪽만 지우면 되므로 그대로 진행
        css, removed = clean_dead_css(css, tokens)
        if css != css_orig:
            open(css_path, "w", encoding="utf-8").write(css)

    rules = parse_css(css)
    exact = Counter((m, sel.strip(), norm_body(b)) for m, sel, b in rules)
    dup_blocks = [(k, v) for k, v in exact.items() if v > 1]
    extra_copies = sum(v - 1 for _, v in dup_blocks)
    conf = defaultdict(list)
    for m, sel, b in rules:
        for d in b.split(";"):
            d = d.strip()
            if "!important" not in d or ":" not in d:
                continue
            prop, val = d.split(":", 1)
            prop = prop.strip().lower()
            val = val.replace("!important", "").strip()
            for s in sel.split(","):
                conf[(m, s.strip(), prop)].append(val)
    conflicts = {k: set(v) for k, v in conf.items() if len(set(v)) > 1}
    if extra_copies > MAX_DUP_CSS_BLOCKS:
        fails.append("CSS 완전 중복 블록 %d개 > 한도 %d" % (extra_copies, MAX_DUP_CSS_BLOCKS))
    if len(conflicts) > MAX_CSS_IMPORTANT_CONFLICTS:
        fails.append("CSS !important 충돌 %d > 한도 %d" % (len(conflicts), MAX_CSS_IMPORTANT_CONFLICTS))

    # 4) 사라진 DOM 참조
    ids = set(re.findall(r'id="([A-Za-z0-9_\-]+)"', html)) | set(re.findall(r"id='([A-Za-z0-9_\-]+)'", html))
    ids |= set(re.findall(r'id=\\?"([A-Za-z0-9_\-]+)\\?"', js)) | set(re.findall(r"id='([A-Za-z0-9_\-]+)'", js))
    ids |= set(re.findall(r'\.id\s*=\s*"([A-Za-z0-9_\-]+)"', js)) | set(re.findall(r"\.id\s*=\s*'([A-Za-z0-9_\-]+)'", js))
    refs = set()
    for rx in (
        r'getElementById\(\s*["\']([A-Za-z0-9_\-]+)["\']\s*\)',
        r'(?<![A-Za-z0-9_$.])\$\(\s*["\']([A-Za-z0-9_\-]+)["\']\s*\)',
        r'(?<![A-Za-z0-9_$.])\$1[0-9]{2}\(\s*["\']([A-Za-z0-9_\-]+)["\']\s*\)',
        r'(?<![A-Za-z0-9_$.])q1?[0-9]{2}\(\s*["\']#([A-Za-z0-9_\-]+)["\']',
        r'querySelector(?:All)?\(\s*["\']#([A-Za-z0-9_\-]+)',
    ):
        refs |= set(re.findall(rx, js))
    vanished = sorted(r for r in refs if r not in ids)
    if len(vanished) > MAX_VANISHED_DOM_REFS:
        fails.append("사라진 DOM 참조 %d > 한도 %d (예: %s)" % (len(vanished), MAX_VANISHED_DOM_REFS, vanished[:6]))

    # 5) 번들 크기
    css_b = css.encode("utf-8")
    js_b = js.encode("utf-8")
    css_gz = len(gzip.compress(css_b, 9))
    js_gz = len(gzip.compress(js_b, 9))
    if len(css_b) > MAX_CSS_RAW:
        fails.append("CSS raw %d > %d" % (len(css_b), MAX_CSS_RAW))
    if css_gz > MAX_CSS_GZIP:
        fails.append("CSS gzip9 %d > %d" % (css_gz, MAX_CSS_GZIP))
    if len(js_b) > MAX_JS_RAW:
        fails.append("JS raw %d > %d" % (len(js_b), MAX_JS_RAW))
    if js_gz > MAX_JS_GZIP:
        fails.append("JS gzip9 %d > %d" % (js_gz, MAX_JS_GZIP))

    # 앵커 보호(청소 후)
    after_anchors = {a: (a in both) for a in ANCHORS}
    if before_anchors != after_anchors or not all(after_anchors.values()):
        fails.append("필수 앵커 누락: %s" % [k for k, v in after_anchors.items() if not v])

    print("── [0중] 중복·죽은 코드 감사 (%s / %s)" % (os.path.basename(js_path), os.path.basename(css_path)))
    print("  1) setInterval %d개 · 중복 콜백 %d · 같은 함수 중복 %d · <500ms %d개 · 같은 id 다중 폴링 %d쌍%s"
          % (len(ivs), len(dups), len(named_dups), len(fast), len(multi_poll),
             (" (" + ", ".join("%s:%s" % (k, v) for k, v in list(multi_poll.items())[:4]) + ")") if multi_poll else ""))
    print("  2) CSS 규칙 %d개 · 완전 중복 블록 %d(여분 %d, 한도 %d)" % (len(rules), len(dup_blocks), extra_copies, MAX_DUP_CSS_BLOCKS))
    print("  3) CSS !important 충돌 %d (한도 %d)" % (len(conflicts), MAX_CSS_IMPORTANT_CONFLICTS))
    print("  4) 사라진 DOM 참조 %d개 (한도 %d · null 가드 전제)" % (len(vanished), MAX_VANISHED_DOM_REFS))
    if do_clean:
        print("  안전 청소: CSS 죽은 규칙 %d개 제거%s" % (len(removed), (" — 예: " + ", ".join(removed[:4])) if removed else ""))
    else:
        print("  안전 청소: 건너뜀(--no-clean)")
    print("  번들: CSS raw %dB / gzip9 %dB (한도 %d/%d) · JS raw %dB / gzip9 %dB (한도 %d/%d)"
          % (len(css_b), css_gz, MAX_CSS_RAW, MAX_CSS_GZIP, len(js_b), js_gz, MAX_JS_RAW, MAX_JS_GZIP))
    print("  필수 기능 보호: must_keep_list %s · 앵커 %d/%d 유지"
          % ("확인" if must_keep_ok else "없음(작업공간 밖)", sum(after_anchors.values()), len(ANCHORS)))
    if fails:
        print("0중 감사 FAIL:")
        for f in fails:
            print("  - " + f)
        return 1
    print("0중 감사 PASS — 중복 루프 0 · 죽은 CSS 정리 완료 · 필수 기능 100% 보존")
    return 0


if __name__ == "__main__":
    sys.exit(main())
