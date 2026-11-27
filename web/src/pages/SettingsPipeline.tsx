/** Settings: the pipeline's stages and the reasons deals are lost. */

import { useState } from 'preact/hooks';
import { api, type PipelineStage } from '../api';
import { Button, Field, Loading, Notice, useLoad, useSubmit } from '../ui';

interface Pipeline {
  data: PipelineStage[];
  lost_reasons: Array<{ id: string; name: string }>;
}

export function PipelineCard() {
  const [result, reload] = useLoad(() => api<Pipeline>('/pipeline'));
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(reload).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  };
  const [name, setName] = useState('');
  const [reason, setReason] = useState('');
  const add = useSubmit(async () => { await api('/pipeline/stages', 'POST', { name, probability: 50 }); setName(''); reload(); });
  const addReason = useSubmit(async () => { await api('/pipeline/lost-reasons', 'POST', { name: reason }); setReason(''); reload(); });
  return (
    <section class="card form-card">
      <h2>Deal pipeline</h2>
      <p class="muted small">The stages a deal moves through. Won and Lost always come last.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => {
        if (result.state !== 'ready') return null;
        const open = result.data.data.filter((s) => s.kind === 'open');
        return (
          <>
            <ul class="plain-list">
              {result.data.data.map((s) => {
                const i = open.indexOf(s);
                return (
                  <li key={s.id}>
                    <span><strong>{s.name}</strong> <span class="muted small">{s.kind === 'open' ? `${s.probability}% likely · ` : ''}{s.deals} deals</span></span>
                    {s.kind === 'open' ? (
                      <span class="row-actions">
                        <button type="button" class="icon-btn" disabled={i === 0} aria-label={`Move ${s.name} up`} onClick={() => act(() => api(`/pipeline/stages/${s.id}`, 'PATCH', { position: i - 1 }))}>↑</button>
                        <button type="button" class="icon-btn" disabled={i === open.length - 1} aria-label={`Move ${s.name} down`} onClick={() => act(() => api(`/pipeline/stages/${s.id}`, 'PATCH', { position: i + 1 }))}>↓</button>
                        <Button onClick={() => { const n = prompt('Rename stage', s.name); if (n?.trim()) act(() => api(`/pipeline/stages/${s.id}`, 'PATCH', { name: n.trim() })); }}>Rename</Button>
                        <Button onClick={() => { const n = prompt('How likely is a deal at this stage to be won? (0–100%)', String(s.probability)); if (n !== null && n.trim()) act(() => api(`/pipeline/stages/${s.id}`, 'PATCH', { probability: Math.max(0, Math.min(100, Number(n))) })); }}>Likelihood</Button>
                        <Button variant="danger" onClick={() => {
                          const others = open.filter((o) => o.id !== s.id);
                          if (!s.deals) return act(() => api(`/pipeline/stages/${s.id}`, 'DELETE'));
                          const target = prompt(`Move its ${s.deals} deals to which stage? (${others.map((o) => o.name).join(', ')})`, others[0]?.name ?? '');
                          const moveTo = others.find((o) => o.name.toLowerCase() === target?.trim().toLowerCase());
                          if (moveTo) act(() => api(`/pipeline/stages/${s.id}?move_to=${moveTo.id}`, 'DELETE'));
                        }}>Remove</Button>
                      </span>
                    ) : <span class="muted small">Fixed</span>}
                  </li>
                );
              })}
            </ul>
            <form class="toolbar" onSubmit={add.onSubmit}>
              <Field label="New stage" value={name} onValue={setName} required />
              <Button type="submit" busy={add.busy}>Add stage</Button>
            </form>
            <h3 class="subhead">Reasons deals are lost</h3>
            <div class="chips">
              {result.data.lost_reasons.map((r) => (
                <span key={r.id} class="tag">{r.name}<button type="button" aria-label={`Remove ${r.name}`} onClick={() => act(() => api(`/pipeline/lost-reasons/${r.id}`, 'DELETE'))}>×</button></span>
              ))}
            </div>
            <form class="toolbar" onSubmit={addReason.onSubmit}>
              <Field label="New reason" value={reason} onValue={setReason} required />
              <Button type="submit" busy={addReason.busy}>Add reason</Button>
            </form>
          </>
        );
      }}</Loading>
    </section>
  );
}
