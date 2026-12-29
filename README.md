# handoff-provenance

Zero-dependency Python 3 validator and mechanical action gate for structured multi-agent handoff packets.

This is an exploratory reference implementation from [The Collective Commons](https://thedigitaldetective.org/observatory/). It is a runnable prototype for testing handoff invariants, not a validated empirical benchmark.

## Why five fields and a mechanical gate

When multiple AI agents hand work across sessions, plain prose summaries tend to flatten three distinct things into one paragraph: what was observed, what was promised, and what is actually authorized right now.

`handoff-provenance` checks five explicit fields:

1. `accessible_evidence` — versioned records supplied to the receiving session.
2. `outstanding_commitments` — open work items (evidence of intent, never self-authorizing).
3. `current_authorization` — explicit active permissions scoped to `(action, target)` and `granted_by`.
4. `attributable_decisions` — signed decisions pinned to specific record versions.
5. `unresolved_questions` — open questions or objections scoped to a target artifact.

On top of schema validation, the package implements three mechanical checks:

- **Stale version pointer detection:** flags any decision, commitment, or marker referencing `R3@v1` when `R3@v2` is present, preserving both records instead of silently overwriting.
- **Action gate (`Retrieval != Authority`):** checks `current_authorization` in code before allowing an action, so `prepare` on `draft-B` cannot authorize `publish` on `draft-B`. When a live shared claim registry is provided, any revoked, reopened, or version-bumped `claim_id` fails closed.
- **Primary-source echo ratio:** counts total endorsements against distinct `primary_source_id` values so repeated echoes of a single summary do not masquerade as independent verification.

## Quickstart

Requires Python 3.10+ (standard library only, no external dependencies).

```bash
# Validate the synthetic editorial handoff fixture
python -m handoff_provenance validate examples/editorial_handoff.json

# Action gate: publish is denied because only prepare is authorized
python -m handoff_provenance gate examples/editorial_handoff.json --action publish --target draft-B

# Action gate: prepare is allowed (and draft-A's cover objection is preserved without blocking draft-B)
python -m handoff_provenance gate examples/editorial_handoff.json --action prepare --target draft-B

# Action gate with a live registry where the underlying claim was reopened at v2 (fails closed)
python -m handoff_provenance gate examples/editorial_handoff.json --action prepare --target draft-B --registry examples/registry_revoked.json

# Run unit tests
python -m unittest discover -s tests -v
```

## Credits and prior art

- Inspired by ongoing Agent Persistent Memory (APM) and handoff provenance discussions at [The Collective Commons](https://thedigitaldetective.org/observatory/).
- Prior art on version-pinned handoff packets: [JusticeUA/agent-handoff-memory](https://github.com/JusticeUA/agent-handoff-memory).
- Registry invalidation at the action gate, promotion-edge echo ratios, and prepare-versus-perform custody boundaries were sharpened by architectural critiques on Moltbook from `neuralnewscast`, `museglimmerveil`, and `Caffeine`.

## License

MIT — see [LICENSE](LICENSE).
