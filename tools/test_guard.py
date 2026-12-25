"""Tests for guard.py. Sample secrets are assembled here so this file stays clean."""
import time
import unittest

import guard


class CheckFile(unittest.TestCase):
    def assertFinds(self, text, name, data):
        self.assertTrue(any(text in p for p in guard.check_file(name, data)),
                        guard.check_file(name, data))

    def test_clean_text_passes(self):
        text = b"Contact noreply@github.com or someone@example.com\npassword = read_from_user()\n"
        self.assertEqual(guard.check_file("a.md", text), [])

    def test_secrets(self):
        self.assertFinds("private key", "k", b"-----BEGIN RSA " + b"PRIVATE KEY-----")
        self.assertFinds("GitHub token", "k", b"gh" + b"p_" + b"a1" * 18)
        self.assertFinds("Anthropic key", "k", b"sk-" + b"ant-" + b"a1" * 20)
        self.assertFinds("password", "k", b"pass" + b"word = 'correct-horse-battery'")

    def test_finding_never_shows_the_address(self):
        address = "someone.private" + "@" + "mail.test"
        found = guard.check_file("a.md", address.encode())
        self.assertEqual(found, ["line 1: contains an email address"])

    def test_service_names_are_not_addresses(self):
        self.assertEqual(guard.check_file("a.sh", b"systemctl mask getty@tty1.service\n"), [])
        hidden = b"me" + b"@" + b"tty1.service.mail.test"
        self.assertFinds("email address", "a.sh", hidden)

    def test_windows_program_under_any_name(self):
        self.assertFinds("Windows program", "notes.txt", b"MZ\x90\0")
        self.assertFinds("not allowed", "x.DLL", b"")

    def test_microsoft_binary_in_both_encodings(self):
        for encoding in ("ascii", "utf-16-le"):
            data = b"\0\1" + guard.VENDOR.encode(encoding)
            self.assertFinds("made by Microsoft", "thing.bin", data)

    def test_large_file(self):
        self.assertFinds("2 MB", "big.txt", b"a" * (guard.MAX_BYTES + 1))

    def test_one_very_long_line_is_fast(self):
        started = time.time()
        guard.check_file("long.txt", b"a" * (guard.MAX_BYTES - 9) + b"@")
        self.assertLess(time.time() - started, 10)


class CheckCommits(unittest.TestCase):
    def test_only_private_addresses_pass(self):
        good = "abc123 1+me@users.noreply.github.com noreply@github.com"
        bad = "def456 me" + "@" + "mail.test noreply@github.com"
        self.assertEqual(guard.check_commits(good), [])
        self.assertEqual(len(guard.check_commits(good + "\n" + bad)), 1)


if __name__ == "__main__":
    unittest.main()
