// Run at most one inference per new frame. A slow model drops frames instead of queueing them.
export function runCamera(video, { ready, frame, failure }) {
  let active = true;
  let stream;
  let frameCallback;
  let timeout;
  let lastVideoTime = -1;
  let lastSentAt = -Infinity;
  let busy = false;
  let worker;
  const hasVideoCallback = typeof video.requestVideoFrameCallback === 'function';

  function stop() {
    active = false;
    clearTimeout(timeout);
    if (frameCallback !== undefined) {
      if (hasVideoCallback) video.cancelVideoFrameCallback(frameCallback);
      else cancelAnimationFrame(frameCallback);
    }
    worker?.terminate();
    stream?.getTracks().forEach((track) => track.stop());
    if (stream && video.srcObject === stream) video.srcObject = null;
  }

  function fail(error) {
    if (!active) return;
    stop();
    failure(error);
  }

  function schedule() {
    frameCallback = hasVideoCallback
      ? video.requestVideoFrameCallback(sendFrame)
      : requestAnimationFrame(sendFrame);
  }

  async function sendFrame(now) {
    if (!active) return;
    schedule();
    if (busy || video.readyState < 2 || video.currentTime === lastVideoTime || now - lastSentAt < 40) return;
    busy = true;
    lastSentAt = now;
    lastVideoTime = video.currentTime;
    let bitmap;
    try {
      bitmap = await createImageBitmap(video);
      if (!active) return;
      worker.postMessage({ type: 'frame', bitmap, timestamp: now }, [bitmap]);
      bitmap = undefined;
    } catch (error) {
      fail(error);
    } finally {
      bitmap?.close();
    }
  }

  async function start() {
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof createImageBitmap !== 'function') {
        throw new Error('Camera tracking needs a current browser on HTTPS or localhost.');
      }
      worker = new Worker('/tracking-worker.js');
      const modelReady = new Promise((resolve, reject) => {
        timeout = setTimeout(() => reject(new Error('Tracking took too long to load. Try starting the camera again.')), 35_000);
        worker.onmessage = ({ data }) => {
          if (!active) return;
          if (data.type === 'ready') resolve();
          if (data.type === 'error') {
            const error = new Error(data.message);
            reject(error);
            fail(error);
          }
          if (data.type === 'frame') {
            busy = false;
            frame(data);
          }
        };
        worker.onerror = (error) => {
          const unavailable = new Error(error.message || 'The hand tracker could not load.');
          reject(unavailable);
          fail(unavailable);
        };
        worker.postMessage({ type: 'init' });
      });
      const cameraReady = (async () => {
        const cameraStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
          audio: false,
        });
        if (!active) {
          cameraStream.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = cameraStream;
        stream.getVideoTracks()[0].addEventListener('ended', () => {
          fail(new Error('The camera disconnected. Reconnect it and try again.'));
        }, { once: true });
        video.srcObject = stream;
        await video.play();
      })();

      // The permission prompt can stay open while the model finishes loading.
      await Promise.all([modelReady.then(() => clearTimeout(timeout)), cameraReady]);
      if (!active) return;
      ready();
      schedule();
    } catch (error) {
      fail(error);
    }
  }

  queueMicrotask(start);
  return stop;
}
