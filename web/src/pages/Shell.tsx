/** The signed-in layout: the app bar across the top, the current screen below. */

import type { JSX } from 'preact';
import { useEffect } from 'preact/hooks';
import { loadAccountSettings } from '../accountSettings';
import { AppBar, HOME } from '../nav';
import { match, navigate, usePath } from '../router';
import { useHub, useSession } from '../session';
import { Account } from './Account';
import { AllAccounts, NoAccount } from './Accounts';
import { NotFound } from './NotFound';
import { SequenceDetail, Sequences } from './Sequences';
import { ImportPeople } from './Import';
import { Duplicates } from './Duplicates';
import { DealDetail, Deals, EditDeal, NewDeal } from './Deals';
import { EditOrganisation, NewOrganisation, OrganisationDetail, Organisations } from './Organisations';
import { People } from './People';
import { PersonDetail } from './PersonDetail';
import { EditPerson, NewPerson } from './PersonForm';
import { SettingsPage } from './Settings';
import { Users } from './Users';
import { Today } from './Today';
import { Help } from './Help';
import { useLoad } from '../ui';

type Params = Record<string, string>;

/** Exact patterns, most specific first. */
export const ROUTES: Array<[string, (p: Params) => JSX.Element]> = [
  ['/today', () => <Today />],
  ['/people', () => <People />],
  ['/people/new', () => <NewPerson />],
  ['/people/import', () => <ImportPeople />],
  ['/people/duplicates', () => <Duplicates />],
  ['/people/:id/edit', (p) => <EditPerson key={p.id} id={p.id!} />],
  ['/people/:id', (p) => <PersonDetail key={p.id} id={p.id!} />],
  ['/organisations', () => <Organisations />],
  ['/organisations/new', () => <NewOrganisation />],
  ['/organisations/:id/edit', (p) => <EditOrganisation key={p.id} id={p.id!} />],
  ['/organisations/:id', (p) => <OrganisationDetail key={p.id} id={p.id!} />],
  ['/deals', () => <Deals />],
  ['/deals/new', () => <NewDeal />],
  ['/deals/:id/edit', (p) => <EditDeal key={p.id} id={p.id!} />],
  ['/deals/:id', (p) => <DealDetail key={p.id} id={p.id!} />],
  ['/sequences', () => <Sequences />],
  ['/sequences/:id', (p) => <SequenceDetail key={p.id} id={p.id!} />],
  ['/settings', () => <SettingsPage />],
  ['/users', () => <Users />],
  ['/help', () => <Help />],
  ['/account', () => <Account />],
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
  const [settings] = useLoad(loadAccountSettings);
  if (settings.state === 'loading') return null;

  let page: JSX.Element | null = null;
  if (!session.account && path !== '/account' && path !== '/accounts') page = <NoAccount />;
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
    <div class="shell">
      <AppBar />
      <main class="content">{page ?? <NotFound />}</main>
    </div>
  );
}
