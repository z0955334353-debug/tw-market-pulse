# 盤中大盤轉弱提醒（雲端版，12/4）：永豐即時快照每 5 秒算一次，大盤轉弱馬上推到綁定的手機
# 規則（回測見 research/mkt/README.md、research/speed）：
#   前 38 大平均（從開盤算）09:05 後到 −0.7% → 🟡 預警＋候選股（先準備、不要送）
#   到 −1% → 🟢 確認：熱門股前 150 大裡，今天跌 2～4%、在均價（當沖生命線）下、沒接近跌停，排除跌最兇前 5 名；⭐ 昨晚名單優先
#   09:15 還沒轉弱 → 傳一次今天狀態。11:20 後不再檢查。
# 由 GitHub Actions 每個平日 08:31 啟動（08:43 備用）。公開紀錄只印數字，不印名單。
import json, os, sys, time, datetime as dt, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
TZ = dt.timezone(dt.timedelta(hours=8))
SITE = 'https://easoncurrents.com'
END_HM = 1120
CAP = 1_700_000   # 12/6 老闆：單日最多虧 5 萬 → 總部位上限 ≈ 5 萬 ÷ 3% ≈ 170 萬
TEST = '--test' in sys.argv
def log(m): print(m, flush=True)
_tok = {'v': None, 't': 0}
def oidc():
    if time.time() - _tok['t'] > 240:
        u = os.environ['ACTIONS_ID_TOKEN_REQUEST_URL'] + '&audience=easoncurrents'
        req = urllib.request.Request(u, headers={'Authorization': 'Bearer ' + os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN'], 'User-Agent': 'currents-actions'})
        _tok['v'] = json.loads(urllib.request.urlopen(req, timeout=15).read())['value']; _tok['t'] = time.time()
    return _tok['v']

def now(): return dt.datetime.now(TZ)
def hm(t=None): t = t or now(); return t.hour * 100 + t.minute

def call(path, body=None):
    req = urllib.request.Request(SITE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method='POST' if body is not None else 'GET',
                                 headers={'Authorization': 'Bearer ' + oidc(), 'content-type': 'application/json', 'User-Agent': 'currents-actions'})
    return json.loads(urllib.request.urlopen(req, timeout=15).read().decode())

def push(text):
    log('推播：' + text.split('\n')[0])
    if '--dry' in sys.argv:
        print(text); return
    for i in range(3):
        try:
            r = call('/api/tv/ghpush', {'text': text}); log('結果 sent=%s' % r.get('sent')); return
        except Exception as e:  # noqa: BLE001
            log('推播失敗 %s' % e); time.sleep(2)

def scan(S, codes, star, names, lo, hi):
    rows = sorted(({'code': c, 'r': S[c]['c'] / S[c]['o'] - 1, **S[c]} for c in codes if c in S), key=lambda x: x['r'])
    out = []
    for i, x in enumerate(rows):
        if i < 5: continue
        if x['vwap'] and x['c'] < x['vwap'] and lo <= x['r'] <= hi and x['c'] > x['ref'] * 0.91:
            out.append(x)
    out.sort(key=lambda x: (0 if x['code'] in star else 1, x['r']))
    return out

def main():
    t0 = now(); today = t0.date().isoformat()
    L = None
    for i in range(6):
        try:
            L = call('/api/tv/homelist'); break
        except Exception as e:  # noqa: BLE001
            log('拿名單失敗 %s' % e); time.sleep(20)
    if TEST and '--check' not in sys.argv:
        push('✅ 雲端盯盤（公開專案）測試通知\n名單日期：%s\n之後每個交易日 08:31 自動開始。' % ((L or {}).get('date') or '拿不到'))
        return 0
    if not L or not L.get('top38'):
        push('⚠️ 雲端盯盤：今天拿不到名單，沒有開始盯盤。請看 TradingView 快訊。'); return 1
    if t0.weekday() >= 5 or today in L.get('closed', []):
        log('今天休市'); return 0
    note = '' if L['date'] == today else f'（名單是 {L["date"]} 的，昨晚沒更新）'
    top38, top150, names, star = L['top38'], L['top150'], L['names'], set(L.get('star', []))

    if '--now' not in sys.argv and (hm() >= END_HM or hm() < 800):   # 12/8：GitHub 自己的排程常晚好幾小時才跑（例如 16:50），盤後啟動就安靜結束
        log('不在盯盤時段，結束'); return 0
    import shioaji as sj
    api = sj.Shioaji(simulation=False)
    api.login(api_key=os.environ['SJ_API_KEY'], secret_key=os.environ['SJ_SECRET_KEY'], subscribe_trade=False)
    cons = []
    for c in dict.fromkeys(top38 + top150):
        try:
            x = api.Contracts.Stocks[c]
            if x is not None: cons.append(x)
        except Exception:  # noqa: BLE001
            pass
    log('合約 %d 檔' % len(cons))
    if '--check' in sys.argv:
        sn = api.snapshots(cons[:3]); log('永豐登入成功，快照 %d 筆' % len(sn)); api.logout(); return 0
    if '--now' in sys.argv:   # 12/8：老闆隨時問「現在有沒有可以空的」→ 算一次、推到手機
        t = now(); S = {}
        for s in api.snapshots(cons):
            if s.open and s.close:
                S[s.code] = dict(o=s.open, c=s.close, vwap=s.average_price or None, ref=s.close - (s.change_price or 0))
        r38 = [S[c]['c'] / S[c]['o'] - 1 for c in top38 if c in S]
        br = sum(r38) / len(r38) if r38 else 0
        ready = scan(S, top150, star, names, -0.04, -0.02)
        log('即時：前38大平均 %+.2f%%，符合 %d 檔' % (br * 100, len(ready)))
        st = '✅ 已到 −1%（大盤轉弱成立）' if br <= -0.01 else ('🟡 在 −0.7%～−1% 之間（預警，還沒確認）' if br <= -0.007 else '⚪ 還沒到 −1%，照規則今天先不做')
        M = [f'📋 {t:%H:%M} 即時查詢：前 38 大平均 {br*100:+.2f}%', st]
        if ready:
            M.append(f'熱門股跌 2～4%、在生命線下 {len(ready)} 檔（⭐昨晚名單優先）：')
            M += [f"・{'⭐' if x['code'] in star else ''}{names.get(x['code'],'')} {x['code']}（{x['r']*100:+.1f}%，現價 {x['c']:g}）" for x in ready[:8]]
        else:
            M.append('熱門股目前沒有跌 2～4%、在生命線下的')
        if t.hour * 100 + t.minute >= 1100: M.append('⚠️ 11 點後才轉弱的回測幾乎打平')
        M.append('（回測規則，非投資建議）'); push('\n'.join(M))
        api.logout(); return 0
    push(f'✅ {now():%H:%M} 雲端開始盯盤{note}\n跌到 −0.7% 先預警、−1% 確認，會馬上通知你。')

    warned = trig = sent_state = checked_day = False
    while True:
        t = now(); h = hm(t)
        if h >= END_HM: break
        if h < 900: time.sleep(5); continue
        try:
            snaps = api.snapshots(cons)
        except Exception as e:  # noqa: BLE001
            log('快照失敗 %s' % e); time.sleep(5); continue
        if not checked_day and h >= 902:   # 休市保險：快照日期不是今天就收工
            checked_day = True
            ds = [dt.datetime.utcfromtimestamp(s.ts / 1e9).date().isoformat() for s in snaps if getattr(s, 'ts', 0)]
            if ds and sum(d == today for d in ds) < len(ds) / 2:
                log('快照不是今天的，判斷休市'); push('⚪ 今天看起來休市，雲端盯盤先收工。'); break
        S = {}
        for s in snaps:
            if s.open and s.close:
                S[s.code] = dict(o=s.open, c=s.close, vwap=s.average_price or None, ref=s.close - (s.change_price or 0))
        r38 = [S[c]['c'] / S[c]['o'] - 1 for c in top38 if c in S]
        if len(r38) < 25:
            time.sleep(5); continue
        br = sum(r38) / len(r38)
        if t.second % 30 < 5: log('前38大平均 %+.2f%%' % (br * 100))
        if not warned and not trig and h >= 905 and -0.01 < br <= -0.007:
            warned = True
            cand = scan(S, top150, star, names, -0.04, -0.012)
            M = [f'🟡 {t:%H:%M} 預警：前 38 大平均 {br*100:+.2f}%，快到 −1% 了', '先把單準備好、先不要送；收到 🟢 確認再送出（沒到 −1% 就不做）']
            if cand:
                M.append('候選（⭐昨晚名單優先）：')
                M += [f"・{'⭐' if x['code'] in star else ''}{names.get(x['code'],'')} {x['code']}（{x['r']*100:+.1f}%，現價 {x['c']:g}）" for x in cand[:8]]
            M.append('（回測規則，非投資建議）'); push('\n'.join(M))
        if not trig and h >= 905 and br <= -0.01:
            trig = True
            ready = scan(S, top150, star, names, -0.04, -0.02)
            M = [f'🟢 {t:%H:%M} 確認：大盤轉弱（前 38 大平均 {br*100:+.2f}%）']
            if h >= 1100: M.append('⚠️ 11 點後才轉弱，回測幾乎打平：部位縮小或不做')
            if ready:
                M.append(f'熱門股符合 {len(ready)} 檔（⭐昨晚名單優先）：')
                M += [f"・{'⭐' if x['code'] in star else ''}{names.get(x['code'],'')} {x['code']}（{x['r']*100:+.1f}%，現價 {x['c']:g}，停損 {x['c']*1.03:.2f}）" for x in ready[:8]]
            else:
                M.append('熱門股目前沒有剛好跌 2～4%、在生命線下的，盯 TradingView「轉弱共振」標籤')
            n_pick = max(1, min(len(ready), 8))
            M.append(f'部位上限：總共 {CAP//10000} 萬（{n_pick} 檔 → 每檔約 {CAP//n_pick//10000} 萬），全部停損約虧 {CAP*3//100//10000} 萬')
            M.append('停損上方 3%、13:25 回補；跌超過 4% 的不追。（回測規則，非投資建議）')
            push('\n'.join(M))
        if not sent_state and not trig and h >= 915:
            sent_state = True
            if br >= 0.01:
                push(f'🔴 {t:%H:%M} 今天偏多：前 38 大平均 {br*100:+.2f}%\n不放空，當沖也不追多；轉弱會再即時通知你。（回測規則，非投資建議）')
            else:
                push(f'⚪ {t:%H:%M} 今天還沒轉弱：前 38 大平均 {br*100:+.2f}%\n跌到 −0.7% 會先預警、−1% 確認（11:20 前）。（回測規則，非投資建議）')
        if trig: break
        time.sleep(5)
    try: api.logout()
    except Exception: pass  # noqa: E722
    log('結束'); return 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        log('錯誤 %r' % e)
        try: push('⚠️ 雲端盯盤出錯：%s\n今天先看 TradingView 快訊。' % str(e)[:120])
        except Exception: pass  # noqa: E722
        raise
