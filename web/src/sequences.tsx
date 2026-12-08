/** Sequence pieces used on several screens: the Due today queue and a person's sequences. */

import { Pages } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api, type Enrolment, type EnrolmentStep, type QueueItem, type Sequence } from './api';
import { ask, FormBox } from './box';
import { Link } from './router';
import { announceTasks, tasksChanged } from './tasks';
import { Button, describe, EmptyState, Field, formatDate, Loading, Notice, TextArea, useLoad, UserError, useSubmit } from './ui';

export const STOP_REASONS: Record<string, string> = {
  reply: 'they replied', deal_closed: 'the deal closed', do_not_contact: 'asked not to be contacted',
  bounce: 'email bounced', manual: 'stopped by hand', send_failed: "an email couldn't be sent",
};

/** Drafts from sequences waiting for you: open one to check, edit and send, or skip it. */
export function DueQueue({ mine }: { mine: boolean }) {
  const [result, reload] = useLoad(() => api<{ data: QueueItem[] }>(`/sequences/queue?mine=${mine}`), [mine]);
  const [open, setOpen] = useState<QueueItem | null>(null);
  useEffect(() => {
    tasksChanged.addEventListener('change', reload);
    return () => tasksChanged.removeEventListener('change', reload);
  }, []);
  return (
    <>
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <EmptyState title="No emails to check"><p>When a sequence has an email ready for you, it waits here.</p></EmptyState> : (
          <Pages items={result.data.data} row={58}>
            {(shown) => (
              <table class="table">
                <thead><tr><th>To</th><th>Email</th><th>From your sequence</th></tr></thead>
                <tbody>
                  {shown.map((item) => (
                    <tr key={item.id} class="is-link" onClick={() => setOpen(item)}>
                      <td><button type="button" class="link-btn"><strong>{item.person.name}</strong></button><div class="muted small">{item.person.organisation}</div></td>
                      <td>{item.subject}{item.status === 'failed' && <span class="badge badge--danger">Not sent</span>}</td>
                      <td>{item.sequence.name}<div class="muted small">Step {item.step_number} of {item.steps}</div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Pages>
        )
      )}</Loading>
      {open && <Draft key={open.id} item={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); announceTasks(); }} />}
    </>
  );
}

function Draft({ item, onDone, onClose }: { item: QueueItem; onDone: () => void; onClose: () => void }) {
  const [subject, setSubject] = useState(item.subject);
  const [body, setBody] = useState(item.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(item.status === 'failed' ? item.error : null);
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await work(); onDone(); } catch (e) { setError(describe(e)); } finally { setBusy(false); }
  };
  return (
    <FormBox title={`Email ${item.person.name}`} intro={<>To {item.person.email} · <Link href={`/people/${item.person.id}`}>See {item.person.name}</Link></>}
             action="Send" busy={busy} error={error} onClose={onClose}
             onSubmit={(e) => { e.preventDefault(); void act(() => api(`/enrolment-steps/${item.id}/send`, 'POST', { subject, body })); }}
             extra={<Button busy={busy} onClick={() => void act(() => api(`/enrolment-steps/${item.id}/skip`, 'POST'))}>Skip this one</Button>}>
      <Field label="Subject" value={subject} onValue={setSubject} required />
      <TextArea label="Message" value={body} onValue={setBody} rows={10} required />
    </FormBox>
  );
}

const STATUS: Record<Enrolment['status'], string> = { active: 'Active', paused: 'Paused', completed: 'Finished', stopped: 'Stopped' };

const STEP_STATUS: Record<string, string> = {
  scheduled: 'planned', due: 'waiting for you', sent: 'sent', done: 'done', skipped: 'skipped', failed: 'failed',
  cancelled: 'cancelled', waiting: 'waiting on Campaign',
};

