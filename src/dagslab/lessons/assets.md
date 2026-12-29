# Assets: DAGs que se disparan con datos

## La idea

Un **asset** representa un dato (un fichero, una tabla) por su URI. Una tarea que lo
actualiza lo declara en `outlets`. Un DAG cuyo `schedule` es ese asset se ejecuta cada vez
que se actualiza, sin cron.

```python
from airflow.sdk import Asset, dag, task

orders = Asset("file:///opt/airflow/data/staging/orders.parquet")

@dag(schedule=None, ...)
def producer():
    @task(outlets=[orders])
    def stage(): ...

@dag(schedule=[orders], ...)
def consumer():
    ...
```

```
producer.stage ──(evento de asset)──▶ scheduler ──▶ run de consumer
```

## Detalles importantes

- El evento lo crea el **scheduler** cuando la tarea productora acaba en success. Con
  `airflow dags test` no se disparan los consumidores: para verlo, ejecuta el productor de
  verdad (UI o `airflow dags trigger`).
- El consumidor tiene que estar **activo** (unpaused).
- Con un solo asset o con `schedule=(a | b)`, cada evento crea **un run**. Es así desde
  Airflow 3.4: antes, varios eventos pendientes se juntaban en uno. Para volver a juntarlos,
  `AssetTriggeredTimetable(..., batch_asset_events=True)`.
- `schedule=[a, b]` espera a que se actualicen los dos y consume juntos sus eventos.
- Dentro del consumidor, `triggering_asset_events` dice qué eventos lo dispararon.
- Airflow no mira el fichero: confía en la tarea. Escribe de forma atómica (temporal y
  `os.replace`) para que nadie lea uno a medias.
