"""The check of the pictures must notice a missing icon and a missing name."""
import pathlib
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests" / "desktop"))
import check_pictures as check


class Pictures(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def draw(self, name, icons=(), corner=(255, 255, 255), size=(1280, 800)):
        """A plain desktop with a dot of a colour for each icon and one for the name in the corner."""
        picture = Image.new("RGB", size, (30, 60, 90))
        for column, row, colour in icons:
            picture.paste(colour, (column * 100 + 40, row * 104 + 20, column * 100 + 60, row * 104 + 40))
        if corner:
            picture.paste(corner, (size[0] - 100, size[1] - 20, size[0] - 50, size[1] - 10))
        picture.save(str(self.folder / (name + ".png")))

    def wrong(self, checks):
        return [text.split(":")[0] for text, right in checks if not right]

    def use(self, **changed):
        nine = [(0, row, (200, 200, 200)) for row in range(9)]
        for name, options in {"C1-desktop": {}, "C2-icon-gone": {}, "C2-new-icon": {"icons": nine[:1]},
                              "C6-largest-screen": {"icons": nine, "size": (1920, 1080)}}.items():
            self.draw(name, **{**options, **changed.get(name[:2] + name[3:6], {})})
        return self.wrong(check.check_use(self.folder, self.folder))

    def test_the_desktop(self):
        icon = (0, 0, (200, 200, 200))
        self.assertEqual(self.use(), [])
        self.assertEqual(self.use(C1des={"corner": None}), ["C1", "C2", "C6"])
        self.assertEqual(self.use(C1des={"icons": [icon]}), ["C1", "C2"])
        self.assertEqual(self.use(C2new={}, C2ico={"icons": [icon]}), ["C2"])
        self.assertEqual(self.use(C2new={"icons": []}), ["C2"])
        self.assertEqual(self.use(C6lar={"icons": [(0, row, (9, 9, 9)) for row in range(8)]}), ["C6"])
        self.assertIn("C6", self.use(C6lar={"size": (1280, 800)}))

    def test_the_pictures_of_programs(self):
        usual, own = (200, 200, 200), (250, 0, 0)
        for icons, expected in (([(0, 1, usual), (0, 3, usual), (1, 0, own)], []), ([(0, 1, usual), (0, 3, usual), (1, 0, usual)], ["R3"]),
                                ([(0, 1, usual), (0, 3, own), (1, 0, own)], ["R3"]), ([], ["R3", "R3"])):
            self.draw("robust-half-programs", icons)
            self.assertEqual(self.wrong(check.check_robust(self.folder)), expected)

    def test_the_name(self):
        self.draw("C1-desktop")
        for corner, expected in (((255, 0, 0), []), ((255, 255, 255), ["C8"]), (None, ["C8"])):
            self.draw("C8-other-name", corner=corner)
            self.assertEqual(self.wrong(check.check_name(self.folder, self.folder)), expected)


if __name__ == "__main__":
    unittest.main()
