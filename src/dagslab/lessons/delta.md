# Delta Lake: una tabla es una carpeta con un log

## El modelo mental

```
tickets/
  part-0001.parquet          datos
  part-0002.parquet
  _delta_log/
    00000000000000000000.json   commit 0: add part-0001
    00000000000000000001.json   commit 1: add part-0002, remove part-0001
```

- Los datos son ficheros **Parquet** que nunca se modifican.
- El **log** dice qué ficheros forman la tabla en cada versión. Cada commit es un JSON con acciones:
  `metaData` (esquema y propiedades), `add`, `remove` y `commitInfo` (qué operación fue).
- Leer la tabla es leer el log y después solo los ficheros vivos. Cada 10 commits Delta guarda un
  **checkpoint** en Parquet para no releer el log entero.

De ahí sale todo lo demás. Un commit aparece entero o no aparece (**ACID**). Quien lee ve siempre una
versión completa aunque alguien esté escribiendo. Y las versiones viejas siguen ahí (**time travel**).

## Leer y escribir

```python
df.write.format("delta").mode("append").save("/data/lake/shifts")
spark.read.format("delta").load("/data/lake/shifts")
spark.sql("select count(*) from delta.`/data/lake/shifts`")
```

| Escritura | Qué hace |
|---|---|
| `append` | añade ficheros |
| `overwrite` | añade los nuevos y marca como `remove` todos los de antes |
| `overwrite` + `replaceWhere` | reemplaza solo las filas que cumplen la condición |

`replaceWhere` es la forma idempotente de recargar un día: repetirla deja lo mismo.

## Historial y time travel

```sql
describe history delta.`/data/lake/shifts`;
select * from delta.`/data/lake/shifts` version as of 3;
select * from delta.`/data/lake/shifts` timestamp as of '2026-12-03';
restore table delta.`/data/lake/shifts` to version as of 3;
```

`RESTORE` no borra historia: hace un commit nuevo que vuelve a los ficheros de aquella versión. Puedes
restaurar un restore.

El historial también guarda métricas (`operationMetrics`) y una nota tuya si la pones: con la
configuración `spark.databricks.delta.commitInfo.userMetadata`, cada commit de la sesión lleva ese
texto en la columna `userMetadata`.

## MERGE

```sql
merge into delta.`/data/lake/shifts` t
using updates s
on t.shift_id = s.shift_id
when matched and s.deleted then delete
when matched and s.updated_at > t.updated_at then update set *
when not matched and not s.deleted then insert *
```

- Las cláusulas se evalúan en orden y se aplica la primera que encaja.
- Si dos filas del origen encajan con la misma del destino, el MERGE **falla**. Deduplica antes.
- La condición sobre `updated_at` hace que repetir un lote no cambie nada.

## Esquema: imponer o evolucionar

- **Enforcement** (por defecto): si el DataFrame trae una columna que la tabla no tiene, o un tipo que
  no se puede convertir, la escritura falla y la tabla no cambia.
- **Evolution**, solo cuando la pides: `.option("mergeSchema", "true")` añade columnas nuevas. Las filas
  viejas las leen como null. `overwriteSchema` reemplaza el esquema entero junto con los datos.
- **Constraints:** `alter table ... add constraint positive check (hours > 0)`. Una sola fila mala tumba
  la escritura entera.

## Mantenimiento

| Comando | Qué arregla |
|---|---|
| `OPTIMIZE` | junta ficheros pequeños en pocos grandes |
| `OPTIMIZE ... ZORDER BY (a, b)` | además ordena para que un filtro por a o b lea menos ficheros |
| `CLUSTER BY (a, b)` | liquid clustering: la clave se declara en la tabla y se puede cambiar |
| `VACUUM` | borra del disco los ficheros que ya no usa ninguna versión reciente |

`VACUUM` es lo único que destruye historia. Por defecto respeta 7 días. Después no puedes viajar a las
versiones que necesitaban esos ficheros, aunque sigan saliendo en `DESCRIBE HISTORY`.

## Tabla gestionada o externa

Una tabla con **ruta** (`save("/data/...")` o `LOCATION`) es **externa**: `DROP TABLE` olvida el nombre y
deja los ficheros. Una tabla **gestionada** vive donde diga el catálogo, y borrarla acaba borrando los
datos. Aquí trabajas con rutas. En Databricks lo normal son tablas gestionadas en Unity Catalog, con
nombres de tres niveles: `catalog.schema.table`.

## Errores típicos

- Leer la carpeta con `parquet` en vez de `delta`: salen también los ficheros ya retirados y ves filas
  duplicadas.
- Borrar ficheros a mano: el log los sigue nombrando y la tabla se rompe. Para eso está `VACUUM`.
- Tratar el time travel como una copia de seguridad: dura lo que tarde el `VACUUM`.

## Para leer más

- [Lecturas y escrituras](https://docs.delta.io/delta-batch/)
- [MERGE y otras modificaciones](https://docs.delta.io/delta-update/)
- [El protocolo](https://github.com/delta-io/delta/blob/master/PROTOCOL.md)
