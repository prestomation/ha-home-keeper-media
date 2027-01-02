// When a page can draw again, and when a typed date goes out.
//
// A render replaces the controls of a page. The browser sends no click if the button goes
// away between the press and the release, so a render waits for the end of a press. The
// classes know no page: `dom.watchPress` gives them the events of the pointer.
// `test/gate.model.test.js` runs them with each order of events.

/** After the release, a browser sends the click of a finger within this time. */
export const CLICK_MS = 300;

/** A press with no release, such as one that ends in another window, stops after this. */
export const MAX_PRESS_MS = 3000;

/** Holds the render of each layer, such as the page and its dialog, during a press. */
export class DrawGate {
  private _held = false;
  private _lifted = false;
  private _timer: ReturnType<typeof setTimeout> | undefined;
  private readonly _waiting = new Map<string, () => void>();

  /** Draw *layer* now, or after the press. Only the last render of a layer runs. */
  draw(layer: string, run: () => void): void {
    this._waiting.delete(layer);
    if (this._held) this._waiting.set(layer, run);
    else run();
  }

  /** The user presses a control. */
  press(): void {
    this._held = true;
    this._lifted = false;
    this._openIn(MAX_PRESS_MS);
  }

  /** The press ends. The click can come now, or a short time later. */
  lift(): void {
    if (!this._held || this._lifted) return;
    this._lifted = true;
    this._openIn(CLICK_MS);
  }

  /** The click is here. Its action draws at once, and the other renders come after it. */
  click(): void {
    if (!this._held) return;
    this._held = false;
    this._openIn(0);
  }

  /** The press ends with no click, such as when the user starts to scroll. */
  cancel(): void {
    clearTimeout(this._timer);
    this._held = false;
    const runs = [...this._waiting.values()];
    this._waiting.clear();
    for (const run of runs) run();
  }

  /** The element left the page. */
  stop(): void {
    this._waiting.clear();
    this.cancel();
  }

  private _openIn(ms: number): void {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this.cancel(), ms);
  }
}

/** With no change for this time, the user stopped to type. */
export const TYPED_MS = 1000;

/**
 * Holds the change of a date while the user types. Chrome sends a change for each digit, so
 * the year 2024 comes as 0002, 0020, 0202 and 2024. The change goes out when the user stops
 * to type or leaves the field.
 */
export class TypedChange {
  private _run: (() => void) | null = null;
  private _timer: ReturnType<typeof setTimeout> | undefined;

  /** A new value. With *done* false, the date is not complete, and *run* waits for the end. */
  set(run: () => void, done: boolean): void {
    clearTimeout(this._timer);
    this._run = run;
    if (done) this._timer = setTimeout(() => this.flush(), TYPED_MS);
  }

  /** The user left the field. */
  flush(): void {
    clearTimeout(this._timer);
    const run = this._run;
    this._run = null;
    run?.();
  }
}
