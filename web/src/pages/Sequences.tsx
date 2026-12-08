/** Sequences: the list, and the builder for one sequence with its people. */

import { Pages, Tabs, type Tab } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type Enrolment, type Sequence, type SequenceStep, type StepType } from '../api';
import { ask, FormBox } from '../box';
import { useTitle } from '../hooks';
import { Link, navigate, usePath } from '../router';
import { STOP_REASONS } from '../sequences';
import { Button, Checkbox, describe, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useLoad, useSubmit } from '../ui';

const STATUS: Record<Sequence['status'], string> = { active: 'Active', paused: 'Paused', archived: 'Archived' };

export function Sequences() {
  useTitle('Sequences');
  const [archived, setArchived] = useState(false);
  const [adding, setAdding] = useState(false);
  const [result] = useLoad(() => api<{ data: Sequence[] }>(`/sequences?archived=${archived}`), [archived]);
  return (
    <>
      <PageHeader title="Sequences" intro="Follow-ups planned ahead, from first contact."
                  actions={(
                    <>
                      <Button onClick={() => setArchived(!archived)}>{archived ? 'Hide archived' : 'Show archived'}</Button>
                      <Button variant="primary" onClick={() => setAdding(true)}>New sequence</Button>
                    </>
                  )} />
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? (
          <EmptyState title="No sequences yet">
            <p>A sequence plans your follow-ups: a thank-you today, a check-in in 3 days, an offer in 10. Each email waits for you to check it before it goes.</p>
          </EmptyState>
        ) : (
          <Pages items={result.data.data} row={58}>
            {(shown) => (
              <table class="table">
                <thead><tr><th>Sequence</th><th>Steps</th><th>In it now</th><th>Finished</th><th>Replied</th><th>Status</th></tr></thead>
                <tbody>
                  {shown.map((s) => (
                    <tr key={s.id} class="is-link" onClick={(e) => { if (!(e.target as Element).closest('a')) navigate(`/sequences/${s.id}`); }}>
                      <td><Link href={`/sequences/${s.id}`} class="row-link"><strong>{s.name}</strong></Link>{s.description && <div class="muted small one-line">{s.description}</div>}</td>
                      <td>{s.steps.length}</td>
                      <td>{s.stats.active}</td>
                      <td>{s.stats.completed}</td>
                      <td>{Math.round(s.stats.reply_rate * 100)}%</td>
                      <td><span class={`badge badge--seq-${s.status}`}>{STATUS[s.status]}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Pages>
        )
      )}</Loading>
      {adding && <NewSequence onClose={() => setAdding(false)} />}
    </>
  );
}

function NewSequence({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const { busy, error, onSubmit } = useSubmit(async () => {
    const seq = await api<Sequence>('/sequences', 'POST', { name: name.trim(), description });
    navigate(`/sequences/${seq.id}`);
  });
  return (
    <FormBox title="New sequence" intro="Next, you’ll add its steps." action="Make sequence" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <Field label="Name" value={name} onValue={setName} required placeholder="e.g. New client follow-up" />
      <TextArea label="What it’s for" value={description} onValue={setDescription} rows={2} placeholder="Optional" />
    </FormBox>
  );
}

export function SequenceDetail({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Sequence>(`/sequences/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Sequence');
  if (result.state !== 'ready') return <Loading result={result}>{() => null}</Loading>;
  return <Builder seq={result.data} reload={reload} />;
}

const BLANK: Omit<SequenceStep, 'id' | 'position'> = {
  type: 'email', delay_days: 3, delay_basis: 'previous', send_time: '09:00', skip_weekends: true, send_mode: 'review',
  subject: '', body: '', task_title: '', series_id: '',
};

function describeWhen(step: SequenceStep | typeof BLANK, first: boolean): string {
  if (step.delay_days === 0) return first || step.delay_basis === 'enrolment' ? 'Straight away' : 'Straight after the step before';
  const from = step.delay_basis === 'enrolment' || first ? 'after they start' : 'after the step before';
  return `${step.delay_days} day${step.delay_days === 1 ? '' : 's'} ${from}, at ${step.send_time}${step.skip_weekends ? ' (weekdays)' : ''}`;
}

function Builder({ seq, reload }: { seq: Sequence; reload: () => void }) {
  const path = usePath();
  const base = `/sequences/${seq.id}`;
  const tabs: Tab[] = [
    [base, 'Steps', () => <StepList seq={seq} reload={reload} />],
    [`${base}/people`, 'People', () => <People seq={seq} onChange={reload} />],
    [`${base}/settings`, 'Settings', () => <SequenceSettings seq={seq} onSaved={reload} />],
  ];
  return (
    <>
      <div class="crumbs"><Link href="/sequences">← Sequences</Link></div>
      <PageHeader title={seq.name}
                  intro={`${seq.stats.active} in it now · ${seq.stats.completed} finished · ${Math.round(seq.stats.reply_rate * 100)}% replied · ${seq.stats.stopped} stopped`}
                  actions={<span class={`badge badge--seq-${seq.status}`}>{STATUS[seq.status]}</span>} />
      <Tabs label="This sequence" tabs={tabs} address={path} />
    </>
  );
}

function StepList({ seq, reload }: { seq: Sequence; reload: () => void }) {
  const [editing, setEditing] = useState<SequenceStep | 'new' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const url = `/sequences/${seq.id}/steps`;
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(reload).catch((e: unknown) => setError(describe(e)));
  };
  const remove = async (step: SequenceStep) => {
    if (await ask('Remove this step?', 'Remove it', 'People waiting on it skip it.')) act(() => api(`${url}/${step.id}`, 'DELETE'));
  };
  return (
    <>
      <div class="toolbar toolbar--plain"><Button variant="primary" onClick={() => setEditing('new')}>Add a step</Button></div>
      {error && <Notice tone="error">{error}</Notice>}
      {seq.steps.length === 0 ? <EmptyState title="No steps yet"><p>Press Add a step. The first is often a thank-you, straight away.</p></EmptyState> : (
        <Pages items={seq.steps} row={84} head={0}>
          {(shown) => (
            <ol class="steps-timeline">
              {shown.map((step) => (
                <StepCard key={step.id} step={step} index={seq.steps.indexOf(step)} count={seq.steps.length} onEdit={() => setEditing(step)} onRemove={() => void remove(step)}
                          onMove={(position) => act(() => api(`${url}/${step.id}/move`, 'POST', { position }))} />
              ))}
            </ol>
          )}
        </Pages>
      )}
      {editing && (
        <StepBox key={editing === 'new' ? 'new' : editing.id} onClose={() => setEditing(null)}
                 title={editing === 'new' ? 'Add a step' : `Step ${seq.steps.indexOf(editing) + 1}`}
                 initial={editing === 'new' ? { ...BLANK, delay_days: seq.steps.length ? 3 : 0 } : editing}
                 first={editing === 'new' ? seq.steps.length === 0 : seq.steps[0]?.id === editing.id}
                 onSave={async (body) => {
                   if (editing === 'new') await api(url, 'POST', body);
                   else await api(`${url}/${editing.id}`, 'PUT', body);
                   setEditing(null);
                   reload();
                 }} />
      )}
    </>
  );
}

function StepCard({ step, index, count, onEdit, onRemove, onMove }: {
  step: SequenceStep; index: number; count: number; onEdit: () => void; onRemove: () => void; onMove: (position: number) => void;
}) {
  return (
    <li class={`step-card step-card--${step.type}`}>
      <span class="step-card__dot" aria-hidden="true">{index + 1}</span>
      <div class="step-card__main">
        <span class="muted small">
          {describeWhen(step, index === 0)}
          {step.type === 'email' && <span class={`badge ${step.send_mode === 'review' ? 'badge--blue' : 'badge--amber'}`}>{step.send_mode === 'review' ? 'Review first' : 'Auto-send'}</span>}
        </span>
        {step.type === 'email' && (
          <>
            <strong>✉ {step.subject}</strong>
            <span class="small one-line step-card__preview">{step.body}</span>
          </>
        )}
        {step.type === 'task' && <strong>✓ Task: {step.task_title}</strong>}
        {(step.type === 'series_add' || step.type === 'series_wait') && <strong>{step.type === 'series_add' ? 'Add to Campaign series' : 'Wait until Campaign series finishes'}</strong>}
      </div>
      <span class="row-actions">
        <button type="button" class="icon-btn" disabled={index === 0} aria-label="Move up" onClick={() => onMove(index - 1)}>↑</button>
        <button type="button" class="icon-btn" disabled={index === count - 1} aria-label="Move down" onClick={() => onMove(index + 1)}>↓</button>
        <Button onClick={onEdit}>Edit</Button>
        <Button variant="danger" onClick={onRemove}>Remove</Button>
      </span>
    </li>
  );
}

const FIELDS = '{{first_name}}, {{name}}, {{organisation}}, {{job_title}}, {{my_name}}';

type StepBody = Omit<SequenceStep, 'id' | 'position'>;

function StepBox({ title, initial, first, onSave, onClose }: {
  title: string; initial: StepBody & Partial<SequenceStep>; first: boolean; onSave: (body: StepBody) => Promise<void>; onClose: () => void;
}) {
  const [v, setV] = useState(() => {
    const { id: _id, position: _position, ...rest } = initial;
    return { ...rest, delay_days: String(initial.delay_days) };
  });
  const set = (patch: Partial<typeof v>) => setV({ ...v, ...patch });
  const { busy, error, onSubmit } = useSubmit(() => onSave({ ...v, delay_days: Number(v.delay_days) || 0 }));
  return (
    <FormBox title={title} action="Save step" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <div class="form-grid">
        <Select label="What happens" value={v.type} onValue={(type) => set({ type: type as StepType })}
                options={[['email', 'An email'], ['task', 'A task (e.g. call them)'], ['series_add', 'Add to a Campaign series'], ['series_wait', 'Wait for a Campaign series to finish']]} />
        <Field label="Days later" type="number" min={0} value={v.delay_days} onValue={(delay_days) => set({ delay_days })} hint="0 for straight away." />
        {!first && (
          <Select label="Counted from" value={v.delay_basis} onValue={(b) => set({ delay_basis: b as SequenceStep['delay_basis'] })}
                  options={[['previous', 'the step before'], ['enrolment', 'when they started']]} />
        )}
        <label class="field" for="step-time"><span>At</span><input id="step-time" type="time" value={v.send_time} onInput={(e) => set({ send_time: e.currentTarget.value })} /><small class="muted">In their time zone.</small></label>
      </div>
      <Checkbox label="Weekdays only (Saturday and Sunday move to Monday)" checked={v.skip_weekends} onChecked={(skip_weekends) => set({ skip_weekends })} />
      {v.type === 'email' && (
        <>
          <Select label="Sending" value={v.send_mode} onValue={(m) => set({ send_mode: m as SequenceStep['send_mode'] })}
                  options={[['review', 'Review first: it waits in Today for you to make it right, then you send it'], ['auto', 'Auto-send: goes as written, in business hours']]} />
          <Field label="Subject" value={v.subject} onValue={(subject) => set({ subject })} required />
          <TextArea label="Message" value={v.body} onValue={(body) => set({ body })} rows={7} required hint={`Fields: ${FIELDS}. Your signature is added.`} />
        </>
      )}
      {v.type === 'task' && <Field label="Task" value={v.task_title} onValue={(task_title) => set({ task_title })} required placeholder="Call {{first_name}}" />}
      {(v.type === 'series_add' || v.type === 'series_wait') && (
        <Field label="Campaign series" value={v.series_id} onValue={(series_id) => set({ series_id })} required
               hint="Works once Contact is connected to Campaign (Settings, then Studio apps)." />
      )}
    </FormBox>
  );
}

function SequenceSettings({ seq, onSaved }: { seq: Sequence; onSaved: () => void }) {
  const [v, setV] = useState({ name: seq.name, description: seq.description, stop_on_reply: seq.stop_on_reply, stop_on_deal_closed: seq.stop_on_deal_closed, hours_start: String(seq.hours_start), hours_end: String(seq.hours_end), status: seq.status });
  const [saved, setSaved] = useState(false);
  const set = (patch: Partial<typeof v>) => { setV({ ...v, ...patch }); setSaved(false); };
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/sequences/${seq.id}`, 'PUT', { ...v, hours_start: Number(v.hours_start), hours_end: Number(v.hours_end) });
    setSaved(true);
    onSaved();
  });
  const hours: Array<[string, string]> = Array.from({ length: 25 }, (_, h) => [String(h), `${String(h).padStart(2, '0')}:00`]);
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <div class="form-grid">
      <Field label="Name" value={v.name} onValue={(name) => set({ name })} required />
      <Select label="Status" value={v.status} onValue={(status) => set({ status: status as Sequence['status'] })}
              options={[['active', 'Active'], ['paused', 'Paused (nothing goes out)'], ['archived', 'Archived']]} />
      </div>
      <Field label="What it’s for" value={v.description} onValue={(description) => set({ description })} />
      <Checkbox label="Stop when they reply" checked={v.stop_on_reply} onChecked={(stop_on_reply) => set({ stop_on_reply })} hint="Works once Contact reads your replies." />
      <Checkbox label="Stop when their deal is won or lost" checked={v.stop_on_deal_closed} onChecked={(stop_on_deal_closed) => set({ stop_on_deal_closed })} />
      <div class="form-grid">
        <Select label="Auto-sends from" value={v.hours_start} onValue={(hours_start) => set({ hours_start })} options={hours.slice(0, 24)} />
        <Select label="until" value={v.hours_end} onValue={(hours_end) => set({ hours_end })} options={hours.slice(1)} />
      </div>
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function People({ seq, onChange }: { seq: Sequence; onChange: () => void }) {
  const [status, setStatus] = useState('active');
  const [error, setError] = useState<string | null>(null);
  const [result, reload] = useLoad(() => api<{ data: Enrolment[] }>(`/enrolments?sequence_id=${seq.id}&limit=1000${status ? `&status=${status}` : ''}`), [seq.id, status]);
  const stop = async (e: Enrolment) => {
    if (!(await ask(`Take ${e.person.name} out?`, 'Take them out', 'Nothing more is sent to them from this sequence.'))) return;
    setError(null);
    api(`/enrolments/${e.id}/stop`, 'POST').then(() => { reload(); onChange(); }).catch((err: unknown) => setError(describe(err)));
  };
  return (
    <>
      <div class="toolbar toolbar--plain">
        <select value={status} onChange={(e) => setStatus(e.currentTarget.value)} aria-label="Show">
          <option value="active">In it now</option><option value="paused">Paused</option><option value="completed">Finished</option><option value="stopped">Stopped</option><option value="">Everyone</option>
        </select>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <EmptyState title="No one here"><p>Add people from their own page, or from the People list.</p></EmptyState> : (
          <Pages items={result.data.data} row={49}>
            {(shown) => (
              <table class="table">
                <thead><tr><th>Name</th><th>Where they’re up to</th><th aria-label="Stop" /></tr></thead>
                <tbody>
                  {shown.map((e) => {
                    const next = e.steps.find((s) => ['scheduled', 'due', 'failed', 'waiting'].includes(s.status));
                    return (
                      <tr key={e.id}>
                        <td><Link href={`/people/${e.person.id}/sequences`}>{e.person.name}</Link></td>
                        <td class="small">{e.status === 'stopped' ? `Stopped: ${STOP_REASONS[e.stop_reason] ?? e.stop_reason}` : e.status === 'completed' ? 'Finished' : next ? `Next: step ${next.position + 1}, ${next.status === 'due' ? 'waiting for you' : formatDate(next.scheduled_at)}` : e.status}</td>
                        <td class="table__actions">{(e.status === 'active' || e.status === 'paused') && <span class="row-actions"><Button variant="danger" onClick={() => void stop(e)}>Stop</Button></span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Pages>
        )
      )}</Loading>
    </>
  );
}
