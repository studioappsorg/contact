/** Settings cards for lifecycle stages, custom fields and tags. */

import { Pages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type CustomField, type FieldType, type Stage, type Tag } from '../api';
import { ask, askFor, FormBox } from '../box';
import { resetTags } from '../components';
import { resetModel } from '../hooks';
import { Button, describe, Field, Loading, Notice, Select, useLoad, useSubmit } from '../ui';

const COLOURS: Array<[string, string]> = [['blue', 'Blue'], ['amber', 'Amber'], ['green', 'Green'], ['purple', 'Purple'], ['red', 'Red'], ['grey', 'Grey']];

function useAct(reload: () => void): [string | null, (work: () => Promise<unknown>) => void] {
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(() => { resetModel(); resetTags(); reload(); }).catch((e: unknown) => setError(describe(e)));
  };
  return [error, act];
}

export function StagesCard() {
  const [result, reload] = useLoad(() => api<{ data: Stage[] }>('/stages'));
  const [error, act] = useAct(reload);
  const rename = async (s: Stage) => {
    const name = await askFor({ title: 'Rename stage', label: 'Name', yes: 'Rename', value: s.name });
    if (name) act(() => api(`/stages/${s.id}`, 'PATCH', { name }));
  };
  const add = async () => {
    const name = await askFor({ title: 'Add a stage', label: 'Name', yes: 'Add stage' });
    if (name) act(() => api('/stages', 'POST', { name, colour: 'blue' }));
  };
  const remove = async (s: Stage, others: Stage[]) => {
    const people = `${s.people} ${s.people === 1 ? 'person' : 'people'}`;
    const target = s.people
      ? await askFor({ title: `Remove “${s.name}”`, intro: `${people} will move to another stage.`, label: 'Move them to', yes: 'Remove stage', options: [...others.map((o): [string, string] => [o.id, o.name]), ['', 'No stage']] })
      : (await ask(`Remove “${s.name}”?`, 'Remove it')) ? '' : null;
    if (target !== null) act(() => api(`/stages/${s.id}${target ? `?move_to=${target}` : ''}`, 'DELETE'));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>People’s stages</h2><Button variant="primary" onClick={() => void add()}>Add stage</Button></div>
      <p class="muted small">Where each person is with you, from first contact to past client.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        <Pages items={result.data.data} row={54} head={20}>{(shown) => <ul class="plain-list">
          {shown.map((s) => [s, result.data.data.indexOf(s), result.data.data] as const).map(([s, i, all]) => (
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
                <Button onClick={() => void rename(s)}>Rename</Button>
                <Button variant="danger" onClick={() => void remove(s, all.filter((x) => x.id !== s.id))}>Remove</Button>
              </span>
            </li>
          ))}
        </ul>}</Pages>
      )}</Loading>
    </section>
  );
}

const TYPES: Array<[FieldType, string]> = [['text', 'Text'], ['number', 'Number'], ['date', 'Date'], ['choice', 'Choice'], ['yesno', 'Yes / no']];

export function FieldsCard() {
  const [result, reload] = useLoad(() => api<{ data: CustomField[] }>('/fields?archived=true'));
  const [error, act] = useAct(reload);
  const [adding, setAdding] = useState(false);
  const rename = async (f: CustomField) => {
    const name = await askFor({ title: 'Rename field', label: 'Name', yes: 'Rename', value: f.label });
    if (name) act(() => api(`/fields/${f.id}`, 'PATCH', { label: name }));
  };
  const remove = async (f: CustomField) => {
    if (await ask(`Delete “${f.label}”?`, 'Delete it', 'What’s been filled in for it goes too.')) act(() => api(`/fields/${f.id}`, 'DELETE'));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>Extra fields</h2><Button variant="primary" onClick={() => setAdding(true)}>Add field</Button></div>
      <p class="muted small">Extra details you keep for people or organisations, like a birthday or an ABN.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted">None yet.</p> : (
          <Pages items={result.data.data} row={54} head={20}>{(shown) => <ul class="plain-list">
            {shown.map((f) => (
              <li key={f.id} class={f.archived ? 'is-archived' : ''}>
                <span><strong>{f.label}</strong> <span class="muted small">{f.entity === 'person' ? 'People' : 'Organisations'} · {TYPES.find((t) => t[0] === f.type)?.[1]}{f.options.length ? `: ${f.options.join(', ')}` : ''}{f.archived ? ' · archived' : ''}</span></span>
                <span class="row-actions">
                  <Button onClick={() => void rename(f)}>Rename</Button>
                  <Button onClick={() => act(() => api(`/fields/${f.id}`, 'PATCH', { archived: !f.archived }))}>{f.archived ? 'Restore' : 'Archive'}</Button>
                  <Button variant="danger" onClick={() => void remove(f)}>Delete</Button>
                </span>
              </li>
            ))}
          </ul>}</Pages>
        )
      )}</Loading>
      {adding && <FieldBox onClose={() => setAdding(false)} onAdded={() => { setAdding(false); resetModel(); reload(); }} />}
    </section>
  );
}

function FieldBox({ onAdded, onClose }: { onAdded: () => void; onClose: () => void }) {
  const [label, setLabel] = useState('');
  const [entity, setEntity] = useState('person');
  const [type, setType] = useState<FieldType>('text');
  const [options, setOptions] = useState('');
  const add = useSubmit(async () => {
    await api('/fields', 'POST', { label, entity, type, options: type === 'choice' ? options.split(',').map((o) => o.trim()).filter(Boolean) : [] });
    onAdded();
  });
  return (
    <FormBox title="Add a field" intro="An extra detail to keep, such as a birthday or an ABN." action="Add field" busy={add.busy} error={add.error} onSubmit={add.onSubmit} onClose={onClose}>
        <div class="form-grid">
          <Field label="Name" value={label} onValue={setLabel} required />
          <Select label="For" value={entity} onValue={setEntity} options={[['person', 'People'], ['organisation', 'Organisations']]} />
          <Select label="Type" value={type} onValue={(t) => setType(t as FieldType)} options={TYPES} />
          {type === 'choice' && <Field label="Choices" value={options} onValue={setOptions} hint="Separated by commas." />}
        </div>
    </FormBox>
  );
}

export function TagsCard() {
  const [result, reload] = useLoad(() => api<{ data: Tag[] }>('/tags'));
  const [error, act] = useAct(reload);
  const rename = async (t: Tag) => {
    const name = await askFor({ title: 'Rename tag', label: 'Name', yes: 'Rename', value: t.name });
    if (name) act(() => api(`/tags/${t.id}`, 'PATCH', { name }));
  };
  const remove = async (t: Tag) => {
    if (await ask(`Delete the tag “${t.name}”?`, 'Delete it', 'It comes off everyone who has it. They stay.')) act(() => api(`/tags/${t.id}`, 'DELETE'));
  };
  return (
    <section class="card form-card">
      <h2>Tags</h2>
      <p class="muted small">Tags are made as you use them. Rename one onto another to merge them.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted">No tags yet.</p> : (
          <Pages items={result.data.data} row={54} head={20}>{(shown) => <ul class="plain-list">
            {shown.map((t) => (
              <li key={t.id}>
                <span><span class="tag">{t.name}</span> <span class="muted small">{t.people} people · {t.organisations} organisations</span></span>
                <span class="row-actions">
                  <Button onClick={() => void rename(t)}>Rename</Button>
                  <Button variant="danger" onClick={() => void remove(t)}>Delete</Button>
                </span>
              </li>
            ))}
          </ul>}</Pages>
        )
      )}</Loading>
    </section>
  );
}
