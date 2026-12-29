# De tu Spark local a Databricks

Este pack enseña Spark y Delta Lake de código abierto. El examen *Data Engineer Associate* pregunta además
por el producto. Aquí tienes qué parte ya practicas, qué cambia de nombre y qué solo puedes tocar en
Databricks. La referencia es la guía oficial del examen de agosto de 2026.

## Lo que practicas aquí y su equivalente

| Aquí | En Databricks | Qué cambia |
|---|---|---|
| Servicio `spark` con Spark Connect | Cómputo serverless, clúster de jobs o all-purpose, SQL warehouse | Allí eliges tipo, tamaño y coste. La API de DataFrames es la misma |
| `readStream` de ficheros con checkpoint y `availableNow` | **Auto Loader**: `format("cloudFiles")` | Ver abajo |
| Repetir el trabajo sin recargar ficheros | **COPY INTO** | Es SQL y recuerda en la propia tabla qué ficheros cargó |
| `_rescued` con la línea ilegible | `_rescued_data` de Auto Loader | Guarda también las columnas que no estaban en el esquema |
| Tablas por ruta: `` delta.`/data/...` `` | Tablas de **Unity Catalog**: `catalog.schema.table` | Permisos, linaje y tablas gestionadas |
| `OPTIMIZE`, `CLUSTER BY`, `VACUUM` a mano | **Predictive optimization** | Databricks decide cuándo lanzarlos en tablas gestionadas de Unity Catalog. No hace ZORDER |
| Trabajo medallion con reglas y cuarentena | **Lakeflow pipelines** (Declarative Pipelines) | Declaras tablas y *expectations*, y el motor calcula el orden y lo incremental |
| DAG de Airflow | **Lakeflow Jobs** | Ver abajo |
| Repo con compose y `.env` | **Declarative Automation Bundles** | `databricks.yml` con targets dev, test y prod |

## Expectations

Son las reglas de calidad de una pipeline: un nombre, una condición y qué hacer con la fila que no la cumple.

| SQL | Qué pasa con la fila mala |
|---|---|
| `EXPECT (...)` | entra igual y se cuenta en las métricas |
| `EXPECT (...) ON VIOLATION DROP ROW` | se descarta y se cuenta |
| `EXPECT (...) ON VIOLATION FAIL UPDATE` | para la carga hasta que alguien lo mire |

La cuarentena no viene de serie. Se hace como aquí: otra tabla con las filas que no cumplen.

## Auto Loader no es solo un stream de ficheros

La fuente de ficheros de Spark hace lo esencial: descubre ficheros nuevos y los carga exactamente una
vez gracias al checkpoint. Auto Loader añade lo que falta a gran escala:

- **Descubrimiento:** además de listar la carpeta, puede usar notificaciones del almacenamiento.
- **Esquema:** lo infiere, lo guarda en `cloudFiles.schemaLocation` y lo evoluciona. Con
  `addNewColumns` el stream **se para** al ver una columna nueva, la apunta y la acepta al relanzarlo.
- **Rescate:** `_rescued_data` recoge lo que no encaja en el esquema.

```python
# solo funciona en Databricks
(spark.readStream.format("cloudFiles")
 .option("cloudFiles.format", "json")
 .option("cloudFiles.schemaLocation", schema_path)
 .load(landing)
 .writeStream.option("checkpointLocation", checkpoint)
 .trigger(availableNow=True)
 .toTable("main.bronze.tickets"))
```

```sql
-- también solo en Databricks
copy into main.bronze.tickets
from 's3://bucket/landing/'
fileformat = json
copy_options ('mergeSchema' = 'true');
```

**Cuál elegir:** COPY INTO para cargas sencillas, en SQL y con miles de ficheros. Auto Loader cuando son
muchos más, llegan sin parar o el esquema cambia. **Lakeflow Connect** cuando el origen es una
aplicación o una base de datos y hay un conector gestionado para ella.

## Airflow y Lakeflow Jobs

| Airflow | Lakeflow Jobs |
|---|---|
| DAG, tarea, dependencias | Job, task, *depends on* |
| `retries` | *Retries* de la task |
| `trigger_rule` | *Run if* (all succeeded, at least one failed...) |
| `@task.branch` | Task *If/else condition* |
| `.expand()` | Task *For each* |
| Schedule con cron | Trigger *Scheduled* |
| Sensor de fichero | Trigger *File arrival* |
| Asset actualizado | Trigger *Table update* |
| Relanzar solo lo fallido | *Repair run* |

## Lo que no se puede practicar en local

Esto entra en el examen y se hace en
[Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition), que es gratis:

- **Plataforma:** elegir cómputo (serverless, job cluster, all-purpose, SQL warehouse) según carga y coste.
- **Ingesta:** Auto Loader y COPY INTO de verdad, y Lakeflow Connect con sus conectores estándar y
  gestionados.
- **Gold:** vistas materializadas y streaming tables, y en qué se diferencian de una vista y una tabla.
- **Lakeflow Jobs:** crear tasks de notebook, SQL, dashboard y pipeline, con ramas, bucles y los tres
  triggers de la guía (*scheduled*, *file arrival* y *table update*). Leer el historial de runs y el
  grafo de tareas.
- **CI/CD:** Git folders desde el workspace y desplegar un bundle con la CLI (`databricks bundle
  validate`, `deploy` y `run`), con variables por target.
- **Unity Catalog:** tablas gestionadas y externas, y pasar de externa a gestionada con `ALTER TABLE ... SET
  MANAGED`. `GRANT` y `REVOKE`. La guía nombra también `DENY`, pero Unity Catalog no lo tiene: solo existe
  en el catálogo antiguo, `hive_metastore`.
- **Seguridad fina:** filtros por fila, máscaras por columna y políticas ABAC.
- **Diagnóstico:** clústeres que no arrancan, librerías en conflicto y predictive optimization.

Free Edition solo tiene cómputo serverless, con límites de uso, y no da acceso a la consola de cuenta. La
configuración de clústeres clásicos y los conectores de Lakeflow Connect que leen cambios (CDC) de una base
de datos no están: esa parte toca estudiarla en la documentación.

## Para leer más

- [Auto Loader](https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/)
- [COPY INTO](https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/copy-into/)
- [Lakeflow Jobs](https://docs.databricks.com/aws/en/jobs/)
- [Declarative Pipelines](https://docs.databricks.com/aws/en/ldp/)
- [Bundles](https://docs.databricks.com/aws/en/dev-tools/bundles/)
- [Unity Catalog](https://docs.databricks.com/aws/en/data-governance/unity-catalog/)
