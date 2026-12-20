# Előrejelzési lefedettség – kiadási csomag

Utolsó 72 lezárt UTC-óra és a mentett óravégi számlálóhorgony helyes használata,
plusz csatornánkénti ismert óraszám/24 és részleges jelzés. A valós readonly
összevetésben 23-ról 24-re javult a termelési/házfogyasztási órák száma,
hiánypótlás vagy minőségi küszöblazítás nélkül. Nem garantál minden jövőbeli
adathalmazra 24/24-et és nem aktivál fizikai site-mérleget.

## Telepítés

A futó vezérlés végét meg kell várni. Az előző unknown867 pilot rögzített HC
kézi OFF-ja és legfeljebb 120 másodperces valódi OFF-visszajelzése is szükséges;
a Play/Karácsony/Második fényfüzér/Kézi kapcsolás/Kikapcsolás ezt frissíti.
A telepítő az elfogadott pilotjavítás ellenőrzését örökli, nem írja át a régi
unknown sessiont és nem küld eszközparancsot.

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/forecast-coverage-20261202/release.py deploy --accept-maintenance-window
```

Saját szerverterminál kell, mert a sudo innen jelszót kér. Friss teljes,
védett-env preflight és mentés után csak backend/frontend image-csere,
kb. 1–2 perc megszakítással. Nincs DB/envváltozás, új pilot vagy Grott-átállás.
Ingest/poller/timer és a többi 14 konténer változatlan. Hiba esetén célzott
rollback, adatmegőrzéssel és utólagos Compose-szerkesztés megóvásával.
Kézi visszaállítás: a parancsban `deploy` helyett `rollback`.

## Ellenőrzés és határ

73 célzott backend-, 99 kritikus, 678 frontend- és 30 helperteszt/build sikeres;
173 backendhash/77 buildasset, változatlan image-config/szülőrétegek ellenőrzött.
Valós adatos readonly összevetés és valódi 1440/390 px HTTP/SQL-böngészős labor.
Az előrejelzés becslés; a hiányzó óra nem nulla. A korábbi pilot-frissességjavítás
benne marad, de nem indul próba és a Play időzítés/időablak nem változik.
A struktúrapróba nem helyettesíti a root teljes preflightot. Az új kód éles
API/UI-megfigyelése és a korábbról hátramaradt teljes fizikai pilot külön feladat.
