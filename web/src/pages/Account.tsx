/** Your own login: name and password (StudioHub's, behind it), digest, email account and snippets. */

import { Tabs, type Tab } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api } from '../api';
import { useTitle } from '../hooks';
import { usePath } from '../router';
import { useHub, useSession } from '../session';
import { MailAccountCard, SnippetsCard } from './AccountEmail';
import { Button, Checkbox, Field, Loading, Notice, PageHeader, Select, useLoad, useSubmit } from '../ui';

export function Account() {
  const hub = useHub();
  const path = usePath();
  const { session } = useSession();
  const title = hub ? 'Your email' : 'Your login';
  useTitle(title);
  if (!session.account) return <><PageHeader title={title} intro={session.user.email} /><You /></>;
  // Behind StudioHub your name and password are the hub's; the rest is Contact's own.
  const tabs: Tab[] = [
    ...(hub ? [] : [['/account', 'You', () => <You />] satisfies Tab]),
    [hub ? '/account' : '/account/email', 'Your email', () => <MailAccountCard />],
    ['/account/digest', 'Morning email', () => <Digest />],
    ['/account/snippets', 'Snippets', () => <SnippetsCard />],
  ];
  return (
    <>
      <PageHeader title={title} intro={session.user.email} />
      <Tabs label={title} tabs={tabs} address={path} />
    </>
  );
}

function You() {
  const { session, updateUser } = useSession();
  const [name, setName] = useState(session.user.name);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [message, setMessage] = useState<string | null>(null);
  const profile = useSubmit(async () => {
    updateUser(await api('/auth/me', 'PATCH', { name }));
    setMessage('Name saved.');
  });
  const password = useSubmit(async () => {
    await api('/auth/password', 'POST', { current_password: current, new_password: next });
    setCurrent(''); setNext('');
    setMessage('Password changed. Other sessions have been logged out.');
  });
  return (
    <>
      {message && <Notice tone="success">{message}</Notice>}
      <div class="columns">
        <form class="card form-card" onSubmit={profile.onSubmit}>
          <h2>Name</h2>
          {profile.error && <Notice tone="error">{profile.error}</Notice>}
          <Field label="Your name" value={name} onValue={setName} required />
          <div><Button type="submit" variant="primary" busy={profile.busy}>Save</Button></div>
        </form>
        <form class="card form-card" onSubmit={password.onSubmit}>
          <h2>Password</h2>
          {password.error && <Notice tone="error">{password.error}</Notice>}
          <Field label="Current password" type="password" value={current} onValue={setCurrent} required autoComplete="current-password" />
          <Field label="New password" type="password" value={next} onValue={setNext} required autoComplete="new-password" hint="At least 10 characters." />
          <div><Button type="submit" variant="primary" busy={password.busy}>Change password</Button></div>
        </form>
      </div>
    </>
  );
}

const HOURS: Array<[string, string]> = Array.from({ length: 24 }, (_, h) => [String(h), `${String(h).padStart(2, '0')}:00`]);

function Digest() {
  const [result] = useLoad(() => api<{ enabled: boolean; hour: number }>('/digest'));
  return <Loading result={result}>{() => result.state === 'ready' && <DigestForm initial={result.data} />}</Loading>;
}

function DigestForm({ initial }: { initial: { enabled: boolean; hour: number } }) {
  const [enabled, setEnabled] = useState(initial.enabled);
  const [hour, setHour] = useState(String(initial.hour));
  const [saved, setSaved] = useState(false);
  const save = useSubmit(async () => {
    await api('/digest', 'PUT', { enabled, hour: Number(hour) });
    setSaved(true);
  });
  return (
    <form class="card form-card" onSubmit={save.onSubmit}>
      <h2>Morning email</h2>
      {save.error && <Notice tone="error">{save.error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Checkbox label="Email me my overdue tasks and today's each morning" checked={enabled}
                onChecked={(v) => { setEnabled(v); setSaved(false); }} hint="Only on days with something due. " />
      <Select label="Send at" value={hour} onValue={(h) => { setHour(h); setSaved(false); }} options={HOURS} />
      <div><Button type="submit" variant="primary" busy={save.busy}>Save</Button></div>
    </form>
  );
}
