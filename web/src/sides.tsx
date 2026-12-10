/**
 * The panels beside every screen. Left: what to do next, and what's coming up. Right: how to do
 * what this screen is for, in a few short steps, with the exact words on the buttons.
 */

import type { PanelContent } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api, type Page, type QueueItem, type Task } from './api';
import { prefsBoolean } from './prefsx';
import { Link } from './router';
import { useHub, useIsOwner, useSession } from './session';
import { formatDue, tasksChanged } from './tasks';
import { count } from './ui';

// ---------------------------------------------------------------------------
// Left: what to do next

interface Overview {
  tasks: Task[];
  drafts: number;
  deals: number;
  steps: Array<{ key: string; done: boolean }>;
}

async function load(): Promise<Overview> {
  const [tasks, drafts, deals, guide] = await Promise.all([
    api<{ data: Task[] }>('/tasks?view=open&assignee=me&limit=500'),
    api<{ data: QueueItem[] }>('/sequences/queue?mine=true'),
    api<Page<unknown> & { total: number }>('/deals?status=open&limit=1&offset=0'),
    api<{ steps: Overview['steps'] }>('/getting-started'),
  ]);
  return { tasks: tasks.data, drafts: drafts.data.length, deals: deals.total, steps: guide.steps };
}

export function useNextSteps(path: string): PanelContent {
  const { session } = useSession();
  const account = session.account?.id;
  const [overview, setOverview] = useState<Overview | null>(null);
  useEffect(() => {
    if (!account) return;
    let current = true;
    const read = () => void load().then((o) => current && setOverview(o)).catch(() => undefined);
    read();
    tasksChanged.addEventListener('change', read);
    return () => {
      current = false;
      tasksChanged.removeEventListener('change', read);
    };
  }, [path, account]);
  return {
    title: 'What to do next',
    count: overview ? overview.tasks.filter((t) => t.state === 'overdue' || t.state === 'today').length + (overview.drafts ? 1 : 0) : 0,
    body: overview && <NextSteps overview={overview} />,
  };
}

/** The few things that make Contact useful, until they're done (or hidden). */
const SET_UP: Record<string, { title: string; detail: string; href: string; owners?: boolean }> = {
  people: { title: 'Add your people', detail: 'A few quick steps to start', href: '/welcome' },
  email: { title: 'Set up your email', detail: 'So you can write to people from here', href: '/account/email' },
  sequence: { title: 'Plan your follow-ups', detail: 'Emails and tasks, on the right days', href: '/sequences' },
  campaign: { title: 'Connect Campaign', detail: 'Keeps unsubscribes in step', href: '/settings/apps', owners: true },
  website: { title: 'Connect your website', detail: 'Enquiries arrive as new people', href: '/settings/website', owners: true },
};

function Next({ href, title, detail, now }: { href: string; title: string; detail: string; now?: boolean }) {
  return (
    <li class={`next${now ? ' next--now' : ''}`}>
      <Link href={href} class="next__link"><strong>{title}</strong><span>{detail}</span></Link>
    </li>
  );
}

const about = (t: Task) => t.person?.name ?? t.organisation?.name ?? t.deal?.title ?? '';
const place = (t: Task) =>
  t.person ? `/people/${t.person.id}/tasks` : t.organisation ? `/organisations/${t.organisation.id}/tasks` : t.deal ? `/deals/${t.deal.id}/tasks` : '/today';
const words = (t: Task) => [formatDue(t), about(t)].filter(Boolean).join(' · ');

