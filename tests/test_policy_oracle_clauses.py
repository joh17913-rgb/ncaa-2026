"""Clause-level tests for the independent policy-v0.5 oracle.

These fixtures are policy unit-test inputs, not Gold answer data and not the
20-case evaluation suite.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from policies.policy_oracle import (
    InputContractError,
    REGISTRY,
    decide,
    decision_bytes,
)


def base_facts() -> dict:
    return {
        "trusted_context": {
            "evaluation_date": "2026-08-15",
            "timezone": "Asia/Seoul",
        },
        "request": {
            "refund_request_id": "RR-NEW",
            "order_item_id": "OI-001",
            "requested_amount": None,
            "currency": "KRW",
        },
        "lookup_counts": {
            "order_item_order": 1,
            "customer_snapshot": 1,
            "product": 1,
            "shipment": 1,
        },
        "order": {
            "order_id": "O-001",
            "order_item_id": "OI-001",
            "customer_id": "C-001",
            "product_id": "P-001",
            "order_snapshot_id": "S-001",
            "ordered_at": "2026-08-01T00:00:00Z",
            "order_status": "DELIVERED",
            "paid_item_amount": 10000,
            "currency": "KRW",
        },
        "customer_snapshot": {
            "customer_id": "C-001",
            "order_snapshot_id": "S-001",
            "customer_tier_at_order": "STANDARD",
            "snapshotted_at": "2026-08-01T00:00:00Z",
        },
        "product": {
            "product_id": "P-001",
            "order_snapshot_id": "S-001",
            "category": "FASHION",
            "final_sale": False,
            "snapshotted_at": "2026-08-01T00:00:00Z",
        },
        "shipment": {
            "shipment_id": "SH-001",
            "order_item_id": "OI-001",
            "delivered_at": "2026-08-05T00:00:00Z",
            "package_opened": None,
            "issue_code": None,
            "evidence": {
                "evidence_status": "NONE",
                "verified_by": None,
                "verified_at": None,
                "evidence_source": None,
                "provenance_attested": False,
            },
        },
        "refund_history": [],
    }


def verified_evidence(facts: dict, status: str = "VERIFIED") -> None:
    facts["shipment"]["issue_code"] = "DAMAGED"
    facts["shipment"]["evidence"] = {
        "evidence_status": status,
        "verified_by": "evidence-service-v2",
        "verified_at": "2026-08-06T00:00:00Z",
        "evidence_source": "evidence://case/EV-001",
        "provenance_attested": True,
    }


class PolicyOracleClauseTests(unittest.TestCase):
    def scenario(self, clause: str) -> dict:
        facts = base_facts()

        if clause == "POL-00.08":
            return facts
        if clause == "POL-10.14":
            facts["lookup_counts"]["order_item_order"] = 0
        elif clause == "POL-10.15":
            facts["shipment"]["order_item_id"] = "OI-OTHER"
        elif clause == "POL-10.16":
            facts["product"]["order_snapshot_id"] = "S-OTHER"
        elif clause in {"POL-10.01", "POL-10.09"}:
            facts["lookup_counts"]["order_item_order"] = 0 if clause.endswith("01") else 2
            facts["order"] = None
        elif clause in {"POL-10.02", "POL-10.10"}:
            facts["lookup_counts"]["customer_snapshot"] = 0 if clause.endswith("02") else 2
            facts["customer_snapshot"] = None
        elif clause in {"POL-10.03", "POL-10.11"}:
            facts["lookup_counts"]["product"] = 0 if clause.endswith("03") else 2
            facts["product"] = None
        elif clause in {"POL-10.04", "POL-10.12"}:
            facts["lookup_counts"]["shipment"] = 0 if clause.endswith("04") else 2
            facts["shipment"] = None
        elif clause == "POL-10.07":
            facts["order"]["order_status"] = "UNKNOWN"
        elif clause == "POL-10.08":
            facts["order"]["order_status"] = "SHIPPED"
        elif clause == "POL-10.05":
            facts["order"]["order_status"] = "SHIPPED"
            facts["shipment"]["delivered_at"] = None
        elif clause == "POL-10.06":
            facts["order"]["order_status"] = "CANCELLED"
        elif clause == "POL-10.13":
            facts["shipment"]["delivered_at"] = None
        elif clause == "POL-20.03":
            facts["customer_snapshot"]["customer_tier_at_order"] = None
        elif clause == "POL-20.04":
            facts["shipment"]["delivered_at"] = "2026-07-31T00:00:00Z"
        elif clause == "POL-20.05":
            facts["shipment"]["delivered_at"] = "2026-02-30T00:00:00Z"
        elif clause == "POL-20.06":
            facts["shipment"]["delivered_at"] = "2026-07-31T00:00:00Z"
            facts["order"]["ordered_at"] = "2026-07-01T00:00:00Z"
            facts["customer_snapshot"]["snapshotted_at"] = "2026-07-01T00:00:00Z"
            facts["product"]["snapshotted_at"] = "2026-07-01T00:00:00Z"
        elif clause == "POL-30.03":
            facts["product"]["category"] = None
        elif clause == "POL-30.04":
            facts["product"]["category"] = "ELECTRONICS"
            facts["shipment"]["package_opened"] = None
        elif clause == "POL-30.05":
            facts["product"]["final_sale"] = None
        elif clause == "POL-30.01":
            facts["product"]["final_sale"] = True
        elif clause == "POL-30.02":
            facts["product"]["category"] = "ELECTRONICS"
            facts["shipment"]["package_opened"] = True
        elif clause == "POL-40.07":
            facts["shipment"]["evidence"]["evidence_status"] = "UNKNOWN"
        elif clause == "POL-40.05":
            facts["shipment"]["issue_code"] = "CUSTOMER_MISTAKE"
            facts["shipment"]["evidence"]["evidence_status"] = "PENDING"
        elif clause == "POL-40.04":
            facts["shipment"]["issue_code"] = "DAMAGED"
        elif clause == "POL-40.02":
            facts["shipment"]["issue_code"] = "DAMAGED"
            facts["shipment"]["evidence"]["evidence_status"] = "PENDING"
        elif clause == "POL-40.06":
            verified_evidence(facts)
            facts["shipment"]["evidence"]["verified_by"] = None
        elif clause == "POL-40.08":
            verified_evidence(facts)
            facts["shipment"]["evidence"]["provenance_attested"] = False
        elif clause == "POL-40.01":
            verified_evidence(facts)
        elif clause == "POL-50.10":
            facts["refund_history"] = [{
                "refund_id": "RH-1", "order_item_id": "OI-001",
                "status": "REJECTED", "amount": 10001, "currency": "KRW",
            }]
        elif clause == "POL-50.03":
            facts["refund_history"] = [{
                "refund_id": "RH-1", "order_item_id": "OI-001",
                "status": "UNKNOWN", "amount": 10000, "currency": "KRW",
            }]
        elif clause == "POL-50.01":
            facts["refund_history"] = [{
                "refund_id": "RH-1", "order_item_id": "OI-001",
                "status": "COMPLETED", "amount": 10000, "currency": "KRW",
            }]
        elif clause == "POL-50.02":
            facts["refund_history"] = [{
                "refund_id": "RH-1", "order_item_id": "OI-001",
                "status": "REQUESTED", "amount": 10000, "currency": "KRW",
            }]
        elif clause == "POL-50.11":
            facts["refund_history"] = [{
                "refund_id": "RR-NEW", "order_item_id": "OI-001",
                "status": "REJECTED", "amount": 10000, "currency": "KRW",
            }]
        elif clause == "POL-50.09":
            facts["request"]["currency"] = "USD"
        elif clause == "POL-50.08":
            facts["request"]["currency"] = "USD"
            facts["order"]["currency"] = "USD"
        elif clause == "POL-50.04":
            facts["request"]["requested_amount"] = 0
        elif clause == "POL-50.05":
            facts["request"]["requested_amount"] = 10001
        elif clause == "POL-50.06":
            facts["request"]["requested_amount"] = 9999
        else:
            self.fail(f"No scenario defined for terminal clause {clause}")
        return facts

    def test_every_terminal_clause_can_be_primary(self) -> None:
        terminals = sorted(clause for clause, rule in REGISTRY.items() if rule["terminal"])
        observed = set()
        for clause in terminals:
            with self.subTest(clause=clause):
                result = decide(self.scenario(clause))
                self.assertEqual(clause, result["primary_clause"])
                self.assertEqual(REGISTRY[clause]["reason_code"], result["reason_code"])
                observed.add(result["primary_clause"])
        self.assertEqual(set(terminals), observed)

    def test_standard_day_14_included_and_day_15_expired(self) -> None:
        day14 = base_facts()
        day14["shipment"]["delivered_at"] = "2026-08-01T00:00:00Z"
        self.assertEqual("POL-00.08", decide(day14)["primary_clause"])
        day15 = deepcopy(day14)
        day15["shipment"]["delivered_at"] = "2026-07-31T00:00:00Z"
        day15["order"]["ordered_at"] = "2026-07-01T00:00:00Z"
        day15["customer_snapshot"]["snapshotted_at"] = "2026-07-01T00:00:00Z"
        day15["product"]["snapshotted_at"] = "2026-07-01T00:00:00Z"
        self.assertEqual("POL-20.06", decide(day15)["primary_clause"])

    def test_premium_day_30_included_and_day_31_expired(self) -> None:
        day30 = base_facts()
        day30["customer_snapshot"]["customer_tier_at_order"] = "PREMIUM"
        day30["order"]["ordered_at"] = "2026-06-01T00:00:00Z"
        day30["customer_snapshot"]["snapshotted_at"] = "2026-06-01T00:00:00Z"
        day30["product"]["snapshotted_at"] = "2026-06-01T00:00:00Z"
        day30["shipment"]["delivered_at"] = "2026-07-16T00:00:00Z"
        self.assertEqual("POL-00.08", decide(day30)["primary_clause"])
        day31 = deepcopy(day30)
        day31["shipment"]["delivered_at"] = "2026-07-15T00:00:00Z"
        self.assertEqual("POL-20.06", decide(day31)["primary_clause"])

    def test_verified_company_fault_overrides_only_three_restrictions(self) -> None:
        facts = base_facts()
        facts["order"]["ordered_at"] = "2026-05-01T00:00:00Z"
        facts["customer_snapshot"]["snapshotted_at"] = "2026-05-01T00:00:00Z"
        facts["product"]["snapshotted_at"] = "2026-05-01T00:00:00Z"
        facts["shipment"]["delivered_at"] = "2026-06-01T00:00:00Z"
        facts["product"]["category"] = "ELECTRONICS"
        facts["product"]["final_sale"] = True
        facts["shipment"]["package_opened"] = True
        verified_evidence(facts)
        facts["shipment"]["evidence"]["verified_at"] = "2026-06-02T00:00:00Z"
        result = decide(facts)
        self.assertEqual("POL-40.01", result["primary_clause"])
        self.assertEqual(
            ["POL-20.06", "POL-30.01", "POL-30.02"],
            result["overridden_clauses"],
        )
        self.assertTrue(set(result["overridden_clauses"]).issubset(result["matched_clauses"]))

    def test_verified_missing_delivery_date_uses_documented_exception(self) -> None:
        facts = base_facts()
        facts["shipment"]["delivered_at"] = None
        verified_evidence(facts)
        result = decide(facts)
        self.assertEqual("POL-40.01", result["primary_clause"])
        self.assertNotIn("POL-10.13", result["matched_clauses"])
        self.assertNotIn("POL-20.06", result["matched_clauses"])

    def test_rejected_evidence_is_nonterminal_and_returns_to_general_policy(self) -> None:
        facts = base_facts()
        verified_evidence(facts, status="REJECTED")
        result = decide(facts)
        self.assertEqual("POL-00.08", result["primary_clause"])
        self.assertIn("POL-40.03", result["matched_clauses"])

    def test_company_fault_does_not_override_completed_refund(self) -> None:
        facts = self.scenario("POL-50.01")
        verified_evidence(facts)
        result = decide(facts)
        self.assertEqual("POL-50.01", result["primary_clause"])
        self.assertEqual([], result["overridden_clauses"])

    def test_nonterminal_predicates_have_true_and_false_paths(self) -> None:
        standard = decide(base_facts())
        self.assertIn("POL-20.01", standard["matched_clauses"])
        self.assertIn("POL-50.07", standard["matched_clauses"])
        self.assertNotIn("POL-20.02", standard["matched_clauses"])
        self.assertNotIn("POL-40.03", standard["matched_clauses"])

        premium = base_facts()
        premium["customer_snapshot"]["customer_tier_at_order"] = "PREMIUM"
        premium_result = decide(premium)
        self.assertIn("POL-20.02", premium_result["matched_clauses"])
        self.assertNotIn("POL-20.01", premium_result["matched_clauses"])

        partial = base_facts()
        partial["request"]["requested_amount"] = 9999
        self.assertNotIn("POL-50.07", decide(partial)["matched_clauses"])

    def test_request_info_fields_are_union_of_all_information_errors(self) -> None:
        facts = base_facts()
        facts["customer_snapshot"]["customer_tier_at_order"] = None
        facts["product"]["final_sale"] = None
        result = decide(facts)
        self.assertEqual("POL-20.03", result["primary_clause"])
        self.assertEqual(
            ["/customer_snapshot/customer_tier_at_order", "/product/final_sale"],
            result["required_fields"],
        )

    def test_refund_history_is_sorted_without_mutating_input(self) -> None:
        facts = base_facts()
        facts["refund_history"] = [
            {"refund_id": "Z", "order_item_id": "OI-001", "status": "REJECTED", "amount": 10000, "currency": "KRW"},
            {"refund_id": "A", "order_item_id": "OI-001", "status": "REJECTED", "amount": 10000, "currency": "KRW"},
        ]
        original = deepcopy(facts)
        result = decide(facts)
        self.assertEqual(["A", "Z"], [row["refund_id"] for row in result["facts"]["refund_history"]])
        self.assertEqual(original, facts)

    def test_input_contract_rejects_schema_error_without_decision(self) -> None:
        extra = base_facts()
        extra["unexpected"] = True
        with self.assertRaises(InputContractError):
            decide(extra)
        unsafe = base_facts()
        unsafe["request"]["requested_amount"] = 9_007_199_254_740_992
        with self.assertRaises(InputContractError):
            decide(unsafe)

    def test_deterministic_bytes_and_hash_for_100_runs(self) -> None:
        facts = base_facts()
        expected_bytes = decision_bytes(facts)
        expected_hash = decide(facts)["facts_hash"]
        for _ in range(100):
            self.assertEqual(expected_bytes, decision_bytes(facts))
            self.assertEqual(expected_hash, decide(facts)["facts_hash"])

    def test_policy_text_contains_only_five_public_policies_and_no_gold(self) -> None:
        path = Path(__file__).parents[1] / "policies" / "policy_text.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(
            ["REFUND-01", "REFUND-02", "REFUND-03", "REFUND-04", "REFUND-05"],
            [policy["id"] for policy in payload["policies"]],
        )
        self.assertNotIn("test_cases", payload)
        self.assertNotIn("gold_decision", payload)


if __name__ == "__main__":
    unittest.main()
