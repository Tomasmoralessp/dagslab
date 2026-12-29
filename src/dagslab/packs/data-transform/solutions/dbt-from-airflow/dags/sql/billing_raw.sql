create schema if not exists raw;

create table if not exists raw.tickets (
    ticket_id     text not null,
    location_id   text not null,
    business_date date not null,
    status        text not null,
    total         numeric(10, 2) not null
);

create table if not exists raw.ticket_lines (
    line_id       text not null,
    ticket_id     text not null,
    business_date date not null,
    product_id    text not null,
    quantity      integer not null,
    line_total    numeric(10, 2) not null
);
