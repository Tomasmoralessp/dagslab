create table if not exists dim_date (
    date_key integer primary key,
    date date,
    year integer,
    month integer,
    day integer,
    iso_weekday integer,
    is_weekend boolean
);

create table if not exists dim_location (
    location_key varchar primary key,
    location_id varchar,
    name varchar,
    city varchar
);

create table if not exists dim_shift (
    shift_key varchar primary key,
    shift_id varchar,
    name varchar,
    opened_at timestamp,
    closed_at timestamp
);

-- Every version ever received. dim_product adds the validity periods to it.
create table if not exists product_versions (
    product_id varchar,
    name varchar,
    category varchar,
    unit_price decimal(10, 2),
    vat_rate decimal(4, 2),
    updated_at timestamp,
    primary key (product_id, updated_at)
);

create or replace view dim_product as
select
    md5(product_id || '|' || updated_at::date) as product_key,
    product_id,
    name,
    category,
    unit_price,
    vat_rate,
    updated_at::date as valid_from,
    lead(updated_at::date) over versions as valid_to,
    lead(updated_at) over versions is null as is_current
from product_versions
window versions as (partition by product_id order by updated_at)
union all
select '-1', 'unknown', 'unknown', 'unknown', null, null, null, null, true;

-- Grain: one row per ticket line.
create table if not exists fact_ticket_lines (
    line_id varchar primary key,
    ticket_id varchar,
    line_number integer,
    date_key integer,
    location_key varchar,
    shift_key varchar,
    product_key varchar,
    status varchar,
    quantity integer,
    unit_price decimal(10, 2),
    line_total decimal(12, 2)
);

-- Grain: one row per payment. A ticket can have several.
create table if not exists fact_payments (
    payment_id varchar primary key,
    ticket_id varchar,
    date_key integer,
    location_key varchar,
    method varchar,
    amount decimal(12, 2)
);

-- Drill-across: each fact is aggregated on its own before joining, so nothing multiplies.
create or replace view daily_reconciliation as
with sales as (
    select date_key, location_key, sum(line_total) as sales
    from fact_ticket_lines
    where status = 'paid'
    group by all
),

payments as (
    select date_key, location_key, sum(amount) as payments
    from fact_payments
    group by all
)

select
    d.date as business_date,
    l.location_id,
    coalesce(s.sales, 0)::decimal(12, 2) as sales,
    coalesce(p.payments, 0)::decimal(12, 2) as payments,
    (coalesce(s.sales, 0) - coalesce(p.payments, 0))::decimal(12, 2) as difference
from sales as s
full join payments as p using (date_key, location_key)
join dim_date as d using (date_key)
join dim_location as l using (location_key);
