# Conexiones, hooks y SQL

## La idea

Una **conexión** es dónde y con qué credenciales se habla con un sistema externo. Un
**hook** es el código que usa esa conexión. El DAG solo conoce el `conn_id`:

```
DAG ──conn_id="warehouse"──▶ PostgresHook ──▶ Postgres
                 ▲
     AIRFLOW_CONN_WAREHOUSE (.env)
```

## Definir conexiones sin tocar la base de datos

Airflow lee cualquier variable de entorno `AIRFLOW_CONN_<ID>`. Puede ser una URI o un JSON:

```bash
AIRFLOW_CONN_WAREHOUSE=postgresql://warehouse:secreto@warehouse:5432/warehouse
AIRFLOW_CONN_SHOP_API='{"conn_type": "http", "host": "shop-api", "port": 8000, "password": "token"}'
```

Van en `.env` (fuera de git) y llegan a los contenedores por `env_file`. Dentro de la red de
compose, el host es el **nombre del servicio** y el puerto es el **interno**.

## Dos formas de ejecutar SQL

```python
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator

create = SQLExecuteQueryOperator(task_id="create", conn_id="warehouse", sql="schema.sql")
```

- `sql` puede ser una cadena o un fichero `.sql` (se busca en `template_searchpath`) y se
  renderiza con Jinja: `{{ ds }}` funciona dentro del SQL.
- Para lógica en Python, el hook: `PostgresHook(postgres_conn_id="warehouse")` con
  `get_records`, `get_first`, `insert_rows` o `get_conn()`. En Airflow 3.4 esa
  conexión es de **psycopg 3**: `with hook.get_conn() as conn:` hace commit al salir (o
  rollback si algo falla) y además la cierra. En psycopg2, que verás en código antiguo, no
  la cerraba.

## Cargas idempotentes

Repetir un run no debe duplicar datos. Tres patrones:

- **Foto completa:** `delete` + `insert` en una transacción.
- **Por partición:** `delete where day = '{{ ds }}'` + `insert` del día.
- **Upsert:** `insert ... on conflict (pk) do update`.

## Errores típicos

- Poner `localhost` en la conexión: dentro del contenedor, localhost es el propio contenedor.
- Contraseñas en el DAG o en el compose. Van en `.env` y en la conexión.
- Hacer commit fila a fila: lento y deja cargas a medias si algo falla.
