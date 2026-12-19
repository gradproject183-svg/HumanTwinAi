import type { SharedProfile, SharedRecords, ShareScope } from '@humantwin/api-client';
import { useState, type ReactNode } from 'react';

import { usePatients, useRecords } from '../data';
import { SCOPE_LABEL, SCOPES, totalsLine, when, words } from '../text';
import { Loaded, Notice, Pill } from '../ui';
import { SuggestionRow } from './Queue';

const UNKNOWN = 'Unknown: not given';

function Profile({ p }: { p: SharedProfile }) {
  const declared = (d: SharedProfile['allergies_declared'], items: ReactNode[]) =>
    d === 'unknown' ? 'Unknown: not answered yet' : d === 'none' ? 'None, as the person said' : items;
  const list = (items: string[]) => (items.length ? items.join(', ') : 'None entered');
  const rows: [string, ReactNode][] = [
    ['Date of birth', p.date_of_birth ?? UNKNOWN],
    ['Sex', p.sex ? words(p.sex) : UNKNOWN],
    ['Height', p.height_cm === null ? UNKNOWN : `${p.height_cm} cm`],
    ['Weight', p.weight_kg === null ? UNKNOWN : `${p.weight_kg} kg`],
    [
      'Allergies',
      declared(
        p.allergies_declared,
        p.allergies.map((a) => (
          <div key={a.allergy_id}>
            {a.allergen} {a.checkable ? null : <Pill tone="warn">The app cannot check this one</Pill>}
          </div>
        )),
      ),
    ],
    ['Health conditions', declared(p.conditions_declared, [p.conditions.join(', ')])],
    ['Dietary rules', list(p.dietary_rules)],
    ['Likes', list(p.likes)],
    ['Dislikes', list(p.dislikes)],
    [
      'Goals',
      list(
        p.goals.map(
          (g) => words(g.goal_type) + (g.target_value === null ? '' : `: ${g.target_value} ${g.target_unit ?? ''}`),
        ),
      ),
    ],
    ['Lab results', list(p.labs.map((l) => `${l.test_name} ${l.value} ${l.unit} (${l.test_date})`))],
  ];
  return (
    <dl className="card">
      {rows.map(([k, v]) => (
        <div key={k} style={{ display: 'contents' }}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Rows({ children, empty }: { children: ReactNode[]; empty: string }) {
  return children.length ? <ul className="card list">{children}</ul> : <p>{empty}</p>;
}

function Shared({ data }: { data: SharedRecords }) {
  if (data.profile) return <Profile p={data.profile} />;
  if (data.meals)
    return (
      <Rows empty="No meals were logged in this period. That does not mean nothing was eaten.">
        {data.meals.map((m) => (
          <li key={m.meal_id}>
            <strong>
              {m.meal_type ? words(m.meal_type) : 'Meal'} · {when(m.meal_time)}
            </strong>
            <span>{m.items.map((i) => `${i.name} ${i.grams} g`).join(', ')}</span>
            <span className="soft">{totalsLine(m.totals)}</span>
          </li>
        ))}
      </Rows>
    );
  if (data.daily_records)
    return (
      <Rows empty="No daily records in this period. Missing records are unknown, not zero.">
        {data.daily_records.map((r) => (
          <li key={r.record_id}>
            <strong>
              {words(r.record_type)} · {r.local_date}
            </strong>
            <span>
              {[r.label, r.value === null ? null : `${r.value} ${r.unit ?? ''}`].filter(Boolean).join(' · ') ||
                'No value'}
            </span>
            <span className="soft">{r.basis.replace(/\bby you\b/i, 'by the person')}</span>
          </li>
        ))}
      </Rows>
    );
  if (data.medications)
    return (
      <Rows empty="No medicines recorded. The person may still take some.">
        {data.medications.map((m) => (
          <li key={m.medication_id}>
            <div className="line">
              <strong>{m.name}</strong>
              {m.active ? null : <Pill tone="neutral">Stopped</Pill>}
              {m.interaction_check === 'UNRESOLVED' ? <Pill tone="warn">Checks unresolved</Pill> : null}
            </div>
            <span>{[m.strength, m.schedule, m.route].filter(Boolean).join(' · ')}</span>
            <span className="soft">{m.message}</span>
          </li>
        ))}
      </Rows>
    );
  const recs = data.recommendations ?? [];
  if (!recs.length) return <p>No suggestions in this period.</p>;
  return recs.map((r) => <SuggestionRow key={r.recommendation.recommendation_id} item={r} showName={false} />);
}

function Part({ userId, scope }: { userId: string; scope: ShareScope }) {
  const query = useRecords(userId, scope);
  return (
    <Loaded query={query}>
      {(data) => (
        <>
          {data.since ? <p className="soft">From {data.since} until now.</p> : null}
          <Shared data={data} />
        </>
      )}
    </Loaded>
  );
}

export function RecordsScreen({ userId }: { userId: string }) {
  const patients = usePatients();
  const [picked, setPicked] = useState<ShareScope | null>(null);
  return (
    <>
      <a href="#/patients">All patients</a>
      <Loaded query={patients}>
        {(all) => {
          const person = all.find((p) => p.user_id === userId);
          if (!person) return <Notice warn>This person does not share records with you now.</Notice>;
          const scope = picked && person.scopes.includes(picked) ? picked : person.scopes[0];
          const missing = SCOPES.filter((s) => !person.scopes.includes(s));
          return (
            <>
              <h1>{person.name}</h1>
              <p className="soft">
                Read only.{' '}
                {missing.length ? `Not shared with you: ${missing.map((s) => SCOPE_LABEL[s]).join(', ')}.` : ''}
              </p>
              <div className="tabs" role="tablist" aria-label="Shared parts">
                {person.scopes.map((s) => (
                  <button key={s} role="tab" aria-selected={s === scope} onClick={() => setPicked(s)}>
                    {SCOPE_LABEL[s]}
                  </button>
                ))}
              </div>
              <Part key={scope} userId={userId} scope={scope} />
            </>
          );
        }}
      </Loaded>
    </>
  );
}
