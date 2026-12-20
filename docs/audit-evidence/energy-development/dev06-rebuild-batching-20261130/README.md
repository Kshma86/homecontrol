# DEV-06 – Újraszámolási kurzor optimalizálása, 2026-11-30

A háromcsatornás operátori újraszámolás ismételt állapot-SQL-je megszűnt.
A teljes jelölt izolált fejlesztés, nincs új élesítés vagy teljes site-release.
Szülő: `dev03-site-scale-20261130`; négy változott fájl, 860 explicit bemenet.

## Mérés és javítás

A saját, friss PG16.15 klaszteren végzett hétnapos reprodukcióban a 30 244 sor
újraszámolása 123,093 s volt. Ebből a számlálóállapot 30 244 olvasása 40,738 s,
ugyanennyi írása 60,331 s. Az egymást követő 5000 soros szakaszok költsége nőtt;
a nyers lapozás és órás írás költsége lényegében egyenletes maradt.
Ez az SQL-út bizonyított szűk keresztmetszete; konkrét PostgreSQL HOT-/tuple-chain
belső okot nem mértünk külön.

Az operátori replay a törlés és végső publikálás között a három konfigurált
csatorna kurzorát memóriában tartja. Végül három állapotsort ment ugyanabban a
tranzakcióban. A nyers lapok továbbra is 1–5000 sorra korlátozottak; nincs az
időtörténettel növekvő állapotcache. A közös átmenet, élő SQL-kurzorzár,
advisory lock, max_rows budget, órás SQL numeric összeadás, marker és késői
nyers minták hiányossági kapuja változatlan. Új algoritmusverzió/migráció nincs.

| Saját szintetikus próba | Eredmény |
|---|---|
| Ugyanaz a 30 244 sor, korábbi kód | 123,093 s |
| Ugyanaz a 30 244 sor, javított kód | 16,531 s; 7,45× gyorsulás |
| Javított 5000 soros szakaszok | 2,712–2,742 s |
| Számláló-SQL olvasás+írás | 60 488 → 3 hívás |
| Nyers JSON+azonosító, teljes kurzor- és órasorhash-ek | pontosan egyeznek |
| Kéthetes, 60 484 soros tényleges replay | 34,134 s; 2,065× idő a dupla sorra |
| Kéthetes natív éves olvasó | 1008 órasor, 840 kWh házfogyasztás, 0,111 s |

A [mért összehasonlítás](comparison.json) és mindhárom teljes SQL-profil megőrzött.
A korábbi milliós háttéradatú mérés 157 s-os ideje más laborprofilból származik;
a fenti gyorsulási arány kizárólag az új, egymással egyező heti before/after
fixture-re vonatkozik. A 60 ezres próba nem teljes éves/milliós replay.
Egy-egy helyi wall-clock mérés történt, a host háttérterhelése nem rögzített.

## Ellenőrzés

- 289 backend unit/route és 249 ingest-oldali unit, átfedő készletek.
- 24 aggregációs +20 site +13 provenance = **57 valódi PG-teszt**,
  minden profilban 0 failure/error/skip.
- Három új PG-eset: élő SQL és replay pontos teljes sorazonossága 1/7/5000-es
  lapokkal, nagy pontosságú érték/reset/mérőcsere/unknown mellett; csatornaszámra
  korlátozott kurzor-SQL; végső kurzorírás hibájára teljes óra/marker/state rollback.
- A korábbi konkurens busy/late-writer/retry/rollback tesztek is sikeresek.
- A tesztfutás után kizárólag az aggregációs dokumentáció bővült; a futás pontos
  bemenethash-ei `regression-v1/tested-source-checksums.json` alatt megmaradtak.
  A megismételhető runner már a végleges, dokumentációval bővített 860 fájlt várja.
- Saját helperrel új `/tmp/hc-energy-rebuild-batching-restored-20261130`
  munkapéldányra visszaállítva mind a 860 hash egyezik. Backend/ingest modul azonos.
- Eredeti 785 forrás, 18 korábbi fejlesztési seal és 98 fájlos P1-kiadás változatlan.
  Compose a már élesített P1 hash-ével egyezik. Három P1-konténer ugyanaz az ID/image,
  healthy/restart 0; Growatt runtime nem volt vizsgálva.

## Visszaállítás és ismétlés

A helper a szülő manifest/helper és saját patch hash-ét ellenőrzi, visszaállítja
az egész szülőláncot, alkalmazza a növekményt és ellenőrzi az összes forrást.
Új közvetlen `/tmp` alkönyvtár kell:

```bash
python3 -B docs/audit-evidence/energy-development/dev06-rebuild-batching-20261130/restore_candidate.py --output /tmp/hc-replay-review
python3 -B docs/audit-evidence/energy-development/dev06-rebuild-batching-20261130/regression-runner/run_verification.py --source /tmp/hc-replay-review --output /tmp/hc-replay-tests
```

A `harness-after/run_scale.py` és `harness-larger/run_scale.py` azonos `--source`
és új `--output` argumentumokkal fut. A `harness-before` a szülő helperével külön
visszaállított, eredeti 860 fájlos jelöltet várja. Mindhárom harness saját exact
forráslistát ellenőriz, és csak saját véletlen nevű/labelű konténereit törli.
Docker-hozzáférés és a rögzített helyi image-ek szükségesek; külső image-pull nincs.

## Határ és következő lépés

PG és kliens külön-külön 1 CPU; profiling PG 2 GB RAM/1 GB tmpfs,
kliens 1 GB RAM. Regressziós konténerek 512 MB; hálózat none, a DB-kliensek csak
saját PG névterét osztják. Nincs éles env/credential/DB/kötet, port vagy fizikai
parancs. Saját klaszterek egymás után futottak és eltávolítva. SQL psycopg3-mal;
ingest Python3.11-ben unitok futottak, nincs új psycopg2 SQL-átvételi állítás.

Nem készült új alkalmazás-image, frontend-build vagy teljes HTTP/worker/MQTT lánc.
A korábbi 1,09 milliós site-kapacitás és új klaszteres restore bizonyítéka a
szülőben marad, most nem ismételtük. Nincs lemezes/power-loss vagy üzemi SLA.
Következő külön runtime-image/e2e átvétel, teljes 20 PG-modulos termékprofil,
majd a teljes éves replay külön kapacitáskapuja és igazolt PV-idő/eredet/config.
DEV-06/EN-02 és teljes site-élesíthetőség nyitott. P1 hosszabb megfigyelése és
felhasználói UI-átvétele nyitott; Growatt ellenőrzés december 1-jén.
