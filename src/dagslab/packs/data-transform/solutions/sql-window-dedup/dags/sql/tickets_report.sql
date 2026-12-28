-- Only looks at days <= $day, so any past day can be repeated.
with daily as (
    select location_id, business_date, count(*) as tickets, sum(total) as revenue
    from read_parquet($tickets, hive_partitioning = false)
    where status = 'paid'
        and business_date <= $day::date
        and business_date >= least(date_trunc('month', $day::date), $day::date - 1)
    group by all
),

windows as (
    select
        *,
        rank() over (partition by business_date order by revenue desc) as day_rank,
        sum(revenue) over (
            partition by location_id, date_trunc('month', business_date) order by business_date
        ) as month_revenue,
        -- the previous row may be older than yesterday: look at the calendar, not at the row
        coalesce(sum(revenue) over (
            partition by location_id order by business_date
            range between interval 1 day preceding and interval 1 day preceding
        ), 0) as previous_day_revenue
    from daily
)

select
    location_id,
    tickets,
    revenue::decimal(12, 2) as revenue,
    day_rank,
    month_revenue::decimal(12, 2) as month_revenue,
    previous_day_revenue::decimal(12, 2) as previous_day_revenue,
    (revenue - previous_day_revenue)::decimal(12, 2) as change
from windows
where business_date = $day::date
order by location_id
