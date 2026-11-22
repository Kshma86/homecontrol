# HC – javítások újraauditja

> **Újabb utókövetés, 2026-11-21:** HC-41 a végleges ESP S14/broker átállás és
> az éles auth/ACL/hálózati/OFF-visszajelzési átvétel után **lezárva az
> MQTT-vezérlőbusz és az ESP legacy-kivétel hatókörében**, a korábbi felhasználói
> kérés szerinti, leválasztott ADA P1 mérési kivétel dokumentálásával.
> [Lezárás, pontos bizonyítékok és korlátok](docs/hc41-closure-20261121.md).
> Az alábbi november8-i táblázat és tesztszámok történetiek; nem új teljes
> 48 pontos audit eredményei. HC-43-at ez az utókövetés nem vizsgálta újra.

> **Javítási utókövetés, 2026-11-08:** RA-01/02 munkafabeli javítása és az új
> elfogadási bizonyíték a [külön javítási jegyzőkönyvben](docs/reaudit-fixes-20261108.md)
> található. A lezárt r23 runtime nem frissült. Az alábbi auditmegállapítások és
> az 1485 korábbi tesztvégrehajtás az eredeti vizsgálati állapotot őrzik;
> az új teszteket külön számoljuk. HC-41/43 továbbra is folyamatban.

**Lezárás: 2026-11-08, Europe/Budapest.** Az alap regressziós és ingest-integrációs futás 2026-11-04-én készült; a folytatási, éles olvasási és kiadási kontrollok november 8-án. Vizsgált kiadás: **`hc-containers-20261103-r23`**.

**Eredmény:** az eredeti 48 megállapításból **46 javítását megerősíti ez a felülvizsgálat az alább megadott hatókörben**. **HC-41 és HC-43 továbbra is nyitott.** Emellett **két új javítandó tétel** van: **RA-01 / P2** – a külön kézi secret-restore megkerüli az új ellenőrzött kibontást; **RA-02 / P3** – a megjelenített mentési dokumentáció nem követi az aktív mentési módot. A rendszer ezért nem minősíthető minden auditeltéréstől mentesnek.

Ez audit, nem javítás: az alkalmazásforrás, konfiguráció, éles adatbázis, eredeti audit és javítási nyilvántartás nem változott. A létrehozott fájlok kizárólag ez a jelentés és az új [bizonyítékmappa](docs/audit-evidence/reaudit-20261108/README.md).

## 1. Mire terjed ki az eredmény?

Kiindulópont az [eredeti 48 tételes audit](HC_REFACTOR_AUDIT.md), az [AUDIT_REPAIR.md](AUDIT_REPAIR.md) és az r23 lezárt forrása. A javítási napló állításait nem tekintettem önmagukban teszteredménynek: kódolvasás, új izolált futások, valamint célzott éles olvasási kontrollok egészítik ki őket.

A „megerősítve” azt jelenti, hogy az eredeti hibához kapcsolódó megvalósítást és a táblázatban nevezett teszt-/állapotbizonyítékot ellenőriztem. **Nem jelent fizikai berendezésbiztonsági tanúsítást, teljes hibatér-lefedést vagy minden komponens minden útvonalának formális bizonyítását.** Különösen a HC-45-nél a jelenlegi installer/egységek és izolált tesztek friss bizonyítékai mellett a teljes gépvisszaállítási tapasztalat korábbi; új r23 bare-metal/VM-próba nem történt.

Az izolált tesztek nem kaptak éles DB-hozzáférést, eszközhálózatot, host Docker socketet vagy termelési titkokat. A PostgreSQL-kliensek csak a saját tesztklaszterük hálózati névterét használták. Az ingest kiesési próbájában kizárólag az audit saját DB-konténere állt le. Éles MQTT-publikálás, motor-/szelep-/konnektorparancs, szolgáltatásrestart, tűzfalmódosítás és telepítés nem történt.

## 2. A vizsgált kiadás azonossága és az éles állapot

