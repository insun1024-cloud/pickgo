# -*- coding: utf-8 -*-
"""v4.5.186 — 정적 금지 패턴 스캐너 (배포 차단 가드).

소스만 읽어서 '돈·안전·법무' 직결 금지 패턴이 다시 들어오지 못하게 막습니다.

금지 패턴:
  1) `trial: true`                      — PortOne 결제 Fail-Closed 원칙 위반
  2) 휴대폰 번호(`010-…`)               — 개인 전화번호 노출(사업자 ARS 070만 허용)
  3) `openModal(`                        — 정의 없는 옛 헬퍼(openBizInfo 등으로 교체됨)
  4) `setInterval(syncHeroText`          — 500ms 영구 폴링 재발
  5) `1컷으로 완료`                       — 도어픽 2컷 증빙과 충돌하는 옛 문구
  6) 유니코드 이모지(0x1F300~0x1FAFF · 0x2600~0x27BF) — 0% 원칙(손그림 SVG만)
  7) 숨김 DOM `>874원<` / `>374원<`       — 정산 산수 옛 값 잔존
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

TARGETS = [
    "templates/index.html",
    "templates/terms.html",
    "static/app.v45186.js",
    "static/app.v45186.css",
    "static/lazy/faq_cs.html",
    "static/lazy/terms_core.html",
    "terms.md",
]

RULES = [
    ("trial: true (PortOne Fail-Closed)", re.compile(r"trial\s*:\s*true")),
    ("휴대폰 번호 010- (개인번호 노출)", re.compile(r"010[-.\s]\d{3,4}[-.\s]\d{4}|010\d{8}")),
    ("openModal( (정의 없는 옛 헬퍼)", re.compile(r"openModal\s*\(")),
    ("setInterval(syncHeroText (500ms 영구 폴링)", re.compile(r"setInterval\s*\(\s*syncHeroText")),
    ("1컷으로 완료 (2컷 증빙과 충돌)", re.compile(r"1컷으로\s*완료")),
    ("숨김 DOM 874원/374원 옛 값", re.compile(r">\s*(874|374)원\s*<")),
]

EMOJI_RE = re.compile(r"(?![\u2713\u2714])[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def scan_line_no(text, pos):
    return text.count("\n", 0, pos) + 1


def main():
    fails = []
    checks = 0
    for rel in TARGETS:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            fails.append("%s: 파일 없음" % rel)
            continue
        text = open(path, encoding="utf-8").read()
        # terms.md 는 법무 원문이라 이모지·금지어 규칙만 적용(코드 패턴은 JS/HTML 만)
        code_target = rel.endswith((".js", ".html"))
        for label, rx in RULES:
            if not code_target and label not in ("trial: true (PortOne Fail-Closed)", "휴대폰 번호 010- (개인번호 노출)", "1컷으로 완료 (2컷 증빙과 충돌)", "숨김 DOM 874원/374원 옛 값"):
                continue
            checks += 1
            hits = list(rx.finditer(text))
            if hits:
                samples = ["L%d: %s" % (scan_line_no(text, m.start()), text[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")) for m in hits[:3]]
                fails.append("%s [%s] %d건 — %s" % (rel, label, len(hits), " | ".join(samples)))
        checks += 1
        emo = [(scan_line_no(text, m.start()), m.group(0)) for m in EMOJI_RE.finditer(text)]
        if emo:
            fails.append("%s [유니코드 이모지 0%% 원칙] %d건 — %s" % (rel, len(emo), str(emo[:5])))
    print("정적 가드 스캔 대상 %d개 · 규칙 검사 %d건" % (len(TARGETS), checks))
    if fails:
        print("정적 가드 실패 %d건:" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("정적 가드 PASS — 금지 패턴 0건 (trial: true · 010- · openModal( · setInterval(syncHeroText · 1컷으로 완료 · 874/374원 · 이모지 0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
