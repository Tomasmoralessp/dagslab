# dagslab: diseño (v3)

Practicar Airflow 3.4 como se usa de verdad: proyectos completos desde una carpeta vacía,
con tu propio stack en Docker (y luego en Kubernetes), tus DAGs en TaskFlow, tus propios
componentes y tus tests.

Versión: **Airflow 3.4.1**, imagen `apache/airflow:3.4.1`, dependencias con el constraints
file de esa versión. Todo el contenido usa solo la API de Airflow 3.4: nada de comparar con
versiones anteriores.

**Objetivo de 2027:** la certificación Databricks Data Engineer Associate y, después, la AWS Data
Engineer Associate, mientras el trabajo migra de Fabric a Spark, dbt y Airflow. El orden de los
packs sale de ahí.

## 1. Principios

1. **Rampa corta, luego solo proyectos.** Tres misiones de arranque (una sesión) y a partir
   de ahí todo son proyectos completos. Cada proyecto introduce 1-2 ideas nuevas sobre lo
   que ya sabes.
2. **Ficheros completos.** Nunca rellenas huecos: escribes el compose, el Dockerfile, los
   requirements, los DAGs, los plugins y los tests.
3. **Docker primero, Kubernetes después.** Tu stack lo escribes tú y va creciendo:
   Postgres de datos, MinIO, Celery, Prometheus, Grafana, y al final un clúster kind con el
   Helm chart oficial.
4. **TaskFlow por defecto.** `@dag`, `@task` y sus variantes son el estilo normal en todos
   los proyectos, y hay un bloque entero para dominarlo.
5. **Se comprueba el comportamiento.** Da igual cómo lo escribas si el DAG tiene la forma
   correcta, hace lo que debe y aguanta las variantes ocultas.
6. **Extensible.** Packs como en scriptlab y proyectos personales con tus propios datos.

## 1b. Cómo se aprende: de guiado a libre

**Tres grados de guía**, y la misión dice cuál tiene:

| Grado | Dónde | Qué te da dagslab | Qué decides tú |
|---|---|---|---|
| **guiado** | rampa y primer proyecto de cada bloque | objetivo + pasos numerados, cada paso con su propio check (`✓ 3/6 pasos`), pistas detalladas, resultado esperado visible | cómo escribir cada fichero |
| **semi-guiado** | el resto del currículo oficial y `open-apis` | objetivo + criterios de aceptación + conceptos que vas a necesitar; sin pasos | el orden, la estructura de ficheros y de tareas |
| **libre** | el proyecto final de cada bloque, el capstone y el pack `personal` | un *brief* como un ticket real ("marketing quiere X cada día a las 7, los datos vienen de Y") + un contrato de salida; nada más | todo: arquitectura, servicios, nombres, tests. Escribes además un `DESIGN.md` corto con tus decisiones |

El currículo oficial (guiado y semi-guiado) existe para darte las piezas. Los proyectos
personales son el destino y van en modo libre. Para que el salto no sea brusco, **cada
bloque termina con un proyecto libre pequeño**, así practicas lo libre desde el principio
con cosas acotadas.

**Cada tecnología nueva entra en tres tiempos:**

1. **Lección** (`dagslab learn <tema>`): qué es y para qué, el modelo mental en un
   diagrama, un ejemplo mínimo comentado, errores típicos y enlaces a la documentación
   oficial. Se lee en 5-10 minutos.
2. **Kata:** un ejercicio pequeño con la herramienta sola, sin Airflow, que tecleas tú y
   dagslab comprueba. Por ejemplo:
   - dbt: un modelo, un test y una fuente sobre DuckDB;
   - Grafana: un panel provisionado por fichero;
   - Kafka: un productor y un consumidor.

   Una kata es una misión guiada corta, con el sufijo `-kata`, así que `dagslab check` la
   comprueba igual que las demás.
3. **Proyecto:** la herramienta ya forma parte de un pipeline completo, con el grado de
   guía que toque. En el siguiente proyecto que la use ya no hay lección.

Así cada herramienta se ve primero aislada y luego integrada, y hacia el final del curso
los proyectos son tickets abiertos.

## 1c. Stack que se practica

