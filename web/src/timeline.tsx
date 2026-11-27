/** The activity timeline with its quick-log bar: Note · Call · Meeting. */

import { useEffect, useState } from 'preact/hooks';
import { tasksChanged } from './tasks';
import { api, type Activity, type ActivityType } from './api';
import { StudioBridge } from './bridge';
import { Link } from './router';
import { Button, formatDate, Notice, usePaged } from './ui';

const ICONS: Record<ActivityType, string> = {
  note: '✎', call: '☏', meeting: '◷', email: '✉', task: '✓', system: '•', external: '↗',
};
const FILTERS: Array<[string, string]> = [
  ['', 'All'], ['note', 'Notes'], ['call', 'Calls'], ['meeting', 'Meetings'], ['email', 'Emails'],
  ['task', 'Tasks'], ['external', 'Other apps'], ['system', 'Changes'],
];
const APP_NAMES: Record<string, string> = {
  mail: 'MailStudio', ledger: 'LedgerStudio', forms: 'FormStudio', booking: 'BookingStudio',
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

export function Timeline({ path, links, showPerson = false, onChange, refreshKey = '', onReply }: {
  path: string; links: TimelineLinks; showPerson?: boolean; onChange?: () => void;
  /** Reply to an email entry (person pages). */
  onReply?: (activity: Activity) => void;
  /** Changes when the record changes elsewhere on the page, so new system entries show. */
  refreshKey?: string;
}) {
  const [filter, setFilter] = useState('');
  const [version, setVersion] = useState(0);
  const list = usePaged<Activity>(`${path}?types=${filter}&v=${version}-${encodeURIComponent(refreshKey)}`, 25);
  const refresh = () => { setVersion((v) => v + 1); onChange?.(); };
  useEffect(() => {
    const again = () => setVersion((v) => v + 1);
    tasksChanged.addEventListener('change', again);
    return () => tasksChanged.removeEventListener('change', again);
  }, []);
  return (
    <section class="card timeline">
      <QuickLog links={links} onLogged={refresh} />
      <div class="chips" role="tablist" aria-label="Show">
        {FILTERS.map(([value, label]) => (
          <button key={value} type="button" role="tab" aria-selected={filter === value}
                  class={`chip${filter === value ? ' is-active' : ''}`} onClick={() => setFilter(value)}>{label}</button>
        ))}
      </div>
      {list.error && <Notice tone="error">{list.error}</Notice>}
      {list.state === 'loading' && <p class="muted">Loading…</p>}
      {list.state === 'ready' && list.items.length === 0 && <p class="muted timeline__empty">Nothing here yet.</p>}
      <ol class="timeline__list">
        {list.items.map((a) => <Entry key={a.id} activity={a} showPerson={showPerson} onChanged={refresh} onReply={onReply} />)}
      </ol>
      {list.hasMore && <div class="more"><Button busy={list.loadingMore} onClick={list.more}>Show older</Button></div>}
    </section>
  );
}

function QuickLog({ links, onLogged }: { links: TimelineLinks; onLogged: () => void }) {
  const [type, setType] = useState<'note' | 'call' | 'meeting'>('note');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [when, setWhen] = useState(localNow());
  const [whenChanged, setWhenChanged] = useState(false);
  const [duration, setDuration] = useState('');
  const [direction, setDirection] = useState<'out' | 'in'>('out');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (event: Event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api('/activities', 'POST', {
        type, subject, body, ...links,
        occurred_at: whenChanged ? new Date(when).toISOString() : null,
        duration_minutes: duration ? Number(duration) : null,
        direction: type === 'call' ? direction : null,
      });
      setSubject(''); setBody(''); setDuration(''); setWhen(localNow()); setWhenChanged(false);
      onLogged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form class="quick-log" onSubmit={(e) => void save(e)}>
      <div class="segmented" role="tablist" aria-label="Log a">
        {(['note', 'call', 'meeting'] as const).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={type === t} class={type === t ? 'is-active' : ''}
                  onClick={() => setType(t)}>{ICONS[t]} {t[0]!.toUpperCase() + t.slice(1)}</button>
        ))}
      </div>
      {type !== 'note' && (
        <input class="quick-log__subject" value={subject} onInput={(e) => setSubject(e.currentTarget.value)}
               placeholder={type === 'call' ? 'What was the call about?' : 'Meeting title'} aria-label="Subject" />
      )}
      <textarea rows={type === 'note' ? 3 : 2} value={body} onInput={(e) => setBody(e.currentTarget.value)} aria-label="Details"
                placeholder={type === 'note' ? 'Write a note…' : 'Notes from it (optional)'} />
      <div class="quick-log__row">
        <label class="small">When <input type="datetime-local" value={when} onInput={(e) => { setWhen(e.currentTarget.value); setWhenChanged(true); }} /></label>
        {type !== 'note' && (
          <label class="small">Minutes <input type="number" min="0" class="quick-log__minutes" value={duration}
                                               onInput={(e) => setDuration(e.currentTarget.value)} /></label>
        )}
        {type === 'call' && (
          <select value={direction} onChange={(e) => setDirection(e.currentTarget.value as 'in' | 'out')} aria-label="Direction">
            <option value="out">I called them</option>
            <option value="in">They called</option>
          </select>
        )}
        <Button type="submit" variant="primary" busy={busy} disabled={!(subject.trim() || body.trim())}>
          Log {type}
        </Button>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
    </form>
  );
}

