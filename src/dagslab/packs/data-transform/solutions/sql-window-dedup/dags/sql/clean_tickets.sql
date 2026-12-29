-- One row per ticket: the latest version. row_number() keeps one even with exact repeats.
select *
from read_csv($source, header = true, columns = {
    'ticket_id': 'VARCHAR',
    'location_id': 'VARCHAR',
    'shift_id': 'VARCHAR',
    'business_date': 'DATE',
    'opened_at': 'TIMESTAMP',
    'status': 'VARCHAR',
    'total': 'DECIMAL(10,2)',
    'updated_at': 'TIMESTAMP'
})
qualify row_number() over (partition by ticket_id order by updated_at desc) = 1
order by ticket_id
