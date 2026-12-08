/** Your login: the email account messages to clients come from, and your snippets. */

import { Pages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type MailAccount, type Snippet } from '../api';
import { ask, FormBox } from '../box';
import { useHub } from '../session';
import { Button, Checkbox, describe, Field, formatDate, Loading, Notice, Parts, Select, TextArea, useLoad, useSubmit } from '../ui';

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
  // StudioHub sends for anyone without a mail server of their own.
  const [own, setOwn] = useState(!initial.through_hub);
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
      ...v, ...(own ? {} : { host: '', use_shared: false }), port: Number(v.port) || 587, imap_port: Number(v.imap_port) || 993,
      ...(password ? { password } : {}), ...(imapPassword ? { imap_password: imapPassword } : {}),
    });
    setPassword(''); setImapPassword('');
    setMessage({ tone: 'success', text: 'Saved.' });
    onSaved();
  });
  // Behind StudioHub, only for someone who already sends that way.
  const hub = useHub();
  const offerShared = !hub || initial.use_shared;
  const test = async () => {
    const r = await api<{ ok: boolean; message: string }>('/mail-account/test', 'POST');
    setMessage({ tone: r.ok ? 'success' : 'error', text: r.message });
  };
  return (
    <form class="card form-card mail-account" onSubmit={save.onSubmit}>
      {save.error && <Notice tone="error">{save.error}</Notice>}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      <Parts label="Your email" parts={[
        ['Sending', () => (
          <div class="form">
      {initial.through_hub && <p class="muted small">Emails go out from your business's address, with your name on them. Replies come to you.</p>}
      <div class="form-grid form-grid--even">
        <Field label="Name they see" id="mail-from-name" value={v.from_name} onValue={(from_name) => set({ from_name })} />
        <Field label={own ? 'Your email address' : 'Replies come to'} type="email" value={v.from_email} onValue={(from_email) => set({ from_email })} required />
        {own && !v.use_shared && <Select label="Your provider" value="" onValue={preset}
                  options={[['', 'Choose to fill in the server…'], ['gmail', 'Gmail / Google Workspace'], ['outlook', 'Outlook / Microsoft 365'], ['postmark', 'Postmark'], ['mailgun', 'Mailgun'], ['smtp2go', 'SMTP2GO'], ['authsmtp', 'AuthSMTP']]}
                  hint="Gmail needs an app password. Microsoft 365 may need SMTP sending turned on." />}
      </div>
      {own && offerShared && <Checkbox label="Send through the business's email settings" checked={v.use_shared} onChecked={(use_shared) => set({ use_shared })}
                hint="In Settings, under Email. Your address must be allowed to send there." />}
      {hub && <Checkbox label="Send from my own mail server instead" checked={own} onChecked={setOwn} />}
      {own && !v.use_shared && (
        <>
          <div class="form-grid form-grid--3">
            <Field label="SMTP server" value={v.host} onValue={(host) => set({ host })} />
            <Field label="Port" type="number" value={v.port} onValue={(port) => set({ port })} />
            <Select label="Security" value={v.security} onValue={(security) => set({ security: security as MailAccount['security'] })}
                    options={[['starttls', 'STARTTLS'], ['tls', 'TLS'], ['none', 'None (testing only)']]} />
          </div>
          <div class="form-grid">
            <Field label="Username" value={v.username} onValue={(username) => set({ username })} autoComplete="off" />
            <Field label="Password" type="password" value={password} onValue={setPassword} autoComplete="new-password"
                   hint={initial.password_set ? 'Saved. Type a new one to change it.' : ''} />
          </div>
        </>
      )}
          </div>
        )],
        ['Replies', () => (
          <div class="form">
        <p class="muted small">So replies show on the timeline and stop sequences. Contact only reads mail from people you have in it.</p>
        <div class="form-grid">
          <Field label="IMAP server" value={v.imap_host} onValue={(imap_host) => set({ imap_host })} />
          <Field label="IMAP port" type="number" value={v.imap_port} onValue={(imap_port) => set({ imap_port })} />
          <Field label="IMAP username" value={v.imap_username} onValue={(imap_username) => set({ imap_username })} autoComplete="off" />
          <Field label="IMAP password" type="password" value={imapPassword} onValue={setImapPassword} autoComplete="new-password"
                 hint={initial.imap_password_set ? 'Saved. Type a new one to change it.' : 'Often the same as above.'} />
          <Field label="Folder" value={v.imap_folder} onValue={(imap_folder) => set({ imap_folder })} />
        </div>
        {initial.imap_error && <Notice tone="error">Last check: {initial.imap_error}</Notice>}
        {initial.imap_checked_at && !initial.imap_error && <p class="muted small">Last checked {formatDate(initial.imap_checked_at)}.</p>}
          </div>
        )],
        ['Signature', () => (
          <div class="form">
      <TextArea label="Signature" value={v.signature} onValue={(signature) => set({ signature })} rows={3} />
      <Checkbox label="Send me a copy of every email (Bcc)" checked={v.bcc_self} onChecked={(bcc_self) => set({ bcc_self })} />
          </div>
        )],
      ]} />
      <div class="actions">
        <Button type="submit" variant="primary" busy={save.busy}>Save</Button>
        <Button disabled={!initial.configured} onClick={() => void test()}>Send myself a test</Button>
      </div>
    </form>
  );
}

