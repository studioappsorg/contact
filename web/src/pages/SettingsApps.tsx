/** Settings: the other Studio apps, webhooks, your website, and what happens when things arrive. */

import { Modal, Pages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type Sequence, type Stage } from '../api';
import { ask, FormBox } from '../box';
import { TagInput } from '../components';
import { Button, CopyText, describe, Field, formatDate, Loading, Notice, Select, useLoad, useSubmit } from '../ui';

interface Connection { app: string; base_url: string; enabled: boolean; key_set: boolean; last_sync_at: string | null; last_error: string }
interface Link { id: string; mail_list_id: string; mail_list_name: string; tag: string; filter_id: string; members: number; last_synced_at: string | null; last_error: string }
interface Hook { id: string; url: string; events: string[]; active: boolean; deliveries: { pending: number; sent: number; failed: number } }
interface Rule { id: string; source_app: string; event_type: string; match: string; stage_id: string | null; tags: string[]; sequence_id: string | null }

const NAMES: Record<string, string> = { mail: 'Campaign', ledger: 'Ledger', forms: 'Forms', timekeeper: 'Timekeeper', website: 'Your website' };

interface MailTest { ok: boolean; message: string; lists: Array<{ id: string; name: string }> }

export function StudioAppsCard() {
  const [result, reload] = useLoad(() => api<{ data: Connection[] }>('/integrations'));
  return <Loading result={result}>{() => result.state === 'ready' && <MailConnection current={result.data.data.find((c) => c.app === 'mail')!} onSaved={reload} />}</Loading>;
}

function MailConnection({ current, onSaved }: { current: Connection; onSaved: () => void }) {
  const [url, setUrl] = useState(current.base_url || `${location.origin}/mail`);
  const [key, setKey] = useState('');
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);
  const save = useSubmit(async () => {
    await api('/integrations/mail', 'PUT', { base_url: url, ...(key ? { api_key: key } : {}), enabled: true });
    setKey('');
    const r = await api<MailTest>('/integrations/mail/test', 'POST');
    setMessage({ tone: r.ok ? 'success' : 'error', text: r.message });
    onSaved();
  });
  const sync = async () => {
    try {
      const r = await api<{ error?: string; pushed?: number; pulled?: number }>('/integrations/mail/sync', 'POST');
      setMessage(r.error ? { tone: 'error', text: r.error } : { tone: 'success', text: `Synced: ${r.pushed ?? 0} sent to Campaign, ${r.pulled ?? 0} brought back.` });
      onSaved();
    } catch (e) {
      setMessage({ tone: 'error', text: describe(e) });
    }
  };
  return (
    <form class="card form-card" onSubmit={save.onSubmit}>
      <h2>Campaign</h2>
      <p class="muted small">Someone you mark Do not email isn’t emailed by Campaign either, and anyone who unsubscribes there is marked here. “No” always wins.</p>
      {save.error && <Notice tone="error">{save.error}</Notice>}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      {current.last_error && !message && <Notice tone="error">Last time: {current.last_error}</Notice>}
      <div class="form-grid">
        <Field label="Campaign’s address" value={url} onValue={setUrl} placeholder="https://studio.mydomain.com/mail" />
        <Field label="Campaign API key" type="password" value={key} onValue={setKey} autoComplete="off"
               hint={current.key_set ? 'Saved. Paste a new one to change it.' : 'Make one in Campaign: Settings, then API keys (read and write).'} />
      </div>
      <div class="actions">
        <Button type="submit" variant="primary" busy={save.busy}>{current.key_set ? 'Save and check' : 'Connect'}</Button>
        {current.key_set && <Button onClick={() => void sync()}>Sync now</Button>}
        {current.last_sync_at && <span class="muted small opposite">Last synced {formatDate(current.last_sync_at)}</span>}
      </div>
      <p class="muted small">Ledger, Forms and Timekeeper tell Contact what happens with an API key, from Webhooks and keys.</p>
    </form>
  );
}