function Entry({ activity: a, showPerson, onChanged, onReply }: {
  activity: Activity; showPerson: boolean; onChanged: () => void; onReply?: (a: Activity) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState(a.body);
  const [subject, setSubject] = useState(a.subject);
  const save = async () => {
    await api(`/activities/${a.id}`, 'PATCH', { body, subject });
    setEditing(false);
    onChanged();
  };
  const remove = async () => {
    if (!confirm('Delete this entry?')) return;
    await api(`/activities/${a.id}`, 'DELETE');
    onChanged();
  };
  const appName = APP_NAMES[a.source_app];
  return (
    <li class={`entry entry--${a.type}`}>
      <span class="entry__icon" aria-hidden="true">{ICONS[a.type]}</span>
      <div class="entry__main">
        <div class="entry__head">
          <strong>{a.subject || (a.type === 'note' ? 'Note' : a.type[0]!.toUpperCase() + a.type.slice(1))}</strong>
          {(a.type === 'call' || a.type === 'email') && a.direction && <span class="muted small">{a.type === 'email' ? (a.direction === 'in' ? 'received' : 'sent') : a.direction === 'in' ? 'incoming' : 'outgoing'}</span>}
          {a.duration_minutes ? <span class="muted small">{a.duration_minutes} min</span> : null}
          {showPerson && a.person && <span class="small">with <Link href={`/people/${a.person.id}`}>{a.person.name}</Link></span>}
          {a.deal && <span class="small">· <Link href={`/deals/${a.deal.id}`}>{a.deal.title}</Link></span>}
        </div>
        {editing ? (
          <div class="form">
            {a.type !== 'note' && <input value={subject} onInput={(e) => setSubject(e.currentTarget.value)} aria-label="Subject" />}
            <textarea rows={3} value={body} onInput={(e) => setBody(e.currentTarget.value)} aria-label="Details" />
            <div class="actions"><Button variant="primary" onClick={() => void save()}>Save</Button><Button onClick={() => setEditing(false)}>Cancel</Button></div>
          </div>
        ) : a.body && <p class="pre entry__body">{a.body}</p>}
        <div class="entry__meta muted small">
          {a.user_name} · {formatDate(a.occurred_at)}
          {appName && a.source_url && <> · <button type="button" class="link-btn" onClick={() => StudioBridge.open(a.source_app, a.source_url)}>Open in {appName}</button></>}
          {a.type === 'email' && onReply && <> · <button type="button" class="link-btn" onClick={() => onReply(a)}>Reply</button></>}
          {a.editable && !editing && <> · <button type="button" class="link-btn" onClick={() => setEditing(true)}>Edit</button> · <button type="button" class="link-btn" onClick={() => void remove()}>Delete</button></>}
        </div>
      </div>
    </li>
  );
}
