<div align="center">
  <img src="web/assets/gesture-mark.svg" width="68" height="68" alt="">
  <h1>Gesture AI Assistant</h1>
  <p><strong>Move the cursor, control media, and take screenshots with your hand.</strong></p>
  <p>System-wide controls on Windows and a browser practice area powered by MediaPipe.</p>
  <p>
    <a href="https://github.com/pranavprasad25/Gesture-AI-Assistant/releases/latest/download/GestureAI-Windows-x64.exe"><strong>Download Windows .exe</strong></a> ·
    <a href="#browser-practice">Browser setup</a> ·
    <a href="#gesture-guide">Gesture guide</a> ·
    <a href="#pinch-to-click">Pinch to click</a>
  </p>
  <a href="https://github.com/pranavprasad25/Gesture-AI-Assistant/actions/workflows/checks.yml">
    <img src="https://github.com/pranavprasad25/Gesture-AI-Assistant/actions/workflows/checks.yml/badge.svg?branch=main" alt="GitHub Actions checks">
  </a>
</div>

<p align="center">
  <img src="docs/previews/browser.png" width="880" alt="Browser workspace showing a hand-tracking preview and the Pointer, Media, and Tools gesture guide">
</p>

| Windows app | Browser practice |
| --- | --- |
| Move the system cursor, click, and scroll. | Practise on targets and a scrollable list. |
| Send system media keys, capture your desktop, and open Chrome. | Control a demo track, save a camera frame, and open Google from a link. |
| Pause actions from anywhere in Windows with Ctrl+Alt+P. | Use **Try** buttons to explore every action without a webcam. |

Camera frames are processed on your device. Setup requires no microphone, account, or API key.

## Download for Windows

