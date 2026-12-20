# Site-alap – élesítés és kezdeti átvétel, 2026-12-01

**Az engedélyezett kiadás éles, a kezdeti átvétel és külön csak olvasó ellenőrzés sikeres.** A szerver saját termináljából futtatott deploy teljes nyugtája a [root eredményben](root-deploy-success.json), az aktuális állapot a [státuszban](release-status.json) található. A root futtatás felhasználótól kapott bizonyíték; az agent saját ellenőrzése külön [megfigyelési nyugta](post-deploy-verification.json).

A friss teljes preflight manifest-hash-e megegyezett a 79 fájlos [kiadási csomagéval](../site-foundation-20261130/README.md); mind a négy vezérlési darabszám 0 volt. A helper szerint a root-only P1-mentés 13 611 090 byte, SHA256 `f4d00f1bcc95986fab9782c0a1b69763818aa47411eed406c6334fd5f9f4a9e6`. A mentés tartalmát az agent nem olvasta. Deploy `ok=true`, `phase=initial_acceptance_passed`, három új P1 parent/eredetsor igazolva, rollbackre nem volt szükség.

## Külön csak olvasó ellenőrzés

- Mindhárom konténer a kijelölt új immutable image-en fut, healthy, restart 0, OOM nélkül. A backend 144 és ingest 21 runtime-forráshash-e egyezik.
- A tartós Compose pontosan a kiadási manifest előírt új hash-ére váltott. Backend ready/workers 200; mindhárom site API `disabled`.
- A frontend kiszolgált indexe és mind a 76 dist-fájl hash-e egyezik, extra fájl nincs. Böngészős UI-átvétel ebben a körben nem történt.
- Mind a négy 080/081 site-tábla létezik és üres. A revision operátori módosítása, site raw és P1 append-only jogosultságok ellenőrzöttek, a 079 nézet és rollup-marker jelen van. Nincs konfigurációs revízió vagy aktiválás.
- A 22 másodperces külön megfigyelés alatt további három P1-minta érkezett. A végén a legújabb eredetsor kora 0,647 s; az új site-táblák üresek maradtak.
- A meglévő energy-history, P1 fázis és szaldó HTTP GET végpontok 200-at, JSON objektumot és explicit hiba nélküli választ adnak.
- Az eredeti 785 forrás változatlan; 21 fejlesztési és két kiadási csomag sealje ellenőrzött. Az éles Compose változása az engedélyezett deploy része. Az ellenőrző nem írt DB-t, nem indított újra és nem publikált MQTT-t.

## Következő

Hosszabb üzemi megfigyelés és böngészős UI-átvétel még szükséges. A site/power/aggregáció/storage flagek kikapcsolva maradnak; operátori mérési határ, topológia, forráskötések és valódi PV-mérési idő/eredet kell a külön aktiváláshoz. EN-02 és a teljes termékátvétel nincs lezárva. A Growatt december 1-jei utóellenőrzése külön feladat; ez a kör a pollert nem ellenőrizte újra.

Az első telepítés preflight/deploy parancsát ezen az állapoton ne futtasd újra: már létezik a site-séma és megváltozott a runtime/Compose alapállapota. Esetleges visszaállításhoz a root-only `maintenance/site-foundation-20261130-state` nyugtája és a csomag rollback eljárása tartozik, az additív séma megtartásával.

A korábbi preflight- és engedélyezési állapotok, README-k és sealek `pre-deploy-authorization-*` és `pre-deployment-success-*` fájlokban megmaradtak. A lezárt kiadási/fejlesztési csomagok előzetes státusza történeti pillanatkép; az aktuális éles állapot itt él.
