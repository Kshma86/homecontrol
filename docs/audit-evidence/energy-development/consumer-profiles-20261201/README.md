# Fogyasztóprofilok – EN-04 első, csak olvasó funkció

Az aktuális, PROD-LOG-054/055 szerinti backendből készült jelölt. A korábbi
identitásjelölt nincs beemelve. A jogosultsági fejlesztést a felhasználó kérésére
félretettük; a Grott továbbra is halasztott.

## Elkészült

`GET /api/power-wall/consumer-profiles` → `hc.energy.consumer.inventory.v1`.
Aktív Power Wall eszközök és entityk konfigurált metrikáiból készít leltárt:
mérési kötés, kapcsolási kötés, támogatott jelenlegi parancsadapter,
telepítési korlátozás, működő domainautomatika és annak meglévő időkorlátai.
Nincs új tábla, séma-inicializálás, cache-írás, történetolvasás vagy MQTT-parancs.
Egyszeri SELECT, legfeljebb 1000 profil; túlméretnél hiányos eredmény helyett
503 és `complete=false`. A válasz `Cache-Control: no-store` fejlécet kap.

A metrikakötés képességleltár, nem friss mérés vagy hardveres igazolás.
A kapcsolójelölt nem jelent Energy-engedélyt. Minden profilnál
`energy_control_approved=false`, `constraints_complete=false`,
`can_issue_energy_commands=false`. Nem vezérelhető Shelly kapcsán nincs
implicit Zigbee/Tuya adapter. A hiányzó futás-/állásidők null értékűek,
nem kerülnek feltételezett alapértékek a profilba.
Domainautomatika jelenléte külön kizárási indok a későbbi tervező számára;
a meglévő vezérlések működését ez a funkció nem módosítja.

## Ellenőrzés

- 13 új profil/service/Flask API + 49 meglévő energia/grafikon/API teszt:
  **62 sikeres, 0 hiba/kihagyás**, az aktuális backend immutable image-ével,
  hálózat nélküli, korlátozott, read-only konténerben.
- Külön `/tmp/hc-consumer-profiles-restored-20261201` másolatról is ugyanaz
  a 62 teszt sikeres; ez csomagforrás-visszaállítás, nem teljes host/DB restore.
- Valódi PostgreSQL-lekérdezés meglévő korlátozott app-role kapcsolaton,
  `transaction_read_only=on`, 3s statement timeout mellett. Az aktuális
  backend szülőmoduljainak hash-e egyezik; a telepítési policy alkalmazva.
  **19 profil: 2 csak mérő, 17 kapcsolójelölt, 0 Energy-engedélyezett**.
  A kazán entity866/device879 csak mérő, kapcsolási kötés nélkül.
- Eredeti 785 forrásfájl, Compose és négy alkalmazáskonténer változatlan.
  A négy konténer egészséges, újraindulásuk nincs.

Futtatás a projektben:

```sh
python3 -B docs/audit-evidence/energy-development/consumer-profiles-20261201/run_checks.py
python3 -B docs/audit-evidence/energy-development/consumer-profiles-20261201/check_inventory.py
```

Mindkét parancshoz Docker-hozzáférés szükséges. A második csak olvasó
ellenőrzés, kapcsolatadatot és jelszót nem ír ki. Más könyvtárba másolt csomag
tesztelése: `run_checks.py --project-root /srv/docker/homecontrol`.
Az image és minden bemeneti forrás hash-e a manifestben rögzített.
Az image és a rögzített korábbi tesztforrások szükségesek a reprodukcióhoz.

## Hátralévő rész

A jelölt **nincs élesítve**, nincs még frontendnézet vagy profilmentés.
Következő a Power Wall olvasható profillistája, majd külön jóváhagyott,
verziózott fogyasztói korlátok és csak szimulációs megvalósíthatóság-vizsgálat.
Még nincs megszakíthatóság, komfortkorlát, override/lejárat, visszaigazolás,
megerősített teljesítmény/bizonytalanság vagy optimizerintegráció.
EN-04 teljes követelménye nyitott. A jövőbeli közös auth bekötésekor az új
GET végpontot is explicit olvasási erőforrásjoghoz kell rendelni; a jelölt
nem telepít vagy kerül meg jogosultságellenőrzést.

Payload: két jelenlegi backendmodul szűk kiegészítése, új tiszta profilmodul,
egy új tesztmodul. Nincs teljes régi alkalmazáspéldány visszatelepítése.
