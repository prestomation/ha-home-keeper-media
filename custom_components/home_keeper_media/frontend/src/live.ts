// The state of the backend, kept current. The tab and the card both use this class.
//
// It knows no page and no Home Assistant: the caller gives the functions that subscribe,
// read and wait. `test/live.model.test.js` runs it with each order of events.

type Stop = () => void | Promise<void>;

export interface LiveSource<T> {
  /** Call *changed* after each change. The result stops this. */
  subscribe(changed: () => void): Promise<Stop>;
  /** Call *ready* each time the connection comes back. The result stops this. */
  onReady(ready: () => void): () => void;
  read(): Promise<T>;
  /** Show a new state. */
  show(state: T): void;
  /** Show that a read failed. The last state stays. */
  fail(err: unknown): void | Promise<void>;
}

/** After an error, the next try comes after this time. */
export const RETRY_MS = 10_000;

/**
 * Reads the state after each change, as long as the element is on the page.
 *
 * - The subscription starts before the first read, so no change is lost between the 2.
 * - 1 read runs at a time. Changes during a read give 1 more read after it, so an old reply
 *   never comes after a new one.
 * - A connection that comes back gives a new read, because the changes in between are lost.
 * - An error gives a new try later.
 */
export class Live<T> {
  private _on = false;
  private _stop: Stop | null = null;
  private _stopReady: (() => void) | null = null;
  private _subscribing = false;
  private _reading: Promise<void> | null = null;
  private _again = false;
  private _timer: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly _source: LiveSource<T>) {}

  /** The element is on the page. A second call does nothing. */
  async connect(): Promise<void> {
    if (this._on) return;
    this._on = true;
    this._stopReady = this._source.onReady(() => void this.refresh());
    await this._subscribe();
    await this.refresh();
  }

  /** The element left the page. */
  disconnect(): void {
    this._on = false;
    clearTimeout(this._timer);
    this._stopReady?.();
    this._stopReady = null;
    void this._stop?.();
    this._stop = null;
  }

  /** Read the state now, or 1 more time after the read that runs. */
  refresh(): Promise<void> {
    if (!this._on) return Promise.resolve();
    if (this._reading) {
      this._again = true;
      return this._reading;
    }
    this._reading = this._readAll();
    return this._reading;
  }

  private async _readAll(): Promise<void> {
    do {
      this._again = false;
      try {
        const state = await this._source.read();
        if (this._on) this._source.show(state);
      } catch (err) {
        if (this._on) await this._source.fail(err);
        this._retryLater();
      }
    } while (this._again && this._on);
    this._reading = null;
  }

  private async _subscribe(): Promise<void> {
    if (this._stop || this._subscribing) return;
    this._subscribing = true;
    try {
      const stop = await this._source.subscribe(() => void this.refresh());
      if (this._on) this._stop = stop;
      else void stop();
    } catch {
      // The read that comes next shows the error.
      this._retryLater();
    } finally {
      this._subscribing = false;
    }
  }

  private _retryLater(): void {
    clearTimeout(this._timer);
    if (!this._on) return;
    this._timer = setTimeout(() => void this._subscribe().then(() => this.refresh()), RETRY_MS);
  }
}
