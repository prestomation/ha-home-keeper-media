import type { Page } from '@playwright/test';
import { resolve } from 'node:path';

/** Where the images go. `docs/image-manifest.json` has the name of each one. */
const SHOT_DIR = resolve(__dirname, process.env.SHOT_DIR || '../../docs/images');

/** Take the image *name* of the guide. *to* is the selector of the last element in it. */
export async function docShot(page: Page, name: string, to = ''): Promise<void> {
  await page.mouse.move(0, 0);
  // The posters, the fonts and the animations of the dialogs come to rest.
  await page.waitForTimeout(600);
  const path = resolve(SHOT_DIR, `${name}.png`);
  const box = to ? await page.locator(to).last().boundingBox() : null;
  const view = page.viewportSize();
  if (!box || !view) {
    await page.screenshot({ path });
    return;
  }
  const height = Math.min(view.height, Math.ceil(box.y + box.height + 16));
  await page.screenshot({ path, clip: { x: 0, y: 0, width: view.width, height } });
}
