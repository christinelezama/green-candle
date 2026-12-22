import duckdb,sys,glob,math
r=sys.argv[1]; con=duckdb.connect()
for d in ['bitcoin-5m-2026-12-12','bitcoin-5m-15m-hourly-2026-06-15']:
    p=f'{r}/{d}'
    con.execute(f"create or replace view m as select * from read_csv('{p}/markets.csv')")
    print(d); print(con.sql("select series,count(*) n,avg((winning_outcome='Up')::int) up,sum((winning_outcome is null)::int) nullout,median(volume_usd) medvol,min(open_time),max(close_time),count(distinct condition_id) uc, median(epoch(resolved_at)-epoch(close_time)) med_res_s from m group by 1 order by 1"))
    print(con.sql(f"describe select * from read_parquet('{p}/history-*-compact.parquet')"))
    print(con.sql(f"select event_type,count(*) n,count(distinct trade_id) ut,sum(is_reseed::int) reseed,min(price),max(price) from read_parquet('{p}/history-*-compact.parquet') group by 1"))
    con.execute(f"create or replace view s as select s.*,m.series,m.winning_outcome,epoch_ms(m.open_time) o,epoch_ms(m.close_time) c from read_csv('{p}/snapshots.csv') s join m using(market_id)")
    print(con.sql("select series,count(*) n,avg(spread) sp,median(spread) msp,sum((best_bid>=best_ask)::int) crossed,sum((best_bid is null or best_ask is null)::int) onesided,median(ask_depth) from s group by 1"))
    print(con.sql(f"select * from read_parquet('{p}/reference-BTC.parquet') limit 2"))
