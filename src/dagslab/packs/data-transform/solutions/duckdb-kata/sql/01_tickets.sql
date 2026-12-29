-- Explicit types: money is DECIMAL, never a float, and the file cannot change them.
create or replace table tickets as
select *
from read_csv(
    'data/input/tickets.csv',
    header = true,
    columns = {
        'ticket_id': 'VARCHAR',
        'location_id': 'VARCHAR',
        'shift_id': 'VARCHAR',
        'business_date': 'DATE',
        'opened_at': 'TIMESTAMP',
        'status': 'VARCHAR',
        'total': 'DECIMAL(10,2)',
        'updated_at': 'TIMESTAMP'
    }
);