- Az aktív marker továbbra is r23; a korábban rögzített HC-konténerek ID-ja és image-ID-ja a folytatáskor nem változott. Összesen 16 alkalmazáskonténer: 15 fut, az Adminer leállított állapotban maradt.
- **823 lezárt runtime-forrásfájl és 25 systemd unit/drop-in hash-e egyezik** a kiadási bizonyítékkal. A munkafa és a renderelt kiadás közti különbségeket nem kevertem össze runtime-drifttel: például a kanonikus backup launchernek szándékosan más a tartalma, mint a kiadási csomag eredeti runner-moduljának.
- A futó backend **98 Python-modulja** egyezik a munkafabeli és lezárt forrással. A nyolc saját Python-komponens `/app/*.py` ellenőrzése **131 közvetlen fájlegyezést** adott. Egy további Tuya `deployment_policy.py` örökölt változat: nincs az adott komponens lezárt forrásmappájában, és nem azonos a backend routeres mentésre bővített változatával. A vizsgált közös tiltófüggvények AST-je azonos; önálló működési hibát ebből nem állapítottam meg. Ezért nincs „minden image összes bájtja forrásegyező” állítás.
- A backend UID/GID **10001:10001**, a root fájlrendszer csak olvasható, minden capability eldobva, `no-new-privileges` aktív; **nincs Docker socket**. Négy szűk írható hostcél marad: két mentési lock, `backups/ai-control`, `infra/private`.
- Az éles backend `live`, `ready`, `workers` HTTP health próbája sikeres.
- Öt ellenőrzött system timer aktív és engedélyezett. Az aktuális felhasználó systemd managerében nincs timer. A hostops és napi backup tényleges `ExecStart` útja a lezárt r23 kiadásra mutat. A napi backup november 8-i systemd-kimenete exit 0; ez önmagában nem új, teljes archívum-visszaolvasási bizonyíték.

Gépi bizonyítékok: [runtime/egységek](docs/audit-evidence/reaudit-20261108/sealed-runtime-check.json), [komponensforrások](docs/audit-evidence/reaudit-20261108/component-image-source-comparison.json), [konténerazonosság](docs/audit-evidence/reaudit-20261108/continuation-check.json), [health](docs/audit-evidence/reaudit-20261108/health-probe.json).

### Adatbázis

A november 8-i éles lekérdezések **read-only tranzakcióban**, 4 másodperces statement- és 1 másodperces lock-határidővel futottak. A vizsgálat nem módosított sémát, adatot vagy jogosultságot.

| Ellenőrzés | Eredmény |
|---|---|
| PostgreSQL | 16.15; körülbelül 3,82 GB adatbázis |
| Backend session/current user | `hc_app` / `hc_app` |
| SQL Lab session/current user | `hc_lab` / `hc_lab` |
| Superuser, createdb, createrole, replication, bypassrls | mindkét szerepnél false |
| A SQL Lab teljes `READER_CHECK` feltétele | `safe=true` |
| HC séma | 54 tábla, 7 nézet, 125 index, 16 sequence |
| Érvénytelen vagy nem kész HC-index | nincs |
| About számlálás | 20/20 platform–típus csoport egyezik a külön, metrikajoin nélküli kontrollal |
| Leltár | 65 eszköz, 66 entitás; az eltérő aktivitási szűrők megőrizve |
| Fizikai adatlap-checksum | `off`; ez változatlan korlát, nem integritási hibabizonyíték |

[Friss DB-bizonyíték](docs/audit-evidence/reaudit-20261108/database-live.json), [olvasási próba forrása](docs/audit-evidence/reaudit-20261108/database_probe.py). A hibás index hiánya és a sikeres lekérdezések **nem helyettesítik a teljes fizikai integritásvizsgálatot**. Élő `amcheck`, teljes táblasor-ellenőrzés és teljes éles dump-visszaállítás ebben a körben nem futott. Az izolált DB-tesztek valódi PostgreSQL-en, szintetikus adatokkal ellenőrizték a tranzakciós, migrációs, szerepkör- és visszaállítási szerződéseket.

## 3. Frissen futtatott tesztek

| Kör | Sikeres tesztvégrehajtás |
|---|---:|
| Backend unit/regresszió | 818 |
| Tulajdonosi jogosultsági profil | 2 |
| Kötelező deployed policy profil | 19 |
| Backend PostgreSQL, 15 külön tesztmodul/klaszter | 198 |
| Frontend | 114 |
| Bridge | 54 |
| Ingest unit | 52 |
| Xiaomi X10 | 33 |
| mDNS | 19 |
| HA–Growatt | 18 |
| További ingest PostgreSQL/MQTT integráció | 15 |
| Lezárt r23 kiadási tesztek: audit / F10 / container update | 101 + 16 + 26 |
| **Összesen** | **1485** |

**A végső futásokban 0 failure, 0 error, 0 skip.** A frontend production build offline npm-cache-ből sikeres. Az összeg tesztvégrehajtásokat számol, nem 1485 különböző tesztesetet: például a két policyprofil 19 azonos metódust futtat eltérő környezetben. A három új secret-restore reprodukció nincs hozzáadva ehhez a számhoz.

