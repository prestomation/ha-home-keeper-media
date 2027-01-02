// The signed addresses of the posters on a page. An image cannot send a login, so each
// address has a signature that ends after 1 hour (`PosterUrls`).

import type { MediaApi } from './api';
import { PosterUrls, SIGN_SECONDS } from './utils';

/** The signed addresses. The tab shares them, and each card on a page too. */
export const posterUrls = new PosterUrls();

/** The part of a page that the class reads. */
export type PosterRoot = Pick<HTMLElement, 'isConnected' | 'querySelectorAll'>;

/** Signs the posters that an element shows, and signs them again before the addresses end. */
export class PosterSigner {
  private _timer: ReturnType<typeof setTimeout> | undefined;
  /** The number of the last render. An older one does no more work. */
  private _run = 0;

  /** After each render of *root*. *draw* renders it again with the new addresses. */
  wire(root: PosterRoot, api: Pick<MediaApi, 'signPath'>, draw: () => void): void {
    this.stop();
    // A late reply can draw an element that left the page. Nothing stops a timer then.
    if (!root.isConnected) return;
    const run = this._run;
    const paths = [...root.querySelectorAll<HTMLElement>('[data-poster]')].map((el) => el.dataset.poster!);
    void posterUrls.ensure(paths, (path) => api.signPath(path, SIGN_SECONDS), Date.now()).then((signed) => {
      if (run !== this._run) return;
      if (signed) return draw();
      const wait = posterUrls.wait(paths, Date.now());
      // A page can stay open for days with no other render, such as on a tablet on a wall.
      if (wait !== null) this._timer = setTimeout(() => this.wire(root, api, draw), wait);
    });
  }

  /** The element left the page. */
  stop(): void {
    this._run += 1;
    clearTimeout(this._timer);
  }
}
