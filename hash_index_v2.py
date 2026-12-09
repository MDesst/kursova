import csv
import getpass
import hashlib
import os
import pickle
import random
import time
import zlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


# ---------------- хеш-функції (повертають 32-бітне число) ----------------
def fnv1a(key):
    h = 2166136261
    for b in str(key).encode():
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def crc32_hash(key):
    return zlib.crc32(str(key).encode())


def md5_hash(key):
    return int.from_bytes(hashlib.md5(str(key).encode()).digest()[:4], "big")


def sum_hash(key):
    """Навмисно погана хеш-функція: сума байтів (для порівняння)."""
    return sum(str(key).encode()) & 0xFFFFFFFF


HASHES = {"fnv1a": fnv1a, "crc32": crc32_hash, "md5": md5_hash, "sum (наївна)": sum_hash}


# ---------------- хеш-індекс (лінійне хешування) ----------------
class HashIndex:
    BUCKET_CAPACITY = 8
    MAX_LOAD = 0.75

    def __init__(self, hash_name="fnv1a", initial_buckets=4):
        self.hash_name = hash_name
        self.hash_func = HASHES[hash_name]
        self.n0 = initial_buckets
        self.level = 0
        self.next_split = 0
        self.buckets = [[] for _ in range(initial_buckets)]
        self.size = 0

    def _bucket_index(self, key):
        h = self.hash_func(key)
        idx = h % (self.n0 * 2 ** self.level)
        if idx < self.next_split:
            idx = h % (self.n0 * 2 ** (self.level + 1))
        return idx

    def insert(self, key, row_id):
        self.buckets[self._bucket_index(key)].append((key, row_id))
        self.size += 1
        if self.size / (len(self.buckets) * self.BUCKET_CAPACITY) > self.MAX_LOAD:
            self._split()

    def search(self, key):
        return [rid for k, rid in self.buckets[self._bucket_index(key)] if k == key]

    def delete(self, key):
        idx = self._bucket_index(key)
        old = self.buckets[idx]
        new = [(k, r) for k, r in old if k != key]
        self.buckets[idx] = new
        self.size -= len(old) - len(new)
        return len(old) - len(new)

    def _split(self):
        old_items = self.buckets[self.next_split]
        self.buckets[self.next_split] = []
        self.buckets.append([])
        self.next_split += 1
        if self.next_split == self.n0 * 2 ** self.level:
            self.level += 1
            self.next_split = 0
        for k, r in old_items:
            self.buckets[self._bucket_index(k)].append((k, r))

    # ---- файл ----
    def save(self, path):
        data = {"hash_name": self.hash_name, "n0": self.n0, "level": self.level,
                "next_split": self.next_split, "size": self.size, "buckets": self.buckets}
        with open(path, "wb") as f:
            pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            d = pickle.load(f)
        idx = cls(d["hash_name"], d["n0"])
        idx.level, idx.next_split, idx.size, idx.buckets = (
            d["level"], d["next_split"], d["size"], d["buckets"])
        return idx

    def stats(self):
        lengths = [len(b) for b in self.buckets]
        return {
            "records": self.size,
            "buckets": len(self.buckets),
            "avg_bucket_len": round(self.size / len(self.buckets), 2),
            "max_bucket_len": max(lengths),
            "empty_buckets": sum(1 for n in lengths if n == 0),
            "overflow_buckets": sum(1 for n in lengths if n > self.BUCKET_CAPACITY),
        }


# ---------------- ключі, як у таблиці kursova.docs ----------------
def make_docs_key(g):
    return (hashlib.md5(str(g).encode()).hexdigest()
            + hashlib.md5(str(g * 7).encode()).hexdigest())


# ---------------- експеримент 1: порівняння хеш-функцій ----------------
def compare_hash_functions(n=200_000):
    print(f"\n=== Порівняння хеш-функцій на {n:,} текстових ключах ===")
    keys = [make_docs_key(g) for g in range(1, n + 1)]
    rows = []
    for name in HASHES:
        idx = HashIndex(name)
        t = time.perf_counter()
        for rid, k in enumerate(keys):
            idx.insert(k, rid)
        build_s = time.perf_counter() - t
        # перевірка коректності
        sample = random.sample(range(n), 2000)
        assert all(idx.search(keys[i]) == [i] for i in sample)
        row = {"hash": name, "build_s": round(build_s, 2), **idx.stats()}
        rows.append(row)
        print(row)

    with open("results_hash.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, (field, title) in zip(axes, [("max_bucket_len", "Найдовший кошик"),
                                         ("overflow_buckets", "Переповнені кошики"),
                                         ("build_s", "Час побудови, с")]):
        bars = ax.bar([r["hash"] for r in rows], [r[field] for r in rows])
        ax.bar_label(bars, fontsize=8)
        ax.set_title(title)
        ax.tick_params(axis="x", labelrotation=15)
    fig.suptitle("Порівняння хеш-функцій у власному хеш-індексі")
    fig.tight_layout()
    fig.savefig("results_hash.png", dpi=150)
    print("Збережено: results_hash.csv, results_hash.png")


# ---------------- експеримент 2: індекс з таблиці PostgreSQL ----------------
def build_from_postgres():
    import psycopg
    password = getpass.getpass("\nПароль користувача postgres: ")
    with psycopg.connect(host="localhost", port=5432, dbname="postgres",
                         user="postgres", password=password, autocommit=True) as conn:
        cur = conn.cursor()
        print("Читаю ключі з kursova.docs ...", flush=True)
        t = time.perf_counter()
        cur.execute("SELECT id, code FROM kursova.docs")
        rows = cur.fetchall()
        read_s = time.perf_counter() - t

        idx = HashIndex("fnv1a")
        t = time.perf_counter()
        for rid, code in rows:
            idx.insert(code, rid)
        build_s = time.perf_counter() - t

        t = time.perf_counter()
        idx.save("docs_hash.idx")
        save_s = time.perf_counter() - t
        file_mb = os.path.getsize("docs_hash.idx") / 1024 / 1024

        t = time.perf_counter()
        idx2 = HashIndex.load("docs_hash.idx")
        load_s = time.perf_counter() - t

        # перевірка: результати нашого індексу = результатам PostgreSQL
        sample = random.sample(rows, 2000)
        matches = 0
        t = time.perf_counter()
        for rid, code in sample:
            own = idx2.search(code)
            cur.execute("SELECT id FROM kursova.docs WHERE code = %s", (code,))
            pg = [r[0] for r in cur.fetchall()]
            if sorted(own) == sorted(pg):
                matches += 1
        check_s = time.perf_counter() - t

    result = {"rows": len(rows), "read_from_pg_s": round(read_s, 2),
              "build_s": round(build_s, 2), "save_s": round(save_s, 2),
              "load_s": round(load_s, 2), "file_mb": round(file_mb, 1),
              "checked": len(sample), "matches_with_postgres": matches,
              **idx2.stats()}
    print("\n=== Індекс, побудований з таблиці PostgreSQL ===")
    for k, v in result.items():
        print(f"  {k}: {v}")
    with open("results_pg_build.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(result.keys()))
        w.writeheader()
        w.writerow(result)
    print("Збережено: results_pg_build.csv")
    assert matches == len(sample), "Знайдено розбіжності з PostgreSQL!"
    print("Усі перевірені ключі збігаються з PostgreSQL ✔")


if __name__ == "__main__":
    compare_hash_functions()
    build_from_postgres()