Az alap suite a standard tesztmásolatban opcionálissá teszi a deployment policy-t a szintetikus, általános működési tesztekhez. A kötelező policy külön profilban is futott; az éles policy nem módosult. A kiadási tesztek első próbáinál hiányzott több nyilvános r22/r23 fixture, illetve a tmpfs nem támogatta az xattr-próbát. Ezek **auditkörnyezet-hibák voltak, nem sikeres ellenőrzések**. A hiányzó előállapot, források és megfelelő saját scratch-terület pótlása után változatlan alkalmazás-/tesztforrással mind a 143 kiadási teszt sikeres. A korábbi próbákat nem számoltam hozzá újra.

[Összesítés](docs/audit-evidence/reaudit-20261108/summary.json), [alap suite és forráshashek](docs/audit-evidence/reaudit-20261108/regression/test-summary.json), [ingest integráció](docs/audit-evidence/reaudit-20261108/ingest-integration/tests.log), [kiadási tesztek](docs/audit-evidence/reaudit-20261108/release-tests-final/summary.json).

## 4. Az eredeti 48 megállapítás tételes eredménye

Jelölés: **M** = a javítás megerősítve a leírt kód-/teszt-/olvasási körben; **NY** = továbbra is nyitott. A tesztnevek az új futások naplóiban visszakereshetők. A forrásútvonalak a munkafa vagy az azonos lezárt r23 példány megfelelő moduljai. **A HC-azonosítók változatlanok**, ezekre továbbra is lehet egyenként hivatkozni.

