/** One person: who they are and how to reach them, with their history. */

import { useState } from 'preact/hooks';
import { api, type HistoryEntry, type Person } from '../api';
import { Tags, formatFieldValue } from '../components';
import { memberName, useFields, useMembers, useStages, useTitle } from '../hooks';
import { ConsentCard } from './Consent';
import { Timeline } from '../timeline';
import { TasksPanel } from '../tasks';
import { DealsPanel } from './Deals';
import { Link, navigate } from '../router';
import { Button, formatDate, Loading, Notice, useLoad } from '../ui';

export function PersonDetail({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Person>(`/people/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Person');
  return <Loading result={result}>{() => result.state === 'ready' && <PersonView person={result.data} reload={reload} />}</Loading>;
}

function PersonView({ person, reload }: { person: Person; reload: () => void }) {
  const members = useMembers();
  const stages = useStages();
  const fields = useFields('person');
  const setStage = async (stageId: string) => {
    await api(`/people/${person.id}`, 'PATCH', { stage_id: stageId || null });
    reload();
  };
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

  return (
    <>
      <div class="crumbs"><Link href="/people">← People</Link></div>
      <header class="record-head card">
        <div class="avatar" aria-hidden="true">{initials(person.name)}</div>
        <div class="record-head__main">
          <h1>{person.name} {person.consent.do_not_contact && <span class="badge badge--danger">Do not contact</span>}</h1>
          <p class="muted">
            {[person.job_title, ...person.organisations.map((o) => o.name)].filter(Boolean).length > 0 && (
              <>
                {person.job_title}
                {person.organisations.map((o, i) => (
                  <span key={o.id}>{i === 0 && person.job_title ? ' at ' : i > 0 ? ', ' : ''}<Link href={`/organisations/${o.id}`}>{o.name}</Link></span>
                ))}
              </>
            )}
          </p>
          <Tags tags={person.tags} href={(t) => `/people?tag=${encodeURIComponent(t)}`} />
          <p class="record-head__reach">
            {person.primary_email && <a href={`mailto:${person.primary_email}`}>{person.primary_email}</a>}
            {person.primary_phone && <a href={`tel:${person.primary_phone.replace(/\s+/g, '')}`}>{person.primary_phone}</a>}
          </p>
        </div>
        <div class="page-header__actions">
          <label class="stage-picker">
            <span class="muted small">Stage</span>
            <select value={person.stage?.id ?? ''} aria-label="Stage" onChange={(e) => void setStage(e.currentTarget.value)}>
              <option value="">No stage</option>
              {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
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
              {person.organisations.map((o) => (
                <div key={o.id}><dt>{o.role || 'Organisation'}</dt><dd><Link href={`/organisations/${o.id}`}>{o.name}</Link></dd></div>
              ))}
              {fields.filter((f) => person.fields[f.key] != null).map((f) => (
                <div key={f.key}><dt>{f.label}</dt><dd>{formatFieldValue(f, person.fields[f.key] ?? null)}</dd></div>
              ))}
              <div><dt>Owner</dt><dd>{memberName(members, person.owner_user_id) || '—'}</dd></div>
              {person.timezone && <div><dt>Time zone</dt><dd>{person.timezone}</dd></div>}
              <div><dt>Last contact</dt><dd>{person.last_activity_at ? formatDate(person.last_activity_at) : 'Never'}</dd></div>
              <div><dt>Added</dt><dd>{formatDate(person.created_at)} <span class="muted small">({person.source})</span></dd></div>
            </dl>
          </section>
          {person.notes && (
            <section class="card">
              <h2 class="card__title">Background</h2>
              <p class="pre">{person.notes}</p>
            </section>
          )}
          <DealsPanel path={`/people/${person.id}/deals`} newHref={`/deals/new?person=${person.id}${person.organisations[0] ? `&organisation=${person.organisations[0].id}` : ''}`} />
          <ConsentCard personId={person.id} onChange={reload} />
        </aside>
        <div class="record__main">
          <TasksPanel links={{ person_id: person.id }} query={`person_id=${person.id}`} onChange={reload} />
          <Timeline path={`/people/${person.id}/timeline`} links={{ person_id: person.id }} refreshKey={person.updated_at + (person.consent.updated_at ?? '')} onChange={reload} />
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
