# Fogyasztóprofilok – szaldóhiba javítása és biztonságos újrapróbálás

Az előző kiadás telepítése `daily_saldo_missing` hibával megállt. A konténerek
ellenőrzése szerint a régi backend/frontend image visszaállt, mindkettő
egészséges; az ingest és Growatt-poller változatlan. Az eredeti kiadási és
állapotcsomagokat nem módosítjuk. Ez új kiadás, külön új állapotkönyvtárral.

## Ok és javítás

A régi backendben a szaldó napi integritási ellenőrzése az óraeltérés előjelét
is a mérőazonossági kontextushoz adta. Emiatt az egyébként azonos mérő és
folyamatos számlálók `source` / `receipt_clock_skew` váltását mérőcserének
minősítette. A hiba a régi image-ben is reprodukálható, nem a fogyasztóprofil-API
okozta. A napi szaldó indulás előtti ellenőrzése hiányzott az első kiadás
preflightjából, a telepítés utáni szigorú számszerű kapu találta meg a hibát.

A szaldó számlálómérlege mindig fogadási idővel számol. Ezért kizárólag ennél
a modulnál a stabil eredet-/forrás-/konfigurációs kontextust használjuk a
mérőazonossághoz. Az óraeltérés becsült jelölése, a 60s Utility-tűrés, a szigorú
fizikai időkapu, CRC/retained/replay/eredetvédelmek, számlálócsökkenés és
valódi mérő-/forrás-/konfigurációváltás ellenőrzése megmarad. A közös
`utility_row_context` függvényt és a történeti W-integrálási szabályt nem írjuk át.

Valódi 2026-12-01-i adatok, csak olvasó lekérdezéssel:

- 8122 soron a régi számítás 5502 kontextuseltérést látott, miközben sem
  számlálócsökkenés, sem fizikai mérőazonosság-váltás nem volt.
- A javított tiszta számítás 8127 soron 0 kontextushibát és **−10,166 kWh**
  becsült/részleges egyenleget adott, saját megfigyelt időszakkal. Ez akkori
  referencia, nem a mai nap aktuális értéke és nem teljes napi fizikai átvétel.
- A mért adatok, időbélyegek és adatbázis nem változtak.

## Ellenőrzés és image-ek

- **113 backendteszt, 0 hiba/kihagyás** a tényleges javított image-be épített
  modulokkal. Tartalmazza a korábbi profil-/API-/szaldó-/history-/Utility-órateszteket
  és 7 új szaldókontextus-esetet. A valódi számlálócsökkenés és mérő-/forrás-/
  konfigurációváltás továbbra kizárt; az óraeltérés előjelváltása átmegy.
  A négy érintett runtime modul `/app` útvonala és hash-e külön ellenőrzött.
- **19 helperteszt**: az eredeti 17 kapu mellett az előző rollback igazolásának
  hiánya és a régi Compose-mentés eltérése is elutasítás.
- **Valódi HTTP/SQL profil-adatút, 1440/390 px Chromium, korábbi image-ekre
  visszaállás és újrapromóció** az új backend image-ével is sikeres, külön
  PostgreSQL/Gunicorn/nginx laborban. Nincs statikus vagy profil-API injektálás;
  a többi GET csak olvasó módon a helyi HC-ra proxizott. A labor szűk route-harness,
  nem teljes app.py/domainworker-átvétel. Konténerek/hálózatok eltávolítva.
- A frontend változatlanul a lezárt, 602 teszttel/builddel ellenőrzött image.

Javított backend: `sha256:687df9775b69ae0233aa5fc68fc95f3400957acc7571fa29a5c89c49a163f1e4`.
Frontend: `sha256:9c50d573981ab68daa4e23f6ccab027d3f768087e2426dd4597051dfa21a7c6f`.
Az előző jelölthöz képest csak a szaldómodul változott. A pillanatnyi éles
alaphoz képest összesen négy backendmodul érintett, 146 hash kötött.

## Újrapróbálás

A felhasználó már engedélyezte és elindította ezt az élesítést. Az új parancs
friss teljes ellenőrzést és mentést végez; külön ellenőrzi a korábbi
`transaction.json` `rolled_back=true` nyugtáját és a régi Compose-mentés hash-ét.
Nem írja felül az előző próbálkozás mentéseit vagy lezárt bizonyítékait.

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-profiles-recovery-20261201/release.py deploy --accept-maintenance-window
```

Csak olvasó teljes preflight külön is futtatható: ugyanaz a parancs `preflight`
argumentummal, a maintenance flag nélkül. A `--structure-only` változat a
védett env és korábbi root-only rollback-nyugta ellenőrzését nem végzi el,
ezért soha nem ad teljes kiadási készültséget.

Csak backend/frontend cserélődik, kb. 1–2 perc megszakítás lehet. Az ingest és
poller tovább fut. Nincs DB-migráció, adatjavítás vagy fizikai site-aktiválás.
A napi szaldó számszerű ellenőrzését **nem lazítottuk**: az új backendnek
ténylegesen használható szaldót, fázisadatokat és P1-historyt kell visszaadnia,
a profilok minden Energy-vezérlési engedélye továbbra false.

Hiba esetén automatikus rollback-kísérlet; az aktív vezérlési ciklus és a
konkurens Compose-szerkesztés ott is megállítja az eljárást. Kézi rollback:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-profiles-recovery-20261201/release.py rollback --accept-maintenance-window
```

Új root-only állapotkönyvtár:
`/srv/docker/homecontrol/maintenance/consumer-profiles-recovery-20261201-state`.
Éles API/UI-átvétel a sikeres telepítés után kell. Auth félretett, Grott halasztott.

## Reprodukció

`check_image.py`: rögzített kiadási image, hálózat nélküli konténer; a korábbi
Utility-period csomag `/tmp/hc-utility-periods-restored-20261201` másolatának
teszt-/ingestsegédeit hash szerint ellenőrzi. Az eredeti könyvtárszerkezet
szükséges a régi fixture-importokhoz. A sikeres futásban nincs skip.
`run_helper_tests.py`: izolált fájl-/fake-runtime próbák, production írás nélkül.
`run_lab.py`: új kimeneti könyvtár, külön tesztkonténerek és szintetikus DB.
A lezárt csomag kimeneteit újrafuttatáskor sem szabad felülírni: új munkapéldány
és új output szükséges. A `prepare.py` sem futtatható újra ugyanitt.
