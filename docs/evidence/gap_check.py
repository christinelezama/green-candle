import duckdb,sys
r=sys.argv[1]
for d in ['bitcoin-5m-2026-12-12','bitcoin-5m-15m-hourly-2026-06-15']:
    p=f'{r}/{d}'
    print(d,duckdb.sql(f"""with e as (select filename f,event_type,t from read_parquet('{p}/history-*-compact.parquet',filename=true)), g as (select f,t-lag(t) over(partition by f order by t) dt from e) select max(dt)/1000 max_gap_s, sum((dt>10000)::int) gaps10s, sum((dt>60000)::int) gaps60s from g""").fetchall(),
    duckdb.sql(f"select count(*), count(*) filter (where data_end < close_time - interval 5 second) early_end, count(*) filter (where data_start > open_time + interval 5 second) late_start from read_csv('{p}/markets.csv')").fetchall(),
    duckdb.sql(f"select count(*) from (select series, open_time, lead(open_time) over (partition by series order by open_time) n from read_csv('{p}/markets.csv') where series='btc-up-or-down-5m') where n is not null and n-open_time > interval 5 minute").fetchall())
