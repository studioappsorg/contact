/** The search box in the app bar: people, organisations, deals and notes at once. Press / to focus. */

import { useEffect, useRef, useState } from 'preact/hooks';
import { api, type SearchResults } from './api';
import { navigate } from './router';
import { useDebounced } from './ui';

export function GlobalSearch() {
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState<SearchResults | null>(null);
  const term = useDebounced(q.trim(), 200);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!term) { setResults(null); return; }
    let current = true;
    void api<SearchResults>(`/search?q=${encodeURIComponent(term)}`).then((r) => current && setResults(r)).catch(() => undefined);
    return () => { current = false; };
  }, [term]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) && !target.isContentEditable) {
        e.preventDefault();
        input.current?.focus();
      }
    };
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('keydown', key);
    document.addEventListener('mousedown', close);
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('mousedown', close); };
  }, []);

  const go = (href: string) => { setOpen(false); setQ(''); navigate(href); };
  const empty = results && !results.people.length && !results.organisations.length && !results.deals.length && !results.notes.length;
  return (
    <div class="global-search" ref={box}>
      <input ref={input} type="search" value={q} placeholder="Search  /" aria-label="Search everything"
             onFocus={() => setOpen(true)} onInput={(e) => { setQ(e.currentTarget.value); setOpen(true); }}
             onKeyDown={(e) => {
               if (e.key === 'Escape') { setOpen(false); input.current?.blur(); }
               if (e.key === 'Enter' && q.trim()) go(`/people?q=${encodeURIComponent(q.trim())}`);
             }} />
      {open && results && (
        <div class="global-search__menu" role="listbox">
          {empty && <p class="muted small picker__empty">Nothing found.</p>}
          {results.people.length > 0 && <p class="global-search__group">People</p>}
          {results.people.map((p) => (
            <button key={p.id} type="button" class="picker__item" onClick={() => go(`/people/${p.id}`)}>
              <strong>{p.name}</strong> <span class="muted small">{p.organisation?.name ?? p.primary_email ?? ''}</span>
            </button>
          ))}
          {results.organisations.length > 0 && <p class="global-search__group">Organisations</p>}
          {results.organisations.map((o) => (
            <button key={o.id} type="button" class="picker__item" onClick={() => go(`/organisations/${o.id}`)}>
              <strong>{o.name}</strong> <span class="muted small">{o.website}</span>
            </button>
          ))}
          {results.deals.length > 0 && <p class="global-search__group">Deals</p>}
          {results.deals.map((d) => (
            <button key={d.id} type="button" class="picker__item" onClick={() => go(`/deals/${d.id}`)}>
              <strong>{d.title}</strong> <span class="muted small">{d.status}</span>
            </button>
          ))}
          {results.notes.length > 0 && <p class="global-search__group">Notes and calls</p>}
          {results.notes.map((n) => (
            <button key={n.id} type="button" class="picker__item"
                    onClick={() => go(n.deal_id ? `/deals/${n.deal_id}` : n.person_id ? `/people/${n.person_id}` : `/organisations/${n.organisation_id}`)}>
              <span class="small">{n.person_name && <strong>{n.person_name}: </strong>}{n.subject || n.snippet}</span>
            </button>
          ))}
          {q.trim() && <button type="button" class="picker__item picker__create" onClick={() => go(`/people?q=${encodeURIComponent(q.trim())}`)}>All people matching “{q.trim()}” →</button>}
        </div>
      )}
    </div>
  );
}
