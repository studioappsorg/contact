import { useState } from 'preact/hooks';
import { all, api, apiUrl, type Sequence, type FilterDefinition, type PersonSummary, type SavedFilter } from '../api';
import { FilterBuilder, saveFilter } from '../filters';
import { StageBadge, Tags } from '../components';
import { memberName, useMembers, useStages, useTitle } from '../hooks';
import { Link, navigate, useQuery } from '../router';
import { useSession } from '../session';
import { Button, EmptyState, formatDate, Notice, PageHeader, useDebounced, useLoad, usePaged } from '../ui';

export const CONSENT_FILTERS: Array<[string, string]> = [
  ['', 'Any consent'],
  ['can_email', 'Can be emailed'],
  ['granted', 'Marketing: yes'],
  ['withdrawn', 'Marketing: withdrawn'],
  ['do_not_email', 'Do not email'],
  ['do_not_contact', 'Do not contact'],
];

export function People() {
  useTitle('People');
  const query = useQuery();
  const { session } = useSession();
  const members = useMembers();
  const stages = useStages();
  const [q, setQ] = useState(query.get('q') ?? '');
  const [owner, setOwner] = useState(query.get('owner') ?? '');
  const [order, setOrder] = useState(query.get('order') ?? 'name');
  const [stage, setStage] = useState(query.get('stage') ?? '');
  const [tag, setTag] = useState(query.get('tag') ?? '');
  const [consent, setConsent] = useState(query.get('consent') ?? '');
  const organisation = query.get('organisation') ?? '';
  const [rules, setRules] = useState<FilterDefinition>({ match: 'all', rules: [] });
  const [building, setBuilding] = useState(false);
  const [activeFilter, setActiveFilter] = useState<string | null>(null);
  const [saved, reloadSaved] = useLoad(() => api<{ data: SavedFilter[] }>('/filters'));
  const term = useDebounced(q);
  const params = new URLSearchParams({ order });
  if (term) params.set('q', term);
  if (owner) params.set('owner', owner === 'me' ? session.user.id : owner);
  if (stage) params.set('stage', stage);
  if (tag) params.set('tag', tag);
  if (consent) params.set('consent', consent);
  if (organisation) params.set('organisation', organisation);
  if (rules.rules.length) params.set('rules', JSON.stringify(rules));
  const list = usePaged<PersonSummary>(`/people?${params}`);
  const filtered = Boolean(term || owner || stage || tag || consent || organisation || rules.rules.length);
  const applySaved = (f: SavedFilter) => {
    if (activeFilter === f.id) { setActiveFilter(null); setRules({ match: 'all', rules: [] }); return; }
    setActiveFilter(f.id); setRules(f.definition); setQ(f.q); if (f.order) setOrder(f.order); setBuilding(false);
  };
  const removeSaved = async (f: SavedFilter) => {
    if (!confirm(`Delete the saved filter “${f.name}”?`)) return;
    await api(`/filters/${f.id}`, 'DELETE');
    if (activeFilter === f.id) { setActiveFilter(null); setRules({ match: 'all', rules: [] }); }
    reloadSaved();
  };

  return (
    <>
      <PageHeader title="People" intro="Everyone you deal with: leads, clients and contacts."
                  actions={(
                    <>
                      <Button onClick={() => navigate('/people/import')}>Import</Button>
                      <a class="btn btn--plain" href={apiUrl(`/export/people.csv?${params}`)} download>Export</a>
                      <Button onClick={() => navigate('/people/duplicates')}>Duplicates</Button>
                      <BulkSequence params={params} />
                      <Button variant="primary" onClick={() => navigate('/people/new')}>Add person</Button>
                    </>
                  )} />
      {saved.state === 'ready' && saved.data.data.length > 0 && (
        <div class="chips saved-filters" aria-label="Saved filters">
          {saved.data.data.map((f) => (
            <span key={f.id} class={`chip chip--saved${activeFilter === f.id ? ' is-active' : ''}`}>
              <button type="button" onClick={() => applySaved(f)}>{f.name}</button>
              <button type="button" class="chip__x" aria-label={`Delete ${f.name}`} onClick={() => void removeSaved(f)}>×</button>
            </span>
          ))}
        </div>
      )}
      <div class="toolbar">
        <input class="search" type="search" placeholder="Search name, email, phone or job title" value={q}
               onInput={(e) => setQ(e.currentTarget.value)} aria-label="Search people" />
        <select value={stage} onChange={(e) => setStage(e.currentTarget.value)} aria-label="Stage">
          <option value="">Any stage</option>
          {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          <option value="none">No stage</option>
        </select>
        <select value={owner} onChange={(e) => setOwner(e.currentTarget.value)} aria-label="Owner">
          <option value="">Everyone's</option>
          <option value="me">Mine</option>
          <option value="none">No owner</option>
          {members.filter((m) => m.id !== session.user.id).map((m) => <option key={m.id} value={m.id}>{m.name || m.email}</option>)}
        </select>
        <select value={consent} onChange={(e) => setConsent(e.currentTarget.value)} aria-label="Consent">
          {CONSENT_FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select value={order} onChange={(e) => setOrder(e.currentTarget.value)} aria-label="Order">
          <option value="name">By name</option>
          <option value="recent">Recently changed</option>
          <option value="created">Newest first</option>
          <option value="last_activity">Longest since contact</option>
        </select>
        <Button onClick={() => setBuilding(!building)}>{rules.rules.length ? `Filter (${rules.rules.length})` : 'Filter…'}</Button>
      </div>
      {building && (
        <FilterBuilder value={rules} onApply={(d) => { setRules(d); setActiveFilter(null); }}
                       onSave={(d) => {
                         const name = prompt('Name this filter', 'My filter');
                         if (!name?.trim()) return;
                         void saveFilter(name.trim(), d, term, order).then((f) => { reloadSaved(); setRules(d); setActiveFilter(f.id); setBuilding(false); });
                       }} />
      )}
      {(tag || organisation) && (
        <p class="filter-note">
          {tag && <>Tagged <span class="tag">{tag}</span> <button type="button" class="link-btn" onClick={() => setTag('')}>clear</button></>}
          {organisation && <> In one organisation <Link href="/people">clear</Link></>}
        </p>
      )}
      {list.error && <Notice tone="error">{list.error}</Notice>}
      {list.state === 'loading' && <p class="muted">Loading…</p>}
      {list.state === 'ready' && list.items.length === 0 && (
        filtered
          ? <EmptyState title="No one matches"><p>Try a different search or filter.</p></EmptyState>
          : (
            <EmptyState title="No people yet">
              <p>Add the first person you deal with, or bring everyone in from a spreadsheet.</p>
              <p class="row-actions empty__actions"><Link class="btn btn--primary" href="/people/new">Add person</Link> <Link class="btn" href="/people/import">Import a spreadsheet</Link></p>
            </EmptyState>
          )
      )}
      {list.items.length > 0 && (
        <table class="table">
          <thead>
            <tr><th>Name</th><th>Organisation</th><th>Email</th><th>Phone</th><th>Stage</th><th>Owner</th><th>Changed</th></tr>
          </thead>
          <tbody>
            {list.items.map((p) => (
              <tr key={p.id}>
                <td>
                  <Link href={`/people/${p.id}`} class="row-link"><strong>{p.name}</strong></Link>
                  {p.do_not_contact && <span class="badge badge--danger" title="Do not contact">DNC</span>}
                  {p.job_title && <div class="muted small">{p.job_title}</div>}
                  <Tags tags={p.tags} />
                </td>
                <td>{p.organisation && <Link href={`/organisations/${p.organisation.id}`}>{p.organisation.name}</Link>}</td>
                <td>{p.primary_email ?? ''}</td>
                <td>{p.primary_phone ?? ''}</td>
                <td><StageBadge stage={p.stage} /></td>
                <td>{memberName(members, p.owner_user_id)}</td>
                <td class="muted small">{formatDate(p.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.hasMore && <div class="more"><Button busy={list.loadingMore} onClick={list.more}>Show more</Button></div>}
    </>
  );
}

/** Put everyone in the current list into a sequence. */
function BulkSequence({ params }: { params: URLSearchParams }) {
  const [open, setOpen] = useState(false);
  const [seqs, setSeqs] = useState<Sequence[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const start = async () => {
    setOpen(!open);
    setMessage(null);
    if (!seqs.length) setSeqs((await api<{ data: Sequence[] }>('/sequences')).data.filter((s) => s.status === 'active'));
  };
  const add = async (seq: Sequence) => {
    const everyone = await all<PersonSummary>(`/people?${params}`);
    if (!confirm(`Add ${everyone.length} ${everyone.length === 1 ? 'person' : 'people'} to “${seq.name}”?`)) return;
    try {
      const r = await api<{ enrolled: unknown[]; skipped: unknown[] }>('/enrolments', 'POST', { sequence_id: seq.id, person_ids: everyone.map((p) => p.id) });
      setMessage(`${r.enrolled.length} added${r.skipped.length ? `, ${r.skipped.length} left out (already in it, or can't be emailed)` : ''}.`);
    } catch (e) {
      setMessage(e instanceof Error ? (e as { summary?: string }).summary ?? e.message : String(e));
    }
  };
  return (
    <span class="bulk">
      <Button onClick={() => void start()}>Add to sequence…</Button>
      {open && (
        <div class="picker__menu bulk__menu">
          {message ? <p class="small picker__empty">{message}</p> : seqs.length === 0 ? <p class="muted small picker__empty">No active sequences.</p> : seqs.map((s) => (
            <button key={s.id} type="button" class="picker__item" onClick={() => void add(s)}>{s.name}</button>
          ))}
        </div>
      )}
    </span>
  );
}
