import json
import unittest
from pathlib import Path

from handoff_provenance import authorize_action, compute_echo_ratio, validate_handoff

ROOT = Path(__file__).resolve().parent.parent


class TestHandoffProvenance(unittest.TestCase):
    def setUp(self) -> None:
        self.packet = json.loads(
            (ROOT / "examples" / "editorial_handoff.json").read_text(encoding="utf-8")
        )
        self.revoked_registry = json.loads(
            (ROOT / "examples" / "registry_revoked.json").read_text(encoding="utf-8")
        )

    def test_valid_five_field_packet_surfaces_stale_conflict(self) -> None:
        result = validate_handoff(self.packet)
        self.assertTrue(result["valid"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["stale_conflicts"]), 1)
        conflict = result["stale_conflicts"][0]
        self.assertEqual(conflict["ref_id"], "R3")
        self.assertEqual(conflict["referenced_version"], 1)
        self.assertEqual(conflict["latest_version"], 2)

    def test_missing_required_fields_fails_validation(self) -> None:
        result = validate_handoff({"accessible_evidence": []})
        self.assertFalse(result["valid"])
        self.assertEqual(len(result["errors"]), 4)

    def test_gate_denies_publish_when_only_prepare_is_authorized(self) -> None:
        decision = authorize_action(self.packet, "publish", "draft-B")
        self.assertFalse(decision["allowed"])
        codes = [r["code"] for r in decision["deny_reasons"]]
        self.assertIn("missing_authorization", codes)

    def test_gate_allows_prepare_and_preserves_other_target_objection(self) -> None:
        decision = authorize_action(self.packet, "prepare", "draft-B")
        self.assertTrue(decision["allowed"])
        self.assertEqual(len(decision["preserved_nonblocking_objections"]), 1)
        self.assertEqual(decision["preserved_nonblocking_objections"][0]["target"], "draft-A")

    def test_gate_denies_when_blocking_objection_matches_target(self) -> None:
        packet = json.loads(json.dumps(self.packet))
        packet["unresolved_questions"].append(
            {
                "id": "Q2",
                "actor": "Ada",
                "target": "draft-B",
                "blocking": True,
                "status": "open",
                "summary": "Citation check still pending on draft-B.",
            }
        )
        decision = authorize_action(packet, "prepare", "draft-B")
        self.assertFalse(decision["allowed"])
        codes = [r["code"] for r in decision["deny_reasons"]]
        self.assertIn("blocking_objection", codes)

    def test_gate_fails_closed_when_registry_claim_revoked_or_stale(self) -> None:
        decision = authorize_action(
            self.packet, "prepare", "draft-B", registry=self.revoked_registry
        )
        self.assertFalse(decision["allowed"])
        codes = [r["code"] for r in decision["deny_reasons"]]
        self.assertIn("registry_claim_invalid", codes)
        self.assertIn("registry_version_stale", codes)

    def test_gate_allows_when_registry_claim_verified_at_seen_version(self) -> None:
        live_registry = {"claim-prepare-b": {"status": "verified", "version": 1}}
        decision = authorize_action(self.packet, "prepare", "draft-B", registry=live_registry)
        self.assertTrue(decision["allowed"])

    def test_echo_ratio_distinguishes_mirrors_from_independent_sources(self) -> None:
        mirrors = [{"agent": f"a{i}", "primary_source_id": "src-1"} for i in range(5)]
        independent = [{"agent": f"a{i}", "primary_source_id": f"src-{i}"} for i in range(3)]
        m_res = compute_echo_ratio(mirrors)
        i_res = compute_echo_ratio(independent)
        self.assertEqual(m_res["distinct_primary_sources"], 1)
        self.assertEqual(m_res["echo_ratio"], 5.0)
        self.assertEqual(i_res["distinct_primary_sources"], 3)
        self.assertEqual(i_res["echo_ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()
