"""Entry point of MotionStudio.exe.

The app's own code (motion_studio.py, motion_v4.py, ...) is NOT frozen into the exe: it runs from
the `app` folder beside it. Changing the app = copying .py files (`.\\build_studio.ps1 -CodeOnly`),
no rebuild. A rebuild is only needed when a library changes.

MotionStudio.exe --check   imports and runs every heavy piece once, writes check.log, exits.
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
    import cv2, numpy, torch, torchvision, transformers, ultralytics, PIL  # noqa
    from PySide6 import QtCore, QtGui, QtWidgets  # noqa
    from transformers import AutoModelForDepthEstimation  # noqa
    import concurrent.futures, dataclasses, json, argparse  # noqa


def check():
    """One run that touches everything the app needs; every failure is logged, not just the first."""
    import numpy as np
    lines = []

    def step(name, fn):
        try:
            lines.append(f"ok    {name}: {fn()}")
        except Exception:
            lines.append(f"FAIL  {name}\n{traceback.format_exc()}")

    import torch
    step("cuda", lambda: torch.cuda.is_available())
    step("torchvision nms", lambda: __import__("torchvision").ops.nms(
        torch.tensor([[0., 0, 1, 1]]), torch.tensor([1.]), 0.5).tolist())
    step("app files", lambda: __import__("motion_v4").__file__)
    frame = np.zeros((480, 640, 3), np.uint8)
    for w in ("yolo11m-seg.pt", "yolov8m-oiv7.pt"):
        step(w, lambda w=w: len(__import__("ultralytics").YOLO(os.path.join(sys._MEIPASS, w)).track(frame, verbose=False)))
    step("depth model", lambda: __import__("motion_v4").Depth()(frame).shape)
    step("Qt", lambda: __import__("PySide6.QtWidgets").__version__)
    with open(os.path.join(HERE, "check.log"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        import motion_studio
        motion_studio.main()