| ID | P | Státusz | Ellenőrzött változás és fő bizonyíték |
|---|---|---|---|
| HC-01 | P1 | M | `irrigation_service.live_valve_state`: retained/hiányzó eredet, korábbi MQTT-generáció, elavult Nano-minta és nem bizonyítható parancs utáni minta elutasítása. `test_irrigation_service`, stop-priority tesztek. Fizikai szeleppróba nem történt. |
| HC-02 | P1 | M | `startup_service`: külön irrigation-safety és scheduler szál; őrzött callbackek, elkülönített stop tick; `test_startup_service`, `test_irrigation_stop_priority`. Egy scheduler-hiba nem nyeli el a stop ciklust. |
| HC-03 | P1 | M | `irrigation_recovery`: startupkor bizonytalan starting → stop_failed, tartós próbálkozásszám, friss CLOSED, korlátozott close-only recovery. 21 unit + 12 PG-teszt. |
| HC-04 | P1 | M | `irrigation_admission`: rövid tranzakció, táblaírási kizárás, aktív session és schedule-jogosultság közös ellenőrzése; publish csak sikeres commit után. 6 unit + 23 valódi PG-teszt. |
| HC-05 | P1 | M | `combustion_safety_service.SafetyCommand`: korlátozott retry, külön published/observed/attention állapot; false publish nem fizikai siker. 21 delivery-teszt. |
| HC-06 | P1 | M | `state_payload` csak másolt snapshotot olvas; `combustion_state_store` tartós, revisionnel védett latch. 32 state-unit, 10 PG-teszt, további sleeping-sensor ingest-integráció. |
| HC-07 | P1 | M | `startup_schema_contract`: induláskor csak verzió/checksum/sémaellenőrzés; explicit migráció és seed. 17 startup PG-teszt, schema-unitok. Nincs automatikus üzleti config-átírás a korábbi úton. |
| HC-08 | P1 | M | `scheduler_audit`: run/event/plan/execution közös tranzakció; külön commitált dispatch-claim; bizonytalan küldés nem automatikus replay. 25 audit-PG és 23 feedback-PG teszt. |
| HC-09 | P1 | M | `mqtt_monitor_service`: `wait_for_publish` mellett tényleges `is_published` ellenőrzés; a scheduler és safety külön kezeli a fizikai visszajelzést. MQTT monitor-, delivery-, feedback-tesztek. |
| HC-10 | P2 | M | `read_model_cache`: generációs invalidálás, egy builder, superseded eredmény nem kerül vissza; 24 cache-teszt, többek közt párhuzamos invalidálás. |
| HC-11 | P2 | M | `ingest_runtime`: korlátos memóriasor, egy DB-tulajdonos, MQTT callbackben nincs DB reconnect. Unitok és valódi broker/DB-kieséses próba; az MQTT heartbeat a DB-kiesés alatt is haladt. |
| HC-12 | P2 | M | Közös `command_dispatcher`: korlátos queue/payload/élettartam, STOP/OFF cancellation barrier, reconnectkor régi szándék eldobása; 54 bridge-teszt és X10 regresszió. |
| HC-13 | P2 | M | `worker_runtime`, startup/monitor stop: folyamatgazda, zárható és korlátozott jobok, teljes IPC-határidő, hosszú requestek admission-limitje. Runtime-/startup-tesztek és friss workers health. |
| HC-14 | P2 | M | Napi összesítés külön workerben; az olvasási út nem indítja az eredeti drága írást; sikerfüggő refresh. `test_read_runtime_repair`, irrigation read-cache tesztek. |
| HC-15 | P2 | M | `DatabaseRuntime`/`DatabaseService` közvetlen app-wiring; régi pass-through `repository_service.py` nincs a lezárt csomagban. 7 runtime-unit, wiring teszt, 7 DB-runtime PG-teszt. |
| HC-16 | P2 | M | Közös tiszta `mower_v3_protocol`; service/commands/manual/motor/parameters függőségek szétválasztva, alias-kompatibilitás megtartva. Mower boundary- és szolgáltatástesztek. A jelenlegi egykezelős auth-modell nem új auth-bevezetés. |
| HC-17 | P1 | M | `backup_export_manifest`, `backup_export`: `xiaomi_cloud_auth*` kizárás és már követett régi fájlok eltávolítása a következő szűrt snapshotból; export-contract tesztek. Régi távoli Git-történetet nem vizsgáltam újra. |
| HC-18 | P2 | M | Közös tényleges exportmanifest tartalmazza DB/proxy/MQTT/mDNS forrásokat is; forrásmanifest és Git-index egyezés ellenőrzött. Export-contract tesztek. |
| HC-19 | P1 | M | Kanonikus, lezárt host runner és közös lockok; API host-adaptert használ. 29 runner- és 11 unit/timer-teszt; friss systemd ExecStart és user timer ellenőrzés. |
| HC-20 | P2 | M | A három régi öntözési start/run/stop végrehajtó nincs a backendben; aktív V2 út megmaradt. Teljes irrigation/scheduler és admission regresszió. |
| HC-21 | P2 | M | `ai_context_plan` előzetes tartományválasztás, közös `ai_domain_replies`; context- és runtime-repair tesztek. Az AI jelenleg policy szerint tiltott, külső modellhívás nem történt. |
| HC-22 | P2 | M | Frontend GET timeout/AbortController és generációellenőrzés; régi válasz nem írhatja felül az új állapotot. A 114 frontendteszt érintett szerződései és build sikeresek. |
| HC-23 | P2 | M | Rögzített image-ek/lockok, külön alkalmazás- és worker-health, lezárt runtime és ellenőrzött deploy/rollback. 143 kiadási teszt; 823/25 hash; friss három health próba. Nem minden harmadik féltől jövő komponens kapott saját HC healthchecket. |
| HC-24 | P2 | M | `mdns_responder.read_name`: meglátogatott offsetek, pointer- és névhosszkorlát, hibás csomag elutasítása. 19 mDNS-teszt; futó modul forrásegyező. |
| HC-25 | P3 | M | `backup_protocol.tail` korlátos visszaolvasás, lock státusz nem hoz létre fájlt. Backup runner/service tesztek. |
| HC-26 | P3 | M | HA–Growatt egy állapotlekérésből választja ki a konfigurált entitásokat; időbélyeg és részleges hibák kezelése. 18 teszt, köztük 27 metrikára egy HTTP GET. |
| HC-27 | P1 | M* | **Az eredeti API fájlrestore útján** teljes előellenőrzés az első célírás előtt; I/O-hibánál látható partial journal és explicit recovery. Restore-contract/HTTP tesztek. A külön kézi secret-script problémája új **RA-01**, nem ennek a javított API-útnak a visszaromlása. |
| HC-28 | P2 | M* | **Az eredeti API fájlrestore útján** mód/mtime/üres könyvtár és explicit linkpolitika megőrzése, suid/idegen tulajdonos vak visszatöltése nélkül. Restore-contract tesztek; a külön secret-scriptre lásd **RA-01**. |
| HC-29 | P2 | M | A compare/restore közös canonical/destination/descriptor alapú határellenőrzést használ; traversal és symlink elutasítva olvasás előtt. Restore-contract tesztek. |
| HC-30 | P2 | M | `backup_protocol.inventory` archívumnév/receipt ellenőrzése; settings JSON nem lehet „legutóbbi sikeres mentés”. Runner/service tesztek; legacy-unverified külön jelölés. |
| HC-31 | P1 | M | AI lekapcsolásnál tartós generáció, célazonosság/lejárat és közös backup-lock újraellenőrzése a dispatch előtt. 26 AI-power teszt. A jelenlegi AI-tiltás mellett valódi konnektorlekapcsolás nem történt. |
| HC-32 | P2 | M | Tuya telemetry publish állapot csak igazolt siker után frissül; hibás küldés nem válik elküldötté a cache-ben. Bridge `test_tuya_publish` és dispatcher tesztek. |
| HC-33 | P2 | M | `measurement_batch`: queue csak pozitívan igazolt commit után fogy; stabil sample UUID, konfliktuskezelés, hibás sorok elkülönítése. Valódi PG-ben lapközi hiba és commit-válasz elvesztése után nincs duplikáció vagy korai cache-előrelépés. A korlátos best-effort sor nem tartós veszteségmentes spool. |
| HC-34 | P2 | M | Ingest alias csak az öntözési forrásra alkalmazva; általános Tuya `current_a` megmarad. Ingest source/metric tesztek. |
| HC-35 | P2 | M | Explicit hibás/törölt binding nem vált át más eszközre; fallback csak hiányzó kezdeti bindingnál. 9 binding-unit és 19 közös binding-PG teszt. |
| HC-36 | P1 | M | Binding/policy/tick közös koordináció; régi és új ventilátorcél késleltetett szándékának törlése, A→B→A sem éleszti újra. Valódi PG-párhuzamossági és policy-tesztek. |
| HC-37 | P2 | M | `restore_smoke` nem fogad el üres visszaállítást; tag alapján kiválasztott, rögzített snapshot-ID és archívumellenőrzés. Restore-contract üres-result/pinned-ID teszt. Friss külső restic letöltés ebben az auditban nem történt. |
| HC-38 | P2 | M | Verziózott SQL baseline és ellenőrzött explicit telepítő, üres DB-ből építhető séma. 19 baseline PG-teszt és migrációs körök. |
| HC-39 | P2 | M | Külön korlátozott runtime és SQL Lab role, nincs admin fallback; 21 privilege-PG teszt, éles `hc_app`/`hc_lab` és `READER_CHECK=true`. |
| HC-40 | P2 | M | `evaluate_solar_pump_scheduler` olvasással állítja elő a döntést, nem ír minden értékeléskor diagnosztikai UPDATE-et. Runtime-repair tesztek. |
| HC-41 | P1 | **NY** | Hitelesített 1884-es listener és szűkebb ACL már van, de a 1883-as legacy listener névtelen. A részletes maradvány és a hálózati ellenőrzés korlátja az 5. fejezetben. |
| HC-42 | P1 | M | Heti futtatóban Git/offsite/local/restic eredmények külön; Git-hiba után kötelező archive/restic kísérlet nem marad ki. Runner fault-injection és router-ág forrásellenőrzés. |
| HC-43 | P2 | **NY** | Két konkrét telepített Debian-csomag verziója továbbra is érintett a jelenlegi gyártói tracker szerint. Nem teljes új sérülékenységscan; részletek az 5. fejezetben. |
| HC-44 | P1 | M | Docker socket/root és széles hostírás helyett korlátozott Unix IPC; peer UID, művelet-/cél-allowlist, határidők, idempotencia. 22 hostops-teszt és éles UID/mount/capability kontroll. |
| HC-45 | P1 | M† | Explicit hostrestore installer és unitmanifest, rollback/idempotencia, hiányzó következő timer-trigger elutasítása. 11 unit/timer-teszt + kiadási tesztek; a 25 éles unitfájl hash-e egyezik. **Friss teljes r23 VM/host restore nem futott.** |
| HC-46 | P1 | M | `prepare_database`: csak a kiválasztott, ellenőrzött archívum pontosan egy dumpja, új egyedi staging, archívum- és dump-hash. Restore-contract új/régi archívum és hibás checksum tesztek. |
| HC-47 | P1 | M | A teljes restore a nem támogatott eltérő célgyökeret még művelet előtt elutasítja; secret allowlist és canonical root explicit. Custom-target launcher és secret traversal/link tesztek. Nem állítás arról, hogy tetszőleges full-restore cél immár támogatott. |
| HC-48 | P2 | M | `count(distinct d.id/e.id)` megakadályozza a metrikajoin miatti szorzást; 3 valódi PG-teszt és éles 20/20 csoportos független számlálás sikeres. |

