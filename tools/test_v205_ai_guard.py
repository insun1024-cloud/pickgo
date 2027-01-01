#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.205 — AI 고객상담·음성 금지품목 양방향 실패 P0 영구 가드.

  · 금지품목 가드 단일 SSOT = ai_banned_item_hits() (등록 1차 가드 · AI 3곳 · 음성 · OCR 공용)
  · /api/ai/help · /api/ai/voice · /api/calls/<cid>/ai-check 최앞단에서 막히면 blocked=True · actions=[]
  · 정상 예외(약국 봉투 · 약속 · 예술 · 미술 · 기술 · 술래 · 현금영수증 등)는 오탐 0

실행: python3 tools/test_v205_ai_guard.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="pr205-ai-guard-"))
os.environ.setdefault("SENTRY_DSN", "")
os.environ.setdefault("PICKRUN_BETA_TRIAL_OK", "1")
os.environ.pop("PICKRUN_ALLOW_SIMULATE", None)

sys.path.insert(0, ROOT)
import app as pickrun  # noqa: E402
import _auth214  # noqa: E402,v4.5.218 X-User→서명 쿠키
pickrun.app.test_client = _auth214.wrap_factory(pickrun, pickrun.app.test_client)

pickrun.app.config.update(TESTING=True)

RESULTS = []
BANNED = ("술", "소주", "소주 1병", "맥주", "와인", "담배", "전담", "타이레놀", "게보린", "칼", "강아지", "약",
          "참이슬 2병 사다줘", "부엌칼", "무알콜 맥주 한 캔", "약국 약")
ALLOW = ("약국 봉투", "약속", "예술", "미술", "기술", "술래", "현금영수증", "약국 물티슈",
         "약국에서 물티슈 1팩", "생수 2병", "식빵 2개", "카스테라 2개", "릴레이 서류", "박카스")


def ok(name, cond, detail=None):
    RESULTS.append((name, bool(cond)))
    print("  [%s] %s%s" % ("PASS" if cond else "FAIL", name,
                           (" — " + str(detail)[:420]) if (detail is not None and not cond) else ""))


def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def check_static():
    s = src("app.py")
    ok("01 단일 SSOT — ai_banned_item_hits()가 PURPOSE_GUARD_GROUPS['banned'] + AI_BANNED_ONLY_WORDS만 읽음",
       "def ai_banned_item_hits(*texts):" in s and 'for w in words + AI_BANNED_ONLY_WORDS:' in s
       and "AI_BANNED_ONLY_WORDS = (" in s and "VOICE_BANNED_ITEMS" not in s)
    ok("02 파편 가드 제거 — 등록 가드·음성·OCR 파서가 모두 ai_banned_item_hits()만 호출",
       "if ai_banned_item_hits(*texts):" in s
       and "_hits = ai_banned_item_hits(text)" in s
       and s.count("ai_banned_item_hits(") >= 6)
    ok("03 /api/ai/help 최앞단 — ai_help_actions(question) 전에 banned_hits 검사 · blocked/actions=[]",
       s.index("banned_hits = ai_banned_item_hits(question)")
       < s.index("actions = ai_help_actions(question)"))
    ok("04 /api/ai/voice 최앞단 — text 분기 전에 heard_in 검사 · 받아쓴 heard도 재검사",
       s.index("banned_hits = ai_banned_item_hits(heard_in)") < s.index("if not audio and heard_in:")
       and "banned_hits = ai_banned_item_hits(heard)" in s)
    ok("05 ai-check — 기존 호출줄 유지 + 금지품목 차단 응답에 actions=[]",
       'banned_hits = ai_banned_item_hits(question, row["item"])' in s and "actions=[]," in s)


