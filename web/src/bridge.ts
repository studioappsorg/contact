/**
 * studio-bridge, app side: how a Studio app talks to StudioHub when it's open in a hub tab.
 * See docs/StudioHub-tabs-design.md (§4, §6).
 *
 * The app counts as embedded when its address has ?embed=hub, it is inside a frame, and the
 * hub answers the handshake within 2 seconds. Otherwise it runs standalone and every call
 * here quietly does the standalone thing (for example `open` uses a normal link).
 *
 * Messages are { v: 1, type, tabId, payload } and are only accepted from the parent window
 * on this same origin.
 */

import { BASE } from './base';

export type HubTheme = 'light' | 'dark';
type HubEvent = 'theme' | 'navigate' | 'visibility' | 'embedded';
type Handler = (payload: Record<string, unknown>) => void;

const APP_PATHS: Record<string, string> = {
  contact: '/contact/',
  mail: '/mail/',
  ledger: '/ledger/',
  forms: '/forms/',
  timekeeper: '/timekeeper/',
};

const candidate =
  typeof window !== 'undefined' &&
  window.top !== window.self &&
  new URLSearchParams(location.search).get('embed') === 'hub';

let embedded = candidate; // provisional until the handshake settles, so the hub chrome never flashes
let tabId: string | null = null;
let appId = 'contact';
let dirty = false;
let started = false;
const handlers = new Map<HubEvent, Set<Handler>>();

function emit(event: HubEvent, payload: Record<string, unknown>): void {
  handlers.get(event)?.forEach((handler) => handler(payload));
}

function post(type: string, payload: Record<string, unknown> = {}): void {
  if (!embedded || !window.parent) return;
  window.parent.postMessage({ v: 1, type, tabId, payload }, location.origin);
}

function onMessage(event: MessageEvent): void {
  if (event.origin !== location.origin || event.source !== window.parent) return;
  const data = event.data as { v?: number; type?: string; tabId?: string; payload?: Record<string, unknown> };
  if (!data || data.v !== 1 || typeof data.type !== 'string') return;
  const payload = data.payload ?? {};
  switch (data.type) {
    case 'hub:hello':
      tabId = typeof data.tabId === 'string' ? data.tabId : String(payload.tabId ?? '');
      embedded = true;
      post('app:ready', { appId, version: String(payload.version ?? '') });
      if (payload.theme === 'light' || payload.theme === 'dark') emit('theme', { theme: payload.theme });
      emit('embedded', { embedded: true });
      break;
    case 'hub:theme':
      emit('theme', payload);
      break;
    case 'hub:navigate':
      emit('navigate', payload);
      break;
    case 'hub:visibility':
      emit('visibility', payload);
      break;
    case 'hub:close-request':
      post('app:dirty', { dirty });
      break;
  }
}

/** Alt/Option + Shift + N, W, [, ], 1–9 and Ctrl/Cmd + K belong to the hub. */
function hubCombo(event: KeyboardEvent): string | null {
  if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'k') return 'mod+k';
  if (!(event.altKey && event.shiftKey) || event.ctrlKey || event.metaKey) return null;
  const codes: Record<string, string> = { KeyN: 'n', KeyW: 'w', BracketLeft: '[', BracketRight: ']' };
  if (codes[event.code]) return `alt+shift+${codes[event.code]}`;
  const digit = /^Digit([1-9])$/.exec(event.code);
  return digit ? `alt+shift+${digit[1]}` : null;
}

function onKey(event: KeyboardEvent): void {
  if (!embedded) return;
  const combo = hubCombo(event);
  if (!combo) return;
  event.preventDefault();
  event.stopPropagation();
  post('app:key', { combo });
}

export const StudioBridge = {
  /** Start listening. Safe to call more than once. */
  init(options: { appId: string }): void {
    appId = options.appId;
    if (started) return;
    started = true;
    if (!candidate) return;
    window.addEventListener('message', onMessage);
    window.addEventListener('keydown', onKey, true);
    // Some hubs wait for the app to speak first.
    window.parent.postMessage({ v: 1, type: 'app:hello', tabId: null, payload: { appId } }, location.origin);
    setTimeout(() => {
      if (tabId === null) {
        embedded = false;
        delete document.documentElement.dataset.embedded;
        emit('embedded', { embedded: false });
      }
    }, 2000);
  },
  get embedded(): boolean {
    return embedded;
  },
  setTitle(title: string): void {
    post('app:title', { title });
  },
  setRoute(route: string): void {
    post('app:route', { route });
  },
  setDirty(value: boolean): void {
    dirty = value;
    post('app:dirty', { dirty: value });
  },
  setBadge(count: number): void {
    post('app:badge', { count });
  },
  toast(level: 'info' | 'success' | 'error', text: string): void {
    post('app:toast', { level, text });
  },
  /** Open another app (or another place in this one). In a hub tab the hub does it;
   * standalone it opens in a new browser tab. */
  open(targetApp: string, route: string, newTab = false): void {
    if (embedded) {
      post('app:open', { appId: targetApp, route, newTab });
      return;
    }
    const base = targetApp === appId ? BASE : (APP_PATHS[targetApp] ?? `/${targetApp}/`);
    window.open(base + route.replace(/^\//, ''), '_blank', 'noopener');
  },
  on(event: HubEvent, handler: Handler): () => void {
    if (!handlers.has(event)) handlers.set(event, new Set());
    handlers.get(event)!.add(handler);
    return () => handlers.get(event)?.delete(handler);
  },
};
