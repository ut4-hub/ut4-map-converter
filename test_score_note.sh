#!/usr/bin/env bash
# test_score_note.sh: score_note.py against the REAL ready_record.py in a scratch work dir (no host, no client).
# The bot-match note must reach a ready record and change nothing else; every other record is left byte-identical.
cd "$(dirname "$0")"; H=$PWD; S=$(mktemp -d); trap 'rm -rf "$S"' EXIT
export MAPPORT_WORK="$S/work" MAPPORT_RECOVERED="$S/rec" MAPPORT_UE_VERSION=5.9 SCORE_NOTE_RR="$H/ready_record.py"
n=0; bad=0; t() { n=$((n+1)); if [ "$2" != "$3" ]; then bad=$((bad+1)); printf 'FAIL %s\n  got:  %s\n  want: %s\n' "$1" "$2" "$3"; fi; }
mk() { mkdir -p "$S/rec/$1/paks" "$S/work/batch59/claims/$1"; echo "pak $1" > "$S/rec/$1/paks/$1-Recovered-LinuxNoEditor.pak"; echo "[]" > "$S/rec/$1/viewpoints.json"; }
rr() { python3 "$H/ready_record.py" "$@" > /dev/null; }
sha() { shasum -a 256 "$S/rec/$1/paks/$1-Recovered-LinuxNoEditor.pak" | cut -d' ' -f1; }
get() { python3 -c 'import json,sys; j=json.load(open(sys.argv[1])); print(j.get(sys.argv[2]))' "$S/work/ready/$1.json" "$2"; }
sn() { python3 - "$@" < "$H/score_note.py"; }           # fed over stdin, as the check loops do
B1="bot match: OK captures=2 (kills=35 path=95/138)"; B2="bot match: FAIL flag never picked up (kills=12 path=26/138)"
# 1 ready record with other notes, a "queued" note and a dark acceptance
mk FR-A; rr FR-A --host h@x --origin mapsrc --checked linux --from-checker --accept-dark "dark as authored" --note "known client gap: editor plugin material; bot match: queued (runs on another check host); standing remark; checked with client exe:abc on picknode-03"
t a-out    "$(sn FR-A picknode-02 "$(sha FR-A)" "$B1")" "botmatch: file written; record note updated"
t a-status "$(get FR-A status)" ready
t a-notes  "$(get FR-A notes)" "known client gap: editor plugin material; standing remark; $B1; checked with client exe:abc on picknode-03"
t a-reason "$(get FR-A reason)" "dark scene accepted: dark as authored; known client gap: editor plugin material; standing remark; $B1; checked with client exe:abc on picknode-03"
t a-dark   "$(get FR-A accepted_dark)" "dark as authored"
t a-chk    "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["paks"]["linux"]["client_checked"])' "$S/work/ready/FR-A.json")" True
t a-host   "$(get FR-A host) $(get FR-A origin)" "h@x mapsrc"
t a-file   "$(cut -f2-4 "$S/work/batch59/botmatch/FR-A")" "picknode-02	$(sha FR-A)	$B1"
# a second result replaces the first, nothing piles up
sn FR-A picknode-02 "$(sha FR-A)" "$B2" > /dev/null
t a2-notes "$(get FR-A notes)" "known client gap: editor plugin material; standing remark; $B2; checked with client exe:abc on picknode-03"
# 2 ready record without any note
mk FR-B; rr FR-B --checked linux --from-checker
sn FR-B L "$(sha FR-B)" "$B1" > /dev/null; t b-notes "$(get FR-B notes) / $(get FR-B status) / $(get FR-B reason)" "$B1 / ready / $B1"
# 3 pending record: byte-identical afterwards
mk FR-C; rr FR-C --checked linux --hold "needs a look: too dark"; c0=$(shasum "$S/work/ready/FR-C.json")
t c-out  "$(sn FR-C L "$(sha FR-C)" "$B1")" "botmatch: file written; record is pending, left alone"; t c-same "$(shasum "$S/work/ready/FR-C.json")" "$c0"
# 4 failed record
mk FR-D; rr FR-D --fail "client check: did not load"; d0=$(shasum "$S/work/ready/FR-D.json")
t d-out  "$(sn FR-D L "$(sha FR-D)" "$B1")" "botmatch: file written; record is failed, left alone"; t d-same "$(shasum "$S/work/ready/FR-D.json")" "$d0"
# 5 the map was rebuilt since the match (other pak)
mk FR-E; rr FR-E --checked linux --from-checker --note "checked with client x on A"; e0=$(shasum "$S/work/ready/FR-E.json")
t e-out  "$(sn FR-E L 0000aaaa "$B1" | cut -c1-60)" "botmatch: file written; the record's Linux pak is another bu"; t e-same "$(shasum "$S/work/ready/FR-E.json")" "$e0"
# 6 a hold file put on a ready (published) map afterwards: the record is not touched (ready_record.py would make it pending)
mk FR-F; rr FR-F --checked linux --from-checker; echo "pulled: floor hole" > "$S/work/batch59/claims/FR-F/hold"; f0=$(shasum "$S/work/ready/FR-F.json")
t f-out  "$(sn FR-F L "$(sha FR-F)" "$B1")" "botmatch: file written; the map has a hold file, record left alone"; t f-same "$(shasum "$S/work/ready/FR-F.json")" "$f0"
# 7 no record; --file-only
mk FR-G; t g-out "$(sn FR-G L "$(sha FR-G)" "$B1")" "botmatch: file written; no record"
t h-out "$(sn FR-B L "$(sha FR-B)" "$B2" --file-only)" "botmatch: file written"; t h-notes "$(get FR-B notes)" "$B1"; t h-file "$(cut -f4 "$S/work/batch59/botmatch/FR-B")" "$B2"
# 8 a Mac pak added later by a plain call keeps the note
echo mac > "$S/rec/FR-A/paks/FR-A-Recovered-MacNoEditor.pak"; rr FR-A --host h@x --checked linux
t mac-notes "$(get FR-A notes) / $(get FR-A status)" "known client gap: editor plugin material; standing remark; $B2; checked with client exe:abc on picknode-03 / ready"
# 9 a record with a Linux and a (not client-checked) Mac pak: the note arrives, both paks stay as they were
mk FR-M; sleep 1; echo mac > "$S/rec/FR-M/paks/FR-M-Recovered-MacNoEditor.pak"; rr FR-M --checked linux --from-checker --note "checked with client x on A"
pk() { python3 -c 'import json,sys; j=json.load(open(sys.argv[1])); print(sorted((p, v["sha256"][:8], v["client_checked"]) for p, v in j["paks"].items()))' "$S/work/ready/$1.json"; }
m0=$(pk FR-M); t m-out "$(sn FR-M L "$(sha FR-M)" "$B1")" "botmatch: file written; record note updated"; t m-paks "$(pk FR-M)" "$m0"; t m-two "$(echo "$m0" | grep -c "mac")" 1
t m-notes "$(get FR-M notes)" "$B1; checked with client x on A"
# 10 the Mac pak is gone from the disk (a scratch copy of the tree): the call would drop it from the record -> the record is put back
rm "$S/rec/FR-M/paks/FR-M-Recovered-MacNoEditor.pak"; x0=$(shasum "$S/work/ready/FR-M.json")
t x-out "$(sn FR-M L "$(sha FR-M)" "$B2" | cut -c1-52)" "botmatch: file written; record PUT BACK unchanged (t"; t x-same "$(shasum "$S/work/ready/FR-M.json")" "$x0"
echo "test_score_note: $((n-bad)) of $n ok"; [ $bad = 0 ]
