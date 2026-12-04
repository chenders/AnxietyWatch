from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

CHECKER = Path(__file__).parents[1] / "check_retired_integrations.py"
SPEC = importlib.util.spec_from_file_location("retired_checker", CHECKER)
assert SPEC is not None and SPEC.loader is not None
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


class RetiredIntegrationCheckerTests(unittest.TestCase):
    def test_code_config_and_proposals_are_rejected(self):
        for name, text in [
            ("App.swift", f"class {checker.RETIRED.capitalize()}Service {{}}"),
            ("Config.xcconfig", f"{checker.RETIRED.upper()}_CLIENT_ID=value"),
            (f"plans/{checker.RETIRED}/proposal.md", "Proposed integration"),
        ]:
            with self.subTest(name=name):
                self.assertTrue(checker.violations(name, text))

    def test_unrelated_substrings_pass(self):
        self.assertEqual(checker.violations("View.swift", "hourAndMinute; encourage; oneHourAgo"), [])

    def test_only_exact_retirement_rule_is_exempt(self):
        self.assertEqual(checker.violations("AGENTS.md", checker.RETIREMENT_RULE), [])
        self.assertTrue(checker.violations("AGENTS.md", checker.RETIREMENT_RULE + checker.RETIRED))

    def test_historical_record_requires_superseded_banner(self):
        name = min(checker.HISTORICAL_RECORDS)
        self.assertTrue(checker.violations(name, checker.RETIRED))
        self.assertEqual(checker.violations(name, checker.ARCHIVE_BANNER + checker.RETIRED), [])
        self.assertTrue(checker.violations("docs/pr16-visuals/new-plan.md", checker.ARCHIVE_BANNER))

    def test_migration_filename_does_not_allow_feature_content(self):
        name = checker.MIGRATION_HISTORY_NAME
        self.assertEqual(checker.violations(name, "revision = '8d7458bd88ef'"), [])
        self.assertTrue(checker.violations(name, f"CREATE TABLE {checker.RETIRED}_daily"))


if __name__ == "__main__":
    unittest.main()
