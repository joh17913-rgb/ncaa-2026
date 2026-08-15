"""Integrity and reproducibility tests for the v0.5 answer artifacts."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from data.build_answer_data import build
from policies.policy_oracle import decide


ROOT = Path(__file__).parents[1]
DATA = ROOT / "data"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class AnswerDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = json.loads((DATA / "test_cases.json").read_text(encoding="utf-8"))
        cls.agent_cases = json.loads((DATA / "agent_cases.json").read_text(encoding="utf-8"))

    def test_representative_20_distribution_and_required_fields(self) -> None:
        self.assertEqual(20, len(self.cases))
        self.assertEqual(20, len({case["testcase_id"] for case in self.cases}))
        self.assertEqual(Counter({"EASY": 6, "MEDIUM": 8, "HARD": 6}), Counter(case["difficulty"] for case in self.cases))
        for case in self.cases:
            for field in ("question", "required_fields", "gold_decision", "gold_clauses"):
                self.assertIn(field, case)

    def test_shop_database_has_exactly_five_source_tables_and_valid_fks(self) -> None:
        connection = sqlite3.connect(DATA / "shop.db")
        try:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            self.assertEqual({"customers", "orders", "products", "shipments", "refunds"}, tables)
            self.assertEqual([], connection.execute("PRAGMA foreign_key_check").fetchall())
        finally:
            connection.close()

    def test_database_ids_and_documented_empty_result_exceptions(self) -> None:
        connection = sqlite3.connect(DATA / "shop.db")
        try:
            for case in self.cases:
                item_id = case["target_ids"]["order_item_id"]
                order_count = connection.execute("SELECT COUNT(*) FROM orders WHERE order_item_id=?", (item_id,)).fetchone()[0]
                shipment_count = connection.execute("SELECT COUNT(*) FROM shipments WHERE order_item_id=?", (item_id,)).fetchone()[0]
                tags = set(case["coverage_tags"])
                if "ORDER_NOT_FOUND" in tags:
                    self.assertEqual((0, 0), (order_count, shipment_count))
                elif "SHIPMENT_DATA_MISSING" in tags:
                    self.assertEqual((1, 0), (order_count, shipment_count))
                else:
                    self.assertEqual((1, 1), (order_count, shipment_count))
        finally:
            connection.close()

    def test_oracle_recomputation_matches_every_gold_record(self) -> None:
        for case in self.cases:
            with self.subTest(testcase_id=case["testcase_id"]):
                recomputed = decide(case["policy_facts"])
                self.assertEqual(case["expected_result"], recomputed)
                self.assertEqual(recomputed["required_fields"], case["required_fields"])
                self.assertEqual(recomputed["matched_clauses"], case["gold_clauses"])
                self.assertEqual(recomputed["facts"], case["policy_facts"])
                self.assertIn(recomputed["primary_clause"], recomputed["matched_clauses"])
                self.assertTrue(set(recomputed["overridden_clauses"]).issubset(recomputed["matched_clauses"]))

    def test_required_conflict_results(self) -> None:
        by_id = {case["testcase_id"]: case for case in self.cases}
        g14 = by_id["G-014"]["expected_result"]
        self.assertEqual("POL-40.01", g14["primary_clause"])
        self.assertEqual(["POL-30.01", "POL-30.02"], g14["overridden_clauses"])
        g20 = by_id["G-020"]["expected_result"]
        self.assertEqual("POL-50.01", g20["primary_clause"])
        self.assertIn("POL-40.01", g20["matched_clauses"])
        self.assertEqual([], g20["overridden_clauses"])

    def test_answer_key_database_matches_json(self) -> None:
        connection = sqlite3.connect(DATA / "answer_key.db")
        try:
            rows = connection.execute(
                "SELECT testcase_id, expected_result_json FROM gold_test_cases ORDER BY testcase_id"
            ).fetchall()
            self.assertEqual(20, len(rows))
            expected = {case["testcase_id"]: case["expected_result"] for case in self.cases}
            for testcase_id, result_json in rows:
                self.assertEqual(expected[testcase_id], json.loads(result_json))
            self.assertEqual(
                "DENY",
                connection.execute("SELECT value FROM metadata WHERE key='agent_access'").fetchone()[0],
            )
        finally:
            connection.close()

    def test_agent_cases_do_not_contain_answer_fields(self) -> None:
        raw = (DATA / "agent_cases.json").read_text(encoding="utf-8")
        for forbidden in (
            "expected_result", "gold_decision", "gold_clauses", "facts_hash",
            "primary_clause", "policy_oracle", "answer_key",
        ):
            self.assertNotIn(forbidden, raw)
        self.assertEqual(20, len(self.agent_cases))

    def test_manifest_hashes_match_artifacts(self) -> None:
        manifest = json.loads((ROOT / "artifacts" / "version_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("CANDIDATE_PENDING_INDEPENDENT_HUMAN_REVIEW", manifest["baseline_status"])
        for relative, expected_hash in manifest["artifact_sha256"].items():
            self.assertEqual(expected_hash, sha256(ROOT / relative), relative)

    def test_rebuild_is_byte_reproducible_in_same_runtime(self) -> None:
        committed = {
            name: sha256(DATA / name)
            for name in ("shop.db", "test_cases.json", "agent_cases.json", "answer_key.db")
        }
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            build(output_root)
            rebuilt = {name: sha256(output_root / "data" / name) for name in committed}
        self.assertEqual(committed, rebuilt)


if __name__ == "__main__":
    unittest.main()
