"""QA: damaged copies of programs and links, always the same ones."""
import pathlib, random, sys
folder = pathlib.Path(sys.argv[1]); out = folder / "fuzz"; out.mkdir(exist_ok=True)
random.seed(5)
for kind, source, count in (("exe", "/usr/bin/true", 0), ("lnk", folder / "options.lnk", 60)):
    data = pathlib.Path(source).read_bytes()
    for n in range(count):
        new = bytearray(data)
        for _ in range(1 + n % 12):
            new[random.randrange(0x14, len(new))] = random.randrange(256)
        if n % 7 == 0: new = new[:random.randrange(1, len(new))]
        (out / ("l%02d.lnk" % n)).write_bytes(new)
