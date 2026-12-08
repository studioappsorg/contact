/** The signed-in layout: the app bar across the top, then the current screen with what to do
 * next on its left and how to do it on its right. */

import { openDrawer, Workspace } from '@studioapps/ui';
import type { JSX } from 'preact';
import { useEffect, useRef } from 'preact/hooks';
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
  ['/people/:id/edit', (p) => <PersonDetail key={p.id} id={p.id!} editing />],
  ['/people/:id', (p) => <PersonDetail key={p.id} id={p.id!} />],
  ['/people/:id/:tab', (p) => <PersonDetail key={p.id} id={p.id!} />],
  ['/organisations', () => <Organisations key="organisations" />],
  ['/organisations/new', () => <Organisations key="organisations" adding />],
  ['/organisations/:id/edit', (p) => <OrganisationDetail key={p.id} id={p.id!} editing />],
  ['/organisations/:id', (p) => <OrganisationDetail key={p.id} id={p.id!} />],
  ['/organisations/:id/:tab', (p) => <OrganisationDetail key={p.id} id={p.id!} />],
  ['/deals', () => <Deals key="deals" />],
  ['/deals/new', () => <Deals key="deals" adding />],
  ['/deals/list', () => <Deals key="deals" />],
  ['/deals/:id/edit', (p) => <DealDetail key={p.id} id={p.id!} editing />],
  ['/deals/:id', (p) => <DealDetail key={p.id} id={p.id!} />],
  ['/deals/:id/:tab', (p) => <DealDetail key={p.id} id={p.id!} />],
  ['/sequences', () => <Sequences />],
  ['/sequences/:id', (p) => <SequenceDetail key={p.id} id={p.id!} />],
  ['/sequences/:id/:tab', (p) => <SequenceDetail key={p.id} id={p.id!} />],
  ['/settings', () => <SettingsPage />],
  ['/settings/:tab', () => <SettingsPage />],
  ['/users', () => <Users />],
  ['/help', () => <Help />],
  ['/account', () => <Account />],
  ['/account/:tab', () => <Account />],
  ['/accounts', () => <AllAccounts />],
];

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
  const path = rawPath === '/' ? HOME : rawPath;
  const left = useNextSteps(path);
  const right = useHelp(path);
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
    </div>
  );
}
