/** One person: who they are and how to reach them, with their history. */

import { Pages, Tabs, type Tab } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type HistoryEntry, type Person } from '../api';
import { ask } from '../box';
import { Tags, formatFieldValue } from '../components';
import { Compose, type ComposeStart } from '../compose';
import { memberName, useFields, useMembers, useStages, useTitle } from '../hooks';
import { Link, navigate, usePath } from '../router';
import { SequencesPanel } from '../sequences';
import { TasksPanel } from '../tasks';
import { Timeline } from '../timeline';
import { Button, describe, EmptyState, formatDate, Loading, Notice, useLoad } from '../ui';
import { ConsentCard } from './Consent';
import { DealBox, DealsPanel } from './Deals';
import { PersonBox } from './PersonForm';

export function PersonDetail({ id, editing = false }: { id: string; editing?: boolean }) {
  const [result, reload] = useLoad(() => api<Person>(`/people/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Person');
  if (result.state !== 'ready') return <Loading result={result}>{() => null}</Loading>;
  return <PersonView person={result.data} reload={reload} editing={editing} />;
}

function PersonView({ person, reload, editing }: { person: Person; reload: () => void; editing: boolean }) {
  const path = usePath();
  const members = useMembers();
  const stages = useStages();
  const fields = useFields('person');
  const base = `/people/${person.id}`;
  const [composing, setComposing] = useState<ComposeStart | null>(null);
  const [newDeal, setNewDeal] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().catch((e: unknown) => setError(describe(e)));
  };
  const setStage = (stageId: string) => act(async () => {
    await api(base, 'PATCH', { stage_id: stageId || null });
    reload();
  });
  const remove = async () => {
    if (!(await ask(`Delete ${person.name}?`, 'Delete them', 'Their details and history go with them.'))) return;
    act(async () => {
      await api(base, 'DELETE');
      navigate('/people');
    });
  };
  const org = person.organisations[0];
  const changes = person.updated_at + (person.consent.updated_at ?? '') + (person.last_activity_at ?? '');

  const tabs: Tab[] = [
    [base, 'Details', () => (
      <>
        <section class="card">
            <dl class="facts facts--stack facts--grid">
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
        {person.notes && <section class="card"><h2 class="card__title">Background</h2><p class="pre">{person.notes}</p></section>}
      </>
    )],
    [`${base}/timeline`, 'Timeline', () => (
      <Timeline path={`${base}/timeline`} links={{ person_id: person.id }} refreshKey={changes} onChange={reload}
                onReply={(a) => setComposing({ subject: a.subject.startsWith('Re:') ? a.subject : `Re: ${a.subject}`, in_reply_to: String(a.payload.message_id ?? ''), deal_id: a.deal?.id })} />
    )],
    [`${base}/tasks`, 'Tasks', () => <TasksPanel links={{ person_id: person.id }} query={`person_id=${person.id}`} onChange={reload} />],
    [`${base}/deals`, 'Deals', () => <DealsPanel path={`${base}/deals`} onNew={() => setNewDeal(true)} />],
    [`${base}/sequences`, 'Sequences', () => <SequencesPanel personId={person.id} canEmail={person.consent.can_email} onChange={reload} />],
    [`${base}/permissions`, 'Permissions', () => <ConsentCard personId={person.id} onChange={reload} />],
    [`${base}/history`, 'History', () => <History path={`${base}/history`} refreshKey={changes} />],
  ];

  return (
    <>
      <div class="crumbs"><Link href="/people">← People</Link></div>
      <header class="record-head">
        <div class="avatar" aria-hidden="true">{initials(person.name)}</div>
        <div class="record-head__main">
          <h1>{person.name} {person.consent.do_not_contact && <span class="badge badge--danger">Do not contact</span>}</h1>
          <div class="record-head__reach">
            {(person.job_title || org) && (
              <span class="muted">
                {person.job_title}
                {person.organisations.map((o, i) => (
                  <span key={o.id}>{i === 0 && person.job_title ? ' at ' : i > 0 ? ', ' : ''}<Link href={`/organisations/${o.id}`}>{o.name}</Link></span>
                ))}
              </span>
            )}
            {person.primary_email && <a href={`mailto:${person.primary_email}`}>{person.primary_email}</a>}
            {person.primary_phone && <a href={`tel:${person.primary_phone.replace(/\s+/g, '')}`}>{person.primary_phone}</a>}
            <Tags tags={person.tags} href={(t) => `/people?tag=${encodeURIComponent(t)}`} />
          </div>
        </div>
        <div class="page-header__actions">
          <label class="stage-picker">
            <span class="muted small">Stage</span>
            <select value={person.stage?.id ?? ''} aria-label="Stage" onChange={(e) => setStage(e.currentTarget.value)}>
              <option value="">No stage</option>
              {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          {person.primary_email && <Button variant="primary" onClick={() => setComposing({})}>Email</Button>}
          <Button onClick={() => navigate(`${base}/edit`)}>Edit</Button>
          <Button variant="danger" onClick={() => void remove()}>Delete</Button>
        </div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      <Tabs label="This person" tabs={tabs} address={path} />
      {editing && <PersonBox person={person} onClose={() => navigate(base)} onSaved={() => { reload(); navigate(base); }} />}
      {composing && <Compose person={person} start={composing} onClose={() => setComposing(null)} onSent={() => { setComposing(null); reload(); }} />}
      {newDeal && <DealBox deal={null} initialPerson={{ id: person.id, name: person.name }} initialOrg={org ? { id: org.id, name: org.name } : null}
                           onClose={() => setNewDeal(false)} onSaved={(d) => navigate(`/deals/${d.id}`)} />}
    </>
  );
}

/** Every change to something. */
export function History({ path, refreshKey }: { path: string; refreshKey: string }) {
  const [result] = useLoad(() => api<{ data: HistoryEntry[] }>(path), [path, refreshKey]);
  return (
    <Loading result={result}>{() => result.state === 'ready' && (
      result.data.data.length === 0 ? <EmptyState title="No changes yet" /> : (
        <Pages items={result.data.data} row={44}>
          {(shown) => (
            <table class="table">
              <thead><tr><th>Who</th><th>What</th><th>When</th></tr></thead>
              <tbody>
                {shown.map((h) => <tr key={h.id}><td>{h.user_name}</td><td>{h.action} {describeChanges(h)}</td><td class="muted small">{formatDate(h.at)}</td></tr>)}
              </tbody>
            </table>
          )}
        </Pages>
      )
    )}</Loading>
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
