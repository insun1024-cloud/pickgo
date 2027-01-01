# -*- coding: utf-8 -*-
"""v4.5.223 — 테스트 전용 인증 헬퍼.

서버가 X-User 헤더를 더 이상 신뢰하지 않으므로, 기존 가드 테스트의
`headers={"X-User": uid}` 요청을 서버 서명 세션 쿠키(pickgo_uid)로 바꿔 보냅니다.
Flask test_client의 쿠키 저장소를 잠깐 바꿔 끼우고 요청 뒤 원래대로 돌려놓습니다.
"""


def wrap_test_client(pickrun, cl):
    orig_open = cl.open

    def _open(*a, **kw):
        h = kw.get("headers") or {}
        uid = None
        for k in list(h):
            if str(k).lower() in ("x-user", "x-user-id"):
                uid = str(h[k] or "").strip()[:40]
                break
        if not uid:
            return orig_open(*a, **kw)
        saved = cl.get_cookie("pickgo_uid")
        cl.set_cookie("pickgo_uid", pickrun._sign_uid214(uid))
        try:
            kw["headers"] = {k: v for k, v in h.items() if str(k).lower() not in ("x-user", "x-user-id")}
            return orig_open(*a, **kw)
        finally:
            if saved is None:
                cl.delete_cookie("pickgo_uid")
            else:
                cl.set_cookie("pickgo_uid", saved.value)

    cl.open = _open
    return cl


def wrap_factory(pickrun, factory):
    def _factory(*a, **kw):
        return wrap_test_client(pickrun, factory(*a, **kw))
    return _factory
