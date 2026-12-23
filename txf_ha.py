# 12/10 檢查：台指期 15 分K「平均K收盤」和「真實收盤」差多少點（學員快訊價差問題）
import os, datetime as dt, statistics as st
import shioaji as sj
from quiet import hush
api = hush(sj.Shioaji()); api.login(api_key=os.environ['SJ_API_KEY'], secret_key=os.environ['SJ_SECRET_KEY'], subscribe_trade=False)
c = api.Contracts.Futures.TXF.TXFR1
today = dt.date.today()
kb = api.kbars(c, start=(today - dt.timedelta(days=30)).isoformat(), end=today.isoformat())
B = {}
for t, o, h, l, cl in zip(kb.ts, kb.Open, kb.High, kb.Low, kb.Close):
    s = dt.datetime.utcfromtimestamp(t / 1e9) - dt.timedelta(minutes=1)
    m = s.hour * 60 + s.minute
    if m < 525 or m >= 825: continue           # 日盤 08:45～13:45
    k = (s.date(), (m - 525) // 15)
    b = B.get(k)
    if b is None: B[k] = [o, h, l, cl]
    else: b[1] = max(b[1], h); b[2] = min(b[2], l); b[3] = cl
ks = sorted(B); ho = hc = None; D = []; DO = []
for k in ks:
    o, h, l, cl = B[k]
    nc = (o + h + l + cl) / 4; no = (o + cl) / 2 if ho is None else (ho + hc) / 2
    ho, hc = no, nc
    D.append(abs(cl - nc)); DO.append(abs(o - no))
D.sort(); DO.sort()
q = lambda a, p: a[int(len(a) * p) - 1]
print(f'15分K {len(D)} 根｜收盤差：平均 {st.mean(D):.0f} 點、中位 {q(D,.5):.0f}、90% {q(D,.9):.0f}、最大 {D[-1]:.0f}、超過250點 {sum(x>250 for x in D)} 根')
print(f'開盤差：平均 {st.mean(DO):.0f} 點、90% {q(DO,.9):.0f}、最大 {DO[-1]:.0f}、超過250點 {sum(x>250 for x in DO)} 根')
api.logout()
