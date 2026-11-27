/** Tasks: the add-task form, task rows, the panel on record pages and the hub badge. */

import { useEffect, useState } from 'preact/hooks';
import { api, type Task } from './api';
import { StudioBridge } from './bridge';
import { PersonPicker } from './components';
import { memberName, useMembers } from './hooks';
import { Link } from './router';
import { useSession } from './session';
import { Button, Notice, useLoad } from './ui';

/** Fired whenever a task changes, so badges and lists elsewhere refresh. */
export const tasksChanged = new EventTarget();
export const announceTasks = () => tasksChanged.dispatchEvent(new Event('change'));

/** Keeps the StudioHub tab badge showing overdue + due-today tasks for you. */
export function startTaskBadge(): () => void {
  const update = () => {
    void api<{ overdue: number; today: number; drafts: number }>('/tasks/summary')
      .then((c) => StudioBridge.setBadge(c.overdue + c.today + c.drafts))
      .catch(() => undefined);
  };
  update();
  const timer = setInterval(update, 60_000);
  tasksChanged.addEventListener('change', update);
  const off = StudioBridge.on('embedded', update);
  return () => { clearInterval(timer); tasksChanged.removeEventListener('change', update); off(); };
}

export function formatDue(t: Task): string {
  if (!t.due_date) return 'No date';
  const day = new Date(`${t.due_date}T00:00:00`);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((day.getTime() - today.getTime()) / 86_400_000);
  const label = diff === 0 ? 'Today' : diff === 1 ? 'Tomorrow' : diff === -1 ? 'Yesterday'
    : day.toLocaleDateString(undefined, { weekday: diff > 0 && diff < 7 ? 'long' : undefined, day: 'numeric', month: 'short', year: day.getFullYear() !== today.getFullYear() ? 'numeric' : undefined });
  return t.due_time ? `${label} ${t.due_time}` : label;
}

export function TaskRow({ task, onChanged, showLink = true }: { task: Task; onChanged: () => void; showLink?: boolean }) {
  const members = useMembers();
  const [busy, setBusy] = useState(false);
  const [ticked, setTicked] = useState(task.status === 'done');
  const toggle = async () => {
    const next = !ticked;
    setTicked(next); // show it straight away
    setBusy(true);
    try {
      await api(`/tasks/${task.id}/${next ? 'complete' : 'reopen'}`, 'POST');
      setTimeout(() => { announceTasks(); onChanged(); }, 350); // a moment to see the tick
    } catch {
      setTicked(!next);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!confirm(`Delete “${task.title}”?`)) return;
    await api(`/tasks/${task.id}`, 'DELETE');
    announceTasks();
    onChanged();
  };
  const reschedule = async (days: number) => {
    const d = new Date(); d.setDate(d.getDate() + days);
    const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    await api(`/tasks/${task.id}`, 'PATCH', { due_date: local });
    announceTasks();
    onChanged();
  };
  const about = task.person ?? task.organisation;
  return (
    <li class={`task task--${ticked ? 'done' : task.state} task--${task.priority}`}>
      <input type="checkbox" class="task__tick" checked={ticked} disabled={busy}
             aria-label={`${task.status === 'done' ? 'Untick' : 'Tick off'} ${task.title}`} onChange={() => void toggle()} />
      <div class="task__main">
        <span class="task__title">{task.priority === 'high' && <span class="task__flag" title="High priority">!</span>}{task.title}</span>
        <span class="task__meta small">
          <span class={`task__due task__due--${task.state}`}>{formatDue(task)}</span>
          {showLink && about && <> · <Link href={task.person ? `/people/${about.id}` : `/organisations/${about.id}`}>{about.name}</Link></>}
          {showLink && task.deal && <> · <Link href={`/deals/${task.deal.id}`}>{task.deal.title}</Link></>}
          {task.assignee_user_id && <span class="muted"> · {memberName(members, task.assignee_user_id)}</span>}
        </span>
        {task.notes && <span class="muted small pre">{task.notes}</span>}
      </div>
      {task.status === 'open' && (
        <span class="task__actions">
          <button type="button" class="link-btn small" onClick={() => void reschedule(1)} title="Move to tomorrow">Tomorrow</button>
          <button type="button" class="link-btn small" onClick={() => void reschedule(7)} title="Move a week on">+1 week</button>
          <button type="button" class="icon-btn" aria-label={`Delete ${task.title}`} title="Delete" onClick={() => void remove()}>✕</button>
        </span>
      )}
    </li>
  );
}

