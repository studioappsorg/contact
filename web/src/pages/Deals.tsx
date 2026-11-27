/** Deals: the board (drag between stages), the list, a deal's page and its form. */

import { useEffect, useState } from 'preact/hooks';
import { api, apiUrl, type BoardColumn, type Deal, type PipelineStage } from '../api';
import { OrganisationPicker, PersonPicker } from '../components';
import { memberName, useDirty, useMembers, useTitle } from '../hooks';
import { prefsBoolean } from '../prefsx';
import { Link, navigate, useQuery } from '../router';
import { useSession } from '../session';
import { TasksPanel } from '../tasks';
import { Timeline } from '../timeline';
import { Button, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useDebounced, useLoad, usePaged, useSubmit } from '../ui';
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

export function Deals() {
  useTitle('Deals');
  const [view, setView] = prefsBoolean('deals-board', true);
  const [mine, setMine] = useState(false);
  return (
    <>
      <PageHeader title="Deals" intro="What you're working to win."
                  actions={(
                    <>
                      <div class="segmented">
                        <button type="button" class={view ? 'is-active' : ''} onClick={() => setView(true)}>Board</button>
                        <button type="button" class={!view ? 'is-active' : ''} onClick={() => setView(false)}>List</button>
                      </div>
                      <div class="segmented">
                        <button type="button" class={!mine ? 'is-active' : ''} onClick={() => setMine(false)}>Everyone's</button>
                        <button type="button" class={mine ? 'is-active' : ''} onClick={() => setMine(true)}>Mine</button>
                      </div>
                      <a class="btn btn--plain" href={apiUrl('/export/deals.csv')} download>Export</a>
                      <Button variant="primary" onClick={() => navigate('/deals/new')}>New deal</Button>
                    </>
                  )} />
      {view ? <Board mine={mine} /> : <DealList mine={mine} />}
    </>
  );
}

