import { FilesetResolver, HandLandmarker } from '@mediapipe/tasks-vision';

let landmarker;

self.onmessage = async ({ data }) => {
  const { bitmap, timestamp } = data;
  try {
    if (data.type === 'init') {
      const wasm = await FilesetResolver.forVisionTasks('/wasm');
      landmarker = await HandLandmarker.createFromOptions(wasm, {
        baseOptions: { modelAssetPath: '/hand_landmarker.task', delegate: 'CPU' },
        runningMode: 'VIDEO',
        numHands: 1,
        minHandDetectionConfidence: 0.6,
        minHandPresenceConfidence: 0.6,
        minTrackingConfidence: 0.5,
      });
      self.postMessage({ type: 'ready' });
      return;
    }
    const result = landmarker.detectForVideo(bitmap, timestamp);
    self.postMessage({
      type: 'frame',
      points: result.landmarks[0],
      hand: result.handedness[0]?.[0]?.categoryName,
      timestamp,
    });
  } catch (error) {
    self.postMessage({ type: 'error', message: String(error) });
  } finally {
    bitmap?.close();
  }
};
