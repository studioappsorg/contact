/**
 * Where the app lives: "/" when it runs on its own host, "/clients/" beside StudioHub.
 * The server writes it into the page (window.CS_BASE). Screens work with app paths like
 * "/people/per_1"; these helpers turn them into real addresses and back.
 */

declare global {
  interface Window {
    CS_BASE?: string;
  }
}

const raw = typeof window !== 'undefined' && window.CS_BASE && !window.CS_BASE.includes('%') ? window.CS_BASE : '/';
export const BASE = raw.endsWith('/') ? raw : `${raw}/`;

/** "/people" → "/clients/people". */
export function toUrl(appPath: string): string {
  return BASE + appPath.replace(/^\//, '');
}

/** "/clients/people" → "/people". */
export function fromUrl(pathname: string): string {
  if (pathname.startsWith(BASE)) return '/' + pathname.slice(BASE.length);
  if (pathname === BASE.replace(/\/$/, '')) return '/';
  return pathname;
}

/** The API's address, e.g. "/clients/api/v1". */
export const API_ROOT = `${BASE}api/v1`;
