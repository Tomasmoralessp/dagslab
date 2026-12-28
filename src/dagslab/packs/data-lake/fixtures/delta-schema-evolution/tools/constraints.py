"""Used by the checks: a row that breaks a CHECK constraint must not get into the table."""
import sys

from pyspark.sql import SparkSession

TABLE = sys.argv[1]
GOOD = {"ticket_id": "'CHECK'", "business_date": "date'2020-01-01'", "status": "'paid'", "total": "1"}
spark = SparkSession.builder.getOrCreate()
types = dict(spark.read.format("delta").load(TABLE).dtypes)
for name, bad in (("non_negative_total", {"total": "-1"}), ("known_status", {"status": "'nope'"})):
    row = ", ".join(f"cast({v} as {types[c]}) as {c}" for c, v in {**GOOD, **bad}.items())
    try:
        spark.sql(f"select {row}").write.format("delta").mode("append").save(TABLE)
    except Exception as e:
        if name.lower() not in str(e).lower():
            sys.exit(f"la fila mala falla, pero no por la constraint {name}: {str(e)[:300]}")
    else:
        spark.sql(f"delete from delta.`{TABLE}` where ticket_id = 'CHECK'")
        sys.exit(f"ha entrado una fila que {name} tendría que rechazar: falta esa CHECK constraint")
