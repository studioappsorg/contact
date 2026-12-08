/** Organisations: list, page and form. */

import { Pages, ServerPages, Tabs, type Tab } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { formatDay } from '../accountSettings';
import { api, apiUrl, type Address, type FieldValue, type Organisation, type OrganisationSummary, type OrgMember } from '../api';
import { ask, StepBox } from '../box';
import { FieldInputs, PersonPicker, Tags, TagInput, formatFieldValue } from '../components';
import { memberName, useDirty, useFields, useMembers, useTitle } from '../hooks';
import { Link, navigate, usePath, useQuery } from '../router';
import { TasksPanel } from '../tasks';
import { Timeline } from '../timeline';
import { Button, describe, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useDebounced, useLoad, useSubmit } from '../ui';
import { DealBox, DealsPanel } from './Deals';
import { formatAddress, History, initials } from './PersonDetail';
import { NewPersonBox } from './PersonForm';

export function Organisations({ adding = false }: { adding?: boolean }) {
  useTitle('Organisations');
  const query = useQuery();
  const members = useMembers();
  const [q, setQ] = useState(query.get('q') ?? '');
  const [order, setOrder] = useState('name');
  const tag = query.get('tag') ?? '';
  const term = useDebounced(q);
  const params = new URLSearchParams({ order });
  if (term) params.set('q', term);
  if (tag) params.set('tag', tag);
  const list = params.toString();
  return (
    <>
      <PageHeader title="Organisations" intro="The businesses and groups your people belong to."
                  actions={(
                    <>
                      <a class="btn btn--plain" href={apiUrl(`/export/organisations.csv?${list}`)} download>Export</a>
                      <Button variant="primary" onClick={() => navigate('/organisations/new')}>Add organisation</Button>
                    </>
                  )} />
      <div class="toolbar">
        <input class="search" type="search" placeholder="Search name, website or email" value={q}
               onInput={(e) => setQ(e.currentTarget.value)} aria-label="Search organisations" />
        <select value={order} onChange={(e) => setOrder(e.currentTarget.value)} aria-label="Order">
          <option value="name">By name</option>
          <option value="recent">Recently changed</option>
        </select>
      </div>
      {tag && <p class="filter-note">Tagged <span class="tag">{tag}</span> <Link href="/organisations">clear</Link></p>}
      <ServerPages<OrganisationSummary> of={list} row={41} problem={describe}
                                        load={(limit, offset) => api(`/organisations?${list}&limit=${limit}&offset=${offset}`)}
                                        empty={term || tag
                                          ? <EmptyState title="No organisations match"><p>Try a different search.</p></EmptyState>
                                          : <EmptyState title="No organisations yet"><p>Press Add organisation, or add one while you’re adding a person.</p></EmptyState>}>
        {(shown) => (
          <table class="table">
            <thead><tr><th>Name</th><th>Website</th><th>Phone</th><th>People</th><th>Owner</th><th>Changed</th></tr></thead>
            <tbody>
              {shown.map((o) => (
                <tr key={o.id} class="is-link" onClick={(e) => { if (!(e.target as Element).closest('a')) navigate(`/organisations/${o.id}`); }}>
                  <td><Link href={`/organisations/${o.id}`} class="row-link"><strong>{o.name}</strong></Link> <Tags tags={o.tags} /></td>
                  <td>{o.website && <a href={websiteUrl(o.website)} target="_blank" rel="noopener noreferrer">{o.website}</a>}</td>
                  <td>{o.phone}</td>
                  <td>{o.people}</td>
                  <td>{memberName(members, o.owner_user_id)}</td>
                  <td class="muted small">{formatDay(new Date(o.updated_at))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ServerPages>
      {adding && <OrganisationBox org={null} onClose={() => navigate('/organisations')} onSaved={(o) => navigate(`/organisations/${o.id}`, { replace: true })} />}
    </>
  );
}

export function websiteUrl(site: string): string {
  return /^https?:\/\//i.test(site) ? site : `https://${site}`;
}

export function OrganisationDetail({ id, editing = false }: { id: string; editing?: boolean }) {
  const [result, reload] = useLoad(() => api<Organisation>(`/organisations/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Organisation');
  if (result.state !== 'ready') return <Loading result={result}>{() => null}</Loading>;
  return <OrganisationView org={result.data} reload={reload} editing={editing} />;
}

function OrganisationView({ org, reload, editing }: { org: Organisation; reload: () => void; editing: boolean }) {
  const path = usePath();
  const members = useMembers();
  const fields = useFields('organisation');
  const base = `/organisations/${org.id}`;
  const [box, setBox] = useState<'deal' | 'person' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>, after: () => void = reload) => {
    setError(null);
    work().then(after).catch((e: unknown) => setError(describe(e)));
  };
  const remove = async () => {
    if (await ask(`Delete ${org.name}?`, 'Delete it', 'Its people stay in Contact.')) act(() => api(base, 'DELETE'), () => navigate('/organisations'));
  };
  const takeOut = async (p: OrgMember) => {
    if (await ask(`Take ${p.name} out of ${org.name}?`, 'Take them out', 'They stay in Contact.')) act(() => api(`${base}/people/${p.id}`, 'DELETE'));
  };
  const tabs: Tab[] = [
    [base, 'Details', () => (
      <>
        <section class="card">
            <dl class="facts facts--stack facts--grid">
              {org.addresses.map((a, i) => <div key={i}><dt>{a.label} address</dt><dd>{formatAddress(a)}</dd></div>)}
              {fields.filter((f) => org.fields[f.key] != null).map((f) => (
                <div key={f.key}><dt>{f.label}</dt><dd>{formatFieldValue(f, org.fields[f.key] ?? null)}</dd></div>
              ))}
              <div><dt>Owner</dt><dd>{memberName(members, org.owner_user_id) || '—'}</dd></div>
              <div><dt>Added</dt><dd>{formatDate(org.created_at)}</dd></div>
            </dl>
        </section>
        {org.notes && <section class="card"><h2 class="card__title">Notes</h2><p class="pre">{org.notes}</p></section>}
      </>
    )],
    [`${base}/people`, 'People', () => (
      <>
        <div class="toolbar toolbar--plain">
          <PersonPicker placeholder="Add someone to this organisation" exclude={org.people.map((p) => p.id)}
                        onPick={(p) => act(() => api(`${base}/people`, 'POST', { person_id: p.id }))} />
          <Button variant="primary" onClick={() => setBox('person')}>New person here</Button>
        </div>
        {org.people.length === 0 ? <EmptyState title="No one here yet" /> : (
          <Pages items={org.people} row={47}>
            {(shown) => (
              <table class="table">
                <thead><tr><th>Name</th><th>What they do</th><th>Email</th><th>Phone</th><th aria-label="Take out" /></tr></thead>
                <tbody>
                  {shown.map((p) => (
                    <tr key={p.id}>
                      <td><Link href={`/people/${p.id}`}><strong>{p.name}</strong></Link></td>
                      <td>{p.role || p.job_title}</td>
                      <td>{p.primary_email && <a href={`mailto:${p.primary_email}`}>{p.primary_email}</a>}</td>
                      <td>{p.primary_phone}</td>
                      <td class="table__actions"><button type="button" class="icon-btn" title="Take out of this organisation" aria-label={`Take out ${p.name}`} onClick={() => void takeOut(p)}>✕</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Pages>
        )}
      </>
    )],
    [`${base}/timeline`, 'Timeline', () => <Timeline path={`${base}/timeline`} links={{ organisation_id: org.id }} showPerson refreshKey={org.updated_at + org.people.length} />],
    [`${base}/tasks`, 'Tasks', () => <TasksPanel links={{ organisation_id: org.id }} query={`organisation_id=${org.id}`} onChange={reload} />],
    [`${base}/deals`, 'Deals', () => <DealsPanel path={`${base}/deals`} onNew={() => setBox('deal')} />],
    [`${base}/history`, 'History', () => <History path={`${base}/history`} refreshKey={org.updated_at + org.people.length} />],
  ];
  const here = { id: org.id, name: org.name };
  return (
    <>
      <div class="crumbs"><Link href="/organisations">← Organisations</Link></div>
      <header class="record-head">
        <div class="avatar avatar--org" aria-hidden="true">{initials(org.name)}</div>
        <div class="record-head__main">
          <h1>{org.name}</h1>
          <div class="record-head__reach">
            {org.website && <a href={websiteUrl(org.website)} target="_blank" rel="noopener noreferrer">{org.website}</a>}
            {org.email && <a href={`mailto:${org.email}`}>{org.email}</a>}
            {org.phone && <a href={`tel:${org.phone.replace(/\s+/g, '')}`}>{org.phone}</a>}
            <Tags tags={org.tags} href={(t) => `/organisations?tag=${encodeURIComponent(t)}`} />
          </div>
        </div>
        <div class="page-header__actions">
          <Button onClick={() => navigate(`${base}/edit`)}>Edit</Button>
          <Button variant="danger" onClick={() => void remove()}>Delete</Button>
        </div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      <Tabs label="This organisation" tabs={tabs} address={path} />
      {editing && <OrganisationBox org={org} onClose={() => navigate(base)} onSaved={() => { reload(); navigate(base); }} />}
      {box === 'person' && <NewPersonBox organisation={{ ...here, role: '' }} onClose={() => setBox(null)} />}
      {box === 'deal' && <DealBox deal={null} initialOrg={here} onClose={() => setBox(null)} onSaved={(d) => navigate(`/deals/${d.id}`)} />}
    </>
  );
}

const EMPTY_ADDRESS: Address = { label: 'work', line1: '', line2: '', city: '', region: '', postcode: '', country: '' };

function OrganisationBox({ org, onSaved, onClose }: { org: Organisation | null; onSaved: (saved: Organisation) => void; onClose: () => void }) {
  const members = useMembers();
  const fields = useFields('organisation');
  const [v, setV] = useState({
    name: org?.name ?? '', website: org?.website ?? '', phone: org?.phone ?? '', email: org?.email ?? '',
    notes: org?.notes ?? '', owner_user_id: org?.owner_user_id ?? '',
  });
  const [address, setAddress] = useState<Address>(org?.addresses[0] ?? { ...EMPTY_ADDRESS });
  const [tags, setTags] = useState<string[]>(org?.tags ?? []);
  const [fieldValues, setFieldValues] = useState<Record<string, FieldValue>>(org?.fields ?? {});
  const [touched, setTouched] = useState(false);
  useDirty(touched);
  const set = (patch: Partial<typeof v>) => { setV({ ...v, ...patch }); setTouched(true); };
  const { busy, error, onSubmit } = useSubmit(async () => {
    const hasAddress = Object.entries(address).some(([k, x]) => k !== 'label' && String(x).trim());
    const body = { ...v, owner_user_id: v.owner_user_id || null, addresses: hasAddress ? [address, ...(org?.addresses.slice(1) ?? [])] : [], tags, fields: fieldValues };
    const saved = org ? await api<Organisation>(`/organisations/${org.id}`, 'PATCH', body) : await api<Organisation>('/organisations', 'POST', body);
    setTouched(false);
    onSaved(saved);
  });
  const a = (patch: Partial<Address>) => { setAddress({ ...address, ...patch }); setTouched(true); };
  const details = () => (
    <div class="form-grid">
      <Field label="Name" value={v.name} onValue={(name) => set({ name })} required />
      <Field label="Website" value={v.website} onValue={(website) => set({ website })} placeholder="example.com" />
      <Field label="Phone" value={v.phone} onValue={(phone) => set({ phone })} />
      <Field label="Email" type="email" value={v.email} onValue={(email) => set({ email })} />
    </div>
  );
  const where = () => (
    <div class="form-grid">
      <Field label="Street" value={address.line1} onValue={(line1) => a({ line1 })} />
      <Field label="Line 2" value={address.line2} onValue={(line2) => a({ line2 })} />
      <Field label="Suburb / city" value={address.city} onValue={(city) => a({ city })} />
      <Field label="State / region" value={address.region} onValue={(region) => a({ region })} />
      <Field label="Postcode" value={address.postcode} onValue={(postcode) => a({ postcode })} />
      <Field label="Country" value={address.country} onValue={(country) => a({ country })} />
    </div>
  );
  const more = () => (
    <>
      <div class="form-grid">
        <Select label="Owner" value={v.owner_user_id} onValue={(owner_user_id) => set({ owner_user_id })}
                options={[['', 'No one'], ...members.map((m): [string, string] => [m.id, m.name || m.email])]} />
        <TagInput value={tags} onValue={(t) => { setTags(t); setTouched(true); }} />
      </div>
      <FieldInputs fields={fields} values={fieldValues} onValues={(x) => { setFieldValues(x); setTouched(true); }} />
      <TextArea label="Notes" value={v.notes} onValue={(notes) => set({ notes })} rows={4} />
    </>
  );
  return (
    <StepBox title={org ? `Edit ${org.name}` : 'Add an organisation'} action={org ? 'Save' : 'Add organisation'} isNew={!org}
             steps={[['Details', details], ['Address', where], ['More', more]]}
             dirty={touched} busy={busy} error={error} onSubmit={onSubmit} onClose={onClose} />
  );
}
