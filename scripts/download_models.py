"""
Download the camera models into the models/ directory.

Run once before starting the application:
    python scripts/download_models.py
"""

import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile

ZOO_REVISION = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
ZOO_WEIGHTS = f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{ZOO_REVISION}/models"
ZOO_LICENSES = f"https://raw.githubusercontent.com/opencv/opencv_zoo/{ZOO_REVISION}/models"
MODELS = (
    (
        "hand_landmarker.task",
        "https://storage.googleapis.com/mediapipe-models/"
        "hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task",
        None,
    ),
    (
        "yunet.onnx",
        f"{ZOO_WEIGHTS}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    (
        "sface.onnx",
        f"{ZOO_WEIGHTS}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
    ("yunet-LICENSE.txt", f"{ZOO_LICENSES}/face_detection_yunet/LICENSE", None),
    ("sface-LICENSE.txt", f"{ZOO_LICENSES}/face_recognition_sface/LICENSE", None),
)

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"


def has_digest(path: Path, sha256: str | None) -> bool:
    if sha256 is None:
        return path.is_file() and path.stat().st_size > 0
    if not path.is_file():
        return False
    with path.open("rb") as saved:
        return hashlib.file_digest(saved, "sha256").hexdigest() == sha256


def download_all() -> None:
    MODELS_DIR.mkdir(exist_ok=True)
    for filename, url, sha256 in MODELS:
        dest = MODELS_DIR / filename
        if has_digest(dest, sha256):
            print(f"  [OK] {filename} already present ({dest.stat().st_size:,} bytes)")
            continue
        print(f"  [..] Downloading {filename} ...", end=" ", flush=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=MODELS_DIR, suffix=".tmp", delete=False) as pending:
                temporary = Path(pending.name)
                with urllib.request.urlopen(url, timeout=60) as response:
                    shutil.copyfileobj(response, pending)
            if not has_digest(temporary, sha256):
                raise ValueError(f"{filename}: downloaded file did not pass verification")
            temporary.replace(dest)
            print(f"done ({dest.stat().st_size:,} bytes)")
        except (OSError, ValueError) as exc:
            print(f"\nERROR: {exc}", file=sys.stderr)
            sys.exit(1)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    print("All models ready.")


if __name__ == "__main__":
    download_all()
