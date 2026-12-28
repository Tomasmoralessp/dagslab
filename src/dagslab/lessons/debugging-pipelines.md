# Depurar pipelines rotos

## La idea

En un incidente hay dos trabajos: que el pipeline vuelva a funcionar y que los datos vuelvan
a ser correctos. El segundo se olvida a menudo. Un método fijo evita dar vueltas:

```
síntoma ─▶ alcance ─▶ primer run malo ─▶ logs ─▶ hipótesis ─▶ reproducción mínima
                                                     ▲                  │
                                                     └── no se cumple ──┘
        ─▶ arreglo ─▶ reparar los datos ─▶ prevenir
```

## 1. Síntoma

Escribe en una frase qué se ve mal, sin causas. «El importe del día 5 es 0» es un síntoma.
«Se ha roto la carga» es una hipótesis. Lo que te cuentan suele mezclar las dos cosas, así que
compruébalo tú con una consulta antes de creértelo.

## 2. Alcance

¿Qué está mal y, sobre todo, qué sigue bien? Días, locales, tablas, DAGs:

```sql
select business_date, count(*), sum(amount) from mart.sales group by 1 order by 1;
```

La frontera entre lo bueno y lo malo descarta causas. Si solo falla un DAG, no es la base de
datos. Si fallan todos a la vez, no es tu SQL.

## 3. El primer run malo

Busca cuándo empezó y qué cambió ese día: un despliegue, una credencial, un fichero distinto.
Compara el último run bueno con el primero malo.

```bash
docker compose exec airflow-scheduler airflow dags list-runs sales
docker compose exec airflow-scheduler airflow tasks states-for-dag-run sales <run_id>
```

Los runs en **verde** también cuentan. Success solo significa que ninguna tarea lanzó una
excepción, no que los datos sean correctos.

## 4. Logs

En la UI, abre la **primera** tarea que falló: las siguientes suelen quedar en `upstream_failed`
y no dicen nada. Lee el mensaje de la excepción entero. Si la tarea no llegó a ejecutarse, no
tendrá log, y toca mirar los servicios:

| Estado de la tarea | Quién tiene que moverla | Dónde mirar |
|---|---|---|
| `scheduled`, `queued` | scheduler y executor | `docker compose logs airflow-scheduler`, pools, paralelismo |
| `running` | el proceso de la tarea | log de la tarea |
| `deferred` | triggerer | log de la tarea y `docker compose logs airflow-triggerer` |
| `up_for_retry`, `up_for_reschedule` | scheduler, cuando toque | log del intento anterior |

El DAG no aparece o no cambia: `airflow dags list-import-errors`.

## 5. Hipótesis

Una sola, y que se pueda desmentir: «si fuera X, al mirar Y vería Z». Mira Y. Si no se cumple,
descártala y apúntalo. Cambiar tres cosas a la vez y ver que funciona no te dice cuál era.

Pregunta al sistema qué ha entendido, no a tu fichero de configuración:

```bash
docker compose config                                                   # el compose ya resuelto
docker compose exec airflow-scheduler airflow connections get my_db -o yaml
docker compose exec airflow-scheduler airflow tasks render sales load 2026-12-05
```

## 6. Reproducción mínima

El caso más pequeño que falla: un día, una tarea, un fichero.

```bash
docker compose exec airflow-scheduler airflow dags test sales 2026-12-05
```

`dags test` lo ejecuta todo en un solo proceso, dentro del contenedor donde lo lanzas. No pasa
por el scheduler, ni por el executor, ni por el triggerer. Si con `dags test` funciona y en
producción no, la diferencia entre los dos es tu mejor pista. Y ojo, porque sí escribe en las
bases de datos de verdad.

## 7. Arreglo

- Un cambio, el que explica el síntoma. El resto va en otro commit.
- Un error puede tapar a otro. Si el mensaje ha cambiado, has avanzado: vuelve al paso 4.
- Subir el timeout, añadir retries o capturar la excepción casi nunca es el arreglo.

## 8. Reparar los datos

Arreglar el DAG no cambia lo que ya se escribió. Haz la lista de los días afectados y decide:

- **El DAG es idempotente y tienes el origen:** vuelve a ejecutar esos días. Clear en la UI, o
  un backfill. Por defecto, el backfill se salta los días que ya tienen run:

  | `--reprocess-behavior` | Qué repite |
  |---|---|
  | `none` (por defecto) | solo los días sin run |
  | `failed` | también los runs fallidos |
  | `completed` | también los que acabaron en success |

  Solo puede haber un backfill activo por DAG. Si acabas de lanzar otro, espera a que el
  scheduler lo cierre.

- **Hay filas que no se pueden regenerar** (metidas a mano, o con el origen ya borrado): repara
  con SQL. Primero un `select` de lo que vas a borrar. Después, dentro de una transacción,
  con los recuentos de antes y de después a la vista:

  ```sql
  begin;
  delete from ...;
  select business_date, count(*) from ... group by 1;  -- ¿es lo que esperabas?
  rollback;                                            -- y commit cuando lo sea
  ```

Guarda el script de reparación en el repo. Alguien preguntará qué se hizo.

## 9. Prevenir

¿Qué habría avisado el primer día? Elige lo más barato que lo habría pillado:

- **Una restricción** en la base de datos: clave primaria, `not null`, `check`.
- **Una validación** en el DAG que falle pronto: columnas inesperadas, cero filas, importes a cero.
  Un run rojo es mejor que un dato falso en verde.
- **Un test** que reproduzca el caso y se quede en la batería.
- **Una alerta** por tarea fallida o por datos que no se han actualizado a su hora.

## Errores típicos

- Relanzar hasta que salga verde. Si la causa sigue ahí, volverá esta noche.
- Probar solo la tarea que fallaba, y no el run entero.
- Cambiar el `.env` y hacer `docker compose restart`. Las variables se leen al crear el
  contenedor: usa `docker compose up -d`.
- Dar el incidente por cerrado sin comparar los datos con el origen.

## Para saber más

- [Backfill](https://airflow.apache.org/docs/apache-airflow/3.4.1/core-concepts/backfill.html)
- [Best practices](https://airflow.apache.org/docs/apache-airflow/3.4.1/best-practices.html)
- [Tasks: estados](https://airflow.apache.org/docs/apache-airflow/3.4.1/core-concepts/tasks.html)
- [Referencia de la CLI](https://airflow.apache.org/docs/apache-airflow/3.4.1/cli-and-env-variables-ref.html)
