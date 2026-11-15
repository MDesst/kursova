"""
Курсова: порівняння хеш-індексу і B-tree в PostgreSQL.
Міряє: час пошуку за '=' (середнє й медіана), розмір індексу, час побудови.
Таблиці kursova.users (int-ключ) і kursova.docs (текст 64 символи) вже створені в DBeaver.

Запуск:  python bench_pg.py
"""

import csv
import getpass
import hashlib
import random
import statistics
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import psycopg

N_ROWS = 1_000_000
WARMUP = 500        # прогрів кешу (не враховується)
LOOKUPS = 3000      # скільки пошуків міряємо


def make_docs_key(g):
    """Той самий ключ, що генерував SQL: md5(g) || md5(g*7)."""
    return (hashlib.md5(str(g).encode()).hexdigest()
            + hashlib.md5(str(g * 7).encode()).hexdigest())


SCENARIOS = [
    # (назва, таблиця, стовпець, функція генерації ключа)
    ("int", "kursova.users", "id", lambda g: g),
    ("text64", "kursova.docs", "code", make_docs_key),
]


def measure(conn, kind, name, table, column, keygen):
    idx = f"bench_{kind}_{name}"
    cur = conn.cursor()

    # прибираємо наші індекси, якщо лишилися
    cur.execute(f"DROP INDEX IF EXISTS kursova.{idx}")

    # час побудови
    t = time.perf_counter()
    cur.execute(f"CREATE INDEX {idx} ON {table} USING {kind} ({column})")
    build_s = time.perf_counter() - t
    cur.execute(f"ANALYZE {table}")

    # розмір індексу
    cur.execute("SELECT pg_relation_size(%s)", (f"kursova.{idx}",))
    size_mb = cur.fetchone()[0] / 1024 / 1024

    # пошуки
    query = f"SELECT * FROM {table} WHERE {column} = %s"
    keys = [keygen(random.randint(1, N_ROWS)) for _ in range(WARMUP + LOOKUPS)]
    for k in keys[:WARMUP]:
        cur.execute(query, (k,))
        cur.fetchall()
    times = []
    for k in keys[WARMUP:]:
        t = time.perf_counter()
        cur.execute(query, (k,))
        rows = cur.fetchall()
        times.append((time.perf_counter() - t) * 1000)   # мс
        assert len(rows) == 1   # перевірка коректності: знайдено рівно один рядок

    cur.execute(f"DROP INDEX kursova.{idx}")
    return {
        "key": name, "index": kind,
        "build_s": round(build_s, 2),
        "size_mb": round(size_mb, 1),
        "mean_ms": round(statistics.mean(times), 4),
        "median_ms": round(statistics.median(times), 4),
    }


def plot(results):
    names = [s[0] for s in SCENARIOS]
    metrics = [("median_ms", "Час пошуку (медіана), мс"),
               ("size_mb", "Розмір індексу, МБ"),
               ("build_s", "Час побудови, с")]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    w = 0.35
    for ax, (field, title) in zip(axes, metrics):
        for i, kind in enumerate(["hash", "btree"]):
            vals = [next(r[field] for r in results if r["key"] == n and r["index"] == kind)
                    for n in names]
            pos = [x + (i - 0.5) * w for x in range(len(names))]
            bars = ax.bar(pos, vals, w, label=kind)
            ax.bar_label(bars, fontsize=8)
        ax.set_xticks(range(len(names)))
        ax.set_xticklabels(["числа (int)", "рядки (64 символи)"])
        ax.set_title(title)
        ax.legend()
    fig.suptitle("Хеш-індекс і B-tree в PostgreSQL, 1 млн рядків")
    fig.tight_layout()
    fig.savefig("results.png", dpi=150)


def main():
    password = getpass.getpass("Пароль користувача postgres: ")
    with psycopg.connect(host="localhost", port=5432, dbname="postgres",
                         user="postgres", password=password, autocommit=True) as conn:
        results = []
        for name, table, column, keygen in SCENARIOS:
            for kind in ("hash", "btree"):
                print(f"Міряю: {name} / {kind} ...", flush=True)
                results.append(measure(conn, kind, name, table, column, keygen))
                print("   ", results[-1])

    with open("results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    plot(results)
    print("\nГотово: results.csv і results.png збережено в поточній папці.")


if __name__ == "__main__":
    main()
