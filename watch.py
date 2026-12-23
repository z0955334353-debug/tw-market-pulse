# 盤中提醒（雲端版）：永豐即時快照每 5 秒算一次，推到綁定的手機
#   08:57 台指大跳空開低 → 開盤前名單｜09:00 台指條件｜09:10 開盤名單｜−0.7% 預警｜−1% 確認
#   名單每晚由私人專案算好放後台；拿不到新名單時退回舊的 09:15 狀態＋跌幅篩選。11:20 後不再檢查。
# 由 GitHub Actions 每個平日早上啟動。公開紀錄只印數字，不印名單。
import json, math, os, sys, time, datetime as dt, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
TZ = dt.timezone(dt.timedelta(hours=8))
SITE = 'https://easoncurrents.com'
END_HM = 1120
CAP = 1_450_000   # 12/6 老闆：單日最多虧 5 萬。停損 3% 加手續費、稅、滑價約 3.4% → 5 萬 ÷ 3.4% ≈ 145 萬（12/23 由 170 萬改）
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

def tick_up(p):
    t = 0.01 if p < 10 else 0.05 if p < 50 else 0.1 if p < 100 else 0.5 if p < 500 else 1 if p < 1000 else 5
    return round(math.ceil(round(p / t, 6)) * t, 2)

def line(i, x, S, stop=True):
    q = S[x['c']]; chg = (q['c'] / q['ref'] - 1) * 100 if q['ref'] else 0
    return f"{i}. {x['n']} {x['c']}｜{q['c']:g}（{chg:+.1f}%）" + (f"｜停損 {tick_up(q['c']*1.03):g}" if stop else '')

def can_short(x, q, C):
    """能不能先賣：可當沖（買賣皆可）、沒貼近漲跌停、昨天跌停的股票今天平盤下不能先賣"""
    c = C.get(x['c'])
    if c is None or str(getattr(getattr(c, 'day_trade', ''), 'value', getattr(c, 'day_trade', ''))) != 'Yes': return False
    if not q or not q['ref'] or not 10 <= q['c'] < 500: return False
    if q['c'] >= q['ref'] * 1.09 or q['c'] <= q['ref'] * 0.91: return False
    return not (x.get('r1', 0) <= -9.4 and q['c'] < q['ref'])

def pick_open(radar, S, C, n=5):
    return [x for x in radar['hot'] if x['c'] in S and S[x['c']]['o'] >= S[x['c']]['ref'] and can_short(x, S[x['c']], C)][:n]

def pick_weak(radar, S, C, n=5):
    return [x for x in radar['hot'] if x['c'] in S and S[x['c']]['vwap'] and S[x['c']]['c'] < S[x['c']]['vwap'] and can_short(x, S[x['c']], C)][:n]

def txf_con(api): return api.Contracts.Futures.TXF.TXFR1

def txf_bars(api, start, end):
    """台指日盤 1 分K：{日期: [(分鐘, 開, 高, 低, 收), …]}（分鐘＝收的那一分，08:46＝526）"""
    k = api.kbars(txf_con(api), start=start, end=end); D = {}
    for t, o, h, l, c in zip(k.ts, k.Open, k.High, k.Low, k.Close):
        x = dt.datetime.utcfromtimestamp(t / 1e9); m = x.hour * 60 + x.minute
        if 525 < m <= 825: D.setdefault(x.date().isoformat(), []).append((m, float(o), float(h), float(l), float(c)))
    return D

def txf_hist(api, today):
    """昨收、20 日均、10 日平均波動（只用今天以前的日盤）"""
    D = txf_bars(api, (dt.date.fromisoformat(today) - dt.timedelta(days=50)).isoformat(), (dt.date.fromisoformat(today) - dt.timedelta(days=1)).isoformat())
    P = [sorted(D[d]) for d in sorted(D) if d < today]; P = [x for x in P if x[-1][0] >= 780]   # 只留完整日盤
    if len(P) < 21: raise RuntimeError('台指日線不足 %d' % len(P))
    cl = [x[-1][4] for x in P]; pc = cl[-1]
    tr = [max(max(b[2] for b in P[i]), cl[i - 1]) - min(min(b[3] for b in P[i]), cl[i - 1]) for i in range(len(P) - 10, len(P))]
    return dict(pc=pc, ma20=sum(cl[-20:]) / 20, ap=sum(tr) / 10 / pc)

