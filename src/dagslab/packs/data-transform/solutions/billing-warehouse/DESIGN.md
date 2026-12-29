# billing-warehouse: diseño

`create_tables >> load_delivery >> dbt_build >> publish`

## Grano

`fact_ticket_lines` tiene una fila por línea válida de un ticket pagado. `daily_billing` tiene
una por día de venta y local. El precio del producto sale de la versión en vigor ese día.

## Idempotencia

`raw` guarda cada entrega con su `delivered_on`, y repetir un día reemplaza solo esa entrega. Lo
demás se reconstruye desde `raw`. Las claves subrogadas son un hash de la clave natural, así que
no cambian al reconstruir. La excepción es el snapshot de productos: guarda estado, y por eso
los días se procesan en orden (`max_active_runs=1`).

## Datos tardíos

El día de venta no es el día de entrega. Un ticket puede llegar dos días tarde o repetido en
otra entrega, y siempre gana la versión con el `updated_at` más reciente. Como los marts se
rehacen enteros, no hace falta un lookback.

## Calidad

Una columna que falta detiene el run antes de cargar. Los importes negativos se apartan en
`quarantine.ticket_lines`. dbt construye en el esquema `build`, y solo se copia a `marts`, en una
transacción, si pasan todos los tests.

## En producción

Con años de datos, los hechos serían incrementales con un lookback de dos días. Añadiría un aviso
cuando falle un run o crezca la cuarentena, y copias de seguridad del snapshot.
