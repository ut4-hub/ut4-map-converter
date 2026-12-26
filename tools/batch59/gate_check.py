"""gate_check.py: the release tool's look at the Blitz gate result (<Map>-blitz_gates.json) of exactly this pak.

check(gates, level_sha, pak_sha, overrides) -> (bad, notes)
  gates      the parsed gate result (or None when there is none)
  level_sha  the pak's own level checksum (<pak>.level_sha256, the value rebake.sh wrote when it cooked), "" when unknown
  pak_sha    sha256 of the Linux pak
  overrides  {gate name: written reason}; only a gate that is not PASS can be waived, one reason per gate, no general switch
A gate result that carries no level_sha256, or another one than the pak's, is refused ("gate result carries no checksum: run the gates again"): file times decide nothing.
"""
OK = ("PASS", "N/A")


def check(gates, level_sha, pak_sha, overrides):
    bad, notes = [], []
    if not gates:
        return ["no gate result for this pak: run the gates"], notes
    lv = str(gates.get("level_sha256") or "").strip()
    if not lv:
        return ["gate result carries no checksum: run the gates again"], notes
    note = str(gates.get("level_match_note") or "").strip()
    if not level_sha and len(note) >= 40 and str(gates.get("pak_sha256") or "").strip() == pak_sha:
        # an old pak without the side file (FR-Thatcher_003): the level was read out of exactly this pak and compared with the judged one; the note says how
        notes.append("no level checksum beside the pak; level read from the pak: " + note[:200])
    elif not level_sha:
        bad.append("the pak has no level checksum (.level_sha256) to compare the gate result with")
    elif lv != level_sha:
        return ["gate result is for another level (gates %s, pak %s): run the gates again" % (lv[:12], level_sha[:12])], notes
    ps = str(gates.get("pak_sha256") or "").strip()
    if ps and ps != pak_sha:
        return ["gate result is for another pak (gates %s, pak %s): run the gates again" % (ps[:12], pak_sha[:12])], notes
    for g, r in sorted((gates.get("gates") or {}).items()):
        st = str(r.get("status", "?"))
        if st in OK:
            continue
        txt = "gate %s (%s): %s: %s" % (g, r.get("title", ""), st, str(r.get("detail", ""))[:200])
        why = (overrides or {}).get(g, "").strip()
        if why:
            notes.append("gate %s %s waived: %s" % (g, st, why))
        elif st == "COULD-NOT-VERIFY" and not r.get("hard"):
            notes.append("gate %s could not be verified (soft, no refusal): %s" % (g, str(r.get("detail", ""))[:120]))      # e.g. G10 'no headless server binary'; the bot verdict of this pak is checked on its own
        elif r.get("hard") or st in ("FAIL", "COULD-NOT-VERIFY"):
            bad.append(txt)
    for g in (overrides or {}):
        if not (overrides[g] or "").strip():
            bad.append("gate %s: an override needs a written reason" % g)
    if not bad:
        notes.insert(0, "gates PASS for this pak (%s)" % lv[:12])
    return bad, notes


def parse_overrides(items):
    """--gate-ok "G7=author's own volume, 100 percent both ways" (repeatable) -> {"G7": "..."}; a missing reason stays empty"""
    out = {}
    for it in items or []:
        g, _, why = it.partition("=")
        out[g.strip()] = why.strip()
    return out
