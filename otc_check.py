# 12/9 檢查「櫃買轉強／轉弱」標籤時機：抓櫃買指數 1 分K → 3 分K，照指標同一套規則重算（只印指數數字）
import os, sys, math, datetime as dt
import shioaji as sj
TF = int(sys.argv[1]) if len(sys.argv) > 1 else 3
from quiet import hush
api = hush(sj.Shioaji(simulation=False))
api.login(api_key=os.environ['SJ_API_KEY'], secret_key=os.environ['SJ_SECRET_KEY'], subscribe_trade=False)
today = dt.date.today()
c = None
try:
    allc = list(api.Contracts.Indexs.OTC)
    print('OTC 指數合約', len(allc), [(x.code, x.name) for x in allc[:8]])
    print([(x.code, x.name) for x in allc if '指數' in x.name and len(x.name) <= 6])
    for x in allc:
        if x.name in ('櫃買指數', '櫃檯指數', '櫃買綜合指數', 'OTC指數') or x.code in ('101', 'OTC', 'IX0043', '001'):
            c = x; break
    c = c or allc[0]
except Exception as e:
    print('列合約失敗', repr(e)[:200]); raise
print('用', c.code, c.name)
kb = api.kbars(c, start=(today - dt.timedelta(days=7)).isoformat(), end=today.isoformat())
ts = [dt.datetime.utcfromtimestamp(t / 1e9) for t in kb.ts]
print('第一根', ts[0], '最後一根', ts[-1], '筆數', len(ts))
# 3 分K：Shioaji 1 分K 的時間是該分鐘結束，09:01 那根 = 09:00~09:01；併成 TV 的 09:00、09:03…
bars = {}
for t, o, h, l, cl in zip(ts, kb.Open, kb.High, kb.Low, kb.Close):
    s = t - dt.timedelta(minutes=1)
    m = s.hour * 60 + s.minute
    if m < 540 or m >= 810: continue
    key = (s.date(), (m - 540) // TF * TF + 540)
    b = bars.get(key)
    if b is None: bars[key] = [o, h, l, cl]
    else: b[1] = max(b[1], h); b[2] = min(b[2], l); b[3] = cl
keys = sorted(bars)
O = [bars[k][0] for k in keys]; H = [bars[k][1] for k in keys]; L = [bars[k][2] for k in keys]; C = [bars[k][3] for k in keys]
om = 2 * math.pi / 20; al = 1.0 * om; be = om * om
f1 = f2 = 0.0; tp = []; ema = None; E = []
for x in C:
    f1 += al * (x - f1); f2 += be * (f1 - f2); tp.append(f2)
    ema = x if ema is None else ema + 2 / 21 * (x - ema); E.append(ema)
N, BODY = 3, 0.35
for i in range(len(keys)):
    d, m = keys[i]
    if d != today or i < N + 2: continue
    hh1 = max(H[i-N:i]); ll1 = min(L[i-N:i])
    hh = max(H[i-N+1:i+1]); ll = min(L[i-N+1:i+1])
    rg = H[i] - L[i]; bok = rg > 0 and abs(C[i] - O[i]) / rg >= BODY
    up = tp[i] > tp[i-2] and C[i] > E[i]; dn = tp[i] < tp[i-2] and C[i] < E[i]
    bull = L[i-1] == ll1 and L[i] != ll and C[i] > C[i-1] and C[i] > O[i] and bok and up
    bear = H[i-1] == hh1 and H[i] != hh and C[i] < C[i-1] and C[i] < O[i] and bok and dn
    if m >= 540 and m <= 660:
        print(f"{m//60:02d}:{m%60:02d} 開{O[i]:.2f} 高{H[i]:.2f} 低{L[i]:.2f} 收{C[i]:.2f} 趨勢{'上' if up else '下' if dn else '－'} 均線{E[i]:.2f}" + ('  ◀ 轉強' if bull else '') + ('  ◀ 轉弱' if bear else ''))
api.logout()
