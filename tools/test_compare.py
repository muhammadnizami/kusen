"""Tests for compare.py. The numbers refer to the checks in FSD 001."""
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import compare

EXPLAINED = {"a.one": "First thing", "a.two": "Second thing"}
RESULTS = {"a.one": "ok", "a.two": "error 2"}
KNOWN = {"a.two": {"answer": "error 3", "reason": "Not built yet."}}
GOOD = "# probe = 1\na.one = ok\na.two = error 2\n# finished\n"


class Judge(unittest.TestCase):
    def check(self, expected, passes, windows=RESULTS, ours=RESULTS, explained=EXPLAINED, known=None):
        verdicts = compare.judge(windows, ours, explained, known or {})
        self.assertEqual(verdicts["a.two"], expected)
        self.assertEqual(not compare.find_problems({"finished": ""}, {"finished": ""}, verdicts), passes)

    def test_same(self):
        self.check(compare.SAME, True)

    def test_c2_changed_value_fails(self):
        self.check(compare.DIFFERENT, False, ours={**RESULTS, "a.two": "error 3"})

    def test_c3_missing_results_fail(self):
        self.check(compare.NO_OURS, False, ours={"a.one": "ok"})
        self.check(compare.NO_WINDOWS, False, windows={"a.one": "ok"})
        self.check(compare.NOT_RUN, False, windows={}, ours={})

    def test_known_difference_passes(self):
        self.check(compare.KNOWN, True, ours={**RESULTS, "a.two": "error 3"}, known=KNOWN)

    def test_c4_known_difference_that_matches_fails(self):
        self.check(compare.FIXED, False, known=KNOWN)

    def test_c4_known_difference_with_another_answer_fails(self):
        self.check(compare.CHANGED, False, ours={**RESULTS, "a.two": "error 5"}, known=KNOWN)

    def test_known_difference_that_is_missing_fails(self):
        self.check(compare.NO_OURS, False, ours={"a.one": "ok"}, known=KNOWN)

    def test_c5_unexplained_case_fails(self):
        self.check(compare.UNEXPLAINED, False, explained={"a.one": "First thing"})


class CommandLine(unittest.TestCase):
    def run_compare(self, windows, ours):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            files = {"w.txt": windows, "o.txt": ours, "c.json": json.dumps(EXPLAINED), "n.json": "{}"}
            for name, content in files.items():
                (folder / name).write_text(content, encoding="utf-8")
            done = subprocess.run(
                [sys.executable, compare.__file__, "--windows", "w.txt", "--ours", "o.txt", "--cases", "c.json",
                 "--known", "n.json", "--report", "r.md", "--screenshot", "screen.png"],
                cwd=str(folder), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            report = folder / "r.md"
            return done.returncode, report.read_text(encoding="utf-8") if report.exists() else ""

    def assertFails(self, ours, reason):
        code, report = self.run_compare(GOOD, ours)
        self.assertEqual(code, 1)
        self.assertIn("**FAIL.**", report)
        self.assertIn(reason, report)

    def test_pass(self):
        code, report = self.run_compare(GOOD, GOOD)
        self.assertEqual(code, 0)
        self.assertIn("**PASS.** 2 of 2", report)

    def test_report_explains_a_difference(self):
        code, report = self.run_compare(GOOD, GOOD.replace("error 2", "error 32"))
        self.assertEqual(code, 1)
        for text in ("**FAIL.** 1 of 2", "Second thing", "`error 2` (file not found)",
                     "`error 32` (in use by another program)", "screen.png"):
            self.assertIn(text, report)

    def test_c1_different_program_files_fail(self):
        self.assertFails(GOOD.replace("probe = 1", "probe = 2"), "same program file")

    def test_program_that_stopped_early_fails(self):
        self.assertFails(GOOD.replace("# finished\n", ""), "did not reach its end on " + compare.NAME)

    def test_c3_empty_file_fails(self):
        self.assertFails("", "Cases that need attention: 2.")

    def test_repeated_case_fails(self):
        self.assertNotEqual(self.run_compare(GOOD, GOOD + "a.one = ok\n")[0], 0)


class CaseList(unittest.TestCase):
    folder = compare.ROOT / "tests" / "conformance"

    def test_every_case_in_the_probe_is_explained(self):
        source = (self.folder / "src" / "cases.rs").read_text(encoding="utf-8")
        groups = "path|file|string|time|number|memory|module|environment"
        in_probe = set(re.findall(r'"((?:%s)\.[a-z0-9_]+)"' % groups, source))
        self.assertEqual(in_probe, set(json.loads((self.folder / "cases.json").read_text(encoding="utf-8"))))

    def test_known_differences_have_an_answer_and_a_reason(self):
        known = json.loads((self.folder / "known-differences.json").read_text(encoding="utf-8"))
        for case, entry in known.items():
            self.assertEqual(sorted(entry), ["answer", "reason"], case)
            self.assertIn("/issues/", entry["reason"], case + " has no link to its work item")


if __name__ == "__main__":
    unittest.main()