/** Which tags and saved filters fill which of Campaign's lists. */
export function ListLinksCard() {
  const [result, reload] = useLoad(() => api<{ data: Link[] }>('/list-links'));
  const [filters] = useLoad(() => api<{ data: Array<{ id: string; name: string }> }>('/filters'));
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = filters.state === 'ready' ? filters.data.data : [];
  const remove = async (l: Link) => {
    if (!(await ask(`Stop filling “${l.mail_list_name}”?`, 'Stop it', 'People already on the list stay on it.'))) return;
    api(`/list-links/${l.id}`, 'DELETE').then(reload).catch((e: unknown) => setError(describe(e)));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>Campaign lists</h2><Button variant="primary" onClick={() => setAdding(true)}>Link a list</Button></div>
      <p class="muted small">Everyone with a tag, or in a saved filter, who agreed to marketing is kept on a Campaign list.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (result.data.data.length === 0 ? <p class="muted">No lists linked yet.</p> : (
        <ul class="plain-list">
          {result.data.data.map((l) => (
            <li key={l.id}>
              <span>{l.tag ? <>Tag <span class="tag">{l.tag}</span></> : <>Filter “{saved.find((f) => f.id === l.filter_id)?.name}”</>} → <strong>{l.mail_list_name}</strong> <span class="muted small">{l.members} on it{l.last_error ? ` · ${l.last_error}` : ''}</span></span>
              <span class="row-actions"><Button variant="danger" onClick={() => void remove(l)}>Unlink</Button></span>
            </li>
          ))}
        </ul>
      ))}</Loading>
      {adding && <LinkBox filters={saved} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); reload(); }} />}
    </section>
  );
}

function LinkBox({ filters, onAdded, onClose }: { filters: Array<{ id: string; name: string }>; onAdded: () => void; onClose: () => void }) {
  const [test] = useLoad(() => api<MailTest>('/integrations/mail/test', 'POST'));
  const lists = test.state === 'ready' ? test.data.lists : [];
  const [chosen, setListId] = useState('');
  const listId = chosen || lists[0]?.id || '';
  const [tag, setTag] = useState('');
  const [filterId, setFilterId] = useState('');
  const { busy, error, onSubmit } = useSubmit(async () => {
    const name = lists.find((l) => l.id === listId)?.name ?? listId;
    await api('/list-links', 'POST', { mail_list_id: listId, mail_list_name: name, tag: filterId ? '' : tag, filter_id: filterId });
    onAdded();
  });
  return (
    <FormBox title="Link a Campaign list" action="Link" busy={busy} error={error} disabled={!listId || !(tag.trim() || filterId)} onSubmit={onSubmit} onClose={onClose}>
      <Loading result={test}>{() => lists.length === 0 ? <Notice>No lists found. Check that Campaign is connected, and has a list.</Notice> : (
        <>
          <Select label="Keep this Campaign list filled" value={listId} onValue={setListId} options={lists.map((l) => [l.id, l.name])} />
          <div class="form-grid">
            <Field label="With everyone tagged" value={tag} onValue={(v) => { setTag(v); setFilterId(''); }} placeholder="e.g. newsletter" />
            <Select label="or in a saved filter" value={filterId} onValue={(v) => { setFilterId(v); setTag(''); }} options={[['', 'Choose…'], ...filters.map((f): [string, string] => [f.id, f.name])]} />
          </div>
        </>
      )}</Loading>
    </FormBox>
  );
}

const ALL_EVENTS = ['contact.created', 'contact.updated', 'contact.deleted', 'contact.merged', 'consent.changed', 'suppression.changed',
  'deal.created', 'deal.won', 'deal.lost', 'deal.reopened', 'task.completed', 'sequence.enrolled', 'sequence.stopped'];

