import { usePatients } from '../data';
import { SCOPE_LABEL, when } from '../text';
import { Loaded, Notice, Pill } from '../ui';

export function PatientsScreen() {
  return (
    <>
      <h1>Patients</h1>
      <p className="soft">People who share records with you now. They choose the parts and can stop at any time.</p>
      <Loaded query={usePatients()}>
        {(patients) =>
          patients.length ? (
            patients.map((p) => (
              <section className="card" key={p.user_id} aria-label={p.name}>
                <div className="line">
                  <h2>{p.name}</h2>
                  <a href={`#/patients/${p.user_id}`}>Open records</a>
                </div>
                <div className="line" style={{ justifyContent: 'flex-start' }}>
                  <span className="soft">Shared since {when(p.granted_at)}</span>
                  {p.scopes.map((s) => (
                    <Pill key={s}>{SCOPE_LABEL[s]}</Pill>
                  ))}
                </div>
              </section>
            ))
          ) : (
            <Notice>
              Nobody shares with you yet. Give a patient your <a href="#/code">share code</a>; they enter it in the app
              under Me, Sharing.
            </Notice>
          )
        }
      </Loaded>
    </>
  );
}
