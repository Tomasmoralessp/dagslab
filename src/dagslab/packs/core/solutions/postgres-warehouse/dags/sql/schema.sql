create schema if not exists staging;
create schema if not exists mart;

create table if not exists staging.orders (
    order_id   text primary key,
    customer   text not null,
    amount     numeric(10, 2) not null,
    status     text not null,
    created_at timestamptz not null
);

create table if not exists mart.customer_totals (
    customer text primary key,
    orders   integer not null,
    total    numeric(12, 2) not null
);
