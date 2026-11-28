"""The installable library stays on the Python standard library."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "initiatives"
ALLOWED = {
    "__future__",
    "argparse",
    "collections",
    "contextlib",
    "dataclasses",
    "datetime",
    "enum",
    "fcntl",
    "json",
    "os",
    "pathlib",
    "re",
    "sys",
    "threading",
    "typing",
    "zoneinfo",
    "initiatives",
}


class PackagingTests(unittest.TestCase):
    def test_imports_stay_in_the_standard_library(self):
        offenders = []
        for path in SRC.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        continue
                    modules = [node.module or ""]
                else:
                    continue
                for module in modules:
                    root = module.split(".", 1)[0]
                    if root not in ALLOWED:
                        offenders.append(f"{path.relative_to(ROOT)} imports {module}")
        self.assertEqual(offenders, [])

    def test_project_metadata_matches_the_package(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "initiatives"', text)
        self.assertIn('version = "1.0.0"', text)
        self.assertIn('requires-python = ">=3.10"', text)
        self.assertIn("dependencies = []", text)
        from initiatives import __version__

        self.assertEqual(__version__, "1.0.0")


if __name__ == "__main__":
    unittest.main()
