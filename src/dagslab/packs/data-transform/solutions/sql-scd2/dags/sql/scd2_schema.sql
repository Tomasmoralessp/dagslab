create table if not exists product_snapshots (
    snapshot_date date,
    product_id varchar,
    name varchar,
    category varchar,
    unit_price decimal(10, 2),
    vat_rate decimal(4, 2),
    primary key (snapshot_date, product_id)
);

create table if not exists product_history (
    product_id varchar,
    name varchar,
    category varchar,
    unit_price decimal(10, 2),
    vat_rate decimal(4, 2),
    valid_from date,
    valid_to date,
    is_current boolean,
    primary key (product_id, valid_from)
);
