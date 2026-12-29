create schema if not exists billing_raw;
create schema if not exists quarantine;
create schema if not exists published;

create table if not exists billing_raw.tickets (
    ticket_id     text not null,
    location_id   text not null,
    business_date date not null,
    status        text not null,
    total         numeric(10, 2) not null
);

create table if not exists billing_raw.ticket_lines (
    line_id       text not null,
    ticket_id     text not null,
    business_date date not null,
    product_id    text not null,
    quantity      integer not null,
    line_total    numeric(10, 2) not null
);

create table if not exists quarantine.ticket_lines (
    line_id       text not null,
    ticket_id     text not null,
    business_date date not null,
    product_id    text not null,
    quantity      integer not null,
    line_total    numeric(10, 2) not null,
    reason        text not null
);

create table if not exists published.daily_sales (
    business_date date not null,
    location_id   text not null,
    tickets       integer not null,
    units         integer not null,
    revenue       numeric(12, 2) not null,
    primary key (business_date, location_id)
);
