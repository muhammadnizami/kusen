"""Tests for compare.py. The numbers refer to the checks in FSD 001."""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

import compare

EXPLAINED = {"a.one": "First thing", "a.two": "Use / instead of \\, and *more*"}
RESULTS = {"a.one": "ok", "a.two": "error 2"}
KNOWN = {"a.two": {"windows": "error 2", "ours": "error 3", "reason": "Not built yet. [1](https://x.test/issues/1)"}}
WINDOWS = "# system = Windows 11\n# version = 10\n# probe = 1\na.one = ok\na.two = error 2\n# finished\n"
OURS = compare.NAME + " test image"
GOOD = WINDOWS.replace("Windows 11", OURS + "\n# kernel = K\n# wine = W\n# network = none")
DETAILS = {"version": "10", "probe": "1", "finished": ""}
OUR_DETAILS = {"system": OURS, "kernel": "K", "wine": "W", "network": "none", **DETAILS}


class Judge(unittest.TestCase):
    def check(self, expected, passes, windows=RESULTS, ours=RESULTS, explained=EXPLAINED, known=None):
        verdicts = compare.judge(windows, ours, explained, known or {})
        self.assertEqual(verdicts["a.two"], expected)
        problems = compare.find_problems({"system": "Windows 11", **DETAILS}, OUR_DETAILS, verdicts)
        self.assertEqual(not problems, passes)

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
        self.check(compare.CHANGED, False, windows={**RESULTS, "a.two": "error 5"},
                   ours={**RESULTS, "a.two": "error 3"}, known=KNOWN)

    def test_c4_known_difference_without_a_reason_fails(self):
        for entry in ({**KNOWN["a.two"], "reason": " "}, {**KNOWN["a.two"], "reason": "No link."}, {"windows": "error 2", "ours": "error 3"}):
            self.check(compare.NO_REASON, False, ours={**RESULTS, "a.two": "error 3"}, known={"a.two": entry})

    def test_known_difference_that_is_missing_fails(self):
        self.check(compare.NO_OURS, False, ours={"a.one": "ok"}, known=KNOWN)

    def test_c5_unexplained_case_fails(self):
        self.check(compare.UNEXPLAINED, False, explained={"a.one": "First thing"})
        self.check(compare.UNEXPLAINED, False, explained={**EXPLAINED, "a.two": " "})
        self.check(compare.UNEXPLAINED, False, explained={**EXPLAINED, "a.two": "Too short"})


class CommandLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.report = self.folder / "report" / "README.md"

    def write(self, name, content):
        (self.folder / name).write_bytes(content.encode("utf-8", "surrogateescape"))

    def compare(self, windows, ours, known=None, explained=None, more=()):
        """Returns the exit code, the report and what was printed."""
        self.write("windows.txt", windows)
        self.write("ours.txt", ours)
        self.write("cases.json", json.dumps(EXPLAINED if explained is None else explained))
        self.write("known.json", json.dumps(known or {}))
        done = subprocess.run(
            [sys.executable, compare.__file__, "--windows", "windows.txt", "--ours", "ours.txt",
             "--cases", "cases.json", "--known", "known.json", "--report", "report/README.md",
             "--summary", "summary.md", "--commit", "abc", "--run", "https://x.test/1", *more],
            cwd=str(self.folder), env={**os.environ, "PYTHONIOENCODING": "ascii"},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        report = self.report.read_text(encoding="utf-8") if self.report.exists() else ""
        return done.returncode, report, done.stdout.decode()

    def assertFails(self, windows, ours, *reasons):
        code, report, printed = self.compare(windows, ours)
        self.assertEqual(code, 1, printed)
        for text in ("**FAIL.**", *reasons):
            self.assertIn(text, report)

    def test_pass(self):
        code, report, _ = self.compare(WINDOWS, GOOD)
        self.assertEqual(code, 0)
        self.assertIn("**PASS.** 2 of 2", report)

    def test_report_says_which_programs_it_is_about(self):
        for text in (self.compare(WINDOWS, GOOD, more=("--about", "32-bit programs"))[1], (self.folder / "summary.md").read_text(encoding="utf-8")):
            self.assertIn("# Comparison report: Windows and %s, 32-bit programs\n" % compare.NAME, text)

    def test_every_error_in_the_list_of_differences_is_explained(self):
        for name in ("known-differences.json", "known-differences-32-bit.json"):
            text = (compare.ROOT / "tests" / "conformance" / name).read_text(encoding="utf-8")
            self.assertEqual([number for number in re.findall(r'"error (\d+)"', text) if int(number) not in compare.ERRORS], [], name)

    def test_c6_report_explains_a_difference(self):
        self.assertFails(WINDOWS, GOOD.replace("error 2", "error 32"), "1 of 2", "`a.two`",
                         r"Use / instead of \\, and \*more\*", "`error 2` (file not found)",
                         "`error 32` (in use by another program)")

    def test_c6_report_links_the_complete_output_of_both_systems(self):
        report = self.compare(WINDOWS, GOOD)[1]
        for name, output in (("Windows", WINDOWS), (compare.NAME, GOOD)):
            link = report.partition("[%s](" % name)[2].partition(")")[0]
            self.assertEqual((self.report.parent / link).read_bytes().decode(), output)

    def test_results_of_an_earlier_run_do_not_count(self):
        self.assertEqual(self.compare(WINDOWS, GOOD)[0], 0)
        self.assertFails(WINDOWS, GOOD.replace("error 2", "error 3"), "1 of 2")
        self.assertIn("error 3", (self.report.parent / "ours.txt").read_text(encoding="utf-8"))
        (self.folder / "ours.txt").unlink()
        done = subprocess.run([sys.executable, compare.__file__, "--windows", "windows.txt", "--ours", "ours.txt",
                               "--report", "report/README.md"], cwd=str(self.folder), stderr=subprocess.DEVNULL)
        self.assertEqual((done.returncode, self.report.exists()), (1, False))

    def test_summary_keeps_what_was_there_and_says_where_the_full_report_is(self):
        for ours in (GOOD, GOOD.replace("error 2", "error 3")):
            self.write("summary.md", "before\n")
            self.compare(WINDOWS, ours)
            summary = (self.folder / "summary.md").read_text(encoding="utf-8")
            self.assertTrue(summary.startswith("before\n# Comparison"))
            self.assertIn("in the file `comparison`", summary)
            self.assertNotIn(".txt)", summary)

    def test_c1_different_program_files_fail(self):
        self.assertFails(WINDOWS, GOOD.replace("probe = 1", "probe = 2"), "same program file")

    def test_results_must_say_where_they_come_from(self):
        for line, label in (("# probe = 1\n", "Test program"), ("# version = 10\n", "Windows version")):
            self.assertFails(WINDOWS.replace(line, ""), GOOD.replace(line, ""), "from Windows do not say: " + label)
        for line, label in (("# system = %s\n" % OURS, "System"), ("# kernel = K\n", "Kernel"), ("# wine = W\n", "Wine")):
            self.assertFails(WINDOWS, GOOD.replace(line, ""), "do not say: " + label)

    def test_c8_results_from_the_wrong_system_fail(self):
        self.assertFails(GOOD, GOOD, "The results given as Windows come from another system: %s." % OURS)
        for system in ("Windows 11", "Debian GNU/Linux 13 (trixie)", "Not " + OURS, compare.NAME + "ish"):
            self.assertFails(WINDOWS, GOOD.replace(OURS, system),
                             "The results given as %s come from another system: %s." % (compare.NAME, system))

    def test_c8_network_connection_fails(self):
        for line in ("# network = eth0\n", ""):
            self.assertFails(WINDOWS, GOOD.replace("# network = none\n", line), "had a network connection")

    def test_program_that_stopped_early_fails(self):
        self.assertFails(WINDOWS, GOOD.replace("# finished\n", ""), "did not reach its end on " + compare.NAME)
        self.assertFails(WINDOWS.replace("# finished\n", ""), GOOD, "did not reach its end on Windows")

    def test_no_cases_at_all_fail(self):
        code, report, _ = self.compare("", "", explained={})
        self.assertEqual(code, 1)
        self.assertIn("There are no cases.", report)

    def test_c4_and_c5_report_says_why(self):
        other = GOOD.replace("error 2", "error 3")
        for ours, known, explained, reason in (
                (GOOD, KNOWN, EXPLAINED, compare.FIXED), (GOOD.replace("error 2", "error 5"), KNOWN, EXPLAINED, compare.CHANGED),
                (other, {"a.two": {**KNOWN["a.two"], "reason": " "}}, EXPLAINED, compare.NO_REASON),
                (GOOD, {}, {"a.one": "First thing"}, compare.UNEXPLAINED)):
            code, report, printed = self.compare(WINDOWS, ours, known, explained)
            self.assertEqual(code, 1)
            differences = report.partition("## Differences")[2].partition("## All cases")[0]
            row, = [line for line in differences.splitlines() if "`a.two`" in line]
            self.assertIn(reason, row)
            self.assertIn("a.two: " + reason, printed)

    def test_c6_report_has_all_its_parts_in_order(self):
        code, report, _ = self.compare(WINDOWS, GOOD.replace("error 2", "error 3"), KNOWN)
        self.assertEqual(code, 0)
        head, _, rest = report.partition("## Differences")
        differences, _, cases = rest.partition("## All cases")
        self.assertIn("| System | Windows 11 | %s |" % OURS, head)
        self.assertIn("| Windows version that programs see | 10 | 10 |", head)
        self.assertIn("| Kernel |  | K |", head)
        self.assertIn("| Wine |  | W |", head)
        self.assertRegex(head, r"Compared on \d\d \w+ \d{4} at \d\d:\d\d UTC\. Commit: `abc`\. \[The run on GitHub\]\(https://x\.test/1\)")
        self.assertIn("known difference. Not built yet.", differences)
        self.assertNotIn("`a.one`", differences)
        self.assertRegex(cases, r"`a\.one` \| First thing \| `ok` \| `ok` \| same")
        self.assertRegex(cases, r"`a\.two`.*see Differences")

    def test_c3_empty_file_fails(self):
        self.assertFails(WINDOWS, "", "Cases that need attention: 2.")
        self.assertFails("", "", "Cases that need attention: 2.")

    def test_damaged_results_fail_with_a_report(self):
        self.assertFails(WINDOWS, GOOD + "a.one = ok\n", "Line 10 from %s repeats `a.one`." % compare.NAME)
        for line in ("#", "# kern", "#nonsense", "# = 1"):
            self.assertFails(WINDOWS, GOOD + line + "\n", "Line 10 from %s is not a result." % compare.NAME)
        self.assertFails(WINDOWS, GOOD + "nonsense\n", "Line 10 from %s is not a result." % compare.NAME)

    def test_empty_or_garbled_answers_fail(self):
        for value in ("", " ", "?", "\udcff?"):
            for line, label in (("kernel = K", "Kernel"), ("wine = W", "Wine"), ("version = 10", "Windows version")):
                self.assertFails(WINDOWS, GOOD.replace(line, line.split("=")[0] + "= " + value), "do not say: " + label)
        self.assertFails(WINDOWS.replace("error 2", ""), GOOD.replace("error 2", ""), "Line 5 from Windows has no answer.")
        self.assertFails(WINDOWS.replace("error 2", "x\udcff"), GOOD.replace("error 2", "x\udcff"),
                         "Line 5 from Windows has damaged characters.")

    def test_lines_after_the_end_fail(self):
        self.assertFails("# finished\n" + WINDOWS.replace("# finished\n", ""), GOOD, "after the end on Windows")
        self.assertFails(WINDOWS + "# extra = 1\n", GOOD, "after the end on Windows")
        self.assertFails(WINDOWS, GOOD + "# extra = 1\n", "after the end on " + compare.NAME)

    def test_empty_entries_in_the_lists_fail_with_a_report(self):
        for known, explained, reason in (({"a.two": {**KNOWN["a.two"], "reason": None}}, None, compare.NO_REASON),
                                         ({}, {**EXPLAINED, "a.two": None}, compare.UNEXPLAINED)):
            code, report, _ = self.compare(WINDOWS, GOOD.replace("error 2", "error 3"), known, explained)
            self.assertEqual(code, 1)
            self.assertIn(reason, report)

    def test_invisible_characters_count(self):
        for hidden in ("\f", "\r", "\x1c", "\u2028", "\u00a0", " "):
            self.assertFails(WINDOWS, GOOD.replace("error 2", "error 2" + hidden), "1 of 2")
        self.assertFails(WINDOWS, GOOD.replace("error 2", "error 2 "), "(with a space at its start or end)")

    def test_different_damaged_bytes_are_not_the_same(self):
        self.assertFails(WINDOWS.replace("error 2", "\udcff"), GOOD.replace("error 2", "\udcfe"), "1 of 2", r"`\udcfe`")

    def test_no_old_report_is_left_after_an_error(self):
        self.report.parent.mkdir()
        self.report.write_text("**PASS.**", encoding="utf-8")
        self.write("cases.json", "{")
        subprocess.run([sys.executable, compare.__file__, "--windows", "none", "--ours", "none",
                        "--report", "report/README.md"],
                       cwd=str(self.folder), stderr=subprocess.DEVNULL)
        self.assertFalse(self.report.exists())

    def test_answers_the_console_cannot_print(self):
        known = {"a.two": {"windows": "\u0131", "ours": "\u01c4", "reason": "Letters. /issues/1"}}
        code, report, printed = self.compare(WINDOWS.replace("error 2", "\u0131"), GOOD.replace("error 2", "\u01c4"), known)
        self.assertEqual(code, 0, printed)
        self.assertIn("`\u0131`", report)


class CaseList(unittest.TestCase):
    folder = compare.ROOT / "tests" / "conformance"

    def test_every_case_in_the_probe_is_explained(self):
        source = "".join(path.read_text(encoding="utf-8") for path in (self.folder / "src").glob("*.rs"))
        groups = "path|file|string|time|number|memory|module|environment|mouse|start|icon|window|process"
        in_probe = set(re.findall(r'"((?:%s)\.[a-z0-9_]+)"' % groups, source))
        explained = json.loads((self.folder / "cases.json").read_text(encoding="utf-8"))
        self.assertEqual(in_probe, set(explained))
        self.assertEqual([case for case, text in explained.items() if len(text) < 10], [])

    def test_c9_the_run_checks_that_the_probe_does_not_judge(self):
        # Only a real run shows what the probe writes, so the check itself is in the workflow.
        workflow = (compare.ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertIn("grep -iwE 'pass|passed|fail|failed' out/results.txt", workflow)

    def test_r9_no_other_test_can_keep_the_comparison_from_running(self):
        workflow = (compare.ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        jobs = {job.partition(":")[0]: job for job in re.split(r"(?m)^  (?=\w+:$)", workflow.partition("\njobs:\n")[2])}
        self.assertEqual(re.findall(r"needs: (.*)", jobs["compare"]), ["[windows, wine]"])
        for name in ("windows", "wine"):
            self.assertNotIn("needs:", jobs[name])
            self.assertNotIn("cargo test", jobs[name])
        before = re.findall(r"- name: (.*)", jobs["compare"].partition("- name: Compare with Windows")[0])
        self.assertEqual(before, ["Install the build tools", "Build the test image", "Run the probe in the virtual machine"])

    def test_known_differences_are_complete(self):
        known = json.loads((self.folder / "known-differences.json").read_text(encoding="utf-8"))
        for case, entry in known.items():
            self.assertEqual(sorted(entry), ["ours", "reason", "windows"], case)
            self.assertIn("/issues/", entry["reason"], case + " has no link to its work item")


if __name__ == "__main__":
    unittest.main()
