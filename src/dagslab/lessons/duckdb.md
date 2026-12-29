# DuckDB y SQL analítico

## La idea

DuckDB es una base de datos analítica que cabe en una librería. No hay servidor: abres un
fichero (o la memoria) desde Python y ejecutas SQL. Lee y escribe CSV, JSON y Parquet
directamente, sin cargar antes los datos en ningún sitio.

```python
import duckdb

with duckdb.connect("data/lab.duckdb") as con:   # sin ruta, la base vive en memoria
    con.execute("create or replace table t as from read_csv('data/input/t.csv')")
    print(con.execute("select count(*) from t").fetchone())
```

## Modelo mental

```
CSV / JSON / Parquet ──read_*──▶ SQL (en tu proceso) ──COPY──▶ Parquet
                                     │
                              fichero .duckdb (opcional)
```

- **Columnar:** guarda y lee por columnas. Sumar una columna de millones de filas es rápido,
  buscar una fila suelta no es lo suyo.
- **Un proceso escribe:** mientras un proceso tiene el fichero abierto para escribir, ningún
  otro puede abrirlo. Dos tareas de Airflow en paralelo sobre el mismo `.duckdb` acaban en
  `Could not set lock on file`. O las pones en serie, o cada una escribe su propio Parquet.

El SQL que practicas aquí es casi el mismo en Spark SQL, Databricks o Postgres. Cambia el
motor, no las ideas.

## Tipos: decídelos tú

`read_csv` adivina los tipos mirando el fichero. Va bien para explorar y mal para un
pipeline: el dinero sale DOUBLE y un código `007` se convierte en 7.

```sql
from read_csv('t.csv', columns = {'id': 'VARCHAR', 'day': 'DATE', 'total': 'DECIMAL(10,2)'});
from read_csv('t.csv', types = {'total': 'DECIMAL(10,2)'});   -- adivina el resto
```

## Parquet particionado

```sql
copy (select * from sales) to 'out/sales' (format parquet, partition_by (day), overwrite);
from read_parquet('out/sales/*/*.parquet', hive_partitioning = true) where day = '2026-12-01';
```

El filtro por `day` solo abre esa carpeta. `overwrite` vacía el destino entero antes de
escribir. `overwrite_or_ignore` pisa los ficheros que coinciden y deja los demás.

## Funciones de ventana

Un `group by` junta filas. Una ventana calcula sobre un grupo **sin juntarlas**:

```sql
select
    store, day, revenue,
    rank()       over (partition by day order by revenue desc)   as day_rank,
    sum(revenue) over (partition by store order by day
                       rows between unbounded preceding and current row) as running,
    lag(revenue) over (partition by store order by day)          as previous
from sales;
```

- `row_number()` numera sin empates, `rank()` deja huecos tras un empate (1, 1, 3) y
  `dense_rank()` no los deja (1, 1, 2).
- `lag` mira la **fila** anterior, que no siempre es el **día** anterior. Si faltan días, une
  primero con un calendario o compara las fechas.
- Las ventanas se calculan después del `where`. Para filtrar por una, usa una CTE o `qualify`.

## Deduplicar

El patrón de siempre: una fila por clave, la más reciente.

```sql
select * from events
qualify row_number() over (partition by event_id order by updated_at desc) = 1;
```

`select distinct` solo quita filas idénticas. Y `where updated_at = max(...)` deja dos filas
si hay empate.

## Historia: SCD tipo 2

Una dimensión de tipo 2 guarda cada versión con su periodo de validez:

| sku | price | valid_from | valid_to | is_current |
|---|---|---|---|---|
| A1 | 5.00 | 2026-01-01 | 2026-03-10 | false |
| A1 | 5.50 | 2026-03-10 | null | true |

El periodo es cerrado por la izquierda y abierto por la derecha, así que cada fecha cae en
una sola versión: `day >= valid_from and (day < valid_to or valid_to is null)`. Con `between`,
el 10 de marzo saldrían dos precios y las ventas de ese día se contarían dos veces.

Hay dos formas de mantenerla:

- **MERGE sobre la tabla:** cierra la versión actual e inserta la nueva. Escala bien, pero
  hay que pensar qué pasa si repites un día antiguo.
- **Guardar las fotos diarias y reconstruir la historia:** más cálculo, pero el orden y las
  repeticiones dejan de importar.

## Esquema en estrella

```
dim_date   dim_store
      ╲     ╱
     fact_sales ── dim_product (SCD2)
```

- **Grano:** qué es una fila del hecho. Se decide primero y se escribe ("una línea de ticket").
- **Clave subrogada:** la dimensión tiene su propia clave. En una SCD2, `sku` se repite en
  cada versión y no sirve para unir.
- **Miembro desconocido:** una fila especial (clave -1) para los hechos cuya dimensión no
  existe. Con un `inner join` esas ventas desaparecen sin avisar.
- **Nunca unas dos hechos entre sí** por una clave que se repite en ambos: las filas se
  multiplican. Agrega cada uno por separado y une los resultados.

## Errores típicos

- Guardar dinero en DOUBLE.
- Abrir el mismo `.duckdb` desde dos procesos a la vez, por ejemplo una consola abierta
  mientras corre el DAG.
- Usar `rank()` para deduplicar: con un empate deja dos filas.
- Dejar una ventana sin desempate en el `order by`: el resultado cambia entre ejecuciones.

## Documentación

- https://duckdb.org/docs/stable/sql/functions/window_functions
- https://duckdb.org/docs/stable/sql/query_syntax/qualify
- https://duckdb.org/docs/stable/data/partitioning/hive_partitioning
