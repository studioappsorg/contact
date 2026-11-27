/**
 * The first-run checklist on Today: the few things that make ClientStudio useful, ticked off
 * as they're done. It goes away once everything is done, or when you hide it.
 */

import { api } from './api';
import { prefsBoolean } from './prefsx';
import { Link } from './router';
import { useIsOwner } from './session';
import { useLoad } from './ui';

interface Step { key: string; done: boolean }

const TEXT: Record<string, { label: string; href: string; owners?: boolean; why: string }> = {
  people: { label: 'Add your people', href: '/people', why: 'Add them one by one, or import a spreadsheet.' },
  email: { label: 'Set up your email', href: '/account', why: 'So you can email people from their page, and sequences can send.' },
  sequence: { label: 'Plan your follow-ups', href: '/sequences', why: 'A sequence of emails and tasks from first contact.' },
  mailstudio: { label: 'Connect MailStudio', href: '/settings', owners: true, why: 'Unsubscribes stay in step, and tags fill your lists.' },
  website: { label: 'Connect your website', href: '/settings', owners: true, why: 'Enquiries arrive as new people.' },
};

export function GettingStarted() {
  const owner = useIsOwner();
  const [hidden, setHidden] = prefsBoolean('guide_hidden', false);
  const [result] = useLoad(() => (hidden ? Promise.resolve({ steps: [] as Step[] }) : api<{ steps: Step[] }>('/getting-started')), [hidden]);
  if (hidden || result.state !== 'ready') return null;
  const steps = result.data.steps.filter((s) => TEXT[s.key] && (owner || !TEXT[s.key]!.owners));
  const left = steps.filter((s) => !s.done).length;
  if (!steps.length || !left) return null;
  return (
    <section class="card guide-card" aria-labelledby="guide-title">
      <div class="guide-card__head">
        <h2 id="guide-title" class="card__title">Getting started <span class="muted small">{steps.length - left} of {steps.length} done</span></h2>
        <button type="button" class="link-button small" onClick={() => setHidden(true)}>Hide this</button>
      </div>
      <ol class="guide-steps">
        {steps.map((s) => {
          const t = TEXT[s.key]!;
          return (
            <li key={s.key} class={s.done ? 'is-done' : ''}>
              <span class="guide-steps__mark" aria-hidden="true">{s.done ? '✓' : ''}</span>
              <span>
                {s.done ? <s>{t.label}</s> : <Link href={t.href}><strong>{t.label}</strong></Link>}
                <span class="sr-only">{s.done ? ' (done)' : ''}</span>
                {!s.done && <span class="muted small"> — {t.why}</span>}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
