#!/usr/bin/env python3
"""Checks what a repository would publish.

It reads every version of every file, every commit message and every tag, because
a secret that was deleted later is still in the history. It blocks secrets,
personal details, Microsoft files, programs, fonts and archives. It never prints
what it found, because the log of a public repository is public too.

It knows the usual shapes of secrets, not every possible one.

Usage: guard.py [--repo FOLDER]          the staged files and the history of this branch
       guard.py [--repo FOLDER] --push   everything a push publishes, for the pre-push hook
Exit code 0 = clean, 1 = findings.

Each finding ends in a code. If a finding is harmless, put its code and the
reason into guard-accepted.json in that repository: {"0123456789ab": "reason"}

Specification: FSD 003 in kusen-docs.
"""
import argparse
import hashlib
import json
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
    b"MZ": "is a Windows program", b"\x7fELF": "is a Linux program",
    b"PK\x03\x04": "is an archive", b"7z\xbc\xaf\x27\x1c": "is an archive", b"Rar!": "is an archive",
    b"\x1f\x8b": "is an archive", b"\xfd7zXZ": "is an archive", b"BZh": "is an archive",
    b"\x28\xb5\x2f\xfd": "is an archive", b"MSCF": "is an archive",
    b"\x00\x01\x00\x00": "is a font", b"OTTO": "is a font", b"ttcf": "is a font",
    b"wOFF": "is a font", b"wOF2": "is a font",
}
VENDOR = b"Microsoft Corporation"
# Characters that no text file contains. Terminal logs do contain 07, 08 and 1b.
NOT_TEXT = re.compile(rb"[\x01-\x06\x0e-\x1a\x1c-\x1f]")
COLOUR = re.compile(r"\x1b\[[0-9;?]{0,20}[A-Za-z]")  # its last letter would hide the start of a token

ALLOWED_ADDRESSES = re.compile(
    r"(@users\.noreply\.github\.com|^noreply@(github|anthropic)\.com"
    r"|@example\.(com|org|net)|^git@(github|gitlab)\.com)$", re.I)
# Bounded repeats: an unbounded pattern takes hours on one very long line.
# getty@tty1.service is a systemd unit and icon@2x.png a picture, not an address.
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(?!\d{1,2}x\.)(?:[A-Za-z0-9-]{1,63}\.){1,8}"
                     r"(?!(?:service|socket|timer|target|mount)\b)[A-Za-z]{2,24}")
USER_FOLDER = re.compile(r"(?:[A-Za-z]:|/[a-z])[\\/]{1,4}[Uu]sers[\\/]{1,4}([\w.-]{1,64})"
                         r"|(?:^|[\s\"'`=(:])/home/([\w.-]{1,64})")
SHARED_FOLDERS = {"all", "public", "default", "user", "username", "name", "you", "runner", "runneradmin"}
SECRET_WORD = r"(?:password|passwd|pwd|secret|(?<!publickey)token|api[_-]?key|access[_-]?key)"
SECRETS = {
    "private key": r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY",
    "GitHub token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "GitLab or npm token": r"\b(glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{36})",
    "Anthropic or OpenAI key": r"\bsk-[A-Za-z0-9_-]{20,}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "Google key": r"\bAIza[A-Za-z0-9_-]{35}",
    "session token": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.",
    "password in a web address": r"://[^\s/:@]{1,64}:[^\s/:@$<{]{4,}@",
    "password in quotes": r"(?i)" + SECRET_WORD
                          + r"[\"']?\s*(?::|=)\s*[\"'](?!your[_-])[^\"'\s<>{}$%]{8,}[\"']",
    # Without quotes it could be a variable, so it must fill the line and contain a digit.
    "password": r"(?i)^[\s\w.:$-]*" + SECRET_WORD
                + r"\s*(?::|=)\s*(?!0x)(?=\S*\d)[^\s\"'`#,;()\[\]{}<>$%]{8,}\s*(?:;.*|(?:#|//).*)?$",
}
SECRETS = {name: re.compile(pattern) for name, pattern in SECRETS.items()}


def finding(place, problem, content):
    """The code depends on the content and not on its place, so it survives other edits."""
    code = hashlib.sha256((problem + "\n" + content).encode("utf-8", "replace")).hexdigest()[:12]
    return "%s%s [%s]" % (place, problem, code)


def check_text(text):
    """Returns the findings in a text."""
    found = []
    for number, line in enumerate(COLOUR.sub(" ", text).splitlines(), 1):
        problems = ["looks like a " + kind for kind, pattern in SECRETS.items() if pattern.search(line)]
        if "@" in line and any(not ALLOWED_ADDRESSES.search(a) for a in ADDRESS.findall(line)):
            problems.append("contains an email address")
        if any("".join(names).lower() not in SHARED_FOLDERS for names in USER_FOLDER.findall(line)):
            problems.append("contains the name of someone's user folder")
        found += [finding("line %d: " % number, problem, line.strip()) for problem in problems]
    return found


def check_file(name, data):
    """Returns the findings in one version of a file."""
    problems = []
    if pathlib.PurePosixPath(name).suffix.lower() in BLOCKED_TYPES:
        problems.append("file type is not allowed in the repository")
    if len(data) > MAX_BYTES:
        problems.append("larger than 2 MB")
    # Without the zero bytes, UTF-16 text reads like normal text.
    dense = data.replace(b"\0", b"")
    has_mark = data[:2] in (b"\xff\xfe", b"\xfe\xff")  # PowerShell writes UTF-16 with a mark
    binary = not has_mark and NOT_TEXT.search(dense) is not None
    if binary or b"\0" in data:
        problems += [kind for start, kind in SIGNATURES.items() if data.startswith(start)]
        if VENDOR in dense and binary:
            problems.append("binary file made by Microsoft")
    text = (data if has_mark else dense)[:MAX_BYTES].decode("utf-16" if has_mark else "utf-8", "replace")
    if binary:
        problems += ["contains a " + kind for kind, pattern in SECRETS.items()
                     if "password" not in kind and pattern.search(text)]
    whole = hashlib.sha256(data).hexdigest()
    return ([finding("", problem, whole) for problem in problems]
            + ["file name, " + p for p in check_text(name)] + ([] if binary else check_text(text)))


