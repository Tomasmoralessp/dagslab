# Airflow 3.4 por dentro: los servicios y cómo se montan en Docker

## Qué es cada pieza

```
                ┌──────────────┐  parsea dags/ y guarda los DAGs serializados
                │ dag-processor│──────────────┐
                └──────────────┘              ▼
┌──────────┐    ┌──────────────┐        ┌──────────┐
│ triggerer│◀──▶│  scheduler   │◀──────▶│ postgres │  metadata: DAGs, runs, estados
└──────────┘    │ + executor   │        └──────────┘
  espera de     └──────┬───────┘              ▲
  tareas               │ lanza tareas         │
  deferred             ▼                      │
                ┌──────────────┐  execution   │
                │ tus tareas   │──── API ────▶│ api-server (UI + REST + execution API)
                └──────────────┘
```

- **postgres**: la base de datos de metadatos. Si se pierde, Airflow no recuerda nada.
- **airflow-init**: un contenedor de un solo uso que ejecuta `airflow db migrate` y
  termina. Los demás esperan a que acabe bien.
- **api-server**: la UI, la API REST (`/api/v2/...`) y la *execution API*, por la que
  las tareas informan de su estado y leen y escriben XComs. Por eso cada servicio necesita
  `AIRFLOW__CORE__EXECUTION_API_SERVER_URL` y el mismo `AIRFLOW__API_AUTH__JWT_SECRET`.
- **scheduler**: decide qué run toca y qué tarea está lista. Con **LocalExecutor** ejecuta
  las tareas como subprocesos en su propio contenedor (no hacen falta workers).
- **dag-processor**: lee tus ficheros de `dags/`, los importa y guarda el resultado en la
  base de datos. Busca ficheros nuevos cada `refresh_interval` (300 s por defecto).
- **triggerer**: ejecuta los *triggers* asíncronos de las tareas en estado `deferred`
  (sensores deferrable). Lo usarás a fondo en el track de componentes.

## La imagen: Dockerfile + constraints

Airflow tiene cientos de dependencias. El **constraints file** fija una versión
compatible de cada una para una versión concreta de Airflow y de Python. Instala siempre
con él:

```dockerfile
FROM apache/airflow:3.4.1
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.13.txt"
```

La imagen 3.4.1 trae Python 3.13, de ahí el `constraints-3.13.txt`. Si fijas en
requirements.txt una versión distinta de la del constraints, pip falla: es lo correcto,
porque te avisa del conflicto antes de producción.

## Compose: no repetirse

Los cinco servicios de Airflow comparten imagen, entorno, volúmenes y usuario. En YAML se
comparten con un **ancla** y un **merge**:

```yaml
x-airflow-common: &airflow-common
  build: .
  env_file: .env
  environment:
    AIRFLOW__CORE__EXECUTOR: LocalExecutor
    ...
services:
  airflow-scheduler:
    <<: *airflow-common
    command: scheduler
```

`docker compose config` te enseña el resultado ya resuelto. Úsalo cuando dudes.

## Arranque ordenado

`depends_on` con condiciones:
- `service_healthy` (espera al healthcheck);
- `service_completed_successfully` (espera a que un contenedor de un solo uso acabe con
  exit 0).

Sin healthchecks, "arrancado" solo significa "el proceso existe", no "funciona".

## Errores típicos

- Escribir contraseñas en el compose. Van en `.env` con `${VAR}`, y `.env` en `.gitignore`.
- Olvidar el JWT secret compartido: las tareas fallan al hablar con la execution API.
- Montar `dags/` solo en algunos servicios. Todos los de Airflow necesitan los mismos
  volúmenes.
- Pensar que un DAG nuevo aparece al instante: espera al `refresh_interval` o ejecuta
  `airflow dags reserialize`.

## Comandos que vas a usar mucho

```bash
docker compose up -d --build        # construir y arrancar
docker compose ps                   # estado y health
docker compose logs -f airflow-scheduler
docker compose exec airflow-scheduler airflow dags list
docker compose down                 # parar (añade -v para borrar la base de datos)
```
