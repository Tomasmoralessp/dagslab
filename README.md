<p align="center"><img src="docs/images/banner.png" alt="dagslab: DAG orchestration lab" width="640"></p>

<p align="center">
  Learn Apache Airflow 3.4 by building complete pipelines, checked in <b>your own</b> Docker stack.
</p>

You write everything a real Airflow project needs:

- the `docker-compose.yaml`, the `Dockerfile` and its pinned dependencies;
- the DAGs, in TaskFlow;
- your own hooks, operators, sensors and triggers;
- the tests.

dagslab doesn't hand you a sandbox. It checks what you built: the compose file, the image,
the running services, the shape of each DAG, its outputs, idempotency, backfills, and
hidden variants of the input data.

Targets **Airflow 3.4.1** (`apache/airflow:3.4.1`). Mission texts and lessons are in
Spanish.

![dagslab home](docs/images/cli-home.svg)

## Install

```bash
git clone https://github.com/Tomasmoralessp/dagslab.git && cd dagslab
pipx install .            # or, to hack on it: uv venv && uv pip install -e '.[dev]'
dagslab doctor
```

Requirements:

- Docker with Compose v2 (Docker Desktop or OrbStack), with at least 8 GB of memory;
- Python 3.11+.

`doctor` checks them, along with port 8080 and the tools later tracks need (kind, helm,
terraform, aws).

![dagslab doctor](docs/images/cli-doctor.svg)

## How it works

```bash
dagslab start stack-from-scratch   # prepares ~/dagslab-work/lab and shows the mission
# ... write your files, `docker compose up -d --build` ...
dagslab check                      # checks your work, step by step
dagslab hint                       # stuck? nudge -> tools -> skeleton (never the answer)
dagslab learn airflow-stack        # short lesson: mental model, example, common mistakes
```

A mission shows its goal, its rules and, when guided, numbered steps:

![a guided mission](docs/images/cli-show.svg)

`dagslab check` stops at the first failing check and tells you what to fix:

![a failing check](docs/images/cli-check.svg)

It never starts or stops your stack, because bringing it up is part of the practice. It
reads the resolved compose config and container health, inspects your DAGs inside your own
image (`DagBag`), and runs them with `airflow dags test` or through the scheduler. Outputs
are compared with expected results, then again with hidden input data. Runs are repeated to
prove idempotency.

### Commands

| Command                            | What it does                                                                           |
| ---------------------------------- | -------------------------------------------------------------------------------------- |
| `dagslab`                          | where you are and what comes next                                                      |
| `dagslab list`                     | the curriculum with your progress (`--pack <name>` for one pack, `--all` to unfold it) |
| `dagslab start <id>`               | prepare the mission's folder and data, and make it current                             |
| `dagslab show [id]`                | goal, rules, steps or acceptance criteria, expected result and reading                 |
| `dagslab check [id]`               | run the checks against your folder and your running stack                              |
| `dagslab hint [id]`                | reveal the next of three hints                                                         |
| `dagslab learn [topic]`            | the lessons, grouped by pack and track (`--pager` to page through a long one)          |
| `dagslab solution [id]`            | the reference solution (asks first, marks the mission assisted)                        |
| `dagslab doctor`                   | environment check                                                                      |
| `dagslab pack init/install/remove` | create a pack, install one from a folder or a git URL (private repos work), remove it  |
| `dagslab validate`                 | for authors: run every reference solution through its checks                           |

Your work lives in `~/dagslab-work/`:

- `lab/` is the stack you write in the first mission, reused by the ramp;
- `projects/<id>/` holds full projects, each with its own stack.

Progress is kept in `~/.local/share/dagslab/progress.json`.

## Curriculum

Missions come in four kinds:

- **guided**: numbered steps, each checked;
- **semi-guided**: goal + acceptance criteria;
- **free**: a brief and an output contract;
- **incident**: fix a broken pipeline.

Each new tool is introduced with a lesson, then a small kata, then a project.

Available now, 9 `core` missions, each validated with its reference solution against a real
Airflow 3.4.1 stack:

| Mission              | You practise                                                                                                                                                  |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `stack-from-scratch` | a LocalExecutor stack written by hand: services, YAML anchors, healthchecks, startup order, secrets in `.env`, an image built with the 3.4.1 constraints file |
| `first-taskflow`     | a 3-task TaskFlow ETL, data passed through XCom, checked against hidden data                                                                                  |
| `daily-partitions`   | data intervals (`CronDataIntervalTimetable`), idempotent partitioned writes, a backfill                                                                       |
| `taskflow-patterns`  | dynamic task mapping, `multiple_outputs`, `@task.branch`, `@task.short_circuit`, trigger rules                                                                |
| `postgres-warehouse` | a Postgres warehouse service, a connection from `.env`, `SQLExecuteQueryOperator` with `.sql` files, `PostgresHook`, atomic and idempotent loads              |
| `assets-pipeline`    | producer and consumer DAGs linked by an `Asset`, DuckDB and Parquet                                                                                           |
| `shop-api`           | your own hook and operator against a mock API with auth, pagination and random 503s                                                                           |
| `deferrable-sensor`  | your own trigger and deferrable sensor, checked to really defer                                                                                               |
| `dag-testing`        | a pytest suite for DAGs and components; dagslab breaks your code and your tests must notice                                                                   |

Planned (see [docs/DESIGN.md](docs/DESIGN.md)):

- **`core`** (rest): more connectors, timetables, listeners, clean DAGs, incidents, the
  closing capstones.
- **`data-transform`**: DuckDB, dbt, data quality.
- **`data-lake`**: dlt, Iceberg, Spark.
- **`data-products`**: ML, catalog, BI.
- **`platform`**: production, observability with Prometheus and Grafana, security, AWS
  (emulated), Kubernetes.
- **`streaming`**: Kafka and ClickHouse.
- **`open-apis`**: complete DAGs against public APIs.
- **`personal`**: your own projects, by milestones, in a pack of your own (it can live in
  a private repo: `dagslab pack install <git url>`). Free missions there are checked by
  contract: SQL assertions on Postgres, ClickHouse or DuckDB, your own tests,
  `dbt build`, recent successful runs.

## Develop

```bash
uv venv && uv pip install -e '.[dev]'
pytest                              # fast, no Docker
ruff check && mypy
dagslab validate                    # every reference solution through its checks, in throwaway stacks
dagslab validate --pack core        # one pack, or one mission with -m <id>
```

`validate` needs Docker and the ports of the stacks it starts (8080 for Airflow). It uses its own
Compose project names, so it never touches your `lab` stack. Two validations at once wait for
each other only if they share a port. Incident missions run twice: first the broken project,
which must fail, and then the solution.

A mission is one YAML file, plus:

- `packs/<pack>/missions/<n>-<track>/<id>.yaml`: the mission;
- `packs/<pack>/solutions/<id>/`: its reference solution;
- `packs/<pack>/fixtures/<id>/`: starting files, hidden variants and expected outputs.

The check catalogue is in `src/dagslab/checks/library.py`. The code run inside your
container is `src/dagslab/checks/inspector.py`. The newer missions share a synthetic restaurant
billing dataset, generated from a seed:

```bash
python -m dagslab.datasets.billing /tmp/billing --seed 7 --variant duplicates
```

On GitHub, `CI` runs lint, types, tests and the wheel on every push. `validate.yml` runs the missions
against real stacks on arm64, by hand, every night and on pull requests that touch them.

## License

MIT
