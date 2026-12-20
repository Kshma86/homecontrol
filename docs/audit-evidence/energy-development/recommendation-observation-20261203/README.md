# Ajánláshoz kötött fogyasztási megfigyelés – 2026-12-03

Új csak olvasó panel a mentett ajánlás mellett. A szerver az archív ajánlás
SHA-jához és annak eredeti időszakához köti a megfigyelést. A hívó nem adhat
meg tetszőleges dátumot, metrikát vagy idegen ajánlást; a meglévő kezelői
olvasási határ és no-store megmarad. Legfeljebb100archíveseményből választ,
legfeljebb6órás időszak, forrásonként40001sor-limit és3s SQL-timeout.

Két külön eredmény: energy_kwh/eszköz energiaszámlálója és
energy_calc_kwh/HC teljesítménymintákból számolt becslése. Nincs összeadás,
a hiányzó natív számláló nem helyettesítődik észrevétlenül számítottal.
Az előbbi ConsumptionEvidence adapter bővült szigorú metrikaválasztóval;
a korábbi alapértelmezett natív hívás és az archív megfigyelésírás megmarad.
A SQL metrika paraméterezett, csak a két ismert kulcs engedélyezett.

Időszakra vár / nincs használható adat / részleges / teljes időlefedettség
külön állapot. Le nem zárt időszakban nincs lekérdezés vagy előre kitöltött
nulla. A lezárt időszak saját megtalált számlálópárjainak ideje/kWh-ja látszik;
nincs napkezdet/napvég-interpoláció vagy részleges adat teljesre skálázása.
A meglévő reset/rés/forrásváltás/retained/duplikációs szabályok megmaradnak.
A panel kézi GET-frissítése nem ment megfigyelést és nem indít adatgyűjtőt.

Az érték az egész eszköz megfigyelt fogyasztása. A virtuális feladat
végrehajtását és önálló fogyasztását nem igazolja; a számláló fogadási időn
alapul, fizikai mérési idő/publisher-hitelesítés és oksági baseline nincs.
actual_savings_kwh/huf=null, task_execution_verified=false, read_only=true,
can_issue_energy_commands=false. A korábbi kapcsolási tilalom megmarad.

## Ellenőrzés

137backendteszt az új image-en (116örökölt+21új),99kritikus Utility-regresszió,
704frontendteszt/build (698örökölt+6új),38helperteszt. Valódi HTTP→PG16→hc_app→
React/Chromium1440/390px: ON+always_on fogyasztó tervezése és mentése,
megfigyelés pending→lezárt, natív ismert0/teljes és külön0,03kWh/részleges HC-
becslés; frissítés és újratöltött archívum. Nincs API-injektálás, JS-hiba,
oldalkilógás, session vagy publikált kapcsolási parancs. A laboros óra és
számlálók eldobható fixtúrák, nem éles adatok.

Éles PC tényleges mentett ajánlásával külön readonly, memóriában futó
adapterpróba:11:15–11:45CET még le nem zárt, mindkét csatorna pending,
értékek ismeretlenek. Nincs éles route-telepítés, profil/API/DB-írás vagy
eszközparancs. Ez nem a még jövőbeli mérési időszak lezárt adatos átvétele.

Restore175backend/255frontendhash, eredeti785fájl és lezárt szülők változatlanok.
Két image/config/alapréteg és175backend/77dist-hash külön ellenőrzött.
A kiadás külön csomag, még nem éles. Fizikai pilot/bojler/Grott/auth változatlan.
