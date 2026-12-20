import React from 'react';
import {planComparison,highPowerImport} from './planComparisonModel.mjs';
import {quantity,timeLabel} from './energyWorkbenchModel.mjs';
export default function PlanComparison({plan,archived=false}){
 const comparison=planComparison(plan);
 if(!comparison)return <p>A részletes összevetés ehhez a számításhoz nem érhető el.</p>;
 const {baseline,recommended,candidates,sameStart,objective}=comparison;
 return <details aria-label={archived?'Mentett ajánlás részletes összevetése':'Szimuláció részletes összevetése'}>
  <summary>{archived?'Mentett ajánlás részletei':'Számítás részletei és vizsgált időpontok'}</summary>
  {plan.planning_only&&<p>A számítás a feladat megadott időablakával dolgozik. Az eszköz maradhat bekapcsolva; kapcsolás nem történik.</p>}
  {archived&&<p>Ez a mentéskori számítás. Új tervezéshez frissítsd az adatokat és futtasd újra az összehasonlítást.</p>}
  <p>Optimalizálási cél: {objective} {candidates.length} megvalósítható indulás összevetése.</p>
  {sameStart&&<p>A javasolt indulás az első megvalósítható időponttal egyezik.</p>}
  <div className="energy-workbench-scroll"><table style={{minWidth:0,tableLayout:'fixed',overflowWrap:'anywhere'}} aria-label={archived?'Mentett futások energia-összevetése':'Futások energia-összevetése'}>
   <colgroup><col style={{width:'40%'}}/><col/><col/></colgroup><thead><tr><th>Számított érték</th><th>Első lehetséges futás</th><th>Javasolt futás</th></tr></thead>
   <tbody>
    <tr><th>Indulás – befejezés</th>{[baseline,recommended].map((row,index)=><td key={index}>{timeLabel(row.start)} – {timeLabel(row.end)}</td>)}</tr>
    {[['Fogyasztó energiaigénye','load_kwh'],['Hálózati többletvételezés','additional_import_kwh'],['Elmaradó visszatáplálás','lost_export_kwh']].map(([label,key])=><tr key={key}><th>{label}</th><td>{quantity(baseline[key])}</td><td>{quantity(recommended[key])}</td></tr>)}
    <tr><th>Többletvételezés, nagyobb terhelés</th><td>{quantity(highPowerImport(baseline))}</td><td>{quantity(highPowerImport(recommended))}</td></tr>
   </tbody>
  </table></div>
  <p>Az első futás a legkorábbi megvalósítható indulás. Az energiaigény ugyanannak a feladatnak a becslése mindkét futásnál. A többletvételezés és az elmaradó visszatáplálás a történeti hálózati alaphoz hozzáadott fogyasztóra vonatkozik. A nagyobb teljesítménybecslés érzékenységi próba, nem garantált felső határ.</p>
  <details><summary>Vizsgált indulási időpontok ({candidates.length})</summary>
   <div className="energy-workbench-scroll"><table aria-label={archived?'Mentett vizsgált indulások':'Vizsgált indulások'}><thead><tr><th>Indulás</th><th>Befejezés</th><th>Többletvételezés</th><th>Elmaradó visszatáplálás</th><th>Jelölés</th></tr></thead><tbody>
   {candidates.map((row,index)=><tr key={index}><td>{timeLabel(row.start)}</td><td>{timeLabel(row.end)}</td><td>{quantity(row.additional_import_kwh)}</td><td>{quantity(row.lost_export_kwh)}</td><td>{row.start===baseline.start&&row.end===baseline.end?'Első megvalósítható. ':''}{row.start===recommended.start&&row.end===recommended.end?'Javasolt.':''}</td></tr>)}
   </tbody></table></div>
  </details>
 </details>;
}
