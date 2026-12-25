#!/usr/bin/env python3
"""Runs one Windows test program in the test virtual machine and collects its output.

The program must print "# finished" as its last line. Its exit status is not
proof enough: a crash can look like a normal end.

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
import zlib

START_SECONDS = 240  # for starting the machine, on top of the program's own limit
STOP_SECONDS = 60
PAUSE_SECONDS = 1
LAST_LINE = "# finished"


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


def machine_command(image, job, out):
    fast = os.access("/dev/kvm", os.R_OK | os.W_OK)
    print("run_vm: starting, %s" % ("with KVM" if fast else "without KVM, this is slow"), flush=True)
    return [
        "qemu-system-x86_64", "-machine", "q35", "-accel", "kvm" if fast else "tcg", "-cpu", "max",
        "-smp", "2", "-m", "2048", "-no-reboot", "-nic", "none", "-display", "none", "-vga", "std",
        "-kernel", str(image / "vmlinuz"), "-initrd", str(image / "initrd.img"),
        "-append", "root=/dev/vda rw quiet console=ttyS0 console=tty0 consoleblank=0",
        "-drive", "file=%s,format=raw,if=virtio,snapshot=on" % (image / "root.img"),
        "-drive", "file=%s,format=raw,if=virtio,readonly=on" % job,
        "-serial", "file:%s" % (out / "console.log"), "-serial", "file:%s" % (out / "port.log"),
        "-qmp", "unix:%s,server=on,wait=off" % (out / "qmp"),
    ]


def read_port(log):
    """Returns the text the machine sent, and its closing status if it has ended."""
    text = log.read_bytes().decode("utf-8", "replace") if log.exists() else ""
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


def is_blank(picture):
    """True if a PNG picture shows less than two lines of text: most of its rows are equal."""
    data = picture.read_bytes()
    height, packed, place = int.from_bytes(data[20:24], "big"), b"", 8
    while place < len(data):
        size = int.from_bytes(data[place:place + 4], "big")
        if data[place + 4:place + 8] == b"IDAT":
            packed += data[place + 8:place + 8 + size]
        place += size + 12
    pixels = zlib.decompress(packed)
    row = len(pixels) // height
    return len({pixels[start:start + row] for start in range(0, len(pixels), row)}) < 20


def explain(status, results, limit):
    """Returns why the run failed, or None if the program ended normally."""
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
    return "the program crashed or failed, it ended with status %s" % status


def run(command, out, limit):
    """Runs the machine once. Returns why the run failed, or None if all went well."""
    port, screen = out / "port.log", out / "screen.png"
    for name in ("port.log", "console.log", "results.txt", "screen.png", "qmp"):
        if (out / name).exists():
            (out / name).unlink()
    machine = subprocess.Popen(command)
    problems = []
    try:
        deadline = time.time() + START_SECONDS + limit
        while read_port(port)[1] is None and machine.poll() is None and time.time() < deadline:
            time.sleep(PAUSE_SECONDS)
        if read_port(port)[1] is not None:
            time.sleep(PAUSE_SECONDS)  # let the screen catch up
            photograph(out / "qmp", screen)
            if is_blank(screen):
                problems.append("the screenshot is blank")
            machine.wait(STOP_SECONDS)
    except subprocess.TimeoutExpired:
        problems.append("the virtual machine did not switch itself off")
    except (OSError, RuntimeError, ValueError, zlib.error) as error:
        problems.append("no screenshot could be taken: %s" % error)
    finally:
        machine.kill()
        machine.wait()
    results, status = read_port(port)
    (out / "results.txt").write_bytes(results.encode("utf-8"))
    return explain(status, results, limit) or ", and ".join(problems) or None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", type=pathlib.Path, required=True, help="folder written by image/build.sh")
    parser.add_argument("--program", type=pathlib.Path, required=True, help="the .exe to run")
    parser.add_argument("--out", type=pathlib.Path, required=True, help="folder for the results")
    parser.add_argument("--limit", type=int, default=120, help="seconds the program may take")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    job = make_job_disk(args.program, args.limit, out)
    problem = run(machine_command(args.image.resolve(), job, out), out, args.limit)
    if problem:
        print("run_vm: FAIL, %s" % problem)
        console = out / "console.log"
        if "virtual machine" in problem and console.exists():
            print("Last lines of the console:")
            print("\n".join(console.read_text("utf-8", "replace").splitlines()[-30:]))
        return 1
    print("run_vm: the program ended normally")
    return 0


if __name__ == "__main__":
    sys.exit(main())