export function WebhooksCard() {
  const [result, reload] = useLoad(() => api<{ data: Hook[] }>('/webhooks'));
  const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().catch((e: unknown) => setError(describe(e)));
  };
  const test = (h: Hook) => act(async () => setMessage((await api<{ message: string }>(`/webhooks/${h.id}/test`, 'POST')).message));
  const rotate = async (h: Hook) => {
    if (!(await ask('Give it a new signing secret?', 'New secret', 'Update the receiving app to match.'))) return;
    act(async () => setSecret((await api<{ secret: string }>(`/webhooks/${h.id}/rotate-secret`, 'POST')).secret));
  };
  const remove = async (h: Hook) => {
    if (await ask('Remove this webhook?', 'Remove it', h.url)) act(async () => { await api(`/webhooks/${h.id}`, 'DELETE'); reload(); });
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>Webhooks</h2><Button variant="primary" onClick={() => setAdding(true)}>Add webhook</Button></div>
      <p class="muted small">Other apps hear about changes as they happen. Requests are signed (header X-Studio-Signature, HMAC-SHA256) and retried for a day.</p>
      {error && <Notice tone="error">{error}</Notice>}
      {secret && <Notice tone="success">Signing secret (shown once): <CopyText text={secret} /></Notice>}
      {message && <Notice>{message}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (result.data.data.length === 0 ? <p class="muted">No webhooks yet.</p> : (
        <Pages items={result.data.data} row={66} head={20}>{(shown) => (
          <ul class="plain-list">
            {shown.map((h) => (
              <li key={h.id}>
                <span class="small"><code>{h.url}</code><br /><span class="muted">{h.events.includes('*') ? 'Everything' : h.events.join(', ')} · {h.deliveries.sent} sent{h.deliveries.pending ? `, ${h.deliveries.pending} waiting` : ''}{h.deliveries.failed ? `, ${h.deliveries.failed} failed` : ''}</span></span>
                <span class="row-actions">
                  <Button onClick={() => test(h)}>Test</Button>
                  <Button onClick={() => void rotate(h)}>New secret</Button>
                  <Button variant="danger" onClick={() => void remove(h)}>Remove</Button>
                </span>
              </li>
            ))}
          </ul>
        )}</Pages>
      ))}</Loading>
      {adding && <WebhookBox onClose={() => setAdding(false)} onAdded={(made) => { setSecret(made); setAdding(false); reload(); }} />}
    </section>
  );
}

function WebhookBox({ onAdded, onClose }: { onAdded: (secret: string) => void; onClose: () => void }) {
  const [url, setUrl] = useState('');
  const [chosen, setChosen] = useState<string[]>([]);
  const { busy, error, onSubmit } = useSubmit(async () => {
    onAdded((await api<{ secret: string }>('/webhooks', 'POST', { url, events: chosen.length ? chosen : ['*'] })).secret);
  });
  return (
    <FormBox title="Add a webhook" action="Add webhook" busy={busy} error={error} onSubmit={onSubmit} onClose={onClose}>
      <Field label="Send to (https://…)" value={url} onValue={setUrl} required />
      <div class="field"><span>When</span>
        <div class="chips">
          {ALL_EVENTS.map((e) => (
            <button key={e} type="button" class={`chip${chosen.includes(e) ? ' is-active' : ''}`} aria-pressed={chosen.includes(e)}
                    onClick={() => setChosen(chosen.includes(e) ? chosen.filter((x) => x !== e) : [...chosen, e])}>{e}</button>
          ))}
        </div>
        <small class="muted">{chosen.length ? `${chosen.length} chosen.` : 'None chosen: it gets everything.'}</small>
      </div>
    </FormBox>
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
  const [showing, setShowing] = useState(false);
  const [copied, setCopied] = useState(false);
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
      <div class="actions">
        <Button type="submit" variant="primary" busy={save.busy}>Save</Button>
        <Button onClick={() => setShowing(true)}>Show the form</Button>
      </div>
      {showing && (
        <Modal title="The form to put on your website" intro="Give this to whoever looks after your website." onClose={() => setShowing(false)}>
          <div class="ui-modal__body">
            <p class="small">It sends to <CopyText text={initial.enquiry_url} /></p>
            <textarea class="code" rows={14} readOnly value={snippet} aria-label="The form" />
          </div>
          <div class="ui-modal__foot">
            <Button variant="primary" onClick={() => void navigator.clipboard?.writeText(snippet).then(() => setCopied(true))}>{copied ? 'Copied' : 'Copy'}</Button>
            <Button onClick={() => setShowing(false)}>Close</Button>
          </div>
        </Modal>
      )}
    </form>
  );
}

