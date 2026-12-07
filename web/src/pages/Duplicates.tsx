/** People who look like the same person, side by side, to merge into one. */

import { formatDay } from '../accountSettings';
import { useState } from 'preact/hooks';
import { api, type Person } from '../api';
import { useTitle } from '../hooks';
import { Link } from '../router';
import { Button, EmptyState, Loading, Notice, PageHeader, useLoad } from '../ui';

interface Group {
  reason: string;
  people: Person[];
}

export function Duplicates() {
  useTitle('Duplicates');
  const [result, reload] = useLoad(() => api<{ data: Group[] }>('/duplicates'));
  return (
    <>
      <div class="crumbs"><Link href="/people">← People</Link></div>
      <PageHeader title="Possible duplicates" intro="People who share an email address, a phone number or the same name. Merging keeps everything: details, notes, tasks and deals." />
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0
          ? <EmptyState title="No duplicates found"><p>Everyone looks like a different person.</p></EmptyState>
          : <div class="settings">{result.data.data.map((g) => <MergeGroup key={g.reason} group={g} onDone={reload} />)}</div>
      )}</Loading>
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
    if (!others.length) return;
    setBusy(true); setError(null);
    try {
      await api('/people/merge', 'POST', { keep_id: keep, merge_ids: others });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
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
            <span class="small">{p.job_title}{p.organisations[0] ? ` · ${p.organisations[0].name}` : ''}</span>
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
