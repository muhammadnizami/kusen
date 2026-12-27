"""Tests for run_vm.py. A small Python program stands in for the virtual machine."""
import pathlib
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

import run_vm


DONE = "RUN-BEGIN\na = 1\n# finished\n\nRUN-END 0\n"


class Run(unittest.TestCase):
    def run_machine(self, sent, then="", earlier=""):
        """Sends the text, runs the Python code in 'then', and returns the outcome and the results."""
        with tempfile.TemporaryDirectory() as folder:
            out = pathlib.Path(folder)
            (out / "results.txt").write_text("a.old = result\n")
            (out / "port.log").write_bytes(earlier.encode())
            send = "open(%r, 'wb').write(%r)" % (str(out / "port.log"), sent.encode("utf-8", "surrogateescape"))
            script = "import time; %s; %s" % (send if sent else "pass", then)
            with mock.patch.multiple(run_vm, START_SECONDS=2, STOP_SECONDS=1, PAUSE_SECONDS=0.05):
                problem = run_vm.run([sys.executable, "-c", script], out, 1)
            return problem, (out / "results.txt").read_bytes().decode("utf-8", "surrogateescape")

    def test_normal_end(self):
        self.assertEqual(self.run_machine("noise\nRUN-BEGIN\na = 1\nb = 2\n# finished\n\nRUN-END 0\n"),
                         (None, "a = 1\nb = 2\n# finished\n"))

    def test_answers_are_not_changed(self):
        self.assertEqual(self.run_machine("RUN-BEGIN\na = 1\r\nb = \udcff\n\nRUN-END 0\n")[1], "a = 1\r\nb = \udcff\n")

    def test_c7_program_that_never_ends(self):
        self.assertIn("did not end within 1 seconds", self.run_machine("RUN-BEGIN\na = 1\n\nRUN-END 124\n")[0])

    def test_c7_program_that_crashes(self):
        self.assertIn("crashed or failed", self.run_machine("RUN-BEGIN\n\nRUN-END 5\n")[0])

    def test_c7_crash_that_looks_like_a_normal_end(self):
        for sent in ("", "a = 1\n", "a = 1\n# finished\nmore\n"):
            self.assertIn("crashed or failed", self.run_machine("RUN-BEGIN\n%s\nRUN-END 0\n" % sent)[0])

    def test_c7_program_that_was_ended_by_force(self):
        self.assertIn("did not end within 1 seconds", self.run_machine("RUN-BEGIN\na = 1\n\nRUN-END 137\n")[0])

    def test_c7_error_message_of_the_program_is_shown(self):
        with tempfile.TemporaryDirectory() as folder:
            console = pathlib.Path(folder) / "console.log"
            console.write_bytes(b"starting\r\n[ 1.2] program: cannot create the test folder\r\nprogram: at line 5\r\nend\r\n")
            self.assertEqual(run_vm.last_words(console), ["cannot create the test folder", "at line 5"])
            self.assertEqual(run_vm.last_words(pathlib.Path(folder) / "none"), [])

    def test_job_disk_that_cannot_be_read(self):
        self.assertIn("could not read the job disk", self.run_machine("RUN-BEGIN\n\nRUN-END no-job-disk\n")[0])
        self.assertIn("could not start its screen", self.run_machine("RUN-BEGIN\n\nRUN-END no-screen\n")[0])

    def test_machine_that_hangs(self):
        start = time.time()
        self.assertIn("stopped or hung", self.run_machine("RUN-BEGIN\na = 1\n", "time.sleep(60)")[0])
        self.assertLess(time.time() - start, 30)

    def test_machine_that_stops_early(self):
        problem, results = self.run_machine("RUN-BEGIN\na = 1\n")
        self.assertIn("stopped or hung", problem)
        self.assertEqual(results, "a = 1\n")

    def test_machine_that_never_starts(self):
        problem, results = self.run_machine("")
        self.assertIn("stopped or hung", problem)
        self.assertEqual(results, "")

    def test_results_of_an_earlier_run_do_not_count(self):
        problem, results = self.run_machine("", earlier=DONE)
        self.assertIn("stopped or hung", problem)
        self.assertEqual(results, "")

    def test_machine_that_ends_with_an_error(self):
        self.assertIn("ended with an error", self.run_machine(DONE, "raise SystemExit(3)")[0])

    def test_machine_that_does_not_switch_off(self):
        self.assertIn("did not switch itself off", self.run_machine(DONE, "time.sleep(60)")[0])

    def test_the_limits_are_those_in_the_specification(self):
        # FSD 001, "Time limits". A real run shows only that some limit works.
        self.assertEqual((run_vm.START_SECONDS, run_vm.STOP_SECONDS), (240, 60))
        started = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(sys, "argv", ["run_vm.py", "--image", "image", "--program", "x.exe", "--out", folder]), \
                mock.patch.object(run_vm, "make_job_disk", side_effect=lambda out, notes, **_: started.append(notes)), \
                mock.patch.object(run_vm, "run", side_effect=lambda command, out, limit: started.append(limit)):
            run_vm.main()
        self.assertEqual(started, [{"limit": "120"}, 120])
        root = pathlib.Path(run_vm.__file__).resolve().parent.parent
        self.assertIn('timeout --kill-after=10 "$limit"', (root / "image/overlay/usr/local/lib/test-run/run").read_text(encoding="utf-8"))
        workflow = (root / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        limits = {job: int(limit) for job, limit in re.findall(r"(?m)^  (\w+):\n(?:    .*\n)*?    timeout-minutes: (\d+)", workflow)}
        self.assertEqual((limits["windows"], limits["wine"], limits["compare"]), (10, 90, 20))

    def test_machine_has_no_network_and_does_not_change_the_image(self):
        command = run_vm.machine_command(pathlib.Path("image"), pathlib.Path("job"), pathlib.Path("out"))
        self.assertEqual(command[command.index("-nic") + 1], "none")
        self.assertIn("-no-reboot", command)
        self.assertEqual([part for part in command if part.startswith("file=") and "snapshot=on" not in part
                          and "readonly=on" not in part], [])


if __name__ == "__main__":
    unittest.main()
