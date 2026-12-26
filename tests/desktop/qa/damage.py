"""Makes copies of a program with damaged pictures."""
import pathlib, random, struct, sys
data, out = pathlib.Path(sys.argv[1]).read_bytes(), pathlib.Path(sys.argv[2])
pe = struct.unpack_from("<I", data, 0x3C)[0]
count, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
for n in range(count):
    at = pe + 24 + optional + 40 * n
    if data[at:at + 5] == b".rsrc":
        length, start = struct.unpack_from("<II", data, at + 16)
print("resources", start, length)
random.seed(7)
for n in range(60):
    bad = bytearray(data)
    # The first half: the lists at the start. The second half: anywhere.
    space = 2000 if n < 30 else length
    for _ in range(8 if n < 30 else 200):
        bad[start + random.randrange(min(space, length))] = random.choice([0, 255, 127, 128, random.randrange(256)])
    (out / ("bad%02d.exe" % n)).write_bytes(bad)
(out / "cutoff.exe").write_bytes(data[:start + length // 2])
# Pictures that say they are huge.
for name, width, height in (("huge.exe", 0x7FFFFFFF, 0x7FFFFFFF), ("negative.exe", -1, -2), ("wide.exe", 65535, 131070)):
    bad, at = bytearray(data), start
    while True:
        at = bad.find(struct.pack("<I", 40), at + 1)
        if at < 0: break
        struct.pack_into("<ii", bad, at + 4, width, height)
    (out / name).write_bytes(bad)
