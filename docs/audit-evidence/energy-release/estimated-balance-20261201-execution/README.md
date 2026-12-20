# Becsült közös mérleg – végrehajtási állapot

2026-12-01: az engedélyezett kiadás előkészítése és célzott ellenőrzése kész. A `sudo -n python3 -B .../estimated-balance-20261201/release.py deploy --accept-maintenance-window` indítás exit 1 / `sudo: a password is required` eredménnyel megállt. **A helper nem indult el, production_changed=false.** Ez host sudo-hitelesítési akadály, nem automatikus engedélyezési elutasítás. Nincs új jóváhagyási igény; a már engedélyezett parancs saját szerverterminálos indítása szükséges.

A [kiadási csomag](../estimated-balance-20261201/README.md) checksumolt; 317 backend-, 575 frontend- és 10 helperteszt sikeres. A `runtime-readiness.json` csak a hozzáférhető runtime/artifact kapuk bizonyítéka, **nem** teljes root preflight: protected environment resolution pending, release_ready=false. A teljes ellenőrzés közvetlenül a telepítő elején történik.

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/estimated-balance-20261201/release.py deploy --accept-maintenance-window
```

A végső JSON-nyugta szükséges. A jelszó kizárólag a szerver saját termináljába kerüljön. A telepítés után az új image-ek/forrás/config/76 frontendfájl, változatlan ingest, három disabled fizikai API, működő P1 és valós becsült mérleg független ellenőrzése következik. Előkészített, csak olvasó observer: `verify_deployment.py --output /tmp/hc-estimated-balance-postcheck-<új-egyedi-időpont>.json`. Kötelező új kimeneti útvonal; meglévő bizonyíték felülírását megtagadja. A böngészős éles átvétel külön szükséges; a kiadásban lévő két böngészőpróba jelölt-előnézet.

Az első három pont korábbi igazolása megmarad. A negyedik pont a választott becsült/részleges hatókörben implementált és tesztelt, éles átvételre vár. A szigorú fizikai mérleg, a teljes nap-/elszámolási időszak és a teljes Energy-termék átvétele továbbra is nyitott. Grott-munka nem indult.
