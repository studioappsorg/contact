/** Adding or changing a person: names, emails, phones, addresses, owner and notes. */

import { useState } from 'preact/hooks';
import { api, type Address, type EmailEntry, type FieldValue, type OrgRef, type Organisation, type Person, type PhoneEntry } from '../api';
import { FieldInputs, OrganisationPicker, TagInput } from '../components';
import { useDirty, useFields, useMembers, useStages, useTitle } from '../hooks';
import { Link, navigate, useQuery } from '../router';
import { useSession } from '../session';
import { Button, Field, Loading, Notice, PageHeader, Select, TextArea, useLoad, useSubmit } from '../ui';

const EMPTY_ADDRESS: Address = { label: 'work', line1: '', line2: '', city: '', region: '', postcode: '', country: '' };

export function NewPerson() {
  useTitle('Add person');
  const orgId = useQuery().get('organisation');
  const [result] = useLoad(() => (orgId ? api<Organisation>(`/organisations/${orgId}`) : Promise.resolve(null)), [orgId]);
  return <Loading result={result}>{() => result.state === 'ready' && (
    <PersonForm person={null} initialOrgs={result.data ? [{ id: result.data.id, name: result.data.name, role: '' }] : []} />
  )}</Loading>;
}

export function EditPerson({ id }: { id: string }) {
  const [result] = useLoad(() => api<Person>(`/people/${id}`), [id]);
  useTitle(result.state === 'ready' ? `Edit ${result.data.name}` : 'Edit person');
  return <Loading result={result}>{() => result.state === 'ready' && <PersonForm person={result.data} />}</Loading>;
}

