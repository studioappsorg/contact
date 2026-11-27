/** Import people from a CSV: upload → match columns → check → import. */

import { useState } from 'preact/hooks';
import { api, uploadForm, type ImportResult, type ImportUpload } from '../api';
import { TagInput } from '../components';
import { useStages, useTitle } from '../hooks';
import { Link, navigate } from '../router';
import { Button, Notice, PageHeader } from '../ui';

export function ImportPeople() {
  useTitle('Import people');
  const stages = useStages();
  const [upload, setUpload] = useState<ImportUpload | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [onDuplicate, setOnDuplicate] = useState('update');
  const [tags, setTags] = useState<string[]>([]);
  const [stageId, setStageId] = useState('');
  const [check, setCheck] = useState<ImportResult | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async (file: File) => {
    setBusy(true); setError(null);
    try {
      const form = new FormData();
      form.append('file', file);
      const up = await uploadForm<ImportUpload>('/import', form);
      setUpload(up); setMapping(up.mapping); setCheck(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const run = async (dry: boolean) => {
    if (!upload) return;
    setBusy(true); setError(null);
    try {
      const result = await api<ImportResult>(`/import/${upload.id}/run`, 'POST', {
        mapping, on_duplicate: onDuplicate, tags, stage_id: stageId || null, dry_run: dry,
      });
      if (dry) setCheck(result); else setDone(result);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (done) {
    return (
      <>
        <PageHeader title="Imported" />
        <div class="card form-card">
          <p><strong>{done.created.toLocaleString()}</strong> added, <strong>{done.updated.toLocaleString()}</strong> updated{done.skipped ? <>, <strong>{done.skipped}</strong> skipped</> : null}.</p>
          {done.problems.length > 0 && <Problems problems={done.problems} />}
          <div class="actions"><Button variant="primary" onClick={() => navigate('/people?order=created')}>See them</Button></div>
        </div>
      </>
    );
  }

  return (
    <>
      <div class="crumbs"><Link href="/people">← People</Link></div>
      <PageHeader title="Import people" intro="From a spreadsheet saved as CSV: Excel, Google Sheets, another CRM or your phone." />
      {error && <Notice tone="error">{error}</Notice>}
      {!upload ? (
        <label class="dropzone">
          <strong>Choose a CSV file</strong>
          <span class="muted small">The first row should be column names. Up to 50,000 rows.</span>
          <input type="file" accept=".csv,text/csv" disabled={busy} onChange={(e) => { const f = e.currentTarget.files?.[0]; if (f) void send(f); }} />
        </label>
      ) : (
        <div class="form">
          <section class="card form-card">
            <h2>Match the columns</h2>
            <p class="muted small">{upload.filename}: {upload.rows.toLocaleString()} rows. Columns left on “Skip” aren't imported.</p>
            <div class="table-scroll">
              <table class="table table--plain mapping">
                <thead><tr><th>Column in your file</th><th>Example</th><th>Goes into</th></tr></thead>
                <tbody>
                  {upload.headers.map((h, i) => (
                    <tr key={h}>
                      <td><strong>{h}</strong></td>
                      <td class="muted small">{upload.sample.map((r) => r[i]).filter(Boolean).slice(0, 2).join(' · ')}</td>
                      <td>
                        <select value={mapping[h] ?? ''} aria-label={`${h} goes into`} onChange={(e) => { setMapping({ ...mapping, [h]: e.currentTarget.value }); setCheck(null); }}>
                          <option value="">Skip</option>
                          {Object.entries(upload.targets).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section class="card form-card">
            <h2>Options</h2>
            <label class="field"><span>When someone's already here (same email or phone)</span>
              <select value={onDuplicate} onChange={(e) => { setOnDuplicate(e.currentTarget.value); setCheck(null); }}>
                <option value="update">Fill in their missing details</option>
                <option value="skip">Leave them as they are</option>
                <option value="create">Add them again anyway</option>
              </select>
            </label>
            <div class="form-grid">
              <TagInput label="Tag everyone imported" value={tags} onValue={(t) => { setTags(t); setCheck(null); }} />
              <label class="field"><span>Stage (when the file doesn't say)</span>
                <select value={stageId} onChange={(e) => { setStageId(e.currentTarget.value); setCheck(null); }}>
                  <option value="">None</option>{stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
            </div>
          </section>
          {check && (
            <Notice tone={check.problems.length ? 'error' : 'success'}>
              Checked: {check.created.toLocaleString()} to add, {check.updated.toLocaleString()} to update{check.skipped ? `, ${check.skipped} to skip` : ''}
              {check.problems.length ? `, ${check.problems.length} rows with problems (they'll be left out).` : '. Everything looks fine.'}
            </Notice>
          )}
          {check && check.problems.length > 0 && <Problems problems={check.problems} />}
          <div class="actions">
            <Button busy={busy} onClick={() => void run(true)}>Check first</Button>
            <Button variant="primary" busy={busy} disabled={!check} onClick={() => void run(false)}>Import {upload.rows.toLocaleString()} rows</Button>
            <Button onClick={() => { setUpload(null); setCheck(null); }}>Choose another file</Button>
          </div>
        </div>
      )}
    </>
  );
}

function Problems({ problems }: { problems: ImportResult['problems'] }) {
  return (
    <ul class="problems">
      {problems.slice(0, 20).map((p) => <li key={p.row}>Row {p.row}: {p.error}</li>)}
      {problems.length > 20 && <li>…and {problems.length - 20} more.</li>}
    </ul>
  );
}
