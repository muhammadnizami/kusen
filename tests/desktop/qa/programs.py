"""Variants of a program: unusual but good ones, and bad pictures. programs.py PROGRAM LINK OUT"""
import pathlib, random, struct, sys, zlib
data, link, out = pathlib.Path(sys.argv[1]).read_bytes(), sys.argv[2], pathlib.Path(sys.argv[3])
pe = struct.unpack_from("<I", data, 0x3C)[0]
count, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
table = pe + 24 + optional
up = lambda n, to: (n + to - 1) // to * to

def section(program, name, content, raw=None, place=None):
    """Adds a part at the end of the program."""
    new = bytearray(program)
    number = struct.unpack_from("<H", new, pe + 6)[0]
    last = table + 40 * (number - 1)
    size, address = struct.unpack_from("<II", new, last + 8)
    start = up(address + max(size, 1), 4096)
    at = table + 40 * number
    assert at + 40 <= struct.unpack_from("<I", new, pe + 24 + 60)[0] and not any(new[at:at + 40])
    body = content(start) if callable(content) else content
    raw = raw or up(len(body), 512)
    new += bytes(up(len(new), 512) - len(new))
    where = len(new) if place is None else place
    struct.pack_into("<8sIIIIIIHHI", new, at, name, raw, start, raw, where, 0, 0, 0, 0, 0x40000040 if place is None else 0xC0000080)
    struct.pack_into("<H", new, pe + 6, number + 1)
    struct.pack_into("<I", new, pe + 24 + 56, up(start + raw, 4096))
    if name == b".rsrc":
        struct.pack_into("<II", new, pe + 24 + 112 + 16, start, raw)
    return bytes(new + body + bytes(max(0, up(len(body), 512) - len(body))))

def resources(pictures):
    """pictures: (width byte, bits, content)"""
    def build(base):
        L, n = 1 << 31, len(pictures)
        part = bytearray(16 + 16 + 16 + 8 * n + 24 + 24 * (n + 1) + 16 * (n + 1))
        def lst(at, entries):
            struct.pack_into("<HH", part, at + 12, 0, len(entries))
            for k, (i, to) in enumerate(entries): struct.pack_into("<II", part, at + 16 + 8 * k, i, to)
        icons, group = 32, 32 + 16 + 8 * n
        langs, entries = group + 24, group + 24 + 24 * (n + 1)
        lst(0, [(3, L | icons), (14, L | group)])
        lst(icons, [(k + 1, L | langs + 24 * k) for k in range(n)])
        lst(group, [(1, L | langs + 24 * n)])
        head = struct.pack("<HHH", 0, 1, n) + b"".join(struct.pack("<BBBBHHIH", w, w, 0, 0, 1, b, len(c), k + 1) for k, (w, b, c) in enumerate(pictures))
        for k, content in enumerate([c for _, _, c in pictures] + [head]):
            lst(langs + 24 * k, [(1033, entries + 16 * k)])
            struct.pack_into("<IIII", part, entries + 16 * k, base + len(part), len(content), 0, 0)
            part.extend(content + bytes(-len(content) % 4))
        return bytes(part)
    return build

def png(w, h, colour, bits=8, kind=6, tell=None):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    row = b"\0" + (bytes(colour) * w if kind == 6 else bytes((w * bits + 7) // 8))
    pack = zlib.compressobj(9); body = b"".join(pack.compress(row) for _ in range(h)) + pack.flush()
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", *(tell or (w, h)), bits, kind, 0, 0, 0)) + chunk(b"IDAT", body) + chunk(b"IEND", b"")

def bmp(size, colour):
    return struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0) + bytes(colour) * size * size + bytes((size + 31) // 32 * 4 * size)

(out / "good").mkdir(parents=True); (out / "bad2").mkdir(); (out / "links").mkdir()
good = {
    "bss": section(data, b".bss", b"", raw=0x2000000, place=0),
    "tail": data + b"signature or packed files" * 400,
    "short1": data[:-1], "short200": data[:-200],
    "png256": section(data, b".rsrc", resources([(0, 32, png(256, 256, (255, 0, 0, 255)))])),
    "only16": section(data, b".rsrc", resources([(16, 32, bmp(16, (0, 255, 0, 255)))])),
}
for name, content in good.items(): (out / "good" / (name + ".exe")).write_bytes(content)
one = png(256, 256, (0, 0, 255, 255))
bad = {"bomb20000": png(20000, 20000, None, 1, 0), "tells60000": png(256, 256, (9, 9, 9, 255), tell=(60000, 60000)), "tells0": png(4, 4, (1, 1, 1, 1), tell=(0, 0)),
       "cutpng": one[:len(one) // 2], "onlymark": one[:8], "ihdr": one[:30], "tellsmax": png(4, 4, (1, 1, 1, 1), tell=(2 ** 31 - 1, 2 ** 31 - 1))}
for name, content in bad.items(): (out / "bad2" / (name + ".exe")).write_bytes(section(data, b".rsrc", resources([(0, 32, content)])))
random.seed(3)
for n in range(20):
    b = bytearray(one); [b.__setitem__(random.randrange(8, len(b)), random.randrange(256)) for _ in range(3)]
    (out / "bad2" / ("png%02d.exe" % n)).write_bytes(section(data, b".rsrc", resources([(0, 32, bytes(b))])))
# A resource part of 60 MB: the machine lengthens the file itself.
(out / "big60.exe").write_bytes(section(data, b".rsrc", resources([(48, 32, bmp(48, (0, 255, 255, 255)))]), raw=60 << 20))
if link != "-":
    whole = pathlib.Path(link).read_bytes()
    for n in range(100):
        b = bytearray(whole)
        if n < 25: b = b[:len(b) * n // 25]
        else: [b.__setitem__(random.randrange(20 if n < 80 else 76, len(b)), random.choice([0, 255, 127, 128, random.randrange(256)])) for _ in range(1 + n % 7)]
        (out / "links" / ("l%03d.lnk" % n)).write_bytes(b)
