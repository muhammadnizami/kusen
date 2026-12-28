"""Tests for guard.py. Sample secrets are assembled here so this file stays clean."""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest

import guard

TOKEN = "gh" + "p_" + "a1" * 18
PASS = "pass" + "word"
ADDRESS = "someone.private" + "@" + "mail.test"
A1 = "a1" * 20
WORD = "hunter2" + "hunter2"
PICTURE = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR\1\2\xff\n"
# FSD 003, "What it stops": one line for each form. The first word is what the message has to say.
KEYS = {
    "private key": ["-----BEGIN RSA " + "PRIVATE KEY-----", "PuTTY-User-" + "Key-File-3: ssh-rsa",
                    "---- BEGIN SSH2 ENCRYPTED " + "PRIVATE KEY ----"],
    "GitHub token": [TOKEN, "github" + "_pat_" + A1],
    "GitLab or npm token": ["glp" + "at-" + A1, "np" + "m_" + A1[:36]],
    "Anthropic or OpenAI key": ["sk-" + "ant-" + A1],
    "AWS key": ["AK" + "IA" + "ABCDEFGH12345678", "AS" + "IA" + "ABCDEFGH12345678"],
    "Slack token": ["xo" + "xb-" + A1, "xa" + "pp-" + A1,
                    "https://hooks.sl" + "ack.com/services/T0001/B0001/" + A1[:24]],
    "Google key": ["AI" + "za" + A1[:35], "GOC" + "SPX-" + A1[:28]],
    "Stripe key": ["sk" + "_live_" + A1, "rk" + "_live_" + A1, "sk" + "_test_" + A1, "wh" + "sec_" + A1],
    "session token": ["ey" + "J" + A1 + ".ey" + "J" + A1 + ".x"],
    "authorization header": ["Author" + "ization: Bearer " + A1, "-H 'author" + "ization: Basic " + A1 + "'",
                             "Author" + "ization: token " + A1, "headers['Author" + "ization'] = 'Bearer " + A1 + "'",
                             "Author" + "ization: Digest username=\"me\", response=\"" + A1 + '"', "Author" + "ization: Negotiate " + A1,
                             "Author" + "ization: AWS " + A1[:20] + ":" + A1[:27] + "="],
}
PASSWORDS = [form.replace("PW", PASS).replace("VALUE", WORD) for form in (
    "PW = 'correct-horse-battery'", '"PW": "correct-horse"', "'PW' => 'correct-horse'", 'PW := "correct-horse"',
    "PW = 'costs$5%more'", "client_" + "secret = \"correct-horse\"", "pass" + "phrase = 'correct-horse'",
    "PW: VALUE", "export DB_PW=VALUE", "PW = VALUE; more", "PW = VALUE  # note", '"PW": VALUE', "# PW = VALUE",
    'const PW: &str = "correct-horse"', 'PW: str = "correct-horse"', "const PW: string = 'correct-horse'",
    'char PW[] = "correct-horse"', 'PW = b"correct-horse"', 'PW = L"correct-horse"', 'PW = String::from("correct-horse")',
    'os.environ["PW"] = "correct-horse"', '\\"PW\\": \\"correct-horse\\"', "PW=VALUE ./run.sh", "docker run -e DB_PW=VALUE image",
    "**PW:** VALUE", "**PW**: `VALUE`", "| PW | VALUE |", "| PW | `VALUE` |", "The PW: `VALUE`",
    "// PW = VALUE", "/* PW = VALUE */", "<!-- PW: VALUE -->", "x = 1  # PW: VALUE", "export PW=VALUE && run",
    "SECRET" + "_KEY = 'correct-horse'", "tool --PW 'VALUE'", "<db_PW>correct-horse</db_PW>", "<PW type='x'>correct-horse</PW>",
    "<add key='PW' value='correct-horse'/>", "to" + "ken = VALUE", "api_" + "key: VALUE", "api" + "key = VALUE", "access-" + "key = VALUE",
    "pass" + "wd = VALUE", "pw" + "d = VALUE", "<PW>correct-horse</PW>", "Server=db;User Id=me;PW=correct;", "PW=correct;Server=db",
    "host=db user=me PW=correct dbname=x", "tool --PW VALUE --more", "tool --PW=VALUE more",
    "<add key='PW' value='abc1234'/>", "tool --PW 'correct-horse'", "host=db sec" + "ret=correct;", "pass" + "wd=correct;Ser" + "ver=db",
    "uid=me to" + "ken=correct", "db://" + "me:pa$$word" + "@localhost/x", "db://" + "me:pass{w}<rd" + "@localhost/x",
    "db://" + "me:hunter2" + "@localhost/x", "redis://" + ":hunter2" + "@localhost/0")]
