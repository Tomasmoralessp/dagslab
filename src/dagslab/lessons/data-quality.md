# Calidad de datos y contratos

## La idea

Un pipeline en verde solo dice que el código no se ha roto. No dice que los datos estén bien. La
calidad se comprueba en **puertas**: puntos donde algo mira los datos y decide si siguen.

```
fichero ─▶ [estructura] ─▶ [filas] ─▶ carga ─▶ dbt + tests ─▶ [publicar] ─▶ negocio
               │              │                     │
             parar        cuarentena              parar
```

## Tres preguntas, tres sitios

| Pregunta | Dónde se ve | Qué hacer si falla |
|---|---|---|
| ¿Es el fichero que esperaba? (columnas, tipos) | la cabecera, antes de cargar | parar |
| ¿Es válida esta fila? (rangos, referencias) | cada fila | apartarla y seguir |
| ¿Cuadra el conjunto? (duplicados, totales) | los datos ya cargados | no publicar |

## Contrato de datos

Es un acuerdo entre quien produce y quien consume: columnas, tipos, significado y qué cambios
avisan antes. Lo importante es qué rompe y qué no:

- **Rompe:** quitar o renombrar una columna, cambiar un tipo, cambiar las unidades.
- **No rompe:** añadir una columna.

Un pipeline que falla porque hay una columna nueva da falsas alarmas. Uno que sigue cuando
falta una publica un informe vacío.

En dbt, el contrato protege a **quien te lee a ti**:

```yaml
models:
  - name: store_visits
    config:
      contract: {enforced: true}
    columns:
      - {name: store_id, data_type: text, constraints: [{type: not_null}]}
      - {name: visits, data_type: integer}
```

Si tu `select` devuelve otra columna u otro tipo, dbt falla **antes** de tocar la tabla. Un test,
en cambio, mira los datos cuando la tabla ya está creada. Necesitas los dos.

## Cuarentena

Una fila mala no debería parar mil buenas, y tampoco desaparecer. Se guarda aparte con el
motivo, para poder reclamarla y volver a cargarla.

- Guarda la fila **entera** y un `reason` con valores fijos.
- Repetir el día reemplaza su cuarentena.
- Pon un **límite**. Tres líneas malas son errores sueltos. Un 30 % es un fichero roto, y
  publicar el 70 % restante engaña más que no publicar.

## Escribir, auditar, publicar

Los tests de dbt corren después de construir. Si construyes directamente la tabla que lee negocio,
cuando el test falla el dato malo ya se está viendo. La solución es separar los pasos:

1. **Escribir** en un esquema que nadie mira.
2. **Auditar** ahí: contratos y tests.
3. **Publicar** solo si todo pasó, en una transacción.

```sql
begin;
delete from public_area.store_visits;
insert into public_area.store_visits select * from audit_area.store_visits;
commit;
```

Si algo falla antes del paso 3, negocio sigue viendo lo de ayer. Un dato viejo y correcto es
mejor que uno nuevo y falso, siempre que alguien reciba el aviso.

## Fallar bien en Airflow

- `AirflowFailException`: falla ya, sin reintentos. Un fichero mal hecho no se arregla solo.
- `AirflowSkipException`: hoy no hay nada que hacer.
- El mensaje dice qué fichero, qué columna y cuántas filas. Lo leerá alguien a las 7 de la mañana.

## Errores típicos

- Cargar el día y **después** decidir que era malo: sus filas se quedan dentro y salen publicadas
  con el siguiente run bueno.
- Tests con `severity: warn` que nadie mira.
- Arreglar los datos a mano en la tabla publicada. El siguiente run lo borra.

## Documentación

- https://docs.getdbt.com/docs/mesh/govern/model-contracts
- https://docs.getdbt.com/docs/build/data-tests
- https://airflow.apache.org/docs/apache-airflow/3.4.1/core-concepts/tasks.html