const EVENT_TYPES: Array<[string, string]> = [
  ['forms|form.submitted', 'Forms: a form is filled in'], ['website|form.submitted', 'Website: an enquiry arrives'],
  ['timekeeper|booking.created', 'Timekeeper: an appointment is booked'], ['ledger|ledger.quote_created', 'Ledger: a quote is made'],
  ['ledger|ledger.invoice_paid', 'Ledger: an invoice is paid'], ['mail|series.completed', 'Campaign: a series is finished'],
];

export function RulesCard({ stages }: { stages: Stage[] }) {
  const [result, reload] = useLoad(() => api<{ data: Rule[] }>('/integration-rules'));
  const [seqs] = useLoad(() => api<{ data: Sequence[] }>('/sequences'));
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sequences = seqs.state === 'ready' ? seqs.data.data : [];
  const remove = async (r: Rule) => {
    if (!(await ask('Remove this rule?', 'Remove it', 'What it has already done stays.'))) return;
    api(`/integration-rules/${r.id}`, 'DELETE').then(reload).catch((e: unknown) => setError(describe(e)));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>When something arrives</h2><Button variant="primary" onClick={() => setAdding(true)}>Add rule</Button></div>
      <p class="muted small">Set a stage, add tags, or start a sequence by itself.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (result.data.data.length === 0 ? <p class="muted">No rules yet.</p> : (
        <Pages items={result.data.data} row={60} head={20}>{(shown) => (
          <ul class="plain-list">
            {shown.map((r) => (
              <li key={r.id}>
                <span class="small">
                  {EVENT_TYPES.find((e) => e[0] === `${r.source_app}|${r.event_type}`)?.[1] ?? `${NAMES[r.source_app] ?? r.source_app}: ${r.event_type}`}
                  {r.match && <> containing “{r.match}”</>} → {[r.stage_id && `stage ${stages.find((s) => s.id === r.stage_id)?.name ?? ''}`, r.tags.length && `tags ${r.tags.join(', ')}`, r.sequence_id && `sequence “${sequences.find((s) => s.id === r.sequence_id)?.name ?? ''}”`].filter(Boolean).join(', ')}
                </span>
                <span class="row-actions"><Button variant="danger" onClick={() => void remove(r)}>Remove</Button></span>
              </li>
            ))}
          </ul>
        )}</Pages>
      ))}</Loading>
      {adding && <RuleBox stages={stages} sequences={sequences} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); reload(); }} />}
    </section>
  );
}

function RuleBox({ stages, sequences, onAdded, onClose }: { stages: Stage[]; sequences: Sequence[]; onAdded: () => void; onClose: () => void }) {
  const [when, setWhen] = useState(EVENT_TYPES[0]![0]);
  const [match, setMatch] = useState('');
  const [stage, setStage] = useState('');
  const [tags, setTags] = useState<string[]>([]);
  const [seq, setSeq] = useState('');
  const { busy, error, onSubmit } = useSubmit(async () => {
    const [source_app, event_type] = when.split('|');
    await api('/integration-rules', 'POST', { source_app, event_type, match, stage_id: stage || null, tags, sequence_id: seq || null });
    onAdded();
  });
  return (
    <FormBox title="When something arrives" action="Add rule" busy={busy} error={error} disabled={!stage && !seq && !tags.length} onSubmit={onSubmit} onClose={onClose}>
      <div class="form-grid">
        <Select label="When" value={when} onValue={setWhen} options={EVENT_TYPES} />
        <Field label="Only if its name contains" value={match} onValue={setMatch} placeholder="Optional, e.g. quote" />
        <Select label="Set their stage" value={stage} onValue={setStage} options={[['', 'Leave it'], ...stages.map((s): [string, string] => [s.id, s.name])]} />
        <Select label="Start a sequence" value={seq} onValue={setSeq} options={[['', 'None'], ...sequences.filter((s) => s.status === 'active').map((s): [string, string] => [s.id, s.name])]} />
      </div>
      <TagInput label="Add tags" value={tags} onValue={setTags} />
    </FormBox>
  );
}
