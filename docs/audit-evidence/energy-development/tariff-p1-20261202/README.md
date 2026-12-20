# EN-03 – P1 számlálóadatok a tarifa-/költségszámításhoz

2026-12-02, PROD-LOG-073. **Izolált fejlesztés, nincs élesítve vagy API/UI-ba kötve.** A korábbi kalkulátor/árverziótár öt payloadfájlja változatlan. Négy új payloadfájl: tiszta P1-adapter, read-only provider és tesztjeik.

## Működés és korlátok

- A valóban tárolt, egyazon időpontú import/export számlálópárok különbségét használja. A részleges, thinned soroknál a korábban látott számláló értékét nem frissíti új mérési időre; az utolsó két ténylegesen páros megfigyelés közötti különbség számolható. A köztes sparse sorok invalid/reset/kontextus bizonyítékai megmaradnak.
- Külön kezeli az OBIS vezető nullás mérőszövegeit. Megőrzi a nyers bizonyítékot, pontos Decimal-különbséget ad, nem módosítja a konfigurált díjak szigorúbb formátumát. Nem pillanatnyi W-ból vagy grafikonra időarányosan felosztott kWh-ból számol.
- Hiányzó/explicit null/hibás/negatív számláló, visszaesés/reset, unsupported contract, CRC, simulated/estimated origin, retained/replayed adat, forrás/mérő/proveniencia/konfiguráció/auth-kontextus váltása és recorder continuity break megszakítja a láncot. A thinned, ténylegesen kihagyott mező önmagában nem nullázás. A mezőérvénytelenítést viszont nem fedi el.
- Mindig receipt observation alapú **becslés**, nem fizikailag igazolt idő vagy kiadói azonosság. A source időt megőrzi: értelmezhetetlen/érvénytelen, több mint60s előresiető, több mint360s késő, vagy visszafelé ugró forrásidő határ/tiltás. A source-idő jelenlétének vagy előresietési módjának változása szintén határ. Régi, hiányzó provenance/idő csak ismeretlen eredetű receipt-becslésként használható, felismerhető mérőazonossággal; nem lesz hitelesített mérés.
- Full felvételhez60s, checkpoint/thinned heartbeathez360s maximális számlálópár-távolság. A két aktuális mód maximuma érvényes az átmenetre. Ugyanazon receipt-időpont két sora ebben az első változatban nem kerül összevonásra: kétértelmű végpontnak számít, a hozzá tartozó korábbi szakaszt is visszavonja. Ez konzervatív, lefedettséget csökkenthet. A további átlapoló/bizonyíthatóan azonos duplikátumok feloldása külön javítás lehet.
- Csak a teljesen megfigyelt szakaszok kapnak numerikus kWh-t. Az eleji/végi és köztes hiány külön, null értékű unknown intervallum. Nincs tarifahatár- vagy időhatár-interpoláció. Ha a tarifa egy számlálóintervallum belsejében változik, a kalkulátor jelzi az illeszkedési hiányt, nem találja ki az energia eloszlását. Hiányos nettó időszakból nincs részleges nettó költség.
- A bemenet source_revision SHA-ja az összes lekérdezett nyers mezőt, kizárt/invalid sorokat és időhatárt is magában foglalja. A számítás a tarifaváltozat hash-ével együtt reprodukálható, ha a bemeneti pillanatképet a későbbi eredménytár megőrzi. Ez a modul nem archiválja külön a teljes mérési snapshotot.
- A provider a meglévő `hc.utility_p1_sample_with_provenance` view-t olvassa, pontos forrás-topic/időfeltétellel, sorlimit+1 ellenőrzéssel; friss connection, REPEATABLE READ READ ONLY,3s timeout. Nincs fallback másik P1-forrásra, éles árverzió-tábla létrehozás/olvasás/írás, alkalmazásindítás vagy HTTP route.
- Nyers adatú első változat: legfeljebb7nap/40000P1sor. Túllépésnél explicit hiba, nem csonkolt teljes eredmény. **Éves szaldóidőszak olcsó, teljes feldolgozása még nincs kész**; ehhez határ-/lefedettségőrző aggregáció vagy külön ellenőrzött számlálóhatár-adatút szükséges. A tarifa-snapshot maga lehet hosszabb időszakú, a nyers provider korlátja ettől nem tűnik el.

