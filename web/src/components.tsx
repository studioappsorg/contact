/** Shared pieces for contacts: stage badges, tag input, custom field inputs, pickers. */

import type { ComponentChildren } from 'preact';
import { formatDay } from './accountSettings';
import { useEffect, useRef, useState } from 'preact/hooks';
import { api, type CustomField, type FieldValue, type OrganisationSummary, type Page, type PersonSummary, type StageRef, type Tag } from './api';
import { Link } from './router';
import { useDebounced } from './ui';

export function StageBadge({ stage }: { stage: StageRef | null | undefined }) {
  if (!stage) return null;
  return <span class={`badge badge--stage badge--${stage.colour || 'grey'}`}>{stage.name}</span>;
}

export function Tags({ tags, href }: { tags: string[]; href?: (tag: string) => string }) {
  if (!tags.length) return null;
  return (
    <span class="tags">
      {tags.map((t) => (href ? <Link key={t} href={href(t)} class="tag">{t}</Link> : <span key={t} class="tag">{t}</span>))}
    </span>
  );
}

let tagCache: Promise<string[]> | null = null;
export function resetTags(): void {
  tagCache = null;
}

/** Tags as chips: type and press Enter or comma; Backspace removes the last. */
export function TagInput({ value, onValue, label = 'Tags' }: { value: string[]; onValue: (tags: string[]) => void; label?: string }) {
  const [text, setText] = useState('');
  const [known, setKnown] = useState<string[]>([]);
  useEffect(() => {
    tagCache ??= api<{ data: Tag[] }>('/tags').then((r) => r.data.map((t) => t.name)).catch(() => []);
    void tagCache.then(setKnown);
  }, []);
  const add = (raw: string) => {
    const tag = raw.trim().toLowerCase().replace(/\s+/g, ' ');
    if (tag && !value.includes(tag)) onValue([...value, tag]);
    setText('');
  };
  return (
    <div class="field">
      <span>{label}</span>
      <div class="tag-input">
        {value.map((t) => (
          <span key={t} class="tag">
            {t}
            <button type="button" aria-label={`Remove ${t}`} onClick={() => onValue(value.filter((x) => x !== t))}>×</button>
          </span>
        ))}
        <input list="known-tags" value={text} aria-label={label} placeholder={value.length ? '' : 'Type a tag and press Enter'}
               onInput={(e) => {
                 const v = e.currentTarget.value;
                 if (v.endsWith(',')) add(v.slice(0, -1));
                 else setText(v);
               }}
               onKeyDown={(e) => {
                 if (e.key === 'Enter') { e.preventDefault(); add(text); }
                 else if (e.key === 'Backspace' && !text && value.length) onValue(value.slice(0, -1));
               }}
               onBlur={() => text && add(text)} />
        <datalist id="known-tags">{known.filter((k) => !value.includes(k)).map((k) => <option key={k} value={k} />)}</datalist>
      </div>
    </div>
  );
}

/** Inputs for an entity's custom fields. */
export function FieldInputs({ fields, values, onValues }: {
  fields: CustomField[]; values: Record<string, FieldValue>; onValues: (v: Record<string, FieldValue>) => void;
}) {
  if (!fields.length) return null;
  const set = (key: string, v: FieldValue) => onValues({ ...values, [key]: v === '' ? null : v });
  return (
    <div class="form-grid">
      {fields.map((f) => {
        const id = `cf-${f.key}`;
        const v = values[f.key];
        return (
          <label class="field" for={id} key={f.id}>
            <span>{f.label}</span>
            {f.type === 'choice' ? (
              <select id={id} value={v == null ? '' : String(v)} onChange={(e) => set(f.key, e.currentTarget.value)}>
                <option value="">—</option>
                {f.options.map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : f.type === 'yesno' ? (
              <select id={id} value={v == null ? '' : v ? 'yes' : 'no'}
                      onChange={(e) => set(f.key, e.currentTarget.value === '' ? null : e.currentTarget.value === 'yes')}>
                <option value="">—</option><option value="yes">Yes</option><option value="no">No</option>
              </select>
            ) : (
              <input id={id} type={(f.type === 'number' ? 'number' : f.type === 'date' ? 'date' : 'text') as 'text'} step="any"
                     value={v == null ? '' : String(v)} onInput={(e) => set(f.key, e.currentTarget.value)} />
            )}
          </label>
        );
      })}
    </div>
  );
}

export function formatFieldValue(field: CustomField, value: FieldValue): string {
  if (value == null) return '';
  if (field.type === 'yesno') return value ? 'Yes' : 'No';
  if (field.type === 'date') return formatDay(new Date(`${String(value)}T00:00:00`));
  if (field.type === 'number') return Number(value).toLocaleString();
  return String(value);
}

/** Search-as-you-type for a person or organisation. */
export function Picker<T extends { id: string; name: string }>({ path, placeholder, onPick, exclude = [], render, footer }: {
  path: string; placeholder: string; onPick: (item: T) => void; exclude?: string[];
  render?: (item: T) => ComponentChildren; footer?: (query: string) => ComponentChildren;
}) {
  const [q, setQ] = useState('');
  const [items, setItems] = useState<T[]>([]);
  const [open, setOpen] = useState(false);
  const term = useDebounced(q, 200);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    let current = true;
    void api<Page<T>>(`${path}?limit=8&q=${encodeURIComponent(term)}`).then((p) => current && setItems(p.data.filter((i) => !exclude.includes(i.id))));
    return () => { current = false; };
  }, [term, open]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);
  return (
    <div class="picker" ref={box}>
      <input type="search" value={q} placeholder={placeholder} aria-label={placeholder}
             onFocus={() => setOpen(true)} onInput={(e) => { setQ(e.currentTarget.value); setOpen(true); }}
             onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false); }}
             onBlur={() => setTimeout(() => { if (!box.current?.contains(document.activeElement)) setOpen(false); }, 150)} />
      {open && (
        <div class="picker__menu" role="listbox">
          {items.map((item) => (
            <button type="button" role="option" key={item.id} class="picker__item"
                    onClick={() => { onPick(item); setQ(''); setOpen(false); }}>
              {render ? render(item) : item.name}
            </button>
          ))}
          {items.length === 0 && <p class="muted small picker__empty">{term ? 'No matches.' : 'Start typing…'}</p>}
          {footer && <div class="picker__footer" onClick={() => setOpen(false)}>{footer(q)}</div>}
        </div>
      )}
    </div>
  );
}

export const PersonPicker = (props: { onPick: (p: PersonSummary) => void; exclude?: string[]; placeholder?: string }) => (
  <Picker<PersonSummary> path="/people" placeholder={props.placeholder ?? 'Find a person'} onPick={props.onPick} exclude={props.exclude}
                         render={(p) => <><strong>{p.name}</strong> <span class="muted small">{p.primary_email ?? p.job_title}</span></>} />
);

export const OrganisationPicker = (props: { onPick: (o: OrganisationSummary) => void; exclude?: string[]; onCreate?: (name: string) => void }) => (
  <Picker<OrganisationSummary> path="/organisations" placeholder="Find an organisation" onPick={props.onPick} exclude={props.exclude}
                               footer={props.onCreate ? (q) => q.trim() && (
                                 <button type="button" class="picker__item picker__create" onClick={() => props.onCreate!(q.trim())}>
                                   + Add “{q.trim()}” as a new organisation
                                 </button>
                               ) : undefined} />
);
