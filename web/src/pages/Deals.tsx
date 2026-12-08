/** Deals: the board (drag between stages), the list, a deal's page and its box. */

import { Pages, ServerPages, Tabs, type Tab } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { formatDay } from '../accountSettings';
import { api, apiUrl, type BoardColumn, type Deal, type PipelineStage } from '../api';
import { ask, FormBox, StepBox } from '../box';
import { OrganisationPicker, PersonPicker } from '../components';
import { memberName, useDirty, useMembers, useTitle } from '../hooks';
import { Link, navigate, usePath, useQuery } from '../router';
import { useSession } from '../session';
import { TasksPanel } from '../tasks';
import { Timeline } from '../timeline';
import { Button, describe, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useDebounced, useLoad, useSubmit } from '../ui';
import { History } from './PersonDetail';

export function formatMoney(value: number, currency: string): string {
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: value % 1 ? 2 : 0 }).format(value);
  } catch {
    return `${currency} ${value.toLocaleString()}`;
  }
}

function useCurrency(): string {
  const [currency, setCurrency] = useState('AUD');
  useEffect(() => { void api<{ general: { currency: string } }>('/settings').then((s) => setCurrency(s.general.currency)).catch(() => undefined); }, []);
  return currency;
}

export function Deals({ adding = false }: { adding?: boolean }) {
  useTitle('Deals');
  const path = usePath();
  const [mine, setMine] = useState(false);
  const tabs: Tab[] = [
    ['/deals', 'Board', () => <Board mine={mine} />],
    ['/deals/list', 'List', () => <DealList mine={mine} />],
  ];
  return (
    <>
      <PageHeader title="Deals" intro="What you’re working to win."
                  actions={(
                    <>
                      <div class="segmented">
                        <button type="button" class={!mine ? 'is-active' : ''} aria-pressed={!mine} onClick={() => setMine(false)}>Everyone’s</button>
                        <button type="button" class={mine ? 'is-active' : ''} aria-pressed={mine} onClick={() => setMine(true)}>Mine</button>
                      </div>
                      <a class="btn btn--plain" href={apiUrl('/export/deals.csv')} download>Export</a>
                      <Button variant="primary" onClick={() => navigate('/deals/new')}>New deal</Button>
                    </>
                  )} />
      <Tabs label="Deals" tabs={tabs} address={path} />
      {adding && <NewDealBox onClose={() => navigate('/deals')} />}
    </>
  );
}

interface Move { id: string; stage: string; before: string | null }

