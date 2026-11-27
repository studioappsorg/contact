/** Small hooks shared by screens: titles for the browser and hub tab, and the account's logins. */

import { useEffect, useState } from 'preact/hooks';
import { all, type Member } from './api';
import { StudioBridge } from './bridge';
import { currentPath, onRouteChange } from './router';

/** Sets the browser tab title and the StudioHub tab label. */
export function useTitle(title: string | null | undefined): void {
  useEffect(() => {
    if (!title) return;
    document.title = `${title} · ClientStudio`;
    StudioBridge.setTitle(title);
  }, [title]);
}

/** Tells the hub where the app is, so its address bar and saved tabs follow. */
export function startRouteReporting(): void {
  const report = () => StudioBridge.setRoute(currentPath());
  report();
  onRouteChange(report);
  StudioBridge.on('embedded', report);
}

let membersCache: Promise<Member[]> | null = null;

export function resetMembers(): void {
  membersCache = null;
}

/** The logins in the open account (for owner names and pickers). */
export function useMembers(): Member[] {
  const [members, setMembers] = useState<Member[]>([]);
  useEffect(() => {
    membersCache ??= all<Member>('/users').catch(() => []);
    void membersCache.then(setMembers);
  }, []);
  return members;
}

export function memberName(members: Member[], id: string | null | undefined): string {
  if (!id) return '';
  const found = members.find((m) => m.id === id);
  return found ? found.name || found.email : '';
}

/** Warn before leaving the page with unsaved changes, and tell the hub. */
export function useDirty(dirty: boolean): void {
  useEffect(() => {
    StudioBridge.setDirty(dirty);
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => {
      window.removeEventListener('beforeunload', warn);
      StudioBridge.setDirty(false);
    };
  }, [dirty]);
}

/** Whether the app is inside a StudioHub tab (updates once the handshake settles). */
export function useEmbedded(): boolean {
  const [embedded, setEmbedded] = useState(StudioBridge.embedded);
  useEffect(() => StudioBridge.on('embedded', (p) => setEmbedded(Boolean(p.embedded))), []);
  return embedded;
}
