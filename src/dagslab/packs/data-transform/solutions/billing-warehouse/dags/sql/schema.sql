create schema if not exists raw;
create schema if not exists marts;
create schema if not exists quarantine;

-- raw keeps every delivery as it came. dbt decides types and which version is the good one.
create table if not exists raw.locations (
    delivered_on date, location_id text, name text, city text
);
create table if not exists raw.products (
    delivered_on date, product_id text, name text, category text, unit_price text, updated_at text
);
create table if not exists raw.tickets (
    delivered_on date, ticket_id text, location_id text, business_date text, status text,
    updated_at text
);
create table if not exists raw.ticket_lines (
    delivered_on date, line_id text, ticket_id text, product_id text, quantity text,
    unit_price text, line_total text
);
create table if not exists raw.payments (
    delivered_on date, payment_id text, ticket_id text, method text, amount text
);

create table if not exists marts.dim_date (
    date_key integer primary key, date date, year integer, month integer, day integer,
    iso_weekday integer
);
create table if not exists marts.dim_location (
    location_key text primary key, location_id text, name text, city text
);
create table if not exists marts.dim_product (
    product_key text primary key, product_id text, name text, category text,
    unit_price numeric(10, 2), valid_from date, valid_to date, is_current boolean
);
create table if not exists marts.fact_ticket_lines (
    line_id text primary key, ticket_id text, date_key integer, location_key text,
    product_key text, quantity integer, unit_price numeric(10, 2), line_total numeric(12, 2)
);
create table if not exists marts.daily_billing (
    business_date date, location_id text, tickets integer, sales numeric(12, 2),
    payments numeric(12, 2), difference numeric(12, 2),
    primary key (business_date, location_id)
);
create table if not exists quarantine.ticket_lines (
    line_id text primary key, ticket_id text, quantity integer, line_total numeric(12, 2),
    reason text
);
