#!/usr/bin/env python3
"""Checks what a repository would publish.

It reads every version of every file and every commit message, because a secret
that was deleted later is still in the history. It blocks secrets, personal
details, Microsoft files, programs, fonts and archives. It never prints what it
found, because the log of a public repository is public too.

It knows the usual shapes of secrets, not every possible one.

Usage: guard.py [--repo FOLDER]                 the staged files and all of the history
       guard.py [--repo FOLDER] --push REMOTE   only what a push adds, for the pre-push hook
Exit code 0 = clean, 1 = findings.
"""
import argparse
import pathlib
import re
import subprocess
import sys

MAX_BYTES = 2 * 1024 * 1024
BLOCKED_TYPES = {
    ".dll", ".exe", ".sys", ".ocx", ".cpl", ".drv", ".msi", ".msu", ".msix", ".appx", ".pdb",
    ".ttf", ".ttc", ".otf", ".fon", ".woff", ".woff2", ".cur", ".ani",
    ".zip", ".7z", ".rar", ".gz", ".xz", ".bz2", ".zst", ".tar", ".tgz", ".cab", ".jar",
    ".iso", ".wim", ".esd", ".img", ".vhd", ".vhdx", ".vmdk", ".qcow2",
}
SIGNATURES = {
    b"MZ": "a Windows program", b"\x7fELF": "a Linux program",
    b"PK\x03\x04": "an archive", b"7z\xbc\xaf\x27\x1c": "an archive", b"Rar!": "an archive",
    b"\x1f\x8b": "an archive", b"\xfd7zXZ": "an archive", b"BZh": "an archive",
    b"\x28\xb5\x2f\xfd": "an archive", b"MSCF": "an archive",
    b"\x00\x01\x00\x00": "a font", b"OTTO": "a font", b"ttcf": "a font",
    b"wOFF": "a font", b"wOF2": "a font",
}
VENDOR = "Microsoft Corporation"

ALLOWED_ADDRESSES = re.compile(
    r"(@users\.noreply\.github\.com|^noreply@(github|anthropic)\.com"
    r"|@example\.(com|org|net))$", re.I)
# Bounded repeats: an unbounded pattern takes hours on one very long line.
# Names such as getty@tty1.service are systemd units, not addresses.
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.){1,8}"
                     r"(?!(?:service|socket|timer|target|mount)\b)[A-Za-z]{2,24}")
USER_FOLDER = re.compile(r"(?:[A-Za-z]:|/[a-z])[\\/]{1,4}Users[\\/]{1,4}([\w.-]{1,64})"
                         r"|(?:^|[\s\"'`=(:])/home/([\w.-]{1,64})")
SHARED_FOLDERS = {"public", "default", "user", "username", "name", "you", "runner", "runneradmin"}
SECRET_WORD = r"(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)"
SECRETS = {
    "private key": r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY",
    "GitHub token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "Anthropic key": r"\bsk-ant-[A-Za-z0-9_-]{20,}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "Google key": r"\bAIza[A-Za-z0-9_-]{35}",
    "session token": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.",
    "password in a web address": r"://[^\s/:@]{1,64}:[^\s/:@$<{]{4,}@",
    "password in quotes": r"(?i)" + SECRET_WORD + r"[\"']?\s*(?::|=)\s*[\"'][^\"'\s<>{}$%]{8,}[\"']",
    # Without quotes it could be a variable, so it must fill the line and contain a digit.
    "password": r"(?i)^[\s\w.:$-]*" + SECRET_WORD
                + r"\s*(?::|=)\s*(?=[^\s]*\d)[^\s\"'`#,;()\[\]{}<>$%]{8,}\s*$",
}
SECRETS = {name: re.compile(pattern) for name, pattern in SECRETS.items()}


def git(repo, *args, stdin=None):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, input=stdin,
                          stdout=subprocess.PIPE).stdout


