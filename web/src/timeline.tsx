/** The activity timeline: a page at a time, with boxes for logging a note, call or meeting. */

import { Modal, ServerPages } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { tasksChanged } from './tasks';
import { api, type Activity, type ActivityType } from './api';
import { openApp } from './apps';
import { ask, FormBox } from './box';
import { Link } from './router';
import { Button, describe, EmptyState, Field, formatDate, Select, TextArea, useSubmit } from './ui';

const ICONS: Record<ActivityType, string> = {
  note: '✎', call: '☏', meeting: '◷', email: '✉', task: '✓', system: '•', external: '↗',
};
const FILTERS: Array<[string, string]> = [
  ['', 'Everything'], ['note', 'Notes'], ['call', 'Calls'], ['meeting', 'Meetings'], ['email', 'Emails'],
  ['task', 'Tasks'], ['external', 'Other apps'], ['system', 'Changes'],
];
const APP_NAMES: Record<string, string> = {
  mail: 'Campaign', ledger: 'Ledger', forms: 'Forms', timekeeper: 'Timekeeper',
};

export interface TimelineLinks {
  person_id?: string;
  organisation_id?: string;
  deal_id?: string;
}

/** For "datetime-local" inputs: now, in local time. */
function localNow(): string {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

type Log = 'note' | 'call' | 'meeting';

export function Timeline({ path, links, showPerson = false, onChange, refreshKey = '', onReply }: {
  path: string; links: TimelineLinks; showPerson?: boolean; onChange?: () => void;
  /** Reply to an email entry (person pages). */
  onReply?: (activity: Activity) => void;
  /** Changes when the record changes elsewhere on the page, so new system entries show. */
  refreshKey?: string;
}) {
  const [filter, setFilter] = useState('');
  const [again, setAgain] = useState(0);
  const [logging, setLogging] = useState<Log | null>(null);
  const [open, setOpen] = useState<Activity | null>(null);
  const reread = () => setAgain((n) => n + 1);
  const changed = () => { setLogging(null); setOpen(null); reread(); onChange?.(); };
  useEffect(reread, [refreshKey]);
  useEffect(() => {
    tasksChanged.addEventListener('change', reread);
    return () => tasksChanged.removeEventListener('change', reread);
  }, []);
  return (
    <>
      <div class="toolbar toolbar--plain">
        <Button variant="primary" onClick={() => setLogging('note')}>Add note</Button>
        <Button onClick={() => setLogging('call')}>Log call</Button>
        <Button onClick={() => setLogging('meeting')}>Log meeting</Button>
        <select class="toolbar__end" value={filter} aria-label="Show" onChange={(e) => setFilter(e.currentTarget.value)}>
          {FILTERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </div>
      <ServerPages<Activity> of={`${path} ${filter}`} again={again} row={72} head={24} problem={describe}
                             load={(limit, offset) => api(`${path}?types=${filter}&limit=${limit}&offset=${offset}`)}
                             empty={<EmptyState title="Nothing here yet"><p>Notes, calls, emails and what happens in the other apps show here.</p></EmptyState>}>
        {(shown) => (
          <ol class="card timeline__list">
            {shown.map((a) => <Entry key={a.id} activity={a} showPerson={showPerson} onOpen={() => setOpen(a)} />)}
          </ol>
        )}
      </ServerPages>
      {logging && <LogBox type={logging} links={links} onClose={() => setLogging(null)} onLogged={changed} />}
      {open && <EntryBox key={open.id} activity={open} onClose={() => setOpen(null)} onChanged={changed}
                         onReply={onReply && (() => { setOpen(null); onReply(open); })} />}
    </>
  );
}

const LOG_TITLES: Record<Log, string> = { note: 'Add a note', call: 'Log a call', meeting: 'Log a meeting' };

function LogBox({ type, links, onLogged, onClose }: { type: Log; links: TimelineLinks; onLogged: () => void; onClose: () => void }) {
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [when, setWhen] = useState(localNow());
  const [whenChanged, setWhenChanged] = useState(false);
  const [duration, setDuration] = useState('');
  const [direction, setDirection] = useState<'out' | 'in'>('out');
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/activities', 'POST', {
      type, subject, body, ...links,
      occurred_at: whenChanged && when ? new Date(when).toISOString() : null,
      duration_minutes: duration ? Number(duration) : null,
      direction: type === 'call' ? direction : null,
    });
    onLogged();
  });
  return (
    <FormBox title={LOG_TITLES[type]} action="Save" busy={busy} error={error} disabled={!(subject.trim() || body.trim())} onSubmit={onSubmit} onClose={onClose}>
      {type !== 'note' && <Field label="What it was about" value={subject} onValue={setSubject} />}
      <TextArea label={type === 'note' ? 'Note' : 'Anything to remember'} value={body} onValue={setBody} rows={5} />
      <div class="form-grid">
        <label class="field"><span>When</span><input type="datetime-local" value={when} onInput={(e) => { setWhen(e.currentTarget.value); setWhenChanged(true); }} /></label>
        {type !== 'note' && <Field label="How many minutes" type="number" min={0} value={duration} onValue={setDuration} placeholder="Optional" />}
        {type === 'call' && <Select label="Who called" value={direction} onValue={(d) => setDirection(d as 'in' | 'out')} options={[['out', 'I called them'], ['in', 'They called me']]} />}
      </div>
    </FormBox>
  );
}

