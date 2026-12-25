#!/usr/bin/env python3
"""Runs one Windows program in the test virtual machine and collects its output.

Needs the image from image/build.sh, QEMU and mke2fs. The machine has no network
and the image is not changed. Writes results.txt and screen.png to --out.
Exit code 0 = the program ended normally, 1 = it did not, with the reason.

Specification: FSD 001 in kusen-docs.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import time

BOOT_SECONDS = 240


def make_job_disk(program, limit, out):
    folder = out / "job"
    shutil.rmtree(str(folder), ignore_errors=True)
    folder.mkdir()
    shutil.copy(str(program), str(folder / "program.exe"))
    (folder / "limit").write_text(str(limit))
    disk = out / "job.img"
    if disk.exists():
        disk.unlink()
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-L", "job", "-d", str(folder), str(disk), "64M"], check=True)
    return disk


def start(image, job, out):
    fast = os.access("/dev/kvm", os.R_OK | os.W_OK)
    print("run_vm: starting, %s" % ("with KVM" if fast else "without KVM, this is slow"), flush=True)
    return subprocess.Popen([
        "qemu-system-x86_64", "-machine", "q35", "-accel", "kvm" if fast else "tcg", "-cpu", "max",
        "-smp", "2", "-m", "2048", "-no-reboot", "-nic", "none", "-display", "none", "-vga", "std",
        "-kernel", str(image / "vmlinuz"), "-initrd", str(image / "initrd.img"),
        "-append", "root=/dev/vda rw quiet console=ttyS0 console=tty0 consoleblank=0",
        "-drive", "file=%s,format=raw,if=virtio,snapshot=on" % (image / "root.img"),
        "-drive", "file=%s,format=raw,if=virtio,readonly=on" % job,
        "-serial", "file:%s" % (out / "console.log"), "-serial", "file:%s" % (out / "port.log"),
        "-qmp", "unix:%s,server=on,wait=off" % (out / "qmp"),
    ])


def read_port(log):
    """Returns the text the machine sent, and its closing status if it has ended."""
    text = log.read_bytes().decode("utf-8", "replace").replace("\r", "") if log.exists() else ""
    body = text.partition("RUN-BEGIN\n")[2]
    end = re.search(r"^RUN-END (\S+)$", body, re.M)
    return (body[:end.start()].strip("\n") + "\n", end.group(1)) if end else (body, None)


def photograph(qmp, target):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(20)
        connection.connect(str(qmp))
        stream = connection.makefile("rw", encoding="utf-8")
        stream.readline()  # greeting
        for command, arguments in (("qmp_capabilities", {}),
                                   ("screendump", {"filename": str(target), "format": "png"})):
            stream.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
            stream.flush()
            answer = {}
            while "return" not in answer:
                answer = json.loads(stream.readline())
                if "error" in answer:
                    raise RuntimeError(answer["error"]["desc"])


def explain(status, limit):
    """Returns why the run failed, or None if the program ended normally."""
    if status == "0":
        return None
    if status in ("124", "137"):
        return "the program did not end within %d seconds" % limit
    if status is None:
        return "the virtual machine stopped or hung before the program ended"
    if status == "no-job-disk":
        return "the virtual machine could not read the job disk"
    return "the program crashed or failed, it ended with status %s" % status


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", type=pathlib.Path, required=True, help="folder written by image/build.sh")
    parser.add_argument("--program", type=pathlib.Path, required=True, help="the .exe to run")
    parser.add_argument("--out", type=pathlib.Path, required=True, help="folder for the results")
    parser.add_argument("--limit", type=int, default=120, help="seconds the program may take")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for name in ("port.log", "console.log", "results.txt", "screen.png", "qmp"):
        if (out / name).exists():
            (out / name).unlink()

    machine = start(args.image.resolve(), make_job_disk(args.program, args.limit, out), out)
    status, deadline = None, time.time() + BOOT_SECONDS + args.limit
    try:
        while status is None and machine.poll() is None and time.time() < deadline:
            time.sleep(1)
            _, status = read_port(out / "port.log")
        if status is not None:
            time.sleep(1)  # let the screen catch up
            photograph(out / "qmp", out / "screen.png")
            try:
                machine.wait(60)
            except subprocess.TimeoutExpired:
                print("run_vm: the machine did not switch itself off")
    finally:
        if machine.poll() is None:
            machine.kill()
            machine.wait()

    results, status = read_port(out / "port.log")
    (out / "results.txt").write_text(results, encoding="utf-8")
    problem = explain(status, args.limit)
    if problem:
        print("run_vm: FAIL, %s" % problem)
        console = out / "console.log"
        if status is None and console.exists():
            print("Last lines of the console:")
            print("\n".join(console.read_text("utf-8", "replace").splitlines()[-30:]))
        return 1
    print("run_vm: the program ended normally")
    return 0


if __name__ == "__main__":
    sys.exit(main())
