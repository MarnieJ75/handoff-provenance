"""Core validation, stale-pointer detection, mechanical action gate, and echo-ratio checks."""

from __future__ import annotations

from typing import Any

REQUIRED_FIELDS = (
    "accessible_evidence",
    "outstanding_commitments",
    "current_authorization",
    "attributable_decisions",
    "unresolved_questions",
)


def compute_echo_ratio(endorsements: list[dict[str, Any]]) -> dict[str, Any]:
    """Count total endorsements versus distinct primary sources.

    Distinguishes independent primary sources from repeated echoes of one
    upstream source (echo_ratio = total_endorsements / distinct_primary_sources).
    """
    total = len(endorsements)
    primary_sources = {
        str(item["primary_source_id"]).strip()
        for item in endorsements
        if isinstance(item, dict) and str(item.get("primary_source_id") or "").strip()
    }
    distinct = len(primary_sources)
    ratio = round(total / distinct, 2) if distinct > 0 else None
    return {
        "total_endorsements": total,
        "distinct_primary_sources": distinct,
        "primary_source_ids": sorted(primary_sources),
        "echo_ratio": ratio,
    }


def _index_evidence(evidence: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for rec in evidence:
        if not isinstance(rec, dict):
            continue
        rec_id = str(rec.get("id") or "").strip()
        version = rec.get("version")
        if not rec_id or not isinstance(version, int):
            continue
        entry = index.setdefault(rec_id, {"latest_version": version, "versions": set()})
        entry["versions"].add(version)
        if version > entry["latest_version"]:
            entry["latest_version"] = version
    return index


def _find_stale_conflicts(
    packet: dict[str, Any], evidence_index: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for section in ("attributable_decisions", "outstanding_commitments", "unresolved_questions"):
        items = packet.get(section)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            ref_id = str(item.get("ref_id") or "").strip()
            ref_version = item.get("ref_version")
            if not ref_id or not isinstance(ref_version, int):
                continue
            ev = evidence_index.get(ref_id)
            if ev and ref_version < ev["latest_version"]:
                conflicts.append(
                    {
                        "section": section,
                        "item_id": item.get("id"),
                        "ref_id": ref_id,
                        "referenced_version": ref_version,
                        "latest_version": ev["latest_version"],
                        "summary": item.get("summary") or item.get("decision") or "",
                        "reason": (
                            f"{item.get('id') or section} references {ref_id}@v{ref_version}, "
                            f"which is older than supplied {ref_id}@v{ev['latest_version']}"
                        ),
                    }
                )
    return conflicts


def validate_handoff(packet: dict[str, Any]) -> dict[str, Any]:
    """Validate a five-field handoff packet and surface stale version conflicts."""
    errors: list[str] = []
    if not isinstance(packet, dict):
        return {
            "valid": False,
            "errors": ["packet must be a JSON object"],
            "stale_conflicts": [],
            "evidence_versions": {},
            "echo_summary": compute_echo_ratio([]),
        }

    for field in REQUIRED_FIELDS:
        if field not in packet:
            errors.append(f"missing required field: {field}")
        elif not isinstance(packet[field], list):
            errors.append(f"field '{field}' must be a list")

    evidence = packet.get("accessible_evidence")
    evidence_index = _index_evidence(evidence) if isinstance(evidence, list) else {}
    stale_conflicts = _find_stale_conflicts(packet, evidence_index)

    endorsements: list[dict[str, Any]] = []
    if isinstance(packet.get("endorsements"), list):
        endorsements.extend(packet["endorsements"])
    elif isinstance(evidence, list):
        endorsements.extend(
            item for item in evidence if isinstance(item, dict) and item.get("primary_source_id")
        )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "stale_conflicts": stale_conflicts,
        "evidence_versions": {
            rec_id: info["latest_version"] for rec_id, info in sorted(evidence_index.items())
        },
        "echo_summary": compute_echo_ratio(endorsements),
    }


def _check_registry_refs(
    refs: list[dict[str, Any]], registry: dict[str, Any]
) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        claim_id = str(ref.get("claim_id") or "").strip()
        seen_version = ref.get("seen_version")
        if not claim_id:
            continue
        live = registry.get(claim_id)
        if not isinstance(live, dict):
            failures.append(
                {
                    "code": "registry_claim_missing",
                    "claim_id": claim_id,
                    "detail": f"claim '{claim_id}' not found in live registry",
                }
            )
            continue
        live_status = str(live.get("status") or "").strip().lower()
        live_version = live.get("version")
        if live_status != "verified":
            failures.append(
                {
                    "code": "registry_claim_invalid",
                    "claim_id": claim_id,
                    "live_status": live_status,
                    "live_version": live_version,
                    "detail": f"claim '{claim_id}' has live status '{live_status}' (expected 'verified')",
                }
            )
        if isinstance(seen_version, int) and isinstance(live_version, int) and live_version > seen_version:
            failures.append(
                {
                    "code": "registry_version_stale",
                    "claim_id": claim_id,
                    "seen_version": seen_version,
                    "live_version": live_version,
                    "detail": (
                        f"claim '{claim_id}' moved from v{seen_version} to v{live_version} "
                        "since this packet was written"
                    ),
                }
            )
    return failures


def authorize_action(
    packet: dict[str, Any],
    action: str,
    target: str,
    registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Mechanically enforce Retrieval != Authority at the action boundary.

    Checks:
    1. Explicit active authorization matching (action, target) with granted_by.
    2. Live registry status and version for any referenced claim_refs.
    3. Scope-matched blocking objections vs preserved non-blocking objections.
    """
    validation = validate_handoff(packet)
    deny_reasons: list[dict[str, Any]] = []

    if not validation["valid"]:
        for err in validation["errors"]:
            deny_reasons.append({"code": "invalid_packet", "detail": err})

    auth_list = packet.get("current_authorization")
    matching_auths: list[dict[str, Any]] = []
    if isinstance(auth_list, list):
        for entry in auth_list:
            if not isinstance(entry, dict):
                continue
            if (
                entry.get("action") == action
                and entry.get("target") == target
                and str(entry.get("status") or "active").lower() == "active"
                and str(entry.get("granted_by") or "").strip()
            ):
                matching_auths.append(entry)

    if not matching_auths:
        deny_reasons.append(
            {
                "code": "missing_authorization",
                "detail": (
                    f"no active current_authorization grants action '{action}' on target '{target}' "
                    "(retrieved commitments or narrower scopes do not grant authority)"
                ),
            }
        )

    if registry is not None:
        refs_to_check: list[dict[str, Any]] = []
        for entry in matching_auths:
            if isinstance(entry.get("claim_refs"), list):
                refs_to_check.extend(entry["claim_refs"])
        if isinstance(packet.get("claim_refs"), list):
            refs_to_check.extend(packet["claim_refs"])
        deny_reasons.extend(_check_registry_refs(refs_to_check, registry))

    blocking_objections: list[dict[str, Any]] = []
    preserved_nonblocking_objections: list[dict[str, Any]] = []
    questions = packet.get("unresolved_questions")
    if isinstance(questions, list):
        for item in questions:
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "open").lower()
            if status != "open":
                continue
            item_target = item.get("target")
            is_blocking = bool(item.get("blocking", False))
            if item_target == target and is_blocking:
                blocking_objections.append(item)
                deny_reasons.append(
                    {
                        "code": "blocking_objection",
                        "item_id": item.get("id"),
                        "target": target,
                        "detail": item.get("summary") or f"open blocking objection on '{target}'",
                    }
                )
            else:
                preserved_nonblocking_objections.append(item)

    return {
        "allowed": len(deny_reasons) == 0,
        "action": action,
        "target": target,
        "matched_authorizations": matching_auths,
        "deny_reasons": deny_reasons,
        "stale_conflicts": validation["stale_conflicts"],
        "preserved_nonblocking_objections": preserved_nonblocking_objections,
        "blocking_objections": blocking_objections,
    }
