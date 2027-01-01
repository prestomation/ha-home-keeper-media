import { expect, it } from 'vitest';
// @ts-expect-error A build script with no types.
import { check } from '../../src/scan-kit/rollup-plugin.mjs';

it('stops the build for a file with a different hash', () => {
  const abc = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad';
  expect(check('a.onnx', 'abc', abc)).toBe('abc');
  expect(() => check('a.onnx', 'abd', abc)).toThrow('a.onnx has the SHA-256');
});
