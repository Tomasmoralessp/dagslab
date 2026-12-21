# Intervalos de datos, idempotencia y backfill

## Dos tipos de schedule en Airflow 3.4

| Schedule | Timetable | Intervalo del run |
|---|---|---|
| `"@daily"`, `"0 6 * * *"` | `CronTriggerTimetable` | ninguno: `data_interval_start == data_interval_end == logical_date` |
| `CronDataIntervalTimetable("@daily", timezone="UTC")` | `CronDataIntervalTimetable` | `[medianoche anterior, medianoche)` |
| `timedelta(days=1)` | `DeltaTriggerTimetable` | ninguno |

Si tu pipeline procesa "los datos de un periodo", quieres **intervalos**. El run que se
dispara a las 00:00 del día 9 cubre `[día 8 00:00, día 9 00:00)`, así que **procesa el
día 8**. Su partición se llama por `data_interval_start`.

```python
from airflow.timetables.interval import CronDataIntervalTimetable

@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 12, 1), catchup=False)
def daily():
    @task
    def extract(data_interval_start=None, data_interval_end=None):
        # filtra start <= ts < end (cerrado por la izquierda y abierto por la derecha)
        ...
```

## Nunca `datetime.now()`

Una tarea que usa la hora actual da resultados distintos según **cuándo** se ejecute. Si
mañana relanzas el run de ayer, procesará el día equivocado. Con `data_interval_start` un
run siempre procesa lo mismo, se ejecute cuando se ejecute.

## Idempotencia

Ejecutar el mismo run dos veces tiene que dejar **exactamente** el mismo resultado:

- **Sobrescribe la partición, no añadas al final.** Si añades, el reintento duplica filas.
- **Escribe a un temporal y renómbralo** (`os.replace`): el renombrado es atómico, y nadie
  lee medio fichero.
- En bases de datos: borra y luego inserta en la misma transacción, o haz upsert.

Los retries (`default_args={"retries": 2}`) solo son seguros si tus tareas son
idempotentes.

## Backfill

Rellenar el pasado lo hace el scheduler, en runs normales marcados como backfill:

```bash
docker compose exec airflow-scheduler airflow backfill create \
  --dag-id daily_orders --from-date 2026-12-01 --to-date 2026-12-07
```

Crea un run por intervalo de ese rango (`run_id` que empieza por `backfill__`). Necesita
que el scheduler esté corriendo y que el DAG ya esté registrado: un DAG recién escrito
tarda hasta un `refresh_interval` en aparecer, o fuérzalo con `airflow dags reserialize`.
Sigue el progreso en la UI.

`catchup=False` evita que, al despausar, Airflow lance todos los runs desde `start_date`
hasta hoy. El pasado lo rellenas tú cuando quieres, con un backfill.

## Para probar un día concreto

```bash
docker compose exec airflow-scheduler airflow dags test daily_orders 2026-12-09
```

Con `CronDataIntervalTimetable`, esto procesa el intervalo `[2026-12-08, 2026-12-09)`.
