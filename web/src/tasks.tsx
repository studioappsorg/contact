/** Tasks: the add-task form, task rows and the panel on record pages. */

import { useEffect, useState } from 'preact/hooks';
import { Pages } from '@studioapps/ui';
import { dateLocale } from './accountSettings';
import { api, type Task } from './api';
import { ask, askFor, FormBox } from './box';
import { PersonPicker } from './components';
import { memberName, useMembers } from './hooks';
import { Link } from './router';
import { useSession } from './session';
import { Button, describe, EmptyState, Field, Loading, Notice, Select, useLoad, useSubmit } from './ui';

/** Fired whenever a task changes, so badges and lists elsewhere refresh. */
export const tasksChanged = new EventTarget();
export const announceTasks = () => tasksChanged.dispatchEvent(new Event('change'));

export function formatDue(t: Task): string {
  if (!t.due_date) return 'No date';
  const day = new Date(`${t.due_date}T00:00:00`);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((day.getTime() - today.getTime()) / 86_400_000);
  const label = diff === 0 ? 'Today' : diff === 1 ? 'Tomorrow' : diff === -1 ? 'Yesterday'
    : day.toLocaleDateString(dateLocale(), { weekday: diff > 0 && diff < 7 ? 'long' : undefined, day: 'numeric', month: 'short', year: day.getFullYear() !== today.getFullYear() ? 'numeric' : undefined });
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
    if (!(await ask(`Delete “${task.title}”?`, 'Delete it'))) return;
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

/** Add a task, in a box: what, when, who does it, and (when not on a record page) who it's about. */
export function TaskBox({ links, onAdded, onClose }: { links?: TaskLinks; onAdded: () => void; onClose: () => void }) {
  const { session } = useSession();
  const members = useMembers();
  const [title, setTitle] = useState('');
  const [date, setDate] = useState('');
  const [time, setTime] = useState('');
  const [assignee, setAssignee] = useState(session.user.id);
  const [priority, setPriority] = useState('normal');
  const [about, setAbout] = useState<{ id: string; name: string } | null>(null);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/tasks', 'POST', {
      title, due_date: date || null, due_time: date && time ? time : null, assignee_user_id: assignee || null, priority,
      ...links, ...(about ? { person_id: about.id } : {}),
    });
    announceTasks();
    onAdded();
  });
  return (
    <FormBox title="Add a task" action="Add task" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <Field label="What needs doing?" value={title} onValue={setTitle} required placeholder="e.g. Send the quote" />
      <div class="form-grid">
        <label class="field"><span>Day</span><input type="date" value={date} onInput={(e) => setDate(e.currentTarget.value)} /></label>
        <label class="field"><span>Time, if it matters</span><input type="time" value={time} disabled={!date} onInput={(e) => setTime(e.currentTarget.value)} /></label>
        <Select label="Who does it" value={assignee} onValue={setAssignee}
                options={[...members.map((m): [string, string] => [m.id, m.id === session.user.id ? 'Me' : m.name || m.email]), ['', 'No one yet']]} />
        <Select label="How important" value={priority} onValue={setPriority} options={[['normal', 'Normal'], ['high', 'High'], ['low', 'Low']]} />
      </div>
      {!links && (
        <div class="field"><span>Who it’s about, if anyone</span>
          {about
            ? <span class="tag tag--big">{about.name}<button type="button" aria-label="Clear" onClick={() => setAbout(null)}>×</button></span>
            : <PersonPicker onPick={(p) => setAbout({ id: p.id, name: p.name })} />}
        </div>
      )}
    </FormBox>
  );
}

/** Open tasks for a record, with quick follow-ups. */
export function TasksPanel({ links, query, onChange }: { links: TaskLinks; query: string; onChange?: () => void }) {
  const [result, reload] = useLoad(() => api<{ data: Task[] }>(`/tasks?view=open&${query}`), [query]);
  const [done, setDone] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const again = () => reload();
    tasksChanged.addEventListener('change', again);
    return () => tasksChanged.removeEventListener('change', again);
  }, []);
  const changed = () => { reload(); onChange?.(); };
  const followUp = async (days: number) => {
    setProblem(null);
    try {
      const t = await api<Task>('/tasks/follow-up', 'POST', { days, ...links });
      const due = formatDue(t);
      setDone(`Follow-up set for ${['Today', 'Tomorrow'].includes(due) ? due.toLowerCase() : due}.`);
      announceTasks();
      changed();
    } catch (e) {
      setProblem(describe(e));
    }
  };
  const custom = async () => {
    const days = await askFor({ title: 'Follow up later', label: 'In how many days?', yes: 'Set it', value: '14', type: 'number', min: 0, max: 3650 });
    if (days) void followUp(Math.round(Number(days)));
  };
  return (
    <>
      <div class="toolbar toolbar--plain">
        <span class="muted small">Follow up</span>
        <Button onClick={() => void followUp(1)}>Tomorrow</Button>
        <Button onClick={() => void followUp(3)}>In 3 days</Button>
        <Button onClick={() => void followUp(7)}>In a week</Button>
        <Button onClick={() => void custom()}>Other…</Button>
        <span class="toolbar__end"><Button variant="primary" onClick={() => setAdding(true)}>Add task</Button></span>
      </div>
      {problem && <Notice tone="error">{problem}</Notice>}
      {done && <Notice tone="success">{done}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <EmptyState title="No tasks"><p>Set a follow-up so you don’t forget.</p></EmptyState> : (
          <Pages items={result.data.data} row={64} head={24}>
            {(shown) => <ul class="card task-list">{shown.map((t) => <TaskRow key={t.id} task={t} onChanged={changed} showLink={!links.person_id} />)}</ul>}
          </Pages>
        )
      )}</Loading>
      {adding && <TaskBox links={links} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); changed(); }} />}
    </>
  );
}
