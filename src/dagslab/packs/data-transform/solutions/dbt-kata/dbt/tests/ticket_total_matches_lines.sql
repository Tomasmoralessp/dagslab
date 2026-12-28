-- Rows returned = failures: tickets whose total is not the sum of their lines.
select
    t.ticket_id,
    t.total,
    sum(l.line_total) as lines_total
from {{ ref('stg_tickets') }} as t
left join {{ ref('stg_ticket_lines') }} as l using (ticket_id)
group by all
having t.total is distinct from sum(l.line_total)
