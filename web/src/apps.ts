/**
 * The other Studio apps. Beside StudioHub they're on the same address, each under its own path
 * (/forms/, /timekeeper/ …), so a link to one of them opens it in a new browser tab.
 */

const APP_PATHS: Record<string, string> = {
  mail: '/mail/',
  ledger: '/ledger/',
  forms: '/forms/',
  timekeeper: '/timekeeper/',
};

/** Open a place in another Studio app (`route` is the app's own, e.g. "/forms/frm_1"). */
export function openApp(app: string, route: string): void {
  if (/^https?:\/\//.test(route)) {
    window.open(route, '_blank', 'noopener');
    return;
  }
  const base = APP_PATHS[app] ?? `/${app}/`;
  window.open(base + route.replace(/^\//, ''), '_blank', 'noopener');
}
