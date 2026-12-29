-- Each measure is aggregated on its own before joining: a split bill does not count twice.
with tickets as (
    select
        t.ticket_id,
        t.business_date,
        coalesce(lo.location_id, 'unknown') as location_id,
        t.status
    from {{ ref('stg_tickets') }} as t
    left join {{ ref('dim_location') }} as lo using (location_id)
),

paid as (
    select business_date, location_id, count(*) as tickets
    from tickets
    where status = 'paid'
    group by business_date, location_id
),

sales as (
    select d.date as business_date, lo.location_id, sum(f.line_total) as sales
    from {{ ref('fact_ticket_lines') }} as f
    join {{ ref('dim_date') }} as d using (date_key)
    join {{ ref('dim_location') }} as lo using (location_key)
    group by d.date, lo.location_id
),

payments as (
    select t.business_date, t.location_id, sum(p.amount) as payments
    from {{ ref('stg_payments') }} as p
    join tickets as t using (ticket_id)
    group by t.business_date, t.location_id
)

select
    business_date,
    location_id,
    coalesce(paid.tickets, 0)::integer as tickets,
    coalesce(sales.sales, 0)::numeric(12, 2) as sales,
    coalesce(payments.payments, 0)::numeric(12, 2) as payments,
    (coalesce(sales.sales, 0) - coalesce(payments.payments, 0))::numeric(12, 2) as difference
from paid
full join sales using (business_date, location_id)
full join payments using (business_date, location_id)
