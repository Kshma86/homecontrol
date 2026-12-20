# Utility napi hálózati kártya és óraeltérési jelzés – frontend-korrekció, 2026-12-01

A számítási javítás már éles, a napi/éves szaldó, fázisterhelés és P1-görbék működnek. Az utóellenőrzés egy további megjelenítési hibát talált: a szaldó az óraeltérési jelzéshez lapos `data_quality.receipt_time_estimated_samples` mezőt keresett, a valódi API viszont `data_quality.daily_samples.receipt_time_estimated_samples` alatt adja. A figyelmeztetés feltétele és render-tesztje a tényleges szerkezetre javult. A korábbi teszt hibásan lapos fixtúrája nem fedte le ezt az eltérést.

Két frontendkomponens és két hozzájuk tartozó teszt változott; 567 Node-teszt és build sikeres. A backend image, számítások, ingest, adatbázis, feature-flagek és hostóra változatlanok. A 861 fájlos forráspéldány a lezárt Utility-jelöltből készült, négy célzott fájleltéréssel; payload és teljes forráshash-manifest mellékelve.

Az image a most éles frontendből épül, azonos teljes Docker-konfigurációval és korábbi alaprétegekkel. A kiadási eljárás a lezárt, 8 hermetikus teszttel ellenőrzött Utility-release engine-t használja, külön manifesttel/mentési könyvtárral; kiegészíti az utóellenőrzést a helyes diagnosztikai mezővel és a backend változatlan konténer-ID-jának követelményével. A korábbi deploy JSON `clock_estimated_samples=0` mezője a rossz mezőelérés miatt nem jelentette az óraszinkron helyreállását. Az önálló utóellenőrzés a helyes helyen több ezer becsült mintát mutatott.

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/utility-clock-ui-20261201/release.py deploy --accept-maintenance-window
```

A friss root preflight/nyugalmi kapu/Compose-mentés után csak a frontend image-mezője változik. A Compose backend/frontend up a változatlan backendet újrahasználja; a helper a backend konténerazonosságát is követeli. Az ingest változatlan, nincs DB-művelet. A felület röviden újracsatlakozhat; a számítási javítás működését nem kell leállítani. Hiba esetén az előző, már működő számítási verzió frontendjét állítja vissza. Root-only állapot: `maintenance/utility-clock-ui-20261201-state`.

A site továbbra is kikapcsolt, a közös fizikai mérleghez konfiguráció és PV-idő/eredet szükséges. A host NTP-szinkronját ez a korrekció sem módosítja. A teljes root preflight és tényleges átállítás az indítóparancs része, nem állítunk előzetesen teljes release-ready sikert.

## A képen jelzett hálózati kártya

A P1 import/export részösszegek mellett a „Mai hálózati egyenleg” tévesen a teljes fizikai mérleg szigorú eredményét várta, így az ismert P1-adatok mellett is „Nincs adat” maradt. A napi kártya most a már működő `/api/utility/saldo` validált napi eredményét mutatja „Mai P1-szaldó” néven, saját megfigyelt időszakkal és becsült/részleges jelöléssel. A megjelenítés nem vonja ki egymásból a görbék eltérő lefedettségű részösszegeit.

Csak azonos naphoz tartozó, érvényes napi szaldó használható; előző napi cache, hibás számlálóintegritás, érvénytelen időablak és hiányzó számérték nem lesz nulla vagy új napi egyenleg. Gördülő 24 órában nem jelenik meg napi szaldó. Ismert nulla és késő frissítés külön kezelve. Az új olvasás a meglévő közös context cache-t használja; nem indít íróműveletet. A fizikai házfogyasztás számítása változatlanul szigorú marad, a napi P1-szaldó nem emeli hiteles fizikai házmérleggé a részösszegeket.
