"""The views lesson (owner, 2026-12-10): a read lesson on CREATE VIEW, a saved query and not a copy, and why
views are hard to maintain. No fights: it passes with right answers to its own questions ("answered sql_view 3").
The SQLite facts it teaches are checked here on the SQLite we run."""

import sqlite3
import unittest
from pathlib import Path

from bashou import lesson
from bashou.adventure import quiz

LESSONS = lesson.load("en")
BY_ID = {le["id"]: le for le in LESSONS}
ROOT = Path(__file__).resolve().parent.parent


def text_of(le):
    return " ".join(" ".join(p.get("text", []) + p.get("scheme", [])) for p in le["pages"])


class LessonTest(unittest.TestCase):
    def test_a_read_lesson_after_joins(self):
        le = BY_ID["sql_view"]
        self.assertEqual(le["skill"], "sql")
        self.assertEqual(le["after"], ["sql_join"])
        self.assertEqual(le["opens"], "read")
        self.assertEqual(le["masters"], ["answered sql_view 3"])
        self.assertFalse(le.get("fights"))

    def test_its_own_questions(self):
        le = BY_ID["sql_view"]
        en = {q["id"]: q for q in quiz.bank("sql", "en")}
        fr = {q["id"]: q for q in quiz.bank("sql", "fr")}
        self.assertGreaterEqual(len(le["questions"]), 5)
        self.assertLessEqual(set(le["questions"]), set(en))
        self.assertLessEqual(set(le["recall"]), set(le["questions"]))
        others = {q for o in LESSONS if o["id"] != "sql_view" for q in o.get("questions", [])}
        self.assertFalse(set(le["questions"]) & others)               # a question belongs to one lesson
        for qid in le["questions"]:
            self.assertIn(qid, fr)
            self.assertEqual((fr[qid]["level"], fr[qid]["answer"]), (en[qid]["level"], en[qid]["answer"]))
            self.assertNotEqual(fr[qid]["q"], en[qid]["q"])

    def test_french_translation(self):
        fr = {le["id"]: le for le in lesson.load("fr")}["sql_view"]
        self.assertEqual(len(fr["pages"]), len(BY_ID["sql_view"]["pages"]))
        self.assertNotEqual(fr["title"], BY_ID["sql_view"]["title"])

    def test_it_covers_the_maintenance(self):
        text = text_of(BY_ID["sql_view"])
        for word in ("CREATE VIEW", "DROP VIEW", "SELECT *", "OR REPLACE", "BEGIN", "COMMIT",
                     "sqlite_schema", "DROP TABLE", "DROP COLUMN", "RENAME COLUMN", "_v2", "3.35"):
            self.assertIn(word, text)

    def test_in_the_curriculum_after_joins(self):
        plan = (ROOT / "doc/contributing/curriculum.md").read_text()
        self.assertIn("sql_join → sql_view", plan)
        self.assertLess(plan.index("`sql_join`"), plan.index("`sql_view`"))


