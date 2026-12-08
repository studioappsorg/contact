/** Settings: the pipeline's stages and the reasons deals are lost. */

import { Pages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type PipelineStage } from '../api';
import { ask, askFor } from '../box';
import { Button, count, describe, Loading, Notice, useLoad } from '../ui';

interface Pipeline {
  data: PipelineStage[];
  lost_reasons: Array<{ id: string; name: string }>;
}

function usePipeline() {
  const [result, reload] = useLoad(() => api<Pipeline>('/pipeline'));
  const [error, setError] = useState<string | null>(null);
  const act = (work: () => Promise<unknown>) => {
    setError(null);
    work().then(reload).catch((e: unknown) => setError(describe(e)));
  };
  return { result, error, act };
}

export function PipelineCard() {
  const { result, error, act } = usePipeline();
  const url = (s: PipelineStage) => `/pipeline/stages/${s.id}`;
  const add = async () => {
    const name = await askFor({ title: 'Add a stage', label: 'Name', yes: 'Add stage' });
    if (name) act(() => api('/pipeline/stages', 'POST', { name, probability: 50 }));
  };
  const rename = async (s: PipelineStage) => {
    const name = await askFor({ title: 'Rename stage', label: 'Name', yes: 'Rename', value: s.name });
    if (name) act(() => api(url(s), 'PATCH', { name }));
  };
  const weigh = async (s: PipelineStage) => {
    const likely = await askFor({ title: `How likely is a deal at “${s.name}” to be won?`, label: 'Out of 100', yes: 'Save', value: String(s.probability), type: 'number', min: 0, max: 100 });
    if (likely !== null) act(() => api(url(s), 'PATCH', { probability: Math.round(Number(likely)) }));
  };
  const remove = async (s: PipelineStage, others: PipelineStage[]) => {
    if (!s.deals) {
      if (await ask(`Remove “${s.name}”?`, 'Remove it')) act(() => api(url(s), 'DELETE'));
      return;
    }
    const target = await askFor({ title: `Remove “${s.name}”`, intro: `${count(s.deals, 'deal')} will move to another stage.`, label: 'Move to', yes: 'Remove stage', options: others.map((o) => [o.id, o.name]) });
    if (target) act(() => api(`${url(s)}?move_to=${target}`, 'DELETE'));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>Deal stages</h2><Button variant="primary" onClick={() => void add()}>Add stage</Button></div>
      <p class="muted small">The stages a deal moves through. Won and Lost always come last.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => {
        if (result.state !== 'ready') return null;
        const open = result.data.data.filter((s) => s.kind === 'open');
        return (
          <Pages items={result.data.data} row={54} head={20}>{(shown) => (
            <ul class="plain-list">
              {shown.map((s) => {
                const i = open.indexOf(s);
                return (
                  <li key={s.id}>
                    <span><strong>{s.name}</strong> <span class="muted small">{s.kind === 'open' ? `${s.probability}% likely · ` : ''}{count(s.deals, 'deal')}</span></span>
                    {s.kind === 'open' ? (
                      <span class="row-actions">
                        <button type="button" class="icon-btn" disabled={i === 0} aria-label={`Move ${s.name} up`} onClick={() => act(() => api(url(s), 'PATCH', { position: i - 1 }))}>↑</button>
                        <button type="button" class="icon-btn" disabled={i === open.length - 1} aria-label={`Move ${s.name} down`} onClick={() => act(() => api(url(s), 'PATCH', { position: i + 1 }))}>↓</button>
                        <Button onClick={() => void rename(s)}>Rename</Button>
                        <Button onClick={() => void weigh(s)}>Likelihood</Button>
                        <Button variant="danger" onClick={() => void remove(s, open.filter((o) => o.id !== s.id))}>Remove</Button>
                      </span>
                    ) : <span class="muted small">Always here</span>}
                  </li>
                );
              })}
            </ul>
          )}</Pages>
        );
      }}</Loading>
    </section>
  );
}

export function LostReasonsCard() {
  const { result, error, act } = usePipeline();
  const add = async () => {
    const name = await askFor({ title: 'Add a reason', label: 'Reason', yes: 'Add reason' });
    if (name) act(() => api('/pipeline/lost-reasons', 'POST', { name }));
  };
  return (
    <section class="card form-card">
      <div class="card__titlebar"><h2>Why deals are lost</h2><Button variant="primary" onClick={() => void add()}>Add reason</Button></div>
      <p class="muted small">You choose one of these when you lose a deal.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        <div class="chips">
          {result.data.lost_reasons.map((r) => (
            <span key={r.id} class="tag tag--big">{r.name}<button type="button" aria-label={`Remove ${r.name}`} onClick={() => act(() => api(`/pipeline/lost-reasons/${r.id}`, 'DELETE'))}>×</button></span>
          ))}
        </div>
      )}</Loading>
    </section>
  );
}
