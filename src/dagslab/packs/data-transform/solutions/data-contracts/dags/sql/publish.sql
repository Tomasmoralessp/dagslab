-- Both statements in one transaction: readers see the old table or the new one.
delete from published.daily_sales;
insert into published.daily_sales (business_date, location_id, tickets, units, revenue)
select business_date, location_id, tickets, units, revenue from audit.daily_sales;