function NextSteps({ overview: o }: { overview: Overview }) {
  const owner = useIsOwner();
  const [hidden, setHidden] = prefsBoolean('guide_hidden', false);
  const overdue = o.tasks.filter((t) => t.state === 'overdue');
  const today = o.tasks.filter((t) => t.state === 'today');
  const due = [...overdue, ...today];
  const coming = o.tasks.filter((t) => t.state === 'upcoming').slice(0, 3);
  const setUp = hidden ? [] : o.steps.filter((s) => !s.done && SET_UP[s.key] && (owner || !SET_UP[s.key]!.owners));
  return (
    <>
      <ul class="next-list">
        {o.drafts > 0 && <Next now href="/today/emails" title={`Check ${count(o.drafts, 'email')}`} detail="Ready for you to send" />}
        {due.slice(0, 3).map((t) => <Next key={t.id} now={t.state === 'overdue'} href={place(t)} title={t.title} detail={words(t)} />)}
        {due.length > 3 && <li class="small"><Link href="/today">And {due.length - 3} more</Link></li>}
        {setUp.slice(0, due.length ? 1 : 2).map((s) => <Next key={s.key} {...SET_UP[s.key]!} />)}
        {!due.length && !o.drafts && !setUp.length && <li class="muted">Nothing waiting. You’re up to date.</li>}
      </ul>
      {setUp.length > 0 && <p class="next-hide"><button type="button" class="link-btn small" onClick={() => setHidden(true)}>Hide set-up tips</button></p>}
      <h3 class="side-title">Coming up</h3>
      {coming.length ? (
        <ul class="coming">
          {coming.map((t) => <li key={t.id}><Link href={place(t)}>{t.title}</Link><span>{words(t)}</span></li>)}
        </ul>
      ) : <p class="muted small coming">No tasks after today.</p>}
      <dl class="side-figures">
        <div><dt>Overdue tasks</dt><dd>{overdue.length}</dd></div>
        <div><dt>Due today</dt><dd>{today.length}</dd></div>
        <div><dt>Open deals</dt><dd>{o.deals}</dd></div>
      </dl>
    </>
  );
}

// ---------------------------------------------------------------------------
// Right: how to

interface Help { steps?: string[]; good?: string[] }

const TIMELINE: Help = {
  steps: ['Press Add note, Log call or Log meeting.', 'Write what happened.', 'Press Save.'],
  good: ['The newest is at the top.', 'Click one to read all of it.'],
};
const TASKS: Help = {
  steps: ['Press Tomorrow, In 3 days or In a week for a quick follow-up.', 'For anything else, press Add task.', 'Tick it when it’s done.'],
  good: ['Tasks show on Today when they’re due.'],
};
const HISTORY: Help = { good: ['Every change, who made it and when.'] };

