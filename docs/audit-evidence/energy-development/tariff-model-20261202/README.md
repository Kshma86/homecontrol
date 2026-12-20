# EN-03 – konfigurált tarifa- és költségmodell alapja

2026-12-02, PROD-LOG-069. **Izolált fejlesztés, nincs élesítve vagy API/UI-ba kötve.**

A felhasználó jelenleg szaldóelszámolásban van, később bruttóra vált; mindkét mód előkészítését kérte. A tényleges szerződési díjak, váltási dátum és részletes szabályok még nincsenek megadva. Az itt szereplő példák szintetikus tesztadatok, nem szolgáltatói díjak vagy számlák. Nincs aktuális díj-/jogszabályállítás.

## Elkészült

Tiszta Python-modul, hálózat, DB, környezeti titkok, alkalmazásindítás és parancskiadás nélkül. Kizárólag explicit konfigurált díjakból és már előállított időszaki import/export kWh-adatokból számol. A kumulatív mérőállás, pillanatnyi W és P1 T1/T2 azonosító nem ilyen bemenet.

- `gross_interval`: az egyes időszakok importja és exportja külön díjazott. Több egymást követő tarifaintervallum támogatott, ha a kWh-minták határai illeszkednek hozzájuk. A tarifaváltáson átnyúló kWh-mintát nem osztja fel időarányosan.
- `net_period`: egy teljes, explicit elszámolási időszak import–export különbözetét árazza, egyetlen tarifával. Importtöbbletnél importdíj, exporttöbbletnél exportdíj alkalmazott. Több tarifa, T1/T2-nkénti nettósítás, sávos elszámolás és időszaki átvitel nincs implementálva: külön hiány-/nem támogatott jelzés, nincs teljes költség. Ez egyszerű matematikai modell, nem a teljes magyar szaldószerződés leképezése.
- Az árverzióhoz szerződésazonosító, pozitív revízió, fél-nyílt időszak, hárombetűs pénznem, kerekítési szabály és tizedesjegyszám tartozik. A visszaadott tarifahash és bemenethash az adott tartalmat azonosítja; a számítás nem módosít bemenetet vagy korábbi eredményt. **Ez még nem perzisztens, hozzáfűzött tarifatár**; az árverzió tárolása és szerveroldali kiválasztása a következő lépés.
- Explicit fix díj a teljes megadott időszakra; `0` ismert díj, `null` ismeretlen. Más díjak teljességét a konfiguráció külön állítja; ez nem szolgáltatói ellenőrzés. A fix díjat nem szorozza meg a minták számával, nincs automatikus havi/naparányosítás.
- Decimális sztringek és Decimal-aritmetika; bináris lebegőpontos árak nem elfogadottak. Kerekítés az összesítés után, explicit half-up/half-even szabállyal. A pontos, kerekítés előtti összegek is megmaradnak, mert a megjelenített részösszegek külön kerekítése eltérhet a végösszeg kerekítésétől. Negatív energia nem elfogadott; negatív ár explicit kezelhető.
- Ismeretlen ár, kWh vagy díj nem lesz nulla. Idő-/tarifalefedettségi résnél nincs teljes modellösszeg; a bruttó modell ismert intervallumainak részösszege külön mező. Hiányos nettó időszakból nincs részleges nettó költség. Üres adatsor sem ad hamis nulla összeget.
- Mért/becsült/ismeretlen bemeneti minőség; a címkét a hívó adja, a modul nem igazolja a fizikai mérést, frissességet vagy PV-időegyezést. `is_estimate=true`, `supplier_invoice=false`, `household_total_verified=false` minden eredménynél. A teljességi jelző csak a bevallott matematikai modell hatókörére vonatkozik. Gáz-/komfortmodell nincs.
- Szigorú mezők és típusok, pozitív időszak, explicit UTC-offset és UTC-normalizálás, átfedés/kettős elszámolás tiltása, dátumhatárok és DST kezelése. Legfeljebb 4096 tarifa és 50000 mérési intervallum; rendezés után lineáris tarifaillesztés.

## Ellenőrzés

**47 sikeres teszt, 0 hiba, 0 kihagyás**, új könyvtárba visszaállított, hash-ellenőrzött végleges payloadból: [eredmény](checks-final/result.json), [napló](checks-final/tests.log). Standard Python 3.10/unittest; a modul nem igényel új csomagot vagy szolgáltatást.

Kézzel számolt bruttó/nettó import-/exporttöbblet és nulla egyenleg, tarifaváltás és illeszkedés, hiányzó ár/adat/díj, átfedés, DST, tizedmásodperc, pontos kerekítés és negatív ár, hash/reprodukció/bemenetmegőrzés, szaldó→bruttó módváltás korábbi snapshot megőrzésével. Az előző 45 tesztes futás még a pontos kerekítés előtti kimeneti mezők és a két új regresszió hozzáadása előtt történt. A kezdeti tizedmásodperc-próba Python3.10 parsereltérést talált; a végleges parser 1–6 törtmásodpercet normalizál, hosszabb pontosságot elutasít.

```sh
python3 -B docs/audit-evidence/energy-development/tariff-model-20261202/restore.py --output /tmp/hc-tariff-new-copy
python3 -B docs/audit-evidence/energy-development/tariff-model-20261202/run_checks.py --payload /tmp/hc-tariff-new-copy --output /tmp/hc-tariff-new-checks
```

Mindkét célkönyvtár új legyen. A két payloadfájl hash-e a payload-manifest.json-ban, a teljes bizonyítéké SHA256SUMS-ban van. Az eredeti785forrás és az előző négy kiadási/átvételi csomag változatlan.

## Következő

Szerveroldali, időszakhoz kötött árverzió-tárolás és kiválasztás; a tényleges P1-lefedettséget és regiszterhatárokat őrző adapter; olvasó számítási API és külön becslési felület. A jelenlegi szaldós időszak és későbbi bruttós időszak külön snapshotot kap; a váltás dátuma és szerződési szabályai nélkül nincs automatikus átállítás vagy korábbi időszak újraárazása. Tényleges költséghez a felhasználó konfigurált díjai és további referenciaesetek szükségesek. Éles DB/szolgáltatás/Compose/UI nem változott, EN-03 teljes követelménye és EN-08 nincs lezárva.
