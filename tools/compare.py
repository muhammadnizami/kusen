#!/usr/bin/env python3
"""Compares a probe run on real Windows with a run on our system, and writes a report.

Specification: FSD 001 in kusen-docs. Exit code 0 = pass, 1 = fail.
"""
import argparse
import datetime
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAME = json.loads((ROOT / "branding" / "branding.json").read_text(encoding="utf-8"))["name"]

SAME = "same"
DIFFERENT = "DIFFERENT"
KNOWN = "known difference"
FIXED = "NOW MATCHES, remove it from the known differences"
CHANGED = "CHANGED, no longer the answer listed in the known differences"
NO_OURS = "MISSING on " + NAME
NO_WINDOWS = "MISSING on Windows"
UNEXPLAINED = "NO EXPLANATION in cases.json"
NOT_RUN = "NOT RUN on either system"
PASSING = (SAME, KNOWN)

LABELS = {
    "system": "System", "version": "Windows version that programs see",
    "probe": "Test program (SHA-256)", "kernel": "Kernel", "wine": "Wine",
}
ERRORS = {
    2: "file not found", 3: "folder not found", 5: "access denied",
    18: "no more files", 32: "in use by another program", 80: "file exists",
    87: "invalid value", 123: "invalid name", 126: "library not found",
    127: "function not found", 145: "folder not empty", 183: "already exists",
    203: "variable not found", 487: "invalid address", 1113: "invalid text",
}


def read_results(path):
    """Returns the '# name = value' details and the 'case = value' results."""
    details, results = {}, {}
    lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        if line.startswith("#"):
            name, _, value = line[1:].partition(" = ")
            details[name.strip()] = value.strip()
        elif line.strip():
            case, separator, value = line.partition(" = ")
            if not separator or case in results:
                raise ValueError("%s, line %d: not a new result: %r" % (path, number, line))
            results[case] = value
    return details, results


def judge(windows, ours, explained, known):
    """Gives every case exactly one result."""
    verdicts = {}
    for case in dict.fromkeys([*explained, *windows, *ours, *known]):
        if case not in explained:
            verdicts[case] = UNEXPLAINED
        elif case not in windows and case not in ours:
            verdicts[case] = NOT_RUN
        elif case not in windows:
            verdicts[case] = NO_WINDOWS
        elif case not in ours:
            verdicts[case] = NO_OURS
        elif windows[case] == ours[case]:
            verdicts[case] = FIXED if case in known else SAME
        elif case not in known:
            verdicts[case] = DIFFERENT
        else:
            verdicts[case] = KNOWN if ours[case] == known[case]["answer"] else CHANGED
    return verdicts


def find_problems(windows_details, our_details, verdicts):
    """Returns the reasons to fail, as sentences. No reasons means a pass."""
    problems = []
    for name, details in (("Windows", windows_details), (NAME, our_details)):
        # An exit code alone is not enough: Linux keeps only its last byte.
        if "finished" not in details:
            problems.append("The test program did not reach its end on %s." % name)
    if windows_details.get("probe") != our_details.get("probe"):
        problems.append("The two systems did not run the same program file.")
    failing = sum(verdict not in PASSING for verdict in verdicts.values())
    if failing or not verdicts:
        problems.append("Cases that need attention: %d." % failing)
    return problems


def show(value):
    if value is None:
        return "*nothing*"
    match = re.search(r"error (\d+)$", value)
    meaning = ERRORS.get(int(match.group(1))) if match else None
    shown = "`%s`" % value.replace("|", "\\|") if value else "*empty*"
    return "%s (%s)" % (shown, meaning) if meaning else shown


def table(header, rows):
    lines = ["| %s |" % " | ".join(header), "|%s" % ("---|" * len(header))]
    return lines + ["| %s |" % " | ".join(row) for row in rows]


def write_report(windows, ours, details, explained, known, verdicts, problems, source, screenshot):
    header = ("What was tried", "Windows", NAME, "Result")

    def row(case, result):
        return [explained.get(case, case), show(windows.get(case)), show(ours.get(case)), result]

    same, listed = (sum(v == kind for v in verdicts.values()) for kind in (SAME, KNOWN))
    different = [case for case, verdict in verdicts.items() if verdict != SAME]
    lines = [
        "# Comparison report: Windows and " + NAME, "",
        "**%s.** %d of %d cases behave the same. Known differences: %d. %s"
        % ("FAIL" if problems else "PASS", same, len(verdicts), listed, " ".join(problems)), "",
        "One test program ran on both systems. It tries small things that Windows programs do, "
        "such as opening a file that does not exist, and writes down what happened. "
        "Windows is always taken to be right.", "",
        source, "",
        *table(("", "Windows", NAME), details), "",
        "## Differences", "",
    ]
    if different:
        lines += table(header, [
            row(case, verdicts[case] + (". " + known[case]["reason"] if case in known else ""))
            for case in different])
    else:
        lines.append("None.")
    if screenshot:
        lines += ["", "## Screenshot", "", "The %s virtual machine at the end of the run:" % NAME, "",
                  "![Screen of the %s virtual machine](%s)" % (NAME, screenshot)]
    lines += ["", "## All cases", "",
              *table(header, [row(case, SAME if verdict == SAME else "see Differences")
                              for case, verdict in verdicts.items()])]
    return "\n".join(lines) + "\n"


def main():
    folder = ROOT / "tests" / "conformance"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--windows", required=True, help="results from real Windows")
    parser.add_argument("--ours", required=True, help="results from our system")
    parser.add_argument("--report", required=True, help="Markdown report to write")
    parser.add_argument("--cases", default=folder / "cases.json")
    parser.add_argument("--known", default=folder / "known-differences.json")
    parser.add_argument("--screenshot", help="picture to show in the report")
    parser.add_argument("--commit", default="unknown", help="commit that was tested")
    parser.add_argument("--run", help="web address of the run")
    args = parser.parse_args()

    explained = json.loads(pathlib.Path(args.cases).read_text(encoding="utf-8"))
    known = json.loads(pathlib.Path(args.known).read_text(encoding="utf-8"))
    windows_details, windows = read_results(args.windows)
    our_details, ours = read_results(args.ours)
    verdicts = judge(windows, ours, explained, known)
    problems = find_problems(windows_details, our_details, verdicts)

    names = [n for n in dict.fromkeys([*windows_details, *our_details]) if n != "finished"]
    details = [[LABELS.get(n, n), windows_details.get(n, ""), our_details.get(n, "")] for n in names]
    source = "Compared on %s. Commit: `%s`.%s" % (
        datetime.datetime.now(datetime.timezone.utc).strftime("%d %B %Y at %H:%M UTC"),
        args.commit, " [The run on GitHub](%s)." % args.run if args.run else "")
    pathlib.Path(args.report).write_text(
        write_report(windows, ours, details, explained, known, verdicts, problems, source, args.screenshot),
        encoding="utf-8")

    for case, verdict in verdicts.items():
        if verdict != SAME:
            print("%s: %s\n    Windows: %s\n    %s: %s" % (case, verdict, windows.get(case), NAME, ours.get(case)))
    print("compare: %s, %d cases. %s" % ("FAIL" if problems else "PASS", len(verdicts), " ".join(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
