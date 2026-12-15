from minisql import Database


def make():
    db = Database()
    assert db.execute("CREATE TABLE pets (id INTEGER, name TEXT, weight REAL)") == []
    db.execute("INSERT INTO pets VALUES (1, 'Rex', 12.5), (2, 'Tom', 4.0), (3, 'Ada', NULL)")
    return db


def test_select_where_order():
    db = make()
    assert db.execute("SELECT name FROM pets WHERE weight > 5 ORDER BY name") == [("Rex",)]


def test_null_is_not_a_value():
    db = make()
    assert db.execute("SELECT id FROM pets WHERE weight IS NULL") == [(3,)]


def test_aggregate():
    db = make()
    assert db.execute("SELECT COUNT(*), COUNT(weight) FROM pets") == [(3, 2)]