def check_commits(log):
    """log: records of 'hash, two addresses, two names, message', each on its own line, ending in a zero."""
    found = []
    for record in log.split("\0"):
        if record.strip():
            commit, author, committer, *names, message = (record.lstrip("\n") + "\n" * 5).split("\n", 5)
            place = "commit %s: " % commit[:9]
            if any(not ALLOWED_ADDRESSES.search(address) for address in (author, committer)):
                found.append(finding(place, "author or committer uses a personal email address", commit))
            found += [place + "author or committer name, " + p for p in check_text("\n".join(names))]
            found += [place + "message, " + p for p in check_text(message)]
    return found


class Repository:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)

    def git(self, *args, stdin=None):
        return subprocess.run(["git", "-C", str(self.folder), *args], check=True, input=stdin,
                              stdout=subprocess.PIPE).stdout

    def accepted(self):
        """Returns the codes of findings that someone accepted with a reason."""
        file = self.folder / "guard-accepted.json"
        entries = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        return {code for code, reason in entries.items() if reason.strip()}

    def staged_files(self):
        """Returns (file name, object) for the files as they are staged now."""
        entries = self.git("ls-files", "--stage", "-z").decode("utf-8", "replace").split("\0")
        pairs = (entry.split("\t", 1) for entry in entries if entry)
        return {(name, about.split()[1]) for about, name in pairs if not about.startswith("160000")}

    def changed_files(self, commits):
        """Returns (file name, object) for every version of a file in these commits."""
        raw = self.git("diff-tree", "--stdin", "-r", "-m", "--root", "--no-renames", "--no-commit-id",
                       "--no-abbrev", "-z", stdin=commits).decode("utf-8", "replace").split("\0")
        files = set()
        for about, name in zip(raw[::2], raw[1::2]):
            _, mode, _, new, change = about.split()
            if change != "D" and mode != "160000":  # deleted files and submodules have no content
                files.add((name, new))
        return files

    def read(self, objects):
        """Yields the content of each object, one at a time."""
        with subprocess.Popen(["git", "-C", str(self.folder), "cat-file", "--batch"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
            for name in objects:
                reader.stdin.write(name.encode() + b"\n")
                reader.stdin.flush()
                size = int(reader.stdout.readline().split()[2])
                yield reader.stdout.read(size)
                reader.stdout.read(1)

    def follow(self, tip):
        """A tag has an author and a message, and can point at anything. Returns its commit and the findings."""
        found = []
        while True:
            kind = self.git("cat-file", "-t", tip).decode().strip()
            if kind == "commit":
                return [tip], found
            if kind == "tree":
                return [], found + [finding("tag: ", "points at a folder, which cannot be checked", tip)]
            data = self.git("cat-file", kind, tip)
            if kind == "blob":
                return [], found + ["tag, " + p for p in check_file("", data)]
            found += ["tag, " + p for p in check_text(data.decode("utf-8", "replace"))]
            tip = data.split()[1].decode()

    def check(self, tips, files):
        """Returns the findings, and how many file versions and commits were checked."""
        found, starts = [], []
        for tip in tips:
            commits, problems = self.follow(tip)
            starts += commits
            found += problems
        commits = b""
        if starts:
            starts = "\n".join(starts).encode() + b"\n"
            commits = self.git("rev-list", "--stdin", stdin=starts)
            log = self.git("log", "--stdin", "--format=%H%n%ae%n%ce%n%an%n%cn%n%B%x00", stdin=starts)
            found += check_commits(log.decode("utf-8", "replace"))
        files = sorted(files | self.changed_files(commits))
        for (name, _), data in zip(files, self.read([content for _, content in files])):
            found += ["%s: %s" % (name, p) for p in check_file(name, data)]
        return found, len(files), len(commits.split())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--push", action="store_true",
                        help="read what is pushed from standard input, as git gives it to a pre-push hook")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")
    repo, found = Repository(args.repo), []
    if args.push:
        # Each line: local name, local object, remote name, remote object. Zeros mean "delete".
        lines = sys.stdin.buffer.read().decode("utf-8", "replace").splitlines()
        lines = [line for line in lines if line.split()[1].strip("0")]
        found += ["branch or tag name, " + p for p in check_text("\n".join(lines))]
        problems, versions, commits = repo.check([line.split()[1] for line in lines], set())
    else:
        # No commit yet: only the staged files count.
        tips = repo.git("for-each-ref", "--format=%(objectname)", "--points-at=HEAD", "refs/tags").decode().split() \
            + ["HEAD"] if repo.git("rev-list", "--max-count=1", "--all") else []
        problems, versions, commits = repo.check(tips, repo.staged_files())
    accepted = repo.accepted()
    found = [p for p in found + problems if p[-13:-1] not in accepted]
    for problem in found:
        print("BLOCKED  " + problem)
    if found:
        print("If a finding is harmless, add its code and the reason to guard-accepted.json.")
    print("guard: %d file versions and %d commits checked, %d problems" % (versions, commits, len(found)))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