\* A 46 megerősített eredeti javítás **nem jelenti azt, hogy minden alternatív restore-indító megfelelő**: RA-01 pontosan egy megmaradt, másik belépési pont hibája. † HC-45 lezárása kód-, teszt-, éles egység- és korábbi recovery-bizonyítékra korlátozott; a fizikai r23 recovery külön ellenőrzési feladat.

## 5. Továbbra is nyitott eredeti tételek

### HC-41 – a legacy MQTT-kivétel tovább él

**P1, státusz: folyamatban / nem lezárható.** A futó broker konfigurációjában:

- 1884: `allow_anonymous false`, password file és felhasználónkénti ACL; hostpublikálás loopbackre.
- 1883: `allow_anonymous true`, külön `legacy.acl`; Docker portpublikálás IPv4/IPv6 minden hostcímre.
- A legacy ACL az adott ESP öntözési telemetry/status topicjaira enged írást és a hozzá tartozó command topicokra olvasást. **Nem ad általános névtelen command-publish jogot**, ezért az eredeti teljes buszkitettség csökkent.

A hálózati guard forrása rögzített ESP-forráscímre szűrést ír elő, és az aktuális service/kiadás megvan. **Az effektív root nftables szabálykészletet és az idegen forrásból történő csatlakozás elutasítását ebben a körben nem bizonyítottam újra.** A publikált port önmagában nem bizonyítja a tűzfalon át való elérhetőséget. A megmaradt névtelen eszközazonosítás és telemetry-írás miatt viszont a teljes HC-41 továbbra sem nevezhető lezártnak.

