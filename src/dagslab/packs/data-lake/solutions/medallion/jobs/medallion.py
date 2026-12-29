"""Bronze, silver and gold for restaurant billing.

    python medallion.py <landing> <lake> <day>       load one delivery through the three layers
    python medallion.py <landing> <lake> --rebuild   rebuild silver and gold from bronze

Every function takes the Spark session, so an orchestrator can call them one by one.
"""

import sys

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

BRONZE = {
    "tickets": "ticket_id string, location_id string, business_date string, status string, "
               "total string, updated_at string",
    "ticket_lines": "line_id string, ticket_id string, product_id string, quantity string, "
                    "line_total string",
    "locations": "location_id string, name string",
    "products": "product_id string, category string",
}
SILVER = {
    "tickets": "ticket_id string, location_id string, business_date date, status string, "
               "total decimal(10,2), updated_at timestamp",
    "ticket_lines": "line_id string, ticket_id string, product_id string, quantity int, "
                    "line_total decimal(10,2)",
    "quarantine": "ticket_id string, reason string",
}
GOLD = {
    "daily_sales": "business_date date, location_id string, location_name string, tickets bigint, "
                   "revenue decimal(12,2), avg_ticket decimal(10,2)",
    "category_sales": "business_date date, category string, units bigint, revenue decimal(12,2)",
}


def read(spark: SparkSession, path: str) -> DataFrame:
    return spark.read.format("delta").load(path)


def create(spark: SparkSession, path: str, columns: str, properties: str = "") -> None:
    spark.sql(f"create table if not exists delta.`{path}` ({columns}) using delta {properties}")


def latest(df: DataFrame, key: str, *order: str) -> DataFrame:
    window = Window.partitionBy(key).orderBy(*[F.col(c).desc() for c in order])
    return df.withColumn("_n", F.row_number().over(window)).where("_n = 1").drop("_n")


# -- bronze: what arrived, as it arrived ------------------------------------------------

def load_bronze(spark: SparkSession, landing: str, lake: str, day: str) -> None:
    for name, columns in BRONZE.items():
        target = f"{lake}/bronze/{name}"
        create(spark, target,
               f"{columns}, _delivered_on date, _source_file string, _ingested_at timestamp",
               "tblproperties ('delta.appendOnly' = 'true')")
        if not read(spark, target).where(F.col("_delivered_on") == day).isEmpty():
            print(f"bronze/{name}: {day} is already there")
            continue
        (spark.read.option("header", True).csv(f"{landing}/{day}/{name}.csv")
         .select(*[c.split()[0] for c in columns.split(", ")],
                 F.lit(day).cast("date").alias("_delivered_on"),
                 F.col("_metadata.file_name").alias("_source_file"),
                 F.current_timestamp().alias("_ingested_at"))
         .write.format("delta").mode("append").save(target))


# -- silver: one good row per ticket ----------------------------------------------------

def build_silver(spark: SparkSession, lake: str, day: str | None = None) -> None:
    """With a day, only the tickets delivered that day. Without it, everything again."""
    tickets = read(spark, f"{lake}/bronze/tickets")
    lines = read(spark, f"{lake}/bronze/ticket_lines")
    if day:
        touched = tickets.where(F.col("_delivered_on") == day).select("ticket_id").distinct()
        tickets = tickets.join(touched, "ticket_id", "left_semi")
        lines = lines.join(touched, "ticket_id", "left_semi")

    tickets = (latest(tickets, "ticket_id", "updated_at", "_delivered_on")
               .select("ticket_id", "location_id", F.col("business_date").cast("date"), "status",
                       F.col("total").cast("decimal(10,2)"), F.col("updated_at").cast("timestamp")))
    lines = (latest(lines, "line_id", "_delivered_on")
             .select("line_id", "ticket_id", "product_id", F.col("quantity").cast("int"),
                     F.col("line_total").cast("decimal(10,2)")))
    billed = lines.groupBy("ticket_id").agg(F.sum("line_total").alias("billed"))
    known = (read(spark, f"{lake}/bronze/locations").select("location_id").distinct()
             .withColumn("known", F.lit(True)))
    checked = (tickets.join(billed, "ticket_id", "left").join(known, "location_id", "left")
               .withColumn("reason", F.when(F.col("known").isNull(), "unknown_location")
                           .when(~F.col("total").eqNullSafe(F.col("billed")), "total_mismatch")))
    checked_lines = lines.join(checked.select("ticket_id", "reason"), "ticket_id")

    put(spark, f"{lake}/silver/tickets", SILVER["tickets"], checked, "ticket_id",
        "s.reason is null", day)
    put(spark, f"{lake}/silver/ticket_lines", SILVER["ticket_lines"], checked_lines, "line_id",
        "s.reason is null", day)
    put(spark, f"{lake}/silver/quarantine", SILVER["quarantine"], checked, "ticket_id",
        "s.reason is not null", day)


