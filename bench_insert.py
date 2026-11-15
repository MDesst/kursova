"""
Курсова: вплив індексу на швидкість вставки (хеш, B-tree, без індексу).
Запуск:  python bench_insert.py
"""

import csv
import getpass
import time

import psycopg

N = 500_000   # скільки рядків вставляємо в порожню таблицю

# (назва сценарію, тип ключа, SQL створення індексу або None)
SCENARIOS = [
    ("без індексу",       "int",  None),
    ("hash, int",         "int",  "CREATE INDEX ins_idx ON kursova.ins_test USING hash (id)"),
    ("btree, int",        "int",  "CREATE INDEX ins_idx ON kursova.ins_test USING btree (id)"),
    ("без індексу",       "text", None),
    ("hash, text64",      "text", "CREATE INDEX ins_idx ON kursova.ins_test USING hash (code)"),
    ("btree, text64",     "text", "CREATE INDEX ins_idx ON kursova.ins_test USING btree (code)"),
]

INSERT_SQL = ("INSERT INTO kursova.ins_test (id, code) "
              "SELECT g, md5(g::text) || md5((g * 7)::text) FROM generate_series(1, %s) AS g")


def run(conn, label, key_type, index_sql):
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS kursova.ins_test")
    cur.execute("CREATE TABLE kursova.ins_test (id integer, code text)")
    if index_sql:
        cur.execute(index_sql)
    t = time.perf_counter()
    cur.execute(INSERT_SQL, (N,))
    elapsed = time.perf_counter() - t
    size_mb = 0.0
    if index_sql:
        cur.execute("SELECT pg_relation_size('kursova.ins_idx') / 1024.0 / 1024.0")
        size_mb = float(cur.fetchone()[0])
    cur.execute("DROP TABLE kursova.ins_test")
    return {"scenario": label, "rows": N, "insert_s": round(elapsed, 2),
            "rows_per_s": int(N / elapsed), "index_mb": round(size_mb, 1)}


def main():
    password = getpass.getpass("Пароль користувача postgres: ")
    results = []
    with psycopg.connect(host="localhost", port=5432, dbname="postgres",
                         user="postgres", password=password, autocommit=True) as conn:
        for label, key_type, index_sql in SCENARIOS:
            print(f"Вставка {N:,} рядків: {label} ...", flush=True)
            results.append(run(conn, label, key_type, index_sql))
            print("   ", results[-1])

    with open("results_insert.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    print("\nГотово: results_insert.csv збережено.")


if __name__ == "__main__":
    main()
    