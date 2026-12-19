import type { RecommendationCheck } from '@humantwin/api-client';
import type { ReactNode } from 'react';

import { CHECK_LABEL, RESULT_LABEL } from './text';

export function Notice({ children, warn = false }: { children: ReactNode; warn?: boolean }) {
  return <p className={warn ? 'notice warn' : 'notice'}>{children}</p>;
}

export function Pill({ children, tone = 'ok' }: { children: ReactNode; tone?: 'ok' | 'warn' | 'neutral' }) {
  return <span className={`pill ${tone}`}>{children}</span>;
}

/** Loading, then the error, then the data. An error hides what was loaded before: access may have ended. */
export function Loaded<T>({
  query,
  children,
}: {
  query: { data: T | undefined; error: Error | null; isPending: boolean; refetch: () => unknown };
  children: (data: T) => ReactNode;
}) {
  if (query.error)
    return (
      <div className="card" role="alert">
        <p>{query.error.message}</p>
        <button className="secondary" onClick={() => void query.refetch()}>
          Try again
        </button>
      </div>
    );
  if (query.isPending || query.data === undefined) return <p className="soft">Loading…</p>;
  return <>{children(query.data)}</>;
}

/** Every check with its result, reason, rule and sources. There is no overall verdict. */
export function Checks({ checks }: { checks: RecommendationCheck[] }) {
  return (
    <ul className="checks" aria-label="Checks">
      {checks.map((c) => (
        <li key={c.check_type}>
          <div className="line">
            <strong>{CHECK_LABEL[c.check_type]}</strong>
            <Pill tone={c.result === 'PASSED' ? 'ok' : c.result === 'NOT_APPLICABLE' ? 'neutral' : 'warn'}>
              {RESULT_LABEL[c.result]}
            </Pill>
          </div>
          <p>{c.text}</p>
          {c.rule ? (
            <p className="soft">
              Rule {c.rule}: {c.rule_text}
            </p>
          ) : null}
          {c.sources.length ? (
            <p className="soft">
              Sources:{' '}
              {c.sources.map((s, i) => (
                <span key={s.name + s.url}>
                  {i ? ', ' : ''}
                  <a href={s.url} target="_blank" rel="noreferrer">
                    {s.name}
                  </a>
                </span>
              ))}
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