function Board({ mine }: { mine: boolean }) {
  const [result, reload] = useLoad(() => api<{ data: BoardColumn[] }>(`/deals/board${mine ? '?owner=me' : ''}`), [mine]);
  const currency = useCurrency();
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<{ stage: string; before: string | null } | null>(null);
  const [losing, setLosing] = useState<Move | null>(null);
  const [error, setError] = useState<string | null>(null);

  const move = async ({ id, stage, before }: Move, lost_reason = '') => {
    setError(null);
    try {
      await api(`/deals/${id}/move`, 'POST', { stage_id: stage, before_id: before, lost_reason });
    } catch (e) {
      setError(describe(e));
    }
    reload();
  };
  const drop = (column: BoardColumn, before: string | null) => {
    const id = dragging;
    setDragging(null); setOver(null);
    if (!id || id === before) return;
    const to = { id, stage: column.id, before };
    if (column.kind === 'lost' && !column.deals.some((d) => d.id === id)) setLosing(to);
    else void move(to);
  };

  return (
    <Loading result={result}>{() => result.state === 'ready' && (
      <>
        {error && <Notice tone="error">{error}</Notice>}
        <div class="board" tabIndex={0} role="region" aria-label="Deal board">
          {result.data.data.map((column) => (
            <section key={column.id} class={`board__column board__column--${column.kind}${over?.stage === column.id && !over.before ? ' is-over' : ''}`}
                     onDragOver={(e) => { e.preventDefault(); if (over?.stage !== column.id || over.before) setOver({ stage: column.id, before: null }); }}
                     onDrop={(e) => { e.preventDefault(); drop(column, over?.stage === column.id ? over.before : null); }}>
              <header class="board__head">
                <strong>{column.name}</strong>
                <span class="muted small">{column.count} · {formatMoney(column.total, column.deals[0]?.currency ?? currency)}</span>
              </header>
              <ul class="board__cards">
                {column.deals.map((d) => (
                  <li key={d.id} draggable class={`deal-card${dragging === d.id ? ' is-dragging' : ''}${over?.before === d.id ? ' is-before' : ''}`}
                      onDragStart={(e) => { setDragging(d.id); e.dataTransfer?.setData('text/plain', d.id); }}
                      onDragEnd={() => { setDragging(null); setOver(null); }}
                      onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); if (over?.before !== d.id) setOver({ stage: column.id, before: d.id }); }}
                      onDrop={(e) => { e.preventDefault(); e.stopPropagation(); drop(column, d.id); }}>
                    <Link href={`/deals/${d.id}`} class="deal-card__title">{d.title}</Link>
                    <span class="deal-card__value">{formatMoney(d.value, d.currency)}</span>
                    <span class="muted small">{d.organisation?.name ?? d.person?.name ?? ''}</span>
                    {d.expected_close && column.kind === 'open' && <span class="muted small">Close {formatDay(new Date(`${d.expected_close}T00:00:00`))}</span>}
                    {d.status === 'lost' && d.lost_reason && <span class="muted small">{d.lost_reason}</span>}
                  </li>
                ))}
                {column.deals.length === 0 && <li class="board__empty muted small">Drop deals here</li>}
              </ul>
            </section>
          ))}
        </div>
        {losing && <LostBox onClose={() => setLosing(null)} onLost={(reason) => { setLosing(null); void move(losing, reason); }} />}
      </>
    )}</Loading>
  );
}

/** Why a deal was lost. */
function LostBox({ onLost, onClose }: { onLost: (reason: string) => void; onClose: () => void }) {
  const [pipeline] = useLoad(() => api<{ lost_reasons: Array<{ id: string; name: string }> }>('/pipeline'));
  const reasons = pipeline.state === 'ready' ? pipeline.data.lost_reasons : [];
  const [reason, setReason] = useState('');
  return (
    <FormBox title="Why was it lost?" intro="It helps to see a pattern later." action="Mark lost" onClose={onClose} disabled={!reason.trim()}
             onSubmit={(e) => { e.preventDefault(); onLost(reason.trim()); }}>
      {reasons.length > 0 && (
        <div class="chips">
          {reasons.map((r) => <button key={r.id} type="button" class={`chip${reason === r.name ? ' is-active' : ''}`} onClick={() => setReason(r.name)}>{r.name}</button>)}
        </div>
      )}
      <Field label="Reason" value={reason} onValue={setReason} required />
    </FormBox>
  );
}

