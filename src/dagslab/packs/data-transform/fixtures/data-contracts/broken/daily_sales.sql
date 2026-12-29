-- Broken on purpose: revenue becomes text. Only an enforced contract stops it.
{{ config(materialized='table') }}
select date '2026-12-01' as business_date, 'L01'::text as location_id, 1::integer as tickets,
       1::integer as units, '10.00 EUR'::text as revenue
