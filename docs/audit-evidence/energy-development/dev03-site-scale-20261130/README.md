# DEV-03/06 – milliós site-történet, olvasási javítás és új klaszteres restore

2026-11-30. [PROD-LOG-029](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-029).

**Az 1 090 086 nyers soros szintetikus kapacitás-/migrációs-/restore-próba sikeres, a közben feltárt éves olvasási hiba javítva. Új élesítés nem történt.** A három éles P1-konténer változatlanul healthy/restart 0. A teljes site/080/081 funkció továbbra sem éles.

## Feltárt és javított probléma

A korábbi havi/éves SQL az egyes csatornák feldolgozatlan prefixét minden visszaadott órasornál újra vizsgálta. Az első nagyadat-próba [havi tervében](results-v1/lab-scale-annual-r1-month-plans.json) **2229** végrehajtás látszik, a SQL végrehajtási ideje **5702,688 ms**. Az éves olvasás és az utána kért EXPLAIN ANALYZE együttes ideje túllépte az első harness 30 s-os korlátját. A natív éves olvasás idejét ez a hibás kör még nem különítette el, ezért abból nem állítunk külön éves válaszidőt. [Pontos megállapítás](baseline-performance-finding.json), [kezdeti kimenet](results-v1/source.log).

A javított `energy_site_aggregate_service.py` a három stream állapotát **MATERIALIZED** köztes eredményben rögzíti az órák hozzákapcsolása előtt. A pending/dirty ellenőrzés és az órasorok továbbra is egy SQL-snapshotból származnak; a teljes órára, részidőszakra, kizárt adatokra és külön hálózati mérlegre vonatkozó szabályok megmaradnak. Nincs új migráció vagy eredet-/idő-felülírás.

A végleges nagyadat-tervben a havi és éves pending-prefix ellenőrzés is **3 végrehajtás**; az EXPLAIN SQL-idő rendre **64,374 és 62,593 ms**. Ezek konkrét futási tervmérések, nem általános gyorsulási/SLA-ígéretek. A natív backendolvasást külön, az EXPLAIN nélkül mérjük.

## Mért eredmények

| Kapu | Eredmény |
|---|---|
| Natív napi olvasó | **0,714 s**, 3028 nyers sor; részleges közös időszak |
| Natív havi olvasó | **1,284 s**, 2229 órasor |
| Natív éves olvasó | **1,296 s**, 26 277 órasor; nyers éves történet nincs betöltve |
| 081 migráció írózár mellett | **5,001 s / 55P03**, nincs félkész oszlop vagy derived tábla |
| 081 szabad táblán / ismétlés | **4,737 s / 0,002 s**, 1 090 085 meglévő raw soron |
| Busy nyers append hc_app joggal | **0,0036 s**, tartott aggregációs lock mellett; hiányossági kapu megmarad |
| Visszaépítési sorbudget | Az 1000 soros keret túllépése rollbacket vált ki, részleges derived tábla nem marad |
| Valódi hétnapos alkalmazás-replay | **30 244 raw sor / 157,213 s**, 504 órasor, várt 420 kWh a szintetikus közös mérlegben |
| Mentés | **48 775 520 byte**, kb. **18,96 s**, szintetikus custom pg_dump |
| Új klaszterbe restore | **28,02 s**, a forrásklasztert előtte eltávolítottuk |
| Tartalmi/jog/index átvétel | Mind a négy tábla rendezett sor-SHA256 folyamának hash-e, valamint minden app/lab grant és indexdefiníció egyezik |
| Visszaállított olvasók | hc_app szereppel mindkét revízió éves olvasója sikeres, a nyers adatok UPDATE/DELETE joga továbbra is tiltott |
| Regresszió | **289 backend**, **249 ingest unit**, **21 aggregációs +20 site +13 provenance =54 valódi PG-teszt**, 0 failure/error/skip |

A 289/249 unitkészlet átfed, nem összeadott egyedi tesztszám. A 289-ben a korábbi 7 Flask-route teszt is szerepel. A nagyadat-mérések közvetlenül a valódi `EnergySiteService` és PostgreSQL láncot használják; ez nem új teljes HTTP/Gunicorn/worker/MQTT terhelési átvétel.

[Végleges összesítő](results-v2/summary.json), [részletes forrásoldali mérés](results-v2/source-summary.json), [restore](results-v2/restore-summary.json), [tervek röviden](results-v2/plan-summary.json), [teljes sorhash-ek/jogok/indexek](results-v2/source-fingerprints.json), [regresszió](regression-final/summary.json).

A visszaállított táblák: **2 revízió, 1 090 086 nyers minta, 6 counter-state és 26 781 órasor**. A hash minden tárolt mezőt tartalmaz a feldolgozási markerrel együtt: soronként SHA256 a kanonikus PG JSON-reprezentációból, majd elsődleges kulcs szerinti sorrendben a hash-folyam SHA256-a. Nem puszta darabszám-összehasonlítás. A dump [helye és hash-e](synthetic-dump-reference.json) megőrzött; a kb. 49 MB-os szintetikus archívum a saját `/tmp` outputban maradt, nem másoltuk a tartós bizonyítékcsomagba.

