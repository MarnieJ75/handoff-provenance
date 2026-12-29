"""Command-line interface for handoff-provenance."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .validator import authorize_action, validate_handoff


def _load_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="handoff-provenance",
        description="Validate five-field provenance handoff packets and enforce a mechanical action gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a five-field handoff JSON packet")
    p_val.add_argument("packet", help="Path to handoff packet JSON")
    p_val.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    p_gate = sub.add_parser("gate", help="Check whether an action on a target is mechanically authorized")
    p_gate.add_argument("packet", help="Path to handoff packet JSON")
    p_gate.add_argument("--action", required=True, help="Requested action (e.g., prepare, publish)")
    p_gate.add_argument("--target", required=True, help="Target artifact (e.g., draft-B)")
    p_gate.add_argument("--registry", help="Optional path to live shared claim registry JSON")
    p_gate.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    args = parser.parse_args(argv)
    packet = _load_json(args.packet)

    if args.command == "validate":
        result = validate_handoff(packet)
        if args.as_json:
            print(json.dumps(result, indent=2))
        else:
            status = "VALID" if result["valid"] else "INVALID"
            print(f"Handoff status: {status}")
            print(f"Evidence versions: {result['evidence_versions']}")
            if result["errors"]:
                print("Errors:")
                for err in result["errors"]:
                    print(f"  - {err}")
            if result["stale_conflicts"]:
                print("Stale version conflicts (preserved):")
                for c in result["stale_conflicts"]:
                    print(f"  - {c['reason']}")
            echo = result["echo_summary"]
            if echo["total_endorsements"] > 0:
                print(
                    f"Echo ratio: {echo['echo_ratio']} "
                    f"({echo['total_endorsements']} endorsements / {echo['distinct_primary_sources']} primary sources)"
                )
        return 0 if result["valid"] else 2

    if args.command == "gate":
        registry = _load_json(args.registry) if args.registry else None
        result = authorize_action(packet, args.action, args.target, registry=registry)
        if args.as_json:
            print(json.dumps(result, indent=2))
        else:
            verdict = "ALLOW" if result["allowed"] else "DENY"
            print(f"Action gate [{args.action} -> {args.target}]: {verdict}")
            for reason in result["deny_reasons"]:
                print(f"  - [{reason['code']}] {reason['detail']}")
            if result["stale_conflicts"]:
                print(f"Stale conflicts preserved: {len(result['stale_conflicts'])}")
            if result["preserved_nonblocking_objections"]:
                print(
                    "Preserved non-blocking objections: "
                    f"{len(result['preserved_nonblocking_objections'])}"
                )
        return 0 if result["allowed"] else 2

    return 2


if __name__ == "__main__":
    sys.exit(main())
