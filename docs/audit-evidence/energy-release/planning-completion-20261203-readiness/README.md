# Éles szerkezeti készenlét – 2026-12-03

A lezárt kiadás `preflight --structure-only` ellenőrzése ok=true,
artifact_checks_passed=true. Aktuális két image/177eredeti runtimeforrás,
14másik konténer, Utility/P1 és szigorú site-off rendben. Az új archívumséma
még hiányzik, ahogyan élesítés előtt szükséges. Nincs productionváltozás.

Ez NEM teljes preflight: protected_env_resolved=false/release_ready=false,
a védett Compose-env root ellenőrzése hiányzik. Az escalated `sudo -n true`
ellenőrzés jelszót igényelt, ezért a szerver saját termináljában kell futtatni.

Quiet: irrigation/solar_pump/scheduler/power_sessions=0, energy_pilot=1.
Külön readonly vizsgálat szerint a867-es régi pilot state=unknown,
Play enabled=false/manual_value=false, de online=true és friss is_on=true
visszajelzés van (~19s). Ez most nem egyszerűen elavult OFF. Nem
kapcsoltunk eszközt, nem módosítottunk Play/pilot rekordot, nem gyengítettük
vagy kerültük meg a kaput. Teljes preflight olvasás még végezhető,
de élesítéshez a nyugalmi feltételt külön, szándékosan rendezni kell.
Ez a második fényfüzér867; az új közös számításban választott első füzér4.
