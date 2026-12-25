#!/usr/bin/env python3
"""Checks a repository before it is pushed.

Blocks secrets, personal email addresses, Microsoft files and program or font
binaries. Findings never print the secret or address itself, because the log of
a public repository is public too.

Usage: guard.py [--repo FOLDER]     exit code 0 = clean, 1 = findings
"""
import argparse
import pathlib
import re
import subprocess
import sys

MAX_BYTES = 2 * 1024 * 1024
BLOCKED_TYPES = {
    ".dll", ".exe", ".sys", ".ocx", ".cpl", ".drv", ".msi", ".msu", ".cab",
    ".iso", ".wim", ".esd", ".ttf", ".ttc", ".otf", ".fon", ".cur", ".ani", ".pdb",
}
ALLOWED_ADDRESSES = re.compile(
    r"(@users\.noreply\.github\.com|^noreply@(github|anthropic)\.com"
    r"|@example\.(com|org|net))$", re.I)
# Bounded repeats: an unbounded pattern takes hours on one very long line.
# Names such as getty@tty1.service are systemd units, not addresses.
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.){1,8}"
                     r"(?!(?:service|socket|timer|target|mount)\b)[A-Za-z]{2,24}")
SECRETS = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY",
    "GitHub token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "Anthropic key": r"\bsk-ant-[A-Za-z0-9_-]{20,}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "password in text": r"(?i)\b(password|passwd|secret|api_?key|token)\b\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']",
}
SECRETS = {name: re.compile(pattern) for name, pattern in SECRETS.items()}
VENDOR = "Microsoft Corporation"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          stdout=subprocess.PIPE).stdout.decode("utf-8", "replace")


def check_file(name, data):
    """Returns the problems found in one file."""
    found = []
    if pathlib.PurePosixPath(name).suffix.lower() in BLOCKED_TYPES:
        found.append("file type is not allowed in the repository")
    if len(data) > MAX_BYTES:
        found.append("larger than 2 MB")
    if data[:2] == b"MZ":
        found.append("is a Windows program file")
    if b"\0" in data:
        if VENDOR.encode() in data or VENDOR.encode("utf-16-le") in data:
            found.append("binary file made by Microsoft")
        return found
    for number, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        for kind, pattern in SECRETS.items():
            if pattern.search(line):
                found.append("line %d: looks like a %s" % (number, kind))
        for address in ADDRESS.findall(line) if "@" in line else ():
            if not ALLOWED_ADDRESSES.search(address):
                found.append("line %d: contains an email address" % number)
    return found


def check_commits(log):
    """log: one 'hash author-email committer-email' line per commit."""
    found = []
    for line in log.splitlines():
        commit, *addresses = line.split()
        if any(not ALLOWED_ADDRESSES.search(a) for a in addresses):
            found.append("commit %s: author or committer uses a personal email address" % commit[:9])
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".")
    repo = pathlib.Path(parser.parse_args().repo)
    problems = check_commits(git(repo, "log", "--all", "--format=%h %ae %ce"))
    names = [n for n in git(repo, "ls-files", "-z").split("\0") if n]
    for name in names:
        path = repo / name
        if path.is_file():
            problems += ["%s: %s" % (name, p) for p in check_file(name, path.read_bytes())]
    for problem in problems:
        print("BLOCKED  " + problem)
    print("guard: %d files checked, %d problems" % (len(names), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
