"""Versioning a real-world API (owner, 2026-12-10, TODO.md): a read lesson in the network path, after tcp
and git, no fights. Like the AI lessons it passes with right answers to its own questions
("answered api_versions 3"), in the adventure or in the quiz at the end of the lesson."""

import re
import unittest
from datetime import datetime, timezone

from bashou import lesson, state
from bashou.adventure import quiz

LESSONS = lesson.load("en")
BY_ID = {le["id"]: le for le in LESSONS}
LID = "api_versions"


def text(le):
    return " ".join(" ".join(p.get("text", []) + p.get("scheme", [])) for p in le["pages"])


class LessonTest(unittest.TestCase):
    def test_a_read_lesson_of_the_network_path(self):
        le = BY_ID[LID]
        self.assertIn("network", lesson.skills_of(le))
        self.assertNotIn("fundamentals", lesson.skills_of(le))
        self.assertEqual(set(le["after"]), {"tcp", "git"})
        self.assertEqual(le["opens"], "read")
        self.assertFalse(le.get("fights"))
        self.assertEqual(le["masters"], [f"answered {LID} 3"])

    def test_french_translation(self):
        fr = {le["id"]: le for le in lesson.load("fr")}[LID]
        self.assertEqual(len(fr["pages"]), len(BY_ID[LID]["pages"]))
        self.assertNotEqual(fr["title"], BY_ID[LID]["title"])

    def test_its_own_questions(self):
        le = BY_ID[LID]
        ids = {q["id"] for q in quiz.bank("network", "en")}
        self.assertGreaterEqual(len(le["questions"]), 5)
        self.assertLessEqual(set(le["questions"]), ids)
        self.assertLessEqual(set(le["recall"]), set(le["questions"]))
        others = {q for o in LESSONS if o["id"] != LID for q in o.get("questions", [])}
        self.assertFalse(set(le["questions"]) & others, "a question belongs to one lesson")
        levels = {q["level"] for q in quiz.bank("network", "en") if q["id"] in le["questions"]}
        self.assertEqual(levels, {1, 2, 3})

    def test_french_questions(self):
        en = {q["id"]: q for q in quiz.bank("network", "en")}
        fr = {q["id"]: q for q in quiz.bank("network", "fr")}
        for qid in BY_ID[LID]["questions"]:
            with self.subTest(question=qid):
                self.assertIn(qid, fr)
                self.assertEqual((fr[qid]["level"], fr[qid]["answer"]), (en[qid]["level"], en[qid]["answer"]))
                self.assertNotEqual(fr[qid]["q"], en[qid]["q"])

    def test_the_topics_of_the_task(self):
        words = text(BY_ID[LID]).lower()
        for word in ("/v1/", "/v2/", "breaking", "rename", "semantic", "major", "deprecation:", "sunset:",
                     "rfc 9745", "rfc 8594", "tolerant", "changelog", "header"):
            self.assertIn(word, words)

    def test_the_header_formats(self):
        """RFC 9745: Deprecation is a structured-field date, @ and seconds since 1970. RFC 8594: Sunset is
        an HTTP-date. Sunset is never before Deprecation."""
        words = text(BY_ID[LID])
        dep = re.search(r"Deprecation: @(\d+)", words)
        sun = re.search(r"Sunset: (\w{3}, \d\d \w{3} \d{4} \d\d:\d\d:\d\d GMT)", words)
        self.assertTrue(dep and sun)
        sunset = datetime.strptime(sun.group(1), "%a, %d %b %Y %H:%M:%S GMT").replace(tzinfo=timezone.utc)
        self.assertLessEqual(int(dep.group(1)), sunset.timestamp())

    def test_documentation_names_only(self):
        for host in re.findall(r"\b[\w-]+(?:\.[\w-]+)+\.(?:com|org|net)\b", text(BY_ID[LID])):
            self.assertRegex(host, r"(^|\.)example\.(com|org|net)$")


class PassTest(unittest.TestCase):
    def save(self, right):
        s = state.default()
        s["lessons"]["right"] = list(right)
        return s

    def test_three_right_answers_pass_and_master_it(self):
        le = BY_ID[LID]
        self.assertFalse(lesson.passed(self.save(le["questions"][:2]), le))
        s = self.save(le["questions"][:3])
        self.assertTrue(lesson.passed(s, le))
        self.assertTrue(lesson.mastered(s, le))

    def test_it_waits_for_tcp_and_git(self):
        s = self.save([])
        s["skills"] = ["network"]
        s.setdefault("settings", {})["os"] = "both"
        self.assertFalse(lesson.unlocked(s, BY_ID[LID]))
        s["lessons"]["read"] = ["tcp", "git"]
        self.assertTrue(lesson.unlocked(s, BY_ID[LID]))


if __name__ == "__main__":
    unittest.main()