function PersonForm({ person, initialOrgs = [] }: { person: Person | null; initialOrgs?: OrgRef[] }) {
  const { session } = useSession();
  const members = useMembers();
  const [first, setFirst] = useState(person?.first_name ?? '');
  const [last, setLast] = useState(person?.last_name ?? '');
  const [display, setDisplay] = useState(person?.display_name ?? '');
  const [job, setJob] = useState(person?.job_title ?? '');
  const [timezone, setTimezone] = useState(person?.timezone ?? '');
  const [notes, setNotes] = useState(person?.notes ?? '');
  const [owner, setOwner] = useState(person ? person.owner_user_id ?? '' : session.user.id);
  const [emails, setEmails] = useState<EmailEntry[]>(person?.emails.length ? person.emails : [{ email: '', label: 'work', is_primary: true }]);
  const [phones, setPhones] = useState<PhoneEntry[]>(person?.phones.length ? person.phones : [{ phone: '', label: 'mobile', is_primary: true }]);
  const [addresses, setAddresses] = useState<Address[]>(person?.addresses ?? []);
  const [stageId, setStageId] = useState(person?.stage?.id ?? '');
  const [tags, setTags] = useState<string[]>(person?.tags ?? []);
  const [fieldValues, setFieldValues] = useState<Record<string, FieldValue>>(person?.fields ?? {});
  const [orgs, setOrgs] = useState<OrgRef[]>(person?.organisations ?? initialOrgs);
  const stages = useStages();
  const fields = useFields('person');
  const [touched, setTouched] = useState(false);
  useDirty(touched);
  const mark = <T,>(set: (v: T) => void) => (v: T) => { set(v); setTouched(true); };

  const { busy, error, onSubmit } = useSubmit(async () => {
    const body = {
      first_name: first, last_name: last, display_name: display, job_title: job, timezone, notes,
      owner_user_id: owner || null,
      emails: emails.filter((e) => e.email.trim()),
      phones: phones.filter((p) => p.phone.trim()),
      addresses: addresses.filter((a) => Object.entries(a).some(([k, v]) => k !== 'label' && String(v).trim())),
      stage_id: stageId || null,
      tags,
      fields: fieldValues,
      organisations: orgs.map((o) => ({ organisation_id: o.id, role: o.role })),
    };
    const saved = person
      ? await api<Person>(`/people/${person.id}`, 'PATCH', body)
      : await api<Person>('/people', 'POST', body);
    setTouched(false);
    navigate(`/people/${saved.id}`, { replace: !person });
  });

  return (
    <>
      <div class="crumbs"><Link href={person ? `/people/${person.id}` : '/people'}>← {person ? person.name : 'People'}</Link></div>
      <PageHeader title={person ? `Edit ${person.name}` : 'Add a person'} />
      <form class="form person-form" onSubmit={onSubmit}>
        {error && <Notice tone="error">{error}</Notice>}
        <div class="card form-card">
          <h2>Name</h2>
          <div class="form-grid">
            <Field label="First name" value={first} onValue={mark(setFirst)} autoComplete="off" />
            <Field label="Last name" value={last} onValue={mark(setLast)} autoComplete="off" />
            <Field label="Call them" value={display} onValue={mark(setDisplay)} hint="Optional: how their name shows (e.g. a nickname)." />
            <Field label="Job title" value={job} onValue={mark(setJob)} />
          </div>
        </div>

        <div class="card form-card">
          <h2>Organisations</h2>
          {orgs.map((o, i) => (
            <div class="repeat__row" key={o.id}>
              <strong class="repeat__name">{o.name}</strong>
              <input value={o.role} placeholder="Role, e.g. Director" aria-label={`Role at ${o.name}`}
                     onInput={(e) => mark(setOrgs)(replace(orgs, i, { ...o, role: e.currentTarget.value }))} />
              <button type="button" class="icon-btn" aria-label={`Remove ${o.name}`} title="Remove"
                      onClick={() => mark(setOrgs)(orgs.filter((_, j) => j !== i))}>✕</button>
            </div>
          ))}
          <OrganisationPicker exclude={orgs.map((o) => o.id)}
                              onPick={(o) => mark(setOrgs)([...orgs, { id: o.id, name: o.name, role: '' }])}
                              onCreate={(name) => void api<Organisation>('/organisations', 'POST', { name })
                                .then((o) => mark(setOrgs)([...orgs, { id: o.id, name: o.name, role: '' }]))} />
        </div>

        <div class="card form-card">
          <h2>Email and phone</h2>
          <Repeat items={emails} onItems={mark(setEmails)} blank={{ email: '', label: 'work', is_primary: false }} addLabel="Add email"
                  render={(e, set) => (
                    <>
                      <input type="email" value={e.email} placeholder="name@example.com" aria-label="Email"
                             onInput={(ev) => set({ ...e, email: ev.currentTarget.value })} />
                      <LabelPicker value={e.label} options={['work', 'home', 'other']} onValue={(label) => set({ ...e, label })} />
                    </>
                  )} />
          <Repeat items={phones} onItems={mark(setPhones)} blank={{ phone: '', label: 'mobile', is_primary: false }} addLabel="Add phone"
                  render={(p, set) => (
                    <>
                      <input type="tel" value={p.phone} placeholder="0400 000 000" aria-label="Phone"
                             onInput={(ev) => set({ ...p, phone: ev.currentTarget.value })} />
                      <LabelPicker value={p.label} options={['mobile', 'work', 'home', 'other']} onValue={(label) => set({ ...p, label })} />
                    </>
                  )} />
          <p class="hint">The first of each is used by default. Use ↑ to make another one first.</p>
        </div>

        <div class="card form-card">
          <h2>Addresses</h2>
          {addresses.map((a, i) => (
            <div class="inset" key={i}>
              <div class="form-grid">
                <Field label="Street" value={a.line1} onValue={(v) => mark(setAddresses)(replace(addresses, i, { ...a, line1: v }))} />
                <Field label="Line 2" value={a.line2} onValue={(v) => mark(setAddresses)(replace(addresses, i, { ...a, line2: v }))} />
                <Field label="Suburb / city" value={a.city} onValue={(v) => mark(setAddresses)(replace(addresses, i, { ...a, city: v }))} />
                <Field label="State / region" value={a.region} onValue={(v) => mark(setAddresses)(replace(addresses, i, { ...a, region: v }))} />
                <Field label="Postcode" value={a.postcode} onValue={(v) => mark(setAddresses)(replace(addresses, i, { ...a, postcode: v }))} />
                <Field label="Country" value={a.country} onValue={(v) => mark(setAddresses)(replace(addresses, i, { ...a, country: v }))} />
              </div>
              <div class="actions">
                <LabelPicker value={a.label} options={['work', 'home', 'postal', 'other']}
                             onValue={(label) => mark(setAddresses)(replace(addresses, i, { ...a, label }))} />
                <Button variant="danger" onClick={() => mark(setAddresses)(addresses.filter((_, j) => j !== i))}>Remove address</Button>
              </div>
            </div>
          ))}
          <div><Button onClick={() => mark(setAddresses)([...addresses, { ...EMPTY_ADDRESS }])}>Add address</Button></div>
        </div>

        <div class="card form-card">
          <h2>More</h2>
          <div class="form-grid">
            <Select label="Stage" value={stageId} onValue={mark(setStageId)}
                    options={[['', 'No stage'], ...stages.map((s): [string, string] => [s.id, s.name])]} />
            <TagInput value={tags} onValue={mark(setTags)} />
            <Select label="Owner" value={owner} onValue={mark(setOwner)} hint="Who looks after this person."
                    options={[['', 'No one'], ...members.map((m): [string, string] => [m.id, m.name || m.email])]} />
            <Field label="Time zone" value={timezone} onValue={mark(setTimezone)} placeholder="e.g. Australia/Perth"
                   hint="Blank uses the account's time zone." />
          </div>
          <FieldInputs fields={fields} values={fieldValues} onValues={mark(setFieldValues)} />
          <TextArea label="Background" value={notes} onValue={mark(setNotes)} rows={4}
                    hint="Lasting things worth knowing. Log calls, meetings and day-to-day notes on their timeline." />
        </div>

        <div class="actions">
          <Button type="submit" variant="primary" busy={busy}>{person ? 'Save changes' : 'Add person'}</Button>
          <Button onClick={() => navigate(person ? `/people/${person.id}` : '/people')}>Cancel</Button>
        </div>
      </form>
    </>
  );
}

