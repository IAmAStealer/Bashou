import json
import tempfile
import unittest
from pathlib import Path

from bashou import achievements, challenges, lesson, progress, render, skills, state
from bashou.lesson import HERE, reader

LESSONS = lesson.load("en")
BY_ID = {le["id"]: le for le in LESSONS}


def conditions(le, key="needs"):
    return [c.strip() for need in le.get(key, []) for c in need.split("|")]


class FilesTest(unittest.TestCase):
    def test_every_lesson_is_well_formed(self):
        ids = [le["id"] for le in LESSONS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len({le["order"] for le in LESSONS}), len(LESSONS))
        for path in (HERE / "en").glob("*.json"):
            self.assertEqual(json.loads(path.read_text())["id"], path.stem)
        for le in LESSONS:
            self.assertTrue(le["title"] and le["summary"] and le["pages"], le["id"])
            for skill in lesson.skills_of(le):
                self.assertIn(skill, skills.SKILLS, le["id"])

    def test_conditions_name_real_things(self):
        fights = {c.id for c in challenges.ALL}
        earned = {a.id for a in achievements.ALL}
        for le in LESSONS:
            self.assertTrue(le.get("masters"), f"{le['id']}: what shows it's mastered")
            for cond in conditions(le) + conditions(le, "masters"):
                kind, *args = cond.split()
                with self.subTest(lesson=le["id"], cond=cond):
                    self.assertNotEqual(kind, "lesson", "owner: lessons open with achievements, not other lessons")
                    if kind == "won":
                        self.assertIn(args[0], fights)
                    elif kind == "achievement":
                        self.assertIn(args[0], earned)
                    else:
                        lesson.met(state.default(), cond)       # raises on an unknown kind

    def test_pages_fit_an_80x24_terminal(self):
        for le in LESSONS:
            for n, page in enumerate(le["pages"]):
                with self.subTest(lesson=le["id"], page=n + 1):
                    scheme = page.get("scheme", [])
                    self.assertLessEqual(max(map(render.width, scheme), default=0), lesson.SCHEME_WIDTH)
                    self.assertLessEqual(len(scheme), lesson.SCHEME_LINES)
                    if "point" in page:
                        self.assertLess(page["point"], len(scheme))
                        self.assertTrue(scheme[page["point"]].strip())
                    for word in page.get("mark", []):
                        self.assertTrue(any(word in line for line in scheme), word)
                    pieces = reader.page_screen(le, n, 80, 200)
                    body = [row for row, col, text in pieces[:-1]]
                    self.assertLessEqual(max(body), 22, "text runs into the key line")
                    owl = [col for row, col, text in pieces if "▀" in text or "▄" in text]
                    self.assertTrue(owl, "the owl has room at 80 columns")
                    self.assertLessEqual(max(owl) + reader.OWL.width - 1, 80)

    def test_translations_match_english(self):
        for folder in HERE.iterdir():
            if not folder.is_dir() or folder.name in ("en", "__pycache__"):
                continue
            for path in folder.glob("*.json"):
                with self.subTest(lang=folder.name, lesson=path.stem):
                    local, en = json.loads(path.read_text()), BY_ID[path.stem]
                    self.assertLessEqual(set(local), {"title", "summary", "pages"})
                    self.assertEqual(len(local["pages"]), len(en["pages"]))
                    for mine, theirs in zip(local["pages"], en["pages"]):
                        self.assertEqual(mine.get("point"), theirs.get("point"))
                        self.assertEqual(len(mine.get("scheme", [])), len(theirs.get("scheme", [])))
                        self.assertLessEqual(max(map(render.width, mine.get("scheme", [])), default=0),
                                             lesson.SCHEME_WIDTH)
                        for word in mine.get("mark", []):
                            self.assertTrue(any(word in line for line in mine["scheme"]), word)
            for le in lesson.load(folder.name):
                for n in range(len(le["pages"])):
                    pieces = reader.page_screen(le, n, 80, 200)
                    self.assertLessEqual(max(row for row, col, text in pieces[:-1]), 22, (le["id"], n))


