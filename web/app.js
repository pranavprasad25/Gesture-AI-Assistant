import { runCamera } from './camera.js';
import { connections, GestureHold, modes, PinchDetector, recognize } from './gestures.js';

const $ = (id) => document.getElementById(id);
const video = $('preview');
const overlay = $('landmarks');
const context = overlay.getContext('2d');
const camera = $('camera');
const audio = $('audio');
const volume = $('volume');
const board = $('target-area');
const cursor = $('virtual-cursor');
const scrollArea = $('scroll-area');
const hold = new GestureHold();
const pinch = new PinchDetector();
const pinchToggle = $('pinch-click');
const pinchPreference = 'gesture-ai.pinch-click';
try {
  pinchToggle.checked = localStorage.getItem(pinchPreference) === 'true';
} catch {
  // The checkbox works for this session if local storage is unavailable.
}
const modeButtons = document.querySelectorAll('[data-mode]');
const gestureList = $('gesture-list');
const detectedPose = $('current-pose');
const holdHint = $('hold-hint');
const poseModes = new Map(
  Object.entries(modes).flatMap(([key, gestures]) => gestures.map(({ pose }) => [pose, key])),
);
poseModes.set('Pinch', 'pointer');
const targets = board.querySelectorAll('[data-target]');

const help = {
  pointer: 'Move the pointer to a target, then make a peace sign to click.',
  media: 'Control the demo audio with gestures or the buttons below.',
  tools: 'Save a frame from your camera or open Google with the link below.',
};
const delayTip = 'Show one hand with your palm facing the camera. Hold a gesture briefly, then release to repeat.';
const clamp = (value, min = 0, max = 1) => Math.min(max, Math.max(min, value));
let mode = 'pointer';
let stopCamera;
let live = false;
let paused = false;
let lastHand;
let highlightedRow;
let lastSample = -Infinity;
let ignoreBefore = 0;
let scrollAnchor;
let pointer;
let sampleWindow;
let sampleCount;

function feedback(message) {
  $('activity').textContent = message;
}

function updatePose(pose, label, { hint = '', progress = null } = {}) {
  if (detectedPose.textContent !== label) detectedPose.textContent = label;
  if (holdHint.textContent !== hint) holdHint.textContent = hint;

  // Mode switches replace the rows, so compare the actual row as well as its gesture.
  const rowPose = pose === 'Pinch' ? 'Peace sign' : pose;
  const row = rowPose && Array.from(gestureList.children).find((item) => item.dataset.pose === rowPose);
  if (row !== highlightedRow) {
    highlightedRow?.classList?.remove('matched', 'timing', 'complete');
    row?.classList?.add('matched');
    highlightedRow = row;
  }
  if (row) {
    row.classList.toggle('timing', progress !== null);
    row.classList.toggle('complete', progress === 1);
    if (progress !== null) row.style.setProperty('--hold-progress', progress * 100 + '%');
  }
}

function resetControls() {
  hold.reset();
  pinch.reset();
  lastHand = undefined;
  lastSample = -Infinity;
  ignoreBefore = performance.now();
  scrollAnchor = undefined;
  pointer = undefined;
  cursor.hidden = true;
}

function setMode(nextMode) {
  mode = nextMode;
  resetControls();
  for (const button of modeButtons) {
    const selected = button.dataset.mode === mode;
    button.setAttribute('aria-pressed', selected);
    $(button.dataset.mode + '-panel').hidden = !selected;
  }
  $('pinch-option').hidden = mode !== 'pointer';
  $('practice-help').textContent = mode === 'pointer' && pinchToggle.checked
    ? 'Point at a target, then make a peace sign or pinch to click.'
    : help[mode];

  const rows = modes[mode].map((gesture) => {
    const row = document.createElement('li');
    row.dataset.pose = gesture.pose;
    const icon = document.createElement('span');
    icon.className = 'gesture-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = gesture.icon;
    const text = document.createElement('div');
    const name = document.createElement('strong');
    name.textContent = gesture.label;
    const instructions = document.createElement('small');
    instructions.textContent = gesture.pose === 'Peace sign' && pinchToggle.checked
      ? 'Make a peace sign, or point then touch thumb and index'
      : gesture.detail;
    text.append(name, instructions);
    const tryButton = document.createElement('button');
    tryButton.type = 'button';
    tryButton.className = 'try';
    tryButton.textContent = 'Try';
    tryButton.setAttribute('aria-label', 'Try ' + gesture.label);
    tryButton.addEventListener('click', () => {
      showPractice();
      perform(gesture.pose, undefined, true);
    });
    row.append(icon, text, tryButton);
    return row;
  });
  gestureList.replaceChildren(...rows);
  updatePose(null, paused ? 'Actions paused' : live ? 'Show one hand' : 'Waiting for camera');
  feedback('Your last action will appear here.');
}

