import { useState } from 'react';

import { useNewShareCode, useShareCode } from '../data';
import { Loaded } from '../ui';

export function ShareCodeScreen() {
  const fresh = useNewShareCode();
  const [asking, setAsking] = useState(false);
  return (
    <>
      <h1>Share code</h1>
      <Loaded query={useShareCode()}>
        {(d) => (
          <section className="card">
            <p>Give this code to a patient. They enter it in the HumanTwin AI app under Me, Sharing.</p>
            <p className="code" data-testid="share-code">
              {d.share_code}
            </p>
            <p className="soft">
              The code opens nothing by itself. Each patient sees your name first and then chooses.
            </p>
            {fresh.error ? <p role="alert">{fresh.error.message}</p> : null}
            {asking ? (
              <div className="line">
                <p>The old code will stop working. Patients who already share are not affected.</p>
                <button
                  disabled={fresh.isPending}
                  onClick={() => fresh.mutate(undefined, { onSuccess: () => setAsking(false) })}>
                  Make a new code
                </button>
                <button className="quiet" onClick={() => setAsking(false)}>
                  Keep this one
                </button>
              </div>
            ) : (
              <button className="secondary" onClick={() => setAsking(true)}>
                New code…
              </button>
            )}
          </section>
        )}
      </Loaded>
    </>
  );
}
