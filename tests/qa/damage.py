#!/usr/bin/env python3
"""Damages real links in many ways. Usage: damage.py LINKS-FOLDER OUTPUT-FOLDER"""
import pathlib, random, sys
random.seed(6)
source, out = map(pathlib.Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
links = [path.read_bytes() for path in sorted(source.glob("*.lnk")) if path.stat().st_size > 200]
for part in range(4):
    for n in range(40):
        data = bytearray(random.choice(links))
        if part == 0:
            data = data[:random.choice([0, 1, 4, 20, 59, 63, 64, 75, 76, 77, 78, 80, 100, random.randrange(len(data))])]
        elif part == 1:
            for _ in range(random.randrange(1, 12)):
                data[random.randrange(20, len(data))] = random.choice([0, 1, 0x7F, 0x80, 0xFF, random.randrange(256)])
        elif part == 2:  # lengths that are far too large
            at = random.randrange(76, len(data) - 4)
            data[at:at + 4] = b"\xff\xff\xff\x7f" if n % 2 else b"\xff\xff\xff\xff"
        else:
            at = random.randrange(76, len(data) - 40)
            data[at:at + 40] = bytes(random.randrange(256) for _ in range(40))
        (out / ("%d-%02d.lnk" % (part, n))).write_bytes(data)
