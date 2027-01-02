// The client of the websocket commands, for the tab and the card.
//
// Each command is `home_keeper_media/<service>`, with the fields, the gate and the reply of
// the service.

import { t } from './i18n';
import type { ExportReply, HomeAssistant, ImportReply, LookupResult, RawState } from './types';

export const DOMAIN = 'home_keeper_media';

/** The view that takes a poster of the user: POST with the picture as the body. */
export const POSTER_URL = `/api/${DOMAIN}/posters`;

/**
 * The largest request for an import. Home Assistant refuses a request of more than 16 MB
 * (`MAX_CLIENT_SIZE` in its component `http`).
 */
export const MAX_IMPORT_BYTES = 15 * 1024 * 1024;

/** The tab does not read a larger file. The spaces in a file do not go out. */
export const MAX_FILE_BYTES = 2 * MAX_IMPORT_BYTES;

/**
 * Home Assistant closes a websocket that gets a message of 4 MB or more. A larger document
 * goes to the service over REST.
 */
export const MAX_WS_IMPORT_BYTES = 3 * 1024 * 1024;

export type Fields = Record<string, unknown>;

/** The size of *text* in UTF-8 bytes. */
export function utf8Bytes(text: string): number {
  return new TextEncoder().encode(text).length;
}

/** Remove each key with the value undefined, so the backend uses its default. */
export function compact(fields: Fields): Fields {
  return Object.fromEntries(Object.entries(fields).filter(([, value]) => value !== undefined));
}

const importFields = (document: unknown, dryRun: boolean): Fields => ({ document, dry_run: dryRun });

/** True if Home Assistant takes *document*. `false` is the longer value of `dry_run`. */
export const canImport = (document: unknown): boolean => utf8Bytes(JSON.stringify(importFields(document, false))) <= MAX_IMPORT_BYTES;

export class MediaApi {
  constructor(private hass: HomeAssistant) {}

  setHass(hass: HomeAssistant): void {
    this.hass = hass;
  }

  /** Send 1 command and return its reply. */
  call<T = Record<string, unknown>>(command: string, fields: Fields = {}): Promise<T> {
    return this.hass.connection.sendMessagePromise<T>({ type: `${DOMAIN}/${command}`, ...compact(fields) });
  }

  getState(): Promise<RawState> {
    return this.call<RawState>('get_state');
  }

  /** Call *onChange* after each change of the data. The result stops this. */
  subscribe(onChange: () => void): Promise<() => void | Promise<void>> {
    return this.hass.connection.subscribeMessage<{ type?: string }>(
      (msg) => {
        if (msg?.type === 'changed') onChange();
      },
      { type: `${DOMAIN}/subscribe` },
    );
  }

  /** Call *ready* each time the connection to Home Assistant comes back. */
  onReady(ready: () => void): () => void {
    const { connection } = this.hass;
    connection.addEventListener?.('ready', ready);
    return () => connection.removeEventListener?.('ready', ready);
  }

  async lookup(query: string, year: number | null): Promise<LookupResult[]> {
    const reply = await this.call<{ results: LookupResult[] }>('lookup', { kind: 'movie', query, year: year ?? undefined });
    return reply.results;
  }

  async importData(document: unknown, dryRun: boolean): Promise<ImportReply> {
    const fields = importFields(document, dryRun);
    if (utf8Bytes(JSON.stringify(document)) <= MAX_WS_IMPORT_BYTES || !this.hass.callApi) {
      return this.call<ImportReply>('import_data', fields);
    }
    const reply = await this.hass.callApi<{ service_response: ImportReply }>(
      'POST',
      `services/${DOMAIN}/import_data?return_response`,
      fields,
    );
    return reply.service_response;
  }

  exportData(): Promise<ExportReply> {
    return this.call<ExportReply>('export_data');
  }

  async listTodoEntities(): Promise<Array<{ entity_id: string; name: string }>> {
    return (await this.call<{ lists: Array<{ entity_id: string; name: string }> }>('list_todo_entities')).lists;
  }

  /** A path for a GET that needs a login, such as a poster. It works for *expires* seconds. */
  async signPath(path: string, expires: number): Promise<string> {
    const reply = await this.hass.connection.sendMessagePromise<{ path: string }>({ type: 'auth/sign_path', path, expires });
    return reply.path;
  }

  /** Send a picture of the user as the poster of an item. */
  async uploadPoster(itemId: string, file: File): Promise<void> {
    if (!this.hass.fetchWithAuth) throw new Error('no fetchWithAuth');
    const reply = await this.hass.fetchWithAuth(`${POSTER_URL}/${encodeURIComponent(itemId)}`, {
      method: 'POST',
      headers: { 'Content-Type': file.type },
      body: file,
    });
    if (reply.ok) return;
    const body = (await reply.json().catch(() => null)) as { message?: string } | null;
    throw new Error(body?.message || `${reply.status} ${reply.statusText}`.trim());
  }

  /**
   * The text of an error in the language of the user. A websocket error has the English text
   * and the key of its translation. Home Assistant has the text for each language.
   */
  async errorText(err: unknown): Promise<string> {
    // A lost connection gives a number.
    if (typeof err === 'number') return t('common.offline');
    const e = (err ?? {}) as {
      message?: unknown;
      error?: unknown;
      body?: { message?: unknown } | string | null;
      translation_key?: string;
      translation_domain?: string;
      translation_placeholders?: Record<string, string>;
    };
    if (e.translation_key && e.translation_domain && this.hass.loadBackendTranslation) {
      try {
        const localize = await this.hass.loadBackendTranslation('exceptions', e.translation_domain);
        const key = `component.${e.translation_domain}.exceptions.${e.translation_key}.message`;
        const text = localize(key, e.translation_placeholders ?? undefined);
        if (text) return text;
      } catch {
        // The English text is the fallback.
      }
    }
    // An error over REST has the text in `body`, or only its status in `error`.
    const text = (typeof e.body === 'object' && e.body?.message) || (e.message ?? e.error);
    return String(text ?? err);
  }
}
