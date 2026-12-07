/** Small hooks shared by screens: titles for the browser tab, and the account's logins. */

import { useEffect, useState } from 'preact/hooks';
import { all, api, type CustomField, type Member, type Stage } from './api';

/** Sets the browser tab title. */
export function useTitle(title: string | null | undefined): void {
  useEffect(() => {
    if (!title) return;
    document.title = `${title} · Contact`;
  }, [title]);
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

/** Warn before leaving the page with unsaved changes. */
export function useDirty(dirty: boolean): void {
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
}

let stagesCache: Promise<Stage[]> | null = null;
let fieldsCache: Promise<CustomField[]> | null = null;

/** Forget cached stages and fields (after Settings changes them). */
export function resetModel(): void {
  stagesCache = null;
  fieldsCache = null;
}

export function useStages(): Stage[] {
  const [stages, setStages] = useState<Stage[]>([]);
  useEffect(() => {
    stagesCache ??= api<{ data: Stage[] }>('/stages').then((r) => r.data).catch(() => []);
    void stagesCache.then(setStages);
  }, []);
  return stages;
}

export function useFields(entity: 'person' | 'organisation'): CustomField[] {
  const [fields, setFields] = useState<CustomField[]>([]);
  useEffect(() => {
    fieldsCache ??= api<{ data: CustomField[] }>('/fields').then((r) => r.data).catch(() => []);
    void fieldsCache.then((all) => setFields(all.filter((f) => f.entity === entity)));
  }, [entity]);
  return fields;
}