class FightsTest(unittest.TestCase):
    """Owner: nobody gets stuck on a fight; every fight has at least one lesson, besides its hints."""

    def test_every_fight_has_a_lesson(self):
        covered = {f for le in LESSONS for f in le.get("fights", [])}
        self.assertEqual([c.id for c in challenges.ALL if c.id not in covered], [])

    def test_a_lesson_shows_to_the_players_of_its_fights(self):
        for le in LESSONS:
            for f in le.get("fights", []):
                with self.subTest(lesson=le["id"], fight=f):
                    self.assertIn(f, challenges.BY_ID)
                    if lesson.skills_of(le):
                        self.assertIn(challenges.BY_ID[f].skill, lesson.skills_of(le))

    def test_tab_completion_knows_every_lesson(self):
        import re
        bash = (Path(__file__).parent.parent / "bashou.bash").read_text()
        words = re.search(r'^_bashou_lessons="list (.*)"$', bash, re.M).group(1).split()
        self.assertEqual(words, [le["id"] for le in LESSONS])

    def test_the_teaching_plan_names_every_lesson_and_fight(self):
        plan = (Path(__file__).parent.parent / "doc/contributing/curriculum.md").read_text()
        self.assertEqual([le["id"] for le in LESSONS if f"`{le['id']}`" not in plan], [])
        self.assertEqual([c.threat for c in challenges.ALL if c.threat not in plan], [])

    def test_meeting_a_fight_opens_its_lesson(self):
        s = state.default()
        awk = next(le for le in LESSONS if "awk_golem" in le.get("fights", []))
        self.assertFalse(lesson.unlocked(s, awk))
        s["threat"] = {"challenge": "awk_golem", "until": 0}     # it waits for you: the lesson opens
        self.assertTrue(lesson.unlocked(s, awk))
        s["threat"] = None
        self.assertFalse(lesson.unlocked(s, awk))
        s["lessons"]["met"].append("awk_golem")                  # fled or lost: it stays open
        self.assertTrue(lesson.unlocked(s, awk))

    def test_the_arena_lesson_command_is_free(self):
        from bashou import duel
        self.assertIsNone(duel.judge(challenges.BY_ID["awk_golem"], 0, "lesson"))


