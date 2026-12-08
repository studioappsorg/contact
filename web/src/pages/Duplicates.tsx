/** People who look like the same person, side by side, to merge into one. */

import { Pager } from '@studioapps/ui';
import { formatDay } from '../accountSettings';
import { useState } from 'preact/hooks';
import { api, type Person } from '../api';
import { ask } from '../box';
import { Link } from '../router';
import { Button, describe, EmptyState, Loading, Notice, useLoad } from '../ui';

interface Group {
  reason: string;
  people: Person[];
}

export function Duplicates() {
  const [result, reload] = useLoad(() => api<{ data: Group[] }>('/duplicates'));
  const [at, setAt] = useState(0);
  return (
    <>
      <p class="muted small tab-intro">People who share an email address, a phone number or a name. Merging keeps everything: details, notes, tasks and deals.</p>
      <Loading result={result}>{() => {
        if (result.state !== 'ready') return null;
        const groups = result.data.data;
        if (!groups.length) return <EmptyState title="No duplicates found"><p>Everyone looks like a different person.</p></EmptyState>;
        const here = Math.min(at, groups.length - 1);
        const group = groups[here]!;
        return (
          <>
            <MergeGroup key={group.reason + group.people.map((p) => p.id).join()} group={group} onDone={reload} />
            <Pager page={here} pages={groups.length} total={groups.length} onPage={setAt} />
          </>
        );
      }}</Loading>
    </>
  );
}

function MergeGroup({ group, onDone }: { group: Group; onDone: () => void }) {
  const [keep, setKeep] = useState(group.people[0]!.id);
  const [chosen, setChosen] = useState<string[]>(group.people.map((p) => p.id));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const merge = async () => {
    const others = chosen.filter((id) => id !== keep);
    const kept = group.people.find((p) => p.id === keep);
    if (!others.length || !(await ask(`Merge ${chosen.length} into ${kept?.name ?? 'one'}?`, 'Merge them', 'This can’t be undone.'))) return;
    setBusy(true); setError(null);
    try {
      await api('/people/merge', 'POST', { keep_id: keep, merge_ids: others });
      onDone();
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section class="card form-card">
      <h2>{group.reason}</h2>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="merge-grid">
        {group.people.map((p) => (
          <div key={p.id} class={`merge-card${keep === p.id ? ' is-keep' : ''}${chosen.includes(p.id) ? '' : ' is-out'}`}>
            <label class="check"><input type="checkbox" checked={chosen.includes(p.id)} onChange={(e) => setChosen(e.currentTarget.checked ? [...chosen, p.id] : chosen.filter((x) => x !== p.id))} /><span>Include</span></label>
            <Link href={`/people/${p.id}`}><strong>{p.name}</strong></Link>
            <span class="small">{[p.job_title, p.organisations[0]?.name].filter(Boolean).join(' · ')}</span>
            {p.emails.map((e) => <span key={e.email} class="small">{e.email}</span>)}
            {p.phones.map((x) => <span key={x.phone} class="small">{x.phone}</span>)}
            <span class="muted small">Added {formatDay(new Date(p.created_at))} · {p.source}</span>
            <label class="check"><input type="radio" name={`keep-${group.reason}`} checked={keep === p.id} onChange={() => { setKeep(p.id); if (!chosen.includes(p.id)) setChosen([...chosen, p.id]); }} /><span>Keep this one</span></label>
          </div>
        ))}
      </div>
      <div class="actions">
        <Button variant="primary" busy={busy} disabled={chosen.filter((id) => id !== keep).length === 0} onClick={() => void merge()}>
          Merge {chosen.length} into one
        </Button>
      </div>
    </section>
  );
}
