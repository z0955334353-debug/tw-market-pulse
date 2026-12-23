# 關掉套件自己印的連線訊息，紀錄只留我們自己的輸出；登入前呼叫
def hush(api):
    for o in (getattr(api, 'quote', None), api):
        f = getattr(o, 'set_event_callback', None)
        if f:
            try: f(lambda *a, **k: None)
            except Exception: pass   # noqa: E722
    return api
