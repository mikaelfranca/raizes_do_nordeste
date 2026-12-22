import sqlite3
from contextlib import contextmanager
from pathlib import Path
from .domain import PRODUCTS, UNITS

@contextmanager
def connect(path: Path):
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def init_db(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS units(id TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, description TEXT, category TEXT, price INTEGER CHECK(price>=0));
        CREATE TABLE IF NOT EXISTS stock(unit TEXT REFERENCES units(id), product INTEGER REFERENCES products(id), quantity INTEGER NOT NULL CHECK(quantity>=0), PRIMARY KEY(unit,product));
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, unit TEXT REFERENCES units(id), channel TEXT, items TEXT, subtotal INTEGER, discount INTEGER, total INTEGER, points INTEGER, status TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS requests(key TEXT PRIMARY KEY, signature TEXT NOT NULL, result TEXT NOT NULL, http_status INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS loyalty(member TEXT PRIMARY KEY, points INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, correlation TEXT NOT NULL, unit TEXT, event TEXT, created TEXT NOT NULL);
        """)
        db.execute("BEGIN IMMEDIATE")
        db.executemany("INSERT INTO units VALUES (?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name", UNITS)
        db.executemany("INSERT OR IGNORE INTO products VALUES (?,?,?,?,?)", PRODUCTS)
        for index, (unit, _) in enumerate(UNITS):
            for product, *_ in PRODUCTS:
                qty = 12 - index * 2 if product != 4 else 20 - index * 2
                db.execute("INSERT OR IGNORE INTO stock VALUES (?,?,?)", (unit,product,qty))
