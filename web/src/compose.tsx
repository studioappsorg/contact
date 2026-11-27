/** Writing an email to one person, from your own address. */

import { useEffect, useRef, useState } from 'preact/hooks';
import { api, type Deal, type MailAccount, type Person, type Snippet } from './api';
import { announceTasks } from './tasks';
import { Link } from './router';
import { Button, Notice } from './ui';

export interface ComposeStart {
  subject?: string;
  body?: string;
  in_reply_to?: string;
  deal_id?: string;
}

const FIELDS: Array<[string, string]> = [
  ['first_name', 'First name'], ['last_name', 'Last name'], ['name', 'Full name'], ['organisation', 'Organisation'],
  ['job_title', 'Job title'], ['my_name', 'My name'], ['my_email', 'My email'],
];

export function Compose({ person, start, onClose, onSent }: {
  person: Person; start: ComposeStart; onClose: () => void; onSent: () => void;
}) {
  const [account, setAccount] = useState<MailAccount | null>(null);
  const [snippets, setSnippets] = useState<Snippet[]>([]);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [to, setTo] = useState(person.primary_email ?? '');
  const [cc, setCc] = useState('');
  const [subject, setSubject] = useState(start.subject ?? '');
  const [body, setBody] = useState(start.body ?? '');
  const [dealId, setDealId] = useState(start.deal_id ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bodyRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    void api<MailAccount>('/mail-account').then(setAccount).catch(() => undefined);
    void api<{ data: Snippet[] }>('/snippets').then((r) => setSnippets(r.data)).catch(() => undefined);
    void api<{ data: Deal[] }>(`/people/${person.id}/deals`).then((r) => setDeals(r.data.filter((d) => d.status === 'open'))).catch(() => undefined);
    bodyRef.current?.focus();
  }, []);

  const insert = (key: string) => {
    const el = bodyRef.current;
    const token = `{{${key}}}`;
    if (!el) { setBody(body + token); return; }
    const at = el.selectionStart ?? body.length;
    setBody(body.slice(0, at) + token + body.slice(el.selectionEnd ?? at));
    setTimeout(() => { el.focus(); el.selectionStart = el.selectionEnd = at + token.length; }, 0);
  };
  const useSnippet = (id: string) => {
    const s = snippets.find((x) => x.id === id);
    if (!s) return;
    if (s.subject && !subject) setSubject(s.subject);
    setBody(body ? `${body}\n\n${s.body}` : s.body);
  };
  const saveSnippet = async () => {
    const name = prompt('Name this snippet', subject || 'My snippet');
    if (!name?.trim()) return;
    const s = await api<Snippet>('/snippets', 'POST', { name: name.trim(), subject, body, shared: true });
    setSnippets([...snippets, s]);
  };
  const send = async () => {
    setBusy(true); setError(null);
    try {
      await api('/emails/send', 'POST', {
        person_id: person.id, to: to || null, cc: cc.split(/[,;\s]+/).filter(Boolean), subject, body,
        deal_id: dealId || null, in_reply_to: start.in_reply_to ?? '',
      });
      announceTasks();
      onSent();
    } catch (e) {
      setError(e instanceof Error ? (e as { summary?: string }).summary ?? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const blocked = !person.consent.can_email;
  return (
    <section class="card compose" aria-label="Write an email">
      <header class="compose__head">
        <h2 class="card__title">Email {person.name}</h2>
        <button type="button" class="icon-btn" aria-label="Close" onClick={onClose}>✕</button>
      </header>
      {blocked && <Notice tone="error">{person.name} asked not to be {person.consent.do_not_contact ? 'contacted' : 'emailed'}.</Notice>}
      {account && !account.configured && (
        <Notice>Set up your email first, so messages come from your own address. <Link href="/account">Your login → Email</Link></Notice>
      )}
      <div class="compose__row">
        <label>To
          <select value={to} onChange={(e) => setTo(e.currentTarget.value)} aria-label="To">
            {person.emails.map((e) => <option key={e.email} value={e.email}>{e.email}</option>)}
          </select>
        </label>
        <label>Cc <input value={cc} onInput={(e) => setCc(e.currentTarget.value)} placeholder="optional" aria-label="Cc" /></label>
        {deals.length > 0 && (
          <label>Deal
            <select value={dealId} onChange={(e) => setDealId(e.currentTarget.value)} aria-label="Deal">
              <option value="">None</option>{deals.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </select>
          </label>
        )}
      </div>
      <input class="compose__subject" value={subject} onInput={(e) => setSubject(e.currentTarget.value)} placeholder="Subject" aria-label="Subject" />
      <textarea ref={bodyRef} class="compose__body" rows={9} value={body} onInput={(e) => setBody(e.currentTarget.value)} aria-label="Message"
                placeholder={`Hi ${person.first_name || person.name},`} />
      <div class="compose__tools">
        <select value="" aria-label="Insert a field" onChange={(e) => { if (e.currentTarget.value) insert(e.currentTarget.value); e.currentTarget.value = ''; }}>
          <option value="">Insert a field…</option>{FIELDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <select value="" aria-label="Use a snippet" onChange={(e) => { useSnippet(e.currentTarget.value); e.currentTarget.value = ''; }}>
          <option value="">Use a snippet…</option>{snippets.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <button type="button" class="link-btn small" disabled={!body.trim()} onClick={() => void saveSnippet()}>Save as snippet</button>
        <span class="muted small compose__sig">{account?.signature ? 'Your signature is added.' : ''}</span>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="actions">
        <Button variant="primary" busy={busy} disabled={blocked || !account?.configured || !subject.trim() || !body.trim() || !to} onClick={() => void send()}>Send</Button>
        <Button onClick={onClose}>Cancel</Button>
      </div>
    </section>
  );
}