export interface TaskLinks {
  person_id?: string;
  organisation_id?: string;
  deal_id?: string;
}

/** Add a task: title, when, who does it, and (when not on a record page) who it's about. */
export function AddTask({ links, onAdded, pickPerson = false }: { links?: TaskLinks; onAdded: () => void; pickPerson?: boolean }) {
  const { session } = useSession();
  const members = useMembers();
  const [title, setTitle] = useState('');
  const [date, setDate] = useState('');
  const [time, setTime] = useState('');
  const [assignee, setAssignee] = useState(session.user.id);
  const [priority, setPriority] = useState('normal');
  const [about, setAbout] = useState<{ id: string; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: Event) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await api('/tasks', 'POST', {
        title, due_date: date || null, due_time: date && time ? time : null, assignee_user_id: assignee || null, priority,
        ...links, ...(about ? { person_id: about.id } : {}),
      });
      setTitle(''); setDate(''); setTime(''); setAbout(null);
      announceTasks();
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form class="add-task" onSubmit={(e) => void submit(e)}>
      <input class="add-task__title" value={title} onInput={(e) => setTitle(e.currentTarget.value)} placeholder="Add a task…" aria-label="New task" required />
      <div class="add-task__row">
        <input type="date" value={date} onInput={(e) => setDate(e.currentTarget.value)} aria-label="Due date" />
        <input type="time" value={time} disabled={!date} onInput={(e) => setTime(e.currentTarget.value)} aria-label="Due time" />
        <select value={assignee} onChange={(e) => setAssignee(e.currentTarget.value)} aria-label="Who does it">
          {members.map((m) => <option key={m.id} value={m.id}>{m.id === session.user.id ? 'Me' : m.name || m.email}</option>)}
          <option value="">No one</option>
        </select>
        <select value={priority} onChange={(e) => setPriority(e.currentTarget.value)} aria-label="Priority">
          <option value="normal">Normal</option><option value="high">High</option><option value="low">Low</option>
        </select>
        {pickPerson && (about
          ? <span class="tag">{about.name}<button type="button" aria-label="Clear" onClick={() => setAbout(null)}>×</button></span>
          : <PersonPicker placeholder="About someone? (optional)" onPick={(p) => setAbout({ id: p.id, name: p.name })} />)}
        <Button type="submit" variant="primary" busy={busy}>Add</Button>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
    </form>
  );
}

/** Open tasks for a record, with "Follow up in…" buttons. */
export function TasksPanel({ links, query, onChange }: { links: TaskLinks; query: string; onChange?: () => void }) {
  const [result, reload] = useLoad(() => api<{ data: Task[] }>(`/tasks?view=open&${query}`), [query]);
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => {
    const again = () => reload();
    tasksChanged.addEventListener('change', again);
    return () => tasksChanged.removeEventListener('change', again);
  }, []);
  const changed = () => { reload(); onChange?.(); };
  const followUp = async (days: number) => {
    const t = await api<Task>('/tasks/follow-up', 'POST', { days, ...links });
    setDone(`Follow-up set for ${formatDue(t).toLowerCase()}.`);
    announceTasks();
    changed();
  };
  const custom = () => {
    const raw = prompt('Follow up in how many days?', '14');
    const days = Number(raw);
    if (raw && Number.isFinite(days) && days >= 0) void followUp(Math.round(days));
  };
  return (
    <section class="card tasks-panel">
      <h2 class="card__title">Tasks</h2>
      <div class="follow-up">
        <span class="muted small">Follow up</span>
        <Button onClick={() => void followUp(1)}>Tomorrow</Button>
        <Button onClick={() => void followUp(3)}>In 3 days</Button>
        <Button onClick={() => void followUp(7)}>In a week</Button>
        <Button onClick={custom}>Other…</Button>
      </div>
      {done && <Notice tone="success">{done}</Notice>}
      {result.state === 'ready' && result.data.data.length > 0 && (
        <ul class="task-list">{result.data.data.map((t) => <TaskRow key={t.id} task={t} onChanged={changed} showLink={!links.person_id} />)}</ul>
      )}
      <AddTask links={links} onAdded={changed} />
    </section>
  );
}
