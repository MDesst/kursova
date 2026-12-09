
import bisect
import csv
import getpass
import random
import statistics
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from hash_index_v2 import HashIndex, make_docs_key

PG_SIZES = [100_000, 500_000, 1_000_000, 2_000_000]
OWN_SIZES = [100_000, 500_000, 1_000_000]
WARMUP = 300
LOOKUPS = 2000
OWN_LOOKUPS = 50_000


# ---------------- частина 1: PostgreSQL ----------------
def pg_part(password):
    import psycopg
    rows = []
    with psycopg.connect(host="localhost", port=5432, dbname="postgres",
                         user="postgres", password=password, autocommit=True) as conn:
        cur = conn.cursor()
        for n in PG_SIZES:
            print(f"[PostgreSQL] готую таблицю на {n:,} рядків ...", flush=True)
            cur.execute("DROP TABLE IF EXISTS kursova.scale_test")
            cur.execute("CREATE TABLE kursova.scale_test (id integer, code text)")
            cur.execute("INSERT INTO kursova.scale_test (id, code) "
                        "SELECT g, md5(g::text) || md5((g * 7)::text) "
                        "FROM generate_series(1, %s) AS g", (n,))
            cur.execute("ANALYZE kursova.scale_test")
            for kind in ("hash", "btree"):
                print(f"    індекс {kind} ...", flush=True)
                cur.execute("DROP INDEX IF EXISTS kursova.scale_idx")
                t = time.perf_counter()
                cur.execute(f"CREATE INDEX scale_idx ON kursova.scale_test USING {kind} (code)")
                build_s = time.perf_counter() - t
                cur.execute("ANALYZE kursova.scale_test")
                cur.execute("SELECT pg_relation_size('kursova.scale_idx') / 1024.0 / 1024.0")
                size_mb = float(cur.fetchone()[0])

                keys = [make_docs_key(random.randint(1, n)) for _ in range(WARMUP + LOOKUPS)]
                q = "SELECT id FROM kursova.scale_test WHERE code = %s"
                for k in keys[:WARMUP]:
                    cur.execute(q, (k,))
                    cur.fetchall()
                times = []
                for k in keys[WARMUP:]:
                    t = time.perf_counter()
                    cur.execute(q, (k,))
                    r = cur.fetchall()
                    times.append((time.perf_counter() - t) * 1000)
                    assert len(r) == 1
                rows.append({"rows": n, "index": kind, "build_s": round(build_s, 2),
                             "size_mb": round(size_mb, 1),
                             "median_ms": round(statistics.median(times), 4)})
                print("       ", rows[-1], flush=True)
                cur.execute("DROP INDEX kursova.scale_idx")
        cur.execute("DROP TABLE IF EXISTS kursova.scale_test")
    with open("results_scale_pg.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows


# ---------------- частина 2: власний індекс проти dict і bisect ----------------
def own_part(sizes=None, lookups=OWN_LOOKUPS):
    sizes = sizes or OWN_SIZES
    rows = []
    for n in sizes:
        print(f"[Python] {n:,} ключів ...", flush=True)
        keys = [make_docs_key(g) for g in range(1, n + 1)]
        probes = [keys[random.randrange(n)] for _ in range(lookups)]

        t = time.perf_counter()
        idx = HashIndex("crc32")
        for rid, k in enumerate(keys):
            idx.insert(k, rid)
        own_build = time.perf_counter() - t

        t = time.perf_counter()
        d = {k: rid for rid, k in enumerate(keys)}
        dict_build = time.perf_counter() - t

        t = time.perf_counter()
        pairs = sorted((k, rid) for rid, k in enumerate(keys))
        skeys = [p[0] for p in pairs]
        sorted_build = time.perf_counter() - t

        t = time.perf_counter()
        for k in probes:
            idx.search(k)
        own_us = (time.perf_counter() - t) / lookups * 1e6

        t = time.perf_counter()
        for k in probes:
            d[k]
        dict_us = (time.perf_counter() - t) / lookups * 1e6

        t = time.perf_counter()
        for k in probes:
            i = bisect.bisect_left(skeys, k)
            pairs[i][1]
        bis_us = (time.perf_counter() - t) / lookups * 1e6

        # коректність
        for k in probes[:1000]:
            assert idx.search(k) == [d[k]]

        for name, b, us in (("власний хеш-індекс", own_build, own_us),
                            ("dict", dict_build, dict_us),
                            ("відсортований список", sorted_build, bis_us)):
            rows.append({"rows": n, "method": name, "build_s": round(b, 2),
                         "lookup_us": round(us, 2)})
            print("   ", rows[-1], flush=True)
        del keys, probes, idx, d, pairs, skeys
    with open("results_scale_own.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return rows


# ---------------- графіки ----------------
def plot(pg_rows, own_rows):
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))

    def series(rows, key, field, name_field):
        names = sorted({r[name_field] for r in rows})
        for nm in names:
            pts = sorted((r["rows"], r[field]) for r in rows if r[name_field] == nm)
            yield nm, [p[0] for p in pts], [p[1] for p in pts]

    panels = [
        (axes[0][0], pg_rows, "median_ms", "index", "PostgreSQL: час пошуку (медіана), мс"),
        (axes[0][1], pg_rows, "size_mb", "index", "PostgreSQL: розмір індексу, МБ"),
        (axes[1][0], pg_rows, "build_s", "index", "PostgreSQL: час побудови індексу, с"),
        (axes[1][1], own_rows, "lookup_us", "method", "Python: час пошуку, мкс"),
    ]
    for ax, rows, field, name_field, title in panels:
        for nm, xs, ys in series(rows, None, field, name_field):
            ax.plot(xs, ys, marker="o", label=nm)
        ax.set_title(title)
        ax.set_xlabel("кількість рядків")
        ax.grid(alpha=0.3)
        ax.legend()
    fig.suptitle("Залежність від обсягу даних (текстові ключі, 64 символи)")
    fig.tight_layout()
    fig.savefig("results_scale.png", dpi=150)
    print("Збережено: results_scale.png, results_scale_pg.csv, results_scale_own.csv")


def main():
    password = getpass.getpass("Пароль користувача postgres: ")
    pg_rows = pg_part(password)
    own_rows = own_part()
    plot(pg_rows, own_rows)


if __name__ == "__main__":
    main()