Elegido como el stack habitual de un data engineer. Cada herramienta entra con su lección
y su kata la primera vez que aparece.

| Área | Herramientas |
|---|---|
| Orquestación | Airflow 3.4 (TaskFlow, componentes propios, deferrables, assets) |
| Lenguajes y procesamiento | Python, SQL, pandas, polars, DuckDB, PySpark (Spark desde Airflow) |
| Almacenamiento | Postgres, Parquet, Delta Lake, MinIO (S3), ClickHouse (Iceberg, en el pack personal) |
| Conectores | conexiones de Airflow, providers postgres, common.sql, http, sftp, amazon; hooks propios |
| Modelado | SQL analítico, modelado dimensional (hechos y dimensiones), SCD tipo 2 con dbt snapshots |
| Ingesta | dlt, conectores propios (hooks), Kafka |
| Transformación | dbt (modelos, tests, snapshots, incrementales, docs) |
| Calidad | dbt tests, contratos de datos, cuarentena (Great Expectations, más adelante) |
| ML | scikit-learn, ML de series temporales, tareas aisladas con su propia imagen |
| Contenedores e infra | Docker, Compose, Kubernetes (kind, Helm, k3s), Terraform |
| Nube | AWS emulado: S3, Glue, Athena, SQS, SNS, Lambda, Secrets Manager |
| Observabilidad | logs, statsd, Prometheus, Grafana, alertas |
| Catálogo y BI | OpenMetadata (linaje), Metabase |
| Ingeniería | Git, pytest, pre-commit, ruff, GitHub Actions (CI/CD) |

**Orden en que aparecen** (aproximado):

| Bloque | Lo que se estrena |
|---|---|
| rampa | Docker, Compose, Airflow, TaskFlow, Postgres |
| TaskFlow | pandas, DuckDB, Parquet, pytest |
| orquestación | MinIO, assets |
| componentes propios | empaquetado Python, async, scikit-learn |
| `data-transform` | SQL analítico con DuckDB, dbt, Cosmos, contratos de datos |
| `data-lake` | Spark, Delta Lake, Structured Streaming, Spark Connect |
| `open-apis` | dlt, Great Expectations, GitHub Actions, pre-commit |
| producción | Prometheus, Grafana, Celery, polars |
| AWS | Terraform, servicios AWS emulados |
| Kubernetes | kind, Helm |
| personal | Iceberg, ClickHouse, Kafka, OpenMetadata, Metabase |

**AWS emulado**, sin gastar dinero. El emulador (moto en modo servidor o LocalStack) se
elige al implementar ese bloque, según la licencia y los servicios que emule de verdad.
Athena y Glue son los más difíciles de emular.

## 2. Tipos de misión

| Tipo | Qué entregas | Dónde vive |
|---|---|---|
| **ramp** | ficheros sueltos sobre tu stack base | `~/dagslab-work/lab/` |
| **project** | un repo entero: stack + DAGs + plugins + tests | `~/dagslab-work/projects/<id>/` |
| **personal** | tu propio proyecto, con checks que defines tú | `~/dagslab-work/personal/<id>/` |

## 3. Estructura: packs y tracks

El libro "Data Pipelines with Apache Airflow" se usa como guía de temas y dificultad, no
como guion.

Packs:
- currículo oficial: `core`, la familia `data-*` (`data-transform`, `data-lake`,
  `data-products`), `platform` y `streaming`;
- proyectos: `open-apis` y `personal`.
Cada pack se divide en **tracks**, y todos los tracks siguen el mismo patrón:

> lección + katas → 1 **guiado** → 2-4 **semi-guiados** → 1 **libre** (cierre del
> track) → 0-1 **incidente**

Leyenda: **G** guiado, **S** semi-guiado, **L** libre, **I** incidente (arreglar algo
roto).

Las tablas de `core`, `data-products`, `streaming` y `platform` son el **plan completo**. Lo que ya
existe es esto (30 misiones, todas validadas contra contenedores reales):

