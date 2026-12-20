# DEV-06 – offline jelentés atomi, felülírás nélküli mentése

2026-11-30, Codex. [PROD-LOG-016](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-016).

A diagnosztikai JSON először azonos fájlrendszeren, mode600 ideiglenes fájlba íródik, majd flush/fsync után atomi, felülírást nem engedő hard linkkel kapja meg végleges nevét. Az olvasó így nem láthat végleges nevű, még írás alatt álló JSON-t. A közben létrehozott célfájl változatlan marad. Kezelt írási/sync/commit hibánál az ideiglenes fájl törlődik, IO-hibánál a CLI 2-es kóddal, belső hibarészlet kiírása nélkül lép ki.

**400 kiválasztott offline Python-teszt sikeres, 0 failure/error/skip**, a végleges visszaállításból, socket/DNS és gyermekfolyamat tiltásával. A 4 új teszt a végleges név megjelenését, részleges írás/fsync hibát, célfájl keletkezési versenyét és kontrollált CLI IO-hibát ellenőrzi. [Tesztjelentés](checks-release/offline-test-summary.json).

Ez nem teljes gépleállási/power-loss vagy könyvtár-fsync tartóssági garancia: process kill után privát ideiglenes staging maradhat. A normál jelentés változatlanul mode600; fizikai/release státuszt nem igazol. A korábbi bemeneti korlátok és hibás mérés diagnosztizálhatósága megmarad.

**Három fájl változott:** offline CLI, teszt, dokumentáció. Backend-alkalmazás/frontend/API/DB és az éles rendszer változatlan; V8/Node/HTTP/React/build/PG nem futott újra. Aktuális scope P1 + PV, akkumulátor nincs; valódi PV-eredet/fizikai idő és integrációs kapuk nyitottak.

Növekményes patch az [előző bemeneti javításra](../dev06-input-fix-20261130/README.md). Saját helperrel a teljes hash-ellenőrzött szülőlánc automatikusan visszaáll, majd ez a javítás következik. Mind a 860 forráshash egyezik, a 12 korábbi csomag és az eredeti 785 alkalmazás-/tesztbemenet változatlan.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-report-fix-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-report-next
python3 -B verify_candidate.py --source /tmp/hc-energy-report-next --output /tmp/hc-energy-report-next-checks
```

[Manifest](candidate-manifest.json), [patch](changes.patch), [integritás](final-integrity.json). Végleges visszaállítás: `/tmp/hc-energy-report-fix-release-20261130`.