def check_unit():
    ok("06 ai_banned_item_hits — 명백한 금지품목 %d종 모두 차단" % len(BANNED),
       all(pickrun.ai_banned_item_hits(x) for x in BANNED),
       [(x, pickrun.ai_banned_item_hits(x)) for x in BANNED if not pickrun.ai_banned_item_hits(x)])
    ok("07 ai_banned_item_hits — 정상 예외 %d종 오탐 0 (약국 봉투·약속·예술·미술·기술·술래·현금영수증 등)" % len(ALLOW),
       all(pickrun.ai_banned_item_hits(x) == [] for x in ALLOW),
       [(x, pickrun.ai_banned_item_hits(x)) for x in ALLOW if pickrun.ai_banned_item_hits(x)])
    ok("08 purpose_guard_hits — 같은 SSOT로 금지품목 라벨 1개 · 정상 예외 0 · 다른 가드 유지",
       all(pickrun.purpose_guard_hits(x) == ["담배·주류·의약품 등 금지 품목"] for x in BANNED)
       and all(pickrun.purpose_guard_hits(x) == [] for x in ALLOW)
       and pickrun.purpose_guard_hits("010-1234-5678로 연락 주세요") == ["전화번호·연락처"]
       and pickrun.purpose_guard_hits("알바 구인 전단지 붙여 주세요") == ["알바·구인·광고"])
    ok("09 음성·OCR 파서 _voice_banned_hit·parse_scan_text — 금지품목 차단 · 약국 물티슈/약국 봉투 통과",
       all(pickrun._voice_banned_hit(x) for x in ("소주 1병", "참이슬", "타이레놀 한 통", "약", "무알콜 맥주 한 캔"))
       and pickrun._voice_banned_hit("약국 봉투") == "" and pickrun._voice_banned_hit("약국에서 물티슈 1팩") == ""
       and all(pickrun.parse_scan_text(x).get("blocked") for x in
               ("소주 2병 사다 주세요", "타이레놀 한 통 사다줘", "두통약 좀 사다줘", "약", "무알콜 맥주 한 캔 사다줘"))
       and not pickrun.parse_scan_text("약국에서 물티슈 1팩 사다줘").get("blocked")
       and not pickrun.parse_scan_text("약국 봉투 사다줘").get("blocked"))


def _make_call(c, owner="u_v205_owner"):
    body = {"from_loc": "김포 구래역 2번 출구", "to_loc": "김포 장기동 102동", "item": "서류 봉투",
            "price": 5000, "prepaid_ok": True, "high_value_ok": True, "beta_trial": True, "category": "doc"}
    r = c.post("/api/calls", json=body, headers={"X-User": owner})
    return r, (r.get_json() or {}).get("id")


