# DEV-06 – közös mérleg és megjelenítési szabályok

Dátum: 2026-11-30. Felelős: Codex. Nyilvántartás: [PROD-LOG-007](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-007). Előzmény: [DEV-05 csomag](../dev05-pipeline-20261129/README.md), változatlanul megőrizve.

**Állapot: DEV-06 részben implementált, izolált jelölt.** A közös modell, a lefedettségi kapu és a két nézet bekötése kész a forrásban. A valódi közös mérési határ/topológia/eredet/fizikai idő adatútja még hiányzik. EN-02, G20/EN-01 és a kiadás nincs lezárva. Az éles alkalmazás forrása, DB-je, konfigurációja, konténerei, MQTT-je és firmware-e változatlan.

## Viselkedés

- A Python és JavaScript `hc.energy.balance.v1` modell azonos időszakú, teljesen lefedett, mért eredetű, fizikai mérésidőn alapuló kWh-adatokból számol. Közös határ és konfiguráció kell; a házhoz tároló és további termelő nélküli, explicit topológia is szükséges.
- A ház, a helyben használt PV, az önfogyasztási/önellátási arány és a hálózati egyenleg külön eredmény, indokmezőkkel. Mért nulla nem hiány; nulla nevezőnél nincs érintett arány. Ellentmondó adatból nincs levágott nulla vagy hihető százalék.
- A history pontos `coverage_seconds` mezővel bővül. A kerekített 100% nem elég; az összes eltelt óraszeletet és a tört aktuális órát közösen le kell fedni. Két azonos részleges lefedettség nem bizonyít átfedést. A DST 23/25 órás napot és a jövőbeli üres órákat a UTC-tengely kezeli. Nincs automatikus plant/inverter összegzés.
- A grafikon láthatósága csak a rajzot és a kijelölt külön fogyasztók összegét módosítja. A megfigyelt PV/import/export részösszegek és a fizikai mérlegek függetlenek a kapcsolóktól. Eltérő lefedettségű részösszegek között nincs képletegyenlőség.
- A főoldali napi ház- és hálózati mérleg ugyanazt a napi history-szerződést használja; legfeljebb 120 s válaszkorral és napváltási ellenőrzéssel. A korábbi Growatt-napi regiszter + részleges receipt-szaldó összegzés megszűnik. A külön P1/PV/szaldó adatok saját mezőikben megmaradnak.

**Szándékos szigorítás:** a jelenlegi olvasók nem szolgáltatnak bizonyított közös határt és PV-eredetet/fizikai mérésidőt, ezért a napi/historical ház- és hálózati mérleg is ismeretlen maradhat. A régi pillanatképekből a pillanatnyi házfogyasztás nem számolható; a jelölt null értéket és indokot ad. Az önálló PV/import/export olvasat továbbra is látható, az ismeretlen áramlás null marad. Az akkumulátor megjelenítési kapcsolójának kikapcsolása nem bizonyít tároló nélküli topológiát. Ezek a korlátok a jelölt átvétele előtt külön ellenőrizendők.

A részletes forrásleírás a visszaállított példány `docs/energy-balance-v1.md` fájlja. A konfigurált `balance_context` és sorozatonkénti `balance_evidence` termelőjét tényleges mintaeredetből kell bekötni; a történeti adatok nem minősíthetők utólag kézi `measured` állítással.

## Bizonyított ellenőrzések

| Ellenőrzés | Eredmény | Hatókör |
|---|---|---|
| [Offline Python](checks-restored/offline-test-summary.json) | **257 teszt, 0 failure/error/skip** | Korábbi 207 + 38 közös mérlegreferencia + 12 projection/adatútteszt; socket/DNS és gyermekfolyamat tiltva |
| [JavaScript modellek](model-v8-restored.json) | **87 eset, 0 failure/error/skip** | 39 közös mérleg/időszakkötés + 19 home + 9 history + 20 P1 live |
| [Python/JS egyezés](python-js-parity.json) | **38 referencia, 10 eredménymező, eltérés nélkül** | A kézzel megadott referenciaelvárásokon túl minden visszaadott mező összehasonlítva |
| [Visszaállítás és staging](restoration-and-staging.json) | **812 fájl hash-e egyezik** | Deployed pontos másolat; standard csak a két korábbi policy-változás; mind a négy ingest/backend közös modul azonos |
| Eredeti forrás | **785 fájl változatlan, közös inode nélkül** | Nincs éles alkalmazásmódosítás; minden Python-forrás AST-je érvényes |

A V8 eredmény a tool evaluatorában futott, [megőrzött kompatibilitási harness](v8_harness.js) segítségével. ESM import/export eltávolítás, JSON-fixture befecskendezés, szinkron test/assert adapter és kizárólag JSON wire fixture-re használt structuredClone-adapter történt. **Ez nem Node, JSX, React, DOM vagy Vite build.** A megjelenítési teszteket frissítettük az új elvárásokhoz, de nem futtattuk. A kanonikus frontendkapu továbbra is `node --test tests/*.test.mjs` és Vite-build az izolált runnerben.

[Környezeti korlátok](environment-limitations.json): a november 30-i, kizárólag olvasó `docker ps` kérés permission denied hibával leállt; node/nodejs nincs a PATH-on. Nem készült image vagy valódi DB/API-próba. A 13 korábban előkészített provenance PG-teszt továbbra sem futott; a 079-es migráció nem lett végrehajtva.

## Visszaállítás és folytatás

[Manifest](candidate-manifest.json), [patch](changes.patch): **812 jelölt fájl, 52 érintett fájl; kumulatív patch az eredeti 785 fájlos archívumhoz.** Korábbi patcheket nem szabad előtte alkalmazni. A helper ellenőrzi az archívum, a forráslista, az eredeti workspace-helper és a patch hashét, majd minden visszaállított forrást.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-balance-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-dev-next-balance
python3 -B verify_candidate.py --source /tmp/hc-energy-dev-next-balance --output /tmp/hc-energy-check-next-balance
```

Munkapéldány: `/tmp/hc-energy-dev06-balance-20261130`; visszaállítva és ellenőrizve: `/tmp/hc-energy-dev06-balance-restored-20261130`. Az ideiglenes példányok eldobhatók; a tartós csomagból újraépíthetők. Éles rollbacket ez a kör nem igényel.

A következő DEV-06 lépés a tartós közös határ és topológia konfigurációja, valamint a PV/P1 eredet és fizikai idő valódi összerendelése, reset/forráscsere határainak megőrzésével. Ezt követi a pillanatnyi közös mérési szerződés, a havi/éves közös periódus, az arányok UI-ja és külön tárolómodell. A jelenlegi arányszámítás tiszta modell, nem elkészült UI-funkció. A napi history új főoldali lekérésének cache- és terhelési viselkedése is átvételi feltétel.

DEV-03-ban hozzáférhető, kapacitás alapján átvett laborban candidate image-lock/build, tényleges PG/API/Node/React/build, migráció/vegyes verzió/rollback szükséges. DEV-08/09 kiadási és éles átvételi kapui továbbra is kötelezők; ez a csomag nem engedélyez élesítést.