function Board({ mine }: { mine: boolean }) {
  const [result, reload] = useLoad(() => api<{ data: BoardColumn[] }>(`/deals/board${mine ? '?owner=me' : ''}`), [mine]);
  const [pipeline] = useLoad(() => api<{ lost_reasons: Array<{ id: string; name: string }> }>('/pipeline'));
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<{ stage: string; before: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reasons = pipeline.state === 'ready' ? pipeline.data.lost_reasons.map((r) => r.name) : [];

  const drop = async (column: BoardColumn, before: string | null) => {
    const id = dragging;
    setDragging(null); setOver(null);
    if (!id || id === before) return;
    let lost_reason = '';
    if (column.kind === 'lost') {
      const answer = prompt(`Why was it lost?${reasons.length ? `\n(${reasons.join(', ')})` : ''}`, reasons[0] ?? '');
      if (!answer?.trim()) return;
      lost_reason = answer.trim();
    }
    try {
      await api(`/deals/${id}/move`, 'POST', { stage_id: column.id, before_id: before, lost_reason });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    reload();
  };

  return (
    <Loading result={result}>{() => result.state === 'ready' && (
      <>
        {error && <Notice tone="error">{error}</Notice>}
        <div class="board" tabIndex={0} role="region" aria-label="Deal board">
          {result.data.data.map((column) => (
            <section key={column.id} class={`board__column board__column--${column.kind}${over?.stage === column.id && !over.before ? ' is-over' : ''}`}
                     onDragOver={(e) => { e.preventDefault(); if (over?.stage !== column.id || over.before) setOver({ stage: column.id, before: null }); }}
                     onDrop={(e) => { e.preventDefault(); void drop(column, over?.stage === column.id ? over.before : null); }}>
              <header class="board__head">
                <strong>{column.name}</strong>
                <span class="muted small">{column.count} · {formatMoney(column.total, column.deals[0]?.currency ?? 'AUD')}</span>
              </header>
              <ul class="board__cards">
                {column.deals.map((d) => (
                  <li key={d.id} draggable class={`deal-card${dragging === d.id ? ' is-dragging' : ''}${over?.before === d.id ? ' is-before' : ''}`}
                      onDragStart={(e) => { setDragging(d.id); e.dataTransfer?.setData('text/plain', d.id); }}
                      onDragEnd={() => { setDragging(null); setOver(null); }}
                      onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); if (over?.before !== d.id) setOver({ stage: column.id, before: d.id }); }}
                      onDrop={(e) => { e.preventDefault(); e.stopPropagation(); void drop(column, d.id); }}>
                    <Link href={`/deals/${d.id}`} class="deal-card__title">{d.title}</Link>
                    <span class="deal-card__value">{formatMoney(d.value, d.currency)}</span>
                    <span class="muted small">{d.organisation?.name ?? d.person?.name ?? ''}</span>
                    {d.expected_close && column.kind === 'open' && <span class="muted small">Close {formatDate(d.expected_close).split(',')[0]}</span>}
                    {d.status === 'lost' && d.lost_reason && <span class="muted small">{d.lost_reason}</span>}
                  </li>
                ))}
                {column.deals.length === 0 && <li class="board__empty muted small">Drop deals here</li>}
              </ul>
            </section>
          ))}
        </div>
      </>
    )}</Loading>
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
  const list = usePaged<Deal>(`/deals?${params}`);
  return (
    <>
      <div class="toolbar">
        <input class="search" type="search" placeholder="Search deals" value={q} onInput={(e) => setQ(e.currentTarget.value)} aria-label="Search deals" />
        <select value={status} onChange={(e) => setStatus(e.currentTarget.value)} aria-label="Status">
          <option value="open">Open</option><option value="won">Won</option><option value="lost">Lost</option><option value="all">All</option>
        </select>
      </div>
      {list.state === 'ready' && list.items.length === 0 && <EmptyState title={q ? 'No deals match' : 'No deals here'}><p>{q ? 'Try a different search.' : 'Deals you add, open or closed, are listed here.'}</p></EmptyState>}
      {list.items.length > 0 && (
        <table class="table">
          <thead><tr><th>Deal</th><th>With</th><th>Value</th><th>Stage</th><th>Close</th><th>Owner</th></tr></thead>
          <tbody>
            {list.items.map((d) => (
              <tr key={d.id}>
                <td><Link href={`/deals/${d.id}`} class="row-link"><strong>{d.title}</strong></Link></td>
                <td>{d.organisation ? <Link href={`/organisations/${d.organisation.id}`}>{d.organisation.name}</Link> : d.person ? <Link href={`/people/${d.person.id}`}>{d.person.name}</Link> : ''}</td>
                <td>{formatMoney(d.value, d.currency)}</td>
                <td><span class={`badge badge--deal-${d.status}`}>{d.stage?.name}</span></td>
                <td class="muted small">{d.status === 'open' ? (d.expected_close ?? '') : formatDate(d.closed_at)}</td>
                <td>{memberName(members, d.owner_user_id)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.hasMore && <div class="more"><Button busy={list.loadingMore} onClick={list.more}>Show more</Button></div>}
    </>
  );
}

export function DealDetail({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Deal>(`/deals/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.title : 'Deal');
  return <Loading result={result}>{() => result.state === 'ready' && <DealView deal={result.data} reload={reload} />}</Loading>;
}

function DealView({ deal, reload }: { deal: Deal; reload: () => void }) {
  const members = useMembers();
  const [pipeline] = useLoad(() => api<{ data: PipelineStage[]; lost_reasons: Array<{ id: string; name: string }> }>('/pipeline'));
  const [losing, setLosing] = useState(false);
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(reload).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  };
  const open = pipeline.state === 'ready' ? pipeline.data.data.filter((s) => s.kind === 'open') : [];
  const reasons = pipeline.state === 'ready' ? pipeline.data.lost_reasons : [];
  return (
    <>
      <div class="crumbs"><Link href="/deals">← Deals</Link></div>
      <header class="record-head card">
        <div class={`avatar avatar--org avatar--deal-${deal.status}`} aria-hidden="true">$</div>
        <div class="record-head__main">
          <h1>{deal.title} {deal.status !== 'open' && <span class={`badge badge--deal-${deal.status}`}>{deal.status === 'won' ? 'Won' : 'Lost'}</span>}</h1>
          <p class="deal-head__value">{formatMoney(deal.value, deal.currency)}</p>
          <p class="record-head__reach">
            {deal.person && <Link href={`/people/${deal.person.id}`}>{deal.person.name}</Link>}
            {deal.organisation && <Link href={`/organisations/${deal.organisation.id}`}>{deal.organisation.name}</Link>}
          </p>
        </div>
        <div class="page-header__actions">
          {deal.status === 'open' ? (
            <>
              <Button variant="primary" onClick={() => act(() => api(`/deals/${deal.id}/won`, 'POST'))}>Won</Button>
              <Button variant="danger" onClick={() => { setLosing(true); setReason(reasons[0]?.name ?? ''); }}>Lost</Button>
            </>
          ) : <Button onClick={() => act(() => api(`/deals/${deal.id}/reopen`, 'POST'))}>Reopen</Button>}
          <Button onClick={() => navigate(`/deals/${deal.id}/edit`)}>Edit</Button>
        </div>
      </header>
      {deal.status === 'open' && open.length > 0 && (
        <ol class="stage-steps" aria-label="Stage">
          {open.map((s) => (
            <li key={s.id}>
              <button type="button" class={`stage-step${s.id === deal.stage?.id ? ' is-current' : ''}${(open.findIndex((x) => x.id === deal.stage?.id)) > open.indexOf(s) ? ' is-past' : ''}`}
                      onClick={() => s.id !== deal.stage?.id && act(() => api(`/deals/${deal.id}/move`, 'POST', { stage_id: s.id }))}>
                {s.name}
              </button>
            </li>
          ))}
        </ol>
      )}
      {losing && (
        <div class="card form-card lost-form">
          <h2>Why was it lost?</h2>
          <div class="chips">
            {reasons.map((r) => <button key={r.id} type="button" class={`chip${reason === r.name ? ' is-active' : ''}`} onClick={() => setReason(r.name)}>{r.name}</button>)}
          </div>
          <Field label="Reason" value={reason} onValue={setReason} />
          <div class="actions">
            <Button variant="danger" disabled={!reason.trim()} onClick={() => { setLosing(false); act(() => api(`/deals/${deal.id}/lost`, 'POST', { reason })); }}>Mark lost</Button>
            <Button onClick={() => setLosing(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <div class="record">
        <aside class="record__side">
          <section class="card">
            <h2 class="card__title">Details</h2>
            <dl class="facts facts--stack">
              <div><dt>Stage</dt><dd>{deal.stage?.name} {deal.status === 'open' && <span class="muted small">({deal.stage?.probability}% likely)</span>}</dd></div>
              {deal.lost_reason && <div><dt>Lost because</dt><dd>{deal.lost_reason}</dd></div>}
              <div><dt>Expected to close</dt><dd>{deal.expected_close ?? '—'}</dd></div>
              {deal.closed_at && <div><dt>Closed</dt><dd>{formatDate(deal.closed_at)}</dd></div>}
              <div><dt>Owner</dt><dd>{memberName(members, deal.owner_user_id) || '—'}</dd></div>
              <div><dt>Started</dt><dd>{formatDate(deal.created_at)}</dd></div>
            </dl>
          </section>
          {deal.notes && <section class="card"><h2 class="card__title">Notes</h2><p class="pre">{deal.notes}</p></section>}
        </aside>
        <div class="record__main">
          <TasksPanel links={{ deal_id: deal.id, ...(deal.person ? { person_id: deal.person.id } : {}) }} query={`deal_id=${deal.id}`} onChange={reload} />
          <Timeline path={`/deals/${deal.id}/timeline`} links={{ deal_id: deal.id, ...(deal.person ? { person_id: deal.person.id } : {}), ...(deal.organisation && !deal.person ? { organisation_id: deal.organisation.id } : {}) }}
                    showPerson refreshKey={deal.updated_at} />
          <History id={deal.id} path={`/deals/${deal.id}/history`} />
          <div class="danger-zone">
            <div><strong>Delete this deal</strong><p class="muted small">Its notes and tasks stay on the person.</p></div>
            <Button variant="danger" onClick={() => confirm(`Delete “${deal.title}”?`) && act(async () => { await api(`/deals/${deal.id}`, 'DELETE'); navigate('/deals'); })}>Delete</Button>
          </div>
        </div>
      </div>
    </>
  );
}

export function NewDeal() {
  useTitle('New deal');
  const query = useQuery();
  const personId = query.get('person');
  const orgId = query.get('organisation');
  const [result] = useLoad(async () => ({
    person: personId ? await api<{ id: string; name: string }>(`/people/${personId}`) : null,
    organisation: orgId ? await api<{ id: string; name: string }>(`/organisations/${orgId}`) : null,
  }), [personId, orgId]);
  return <Loading result={result}>{() => result.state === 'ready' && (
    <DealForm deal={null} initialPerson={result.data.person} initialOrg={result.data.organisation} />
  )}</Loading>;
}

export function EditDeal({ id }: { id: string }) {
  const [result] = useLoad(() => api<Deal>(`/deals/${id}`), [id]);
  useTitle('Edit deal');
  return <Loading result={result}>{() => result.state === 'ready' && <DealForm deal={result.data} />}</Loading>;
}

type Ref = { id: string; name: string } | null;

function DealForm({ deal, initialPerson = null, initialOrg = null }: { deal: Deal | null; initialPerson?: Ref; initialOrg?: Ref }) {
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
    navigate(`/deals/${saved.id}`, { replace: !deal });
  });
  return (
    <>
      <div class="crumbs"><Link href={deal ? `/deals/${deal.id}` : '/deals'}>← {deal ? deal.title : 'Deals'}</Link></div>
      <PageHeader title={deal ? 'Edit deal' : 'New deal'} />
      <form class="form" onSubmit={onSubmit}>
        {error && <Notice tone="error">{error}</Notice>}
        <div class="card form-card">
          <div class="form-grid">
            <Field label="What's the deal?" value={title} onValue={t(setTitle)} required placeholder="e.g. New website" />
            <Field label="Value" type="number" value={value} onValue={t(setValue)} placeholder="0" />
            <Field label="Currency" value={cur || currency} onValue={t(setCur)} hint="Three letters." />
            <label class="field" for="deal-close"><span>Expected to close</span>
              <input id="deal-close" type="date" value={close} onInput={(e) => t(setClose)(e.currentTarget.value)} /></label>
            <Select label="Owner" value={owner} onValue={t(setOwner)} options={[['', 'No one'], ...members.map((m): [string, string] => [m.id, m.name || m.email])]} />
          </div>
          <div class="form-grid">
            <div class="field"><span>Person</span>
              {person ? <span class="tag tag--big">{person.name}<button type="button" aria-label="Clear person" onClick={() => t(setPerson)(null)}>×</button></span>
                : <PersonPicker onPick={(p) => t(setPerson)({ id: p.id, name: p.name })} />}
            </div>
            <div class="field"><span>Organisation</span>
              {org ? <span class="tag tag--big">{org.name}<button type="button" aria-label="Clear organisation" onClick={() => t(setOrg)(null)}>×</button></span>
                : <OrganisationPicker onPick={(o) => t(setOrg)({ id: o.id, name: o.name })} />}
            </div>
          </div>
          <TextArea label="Notes" value={notes} onValue={t(setNotes)} rows={4} />
        </div>
        <div class="actions">
          <Button type="submit" variant="primary" busy={busy}>{deal ? 'Save changes' : 'Start deal'}</Button>
          <Button onClick={() => navigate(deal ? `/deals/${deal.id}` : '/deals')}>Cancel</Button>
        </div>
      </form>
    </>
  );
}

/** Deals on a person's or organisation's page. */
export function DealsPanel({ path, newHref }: { path: string; newHref: string }) {
  const [result] = useLoad(() => api<{ data: Deal[] }>(path), [path]);
  return (
    <section class="card">
      <h2 class="card__title">Deals</h2>
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted small">None yet.</p> : (
          <ul class="plain-list">
            {result.data.data.map((d) => (
              <li key={d.id}>
                <span><Link href={`/deals/${d.id}`}><strong>{d.title}</strong></Link><br /><span class="muted small">{d.stage?.name}</span></span>
                <span class={`small deal-value--${d.status}`}>{formatMoney(d.value, d.currency)}</span>
              </li>
            ))}
          </ul>
        )
      )}</Loading>
      <div class="add-row"><Button onClick={() => navigate(newHref)}>New deal</Button></div>
    </section>
  );
}
