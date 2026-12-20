# Korláttervezet-kiadás – helyi readiness

2026-12-02, PROD-LOG-065. A lezárt kiadási csomag külön végrehajtási bizonyítéka.

A csomag/image/SQL/helper/labor ellenőrzései sikeresek. Az agent által futtatott
csak olvasó szerkezeti preflight sikeres: megfelelő baseline/image-config,
151-jelölti/146-éles forrásállapot, 14 másik konténer változatlan, nincs új
constraint tábla/függvény, quiet mind nulla. Napi szaldó 0,119 kWh, fázisadat
4071 mintával, két P1-görbe 12–12 ismert ponttal; fizikai site disabled.
Ez a preflight az éles backend 146 forráshashét ellenőrzi, a jelölt 151 hashét
a külön build/image bizonyíték igazolja.

A `sudo -n ... release.py preflight` jelszót kért, ezért a teljes ellenőrzés
nem futott le. Az ugyanarra indított root nélküli teljes CLI-preflight
`root_required_for_protected_env_preflight` hibával, módosítás nélkül megállt.
A védett env feloldása hiányzik: `release_ready=false`, `can_deploy_now=false`.
Ez nem sikertelen élesítés; élesítés vagy DB-migráció nem történt.

Következő a felhasználó saját szervertermináljában:

```sh
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/consumer-constraints-20261202/release.py preflight
```

A jelszót kizárólag a saját termináljába írja. A teljes JSON-nyugta külön új
bizonyítékként rögzítendő, ezt a lezárt helyi ellenőrzést nem írjuk felül.
