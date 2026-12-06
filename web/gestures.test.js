import assert from 'node:assert/strict';
import { test } from 'node:test';
import { GestureHold, recognize } from './gestures.js';

function sample(raised, thumb = 'tucked', mirror = false) {
  const points = Array.from({ length: 21 }, () => ({ x: .5, y: .7 }));
  const put = (i, x, y) => {
    points[i] = { x: mirror ? 1 - x : x, y };
  };
  [5, 9, 13, 17].forEach((base, i) => {
    const x = .43 + i * .055;
    put(base, x, .51);
    put(base + 1, x, .41);
    if (raised[i]) put(base + 3, x, .28);
    else put(base + 3, x + .015, .53);
  });
  put(2, .43, .62);
  if (thumb === 'wide') {
    put(3, .38, .59);
    put(4, .30, .55);
  } else if (thumb === 'up') {
    put(3, .40, .56);
    put(4, .37, .47);
  } else if (thumb === 'down') {
    put(3, .40, .69);
    put(4, .37, .78);
  } else {
    put(3, .39, .62);
    put(4, .44, .59);
  }
  return points;
}

test('recognizes the guide poses for either hand at a 4:3 camera aspect', () => {
  const cases = [
    [[1, 0, 0, 0], 'tucked', 'Point'],
    [[1, 1, 0, 0], 'tucked', 'Peace sign'],
    [[1, 1, 1, 0], 'tucked', 'Three fingers'],
    [[1, 1, 1, 1], 'tucked', 'Four fingers'],
    [[1, 1, 1, 1], 'wide', 'Open palm'],
    [[0, 0, 0, 0], 'tucked', 'Fist'],
    [[0, 0, 0, 0], 'up', 'Thumb up'],
    [[0, 0, 0, 0], 'down', 'Thumb down'],
  ];
  for (const mirror of [true, false]) {
    for (const [fingers, thumb, pose] of cases) {
      assert.equal(recognize(sample(fingers, thumb, mirror), 4 / 3), pose);
    }
  }
  assert.equal(recognize(sample([0, 1, 0, 0])), null);
  assert.equal(recognize([]), null);
});

test('one click per hold, even through brief tracking loss', () => {
  const hold = new GestureHold();
  assert.equal(hold.update('Peace sign', 0), null);
  assert.equal(hold.update('Peace sign', 150), null);
  assert.equal(hold.update('Peace sign', 221), 'Peace sign');
  assert.equal(hold.update(null, 260), null);
  assert.equal(hold.update('Peace sign', 290), null);
  assert.equal(hold.update('Peace sign', 520), null);
  assert.equal(hold.update(null, 570), null);
  assert.equal(hold.update(null, 800), null);
  assert.equal(hold.update('Peace sign', 820), null);
  assert.equal(hold.update('Peace sign', 1050), 'Peace sign');
});

test('slow frames cannot complete a hold; pointing and scrolling stay continuous', () => {
  const hold = new GestureHold();
  hold.update('Fist', 0);
  assert.equal(hold.update('Fist', 400), null);
  assert.equal(hold.update('Fist', 650), 'Fist');
  hold.update('Point', 700);
  assert.equal(hold.update('Point', 750), null);
  assert.equal(hold.update('Point', 770), 'Point');
  assert.equal(hold.update('Point', 790), 'Point');
  hold.update('Three fingers', 820);
  assert.equal(hold.update('Three fingers', 1050), 'Three fingers');
  assert.equal(hold.update('Three fingers', 1085), 'Three fingers');
});


test('shows hold progress from the action timer and keeps a fired pose latched', () => {
  const hold = new GestureHold();
  assert.equal(hold.update('Open palm', 0), null);
  assert.equal(hold.progress, 0);
  assert.equal(hold.update('Open palm', 110), null);
  assert.equal(hold.progress, 0.5);
  assert.equal(hold.update('Open palm', 220), 'Open palm');
  assert.equal(hold.progress, 1);
  assert.equal(hold.latched, true);
  assert.equal(hold.update(null, 245), null);
  assert.equal(hold.progress, 0);
  assert.equal(hold.latched, false);
  assert.equal(hold.update('Open palm', 270), null);
  assert.equal(hold.progress, 1);
  assert.equal(hold.latched, true);
});

test('clears the countdown after a frame gap, a pose change, or a mode reset', () => {
  const hold = new GestureHold();
  hold.update('Fist', 0);
  hold.update('Fist', 110);
  assert.equal(hold.progress, 0.5);
  assert.equal(hold.update('Fist', 500), null);
  assert.equal(hold.progress, 0);
  hold.update('Fist', 610);
  assert.equal(hold.progress, 0.5);
  hold.update('Thumb up', 650);
  assert.equal(hold.progress, 0);
  hold.update('Thumb up', 815);
  assert.equal(hold.progress, 0.75);
  hold.reset();
  assert.equal(hold.progress, 0);
  assert.equal(hold.latched, false);
});
