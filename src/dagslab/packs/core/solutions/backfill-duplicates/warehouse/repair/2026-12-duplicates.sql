-- One-off repair, run by hand with psql after deploying the fixed DAG and before running
-- December 3, 4 and 5 again. Only touches the days of the bad backfill.
begin;

-- Keep the last version of each ticket. Manual tickets have a single row, so they survive.
delete from staging.tickets
where ctid in (
    select ctid
    from (select ctid, row_number() over (
                     partition by ticket_id order by updated_at desc, loaded_at desc) as n
          from staging.tickets) as versions
    where n > 1);

-- The mart can be rebuilt from staging: the runs of these days will do it.
delete from mart.daily_revenue where business_date between '2026-12-03' and '2026-12-05';

-- From now on the database refuses duplicates.
alter table staging.tickets add primary key (ticket_id);
alter table mart.daily_revenue add primary key (business_date, location_id);

commit;
