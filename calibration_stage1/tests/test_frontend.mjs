import assert from "node:assert/strict";
import test from "node:test";
import { isCameraId, laneIssue, originalPixel } from "../app.js";

const size = [1920, 1080];

test("session camera IDs support both existing and new cameras with safe path characters", () => {
  for (const id of ["3149", "3151", "Road_2-East", "a".repeat(64)]) {
    assert.equal(isCameraId(id), true, id);
  }
  for (const id of [3149, null, "", " 3149", "3149\n", "../3149", "cam/31151", "cam\\31151",
    "3149%2f", "_3149", "相机3149", "a".repeat(65), "CON", "com9", "NUL", "lPt1"]) {
    assert.equal(isCameraId(id), false, String(id));
  }
});

test("pointer positions map to the same original pixel at fit, native and enlarged sizes", () => {
  for (const scale of [0.4, 1, 2]) {
    const rect = { left: 31, top: -85, width: size[0] * scale, height: size[1] * scale };
    assert.deepEqual(originalPixel(31 + 401.5 * scale, -85 + 201.5 * scale, rect, size), [401, 201]);
  }
});

test("pixel mapping takes the original pixel cell and excludes the right/bottom edges", () => {
  const rect = { left: 32, top: 18, width: 960, height: 540 };
  assert.deepEqual(originalPixel(32, 18, rect, size), [0, 0]);
  assert.deepEqual(originalPixel(991.99, 557.99, rect, size), [1919, 1079]);
  assert.equal(originalPixel(992, 100, rect, size), null);
  assert.equal(originalPixel(100, 558, rect, size), null);
  assert.equal(originalPixel(31.9, 50, rect, size), null);
  assert.equal(originalPixel(40, 17.9, rect, size), null);
  assert.equal(originalPixel(32, 18, { ...rect, width: 0 }, size), null);
});

test("a lane mask closes exactly once and accepts a simple concave polygon", () => {
  assert.equal(laneIssue([[2, 2], [10, 1], [7, 5], [9, 10], [1, 9]]), "");
  assert.match(laneIssue([[0, 0], [5, 0], [0, 5], [0, 0]]), /重复/);
});

test("lane completion rejects unfinished, zero-area and self-intersecting shapes", () => {
  assert.match(laneIssue([[1, 1], [2, 2]]), /3 至 64/);
  assert.match(laneIssue([[1, 1], [2, 2], [3, 3]]), /面积/);
  assert.match(laneIssue([[0, 0], [8, 10], [0, 8], [10, 0]]), /自交/);
});
