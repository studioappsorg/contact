/** The filter builder for the people list, and saved filters. */

import { useState } from 'preact/hooks';
import { api, type CustomField, type FilterDefinition, type FilterRule, type SavedFilter, type Stage } from './api';
import { useFields, useMembers, useStages } from './hooks';
import { FormBox } from './box';
import { Button } from './ui';

interface FieldDef {
  key: string;
  label: string;
  ops: Array<[string, string]>;
  input: 'text' | 'number' | 'date' | 'stage' | 'tag' | 'owner' | 'consent' | 'yesno' | 'choice' | 'none';
  options?: string[];
}

const TEXT_OPS: Array<[string, string]> = [['contains', 'contains'], ['is', 'is'], ['empty', 'is empty'], ['not_empty', 'is not empty']];
const DATE_OPS: Array<[string, string]> = [['within_days', 'in the last … days'], ['older_than_days', 'not in the last … days'], ['never', 'never']];

function fieldDefs(fields: CustomField[]): FieldDef[] {
  return [
    { key: 'stage', label: 'Stage', ops: [['is', 'is'], ['not_is', 'is not']], input: 'stage' },
    { key: 'tag', label: 'Tag', ops: [['is', 'has'], ['not_is', "doesn't have"]], input: 'tag' },
    { key: 'owner', label: 'Owner', ops: [['is', 'is'], ['not_is', 'is not']], input: 'owner' },
    { key: 'consent', label: 'Permission', ops: [['is', 'is']], input: 'consent' },
    { key: 'last_activity_at', label: 'Last contact', ops: DATE_OPS, input: 'number' },
    { key: 'created_at', label: 'Added', ops: DATE_OPS.slice(0, 2), input: 'number' },
    { key: 'open_deals', label: 'Has open deals', ops: [['is', 'is']], input: 'yesno' },
    { key: 'open_tasks', label: 'Has open tasks', ops: [['is', 'is']], input: 'yesno' },
    { key: 'name', label: 'Name', ops: TEXT_OPS.slice(0, 2), input: 'text' },
    { key: 'job_title', label: 'Job title', ops: TEXT_OPS, input: 'text' },
    { key: 'email', label: 'Email', ops: TEXT_OPS.filter(([o]) => o !== 'is'), input: 'text' },
    { key: 'phone', label: 'Phone', ops: TEXT_OPS.filter(([o]) => o !== 'is'), input: 'text' },
    { key: 'city', label: 'Suburb / city', ops: TEXT_OPS.slice(0, 2), input: 'text' },
    { key: 'region', label: 'State / region', ops: TEXT_OPS.slice(0, 2), input: 'text' },
    { key: 'postcode', label: 'Postcode', ops: TEXT_OPS.slice(0, 2), input: 'text' },
    { key: 'country', label: 'Country', ops: TEXT_OPS.slice(0, 2), input: 'text' },
    { key: 'source', label: 'Came from', ops: [['is', 'is']], input: 'text' },
    ...fields.map((f): FieldDef => {
      const empty: Array<[string, string]> = [['empty', 'is empty'], ['not_empty', 'is not empty']];
      if (f.type === 'number') return { key: `field:${f.key}`, label: f.label, ops: [['gt', 'more than'], ['lt', 'less than'], ['is', 'is'], ...empty], input: 'number' };
      if (f.type === 'date') return { key: `field:${f.key}`, label: f.label, ops: [['before', 'before'], ['after', 'on or after'], ['is', 'is'], ...empty], input: 'date' };
      if (f.type === 'yesno') return { key: `field:${f.key}`, label: f.label, ops: [['is', 'is'], ...empty], input: 'yesno' };
      if (f.type === 'choice') return { key: `field:${f.key}`, label: f.label, ops: [['is', 'is'], ...empty], input: 'choice', options: f.options };
      return { key: `field:${f.key}`, label: f.label, ops: [['contains', 'contains'], ['is', 'is'], ...empty], input: 'text' };
    }),
  ];
}

const CONSENT: Array<[string, string]> = [['can_email', 'can be emailed'], ['do_not_contact', 'do not contact'], ['do_not_email', 'do not email'], ['granted', 'agreed to marketing'], ['withdrawn', 'withdrew from marketing']];

