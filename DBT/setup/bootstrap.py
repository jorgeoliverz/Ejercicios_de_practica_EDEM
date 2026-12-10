
import argparse
import os
from contextlib import closing
from pathlib import Path

import psycopg2


EXPECTED_TABLES = {
    "categories", "customer_customer_demo", "customer_demographics",
    "customers", "employees", "employee_territories", "order_details",
    "orders", "products", "region", "shippers", "suppliers",
    "territories", "us_states",
}


def bootstrap_postgres():
    sql_file = Path(__file__).resolve().parent / "sql/postgres/01-northwind.sql"

    if not sql_file.is_file():
        raise FileNotFoundError(f"Northwind SQL not found: {sql_file}")

    with closing(psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "postgres"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )) as connection:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("CREATE SCHEMA IF NOT EXISTS raw")
                cursor.execute("""
                    SELECT tablename
                    FROM pg_catalog.pg_tables
                    WHERE schemaname = 'raw'
                """)
                existing = {row[0] for row in cursor.fetchall()}

                if EXPECTED_TABLES.issubset(existing):
                    print("Northwind already initialized; skipping.")
                    return

                if existing:
                    raise RuntimeError(
                        "Schema raw contains some tables but not the "
                        "complete Northwind dataset. Aborting."
                    )

                cursor.execute("SET LOCAL search_path TO raw, pg_catalog")
                cursor.execute(sql_file.read_text(encoding="utf-8-sig"))

                cursor.execute("""
                    SELECT
                        (SELECT COUNT(*) FROM raw.orders),
                        (SELECT COUNT(*) FROM raw.order_details)
                """)
                orders, items = cursor.fetchone()

                if (orders, items) != (830, 2155):
                    raise RuntimeError(
                        f"Unexpected row counts: orders={orders}, "
                        f"order_details={items}"
                    )

    print("Northwind loaded successfully into PostgreSQL schema raw.")


def main():
    parser = argparse.ArgumentParser(description="Bootstrap Northwind raw data")
    parser.add_argument(
        "--target",
        choices=["postgres", "bigquery"],
        required=True,
    )
    args = parser.parse_args()

    if args.target == "postgres":
        bootstrap_postgres()
    else:
        parser.error("BigQuery bootstrap is not implemented yet.")


if __name__ == "__main__":
    main()