def check_endpoints():
    c = pickrun.app.test_client()
    banned_msg = pickrun.AI_BANNED_MESSAGE

    # /api/ai/help — 금지품목 차단
    bad_help = []
    for q in BANNED:
        r = c.post("/api/ai/help", json={"q": q})
        j = r.get_json() or {}
        if not (r.status_code == 200 and j.get("ok") is True and j.get("blocked") is True
                and j.get("actions") == [] and j.get("keywords") and j.get("answer") == banned_msg):
            bad_help.append((q, r.status_code, j.get("blocked"), j.get("actions"), j.get("keywords")))
    ok("10 /api/ai/help — 금지품목 %d종 모두 blocked=True · actions=[] · 금지 안내" % len(BANNED),
       not bad_help, bad_help[:4])

    # /api/ai/help — 정상 예외 통과
    bad_help_ok = []
    for q in ALLOW:
        j = c.post("/api/ai/help", json={"q": q}).get_json() or {}
        if not (j.get("ok") is True and j.get("blocked") is not True and isinstance(j.get("actions"), list)
                and j.get("answer") and j.get("answer") != banned_msg):
            bad_help_ok.append((q, j.get("blocked"), j.get("answer")))
    ok("11 /api/ai/help — 정상 예외 %d종 통과(차단 0 · 답변 정상)" % len(ALLOW), not bad_help_ok, bad_help_ok[:4])
    j_ag = c.post("/api/ai/help", json={"q": "약국 봉투"}).get_json() or {}
    ok("12 /api/ai/help — '약국 봉투'는 금지품목 주제로도 오탐 0 (예전 '약' 1글자 키 제거)",
       j_ag.get("blocked") is not True and "금지 품목" not in str(j_ag.get("answer") or "")
       and j_ag.get("reason") == "unknown", j_ag.get("answer"))

    # /api/ai/voice — 금지품목 차단
    bad_voice = []
    for q in BANNED:
        r = c.post("/api/ai/voice", json={"text": q})
        j = r.get_json() or {}
        if not (r.status_code == 200 and j.get("ok") is True and j.get("blocked") is True
                and j.get("actions") == [] and j.get("keywords") and j.get("text") == q
                and j.get("answer") == banned_msg):
            bad_voice.append((q, r.status_code, j.get("blocked"), j.get("actions"), j.get("keywords")))
    ok("13 /api/ai/voice — 금지품목 %d종 모두 blocked=True · actions=[] · 금지 안내" % len(BANNED),
       not bad_voice, bad_voice[:4])

    # /api/ai/voice — 정상 예외 통과
    bad_voice_ok = []
    for q in ALLOW:
        j = c.post("/api/ai/voice", json={"text": q}).get_json() or {}
        if not (j.get("ok") is True and j.get("blocked") is not True and j.get("answer")
                and isinstance(j.get("actions"), list)):
            bad_voice_ok.append((q, j.get("blocked"), j.get("answer")))
    ok("14 /api/ai/voice — 정상 예외 %d종 통과(차단 0 · 답변 정상)" % len(ALLOW), not bad_voice_ok, bad_voice_ok[:4])

    # /api/calls/<cid>/ai-check — 금지품목 차단
    r, cid = _make_call(c)
    if not (r.status_code == 200 and cid):
        ok("15 /api/calls/<cid>/ai-check — 테스트 픽 생성", False, (r.status_code, r.get_json()))
        return
    bad_check = []
    for q in BANNED:
        r2 = c.post("/api/calls/%s/ai-check" % cid, json={"question": q}, headers={"X-User": "u_v205_owner"})
        j = r2.get_json() or {}
        if not (r2.status_code == 200 and j.get("ok") is True and j.get("blocked") is True
                and j.get("actions") == [] and j.get("keywords") and j.get("message") == banned_msg):
            bad_check.append((q, r2.status_code, j.get("blocked"), j.get("actions"), j.get("keywords")))
    ok("15 /api/calls/<cid>/ai-check — 금지품목 %d종 모두 blocked=True · actions=[] · 금지 안내" % len(BANNED),
       not bad_check, bad_check[:4])

    bad_check_ok = []
    for q in ("약국 봉투", "약속", "현금영수증 서류", "혼자 들 수 있나요?"):
        j = c.post("/api/calls/%s/ai-check" % cid, json={"question": q},
                   headers={"X-User": "u_v205_owner"}).get_json() or {}
        if not (j.get("ok") is True and j.get("blocked") is False and j.get("reply")):
            bad_check_ok.append((q, j.get("blocked"), j.get("reply")))
    ok("16 /api/calls/<cid>/ai-check — 정상 질문·예외 통과(blocked False · 정상 답변)", not bad_check_ok, bad_check_ok)
    j_empty = c.post("/api/calls/%s/ai-check" % cid, json={"question": ""},
                     headers={"X-User": "u_v205_owner"}).get_json() or {}
    ok("17 /api/calls/<cid>/ai-check — 빈 질문 정상 동작 유지(answers 5개)",
       j_empty.get("blocked") is False and len(j_empty.get("answers") or []) == 5)


def main():
    print("v4.5.205 AI 금지품목 단일 SSOT 가드 검증")
    check_static()
    check_unit()
    check_endpoints()
    bad = [n for n, good in RESULTS if not good]
    print("=" * 60)
    print("v4.5.205 AI 금지품목 P0 가드: PASS %d · FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