| Pack | Track | Misiones |
|---|---|---|
| `core` | `ramp` | `stack-from-scratch`, `first-taskflow`, `daily-partitions` |
| `core` | `taskflow` | `taskflow-patterns` |
| `core` | `connectors` | `postgres-warehouse` |
| `core` | `orchestration` | `assets-pipeline` |
| `core` | `components` | `shop-api`, `deferrable-sensor` |
| `core` | `testing` | `dag-testing` |
| `core` | `incidents` | `broken-connection`, `stuck-sensor`, `backfill-duplicates`, `upstream-schema-change` |
| `data-transform` | todos | ver abajo |
| `data-lake` | todos | ver abajo |

### Pack `core`: Airflow

| Track | Lecciones (katas) | G | S | L | I |
|---|---|---|---|---|---|
| `ramp` | Docker y Compose, Airflow por dentro, TaskFlow | `stack-from-scratch`, `first-taskflow`, `daily-partitions` | — | — | — |
| `taskflow` | `@task` y variantes, mapping | `api-to-postgres` | `report-branches`, `fan-out-files`, `grouped-pipeline`, `isolated-deps` | `taskflow-free` | `broken-mapping` |
| `connectors` | conexiones, SQL desde Airflow | `connections` | `postgres-load`, `sql-quality-gates`, `db-to-db`, `http-and-files` | `connectors-free` | `db-incident` |
| `orchestration` | sensores, assets, triggering | `file-drop` | `asset-chain`, `trigger-and-api`, `params-and-ui` | `orchestration-free` | `stuck-sensor` |
| `components` | anatomía de hook, operador, sensor, trigger y plugin | `ratings-hook` | ver abajo (8 proyectos) | `ratings-provider` | `broken-trigger` |
| `testing` | pytest con Airflow, CI | `dag-integrity` | `unit-components`, `dag-run-tests`, `ci-pipeline` | `testing-free` | `flaky-tests` |
| `clean-dags` | estilo, factories, configuración | `clean-refactor` | `dag-factory`, `config-central`, `containers-per-step` | `clean-free` | — |

**Track `components`** (hooks y todos los componentes):

| Misión | Grado | Qué escribes |
|---|---|---|
| `ratings-hook` | G | hook propio sobre `BaseHook`: leer la conexión, sesión HTTP, auth, paginación, reintentos |
| `ratings-operator` | S | operador sobre `BaseOperator` con `template_fields`, `execute` y valor de retorno a XCom |
| `custom-sensor` | S | sensor con `poke` y modo reschedule |
| `deferrable-sensor` | S | trigger propio async + sensor que difiere y se reanuda (`execute_complete`) |
| `task-decorator` | S | tu propio `@task.<algo>` |
| `notifier` | S | notifier para callbacks de fallo y éxito hacia un webhook |
| `timetable` | S | timetable propio (por ejemplo, días laborables con festivos de Canarias) registrado como plugin |
| `listener` | S | listener en un plugin que escribe una tabla de auditoría de cada tarea |
| `operator-tests` | S | tests de todos los componentes anteriores con mocks |
| `ratings-provider` | L | todo junto como paquete instalable tipo provider, con tests y CI, instalado en tu imagen |
| `broken-trigger` | I | un trigger que no despierta la tarea: encontrar por qué y arreglarlo |

Antes de escribir cada misión se comprueba la API exacta de 3.4 para cada componente
(notifiers, timetables, listeners, decoradores propios).

### Familia `data-*`: el stack de datos alrededor de Airflow

Son 3 packs pequeños en lugar de uno grande con sub-packs. La app mantiene solo tres
niveles (pack → track → misión), y cada pack se puede instalar, versionar y terminar por
separado. En la barra lateral, los packs que empiezan por `data-` se agrupan juntos.

**`data-transform`**: SQL, dbt y calidad (hecho)

| Track | Lección | Kata | Misiones |
|---|---|---|---|
| `duckdb-sql` | `duckdb` | `duckdb-kata` | `sql-window-dedup` (ventanas, CTEs, deduplicado), `sql-scd2` (historia de precios), `kimball-star` (hechos, dimensiones, huérfanos) |
| `dbt` | `dbt` | `dbt-kata` | `dbt-incremental-snapshots` (llegadas tarde, SCD2), `dbt-from-airflow` (Cosmos sobre Postgres) |
| `quality` | `data-quality` | — | `data-contracts` (escribir, auditar y luego publicar) |
| `closing` | — | — | `billing-warehouse` (libre) |

