export const modes = {
  pointer: [
    { pose: 'Point', label: 'Move cursor', detail: 'Extend your index finger', icon: '☝️' },
    { pose: 'Peace sign', label: 'Left click', detail: 'Raise your index and middle fingers', icon: '✌️' },
    { pose: 'Three fingers', label: 'Scroll', detail: 'Raise index, middle and ring, then move your hand', icon: '3' },
  ],
  media: [
    { pose: 'Fist', label: 'Play / pause', detail: 'Close all five fingers', icon: '✊' },
    { pose: 'Thumb up', label: 'Volume up', detail: 'Point only your thumb up', icon: '👍' },
    { pose: 'Thumb down', label: 'Volume down', detail: 'Point only your thumb down', icon: '👎' },
  ],
  tools: [
    { pose: 'Open palm', label: 'Save snapshot', detail: 'Spread all five fingers', icon: '🖐️' },
    { pose: 'Four fingers', label: 'Open Google', detail: 'Raise four fingers and tuck your thumb', icon: '4' },
  ],
};

export const connections = [
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12], [9, 13], [13, 14], [14, 15],
  [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [17, 0],
];

const PINCH_CLOSE_RATIO = 0.23;
const PINCH_RELEASE_RATIO = 0.36;

export class PinchDetector {
  constructor() {
    this.reset();
  }

  reset() {
    this.armed = false;
    this.closed = false;
    this.hand = null;
    this.lastSample = null;
  }

  update(hand, timestamp, { pointing, usable, gap }) {
    if (!usable || hand !== this.hand || (this.lastSample !== null && timestamp - this.lastSample > 350)) {
      this.reset();
    }
    if (!usable) return false;
    this.hand = hand;
    this.lastSample = timestamp;

    if (this.closed) {
      if (gap < PINCH_RELEASE_RATIO) return true;
      this.closed = false;
      this.armed = false;
    }
    if (pointing && gap >= PINCH_RELEASE_RATIO) this.armed = true;
    if (this.armed && gap <= PINCH_CLOSE_RATIO) this.closed = true;
    return this.closed;
  }
}

export function recognize(points, aspect = 1, { pinch, hand, timestamp = 0 } = {}) {
  if (points?.length !== 21) {
    pinch?.reset();
    return null;
  }
  const distance = (a, b) => Math.hypot((points[a].x - points[b].x) * aspect, points[a].y - points[b].y);
  const scale = distance(0, 9);
  if (scale < 0.002) {
    pinch?.reset();
    return null;
  }

  const [index, middle, ring, pinky] = [[5, 6, 8], [9, 10, 12], [13, 14, 16], [17, 18, 20]]
    .map(([base, joint, tip]) =>
      distance(tip, base) > 0.82 * (distance(tip, joint) + distance(joint, base)) &&
      distance(tip, 0) - distance(joint, 0) > scale * 0.12);
  const pointing = index && !middle && !ring && !pinky;
  if (pinch?.update(hand, timestamp, {
    pointing,
    usable: !middle && !ring && !pinky && distance(8, 0) - distance(5, 0) > scale * 0.05,
    gap: distance(4, 8) / scale,
  })) return 'Pinch';

  const thumbStraight = distance(4, 2) > 0.84 * (distance(4, 3) + distance(3, 2));
  const thumbToIndex = distance(4, 5);
  const thumbSpread = thumbStraight && thumbToIndex > scale * 0.4 &&
    thumbToIndex - distance(3, 5) > scale * 0.08;

  if (pointing) return 'Point';
  if (index && !pinky) {
    if (middle && !ring) return 'Peace sign';
    if (middle && ring) return 'Three fingers';
  }
  if (index && middle && ring && pinky) return thumbSpread ? 'Open palm' : 'Four fingers';
  if (index || middle || ring || pinky) return null;
  const direction = points[4].y - points[2].y;
  if (thumbStraight && direction < -scale * 0.43) return 'Thumb up';
  if (thumbStraight && direction > scale * 0.43) return 'Thumb down';
  return thumbSpread ? null : 'Fist';
}

export class GestureHold {
  constructor() {
    this.reset();
  }

  reset() {
    this.candidate = null;
    this.since = 0;
    this.fired = null;
    this.lastSample = null;
    this.progress = 0;
  }

  get latched() {
    return this.candidate !== null && this.candidate === this.fired;
  }

  update(pose, now) {
    if (this.lastSample !== null && now - this.lastSample > 350) {
      this.candidate = null;
      this.since = now;
    }
    this.lastSample = now;
    if (pose !== this.candidate) {
      this.candidate = pose;
      this.since = now;
    }
    if (pose === 'Point' && this.fired === 'Pinch') this.fired = null;
    const delay = pose === 'Point' ? 65 : 220;
    const elapsed = now - this.since;
    this.progress = pose === null ? 0 : Math.min(1, elapsed / delay);
    if (this.latched) this.progress = 1;
    if (elapsed < delay) return null;
    if (pose !== this.fired) this.fired = null;
    if (pose === 'Point' || pose === 'Three fingers') return pose;
    if (pose === this.fired) return null;
    this.fired = pose;
    return pose;
  }
}
