/** The account's settings (owners). Features add their own cards. */

import { useState } from 'preact/hooks';
import { api, type ApiKey, type GeneralSettings } from '../api';
import { useStages, useTitle } from '../hooks';
import { FieldsCard, StagesCard, TagsCard } from './SettingsModel';
import { EmailCard } from './SettingsEmail';
import { PipelineCard } from './SettingsPipeline';
import { RulesCard, StudioAppsCard, WebhooksCard, WebsiteCard } from './SettingsApps';
import { BackupCard } from './SettingsBackup';
import { useSession } from '../session';
import { Button, Checkbox, CopyText, Field, formatDate, Loading, Notice, PageHeader, Select, useLoad, useSubmit } from '../ui';

const WEEKDAYS: Array<[string, string]> = [
  ['1', 'Monday'], ['0', 'Sunday'], ['6', 'Saturday'],
];

const SECTIONS: Array<[string, string]> = [
  ['set-business', 'Business'], ['set-email', 'Email'], ['set-stages', 'Stages and fields'], ['set-apps', 'Studio apps'],
  ['set-website', 'Website'], ['set-developers', 'Webhooks and keys'], ['set-backups', 'Backups'],
];

export function SettingsPage() {
  useTitle('Settings');
  const stages = useStages();
  return (
    <>
      <PageHeader title="Settings" intro="How ClientStudio works for this account." />
      <nav class="jump" aria-label="Settings sections">
        {SECTIONS.map(([id, label]) => (
          <button key={id} type="button" class="chip" onClick={() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })}>{label}</button>
        ))}
      </nav>
      <div class="settings">
        <div id="set-business" class="settings__group"><AccountName /><General /></div>
        <div id="set-email" class="settings__group"><EmailCard /></div>
        <div id="set-stages" class="settings__group"><StagesCard /><PipelineCard /><FieldsCard /><TagsCard /></div>
        <div id="set-apps" class="settings__group"><StudioAppsCard /><RulesCard stages={stages} /></div>
        <div id="set-website" class="settings__group"><WebsiteCard stages={stages} /></div>
        <div id="set-developers" class="settings__group"><WebhooksCard /><ApiKeys /></div>
        <div id="set-backups" class="settings__group"><BackupCard /></div>
      </div>
    </>
  );
}

function AccountName() {
  const { session, updateUser } = useSession();
  const [name, setName] = useState(session.account?.name ?? '');
  const [saved, setSaved] = useState(false);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api('/accounts/current', 'PATCH', { name });
    updateUser(await api('/auth/me'));
    setSaved(true);
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Business</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <Field label="Account name" value={name} onValue={(v) => { setName(v); setSaved(false); }} required />
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function General() {
  const [result] = useLoad(async () => {
    const [settings, zones] = await Promise.all([
      api<{ general: GeneralSettings }>('/settings'),
      api<{ data: string[] }>('/settings/timezones'),
    ]);
    return { general: settings.general, zones: zones.data };
  });
  return <Loading result={result}>{() => result.state === 'ready' && <GeneralForm initial={result.data.general} zones={result.data.zones} />}</Loading>;
}

function GeneralForm({ initial, zones }: { initial: GeneralSettings; zones: string[] }) {
  const [value, setValue] = useState(initial);
  const [saved, setSaved] = useState(false);
  const set = (patch: Partial<GeneralSettings>) => { setValue({ ...value, ...patch }); setSaved(false); };
  const { busy, error, onSubmit } = useSubmit(async () => {
    setValue(await api<GeneralSettings>('/settings/general', 'PUT', value));
    setSaved(true);
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      <h2>Time and money</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice tone="success">Saved.</Notice>}
      <div class="form-grid">
        <Select label="Time zone" value={value.timezone} onValue={(timezone) => set({ timezone })}
                options={zones.map((z): [string, string] => [z, z.replace(/_/g, ' ')])}
                hint="Used for due dates, digests and sending times." />
        <Field label="Currency" value={value.currency} onValue={(currency) => set({ currency })} hint="Three letters, e.g. AUD." />
        <Select label="Week starts on" value={String(value.week_starts)} onValue={(v) => set({ week_starts: Number(v) })} options={WEEKDAYS} />
      </div>
      <div><Button type="submit" variant="primary" busy={busy}>Save</Button></div>
    </form>
  );
}

function ApiKeys() {
  const [result, reload] = useLoad(() => api<{ data: ApiKey[] }>('/api-keys'));
  const [name, setName] = useState('');
  const [write, setWrite] = useState(true);
  const [made, setMade] = useState<string | null>(null);
  const { busy, error, onSubmit } = useSubmit(async () => {
    const key = await api<{ token: string }>('/api-keys', 'POST', { name, scopes: write ? ['read', 'write'] : ['read'] });
    setMade(key.token);
    setName('');
    reload();
  });
  const rotate = async (id: string) => {
    if (!confirm('Make a new key in its place? The old one stops working now, so update whatever uses it.')) return;
    const key = await api<{ token: string }>(`/api-keys/${id}/rotate`, 'POST');
    setMade(key.token);
    reload();
  };
  const revoke = async (id: string) => {
    if (!confirm('Revoke this key? Anything using it stops working.')) return;
    await api(`/api-keys/${id}`, 'DELETE');
    reload();
  };
  return (
    <section class="card form-card">
      <h2>API keys</h2>
      <p class="muted small">For scripts, your website and other apps. Each key works on this account only.</p>
      {made && <Notice tone="success">Copy this key now, it won't be shown again: <CopyText text={made} /></Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        result.data.data.length === 0 ? <p class="muted">No keys yet.</p> : (
          <ul class="plain-list">
            {result.data.data.map((k) => (
              <li key={k.id}>
                <span><strong>{k.name}</strong> <code>{k.prefix}…</code> <span class="muted small">{k.scopes.join(', ')} · used {formatDate(k.last_used_at)}</span></span>
                <span class="row-actions">
                  <Button onClick={() => void rotate(k.id)}>Replace</Button>
                  <Button variant="danger" onClick={() => void revoke(k.id)}>Revoke</Button>
                </span>
              </li>
            ))}
          </ul>
        )
      )}</Loading>
      <form class="toolbar" onSubmit={onSubmit}>
        {error && <Notice tone="error">{error}</Notice>}
        <Field label="New key name" value={name} onValue={setName} required placeholder="e.g. Website" />
        <Checkbox label="Can make changes" checked={write} onChecked={setWrite} />
        <Button type="submit" busy={busy}>Make key</Button>
      </form>
    </section>
  );
}
