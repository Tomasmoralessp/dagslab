# Diseño: billing_lakehouse

## Qué hace

Cada día carga la entrega de los locales y actualiza un lakehouse con tres capas en Delta Lake.

```
landing/<día> -> bronze -> silver -> quality_gate -> gold
```

## Decisiones

- **Airflow orquesta y Spark procesa.** Las tareas mandan el plan a un servidor Spark Connect. Por XCom solo
  viaja la fecha, nunca datos.
- **La lógica vive en `jobs/medallion.py`** y el DAG la importa. Se puede probar y lanzar sin Airflow.
- **Una tarea por capa.** Si falla gold, el reintento no repite bronze.
- **Idempotencia.** Bronze no carga dos veces un día, silver usa MERGE y gold reemplaza solo los
  business_date de la entrega. Por eso los reintentos y los backfills son seguros.
- **Un run cada vez.** Todos escriben en las mismas tablas, y dos MERGE a la vez pueden chocar. El backfill
  se lanza con `--max-active-runs 1`.
- **La puerta de calidad va antes de gold.** Con más de un 20 % de tickets en cuarentena, gold se queda como
  estaba. Falla sin reintentos, porque los datos no mejoran solos.

## Qué pasaría en producción

- La puerta avisaría a alguien con un callback de fallo.
- `OPTIMIZE` y `VACUUM` irían en un DAG semanal aparte.
- Spark sería un clúster o Databricks. En el DAG solo cambia `SPARK_REMOTE`.
