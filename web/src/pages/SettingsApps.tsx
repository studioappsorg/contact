/** Settings: the other Studio apps, webhooks, your website, and what happens when things arrive. */

import { useEffect, useState } from 'preact/hooks';
import { api, type Sequence, type Stage } from '../api';
import { TagInput } from '../components';
import { Button, CopyText, Field, formatDate, Loading, Notice, Select, useLoad, useSubmit } from '../ui';

interface Connection { app: string; base_url: string; enabled: boolean; key_set: boolean; last_sync_at: string | null; last_error: string }
interface Link { id: string; mail_list_id: string; mail_list_name: string; tag: string; filter_id: string; members: number; last_synced_at: string | null; last_error: string }
interface Hook { id: string; url: string; events: string[]; active: boolean; deliveries: { pending: number; sent: number; failed: number } }
interface Rule { id: string; source_app: string; event_type: string; match: string; stage_id: string | null; tags: string[]; sequence_id: string | null }

const NAMES: Record<string, string> = { mail: 'MailStudio', ledger: 'LedgerStudio', forms: 'FormStudio', booking: 'BookingStudio', website: 'Your website' };

export function StudioAppsCard() {
  const [result, reload] = useLoad(() => api<{ data: Connection[] }>('/integrations'));
  return (
    <section class="card form-card">
      <h2>Studio apps</h2>
      <p class="muted small">ClientStudio keeps everyone's contacts, and the other apps tell it what happens. Give each app an API key (below, under API keys) so it can send events here.</p>
      <Loading result={result}>{() => result.state === 'ready' && (
        <>
          <MailConnection current={result.data.data.find((c) => c.app === 'mail')!} onSaved={reload} />
          <p class="muted small">LedgerStudio, FormStudio and BookingStudio send events to <code>/api/v1/events</code> with an API key from here; they can also look people up and hear about changes through webhooks.</p>
        </>
      )}</Loading>
    </section>
  );
}

function MailConnection({ current, onSaved }: { current: Connection; onSaved: () => void }) {
  const [url, setUrl] = useState(current.base_url || `${location.origin}/mail`);
  const [key, setKey] = useState('');
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const [lists, setLists] = useState<Array<{ id: string; name: string }>>([]);
  useEffect(() => {
    if (current.key_set) {
      void api<{ ok: boolean; lists: Array<{ id: string; name: string }> }>('/integrations/mail/test', 'POST')
        .then((r) => setLists(r.lists)).catch(() => undefined);
    }
  }, [current.key_set]);
  const save = useSubmit(async () => {
    await api('/integrations/mail', 'PUT', { base_url: url, ...(key ? { api_key: key } : {}), enabled: true });
    setKey('');
    const r = await api<{ ok: boolean; message: string; lists: Array<{ id: string; name: string }> }>('/integrations/mail/test', 'POST');
    setLists(r.lists);
    setMessage({ tone: r.ok ? 'success' : 'error', text: r.message });
    onSaved();
  });
  const sync = async () => {
    const r = await api<{ error?: string; pushed?: number; pulled?: number }>('/integrations/mail/sync', 'POST');
    setMessage(r.error ? { tone: 'error', text: r.error } : { tone: 'success', text: `Synced: ${r.pushed ?? 0} sent to MailStudio, ${r.pulled ?? 0} brought back.` });
    onSaved();
  };
  return (
    <form class="inset" onSubmit={save.onSubmit}>
      <strong>MailStudio</strong>
      <p class="muted small">Do-not-email here suppresses them there; unsubscribes, bounces and spam reports there become do-not-email here. “No” always wins. Checked every minute.</p>
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      {current.last_error && !message && <Notice tone="error">Last sync: {current.last_error}</Notice>}
      <div class="form-grid">
        <Field label="MailStudio address" value={url} onValue={setUrl} placeholder="https://studio.mydomain.com/mail" />
        <Field label="MailStudio API key" type="password" value={key} onValue={setKey} autoComplete="off"
               hint={current.key_set ? 'Saved. Paste a new one to change it.' : 'Make one in MailStudio: Settings → API keys (read and write).'} />
      </div>
      <div class="actions">
        <Button type="submit" variant="primary" busy={save.busy}>{current.key_set ? 'Save and check' : 'Connect'}</Button>
        {current.key_set && <Button onClick={() => void sync()}>Sync now</Button>}
        {current.last_sync_at && <span class="muted small">Last sync {formatDate(current.last_sync_at)}</span>}
      </div>
      {current.key_set && <ListLinks lists={lists} />}
    </form>
  );
}