function DealList({ mine }: { mine: boolean }) {
  const query = useQuery();
  const members = useMembers();
  const [status, setStatus] = useState(query.get('status') ?? 'open');
  const [q, setQ] = useState('');
  const term = useDebounced(q);
  const params = new URLSearchParams({ status });
  if (term) params.set('q', term);
  if (mine) params.set('owner', 'me');
  const list = params.toString();
  return (
    <>
      <div class="toolbar">
        <input class="search" type="search" placeholder="Search deals" value={q} onInput={(e) => setQ(e.currentTarget.value)} aria-label="Search deals" />
        <select value={status} onChange={(e) => setStatus(e.currentTarget.value)} aria-label="Status">
          <option value="open">Open</option><option value="won">Won</option><option value="lost">Lost</option><option value="all">All</option>
        </select>
      </div>
      <ServerPages<Deal> of={list} row={41} problem={describe} load={(limit, offset) => api(`/deals?${list}&limit=${limit}&offset=${offset}`)}
                         empty={<EmptyState title={term ? 'No deals match' : 'No deals here'}><p>{term ? 'Try a different search.' : 'Press New deal to start one.'}</p></EmptyState>}>
        {(shown) => (
          <table class="table">
            <thead><tr><th>Deal</th><th>With</th><th>Value</th><th>Stage</th><th>Close</th><th>Owner</th></tr></thead>
            <tbody>
              {shown.map((d) => (
                <tr key={d.id} class="is-link" onClick={(e) => { if (!(e.target as Element).closest('a')) navigate(`/deals/${d.id}`); }}>
                  <td><Link href={`/deals/${d.id}`} class="row-link"><strong>{d.title}</strong></Link></td>
                  <td>{d.organisation ? <Link href={`/organisations/${d.organisation.id}`}>{d.organisation.name}</Link> : d.person ? <Link href={`/people/${d.person.id}`}>{d.person.name}</Link> : ''}</td>
                  <td>{formatMoney(d.value, d.currency)}</td>
                  <td><span class={`badge badge--deal-${d.status}`}>{d.stage?.name}</span></td>
                  <td class="muted small">{closing(d)}</td>
                  <td>{memberName(members, d.owner_user_id)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ServerPages>
    </>
  );
}

function closing(d: Deal): string {
  if (d.status !== 'open') return d.closed_at ? formatDay(new Date(d.closed_at)) : '';
  return d.expected_close ? formatDay(new Date(`${d.expected_close}T00:00:00`)) : '';
}

export function DealDetail({ id, editing = false }: { id: string; editing?: boolean }) {
  const [result, reload] = useLoad(() => api<Deal>(`/deals/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.title : 'Deal');
  if (result.state !== 'ready') return <Loading result={result}>{() => null}</Loading>;
  return <DealView deal={result.data} reload={reload} editing={editing} />;
}

function DealView({ deal, reload, editing }: { deal: Deal; reload: () => void; editing: boolean }) {
  const path = usePath();
  const members = useMembers();
  const base = `/deals/${deal.id}`;
  const [pipeline] = useLoad(() => api<{ data: PipelineStage[] }>('/pipeline'));
  const [losing, setLosing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>, after: () => void = reload) => {
    setError(null);
    work().then(after).catch((e: unknown) => setError(describe(e)));
  };
  const remove = async () => {
    if (await ask(`Delete “${deal.title}”?`, 'Delete it', 'Its notes and tasks stay with the person.')) act(() => api(base, 'DELETE'), () => navigate('/deals'));
  };
  const open = pipeline.state === 'ready' ? pipeline.data.data.filter((s) => s.kind === 'open') : [];
  const person = deal.person ? { person_id: deal.person.id } : {};
  const tabs: Tab[] = [
    [base, 'Details', () => (
      <>
        <section class="card">
            <dl class="facts facts--stack facts--grid">
              <div><dt>Stage</dt><dd>{deal.stage?.name} {deal.status === 'open' && <span class="muted small">({deal.stage?.probability}% likely)</span>}</dd></div>
              {deal.lost_reason && <div><dt>Lost because</dt><dd>{deal.lost_reason}</dd></div>}
              <div><dt>Expected to close</dt><dd>{deal.expected_close ? formatDay(new Date(`${deal.expected_close}T00:00:00`)) : '—'}</dd></div>
              {deal.closed_at && <div><dt>Closed</dt><dd>{formatDate(deal.closed_at)}</dd></div>}
              <div><dt>Owner</dt><dd>{memberName(members, deal.owner_user_id) || '—'}</dd></div>
              <div><dt>Started</dt><dd>{formatDate(deal.created_at)}</dd></div>
            </dl>
        </section>
        {deal.notes && <section class="card"><h2 class="card__title">Notes</h2><p class="pre">{deal.notes}</p></section>}
      </>
    )],
    [`${base}/timeline`, 'Timeline', () => (
      <Timeline path={`${base}/timeline`} links={{ deal_id: deal.id, ...person, ...(deal.organisation && !deal.person ? { organisation_id: deal.organisation.id } : {}) }}
                showPerson refreshKey={deal.updated_at} />
    )],
    [`${base}/tasks`, 'Tasks', () => <TasksPanel links={{ deal_id: deal.id, ...person }} query={`deal_id=${deal.id}`} onChange={reload} />],
    [`${base}/history`, 'History', () => <History path={`${base}/history`} refreshKey={deal.updated_at} />],
  ];
  return (
    <>
      <div class="crumbs"><Link href="/deals">← Deals</Link></div>
      <header class="record-head">
        <div class={`avatar avatar--org avatar--deal-${deal.status}`} aria-hidden="true">$</div>
        <div class="record-head__main">
          <h1>{deal.title} {deal.status !== 'open' && <span class={`badge badge--deal-${deal.status}`}>{deal.status === 'won' ? 'Won' : 'Lost'}</span>}</h1>
          <div class="record-head__reach">
            <strong>{formatMoney(deal.value, deal.currency)}</strong>
            {deal.person && <Link href={`/people/${deal.person.id}`}>{deal.person.name}</Link>}
            {deal.organisation && <Link href={`/organisations/${deal.organisation.id}`}>{deal.organisation.name}</Link>}
          </div>
        </div>
        <div class="page-header__actions">
          {deal.status === 'open' ? (
            <>
              <Button variant="primary" onClick={() => act(() => api(`${base}/won`, 'POST'))}>Won</Button>
              <Button onClick={() => setLosing(true)}>Lost</Button>
            </>
          ) : <Button onClick={() => act(() => api(`${base}/reopen`, 'POST'))}>Reopen</Button>}
          <Button onClick={() => navigate(`${base}/edit`)}>Edit</Button>
          <Button variant="danger" onClick={() => void remove()}>Delete</Button>
        </div>
      </header>
      {deal.status === 'open' && open.length > 0 && (
        <ol class="stage-steps" aria-label="Stage">
          {open.map((s) => (
            <li key={s.id}>
              <button type="button" class={`stage-step${s.id === deal.stage?.id ? ' is-current' : ''}${(open.findIndex((x) => x.id === deal.stage?.id)) > open.indexOf(s) ? ' is-past' : ''}`}
                      onClick={() => s.id !== deal.stage?.id && act(() => api(`${base}/move`, 'POST', { stage_id: s.id }))}>
                {s.name}
              </button>
            </li>
          ))}
        </ol>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <Tabs label="This deal" tabs={tabs} address={path} />
      {losing && <LostBox onClose={() => setLosing(false)} onLost={(reason) => { setLosing(false); act(() => api(`${base}/lost`, 'POST', { reason })); }} />}
      {editing && <DealBox deal={deal} onClose={() => navigate(base)} onSaved={() => { reload(); navigate(base); }} />}
    </>
  );
}

type Ref = { id: string; name: string } | null;

/** At /deals/new?person=…&organisation=…, they're filled in. */
function NewDealBox({ onClose }: { onClose: () => void }) {
  const query = useQuery();
  const personId = query.get('person');
  const orgId = query.get('organisation');
  const [result] = useLoad(async () => ({
    person: personId ? await api<NonNullable<Ref>>(`/people/${personId}`).catch(() => null) : null,
    organisation: orgId ? await api<NonNullable<Ref>>(`/organisations/${orgId}`).catch(() => null) : null,
  }), []);
  if (result.state !== 'ready') return null;
  return <DealBox deal={null} initialPerson={result.data.person} initialOrg={result.data.organisation} onClose={onClose}
                  onSaved={(d) => navigate(`/deals/${d.id}`, { replace: true })} />;
}

export function DealBox({ deal, initialPerson = null, initialOrg = null, onSaved, onClose }: {
  deal: Deal | null; initialPerson?: Ref; initialOrg?: Ref; onSaved: (saved: Deal) => void; onClose: () => void;
}) {
  const { session } = useSession();
  const members = useMembers();
  const currency = useCurrency();
  const [title, setTitle] = useState(deal?.title ?? '');
  const [value, setValue] = useState(deal ? String(deal.value) : '');
  const [cur, setCur] = useState(deal?.currency ?? '');
  const [close, setClose] = useState(deal?.expected_close ?? '');
  const [owner, setOwner] = useState(deal?.owner_user_id ?? session.user.id);
  const [notes, setNotes] = useState(deal?.notes ?? '');
  const [person, setPerson] = useState<Ref>(deal?.person ?? initialPerson);
  const [org, setOrg] = useState<Ref>(deal?.organisation ?? initialOrg);
  const [touched, setTouched] = useState(false);
  useDirty(touched);
  const t = <T,>(set: (v: T) => void) => (v: T) => { set(v); setTouched(true); };
  const { busy, error, onSubmit } = useSubmit(async () => {
    const body = {
      title, value: value ? Number(value) : 0, currency: cur || currency, expected_close: close || null,
      owner_user_id: owner || null, notes, person_id: person?.id ?? null, organisation_id: org?.id ?? null,
    };
    const saved = deal ? await api<Deal>(`/deals/${deal.id}`, 'PATCH', body) : await api<Deal>('/deals', 'POST', body);
    setTouched(false);
    onSaved(saved);
  });
  const main = () => (
    <>
      <Field label="What’s the deal?" value={title} onValue={t(setTitle)} required placeholder="e.g. New website" />
      <div class="form-grid">
        <Field label="What it’s worth" type="number" step="any" value={value} onValue={t(setValue)} placeholder="0" />
        <label class="field"><span>Expected to close</span>
          <input type="date" value={close} onInput={(e) => t(setClose)(e.currentTarget.value)} /></label>
        <div class="field"><span>Person</span>
          {person ? <span class="tag tag--big">{person.name}<button type="button" aria-label="Clear person" onClick={() => t(setPerson)(null)}>×</button></span>
            : <PersonPicker onPick={(p) => t(setPerson)({ id: p.id, name: p.name })} />}
        </div>
        <div class="field"><span>Organisation</span>
          {org ? <span class="tag tag--big">{org.name}<button type="button" aria-label="Clear organisation" onClick={() => t(setOrg)(null)}>×</button></span>
            : <OrganisationPicker onPick={(o) => t(setOrg)({ id: o.id, name: o.name })} />}
        </div>
      </div>
    </>
  );
  const more = () => (
    <>
      <div class="form-grid">
        <Select label="Owner" value={owner} onValue={t(setOwner)} options={[['', 'No one'], ...members.map((m): [string, string] => [m.id, m.name || m.email])]} />
        <Field label="Currency" value={cur || currency} onValue={t(setCur)} hint="Three letters, such as AUD." />
      </div>
      <TextArea label="Notes" value={notes} onValue={t(setNotes)} rows={5} />
    </>
  );
  return (
    <StepBox title={deal ? 'Edit deal' : 'New deal'} action={deal ? 'Save' : 'Start deal'} isNew={!deal} steps={[['The deal', main], ['More', more]]}
             dirty={touched} busy={busy} error={error} onSubmit={onSubmit} onClose={onClose} />
  );
}

/** Deals on a person's or organisation's page. */
export function DealsPanel({ path, onNew }: { path: string; onNew: () => void }) {
  const [result] = useLoad(() => api<{ data: Deal[] }>(path), [path]);
  return (
    <>
      <div class="toolbar toolbar--plain"><Button variant="primary" onClick={onNew}>New deal</Button></div>
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <EmptyState title="No deals yet"><p>Work you’re trying to win with them goes here.</p></EmptyState> : (
          <Pages items={result.data.data} row={41}>
            {(shown) => (
              <table class="table">
                <thead><tr><th>Deal</th><th>Value</th><th>Stage</th><th>Close</th></tr></thead>
                <tbody>
                  {shown.map((d) => (
                    <tr key={d.id}>
                      <td><Link href={`/deals/${d.id}`}><strong>{d.title}</strong></Link></td>
                      <td class={`deal-value--${d.status}`}>{formatMoney(d.value, d.currency)}</td>
                      <td><span class={`badge badge--deal-${d.status}`}>{d.stage?.name}</span></td>
                      <td class="muted small">{closing(d)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Pages>
        )
      )}</Loading>
    </>
  );
}