## A próba pontos határa

Az éves referencia **2027-es virtuális idővel**, percenkénti két grid-counterrel és óránkénti PV-counterrel készült. Az éves órás táblák analitikusan ismert, állandó meredekségű számlálók **SQL-es referenciái**. Nem állítjuk, hogy egymillió sort újraszámolt az alkalmazás. A valódi teljes alkalmazás-replay külön, ugyanabban a nagy adatbázisban egy **hétnapos, háromcsatornás, percenkénti 30 244 soros** revízión futott, benne egy ténylegesen commitolt busy fallback-mintával. [Gépi hatókör](case-boundaries.json), [fixture](results-v2/fixture.json).

A replay kötegeinek ideje nőtt: az első 5000 sor kb. 8,15 s, a következő kötegek egyre lassabbak. A 157 s-os, egytranzakciós hétnapos replay nem igazol teljes éves visszaépítési kapacitást. Ennek köteg-/cursor-/tranzakcióköltség-profilozása és optimalizálása következő kapu; a növekvő költség pontos okát ebből nem állítjuk.

A forrás DB kb. **2,98 GB**, a nyers tábla indexekkel kb. **2,92 GB**, benne a fixture bulk markerfrissítésének tárhelyével is. Ez nem valós termelési mintafrekvenciára számolt éves retenciós vagy háttértár-SLA. Az aktuális óra kimarad, a válaszok részlegesek maradnak; nincs teljes naptári évnek átnevezett részlefedettség. A várt energiák szintetikus referenciaértékek, nem valódi háztartási fogyasztás, PV-eredet vagy fizikai mérésidő igazolása.

A forrás és restore PG16.15 konténerek **egymás után** futottak: hálózat none, nincs publikált port vagy host-adatvolume, kizárólag saját tmpfs. PG-korlát 10 GB/1 CPU, adattér 8 GB tmpfs; kliens 1 GB/1 CPU/128 PID, read-only forrás- és helpermount, saját output. Előzetesen kb. 27 GB szabad RAM és 4 host CPU volt; a kapacitásnyugta megőrzött. Az I/O tmpfs-en történt, nem production lemezes/power-loss átvétel. Éles DB/env/credential, Docker-socket vagy fizikai eszköz nincs a laborban. [Takarítás és változatlan P1-runtime](runtime-isolation-check.json).

## Visszaállítható forrás és replay

Három fájl változott az előző, ellenőrzött contention-jelölthöz képest: egy backend SQL-olvasó, egy valódi PG-regressziós teszt és a dokumentáció. [Növekményes patch](changes.patch), [860 forráshash és szülőlánc](candidate-manifest.json). Ingest, frontend, poller és migráció változatlan; új alkalmazás-image nem épült. Az eredeti munkatéri 785 alkalmazás-/tesztbemenet változatlan.

```bash
python3 -B docs/audit-evidence/energy-development/dev03-site-scale-20261130/restore_candidate.py --output /tmp/hc-site-scale-candidate-new
python3 -B docs/audit-evidence/energy-development/dev03-site-scale-20261130/regression-runner/run_verification.py --source /tmp/hc-site-scale-candidate-new --output /tmp/hc-site-scale-regression-new
python3 -B docs/audit-evidence/energy-development/dev03-site-scale-20261130/run_scale.py --source /tmp/hc-site-scale-candidate-new --output /tmp/hc-site-scale-result-new
```

Új output könyvtárak és a [helyben rögzített dependency-image-ek](image-lock.json) szükségesek; a Docker-hívásokhoz hozzáférés kell. A scale helper a következő naptári évet választja virtuális fixture-nek, így későbbi replay évhossza/sorszáma eltérhet. A csomag saját restore helpere minden szülőt és az új patch-et ellenőrzi; korábbi patcheket ne alkalmazz elé. [Tényleges 860 fájlos visszaállítás](restoration.log).

A kezdeti lassú kör, a kezdeti harness és az első új tervteszt hibája megmaradt. Utóbbiban pontosan három végrehajtást vártunk; PostgreSQL a kis fixture-en egyetlen megosztott hash-subplanra optimalizált. A végleges állítás **legfeljebb három**, és továbbra is kizárja az óránkénti ismétlést. A havi/éves 15 s-os natív GET-időkeretet az új nagyadat-harness külön ellenőrzi, az EXPLAIN idejét nem számolja bele.

Következő: a növekvő egytranzakciós replay-költség profilozása/optimalizálása, majd külön runtime-image és teljes folyamatlánc átvétele. Teljes 20 PG-modulos termékprofil, igazolt PV-idő/eredet és telepítési konfiguráció továbbra is szükséges. A P1 hosszabb megfigyelése/UI-átvétele nyitott; Growatt runtime utóellenőrzés december 1-jén, ma nem futott. Új élesítés vagy automatikus újraszámolási job nem történt.
