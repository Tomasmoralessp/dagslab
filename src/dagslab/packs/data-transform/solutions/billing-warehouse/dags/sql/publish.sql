-- One transaction: BI reads yesterday's star or today's, never a mix.
{% set tables = ["marts.dim_date", "marts.dim_location", "marts.dim_product",
                 "marts.fact_ticket_lines", "marts.daily_billing"] %}
{% for table in tables %}
delete from {{ table }};
insert into {{ table }} select * from build.{{ table.split(".")[1] }};
{% endfor %}
delete from quarantine.ticket_lines;
insert into quarantine.ticket_lines select * from build.rejected_lines;
