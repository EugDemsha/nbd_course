CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE expenses (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (id),
    category_id INTEGER NOT NULL REFERENCES categories (id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    spent_on DATE NOT NULL
);

INSERT INTO users (id, name)
SELECT g, 'Пользователь ' || g
FROM generate_series(1, 30) AS g;

INSERT INTO categories (id, name) VALUES
    (1, 'Еда'),
    (2, 'Транспорт'),
    (3, 'Жильё'),
    (4, 'Связь'),
    (5, 'Здоровье'),
    (6, 'Одежда'),
    (7, 'Досуг'),
    (8, 'Прочее');

-- 100 тысяч операций за полгода: месячный отчёт уже не чтение одной строки.
INSERT INTO expenses (user_id, category_id, amount, spent_on)
SELECT
    (random() * 29)::int + 1,
    (random() * 7)::int + 1,
    (random() * 4000)::int + 50,
    DATE '2025-06-01' + (random() * 182)::int
FROM generate_series(1, 100000);

CREATE INDEX expenses_user_spent_idx ON expenses (user_id, spent_on);

ANALYZE users;
ANALYZE categories;
ANALYZE expenses;
