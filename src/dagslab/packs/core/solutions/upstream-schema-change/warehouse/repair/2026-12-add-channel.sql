-- Run by hand with psql before deploying the DAG that fills the column.
alter table staging.tickets add column if not exists channel text;
