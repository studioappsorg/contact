/**
 * Contact ·
 * web/src/pages/Welcome.tsx
 *
 * The first steps, straight after setting up and again from Help: your first person, your email
 * (unless StudioHub sends it), and a follow-up plan. Each step is done here; nothing changes
 * until a button is pressed, so running them again is safe.
 *
 * Copyright (c) 2026 Gavin Melhuish
 * MIT License; see LICENSE in the project root.
 * SPDX-License-Identifier: MIT
 */

import type { ComponentChildren } from 'preact';
import { useState } from 'preact/hooks';
import { api, type Person, type Sequence } from '../api';
import { useTitle } from '../hooks';
import { Link } from '../router';
import { useHub } from '../session';
import { Button, Field, Notice, PageHeader, TextArea, UserError, useSubmit } from '../ui';
import { MailAccountCard } from './AccountEmail';

export function Welcome() {
  useTitle('First steps');
  const hub = useHub();
  const [step, setStep] = useState(1);
  const [person, setPerson] = useState<Person | null>(null);
  const steps = hub ? ['person', 'sequence'] : ['person', 'email', 'sequence'];
  const at = (key: string) => steps.indexOf(key) + 1;
  const next = () => setStep(step + 1);
  return (
    <>
      <PageHeader title="Let's get you started" intro="A few quick steps. You can change everything later, and skip anything you've done." />
      <ol class="steps">
        <Step n={at('person')} at={step} title="Your first person">
          <FirstPerson onDone={(p) => { setPerson(p); next(); }} onSkip={next} />
        </Step>
        {!hub && (
          <Step n={at('email')} at={step} title="Your email" why="So you can write to people from here, and their replies show on their timeline."
                aside={<Button variant="primary" onClick={next}>Next</Button>}>
            <MailAccountCard />
          </Step>
        )}
        <Step n={at('sequence')} at={step} title="Plan your follow-ups">
          <FirstSequence person={person} onDone={next} />
        </Step>
      </ol>
      {step > steps.length && (
        <div class="welcome__done">
          <Notice tone="success">You're set. Each morning, Today shows who to call, write to or chase.</Notice>
          <div class="actions"><Link href="/today" class="btn btn--primary">Go to Today</Link></div>
        </div>
      )}
    </>
  );
}

function Step({ n, at, title, why, aside, children }: {
  n: number; at: number; title: string; why?: string; aside?: ComponentChildren; children: ComponentChildren;
}) {
  const open = n === at;
  const done = at > n;
  return (
    <li class={`step${open ? ' is-open' : ''}${done ? ' is-done' : ''}`}>
      <div class="step__head">
        <span class="step__mark">{done ? '✓' : n}</span>
        <span class="step__title"><strong>{title}</strong>{open && why && <small>{why}</small>}</span>
        {open && aside && <span class="step__aside">{aside}</span>}
      </div>
      {open && <div class="step__body">{children}</div>}
    </li>
  );
}

function FirstPerson({ onDone, onSkip }: { onDone: (p: Person) => void; onSkip: () => void }) {
  const [first, setFirst] = useState('');
  const [last, setLast] = useState('');
  const [email, setEmail] = useState('');
  const { busy, error, onSubmit } = useSubmit(async () => {
    onDone(await api<Person>('/people', 'POST', {
      first_name: first, last_name: last,
      emails: email.trim() ? [{ email: email.trim(), label: 'work', is_primary: true }] : [],
    }));
  });
  return (
    <form class="form" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="form-grid">
        <Field label="First name" value={first} onValue={setFirst} required />
        <Field label="Last name" value={last} onValue={setLast} />
        <Field label="Email" type="email" value={email} onValue={setEmail} />
      </div>
      <p class="hint">Lots of people already? Import a spreadsheet from People.</p>
      <div class="actions">
        <Button type="submit" variant="primary" busy={busy}>Next</Button>
        <button type="button" class="link-btn" onClick={onSkip}>I've done this</button>
      </div>
    </form>
  );
}

function FirstSequence({ person, onDone }: { person: Person | null; onDone: () => void }) {
  const [name, setName] = useState('New enquiry');
  const [days, setDays] = useState('3');
  const [subject, setSubject] = useState('Following up');
  const [body, setBody] = useState('Hi {{first_name}},\n\nI wanted to check in. Is there anything I can help with?');
  const [made, setMade] = useState<Sequence | null>(null);
  const [start, setStart] = useState(Boolean(person?.emails.length));
  const [skipped, setSkipped] = useState('');
  const { busy, error, onSubmit } = useSubmit(async () => {
    const wait = Number(days);
    if (!(wait >= 0)) throw new UserError('Put in a number of days.');
    const seq = await api<Sequence>('/sequences', 'POST', { name: name.trim(), description: '' });
    await api(`/sequences/${seq.id}/steps`, 'POST', {
      type: 'email', delay_days: wait, delay_basis: 'previous', send_time: '09:00', skip_weekends: true,
      send_mode: 'review', subject, body, task_title: '', series_id: '',
    });
    if (person && start) {
      const r = await api<{ enrolled: unknown[]; skipped: Array<{ reason: string }> }>('/enrolments', 'POST', { sequence_id: seq.id, person_ids: [person.id] });
      if (r.skipped.length) setSkipped(r.skipped[0]!.reason);
    }
    setMade(seq);
  });
  if (made) {
    return (
      <div class="form">
        <p>{made.name} is ready. Each email waits for you to check it before it goes.</p>
        {person && start && !skipped && <p class="muted">{person.first_name} is on it.</p>}
        {skipped && <Notice>{person?.first_name} isn't on it: {skipped}</Notice>}
        {!start && <p class="muted">To put someone on it, open them, choose Sequences, and press Add.</p>}
        <div class="actions">
          <Link href={`/sequences/${made.id}`} class="btn">Open it</Link>
          <Button variant="primary" onClick={onDone}>Finish</Button>
        </div>
      </div>
    );
  }
  return (
    <form class="form" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      <p class="muted">A sequence sends emails and makes tasks on the right days, so nobody is forgotten.</p>
      <div class="form-grid">
        <Field label="Call it" value={name} onValue={setName} required />
        <Field label="Email them after, in days" type="number" min={0} value={days} onValue={setDays} required />
      </div>
      <Field label="Subject" value={subject} onValue={setSubject} required />
      <TextArea label="What it says" value={body} onValue={setBody} rows={4} required />
      {person && (
        <label class="check"><input type="checkbox" checked={start} onChange={(e) => setStart(e.currentTarget.checked)} /><span>Start it for {person.first_name} now</span></label>
      )}
      <div class="actions">
        <Button type="submit" variant="primary" busy={busy}>Make it</Button>
        <button type="button" class="link-btn" onClick={onDone}>Later</button>
      </div>
    </form>
  );
}
