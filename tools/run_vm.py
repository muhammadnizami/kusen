#!/usr/bin/env python3
"""Runs one Windows test program in the test virtual machine and collects its output.

The program must print "# finished" as its last line. Its exit status is not
proof enough: a crash can look like a normal end.

Needs the image from image/build.sh, QEMU and mke2fs. The machine has no network
and the image is not changed. Writes results.txt to --out.
Exit code 0 = the program ended normally, 1 = it did not, with the reason.

Specification: FSD 001 in kusen-docs.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

START_SECONDS = 240  # for starting the machine, on top of the program's own limit
STOP_SECONDS = 60
PAUSE_SECONDS = 1
LAST_LINE = "# finished"


def make_job_disk(out, notes, files=None, program=None):
    """Makes the disk that tells the machine what to do. notes: small files, by name."""
    folder = out / "job"
    shutil.rmtree(str(folder), ignore_errors=True)
    folder.mkdir()
    if program:
        shutil.copy(str(program), str(folder / "program.exe"))
    if files:
        shutil.copytree(str(files), str(folder / "files"))
    for name, text in notes.items():
        (folder / name).write_text(text)
    disk = out / "job.img"
    if disk.exists():
        disk.unlink()
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-L", "job", "-d", str(folder), str(disk), "64M"], check=True)
    return disk


def hardware(image, job, out, options="", disk=None):
    """The part of the machine that every kind of test needs. options: for the kernel.
    disk: use this copy of root.img and keep what the machine changes on it."""
    fast = os.access("/dev/kvm", os.R_OK | os.W_OK)
    print("run_vm: starting, %s" % ("with KVM" if fast else "without KVM, this is slow"), flush=True)
    return [
        "qemu-system-x86_64", "-machine", "q35", "-accel", "kvm" if fast else "tcg", "-cpu", "max",
        "-smp", "2", "-m", "2048", "-no-reboot", "-nic", "none", "-display", "none", "-vga", "none",
        "-kernel", str(image / "vmlinuz"), "-initrd", str(image / "initrd.img"),
        "-append", "root=/dev/vda rw quiet console=ttyS0 " + options,
        "-drive", "file=%s,format=raw,if=virtio,snapshot=%s" % (disk or image / "root.img", "off" if disk else "on"),
        "-drive", "file=%s,format=raw,if=virtio,readonly=on" % job,
        "-serial", "file:%s" % (out / "console.log"),
    ]


def machine_command(image, job, out, options=""):
    # The desktop stays off: it would move windows that a case opens outside the screen (FSD 002, B1).
    off = " ".join("systemd.mask=%s.service" % name for name in ("screen", "window-manager", "wine", "desktop"))
    return hardware(image, job, out, (off + " " + options).strip()) + ["-serial", "file:%s" % (out / "port.log")]


def read_port(log):
    """Returns the text the machine sent, and its closing status if it has ended."""
    text = log.read_bytes().decode("utf-8", "surrogateescape") if log.exists() else ""
    body = text.partition("RUN-BEGIN\n")[2]
    end = re.search(r"^RUN-END (\S+)$", body, re.M)
    return (body[:end.start()].strip("\n") + "\n", end.group(1)) if end else (body, None)


def last_words(console):
    """Returns the error messages of the program. The machine writes them to its console, not to the results."""
    text = console.read_text("utf-8", "replace") if console.exists() else ""
    return [line.partition("program: ")[2] for line in text.splitlines() if "program: " in line]


def explain(status, results, limit):
    """Returns why the run failed, or None if the program ended normally.

    The machine ends a slow program with 124, or 137 if it has to use force. A program
    that ends itself with one of these numbers looks the same.
    """
    if status == "0" and results.endswith("\n%s\n" % LAST_LINE):
        return None
    if status == "0":
        return "the program crashed or failed, its last line is missing"
    if status in ("124", "137"):
        return "the program did not end within %d seconds" % limit
    if status is None:
        return "the virtual machine stopped or hung before the program ended"
    if status == "no-job-disk":
        return "the virtual machine could not read the job disk"
    if status == "no-screen":
        return "the virtual machine could not start its screen"
    return "the program crashed or failed, it ended with status %s" % status


def run(command, out, limit):
    """Runs the machine once. Returns why the run failed, or None if all went well."""
    port, problem = out / "port.log", None
    for name in ("port.log", "console.log", "results.txt"):
        if (out / name).exists():
            (out / name).unlink()
    machine = subprocess.Popen(command)
    try:
        deadline = time.time() + START_SECONDS + limit
        while read_port(port)[1] is None and machine.poll() is None and time.time() < deadline:
            time.sleep(PAUSE_SECONDS)
        if read_port(port)[1] is not None and machine.wait(STOP_SECONDS) != 0:
            problem = "the virtual machine ended with an error"
    except subprocess.TimeoutExpired:
        problem = "the virtual machine did not switch itself off"
    finally:
        machine.kill()
        machine.wait()
    results, status = read_port(port)
    (out / "results.txt").write_bytes(results.encode("utf-8", "surrogateescape"))
    return explain(status, results, limit) or problem


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", type=pathlib.Path, required=True, help="folder written by image/build.sh")
    parser.add_argument("--program", type=pathlib.Path, required=True, help="the .exe to run")
    parser.add_argument("--out", type=pathlib.Path, required=True, help="folder for the results")
    parser.add_argument("--limit", type=int, default=120, help="seconds the program may take")
    parser.add_argument("--kernel", default="", metavar="OPTIONS", help="more options for the kernel, for example --kernel=modprobe.blacklist=ntsync")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    job = make_job_disk(out, {"limit": str(args.limit)}, program=args.program)
    problem = run(machine_command(args.image.resolve(), job, out, args.kernel), out, args.limit)
    if problem:
        print("run_vm: FAIL, %s" % problem)
        console = out / "console.log"
        for line in last_words(console):
            print("The program said: " + line)
        if "virtual machine" in problem and console.exists():
            print("Last lines of the console:")
            print("\n".join(console.read_text("utf-8", "replace").splitlines()[-30:]))
        return 1
    print("run_vm: the program ended normally")
    return 0


if __name__ == "__main__":
    sys.exit(main())
