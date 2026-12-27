#!/usr/bin/env python3
"""Compares pictures from the tests of the desktop with each other, so that a run fails when an icon
or the name in the corner is missing. People still look at the pictures: this only sees differences.

Usage: check_pictures.py use USE AGAIN | robust ROBUST | name NAME USE    (folders with the pictures)
"""
import pathlib
import sys

from PIL import Image

CORNER = (300, 30)  # the name and version, counted from the bottom right


def corner(path):
    picture = Image.open(str(path)).convert("RGB")
    return picture.crop((picture.width - CORNER[0], picture.height - CORNER[1], picture.width, picture.height))


def icon(path, column, row):
    """The 48 x 48 pixels of one icon. FSD 002: spaces of 100 x 104, filled from the top."""
    left, top = column * 100 + 26, row * 104 + 4
    return Image.open(str(path)).convert("RGB").crop((left, top, left + 48, top + 48))


def is_plain(picture):
    return len(picture.getcolors(picture.width * picture.height)) == 1


def same(one, other):
    return one.size == other.size and one.tobytes() == other.tobytes()


def check_use(use, again):
    start, gone, new = (use / ("C%s.png" % name) for name in ("1-desktop", "2-icon-gone", "2-new-icon"))
    yield "C1: the corner shows the name", not is_plain(corner(start))
    yield "C1: there is no icon yet", is_plain(icon(start, 0, 0))
    yield "C2: the new icon appears", not is_plain(icon(new, 0, 0))
    yield "C2: it disappears again", same(Image.open(str(start)).convert("RGB"), Image.open(str(gone)).convert("RGB"))
    large = again / "C6-largest-screen.png"
    yield "C6: the picture is as large as the screen", Image.open(str(large)).size == (1920, 1080)
    yield "C6: the corner is the same on both screens", same(corner(start), corner(large))
    yield "C6: every icon is there", not any(is_plain(icon(large, 0, row)) for row in range(9))


def check_robust(robust):
    # normal, part20, part40, part5, part60, part80, part99, and slow in the second column.
    picture = robust / "robust-half-programs.png"
    usual, own = icon(picture, 0, 1), icon(picture, 1, 0)
    yield "R3: a program without an icon has the usual one", not is_plain(usual) and same(usual, icon(picture, 0, 3))
    yield "R3: a program with an icon of its own shows it", not is_plain(own) and not same(usual, own)


def check_name(name, use):
    yield "C8: the corner shows another name", not is_plain(corner(name / "C8-other-name.png")) \
        and not same(corner(name / "C8-other-name.png"), corner(use / "C1-desktop.png"))


def main():
    checks = {"use": check_use, "robust": check_robust, "name": check_name}[sys.argv[1]]
    good = True
    for text, right in checks(*map(pathlib.Path, sys.argv[2:])):
        print("%s %s" % ("ok     " if right else "PROBLEM", text))
        good = good and right
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
