/** The administrator's view: every account on the install, and starting a new one. */

import { Pages } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type AdminAccount, type Session } from '../api';
import { ask, FormBox } from '../box';
import { useTitle } from '../hooks';
import { HOME } from '../nav';
import { navigate } from '../router';
import { useSession } from '../session';
import { Button, describe, EmptyState, Field, formatDate, Loading, Notice, PageHeader, useLoad, useSubmit } from '../ui';

export function AllAccounts() {
  useTitle('All accounts');
  const { session, updateUser } = useSession();
  const [result, reload] = useLoad(() => (session.user.is_admin ? api<{ data: AdminAccount[] }>('/accounts/all') : Promise.resolve({ data: [] })));
  const [name, setName] = useState('');
  const [adding, setAdding] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { busy, error, onSubmit } = useSubmit(async () => {
    updateUser(await api<Session>('/accounts', 'POST', { name, open: true }));
    navigate(HOME);
  });
  if (!session.user.is_admin) return <EmptyState title="Only for the install's administrator" />;
  const act = (work: () => Promise<unknown>) => {
    setProblem(null);
    work().catch((e: unknown) => setProblem(describe(e)));
  };
  const toggle = async (a: AdminAccount) => {
    const suspend = a.status === 'active';
    if (suspend && !(await ask(`Suspend ${a.name}?`, 'Suspend it', 'No one can open it until you reactivate it.'))) return;
    act(async () => { await api(`/accounts/${a.id}/status`, 'PATCH', { status: suspend ? 'suspended' : 'active' }); reload(); });
  };
  const open = (id: string) => act(async () => {
    updateUser(await api<Session>(`/accounts/${id}/open`, 'POST'));
    navigate(HOME);
  });
  return (
    <>
      <PageHeader title="All accounts" intro="Every business using this install."
                  actions={<Button variant="primary" onClick={() => setAdding(true)}>New account</Button>} />
      {problem && <Notice tone="error">{problem}</Notice>}
      <Loading result={result}>{() => result.state === 'ready' && (
        <Pages items={result.data.data} row={50}>{(shown) => <table class="table">
          <thead><tr><th>Account</th><th>Owners</th><th>People</th><th>Started</th><th /></tr></thead>
          <tbody>
            {shown.map((a) => (
              <tr key={a.id}>
                <td><strong>{a.name}</strong>{a.status !== 'active' && <span class="badge badge--paused">Suspended</span>}</td>
                <td>{a.owners.join(', ') || '—'}</td>
                <td>{a.contacts.toLocaleString()}</td>
                <td class="muted small">{formatDate(a.created_at)}</td>
                <td class="table__actions"><span class="row-actions">
                  {a.status === 'active' && <Button onClick={() => open(a.id)}>Open</Button>}
                  <Button variant="danger" onClick={() => void toggle(a)}>{a.status === 'active' ? 'Suspend' : 'Reactivate'}</Button>
                </span></td>
              </tr>
            ))}
          </tbody>
        </table>}</Pages>
      )}</Loading>
      {adding && (
        <FormBox title="Start a new account" action="Start account" busy={busy} error={error} onSubmit={onSubmit} onClose={() => setAdding(false)}>
          <Field label="Business name" value={name} onValue={setName} required />
        </FormBox>
      )}
    </>
  );
}

export function NoAccount() {
  return (
    <EmptyState title="No account open">
      <p>You don't belong to any account on this install yet. Ask an owner to add you.</p>
    </EmptyState>
  );
}
