# Teljesítménymintás visszamérés – javítókiadás,2026-12-03

A mentett ajánlás visszamérésében új külön forrásként jelenik meg a
power_w mintákból számolt becslés. Natív és mentett HC-energiaszámláló
külön, hiány nem0, nincs összeadás vagy igazolt megtakarítás.60smintaköz,
csak érvényes belső mintapárok, a hiányzó időszélek nem töltődnek fel.

145backend-,99Utility-,709frontend- és38helperteszt, valódi HTTP/SQL
asztali–mobil próba sikeres. Valódi PC archív ajánlás readonly adapterpróbája:
0,0651601899kWh/99,3435%/116minta; a két számláló továbbra no_data.
176backend/77frontend imagehash és változatlan config/alaprétegek igazoltak.

## Telepítés

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/power-observation-20261203/release.py deploy --accept-maintenance-window
```

Innen a sudo jelszót igényel, ezért saját szerverterminál szükséges.
A helper friss teljes preflightot, védett-env/source/Utility/séma-ellenőrzést
és külön Compose/sémamentést végez. Csak backend/frontendimage-frissítés,
kb.1–2perc alkalmazásmegszakítás lehet. Nincs adatbázismódosítás, ingest-,
hosttimer-, profil- vagy eszközparancs. PC áramellátását nem változtatja.
Hiba esetén célzott rollback; saját új maintenance/power-observation-20261203-state.
Visszaállítás: ugyanez rollback --accept-maintenance-window.

A meglévő vezérlési karbantartási kapuk megmaradnak. Futó vezérlésnél a
helper megáll, nem állítja le és nem kerüli meg. Ha külön energy_pilot=1
jelenik meg, a régi867pilot rendezett OFF-visszajelzése lehet elavult:
Play/Karácsony/Másodikfényfüzér/Kézikapcsolás/Kikapcsolás frissítheti ennek
a külön konnektornak az OFF-visszajelzését. A PC-hez emiatt nem kell nyúlni.

A postdeploy kapu a három visszamérési forrást is kéri, és ellenőrzi a
planning_only kapcsolási tilalmat. Ezután külön readonly éles UI-átvétel
következik. A saját szerkezeti preflight külön readiness-csomagban rögzített;
a teljes root/védett-env ellenőrzés csak telepítéskor fut, még nincs élesítés.
