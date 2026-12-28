#!/usr/bin/env python3
"""Checks what a repository would publish.

It reads every version of every file, every commit message and every tag, because
a secret that was deleted later is still in the history. It blocks secrets,
personal details, Microsoft files, programs, fonts and archives. It never prints
what it found, because the log of a public repository is public too.

It knows the usual shapes of secrets, not every possible one.

Usage: guard.py [--repo FOLDER]          the staged files and the history of this branch
       guard.py [--repo FOLDER] --push   everything a push publishes, for the pre-push hook
       --name NAME                       also check this branch or tag name, for GitHub
Exit code 0 = clean, 1 = findings.

Each finding ends in a code. If a finding is harmless, put its code and the
reason into guard-accepted.json in that repository: {"0123456789ab": "reason"}
For a push it counts once it is committed, by hand once it is staged.

Specification: FSD 003 in kusen-docs.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

MAX_BYTES = 2 * 1024 * 1024
BLOCKED_TYPES = {
    ".dll", ".exe", ".sys", ".ocx", ".cpl", ".drv", ".msi", ".msu", ".msix", ".appx", ".pdb",
    ".ttf", ".ttc", ".otf", ".fon", ".woff", ".woff2", ".cur", ".ani",
    ".zip", ".7z", ".rar", ".gz", ".xz", ".bz2", ".zst", ".tar", ".tgz", ".cab", ".jar", ".deb", ".rpm",
    ".iso", ".wim", ".esd", ".img", ".vhd", ".vhdx", ".vdi", ".vmdk", ".qcow2",
}
# How files begin that are never text.
SIGNATURES = {
    b"MZ": "is a Windows program", b"\x7fELF": "is a Linux program",
    b"PK\x03\x04": "is an archive", b"7z\xbc\xaf\x27\x1c": "is an archive", b"Rar!": "is an archive",
    b"\x1f\x8b": "is an archive", b"\xfd7zXZ": "is an archive", b"BZh": "is an archive",
    b"\x28\xb5\x2f\xfd": "is an archive", b"MSCF": "is an archive",
    b"\x00\x01\x00\x00": "is a font", b"OTTO": "is a font", b"ttcf": "is a font",
    b"wOFF": "is a font", b"wOF2": "is a font",
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1": "is a Windows installer or an old Office file",
    b"Microsoft C/C++ MSF": "is a debug file", b"\xed\xab\xee\xdb": "is a package",
    b"MSWIM\0": "is a disk image", b"vhdxfile": "is a disk image", b"conectix": "is a disk image",
    b"KDMV": "is a disk image", b"QFI\xfb": "is a disk image", b"\0\0\2\0": "is a cursor",
}
# The same for files that are partly text, or that show it further inside: (position, bytes, meaning).
MARKS = (
    (0, b"!<arch>\n", "is a package"), (0, b"# Disk DescriptorFile", "is a disk image"),
    (8, b"ACON", "is a cursor"), (257, b"ustar", "is an archive"), (32769, b"CD001", "is a disk image"), (-512, b"conectix", "is a disk image"),
    (64, b"\x7f\x10\xda\xbe", "is a disk image"),  # VirtualBox
    (510, b"\x55\xaa", "is a disk image"), (1080, b"\x53\xef", "is a disk image"),  # start sector, Linux file system
)
VENDOR = b"Microsoft Corporation"
# Characters that no text file contains. Terminal logs do contain 07, 08 and 1b.
NOT_TEXT = re.compile(rb"[\x01-\x06\x0e-\x1a\x1c-\x1f]")
CONTROL = re.compile(r"[\x01-\x06\x0e-\x1a\x1c-\x1f]")  # the same in a text that was read already
BROKEN = re.compile("[\x01-\x06\x0e-\x1a\x1c-\x1f\ufffd]")  # and what could not be read as text
# Colours, character sets, and titles or links.
COLOUR = re.compile(r"\x1b(?:\[[0-9;:?]{0,40}[A-Za-z]|[()][0-9A-Z]|\][^\x07\x1b]{0,2000}(?:\x07|\x1b\\))")

ALLOWED_ADDRESSES = re.compile(
    r"(@users\.noreply\.github\.com|^(no-?reply|donotreply)@.*"
    r"|@example\.(com|org|net)|^git@(github|gitlab)\.com)$", re.I)
# Bounded repeats: an unbounded pattern takes hours on one very long line.
# getty@tty1.service is a systemd unit and icon@2x.png a picture, not an address.
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.){1,8}"
                     r"(?!(?:service|socket|timer|target|mount|automount|path|slice|scope|swap"
                     r"|png|jpe?g|gif|webp|svg|ico)\b)[A-Za-z]{2,24}")
FOLDER_NAME = r"[\\/]{1,4}(?=[.-]{0,9}\w)([\w.-]{1,64})"
USER_FOLDER = re.compile("|".join(start + FOLDER_NAME for start in (
    r"(?:[A-Za-z]:|/[a-z])[\\/]{1,4}(?i:users)", r"(?<![\w.])/{1,4}(?:Users|USERS)", r"\\{1,4}(?i:users)",
    r"(?i:documents and settings)", r"(?:(?<![\w.~/-])|(?<=//)|(?<=-[IL]))/home", r"\\\\wsl[^\s\\]{0,20}\\{1,2}[^\s\\]{1,40}\\{1,2}home")))
SHARED_FOLDERS = {"all", "public", "default", "user", "username", "name", "you", "runner", "runneradmin"}
PASSWORD = r"(?:password|passwd|passphrase|pwd|secret(?:[_-]?key)?|(?<!publickey)token|api[_-]?key|access[_-]?key)"
# What can stand between a name and its value in quotes: ["..."], a type, b"...", String::from("...").
TYPE = r"(?:\\?[\"'])?(?:\]|\[\])?(?:\s*:\s*[&\w][\w\[\]&' ]{0,30})?"
BEFORE_QUOTE = r"(?:String::from\(|[bBfLrRuU@]{1,2})?\\?"
IS = r"\s*(?::=|=>|:|=)\s*"
NOT_A_NAME = r"(?!(?:" + PASSWORD + r"|none|null|true|false)\b)"
BARE = r"[^\s\"'`#,;()\[\]{}<>$%]"  # what a value without quotes consists of
SERVER = r"\b(?:server|host|data source|database|dbname|user(?: ?id|name)?|uid)\s?=\s?[^=\s;]{1,80}"
SECRETS = {
    "private key": r"---- ?BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY|PuTTY-User-Key-File-\d",
    "GitHub token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "GitLab or npm token": r"\b(glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{36})",
    "Anthropic or OpenAI key": r"\bsk-(?=[A-Za-z_-]{0,200}\d)[A-Za-z0-9_-]{20,}",
    "AWS key": r"\bA[KS]IA[0-9A-Z]{16}\b",
    "Slack token": r"\b(xox[abprs]|xapp)-[A-Za-z0-9-]{10,}|hooks\.slack\.com/(services|workflows|triggers)/\w+/\w+/\w{8,}",
    "Google key": r"\b(AIza[A-Za-z0-9_-]{35}|GOCSPX-[A-Za-z0-9_-]{20,})",
    "Stripe key": r"\b([sr]k_(live|test)|whsec)_[A-Za-z0-9]{16,}",
    "session token": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.",
    "authorization header": r"(?i)authorization[\"']?\]?\s*[:=]\s*[\"']?"
                            r"(?:(?:digest|hawk|aws4-hmac-sha256)\s+\w+=[^\s$<{]{4,}"
                            r"|aws\s+\w{8,}:[A-Za-z0-9+/=]{12,}"
                            r"|(?:bearer|basic|negotiate|ntlm|token|apikey)\s+[A-Za-z0-9+/=_.~-]{12,})",
    "password in a web address": r"://[^\s/:@]{0,64}:(?![$<{%])[^\s/:@]{4,}@",
    "password in quotes": r"(?i)" + PASSWORD + TYPE + IS + BEFORE_QUOTE + r"[\"'](?!your[_-]|[$%])[^\"'\s<>{}]{8,}[\"']",
    # Without quotes it could be a variable, so it must fill the line and contain a digit.
    "password": r"(?i)(?:^[\s\w.:$#/;*\"'<!-]*|(?:#|//|/\*|<!--)\s*)" + PASSWORD + r"[\"']?" + IS
                + r"(?!0x)(?=\S*\d)" + BARE + r"{8,}\s*(?:[;,&|].*|(?:#|//|\*/|-->).*)?$",
    "password in front of a command": r"(?i)(?:^|\s)(?:\w{1,40}_)?" + PASSWORD + r"=(?!0x)(?=\S*\d)" + BARE + r"{8,}\s+[^\s#/;&|]",
    "password in Markdown": r"(?i)" + PASSWORD + r"(?::?\*\*:?\s{1,4}`?|\s?:\s{0,4}`|\**\s{0,40}\|\s{0,40}`?)(?=\S*\d)" + BARE + r"{8,}",
    "password in a tag": r"(?i)<(?:\w{1,40}[_-])?" + PASSWORD + r"(?:\s[^<>]{0,200})?>\s*[^\s<>{}$%]{6,}\s*</"
                         + r"|[\"']" + PASSWORD + r"[\"']\s+value\s*=\s*[\"'](?![$%])[^\"'\s<>{}]{6,}",
    "password in a connection string": r"(?i)" + SERVER + r"[;\s][^\n]{0,200}?\b" + PASSWORD + r"\s?=\s?" + NOT_A_NAME + BARE + r"{4,}"
                                       + r"|\b" + PASSWORD + r"\s?=\s?" + NOT_A_NAME + BARE + r"{4,}[;\s]\s?" + SERVER,
    "password as an option": r"(?i)(?:^|\s)--?" + PASSWORD + r"(?:=|\s+)(?:(?!-)[\"']?(?=\S*\d)" + BARE + r"{6,}|[\"'](?!your[_-]|[$%])[^\"'\s<>{}]{6,}[\"'])",
}
SECRETS = {name: re.compile(pattern) for name, pattern in SECRETS.items()}


def finding(place, problem, content):
    """The code depends on the content and not on its place, so it survives other edits."""
    code = hashlib.sha256((problem + "\n" + content).encode("utf-8", "replace")).hexdigest()[:12]
    return "%s%s [%s]" % (place, problem, code)


def check_text(*texts):
    """Returns the findings in a text. More than one text means different ways to read the same file."""
    found = {}
    for text in texts:
        # A colour can touch a token or sit inside it, so its place is read as a space and as nothing.
        # A link can also hold a secret in its hidden part, so the text is read as it is, too.
        for lines in dict.fromkeys((COLOUR.sub(" ", text), COLOUR.sub("", text), text.replace("\x1b", " "))):
            for number, line in enumerate(lines.splitlines(), 1):
                for part in dict.fromkeys(CONTROL.split(line) + BROKEN.split(line)):
                    for problem in problems_in(part):
                        found.setdefault((number, problem), finding("line %d: " % number, problem, line.strip()))
    return [found[key] for key in sorted(found)]


def problems_in(line):
    problems = ["looks like a " + kind for kind, pattern in SECRETS.items() if pattern.search(line)]
    if "@" in line and any(not ALLOWED_ADDRESSES.search(a) for a in ADDRESS.findall(line)):
        problems.append("contains an email address")
    if any("".join(names).lower() not in SHARED_FOLDERS for names in USER_FOLDER.findall(line)):
        problems.append("contains the name of someone's user folder")
    return problems


def check_file(name, data):
    """Returns the findings in one version of a file."""
    problems = []
    if pathlib.PurePosixPath(name).suffix.lower() in BLOCKED_TYPES:
        problems.append("file type is not allowed in the repository")
    if len(data) > MAX_BYTES:
        problems.append("larger than 2 MB")
    has_mark = data[:2] in (b"\xff\xfe", b"\xfe\xff")  # PowerShell writes UTF-16 with a mark
    # Without the zero bytes, UTF-16 text reads like normal text.
    dense = data[2 if has_mark else 0:].replace(b"\0", b"")
    binary = not has_mark and NOT_TEXT.search(dense) is not None
    if binary or b"\0" in data:
        problems += [kind for start, kind in SIGNATURES.items() if data.startswith(start)]
        problems += [kind for place, mark, kind in MARKS if data[place:][:len(mark)] == mark]
        if VENDOR in dense and binary:
            problems.append("binary file made by Microsoft")
    else:
        problems += [kind for place, mark, kind in MARKS if place == 0 and data.startswith(mark)]
    texts = [dense.decode("utf-8-sig", "replace")]
    if binary:
        texts.append(data.replace(b"\0", b"\1").decode("utf-8", "replace"))  # here a zero can also end a word
    if has_mark:
        # Another tool can have added plain text to such a file, so it is read both ways.
        texts.insert(0, data.decode("utf-16", "replace"))
    whole = hashlib.sha256(data).hexdigest()
    return ([finding("", problem, whole) for problem in dict.fromkeys(problems)]
            + ["file name, " + p for p in check_text(name, without_control(name))] + check_text(*texts))


def check_name(name, place):
    """name: a full branch or tag name. The place says which one it is, because the name is not shown."""
    return ["branch or tag name at %s, %s" % (place, p) for p in check_text(name)]


def without_control(name):
    return re.sub(r"[\x00-\x1f\x7f]", "", name)


def show_name(name, instead):
    """Names are shown in every message, so they must not contain a secret themselves."""
    plain = without_control(name)
    return instead if check_text(name) or check_text(plain) else plain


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


ACCEPTED = "guard-accepted.json"
ENVIRONMENT = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"}


class Repository:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        # Inside a folder, git would only list the files below it.
        self.folder = pathlib.Path(self.git("rev-parse", "--show-toplevel").decode("utf-8", "replace").strip())

    def git(self, *args, stdin=None, may_fail=False):
        # Without this, git shows a local replacement of a commit, but publishes the original.
        return subprocess.run(["git", "-C", str(self.folder), *args], check=not may_fail, input=stdin, env=ENVIRONMENT,
                              stdout=subprocess.PIPE).stdout

    def accepted(self, places):
        """places: commits, or "" for what is staged. Returns the codes that someone accepted with a
        reason that gets published, and the findings about the file itself."""
        codes, found = set(), []
        for place in places:
            if not self.git("ls-tree", place, ACCEPTED) if place else not self.git("ls-files", ACCEPTED):
                continue
            data = self.git("show", place + ":" + ACCEPTED)
            try:
                text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
                codes |= {code for code, reason in json.loads(text).items() if reason.strip()}
            except (ValueError, AttributeError):
                found.append(finding("commit %s: " % place[:9] if place else "", ACCEPTED + " cannot be read, it needs the form {\"code\": \"reason\"}", place))
        return codes, found

    def staged_files(self):
        """Returns (file name, object) for the files as they are staged now."""
        entries = self.git("ls-files", "--stage", "-z").decode("utf-8", "replace").split("\0")
        pairs = (entry.split("\t", 1) for entry in entries if entry)
        return {(name, about.split()[1]) for about, name in pairs if not about.startswith("160000")}

    def changed_files(self, commits):
        """Returns {(file name, object): commit} for every version of a file. The commit is where it came in."""
        raw = self.git("diff-tree", "--stdin", "-r", "-m", "--root", "--no-renames",
                       "--no-abbrev", "-z", stdin=commits).decode("utf-8", "replace").split("\0")
        files, commit, parts = {}, "", iter(raw)
        for about in parts:
            if about.startswith(":"):
                name = next(parts)
                _, mode, _, new, change = about.split()
                if change != "D" and mode != "160000":  # deleted files and submodules have no content
                    files[name, new] = commit  # the newest commit comes first, so the oldest one stays
            elif about.strip():
                commit = about.split()[0]
        return files

    def read(self, objects):
        """Yields the content of each object, one at a time."""
        with subprocess.Popen(["git", "-C", str(self.folder), "cat-file", "--batch"], env=ENVIRONMENT,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
            for name in objects:
                reader.stdin.write(name.encode() + b"\n")
                reader.stdin.flush()
                size = int(reader.stdout.readline().split()[2])
                yield reader.stdout.read(size)
                reader.stdout.read(1)

    def follow(self, tip, name):
        """A tag has an author and a message, and can point at anything. Returns its commit and the findings."""
        found, place = [], "tag " + show_name(name, tip[:9])
        while True:
            kind = self.git("cat-file", "-t", tip).decode().strip()
            if kind == "commit":
                return [tip], found
            if kind == "tree":
                return [], found + [finding(place + ": ", "points at a folder, which cannot be checked", tip)]
            data = self.git("cat-file", kind, tip)
            if kind == "blob":
                return [], found + [place + ", " + p for p in check_file("", data)]
            text = data.decode("utf-8", "replace")
            tagger = re.search(r"^tagger .*<(.*)>", text.partition("\n\n")[0], re.M)
            if tagger and not ALLOWED_ADDRESSES.search(tagger.group(1)):
                found.append(finding(place + ": ", "author uses a personal email address", tip))
            found += [place + ", " + p for p in check_text(text)]
            tip = data.split()[1].decode()

    def check(self, tips, staged):
        """tips: (object, short name). Returns the findings, how many file versions and commits
        were checked, and the commits at the tips."""
        found, starts = [], []
        for tip, name in tips:
            commits, problems = self.follow(tip, name)
            starts += commits
            found += problems
        commits = b""
        if starts:
            given = "\n".join(starts).encode() + b"\n"
            commits = self.git("rev-list", "--stdin", stdin=given)
            log = self.git("log", "--stdin", "--format=%H%n%ae%n%ce%n%an%n%cn%n%B%x00", stdin=given)
            found += check_commits(log.decode("utf-8", "replace"))
            for merge in self.git("rev-list", "--merges", "--stdin", stdin=given).decode().split():
                # Merging a signed tag copies the whole tag into the commit.
                head = self.git("cat-file", "commit", merge).decode("utf-8", "replace").partition("\n\n")[0]
                found += ["commit %s: merged tag, %s" % (merge[:9], p) for p in check_text(head.partition("\nmergetag ")[2])]
        files = {**dict.fromkeys(staged), **self.changed_files(commits)}
        order = sorted(files)
        for (name, content), data in zip(order, self.read([content for _, content in order])):
            commit = files[name, content]
            place = "%s, %s: " % ("commit " + commit[:9] if commit else "staged",
                                  show_name(name, "object %s (its name is not shown)" % content[:9]))
            found += [place + p for p in check_file(name, data)]
        return found, len(files), len(commits.split()), starts


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--push", action="store_true",
                        help="read what is pushed from standard input, as git gives it to a pre-push hook")
    parser.add_argument("--name", help="also check this branch or tag name")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")
    repo, found = Repository(args.repo), []
    if args.push:
        # Each line: local name, local object, remote name, remote object. Zeros mean "delete".
        lines = [line.split() for line in sys.stdin.buffer.read().decode("utf-8", "replace").splitlines()]
        lines = [line for line in lines if line[1].strip("0")]
        for _, tip, remote_name, _ in lines:
            found += check_name(remote_name, tip[:9])
        problems, versions, commits, starts = repo.check(
            [(tip, remote_name.split("/", 2)[-1]) for _, tip, remote_name, _ in lines], set())
        accepted, unreadable = repo.accepted(starts)
    else:
        tips = []
        head = repo.git("rev-parse", "-q", "--verify", "HEAD", may_fail=True).decode().strip()
        branch = repo.git("symbolic-ref", "-q", "HEAD", may_fail=True).decode("utf-8", "replace").strip()
        names = dict.fromkeys(name for name in (branch, args.name) if name)
        if head:  # without a commit, only the staged files count
            tags = repo.git("for-each-ref", "--format=%(objectname) %(refname:short)", "--points-at=" + head, "refs/tags")
            tips = [tuple(line.split(" ", 1)) for line in tags.decode("utf-8", "replace").splitlines()] \
                + [(head, "HEAD")]
            names.update(dict.fromkeys("refs/tags/" + name for _, name in tips[:-1]))
        for name in names:
            found += check_name(name, head[:9] or "a branch without commits")
        problems, versions, commits, _ = repo.check(tips, repo.staged_files())
        accepted, unreadable = repo.accepted([""])
    found = [p for p in found + problems if p[-13:-1] not in accepted] + unreadable
    for problem in found:
        print("BLOCKED  " + problem)
    if found:
        print("If a finding is harmless, add its code and the reason to guard-accepted.json and commit it.")
    print("guard: %d file versions and %d commits checked, %d problems" % (versions, commits, len(found)))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
