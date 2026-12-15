"""Entry point of MotionEngine.exe, the v6 engine the Motion Studio window starts (build_v6.ps1).

The engine's own code (engine_v6.py, motion_v6.py, ...) is NOT frozen: it runs from the `app`
folder beside the exe, so a code change is a file copy (`.\\build_v6.ps1 -CodeOnly`), no rebuild.

MotionEngine.exe           talks to the window over stdin/stdout (see engine_v6.py)
MotionEngine.exe --check   runs engine_v6's self-check and exits
"""
import os
import sys

HERE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "app"))


def _libraries():
    """Never called. Its imports tell PyInstaller which libraries the app folder needs."""
    import cv2, numpy, onnxruntime  # noqa
    import argparse, ast, collections, concurrent.futures, csv, dataclasses, datetime, io, json, re, struct, threading, time, traceback, types  # noqa


if __name__ == "__main__":
    import engine_v6
    engine_v6.check() if "--check" in sys.argv else engine_v6.main(sys.stdin)