function showPractice() {
  $('practice-heading').focus({ preventScroll: true });
  $('practice').scrollIntoView({ block: 'nearest' });
}

function setCameraStatus(state, label, message) {
  $('camera-state').dataset.state = state;
  $('camera-state-label').textContent = label;
  $('camera-message').textContent = message;
}

function finishCamera(error) {
  const wasLive = live;
  stopCamera?.();
  stopCamera = undefined;
  live = false;
  paused = false;
  resetControls();
  overlay.hidden = true;
  video.hidden = true;
  $('standby').hidden = false;
  $('fps').hidden = true;
  $('pause').hidden = true;
  $('preview-tag').textContent = 'Reference pose';
  $('camera-label').textContent = 'Start camera';
  updatePose(null, 'Waiting for camera');
  if (!error) {
    setCameraStatus('off', 'Camera off', wasLive ? 'Camera stopped.' : 'Start your camera to see live hand tracking.');
    return;
  }
  const guidance = {
    NotAllowedError: 'Camera permission was denied. Allow camera access for this site and try again.',
    NotFoundError: 'No camera found. Connect a webcam or try the practice area.',
    NotReadableError: 'The camera is busy or unavailable. Close other camera apps and try again.',
  };
  setCameraStatus('error', 'Camera unavailable', guidance[error.name] || error.message);
}

function openCamera() {
  setCameraStatus('loading', 'Starting camera', 'Allow camera access if prompted. Loading the hand tracker…');
  $('camera-label').textContent = 'Cancel';
  stopCamera = runCamera(video, {
    ready() {
      live = true;
      sampleCount = 0;
      sampleWindow = performance.now();
      resetControls();
      $('standby').hidden = true;
      video.hidden = false;
      overlay.hidden = false;
      $('fps').textContent = '— FPS';
      $('fps').hidden = false;
      $('pause').textContent = 'Pause actions';
      $('pause').hidden = false;
      $('camera-label').textContent = 'Stop camera';
      $('preview-tag').textContent = 'Mirrored preview';
      setCameraStatus('live', 'Camera live', delayTip);
      updatePose(null, 'Show one hand');
    },
    frame: processFrame,
    failure: finishCamera,
  });
}

function drawLandmarks(points) {
  if (overlay.width !== video.videoWidth || overlay.height !== video.videoHeight) {
    overlay.width = video.videoWidth;
    overlay.height = video.videoHeight;
  }
  const { width, height } = overlay;
  context.clearRect(0, 0, width, height);
  if (!points) return;
  context.beginPath();
  for (const [from, to] of connections) {
    context.moveTo((1 - points[from].x) * width, points[from].y * height);
    context.lineTo((1 - points[to].x) * width, points[to].y * height);
  }
  context.strokeStyle = '#8fd5ff';
  context.lineWidth = 2;
  context.stroke();
  context.beginPath();
  for (const point of points) {
    const x = (1 - point.x) * width;
    const y = point.y * height;
    context.moveTo(x + 3, y);
    context.arc(x, y, 3, 0, Math.PI * 2);
  }
  context.fillStyle = '#d5eeff';
  context.fill();
}

