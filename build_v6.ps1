# Builds Motion Studio v6: dist\v6\MotionStudio\ and release\MotionStudio-v6-setup.exe.
#   .\build_v6.ps1             full build: Rust window + frozen engine + installer (a few minutes)
#   .\build_v6.ps1 -CodeOnly   copy the engine's .py files into the built app (seconds)
# Needs: .venv5 (build_v5.ps1 makes it), Rust, models\onnx (python export_onnx.py).
param([switch]$CodeOnly)
$code = "engine_v6.py", "motion_v6.py", "motion_v5.py", "motion_v4.py", "motion_v3.py", "motion_yolo.py"
$app = "dist\v6\MotionStudio"
if (-not $CodeOnly) {
    if (-not (Test-Path .venv5)) { throw "No .venv5: run .\build_v5.ps1 once first" }
    cargo build --release --manifest-path studio_v6\Cargo.toml
    if ($LASTEXITCODE) { exit 1 }
    $excl = $code | ForEach-Object { "--exclude-module"; [IO.Path]::GetFileNameWithoutExtension($_) }
    .venv5\Scripts\python -m PyInstaller --noconfirm --console --name MotionEngine --icon "$PWD\assets\icon.ico" `
      --distpath dist\v6 --workpath build\v6 --specpath build\v6 `
      --add-data "$PWD\models\onnx;models\onnx" --exclude-module PySide6 --exclude-module torch `
      @excl engine_launcher.py
    if ($LASTEXITCODE) { exit 1 }
    if (Test-Path $app) { Remove-Item -Recurse -Force $app }
    Move-Item dist\v6\MotionEngine $app
    Copy-Item studio_v6\target\release\motion-studio.exe "$app\MotionStudio.exe"
}
New-Item -ItemType Directory -Force "$app\app" | Out-Null
Copy-Item $code "$app\app\"
& "$app\MotionEngine.exe" --check
if ($LASTEXITCODE) { throw "engine self-check failed" }
if (-not $CodeOnly) {   # one-file installer: release\MotionStudio-v6-setup.exe
    $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    if (-not (Test-Path $iscc)) { winget install --id JRSoftware.InnoSetup -e --scope user --silent --accept-package-agreements }
    & $iscc /Q studio_v6.iss
    if ($LASTEXITCODE) { exit 1 }
}
