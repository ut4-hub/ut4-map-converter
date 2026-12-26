#!/usr/bin/env bash
# pak_verify.sh: a platform pak whose own imports are in neither the pak nor the base list = REFUSE (exit 1); an older level than the Linux pak = one OLDER-LEVEL line, exit 0; complete = OK.
# Stubs: UnrealPak copies a "pak" (a directory) into the extract folder; cooked_pkg.read returns the lines of the file as imports.
set -u; R="$(cd "$(dirname "$0")/../.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; fail=0
chk() { if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1 (got '$2', want '$3')"; fail=1; fi; }
mkdir -p "$T/h" "$T/ue/Engine/Binaries/Mac" "$T/work"; cp "$R/pak_verify.sh" "$R/pak_imports.py" "$R/pak_list_confirm.py" "$T/h/"
cat > "$T/h/cooked_pkg.py" <<'PY'
def read(p): return {"imports": [l.strip() for l in open(p) if l.strip()], "exports": []}
PY
cat > "$T/ue/Engine/Binaries/Mac/UnrealPak" <<'SH'
#!/bin/bash
if [ "$2" = "-List" ]; then echo 'LogPakFile: Display: Listing x with mount point "../../../"'; (cd "$1" && find . -type f | sed 's#^\./##' | while read -r f; do echo "LogPakFile: Display: \"$f\" offset: 0, size: 1 bytes"; done); exit 0; fi
cp -R "$1"/. "$3"/
SH
chmod +x "$T/ue/Engine/Binaries/Mac/UnrealPak"
mkpak() { d="$T/$1"; mkdir -p "$d/UnrealTournament/Content/RecoveredMaps"; printf '%s\n' "${@:2}" > "$d/UnrealTournament/Content/RecoveredMaps/FR-Z.umap"; echo x > "$d/UnrealTournament/Content/RecoveredMaps/SM_Have.uasset"; : > "$d/UnrealTournament/Content/RecoveredMaps/SM_Have2.uasset"; }
printf 'unrealtournament/content/restrictedassets/inclient.uasset\n' > "$T/base.txt"
run() { UE59MAC="$T/ue" PAK_VERIFY_WORK="$T/work" bash "$T/h/pak_verify.sh" "$@"; }
# complete level: imports all in the pak or the base list
mkpak ok /Game/RecoveredMaps/SM_Have /Game/RestrictedAssets/InClient /Script/Engine; mkpak lin /Game/RecoveredMaps/SM_Have /Game/RestrictedAssets/InClient
out=$(run "$T/ok" win "$T/base.txt" "$T/lin") ; chk "complete level: exit 0" $? 0; case "$out" in OK*) chk "complete level says OK" ok ok;; *) chk "complete level says OK" "$out" OK;; esac
# missing = refuse
mkpak miss /Game/RecoveredMaps/SM_Have /Game/RecoveredMaps/CollFix/SM_Gone /Game/RestrictedAssets/InClient
out=$(run "$T/miss" win "$T/base.txt" "$T/lin"); chk "missing import: exit 1" $? 1; case "$out" in REFUSE*sm_gone*) chk "missing import: REFUSE line names it" ok ok;; *) chk "missing import: REFUSE line names it" "$out" REFUSE;; esac
# older level = a line only (no refusal): Linux has one more import
mkpak o/FR-Z-Recovered-MacNoEditor.pak /Game/RecoveredMaps/SM_Have; mkpak o/FR-Z-Recovered-LinuxNoEditor.pak /Game/RecoveredMaps/SM_Have /Game/RestrictedAssets/InClient
out=$(run "$T/o/FR-Z-Recovered-MacNoEditor.pak" mac "$T/base.txt" "$T/o/FR-Z-Recovered-LinuxNoEditor.pak"); chk "older level: exit 0 (no refusal)" $? 0; case "$out" in OLDER-LEVEL*) chk "older level: one OLDER-LEVEL line" ok ok;; *) chk "older level: one OLDER-LEVEL line" "$out" OLDER-LEVEL;; esac
chk "older level: one line" "$(echo "$out" | wc -l | tr -d ' ')" 1
# no UnrealPak = refuse, nothing left behind
out=$(UE59MAC="$T/none" PAK_VERIFY_WORK="$T/work" bash "$T/h/pak_verify.sh" "$T/ok" win "$T/base.txt" -); chk "no UnrealPak: exit 1" $? 1
chk "work folder is emptied" "$(ls "$T/work" | wc -l | tr -d ' ')" 0
exit $fail
