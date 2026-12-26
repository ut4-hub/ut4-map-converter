# Blitz map acceptance-gate suite

Machine-verifies every reconstructed Blitz (Flag Run) map against a **fixed gate
list WITHOUT opening the game client**. Replaces the manual play-test that was
the batch bottleneck: no map "passes" until its gates pass.

## Files
| file | role |
|---|---|
| `blitz_gates.sh` | driver (one leg for `convert_map.sh`): runs the editor gate, the bot-match harness, then the aggregator |
| `blitz_gates_editor.py` | in-editor STATIC gates G1/G2/G3/G6/G7 — ticking editor, live physics, **read-only** (never saves the umap) |
| `blitz_gate10_botmatch.py` | G10 behavioural bot flag-carry harness (headless dedicated server; soft) |
| `blitz_gates.py` | offline aggregator (folds in G4/G5 from collision_qa, G8 from completeness, G9 from the cook log) **and** the batch `--summary` table |

## Gate list
| gate | hard? | source | PASS means |
|---|---|---|---|
| G1 flag-placement | hard | editor + dump | offense flag actor present, transform ≈ cooked-pak dump (tol 250uu XY / 450uu Z) |
| G2 delivery-placement | hard | editor + dump | delivery-point actor present, transform ≈ dump |
| G3 team/objective wiring | hard | editor | offense team 0, delivery team 1, both cast to their objective/proto class |
| G4 no-fall-through | hard | collision_qa | `nodes_nofloor=0` and `grid_passthrough=0` |
| G5 reachability | hard | collision_qa | `reach_fail=0` (author walk-graph fully traversable = round completable) |
| G6 doors | hard | editor | team doors have a resolvable team config |
| G7 hazards-correct | hard | editor (live traces) | no pain/kill volume overlaps walkable floor > 30% |
| G8 completeness | hard | completeness.py | parity O⊇C (no real content loss), no invisible/degenerate meshes |
| G9 cook-integrity | hard | cook log | 0 shader/material compile errors, materials have Metal/SM5 |
| G10 bot flag-carry | **soft** | headless server | a bot picks up + carries the attacker flag |

## Status vocabulary (per gate)
- `PASS` / `FAIL`
- `SOFT` — a non-blocking concern (e.g. flag exists + team-wired but the dump had
  no transform to match; BP door whose team prop is unreadable; completeness gaps
  that are cosmetic/known-gap, not lost geometry).
- `N/A` — nothing to check (no hazard volumes, no team doors). Non-blocking.
- `COULD-NOT-VERIFY` — the input the gate needs is absent. **Never a silent PASS.**
  `reason=deferred-to-cook` (G9/G10 on an uncooked map) is expected + non-blocking;
  any other reason is `blocked` and prevents a clean PASS.

## Verdict (per map)
- `HELD` — a HARD gate G1–G9 **FAILed** → flagged, do **not** ship.
- `NEEDS-VERIFY` — a HARD gate is `COULD-NOT-VERIFY` for a non-cook reason (a leg
  didn't produce its data).
- `PASS-PENDING-COOK` — all runnable hard gates PASS/SOFT/N-A; only cook-stage
  gates (G9/G10) are deferred. This is the normal outcome in the uncooked batch.
- `PASS` — every hard gate PASS/SOFT (a cook log + bot match were available).

## `<MAP>-blitz_gates.json` schema (`schema: blitz-gates/1`)
```jsonc
{
  "schema": "blitz-gates/1",
  "map": "FR-ChocolateFactory",
  "generated": "2026-08-09T18:...",
  "verdict": "HELD",
  "verdict_reason": "HARD gate(s) FAILED: G8",
  "gate_summary": "G1:PASS G2:PASS G3:PASS G4:PASS G5:PASS G6:SOFT G7:PASS G8:FAIL G9:CNV G10:CNV",
  "gates": {
    "G1": {
      "status": "PASS",
      "detail": "offense flag spawner at dump transform (dXY=0<=250 dZ=0<=450)",
      "hard": true,
      "title": "flag-placement",
      "evidence": {
        "actor_class": "UTBlitzFlagSpawner_C", "actor_label": "UTRedFlagBase",
        "actor_loc": [590,4374,-31], "dump_name": "UTBlitzFlagSpawner_67",
        "dump_truth": [590,4374,-31], "delta_xy": 0.0, "delta_z": 0.0,
        "tol_xy": 250.0, "tol_z": 450.0
      }
    }
    // ... G2 .. G10, each {status, detail, hard, title, evidence:{...}}
  }
}
```

## Usage
```bash
# per map (run inside the batch by convert_map.sh leg [15.9]):
bash gates/blitz_gates.sh FR-ChocolateFactory

# batch summary across every converted map:
python3 gates/blitz_gates.py --summary --workdir /path/to/data/work-mapport
```

## G10 determinism / limitation (honest)
`AUTCarriedObject::SetHolder` has **no `UE_LOG`** in the shipping build and the
dedicated server exposes no console hook to teleport a bot onto the flag, so a
*stock* server yields no machine-readable flag-carry signal → the harness reports
`COULD-NOT-VERIFY (needs-diag)`, never a false PASS. A real deterministic PASS/FLAG
needs a **gate-only** dedicated-server binary carrying a one-line diag hook (see
the `GATE-FLAG:` block in `blitz_gate10_botmatch.py`) launched via
`MAPPORT_G10_SERVER`; it launches `?BotFill=<full>` so both squads populate
immediately and parses the `GATE-FLAG: SetHolder / DELIVERED` lines.
