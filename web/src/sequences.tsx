/** Sequence pieces used on several screens: the Due today queue and a person's sequences. */

import { useEffect, useState } from 'preact/hooks';
import { api, type Enrolment, type QueueItem, type Sequence } from './api';
import { Link } from './router';
import { announceTasks, tasksChanged } from './tasks';
import { Button, formatDate, Notice, useLoad } from './ui';

export const STOP_REASONS: Record<string, string> = {
  reply: 'they replied', deal_closed: 'the deal closed', do_not_contact: 'asked not to be contacted',
  bounce: 'email bounced', manual: 'stopped by hand', send_failed: "an email couldn't be sent",
};

/** Drafts from sequences waiting for you: check, edit and send, or skip. */
export function DueQueue({ mine }: { mine: boolean }) {
  const [result, reload] = useLoad(() => api<{ data: QueueItem[] }>(`/sequences/queue?mine=${mine}`), [mine]);
  useEffect(() => {
    const again = () => reload();
    tasksChanged.addEventListener('change', again);
    return () => tasksChanged.removeEventListener('change', again);
  }, []);
  if (result.state !== 'ready' || result.data.data.length === 0) return null;
  return (
    <section class="card due-queue">
      <h2 class="card__title">Emails to check and send <span class="tabs__count">{result.data.data.length}</span></h2>
      <p class="muted small">From your sequences. Make each one right for the person, then send it.</p>
      <ul class="due-list">{result.data.data.map((item) => <Draft key={item.id} item={item} onDone={() => { reload(); announceTasks(); }} />)}</ul>
    </section>
  );
}

function Draft({ item, onDone }: { item: QueueItem; onDone: () => void }) {
  const [open, setOpen] = useState(item.status === 'failed');
  const [subject, setSubject] = useState(item.subject);
  const [body, setBody] = useState(item.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(item.status === 'failed' ? item.error : null);
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await work(); onDone(); } catch (e) { setError(e instanceof Error ? (e as { summary?: string }).summary ?? e.message : String(e)); } finally { setBusy(false); }
  };
  return (
    <li class={`draft${open ? ' is-open' : ''}`}>
      <button type="button" class="draft__head" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span><strong>{item.person.name}</strong>{item.person.organisation && <span class="muted"> · {item.person.organisation}</span>}</span>
        <span class="draft__subject">{subject}</span>
        <span class="muted small">{item.sequence.name} · step {item.step_number} of {item.steps}</span>
      </button>
      {open && (
        <div class="draft__body">
          <p class="small muted">To {item.person.email} · <Link href={`/people/${item.person.id}`}>open {item.person.name}</Link></p>
          <input value={subject} onInput={(e) => setSubject(e.currentTarget.value)} aria-label="Subject" />
          <textarea rows={7} value={body} onInput={(e) => setBody(e.currentTarget.value)} aria-label="Message" />
          {error && <Notice tone="error">{error}</Notice>}
          <div class="actions">
            <Button variant="primary" busy={busy} disabled={!subject.trim() || !body.trim()}
                    onClick={() => void act(() => api(`/enrolment-steps/${item.id}/send`, 'POST', { subject, body }))}>Send</Button>
            <Button busy={busy} onClick={() => void act(() => api(`/enrolment-steps/${item.id}/skip`, 'POST'))}>Skip this one</Button>
          </div>
        </div>
      )}
    </li>
  );
}

const STEP_STATUS: Record<string, string> = {
  scheduled: 'planned', due: 'waiting for you', sent: 'sent', done: 'done', skipped: 'skipped', failed: 'failed',
  cancelled: 'cancelled', waiting: 'waiting on MailStudio',
};

