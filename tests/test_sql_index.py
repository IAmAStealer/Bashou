"""The sql_index lesson (owner, 2026-12-10): a read lesson on CREATE INDEX (why, its cost on writes,
EXPLAIN QUERY PLAN, when not) and on triggers, SQLite's "code inside the database" where PostgreSQL and
MySQL have stored procedures. No fights: it passes with right answers to its own questions."""

import re
import sqlite3
import unittest
from pathlib import Path

from bashou import lesson, state
from bashou.adventure import quiz

LESSONS = lesson.load("en")
BY_ID = {le["id"]: le for le in LESSONS}
ROOT = Path(__file__).resolve().parent.parent


def words(le):
    return " ".join(" ".join(p.get("text", []) + p.get("scheme", [])) for p in le["pages"])


class LessonTest(unittest.TestCase):
    def test_a_read_lesson_after_sql_write(self):
        le = BY_ID["sql_index"]
        self.assertEqual(le["skill"], "sql")
        self.assertEqual(le["after"], ["sql_write"])
        self.assertEqual(le["opens"], "read")
        self.assertFalse(le.get("fights"))
        self.assertEqual(le["masters"], ["answered sql_index 3"])
        self.assertLessEqual(set(le["recall"]), set(le["questions"]))

    def test_its_own_questions_in_both_languages(self):
        le = BY_ID["sql_index"]
        en = {q["id"]: q for q in quiz.bank("sql", "en")}
        fr = {q["id"]: q for q in quiz.bank("sql", "fr")}
        self.assertGreaterEqual(len(le["questions"]), 4)
        for qid in le["questions"]:
            self.assertIn(qid, en)
            self.assertIn(qid, fr)
            self.assertNotEqual(fr[qid]["q"], en[qid]["q"], qid)
        others = {q for other in LESSONS if other["id"] != "sql_index" for q in other.get("questions", [])}
        self.assertEqual(set(le["questions"]) & others, set())     # new questions, its own

    def test_the_topics(self):
        text = words(BY_ID["sql_index"])
        for word in ("CREATE INDEX", "EXPLAIN QUERY PLAN", "SCAN", "SEARCH", "INSERT", "CREATE TRIGGER",
                     "stored procedure", "PostgreSQL", "MySQL"):
            self.assertIn(word, text)

    def test_french_translation(self):
        fr = {le["id"]: le for le in lesson.load("fr")}["sql_index"]
        self.assertEqual(len(fr["pages"]), len(BY_ID["sql_index"]["pages"]))
        self.assertNotEqual(fr["title"], BY_ID["sql_index"]["title"])

    def test_in_the_teaching_plan(self):
        plan = (ROOT / "doc/contributing/curriculum.md").read_text()
        self.assertRegex(plan, r"sql_write → [^\n]*sql_index")
        self.assertRegex(plan, r"\d\. `sql_index`")

    def test_right_answers_pass_and_master_it(self):
        le = BY_ID["sql_index"]
        s = state.default()
        self.assertFalse(lesson.mastered(s, le))
        s["lessons"]["right"] = le["questions"][:3]
        self.assertTrue(lesson.passed(s, le))
        self.assertTrue(lesson.mastered(s, le))


class SqlTest(unittest.TestCase):
    """What the pages say SQLite prints is what SQLite prints (sql-style Q13)."""

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(
            "CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, price INTEGER, stock INTEGER);"
            "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, product TEXT, total INTEGER);")

    def tearDown(self):
        self.db.close()

    def plan(self, stmt):
        # SQLite before 3.36 (Rocky 9: 3.34) writes SCAN TABLE / SEARCH TABLE; the lesson says so
        return [row[3].replace(" TABLE ", " ", 1) for row in self.db.execute("EXPLAIN QUERY PLAN " + stmt)]

    def test_the_plans_shown(self):
        text = words(BY_ID["sql_index"])
        query = "SELECT total FROM orders WHERE customer_id = 3"
        self.assertEqual(self.plan(query), ["SCAN orders"])
        self.db.execute("CREATE INDEX idx_orders_customer ON orders (customer_id)")
        after = self.plan(query)
        self.assertEqual(after, ["SEARCH orders USING INDEX idx_orders_customer (customer_id=?)"])
        for line in ["SCAN orders"] + after:
            self.assertIn(line, text)
        self.assertEqual(self.plan("SELECT total FROM orders WHERE product LIKE '%mug%'"), ["SCAN orders"])

    def test_every_listed_statement_runs_in_order(self):
        for n, page in enumerate(BY_ID["sql_index"]["pages"], 1):
            for stmt in page.get("sql", []):
                with self.subTest(page=n, sql=stmt):
                    self.db.executescript(stmt)

    def test_the_triggers_do_what_the_pages_say(self):
        for page in BY_ID["sql_index"]["pages"]:
            for stmt in page.get("sql", []):
                self.db.executescript(stmt)
        self.db.execute("INSERT INTO products (name, price, stock) VALUES ('mug', 8, 5)")
        self.db.execute("UPDATE products SET stock = 4 WHERE name = 'mug'")
        self.assertEqual(self.db.execute("SELECT product_id, old_stock, new_stock FROM stock_log").fetchall(),
                         [(1, 5, 4)])
        self.assertTrue(re.search(r"CREATE TRIGGER \w+", words(BY_ID["sql_index"])))


if __name__ == "__main__":
    unittest.main()
