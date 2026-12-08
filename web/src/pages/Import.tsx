/** Import people from a CSV: upload → match columns → check → import. */

import { Pages, Steps } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, uploadForm, type ImportResult, type ImportUpload } from '../api';
import { TagInput } from '../components';
import { useStages } from '../hooks';
import { navigate } from '../router';
import { Button, describe, Notice } from '../ui';

export function ImportPeople() {
  const stages = useStages();
  const [upload, setUpload] = useState<ImportUpload | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [onDuplicate, setOnDuplicate] = useState('update');
  const [tags, setTags] = useState<string[]>([]);
  const [stageId, setStageId] = useState('');
  const [check, setCheck] = useState<ImportResult | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async (file: File) => {
    setBusy(true); setError(null);
    try {
      const form = new FormData();
      form.append('file', file);
      const up = await uploadForm<ImportUpload>('/import', form);
      setUpload(up); setMapping(up.mapping); setCheck(null); setStep(1);
    } catch (e) {
      setError(describe(e));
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
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };

  const again = () => { setUpload(null); setCheck(null); setDone(null); setStep(0); };
  const at = !upload ? 0 : step;

  if (done) {
    return (
      <div class="card form-card">
        <h2>Imported</h2>
        <p><strong>{done.created.toLocaleString()}</strong> added, <strong>{done.updated.toLocaleString()}</strong> updated{done.skipped ? <>, <strong>{done.skipped}</strong> skipped</> : null}.</p>
        {done.problems.length > 0 && <Problems problems={done.problems} />}
        <div class="actions"><Button variant="primary" onClick={() => { again(); navigate('/people?order=created'); }}>See them</Button><Button onClick={again}>Import another file</Button></div>
      </div>
    );
  }

  return (
    <div class="card import">
      <Steps label="Importing" steps={['Choose a file', 'Match the columns', 'Options', 'Check and import']} at={at} reached={upload ? 3 : 0}
             onStep={(n) => { if (n === 0) again(); else setStep(n); }} />
      {error && <Notice tone="error">{error}</Notice>}
      {!upload && (
        <label class="dropzone">
          <strong>Choose a CSV file</strong>
          <span class="muted small">From Excel, Google Sheets, another app or your phone. The first row should be column names. Up to 50,000 rows.</span>
          <input type="file" accept=".csv,text/csv" disabled={busy} onChange={(e) => { const f = e.currentTarget.files?.[0]; if (f) void send(f); }} />
        </label>
      )}
      {upload && at === 1 && (
        <div class="form">
          <p class="muted small">{upload.filename}: {upload.rows.toLocaleString()} rows. Columns left on “Skip” aren’t imported.</p>
          <Pages items={upload.headers} row={50} head={110}>
            {(shown) => (
              <table class="table table--plain mapping">
                <thead><tr><th>Column in your file</th><th>Example</th><th class="table__actions">Goes into</th></tr></thead>
                <tbody>
                  {shown.map((h) => (
                    <tr key={h}>
                      <td><strong>{h}</strong></td>
                      <td class="muted small">{upload.sample.map((r) => r[upload.headers.indexOf(h)]).filter(Boolean).slice(0, 2).join(' · ')}</td>
                      <td class="table__actions">
                        <select value={mapping[h] ?? ''} aria-label={`${h} goes into`} onChange={(e) => { setMapping({ ...mapping, [h]: e.currentTarget.value }); setCheck(null); }}>
                          <option value="">Skip</option>
                          {Object.entries(upload.targets).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Pages>
          <div class="actions"><Button variant="primary" onClick={() => setStep(2)}>Next</Button></div>
        </div>
      )}
      {upload && at === 2 && (
        <div class="form">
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
          <div class="actions"><Button variant="primary" onClick={() => setStep(3)}>Next</Button><Button onClick={() => setStep(1)}>Back</Button></div>
        </div>
      )}
      {upload && at === 3 && (
        <div class="form">
          {!check && <p>Press <strong>Check first</strong> to see what will happen. It changes nothing.</p>}
          {check && (
            <Notice tone={check.problems.length ? 'error' : 'success'}>
              Checked: {check.created.toLocaleString()} to add, {check.updated.toLocaleString()} to update{check.skipped ? `, ${check.skipped} to skip` : ''}
              {check.problems.length ? `, ${check.problems.length} rows with problems (they’ll be left out).` : '. Everything looks fine.'}
            </Notice>
          )}
          {check && check.problems.length > 0 && <Problems problems={check.problems} />}
          <div class="actions">
            {check
              ? <Button variant="primary" busy={busy} onClick={() => void run(false)}>Import {upload.rows.toLocaleString()} rows</Button>
              : <Button variant="primary" busy={busy} onClick={() => void run(true)}>Check first</Button>}
            <Button onClick={() => setStep(2)}>Back</Button>
          </div>
        </div>
      )}
    </div>
  );
}

function Problems({ problems }: { problems: ImportResult['problems'] }) {
  return (
    <ul class="problems">
      {problems.slice(0, 8).map((p) => <li key={p.row}>Row {p.row}: {p.error}</li>)}
      {problems.length > 8 && <li>…and {problems.length - 8} more.</li>}
    </ul>
  );
}
