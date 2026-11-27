/** Organisations: list, page and form. */

import { useState } from 'preact/hooks';
import { api, apiUrl, type Address, type FieldValue, type Organisation, type OrganisationSummary } from '../api';
import { FieldInputs, PersonPicker, Tags, TagInput, formatFieldValue } from '../components';
import { memberName, useDirty, useFields, useMembers, useTitle } from '../hooks';
import { Link, navigate, useQuery } from '../router';
import { Button, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useDebounced, useLoad, usePaged, useSubmit } from '../ui';
import { formatAddress, History, initials } from './PersonDetail';
import { Timeline } from '../timeline';
import { TasksPanel } from '../tasks';
import { DealsPanel } from './Deals';

export function Organisations() {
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
  const list = usePaged<OrganisationSummary>(`/organisations?${params}`);
  return (
    <>
      <PageHeader title="Organisations" intro="The businesses and groups your people belong to."
                  actions={(
                    <>
                      <a class="btn btn--plain" href={apiUrl(`/export/organisations.csv?${params}`)} download>Export</a>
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
      {list.error && <Notice tone="error">{list.error}</Notice>}
      {list.state === 'loading' && <p class="muted">Loading…</p>}
      {list.state === 'ready' && list.items.length === 0 && (
        term || tag
          ? <EmptyState title="No organisations match"><p>Try a different search.</p></EmptyState>
          : <EmptyState title="No organisations yet"><p>Businesses and groups your people belong to. Add one here, or link a person to one from their page.</p></EmptyState>
      )}
      {list.items.length > 0 && (
        <table class="table">
          <thead><tr><th>Name</th><th>Website</th><th>Phone</th><th>People</th><th>Owner</th><th>Changed</th></tr></thead>
          <tbody>
            {list.items.map((o) => (
              <tr key={o.id}>
                <td><Link href={`/organisations/${o.id}`} class="row-link"><strong>{o.name}</strong></Link> <Tags tags={o.tags} /></td>
                <td>{o.website && <a href={websiteUrl(o.website)} target="_blank" rel="noopener noreferrer">{o.website}</a>}</td>
                <td>{o.phone}</td>
                <td>{o.people}</td>
                <td>{memberName(members, o.owner_user_id)}</td>
                <td class="muted small">{formatDate(o.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.hasMore && <div class="more"><Button busy={list.loadingMore} onClick={list.more}>Show more</Button></div>}
    </>
  );
}

export function websiteUrl(site: string): string {
  return /^https?:\/\//i.test(site) ? site : `https://${site}`;
}

export function OrganisationDetail({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Organisation>(`/organisations/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Organisation');
  return <Loading result={result}>{() => result.state === 'ready' && <OrganisationView org={result.data} reload={reload} />}</Loading>;
}

function OrganisationView({ org, reload }: { org: Organisation; reload: () => void }) {
  const members = useMembers();
  const fields = useFields('organisation');
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(reload).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  };
  const remove = () => {
    if (!confirm(`Delete ${org.name}? Its people stay in ClientStudio.`)) return;
    act(async () => { await api(`/organisations/${org.id}`, 'DELETE'); navigate('/organisations'); });
  };
  return (
    <>
      <div class="crumbs"><Link href="/organisations">← Organisations</Link></div>
      <header class="record-head card">
        <div class="avatar avatar--org" aria-hidden="true">{initials(org.name)}</div>
        <div class="record-head__main">
          <h1>{org.name}</h1>
          <p class="record-head__reach">
            {org.website && <a href={websiteUrl(org.website)} target="_blank" rel="noopener noreferrer">{org.website}</a>}
            {org.email && <a href={`mailto:${org.email}`}>{org.email}</a>}
            {org.phone && <a href={`tel:${org.phone.replace(/\s+/g, '')}`}>{org.phone}</a>}
          </p>
          <Tags tags={org.tags} href={(t) => `/organisations?tag=${encodeURIComponent(t)}`} />
        </div>
        <div class="page-header__actions"><Button onClick={() => navigate(`/organisations/${org.id}/edit`)}>Edit</Button></div>
      </header>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="record">
        <aside class="record__side">
          <section class="card">
            <h2 class="card__title">Details</h2>
            <dl class="facts facts--stack">
              {org.addresses.map((a, i) => <div key={i}><dt>{a.label} address</dt><dd>{formatAddress(a)}</dd></div>)}
              {fields.filter((f) => org.fields[f.key] != null).map((f) => (
                <div key={f.key}><dt>{f.label}</dt><dd>{formatFieldValue(f, org.fields[f.key] ?? null)}</dd></div>
              ))}
              <div><dt>Owner</dt><dd>{memberName(members, org.owner_user_id) || '—'}</dd></div>
              <div><dt>Added</dt><dd>{formatDate(org.created_at)}</dd></div>
            </dl>
          </section>
          <DealsPanel path={`/organisations/${org.id}/deals`} newHref={`/deals/new?organisation=${org.id}`} />
          {org.notes && <section class="card"><h2 class="card__title">Notes</h2><p class="pre">{org.notes}</p></section>}
        </aside>
        <div class="record__main">
          <section class="card">
            <h2 class="card__title">People ({org.people.length})</h2>
            {org.people.length > 0 && (
              <ul class="plain-list">
                {org.people.map((p) => (
                  <li key={p.id}>
                    <span><Link href={`/people/${p.id}`}><strong>{p.name}</strong></Link> <span class="muted small">{p.role || p.job_title}</span></span>
                    <span class="row-actions">
                      {p.primary_email && <a class="small" href={`mailto:${p.primary_email}`}>{p.primary_email}</a>}
                      <button type="button" class="icon-btn" title="Remove from organisation" aria-label={`Remove ${p.name}`}
                              onClick={() => act(() => api(`/organisations/${org.id}/people/${p.id}`, 'DELETE'))}>✕</button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <div class="add-row">
              <PersonPicker placeholder="Add someone to this organisation" exclude={org.people.map((p) => p.id)}
                            onPick={(p) => act(() => api(`/organisations/${org.id}/people`, 'POST', { person_id: p.id }))} />
              <Button onClick={() => navigate(`/people/new?organisation=${org.id}`)}>New person here</Button>
            </div>
          </section>
          <TasksPanel links={{ organisation_id: org.id }} query={`organisation_id=${org.id}`} onChange={reload} />
          <Timeline path={`/organisations/${org.id}/timeline`} links={{ organisation_id: org.id }} showPerson refreshKey={org.updated_at + org.people.length} />
          <History id={org.id} path={`/organisations/${org.id}/history`} />
          <div class="danger-zone">
            <div><strong>Delete this organisation</strong><p class="muted small">Its people stay in ClientStudio.</p></div>
            <Button variant="danger" onClick={remove}>Delete</Button>
          </div>
        </div>
      </div>
    </>
  );
}

const EMPTY_ADDRESS: Address = { label: 'work', line1: '', line2: '', city: '', region: '', postcode: '', country: '' };

export function NewOrganisation() {
  useTitle('Add organisation');
  return <OrganisationForm org={null} />;
}

export function EditOrganisation({ id }: { id: string }) {
  const [result] = useLoad(() => api<Organisation>(`/organisations/${id}`), [id]);
  useTitle(result.state === 'ready' ? `Edit ${result.data.name}` : 'Edit organisation');
  return <Loading result={result}>{() => result.state === 'ready' && <OrganisationForm org={result.data} />}</Loading>;
}

function OrganisationForm({ org }: { org: Organisation | null }) {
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
    navigate(`/organisations/${saved.id}`, { replace: !org });
  });
  const a = (patch: Partial<Address>) => { setAddress({ ...address, ...patch }); setTouched(true); };
  return (
    <>
      <div class="crumbs"><Link href={org ? `/organisations/${org.id}` : '/organisations'}>← {org ? org.name : 'Organisations'}</Link></div>
      <PageHeader title={org ? `Edit ${org.name}` : 'Add an organisation'} />
      <form class="form" onSubmit={onSubmit}>
        {error && <Notice tone="error">{error}</Notice>}
        <div class="card form-card">
          <div class="form-grid">
            <Field label="Name" value={v.name} onValue={(name) => set({ name })} required />
            <Field label="Website" value={v.website} onValue={(website) => set({ website })} placeholder="example.com" />
            <Field label="Phone" value={v.phone} onValue={(phone) => set({ phone })} />
            <Field label="Email" type="email" value={v.email} onValue={(email) => set({ email })} />
            <Select label="Owner" value={v.owner_user_id} onValue={(owner_user_id) => set({ owner_user_id })}
                    options={[['', 'No one'], ...members.map((m): [string, string] => [m.id, m.name || m.email])]} />
            <TagInput value={tags} onValue={(t) => { setTags(t); setTouched(true); }} />
          </div>
          <FieldInputs fields={fields} values={fieldValues} onValues={(x) => { setFieldValues(x); setTouched(true); }} />
        </div>
        <div class="card form-card">
          <h2>Address</h2>
          <div class="form-grid">
            <Field label="Street" value={address.line1} onValue={(line1) => a({ line1 })} />
            <Field label="Line 2" value={address.line2} onValue={(line2) => a({ line2 })} />
            <Field label="Suburb / city" value={address.city} onValue={(city) => a({ city })} />
            <Field label="State / region" value={address.region} onValue={(region) => a({ region })} />
            <Field label="Postcode" value={address.postcode} onValue={(postcode) => a({ postcode })} />
            <Field label="Country" value={address.country} onValue={(country) => a({ country })} />
          </div>
        </div>
        <div class="card form-card"><TextArea label="Notes" value={v.notes} onValue={(notes) => set({ notes })} rows={4} /></div>
        <div class="actions">
          <Button type="submit" variant="primary" busy={busy}>{org ? 'Save changes' : 'Add organisation'}</Button>
          <Button onClick={() => navigate(org ? `/organisations/${org.id}` : '/organisations')}>Cancel</Button>
        </div>
      </form>
    </>
  );
}
