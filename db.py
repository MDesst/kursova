import getpass
import os

import psycopg


def connect():
    # пароль питаємо один раз, далі libpq бере його з PGPASSWORD
    if "PGPASSWORD" not in os.environ:
        os.environ["PGPASSWORD"] = getpass.getpass("Пароль користувача postgres: ")
    return psycopg.connect(host="localhost", port=5432, dbname="postgres",
                           user="postgres", autocommit=True)


def ensure_tables(n=1_000_000):
    """Створює kursova.users і kursova.docs, якщо їх ще немає (без PK, щоб не було B-tree)."""
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("CREATE SCHEMA IF NOT EXISTS kursova")
        tables = {
            "users": "SELECT g, 'user_' || g FROM generate_series(1, %s) g",
            "docs": "SELECT g, md5(g::text) || md5((g * 7)::text) FROM generate_series(1, %s) g",
        }
        for name, select in tables.items():
            cur.execute("SELECT to_regclass(%s)", (f"kursova.{name}",))
            if cur.fetchone()[0]:
                continue
            col = "name" if name == "users" else "code"
            print(f"Створюю kursova.{name} ({n:,} рядків) ...", flush=True)
            cur.execute(f"CREATE TABLE kursova.{name} (id integer, {col} text)")
            cur.execute(f"INSERT INTO kursova.{name} {select}", (n,))
            cur.execute(f"ANALYZE kursova.{name}")
