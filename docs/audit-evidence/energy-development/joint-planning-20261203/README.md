# Két fogyasztó közös, kapcsolás nélküli tervezése –2026-12-03

Új POST/joint/simulate és külön panel az Energiatervezőben. Pontosan két
különböző fogyasztó mentett feladatát,15perces UTC-indulásrácson,legfeljebb
24órás horizonton/max6hfeladattal hasonlítja össze. Fogyasztónként teljes
jelöltlista, legfeljebb96x96=9216időpontpár kimerítő keresése; nincs csendes
csonkolás vagy globális optimumra vonatkozó állítás tetszőleges problémára.
A minimum ezen a kétfeladatos jelöltrácson értendő, egyenlőségnél stabil
entitássorrend és korábbi kezdések. A prioritás nem hagyhat el feladatot:
mindkét feladat futásideje/teljesítménye változatlan minden változatban.

A két hozzáadott teljesítményt közösen, minden kezdés/vég/órahatar mentén
összegezzük, és csak utána bontjuk import/export hatásra. A hálózati többlet
nem használható fel kétszer. Csoportos load/import/export és a nagyobb
névleges teljesítményekkel számolt hatás külön; nincs önkényes fogyasztónkénti
megtakarításfelosztás, díj vagy fizikai fázisterhelhetőségi igazolás.

Az első megengedett induláspár és a közös minimum azonos feladatokat jelent.
A történeti alapból a most már működő eszközök nincsenek külön kivonva:
feltételezett további terhelés, nem igazolt megtakarítás/végrehajtás.
PC és programgépek áramellátását nem kapcsolja. Mindig planning_only,
can_create_session/can_issue_energy_commands/execution_eligible=false.
Nem hoz létre időzítést, sessiont vagy automatikus csoportajánlás-archívumot.

API: mindkét entitás simulate-joga szükséges, shared_operator Origin/header
határ megmarad; csak kétid/revision és forecastSHA fogadható. A teljesítményt
és feladatot szerveroldali aktuális draftból veszi, nem a kérésből. Mindkét
revision a számítás után is ellenőrzött; hiány/drift/stale állapot elutasított
vagy explicit elégtelen eredmény, nem0. Frontend mentett feladatot követel,
az érvénytelen azonos duplaválasztást tiltja, változás/hiba után régi eredményt
nem mutat. Nincs felhatalmazás a meglévő automatika átvételére.

## Ellenőrzés

168backendteszt az új image-en(145korábbi+23új),99kritikus Utility,
717frontendteszt/build(8új),38helperteszt. Referencia: két1kW/1hfeladat
két1kWh-exportórában, külön számolva kétszer elfogyasztott többlet helyett
közös baseline1kWhimport, eltolva0kWhimport/2kWhexportcsökkenés. Részórás
futás, hiány, bizonytalanság, identitás, időablak, kimerítő9216páros keresés,
CSRF/jog/revisionrace és planning_onlykontrolltilalom ellenőrzött.

Valódi HTTP→PG16→hc_app→React/Chromium1440/390px: két mentett feladat, két
különválasztás, páros számítás/táblázat, session/publisher0, JS-hiba/overflow0.
Asztali laborban1→0kWhimport; a közben előrelépő óra szűkebb mobilablakában
1→0,5kWh, korrektül nem0. A kezdeti mobilteszt elvárt eredményét ehhez
javítottuk, alkalmazásváltozás nélkül; a megelőző log megmaradt. Az első
frontend-runból kimaradt új tesztfixtúra-könyvtár rendezése után a teljes
717teszt/build újrafutott és sikeres. A mobilpanel képe vizuálisan ellenőrzött,
a táblázat saját vízszintes görgetése megtartott.

Élesadat-readiness: PC-draft van, a kiválasztott másik profilhoz még nincs.
Az új adapter külön folyamatban, valódi hc_app/HTTP olvasókkal409draft-conflictot
ad, nem talál ki tervezetet és nem ír profilt/eseményt. Ez még nem két valós
feladatos éles használati átvétel; a második feladatot a kezelő tölti ki.

177backend/258frontendrestorehash,177backend/77disthash, teljes Dockerconfig/
alaprétegek ellenőrzöttek,785eredeti fájl és lezárt szülők változatlanok.
Nincs DB-migráció, ingest-, timer-, model-, auth-, Grott- vagy fizikai változás.

## A meglévő forecastpróba folytathatósága

Az új backendimage-id változik, de a forecast és összes közös függősége
változatlan az API kivételével; ezt a review_forecast.py ellenőrzi. A lezárt
forecast-comparison csomagot nem módosítja. Az eredeti23célórás mentést
ugyanazon rögzített kóddal, mind a jelenlegi power-observation, mind az új
joint-planningimage mellett visszaolvashatja/SQL-mentesen pontozhatja. Az
adatpillanatot9READ ONLY queryvel veszi, a régi rekordot nem írja felül.

```bash
python3 -B docs/audit-evidence/energy-development/joint-planning-20261203/review_forecast.py --output /tmp/hc-forecast-review-after-joint
```

A teljes próba december4.19:00CETután pontozható. Előtte pending/részleges
marad; nincs jövőbeli mérés vagy automatikus modellválasztás kitalálva.
