# EN-03 – napi bizonyítéktár és hosszú nettó elszámolási időszak

2026-12-02, PROD-LOG-074. **Izolált fejlesztés, nincs élesítve.** A korábbi kilenc payloadfájl változatlan. Öt új fájl: napi összesítő/éves összeállító, collector/tároló, tesztjeik és telepítetlen SQL.

## Adatút

A napi gyűjtő egy UTC-napot és360s előzményt olvas, a korábbi szigorú P1-adapterrel. Ez megtartja az éjfélen átnyúló számlálóélt, de nem osztja el időarányosan az energiát. Egy él tulajdonosa a végpontjának napja: bucket_start < end <= bucket_end. A nap elején átnyúló él külön marad, nem olvad össze a teljes nappal. A másodlagos adat nem módosítja a P1-forrássorokat vagy provenance-t.

A szomszédos élek csak azonos kontextus és egyező végponti import/export számlálók mellett tömörödnek. Az összeg mellett az eredeti kezdő/záró számláló és időpont, kontextus-SHA, nyers bemenet SHA, sor- és hibaszám megmarad. A hiányok nem tömörödnek el. A tárolt dokumentum minden olvasáskor újravizsgált, beleértve a pontos számlálókülönbséget és tartalomhash-t.

Új `hc.energy_tariff_p1_day` tábla: (source_id,bucket_start,artifact_sha256) elsődleges kulcs, teljes dokumentum és DB-időpont. Azonos tartalom idempotens, párhuzamos ismétlés sem duplikál; későn javított napi adat új hash-sel új rekord. UPDATE/DELETE/TRUNCATE triggerrel tiltott, PUBLIC jog visszavont; explicit nemowner SELECT/INSERT grant szükséges. A SQL részleges shape/metadata ellenőrzés, nem teljes üzleti validálás vagy DB-oldali hash-képzés; ezeket a modul végzi. DB-kiesést/commit-hibát nem rejt el, kapcsolatlezárás garantált.

Az időszakmanifest konkrét napi hash-eket rögzít; nincs automatikus legfrissebb változatválasztás. A null nap explicit hiány. Hiányzó rögzített hash hiba, nem helyettesítés egy másik napi verzióval. A régi manifest egy új napi változat után is ugyanazt a bemenetet azonosítja. A manifest tárolása és eredményhez kötése későbbi szerver/API feladat; itt nincs automatikus manifest-/eredménytár.

Az éves olvasó legfeljebb367 pontos napi kulcsot kér le a napi tárból, **nyers P1-történet lekérdezése nélkül**. A napokat végponti számláló- és kontextusegyezéssel kapcsolja össze. Ellentmondó érintkező bizonyítékoknál mindkét szakaszt kizárja; átfedés hibát ad. A teljes időszakon túlnyúló élt nem vágja vagy prorátázza: kizárja, a rés ismeretlen. Az ismeretlen napok/időrészek null-intervallumként jutnak a tarifakalkulátorba, ezért hiányos nettó évből nincs teljes költség.

## Korlátok és éles állapot

- Ez a hosszú időszakú út **egytarifás net_period** számításra készült, a korábbi modell korlátaival. Hosszú bruttó/idősávos árazás itt explicit nem támogatott: a tömörített szakasz belsejére nem találjuk ki a kWh eloszlását. A korábbi, illeszkedő nyers intervallumokkal működő rövid bruttó adatút változatlan.
- Max366napnyi explicit időszak, legfeljebb367UTCbucket, napi40000nyerssor és512szakasz, legfeljebb250kB tárolt napi dokumentum; az éves összeállított bemenet legfeljebb49000intervallum. Túllépés hiba, nem csonkolt teljes eredmény. Napi gyűjtő read-onlyrepeatable-read/3stimeout; artifact-írás/read tranzakció és timeout a modulban.
- Az első napi előállítás/backfill továbbra is nyers napi adatot olvas, naponta korlátozott egységekben. **Nincs ütemezett collector vagy automatikus éles backfill.** Az éves gyors olvasás már meglévő napi bizonyítékokra épít; ezek hiánya nem lesz automatikusan nulla fogyasztás.
- Minden numerikus eredmény receipt-alapú becslés. Nincs fizikailag igazolt idő vagy kiadói azonosság, szolgáltatói számla, tarifa-/eszközengedély vagy site-aktiválás. A napi tárba csak a későbbi megbízható szerver/materializer írhat; nincs kliens- vagy HTTP-bekötés.
- A tényleges szerződési díjak, pontos elszámolási határok és jövőbeli bruttóváltási dátum továbbra is hiányoznak. A teljes magyar szerződés, sávos/nettósítási szabályok és gáz-/komfortmodell nem kész.

