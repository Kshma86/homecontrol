# DEV-06 – konfigurált mérési adatút, periódusok és arányok

Dátum: 2026-11-30. Felelős: Codex. Nyilvántartás: [PROD-LOG-008](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-008). Előzmény: [közös mérlegmodell](../dev06-balance-20261130/README.md), változatlanul megőrizve.

**Állapot: a konfiguráció → adapter → külön mintatároló → közös időszak → read-only API → aránykártya forrásbekötése elkészült az izolált jelöltben.** DEV-06 és EN-02 részben implementált, tényleges integrációs és fizikai átvételre vár. Nem történt éles forrás-, DB-, konfiguráció-, konténer-, MQTT- vagy firmware-változtatás; a feature alapértelmezésben kikapcsolt.

## Elkészült forrás

- **Verziózott mérési konfiguráció:** explicit közös határ/topológia, pontos ESP/ADA/Growatt források, külön PV- és hálózati pont, három kWh-számláló. Nincs eredet/hitelesítés/mérésidő felülírás, implicit inverter/plant összegzés vagy utólagos átminősítés. Kanonikus JSON és SHA-256; caller-módosítás nem változtatja a konfigurációt.
- **080-as additív migrációjelölt:** előre aktiválható, megváltoztathatatlan revíziók és normalizált mintaledger. Az alkalmazás konfigurációt csak olvashat, mintát SELECT/INSERT joggal írhat. A revision/hash/boundary idegen kulcs megőrzi a hozzárendelést. A migráció nem futott le.
- **Ingest-bekötés:** eredeti fogadási időre választott revízió, szűrt adapteradat, teljes mintacsoport egy tranzakcióban, stabil retry-azonosító és rollback. Ez önálló analitikai stream; a korábbi Utility/P1 kiválasztás és thinning megmarad. A két stream külön tranzakció, nem szülő-/eredetsor-kapcsolat.
- **Napi/havi/éves service és API:** budapesti naptári határok, valódi fizikai intervallumok metszete, reset/forrás-/mérő-/konfigurációváltás és óra-visszalépés kezelése. A legutóbbi folyamatos közös szakaszt adja, explicit részidőszakkal. A hálózat PV nélkül is számolható, saját külön időszakra. A read-only `/api/power-wall/energy-balance?window=day|month|year` cache-e időszakváltáskor új kulcsot kap.
- **History nézetbe bekötött kártya:** házfogyasztás, helyben használt PV, önfogyasztási/önellátási arány, külön hálózati egyenleg és időszakválasztó. A JS újraszámolja a szerződést, ellenőrzi a konfigurációt és határokat; a görbék elrejtése nem módosítja a mérleget. A JSX/render/build átvétele még hiányzik.
- **Operátori előkészítés:** `scripts/prepare_energy_site.py` csak ellenőrzött, escape-elt SQL-fájlt készít, nem kapcsolódik DB-hez. Nincs új HTTP-konfigurációírás. Szintetikus konfigurációval a CLI is futott; [eredménye](configuration-preparation.json) csak laborpélda, nem valódi otthoni beállítás.

A visszaállított forrás részletes leírása: `docs/energy-site-v1.md`. Backend és ingest számára az `ENERGY_SITE_ENABLED` opt-in kapcsoló szükséges; bekapcsolás előtt séma/jog/config/image/kapacitás átvétel kell. Kikapcsolva az új API nem érinti az opcionális táblákat.

## Ellenőrzött eredmények

| Ellenőrzés | Eredmény | Bizonyított hatókör |
|---|---|---|
| [Végleges offline Python](checks-final/offline-test-summary.json) | **297 teszt, 0 failure/error/skip** | Korábbi 257 + 40 site-konfiguráció/rögzítés/átfedés/periódus/hibahatár eset; socket/DNS és gyermekfolyamat tiltva |
| [Végleges V8 modellek](model-v8-final.json) | **95 eset, 0 failure/error/skip** | 39 közös mérleg + 19 home + 9 history + 8 site + 20 P1 live |
| [Python/JS és payload-egyezés](python-js-parity-final.json) | **38 közös referencia és 7 site-payload sikeres** | Mind a 10 mérlegeredmény-mező egyezik; a backendből előállított 7 szintetikus payloadot a tényleges frontendmodell ellenőrzi |
| [Visszaállítás és staging](restoration-and-staging-final.json) | **829 fájl hash-e egyezik** | Deployed pontos jelölt; standard eltérés csak a két korábbi policy-változás |
| [Önálló ingest import](ingest-import-final.json) | **6 közös modul sikeres** | Csak az izolált ingest context, backend-/Flask-/MQTT-alkalmazás import nélkül; mind a hat tükör bájtra azonos |
| Eredeti munkatér | **785 forrás változatlan** | Közös inode nélkül; minden jelölt Python-forrás AST-je érvényes |