1. [Download GestureAI-Windows-x64.exe](https://github.com/pranavprasad25/Gesture-AI-Assistant/releases/latest/download/GestureAI-Windows-x64.exe).
2. Double-click the downloaded file on Windows x64. The executable includes Python and the hand-tracking model.
3. Check the camera preview, choose a mode, and select **Enable actions**. If the preview is empty, open **Calibrate** and select another camera.

The executable is unsigned, so Windows SmartScreen may display a prompt. Download it from the [official GitHub release](https://github.com/pranavprasad25/Gesture-AI-Assistant/releases/latest). The executable saves screenshots under `%LOCALAPPDATA%\GestureAI\screenshots`.

## Run from source

~~~bash
git clone https://github.com/pranavprasad25/Gesture-AI-Assistant.git
cd Gesture-AI-Assistant
~~~

### Windows app

Use **Python 3.13** and a webcam. From the project folder that contains `requirements.txt` and `main.py`, run these PowerShell commands:

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/download_models.py
.\.venv\Scripts\python.exe main.py
~~~

1. Pick **Pointer**, **Media**, or **Tools** in the on-screen guide. Use <kbd>1</kbd>, <kbd>2</kbd>, or <kbd>3</kbd> while the window has focus.
2. The app starts paused. Check your camera view, then select **Enable actions** or press <kbd>Space</kbd>. If you need to switch webcams or tune the pointer, open **Calibrate**.
3. Face one palm toward the camera. Hold a pose briefly to trigger its action, then release before repeating.
4. Press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>P</kbd> to pause gestures even when another Windows app has focus. The camera preview stays live. To resume, return to Gesture AI and select **Enable actions** or press <kbd>Space</kbd>.
5. Press <kbd>Q</kbd> or <kbd>Esc</kbd> to quit while the app has focus. If Windows cannot register the global shortcut, the guide shows **Global pause unavailable**. You can still pause with <kbd>Space</kbd> in the app or move the physical mouse to a screen corner to trigger the fail-safe.

Screenshots save to [screenshots/](screenshots/). The browser shortcut opens Chrome when it’s installed and falls back to your default browser.

<details>
<summary>See the Windows app</summary>

<img src="docs/previews/windows.png" width="800" alt="Windows app with a tracked hand on the left and the Tools guide on the right">

</details>

#### Remember faces

1. Face recognition starts automatically with the Windows camera. When the preview shows **Unknown person**, keep one person in frame, look ahead, and turn slightly while the app takes five clear samples.
2. Check the preview in the name dialog, enter their name, and select **Save face**. Choose **Not now** to skip the prompt for that person until the next launch. You can still select **Remember face** to name them at any time.
3. On later launches, the app greets a confirmed match with **Hi, [name]!** after several clear views agree. If the view is unclear or more than one face is visible, it withholds the greeting.
4. Select **Manage** to forget a saved person or **Turn off** to stop recognition. Gesture actions pause during enrollment and profile management.

Face recognition works offline. The app saves names and face templates in `%LOCALAPPDATA%\GestureAI\faces-sface.sqlite3`. Camera photos from enrollment are only used in memory.

#### Air Command Wheel

With actions enabled in **Pointer** or **Media**, hold an open palm to open the wheel at the cursor. Point and move your finger toward one of the four options, then pinch to confirm it. Make a fist to dismiss the wheel. The options follow the foreground app, with browser tab controls, Spotify playback controls, and general desktop shortcuts. Switching windows closes the wheel. **Tools** keeps its open-palm screenshot gesture.

#### Gesture Studio

Open **Gesture Studio** or press **T** in the app. Pick one of three slots, record the same motion three times by pointing and drawing in the air, then lower your hand after each example. Pick a shortcut and select **Save gesture**. **Study setup** opens Notepad and your browser and starts a 25-minute timer in Gesture AI.

To run a saved shortcut, enable actions in **Pointer**, hold four fingers, then point and draw your motion. Lower your hand to finish. An unclear match leaves the shortcut idle. Switching windows cancels the attempt.

#### Air Ink for presentations

Open **Air Ink** or press **I**, enable actions, then switch to your slides. In **Pen**, point and pinch to draw across the primary display. Release to lift the pen. **Laser** shows a movable pointer, and a held thumb up switches between tools. Swipe left with an open palm for the next slide or right for the previous slide in apps that respond to Page Down and Page Up.

Hold a peace sign to undo the last stroke. Hold four fingers or select **Save PNG** to capture the desktop with your ink as a screenshot. **Ctrl+Alt+P** hides the overlay and pauses gestures. Resume in Gesture AI to continue the annotation.

#### Pass the Controls

Select **Pass Controls** or press **H**. With one clear face in view, hold a thumbs-up and release it when the panel asks. The app pauses when the operator steps out of view or another face joins. A guest can take a turn without entering a name.

Remembered people can select **Save my controls** to keep their mode, reach, sensitivity, click timing, and pinch preference. Gesture AI loads those settings on their next turn. **End handoff** restores the shared settings and pauses actions.

#### Two-Hand Mixer

In **Pointer**, select **Mixer** or press **M** to cycle through **Off**, **Volume**, and **Scroll**. Choose your pointer hand with the adjacent button or **D**. The blue hand moves the cursor and the green hand adjusts the selected control.

Keep pointing with your pointer hand. Point briefly with the other hand, then pinch and slowly move it up or down to change volume or scroll while the cursor keeps moving. Release the pinch to stop. Losing the pointer hand pauses the mixer until both hands are ready again.

#### Camera and cursor calibration

1. Open **Calibrate** or press <kbd>S</kbd> while the window has focus. Gesture actions pause so you can adjust your setup.
2. Use **<** and **>** to choose a numbered camera, then select **Preview**. If the selected camera cannot stream, the app attempts to restore the previous feed. Setup also opens automatically if the camera is unavailable on startup or disconnects.
3. Point toward the four blue corners. Adjust **Reach** to fit how far you comfortably move your hand, **Sensitivity** to change how quickly the cursor follows, and **Click hold** to set how long you need to hold either click gesture.
4. Turn on **Pinch to click** if you want an additional way to click. Select **Save & close** to keep your settings for the next launch. Select **Enable actions** when you’re ready.

<details>
<summary>See the calibration screen</summary>

<img src="docs/previews/calibration.png" width="800" alt="Windows calibration screen with a blue reach guide, camera picker, sensitivity and hold-time sliders, and Pinch to click enabled">

</details>

### Browser practice

Use **Node.js 24**, **Python 3** for the local server, and a current browser such as Chrome or Edge.

~~~bash
npm ci
npm run build
python -m http.server 4173 --bind 127.0.0.1 --directory dist
~~~

Open [localhost on port 4173](http://127.0.0.1:4173/) and choose **Start camera** or **Try without camera**. **Pause actions** keeps the preview running, and **Stop camera** releases your webcam. Leaving the tab also stops the camera.

## Gesture guide

| Mode | Hand pose | Action |
| --- | --- | --- |
| **Pointer** | Extend your index finger | Move the cursor |
| **Pointer** | Make a peace sign with your index and middle fingers | Left-click once |
| **Pointer** | Point first, then bring your thumb and index fingertips together and hold | Left-click once when **Pinch to click** is enabled |
| **Pointer** | Raise your index, middle, and ring fingers, then move your hand vertically | Scroll up or down |
| **Media** | Close your hand into a fist | Play or pause |
| **Media** | Point only your thumb up | Increase volume |
| **Media** | Point only your thumb down | Decrease volume |
| **Tools** | Open your palm and spread all five fingers | Save a desktop screenshot or camera frame |
| **Tools** | Raise four fingers and tuck your thumb | Open Chrome on Windows or highlight the **Open Google** link in the browser |

### Live gesture feedback

The guide highlights the command that matches your pose. With actions enabled, its ring fills until the gesture triggers. For single actions such as clicks and snapshots, **Release to repeat** means the hold has completed. If the pose belongs to another mode, the guide tells you which mode to use.

<details>
<summary>See the hold indicator in the browser</summary>

<img src="docs/previews/gesture-progress.png" width="880" alt="The Save snapshot command highlighted while the progress ring fills around an open-palm gesture">

</details>

### Pinch to click

Pinch-to-click is off by default. The peace sign works whether the option is on or off.

| Where | How to enable it |
| --- | --- |
| **Windows** | Open **Calibrate**, turn on **Pinch to click**, and select **Save & close**. Return to **Pointer** and select **Enable actions**. |
| **Browser** | Select **Pointer** and check **Pinch to click**. Your browser saves this preference when local storage is available. |

1. Point at your target with your index finger.
2. Touch your thumb and index fingertips while keeping the other fingers curled. The cursor holds its position as the ring fills, then clicks once.
3. Separate your fingertips and point again to repeat. On Windows, the **Click hold** slider applies to both the pinch and peace sign.

**Tracking tip.** Keep your wrist and fingertips in frame. If another app is using the webcam, close it and choose **Preview** on Windows or **Start camera** in the browser.

<details>
<summary>Camera settings and model files</summary>

The Windows app requests **640 × 480** by default. Copy [the example settings](.env.example) to an `.env` file to change the capture resolution or initial camera index. The camera picker displays one-based camera numbers, so Camera 1 corresponds to index 0. **Save & close** stores your preferences in `%LOCALAPPDATA%\GestureAI\settings.json`.

The hand-tracking model is included in [models/](models/). The Windows face-recognition feature uses OpenCV's YuNet and SFace. Run `python scripts/download_models.py` to fetch the face models and their licenses or restore missing model files.

</details>

## Performance

The Windows app tracks one hand at **640 × 480** by default and reuses its image buffers. The browser runs tracking in a Web Worker and skips frames while the tracker is busy.

In a 90-frame recorded test on one Windows machine, median tracking and display time went from **22.4 ms to 10.9 ms per frame** using each version’s default settings.

## Development

~~~bash
python -B -m unittest discover -s tests
npm test
npm run build
~~~

The Windows entry point is [main.py](main.py), with desktop modules in [src/](src/). The browser app lives in [web/](web/) and builds to `dist/`.

### Build the Windows executable

From the project folder on Windows x64, install the source requirements above, then run:

~~~powershell
.\.venv\Scripts\python.exe -m pip install PyInstaller==6.22.3
.\.venv\Scripts\python.exe scripts/download_models.py
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --workpath build/pyinstaller --distpath build/windows-release GestureAI.spec
~~~

The standalone executable is created at `build/windows-release/GestureAI-Windows-x64.exe`.
