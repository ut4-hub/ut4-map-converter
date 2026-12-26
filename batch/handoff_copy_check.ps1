# handoff_copy_check.ps1 -Map <Map> -HandOff <hand-off folder> -Copy <folder that holds Content\>
# The Windows cook's copy check (same rules as handoff_copy_check.sh / mac_cook_pak.sh): every Content/ line of SHA256SUMS must be in the copy with the same checksum;
# no SUMS, no Content/ line, the level or an existing BuiltData file not in the SUMS = refuse.  Exit 0 = equal, 5 = refuse (one line says why).  Names are compared as text.
param([Parameter(Mandatory=$true)][string]$Map, [Parameter(Mandatory=$true)][string]$HandOff, [Parameter(Mandatory=$true)][string]$Copy)
function Refuse($t) { Write-Output "REFUSE ${Map}: $t"; exit 5 }
$sums = Join-Path $HandOff 'SHA256SUMS'
if (-not (Test-Path $sums) -or (Get-Item $sums).Length -eq 0) { Refuse 'no SHA256SUMS in the hand-off: cannot check the copy' }
$e = @{}
foreach ($l in Get-Content $sums) { if ($l -match '^([0-9a-fA-F]{64})  (Content/.+)$') { $e[$Matches[2]] = $Matches[1].ToLower() } }
if ($e.Count -eq 0) { Refuse 'SHA256SUMS names no Content/ file (0 files checked)' }
if (-not $e.ContainsKey("Content/RecoveredMaps/$Map.umap")) { Refuse "the level Content/RecoveredMaps/$Map.umap is not in SHA256SUMS" }
foreach ($bd in Get-ChildItem -Path (Join-Path $HandOff 'Content') -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.BaseName -ceq "${Map}_BuiltData" }) {
  $r = 'Content/' + $bd.FullName.Substring((Join-Path $HandOff 'Content').Length).TrimStart('\','/').Replace('\','/')
  if (-not $e.ContainsKey($r)) { Refuse "$r is in the hand-off but not in SHA256SUMS" } }
$bad = @()
foreach ($k in $e.Keys) { $f = Join-Path $Copy $k; if (-not (Test-Path -LiteralPath $f) -or ((Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLower() -ne $e[$k])) { $bad += $k; if ($bad.Count -ge 5) { break } } }
if ($bad.Count -gt 0) { Refuse ('the copy differs from the hand-off (missing or other checksum): ' + ($bad -join ' ')) }
# two folders that differ only in case (Maps/P4V + Maps/p4v): this disk ignores case and would merge them, the Linux cook hides one from the other
$dirs = @{}
foreach ($k in $e.Keys) { $p = $k.Split('/'); for ($i = 1; $i -lt $p.Count; $i++) { $pre = ($p[0..($i-1)] -join '/'); $dirs[$pre.ToLower()] += @($pre) } }
$tw = @(); foreach ($v in $dirs.Values) { $u = @($v | Sort-Object -Unique -CaseSensitive); if ($u.Count -gt 1) { $tw += ($u -join ' | ') } }
if ($tw.Count -gt 0) { Refuse ('CASE-FOLD-CHECK FAIL folders that differ only in case: ' + ($tw[0..([Math]::Min(5,$tw.Count-1))] -join '; ')) }
Write-Output "OK ${Map}: the copy equals the hand-off ($($e.Count) files, sha256)"; exit 0
