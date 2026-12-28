create schema staging;
create schema mart;

create table staging.tickets (
    ticket_id     text primary key,
    location_id   text not null,
    business_date date not null,
    status        text not null,
    total         numeric(10, 2) not null,
    updated_at    timestamptz not null,
    channel       text  -- only in files with the new layout
);

create table mart.daily_sales (
    business_date date not null,
    location_id   text not null,
    tickets       integer not null,
    revenue       numeric(12, 2) not null,
    primary key (business_date, location_id)
);
