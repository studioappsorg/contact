/** Sequences: the list, and the builder for one sequence with its people. */

import { useState } from 'preact/hooks';
import { api, type Enrolment, type Sequence, type SequenceStep, type StepType } from '../api';
import { useTitle } from '../hooks';
import { Link, navigate } from '../router';
import { STOP_REASONS } from '../sequences';
import { Button, Checkbox, EmptyState, Field, formatDate, Loading, Notice, PageHeader, Select, TextArea, useLoad, useSubmit } from '../ui';

export function Sequences() {
  useTitle('Sequences');
  const [archived, setArchived] = useState(false);
  const [result] = useLoad(() => api<{ data: Sequence[] }>(`/sequences?archived=${archived}`), [archived]);
  const create = async () => {
    const name = prompt('Name the sequence', 'New client follow-up');
    if (!name?.trim()) return;
    const seq = await api<Sequence>('/sequences', 'POST', { name: name.trim() });
    navigate(`/sequences/${seq.id}`);
  };
  return (
    <>
      <PageHeader title="Sequences" intro="Follow-ups on a schedule from first contact, written for each client."
                  actions={<Button variant="primary" onClick={() => void create()}>New sequence</Button>} />
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? (
          <EmptyState title="No sequences yet">
            <p>A sequence plans your follow-ups: a thank-you today, a check-in in 3 days, an offer in 10. Each email waits for you to make it right for the person before it goes.</p>
          </EmptyState>
        ) : (
          <table class="table">
            <thead><tr><th>Sequence</th><th>Steps</th><th>In it now</th><th>Finished</th><th>Replied</th><th>Status</th></tr></thead>
            <tbody>
              {result.data.data.map((s) => (
                <tr key={s.id}>
                  <td><Link href={`/sequences/${s.id}`} class="row-link"><strong>{s.name}</strong></Link>{s.description && <div class="muted small">{s.description}</div>}</td>
                  <td>{s.steps.length}</td>
                  <td>{s.stats.active}</td>
                  <td>{s.stats.completed}</td>
                  <td>{Math.round(s.stats.reply_rate * 100)}%</td>
                  <td><span class={`badge badge--seq-${s.status}`}>{s.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}</Loading>
      <p class="more"><button type="button" class="link-btn" onClick={() => setArchived(!archived)}>{archived ? 'Hide' : 'Show'} archived</button></p>
    </>
  );
}

export function SequenceDetail({ id }: { id: string }) {
  const [result, reload] = useLoad(() => api<Sequence>(`/sequences/${id}`), [id]);
  useTitle(result.state === 'ready' ? result.data.name : 'Sequence');
  return <Loading result={result}>{() => result.state === 'ready' && <Builder seq={result.data} reload={reload} />}</Loading>;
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
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(reload).catch((e: unknown) => setError(e instanceof Error ? (e as { summary?: string }).summary ?? e.message : String(e)));
  };
  return (
    <>
      <div class="crumbs"><Link href="/sequences">← Sequences</Link></div>
      <PageHeader title={seq.name} intro={seq.description || undefined}
                  actions={<span class={`badge badge--seq-${seq.status}`}>{seq.status}</span>} />
      {error && <Notice tone="error">{error}</Notice>}
      <div class="stats">
        <div class="stat"><strong>{seq.stats.active}</strong><span>in it now</span></div>
        <div class="stat stat--good"><strong>{seq.stats.completed}</strong><span>finished</span></div>
        <div class="stat"><strong>{Math.round(seq.stats.reply_rate * 100)}%</strong><span>replied</span></div>
        <div class="stat"><strong>{seq.stats.stopped}</strong><span>stopped</span></div>
      </div>
      <div class="record">
        <aside class="record__side"><SequenceSettings seq={seq} onSaved={reload} /></aside>
        <div class="record__main">
          <section class="card">
            <h2 class="card__title">Steps</h2>
            <ol class="steps-timeline">
              {seq.steps.map((step, i) => (
                <StepCard key={step.id} seq={seq} step={step} index={i} count={seq.steps.length} act={act} />
              ))}
            </ol>
            {adding
              ? <StepForm initial={{ ...BLANK, delay_days: seq.steps.length ? 3 : 0 }} first={seq.steps.length === 0}
                          onCancel={() => setAdding(false)}
                          onSave={async (body) => { await api(`/sequences/${seq.id}/steps`, 'POST', body); setAdding(false); reload(); }} />
              : <Button onClick={() => setAdding(true)}>Add a step</Button>}
          </section>
          <People seq={seq} />
        </div>
      </div>
    </>
  );
}

function StepCard({ seq, step, index, count, act }: {
  seq: Sequence; step: SequenceStep; index: number; count: number; act: (w: () => Promise<unknown>) => void;
}) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <li class="step-card is-editing">
        <StepForm initial={step} first={index === 0} onCancel={() => setEditing(false)}
                  onSave={async (body) => { await api(`/sequences/${seq.id}/steps/${step.id}`, 'PUT', body); setEditing(false); act(async () => undefined); }} />
      </li>
    );
  }
  return (
    <li class={`step-card step-card--${step.type}`}>
      <span class="step-card__dot" aria-hidden="true">{index + 1}</span>
      <div class="step-card__main">
        <span class="muted small">{describeWhen(step, index === 0)}</span>
        {step.type === 'email' && (
          <>
            <strong>✉ {step.subject}</strong>
            <span class="small pre step-card__preview">{step.body.length > 220 ? `${step.body.slice(0, 220)}…` : step.body}</span>
            <span class={`badge ${step.send_mode === 'review' ? 'badge--blue' : 'badge--amber'}`}>{step.send_mode === 'review' ? 'Review first' : 'Auto-send'}</span>
          </>
        )}
        {step.type === 'task' && <strong>✓ Task: {step.task_title}</strong>}
        {(step.type === 'series_add' || step.type === 'series_wait') && <strong>{step.type === 'series_add' ? 'Add to MailStudio series' : 'Wait until MailStudio series finishes'}</strong>}
      </div>
      <span class="row-actions">
        <button type="button" class="icon-btn" disabled={index === 0} aria-label="Move up" onClick={() => act(() => api(`/sequences/${seq.id}/steps/${step.id}/move`, 'POST', { position: index - 1 }))}>↑</button>
        <button type="button" class="icon-btn" disabled={index === count - 1} aria-label="Move down" onClick={() => act(() => api(`/sequences/${seq.id}/steps/${step.id}/move`, 'POST', { position: index + 1 }))}>↓</button>
        <Button onClick={() => setEditing(true)}>Edit</Button>
        <Button variant="danger" onClick={() => confirm('Remove this step? People waiting on it skip it.') && act(() => api(`/sequences/${seq.id}/steps/${step.id}`, 'DELETE'))}>Remove</Button>
      </span>
    </li>
  );
}

