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
CHANGED = "CHANGED, these are not the answers listed in the known differences"
NO_REASON = "NO REASON WITH A LINK in the known differences"
NO_OURS = "MISSING on " + NAME
NO_WINDOWS = "MISSING on Windows"
UNEXPLAINED = "NO EXPLANATION, or a very short one, in cases.json"
NOT_RUN = "NOT RUN on either system"
PASSING = (SAME, KNOWN)
SHORTEST_EXPLANATION = 10

LABELS = {
    "system": "System", "version": "Windows version that programs see",
    "probe": "Test program (SHA-256)", "kernel": "Kernel", "wine": "Wine", "ntsync": "NTSYNC",
    "network": "Network connection",
}
REQUIRED = ("system", "version", "probe")
REQUIRED_OURS = (*REQUIRED, "kernel", "wine")
ERRORS = {
    2: "file not found", 3: "folder not found", 5: "access denied", 6: "invalid handle",
    18: "no more files", 32: "in use by another program", 80: "file exists",
    87: "invalid value", 123: "invalid name", 126: "library not found",
    127: "function not found", 145: "folder not empty", 183: "already exists",
    193: "not a program", 216: "for another kind of computer",
    203: "variable not found", 487: "invalid address", 1113: "invalid text",
}


def read_results(path, system):
    """Returns the '# name = value' details, the 'case = value' results and the problems."""
    details, results, problems = {}, {}, []
    # Not splitlines(): it also splits at characters that can be part of an answer.
    lines = path.read_bytes().decode("utf-8", "surrogateescape").split("\n")  # keeps damaged bytes apart
    for number, line in enumerate(lines, 1):
        name, separator, value = line.partition(" = ")
        target = results
        if not line:
            continue
        if "finished" in details:
            problems.append("There are lines after the end on %s." % system)
        if line.startswith("#"):
            target, name = details, name[1:].strip()
        if not name or not separator and line != "# finished":
            problems.append("Line %d from %s is not a result." % (number, system))
            continue
        if name in target:
            problems.append("Line %d from %s repeats `%s`." % (number, system, name))
        else:
            target[name] = value
        if re.search("[\udc80-\udcff]", line):
            problems.append("Line %d from %s has damaged characters." % (number, system))
        elif target is results and not value.strip():
            problems.append("Line %d from %s has no answer." % (number, system))
    return details, results, problems


def words(entry):
    """The text of an entry in cases.json or the known differences. It can be missing or null."""
    return entry.strip() if isinstance(entry, str) else ""


def judge(windows, ours, explained, known):
    """Gives every case exactly one result."""
    verdicts = {}
    for case in dict.fromkeys([*explained, *windows, *ours, *known]):
        if len(words(explained.get(case))) < SHORTEST_EXPLANATION:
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
            answers = known[case].get("windows"), known[case].get("ours")
            reason = words(known[case].get("reason"))
            verdicts[case] = CHANGED if answers != (windows[case], ours[case]) else KNOWN if "/issues/" in reason else NO_REASON
    return verdicts


def find_problems(windows_details, our_details, verdicts):
    """Returns the reasons to fail, as sentences. No reasons means a pass."""
    problems = []
    for name, details, is_windows in (("Windows", windows_details, True), (NAME, our_details, False)):
        right = re.search(r"\bWindows\b" if is_windows else "^" + re.escape(NAME) + r"\b", details.get("system", ""))
        if details.get("system") and not right:
            problems.append("The results given as %s come from another system: %s." % (name, details["system"]))
        # An exit code alone is not enough: Linux keeps only its last byte.
        if "finished" not in details:
            problems.append("The test program did not reach its end on %s." % name)
        missing = [LABELS[item] for item in (REQUIRED if is_windows else REQUIRED_OURS) if not re.search(r"\w", details.get(item, ""))]
        if missing:
            problems.append("The results from %s do not say: %s." % (name, ", ".join(missing)))
    if windows_details.get("probe") != our_details.get("probe"):
        problems.append("The two systems did not run the same program file.")
    if our_details.get("network") != "none":
        problems.append("The virtual machine had a network connection, or did not say.")
    failing = sum(verdict not in PASSING for verdict in verdicts.values())
    if not verdicts:
        problems.append("There are no cases.")
    if failing:
        problems.append("Cases that need attention: %d." % failing)
    return problems


def plain(text):
    """Text that Markdown shows exactly as it is."""
    return re.sub(r"([\\|`*_<>\[\]])", r"\\\1", text)


def show(value):
    if value is None:
        return "*nothing*"
    if not value:
        return "*empty*"
    fence = "`" * (max(map(len, re.findall("`+", value)), default=0) + 1)
    space = " " if "`" in value else ""
    match = re.search(r"error (\d+)$", value)
    meaning = ERRORS.get(int(match.group(1))) if match else None
    if value != value.strip():
        meaning = "with a space at its start or end"
    return fence + space + value.replace("|", "\\|") + space + fence + (" (%s)" % meaning if meaning else "")


