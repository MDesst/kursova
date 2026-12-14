-- Створення тестових таблиць для курсової (1 млн рядків кожна).
-- Без PRIMARY KEY навмисно: інакше PostgreSQL сам створить B-tree і зіпсує порівняння.
CREATE SCHEMA IF NOT EXISTS kursova;

DROP TABLE IF EXISTS kursova.users;
CREATE TABLE kursova.users (id integer, name text);
INSERT INTO kursova.users
SELECT g, 'user_' || g FROM generate_series(1, 1000000) AS g;

DROP TABLE IF EXISTS kursova.docs;
CREATE TABLE kursova.docs (id integer, code text);
INSERT INTO kursova.docs
SELECT g, md5(g::text) || md5((g * 7)::text) FROM generate_series(1, 1000000) AS g;

ANALYZE kursova.users;
ANALYZE kursova.docs;