def put(spark: SparkSession, target: str, columns: str, source: DataFrame, key: str, keep: str,
        day: str | None) -> None:
    """Upsert the rows to keep and delete the others: a ticket can move in and out of quarantine."""
    create(spark, target, columns)
    names = [c.split()[0] for c in columns.split(", ")]
    if day is None:
        (source.alias("s").where(keep).select(*names)
         .write.format("delta").mode("overwrite").save(target))
        return
    source.createOrReplaceTempView("source")
    spark.sql(f"""
        merge into delta.`{target}` t using source s on t.{key} = s.{key}
        when matched and not ({keep}) then delete
        when matched then update set {", ".join(f"{c} = s.{c}" for c in names)}
        when not matched and {keep} then
          insert ({", ".join(names)}) values ({", ".join(f"s.{c}" for c in names)})
    """)


# -- gold: what the business asks -------------------------------------------------------

def build_gold(spark: SparkSession, lake: str, day: str | None = None) -> None:
    """With a day, only the business dates present in that delivery: late tickets included."""
    tickets = read(spark, f"{lake}/silver/tickets").where("status = 'paid'")
    lines = read(spark, f"{lake}/silver/ticket_lines")
    locations = latest(read(spark, f"{lake}/bronze/locations"), "location_id", "_delivered_on")
    products = latest(read(spark, f"{lake}/bronze/products"), "product_id", "_delivered_on")
    where = "true"
    if day:
        dates = (read(spark, f"{lake}/bronze/tickets").where(F.col("_delivered_on") == day)
                 .select("business_date").distinct().collect())
        where = "business_date in ({})".format(", ".join(f"'{r[0]}'" for r in dates))

    daily = (tickets.join(F.broadcast(locations), "location_id")
             .groupBy("business_date", "location_id", F.col("name").alias("location_name"))
             .agg(F.count("*").alias("tickets"),
                  F.sum("total").cast("decimal(12,2)").alias("revenue"))
             .withColumn("avg_ticket", F.expr("cast(revenue / tickets as decimal(10,2))")))
    categories = (lines.join(tickets.select("ticket_id", "business_date"), "ticket_id")
                  .join(F.broadcast(products), "product_id")
                  .groupBy("business_date", "category")
                  .agg(F.sum("quantity").alias("units"),
                       F.sum("line_total").cast("decimal(12,2)").alias("revenue")))
    for name, df in (("daily_sales", daily), ("category_sales", categories)):
        target = f"{lake}/gold/{name}"
        create(spark, target, GOLD[name])
        (df.where(where).write.format("delta").mode("overwrite")
         .option("replaceWhere", where).save(target))


def main() -> None:
    landing, lake, what = sys.argv[1:4]
    spark = SparkSession.builder.getOrCreate()
    day = None if what == "--rebuild" else what
    if day:
        load_bronze(spark, landing, lake, day)
    build_silver(spark, lake, day)
    build_gold(spark, lake, day)


if __name__ == "__main__":
    main()
