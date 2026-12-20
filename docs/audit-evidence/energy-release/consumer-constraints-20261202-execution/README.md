# Consumer constraints – kezdeti éles átvétel, 2026-12-02

A deployment-user-receipt.json a felhasználó saját sudo-szervertermináljából bemásolt deploy-eredmény normalizált JSON-ja. A kiadás semantic_acceptance_passed; két image és az új append-only korláttervezet-séma éles. A mentés Compose + hc schema-only archívum, nem teljes adatmentés.

A postcheck.json az agent külön futtatott `python3 -B docs/audit-evidence/energy-release/consumer-constraints-20261202/release.py verify` parancsának sikeres kimenete. A helper ellenőrizte a két candidate image/health állapotát, 151 backendforrás-hasht, readiness/worker állapotot, frontend indexet, séma/jogosultság/trigger állapotot, Utility-adatokat, a 19 profil editor GET-jét, a tiltott/hibás íráskérések elutasítását és a 14 másik konténer változatlanságát. Éles tervezetet a próba nem mentett. A 150 fájlos kiadási seal ismét ellenőrzött.

Napi szaldó 1,25 kWh, fázis 4219 minta / 42939,574 s, P1 12–12 ismert pont; éves szaldó a saját közelítő figyelmeztetésével elérhető. Összesen 19 profil, ebből 2 csak mérés, 17 kapcsolójelölt, 0 vezérlésre engedélyezett. Közös operátori mód, egyéni attribúció nincs; fizikai site kikapcsolt. Rollback az új sémát és mentett tervezeteket megtartja.

Kezdeti éles gépi átvétel sikeres. Hosszabb üzemi megfigyelés és külön éles böngészős szerkesztőátvétel nyitott; a korábbi jelölt/labor 1440/390 px ellenőrzés nem éles böngészős átvétel.
