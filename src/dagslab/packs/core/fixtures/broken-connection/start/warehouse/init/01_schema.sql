create schema staging;
create schema mart;

create table staging.payments (
    payment_id    text primary key,
    ticket_id     text not null,
    method        text not null,
    amount        numeric(10, 2) not null,
    paid_at       timestamptz not null,
    business_date date not null
);

create table mart.daily_payments (
    business_date date not null,
    method        text not null,
    payments      integer not null,
    amount        numeric(12, 2) not null,
    primary key (business_date, method)
);
