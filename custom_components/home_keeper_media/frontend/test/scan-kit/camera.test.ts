import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Camera, FROZEN_MS } from '../../src/scan-kit/camera';

class Track extends EventTarget {
  readyState = 'live';
  muted = false;
  enabled = true;
  stop = vi.fn();
  applyConstraints = vi.fn(async () => undefined);
  getCapabilities = (): object => ({ torch: true });
}
let track: Track;
let time: number;

/** A video that plays. `time` is its position. */
function plays(camera: Camera): void {
  const props = { paused: () => false, readyState: () => 4, currentTime: () => time };
  for (const [name, get] of Object.entries(props)) Object.defineProperty(camera.video, name, { get, configurable: true });
}
function media(getUserMedia?: () => Promise<unknown>): void {
  vi.stubGlobal('navigator', { mediaDevices: getUserMedia ? { getUserMedia } : undefined });
}

beforeEach(() => {
  vi.useFakeTimers();
  track = new Track();
  time = 1;
  const stream = { getVideoTracks: () => [track], getTracks: () => [track] };
  media(async () => stream);
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
  Object.defineProperty(HTMLMediaElement.prototype, 'srcObject', { value: null, writable: true, configurable: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('Camera', () => {
  it('waits for a frame to end before the next frame', async () => {
    let end = (): void => undefined;
    const onFrame = vi.fn(() => new Promise<void>((done) => (end = done)));
    const camera = new Camera(onFrame, 100);
    plays(camera);
    expect(await camera.start()).toBe('ok');
    await vi.advanceTimersByTimeAsync(1000);
    expect(onFrame).toHaveBeenCalledTimes(1);
    end();
    await vi.advanceTimersByTimeAsync(100);
    expect(onFrame).toHaveBeenCalledTimes(2);
  });
  it('goes on after a frame with an error, and stops on stop', async () => {
    const onFrame = vi.fn().mockRejectedValue(new Error('blurred'));
    const camera = new Camera(onFrame, 100);
    plays(camera);
    await camera.start();
    await vi.advanceTimersByTimeAsync(300);
    expect(onFrame).toHaveBeenCalledTimes(3);
    camera.stop();
    await vi.advanceTimersByTimeAsync(1000);
    expect(onFrame).toHaveBeenCalledTimes(3);
    expect(track.stop).toHaveBeenCalled();
  });
  it('tells why there is no camera', async () => {
    const camera = new Camera(async () => undefined);
    media(async () => Promise.reject(new Error('no')));
    expect(await camera.start()).toBe('denied');
    media();
    expect(await camera.start()).toBe('unsupported');
    vi.stubGlobal('isSecureContext', false);
    expect(await camera.start()).toBe('insecure');
  });
  it('finds a frozen picture, and sees that it moves again', async () => {
    const onState = vi.fn();
    const camera = new Camera(async () => undefined, 100, onState);
    plays(camera);
    await camera.start();
    await vi.advanceTimersByTimeAsync(FROZEN_MS + 300);
    expect(camera.isFrozen()).toBe(true);
    expect(camera.stalled()).toBe(true);
    expect(onState).toHaveBeenCalledTimes(1);
    time = 2;
    await vi.advanceTimersByTimeAsync(100);
    expect(camera.stalled()).toBe(false);
  });
  it('uses the light of the camera', async () => {
    const camera = new Camera(async () => undefined);
    expect(camera.torchSupported()).toBe(false);
    await camera.start();
    expect(camera.torchSupported()).toBe(true);
    await camera.setTorch(true);
    expect(track.applyConstraints).toHaveBeenCalledWith({ advanced: [{ torch: true }] });
    expect(camera.debugLines().join('\n')).toContain('track: live');
  });
});
