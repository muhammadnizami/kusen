#!/usr/bin/env python3
"""Writes a small program file whose picture is 20000 x 20000 pixels. Usage: giant-icon.py OUTPUT.exe"""
import struct
import sys
import zlib

SIDE, ADDRESS, LIST = 20000, 0x1000, 1 << 31


def chunk(kind, content):
    return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))


packer = zlib.compressobj(9)
rows = b"".join(packer.compress(bytes(1 + SIDE * 4)) for _ in range(SIDE)) + packer.flush()
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIDE, SIDE, 8, 6, 0, 0, 0)) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")
group = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHIH", 0, 0, 0, 0, 1, 32, len(png), 1)


def level(*entries):
    return struct.pack("<IIHHHH", 0, 0, 0, 0, 0, len(entries)) + b"".join(struct.pack("<II", *entry) for entry in entries)


# Two kinds (3: pictures, 14: groups), one number each, one language each, then where the content is.
content = 0xA0
lists = level((3, LIST | 0x20), (14, LIST | 0x38)) + level((1, LIST | 0x50)) + level((1, LIST | 0x68)) + level((1033, 0x80)) + level((1033, 0x90))
places = struct.pack("<IIII", ADDRESS + content, len(png), 0, 0) + struct.pack("<IIII", ADDRESS + content + len(png), len(group), 0, 0)
part = lists + places + png + group
part += bytes(-len(part) % 512)
directories = b"".join(struct.pack("<II", *((ADDRESS, len(part)) if n == 2 else (0, 0))) for n in range(16))
optional = struct.pack("<HBBIIIIIQIIHHHHHHIIIIHHQQQQII", 0x20B, 14, 0, 0, len(part), 0, ADDRESS, ADDRESS, 0x140000000, 4096, 512, 6, 0, 0, 0, 6, 0, 0,
                       ADDRESS + (len(part) + 4095) // 4096 * 4096, 512, 0, 2, 0, 1 << 20, 4096, 1 << 20, 4096, 0, 16) + directories
header = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, len(optional), 0x22) + optional
header += struct.pack("<8sIIIIIIHHI", b".rsrc", len(part), ADDRESS, len(part), 512, 0, 0, 0, 0, 0x40000040)
open(sys.argv[1], "wb").write(header.ljust(512, b"\0") + part)
