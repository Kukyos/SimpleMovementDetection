# Builds the v5 Motion Studio (no PyTorch): dist\v5\MotionStudio\ and release\MotionStudio-v5-setup.exe.
#   .\build_v5.ps1             full build in the .venv5 environment (a few minutes)
#   .\build_v5.ps1 -CodeOnly   copy the app's .py files into the built app (seconds)
# Models: run `python export_onnx.py` once in the v4 environment first.
param([switch]$CodeOnly)
$code = "studio_v5.py", "motion_studio.py", "motion_v5.py", "motion_v4.py", "motion_v3.py", "motion_yolo.py"
$app = "dist\v5\MotionStudio"
if (-not $CodeOnly) {
    if (-not (Test-Path .venv5)) {
        python -m venv .venv5
        .venv5\Scripts\python -m pip install -q numpy opencv-python PySide6-Essentials onnxruntime-directml pyinstaller
    }
    if (-not (Test-Path studio.ico)) { python -c "from PIL import Image, ImageDraw; im = Image.new('RGBA', (256, 256)); d = ImageDraw.Draw(im); d.rounded_rectangle((8, 8, 248, 248), 48, fill='#1e1e2e'); d.ellipse((40, 72, 124, 156), fill='#a6e3a1'); d.ellipse((132, 100, 216, 184), fill='#f38ba8'); im.save('studio.ico', sizes=[(256, 256), (64, 64), (32, 32), (16, 16)])" }
    $excl = $code | Where-Object { $_ -ne "studio_v5.py" } | ForEach-Object { "--exclude-module"; [IO.Path]::GetFileNameWithoutExtension($_) }
    .venv5\Scripts\python -m PyInstaller --noconfirm --windowed --name MotionStudio --icon "$PWD\studio.ico" `
      --distpath dist\v5 --workpath build\v5 --specpath build\v5 `
      --add-data "$PWD\models\onnx;models\onnx" --add-data "$PWD\studio.ico;." `
      @excl studio_v5.py
    if (-not $?) { exit 1 }
}
New-Item -ItemType Directory -Force "$app\app" | Out-Null
Copy-Item $code "$app\app\"
Remove-Item "$app\check.log" -ErrorAction SilentlyContinue
if (-not $CodeOnly) {   # one-file installer: release\MotionStudio-v5-setup.exe
    $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    if (-not (Test-Path $iscc)) { winget install --id JRSoftware.InnoSetup -e --scope user --silent --accept-package-agreements }
    & $iscc /Q studio_v5.iss
}
