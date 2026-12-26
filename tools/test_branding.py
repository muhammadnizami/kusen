"""A fork must be able to rename the system by editing branding.json alone."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Branding(unittest.TestCase):
    def test_programs_do_not_contain_the_product_name(self):
        found = []
        for folder in ("image", "desktop/src", "tests/conformance/src", "tests/desktop", "tools"):
            for path in sorted((ROOT / folder).rglob("*")):
                if path.is_file() and path.suffix != ".pyc" and not path.name.startswith("test_"):
                    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                        # Naming the documentation repository in a comment is fine.
                        if "kusen" in line.lower().replace("kusen-docs", ""):
                            found.append("%s:%d" % (path.relative_to(ROOT).as_posix(), number))
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
