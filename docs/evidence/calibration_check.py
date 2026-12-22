import duckdb,sys,json,math,numpy as np,pandas as pd,glob,os
r=sys.argv[1]
def run(d,series,FR):
    p=f'{r}/{d}'
    m=pd.read_csv(f'{p}/markets.csv'); m=m[m.series==series].copy()
    m['o']=pd.to_datetime(m.open_time).astype('datetime64[ms, UTC]').astype('int64'); m['c']=pd.to_datetime(m.close_time).astype('datetime64[ms, UTC]').astype('int64')
    m['up']=(m.winning_outcome=='Up').astype(int)
    ref=duckdb.sql(f"select timestamp t,price::double px from read_parquet('{p}/reference-BTC.parquet') order by 1").df()
    t=ref.t.values; px=ref.px.values
    last=lambda x: px[max(np.searchsorted(t,x,side='right')-1,0)]
    def twap(x,w=60000):
        g=np.arange(x-w+1000,x+1,1000); return np.mean(px[np.clip(np.searchsorted(t,g,side='right')-1,0,None)])
    ok=m[(m.o>=t[0]+60000)&(m.c<=t[-1])]
    a=[(last(c)>=last(o))==u for o,c,u in zip(ok.o,ok.c,ok.up)]
    b=[(twap(c)>=twap(o))==u for o,c,u in zip(ok.o,ok.c,ok.up)]
    print(f'\n== {d} {series}: markets={len(m)} up={m.up.mean():.3f}; Binance point agrees {np.sum(a)}/{len(a)}; Binance 60s avg agrees {np.sum(b)}/{len(b)}')
    # book at horizon via compact snapshots+deltas replay
    rows=[]
    for _,x in m.iterrows():
        e=duckdb.sql(f"select event_type,t,price,size,side,bids,asks from read_parquet('{p}/{x.file}')").df()
        e['k']=range(len(e))
        for f in (0.2,0.5,0.8):
            T=x.o+int(f*(x.c-x.o)); q=e[e.t<=T]
            s=q[q.event_type=='snapshot']
            if s.empty: rows.append((x.market_id,f,None,None,x.up,None)); continue
            i=s.index[-1]; B={float(l['price']):float(l['size']) for l in json.loads(e.bids[i] or '[]')}; A={float(l['price']):float(l['size']) for l in json.loads(e.asks[i] or '[]')}
            upd=q[(q.index>i)&(q.event_type=='delta')]; 
            for pr,sz,sd in zip(upd.price,upd['size'],upd.side):
                D=B if sd=='BUY' else A; O=A if sd=='BUY' else B
                if sz==0: D.pop(pr,None)
                else:
                    D[pr]=sz
                    for z in [z for z in O if (z<=pr if sd=='BUY' else z>=pr)]: O.pop(z)
            rows.append((x.market_id,f,max(B) if B else None,min(A) if A else None,x.up,T-s.t.iloc[-1]))
    z=pd.DataFrame(rows,columns=['id','f','bid','ask','up','age'])
    for f,g in z.groupby('f'):
        n0=len(g); g=g.dropna(subset=['bid','ask']); q=(g.bid+g.ask)/2; qc=q.clip(.005,.995)
        fee=lambda P:FR*P*(1-P)
        lead=q>=.5; pay=np.where(lead,g.ask,1-g.bid); win=np.where(lead,g.up,1-g.up)
        gr=win-q.where(lead,1-q); net=win-pay-fee(pay)
        def ci(v): v=np.asarray(v,float); return f'{100*v.mean():+.2f}c [{100*(v.mean()-1.96*v.std(ddof=1)/len(v)**.5):+.2f},{100*(v.mean()+1.96*v.std(ddof=1)/len(v)**.5):+.2f}]'
        print(f' at {f:.0%} of window n={len(g)}/{n0} spread_mean={100*(g.ask-g.bid).mean():.2f}c Brier={np.mean((q-g.up)**2):.4f} logloss={-np.mean(g.up*np.log(qc)+(1-g.up)*np.log(1-qc)):.4f} base-Brier={g.up.mean()*(1-g.up.mean()):.4f} | leader mid-gross {ci(gr)} | leader taker net {ci(net)}')
run('bitcoin-5m-2026-12-12','btc-up-or-down-5m',0.05)
run('bitcoin-5m-15m-hourly-2026-06-15','btc-up-or-down-5m',0.07)
run('bitcoin-5m-15m-hourly-2026-06-15','btc-up-or-down-15m',0.07)
run('bitcoin-5m-15m-hourly-2026-06-15','btc-up-or-down-hourly',0.07)
for e in (.5,1,2,3):
  for p in (.5,.9): print(f'edge {e}c at p={p}: n for 80% power (2-sided 5%) = {math.ceil((2.8016**2)*p*(1-p)/(e/100)**2)}')
