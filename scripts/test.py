"""Runs every *_test.py under core/ and features/ (plain unittest)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, ".")
names = [".".join(f.with_suffix("").parts) for top in ("core", "features") for f in Path(top).rglob("*_test.py")]
if not names:
    sys.exit(print("No Python tests yet."))
result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(names))
sys.exit(not result.wasSuccessful())
