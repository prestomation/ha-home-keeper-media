// The inputs of the property tests and the model tests.
//
// * `HKM_FC_SEED`: a number gives the same inputs each time. Without it, each run has new ones.
// * `HKM_FC_RUNS`: how many times more inputs each test gets, such as 20.
//
// A failure prints its seed and its path. Make a test of its own from the values that it shows.
import * as fc from 'fast-check';

const factor = Number(process.env.HKM_FC_RUNS || 1);
const seed = process.env.HKM_FC_SEED;

/** The number of inputs for a test that needs *n* of them in a normal run. */
export const runs = (n) => n * factor;

/** The time limit of a test that needs *ms* in a normal run. */
export const limit = (ms) => ms * factor;

fc.configureGlobal({ numRuns: runs(100), ...(seed ? { seed: Number(seed) } : {}) });