/** In a box: which people to show. */
export function FilterBox({ value, onApply, onSave, onClose }: {
  value: FilterDefinition; onApply: (d: FilterDefinition) => void; onSave: (d: FilterDefinition) => void; onClose: () => void;
}) {
  const fields = useFields('person');
  const stages = useStages();
  const members = useMembers();
  const defs = fieldDefs(fields);
  const [draft, setDraft] = useState<FilterDefinition>(value.rules.length ? value : { match: 'all', rules: [{ field: 'stage', op: 'is', value: '' }] });
  const set = (i: number, rule: FilterRule) => setDraft({ ...draft, rules: draft.rules.map((r, j) => (j === i ? rule : r)) });
  return (
    <FormBox title="Filter people" action="Show them" onClose={onClose} onSubmit={(e) => { e.preventDefault(); onApply(draft); }}
             extra={<>
               {value.rules.length > 0 && <Button onClick={() => onApply({ match: 'all', rules: [] })}>Clear</Button>}
               <Button disabled={!draft.rules.length} onClick={() => onSave(draft)}>Save as…</Button>
             </>}>
      <div class="filter-builder__match">
        Show people matching
        <select value={draft.match} onChange={(e) => setDraft({ ...draft, match: e.currentTarget.value as 'all' | 'any' })} aria-label="Match">
          <option value="all">all</option><option value="any">any</option>
        </select>
        of these:
      </div>
      {draft.rules.map((rule, i) => {
        const def = defs.find((d) => d.key === rule.field) ?? defs[0]!;
        const needsValue = !['empty', 'not_empty', 'never'].includes(rule.op);
        return (
          <div class="filter-rule" key={i}>
            <select value={rule.field} aria-label="Field" onChange={(e) => {
              const next = defs.find((d) => d.key === e.currentTarget.value)!;
              set(i, { field: next.key, op: next.ops[0]![0], value: '' });
            }}>
              {defs.map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}
            </select>
            <select value={rule.op} aria-label="Condition" onChange={(e) => set(i, { ...rule, op: e.currentTarget.value })}>
              {def.ops.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            {needsValue && <RuleValue def={def} value={rule.value} stages={stages} members={members} onValue={(v) => set(i, { ...rule, value: v })} />}
            <button type="button" class="icon-btn" aria-label="Remove condition" onClick={() => setDraft({ ...draft, rules: draft.rules.filter((_, j) => j !== i) })}>✕</button>
          </div>
        );
      })}
      <div class="actions">
        <Button onClick={() => setDraft({ ...draft, rules: [...draft.rules, { field: 'stage', op: 'is', value: '' }] })}>Add condition</Button>
      </div>
    </FormBox>
  );
}

function RuleValue({ def, value, onValue, stages, members }: {
  def: FieldDef; value: unknown; onValue: (v: unknown) => void; stages: Stage[]; members: Array<{ id: string; name: string; email: string }>;
}) {
  const v = value == null ? '' : String(value);
  switch (def.input) {
    case 'stage':
      return <select value={v} aria-label="Value" onChange={(e) => onValue(e.currentTarget.value)}><option value="">Choose…</option>{stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}<option value="none">No stage</option></select>;
    case 'owner':
      return <select value={v} aria-label="Value" onChange={(e) => onValue(e.currentTarget.value)}><option value="none">No one</option>{members.map((m) => <option key={m.id} value={m.id}>{m.name || m.email}</option>)}</select>;
    case 'consent':
      return <select value={v} aria-label="Value" onChange={(e) => onValue(e.currentTarget.value)}><option value="">Choose…</option>{CONSENT.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>;
    case 'yesno':
      return <select value={v} aria-label="Value" onChange={(e) => onValue(e.currentTarget.value)}><option value="yes">yes</option><option value="no">no</option></select>;
    case 'choice':
      return <select value={v} aria-label="Value" onChange={(e) => onValue(e.currentTarget.value)}><option value="">Choose…</option>{(def.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}</select>;
    case 'number':
      return <input type="number" value={v} aria-label="Value" onInput={(e) => onValue(e.currentTarget.value)} />;
    case 'date':
      return <input type="date" value={v} aria-label="Value" onInput={(e) => onValue(e.currentTarget.value)} />;
    default:
      return <input value={v} aria-label="Value" onInput={(e) => onValue(e.currentTarget.value)} />;
  }
}

export async function saveFilter(name: string, definition: FilterDefinition, q: string, order: string): Promise<SavedFilter> {
  return api<SavedFilter>('/filters', 'POST', { name, definition, q, order, shared: true });
}
