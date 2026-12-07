/** Your own login: name and password (StudioHub's, behind it), digest, email account and snippets. */

import { useState } from 'preact/hooks';
import { api } from '../api';
import { useTitle } from '../hooks';
import { useHub, useSession } from '../session';
import { MailAccountCard, SnippetsCard } from './AccountEmail';
import { Button, Checkbox, Field, Loading, Notice, PageHeader, Select, useLoad, useSubmit } from '../ui';

export function Account() {
  return useHub() ? <YourEmail /> : <YourLogin />;
}

/** Behind StudioHub: your name and password are the hub's; these are Contact's own. */
function YourEmail() {
  useTitle('Your email');
  const { session } = useSession();
  return (
    <>
      <PageHeader title="Your email" intro={session.user.email} />
      <div class="settings account-email">
        <Digest />
        <MailAccountCard />
        <SnippetsCard />
      </div>
    </>
  );
}

function YourLogin() {
  useTitle('Your login');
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
      <PageHeader title="Your login" intro={session.user.email} />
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
        <Digest />
      </div>
      <div class="settings account-email">
        <MailAccountCard />
        <SnippetsCard />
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
      <h2>Daily digest</h2>
      {save.error && <Notice tone="error">{save.error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Checkbox label="Email me my overdue tasks and today's each morning" checked={enabled}
                onChecked={(v) => { setEnabled(v); setSaved(false); }} hint="Only on days with something due. Uses the account's email settings." />
      <Select label="Send at" value={hour} onValue={(h) => { setHour(h); setSaved(false); }} options={HOURS} />
      <div><Button type="submit" variant="primary" busy={save.busy}>Save</Button></div>
    </form>
  );
}