Az új 40 Python-eset között a jelenlegi ESP/HA wire adapter → ledger SQL-határfake → mérlegservice út is futott: a hálózat számolható, a HA PV ismeretlen eredete és fizikai idejének hiánya megmarad. Ez nem PostgreSQL- vagy élő eszközpróba.

A V8 teszt a [megőrzött harness](v8_harness.js) segítségével futott: ESM-import/export eltávolítás, JSON-fixture behelyettesítés, szinkron test/assert és kizárólag JSON-wire fixture-re használt structuredClone-adapter. **Nem Node, HTTP, JSX, React, DOM vagy Vite build.** A [7 payload](site-service-fixtures.json) pozitív PV-adatai szintetikus fizikai modellreferenciák; nem új éles PV-bizonyíték. A [fixture-generátor](build_pipeline_fixtures.py) a visszaállított backendservice-ből újra előállíthatja őket.

A `checks-restored/`, `model-v8-restored.json` és `ingest-import-smoke.json` fejlesztésközi eredmények. A végleges átvételi hivatkozások a fenti `final` fájlok; ezek hash-e az aktuális manifesttel egyezik.

## Nyitott kapuk

**Valódi PV-bizonyíték:** a jelenlegi HA Growatt snapshot továbbra sem bizonyít mérési eredetet és fizikai mintavételi időt. A bekötés ezt helyesen unknown/null értékként őrzi; házmérleghez tényleges bizonyítékszolgáltató PV-adatút kell. A konfiguráció aktiválása önmagában nem oldja fel ezt. A főoldali pillanatnyi mérleg továbbra is közös fizikai időre vár; a korábbi konzervatív home modell nem kap más időszakú helyettesítő számot.

**Hosszú történet:** a service legfeljebb 100001 sort kér. 100000 fölött explicit `sample_limit_exceeded`, számérték nélküli válasz érkezik. A havi/éves API és felület implementált, de sűrű hosszú történethez eredet-/reset-/konfigurációhatárt megőrző aggregáció kell. Nincs igazolt teljes éves termékkapacitás vagy teljes napot pótló részidőszak.

**Integráció:** [9 új site PG-, 3 HTTP- és 3 React-render teszt előkészítve, nem futott](integration-tests-prepared.json). A korábbi 13 provenance PG-teszt is nyitott; összesen 22 provenance/site PG-eset nem állít PASS-t. A szigorú runner 19 PG-modult ismer. Valódi 079/080 migráció, alkalmazásjog/atomikusság, vegyes verzió, restore, API/Node/React/build, image-lock és terhelési átvétel még szükséges. [Környezeti korlátok](environment-limitations.json): Flask/psycopg3 és node/npm/PG-server/esbuild executable nincs helyben; a legutóbbi november 30-i Docker-olvasás jogosultsághibás volt, ebben a csomagban nem történt új Docker-próba.

EN-02/G20/EN-01, DEV-03 és PROD-07 nincs lezárva. DEV-08/09 élesítési kapui továbbra is szükségesek. A 080-as additív táblák megtartása mellett a feature kikapcsolható és régi image használható; ennek valódi rollback/restore bizonyítéka még hiányzik. Éles rollbacket ez a munkamenet nem igényel.

## Visszaállítás

[Manifest](candidate-manifest.json), [kumulatív patch](changes.patch): **829 jelölt fájl, 71 érintett fájl**, az eredeti 785 fájlos archívumra. Korábbi patcheket nem szabad előtte alkalmazni. A helper az archívum/forráslista/workspace-helper/patch hashét, majd minden jelölt fájlt ellenőriz.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-site-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-site-next
python3 -B verify_candidate.py --source /tmp/hc-energy-site-next --output /tmp/hc-energy-site-next-checks
python3 -I -B verify_ingest_import.py --source /tmp/hc-energy-site-next --output /tmp/hc-energy-site-next-import.json
```

Munkapéldány: `/tmp/hc-energy-dev06-site-20261130`; végleges visszaállítás: `/tmp/hc-energy-dev06-site-final-20261130`. A csomag újraépíthető, az ideiglenes példányok eldobhatók. Az éles alkalmazáshoz ez a csomag nem nyúlt.
