import React, {useEffect,useState} from 'react';
import {usePolledContext} from '../../apiClient';
import {energyReadinessModel,readinessRoleText,readinessReasonText} from './energyReadinessModel.mjs';

export function EnergyReadinessContent({data,error='',now}) {
  const model=energyReadinessModel(data,now,error);
  const notice={unavailable:'A mérési ellenőrzés most nem érhető el.',stale:'A mérési ellenőrzés elavult; új lekérdezés szükséges.',
    disabled:'A konfigurált mérési adatút még nincs bekapcsolva.',unconfigured:'A P1- és PV-mérési csatornák még nincsenek beállítva.',
    unsupported_profile:'Ez az ellenőrzés az akkumulátor nélküli P1 + PV rendszerhez készült.'}[model.state];
  return <section aria-label="P1 és PV mérési ellenőrzés">
    <h3>Mérési ellenőrzés · P1 + PV</h3>
    {notice && <p role="status">{notice}</p>}
    {model.state==='inspected' && <>
      <p>Pillanatnyi mérleg bemenete: <strong>{model.powerBalance ? 'Az adatszerződés szerint használható' : 'Még nem használható'}</strong>.
        {' '}Pillanatnyi adatút: {model.powerApiEnabled ? 'bekapcsolva' : 'kikapcsolva'}.</p>
      {!model.powerBalance && <p>{readinessReasonText(model.powerReason)}</p>}
      <div className="table-scroll"><table><caption>Legutóbbi minták csatornánként</caption>
        <thead><tr><th>Csatorna</th><th>Mennyiség</th><th>Ellenőrzés</th><th>Fogadási hitelesítés</th></tr></thead>
        <tbody>{model.streams.map(stream=><tr key={`${stream.kind}:${stream.role}`}>
          <th scope="row">{readinessRoleText(stream.role)}</th><td>{stream.kind==='power' ? 'Teljesítmény' : 'Energiaszámláló'}</td>
          <td>{stream.input_eligible ? 'Adatszerződés szerint használható minta' : stream.blockers.map(readinessReasonText).join(' · ')}</td>
          <td>{({authenticated:'Igazolt fogadási identitás',unauthenticated:'Nincs hitelesítve',unknown:'Nincs igazolva'})[stream.evidence?.authentication] || 'Nincs adat'}</td>
        </tr>)}</tbody>
      </table></div>
      {!model.commonTime && <p>A pillanatnyi házfogyasztáshoz három igazolt eredetű, friss, azonos fizikai időpontú mérés szükséges.</p>}
      <p>A számlálóminták ellenőrzése nem igazol teljes napi lefedettséget. A fizikai bekötés és az eszközök közös mintavétele külön átvételt igényel.</p>
    </>}
  </section>;
}

function ReadinessDetails() {
  const {data,error}=usePolledContext('/api/power-wall/energy-readiness',{intervalMs:20000});
  const [,tick]=useState(0);
  useEffect(()=>{const timer=window.setInterval(()=>tick(v=>v+1),1000);return ()=>window.clearInterval(timer);},[]);
  return <EnergyReadinessContent data={data} error={error} now={performance.now()}/>;
}

export default function EnergyReadiness() {
  const [open,setOpen]=useState(false);
  return <details onToggle={event=>setOpen(event.currentTarget.open)}><summary>Mérési ellenőrzés megnyitása</summary>
    {open && <ReadinessDetails/>}
  </details>;
}
