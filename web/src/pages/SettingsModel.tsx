/** Settings cards for lifecycle stages, custom fields and tags. */

import { useState } from 'preact/hooks';
import { api, type CustomField, type FieldType, type Stage, type Tag } from '../api';
import { resetTags } from '../components';
import { resetModel } from '../hooks';
import { Button, Field, Loading, Notice, Select, useLoad, useSubmit } from '../ui';

const COLOURS: Array<[string, string]> = [['blue', 'Blue'], ['amber', 'Amber'], ['green', 'Green'], ['purple', 'Purple'], ['red', 'Red'], ['grey', 'Grey']];

function useAct(reload: () => void): [string | null, (work: () => Promise<unknown>) => void] {
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(() => { resetModel(); resetTags(); reload(); }).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  };
  return [error, act];
}

export function StagesCard() {
  const [result, reload] = useLoad(() => api<{ data: Stage[] }>('/stages'));
  const [error, act] = useAct(reload);
  const [name, setName] = useState('');
  const add = useSubmit(async () => {
    await api('/stages', 'POST', { name, colour: 'blue' });
    setName('');
    resetModel();
    reload();
  });
  return (
    <section class="card form-card">
      <h2>Lifecycle stages</h2>
      <p class="muted small">Where each person is with you, from first contact to past client.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        <ul class="plain-list">
          {result.data.data.map((s, i, all) => (
            <li key={s.id}>
              <span class="row-actions">
                <span class={`badge badge--stage badge--${s.colour || 'grey'}`}>{s.name}</span>
                <span class="muted small">{s.people} {s.people === 1 ? 'person' : 'people'}</span>
              </span>
              <span class="row-actions">
                <select aria-label={`Colour of ${s.name}`} value={s.colour}
                        onChange={(e) => act(() => api(`/stages/${s.id}`, 'PATCH', { colour: e.currentTarget.value }))}>
                  {COLOURS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <button type="button" class="icon-btn" disabled={i === 0} aria-label={`Move ${s.name} up`}
                        onClick={() => act(() => api(`/stages/${s.id}`, 'PATCH', { position: i - 1 }))}>↑</button>
                <button type="button" class="icon-btn" disabled={i === all.length - 1} aria-label={`Move ${s.name} down`}
                        onClick={() => act(() => api(`/stages/${s.id}`, 'PATCH', { position: i + 1 }))}>↓</button>
                <Button onClick={() => { const n = prompt('Rename stage', s.name); if (n?.trim()) act(() => api(`/stages/${s.id}`, 'PATCH', { name: n.trim() })); }}>Rename</Button>
                <Button variant="danger" onClick={() => {
                  const others = all.filter((x) => x.id !== s.id);
                  const target = s.people
                    ? prompt(`Move its ${s.people} people to which stage? (${others.map((o) => o.name).join(', ')}; blank for none)`, others[0]?.name ?? '')
                    : '';
                  if (target === null) return;
                  const moveTo = others.find((o) => o.name.toLowerCase() === target.trim().toLowerCase());
                  act(() => api(`/stages/${s.id}${moveTo ? `?move_to=${moveTo.id}` : ''}`, 'DELETE'));
                }}>Remove</Button>
              </span>
            </li>
          ))}
        </ul>
      )}</Loading>
      <form class="toolbar" onSubmit={add.onSubmit}>
        <Field label="New stage" value={name} onValue={setName} required />
        <Button type="submit" busy={add.busy}>Add stage</Button>
      </form>
      {add.error && <Notice tone="error">{add.error}</Notice>}
    </section>
  );
}

const TYPES: Array<[FieldType, string]> = [['text', 'Text'], ['number', 'Number'], ['date', 'Date'], ['choice', 'Choice'], ['yesno', 'Yes / no']];

export function FieldsCard() {
  const [result, reload] = useLoad(() => api<{ data: CustomField[] }>('/fields?archived=true'));
  const [error, act] = useAct(reload);
  const [label, setLabel] = useState('');
  const [entity, setEntity] = useState('person');
  const [type, setType] = useState<FieldType>('text');
  const [options, setOptions] = useState('');
  const add = useSubmit(async () => {
    await api('/fields', 'POST', { label, entity, type, options: type === 'choice' ? options.split(',').map((o) => o.trim()).filter(Boolean) : [] });
    setLabel(''); setOptions('');
    resetModel();
    reload();
  });
  return (
    <section class="card form-card">
      <h2>Custom fields</h2>
      <p class="muted small">Extra details you keep for people or organisations, like a birthday or an ABN.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted">None yet.</p> : (
          <ul class="plain-list">
            {result.data.data.map((f) => (
              <li key={f.id} class={f.archived ? 'is-archived' : ''}>
                <span><strong>{f.label}</strong> <span class="muted small">{f.entity === 'person' ? 'People' : 'Organisations'} · {TYPES.find((t) => t[0] === f.type)?.[1]}{f.options.length ? `: ${f.options.join(', ')}` : ''}{f.archived ? ' · archived' : ''}</span></span>
                <span class="row-actions">
                  <Button onClick={() => { const n = prompt('Rename field', f.label); if (n?.trim()) act(() => api(`/fields/${f.id}`, 'PATCH', { label: n.trim() })); }}>Rename</Button>
                  <Button onClick={() => act(() => api(`/fields/${f.id}`, 'PATCH', { archived: !f.archived }))}>{f.archived ? 'Restore' : 'Archive'}</Button>
                  <Button variant="danger" onClick={() => confirm(`Delete “${f.label}” and every value in it?`) && act(() => api(`/fields/${f.id}`, 'DELETE'))}>Delete</Button>
                </span>
              </li>
            ))}
          </ul>
        )
      )}</Loading>
      <form class="form" onSubmit={add.onSubmit}>
        <div class="form-grid">
          <Field label="New field" value={label} onValue={setLabel} required />
          <Select label="For" value={entity} onValue={setEntity} options={[['person', 'People'], ['organisation', 'Organisations']]} />
          <Select label="Type" value={type} onValue={(t) => setType(t as FieldType)} options={TYPES} />
          {type === 'choice' && <Field label="Choices" value={options} onValue={setOptions} hint="Separated by commas." />}
        </div>
        {add.error && <Notice tone="error">{add.error}</Notice>}
        <div><Button type="submit" busy={add.busy}>Add field</Button></div>
      </form>
    </section>
  );
}

export function TagsCard() {
  const [result, reload] = useLoad(() => api<{ data: Tag[] }>('/tags'));
  const [error, act] = useAct(reload);
  return (
    <section class="card form-card">
      <h2>Tags</h2>
      <p class="muted small">Tags are made as you use them. Rename one onto another to merge them.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted">No tags yet.</p> : (
          <ul class="plain-list">
            {result.data.data.map((t) => (
              <li key={t.id}>
                <span><span class="tag">{t.name}</span> <span class="muted small">{t.people} people · {t.organisations} organisations</span></span>
                <span class="row-actions">
                  <Button onClick={() => { const n = prompt('Rename tag', t.name); if (n?.trim()) act(() => api(`/tags/${t.id}`, 'PATCH', { name: n.trim() })); }}>Rename</Button>
                  <Button variant="danger" onClick={() => confirm(`Remove the tag “${t.name}” from everyone?`) && act(() => api(`/tags/${t.id}`, 'DELETE'))}>Delete</Button>
                </span>
              </li>
            ))}
          </ul>
        )
      )}</Loading>
    </section>
  );
}