const FIELDS = '{{first_name}}, {{name}}, {{organisation}}, {{job_title}}, {{my_name}}';

function StepForm({ initial, first, onSave, onCancel }: {
  initial: Omit<SequenceStep, 'id' | 'position'>; first: boolean; onSave: (body: Omit<SequenceStep, 'id' | 'position'>) => Promise<void>; onCancel: () => void;
}) {
  const [v, setV] = useState({ ...initial, delay_days: String(initial.delay_days) });
  const set = (patch: Partial<typeof v>) => setV({ ...v, ...patch });
  const { busy, error, onSubmit } = useSubmit(() => onSave({ ...v, delay_days: Number(v.delay_days) || 0 }));
  return (
    <form class="form inset step-form" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="form-grid">
        <Select label="What happens" value={v.type} onValue={(type) => set({ type: type as StepType })}
                options={[['email', 'An email'], ['task', 'A task (e.g. call them)'], ['series_add', 'Add to a MailStudio series'], ['series_wait', 'Wait for a MailStudio series to finish']]} />
        <Field label="Days later" type="number" value={v.delay_days} onValue={(delay_days) => set({ delay_days })} hint="0 for straight away." />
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
        <Field label="MailStudio series" value={v.series_id} onValue={(series_id) => set({ series_id })} required
               hint="Works once ClientStudio is connected to MailStudio (Settings → Studio apps)." />
      )}
      <div class="actions"><Button type="submit" variant="primary" busy={busy}>Save step</Button><Button onClick={onCancel}>Cancel</Button></div>
    </form>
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
      <h2>Settings</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Field label="Name" value={v.name} onValue={(name) => set({ name })} required />
      <TextArea label="What it's for" value={v.description} onValue={(description) => set({ description })} rows={2} />
      <Select label="Status" value={v.status} onValue={(status) => set({ status: status as Sequence['status'] })}
              options={[['active', 'Active'], ['paused', 'Paused (nothing goes out)'], ['archived', 'Archived']]} />
      <Checkbox label="Stop when they reply" checked={v.stop_on_reply} onChecked={(stop_on_reply) => set({ stop_on_reply })} hint="Needs reading replies set up (Your login → Email)." />
      <Checkbox label="Stop when their deal is won or lost" checked={v.stop_on_deal_closed} onChecked={(stop_on_deal_closed) => set({ stop_on_deal_closed })} />
      <div class="form-grid">
        <Select label="Auto-sends from" value={v.hours_start} onValue={(hours_start) => set({ hours_start })} options={hours.slice(0, 24)} />
        <Select label="until" value={v.hours_end} onValue={(hours_end) => set({ hours_end })} options={hours.slice(1)} />
      </div>
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function People({ seq }: { seq: Sequence }) {
  const [status, setStatus] = useState('active');
  const [result, reload] = useLoad(() => api<{ data: Enrolment[] }>(`/enrolments?sequence_id=${seq.id}${status ? `&status=${status}` : ''}`), [seq.id, status]);
  return (
    <section class="card">
      <div class="card__titlebar">
        <h2 class="card__title">People</h2>
        <select value={status} onChange={(e) => setStatus(e.currentTarget.value)} aria-label="Show">
          <option value="active">In it now</option><option value="paused">Paused</option><option value="completed">Finished</option><option value="stopped">Stopped</option><option value="">Everyone</option>
        </select>
      </div>
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted small">No one. Add people from their page, or from the People list.</p> : (
          <table class="table table--plain">
            <tbody>
              {result.data.data.map((e) => {
                const next = e.steps.find((s) => ['scheduled', 'due', 'failed', 'waiting'].includes(s.status));
                return (
                  <tr key={e.id}>
                    <td><Link href={`/people/${e.person.id}`}>{e.person.name}</Link></td>
                    <td class="small">{e.status === 'stopped' ? `Stopped: ${STOP_REASONS[e.stop_reason] ?? e.stop_reason}` : next ? `Next: step ${next.position + 1}, ${next.status === 'due' ? 'waiting for you' : formatDate(next.scheduled_at)}` : e.status}</td>
                    <td class="table__actions">{(e.status === 'active' || e.status === 'paused') && <Button variant="danger" onClick={() => void api(`/enrolments/${e.id}/stop`, 'POST').then(reload)}>Stop</Button>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )
      )}</Loading>
    </section>
  );
}