const titleOf = (a: Activity) => a.subject || (a.type === 'note' ? 'Note' : a.type[0]!.toUpperCase() + a.type.slice(1));
const wayOf = (a: Activity) =>
  a.type === 'email' && a.direction ? (a.direction === 'in' ? 'received' : 'sent')
    : a.type === 'call' && a.direction ? (a.direction === 'in' ? 'they called' : 'you called') : '';

function Entry({ activity: a, showPerson, onOpen }: { activity: Activity; showPerson: boolean; onOpen: () => void }) {
  return (
    <li class={`entry entry--${a.type}`}>
      <span class="entry__icon" aria-hidden="true">{ICONS[a.type]}</span>
      <div class="entry__main">
        <div class="entry__head">
          <button type="button" class="entry__open" onClick={onOpen}>{titleOf(a)}</button>
          {showPerson && a.person && <span class="small">with <Link href={`/people/${a.person.id}`}>{a.person.name}</Link></span>}
          {a.deal && <span class="small">· <Link href={`/deals/${a.deal.id}`}>{a.deal.title}</Link></span>}
        </div>
        {a.body && <p class="entry__body">{a.body}</p>}
        <div class="entry__meta muted small">{[a.user_name, formatDate(a.occurred_at), wayOf(a), a.duration_minutes ? `${a.duration_minutes} min` : ''].filter(Boolean).join(' · ')}</div>
      </div>
    </li>
  );
}

/** All of one entry. Notes, calls and meetings can be changed here. */
function EntryBox({ activity: a, onChanged, onClose, onReply }: { activity: Activity; onChanged: () => void; onClose: () => void; onReply?: () => void }) {
  const [body, setBody] = useState(a.body);
  const [subject, setSubject] = useState(a.subject);
  const [problem, setProblem] = useState<string | null>(null);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/activities/${a.id}`, 'PATCH', { body, subject });
    onChanged();
  });
  const remove = async () => {
    if (!(await ask('Delete this entry?', 'Delete it'))) return;
    api(`/activities/${a.id}`, 'DELETE').then(onChanged).catch((e: unknown) => setProblem(describe(e)));
  };
  const meta = [a.user_name, formatDate(a.occurred_at), wayOf(a)].filter(Boolean).join(' · ');
  if (a.editable) {
    return (
      <FormBox title={titleOf(a)} intro={meta} action="Save" busy={busy} error={error ?? problem} onSubmit={onSubmit} onClose={onClose}
               extra={<Button variant="danger" onClick={() => void remove()}>Delete</Button>}>
        {a.type !== 'note' && <Field label="What it was about" value={subject} onValue={setSubject} />}
        <TextArea label={a.type === 'note' ? 'Note' : 'Anything to remember'} value={body} onValue={setBody} rows={8} />
      </FormBox>
    );
  }
  const app = APP_NAMES[a.source_app];
  return (
    <Modal title={titleOf(a)} intro={meta} onClose={onClose}>
      {a.body && <div class="ui-modal__body"><p class="pre">{a.body}</p></div>}
      <div class="ui-modal__foot">
        <Button onClick={onClose}>Close</Button>
        <span class="row-actions">
          {app && a.source_url && <Button onClick={() => openApp(a.source_app, a.source_url)}>Open in {app}</Button>}
          {a.type === 'email' && onReply && <Button variant="primary" onClick={onReply}>Reply</Button>}
        </span>
      </div>
    </Modal>
  );
}