def check_text(text):
    """Returns the problems found in a text."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind, pattern in SECRETS.items():
            if pattern.search(line):
                found.append("line %d: looks like a %s" % (number, kind))
        for address in ADDRESS.findall(line) if "@" in line else ():
            if not ALLOWED_ADDRESSES.search(address):
                found.append("line %d: contains an email address" % number)
        for names in USER_FOLDER.findall(line):
            if "".join(names).lower() not in SHARED_FOLDERS:
                found.append("line %d: contains the name of someone's user folder" % number)
    return found


def check_file(name, data):
    """Returns the problems found in one version of a file."""
    found = []
    if pathlib.PurePosixPath(name).suffix.lower() in BLOCKED_TYPES:
        found.append("file type is not allowed in the repository")
    found += ["is " + kind for start, kind in SIGNATURES.items() if data.startswith(start)]
    if len(data) > MAX_BYTES:
        return found + ["larger than 2 MB"]
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # PowerShell writes text like this
        return found + check_text(data.decode("utf-16", "replace"))
    # Without the zero bytes, UTF-16 text reads like normal text.
    dense = data.replace(b"\0", b"")
    if len(dense) < len(data) and re.search(rb"[\x01-\x08\x0e-\x1f]", dense):
        if VENDOR.encode() in dense:
            found.append("binary file made by Microsoft")
        return found
    return found + check_text(dense.decode("utf-8", "replace"))


def check_commits(log):
    """log: records of 'hash, newline, addresses, newline, message', each ending in a zero."""
    found = []
    for record in log.split("\0"):
        if record.strip():
            commit, addresses, message = (record.lstrip("\n") + "\n\n").split("\n", 2)
            if any(not ALLOWED_ADDRESSES.search(a) for a in addresses.split()):
                found.append("commit %s: author or committer uses a personal email address" % commit)
            found += ["commit %s: message, %s" % (commit, p) for p in check_text(message)]
    return found


def staged_files(repo):
    """Returns (file name, object) for the files as they are staged now."""
    entries = git(repo, "ls-files", "--stage", "-z").decode("utf-8", "replace").split("\0")
    pairs = (entry.split("\t", 1) for entry in entries if entry)
    return {(name, about.split()[1]) for about, name in pairs if not about.startswith("160000")}


def changed_files(repo, commits):
    """Returns (file name, object) for every version of a file that these commits add."""
    raw = git(repo, "diff-tree", "--stdin", "-r", "-m", "--root", "--no-renames", "--no-commit-id",
              "--no-abbrev", "-z", stdin=commits).decode("utf-8", "replace").split("\0")
    files = set()
    for about, name in zip(raw[::2], raw[1::2]):
        _, mode, _, new, change = about.split()
        if change != "D" and mode != "160000":  # deleted files and submodules have no content
            files.add((name, new))
    return files


def read_objects(repo, objects):
    """Yields the content of each object, one at a time."""
    with subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
        for name in objects:
            reader.stdin.write(name.encode() + b"\n")
            reader.stdin.flush()
            size = int(reader.stdout.readline().split()[2])
            yield reader.stdout.read(size)
            reader.stdout.read(1)


def check_repository(repo, revisions, files):
    """Returns the problems, and how many file versions and commits were checked."""
    commits = git(repo, "rev-list", *revisions)
    files = sorted(files | changed_files(repo, commits))
    problems = check_commits(
        git(repo, "log", "--format=%h%n%ae %ce%n%B%x00", *revisions).decode("utf-8", "replace"))
    for (name, _), data in zip(files, read_objects(repo, [content for _, content in files])):
        problems += ["%s: %s" % (name, p) for p in check_file(name, data)]
    return problems, len(files), len(commits.split())


def check_tags(repo, tips):
    """An annotated tag has an author and a message of its own."""
    found = []
    for tip in tips:
        if git(repo, "cat-file", "-t", tip).strip() == b"tag":
            text = git(repo, "cat-file", "tag", tip).decode("utf-8", "replace")
            found += ["tag %s: %s" % (tip[:9], p) for p in check_text(text)]
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--push", metavar="REMOTE", help="read the pushed branches from standard input, as git gives them")
    args = parser.parse_args()
    if args.push is None:
        tips = git(args.repo, "for-each-ref", "--format=%(objectname)", "refs/tags").decode().split()
        problems, versions, commits = check_repository(
            args.repo, ["--exclude=refs/stash", "--all"], staged_files(args.repo))
    else:
        # Each line: local name, local object, remote name, remote object. Zeros mean "delete".
        pushed = [line.split()[1] for line in sys.stdin if line.strip()]
        tips = [tip for tip in pushed if tip.strip("0")]
        problems, versions, commits = check_repository(
            args.repo, [*tips, "--not", "--remotes=" + args.push], set()) if tips else ([], 0, 0)
    problems += check_tags(args.repo, tips)
    for problem in problems:
        print("BLOCKED  " + problem)
    print("guard: %d file versions and %d commits checked, %d problems" % (versions, commits, len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
