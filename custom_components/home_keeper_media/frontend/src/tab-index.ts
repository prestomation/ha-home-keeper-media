// The entry of `media-tab.js`, the module that the panel of Home Keeper loads.
import { HomeKeeperMediaTab } from './tab';

export const TAB_TAG = 'home-keeper-media-tab';

if (!customElements.get(TAB_TAG)) customElements.define(TAB_TAG, HomeKeeperMediaTab);
