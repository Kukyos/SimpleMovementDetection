# Builds dist\MotionStudio\MotionStudio.exe (a folder app, models included). Run from the repo root.
#   .\build_studio.ps1             full build (slow: torch + CUDA). Only needed when a library changes.
#   .\build_studio.ps1 -CodeOnly   copy the app's .py files into the built app (seconds).
# Check a build: dist\MotionStudio\MotionStudio.exe --check   -> dist\MotionStudio\check.log
param([switch]$CodeOnly)
$code = "motion_studio.py", "motion_v4.py", "motion_v3.py", "motion_yolo.py"
if (-not $CodeOnly) {
    python -m pip install -q pyinstaller PySide6 pillow
    python -c "from huggingface_hub import snapshot_download as s; s('depth-anything/Depth-Anything-V2-Small-hf', local_dir='models/depth-anything-v2-small')"
    python -c "from ultralytics import YOLO; YOLO('yolo11m-seg.pt'); YOLO('yolov8m-oiv7.pt')"
    # icon: two signal lamps
    python -c "from PIL import Image, ImageDraw; im = Image.new('RGBA', (256, 256)); d = ImageDraw.Draw(im); d.rounded_rectangle((8, 8, 248, 248), 48, fill='#1e1e2e'); d.ellipse((40, 72, 124, 156), fill='#a6e3a1'); d.ellipse((132, 100, 216, 184), fill='#f38ba8'); im.save('studio.ico', sizes=[(256, 256), (64, 64), (32, 32), (16, 16)])"
    $excl = $code | ForEach-Object { "--exclude-module"; [IO.Path]::GetFileNameWithoutExtension($_) }
    python -m PyInstaller --noconfirm --windowed --name MotionStudio --icon studio.ico `
      --add-data "yolo11m-seg.pt;." --add-data "yolov8m-oiv7.pt;." --add-data "models;models" --add-data "studio.ico;." `
      --collect-data ultralytics --collect-binaries torchvision `
      --collect-submodules transformers.models.depth_anything --collect-submodules transformers.models.dinov2 `
      --collect-submodules scipy --hidden-import scipy._external.array_api_compat.numpy.fft --exclude-module sklearn `
      --exclude-module tensorflow --exclude-module keras --exclude-module jax --exclude-module flax `
      --recursive-copy-metadata transformers --copy-metadata ultralytics --copy-metadata lap `
      @excl studio_launcher.py
    if (-not $?) { exit 1 }
    # PyInstaller skips torchvision's compiled ops (_C_stable.pyd): without them YOLO and depth fail
    $tv = python -c "import torchvision, os; print(os.path.dirname(torchvision.__file__))"
    Copy-Item "$tv\*.pyd" dist\MotionStudio\_internal\torchvision\
}
New-Item -ItemType Directory -Force dist\MotionStudio\app | Out-Null
Copy-Item $code dist\MotionStudio\app\