class SqliteFactsTest(unittest.TestCase):
    """What the lesson says SQLite does, run on the SQLite we have (Rocky 9 has 3.34: rename since 3.25)."""

    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        # CI 2026-12-10: Apple's SQLite (macOS /usr/bin/python3) starts with this ON; SQLite's default is OFF
        self.db.execute("PRAGMA legacy_alter_table = OFF;")
        self.db.executescript(
            "CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, city TEXT);"
            "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, product TEXT, total INTEGER);"
            "INSERT INTO customers (name, city) VALUES ('Ada', 'Lyon'), ('Bo', 'Paris');"
            "INSERT INTO orders (customer_id, product, total) VALUES (1, 'mug', 30), (2, 'pen', 12), (1, 'cap', 25);"
            "CREATE VIEW customer_totals AS SELECT customers.id, customers.name, SUM(orders.total) AS spent "
            "FROM orders JOIN customers ON orders.customer_id = customers.id GROUP BY customers.id;"
            "CREATE VIEW big_spenders AS SELECT name, spent FROM customer_totals WHERE spent > 50;")

    def tearDown(self):
        self.db.close()

    def totals(self):
        return self.db.execute("SELECT name, spent FROM customer_totals ORDER BY name;").fetchall()

    def test_a_view_is_a_saved_query_not_a_copy(self):
        self.assertEqual(self.totals(), [("Ada", 55), ("Bo", 12)])
        self.db.execute("INSERT INTO orders (customer_id, product, total) VALUES (2, 'hat', 40);")
        self.assertEqual(self.totals(), [("Ada", 55), ("Bo", 52)])

    def test_a_view_is_read_only(self):
        with self.assertRaisesRegex(sqlite3.Error, "because it is a view"):
            self.db.execute("INSERT INTO customer_totals (name, spent) VALUES ('Cy', 1);")

    def test_create_view_does_not_check_names(self):
        self.db.execute("CREATE VIEW typo AS SELECT nme FROM customers;")
        with self.assertRaisesRegex(sqlite3.Error, "no such column"):
            self.db.execute("SELECT nme FROM typo;")

    def test_drop_table_works_and_the_view_breaks_later(self):
        self.db.execute("DROP TABLE orders;")
        with self.assertRaisesRegex(sqlite3.Error, "no such table: main.orders"):
            self.totals()

    @unittest.skipIf(sqlite3.sqlite_version_info < (3, 35), "DROP COLUMN needs SQLite 3.35+")
    def test_drop_column_refuses_a_column_a_view_uses(self):
        with self.assertRaisesRegex(sqlite3.Error, "error in view customer_totals"):
            self.db.execute("ALTER TABLE orders DROP COLUMN total;")

    def test_rename_column_rewrites_the_view(self):
        self.db.execute("ALTER TABLE orders RENAME COLUMN total TO amount;")
        self.assertEqual(self.totals(), [("Ada", 55), ("Bo", 12)])

    def test_select_star_follows_the_table(self):
        self.db.execute("CREATE VIEW all_orders AS SELECT * FROM orders;")
        self.db.execute("ALTER TABLE orders ADD COLUMN paid INTEGER;")
        cols = [d[0] for d in self.db.execute("SELECT * FROM all_orders;").description]
        self.assertEqual(cols, ["id", "customer_id", "product", "total", "paid"])
        self.db.execute("ALTER TABLE orders RENAME COLUMN total TO amount;")
        with self.assertRaisesRegex(sqlite3.Error, "no such column: total"):
            self.db.execute("SELECT total FROM all_orders;")

    def test_dropping_a_view_others_use_works_and_breaks_them(self):
        self.db.execute("DROP VIEW customer_totals;")
        with self.assertRaisesRegex(sqlite3.Error, "no such table: main.customer_totals"):
            self.db.execute("SELECT name FROM big_spenders;")

    def test_no_create_or_replace_drop_and_create_in_a_transaction(self):
        with self.assertRaises(sqlite3.Error):
            self.db.execute("CREATE OR REPLACE VIEW customer_totals AS SELECT 1;")
        self.db.execute("BEGIN;")
        self.db.execute("DROP VIEW customer_totals;")
        self.db.execute("CREATE VIEW customer_totals AS SELECT customers.id, customers.name, "
                        "SUM(orders.total) AS spent, COUNT(orders.id) AS order_count FROM orders "
                        "JOIN customers ON orders.customer_id = customers.id GROUP BY customers.id;")
        self.db.execute("SELECT name FROM big_spenders;")
        self.db.execute("COMMIT;")
        self.assertEqual(self.db.execute("SELECT name FROM big_spenders;").fetchall(), [("Ada",)])

    def test_rollback_brings_the_old_view_back(self):
        self.db.execute("BEGIN;")
        self.db.execute("DROP VIEW customer_totals;")
        self.db.execute("ROLLBACK;")
        self.assertEqual(self.totals(), [("Ada", 55), ("Bo", 12)])

    def test_a_broken_view_blocks_renames_elsewhere(self):
        self.db.execute("DROP TABLE orders;")
        with self.assertRaisesRegex(sqlite3.Error, "error in view customer_totals"):
            self.db.execute("ALTER TABLE customers RENAME COLUMN city TO town;")

    @unittest.skipIf(sqlite3.sqlite_version_info < (3, 35), "DROP COLUMN needs SQLite 3.35+")
    def test_legacy_alter_table_lets_drop_column_break_the_view(self):
        self.db.execute("PRAGMA legacy_alter_table = ON;")
        self.db.execute("ALTER TABLE orders DROP COLUMN total;")
        with self.assertRaises(sqlite3.Error):
            self.totals()

    def test_legacy_alter_table_gives_a_vaguer_rename_error(self):
        self.db.execute("PRAGMA legacy_alter_table = ON;")
        self.db.execute("DROP TABLE orders;")
        with self.assertRaises(sqlite3.Error):   # 3.46: "SQL logic error"; Rocky 9's 3.34: the full message
            self.db.execute("ALTER TABLE customers RENAME COLUMN city TO town;")

    def test_instead_of_trigger_makes_a_view_take_inserts(self):
        self.db.execute("CREATE TRIGGER add_customer INSTEAD OF INSERT ON customer_totals "
                        "BEGIN INSERT INTO customers (name) VALUES (NEW.name); END;")
        self.db.execute("INSERT INTO customer_totals (name, spent) VALUES ('Cy', 1);")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM customers;").fetchone(), (3,))

    def test_who_depends_on_it(self):
        self.db.execute("CREATE TRIGGER log_total AFTER INSERT ON orders "
                        "BEGIN SELECT spent FROM customer_totals; END;")
        rows = self.db.execute("SELECT type, name FROM sqlite_schema WHERE type IN ('view', 'trigger') "
                               "AND name <> 'customer_totals' AND sql LIKE '%customer_totals%';").fetchall()
        self.assertEqual(sorted(rows), [("trigger", "log_total"), ("view", "big_spenders")])
        text = " ".join(BY_ID["sql_view"]["pages"][7]["sql"])
        self.assertIn("'trigger'", text)


if __name__ == "__main__":
    unittest.main()
