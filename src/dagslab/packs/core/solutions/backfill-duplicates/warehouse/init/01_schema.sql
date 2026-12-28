create schema staging;
create schema mart;

create table staging.tickets (
    ticket_id     text primary key,
    location_id   text not null,
    status        text not null,
    total         numeric(10, 2) not null,
    updated_at    timestamptz not null,
    business_date date not null,
    source        text not null default 'pos',  -- pos: from a file, manual: typed in by hand
    loaded_at     timestamptz not null default now()
);

create table mart.daily_revenue (
    business_date date not null,
    location_id   text not null,
    tickets       integer not null,
    revenue       numeric(12, 2) not null,
    primary key (business_date, location_id)
);