function ListLinks({ lists }: { lists: Array<{ id: string; name: string }> }) {
  const [result, reload] = useLoad(() => api<{ data: Link[] }>('/list-links'));
  const [filters] = useLoad(() => api<{ data: Array<{ id: string; name: string }> }>('/filters'));
  const [listId, setListId] = useState('');
  const [tag, setTag] = useState('');
  const [filterId, setFilterId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const add = async () => {
    setError(null);
    try {
      const name = lists.find((l) => l.id === listId)?.name ?? listId;
      await api('/list-links', 'POST', { mail_list_id: listId, mail_list_name: name, tag: filterId ? '' : tag, filter_id: filterId });
      setTag(''); setFilterId('');
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <div class="list-links">
      <strong class="small">Linked lists</strong>
      <p class="muted small">Everyone with the tag (or in the saved filter) who agreed to marketing is kept on the MailStudio list.</p>
      {result.state === 'ready' && result.data.data.map((l) => (
        <div key={l.id} class="row-actions list-link">
          <span class="small">{l.tag ? <>Tag <span class="tag">{l.tag}</span></> : <>Filter “{filters.state === 'ready' ? filters.data.data.find((f) => f.id === l.filter_id)?.name : ''}”</>} → <strong>{l.mail_list_name}</strong> · {l.members} on it{l.last_error ? ` · ${l.last_error}` : ''}</span>
          <Button variant="danger" onClick={() => void api(`/list-links/${l.id}`, 'DELETE').then(reload)}>Unlink</Button>
        </div>
      ))}
      {error && <Notice tone="error">{error}</Notice>}
      <div class="add-row">
        <select value={listId} onChange={(e) => setListId(e.currentTarget.value)} aria-label="MailStudio list">
          <option value="">{lists.length ? 'MailStudio list…' : 'No lists yet (check the connection)'}</option>
          {lists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </select>
        <input value={tag} onInput={(e) => { setTag(e.currentTarget.value); setFilterId(''); }} placeholder="tag" aria-label="Tag" />
        <select value={filterId} onChange={(e) => { setFilterId(e.currentTarget.value); setTag(''); }} aria-label="or saved filter">
          <option value="">or a saved filter…</option>
          {filters.state === 'ready' && filters.data.data.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
        <Button disabled={!listId || !(tag || filterId)} onClick={() => void add()}>Link</Button>
      </div>
    </div>
  );
}

const ALL_EVENTS = ['contact.created', 'contact.updated', 'contact.deleted', 'contact.merged', 'consent.changed', 'suppression.changed',
  'deal.created', 'deal.won', 'deal.lost', 'deal.reopened', 'task.completed', 'sequence.enrolled', 'sequence.stopped'];

export function WebhooksCard() {
  const [result, reload] = useLoad(() => api<{ data: Hook[] }>('/webhooks'));
  const [url, setUrl] = useState('');
  const [chosen, setChosen] = useState<string[]>([]);
  const [secret, setSecret] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const add = useSubmit(async () => {
    const hook = await api<{ secret: string }>('/webhooks', 'POST', { url, events: chosen.length ? chosen : ['*'] });
    setSecret(hook.secret); setUrl(''); setChosen([]);
    reload();
  });
  return (
    <section class="card form-card">
      <h2>Webhooks</h2>
      <p class="muted small">Other apps hear about changes as they happen. Requests are signed (header X-Studio-Signature, HMAC-SHA256) and retried for a day.</p>
      {secret && <Notice tone="success">Signing secret (shown once): <CopyText text={secret} /></Notice>}
      {message && <Notice>{message}</Notice>}
      {result.state === 'ready' && result.data.data.map((h) => (
        <div key={h.id} class="row-actions list-link">
          <span class="small"><code>{h.url}</code> · {h.events.includes('*') ? 'everything' : h.events.join(', ')} · {h.deliveries.sent} sent{h.deliveries.pending ? `, ${h.deliveries.pending} waiting` : ''}{h.deliveries.failed ? `, ${h.deliveries.failed} failed` : ''}</span>
          <span class="row-actions">
            <Button onClick={() => void api<{ message: string }>(`/webhooks/${h.id}/test`, 'POST').then((r) => setMessage(r.message))}>Test</Button>
            <Button onClick={() => confirm('Give it a new signing secret? Update the receiving app to match.') && void api<{ secret: string }>(`/webhooks/${h.id}/rotate-secret`, 'POST').then((r) => setSecret(r.secret))}>New secret</Button>
            <Button variant="danger" onClick={() => confirm('Remove this webhook?') && void api(`/webhooks/${h.id}`, 'DELETE').then(reload)}>Remove</Button>
          </span>
        </div>
      ))}
      <form class="form" onSubmit={add.onSubmit}>
        <Field label="Send to (https://…)" value={url} onValue={setUrl} required />
        <div class="chips">
          {ALL_EVENTS.map((e) => (
            <button key={e} type="button" class={`chip${chosen.includes(e) ? ' is-active' : ''}`}
                    onClick={() => setChosen(chosen.includes(e) ? chosen.filter((x) => x !== e) : [...chosen, e])}>{e}</button>
          ))}
        </div>
        <p class="muted small">{chosen.length ? `${chosen.length} chosen.` : 'None chosen: it gets everything.'}</p>
        {add.error && <Notice tone="error">{add.error}</Notice>}
        <div><Button type="submit" busy={add.busy}>Add webhook</Button></div>
      </form>
    </section>
  );
}

interface Website { allowed_origins: string[]; enquiry_tags: string[]; enquiry_stage_id: string | null; enquiry_url: string }

export function WebsiteCard({ stages }: { stages: Stage[] }) {
  const [result, reload] = useLoad(() => api<Website>('/settings/website'));
  return <Loading result={result}>{() => result.state === 'ready' && <WebsiteForm initial={result.data} stages={stages} onSaved={reload} />}</Loading>;
}

function WebsiteForm({ initial, stages, onSaved }: { initial: Website; stages: Stage[]; onSaved: () => void }) {
  const [origins, setOrigins] = useState(initial.allowed_origins.join('\n'));
  const [tags, setTags] = useState(initial.enquiry_tags);
  const [stage, setStage] = useState(initial.enquiry_stage_id ?? '');
  const [saved, setSaved] = useState(false);
  const save = useSubmit(async () => {
    await api('/settings/website', 'PUT', { allowed_origins: origins.split(/\s+/).filter(Boolean), enquiry_tags: tags, enquiry_stage_id: stage || null });
    setSaved(true);
    onSaved();
  });
  const snippet = `<form id="enquiry">
  <input name="name" placeholder="Name">
  <input name="email" type="email" placeholder="Email" required>
  <textarea name="message"></textarea>
  <label><input name="marketing_consent" type="checkbox"> Send me news and offers</label>
  <input name="website" style="display:none" tabindex="-1" autocomplete="off">
  <button>Send</button>
</form>
<script>
document.getElementById('enquiry').addEventListener('submit', async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const body = Object.fromEntries(f);
  body.marketing_consent = f.has('marketing_consent');
  const r = await fetch('${initial.enquiry_url}', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  e.target.innerHTML = r.ok ? '<p>Thanks, we will be in touch.</p>' : '<p>Sorry, please try again.</p>';
});
</script>`;
  return (
    <form class="card form-card" onSubmit={save.onSubmit}>
      <h2>Your website</h2>
      <p class="muted small">Your website's enquiry form can send people straight here. Only the sites listed can.</p>
      {save.error && <Notice tone="error">{save.error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <label class="field"><span>Websites allowed (one per line)</span>
        <textarea rows={2} value={origins} onInput={(e) => { setOrigins(e.currentTarget.value); setSaved(false); }} placeholder="https://mydomain.com" /></label>
      <div class="form-grid">
        <TagInput label="Tag enquiries" value={tags} onValue={(t) => { setTags(t); setSaved(false); }} />
        <Select label="Stage for new enquiries" value={stage} onValue={(v) => { setStage(v); setSaved(false); }}
                options={[['', 'None'], ...stages.map((s): [string, string] => [s.id, s.name])]} />
      </div>
      <div><Button type="submit" variant="primary" busy={save.busy}>Save</Button></div>
      <details class="guide"><summary>The form to put on your website</summary>
        <p class="small">Posts to <CopyText text={initial.enquiry_url} /></p>
        <textarea class="code" rows={12} readOnly value={snippet} />
      </details>
    </form>
  );
}

const EVENT_TYPES: Array<[string, string]> = [
  ['forms|form.submitted', 'FormStudio: a form is filled in'], ['website|form.submitted', 'Website: an enquiry arrives'],
  ['booking|booking.created', 'BookingStudio: an appointment is booked'], ['ledger|ledger.quote_created', 'LedgerStudio: a quote is made'],
  ['ledger|ledger.invoice_paid', 'LedgerStudio: an invoice is paid'], ['mail|series.completed', 'MailStudio: a series is finished'],
];

export function RulesCard({ stages }: { stages: Stage[] }) {
  const [result, reload] = useLoad(() => api<{ data: Rule[] }>('/integration-rules'));
  const [seqs] = useLoad(() => api<{ data: Sequence[] }>('/sequences'));
  const [when, setWhen] = useState(EVENT_TYPES[0]![0]);
  const [match, setMatch] = useState('');
  const [stage, setStage] = useState('');
  const [tags, setTags] = useState<string[]>([]);
  const [seq, setSeq] = useState('');
  const add = useSubmit(async () => {
    const [source_app, event_type] = when.split('|');
    await api('/integration-rules', 'POST', { source_app, event_type, match, stage_id: stage || null, tags, sequence_id: seq || null });
    setMatch(''); setTags([]); setSeq(''); setStage('');
    reload();
  });
  const sequences = seqs.state === 'ready' ? seqs.data.data : [];
  return (
    <section class="card form-card">
      <h2>When something arrives</h2>
      <p class="muted small">Set a stage, add tags, or start a sequence automatically.</p>
      {result.state === 'ready' && result.data.data.map((r) => (
        <div key={r.id} class="row-actions list-link">
          <span class="small">
            {EVENT_TYPES.find((e) => e[0] === `${r.source_app}|${r.event_type}`)?.[1] ?? `${NAMES[r.source_app] ?? r.source_app}: ${r.event_type}`}
            {r.match && <> containing “{r.match}”</>} → {[r.stage_id && `stage ${stages.find((s) => s.id === r.stage_id)?.name ?? ''}`, r.tags.length && `tags ${r.tags.join(', ')}`, r.sequence_id && `sequence “${sequences.find((s) => s.id === r.sequence_id)?.name ?? ''}”`].filter(Boolean).join(', ')}
          </span>
          <Button variant="danger" onClick={() => void api(`/integration-rules/${r.id}`, 'DELETE').then(reload)}>Remove</Button>
        </div>
      ))}
      <form class="form" onSubmit={add.onSubmit}>
        <div class="form-grid">
          <Select label="When" value={when} onValue={setWhen} options={EVENT_TYPES} />
          <Field label="Only if its name contains" value={match} onValue={setMatch} placeholder="optional, e.g. quote" />
          <Select label="Set stage" value={stage} onValue={setStage} options={[['', 'Leave it'], ...stages.map((s): [string, string] => [s.id, s.name])]} />
          <Select label="Start sequence" value={seq} onValue={setSeq} options={[['', 'None'], ...sequences.filter((s) => s.status === 'active').map((s): [string, string] => [s.id, s.name])]} />
        </div>
        <TagInput label="Add tags" value={tags} onValue={setTags} />
        {add.error && <Notice tone="error">{add.error}</Notice>}
        <div><Button type="submit" busy={add.busy} disabled={!stage && !seq && !tags.length}>Add rule</Button></div>
      </form>
    </section>
  );
}
