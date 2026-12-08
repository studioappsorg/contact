/** People: everyone, importing them, and people who look the same. */

import { ServerPages, Tabs, type Tab } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { all, api, apiUrl, type FilterDefinition, type PersonSummary, type SavedFilter, type Sequence } from '../api';
import { ask, askFor, FormBox } from '../box';
import { StageBadge, Tags } from '../components';
import { FilterBox, saveFilter } from '../filters';
import { memberName, useMembers, useStages, useTitle } from '../hooks';
import { Link, navigate, usePath, useQuery } from '../router';
import { useSession } from '../session';
import { Button, count, describe, EmptyState, Loading, Notice, PageHeader, Select, useDebounced, useLoad, useSubmit } from '../ui';
import { Duplicates } from './Duplicates';
import { ImportPeople } from './Import';
import { NewPersonBox } from './PersonForm';

export const CONSENT_FILTERS: Array<[string, string]> = [
  ['', 'Any permission'],
  ['can_email', 'Can be emailed'],
  ['granted', 'Marketing: yes'],
  ['withdrawn', 'Marketing: withdrawn'],
  ['do_not_email', 'Do not email'],
  ['do_not_contact', 'Do not contact'],
];

const NO_RULES: FilterDefinition = { match: 'all', rules: [] };

export function People({ adding = false }: { adding?: boolean }) {
  const path = usePath();
  const query = useQuery();
  useTitle(path === '/people/import' ? 'Import people' : path === '/people/duplicates' ? 'Duplicates' : 'People');
  const { session } = useSession();
  const members = useMembers();
  const team = members.length > 1;
  const stages = useStages();
  const [q, setQ] = useState(query.get('q') ?? '');
  const [owner, setOwner] = useState(query.get('owner') ?? '');
  const [order, setOrder] = useState(query.get('order') ?? 'name');
  const [stage, setStage] = useState(query.get('stage') ?? '');
  const [tag, setTag] = useState(query.get('tag') ?? '');
  const [consent, setConsent] = useState(query.get('consent') ?? '');
  const organisation = path === '/people' ? query.get('organisation') ?? '' : '';
  const [rules, setRules] = useState<FilterDefinition>(NO_RULES);
  const [building, setBuilding] = useState(false);
  const [bulk, setBulk] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [activeFilter, setActiveFilter] = useState<string | null>(null);
  const [saved, reloadSaved] = useLoad(() => api<{ data: SavedFilter[] }>('/filters'));
  // Coming back from importing or merging, or from a search at the top: read the list again.
  const [again, setAgain] = useState(0);
  const address = path === '/people' ? query.toString() : null;
  useEffect(() => {
    if (address === null) return;
    if (query.has('q')) setQ(query.get('q')!);
    if (query.has('tag')) setTag(query.get('tag')!);
    if (query.has('order')) setOrder(query.get('order')!);
    setAgain((n) => n + 1);
  }, [address]);
  const term = useDebounced(q);
  const params = new URLSearchParams({ order });
  if (term) params.set('q', term);
  if (owner) params.set('owner', owner === 'me' ? session.user.id : owner);
  if (stage) params.set('stage', stage);
  if (tag) params.set('tag', tag);
  if (consent) params.set('consent', consent);
  if (organisation) params.set('organisation', organisation);
  if (rules.rules.length) params.set('rules', JSON.stringify(rules));
  const list = params.toString();
  const filtered = Boolean(term || owner || stage || tag || consent || organisation || rules.rules.length);
  const applySaved = (f: SavedFilter) => {
    if (activeFilter === f.id) { setActiveFilter(null); setRules(NO_RULES); return; }
    setActiveFilter(f.id); setRules(f.definition); setQ(f.q); if (f.order) setOrder(f.order);
  };
  const removeSaved = async (f: SavedFilter) => {
    if (!(await ask(`Delete the saved filter “${f.name}”?`, 'Delete it', 'The people in it stay.'))) return;
    try {
      await api(`/filters/${f.id}`, 'DELETE');
      if (activeFilter === f.id) { setActiveFilter(null); setRules(NO_RULES); }
      reloadSaved();
    } catch (e) {
      setProblem(describe(e));
    }
  };
  const save = async (d: FilterDefinition) => {
    const name = await askFor({ title: 'Save this filter', label: 'Name it', yes: 'Save filter', value: 'My filter' });
    if (!name) return;
    try {
      const f = await saveFilter(name, d, term, order);
      reloadSaved(); setRules(d); setActiveFilter(f.id);
    } catch (e) {
      setProblem(describe(e));
    }
    setBuilding(false);
  };

  const everyone = () => (
    <>
      {problem && <Notice tone="error">{problem}</Notice>}
      <div class="list-top">
        <div class="toolbar">
          <input class="search" type="search" placeholder="Search name, email or phone" value={q}
                 onInput={(e) => setQ(e.currentTarget.value)} aria-label="Search people" />
          <select value={stage} onChange={(e) => setStage(e.currentTarget.value)} aria-label="Stage">
            <option value="">Any stage</option>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            <option value="none">No stage</option>
          </select>
          <select value={owner} onChange={(e) => setOwner(e.currentTarget.value)} aria-label="Owner">
            <option value="">Everyone’s</option>
            <option value="me">Mine</option>
            <option value="none">No owner</option>
            {members.filter((m) => m.id !== session.user.id).map((m) => <option key={m.id} value={m.id}>{m.name || m.email}</option>)}
          </select>
          <select value={consent} onChange={(e) => setConsent(e.currentTarget.value)} aria-label="Permission">
            {CONSENT_FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <select value={order} onChange={(e) => setOrder(e.currentTarget.value)} aria-label="Order">
            <option value="name">By name</option>
            <option value="recent">Recently changed</option>
            <option value="created">Newest first</option>
            <option value="last_activity">Longest since contact</option>
          </select>
          <Button onClick={() => setBuilding(true)}>{rules.rules.length ? `Filter (${rules.rules.length})` : 'Filter'}</Button>
        </div>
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
        {(tag || organisation) && (
          <p class="filter-note">
            {tag && <>Tagged <span class="tag">{tag}</span> <button type="button" class="link-btn" onClick={() => setTag('')}>clear</button></>}
            {organisation && <> In one organisation <Link href="/people">clear</Link></>}
          </p>
        )}
      </div>
      <ServerPages<PersonSummary> of={list} again={again} row={55} problem={describe}
                                  load={(limit, offset) => api(`/people?${list}&limit=${limit}&offset=${offset}`)}
                                  empty={filtered
                                    ? <EmptyState title="No one matches"><p>Try a different search or filter.</p></EmptyState>
                                    : <EmptyState title="No people yet"><p>Press Add person, or choose Import to bring everyone in from a spreadsheet.</p></EmptyState>}>
        {(shown) => (
          <table class="table people-table">
            <thead>
              <tr><th>Name</th><th>Organisation</th><th>Email</th><th>Phone</th><th>Stage</th>{team && <th>Owner</th>}</tr>
            </thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id} class="is-link" onClick={(e) => { if (!(e.target as Element).closest('a')) navigate(`/people/${p.id}`); }}>
                  <td>
                    <Link href={`/people/${p.id}`} class="row-link"><strong>{p.name}</strong></Link>
                    {p.do_not_contact && <span class="badge badge--danger" title="Do not contact">DNC</span>}
                    {(p.job_title || p.tags.length > 0) && <div class="sub-line"><span class="muted small">{p.job_title}</span> <Tags tags={p.tags} /></div>}
                  </td>
                  <td>{p.organisation && <Link href={`/organisations/${p.organisation.id}`}>{p.organisation.name}</Link>}</td>
                  <td>{p.primary_email ?? ''}</td>
                  <td>{p.primary_phone ?? ''}</td>
                  <td><StageBadge stage={p.stage} /></td>
                  {team && <td>{memberName(members, p.owner_user_id)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ServerPages>
    </>
  );
  const tabs: Tab[] = [
    ['/people', 'Everyone', everyone],
    ['/people/import', 'Import', () => <ImportPeople />],
    ['/people/duplicates', 'Duplicates', () => <Duplicates />],
  ];
  return (
    <>
      <PageHeader title="People" intro="Everyone you deal with."
                  actions={(
                    <>
                      <a class="btn btn--plain" href={apiUrl(`/export/people.csv?${list}`)} download>Export</a>
                      <Button onClick={() => setBulk(true)}>Add to sequence</Button>
                      <Button variant="primary" onClick={() => navigate('/people/new')}>Add person</Button>
                    </>
                  )} />
      <Tabs label="People" tabs={tabs} address={path} />
      {adding && <NewPersonBox onClose={() => navigate('/people')} />}
      {building && <FilterBox value={rules} onClose={() => setBuilding(false)} onSave={(d) => void save(d)}
                              onApply={(d) => { setRules(d); setActiveFilter(null); setBuilding(false); }} />}
      {bulk && <BulkSequence list={list} onClose={() => setBulk(false)} />}
    </>
  );
}

/** Put everyone in the current list into a sequence. */
function BulkSequence({ list, onClose }: { list: string; onClose: () => void }) {
  const [result] = useLoad(async () => {
    const [seqs, people] = await Promise.all([api<{ data: Sequence[] }>('/sequences'), all<PersonSummary>(`/people?${list}`)]);
    return { sequences: seqs.data.filter((s) => s.status === 'active'), people };
  });
  const ready = result.state === 'ready' ? result.data : null;
  const [choice, setChoice] = useState('');
  const chosen = choice || ready?.sequences[0]?.id || '';
  const [done, setDone] = useState<string | null>(null);
  const { busy, error, onSubmit } = useSubmit(async () => {
    if (done) return onClose();
    const r = await api<{ enrolled: unknown[]; skipped: unknown[] }>('/enrolments', 'POST', { sequence_id: chosen, person_ids: ready!.people.map((p) => p.id) });
    setDone(`${r.enrolled.length} added${r.skipped.length ? `, ${r.skipped.length} left out (already in it, or can’t be emailed)` : ''}.`);
  });
  const nobody = !ready?.people.length || !ready.sequences.length;
  return (
    <FormBox title="Add to a sequence" action={done ? 'Done' : 'Add them'} busy={busy} error={error} disabled={nobody} onSubmit={onSubmit} onClose={onClose} close={done ? 'Close' : 'Cancel'}>
      <Loading result={result}>{() => ready && (done ? <Notice tone="success">{done}</Notice> : !ready.sequences.length ? (
        <p>You have no active sequences yet. <Link href="/sequences">Make one first</Link>.</p>
      ) : (
        <>
          <p>This adds <strong>{count(ready.people.length, 'person', 'people')}</strong>: everyone in the list as you have it now. To choose fewer, search or filter first.</p>
          <Select label="Sequence" value={chosen} onValue={setChoice} options={ready.sequences.map((s) => [s.id, s.name])} />
        </>
      ))}</Loading>
    </FormBox>
  );
}