/** A person's sequences: where they're up to, what's next, and adding them to one. */
export function SequencesPanel({ personId, canEmail, onChange }: { personId: string; canEmail: boolean; onChange?: () => void }) {
  const [result, reload] = useLoad(() => api<{ data: Enrolment[] }>(`/enrolments?person_id=${personId}`), [personId]);
  const [all] = useLoad(() => api<{ data: Sequence[] }>('/sequences'));
  const [choice, setChoice] = useState('');
  const [message, setMessage] = useState<{ tone: 'error' | 'success'; text: string } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState({ subject: '', body: '' });
  const act = async (work: () => Promise<unknown>) => {
    setMessage(null);
    try { await work(); reload(); announceTasks(); onChange?.(); } catch (e) { setMessage({ tone: 'error', text: e instanceof Error ? (e as { summary?: string }).summary ?? e.message : String(e) }); }
  };
  const enrol = () => act(async () => {
    const r = await api<{ enrolled: unknown[]; skipped: Array<{ reason: string }> }>('/enrolments', 'POST', { sequence_id: choice, person_ids: [personId] });
    if (r.skipped.length) throw new Error(`Not added: ${r.skipped[0]!.reason}.`);
    setChoice('');
  });
  const active = (all.state === 'ready' ? all.data.data : []).filter((s) => s.status === 'active');
  return (
    <section class="card">
      <h2 class="card__title">Sequences</h2>
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      {result.state === 'ready' && result.data.data.map((e) => (
        <div key={e.id} class="enrolment">
          <div class="enrolment__head">
            <Link href={`/sequences/${e.sequence.id}`}><strong>{e.sequence.name}</strong></Link>
            <span class={`badge badge--enrol-${e.status}`}>{e.status === 'stopped' ? `stopped: ${STOP_REASONS[e.stop_reason] ?? e.stop_reason}` : e.status}</span>
          </div>
          <ol class="enrolment__steps">
            {e.steps.map((s) => (
              <li key={s.id} class={`enrolment-step enrolment-step--${s.status}`}>
                <span class="small">
                  <strong>{s.type === 'task' ? s.task_title : s.subject}</strong>{' '}
                  <span class="muted">{STEP_STATUS[s.status]}{s.status === 'scheduled' ? ` · ${formatDate(s.scheduled_at)}` : s.completed_at ? ` · ${formatDate(s.completed_at)}` : ''}{s.edited ? ' · edited' : ''}</span>
                </span>
                {s.type === 'email' && s.status === 'scheduled' && editing !== s.id && (
                  <button type="button" class="link-btn small" onClick={() => { setEditing(s.id); setDraft({ subject: s.subject, body: s.body }); }}>Edit for them</button>
                )}
                {editing === s.id && (
                  <div class="form inset">
                    <input value={draft.subject} onInput={(ev) => setDraft({ ...draft, subject: ev.currentTarget.value })} aria-label="Subject" />
                    <textarea rows={5} value={draft.body} onInput={(ev) => setDraft({ ...draft, body: ev.currentTarget.value })} aria-label="Message" />
                    <div class="actions">
                      <Button variant="primary" onClick={() => void act(async () => { await api(`/enrolment-steps/${s.id}`, 'PATCH', draft); setEditing(null); })}>Save</Button>
                      <Button onClick={() => setEditing(null)}>Cancel</Button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ol>
          {(e.status === 'active' || e.status === 'paused') && (
            <div class="row-actions">
              <Button onClick={() => void act(() => api(`/enrolments/${e.id}/${e.status === 'paused' ? 'resume' : 'pause'}`, 'POST'))}>{e.status === 'paused' ? 'Carry on' : 'Pause'}</Button>
              <Button variant="danger" onClick={() => confirm(`Take them out of “${e.sequence.name}”?`) && void act(() => api(`/enrolments/${e.id}/stop`, 'POST'))}>Stop</Button>
            </div>
          )}
        </div>
      ))}
      {result.state === 'ready' && result.data.data.length === 0 && <p class="muted small">Not in any sequence.</p>}
      {active.length > 0 && (
        <div class="add-row">
          <select value={choice} onChange={(e) => setChoice(e.currentTarget.value)} aria-label="Sequence to add them to" disabled={!canEmail}>
            <option value="">Add to a sequence…</option>
            {active.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <Button disabled={!choice} onClick={() => void enrol()}>Add</Button>
        </div>
      )}
    </section>
  );
}
