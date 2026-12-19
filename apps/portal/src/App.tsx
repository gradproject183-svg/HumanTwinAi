import { QueryClientProvider } from '@tanstack/react-query';
import { useEffect, useMemo, useState, useSyncExternalStore } from 'react';

import { makeQueryClient } from './data';
import { PatientsScreen } from './screens/Patients';
import { QueueScreen } from './screens/Queue';
import { RecordsScreen } from './screens/Records';
import { ReviewScreen } from './screens/Review';
import { ShareCodeScreen } from './screens/ShareCode';
import { SignInScreen } from './screens/SignIn';
import { getSession, onSession, refresh, signOut } from './session';

const NAV = [
  ['#/patients', 'Patients'],
  ['#/queue', 'Review queue'],
  ['#/code', 'Share code'],
] as const;

const onHash = (fn: () => void) => {
  window.addEventListener('hashchange', fn);
  return () => window.removeEventListener('hashchange', fn);
};

function Screen({ hash }: { hash: string }) {
  const [, name, id] = hash.split('/');
  if (name === 'patients' && id) return <RecordsScreen key={id} userId={id} />;
  if (name === 'review' && id) return <ReviewScreen key={id} id={id} />;
  if (name === 'queue') return <QueueScreen />;
  if (name === 'code') return <ShareCodeScreen />;
  return <PatientsScreen />;
}

export function App() {
  const session = useSyncExternalStore(onSession, getSession);
  const hash = useSyncExternalStore(onHash, () => window.location.hash);
  const [starting, setStarting] = useState(true);
  const [offline, setOffline] = useState(false);
  const [leaving, setLeaving] = useState<string | null>(null);
  const signedInAs = session ? session.name + session.license_number : null;
  // a new client for each sign-in, so nothing loaded for one account can appear for the next
  const client = useMemo(() => ({ for: signedInAs, queries: makeQueryClient() }), [signedInAs]).queries;

  useEffect(() => {
    if (getSession()) return setStarting(false);
    refresh()
      .catch(() => setOffline(true))
      .finally(() => setStarting(false));
  }, []);

  if (starting) return <p className="soft center">Loading…</p>;
  if (!session) return <SignInScreen offline={offline} />;

  const leave = () => {
    setLeaving(null);
    signOut().catch((e: Error) => setLeaving(e.message));
  };
  return (
    <QueryClientProvider client={client}>
      <header>
        <span className="wordmark">HumanTwin AI</span>
        <nav aria-label="Main">
          {NAV.map(([to, label]) => (
            <a key={to} href={to} aria-current={(hash || '#/patients').startsWith(to) ? 'page' : undefined}>
              {label}
            </a>
          ))}
        </nav>
        <span className="soft who">{session.name}</span>
        <button className="quiet" onClick={leave}>
          Sign out
        </button>
      </header>
      <main>
        {leaving ? <p role="alert">{leaving}</p> : null}
        <Screen hash={hash} />
      </main>
    </QueryClientProvider>
  );
}