FOLDERS = [form.replace("NAME", "janedoe") for form in (
    "C:\\Users\\NAME\\x", "C:\\\\Users\\\\NAME", "/c/Users/NAME/x", "in /home/NAME/x", "C:\\users\\NAME", "C:\\USERS\\NAME",
    "\\Users\\NAME\\x", "/Users/NAME/x", "file:///home/NAME/x", "-I/home/NAME/include", "[/home/NAME]",
    "\\\\wsl$\\Ubuntu\\home\\NAME", "C:\\Documents and Settings\\NAME", "\\\\server\\Users\\NAME",
    "E:\\backup\\Users\\NAME")]
# FSD 003, "What it stops": how each kind of file begins.
FILES = {
    "Windows program": [b"MZ\x90\0"], "Linux program": [b"\x7fELF\2"],
    "installer or an old Office file": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1\0"],
    "cursor": [b"\0\0\2\0\1\0", b"RIFF\1\2\0\0ACONLIST"],
    "debug file": [b"Microsoft C/C++ MSF 7.00\r\n\x1aDS\0"],
    "font": [b"\0\1\0\0\0", b"OTTO\0", b"ttcf\0", b"wOFF\0", b"wOF2\0"],
    "archive": [b"PK\3\4", b"7z\xbc\xaf\x27\x1c\0", b"Rar!\x1a\7", b"\x1f\x8b\x08\0", b"\xfd7zXZ\0", b"BZh9\1",
                b"\x28\xb5\x2f\xfd\0", b"MSCF\0", b"name".ljust(257, b"\0") + b"ustar\x0000"],
    "package": [b"!<arch>\ndebian-binary", b"\xed\xab\xee\xdb\3\0"],
    "disk image": [b"\0" * 32769 + b"CD001\1", b"MSWIM\0\0\0", b"conectix\0", b"\0" * 1024 + b"conectix" + b"\0" * 504,
                   b"vhdxfile\0", b"KDMV\1\0", b"# Disk DescriptorFile\nversion=1", b"QFI\xfb\0",
                   b"\0" * 64 + b"\x7f\x10\xda\xbe", b"\0" * 510 + b"\x55\xaa", b"\0" * 1080 + b"\x53\xef"],
}


