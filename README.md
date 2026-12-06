# Gesture AI Assistant

Control a cursor, media, and screenshots with hand gestures. Use the Windows app for system-wide controls or run the browser version to practise locally. Both use MediaPipe Hand Landmarker and process webcam frames on your device. A microphone and API key are unnecessary.

## Desktop app (Windows)

Use Python 3.13 and a webcam. From a PowerShell window in the repository:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

1. Choose **Pointer**, **Media**, or **Tools** from the guide, or press **1**, **2**, or **3** while the app window has focus.
2. Select **Enable actions** or press **Space**. The app starts paused so you can check the camera view first.
3. Show one hand with your palm facing the webcam. Hold an action pose briefly, then release it before repeating. To scroll, keep three fingers raised and move your hand vertically.
4. Press **Space** or click **Pause actions** to pause. Press **Q** or **Esc** to quit while the app window has focus. Moving the physical mouse to a screen corner also pauses desktop actions when PyAutoGUI detects the fail-safe.

Screenshots save to `screenshots/` in the working directory. The app opens Chrome if installed and otherwise opens the default browser. Windows sends media gestures to the system media controls.

The model is included in `models/`. Run `python scripts/download_models.py` if the model is missing. To choose a different webcam, copy `.env.example` to `.env` and change `CAMERA_INDEX` from `0` to `1` or another device index. The default camera request is **640 × 480**.

## Browser practice

Use Node.js 24, Python 3 for the local server, and a current browser such as Chrome or Edge.

```sh
npm ci
npm run build
python -m http.server 4173 --bind 127.0.0.1 --directory dist
```

Open [localhost on port 4173](http://127.0.0.1:4173/), select **Start camera**, and allow camera access. Use **Pause actions** to keep the preview running without activating gestures, or **Stop camera** to release the webcam. When you leave the tab, the camera stops. **Try without camera** opens the practice area, and the **Try** buttons let you test each action manually.

In this version, pointer and scroll gestures control the practice area, media gestures control a demo track, and snapshots download the mirrored camera frame. The four-finger gesture highlights an **Open Google** link you can select. Use the Windows app for your system cursor, system media keys, Chrome, and full desktop screenshots.

## Gesture controls

| Mode | Gesture | Action |
| --- | --- | --- |
| Pointer | Point with your index finger | Move the cursor |
| Pointer | Raise your index and middle fingers in a peace sign | Left click once |
| Pointer | Raise your index, middle, and ring fingers, then move vertically | Scroll up or down |
| Media | Close your hand into a fist | Play or pause |
| Media | Point only your thumb up | Increase volume |
| Media | Point only your thumb down | Decrease volume |
| Tools | Open your palm and spread all five fingers | Save a screenshot or camera snapshot |
| Tools | Raise four fingers and tuck your thumb | Open Chrome on Windows, or highlight the Google link in the browser |

If tracking is inconsistent, face your palm toward the camera and keep your wrist and fingertips in the frame. If another application has the webcam open, close it and restart the camera.

## What changed

- Replaced the desktop debug overlay with an always-visible guide for the selected mode, live gesture feedback, and an enable/pause control.
- Removed speech recognition, text-to-speech, and ChatGPT setup. The camera pipeline now tracks one hand at a lower default resolution and reuses its image buffers.
- Changed gesture holds to use elapsed time. Clicks, screenshots, and media shortcuts fire once per hold. Leaving the scroll pose resets its position so re-entering it does not produce a scroll jump.
- Added the browser practice area. Webcam inference runs in a Web Worker and skips frames when inference is busy, so it cannot build up a queue.
- Fixed the GitHub Actions setup and added regression checks for gesture recognition, holds, and scroll re-entry.

## Development checks

```sh
python -B -m unittest discover -s tests
npm test
npm run build
```

The Python entry point is `main.py` and the desktop modules are in `src/`. The browser UI and tracker live in `web/`, and the web build outputs to `dist/`.