def txf_now(api): return float(api.snapshots([txf_con(api)])[0].close)

def ran_today(today):
    """今天稍早已經盯完一輪了嗎（GitHub 排隊的第二輪不要重複推）。檢查模式只跑 1 分鐘，超過 4 分鐘才算"""
    tok, repo, me = os.environ.get('GH_TOKEN'), os.environ.get('GITHUB_REPOSITORY'), os.environ.get('GITHUB_RUN_ID')
    if not tok or not repo: return False
    try:
        req = urllib.request.Request(f'https://api.github.com/repos/{repo}/actions/workflows/watch.yml/runs?per_page=20',
                                     headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'User-Agent': 'watch'})
        for r in json.loads(urllib.request.urlopen(req, timeout=15).read())['workflow_runs']:
            if str(r['id']) == str(me) or r['status'] != 'completed' or r['conclusion'] != 'success': continue
            a, b = (dt.datetime.fromisoformat(r[k].replace('Z', '+00:00')).astimezone(TZ) for k in ('run_started_at', 'updated_at'))
            if a.date().isoformat() == today and b.hour * 100 + b.minute >= 902 and (b - a).total_seconds() > 240: return True
    except Exception as e: log('查不到今天的執行紀錄 %s' % e)   # noqa: BLE001
    return False