class CheckFile(unittest.TestCase):
    def assertFinds(self, text, name, data):
        found = guard.check_file(name, data)
        self.assertTrue(any(text in p for p in found), "%r not in %r" % (text, found))

    def test_clean_text_passes(self):
        text = "\n".join([
            "Contact noreply@github.com or someone@example.com",
            PASS + " = read_from_user()", PASS + ": ${{ secrets.KEY }}", PASS + " = previous_value",
            "tokens = 12345678", "the token: a word", "/home/user/.wine and C:\\Users\\Public",
            "publicKeyToken='6595b64144ccf1df'", "git@github.com:someone/kusen.git", "icon@2x.png", "logo@dark.png icon@2x.ico",
            "getty@tty1.slice a@b.path a@b.automount a@b.socket a@b.timer a@b.target a@b.mount git@gitlab.com:x",
            "connect(host=host, user=user, %s=%s)" % (PASS, PASS), "host=localhost %s=None" % PASS, "sk-" + "spinner-circle-fade-dot",
            "No-Reply@service.test and donotreply@service.test", "C:\\Users\\...\\x and C:\\Users\\<name>",
            "https://github.com/users/someone/projects/2 and https://site.test/home/page",
            "| " + PASS + " | the word that is typed at the start |", "**" + PASS + ":** ask your admin", "f(" + PASS + "=value2long)",
            "tool --" + PASS + " \"$SECRET_1\" --token ${{ secrets.X1 }}", "--" + "token-count 12345678",
            PASS + " = '%SECRET_1%'", "<" + PASS + "></" + PASS + ">", "Author" + "ization: Bearer $TOKEN",
            "C:\\Users\\All Users", "token = 0x00000008", "https://me:$SECRET" + "@localhost and https://me:<" + PASS + ">@localhost and https://me:{secret}" + "@localhost",
            "connect host=db tok" + "en=secret", "tool --" + PASS + " '%SECRET_1%' and --" + PASS + " 'your_secret'", "Author" + "ization: only administrators can do this", "api_" + "key = 'YOUR_API_KEY'",
        ])
        self.assertEqual(guard.check_file("a.md", text.encode()), [])
        self.assertEqual(guard.check_file("a.md", b"MZ is how a Windows program starts"), [])

    def test_keys_and_tokens(self):
        for kind, lines in KEYS.items():
            for line in lines:
                self.assertFinds("looks like a " + kind, "k", line.encode())
        self.assertFinds("GitHub token", "terminal.log", b"\x1b[0m\0" + TOKEN.encode())
        self.assertFinds("looks like a GitHub token", "a.png", PICTURE + TOKEN.encode())
        self.assertFinds("file name, line 1", TOKEN, b"")

    def test_passwords_in_many_forms(self):
        for line in PASSWORDS:
            for text in (line, line.replace(PASS, PASS.upper())):
                self.assertFinds("looks like a " + PASS, "k", text.encode())

    def test_files_that_are_not_text_are_searched_too(self):
        for line in [line for forms in KEYS.values() for line in forms] + PASSWORDS + FOLDERS + [ADDRESS]:
            for before, after in ((b"", b"\1\2"), (b"key\0", b"\0"), (b"\xff\xfe", b"\xff\x9c")):
                self.assertEqual(len(guard.check_file("a.png", PICTURE + before + line.encode() + after)), 1, (before, line))
            self.assertEqual(len(guard.check_file("a.log", b"one\x0f\n" + line.encode())), 1, line)

    def test_colours_and_marks_do_not_hide_anything(self):
        split = "\x1b[1;31m" + TOKEN[:9] + "\x1b[m" + TOKEN[9:]
        self.assertFinds("line 2: looks like a GitHub token", "a.log", ("x\n" + split).encode())
        for line in [line for forms in KEYS.values() for line in forms] + PASSWORDS + FOLDERS + [ADDRESS]:
            for text in ("\x1b[1;31m" + line + "\x1b[m", line[:len(line) // 2] + "\x1b[1m" + line[len(line) // 2:]):
                self.assertTrue(guard.check_file("a.log", text.encode()), repr(text))
        for colour in ("\x1b[38:5:1m", "\x1b(B\x1b[m", "\x1b]0;title\x07", "\x1b]8;;https://x.test\x1b\\"):
            for text in (colour + TOKEN, TOKEN[:9] + colour + TOKEN[9:]):
                self.assertFinds("GitHub token", "a.log", text.encode())
        self.assertFinds("GitHub token", "a.log", ("\x1b]8;;https://x.test/" + TOKEN + "\x1b\\link").encode())
        self.assertFinds("looks like a " + PASS, "a.txt", b"\xef\xbb\xbf" + (PASS + ": " + WORD).encode())
        self.assertFinds("user folder", "a.txt", b"\xef\xbb\xbf/home/janedoe/x")
        self.assertFinds("GitHub token", "a.txt", "wide\n".encode("utf-16") + TOKEN.encode())

    def test_each_problem_of_a_line_is_reported_once(self):
        for data in (TOKEN.encode("utf-16"), ("\x1b[1m" + TOKEN).encode()):
            self.assertEqual(len(guard.check_file("a.txt", data)), 1)

    def test_everything_behind_two_megabytes_is_searched(self):
        data = b"a\n" * (guard.MAX_BYTES // 2 + 1) + TOKEN.encode()
        self.assertFinds("looks like a GitHub token", "big.txt", data)

    def test_text_written_by_powershell(self):
        for encoding in ("utf-16", "utf-16-le", "utf-16-be"):
            self.assertFinds("GitHub token", "k.txt", TOKEN.encode(encoding))
            self.assertFinds("email address", "k.txt", ADDRESS.encode(encoding))
            self.assertFinds("looks like a " + PASS, "k.txt", (PASS + ": " + WORD).encode(encoding))
        self.assertFinds("GitHub token", "k.txt", ("\u0131\n" + TOKEN).encode("utf-16"))

    def test_finding_never_shows_what_it_found(self):
        found = guard.check_file("a.md", (ADDRESS + "\n" + TOKEN).encode())
        self.assertEqual([p[:-15] for p in found],
                         ["line 1: contains an email address", "line 2: looks like a GitHub token"])

    def test_user_folders(self):
        for path in FOLDERS:
            self.assertFinds("user folder", "a.md", path.encode())

    def test_service_names_are_not_addresses(self):
        self.assertEqual(guard.check_file("a.sh", b"systemctl mask getty@tty1.service\n"), [])
        hidden = b"me" + b"@" + b"tty1.service.mail.test"
        self.assertFinds("email address", "a.sh", hidden)
        self.assertFinds("email address", "a.sh", b"me" + b"@" + b"10x.com")

    def test_programs_archives_and_fonts_under_any_name(self):
        for kind, starts in FILES.items():
            for start in starts:
                self.assertFinds("is a", "notes.txt", start)
                self.assertFinds(kind, "notes.txt", start)
        self.assertFinds("not allowed", "x.DLL", b"")
        for ending in ("exe", "msi", "pdb", "ttf", "woff2", "cur", "ani", "zip", "tar", "deb", "rpm", "iso", "vdi", "vmdk", "qcow2"):
            self.assertFinds("not allowed", "x." + ending, b"")

    def test_microsoft_binary_in_both_encodings(self):
        for encoding in ("ascii", "utf-16-le"):
            data = b"\0\1" + guard.VENDOR.decode().encode(encoding)
            self.assertFinds("made by Microsoft", "thing.bin", data)

    def test_picture_passes(self):
        self.assertEqual(guard.check_file("a.png", b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR\0\0\5\0"), [])

    def test_large_file(self):
        self.assertFinds("2 MB", "big.txt", b"a" * (guard.MAX_BYTES + 1))

    def test_one_very_long_line_is_fast(self):
        repeated = (PASS + "=1", PASS + "='a", "server=a;", "ey" + "J", "ey" + "Ja1a1a1a1a.", "://a:b", "a@a.", "<" + PASS + ">a",
                    "--" + PASS + " ", "/home/", "\x1b[1")
        for letter in (b"a", b" ", b"-", b":", *(text.encode() for text in repeated)):
            started = time.time()
            guard.check_file("long.txt", letter * ((guard.MAX_BYTES - 9) // len(letter)) + b"@")
            self.assertLess(time.time() - started, 10, letter)


class Repository(unittest.TestCase):
    """Runs the guard on real commits, the way the hook and GitHub do."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        (self.folder / "no-settings").touch()
        self.environment = {
            **os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(self.folder / "no-settings"),
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "noreply@github.com",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "noreply@github.com",
        }
        self.git("init", "-q", "--bare", "remote.git")
        self.git("init", "-q", "work")
        self.repo = self.folder / "work"
        self.git("remote", "add", "origin", "../remote.git")
        self.commit("start", "a.txt", "fine")
        self.git("push", "-q", "origin", "HEAD:main")

    def git(self, *args, **variables):
        folder = getattr(self, "repo", self.folder)
        return subprocess.run(["git", *args], cwd=str(folder), env={**self.environment, **variables}, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode()

    def commit(self, message, name, content, **variables):
        (self.repo / name).write_text(content, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message, **variables)

    def guard(self, push=None, name="refs/heads/x", on_github=None):
        """Checks the branch, or what a push of the given commit or tag would publish."""
        command = [sys.executable, guard.__file__, "--repo", str(self.repo)]
        if on_github is not None:
            command += ["--name", on_github]
        if push is not None:
            command.append("--push")
            push = "%s %s %s %s\n" % (name, self.git("rev-parse", push).strip(), name, "0" * 40)
        done = subprocess.run(command, input=(push or "").encode(), env=self.environment, stdout=subprocess.PIPE)
        return done.returncode, done.stdout.decode().replace("\r\n", "\n")

    def assertBlocked(self, reason, push="HEAD", name="refs/heads/x"):
        for how in (None, push):
            code, output = self.guard(how, name)
            self.assertEqual(code, 1, output)
            self.assertIn(reason, output)

    def test_clean_repository_passes(self):
        self.commit("more", "b.txt", "also fine")
        self.assertEqual(self.guard()[0], 0)
        self.assertEqual(self.guard("HEAD"), (0, "guard: 2 file versions and 2 commits checked, 0 problems\n"))

    def test_secret_that_was_removed_later(self):
        self.commit("oops", "a.txt", TOKEN)
        self.commit("clean", "a.txt", "fine")
        self.assertBlocked("a.txt: line 1: looks like a GitHub token")
        self.commit("large", "b.txt", "a\n" * (guard.MAX_BYTES // 2 + 1) + TOKEN)
        self.assertBlocked("b.txt: line %d: looks like a GitHub token" % (guard.MAX_BYTES // 2 + 2))

    def test_secret_that_was_cleaned_on_disk_only(self):
        self.commit("oops", "a.txt", TOKEN)
        (self.repo / "a.txt").write_text("fine", encoding="utf-8")
        self.assertBlocked("a.txt: line 1: looks like a GitHub token")

    def test_secret_that_was_only_in_a_merge(self):
        self.git("checkout", "-q", "-b", "side")
        self.commit("side", "b.txt", "side")
        self.git("checkout", "-q", "-")
        self.commit("main", "c.txt", "main")
        self.git("merge", "-q", "--no-commit", "side")
        self.commit("merge", "b.txt", TOKEN)
        self.commit("clean", "b.txt", "side")
        self.assertBlocked("b.txt: line 1: looks like a GitHub token")

    def test_two_names_for_the_same_content(self):
        self.commit("one", "b.txt", "same")
        self.commit("two", "b.dll", "same")
        self.assertBlocked("b.dll: file type is not allowed")

    def test_commit_message_and_addresses(self):
        self.commit("thanks to " + ADDRESS, "a.txt", "x")
        self.assertBlocked("message, line 1: contains an email address")
        for how in (None, "HEAD"):
            self.assertNotIn(ADDRESS, self.guard(how)[1])
        self.commit("fine", "a.txt", "y", GIT_COMMITTER_EMAIL=ADDRESS)
        self.assertBlocked("uses a personal email address")
        self.commit("fine", "a.txt", "z", GIT_AUTHOR_NAME=ADDRESS)
        self.assertBlocked("author or committer name, line 1: contains an email address")
        self.commit("fine", "a.txt", "w", GIT_AUTHOR_EMAIL=ADDRESS)
        commit = self.git("rev-parse", "HEAD").strip()[:9]
        self.assertBlocked("commit %s: author or committer uses a personal" % commit)
        for how in (None, "HEAD"):
            self.assertNotIn(ADDRESS, self.guard(how)[1])

    def test_tag_inside_a_merge(self):
        # Merging a signed tag copies the whole tag into the commit.
        head = self.git("rev-parse", "HEAD").strip()
        tag = "object %s\ntype commit\ntag v1\ntagger T <%s> 1 +0000\n\nfirst" % (head, ADDRESS)
        person = "T <noreply@github.com> 1 +0000"
        text = "tree %s\nparent %s\nparent %s\nauthor %s\ncommitter %s\nmergetag %s\n\nmerge\n" % (
            self.git("rev-parse", "HEAD^{tree}").strip(), head, head, person, person, tag.replace("\n", "\n "))
        (self.folder / "merge").write_bytes(text.encode())
        self.git("reset", "-q", "--hard", self.git("hash-object", "-t", "commit", "-w", "../merge").strip())
        self.assertBlocked("merged tag, line")

    def test_first_commit(self):
        self.git("checkout", "-q", "--orphan", "new")
        self.commit("first", "a.txt", TOKEN)
        self.commit("clean", "a.txt", "fine")
        self.assertBlocked("a.txt: line 1: looks like a GitHub token")

    def test_what_is_already_on_the_remote_is_checked_again(self):
        # The remote's address can have changed, and then nothing is there yet.
        self.commit("oops", "a.txt", TOKEN)
        self.git("push", "-q", "origin", "HEAD:main")
        self.assertBlocked("a.txt: line 1: looks like a GitHub token")

    def test_tags(self):
        self.git("tag", "-a", "v1", "-m", "first", GIT_COMMITTER_EMAIL=ADDRESS)
        self.assertBlocked("tag v1, line 4: contains an email address", push="v1", name="refs/tags/v1")
        self.git("tag", "-a", "v2", "-m", "second", "v1")
        self.assertIn("contains an email address", self.guard("v2")[1])
        (self.repo / "b.txt").write_text(TOKEN, encoding="utf-8")
        self.git("tag", "file", self.git("hash-object", "-w", "b.txt").strip())
        self.assertIn("tag file, line 1: looks like a GitHub token", self.guard("file", "refs/tags/file")[1])
        self.git("tag", "-a", "v3", "-m", "third", GIT_COMMITTER_EMAIL="me@pc")
        self.assertIn("personal email address", self.guard("v3", "refs/tags/v3")[1])
        self.git("tag", "folder", "HEAD^{tree}")
        self.assertIn("tag folder: points at a folder", self.guard("folder", "refs/tags/folder")[1])

    def test_branch_name(self):
        for name in ("refs/heads/" + ADDRESS, "refs/tags/" + ADDRESS):
            for code, output in (self.guard("HEAD", name), self.guard(on_github=name)):
                self.assertEqual(code, 1)
                self.assertIn("branch or tag name", output)
                self.assertIn(self.git("rev-parse", "HEAD").strip()[:9], output)
                self.assertNotIn(ADDRESS, output)
        self.assertEqual(self.guard(on_github="refs/heads/main")[0], 0)
        self.git("tag", ADDRESS)
        self.assertIn("branch or tag name", self.guard()[1])
        self.git("tag", "-d", ADDRESS)
        self.assertEqual(self.guard()[0], 0)
        self.git("checkout", "-q", "-b", ADDRESS)
        self.assertIn("branch or tag name", self.guard()[1])

    def test_c4_to_c6_every_form_is_found_and_never_shown(self):
        lines = [line for forms in KEYS.values() for line in forms] + PASSWORDS + FOLDERS + [ADDRESS]
        self.commit("text", "a.txt", "\n".join(lines))
        (self.repo / "wide.txt").write_bytes("\n".join(lines).encode("utf-16"))
        files = [start for starts in FILES.values() for start in starts]
        for number, start in enumerate(files):
            (self.repo / ("harmless-%d.txt" % number)).write_bytes(start)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "files")
        self.git("rm", "-q", "-r", ".")
        self.commit("clean", "b.txt", "fine")
        for how in (None, "HEAD"):
            code, output = self.guard(how)
            self.assertEqual(code, 1)
            for name in ("a.txt", "wide.txt"):
                for number in range(1, len(lines) + 1):
                    self.assertIn("%s: line %d: " % (name, number), output, lines[number - 1])
            for number in range(len(files)):
                self.assertIn("harmless-%d.txt: is a" % number, output, files[number][:20])
            for secret in (TOKEN, WORD, A1, "correct", "hunter2", "janedoe", ADDRESS):
                self.assertNotIn(secret, output)

    def test_a_secret_in_a_file_name_is_not_shown(self):
        self.commit("oops", TOKEN + ".txt", TOKEN + "\nx")
        self.commit("more", "b.txt", "fine")
        for how in (None, "HEAD"):
            code, output = self.guard(how)
            self.assertEqual(code, 1)
            self.assertNotIn(TOKEN, output)
            self.assertIn("file name, line 1: looks like a GitHub token", output)
            self.assertIn("commit %s, " % self.git("rev-parse", "HEAD~").strip()[:9], output)
            self.assertIn("object " + self.git("rev-parse", "HEAD:%s.txt" % TOKEN).strip()[:9], output)

    def test_a_finding_names_the_commit_it_came_in_with(self):
        self.commit("oops", "a.txt", TOKEN)
        commit = self.git("rev-parse", "HEAD").strip()[:9]
        self.commit("clean", "a.txt", "fine")
        self.assertBlocked("commit %s, a.txt: line 1: looks like a GitHub token" % commit)
        (self.repo / "b.txt").write_text(TOKEN, encoding="utf-8")
        self.git("add", "-A")
        self.assertIn("staged, b.txt: line 1", self.guard()[1])

    def test_a_replaced_commit_does_not_hide_the_real_one(self):
        clean = self.git("rev-parse", "HEAD").strip()
        self.commit("oops", "a.txt", TOKEN)
        self.git("replace", "HEAD", clean)
        self.assertIn("GitHub token", self.guard("HEAD")[1])

    def test_from_a_folder_inside_the_repository(self):
        (self.repo / "b.txt").write_text(TOKEN, encoding="utf-8")
        self.git("add", "-A")
        top, inside = self.repo, self.repo / "inside"
        inside.mkdir()
        self.repo = inside
        self.assertIn("staged, b.txt: line 1", self.guard()[1])
        self.repo = top

    def test_control_characters_in_names_are_not_printed(self):
        name = TOKEN[:9] + "\n" + TOKEN[9:]
        entry = "100644 blob %s\t%s\0" % (self.git("hash-object", "-w", "a.txt").strip(), name)
        # Windows cannot have such a file, but its git can publish one.
        tree = subprocess.run(["git", "mktree", "-z"], input=entry.encode(), cwd=str(self.repo), env=self.environment,
                              check=True, stdout=subprocess.PIPE).stdout.decode().strip()
        code, output = self.guard(self.git("commit-tree", "-m", "odd", tree).strip())
        self.assertEqual(code, 1)
        self.assertNotIn(TOKEN[9:], output)

    def test_deleted_files_and_submodules_pass(self):
        self.git("rm", "-q", "a.txt")
        self.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",module")
        self.git("commit", "-q", "-m", "module")
        self.assertEqual((self.guard()[0], self.guard("HEAD")[0]), (0, 0))

    def test_new_branch_without_commits(self):
        self.git("checkout", "-q", "--orphan", "new")
        self.assertEqual(self.guard()[0], 0)
        (self.repo / "a.txt").write_text(TOKEN, encoding="utf-8")
        self.git("add", "-A")
        self.assertIn("staged, a.txt: line 1", self.guard()[1])

    def test_repository_without_commits(self):
        self.git("init", "-q", "new")
        self.repo = self.repo / "new"
        self.assertEqual(self.guard()[0], 0)
        (self.repo / "a.txt").write_text(TOKEN, encoding="utf-8")
        self.git("add", "-A")
        self.assertEqual(self.guard()[0], 1)

    def test_accepted_finding(self):
        self.commit("oops", "a.txt", "fine\n" + TOKEN)
        code = self.guard()[1].split("[")[1][:12]
        self.commit("move it", "a.txt", "more\nlines\n" + TOKEN)
        for reason, blocked in (("", 1), (" ", 1), ("A sample from the manual", 0)):
            (self.repo / "guard-accepted.json").write_text(json.dumps({code: reason}), encoding="utf-8")
            self.assertEqual((self.guard()[0], self.guard("HEAD")[0]), (1, 1), "not committed")
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "accept")
            self.assertEqual((self.guard()[0], self.guard("HEAD")[0]), (blocked, blocked), reason)
        for encoding in ("utf-8-sig", "utf-16"):  # as PowerShell writes it
            (self.repo / "guard-accepted.json").write_text(json.dumps({code: "A sample"}), encoding=encoding)
            self.git("commit", "-q", "-am", "accept")
            self.assertEqual((self.guard()[0], self.guard("HEAD")[0]), (0, 0), encoding)
        for damaged in ("{", "[]", '{"%s": 5}' % code):
            self.commit("damage it", "guard-accepted.json", damaged)
            code_, output = self.guard("HEAD")
            self.assertEqual(code_, 1)
            self.assertIn("guard-accepted.json", output)
            self.assertIn("cannot be read", output)
            self.assertIn("commit " + self.git("rev-parse", "HEAD").strip()[:9], output)

    def test_accepted_branch_name(self):
        name = "refs/heads/" + ADDRESS
        code = self.guard("HEAD", name)[1].split("[")[1][:12]
        self.commit("accept", "guard-accepted.json", json.dumps({code: "A sample"}))
        self.assertEqual((self.guard("HEAD", name)[0], self.guard(on_github=name)[0]), (0, 0))

    def test_hook_stops_a_real_push(self):
        hooks = pathlib.Path(guard.__file__).resolve().parent.parent / ".githooks"
        self.git("config", "core.hooksPath", hooks.as_posix())
        self.commit("fine", "b.txt", "fine")
        self.git("push", "-q", "origin", "HEAD:main")
        self.commit("oops", "b.txt", TOKEN)
        with self.assertRaises(subprocess.CalledProcessError) as stopped:
            self.git("push", "-q", "origin", "HEAD:main")
        self.assertIn(b"looks like a GitHub token", stopped.exception.stdout + stopped.exception.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "main").split()[0], self.git("rev-parse", "HEAD~").strip())

    def test_staged_file(self):
        (self.repo / "b.txt").write_text(TOKEN, encoding="utf-8")
        self.git("add", "-A")
        self.assertEqual(self.guard()[0], 1)

    def test_what_a_push_does_not_publish_is_ignored(self):
        self.git("checkout", "-q", "-b", "private")
        self.commit("private", "b.txt", TOKEN)
        self.git("checkout", "-q", "-")
        self.assertEqual((self.guard()[0], self.guard("HEAD")[0]), (0, 0))

    def test_deleting_a_branch_passes(self):
        done = subprocess.run([sys.executable, guard.__file__, "--repo", str(self.repo), "--push"],
                              input=b"(delete) %s refs/heads/x %s\n" % (b"0" * 40, b"1" * 40), env=self.environment,
                              stdout=subprocess.PIPE)
        self.assertEqual(done.returncode, 0)


class Workflows(unittest.TestCase):
    """C9. The way GitHub starts the check."""

    def test_nothing_can_keep_the_check_from_running(self):
        folder = pathlib.Path(guard.__file__).resolve().parent.parent / ".github" / "workflows"
        for name in ("tests.yml", "guard.yml"):
            jobs = re.split(r"(?m)^  (?=\w+:$)", (folder / name).read_text(encoding="utf-8").partition("\njobs:\n")[2])
            job, = [job for job in jobs if job.startswith("guard:")]
            self.assertNotIn("needs:", job, name)
            self.assertIn("NAME: ${{ github.head_ref || github.ref }}", job, name)
            self.assertEqual(len(re.findall(r"(?:- |  )run:", job)), 1, name)
            self.assertRegex(job, r'guard\.py .*--name "\$NAME"', name)


if __name__ == "__main__":
    unittest.main()
