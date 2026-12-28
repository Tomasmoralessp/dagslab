-- The summary and the fact must tell the same total.
select a.total as billing_total, b.total as fact_total
from (select sum(sales) as total from {{ ref('daily_billing') }}) as a
cross join (select sum(line_total) as total from {{ ref('fact_ticket_lines') }}) as b
where a.total is distinct from b.total