def past_path(api, C, top38, today, upto):
    """晚啟動用：今天 09:05 到現在，每分鐘的前 38 大平均（從開盤算，%）：{分鐘: 值}"""
    R = []
    for c in top38:
        if c not in C: continue
        try: k = api.kbars(C[c], start=today, end=today)
        except Exception: continue   # noqa: E722
        P = sorted((x.hour * 60 + x.minute, float(o), float(cl)) for x, o, cl in ((dt.datetime.utcfromtimestamp(t / 1e9), o, cl) for t, o, cl in zip(k.ts, k.Open, k.Close)))
        P = [p for p in P if p[0] >= 540]
        if P: R.append(P)
    out = {}
    for m in range(545, upto + 1):
        v = [[p for p in P if p[0] <= m][-1][2] / P[0][1] - 1 for P in R if P[0][0] <= m]
        if len(v) >= 25: out[m] = sum(v) / len(v) * 100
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
    radar = L.get('radar') or None
    if radar and radar.get('date') != today: radar = None   # 不是今天的名單就不用
    log('開盤名單 %s' % ('過熱 %d、振幅 %d' % (len(radar['hot']), len(radar['vol'])) if radar else '沒有，用舊規則'))

    if '--now' not in sys.argv and '--check' not in sys.argv and (hm() >= END_HM or hm() < 800):   # 12/8：GitHub 自己的排程常晚好幾小時才跑（例如 16:50），盤後啟動就安靜結束
        log('不在盯盤時段，結束'); return 0
    if '--now' not in sys.argv and '--check' not in sys.argv and '--force' not in sys.argv and ran_today(today):
        log('今天已經盯完一輪，不重複推'); return 0
    import shioaji as sj
    from quiet import hush
    api = hush(sj.Shioaji(simulation=False))   # 紀錄只留自己的輸出
    api.login(api_key=os.environ['SJ_API_KEY'], secret_key=os.environ['SJ_SECRET_KEY'], subscribe_trade=False)
    cons = []
    C = {}
    extra = [x['c'] for x in (radar['hot'] + radar['vol'])] if radar else []
    for c in dict.fromkeys(top38 + top150 + extra):
        try:
            x = api.Contracts.Stocks[c]
            if x is not None: cons.append(x); C[c] = x
        except Exception:  # noqa: BLE001
            pass
    log('合約 %d 檔' % len(cons))
    if '--check' in sys.argv:
        sn = api.snapshots(cons[:3]); log('永豐登入成功，快照 %d 筆' % len(sn))
        if radar:
            dtv = [str(getattr(getattr(C.get(x['c']), 'day_trade', ''), 'value', getattr(C.get(x['c']), 'day_trade', '無'))) for x in radar['hot']]
            log('過熱名單可當沖：' + '、'.join('%s %d' % (k, dtv.count(k)) for k in sorted(set(dtv))))
        try:
            H = txf_hist(api, today); p = txf_now(api); th = ((radar or {}).get('txf') or {}).get('ap40')
            log('台指 現價 %.0f｜昨收 %.0f（%+.2f%%）｜20日均 %.0f｜波動 %.2f%%（門檻 %s）' % (p, H['pc'], (p / H['pc'] - 1) * 100, H['ma20'], H['ap'] * 100, '%.2f%%' % (th * 100) if th else '無'))
        except Exception as e:  # noqa: BLE001
            log('台指檢查失敗 %r' % e)
        api.logout(); return 0
    if '--now' in sys.argv:   # 12/8：老闆隨時問「現在有沒有可以空的」→ 算一次、推到手機
        t = now(); S = {}
        for s in api.snapshots(cons):
            if s.open and s.close:
                S[s.code] = dict(o=s.open, c=s.close, vwap=s.average_price or None, ref=s.close - (s.change_price or 0))
        r38 = [S[c]['c'] / S[c]['o'] - 1 for c in top38 if c in S]
        br = sum(r38) / len(r38) if r38 else 0
        hot = pick_weak(radar, S, C) if radar else []
        ready = scan(S, top150, star, names, -0.04, -0.02)
        log('即時：前38大平均 %+.2f%%，符合 %d 檔' % (br * 100, len(ready)))
        st = '✅ 已到 −1%（大盤轉弱成立）' if br <= -0.01 else ('🟡 在 −0.7%～−1% 之間（預警，還沒確認）' if br <= -0.007 else '⚪ 還沒到 −1%，照規則今天先不做')
        M = [f'📋 {t:%H:%M} 即時查詢：前 38 大平均 {br*100:+.2f}%', st]
        if hot:
            M.append('過熱、又在均價下的（越前面越優先）：'); M += [line(i, x, S) for i, x in enumerate(hot, 1)]
        elif ready:
            M.append(f'熱門股跌 2～4%、在生命線下 {len(ready)} 檔（⭐昨晚名單優先）：')
            M += [f"・{'⭐' if x['code'] in star else ''}{names.get(x['code'],'')} {x['code']}（{x['r']*100:+.1f}%，現價 {x['c']:g}）" for x in ready[:8]]
        else:
            M.append('熱門股目前沒有跌 2～4%、在生命線下的')
        if t.hour * 100 + t.minute >= 1100: M.append('⚠️ 11 點後才轉弱：這種日子很少，部位減半')
        M.append('（回測規則，非投資建議）'); push('\n'.join(M))
        api.logout(); return 0
    H = None
    if radar:
        try: H = txf_hist(api, today); log('台指日線 昨收 %.0f 20日均 %.0f 波動 %.2f%%' % (H['pc'], H['ma20'], H['ap'] * 100))
        except Exception as e: log('台指日線失敗 %r' % e)   # noqa: BLE001
    M = [f'✅ {now():%H:%M} 雲端開始盯盤{note}', '08:57 看台指有沒有大開低、09:10 給開盤名單、大盤跌破 −1% 再確認。' if radar else '跌到 −0.7% 先預警、−1% 確認，會馬上通知你。']
    sw = (radar or {}).get('swing') or {}
    if sw.get('mom') and hm() < 900:
        M += ['', '📈 波段做多（昨收創一年新高＋爆量，今天開盤買）：'] + [f"・{x['n']} {x['c']}（昨收 {x['p']:g}，跌破 20 日線 {x['ma20']:g} 就賣）" for x in sw['mom'][:5]] + ['每檔最多一成資金。（回測規則，非投資建議）']
    if sw.get('panic') and hm() < 900:
        M += ['', '📉 波段恐慌買（大盤和個股都跌深，今天開盤買、抱 20 天）：'] + [f"・{x['n']} {x['c']}（離 25 日線 {x['d25']:.0f}%）" for x in sw['panic'][:5]] + ['每檔最多一成資金，買完可能還會再跌。（回測規則，非投資建議）']
    push('\n'.join(M))

    warned = trig = sent_state = checked_day = False
    gap = None; did_pre = did_txf = light = lowp = False; hold = None; mk10 = None; ok_at = now(); down = False
    low = lambda: lowp or (gap is not None and gap <= -1.0)   # 開低反彈日
    def gap_from(B):   # 08:59 那根收盤 ÷ 昨天日盤收盤
        q = [b for b in B if 535 <= b[0] <= 539]
        return (q[-1][4] / H['pc'] - 1) * 100 if q and H else None
    TB = []
    if radar:
        try: TB = sorted(txf_bars(api, today, today).get(today, []))
        except Exception as e: log('台指今天資料失敗 %r' % e)   # noqa: BLE001
    if hm() >= 906:   # 晚啟動：先查稍早有沒有轉弱過
        gap = gap_from(TB); t = now(); path = past_path(api, C, top38, today, min(t.hour * 60 + t.minute - 1, 680)); mk10 = path.get(550)
        first = next((m for m in sorted(path) if path[m] <= -1), None); log('晚啟動：稍早資料 %d 分鐘、第一次 −1%%：%s' % (len(path), first))
        if not path: push('⚠️ 今天盯盤晚啟動，而且查不到開盤後的資料，個股名單今天不給，請看 TradingView。'); api.logout(); return 0
        if first and ((low() and first < 570) or t.hour * 60 + t.minute - first > 10):
            push(f'⚠️ 今天盯盤晚啟動：大盤 {first//60:02d}:{first%60:02d} 就跌破 −1% 了，' + ('而且是台指開低的日子，個股當沖今天不做。' if low() and first < 570 else '已經錯過進場時間，個股今天不追。')); api.logout(); return 0
    # gap：台指開盤跳空 %；light：今天有沒有給過 9:15 輕倉名單；hold：9:15 前就轉弱，等 9:15 再推一次價格
    while True:
        t = now(); h = hm(t)
        if h >= END_HM: break
        # --- 08:57 台指開盤跳空（開盤集合競價前） ---
        if radar and not did_pre and 857 <= h < 900:
            did_pre = True
            try:
                p = txf_now(api); r = H['pc'] if H else float(txf_con(api).reference); gap = (p / r - 1) * 100; log('台指 08:57 跳空 %+.2f%%' % gap)
                if gap <= -1.0:
                    lowp = True
                    dtv = lambda c: str(getattr(getattr(C.get(c), 'day_trade', ''), 'value', getattr(C.get(c), 'day_trade', '')))
                    pk = [x for x in radar['vol'] if dtv(x['c']) in ('Yes', 'OnlyBuy')][:5]
                    M = [f'🔴 {t:%H:%M} 台指開低 {gap:+.2f}% → 開低反彈日', '開盤集合競價做多的名單（9 點前掛單才有用，9 點後不追）：']
                    M += [f"{i}. {x['n']} {x['c']}（昨收 {x['p']:g}、平常一天振幅 {x['atr']:.1f}%）" for i, x in enumerate(pk, 1)]
                    M += ['試撮跌停的跳過。9:30 前全部賣掉、停損 3%；大盤如果又跌破 −1% 會通知你先賣。', f'建議先觀察；要做就前 3 檔、總共 {CAP//30000} 萬內。（回測規則，非投資建議）']
                    push('\n'.join(M))
            except Exception as e:  # noqa: BLE001
                log('台指跳空失敗 %r' % e)
        # --- 09:00 台指條件：昨收在 20 日均下、波動夠、08:45～09:00 收黑 ---
        if radar and not did_txf and h >= 900:
            did_txf = True
            try:
                c9 = txf_now(api); th = (radar.get('txf') or {}).get('ap40')
                B = sorted(txf_bars(api, today, today).get(today, [])) or TB
                if h > 905: B9 = [b for b in B if b[0] <= 540]; c9 = B9[-1][4] if B9 else c9   # 晚啟動：用 09:00 那根
                g2 = gap_from(B)
                if g2 is not None: gap = g2; log('台指 08:59 跳空 %+.2f%%' % gap)
                ok = bool(H and th and B and B[0][0] <= 530 and H['pc'] < H['ma20'] and H['ap'] > th and c9 < B[0][1])
                log('台指 09:00 條件 %s（今開 %s、09:00 %.0f）' % (ok, B[0][1] if B else '無', c9))
                if ok and h <= 905:
                    M = [f"🟢 {t:%H:%M} 台指「開盤空」條件成立", f"昨收 {H['pc']:.0f} 在 20 日線 {H['ma20']:.0f} 下、波動夠、8:45～9:00 收黑", f"參考價 {c9:.0f}｜停損 {c9*1.01:.0f}（只看 15 分K 收盤）｜13:40 前回補", '先用微台。']
                    if low(): M.append('跟早上個股做多不衝突：個股 9:30 前賣掉，台指抱到 13:40。')
                    M.append('（回測規則，非投資建議）'); push('\n'.join(M))
            except Exception as e:  # noqa: BLE001
                log('台指條件失敗 %r' % e)
        if h < 900: time.sleep(5); continue
        try:
            snaps = api.snapshots(cons)
        except Exception as e:  # noqa: BLE001
            log('快照失敗 %s' % e); snaps = []
        good = sum(1 for s in snaps if s.open and s.close) >= 25
        if good:
            if down: push(f'✅ {t:%H:%M} 報價恢復，繼續盯盤。')
            ok_at, down = t, False
        elif (t - ok_at).total_seconds() >= 120 and h >= 902:
            ok_at = t
            if not down: down = True; push(f'⚠️ {t:%H:%M} 抓不到即時報價已經 2 分鐘，正在重新連線。這段時間請自己看 TradingView。')
            try: api.logout()
            except Exception: pass   # noqa: E722
            try: api.login(api_key=os.environ['SJ_API_KEY'], secret_key=os.environ['SJ_SECRET_KEY'], subscribe_trade=False); log('已重新登入')
            except Exception as e: log('重新登入失敗 %s' % str(e)[:80])   # noqa: BLE001
        if not good: time.sleep(5); continue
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
        # --- 09:10 開盤名單 ---
        if radar and not sent_state and h > 935: sent_state = True   # 太晚啟動就不給 9:15 輕倉名單
        if radar and not sent_state and not trig and h >= 910 and br > -0.01:
            sent_state = True
            pk = pick_open(radar, S, C); b10 = br if mk10 is None else mk10 / 100; up = b10 > 0.005
            log('09:10 名單 %d 檔，大盤 %+.2f%%' % (len(pk), br * 100))
            hd = f'大盤前 10 分鐘 {b10*100:+.2f}%' + (f'、台指開 {gap:+.2f}%' if gap is not None else '')
            if up or low() or not pk:
                why = '大盤開盤偏強，這種日子直接放空沒有賺' if up else '台指大開低的日子，不做「9:15 直接空」' if low() else '過熱股都開低了，不追空'
                M = [f'⚪ {t:%H:%M} 今天先不放空', hd, why + '。', '等大盤跌破 −1% 會再通知你；沒有就不做。']
                if pk: M.append('先看著：' + '、'.join(f"{x['n']} {x['c']}" for x in pk[:3]))
            else:
                M = [f'🟢 {t:%H:%M} 開盤名單｜可以做空的 {len(pk)} 檔', hd, '（越前面越優先，做前 3 檔就好）']
                M += [line(i, x, S) for i, x in enumerate(pk, 1)]
                light = True
                if gap is None: M.append('⚠️ 台指開盤價沒抓到：如果台指開低 1% 以上，這份不要做')
                M += [f'【輕倉】9:15 後可以先空，總共最多 {CAP//30000} 萬（三分之一部位）。', '【主攻】大盤跌破 −1% 再補滿，到時會再通知。', '停損 3%、13:24 前全部回補。盤中不追多。']
            M.append('（回測規則，非投資建議）'); push('\n'.join(M))
        if not warned and not trig and h >= (930 if radar and low() else 905) and -0.01 < br <= -0.007:
            warned = True
            cand = pick_weak(radar, S, C) if radar else scan(S, top150, star, names, -0.04, -0.012)
            M = [f'🟡 {t:%H:%M} 預警：前 38 大平均 {br*100:+.2f}%，快到 −1% 了', '先把單準備好、先不要送；收到 🟢 確認再送出（沒到 −1% 就不做）']
            if cand:
                M.append('候選（越前面越優先）：' if radar else '候選（⭐昨晚名單優先）：')
                M += [line(i, x, S, False) for i, x in enumerate(cand, 1)] if radar else [f"・{'⭐' if x['code'] in star else ''}{names.get(x['code'],'')} {x['code']}（{x['r']*100:+.1f}%，現價 {x['c']:g}）" for x in cand[:8]]
            M.append('（回測規則，非投資建議）'); push('\n'.join(M))
        if radar and not trig and low() and 905 <= h < 930 and br <= -0.01:
            log('開低日反彈失敗')
            push(f'⛔ {t:%H:%M} 反彈失敗：大盤又跌破 −1%（{br*100:+.2f}%）\n早上開盤買的，現在先賣掉，不要等 9:30。\n也不要反手放空個股（這種日子回測沒有賺），個股當沖今天收工。\n（回測規則，非投資建議）')
            break
        if not trig and h >= 905 and br <= -0.01:
            trig = True
            hot = pick_weak(radar, S, C) if radar else []
            ready = scan(S, top150, star, names, -0.04, -0.02)
            log('確認 過熱 %d 檔、舊規則 %d 檔' % (len(hot), len(ready)))
            early = bool(hot) and h < 914
            M = [f'🟢 {t:%H:%M} 確認：大盤轉弱（前 38 大平均 {br*100:+.2f}%）→ ' + ('主攻成立，先準備，9:15 再下單' if early else '主攻做空')]
            if h >= 1100: M.append('⚠️ 11 點後才轉弱：這種日子很少（6 年 15 次），部位減半')
            if radar and gap is None and h < 930: M.append('⚠️ 台指開盤價沒抓到：如果今天台指開低 1% 以上，這份不要做')
            if hot:
                M.append('過熱、又在均價下的（越前面越優先，做前 3 檔就好）：'); M += [line(i, x, S) for i, x in enumerate(hot, 1)]
            elif ready:
                M.append(f'熱門股符合 {len(ready)} 檔（⭐昨晚名單優先）：')
                M += [f"・{'⭐' if x['code'] in star else ''}{names.get(x['code'],'')} {x['code']}（{x['r']*100:+.1f}%，現價 {x['c']:g}，停損 {x['c']*1.03:.2f}）" for x in ready[:8]]
            else:
                M.append('目前沒有符合的股票，盯 TradingView')
            n_pick = max(1, min(len(hot), 3) if hot else min(len(ready), 8))   # 過熱名單只建議做前 3 檔（回測比前 5 檔好）
            M.append(f'部位上限：總共 {CAP//10000} 萬（做 {n_pick} 檔 → 每檔約 {CAP//n_pick//10000} 萬）' + ('。這是一整天的額度，今天稍早做過的也算在內（已經停損的也算）' if light or lowp else ''))
            M.append('停損上方 3%、13:24 前回補。' + ('9:15 會再推一次最新價格；等到 9:15 進場，回測沒有比較差。' if early else '晚幾分鐘進沒關係，不用追價。') + '（回測規則，非投資建議）')
            push('\n'.join(M))
            if early: hold = hot
        if hold and h >= 915:
            pk = [x for x in hold if x['c'] in S and can_short(x, S[x['c']], C)][:3]
            log('9:15 補推 %d 檔' % len(pk))
            if not pk:
                push(f'⚪ {t:%H:%M} 主攻取消：名單上的股票現在都不適合空（接近跌停或今天不能先賣）。\n（回測規則，非投資建議）')
            else:
                M = [f'🟢 {t:%H:%M} 主攻可以下單了（同一份名單、最新價格）', f'大盤現在 {br*100:+.2f}%'] + [line(i, x, S) for i, x in enumerate(pk, 1)]
                M += [f'總共 {CAP//10000} 萬內（{len(pk)} 檔 → 每檔約 {CAP//len(pk)//10000} 萬）' + ('，含稍早做過的' if light or lowp else '') + '。進場後馬上掛停損，13:24 前回補。', '（回測規則，非投資建議）']; push('\n'.join(M))
            break
        if not radar and not sent_state and not trig and h >= 915:   # 沒有新名單時的舊版狀態通知
            sent_state = True
            if br >= 0.01:
                push(f'🔴 {t:%H:%M} 今天偏多：前 38 大平均 {br*100:+.2f}%\n不放空，當沖也不追多；轉弱會再即時通知你。（回測規則，非投資建議）')
            else:
                push(f'⚪ {t:%H:%M} 今天還沒轉弱：前 38 大平均 {br*100:+.2f}%\n跌到 −0.7% 會先預警、−1% 確認（11:20 前）。（回測規則，非投資建議）')
        if trig and not hold: break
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