dbt va en un entorno virtual aparte dentro de la imagen, porque sus dependencias chocan con las de
Airflow. Cosmos lo lanza sobre Postgres: con un único fichero DuckDB, las tareas en paralelo se
bloquearían entre sí.

**`data-lake`**: Spark y Delta Lake, orientado al examen de Databricks (hecho)

| Track | Lección | Kata | Misiones |
|---|---|---|---|
| `spark` | `spark` | `spark-kata` | — |
| `delta` | `delta` | `delta-kata` | `delta-merge-time-travel`, `delta-schema-evolution`, `delta-optimize` (ficheros pequeños, clustering, skew) |
| `ingestion` | `databricks-map` | — | `incremental-ingest` (streaming con checkpoint) |
| `lakehouse` | `databricks-map` | — | `medallion`, `lakehouse-from-airflow` (libre) |

Spark es un servicio propio con Spark Connect, y Airflow habla con él con `pyspark-client`. Se usa
Delta y no Iceberg porque es lo que pregunta el examen. Iceberg se practica en el pack personal.

Peso de cada sección del examen (guía de agosto de 2026) y dónde se entrena:

| Sección | Peso | Dónde |
|---|---|---|
| Plataforma | 6 % | `databricks-map` y Databricks Free Edition |
| Ingesta y carga | 21 % | `incremental-ingest`, `delta-schema-evolution` |
| Transformación y modelado | 22 % | `spark-kata`, `delta-merge-time-travel`, `medallion`, `data-transform` |
| Lakeflow Jobs | 16 % | los conceptos, con Airflow. La interfaz, en Free Edition |
| CI/CD | 10 % | Free Edition (bundles, Git folders, CLI) |
| Diagnóstico y optimización | 10 % | `delta-optimize` y los incidentes. Las vistas de Lakeflow, en Free Edition |
| Gobierno y seguridad | 15 % | Free Edition (Unity Catalog) |

Auto Loader, COPY INTO, Lakeflow y Unity Catalog no existen fuera de Databricks. La lección
`databricks-map` explica a qué equivale cada cosa y qué hay que practicar allí.

**`data-products`**: ML, catálogo y BI

| Track | Lecciones (katas) | G | S | L | I |
|---|---|---|---|---|---|
| `ml` | scikit-learn en pipelines | `train-in-dag` | `ml-pipeline`, `batch-predictions` | `ml-free` | — |
| `catalog-bi` | OpenMetadata, Metabase | `metabase-first` | `openmetadata-lineage` | `catalog-free` | — |

### Pack `streaming`: Kafka y ClickHouse (se hace después de `platform`)

No va dentro de `data-*` porque es otro paradigma. Airflow procesa por lotes y en
streaming solo orquesta alrededor: el productor y el consumidor son servicios que corren
siempre, y Airflow compacta, carga, hace mantenimiento y reacciona a eventos. Es
importante saberlo como data engineer, pero tiene más sentido cuando ya dominas Docker,
observabilidad y operación.

| Track | Lecciones (katas) | G | S | L | I |
|---|---|---|---|---|---|
| `kafka` | Kafka: topics, productores, consumidores, grupos | `kafka-first` | `kafka-consumer-groups`, `airflow-around-kafka` | `kafka-free` | `lagging-consumer` |
| `clickhouse` | ClickHouse: motores de tabla, agregaciones | `clickhouse-first` | `kafka-to-clickhouse`, `realtime-dashboard` | `clickhouse-free` | — |

### Pack `platform`: correr Airflow en serio

| Track | Lecciones (katas) | G | S | L | I |
|---|---|---|---|---|---|
| `production` | executors, pools, logs remotos | `celery-stack` | `pools-and-queues`, `remote-logs`, `deadline-alerts` | `production-free` | `scheduler-down` |
| `observability` | métricas, Prometheus, Grafana | `observability` | `grafana-dashboards`, `alerting` | `observability-free` | `silent-failure` |
| `security` | auth, Fernet, secretos | `secure-stack` | `secrets-backend`, `https-proxy` | `security-free` | `leaked-secret` |
| `aws` | AWS CLI, IAM, Terraform (emulado) | `aws-setup` | `s3-lake`, `athena-glue`, `events-aws`, `secrets-manager` | `aws-free` | `iam-denied` |
| `kubernetes` | kubectl, Helm | `k8s-basics` | `pod-operator`, `airflow-on-k8s`, `k8s-observability` | `k8s-free` | `crashloop` |

