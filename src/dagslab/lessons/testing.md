# Testing de DAGs y componentes

## Capas

1. **Integridad:** todos los DAGs importan y cumplen tus normas (tags, retries, owner).
2. **Unidad:** hooks, operadores y triggers, sin red, con dobles de prueba.
3. **Integración:** `airflow dags test` contra servicios reales (lo que hace dagslab).

## Integridad

```python
from airflow.dag_processing.dagbag import DagBag

def test_no_import_errors():
    assert DagBag("/opt/airflow/dags").import_errors == {}
```

## Unidad sin red

Sustituye el punto de contacto con el exterior, no la lógica que quieres probar:

```python
def test_follows_cursor(monkeypatch):
    hook = ShopApiHook()
    monkeypatch.setattr(hook, "get_conn", lambda: FakeSession([page1, page2]))
    assert len(hook.get_orders("a", "b")) == 3
```

- Prueba el **comportamiento** (paginación, reintentos, orden de la salida), no detalles
  internos que cambian al refactorizar.
- Para un operador, sustituye el método del hook que usa y llama a
  `op.execute(context={})`.
- Para un trigger: `asyncio.run(trigger.run().__anext__())` da el primer evento.

## Un buen test falla cuando el código está mal

Un test que pasa siempre no sirve. Rompe tu código a propósito (quita la paginación,
cambia el orden) y comprueba que algún test falla. Eso es lo que hace dagslab en
`dag-testing`.
