# TaskFlow: DAGs como funciones de Python

## La idea

Con TaskFlow, un DAG es una función decorada con `@dag` y cada tarea es una función
decorada con `@task`. Al llamar a una tarea dentro del DAG **no se ejecuta**: se crea un
nodo del grafo. Lo que devuelve es una referencia (`XComArg`) al resultado futuro.

```python
from datetime import datetime
from airflow.sdk import dag, task

@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["demo"])
def demo():
    @task
    def numbers() -> list[int]:
        return [1, 2, 3]

    @task
    def total(xs: list[int]) -> int:
        return sum(xs)

    total(numbers())   # numbers >> total, y el resultado viaja por XCom

demo()                 # sin esta llamada no hay DAG
```

## Modelo mental

```
numbers() ──XCom──▶ total(xs)
```

- Pasar el resultado de una tarea como argumento a otra **crea la dependencia** y **mueve
  el dato** por XCom. No hace falta `>>`.
- XCom guarda valores pequeños y serializables (dicts, listas, strings, números) en la
  base de datos. Para datos grandes se pasa una **ruta** o una **clave** (un fichero en
  data/, un objeto en S3), no los datos.
- El contexto del run (`data_interval_start`, `logical_date`, `ds`, `params`...) se pide
  **por nombre** como argumento de la tarea: `def t(ds=None): ...`.

## Dónde va el código

- **Dentro de las tareas:** todo lo que lee datos, llama APIs o hace cálculos.
- **Fuera (al importar el fichero):** solo la definición del DAG. El dag-processor vuelve a
  importar tus ficheros cada 30 s por defecto, y si al importar haces trabajo de verdad, lo
  repites miles de veces al día.

## Errores típicos

- Olvidar llamar a la función del DAG al final (`demo()`).
- Devolver objetos no serializables (un DataFrame, un cursor, una conexión). Devuelve
  dicts y listas, o guarda a fichero y devuelve la ruta.
- Leer ficheros con rutas relativas: dentro del contenedor, tus datos están en
  `/opt/airflow/data`.

## Para probar rápido

```bash
docker compose exec airflow-scheduler airflow dags test demo
```

Ejecuta el DAG entero en un solo proceso, sin pasar por el scheduler, e imprime los logs.
Es la forma más rápida de iterar.

## Variantes que más se usan

| Decorador / método | Para qué |
|---|---|
| `@task(multiple_outputs=True)` | devolver un dict y usar cada clave por separado: `s["total"]` |
| `t.partial(fijo=x).expand(var=lista)` | una instancia de la tarea por elemento (mapeo dinámico) |
| `@task.branch` | devolver el `task_id` (o lista) por el que sigue el DAG; el resto queda skipped |
| `@task.short_circuit` | devolver False corta todo lo que va detrás |
| `@task_group` | agrupar tareas en la UI y reutilizar un bloque |
| `@task.virtualenv(requirements=[...])` | una tarea con dependencias aisladas |
| `trigger_rule="none_failed_min_one_success"` | la tarea que junta ramas: corre si ninguna falló y al menos una acabó bien |

Las dependencias sin datos se ponen con `>>`: `gate >> [a, b]`.