function replace<T>(items: T[], index: number, item: T): T[] {
  return items.map((existing, i) => (i === index ? item : existing));
}

function LabelPicker({ value, options, onValue }: { value: string; options: string[]; onValue: (v: string) => void }) {
  const all = options.includes(value) ? options : [value, ...options];
  return (
    <select class="label-picker" value={value} onChange={(e) => onValue(e.currentTarget.value)} aria-label="Label">
      {all.map((o) => <option key={o} value={o}>{o}</option>)}
    </select>
  );
}

/** A list of rows (emails, phones): add, remove, and move one to the top to make it primary. */
function Repeat<T extends { is_primary: boolean }>({ items, onItems, blank, addLabel, render }: {
  items: T[]; onItems: (items: T[]) => void; blank: T; addLabel: string;
  render: (item: T, set: (item: T) => void) => preact.ComponentChildren;
}) {
  const withPrimary = (list: T[]) => list.map((item, i) => ({ ...item, is_primary: i === 0 }));
  return (
    <div class="repeat">
      {items.map((item, i) => (
        <div class="repeat__row" key={i}>
          {render(item, (next) => onItems(replace(items, i, next)))}
          {i === 0
            ? <span class="badge" title="Used by default">Primary</span>
            : <button type="button" class="icon-btn" title="Make primary" aria-label="Make primary"
                      onClick={() => onItems(withPrimary([item, ...items.filter((_, j) => j !== i)]))}>↑</button>}
          <button type="button" class="icon-btn" title="Remove" aria-label="Remove"
                  onClick={() => onItems(withPrimary(items.filter((_, j) => j !== i)))}>✕</button>
        </div>
      ))}
      <div><Button onClick={() => onItems(withPrimary([...items, blank]))}>{addLabel}</Button></div>
    </div>
  );
}
