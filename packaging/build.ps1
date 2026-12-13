# Builds the The Chalkboard installer on Windows.
#   1. Run once:  winget install JRSoftware.InnoSetup
#   2. Then:      powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# Result: dist\The-Chalkboard-Setup-<version>.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$version = (Select-String -Path pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Building The Chalkboard $version" -ForegroundColor Cyan

# A separate build environment, so the build never changes the Python you use for `python -m backroom`.
if (-not (Test-Path .build-venv)) {
    Write-Host "Creating the build environment (first time only)..."
    python -m venv .build-venv
    if ($LASTEXITCODE) { throw "Could not create the build environment with 'python -m venv'." }
}
$py = Join-Path $root ".build-venv\Scripts\python.exe"

Write-Host "Installing the app and PyInstaller into the build environment..."
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet --upgrade . fmsave "pyinstaller>=6.10,<7"   # fmsave named: --upgrade skips dependencies it is not told about
if ($LASTEXITCODE) { throw "pip install failed (see the lines above)." }
& $py -c "import fmsave; print('Using fmsave', fmsave.__version__)"

Write-Host "Packing the app with PyInstaller (takes a minute or two)..."
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\backroom.spec
if ($LASTEXITCODE) { throw "PyInstaller failed (see the lines above)." }

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) {
    Write-Host ""
    Write-Host "Inno Setup 6 is not installed, so no Setup.exe was made." -ForegroundColor Yellow
    Write-Host "Install it with:  winget install JRSoftware.InnoSetup   then run this script again."
    Write-Host "The app itself is ready to try in: dist\The Chalkboard\The Chalkboard.exe"
    exit 1
}

Write-Host "Making the installer with Inno Setup..."
& $iscc "/DAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE) { throw "Inno Setup failed (see the lines above)." }

Write-Host ""
Write-Host "Done: dist\The-Chalkboard-Setup-$version.exe" -ForegroundColor Green
