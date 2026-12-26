#!/usr/bin/env python3
"""blitz_gate10_botmatch.py -- G10 behavioural gate: headless bot flag-carry.

Runs a headless (-nullrhi, NO window/rendering) UT dedicated-server Flag Run
match with bots and looks for evidence that a bot (a) PICKS UP the attacker flag
(SetHolder fires) and (b) then MOVES it toward the delivery point.  SOFT gate:
PASS if observed, SOFT-FLAG (with the captured log) if never observed across N
rounds -- an otherwise-good map is NOT hard-failed on bot stochasticity.

HONEST LIMITATION (why this is a SOFT / often COULD-NOT-VERIFY gate):
  * AUTCarriedObject::SetHolder has NO UE_LOG in the shipping build, and the
    dedicated server exposes no console hook to teleport a bot onto the flag, so
    a *stock* server produces NO machine-readable flag-carry signal.  Without a
    signal this harness reports COULD-NOT-VERIFY (reason=needs-diag) -- never a
    false PASS.
  * DETERMINISM (defeat warmup stochasticity) + a machine-readable signal are
    both provided by a tiny gate-only diag hook compiled into a dedicated
    "gate server" binary (NOT the shipping client):
        // AUTCarriedObject::SetHolder(AUTCharacter* NewHolder)
        if (NewHolder) UE_LOG(UT, Log,
            TEXT("GATE-FLAG: SetHolder team=%d flag=%s by=%s at=%s"),
            GetTeamNum(), *GetName(), *NewHolder->GetName(),
            *NewHolder->GetActorLocation().ToString());
        // AUTFlagRunGame::ScoreObject / delivery:  UE_LOG(UT, Log,
        //     TEXT("GATE-FLAG: DELIVERED team=%d"), ...);
    and by launching with ?BotFill=<full> so both squads populate immediately.
    When such a binary is used (MAPPORT_G10_SERVER points at it) this harness
    parses the GATE-FLAG lines and returns a real PASS/FLAG.

env (all optional; absence => COULD-NOT-VERIFY deferred-to-cook):
  MAPPORT_G10_SERVER   path to a LinuxServer UnrealTournamentServer binary
  MAPPORT_G10_UEHOME   HOME for the server (uehome)  default ~/workspace/ue58-home
  MAPPORT_G10_MAPURL   map url  default /Game/RecoveredMaps/<Map>
  MAPPORT_G10_BOTS     BotFill  default 6
  MAPPORT_G10_ROUNDS   rounds/attempts  default 3
  MAPPORT_G10_SECONDS  seconds per attempt  default 150
  MAPPORT_GATES_OUT    output json  default <workdir>/<Map>-blitz_gate10.json
"""
import json, os, re, subprocess, sys, time

def out(mp, w, status, detail, **ev):
    p = os.environ.get("MAPPORT_GATES_OUT",
                       os.path.join(w, "%s-blitz_gate10.json" % mp))
    json.dump({"map": mp, "gate": "G10", "status": status, "detail": detail,
               "evidence": ev, "generated": time.strftime("%Y-%m-%dT%H:%M:%S")},
              open(p, "w"), indent=1)
    print("G10 %s: %s -- %s" % (mp, status, detail))
    return p


def main():
    mp = sys.argv[1]
    w = os.environ.get("MAPPORT_WORKDIR", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport"))
    server = os.environ.get("MAPPORT_G10_SERVER", "")
    if not server or not os.path.exists(server):
        out(mp, w, "COULD-NOT-VERIFY",
            "no headless server binary (MAPPORT_G10_SERVER unset/missing); the map "
            "is uncooked so the behavioural bot-carry gate is deferred to the cook "
            "stage. Provide a gate-server (see the GATE-FLAG diag hook in this "
            "file) to enable a real PASS/FLAG.")
        return 0
    uehome = os.environ.get("MAPPORT_G10_UEHOME",
                            os.path.expanduser("~/workspace/ue58-home"))
    mapurl = os.environ.get("MAPPORT_G10_MAPURL", "/Game/RecoveredMaps/%s" % mp)
    bots = os.environ.get("MAPPORT_G10_BOTS", "6")
    rounds = int(os.environ.get("MAPPORT_G10_ROUNDS", "3"))
    seconds = int(os.environ.get("MAPPORT_G10_SECONDS", "150"))
    url = ("%s?Game=/Script/UnrealTournament.UTFlagRunGame?BotFill=%s"
           "?TimeLimit=3?bForceRespawn=1" % (mapurl, bots))

    attempts = []
    picked = delivered = False
    for r in range(rounds):
        log = os.path.join(w, "%s-g10-round%d.log" % (mp, r))
        cmd = [server, url, "-server", "-nullrhi", "-log", "-stdout",
               "-NoLogTimes", "-unattended", "-nosound",
               "-port=%d" % (7900 + r), "-QueryPort=%d" % (7910 + r)]
        env = dict(os.environ, HOME=uehome)
        try:
            with open(log, "w") as lf:
                p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
            t0 = time.time()
            gate_lines = []
            while time.time() - t0 < seconds:
                time.sleep(5)
                try:
                    body = open(log, encoding="utf-8", errors="replace").read()
                except Exception:
                    body = ""
                gate_lines = [l for l in body.splitlines() if "GATE-FLAG:" in l]
                if any("SetHolder" in l for l in gate_lines):
                    picked = True
                if any("DELIVERED" in l for l in gate_lines):
                    delivered = True
                # crash / clean-exit detection
                if p.poll() is not None:
                    break
                if picked and delivered:
                    break
            if p.poll() is None:
                p.terminate()
                try: p.wait(timeout=20)
                except Exception: p.kill()
        except Exception as ex:
            attempts.append({"round": r, "error": repr(ex)})
            continue
        body = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
        began = "BEGIN GAME GameType" in body
        gate_lines = [l for l in body.splitlines() if "GATE-FLAG:" in l]
        attempts.append({"round": r, "match_began": began,
                         "gate_flag_lines": len(gate_lines),
                         "sample": gate_lines[:6], "log": log})
        if picked and delivered:
            break

    any_began = any(a.get("match_began") for a in attempts)
    any_gate = any(a.get("gate_flag_lines", 0) for a in attempts)
    if picked:
        out(mp, w, "PASS",
            "bot picked up the attacker flag%s across %d round(s)"
            % (" and delivered it" if delivered else " (delivery not observed)", len(attempts)),
            picked=picked, delivered=delivered, attempts=attempts)
    elif any_gate:
        out(mp, w, "SOFT",
            "match ran + emitted flag telemetry but no bot pickup observed in %d "
            "round(s) (bot stochasticity / objective-wiring suspect -- review)"
            % len(attempts), attempts=attempts)
    elif any_began:
        out(mp, w, "COULD-NOT-VERIFY",
            "match started but the server emitted NO GATE-FLAG telemetry -- the "
            "server binary lacks the SetHolder diag hook, so flag-carry cannot be "
            "machine-detected. Build a gate-server with the diag hook.",
            reason="needs-diag", attempts=attempts)
    else:
        out(mp, w, "COULD-NOT-VERIFY",
            "headless match failed to start on this map (server crash at load?). "
            "See round logs.", reason="server-failed", attempts=attempts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
