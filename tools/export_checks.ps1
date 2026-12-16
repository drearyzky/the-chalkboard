# Writes the tables Claude needs from one save into exports\<save name>-<time>\ (JSON), for checking real field
# names and values. fmsave only reads the save; it never changes it. The exports hold your career's names and
# figures: keep them on this PC and don't post them anywhere.
#
#   powershell -ExecutionPolicy Bypass -File tools\export_checks.ps1 "C:\path\to\your save.fm"
#
# Needs the build environment (packaging\build.ps1 makes it on its first run).
param([Parameter(Mandatory = $true)][string]$Save)
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".build-venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Run packaging\build.ps1 once first (it makes the build environment)." -ForegroundColor Yellow; exit 1 }
if (-not (Test-Path -LiteralPath $Save)) { Write-Host "No save at: $Save" -ForegroundColor Yellow; exit 1 }

$name = [IO.Path]::GetFileNameWithoutExtension($Save) -replace '[^\w\-]', '_'
$out = Join-Path $root ("exports\" + $name + "-" + (Get-Date -Format "yyyyMMdd-HHmm"))
New-Item -ItemType Directory -Force -Path $out | Out-Null

# The managed club only: these tables refuse --all (and fmsave 0.17 crashes on it).
$tables = "finances", "transfer-offers", "loan-offers", "player-promises", "board-requests", "competition-objectives",
          "agent-contract-discussions", "pending-contract-renewals", "affiliates", "facilities", "players",
          "managed-clubs", "fixtures", "tactics", "selections"   # national team: does the save list it with the club?
& $py -m fmsave --version 2>&1 | Out-File -Encoding utf8 (Join-Path $out "fmsave-version.txt")
& $py -m fmsave info $Save 2>&1 | Out-File -Encoding utf8 (Join-Path $out "info.txt")
$failed = @()
foreach ($t in $tables) {
    Write-Host "  $t"
    # The app's own helper reads this one on FM27 27.2.1. Not for the contract tables: its fix would misread them there.
    $module = if ($t -eq "competition-objectives") { "backroom.fmsave_entry" } else { "fmsave" }
    $log = & $py -m $module export $Save $t --managed-club --format json -o (Join-Path $out "$t.json") 2>&1
    $log | Out-File -Encoding utf8 (Join-Path $out "$t.log.txt")
    if ($LASTEXITCODE) { $failed += $t }
}
Write-Host ""
if ($failed) { Write-Host ("Could not export: " + ($failed -join ", ") + " (see the .log.txt files)") -ForegroundColor Yellow }
Write-Host "Done. Tell Claude this folder: $out" -ForegroundColor Green