function processFrame({ points, hand, timestamp }) {
  drawLandmarks(points);
  sampleCount += 1;
  if (timestamp - sampleWindow >= 1000) {
    $('fps').textContent = Math.round(sampleCount * 1000 / (timestamp - sampleWindow)) + ' FPS';
    sampleCount = 0;
    sampleWindow = timestamp;
  }
  if (timestamp < ignoreBefore) return;
  const pose = recognize(points, video.videoWidth / video.videoHeight, {
    pinch: !paused && mode === 'pointer' && pinchToggle.checked ? pinch : undefined,
    hand, timestamp,
  });
  const poseMode = poseModes.get(pose);
  const command = poseMode === mode ? pose : null;
  const label = pose || (points ? 'No mapped gesture' : 'Show one hand');
  const otherMode = poseMode && !command
    ? 'Use ' + poseMode[0].toUpperCase() + poseMode.slice(1) + ' mode'
    : '';
  if (paused) {
    updatePose(command, label, { hint: otherMode || 'Actions paused' });
    return;
  }
  if (timestamp - lastSample > 350 || (hand && lastHand && hand !== lastHand)) {
    scrollAnchor = undefined;
    pointer = undefined;
    cursor.hidden = true;
    if (hand && lastHand && hand !== lastHand) hold.reset();
  }
  lastHand = hand || lastHand;
  lastSample = timestamp;
  if (command !== 'Three fingers') scrollAnchor = undefined;
  if (!points) {
    pointer = undefined;
    cursor.hidden = true;
  }
  const action = hold.update(command, timestamp);
  if (command) {
    const hint = hold.latched ? 'Release to repeat' : hold.progress === 1 ? 'Gesture active' : 'Keep holding';
    updatePose(command, label, { hint, progress: hold.progress });
  } else {
    updatePose(null, label, { hint: otherMode });
  }
  if (action) perform(action, points);
}

function drawPointer(x, y) {
  pointer = pointer ? {
    x: pointer.x + 0.42 * (x - pointer.x),
    y: pointer.y + 0.42 * (y - pointer.y),
  } : { x, y };
  cursor.style.left = pointer.x * 100 + '%';
  cursor.style.top = pointer.y * 100 + '%';
  cursor.hidden = false;
}

function pointerTarget() {
  if (!pointer) return null;
  const bounds = board.getBoundingClientRect();
  const x = bounds.left + board.clientLeft + pointer.x * board.clientWidth;
  const y = bounds.top + board.clientTop + pointer.y * board.clientHeight;
  return Array.from(targets).find((target) => {
    const rect = target.getBoundingClientRect();
    return x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom;
  });
}

function perform(action, points, example = false) {
  switch (action) {
    case 'Point':
      if (example) {
        pointer = undefined;
        drawPointer(.5, .5);
        feedback('Pointer moved to target B.');
      } else {
        drawPointer(clamp((.86 - points[8].x) / .72), clamp((points[8].y - .14) / .72));
      }
      break;
    case 'Peace sign':
    case 'Pinch': {
      const target = pointerTarget() || (example ? targets[1] : null);
      if (target) target.click();
      else feedback(pinchToggle.checked
        ? 'Point at a target first, then make a peace sign or pinch.'
        : 'Point at a target first, then make a peace sign.');
      break;
    }
    case 'Three fingers': {
      const y = points?.[0].y;
      if (example) {
        const nearBottom = scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 3;
        scrollArea.scrollBy(0, nearBottom ? -60 : 60);
        feedback(nearBottom ? 'Scrolled up.' : 'Scrolled down.');
      } else if (scrollAnchor === undefined) {
        scrollAnchor = y;
      } else if (Math.abs(y - scrollAnchor) >= .038) {
        const change = y - scrollAnchor;
        scrollArea.scrollBy(0, Math.sign(change) * clamp(Math.abs(change) * 480, 25, 100));
        scrollAnchor = y;
        feedback(change > 0 ? 'Scrolled down.' : 'Scrolled up.');
      }
      break;
    }
    case 'Fist':
      void toggleAudio();
      break;
    case 'Thumb up':
    case 'Thumb down':
      setVolume(Number(volume.value) + (action === 'Thumb up' ? 10 : -10));
      break;
    case 'Open palm':
      if (example && !live) saveSnapshot($('standby-image'));
      else saveSnapshot(video);
      break;
    case 'Four fingers':
      feedback('Select Open Google to open a new tab.');
      $('open-google').classList.add('suggested');
      if (example) $('open-google').focus();
      break;
  }
}