### Cierre de cada pack: varios proyectos

Un solo capstone por pack se queda corto. Cada pack se cierra con un **bloque de cierre**
de 3 proyectos:

1. **Capstone semi-guiado:** junta todos los tracks del pack con un brief y criterios de
   aceptación.
2. **Capstone libre:** otro dominio, solo un brief y un contrato.
3. **Hito personal:** el siguiente hito de un proyecto de tu pack personal que use
   justo lo que acabas de aprender. Así tus proyectos avanzan a la vez que el currículo.

| Pack | Capstone semi-guiado | Capstone libre |
|---|---|---|
| `core` | `city-mobility`: dos fuentes, componentes propios, incremental e idempotente | `ratings-platform`: API de ratings, provider propio, tests y CI |
| `data-transform` | — | `billing-warehouse`: facturación de restauración, de la entrega al informe (hecho) |
| `data-lake` | `medallion`: bronze, silver y gold (hecho) | `lakehouse-from-airflow`: el lakehouse, cada día (hecho) |
| `data-products` | `churn-model`: entrenamiento, predicciones por lotes, Metabase, linaje | `recommender`: recomendador sencillo servido por lotes |
| `platform` | `prod-stack`: Celery, observabilidad, seguridad, en kind | `aws-pipeline`: el pipeline de un capstone anterior sobre AWS emulado con Terraform |
| `streaming` | `clicks-realtime`: Kafka a ClickHouse con dashboard en vivo | `sensors-live`: sensores IoT simulados con ventanas y alertas |

### Packs `open-apis` y `personal`

Descritos en la sección 5:
- `open-apis`: 5 proyectos semi-guiados con APIs públicas, más uno libre;
- `personal`: tus proyectos, en un pack privado, en modo libre y por hitos.

### Cantidades

| Pack | G | S | L | I | Estado |
|---|---|---|---|---|---|
| core | 3 de 9 | 6 de 25 | 0 de 6 + cierre | 4 | en curso |
| data-transform | 2 | 6 | 1 | — | hecho |
| data-lake | 2 | 5 | 1 | — | hecho |
| data-products | 2 | 3 | 2 + cierre | — | planificado |
| platform | 5 | 14 | 5 + cierre | 5 | planificado |
| streaming | 2 | 4 | 2 + cierre | 1 | planificado |
| open-apis | — | 5 | 1 | — | planificado |

**Orden recomendado:**
1. `core` hasta `postgres-warehouse`, y después el incidente `broken-connection`.
2. `data-transform` hasta `kimball-star`, y después el incidente `backfill-duplicates`.
3. El resto de `data-transform`, con `upstream-schema-change` justo antes de `data-contracts`.
4. `data-lake` entero, con Databricks Free Edition en paralelo para lo que no se puede hacer en local.
5. El resto de `core`: `assets-pipeline`, `shop-api`, `deferrable-sensor`, `stuck-sensor` y `dag-testing`.
6. El primer proyecto del pack personal. Después, el bloque AWS de `platform`, para la segunda certificación.

### Dataset común

Las misiones nuevas comparten una facturación de restauración inventada: locales, productos, turnos,
tickets, líneas y pagos (`src/dagslab/datasets/billing.py`). Con la misma semilla salen siempre los
mismos bytes. Tiene variantes con los problemas de siempre: duplicados, entregas tarde, cambios de
precio y cambios de esquema. Los resultados esperados se calculan aparte de la solución, para que
una solución incorrecta no se valide a sí misma.

## 4. Cómo prueba (capas de checks)

Todo corre dentro de **tu** imagen y **tu** compose o clúster. dagslab solo copia en el
contenedor un script de inspección y lanza comandos.

1. **Estático:**
   - los ficheros existen y el YAML es válido;
   - `docker compose config` pasa;
   - la imagen está fijada a 3.4.1 y las dependencias usan constraints;
   - no hay secretos en claro;
   - `ruff` pasa.
2. **Integridad:** sin import errors y sin cálculo, red ni base de datos al importar el
   DAG.
