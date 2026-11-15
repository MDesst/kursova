"""
Курсова робота: Розробка хеш-індексу для опрацювання великих обсягів даних у PostgreSQL.

Етап 1: прототип хеш-індексу (лінійне хешування, як у PostgreSQL) у пам'яті.

Ідея:
  - ключ -> хеш-функція -> номер bucket-а (кошика);
  - у кошику лежать пари (ключ, row_id), де row_id вказує на рядок таблиці;
  - колізії (різні ключі в одному кошику) зберігаються в самому кошику;
  - коли індекс заповнюється, кошики по одному розщеплюються (linear hashing),
    тому індекс росте плавно, без повної перебудови.

Запуск:  python hash_index.py
"""

import bisect
import random
import time


class HashIndex:
    BUCKET_CAPACITY = 8      # скільки записів поміщається в "сторінку" кошика
    MAX_LOAD = 0.75          # при перевищенні заповненості розщеплюємо кошик

    def __init__(self, initial_buckets=4):
        self.n0 = initial_buckets        # початкова кількість кошиків
        self.level = 0                   # рівень розширення
        self.next_split = 0              # який кошик розщеплюватиметься наступним
        self.buckets = [[] for _ in range(initial_buckets)]
        self.size = 0                    # кількість записів

    # ---------- хеш-функція ----------
    @staticmethod
    def _hash(key):
        """Мультиплікативний хеш Кнута для цілих ключів (32 біти)."""
        return (int(key) * 2654435761) & 0xFFFFFFFF

    def _bucket_index(self, key):
        """Адресація лінійного хешування."""
        h = self._hash(key)
        idx = h % (self.n0 * 2 ** self.level)
        if idx < self.next_split:
            idx = h % (self.n0 * 2 ** (self.level + 1))
        return idx

    # ---------- операції ----------
    def insert(self, key, row_id):
        self.buckets[self._bucket_index(key)].append((key, row_id))
        self.size += 1
        if self.size / (len(self.buckets) * self.BUCKET_CAPACITY) > self.MAX_LOAD:
            self._split()

    def search(self, key):
        """Повертає список row_id для ключа (рівність, оператор =)."""
        bucket = self.buckets[self._bucket_index(key)]
        return [rid for k, rid in bucket if k == key]

    def delete(self, key):
        """Видаляє всі записи з цим ключем. Повертає кількість видалених."""
        idx = self._bucket_index(key)
        old = self.buckets[idx]
        new = [(k, r) for k, r in old if k != key]
        self.buckets[idx] = new
        removed = len(old) - len(new)
        self.size -= removed
        return removed

    def _split(self):
        """Розщеплення кошика next_split: половина записів іде в новий кошик."""
        old_idx = self.next_split
        old_items = self.buckets[old_idx]
        self.buckets[old_idx] = []
        self.buckets.append([])          # новий кошик
        self.next_split += 1
        if self.next_split == self.n0 * 2 ** self.level:
            self.level += 1
            self.next_split = 0
        for k, r in old_items:           # перерозподіл записів
            self.buckets[self._bucket_index(k)].append((k, r))

    # ---------- статистика (для аналізу й графіків) ----------
    def stats(self):
        lengths = [len(b) for b in self.buckets]
        overflow = sum(1 for n in lengths if n > self.BUCKET_CAPACITY)
        return {
            "records": self.size,
            "buckets": len(self.buckets),
            "load_factor": round(self.size / (len(self.buckets) * self.BUCKET_CAPACITY), 3),
            "max_bucket_len": max(lengths),
            "avg_bucket_len": round(self.size / len(self.buckets), 2),
            "overflow_buckets": overflow,
        }


# ---------- перевірка коректності ----------
def run_tests():
    idx = HashIndex()
    data = {}
    keys = random.sample(range(10_000_000), 20_000)
    for rid, k in enumerate(keys):
        idx.insert(k, rid)
        data[k] = rid
    # кожен вставлений ключ знаходиться і повертає правильний row_id
    assert all(idx.search(k) == [rid] for k, rid in data.items())
    # відсутній ключ не знаходиться
    assert idx.search(-1) == []
    # дублікати ключів
    dup = -42                         # ключ, якого точно немає серед даних
    idx.insert(dup, 100)
    idx.insert(dup, 101)
    assert sorted(idx.search(dup)) == [100, 101]
    # видалення
    victim = keys[0]
    assert idx.delete(victim) == 1 and idx.search(victim) == []
    print("Тести коректності пройдено ✔")


# ---------- порівняння швидкості ----------
def benchmark(n=300_000, lookups=100_000):
    keys = random.sample(range(n * 20), n)
    probes = [random.choice(keys) for _ in range(lookups)]
    print(f"\nДані: {n:,} ключів, пошуків: {lookups:,}")

    t = time.perf_counter()
    hidx = HashIndex()
    for rid, k in enumerate(keys):
        hidx.insert(k, rid)
    t_hash_build = time.perf_counter() - t

    t = time.perf_counter()
    sorted_pairs = sorted((k, rid) for rid, k in enumerate(keys))   # аналог B-tree: відсортований масив
    sorted_keys = [k for k, _ in sorted_pairs]
    t_sorted_build = time.perf_counter() - t

    t = time.perf_counter()
    for k in probes:
        hidx.search(k)
    t_hash_search = time.perf_counter() - t

    t = time.perf_counter()
    for k in probes:
        i = bisect.bisect_left(sorted_keys, k)
        _ = sorted_pairs[i][1]
    t_sorted_search = time.perf_counter() - t

    print(f"{'':28}{'Хеш-індекс':>14}{'Відсортований':>16}")
    print(f"{'Побудова, с':28}{t_hash_build:>14.3f}{t_sorted_build:>16.3f}")
    print(f"{'Пошук (=), с':28}{t_hash_search:>14.3f}{t_sorted_search:>16.3f}")
    print("\nСтатистика хеш-індексу:", hidx.stats())


if __name__ == "__main__":
    run_tests()
    benchmark()
    