/**
 * Light or dark appearance for the app itself (not the emails being designed).
 * Until someone picks one, the app follows the computer's own setting.
 * index.html applies the remembered choice before the page first paints, so there's no flash.
 */

import { useEffect } from 'preact/hooks';
import { StudioBridge } from './bridge';
import { getPref, hasPref, oneOf, setPref, usePref } from './prefs';

export type Theme = 'light' | 'dark';
const KEY = 'theme';
const valid = oneOf<Theme>('light', 'dark');
const systemQuery = () => matchMedia('(prefers-color-scheme: dark)');
const system = (): Theme => (systemQuery().matches ? 'dark' : 'light');

/** Tidy away an old local-storage value (MailStudio's scheme). */
function migrate(): void {
  try {
    const old = localStorage.getItem('clientstudio:ui-theme');
    if (old === 'light' || old === 'dark') setPref(KEY, old);
    localStorage.removeItem('clientstudio:ui-theme');
  } catch {
    // Storage unavailable: nothing to carry over.
  }
}

function apply(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

/** At start-up: apply the remembered theme, and follow the computer's setting until one is chosen. */
export function startTheme(): void {
  migrate();
  // Inside a StudioHub tab the hub's light/dark toggle is the only one: follow it.
  StudioBridge.on('theme', (payload) => {
    if (payload.theme === 'light' || payload.theme === 'dark') apply(payload.theme);
  });
  if (StudioBridge.embedded) return;
  apply(getPref(KEY, system(), valid));
  systemQuery().addEventListener('change', () => {
    if (!hasPref(KEY) && !StudioBridge.embedded) apply(system());
  });
}

/** The current theme and a way to change (and remember) it. */
export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = usePref<Theme>(KEY, system(), valid);
  useEffect(() => apply(theme), [theme]);
  return [theme, setTheme];
}
