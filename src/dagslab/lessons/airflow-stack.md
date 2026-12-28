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

## El `.env` y AIRFLOW_UID

`.env` guarda lo que cambia de una máquina a otra y lo que es secreto. Son valores ya
escritos, no comandos:

```bash
AIRFLOW_UID=501                  # lo que imprime `id -u` en tu máquina
POSTGRES_PASSWORD=una-contraseña
AIRFLOW_JWT_SECRET=...           # openssl rand -hex 32
```

La imagen trae un usuario `airflow` con UID 50000, pero `dags/`, `logs/` y `data/` son
carpetas de tu máquina montadas dentro del contenedor (*bind mounts*). Con
`user: "${AIRFLOW_UID}:0"` los contenedores corren con tu UID. El grupo tiene que ser 0,
porque la imagen da permisos a ese grupo.

| | Linux | macOS (Docker Desktop) |
|---|---|---|
| Permisos del bind mount | los reales: manda el UID | los traduce la máquina virtual |
| `id -u` suele dar | 1000 | 501 |
| Con `AIRFLOW_UID=50000` | `Permission denied` en `logs/` y `data/` | suele funcionar |
| Si la carpeta no existe | Docker la crea como root | se crea con tu usuario |

Pon siempre el resultado de `id -u` y el mismo compose sirve en los dos. Si en Linux ya
tienes carpetas de otro usuario, arréglalas con
`sudo chown -R "$(id -u)" dags logs plugins data`.

## La conexión a la base de datos

`AIRFLOW__DATABASE__SQL_ALCHEMY_CONN` empieza por `postgresql+psycopg://`. Desde Airflow
3.4 el driver por defecto es psycopg 3. En stacks antiguos verás `postgresql+psycopg2://`.

## Arranque ordenado

`depends_on` con condiciones:
- `service_healthy` (espera al healthcheck);
- `service_completed_successfully` (espera a que un contenedor de un solo uso acabe con
  exit 0).

Sin healthchecks, "arrancado" solo significa "el proceso existe", no "funciona".

## Errores típicos

- Escribir contraseñas en el compose. Van en `.env` con `${VAR}`, y `.env` en `.gitignore`.
- Copiar el `.env` de otra máquina con un `AIRFLOW_UID` que no es el tuyo. En Linux, las
  tareas y el scheduler no podrán escribir sus logs.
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
