/** May we contact them? Do-not-contact, do-not-email and marketing consent, each change kept with its source. */

import { useState } from 'preact/hooks';
import { api, type Consent, type ConsentChange } from '../api';
import { Button, formatDate, Loading, Notice, useLoad } from '../ui';

const LABELS: Record<ConsentChange['field'], string> = {
  do_not_contact: 'Do not contact',
  do_not_email: 'Do not email',
  marketing_consent: 'Marketing',
};

export function ConsentCard({ personId, onChange }: { personId: string; onChange?: () => void }) {
  const [result, reload] = useLoad(() => api<Consent & { history: ConsentChange[] }>(`/people/${personId}/consent`), [personId]);
  const [pending, setPending] = useState<Partial<Consent> | null>(null);
  const [source, setSource] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/people/${personId}/consent`, 'PUT', { ...pending, source });
      setPending(null);
      setSource('');
      reload();
      onChange?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section class="card consent-card">
      <h2 class="card__title">Contact permissions</h2>
      <Loading result={result}>{() => {
        if (result.state !== 'ready') return null;
        const c = { ...result.data, ...pending };
        const change = (patch: Partial<Consent>) => setPending({ ...pending, ...patch });
        return (
          <div class="form">
            {!result.data.can_email && <Notice tone="error">Don't email this person.</Notice>}
            <label class="check"><input type="checkbox" checked={c.do_not_contact} onChange={(e) => change({ do_not_contact: e.currentTarget.checked })} />
              <span>Do not contact<small class="muted">No calls, emails or messages.</small></span></label>
            <label class="check"><input type="checkbox" checked={c.do_not_email} onChange={(e) => change({ do_not_email: e.currentTarget.checked })} />
              <span>Do not email</span></label>
            <label class="field"><span>Marketing email</span>
              <select value={c.marketing_consent} onChange={(e) => change({ marketing_consent: e.currentTarget.value as Consent['marketing_consent'] })}>
                <option value="unknown">Not asked</option>
                <option value="granted">Agreed</option>
                <option value="withdrawn">Withdrawn</option>
              </select>
            </label>
            {pending && (
              <div class="inset">
                <label class="field"><span>How do you know?</span>
                  <input value={source} onInput={(e) => setSource(e.currentTarget.value)} placeholder="e.g. Asked on the phone, 27 Nov"
                         aria-label="How do you know?" />
                </label>
                {error && <Notice tone="error">{error}</Notice>}
                <div class="actions">
                  <Button variant="primary" busy={busy} disabled={!source.trim()} onClick={() => void save()}>Record change</Button>
                  <Button onClick={() => { setPending(null); setError(null); }}>Cancel</Button>
                </div>
              </div>
            )}
            {result.data.history.length > 0 && (
              <details class="consent-history">
                <summary class="small">History ({result.data.history.length})</summary>
                <ul class="plain-list">
                  {result.data.history.map((h, i) => (
                    <li key={i} class="small">
                      <span><strong>{LABELS[h.field]}: {h.value}</strong> — {h.source}{h.origin !== 'clientstudio' ? ` (${h.origin})` : ''}</span>
                      <span class="muted">{h.user_name} · {formatDate(h.at)}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        );
      }}</Loading>
    </section>
  );
}
