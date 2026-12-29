# Spark: DataFrames, planes y shuffle

## El modelo mental

```
tu script (cliente) ──plan──▶ driver ──tareas──▶ executors
   SPARK_REMOTE               optimiza            leen, filtran, agregan
```

- El **driver** convierte tus operaciones en un plan, lo optimiza (Catalyst) y lo reparte.
- Los **executors** hacen el trabajo. Cada uno ejecuta **tareas**, y cada tarea procesa una
  **partición** de los datos.
- Un **job** nace de una acción. Se parte en **stages**, y el corte entre dos stages es un
  **shuffle**: mover filas por la red para juntar las que comparten clave.

En este pack hay una sola máquina: `local[4]` es un driver que hace también de executor con 4 hilos.

## Spark Connect

Tu script es un **cliente ligero**: manda el plan por gRPC a un servidor que tiene la JVM. Con la
variable `SPARK_REMOTE=sc://host:15002`, `SparkSession.builder.getOrCreate()` se conecta a él. Es la
arquitectura del cómputo serverless y estándar de Databricks. Consecuencias:

- No hay `spark.sparkContext` ni RDD. Se trabaja con DataFrames y SQL.
- El servidor sigue vivo entre scripts, y su UI (puerto 4040) guarda lo que has lanzado.
- Las rutas se resuelven en el servidor, que no conoce la carpeta desde la que lanzas el script. Usa
  siempre rutas absolutas.
- Una UDF viaja serializada: cliente y servidor necesitan la misma versión menor de Python.

El servidor se configura en `$SPARK_HOME/conf/spark-defaults.conf`. Delta Lake necesita sus dos jars
y estas dos líneas:

```
spark.sql.extensions             io.delta.sql.DeltaSparkSessionExtension
spark.sql.catalog.spark_catalog  org.apache.spark.sql.delta.catalog.DeltaCatalog
```

## Perezoso hasta la acción

Las **transformaciones** (`select`, `where`, `join`, `groupBy`) solo construyen el plan. Las **acciones**
(`count`, `collect`, `show`, `write`) lo ejecutan. Por eso un error de datos salta al escribir y no en
la línea que lo causa.

```python
from pyspark.sql import SparkSession, functions as F

spark = SparkSession.builder.getOrCreate()
shifts = spark.read.schema("shift_id string, hours int").json("/data/shifts.json")
long = shifts.where("hours > 5").withColumn("minutes", F.col("hours") * 60)  # nada se ejecuta
long.write.mode("overwrite").parquet("/data/long_shifts")                    # ahora sí
```

`write` crea una **carpeta** con un fichero por partición, no un fichero.

## Esquemas y tipos

- **Declara el esquema.** Inferirlo obliga a leer los datos dos veces, y el tipo depende de lo que
  haya ese día.
- El dinero va en `decimal(p, s)`, nunca en `double`.
- Spark 4 trae el **modo ANSI** activo: `cast('n/a' as int)` falla. Para obtener null pide
  `try_cast` o `try_to_date`.

## Joins

| Tipo | Qué queda |
|---|---|
| `inner` | solo las claves que están en los dos lados |
| `left` | todo el lado izquierdo, con nulls si no hay pareja |
| `left_anti` | lo de la izquierda que **no** tiene pareja |
| `left_semi` | lo de la izquierda que tiene pareja, sin columnas de la derecha |
| `cross` | todas las combinaciones |

Para varias claves pasa una lista: `a.join(b, ["business_date", "location_id"])`.

Y dos formas de ejecutarlos:

- **Sort-merge join:** hace shuffle de los dos lados por la clave. Es la normal entre tablas grandes.
- **Broadcast hash join:** copia la tabla pequeña entera a cada executor y no mueve la grande. Spark lo
  elige solo por debajo de `spark.sql.autoBroadcastJoinThreshold` (10 MB), y tú lo pides con
  `F.broadcast(small)`. Con una tabla grande agota la memoria.

## Unir filas

`union` y `unionAll` son lo mismo en PySpark: pegan **por posición** y no quitan duplicados. En SQL,
`UNION` sí los quita y `UNION ALL` no. `unionByName` pega por nombre, y con
`allowMissingColumns=True` rellena con null lo que falte.

## Arrays y duplicados

- `F.explode(col)` saca una fila por elemento y **pierde** las filas con el array vacío o nulo.
  `explode_outer` las conserva. `posexplode` añade la posición.
- `dropDuplicates(["id"])` deja una fila **cualquiera** por clave. Si te importa cuál, usa
  `row_number()` sobre una ventana ordenada.

## Agregados

- `F.countDistinct` es exacto y caro: mueve todos los valores distintos.
- `F.approx_count_distinct(col, rsd=0.05)` usa HyperLogLog++: memoria fija y un error típico del 5 %.
- `df.summary()` da count, mean, stddev, min, cuartiles y max de un vistazo.

## Los cuatro mandos que hay que conocer

| Parámetro | Qué controla |
|---|---|
| `spark.sql.shuffle.partitions` | particiones tras un shuffle de DataFrames (200 por defecto) |
| `spark.default.parallelism` | lo mismo para RDD |
| `spark.driver.memory`, `spark.executor.memory` | memoria de cada proceso, fijada al arrancar |
| `spark.sql.autoBroadcastJoinThreshold` | tamaño máximo para hacer broadcast solo |

**AQE** (Adaptive Query Execution) ajusta el plan mientras corre: junta particiones pequeñas, cambia un
join a broadcast y parte las particiones descompensadas de un join.

## Errores típicos

- `collect()` sobre algo grande: todo acaba en la memoria del driver.
- `count()` después de cada paso en producción: cada uno relee todo desde el origen.
- Contar tickets después de un explode sin `countDistinct`.
- Un `inner` contra un catálogo incompleto: las ventas desaparecen sin ningún error.

## Para leer más

- [Spark Connect](https://spark.apache.org/docs/4.3.0/spark-connect-overview.html)
- [Rendimiento de Spark SQL](https://spark.apache.org/docs/4.3.0/sql-performance-tuning.html)
