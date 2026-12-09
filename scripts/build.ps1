$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
python -m pip install -r requirements.txt -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw 'Installazione dipendenze fallita' }
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Test falliti' }
python -m PyInstaller --noconfirm --clean --onedir --windowed --name LabSoftwareCenter --add-data 'scripts/inventory.ps1;scripts' main.py
if ($LASTEXITCODE -ne 0) { throw 'Compilazione fallita' }
Compress-Archive -Path dist/LabSoftwareCenter/* -DestinationPath dist/LabSoftwareCenter-windows.zip -Force

python -m PyInstaller --noconfirm --clean --onefile --windowed --name LabSoftwareCenter-Launcher lsc_launcher.py
if ($LASTEXITCODE -ne 0) { throw 'Compilazione launcher fallita' }
$files = @('LabSoftwareCenter-windows.zip', 'LabSoftwareCenter-Launcher.exe')
$lines = foreach ($file in $files) {
    $hash = (Get-FileHash (Join-Path dist $file) -Algorithm SHA256).Hash.ToLower()
    "$hash  $file"
}
$lines | Set-Content -Encoding ascii dist/SHA256SUMS.txt