def table(header, rows):
    lines = ["| %s |" % " | ".join(header), "|%s" % ("---|" * len(header))]
    return lines + ["| %s |" % " | ".join(row) for row in rows]


def write_report(windows, ours, details, explained, known, verdicts, problems, source, about, output):
    header = ("Case", "What was tried", "Windows", NAME, "Result")

    def row(case, result):
        return ["`%s`" % case, plain(words(explained.get(case))), show(windows.get(case)), show(ours.get(case)), result]

    same, listed = (sum(v == kind for v in verdicts.values()) for kind in (SAME, KNOWN))
    different = [case for case, verdict in verdicts.items() if verdict != SAME]
    summary = ["%d of %d cases behave the same." % (same, len(verdicts)), "Known differences: %d." % listed]
    lines = [
        "# Comparison report: Windows and " + NAME + (", " + about if about else ""), "",
        " ".join(["**%s.**" % ("FAIL" if problems else "PASS"), *summary, *problems]), "",
        "One test program ran on both systems. It tries small things that Windows programs do, "
        "such as opening a file that does not exist, and writes down what happened. "
        "Windows is always taken to be right.", "",
        source, "",
        *table(("", "Windows", NAME), details), "",
        "The two Windows versions may differ, because %s chooses which version it shows to programs." % NAME, "",
        output, "",
        "## Differences", "",
    ]
    if different:
        lines += table(header, [
            row(case, verdicts[case] + (". " + words(known[case].get("reason")) if case in known else ""))
            for case in different])
    else:
        lines.append("None.")
    lines += ["", "## All cases", "",
              *table(header, [row(case, SAME if verdict == SAME else "see Differences")
                              for case, verdict in verdicts.items()])]
    return "\n".join(lines) + "\n"


def main():
    folder = ROOT / "tests" / "conformance"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--windows", required=True, help="results from real Windows")
    parser.add_argument("--ours", required=True, help="results from our system")
    parser.add_argument("--report", required=True, type=pathlib.Path, help="Markdown report to write. The results are saved next to it")
    parser.add_argument("--summary", type=pathlib.Path, help="also add the report to this file, for the page of a GitHub run")
    parser.add_argument("--cases", default=folder / "cases.json")
    parser.add_argument("--known", default=folder / "known-differences.json")
    parser.add_argument("--about", default="", help="what the title says after the two systems, for example '32-bit programs'")
    parser.add_argument("--commit", default="unknown", help="commit that was tested")
    parser.add_argument("--run", help="web address of the run")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")  # not every console can print every answer
    if args.report.exists():
        args.report.unlink()  # so that no old report is left if something goes wrong
    # The comparison reads these copies, so the report links to exactly what was compared.
    args.report.parent.mkdir(parents=True, exist_ok=True)
    windows_file, our_file = args.report.parent / "windows.txt", args.report.parent / "ours.txt"
    for given, saved in ((args.windows, windows_file), (args.ours, our_file)):
        saved.write_bytes(pathlib.Path(given).read_bytes())

    explained = json.loads(pathlib.Path(args.cases).read_text(encoding="utf-8"))
    known = json.loads(pathlib.Path(args.known).read_text(encoding="utf-8"))
    windows_details, windows, problems = read_results(windows_file, "Windows")
    our_details, ours, more_problems = read_results(our_file, NAME)
    verdicts = judge(windows, ours, explained, known)
    problems += more_problems + find_problems(windows_details, our_details, verdicts)

    names = [n for n in dict.fromkeys([*windows_details, *our_details]) if n != "finished"]
    details = [[plain(LABELS.get(n, n)), plain(windows_details.get(n, "")), plain(our_details.get(n, ""))]
               for n in names]
    source = "Compared on %s. Commit: `%s`.%s" % (
        datetime.datetime.now(datetime.timezone.utc).strftime("%d %B %Y at %H:%M UTC"),
        args.commit, " [The run on GitHub](%s)." % args.run if args.run else "")
    parts = (windows, ours, details, explained, known, verdicts, problems, source, args.about)
    output = "The complete output of each system: [Windows](%s) and [%s](%s)." % (windows_file.name, NAME, our_file.name)
    args.report.write_text(write_report(*parts, output), encoding="utf-8", errors="backslashreplace")
    if args.summary:
        with args.summary.open("a", encoding="utf-8", errors="backslashreplace") as summary:
            summary.write(write_report(*parts, "The full report and the complete output of each system are in the "
                                               "file `comparison` at the bottom of this page."))

    for case, verdict in verdicts.items():
        if verdict != SAME:
            print("%s: %s\n    Windows: %s\n    %s: %s" % (case, verdict, windows.get(case), NAME, ours.get(case)))
    print(" ".join(["compare: %s, %d cases." % ("FAIL" if problems else "PASS", len(verdicts)), *problems]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
