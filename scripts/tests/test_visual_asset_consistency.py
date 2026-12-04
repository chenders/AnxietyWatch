"""Keep publication SVGs aligned with their canonical generator."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
SOURCE = ROOT / "docs/pr16-visuals/source/generate_assets.py"
SPEC = importlib.util.spec_from_file_location("visual_generator", SOURCE)
assert SPEC is not None and SPEC.loader is not None
assets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(assets)


class VisualAssetConsistencyTests(unittest.TestCase):
    def test_generated_svgs_match_publication_assets(self):
        generators = {
            "architecture": assets.architecture,
            "architecture-mobile": assets.architecture_mobile,
            "provenance": assets.provenance,
            "provenance-mobile": assets.provenance_mobile,
            "ui-montage": assets.montage,
            "ui-montage-mobile": assets.montage_mobile,
        }
        for name, generate in generators.items():
            with self.subTest(asset=name):
                path = ROOT / f"docs/pr16-visuals/rendered/{name}.svg"
                self.assertEqual(path.read_text(), generate())


if __name__ == "__main__":
    unittest.main()
