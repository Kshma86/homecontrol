# DEV-03 – Teljes éves app-replay és éles beállításokat követő kiadási jelölt

Labor: 2026-11-30; lezárás: 2026-12-01, PROD-LOG-032. A változatlan 860 fájlos jelöltből valódi teljes éves
újraszámolás futott, majd új klaszteres custom dump/restore. Külön három kiadási
image és visszaállító eljárás készült. **Új élesítés nem történt.**

## Éves terheléspróba

A szintetikus profil 2027 teljes 8760 órája: két hálózati számláló 60 s-onként,
PV-számláló 3600 s-onként, a záró fizikai horgonnyal együtt **1 059 963 raw sor**.
Derived SQL-fixture nincs; mind a **26 280 órasort** a tényleges
`rebuild_site_rollups` számolja. Az újraszámolás **957,996 s**, kb. 16 perc.
A három csatorna minden órája teljes, keveretlen, az analitikus éves energiák
PV/import/export = 17 520/8760/4380 kWh. Ismeretlen/kizárt minta és dirty state nincs.

A natív éves olvasó **2,068 s**, 26 277 visszaadott órasorral és 21 897,5 kWh
házfogyasztással. Ez helyesen **8759 lezárt órát** mutat a december 31. végi
as-of pillanathoz: az aktuális utolsó órát és a következő évi záró horgonyt
nem számítja vissza a válaszba. A replay 8760 órája és a reader 8759 órája így
külön ellenőrzött állítás; nincs jövőbeli energia beszámítva.

Minden raw mező rendezett sorhash-e a marker nélkül előtte/utána azonos; a marker
az összes kiválasztott sornál 1. A négy mintás row-budget korlát tényleges részleges
óra/marker-munka után teljes rollbacket ad. Kurzor-SQL végül három írás,
csatornánkénti állapot memóriában; az órák összeadása változatlan SQL numeric.
A nyers lapozás költsége továbbra is érdemi, az 1/101/201. lap EXPLAIN-je megőrzött.
A profil nem általános retenciós vagy ennél sűrűbb MQTT-gyakoriságú éves vállalás.

Az operátori `batch_size=5000`, `max_rows=1100000` explicit korlátot használtuk;
a kód alapértelmezett egymilliós max_rows értékét nem emeltük meg. A labor replay
1800 s-os határideje, PG 10 GB RAM/8 GB tmpfs/1 CPU és kliens 1 GB/1 CPU korlátja
rögzített. Ez tmpfs/próbakör, nem éles SSD-, fizikai vezérlési vagy power-loss SLA.

## Új klaszteres helyreállítás

A teljes tényleges app-replay eredményéből custom pg_dump készült; a forrásklaszter
eltávolítása után új saját PG16-klaszter kapta meg a restore-t. Mind a négy tábla
minden tárolt mezőjének rendezett sorhash-e, minden grant és indexdefiníció egyezik.
A natív éves reader hc_app joggal újra helyes, a raw UPDATE/DELETE továbbra is tiltott.
Pontos idő/méret/hash: `results/summary.json`, `results/source-fingerprints.json`.
A szintetikus dump csak a futási /tmp outputban marad; a tartós bizonyíték a hash.

Az éves próba a korábbi beépített runtime-image-en futott. Nyolc lényegi Energy-
modul hash-e és a psycopg3.2.1 driver az új kiadási backendben ugyanaz;
`release-compatibility.json` rögzíti az egyezést. Nincs új algoritmus vagy forráspatch.
A saját teljes szülőláncos restore mind a 860 hash-t ellenőrzi.

## Kiadási előkészítés

A [site-foundation kiadási csomag](../../energy-release/site-foundation-20261130/README.md)
három image-et, szűk runtime-overlayt, pontos dependency lockot, 080/081 additív
sémát, kizárólag képcserés Compose-patch-et, preflight/deploy/rollback eljárást ad.
Első lépcsőben **site/power/aggregáció/storage kikapcsolva marad**; nincs konfigurációs
aktiválás, measured PV-átminősítés vagy akkumulátoros munka.

Backend 13/ingest 5 Energy-modul kerül a már éles image-ekre. A két unrelated
backupsegéd az éles változatán marad; a kiadási scope nem cseréli őket a fejlesztési
munkafa változatára. Mindhárom teljes image-konfiguráció változatlan (CMD/entrypoint/
UID/env/working directory/healthcheck), az alaprétegek megmaradnak. Pip 26.2.2
hivatalos, előre lockolt hash-ű wheelje került az image-ekbe offline; runtime
requirements minden verziója pontos. Hoston nem települt pip.

- 561 frontend Node-teszt és Vite-build; Nginx HTTP-index és mind a 76 dist-hash egyezik.
- Új kiadási image-eken 12 teljes MQTT/HTTP és 9 pozitív történeti/replay eset;
  Docker healthcheck healthy, backend/ingest szabályos exit=0, mindkét restartnál
  hat energiatábla teljes hash-e változatlan.
- Külön háromesetes kikapcsolt működés: disabled API, üres site és friss P1-sidecar.
  Régi image-es tényleges visszaállás után is érkezik új P1; 080/081 megmarad.
- 23 helperteszt: mentés/nyugalom/konkurens Compose/migráció/indulás/env/mount/
  képréteg/aktiválási védelem/disabled route és rollback hibautak.
- A teljes 20 PG-modul/274 és 323/249 unit átvétel a változatlan szülőben megmarad;
  most a tényleges kiadási `/app` kódra célzott runtime-próbák futottak.

A pozitív történeti eset szintetikus restore-fixtúra; fizikai/release hitelesítés
false marad. A 30 s szervercache nincs megkerülve. A /src mount kizárólag ellenőrzött
SQL/tesztfixtúra, az alkalmazásimportok /app-ból jönnek. Minden labor hálózat none,
csak saját loopback névterek, publikus port és éles env/DB/kötet nélkül.

## Folytatás

A kiadási csomag utolsó teljes, csak olvasó root preflightja még szükséges.
Az innen indított sudo jelszót kér; a csomag README-je tartalmazza a saját
szerverterminálban futtatandó pontos parancsot. Ez nem élesítési engedélykérés.
Későbbi tényleges átállás külön engedélyezett karbantartási ablakban mehet.
Site-aktiválás és EN-02 fizikai átvétel külön: operátori határ/topológia/forráskötések,
valódi PV-idő/eredet szükséges. P1 hosszabb megfigyelés/UI-átvétel nyitott;
A Growatt december 1-jei runtime-utóellenőrzése külön következő feladat; ebben a körben nem futott.
