# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH)
datas = [
    (str(root / "models" / name), "models")
    for name in ("hand_landmarker.task", "yunet.onnx", "sface.onnx", "yunet-LICENSE.txt", "sface-LICENSE.txt")
]
datas += collect_data_files("cv2", includes=["LICENSE*"])
for distribution in ("mediapipe", "opencv-contrib-python", "pyautogui", "Pillow", "python-dotenv", "PyInstaller"):
    datas += copy_metadata(distribution, recursive=distribution != "PyInstaller")

python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.is_file():
    datas.append((str(python_license), "licenses/python"))

a = Analysis(
    [str(root / "main.py")],
    binaries=collect_dynamic_libs("mediapipe"),
    datas=datas,
    hooksconfig={"matplotlib": {"backends": ["Agg"]}},
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="GestureAI-Windows-x64",
    icon=str(root / "assets" / "windows" / "GestureAI.ico"),
    console=False,
    upx=False,
)