3. **Estructura:** el inspector carga el `DagBag` y vuelca JSON con:
   - tareas, aristas, clase de operador o decorador;
   - mapeos, task groups, trigger rules y pools;
   - schedule, catchup, tags y assets.

   dagslab lo compara con lo que pide la misión.
4. **Ejecución:**
   - se dispara el DAG por REST API en el stack levantado, o con `airflow dags test`;
   - se miran los estados de las tareas (`skipped` en ramas, `deferred` en sensores
     deferrable, número de instancias mapeadas) y las salidas (ficheros, filas en Postgres,
     objetos en MinIO).
5. **Propiedades:**
   - *idempotencia:* la misma fecha dos veces da el mismo resultado;
   - *backfill:* un rango de fechas, cada una con su partición;
   - *variantes ocultas:* otros datos; una API que falla N veces; un fichero que llega
     tarde.
6. **dbt, Spark y Delta:**
   - resultado del último `dbt build`, tests y contratos de cada modelo (`dbt_results`, `dbt_model`);
   - consultas de Spark SQL e historial de las tablas Delta (`spark_assert`, `delta_history`);
   - comandos sueltos en las katas, también dos veces y con otros datos (`command_output`).
7. **Tus tests:** se ejecutan con pytest y además contra versiones rotas de la solución
   (mutantes), para comprobar que detectan el fallo.
8. **Operación:**
   - servicios healthy y executor correcto;
   - logs en MinIO;
   - métricas en Prometheus (consulta PromQL) y dashboard provisionado en Grafana;
   - usuarios y roles;
   - en Kubernetes: pods, releases de Helm y logs de los pods de tareas.

Los sistemas externos los trae dagslab como contenedores: API de ratings, Postgres de
datos, MinIO, servidor de ficheros y webhook de alertas. Así se practica todo sin cuentas
en la nube.

### Checks según el grado de guía

| Grado | Qué conoce dagslab | Cómo comprueba |
|---|---|---|
| guiado | los ficheros, los nombres de tareas y tablas, cada paso | un check por paso, más todas las capas de arriba |
| semi-guiado | el resultado (DAG id, tablas o ficheros de salida, schedule) | las capas 1-6 sobre el resultado; la estructura interna solo se mira en lo que pide la misión |
| libre | solo el **contrato** del brief | ver abajo |

**Modo libre: se prueba el contrato, no la implementación.** El brief fija la interfaz con
el exterior y todo lo de dentro es tuyo. Por ejemplo:

> "Cada día a las 07:00, la tabla `marts.fuel_daily` (conexión `warehouse`) tiene una fila
> por gasolinera y día, con `station_id`, `day`, `price_min`."

dagslab comprueba lo que se pediría en un trabajo real:

1. **Contrato:**
   - el stack levanta y el DAG (o los DAGs) acaba en verde;
   - la salida existe con ese esquema y esos valores sobre los datos de prueba;
   - es idempotente y aguanta el backfill;
   - aguanta las variantes ocultas (la API falla, llegan datos tarde, cambia el esquema).
2. **Higiene genérica, sea cual sea tu diseño:**
   - sin import errors ni secretos;
   - el DAG no hace cálculo al importarse;
   - ruff y pre-commit pasan;
   - la CI de GitHub Actions es válida y pasa en local;
   - existe el `DESIGN.md`.
3. **Tus tests son obligatorios** y son parte de la nota:
   - pytest de tus componentes;
   - dbt tests y Great Expectations en los proyectos con datos.

   dagslab los ejecuta y les mete mutantes que conoce de forma genérica, por ejemplo:
   - quitar el deduplicado;
   - romper el filtro por fecha;
   - cambiar un tipo.

   Así comprueba que tus tests los detectan.
4. **Revisión opcional por Claude:** lee tu `DESIGN.md` y tu código y te da comentarios
   como en una code review (claridad, idempotencia, qué pasaría en producción). No bloquea
   el aprobado.

**Proyectos personales:** el contrato lo escribes tú al crear el proyecto
(`dagslab personal new`). Como los datos son reales y cambian, se comprueban propiedades
en lugar de valores exactos:
- frescura (hay datos de hoy);
- esquema;
- unicidad de la clave;
- rangos razonables;
- número de filas mayor que 0.

