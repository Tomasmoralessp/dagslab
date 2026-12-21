# Componentes propios: hooks, operadores, sensores y triggers

## Quién hace qué

| Pieza | Responsabilidad | Base |
|---|---|---|
| **Hook** | hablar con un sistema: conexión, auth, paginación, reintentos | `airflow.sdk.BaseHook` |
| **Operador** | una unidad de trabajo reutilizable en un DAG; usa hooks | `airflow.sdk.BaseOperator` |
| **Sensor** | esperar a que algo sea verdad | `airflow.sdk.BaseSensorOperator` |
| **Trigger** | la espera asíncrona en el triggerer, sin ocupar un worker | `airflow.triggers.base.BaseTrigger` |

El código vive en `plugins/` (está en el `sys.path`): `plugins/shop/hooks.py` se importa
como `from shop.hooks import ShopApiHook`.

## Operador

```python
class MyOperator(BaseOperator):
    template_fields = ("since", "output_path")   # se renderizan con Jinja antes de execute

    def __init__(self, *, since, output_path, conn_id="my_api", **kwargs):
        super().__init__(**kwargs)
        self.since, self.output_path, self.conn_id = since, output_path, conn_id

    def execute(self, context):
        rows = MyHook(self.conn_id).fetch(self.since)
        ...
        return self.output_path          # va a XCom
```

- En `__init__` solo se guardan argumentos. Nada de red ni de conexiones: el constructor
  se ejecuta cada vez que se parsea el DAG.
- Lo que depende de la fecha va en `template_fields`.

## Sensor deferrable

```
worker: execute() ── fichero no está ──▶ self.defer(trigger, method_name="execute_complete")
                                                    │  (slot del worker liberado)
triggerer: async run() ── espera ── yield TriggerEvent(payload)
                                                    │
worker: execute_complete(context, event) ◀──────────┘
```

- `serialize()` devuelve `("ruta.completa.DelTrigger", kwargs)`: el triggerer lo
  reconstruye en otro proceso, así que la ruta tiene que poder importarse.
- `run()` es `async`: usa `await asyncio.sleep(...)`, nunca `time.sleep`, y nada bloqueante.
- `airflow dags test` ejecuta los triggers en el mismo proceso, así que puedes probarlo
  sin el triggerer.
