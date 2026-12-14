import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))  # результати пишемо поруч зі скриптами

import bench_insert, bench_pg, bench_scale, hash_index, hash_index_v2
from db import ensure_tables

steps = [
    ("Прототип хеш-індексу (без БД)", lambda: (hash_index.run_tests(), hash_index.benchmark())),
    ("Підготовка таблиць PostgreSQL", ensure_tables),
    ("Hash vs B-tree у PostgreSQL", bench_pg.main),
    ("Вплив індексу на вставку", bench_insert.main),
    ("Порівняння хеш-функцій", hash_index_v2.compare_hash_functions),
    ("Власний індекс з таблиці PostgreSQL", hash_index_v2.build_from_postgres),
    ("Масштабування", bench_scale.main),
]
for i, (title, fn) in enumerate(steps, 1):
    print(f"\n{'=' * 60}\n[{i}/{len(steps)}] {title}\n{'=' * 60}", flush=True)
    fn()
print("\nУсе готово. Результати: results*.csv і results*.png")
