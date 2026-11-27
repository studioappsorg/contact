/** Today: what's overdue, what's due today, what's coming. The app's home. */

import { useEffect, useState } from 'preact/hooks';
import { api, type Task } from '../api';
import { useTitle } from '../hooks';
import { useSession } from '../session';
import { AddTask, TaskRow, tasksChanged } from '../tasks';
import { DueQueue } from '../sequences';
import { Loading, PageHeader, useLoad } from '../ui';
import { GettingStarted } from '../guide';

const GROUPS: Array<[Task['state'], string]> = [
  ['overdue', 'Overdue'], ['today', 'Today'], ['upcoming', 'Coming up'], ['undated', 'No date'],
];

export function Today() {
  useTitle('Today');
  const { session } = useSession();
  const [who, setWho] = useState('me');
  const [showDone, setShowDone] = useState(false);
  const [result, reload] = useLoad(() => api<{ data: Task[] }>(`/tasks?view=open&assignee=${who}&limit=500`), [who]);
  const [done, reloadDone] = useLoad(
    () => (showDone ? api<{ data: Task[] }>(`/tasks?view=done&assignee=${who}&limit=20`) : Promise.resolve({ data: [] })),
    [who, showDone],
  );
  useEffect(() => {
    const again = () => { reload(); reloadDone(); };
    tasksChanged.addEventListener('change', again);
    return () => tasksChanged.removeEventListener('change', again);
  }, []);
  const hour = new Date().getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  return (
    <>
      <PageHeader title="Today" intro={`${greeting}, ${session.user.name || session.user.email}.`}
                  actions={(
                    <div class="segmented">
                      <button type="button" class={who === 'me' ? 'is-active' : ''} onClick={() => setWho('me')}>Mine</button>
                      <button type="button" class={who === 'all' ? 'is-active' : ''} onClick={() => setWho('all')}>Everyone's</button>
                    </div>
                  )} />
      <GettingStarted />
      <DueQueue mine={who === 'me'} />
      <section class="card today-add"><AddTask onAdded={reload} pickPerson /></section>
      <Loading result={result}>{() => {
        if (result.state !== 'ready') return null;
        const items = result.data.data;
        if (!items.length) return <div class="empty"><h2>Nothing to do</h2><p>Add a task above, or set a follow-up from someone's page.</p></div>;
        return (
          <div class="today">
            {GROUPS.map(([state, label]) => {
              const group = items.filter((t) => t.state === state);
              if (!group.length) return null;
              return (
                <section key={state} class={`card today__group today__group--${state}`}>
                  <h2 class="card__title">{label} <span class="tabs__count">{group.length}</span></h2>
                  <ul class="task-list">{group.map((t) => <TaskRow key={t.id} task={t} onChanged={reload} />)}</ul>
                </section>
              );
            })}
          </div>
        );
      }}</Loading>
      <p class="more">
        <button type="button" class="link-btn" onClick={() => setShowDone(!showDone)}>{showDone ? 'Hide' : 'Show'} recently done</button>
      </p>
      {showDone && done.state === 'ready' && done.data.data.length > 0 && (
        <section class="card"><ul class="task-list">{done.data.data.map((t) => <TaskRow key={t.id} task={t} onChanged={() => { reload(); reloadDone(); }} />)}</ul></section>
      )}
    </>
  );
}