class UnlockTest(unittest.TestCase):
    """Owner, 2026-09-30: lessons are chained (`after`). A lesson is passed with one of its fights won,
    one of its own achievements, or 3 achievements per step of depth."""

    def test_a_new_player_starts_with_the_first_lesson(self):
        s = state.default()
        self.assertEqual([le["id"] for le in lesson.new(s, LESSONS)], ["command_line"])
        helper = BY_ID["help"]
        self.assertFalse(lesson.unlocked(s, helper))
        self.assertEqual(reader.how_to_unlock(s, helper),
                         "read “Reading a command line” (or meet the Flag Phantom in a fight)")   # an easy one
        s["commands"] = 10 ** 6                                  # counters alone open nothing now
        self.assertFalse(lesson.unlocked(s, helper))
        s["achievements"].append("exit_code")                    # no need to read command_line first
        self.assertTrue(lesson.unlocked(s, helper))

    def test_passed_by_a_fight_an_own_achievement_or_the_total(self):
        paths = BY_ID["paths"]
        n = lesson.to_pass(paths)                                # 3 per step of depth
        s = state.default()
        self.assertFalse(lesson.passed(s, paths))
        s["challenges"].append("dust_bunny")
        self.assertTrue(lesson.passed(s, paths))
        s = state.default()
        s["achievements"].append("shortcut")
        self.assertTrue(lesson.passed(s, paths))
        s = state.default()
        s["achievements"] = [a.id for a in achievements.ALL if a.id not in ("builder", "shortcut")][:n - 1]
        self.assertFalse(lesson.passed(s, paths))
        s["achievements"] = [a.id for a in achievements.ALL if a.id not in ("builder", "shortcut")][:n]
        self.assertTrue(lesson.passed(s, paths))

    def test_passed_by_its_command_once_or_three_times(self):
        """Owner: a command that worked (exit status 0) passes the lesson, once when many lessons wait
        behind it, 3 times otherwise. A failed command doesn't count."""
        for le in LESSONS:
            for _, tool, n in lesson.own(le, "tool"):
                self.assertEqual(int(n), lesson.tool_uses(le), f"{le['id']}: tool {tool} {n}")
        help_ = BY_ID["help"]
        self.assertEqual(lesson.tool_uses(help_), 1)
        s = state.default()
        progress.record(s, 1, "man ls", "2026-10-01", 12)
        self.assertFalse(lesson.passed(s, help_))
        progress.record(s, 0, "man ls", "2026-10-01", 12)
        self.assertTrue(lesson.passed(s, help_))
        self.assertIn("use man once", " ".join(reader.ways_to_pass(state.default(), help_)))

    def test_a_command_inside_a_pipe_counts_for_its_lesson(self):
        """Owner: someone who uses grep mostly inside pipes knows it too."""
        grep = BY_ID["grep"]
        s = state.default()
        for _ in range(lesson.tool_uses(grep)):
            self.assertFalse(lesson.passed(s, grep))
            progress.record(s, 0, "cat app.log | grep -i error | sort | uniq -c", "2026-10-01", 12)
        self.assertTrue(lesson.passed(s, grep))
        tools = BY_ID["text_tools"]
        for _ in range(lesson.tool_uses(tools) - lesson.tool_uses(grep)):
            progress.record(s, 0, "cat app.log | grep -i error | sort | uniq -c", "2026-10-01", 12)
        self.assertTrue(lesson.passed(s, tools))

    def test_next_step_until_mastered(self):
        s = state.default()
        heap = BY_ID["stack_heap"]
        s["lessons"]["right"] = list(BY_ID["fund_memory"]["questions"])   # fund_memory passed
        self.assertEqual(lesson.status(s, heap), "locked")
        s["challenges"].append("linker_lynx")                   # gcc_use passed: not enough for a hard one
        self.assertEqual(lesson.status(s, heap), "locked")
        s["challenges"].append("warning_wraith")                # gcc_use mastered
        self.assertEqual(lesson.status(s, heap), "next")
        self.assertEqual(reader.missing(s, heap["masters"]),
                         "beat the Leak Lurker in a fight · beat the Stack Specter in a fight")
        s["challenges"] += ["leak_lurker", "stack_specter"]
        self.assertEqual(lesson.status(s, heap), "mastered")

    def test_every_lesson_before_must_be_passed(self):
        s = state.default()
        pipes = BY_ID["pipes"]                                   # after streams, grep and fund_text
        s["achievements"].append("merge")                        # streams passed
        s["lessons"]["right"] = list(BY_ID["fund_text"]["questions"])     # fund_text passed
        self.assertFalse(lesson.unlocked(s, pipes))
        self.assertIn(f"“{BY_ID['grep']['title']}”", reader.how_to_unlock(s, pipes))
        self.assertNotIn(BY_ID["streams"]["title"], reader.how_to_unlock(s, pipes))
        s["challenges"].append("needle_gnat")
        self.assertTrue(lesson.unlocked(s, pipes))

    def test_a_lesson_of_a_skill_you_dont_learn_doesnt_block(self):
        s = state.default()
        py = BY_ID["py_start"]                                   # after scripts, loops (bash) and logic
        s["achievements"] += ["exit_code", "loop"]              # scripts, loops passed
        s["lessons"] = {"right": list(BY_ID["fund_code"]["questions"])      # fund_code and
                                 + BY_ID["fund_automation"]["questions"]}  # fund_automation passed
        s["skills"] = ["python"]                                 # logic, scripts, loops unticked: they hand
        self.assertEqual([le["id"] for le in lesson.waiting_for(s, py)], ["reading"])
        s["lessons"]["right"] += BY_ID["reading"]["questions"]   # ... over variables (loop) and reading
        self.assertTrue(lesson.unlocked(s, py))
        s["skills"] = ["python", "logic"]
        self.assertFalse(lesson.unlocked(s, py))
        s["challenges"].append("coin_wraith")
        self.assertTrue(lesson.unlocked(s, py))

    def test_a_lesson_already_opened_stays_open(self):
        s = state.default()
        s["lessons"]["opened"].append("debugger")               # opened under the old rules
        self.assertTrue(lesson.unlocked(s, BY_ID["debugger"]))

    def test_the_graph(self):
        ids = set(BY_ID)
        self.assertEqual([le["id"] for le in LESSONS if not le.get("after")], ["command_line"])
        for le in LESSONS:
            with self.subTest(lesson=le["id"]):
                self.assertNotIn("needs", le, "owner: lessons open by `after`, no counter escape")
                for before in le.get("after", []):
                    self.assertIn(before, ids)
                    self.assertLess(BY_ID[before]["order"], le["order"], "the library lists the path in order")
        depths = lesson.depths()                                 # raises on a loop
        self.assertEqual(depths["command_line"], 1)
        self.assertEqual(depths["help"], 2)

    def test_every_lesson_can_be_unlocked(self):
        s = state.default()
        s.update(achievements=[a.id for a in achievements.ALL], challenges=list(challenges.BY_ID))
        self.assertEqual([le["id"] for le in LESSONS if not lesson.unlocked(s, le)], [])

    def test_only_the_skills_you_learn(self):
        s = state.default()
        s["skills"] = ["c"]
        ids = {le["id"] for le in lesson.shown(s, LESSONS)}
        self.assertIn("stack_heap", ids)
        self.assertIn("command_line", ids)
        self.assertNotIn("pipes", ids)
        s["lessons"]["opened"].append("pipes")                  # opened before unticking bash: it stays
        self.assertIn("pipes", {le["id"] for le in lesson.shown(s, LESSONS)})

    def test_an_old_save_gets_the_missing_fields(self):
        s = {"lessons": {"read": ["paths"]}}
        self.assertEqual(lesson.progress_of(s), {"read": ["paths"], "opened": [], "page": {}, "met": [], "right": []})


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = state.DATA, state.STATE
        state.DATA = Path(self.tmp.name)
        state.STATE = state.DATA / "state.json"

    def tearDown(self):
        state.DATA, state.STATE = self.saved
        self.tmp.cleanup()

    def test_read_a_lesson_to_the_end(self):
        lib = reader.Library(LESSONS)
        self.assertEqual(lib.lessons[lib.pos]["id"], "command_line")      # the next step is selected
        lib.key("enter")
        self.assertEqual(lib.lesson["id"], "command_line")
        for _ in BY_ID["command_line"]["pages"]:
            lib.key("enter")
        self.assertTrue(lib.quiz)                                        # every lesson ends on its quiz
        while lib.quiz:
            lib.key("quit")
        self.assertIsNone(lib.lesson)
        self.assertEqual(state.load()["lessons"]["read"], ["command_line"])
        self.assertTrue(lesson.unlocked(state.load(), BY_ID["help"]))         # an easy one opens on reading
        self.assertFalse(lesson.unlocked(state.load(), BY_ID["paths"]))
        # bug report: "I finished the lesson but the next one still said after it". Say so when it's done.
        with state.locked() as s:
            s["lessons"]["opened"].append("streams")
        lib = reader.Library(LESSONS, "streams")
        for _ in BY_ID["streams"]["pages"]:
            lib.key("enter")
        while lib.quiz:                                                  # the end quiz
            lib.key("quit")
        self.assertIn("Reading isn't enough to open “Quotes”", lib.message)
        self.assertIn("practice this one first", lib.message)
        self.assertIn("earn 24 achievements in all", lib.message)
        screen = " ".join(render.strip(t) for r, c, t in lib.list_screen(100, 40))
        self.assertIn("practice this one first", screen)                # the long message isn't cut

    def test_a_lesson_already_practiced_says_practice_to_master(self):
        s = state.load()
        s["achievements"] = ["a", "b", "c", "d", "e", "f"]               # enough to pass Command line
        state.save(s)
        lib = reader.Library(LESSONS)
        lib.key("enter")
        for _ in BY_ID["command_line"]["pages"]:
            lib.key("enter")
        self.assertNotIn("Reading isn't enough", lib.message)

    def test_a_locked_lesson_says_why_in_the_list(self):
        """Bug report: players didn't understand why lessons were locked. Each locked row names the
        lesson it waits for; the selected one explains, and points to an open lesson to start with."""
        lib = reader.Library(LESSONS)
        lib.go("files")
        text = [render.strip(t) for r, c, t in lib.list_screen(100, 50)]
        self.assertTrue(any("🔒 Files: make, copy, move, delete" in t and t.rstrip().endswith("after The file tree and paths")
                            for t in text))
        info = " ".join(text)
        self.assertIn("builds on “The file tree and paths”", info)
        self.assertIn("Start with “Reading a command line”", info)
        self.assertIn("Read “The file tree and paths” to the end.", info)
        self.assertIn("Shortcut: meeting the Clutter Critter", info)

    def test_a_locked_row_fits_a_narrow_terminal(self):
        lib = reader.Library(LESSONS)
        for cols in (40, 60, 100):
            for r, c, t in lib.list_screen(cols, 50):
                if "after " in render.strip(t) and "🔒" in t:
                    self.assertLessEqual(c + render.width(render.strip(t)), cols, (cols, render.strip(t)))

    def test_enter_on_a_locked_lesson_goes_to_the_one_to_practice(self):
        lib = reader.Library(LESSONS)
        lib.go("disk")
        lib.key("enter")
        self.assertIsNone(lib.lesson)
        self.assertEqual(lib.lessons[lib.pos]["id"], "command_line")
        self.assertIn("“Disk space” isn't open yet", lib.message)
        with state.locked() as s:
            s["achievements"] = ["exit_code", "shortcut"]                 # paths passed: files is open
        lib = reader.Library(LESSONS)
        lib.go("disk")
        self.assertEqual(lesson.first_open(state.load(), BY_ID["disk"])["id"], "files")
        lib.key("enter")
        self.assertEqual(lib.lessons[lib.pos]["id"], "files")
        self.assertIsNone(lesson.first_open(state.load(), BY_ID["files"]))

    def test_the_text_list_names_what_a_lesson_waits_for(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            reader.print_list(state.default(), LESSONS)
        self.assertIn("🔒 The file tree and paths · after Help yourself · read “Help yourself", out.getvalue())

    def test_the_cursor_starts_on_the_next_step(self):
        with state.locked() as s:
            s.update(commands=600, achievements=["exit_code"])            # command_line mastered
        lib = reader.Library(LESSONS)
        self.assertEqual(lib.lessons[lib.pos]["id"], "help")
        rows = {text for r, c, text in lib.list_screen(80, 40)}
        self.assertTrue(any(reader.NEXT in t and "Help yourself" in t for t in rows))
        self.assertFalse(any(reader.NEXT in t and "Reading a command line" in t for t in rows))

    def test_a_warm_up_on_the_lessons_before_the_first_time(self):
        """Owner: a few questions on what came just before, the first time a lesson opens; Esc skips."""
        with state.locked() as s:
            s["achievements"].append("exit_code")
        lib = reader.Library(LESSONS, "help")
        self.assertTrue(lib.quiz)
        self.assertTrue({q["id"] for q in lib.quiz} <= set(BY_ID["command_line"]["recall"]))
        rows = " ".join(text for r, c, text in lib.screen(80, 24))
        self.assertIn(lib.quiz[0]["q"], rows)
        lib.key("enter")                                        # answer
        self.assertIn(lib.quiz[0]["explain"].split()[0], " ".join(t for r, c, t in lib.screen(80, 24)))
        while lib.quiz:                                         # answer (if not yet), then next
            if lib.chosen is None:
                lib.key("enter")
            lib.key("enter")
        self.assertEqual(lib.lesson["id"], "help")             # then the pages
        self.assertIn("🦉", lib.screen(80, 24)[0][2])
        lib.key("quit")
        lib.key("enter")                                        # opened before: no warm-up again
        self.assertEqual(lib.quiz, [])

    def test_the_warm_up_can_be_skipped(self):
        with state.locked() as s:
            s["achievements"].append("exit_code")
        lib = reader.Library(LESSONS, "help")
        lib.key("quit")
        self.assertEqual(lib.quiz, [])
        self.assertEqual(lib.lesson["id"], "help")

    def test_every_recall_question_exists(self):
        from bashou.adventure import quiz
        for le in LESSONS:
            self.assertTrue(le.get("recall"), le["id"])
            for qid in le["recall"]:
                with self.subTest(lesson=le["id"], question=qid):
                    self.assertIn(qid, {q["id"] for q in quiz.bank(qid.rsplit("-", 2)[0], "en")})

    def test_the_editor_pages_follow_the_setting(self):
        for editor, other in (("nano", "vi"), ("vi", "nano")):
            with state.locked() as s:
                s.setdefault("settings", {})["editor"] = editor
            ed = next(le for le in reader.Library(LESSONS).all if le["id"] == "editor")
            self.assertTrue(any(p.get("editor") == editor for p in ed["pages"]))
            self.assertFalse(any(p.get("editor") == other for p in ed["pages"]))

    def test_zsh_pages_are_for_zsh_players(self):
        """0.9.0: a page may say "shell": "zsh" (what zsh does differently): only zsh players see it."""
        import os
        from unittest import mock
        for lid in ("variables", "wildcards", "loops"):
            for lang in ("en", "fr"):
                pages = {le["id"]: le for le in lesson.load(lang)}[lid]["pages"]
                self.assertTrue(any(p.get("shell") == "zsh" for p in pages), (lid, lang))
        for shell, shown in (("zsh", True), ("bash", False)):
            with mock.patch.dict(os.environ, {"BASHOU_SHELL": shell}):
                le = next(le for le in reader.Library(LESSONS).all if le["id"] == "wildcards")
            self.assertEqual(any(p.get("shell") == "zsh" for p in le["pages"]), shown, shell)
        self.assertEqual(reader.for_shell([BY_ID["loops"]], "bash")[0]["pages"],
                         [p for p in BY_ID["loops"]["pages"] if p.get("shell", "bash") == "bash"])

    def test_leaving_keeps_the_page(self):
        lib = reader.Library(LESSONS, "command_line")
        lib.key("right")
        lib.key("right")
        lib.key("quit")
        self.assertIsNone(lib.lesson)
        lib.key("enter")
        self.assertEqual(lib.page, 2)
        self.assertEqual(state.load()["lessons"]["read"], [])

    def test_french_punctuation_stays_on_its_line(self):
        lines = reader.text_lines(["mot " * 17 + "fin : la suite"], 72)
        self.assertFalse(any(line.startswith(":") for line in lines))

    def test_a_bullet_starting_with_a_question_mark_stays_a_bullet(self):
        """The French no-break space turned "- ? is one character" into a line starting with "-"."""
        self.assertEqual(reader.text_lines(["- ? is exactly one character."], 72), ["• ? is exactly one character."])

    def test_text_never_covers_the_owl_on_a_page_without_a_drawing(self):
        """disk page 3 had no scheme: its text was drawn over the owl ("trims the#####")."""
        le = {"id": "t", "title": "T", "pages": [{"text": ["word " * 40]}]}
        pieces = reader.page_screen(le, 0, 80, 24)
        owl = [(r, c) for r, c, t in pieces if "▀" in t or "▄" in t]
        text = [(r, c, t) for r, c, t in pieces if "word" in t]
        for r, c, t in text:
            for orow, ocol in owl:
                self.assertFalse(r == orow and c + len(t) > ocol, (r, t))

    def test_list_screen_draws(self):
        lib = reader.Library(LESSONS)
        text = "".join(t for r, c, t in lib.list_screen(80, 24))
        self.assertIn("Reading a command line", text)
        self.assertIn("🔒", text)



class BashZshLessonTest(unittest.TestCase):
    """0.9.0 (owner): a lesson on where zsh and bash differ, with its fights, an owl lesson and its chest,
    and questions (fight-comes-with-lesson)."""

    def test_the_library_lesson(self):
        le = BY_ID["bash_zsh"]
        self.assertTrue({"variables", "wildcards"} <= set(le["after"]))
        self.assertIn("bash_zsh", {x["id"] for x in lesson.load("fr")})
        self.assertTrue(le["fights"])
        for fid in le["fights"]:
            ch = challenges.BY_ID[fid]
            self.assertEqual(ch.skill, "bash")
            self.assertGreaterEqual(len(ch.hints), 2)
        self.assertTrue(le["recall"])
        text = " ".join(" ".join(p.get("text", [])) for p in le["pages"])
        for word in ("zsh", "split", "#!/usr/bin/env bash", "[1]"):
            self.assertIn(word, text)

    def test_the_owl_lesson_and_its_chest(self):
        from bashou.adventure import lessons as owl
        le = owl.BY_ID["bash_zsh"]
        self.assertIn("bash", le["topics"])
        self.assertTrue([t for t in challenges.TRIALS if le["tool"] in t.tools and t.available()])

    def test_adventure_questions(self):
        from bashou.adventure import quiz
        for lang in ("en", "fr"):
            about = [q for q in quiz.bank("bash", lang) if "zsh" in json.dumps(q, ensure_ascii=False)]
            self.assertGreaterEqual(len(about), 3, lang)


if __name__ == "__main__":
    unittest.main()
