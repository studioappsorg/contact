/** Your login: the email account messages to clients come from, and your snippets. */

import { useState } from 'preact/hooks';
import { api, type MailAccount, type Snippet } from '../api';
import { Button, Checkbox, Field, Loading, Notice, Select, TextArea, useLoad, useSubmit } from '../ui';

export function MailAccountCard() {
  const [result, reload] = useLoad(() => api<MailAccount>('/mail-account'));
  return <Loading result={result}>{() => result.state === 'ready' && <MailAccountForm initial={result.data} onSaved={reload} />}</Loading>;
}

function MailAccountForm({ initial, onSaved }: { initial: MailAccount; onSaved: () => void }) {
  const [v, setV] = useState({
    use_shared: initial.use_shared, host: initial.host ?? '', port: String(initial.port), username: initial.username ?? '',
    security: initial.security, from_name: initial.from_name ?? '', from_email: initial.from_email ?? '',
    signature: initial.signature ?? '', bcc_self: Boolean(initial.bcc_self),
    imap_host: initial.imap_host ?? '', imap_port: String(initial.imap_port), imap_username: initial.imap_username ?? '',
    imap_folder: initial.imap_folder,
  });
  const [password, setPassword] = useState('');
  const [imapPassword, setImapPassword] = useState('');
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const set = (patch: Partial<typeof v>) => { setV({ ...v, ...patch }); setMessage(null); };
  const preset = (key: string) => {
    const p = initial.presets[key];
    if (p) set({ host: p.host, port: String(p.port), security: p.security as MailAccount['security'], imap_host: p.imap_host ?? v.imap_host });
  };
  const save = useSubmit(async () => {
    await api('/mail-account', 'PUT', {
      ...v, port: Number(v.port) || 587, imap_port: Number(v.imap_port) || 993,
      ...(password ? { password } : {}), ...(imapPassword ? { imap_password: imapPassword } : {}),
    });
    setPassword(''); setImapPassword('');
    setMessage({ tone: 'success', text: 'Saved.' });
    onSaved();
  });
  const test = async () => {
    const r = await api<{ ok: boolean; message: string }>('/mail-account/test', 'POST');
    setMessage({ tone: r.ok ? 'success' : 'error', text: r.message });
  };
  return (
    <form class="card form-card mail-account" onSubmit={save.onSubmit}>
      <h2>Your email</h2>
      <p class="muted small">Emails you send to clients from ClientStudio come from this address, and show on their timeline.</p>
      {save.error && <Notice tone="error">{save.error}</Notice>}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      <div class="form-grid">
        <Field label="Name they see" id="mail-from-name" value={v.from_name} onValue={(from_name) => set({ from_name })} />
        <Field label="Your email address" type="email" value={v.from_email} onValue={(from_email) => set({ from_email })} required />
      </div>
      <Checkbox label="Send through the business's email settings" checked={v.use_shared} onChecked={(use_shared) => set({ use_shared })}
                hint="Settings → Email sending. Your address must be allowed to send there." />
      {!v.use_shared && (
        <>
          <Select label="Your provider" value="" onValue={preset}
                  options={[['', 'Choose to fill in the server…'], ['gmail', 'Gmail / Google Workspace'], ['outlook', 'Outlook / Microsoft 365'], ['postmark', 'Postmark'], ['mailgun', 'Mailgun'], ['smtp2go', 'SMTP2GO'], ['authsmtp', 'AuthSMTP']]}
                  hint="Gmail needs an app password, not your normal one. Microsoft 365 may need SMTP sending turned on by whoever runs it." />
          <div class="form-grid">
            <Field label="SMTP server" value={v.host} onValue={(host) => set({ host })} />
            <Field label="Port" type="number" value={v.port} onValue={(port) => set({ port })} />
            <Field label="Username" value={v.username} onValue={(username) => set({ username })} autoComplete="off" />
            <Field label="Password" type="password" value={password} onValue={setPassword} autoComplete="new-password"
                   hint={initial.password_set ? 'Saved. Type a new one to change it.' : ''} />
            <Select label="Security" value={v.security} onValue={(security) => set({ security: security as MailAccount['security'] })}
                    options={[['starttls', 'STARTTLS'], ['tls', 'TLS'], ['none', 'None (testing only)']]} />
          </div>
        </>
      )}
      <TextArea label="Signature" value={v.signature} onValue={(signature) => set({ signature })} rows={3} />
      <Checkbox label="Send me a copy of every email (Bcc)" checked={v.bcc_self} onChecked={(bcc_self) => set({ bcc_self })} />
      <details class="guide" open={Boolean(v.imap_host)}>
        <summary>Read replies (IMAP)</summary>
        <p class="muted small">So replies show on the timeline and stop sequences. ClientStudio only reads mail from people you have in it.</p>
        <div class="form-grid">
          <Field label="IMAP server" value={v.imap_host} onValue={(imap_host) => set({ imap_host })} />
          <Field label="IMAP port" type="number" value={v.imap_port} onValue={(imap_port) => set({ imap_port })} />
          <Field label="IMAP username" value={v.imap_username} onValue={(imap_username) => set({ imap_username })} autoComplete="off" />
          <Field label="IMAP password" type="password" value={imapPassword} onValue={setImapPassword} autoComplete="new-password"
                 hint={initial.imap_password_set ? 'Saved. Type a new one to change it.' : 'Often the same as above.'} />
          <Field label="Folder" value={v.imap_folder} onValue={(imap_folder) => set({ imap_folder })} />
        </div>
        {initial.imap_error && <Notice tone="error">Last check: {initial.imap_error}</Notice>}
        {initial.imap_checked_at && !initial.imap_error && <p class="muted small">Last checked {new Date(initial.imap_checked_at).toLocaleString()}.</p>}
      </details>
      <div class="actions">
        <Button type="submit" variant="primary" busy={save.busy}>Save</Button>
        <Button disabled={!initial.configured} onClick={() => void test()}>Send myself a test</Button>
      </div>
    </form>
  );
}