async function toggleAudio() {
  if (!audio.paused) {
    audio.pause();
    return;
  }
  try {
    await audio.play();
  } catch {
    feedback('Select Play demo audio to start sound.');
  }
}

function setVolume(level, announce = true) {
  level = clamp(level, 0, 100);
  audio.volume = level / 100;
  const applied = Math.round(audio.volume * 100);
  volume.value = applied;
  $('volume-level').value = applied + '%';
  if (announce) {
    feedback(applied === level ? 'Demo volume ' + applied + '%.' : 'Use your device volume buttons to adjust sound.');
  }
}

function saveSnapshot(source) {
  const fromCamera = source === video;
  const width = fromCamera ? video.videoWidth : source.naturalWidth;
  const height = fromCamera ? video.videoHeight : source.naturalHeight;
  if (!width || !height || (fromCamera && !live)) {
    feedback('Start the camera before saving a camera snapshot.');
    return;
  }
  const snapshot = document.createElement('canvas');
  snapshot.width = width;
  snapshot.height = height;
  const ctx = snapshot.getContext('2d');
  if (fromCamera) {
    ctx.translate(width, 0);
    ctx.scale(-1, 1);
  }
  ctx.drawImage(source, 0, 0, width, height);
  if (fromCamera) {
    ctx.resetTransform();
    ctx.drawImage(overlay, 0, 0);
  }
  snapshot.toBlob((blob) => {
    if (!blob) {
      feedback('Snapshot could not be saved. Try again.');
      return;
    }
    const url = URL.createObjectURL(blob);
    const download = document.createElement('a');
    download.href = url;
    download.download = 'gesture-snapshot-' + Date.now() + '.png';
    document.body.append(download);
    download.click();
    download.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
    feedback(fromCamera ? 'Camera snapshot downloaded.' : 'Reference snapshot downloaded.');
  }, 'image/png');
}

camera.addEventListener('click', () => {
  if (stopCamera) finishCamera();
  else openCamera();
});

$('pause').addEventListener('click', () => {
  paused = !paused;
  resetControls();
  $('pause').textContent = paused ? 'Resume actions' : 'Pause actions';
  updatePose(null, paused ? 'Actions paused' : 'Show one hand');
  feedback(paused ? 'Gesture actions paused.' : 'Gesture actions resumed.');
});

$('demo').addEventListener('click', () => {
  showPractice();
  feedback('Use the practice controls below or pick Try in the gesture guide.');
});

for (const button of modeButtons) button.addEventListener('click', () => setMode(button.dataset.mode));

pinchToggle.addEventListener('change', () => {
  try {
    localStorage.setItem(pinchPreference, String(pinchToggle.checked));
  } catch {
    // Keep the current selection even if storage is unavailable.
  }
  setMode(mode);
  feedback(pinchToggle.checked ? 'Pinch to click enabled. Point first, then pinch and hold.' : 'Pinch to click turned off.');
});

for (const target of targets) {
  target.addEventListener('click', () => {
    targets.forEach((item) => item.toggleAttribute('data-active', item === target));
    feedback('Target ' + target.dataset.target + ' clicked.');
  });
}

$('play').addEventListener('click', toggleAudio);
audio.addEventListener('play', () => {
  $('play').textContent = 'Pause demo audio';
  feedback('Demo audio playing.');
});
audio.addEventListener('pause', () => {
  $('play').textContent = 'Play demo audio';
  feedback('Demo audio paused.');
});
volume.addEventListener('input', () => setVolume(Number(volume.value)));
$('snapshot').addEventListener('click', () => saveSnapshot(video));
$('open-google').addEventListener('click', () => {
  $('open-google').classList.remove('suggested');
  feedback('Opened Google in a new tab.');
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden && stopCamera) finishCamera();
});
window.addEventListener('pagehide', () => {
  if (stopCamera) finishCamera();
});

setVolume(60, false);
setMode('pointer');
