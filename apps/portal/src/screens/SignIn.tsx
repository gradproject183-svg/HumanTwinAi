import { useState, type FormEvent } from 'react';

import { signIn, signUp } from '../session';
import { Notice } from '../ui';

export function SignInScreen({ offline = false }: { offline?: boolean }) {
  const [isNew, setIsNew] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(offline ? 'The server cannot be reached. Is it running?' : null);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const text = (k: string) => String(form.get(k) ?? '');
    setBusy(true);
    setError(null);
    try {
      if (isNew)
        await signUp({
          name: text('name').trim(),
          email: text('email').trim(),
          password: text('password'),
          license_number: text('license').trim(),
        });
      else await signIn(text('email').trim(), text('password'));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That did not work. Try again.');
      setBusy(false);
    }
  };

  return (
    <div className="narrow">
      <span className="wordmark">HumanTwin AI</span>
      <h1>{isNew ? 'Create a dietitian account' : 'Dietitian portal'}</h1>
      <p className="soft">For dietitians. People who use the app sign in on their phone, not here.</p>
      <form className="card" onSubmit={submit}>
        {isNew ? (
          <>
            <label>
              Full name
              <input name="name" autoComplete="name" required maxLength={200} />
            </label>
            <label>
              Licence number
              <input name="license" required minLength={3} maxLength={100} />
            </label>
            <Notice>
              People see this name and number before they share with you. HumanTwin does not verify the licence yet, and
              tells them so.
            </Notice>
          </>
        ) : null}
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete={isNew ? 'new-password' : 'current-password'}
            required
            minLength={isNew ? 10 : 1}
          />
        </label>
        {isNew ? <p className="soft">At least 10 characters.</p> : null}
        {error ? <p role="alert">{error}</p> : null}
        <button disabled={busy}>{isNew ? 'Create account' : 'Sign in'}</button>
      </form>
      <button
        className="quiet"
        onClick={() => {
          setIsNew(!isNew);
          setError(null);
        }}>
        {isNew ? 'I already have an account' : 'Create a dietitian account'}
      </button>
    </div>
  );
}
