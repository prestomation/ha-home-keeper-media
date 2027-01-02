// The entry of `media-card.js`, the module that each dashboard loads.
import { CARD_TAG, EDITOR_TAG, HomeKeeperMediaCard, HomeKeeperMediaCardEditor } from './card';
import { setLanguage, t } from './i18n';

if (!customElements.get(CARD_TAG)) customElements.define(CARD_TAG, HomeKeeperMediaCard);
if (!customElements.get(EDITOR_TAG)) customElements.define(EDITOR_TAG, HomeKeeperMediaCardEditor);

interface CustomCard {
  type: string;
  name: string;
  description: string;
  preview: boolean;
  documentationURL: string;
}

// The list of cards in the dashboard editor.
const page = window as unknown as { customCards?: CustomCard[] };
page.customCards ??= [];
if (!page.customCards.some((card) => card.type === CARD_TAG)) {
  setLanguage(document.documentElement.lang);
  page.customCards.push({
    type: CARD_TAG,
    name: 'Home Keeper Media',
    description: t('card.description'),
    preview: true,
    documentationURL: 'https://github.com/prestomation/ha-home-keeper-media',
  });
}
