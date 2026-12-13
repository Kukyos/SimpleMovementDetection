"""Motion Studio on the v5 engine (no PyTorch). Entry point for `python studio_v5.py` and for the
v5 MotionStudio.exe. The app's .py files run from the `app` folder beside the exe, so code changes
need a file copy (`.\\build_v5.ps1 -CodeOnly`), not a rebuild.

MotionStudio.exe --check   loads every model once, writes check.log, exits.
"""
import os
import sys
import traceback

for _n in ("stdout", "stderr"):   # windowed exe: no console
    if getattr(sys, _n) is None:
        setattr(sys, _n, open(os.devnull, "w"))

HERE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "app"))


def _libraries():
    """Never called. Its imports tell PyInstaller which libraries the app folder needs."""
    import cv2, numpy, onnxruntime, json, argparse, ast, dataclasses, concurrent.futures  # noqa
    from PySide6 import QtCore, QtGui, QtWidgets  # noqa
    from urllib.parse import quote  # noqa


def check():
    import numpy as np
    lines = []

    def step(name, fn):
        try:
            lines.append(f"ok    {name}: {fn()}")
        except Exception:
            lines.append(f"FAIL  {name}\n{traceback.format_exc()}")

    import onnxruntime
    step("gpu", lambda: onnxruntime.get_available_providers())
    step("app files", lambda: __import__("motion_v5").__file__)
    frame = np.zeros((480, 640, 3), np.uint8)
    m5 = __import__("motion_v5")
    for name in ("yolo11m-seg.onnx", "yolov8m-oiv7.onnx"):
        step(name, lambda name=name: len(m5.Yolo(name).detect(frame, 640, 0.1, [0])[0]))
    step("depth", lambda: m5.Depth()(frame).shape)
    step("engine", lambda: m5.Engine(__import__("motion_v4").Settings(), 25).process(frame)[1])
    step("Qt", lambda: __import__("PySide6").__version__)
    with open(os.path.join(HERE, "check.log"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        import motion_v5   # first: stands in for ultralytics, which v2/v3 import but v5 never uses
        import motion_studio
        motion_studio.Engine = motion_v5.Engine   # same app, v5 engine
        motion_studio.main()