## Ellenőrzés

**149teszt/0hiba/0kihagyás** a hash alapján külön/tmp példányra visszaállított14payloadfájlból:117korábbi+20újéves/tömörítési+12újtároló/PGpróba. [Eredmény](checks-restored/result.json), [napló](checks-restored/tests.log).

Valódi eldobhatóPG16, belsőhálózat/tmpfs, nemownerwriter ésreader. A [366napos laborpróba](checks-restored/annual-scale.json) szintetikus napi bizonyítékokat olvasott, a reader nyers P1-view SELECT-jogát a próba idejére visszavonva;366napi rekord/366eredményintervallum/0nyersP1sor. A helyi fixture olvasás/összeállítás időadata0,107s; ez nem éles teljesítménygarancia vagy éves backfill-teszt. Az éves dokumentumok előállítása itt fixture-insert, nem egy év nyers adatának újrajátszása.

Külön valódi collector-próba289darab300s-os checkpointból teljes napot készített,1tömörített szakaszra, veszteség nélkül; query→napi artifact store→pinnelt manifest→net kalkulátor együtt ellenőrzött. További próbák: éjfél/UTC-offset/szökőév, hiány és reset-határ, számláló/contextütközés napok között, időszakhash-pinning/javított napi verzió, átfedés, SQL-check, korrupció, read-onlyrole, owner-immutabilitás, párhuzamos idempotencia és valódi deferredCOMMIThiba/rollback/kapcsolatlezárás.

A labor a rögzített fe4f64b1… backend image Python/psycopg környezetében candidate-modulmounttal futott, nem új kiadási image-átvétel.26GBelérhetőRAM/70GBtárhely előtte; a labor eltávolítva. Eredeti785forrás, négyélesalkalmazáskonténer a labor előtt/után és hétkorábbibizonyítékcsomag hash-e változatlan.

## Csak olvasó éles napi próba

A [2026-12-01UTC nap ellenőrzése](live-day.json) a backend saját korlátozottDBszerepével történt. A jelöltmodulok csak egy Python-folyamat memóriájában voltak, app/workerek nélkül.8587sorból25tömörített szakasz; az időszak összeállításában51ismert/ismeretlenintervallum,11191,742344s (kb.3óra6perc) ismert receipt-lefedettség. Megfigyelt részekben2,21kWhimport és1,636kWhexport, nem teljesnapiösszegek.5kontextus/folytonosság-váltás,46számlálómegfigyelési rés és99duplikáltreceipt szigorúan megmaradt. Napi bizonyíték-hash készült a folyamatban, de éles artifact-táblát nem olvasott/írt, éves backfill nem történt, model_total=null. BackendID/image/restart/StartedAt előtte/utána egyezik.

A valós adat jelenleg nem ad teljes éves költséghez szükséges bizonyítékot. A konzervatív duplikátum-/párosítási szabályok is csökkentik a lefedettséget. Azonos duplikátumok bizonyított feloldása, illetve külön, megjelölt lazább becslés későbbi munka lehet; itt a teljes lefedettség jelentése nem lett fellazítva.

```sh
python3 -B docs/audit-evidence/energy-development/tariff-annual-20261202/restore.py --output /tmp/hc-tariff-annual-new
python3 -B docs/audit-evidence/energy-development/tariff-annual-20261202/run_checks.py --payload /tmp/hc-tariff-annual-new --output /tmp/hc-tariff-annual-checks-new
```

A két célkönyvtár új legyen. A második parancs Docker-hozzáférést és a rögzített helyi image-eket igényli, élesDB/env/port nincs bekötve. A check_live_day.py külön csak olvasó completedUTCday próbát futtat új kimeneti fájlra. A teljes csomag SHA256SUMS-szal lezárt.

Következő: a tarifa-/napi tár és manifest szerveroldali adaptere, ellenőrzött explicit nap-gyűjtési/backfill folyamat, olvasó becslési API és tarifaeditor/becslési felület. Külön kiadási migráció/preflight/rollback és éles engedélyezés még szükséges. EN-03/EN-08 teljes lezárása nincs, auth/Grott halasztott.
