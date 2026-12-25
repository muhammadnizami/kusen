"""Tests for guard.py. Sample secrets are assembled here so this file stays clean."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

import guard

TOKEN = "gh" + "p_" + "a1" * 18
PASS = "pass" + "word"
ADDRESS = "someone.private" + "@" + "mail.test"


class CheckFile(unittest.TestCase):
    def assertFinds(self, text, name, data):
        found = guard.check_file(name, data)
        self.assertTrue(any(text in p for p in found), "%r not in %r" % (text, found))

    def test_clean_text_passes(self):
        text = "\n".join([
            "Contact noreply@github.com or someone@example.com",
            PASS + " = read_from_user()", PASS + ": ${{ secrets.KEY }}", PASS + " = previous_value",
            "tokens = 12345678", "the token: a word", "/home/user/.wine and C:\\Users\\Public",
            "publicKeyToken='6595b64144ccf1df'", "git@github.com:someone/kusen.git", "icon@2x.png",
            "C:\\Users\\All Users", "token = 0x00000008", "api_" + "key = 'YOUR_API_KEY'",
        ])
        self.assertEqual(guard.check_file("a.md", text.encode()), [])
        self.assertEqual(guard.check_file("a.md", b"MZ is how a Windows program starts"), [])

    def test_keys_and_tokens(self):
        self.assertFinds("private key", "k", b"-----BEGIN RSA " + b"PRIVATE KEY-----")
        self.assertFinds("GitHub token", "k", TOKEN.encode())
        self.assertFinds("Anthropic or OpenAI key", "k", b"sk-" + b"ant-" + b"a1" * 20)
        self.assertFinds("GitLab or npm token", "k", b"glp" + b"at-" + b"a1" * 10)
        self.assertFinds("GitHub token", "terminal.log", b"\x1b[0m\0" + TOKEN.encode())
        self.assertFinds("contains a GitHub token", "a.png", b"\x89PNG\r\n\x1a\n\0" + TOKEN.encode())
        self.assertFinds("file name, line 1", TOKEN, b"")
        self.assertFinds("session token", "k", b"ey" + b"J" + b"a1" * 9 + b".ey" + b"J" + b"a1" * 9 + b".x")

    def test_passwords_in_many_forms(self):
        for line in (PASS + " = 'correct-horse-battery'", '"%s": "correct-horse"' % PASS,
                     "DB_%s=\"correct-horse\"" % PASS.upper(), "client_" + "secret = \"correct-horse\"",
                     PASS + ": hunter2hunter2", "export DB_%s=hunter2hunter2" % PASS.upper(),
                     PASS + " = hunter2hunter2; more", PASS + " = hunter2hunter2  # note",
                     "db://" + "me:hunter2" + "@localhost/x"):
            self.assertFinds("looks like a " + PASS, "k", line.encode())

    def test_text_written_by_powershell(self):
        for encoding in ("utf-16", "utf-16-le", "utf-16-be"):
            self.assertFinds("GitHub token", "k.txt", TOKEN.encode(encoding))
            self.assertFinds("email address", "k.txt", ADDRESS.encode(encoding))
        self.assertFinds("GitHub token", "k.txt", ("\u0131\n" + TOKEN).encode("utf-16"))

    def test_finding_never_shows_what_it_found(self):
        found = guard.check_file("a.md", (ADDRESS + "\n" + TOKEN).encode())
        self.assertEqual([p[:-15] for p in found],
                         ["line 1: contains an email address", "line 2: looks like a GitHub token"])

    def test_user_folders(self):
        for path in ("C:\\Users\\%s\\x", "C:\\\\Users\\\\%s", "/c/Users/%s/x", "in /home/%s/x", "C:\\users\\%s"):
            self.assertFinds("user folder", "a.md", (path % "someone").encode())

    def test_service_names_are_not_addresses(self):
        self.assertEqual(guard.check_file("a.sh", b"systemctl mask getty@tty1.service\n"), [])
        hidden = b"me" + b"@" + b"tty1.service.mail.test"
        self.assertFinds("email address", "a.sh", hidden)

    def test_programs_archives_and_fonts_under_any_name(self):
        self.assertFinds("Windows program", "notes.txt", b"MZ\x90\0")
        self.assertFinds("Linux program", "notes.txt", b"\x7fELF\2")
        self.assertFinds("archive", "notes.txt", b"PK\3\4")
        self.assertFinds("font", "notes.txt", b"\0\1\0\0\0")
        self.assertFinds("not allowed", "x.DLL", b"")

    def test_microsoft_binary_in_both_encodings(self):
        for encoding in ("ascii", "utf-16-le"):
            data = b"\0\1" + guard.VENDOR.decode().encode(encoding)
            self.assertFinds("made by Microsoft", "thing.bin", data)

    def test_picture_passes(self):
        self.assertEqual(guard.check_file("a.png", b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR\0\0\5\0"), [])

    def test_large_file(self):
        self.assertFinds("2 MB", "big.txt", b"a" * (guard.MAX_BYTES + 1))

    def test_one_very_long_line_is_fast(self):
        for letter in (b"a", b" ", b"-", b":"):
            started = time.time()
            guard.check_file("long.txt", letter * (guard.MAX_BYTES - 9) + b"@")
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

    def guard(self, push=None, name="refs/heads/x"):
        """Checks the branch, or what a push of the given commit or tag would publish."""
        command = [sys.executable, guard.__file__, "--repo", str(self.repo)]
        if push is not None:
            command.append("--push")
            push = "%s %s %s %s\n" % (name, self.git("rev-parse", push).strip(), name, "0" * 40)
        done = subprocess.run(command, input=(push or "").encode(), env=self.environment, stdout=subprocess.PIPE)
        return done.returncode, done.stdout.decode().replace("\r\n", "\n")

    def assertBlocked(self, reason, push="HEAD"):
        for how in (None, push):
            code, output = self.guard(how)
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
        self.commit("fine", "a.txt", "y", GIT_COMMITTER_EMAIL=ADDRESS)
        self.assertBlocked("uses a personal email address")
        self.commit("fine", "a.txt", "z", GIT_AUTHOR_NAME=ADDRESS)
        self.assertBlocked("author or committer name, line 1: contains an email address")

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
        self.assertBlocked("tag, line 4: contains an email address", push="v1")
        self.git("tag", "-a", "v2", "-m", "second", "v1")
        self.assertIn("contains an email address", self.guard("v2")[1])
        (self.repo / "b.txt").write_text(TOKEN, encoding="utf-8")
        self.git("tag", "file", self.git("hash-object", "-w", "b.txt").strip())
        self.assertIn("tag, line 1: looks like a GitHub token", self.guard("file")[1])

    def test_branch_name(self):
        self.assertIn("branch or tag name", self.guard("HEAD", "refs/heads/" + ADDRESS)[1])

    def test_accepted_finding(self):
        self.commit("oops", "a.txt", "fine\n" + TOKEN)
        code = self.guard()[1].split("[")[1][:12]
        self.commit("move it", "a.txt", "more\nlines\n" + TOKEN)
        for reason, blocked in (("", 1), (" ", 1), ("A sample from the manual", 0)):
            (self.repo / "guard-accepted.json").write_text(json.dumps({code: reason}), encoding="utf-8")
            self.assertEqual((self.guard()[0], self.guard("HEAD")[0]), (blocked, blocked), reason)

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


if __name__ == "__main__":
    unittest.main()
