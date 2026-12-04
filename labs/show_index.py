from pathlib import Path
from tempfile import TemporaryDirectory
from timeit import timeit

from app.db import Database
from app.repository import GAMES


def main():
    with TemporaryDirectory() as folder:
        database = Database(Path(folder) / "example.sqlite3")
        database.migrate()
        with database.connect() as db:
            db.executemany(
                "INSERT INTO users(email, name, password_hash) VALUES (?, ?, ?)",
                ((f"reader{i}@example.com", f"Reader {i}", "demo") for i in range(200)),
            )
            db.executemany(
                "INSERT INTO games(title, publisher, copies, owner_id) VALUES (?, ?, ?, ?)",
                ((f"Game {i}", "Publisher", 1, i % 200 + 1) for i in range(20_000)),
            )
            query = GAMES + " WHERE b.owner_id = ? GROUP BY b.id ORDER BY b.id LIMIT ? OFFSET ?"
            params = (10, 20, 0)
            db.execute("DROP INDEX games_owner_idx")
            show(db, "Без индекса", query, params)
            db.execute("CREATE INDEX games_owner_idx ON games(owner_id)")
            show(db, "С индексом", query, params)


def show(db, label, query, params):
    print(label)
    for row in db.execute("EXPLAIN QUERY PLAN " + query, params):
        print(" ", row["detail"])
    elapsed = timeit(lambda: db.execute(query, params).fetchall(), number=100)
    print(f"  100 запросов: {elapsed * 1000:.1f} мс")


if __name__ == "__main__":
    main()
