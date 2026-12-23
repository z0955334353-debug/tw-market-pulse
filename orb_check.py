# 12/14 檢查開盤區間（5 分鐘）跌破下緣：量達標 vs 量未達，之後表現（只印彙總數字，不印個股）
import os, datetime as dt, statistics as st, time
from collections import defaultdict
import shioaji as sj
from quiet import hush
api = hush(sj.Shioaji()); api.login(api_key=os.environ['SJ_API_KEY'], secret_key=os.environ['SJ_SECRET_KEY'], subscribe_trade=False)
today = dt.date.today()
sc = api.scanners(scanner_type=sj.constant.ScannerType.AmountRank, count=150)
codes = [s.code for s in sc]
print('成交值前', len(codes), '檔')
rows = []
for code in codes:
    c = api.Contracts.Stocks[code]
    if c is None: continue
    try:
        kb = api.kbars(c, start=(today - dt.timedelta(days=45)).isoformat(), end=today.isoformat())
    except Exception:
        continue
    D = defaultdict(list)
    for t, o, h, l, cl, v in zip(kb.ts, kb.Open, kb.High, kb.Low, kb.Close, kb.Volume):
        x = dt.datetime.utcfromtimestamp(t / 1e9)
        D[x.date()].append((x.hour * 100 + x.minute, o, h, l, cl, v))
    hist = []
    for d in sorted(D):
        B = D[d]
        rg = [b for b in B if 901 <= b[0] <= 905]
        if len(rg) < 3: continue
        ro, rh, rl, rc = rg[0][1], max(b[2] for b in rg), min(b[3] for b in rg), rg[-1][4]
        rv = sum(b[5] for b in rg)
        base = st.mean(hist[-14:]) if len(hist) >= 14 else None
        hist.append(rv)
        if base is None or rc >= ro: continue
        rvol = rv / base if base > 0 else 0
        after = [b for b in B if 906 <= b[0] <= 1325]
        brk = next((k for k, b in enumerate(after) if b[3] < rl), None)
        if brk is None or after[brk][0] > 1200: continue
        ent = rl; hit = False; ex = after[-1][4]
        for b in after[brk + 1:]:
            if b[2] >= rh: hit = True; ex = rh; break
        ret = (ent - ex) / ent * 100 - 0.21
        drop = (ent - min(b[3] for b in after[brk:])) / ent * 100
        rows.append((d, rvol >= 2, ret, hit, drop))
    time.sleep(0.05)
api.logout()
def show(name, R):
    if not R: print(name, '0 筆'); return
    rs = [r[2] for r in R]; w = [x for x in rs if x > 0]; l = [-x for x in rs if x <= 0]
    pf = sum(w) / sum(l) if l else 99
    print(f"{name}：{len(R)} 筆｜每筆平均 {st.mean(rs):+.2f}%｜賺的比例 {len(w)/len(R)*100:.0f}%｜獲利因子 {pf:.2f}｜碰到方框上緣 {sum(r[3] for r in R)/len(R)*100:.0f}%｜跌破後最多再跌 平均 {st.mean(r[4] for r in R):.2f}%")
T = [r for r in rows if r[0] == today]
print('=== 今天', today, '===')
show('量達標', [r for r in T if r[1]]); show('量未達', [r for r in T if not r[1]])
print('=== 最近約一個月（含今天）===')
show('量達標', [r for r in rows if r[1]]); show('量未達', [r for r in rows if not r[1]])
