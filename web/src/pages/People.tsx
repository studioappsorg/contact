import { useState } from 'preact/hooks';
import type { PersonSummary } from '../api';
import { memberName, useMembers, useTitle } from '../hooks';
import { Link, navigate, useQuery } from '../router';
import { useSession } from '../session';
import { Button, EmptyState, formatDate, Notice, PageHeader, useDebounced, usePaged } from '../ui';

export function People() {
  useTitle('People');
  const query = useQuery();
  const { session } = useSession();
  const members = useMembers();
  const [q, setQ] = useState(query.get('q') ?? '');
  const [owner, setOwner] = useState(query.get('owner') ?? '');
  const [order, setOrder] = useState(query.get('order') ?? 'name');
  const term = useDebounced(q);
  const params = new URLSearchParams({ order });
  if (term) params.set('q', term);
  if (owner) params.set('owner', owner === 'me' ? session.user.id : owner);
  const list = usePaged<PersonSummary>(`/people?${params}`);

  return (
    <>
      <PageHeader title="People" intro="Everyone you deal with: leads, clients and contacts."
                  actions={<Button variant="primary" onClick={() => navigate('/people/new')}>Add person</Button>} />
      <div class="toolbar">
        <input class="search" type="search" placeholder="Search name, email, phone or job title" value={q}
               onInput={(e) => setQ(e.currentTarget.value)} aria-label="Search people" />
        <select value={owner} onChange={(e) => setOwner(e.currentTarget.value)} aria-label="Owner">
          <option value="">Everyone's</option>
          <option value="me">Mine</option>
          <option value="none">No owner</option>
          {members.filter((m) => m.id !== session.user.id).map((m) => <option key={m.id} value={m.id}>{m.name || m.email}</option>)}
        </select>
        <select value={order} onChange={(e) => setOrder(e.currentTarget.value)} aria-label="Order">
          <option value="name">By name</option>
          <option value="recent">Recently changed</option>
          <option value="created">Newest first</option>
        </select>
      </div>
      {list.error && <Notice tone="error">{list.error}</Notice>}
      {list.state === 'loading' && <p class="muted">Loading…</p>}
      {list.state === 'ready' && list.items.length === 0 && (
        term || owner
          ? <EmptyState title="No one matches"><p>Try a different search.</p></EmptyState>
          : <EmptyState title="No people yet"><p>Add the first person you deal with.</p></EmptyState>
      )}
      {list.items.length > 0 && (
        <table class="table">
          <thead>
            <tr>
              <th>Name</th><th>Email</th><th>Phone</th>
              <th>Owner</th><th>Changed</th>
            </tr>
          </thead>
          <tbody>
            {list.items.map((p) => (
              <tr key={p.id}>
                <td>
                  <Link href={`/people/${p.id}`} class="row-link"><strong>{p.name}</strong></Link>
                  {p.job_title && <div class="muted small">{p.job_title}</div>}
                </td>
                <td>{p.primary_email ?? ''}</td>
                <td>{p.primary_phone ?? ''}</td>
                <td>{memberName(members, p.owner_user_id)}</td>
                <td class="muted small">{formatDate(p.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.hasMore && (
        <div class="more"><Button busy={list.loadingMore} onClick={list.more}>Show more</Button></div>
      )}
    </>
  );
}

