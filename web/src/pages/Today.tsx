/** Today: what's overdue, what's due today, what's coming, and emails to check. The app's home. */

import { Pages, Tabs, type Tab } from '@studioapps/ui';
import { Fragment } from 'preact';
import { useEffect, useState } from 'preact/hooks';
import { api, type Task } from '../api';
import { useTitle } from '../hooks';
import { usePath } from '../router';
import { DueQueue } from '../sequences';
import { useSession } from '../session';
import { TaskBox, TaskRow, tasksChanged } from '../tasks';
import { Button, EmptyState, Loading, PageHeader, useLoad } from '../ui';

const GROUPS: Array<[Task['state'], string]> = [
  ['overdue', 'Overdue'], ['today', 'Today'], ['upcoming', 'Coming up'], ['undated', 'No date'],
];

export function Today() {
  useTitle('Today');
  const { session } = useSession();
  const path = usePath();
  const [who, setWho] = useState('me');
  const [adding, setAdding] = useState(false);
  const hour = new Date().getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const tabs: Tab[] = [
    ['/today', 'To do', () => <ToDo who={who} />],
    ['/today/emails', 'Emails to check', () => <DueQueue mine={who === 'me'} />],
    ['/today/done', 'Done', () => <Done who={who} />],
  ];
  return (
    <>
      <PageHeader title="Today" intro={`${greeting}, ${session.user.name || session.user.email}.`}
                  actions={(
                    <>
                      <div class="segmented">
                        <button type="button" class={who === 'me' ? 'is-active' : ''} aria-pressed={who === 'me'} onClick={() => setWho('me')}>Mine</button>
                        <button type="button" class={who === 'all' ? 'is-active' : ''} aria-pressed={who === 'all'} onClick={() => setWho('all')}>Everyone’s</button>
                      </div>
                      <Button variant="primary" onClick={() => setAdding(true)}>Add task</Button>
                    </>
                  )} />
      <Tabs label="Today" tabs={tabs} address={path} />
      {adding && <TaskBox onClose={() => setAdding(false)} onAdded={() => setAdding(false)} />}
    </>
  );
}

function useTasks(url: string): ReturnType<typeof useLoad<{ data: Task[] }>> {
  const [result, reload] = useLoad(() => api<{ data: Task[] }>(url), [url]);
  useEffect(() => {
    tasksChanged.addEventListener('change', reload);
    return () => tasksChanged.removeEventListener('change', reload);
  }, []);
  return [result, reload];
}

function ToDo({ who }: { who: string }) {
  const [result, reload] = useTasks(`/tasks?view=open&assignee=${who}&limit=1000`);
  return <Loading result={result}>{() => {
    if (result.state !== 'ready') return null;
    const items = GROUPS.flatMap(([state]) => result.data.data.filter((t) => t.state === state));
    if (!items.length) return <EmptyState title="Nothing to do"><p>Press Add task, or set a follow-up from someone’s page.</p></EmptyState>;
    const many = (state: Task['state']) => items.filter((t) => t.state === state).length;
    return (
      <Pages items={items} row={66} head={60}>
        {(shown) => (
          <div class="card task-list">
            {GROUPS.map(([state, label]) => {
              const group = shown.filter((t) => t.state === state);
              return group.length > 0 && (
                <Fragment key={state}>
                  <h2 class={`task-group task-group--${state}`}>{label} <span class="tabs__count">{many(state)}</span></h2>
                  <ul>{group.map((t) => <TaskRow key={t.id} task={t} onChanged={reload} />)}</ul>
                </Fragment>
              );
            })}
          </div>
        )}
      </Pages>
    );
  }}</Loading>;
}

function Done({ who }: { who: string }) {
  const [result, reload] = useTasks(`/tasks?view=done&assignee=${who}&limit=200`);
  return <Loading result={result}>{() => result.state === 'ready' && (
    result.data.data.length === 0 ? <EmptyState title="Nothing ticked off yet"><p>Tasks you finish show here.</p></EmptyState> : (
      <Pages items={result.data.data} row={64} head={24}>
        {(shown) => <ul class="card task-list">{shown.map((t) => <TaskRow key={t.id} task={t} onChanged={reload} />)}</ul>}
      </Pages>
    )
  )}</Loading>;
}
