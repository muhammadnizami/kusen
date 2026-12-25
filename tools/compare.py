#!/usr/bin/env python3
"""Compares a probe run on real Windows with a run on Kusen and writes a report.

Specification: FSD 001 in kusen-docs. Exit code 0 = pass, 1 = fail.
"""
import argparse
import datetime
import json
import pathlib
import re
import sys

SAME = "same"
DIFFERENT = "DIFFERENT"
KNOWN = "known difference"
FIXED = "NOW MATCHES, remove it from the known differences"
NO_KUSEN = "MISSING on Kusen"
NO_WINDOWS = "MISSING on Windows"
UNEXPLAINED = "NO EXPLANATION in cases.json"
NOT_RUN = "NOT RUN on either system"
PASSING = (SAME, KNOWN)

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


def judge(windows, kusen, explained, known):
    """Gives every case exactly one result."""
    verdicts = {}
    for case in dict.fromkeys([*explained, *windows, *kusen, *known]):
        if case not in explained:
            verdicts[case] = UNEXPLAINED
        elif case not in windows and case not in kusen:
            verdicts[case] = NOT_RUN
        elif case not in windows:
            verdicts[case] = NO_WINDOWS
        elif case not in kusen:
            verdicts[case] = NO_KUSEN
        elif windows[case] == kusen[case]:
            verdicts[case] = FIXED if case in known else SAME
        else:
            verdicts[case] = KNOWN if case in known else DIFFERENT
    return verdicts


def passed(verdicts):
    return bool(verdicts) and all(v in PASSING for v in verdicts.values())


def show(value):
    if value is None:
        return "*nothing*"
    match = re.search(r"error (\d+)$", value)
    meaning = ERRORS.get(int(match.group(1))) if match else None
    shown = "`%s`" % value.replace("|", "\\|") if value else "*empty*"
    return "%s (%s)" % (shown, meaning) if meaning else shown


def table(rows, header):
    lines = ["| %s |" % " | ".join(header), "|%s" % ("---|" * len(header))]
    return lines + ["| %s |" % " | ".join(row) for row in rows]


def write_report(windows, kusen, details, explained, known, verdicts, screenshot):
    counts = [sum(v == kind for v in verdicts.values()) for kind in (SAME, KNOWN)]
    failing = len(verdicts) - sum(counts)
    row = lambda case: [explained.get(case, case), show(windows.get(case)), show(kusen.get(case))]
    lines = [
        "# Comparison report: Windows and Kusen", "",
        "**%s.** %d of %d cases behave the same. Known differences: %d. Cases that need attention: %d."
        % ("PASS" if passed(verdicts) else "FAIL", counts[0], len(verdicts), counts[1], failing), "",
        "One test program ran on both systems. It tries small things that Windows programs do, "
        "such as opening a file that does not exist, and writes down what happened. "
        "Windows is always taken to be right.", "",
        *table(details, ("Detail", "Windows", "Kusen")), "",
        "## Differences", "",
    ]
    different = [case for case, verdict in verdicts.items() if verdict != SAME]
    if different:
        lines += table([row(c) + [verdicts[c] + (": " + known[c] if c in known else "")]
                        for c in different], ("What was tried", "Windows", "Kusen", "Result"))
    else:
        lines.append("None.")
    if screenshot:
        lines += ["", "## Screenshot", "", "The Kusen virtual machine at the end of the run:", "",
                  "![Screen of the Kusen virtual machine](%s)" % screenshot]
    lines += ["", "## All cases", "",
              *table([row(c) + [verdicts[c] if verdicts[c] == SAME else "see above"] for c in verdicts],
                     ("What was tried", "Windows", "Kusen", "Result"))]
    return "\n".join(lines) + "\n"


def main():
    here = pathlib.Path(__file__).resolve().parent.parent / "tests" / "conformance"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--windows", required=True, help="results from real Windows")
    parser.add_argument("--kusen", required=True, help="results from Kusen")
    parser.add_argument("--report", required=True, help="Markdown report to write")
    parser.add_argument("--cases", default=here / "cases.json")
    parser.add_argument("--known", default=here / "known-differences.json")
    parser.add_argument("--screenshot", help="picture to show in the report")
    parser.add_argument("--change", default="not given", help="commit that was tested")
    args = parser.parse_args()

    explained = json.loads(pathlib.Path(args.cases).read_text(encoding="utf-8"))
    known = json.loads(pathlib.Path(args.known).read_text(encoding="utf-8"))
    windows_details, windows = read_results(args.windows)
    kusen_details, kusen = read_results(args.kusen)
    verdicts = judge(windows, kusen, explained, known)

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%d %B %Y, %H:%M UTC")
    names = [n for n in dict.fromkeys([*windows_details, *kusen_details]) if n != "finished"]
    details = [[n, windows_details.get(n, ""), kusen_details.get(n, "")] for n in names]
    details += [["date", today, today], ["commit", args.change, args.change]]
    pathlib.Path(args.report).write_text(
        write_report(windows, kusen, details, explained, known, verdicts, args.screenshot),
        encoding="utf-8")

    for case, verdict in verdicts.items():
        if verdict != SAME:
            print("%s: %s\n    Windows: %s\n    Kusen:   %s"
                  % (case, verdict, windows.get(case), kusen.get(case)))
    if windows_details.get("probe") != kusen_details.get("probe"):
        print("compare: FAIL, the two systems did not run the same program file")
        return 1
    print("compare: %s, %d cases" % ("PASS" if passed(verdicts) else "FAIL", len(verdicts)))
    return 0 if passed(verdicts) else 1


if __name__ == "__main__":
    sys.exit(main())
