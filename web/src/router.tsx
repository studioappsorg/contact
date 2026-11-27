/**
 * A small client-side router: the address bar is the state. The server answers every app
 * path with index.html, so links, reloads and bookmarks all work. Paths used in the app
 * ("/people/per_1") don't include the base path; the router adds it. Inside a StudioHub tab
 * the "?embed=hub" marker is kept on every address, so a reload stays embedded.
 */

import type { ComponentChildren } from 'preact';
import { useEffect, useState } from 'preact/hooks';
import { fromUrl, toUrl } from './base';

const listeners = new Set<() => void>();
const notify = () => listeners.forEach((listener) => listener());
window.addEventListener('popstate', notify);

/** Query parameters the hub puts on the address, kept as the app navigates. */
const KEEP = ['embed'];

type LeaveGuard = () => Promise<unknown> | void;
let leaveGuard: LeaveGuard | null = null;

/** Lets a screen finish something (like saving) before the app moves to another screen. */
export function onLeave(guard: LeaveGuard): () => void {
  leaveGuard = guard;
  return () => {
    if (leaveGuard === guard) leaveGuard = null;
  };
}

/** The real address for an app path, keeping the hub's markers. */
export function href(to: string): string {
  const [pathPart, query = ''] = to.split('?', 2) as [string, string?];
  const params = new URLSearchParams(query);
  const current = new URLSearchParams(location.search);
  for (const key of KEEP) {
    const value = current.get(key);
    if (value && !params.has(key)) params.set(key, value);
  }
  const search = params.toString();
  return toUrl(pathPart) + (search ? `?${search}` : '');
}

/** The current app path with its query, e.g. "/people?q=jane". */
export function currentPath(): string {
  const params = new URLSearchParams(location.search);
  for (const key of [...KEEP, 'theme']) params.delete(key);
  const search = params.toString();
  return fromUrl(location.pathname) + (search ? `?${search}` : '');
}

/** Go to `to` within the app, once any `onLeave` guard has finished. */
export function navigate(to: string, { replace = false } = {}): void {
  const target = href(to);
  if (target === location.pathname + location.search) return;
  const go = () => {
    history[replace ? 'replaceState' : 'pushState'](null, '', target);
    notify();
  };
  const guard = leaveGuard;
  if (!guard) return go();
  leaveGuard = null;
  Promise.resolve()
    .then(guard)
    .catch(() => undefined)
    .finally(go);
}

/** Subscribe to route changes (used by the StudioHub bridge). */
export function onRouteChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function usePath(): string {
  const [path, setPath] = useState(fromUrl(location.pathname));
  useEffect(() => onRouteChange(() => setPath(fromUrl(location.pathname))), []);
  return path;
}

/** The current query string's values; updates with navigation. */
export function useQuery(): URLSearchParams {
  const [search, setSearch] = useState(location.search);
  useEffect(() => onRouteChange(() => setSearch(location.search)), []);
  return new URLSearchParams(search);
}

/** `match('/people/:id', '/people/per_1')` → `{ id: 'per_1' }`; null when it doesn't match. */
export function match(pattern: string, path: string): Record<string, string> | null {
  const want = pattern.split('/').filter(Boolean);
  const got = path.split('/').filter(Boolean);
  if (want.length !== got.length) return null;
  const params: Record<string, string> = {};
  for (const [i, part] of want.entries()) {
    if (part.startsWith(':')) params[part.slice(1)] = decodeURIComponent(got[i]!);
    else if (part !== got[i]) return null;
  }
  return params;
}

interface LinkProps {
  href: string;
  children: ComponentChildren;
  class?: string;
  title?: string;
  'aria-current'?: 'page';
  'aria-label'?: string;
}

/** An ordinary link that navigates in-app on a plain left click. */
export function Link({ href: to, children, ...rest }: LinkProps) {
  const onClick = (event: MouseEvent) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(to);
  };
  return (
    <a href={href(to)} onClick={onClick} {...rest}>
      {children}
    </a>
  );
}