export function SnippetsCard() {
  const [result, reload] = useLoad(() => api<{ data: Snippet[] }>('/snippets'));
  const [editing, setEditing] = useState<Snippet | 'new' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const remove = async (s: Snippet) => {
    if (!(await ask(`Delete “${s.name}”?`, 'Delete it'))) return;
    api(`/snippets/${s.id}`, 'DELETE').then(reload).catch((e: unknown) => setError(describe(e)));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>Snippets</h2><Button variant="primary" onClick={() => setEditing('new')}>New snippet</Button></div>
      <p class="muted small">Emails you send often. Everyone in the account can use them.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (result.data.data.length === 0 ? <p class="muted">None yet.</p> : (
        <Pages items={result.data.data} row={54} head={20}>{(shown) => (
          <ul class="plain-list">
            {shown.map((s) => (
              <li key={s.id}>
                <span><strong>{s.name}</strong> <span class="muted small">{s.subject}</span></span>
                <span class="row-actions">
                  <Button onClick={() => setEditing(s)}>Edit</Button>
                  <Button variant="danger" onClick={() => void remove(s)}>Delete</Button>
                </span>
              </li>
            ))}
          </ul>
        )}</Pages>
      ))}</Loading>
      {editing && <SnippetBox key={editing === 'new' ? 'new' : editing.id} snippet={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
    </section>
  );
}

function SnippetBox({ snippet, onSaved, onClose }: { snippet: Snippet | null; onSaved: () => void; onClose: () => void }) {
  const [name, setName] = useState(snippet?.name ?? '');
  const [subject, setSubject] = useState(snippet?.subject ?? '');
  const [body, setBody] = useState(snippet?.body ?? '');
  const { busy, error, onSubmit } = useSubmit(async () => {
    const content = { name, subject, body, shared: true };
    if (snippet) await api(`/snippets/${snippet.id}`, 'PUT', content);
    else await api('/snippets', 'POST', content);
    onSaved();
  });
  return (
    <FormBox title={snippet ? 'Edit snippet' : 'New snippet'} action="Save snippet" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <div class="form-grid">
        <Field label="Name" value={name} onValue={setName} required />
        <Field label="Subject" value={subject} onValue={setSubject} />
      </div>
      <TextArea label="Message" value={body} onValue={setBody} rows={9} required hint="{{first_name}} becomes their first name." />
    </FormBox>
  );
}
