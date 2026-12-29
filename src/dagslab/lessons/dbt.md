# dbt: transformaciones SQL como código

## La idea

dbt ejecuta la **T** de ELT. Los datos ya están en el warehouse, y tú escribes `select`.
dbt se encarga del resto: crear tablas y vistas, el orden, los tests y la documentación.
No mueve datos de un sistema a otro ni programa ejecuciones. Eso es cosa de Airflow.

```
raw (cargado por Airflow) ──source()──▶ staging ──ref()──▶ marts
                                          │                  │
                                        tests              tests
```

## Las piezas

- **Modelo:** un fichero `.sql` con un `select`. Su nombre es el de la tabla o vista.
- **`source()`:** una tabla que dbt no crea. Se declara en YAML.
- **`ref()`:** otro modelo. dbt saca de los `ref` el orden de ejecución, así que nunca escribas
  el nombre de una tabla a mano.
- **`profiles.yml`:** a qué base se conecta. Las contraseñas, con `env_var()`.
- **Materialización:** `view` (nada guardado), `table` (se rehace entera), `incremental` (solo
  lo nuevo) o `ephemeral` (se incrusta como una CTE).

```sql
-- models/marts/store_visits.sql
{{ config(materialized='table') }}
select store_id, count(*) as visits
from {{ ref('stg_visits') }}
group by store_id
```

## Comandos

| Comando | Qué hace |
|---|---|
| `dbt build` | modelos, snapshots y tests, en orden. Si un test falla, no sigue por esa rama |
| `dbt run` / `dbt test` | solo modelos / solo tests |
| `dbt build --select +store_visits` | ese modelo y todo lo que necesita |
| `dbt build --full-refresh` | rehace los incrementales desde cero |
| `dbt show --select store_visits` | enseña unas filas |

Si algo falla, mira `target/compiled` (tu SQL ya resuelto) y `target/run` (lo que se ejecutó).

## Tests

```yaml
models:
  - name: stg_visits
    columns:
      - name: visit_id
        data_tests: [unique, not_null]
      - name: store_id
        data_tests:
          - relationships:
              arguments: {to: ref('stg_stores'), field: store_id}
```

- **Genéricos:** `unique`, `not_null`, `accepted_values` y `relationships`.
- **Singulares:** un `.sql` en `tests/` que devuelve las filas malas. Si hay alguna, falla.
- **Unitarios:** filas inventadas de entrada y el resultado esperado. Prueban tu lógica, no los
  datos de hoy.

Un test de datos corre **después** de construir el modelo. Cuando falla, la tabla mala ya
existe. Lo que evita es que se construya lo que viene detrás.

## Incrementales

```sql
{{ config(materialized='incremental', unique_key='visit_id') }}
select * from {{ ref('stg_visits') }}
{% if is_incremental() %}
where visited_on >= (select max(visited_on) from {{ this }}) - interval '1 day'
{% endif %}
```

La primera vez se crea entera. Después, solo se procesan las filas del `where` y `unique_key`
decide cuáles se sustituyen. El margen hacia atrás (*lookback*) recoge lo que llega tarde: tan
largo como el retraso que admites. Si agregas, recalcula **grupos enteros**, no solo las filas
nuevas, o sustituirás un total por un trozo.

La prueba de que está bien: `--full-refresh` da lo mismo.

## Snapshots

Un snapshot guarda la historia de una tabla que se sobrescribe (SCD tipo 2). dbt añade
`dbt_valid_from` y `dbt_valid_to`.

- `strategy: timestamp`: hay versión nueva si cambia `updated_at`, y esa es la fecha que se guarda.
- `strategy: check`: compara columnas. Úsala si no hay fecha fiable. Guarda la hora del run.

Un snapshot solo ve lo que hay cuando se ejecuta. Lo que cambió entre dos runs se pierde, y
`--full-refresh` no lo recupera.

## dbt desde Airflow

Hay dos formas normales:

| | Un BashOperator con `dbt build` | Cosmos |
|---|---|---|
| En la UI | una tarea | una tarea por modelo y sus tests |
| Repetir | todo el proyecto (o `dbt retry`) | solo el modelo que falló |
| Coste | un arranque de dbt | un arranque de dbt por tarea |
| Paralelismo | los `threads` de dbt | las tareas de Airflow |

**`dbt build` en Bash es suficiente** si el proyecto es pequeño o rápido, si lo lleva una sola
persona y si repetirlo entero no molesta. Cosmos compensa cuando hay muchos modelos, cuando
quieres ver y repetir uno suelto, o cuando otras tareas dependen de un modelo concreto.

```python
from cosmos import DbtTaskGroup, ExecutionConfig, ProfileConfig, ProjectConfig, RenderConfig
from cosmos.constants import InvocationMode

DBT = "/opt/venvs/dbt/bin/dbt"
models = DbtTaskGroup(
    group_id="shop",
    project_config=ProjectConfig("/opt/airflow/shop"),
    profile_config=ProfileConfig(profile_name="shop", target_name="dev",
                                 profiles_yml_filepath="/opt/airflow/shop/profiles.yml"),
    execution_config=ExecutionConfig(dbt_executable_path=DBT,
                                     invocation_mode=InvocationMode.SUBPROCESS),
    render_config=RenderConfig(dbt_executable_path=DBT,
                               invocation_mode=InvocationMode.SUBPROCESS),
)
```

- **dbt en su propio venv.** dbt y Airflow piden versiones distintas de las mismas librerías.
- **Postgres y no DuckDB.** Las tareas corren en paralelo, cada una en su proceso, y un fichero
  DuckDB solo admite uno escribiendo.
- **Tests con dos padres.** Un `relationships` necesita sus dos modelos construidos.
  `should_detach_multiple_parents_tests=True` lo saca a una tarea que espera a ambos.
- Si un modelo necesita la fecha del run, pásala como variable:
  `operator_args={"vars": {"day": "{{ data_interval_start.strftime('%Y-%m-%d') }}"}}`.

## Errores típicos

- Un incremental con `where fecha > max(fecha)`: pierde todo lo que llega tarde.
- Usar `current_date` en un modelo: repetir un día pasado da otro resultado.
- Tests con los cinco minutos de `retry_delay` por defecto. Un test que falla volverá a fallar.

## Documentación

- https://docs.getdbt.com/docs/build/models
- https://docs.getdbt.com/docs/build/incremental-models
- https://docs.getdbt.com/docs/build/snapshots
- https://astronomer.github.io/astronomer-cosmos/
