"""Tests for compare.py. The numbers refer to the checks in FSD 001."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

import compare

EXPLAINED = {"a.one": "First thing", "a.two": "Second thing"}
RESULTS = {"a.one": "ok", "a.two": "error 2"}


class Judge(unittest.TestCase):
    def check(self, expected, passes, windows=RESULTS, kusen=RESULTS, explained=EXPLAINED, known=()):
        verdicts = compare.judge(windows, kusen, explained, dict(known))
        self.assertEqual(verdicts["a.two"], expected)
        self.assertEqual(compare.passed(verdicts), passes)

    def test_same(self):
        self.check(compare.SAME, True)

    def test_c2_changed_value_fails(self):
        self.check(compare.DIFFERENT, False, kusen={**RESULTS, "a.two": "error 3"})

    def test_c3_missing_and_empty_results_fail(self):
        self.check(compare.NO_KUSEN, False, kusen={"a.one": "ok"})
        self.check(compare.NO_WINDOWS, False, windows={"a.one": "ok"})
        self.check(compare.NOT_RUN, False, windows={}, kusen={})
        self.assertFalse(compare.passed({}))

    def test_known_difference_passes(self):
        self.check(compare.KNOWN, True, kusen={**RESULTS, "a.two": "error 3"}, known={"a.two": "why"})

    def test_c4_known_difference_that_matches_fails(self):
        self.check(compare.FIXED, False, known={"a.two": "why"})

    def test_c5_unexplained_case_fails(self):
        self.check(compare.UNEXPLAINED, False, explained={"a.one": "First thing"})


class CommandLine(unittest.TestCase):
    def run_compare(self, windows, kusen):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            files = {"w.txt": windows, "k.txt": kusen, "c.json": json.dumps(EXPLAINED), "n.json": "{}"}
            for name, content in files.items():
                (folder / name).write_text(content, encoding="utf-8")
            done = subprocess.run(
                [sys.executable, compare.__file__, "--windows", "w.txt", "--kusen", "k.txt", "--cases", "c.json",
                 "--known", "n.json", "--report", "r.md", "--screenshot", "screen.png"],
                cwd=str(folder), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            report = folder / "r.md"
            return done, report.read_text(encoding="utf-8") if report.exists() else ""

    def test_report_explains_a_difference(self):
        done, report = self.run_compare("# version = 10\na.one = ok\na.two = error 2\n",
                                        "# version = 10\na.one = ok\na.two = error 32\n")
        self.assertEqual(done.returncode, 1)
        for text in ("**FAIL.** 1 of 2", "Second thing", "`error 2` (file not found)",
                     "`error 32` (in use by another program)", "screen.png"):
            self.assertIn(text, report)

    def test_pass_and_broken_file(self):
        good = "a.one = ok\na.two = error 2\n"
        self.assertEqual(self.run_compare(good, good)[0].returncode, 0)
        self.assertNotEqual(self.run_compare(good, good + "a.one = ok\n")[0].returncode, 0)
        self.assertNotEqual(self.run_compare(good, "")[0].returncode, 0)

    def test_c1_different_program_files_fail(self):
        good = "a.one = ok\na.two = error 2\n"
        self.assertEqual(self.run_compare("# probe = 1\n" + good, "# probe = 1\n" + good)[0].returncode, 0)
        self.assertEqual(self.run_compare("# probe = 1\n" + good, "# probe = 2\n" + good)[0].returncode, 1)


class CaseList(unittest.TestCase):
    def test_every_case_in_the_probe_is_explained(self):
        folder = pathlib.Path(compare.__file__).resolve().parent.parent / "tests" / "conformance"
        source = (folder / "src" / "cases.rs").read_text(encoding="utf-8")
        import re
        in_probe = set(re.findall(r'"((?:path|file|string|time|number|memory|module|environment)\.[a-z0-9_]+)"', source))
        self.assertEqual(in_probe, set(json.loads((folder / "cases.json").read_text(encoding="utf-8"))))


if __name__ == "__main__":
    unittest.main()