/** Most specific first: the first that matches is used. `alone`: only where Contact isn't behind StudioHub. */
const HELP: Array<[screen: RegExp, help: Help, alone?: true]> = [
  [/^\/today\/emails/, {
    steps: ['Click an email to open it.', 'Make it right for the person.', 'Press Send, or Skip this one.'],
    good: ['These come from your sequences. Nothing goes until you press Send.'],
  }],
  [/^\/today\/done/, { good: ['Ticked one by mistake? Untick it.'] }],
  [/^\/today/, {
    steps: ['Start with the ones in red: they’re overdue.', 'Tick each one when it’s done.', 'Something new? Press Add task.'],
    good: ['Not today? Press Tomorrow or +1 week.', 'Press Everyone’s to see the whole team’s.'],
  }],
  [/^\/people\/import/, {
    steps: ['Save your spreadsheet as a CSV file.', 'Choose it, and check where each column goes.', 'Press Check first, then Import.'],
    good: ['Someone already here isn’t added twice.', 'Check first changes nothing.'],
  }],
  [/^\/people\/duplicates/, {
    steps: ['Choose Keep this one on the best of them.', 'Untick anyone who’s really someone else.', 'Press Merge.'],
    good: ['Nothing is lost: notes, tasks and deals all move across.'],
  }],
  [/^\/people\/new/, {
    steps: ['Put in their name.', 'Press Next for their email and phone.', 'Press Add person.'],
    good: ['In a hurry? Press Add person now.'],
  }],
  [/^\/people\/[^/]+\/timeline/, TIMELINE],
  [/^\/people\/[^/]+\/tasks/, TASKS],
  [/^\/people\/[^/]+\/deals/, {
    steps: ['Press New deal.', 'Say what it is and what it’s worth.', 'Press Start deal.'],
    good: ['A deal is work you’re trying to win.'],
  }],
  [/^\/people\/[^/]+\/sequences/, {
    steps: ['Choose a sequence.', 'Press Add.'],
    good: ['Each email waits for you to check it, unless it’s set to Auto-send.', 'Press Pause or Stop at any time.'],
  }],
  [/^\/people\/[^/]+\/permissions/, {
    steps: ['Tick or choose what they’ve told you.', 'Say how you know.', 'Press Record change.'],
    good: ['Do not contact stops everything. Do not email stops only email.', 'The other Studio apps follow this too.'],
  }],
  [/^\/people\/[^/]+\/history/, HISTORY],
  [/^\/people\/[^/]+/, {
    steps: ['To write to them, press Email.', 'To change their details, press Edit.', 'To note a call, choose Timeline.'],
    good: ['Choose their Stage at the top, from first contact to past client.'],
  }],
  [/^\/people/, {
    steps: ['Type part of a name to find someone.', 'Click them to see everything about them.', 'Someone new? Press Add person.'],
    good: ['Have a spreadsheet? Choose Import.', 'Press Filter to narrow the list, and Save as to keep it.'],
  }],
  [/^\/organisations\/new/, { steps: ['Put in its name.', 'Press Next for its address.', 'Press Add organisation.'], good: ['Only the name is needed.'] }],
  [/^\/organisations\/[^/]+\/people/, {
    steps: ['Type a name in the box to add someone.', 'Someone new? Press New person here.'],
    good: ['Press ✕ to take someone out. They stay in Contact.'],
  }],
  [/^\/organisations\/[^/]+\/timeline/, { ...TIMELINE, good: ['This shows everything with its people, too.', 'Click one to read all of it.'] }],
  [/^\/organisations\/[^/]+\/tasks/, TASKS],
  [/^\/organisations\/[^/]+\/deals/, { steps: ['Press New deal.', 'Say what it is and what it’s worth.', 'Press Start deal.'], good: ['This shows its people’s deals, too.'] }],
  [/^\/organisations\/[^/]+\/history/, HISTORY],
  [/^\/organisations\/[^/]+/, { steps: ['To change its details, press Edit.', 'To see who’s there, choose People.', 'To note a call, choose Timeline.'] }],
  [/^\/organisations/, {
    steps: ['Type part of a name to find one.', 'Click it to see its people.', 'A new one? Press Add organisation.'],
    good: ['These are the businesses and groups your people belong to.'],
  }],
  [/^\/deals\/new/, { steps: ['Say what the deal is.', 'Choose who it’s with.', 'Press Start deal.'], good: ['In a hurry? Press Start deal now.'] }],
  [/^\/deals\/list/, { steps: ['Choose Open, Won, Lost or All.', 'Click a deal to see it.'], good: ['Newest first.'] }],
  [/^\/deals\/[^/]+\/timeline/, TIMELINE],
  [/^\/deals\/[^/]+\/tasks/, TASKS],
  [/^\/deals\/[^/]+\/history/, HISTORY],
  [/^\/deals\/[^/]+/, {
    steps: ['Click a stage to move the deal along.', 'Got it? Press Won.', 'Missed out? Press Lost and say why.'],
    good: ['Changed your mind? Press Reopen.'],
  }],
  [/^\/deals/, {
    steps: ['Press New deal.', 'Drag it across as things move on.', 'Drop it on Won or Lost at the end.'],
    good: ['On a phone, open the deal and tap its stage.', 'Press Mine to see only yours.'],
  }],
  [/^\/sequences\/[^/]+\/people/, { good: ['Add people from their own page, under Sequences.', 'Press Stop to take someone out.'] }],
  [/^\/sequences\/[^/]+\/settings/, { good: ['Pausing holds everything until you make it active again.', 'Archived sequences are kept, out of the way.'] }],
  [/^\/sequences\/[^/]+/, {
    steps: ['Press Add a step.', 'Choose an email or a task, and how many days later.', 'Press Save step.'],
    good: ['Review first: you check each email before it goes.', 'Auto-send: it goes by itself.'],
  }],
  [/^\/sequences/, {
    steps: ['Press New sequence.', 'Add its steps: a thank-you today, a call in 3 days.', 'Add people to it from their page.'],
    good: ['It stops by itself when someone replies, if Contact reads your replies.'],
  }],
  [/^\/settings\/email/, {
    steps: ['Fill in the details from your email provider.', 'Press Save.', 'Press Send a test.'],
    good: ['You only do this once.', 'If someone looks after your email, they can help with this page.'],
  }],
  [/^\/settings\/stages/, {
    steps: ['Choose what to change along the top.', 'Press Add to make a new one.', 'Press ↑ or ↓ to change the order.'],
    good: ['The standard ones suit most businesses.'],
  }],
  [/^\/settings\/apps/, {
    steps: ['In Campaign, make an API key in Settings.', 'Paste it here.', 'Press Connect.'],
    good: ['Someone who unsubscribes in Campaign won’t be emailed from here either.', 'Choose When something arrives to set a stage or tag by itself.'],
  }],
  [/^\/settings\/website/, {
    steps: ['Put in your website’s address.', 'Press Save.', 'Press Show the form, and give it to whoever looks after your website.'],
    good: ['Then enquiries arrive here as new people.'],
  }],
  [/^\/settings\/developers/, { good: ['Most people never need this page.', 'It’s for connecting other programs.'] }],
  [/^\/settings\/backups/, {
    steps: ['Press Download a backup.', 'Keep the file somewhere safe.'],
    good: ['It holds everything in this account.', 'Restoring one replaces what’s here now.'],
  }],
  [/^\/settings/, { steps: ['Put in your business name.', 'Choose your time zone and currency.', 'Press Save.'] , good: ['Each box has its own Save.'] }, true],
  [/^\/settings/, { good: ['What StudioHub looks after is changed there, once for every app.'] }],
  [/^\/account\/digest/, { steps: ['Tick the box.', 'Choose a time.', 'Press Save.'], good: ['You only get one on days with something to do.'] }],
  [/^\/account\/snippets/, {
    steps: ['Press New snippet.', 'Write the email, and give it a name.', 'Press Save snippet.'],
    good: ['Then pick it when you’re writing to someone.', 'Everyone in the business can use it.'],
  }],
  [/^\/account$/, { good: ['Changing your password logs you out everywhere else.'] }, true],
  [/^\/account/, {
    steps: ['Choose your email provider.', 'Put in your address and password.', 'Press Save, then Send myself a test.'],
    good: ['Gmail needs an app password, not your usual one.', 'Choose Replies so answers show up here.'],
  }],
  [/^\/users/, {
    steps: ['Press Add someone.', 'Put in their name, email and a first password.', 'Tell them the password.'],
    good: ['Owners can change Settings. Everyone else can’t.'],
  }, true],
  [/^\/users/, { good: ['Add people and change what they can do in StudioHub.'] }],
  [/^\/accounts/, { good: ['Each business here is kept completely apart.'] }],
  [/^\/help/, { good: ['Click a topic to read about it.'] }],
  [/^\/welcome/, { good: ['Do these in order. It takes a few minutes.', 'You can change everything later.'] }],
];

export function useHelp(path: string): PanelContent {
  const hub = useHub();
  const owner = useIsOwner();
  const help = HELP.find(([screen, , alone]) => screen.test(path) && !(alone && hub))?.[1]
    ?? { good: owner ? ['Choose a section at the top.'] : ['Choose a section at the top.', 'Something missing? Ask an owner.'] };
  return {
    title: 'How to',
    body: (
      <div class="howto">
        {help.steps && <ol class="howto__steps">{help.steps.map((s) => <li key={s}>{s}</li>)}</ol>}
        {help.steps && help.good && <h3 class="side-title">Good to know</h3>}
        {help.good && <ul class="howto__good">{help.good.map((g) => <li key={g}>{g}</li>)}</ul>}
        {path !== '/help' && <p class="howto__more"><Link href="/help">More answers</Link></p>}
      </div>
    ),
  };
}
