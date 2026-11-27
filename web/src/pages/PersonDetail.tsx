/** One person: who they are and how to reach them, with their history. */

import { useState } from 'preact/hooks';
import { api, type HistoryEntry, type Person } from '../api';
import { memberName, useMembers, useTitle } from '../hooks';
import { Link, navigate } from '../router';
import { Button, formatDate, Loading, Notice, useLoad } from '../ui';

export function PersonDetail({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Person>(`/people/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Person');
  return <Loading result={result}>{() => result.state === 'ready' && <PersonView person={result.data} reload={reload} />}</Loading>;
}

function PersonView({ person, reload }: { person: Person; reload: () => void }) {
  const members = useMembers();
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    if (!confirm(`Delete ${person.name}? Their details and history go with them.`)) return;
    try {
      await api(`/people/${person.id}`, 'DELETE');
      navigate('/people');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  void reload;

  return (
    <>
      <div class="crumbs"><Link href="/people">← People</Link></div>
      <header class="record-head card">
        <div class="avatar" aria-hidden="true">{initials(person.name)}</div>
        <div class="record-head__main">
          <h1>{person.name}</h1>
          {person.job_title && <p class="muted">{person.job_title}</p>}
          <p class="record-head__reach">
            {person.primary_email && <a href={`mailto:${person.primary_email}`}>{person.primary_email}</a>}
            {person.primary_phone && <a href={`tel:${person.primary_phone.replace(/\s+/g, '')}`}>{person.primary_phone}</a>}
          </p>
        </div>
        <div class="page-header__actions">
          <Button onClick={() => navigate(`/people/${person.id}/edit`)}>Edit</Button>
        </div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}

      <div class="record">
        <aside class="record__side">
          <section class="card">
            <h2 class="card__title">Details</h2>
            <dl class="facts facts--stack">
              {person.emails.map((e) => (
                <div key={e.email}><dt>{e.label} email</dt><dd><a href={`mailto:${e.email}`}>{e.email}</a></dd></div>
              ))}
              {person.phones.map((p) => (
                <div key={p.phone}><dt>{p.label}</dt><dd><a href={`tel:${p.phone.replace(/\s+/g, '')}`}>{p.phone}</a></dd></div>
              ))}
              {person.addresses.map((a, i) => (
                <div key={i}><dt>{a.label} address</dt><dd>{formatAddress(a)}</dd></div>
              ))}
              <div><dt>Owner</dt><dd>{memberName(members, person.owner_user_id) || '—'}</dd></div>
              {person.timezone && <div><dt>Time zone</dt><dd>{person.timezone}</dd></div>}
              <div><dt>Added</dt><dd>{formatDate(person.created_at)} <span class="muted small">({person.source})</span></dd></div>
            </dl>
          </section>
        </aside>
        <div class="record__main">
          <section class="card">
            <h2 class="card__title">Notes</h2>
            {person.notes ? <p class="pre">{person.notes}</p> : <p class="muted">No notes yet. Edit the person to add some.</p>}
          </section>
          <History id={person.id} />
          <div class="danger-zone">
            <div><strong>Delete this person</strong><p class="muted small">Removes them from lists and searches.</p></div>
            <Button variant="danger" onClick={() => void remove()}>Delete</Button>
          </div>
        </div>
      </div>
    </>
  );
}

export function History({ id, path = `/people/${id}/history` }: { id: string; path?: string }) {
  const [open, setOpen] = useState(false);
  const [result] = useLoad(() => (open ? api<{ data: HistoryEntry[] }>(path) : Promise.resolve({ data: [] })), [open, path]);
  return (
    <section class="card">
      <details onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
        <summary class="card__title">Change history</summary>
        <Loading result={result}>{() => result.state === 'ready' && (
          <ul class="plain-list history">
            {result.data.data.map((h) => (
              <li key={h.id}>
                <span><strong>{h.user_name}</strong> {h.action} {describeChanges(h)}</span>
                <span class="muted small">{formatDate(h.at)}</span>
              </li>
            ))}
          </ul>
        )}</Loading>
      </details>
    </section>
  );
}

function describeChanges(h: HistoryEntry): string {
  const keys = Object.keys(h.changes).filter((k) => k !== 'name' || h.action === 'updated');
  if (!keys.length) return '';
  return `(${keys.map((k) => k.replace(/_/g, ' ')).join(', ')})`;
}

export function initials(name: string): string {
  const parts = name.replace(/@.*/, '').split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? '?') + (parts.length > 1 ? parts[parts.length - 1]![0] : '')).toUpperCase();
}

export function formatAddress(a: { line1: string; line2: string; city: string; region: string; postcode: string; country: string }): string {
  return [a.line1, a.line2, [a.city, a.region, a.postcode].filter(Boolean).join(' '), a.country].filter(Boolean).join(', ');
}
