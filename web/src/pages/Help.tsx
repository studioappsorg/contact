/** Help: how Contact works, in short. */

import { useTitle } from '../hooks';
import { Link } from '../router';
import { PageHeader } from '../ui';

const TOPICS: Array<[string, string, preact.ComponentChildren]> = [
  ['help-today', 'Today', <>
    <p>Your home page: tasks that are overdue, due today and coming up, and sequence emails waiting for you to check. Tick a task when it's done. “Everyone's” shows the whole team's.</p>
    <p>For an email of them each morning, turn on <Link href="/account/digest">Morning email</Link>.</p>
  </>],
  ['help-people', 'People and organisations', <>
    <p>Everyone you deal with, from first contact to past client. Give each person a <strong>stage</strong> (Lead, Prospect, Client…) and <strong>tags</strong>, and link them to organisations.</p>
    <p>Each person's page has their <strong>timeline</strong>: notes, calls, meetings, emails, and what happened in the other Studio apps. To add one, open Timeline and press Add note or Log call.</p>
    <p>Filter the People list by stage, tag, owner, consent or any field, and save filters you use often. Import a spreadsheet (CSV), export what you see, and merge duplicates.</p>
  </>],
  ['help-consent', 'Contact permissions', <>
    <p><strong>Do not contact</strong> means nothing goes to them. <strong>Do not email</strong> stops email only. <strong>Marketing email</strong> records whether they agreed to news and offers, and when.</p>
    <p>Contact is where these live for all the Studio apps. An unsubscribe or bounce in Campaign turns into “Do not email” here, and “no” always wins.</p>
  </>],
  ['help-deals', 'Deals', <>
    <p>Work you're trying to win, with a value and a stage. Drag deals across the board, or use the list. Mark them Won or Lost (with a reason) when they close.</p>
  </>],
  ['help-sequences', 'Sequences', <>
    <p>A sequence plans your follow-ups from first contact: a thank-you today, a check-in in 3 days, an offer in 10. Steps are emails or tasks.</p>
    <p>Emails are <strong>“Review first”</strong> unless you change them: on the day, a draft waits on Today for you to make it right for the person, then send or skip. A sequence stops when the person replies (if your mailbox is connected), is marked do-not-email, or you stop it.</p>
  </>],
  ['help-email', 'Email', <>
    <p>With StudioHub, email is ready to use. Otherwise it goes from your own address: set it up under <Link href="/account/email">Your email</Link>. There, look at Sending, then Replies so that answers show on the timeline and stop sequences.</p>
  </>],
  ['help-apps', 'The other Studio apps', <>
    <p>Contact holds the people for all the Studio apps. Campaign, Ledger, Forms and Timekeeper tell it what happens (a quote, a booking, a form filled in), and it shows on the person's timeline. Set this up in Settings, under Studio apps.</p>
    <p>Link a tag or saved filter to a Campaign list, and everyone in it who agreed to marketing is kept on that list.</p>
  </>],
  ['help-backups', 'Backups', <>
    <p>Download a backup of the account from Settings, under Backups, and keep it somewhere safe. Restoring one puts everything back as it was; what was there is saved on the server first.</p>
  </>],
  ['help-keys', 'Keyboard', <>
    <ul>
      <li><kbd>/</kbd> search people, organisations, deals and notes</li>
      <li><kbd>Esc</kbd> close a menu or search</li>
      <li>In StudioHub: <kbd>Ctrl</kbd>/<kbd>⌘</kbd>+<kbd>K</kbd> to jump to anything, <kbd>Alt</kbd>/<kbd>⌥</kbd>+<kbd>Shift</kbd>+a number to switch tabs</li>
    </ul>
  </>],
];

export function Help() {
  useTitle('Help');
  return (
    <>
      <PageHeader title="Help" intro="How Contact works, in short." />
      <div class="help">
        {TOPICS.map(([id, title, body]) => (
          <details key={id} class="card help__topic" name="help"><summary>{title}</summary>{body}</details>
        ))}
        <p class="muted small">Getting started again: <Link href="/welcome">the first steps</Link>. The API is described at <a href="api/docs" target="_blank" rel="noopener">api/docs</a>.</p>
      </div>
    </>
  );
}