export function SnippetsCard() {
  const [result, reload] = useLoad(() => api<{ data: Snippet[] }>('/snippets'));
  const [editing, setEditing] = useState<Snippet | null>(null);
  const [name, setName] = useState('');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const open = (s: Snippet | null) => { setEditing(s ?? { id: '', name: '', subject: '', body: '', shared: true, owner_user_id: null }); setName(s?.name ?? ''); setSubject(s?.subject ?? ''); setBody(s?.body ?? ''); };
  const save = useSubmit(async () => {
    if (editing?.id) await api(`/snippets/${editing.id}`, 'PUT', { name, subject, body, shared: true });
    else await api('/snippets', 'POST', { name, subject, body, shared: true });
    setEditing(null);
    reload();
  });
  return (
    <section class="card form-card">
      <h2>Snippets</h2>
      <p class="muted small">Emails you send often. Shared with everyone in the account. Use fields like {'{{first_name}}'}.</p>
      <Loading result={result}>{() => result.state === 'ready' && (
        <ul class="plain-list">
          {result.data.data.map((s) => (
            <li key={s.id}>
              <span><strong>{s.name}</strong> <span class="muted small">{s.subject}</span></span>
              <span class="row-actions">
                <Button onClick={() => open(s)}>Edit</Button>
                <Button variant="danger" onClick={() => confirm(`Delete “${s.name}”?`) && void api(`/snippets/${s.id}`, 'DELETE').then(reload)}>Delete</Button>
              </span>
            </li>
          ))}
        </ul>
      )}</Loading>
      {editing ? (
        <form class="form inset" onSubmit={save.onSubmit}>
          <Field label="Name" value={name} onValue={setName} required />
          <Field label="Subject" value={subject} onValue={setSubject} />
          <TextArea label="Message" value={body} onValue={setBody} rows={6} required />
          {save.error && <Notice tone="error">{save.error}</Notice>}
          <div class="actions"><Button type="submit" variant="primary" busy={save.busy}>Save snippet</Button><Button onClick={() => setEditing(null)}>Cancel</Button></div>
        </form>
      ) : <div><Button onClick={() => open(null)}>New snippet</Button></div>}
    </section>
  );
}