A eso se suman tus propios tests y la higiene genérica.

## 5. Extensible

Como scriptlab:

- `dagslab pack init` / `new-mission` / `validate` / `pack install <dir o git>`.
- Un pack puede traer:
  - misiones en YAML;
  - soluciones de referencia;
  - datos de ejemplo;
  - servicios externos como fragmentos de compose.
- `pack install` enseña antes todo lo que se va a ejecutar.
- **Proyectos personales:** `dagslab personal new <id>` crea un proyecto con un
  `mission.yaml` donde describes tu objetivo y eliges checks del catálogo (estructura,
  run, sql, s3_object, idempotent, pytest...). Sirve para practicar con tus propios datos y
  casos de trabajo, con las mismas comprobaciones que las misiones oficiales.

### Pack `open-apis`: DAGs completos contra APIs públicas documentadas

Proyectos completos (stack + DAGs + tests) contra APIs reales con documentación pública,
para practicar leer docs, paginar, gestionar API keys, límites de peticiones y errores.

| Proyecto | API | Qué practicas |
|---|---|---|
| `space-daily` | NASA APOD, NeoWs, Launch Library 2, NOAA SWPC | varias APIs en paralelo, API key en secretos, una tabla de eventos común, aviso solo si hay algo gordo |
| `fuel-prices` | API pública de precios de carburantes (Ministerio) | ETL diario, histórico idempotente, alerta de bajada de precio cerca de una ubicación |
| `quakes` | USGS (y IGN) | carga incremental por ventana de tiempo, deduplicado, alertas por magnitud y zona |
| `oss-radar` | GitHub REST API | paginación, rate limit con reintentos y espera, tendencias semanales | `core` (por lotes); `streaming` (en vivo) |
| `birds` | eBird / GBIF | API key, datos geoespaciales, avisos de especies raras |

**Cómo se prueba sin depender de la red:**
- Desarrollas contra la API real.
- Para los checks, dagslab sirve respuestas grabadas con la misma forma que la API, desde
  un servidor falso que también sabe fallar, paginar y limitar peticiones.
- Tu DAG apunta a la URL base que le diga la conexión, así que solo cambia la conexión.
- `dagslab check --live` lo prueba además contra la API real.

Las API keys y los términos de uso de cada API se comprueban al escribir cada misión.

### Pack `personal`: tus proyectos (privado)

Tus proyectos van en un pack aparte, en un repositorio privado, y se instalan con
`dagslab pack install <url>`. Cada proyecto se divide en **hitos**; cada hito es un
proyecto completo en modo libre, con un brief y un contrato de salida. Como los datos son
reales y cambian, el contrato se comprueba con propiedades (frescura, esquema, unicidad,
rangos) además de con tus propios tests.

## 6. App

- **Primero la CLI.** `dagslab list`, `show`, `check`, `hint`, `up` y `down` (levantar y
  parar el stack de la misión), `doctor` (Docker, RAM, kind, kubectl, helm).
- **Después, quizá, una TUI** con el diseño de scriptlab. Está propuesta, sin decidir.
- Cada misión tiene: objetivo, reglas, tres niveles de pistas, lecturas (docs oficiales de
  3.4 y la sección del libro como guía), resultado esperado, último run (estados de tareas
  y logs) y solución de referencia.
- `dagslab validate` pasa todas las soluciones de referencia por sus checks, en stacks temporales con
  nombre propio. Los incidentes se prueban dos veces: el proyecto roto tiene que fallar y la solución
  tiene que pasar.

## 7. Preguntas abiertas

Decidido el 2026-12-21:
- stack de data engineer completo (sección 1c);
- AWS emulado;
- se empieza por la rampa, guiada, y luego cada vez más libre (sección 1b).

Decidido el 2026-12-28:
- `data-lake` usa Delta Lake, por el examen de Databricks. Unity Catalog open source queda fuera;
- dbt se orquesta con Cosmos, y Spark con Spark Connect;
- los incidentes forman su propio track en `core`.

Pendiente:
- Great Expectations y dlt: ningún pack los enseña todavía, y varios proyectos personales los usan;
- hacer o no la TUI.
