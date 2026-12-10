/** The signed-in layout: the app bar across the top, then the current screen with what to do
 * next on its left and how to do it on its right. */

import { openDrawer, Workspace } from '@studioapps/ui';
import type { JSX } from 'preact';
import { useEffect, useRef } from 'preact/hooks';
import { RecordBox, recordPath, useScreen, type Opened } from '../recordbox';
import { loadAccountSettings } from '../accountSettings';
import { AppBar, HOME } from '../nav';
import { match, navigate, usePath } from '../router';
import { useHub, useSession } from '../session';
import { useHelp, useNextSteps } from '../sides';
import { useLoad } from '../ui';
import { Account } from './Account';
import { AllAccounts, NoAccount } from './Accounts';
import { DealDetail, Deals } from './Deals';
import { Help } from './Help';
import { Welcome } from './Welcome';
import { NotFound } from './NotFound';
import { OrganisationDetail, Organisations } from './Organisations';
import { People } from './People';
import { PersonDetail } from './PersonDetail';
import { SequenceDetail, Sequences } from './Sequences';
import { SettingsPage } from './Settings';
import { Today } from './Today';
import { Users } from './Users';

type Params = Record<string, string>;

/** Exact patterns, most specific first. A box over a screen can have its own address. */
export const ROUTES: Array<[string, (p: Params) => JSX.Element]> = [
  ['/today', () => <Today />],
  ['/today/:tab', () => <Today />],
  ['/people', () => <People key="people" />],
  ['/people/new', () => <People key="people" adding />],
  ['/people/import', () => <People key="people" />],
  ['/people/duplicates', () => <People key="people" />],
  ['/organisations', () => <Organisations key="organisations" />],
  ['/organisations/new', () => <Organisations key="organisations" adding />],
  ['/deals', () => <Deals key="deals" />],
  ['/deals/new', () => <Deals key="deals" adding />],
  ['/deals/list', () => <Deals key="deals" />],
  ['/sequences', () => <Sequences />],
  ['/settings', () => <SettingsPage />],
  ['/settings/:tab', () => <SettingsPage />],
  ['/users', () => <Users />],
  ['/help', () => <Help />],
  ['/welcome', () => <Welcome />],
  ['/account', () => <Account />],
  ['/account/:tab', () => <Account />],
  ['/accounts', () => <AllAccounts />],
];

/** A person, organisation, deal or sequence, in a box over its list. */
function opened(path: string): Opened | null {
  const lists: Array<[string, (id: string, editing: boolean) => JSX.Element]> = [
    ['/people', (id, editing) => <PersonDetail id={id} editing={editing} />],
    ['/organisations', (id, editing) => <OrganisationDetail id={id} editing={editing} />],
    ['/deals', (id, editing) => <DealDetail id={id} editing={editing} />],
    ['/sequences', (id) => <SequenceDetail id={id} />],
  ];
  for (const [list, show] of lists) {
    const found = recordPath(path, list);
    if (found) return { key: `${list}/${found.id}`, behind: list, show: () => show(found.id, found.rest === 'edit') };
  }
  return null;
}

/** Behind StudioHub the install's accounts are the hub's. */
const NOT_BEHIND_HUB = new Set(['/accounts']);

export function Shell() {
  const { session } = useSession();
  return <AccountScreens key={session.account?.id ?? 'none'} />;
}

function AccountScreens() {
  const { session } = useSession();
  const hub = useHub();
  const rawPath = usePath();
  useEffect(() => {
    if (rawPath === '/') navigate(HOME, { replace: true });
  }, [rawPath]);
  const address = rawPath === '/' ? HOME : rawPath;
  const record = opened(address);
  const path = useScreen(address, record);
  const left = useNextSteps(path);
  const right = useHelp(address);
  const main = useRef<HTMLElement>(null);
  // On a computer this part scrolls, not the window, so a new screen starts at its top.
  useEffect(() => { main.current?.scrollTo(0, 0); openDrawer(null); }, [path]);
  const [settings] = useLoad(loadAccountSettings);
  if (settings.state === 'loading') return null;

  let page: JSX.Element | null = null;
  if (!session.account && !path.startsWith('/account')) page = <NoAccount />;
  else if (!(hub && NOT_BEHIND_HUB.has(path))) {
    for (const [pattern, render] of ROUTES) {
      const params = match(pattern, path);
      if (params) {
        page = render(params);
        break;
      }
    }
  }
  return (
    <div class="shell shell--app">
      <AppBar />
      <Workspace left={left} right={right}>
        <main class="content" ref={main}><div class="content__page">{page ?? <NotFound />}</div></main>
      </Workspace>
      {record && <RecordBox key={record.key} onClose={() => navigate(path)}>{record.show()}</RecordBox>}
    </div>
  );
}