## Ellenőrzés és élő próba

**117teszt/0hiba/0kihagyás** a végleges, hash alapján új/tmp példányra visszaállított9payloadfájlból. Ebből47kalkulátor+27árverziótár+35újP1adapter+8újprovider/PGpróba. [Eredmény](checks-final/result.json), [napló](checks-final/tests.log).

Valódi eldobhatóPG16, belső hálózat/tmpfs, nemownerwriter és különreader. A provider-fixture a valódi query által kiválasztott mezőket modellezi, JSON mezőjelenlétet és read-only tranzakciót ellenőrző SQL guarddal. Nem teljes termék-sidecar/ingest újrajátszás; a tényleges view kompatibilitását az alábbi élő, csak olvasó próba igazolja. A p1-fixture.sql kizárólag labor, nem migráció. A runner annak hash-ét is ellenőrzi. Rögzített fe4f64b1… backendtesztimage candidate-modulmounttal, nem új kiadási image-átvétel. Kapacitás előtte26GBelérhetőRAM/70GBtárhely. Labor eltávolítva, eredeti785forrás és négy éles alkalmazáskonténer a labor előtt/után egyezik. Hat korábbi bizonyítékcsomag és az öt átvett payloadhash sértetlen.

A [végleges csak olvasó éles próba](live-provider-final.json) a backend saját korlátozott DB-szerepkörével, alkalmazás/workerek importja nélkül, a jelölt modulokat kizárólag egy Python-folyamat memóriájába töltve futott. Nem írt konténerfájlt vagy tarifát; nem alkalmazta a jelölt migrációt. A backend ID/image/restart/StartedAt előtte/utána egyezik.

Egyórás mintában364sor/23páros megfigyelés/16használható szakasz/7ismeretlen szakasz; lefedettség2139,664208s (kb.35perc40s), a megfigyelt részekben0,387kWhimport és0,635kWhexport. Nem teljes óra vagy fizikai mérleg, nincs konfigurált tényleges díj és `model_total=null`. Egy számlálómegfigyelési rés és négy duplikált receipt-időpont megmaradt. Az eredmény szándékosan részleges.

A [kezdeti116tesztes futás](checks-restored/result.json) sikeres volt, de az első élő próba a vezető nullás OBIS-szövegeket nem fogadta el. Az összesített [mezőjelenlét-próba](live-shape.json) igazolta, hogy valóban vannak párok, tehát adapterformátum-hiba volt, nem adatnélküliség. A végleges parser és regresszió javítja ezt; a régi bizonyíték külön megmaradt. A végleges117teszt és élő próba már a javított sourcehash-ekkel futott.

```sh
python3 -B docs/audit-evidence/energy-development/tariff-p1-20261202/restore.py --output /tmp/hc-tariff-p1-new
python3 -B docs/audit-evidence/energy-development/tariff-p1-20261202/run_checks.py --payload /tmp/hc-tariff-p1-new --output /tmp/hc-tariff-p1-checks-new
```

A célkönyvtárak újak legyenek. A második parancshoz Docker és a rögzített helyi image-ek kellenek; éles DB/env/port nincs bekötve. A check_live.py külön, csak olvasó egyórás ellenőrzés, új kimeneti fájlt kér és tényleges tarifa nélkül nem közöl költséget. A teljes bizonyíték SHA256SUMS-szal lezárt.

## Következő

Szerveradapter és olvasó becslési API, külön tarifaverzió-editor/becslési felület, a teljes éves szaldóidőszakhoz hatékony és lefedettséget őrző bemenet. A tényleges szerződési díjak, pontos elszámolási időszak és bruttóváltási dátum továbbra is hiányoznak. Nincs éles route-regisztráció/migráció/image-csere vagy fizikai site-aktiválás. EN-03/EN-08 teljesen nincs lezárva, auth/Grott halasztott.