Lezárási feltétel: ESP-hitelesítés átvezetése, legacy kivétel megszüntetése, majd engedélyezett és tiltott kliens/topic, reconnect/retained és STOP-visszajelzési próbák izolált körben, később felügyelt éles átvétel. Az audit nem változtatta meg a korábbi halasztási döntést.

### HC-43 – a verziófrissítések után is maradt érintett csomag

**P2, státusz: folyamatban / nem lezárható.** A november 8-i közvetlen verzióolvasás és a gyártói tracker összevetése:

| Futó komponens / csomag | Telepített verzió | Gyártói státusz |
|---|---|---|
| backend / openssh-client | `1:10.0p1-7+deb13u4` | Trixie: vulnerable, CVE-2026-60002; no-dsa/minor |
| PostgreSQL / libxml2 | `2.12.7+dfsg+really2.9.14-2.1+deb13u3` | Trixie: vulnerable, CVE-2026-6653; no-dsa/minor |

Források: [Debian OpenSSH tracker](https://security-tracker.debian.org/tracker/CVE-2026-60002), [Debian libxml2 tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653), ellenőrizve 2026-11-08. A más Debian ágban megjelent javítás nem azonos a jelenlegi image támogatott csomagfrissítésével.

Ez **verzióérintettség, nem bizonyított HC-kihasználhatóság vagy kompromittálás**. Nem küldtem privát csomagleltárt külső szolgáltatásnak. Nem futott teljes új PyPI/npm/OS advisory-scan, így a korábbi találatszámokat nem állítom mai eredménynek, és a két sor nem teljes maradványlista. A [korábbi célzott HC-43 vizsgálat](docs/hc43-after-host-update-20261103.md) további HA-csomagokat is nyilvántart.

Lezárási feltétel: támogatott javított image-ek, új teljes lokális advisory-összevetés, regresszió és restore/startup átvétel; a nem eldöntött találatok explicit értékelése.

## 6. Új, külön javítandó megállapítások

### RA-01 – a kézi secret-restore nem használja az új ellenőrzött kibontást

**Prioritás: P2. Státusz: nyitott. Kapcsolódik: HC-27/28/47.**

**Hely:** [scripts/restore_secrets_bundle.sh](scripts/restore_secrets_bundle.sh), 57. és 63. sor: `age ... | tar -C ... -xzf -`. A scriptet továbbra is ajánlja a [secrets/README.md](secrets/README.md) és a [backup-restore-runbook](docs/backup-restore-runbook.md). A lezárt r23 példányban is jelen van; nem pusztán régi naplórészlet.

**Probléma:** a teljes restore új útja már a `restore_archive.secrets()` előzetes allowlist-/tagellenőrzését és privát fájlmódját használja. A külön kézi script közvetlen streamkibontása ezeket megkerüli. Egy később elutasított tag előtt már megtörténhet korábbi tagok kiírása; a script nem készít recovery-journalt. Az archívumbeli túl tág secret-fájlmódot is átveszi.

**Új reprodukció:** az eredeti, lezárt shell-script hálózat nélküli, csak olvasható rootú konténerben, saját ideiglenes staging alatt futott. Kizárólag szintetikus `.env`/kulcshelyettesítő fájlok voltak; az `age` fixture a kibontandó bytesort adta át. Ez a kibontási út tesztje, nem a titkosítás vizsgálata.

| Szintetikus eset | Kézi script | Új közös visszaállító |
|---|---|---|
| Allowlisten kívüli `outside-component/probe.txt` | exit 0, a stagingben létrehozza | előzetesen elutasítja |
| Érvényes `.env`, majd `../escape.txt` | exit 2, de a korábbi `.env` már létezik | előzetesen elutasítja, `.env` nincs kiírva |
| `0644` módú secret-tag | a visszaállított fájl `0644` | a visszaállított fájl `0600` |

Az első eset nem könyvtárból való kitörés állítása: az engedélyezett secret-komponenseken kívüli, stagingen belüli fájl létrehozását bizonyítja. A `../` tag tényleges kitörését a tar elutasította; a hiba az előtte már megtörtént írás. A valódi `--apply` ágat nem futtattam. Annak ugyanilyen közvetlen `tar` útja forrásból látható, így az éles alkalmazás részleges írási kockázata kódkövetkeztetés, nem végrehajtott éles próba.

**Hatás:** kézi recovery közben hibás csomag részleges állapotot hagyhat maga után, illetve túl tág módú secretfájlt adhat. A 0644 önmagában nem bizonyít tényleges olvashatóságot minden más felhasználónak: ehhez a szülőkönyvtárak jogosultsága is számít. Működő és megfelelő joggal hozzáférhető/dekódolható csomag szükséges; ez nem távoli, hitelesítés nélküli exploit-bizonyíték.

**Javítás:** a külön script is ugyanazt az ellenőrzött secret-kibontót hívja. A dekódolás fejeződjön be privát ideiglenes fájlba a célírás előtt; teljes tag- és cél-előellenőrzés, privát fájlmód, explicit célgyökér és hibánál egyértelmű állapotjelzés kell. Az előellenőrzés önmagában nem tesz minden lemezhibát tranzakcióssá: az apply út részleges I/O-hibájához dokumentált recovery/rollback szükséges. A runbook hivatkozásait is egységesíteni kell.

**Elfogadási próba:** a fenti három eset a tényleges shell belépési ponton; továbbá dekódolási hiba, link/special tag, létező cél és írás közbeni hiba, kizárólag izolált gyökérben. **Kockázat/nehézség:** közepes; a recovery belépési pontot érinti. Rollback csak előző verzió és cél-előállapot megőrzésével, a hibás raw-extract út automatikus visszaengedése nélkül.

[Reprodukciós eredmény](docs/audit-evidence/reaudit-20261108/secret-restore-probe.json), [próba forrása](docs/audit-evidence/reaudit-20261108/secret_restore_probe.py).

### RA-02 – a megjelenített mentési súgó nem az aktív működést írja le

**Prioritás: P3. Státusz: nyitott.**

**Hely:** [system_status_service.py](infra/backend/system_status_service.py): `BACKUP_RESTORE_DEEP_DIVE`, a backup bejegyzés a `DOCUMENTATION_MODULES` listában és `documentation_snapshot()`; a dokumentációs API közvetlenül ezt a tartalmat adja vissza.

A lezárt policy `profile=ai-offline`, `backup_profile=router-ftp`. A dokumentációs payload ezzel szemben jelen idejű működésként írja le az AI HDD/SFTP célra mentést, az AI-gép kötelező heti ébresztését és Gitea-dumpját. A szöveg nem a tényleges policy-/settings-állapotból készül, és nem jelöli ezeket alternatív vagy történeti üzemmódnak. A snapshot előállítását külön, üres szintetikus eszköz-/binding-forrásokkal is ellenőriztem: ugyanaz az elavult szöveg szerepel a kimenetben. Éles dokumentációs API-lekérés vagy böngészős kép nem szükséges ehhez a forrásból és függvénykimenetből igazolt eltéréshez, és ilyenre nem hivatkozom.

**Hatás:** helyreállítás vagy üzemeltetési ellenőrzés során a kezelő rossz célrendszert, függőséget és eljárást követhet. Nem a működő routeres backup hibáját állítom.

**Javítás:** a felületi leírás az effektív mentési profilból készüljön, vagy a módokat feltételesen és világosan különítse el. A javítási napló táblázat utáni „Aktuális összesítés” r18/nem éles szövegét is érdemes egyetlen aktuális összesítéssel felváltani; a fájl teteje már helyesen r23-at mond. A történeti bejegyzések maradjanak dátumozott történetként.

**Elfogadás:** router-ftp és ai-sftp/local-only profilhoz külön helyes payload, a tiltott AI-műveletek nem jelenhetnek meg aktuális kötelező lépésként. **Nehézség/kockázat:** alacsony; szöveg-/payload-javítás, a backup végrehajtójának módosítása nem szükséges.

[Szintetikus dokumentációs payload és aktív profil](docs/audit-evidence/reaudit-20261108/documentation-probe.json).

## 7. Megmaradó ellenőrzési határok

Az alábbiak **nem új, bizonyított hibák**, hanem a minősítés korlátai:

1. Nincs fizikai áramkimaradás, szelep-/pumpa-/rover stop, valódi AI-lekapcsolás vagy teljes eszközparkos end-to-end próba. A felhasználó kizárólag izolált próbákat engedélyezett.
2. Nincs ebben a körben új r23 bare-metal/VM teljes hostrestore. Az r23 korábbi sikeres teljes mentés/PG-restore nyugtái és a korábbi recovery-próbák történeti bizonyítékok maradnak. A [r23 lezárás](docs/container-updates-complete-20261103.md) ezt maga is elkülöníti.
3. Nem készült friss teljes külső router/restic visszaolvasás vagy távoli Git-történet-/credential-rotáció ellenőrzés. E célokhoz nem írtam és nem indítottam backupot. A most ellenőrzött runner és a sikeres systemd-futás nem egyenlő e teljes próbával.
4. A PostgreSQL fizikai checksum továbbra is kikapcsolt; friss teljes adatlap-/amcheck-felmérés nincs. Az integrációs tesztek szintetikus adatbázisok, nem a teljes 3,82 GB-os aktuális DB másolatai.
5. Nincs teljes új függőségi sérülékenységscan, hosszú soak/load vagy böngészők közötti teljes regresszió. A frontend egység-/szerződéstesztek és build nem helyettesítik a vizuális tesztet.
6. Nincs új forgalmi bizonyíték a host tűzfal minden IPv4/IPv6 útjára. Privát root naplókhoz és tiltott könyvtárakhoz nem kerültem meg a jogosultsági határt.

E korlátok nem teszik semmissé a konkrét sikeres regressziókat, de kizárják a korlátlan „minden körülmények között kész” kijelentést.

## 8. Javasolt következő munkasorrend és követés

| Következő tétel | Teendő | Lezáráshoz szükséges bizonyíték |
|---|---|---|
| RA-01 / P2 | Egységes kézi secret-restore | Shell-belépési pont izolált negatív és recovery-próbái |
| HC-41 / P1 | ESP-hitelesítés és legacy kivétel kivezetése a korábbi ütemezési döntés szerint | Pozitív/negatív auth/ACL/hálózati és visszajelzési próbák |
| HC-43 / P2 | Gyártói javítás követése, támogatott image-frissítés | Teljes új scan/triage, regresszió, restore/startup |
| RA-02 / P3 | Aktuális mentési súgó és egyértelmű státuszösszesítés | Profilonként helyes dokumentációs payload |
| Külön elfogadási kör | r23 teljes gépvisszaállítás, később engedélyezett fizikai próbák | Friss, pontos kiadáshoz kötött recovery-/eszközjegyzőkönyv |

A javító modellnek **HC-41, HC-43, RA-01 és RA-02** azonosítóval lehet átadni a további munkát. A már megerősített 46 eredeti pontot nem kell automatikusan újranyitni; az érintett javítás regresszióját kell megtartani. A RA-01 különösen a HC-27/28/47 tesztkörét egészítse ki a tényleges alternatív shell-indítóval.

**Mi hozta a legnagyobb javulást?** A parancs/visszajelzés megkülönböztetése, az atomi öntözésindítás, a külön safety-munkaszál, a tartós recovery/latch, a korlátozott DB-/hostjogok és a közös mentési végrehajtó.

**Mi javítandó még a mostani bizonyíték alapján?** A két megmaradt eredeti tétel és a két új, külön azonosított eltérés; elsőként a kézi secret-restore egységesítése elvégezhető éles eszközbeavatkozás nélkül.

**Késznek tekinthető-e a javítási kör?** Az eredeti 46 konkrét javítás a megadott hatókörben megerősített. A teljes auditeltérés-lista lezárása még nem: HC-41/43 és RA-01/02 nyitott, a fizikai és teljes r23 host-recovery átvétel külön bizonyítás marad.