/** A person's sequences: where they're up to, what's next, and adding them to one. */
export function SequencesPanel({ personId, canEmail, onChange }: { personId: string; canEmail: boolean; onChange?: () => void }) {
  const [result, reload] = useLoad(() => api<{ data: Enrolment[] }>(`/enrolments?person_id=${personId}`), [personId]);
  const [all] = useLoad(() => api<{ data: Sequence[] }>('/sequences'));
  const [choice, setChoice] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [editing, setEditing] = useState<EnrolmentStep | null>(null);
  const changed = () => { reload(); announceTasks(); onChange?.(); };
  const act = async (work: () => Promise<unknown>) => {
    setProblem(null);
    try { await work(); changed(); } catch (e) { setProblem(describe(e)); }
  };
  const enrol = () => act(async () => {
    const r = await api<{ enrolled: unknown[]; skipped: Array<{ reason: string }> }>('/enrolments', 'POST', { sequence_id: choice, person_ids: [personId] });
    if (r.skipped.length) throw new UserError(`Not added: ${r.skipped[0]!.reason}.`);
    setChoice('');
  });
  const stop = async (e: Enrolment) => {
    if (await ask(`Take them out of “${e.sequence.name}”?`, 'Take them out', 'Nothing more is sent to them from it.')) void act(() => api(`/enrolments/${e.id}/stop`, 'POST'));
  };
  const active = (all.state === 'ready' ? all.data.data : []).filter((s) => s.status === 'active');
  return (
    <>
      {active.length > 0 && (
        <div class="toolbar">
          <select value={choice} onChange={(e) => setChoice(e.currentTarget.value)} aria-label="Sequence to add them to" disabled={!canEmail}>
            <option value="">{canEmail ? 'Add to a sequence…' : 'They can’t be emailed'}</option>
            {active.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <Button variant="primary" disabled={!choice} onClick={() => void enrol()}>Add</Button>
        </div>
      )}
      {problem && <Notice tone="error">{problem}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? (
          <EmptyState title="Not in a sequence">
            <p>A sequence plans your follow-ups: a thank-you today, a call in 3 days.{!active.length && <> <Link href="/sequences">Make one</Link></>}</p>
          </EmptyState>
        ) : result.data.data.map((e) => (
          <section key={e.id} class="card enrolment">
            <div class="enrolment__head">
              <Link href={`/sequences/${e.sequence.id}`}><strong>{e.sequence.name}</strong></Link>
              <span class={`badge badge--enrol-${e.status}`}>{e.status === 'stopped' ? `Stopped: ${STOP_REASONS[e.stop_reason] ?? e.stop_reason}` : STATUS[e.status]}</span>
              {(e.status === 'active' || e.status === 'paused') && (
                <span class="row-actions">
                  <Button onClick={() => void act(() => api(`/enrolments/${e.id}/${e.status === 'paused' ? 'resume' : 'pause'}`, 'POST'))}>{e.status === 'paused' ? 'Carry on' : 'Pause'}</Button>
                  <Button variant="danger" onClick={() => void stop(e)}>Stop</Button>
                </span>
              )}
            </div>
            <ol class="enrolment__steps">
              {e.steps.map((s) => (
                <li key={s.id} class={`enrolment-step enrolment-step--${s.status}`}>
                  <span class="small">
                    <strong>{s.type === 'task' ? s.task_title : s.subject}</strong>{' '}
                    <span class="muted">{STEP_STATUS[s.status]}{s.status === 'scheduled' ? ` · ${formatDate(s.scheduled_at)}` : s.completed_at ? ` · ${formatDate(s.completed_at)}` : ''}{s.edited ? ' · edited' : ''}</span>
                  </span>
                  {s.type === 'email' && s.status === 'scheduled' && <> <button type="button" class="link-btn small" onClick={() => setEditing(s)}>Edit for them</button></>}
                </li>
              ))}
            </ol>
          </section>
        ))
      )}</Loading>
      {editing && <StepDraft key={editing.id} step={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); changed(); }} />}
    </>
  );
}

/** One coming email, changed for this person only. */
function StepDraft({ step, onSaved, onClose }: { step: EnrolmentStep; onSaved: () => void; onClose: () => void }) {
  const [subject, setSubject] = useState(step.subject);
  const [body, setBody] = useState(step.body);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/enrolment-steps/${step.id}`, 'PATCH', { subject, body });
    onSaved();
  });
  return (
    <FormBox title="Edit this email for them" intro="Only this person’s copy changes." action="Save" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <Field label="Subject" value={subject} onValue={setSubject} required />
      <TextArea label="Message" value={body} onValue={setBody} rows={10} required />
    </FormBox>
  );
}
