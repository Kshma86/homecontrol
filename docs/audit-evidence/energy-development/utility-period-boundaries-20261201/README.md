# Utility napváltási és elszámolási időhatár-ellenőrzés

A felhasználó kérte a Grott akadályának rögzítését és a többi munka folytatását. **DEV-10/Grott halasztott:** nincs rendelkezésre álló menedzselhető switch, ONT–BE550 közvetlen kábel, a szolgáltatói eszközhöz nincs adminjog, és a felhasználó azt kizárta. Meglévő alkalmas passzív capture-pont nincs igazolva. Az offline 31 teszt megmarad, valódi loggerazonosság/kompatibilitás továbbra sem igazolt, helyi loggerrekord 0. Az éles cloud/poller út marad. Pontos döntés és újranyitási feltétel: [grott-disposition.json](grott-disposition.json). Új hálózati vizsgálat vagy eszközátállítás ebben a körben nem történt.

## Elkészült önálló rész

Az éles backend **változatlan** `sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca` image-ével 12 új, kézzel számolható szintetikus időhatár-eset és 77 meglévő szaldó/history/óraeltérés-teszt sikeres: **89 egyedi teszt, 0 failure/error/skip**. A friss restore és a csomagolt runner ugyanezt a 89 esetet ismét igazolta; ez nem 178 külön teszt. A három érintett image-modul hash-e közvetlenül ellenőrzött, az új teszt nem termékkód-helyettesítést tesztel.

Új [tesztforrás](payload/infra/backend/tests/test_energy_monitor_periods.py): normál 24 órás nap, 23 és 25 órás óraátállítási nap, ismétlődő őszi helyi óra külön UTC-időpontjai, pontos éjfél, éjfélen átlógó intervallum levágása, helyi évváltás, szökőnap, PV-lefedettség hiánya, ténylegesen megfigyelt éjszakai nulla, túl nagy éjszakai adatrés és nyári UTC-lekérdezési időhatárok. Az energia-orákulum PV2/import1/export0,5 kWh tényleges UTC-óránként, ebből ház2,5 kWh/óra; nem a feldolgozó algoritmus másolata és nem valós termelési nap.

A pontos éjfél nem viszi át a tegnapi fogyasztást, a hiányzó PV-adat nem lesz nulla, a lefedett idő óraátállításkor 23/25 órához igazodik. A 77 meglévő eset az elszámolási fordulót, szökőnapot, számlálók/óraállások, időlefedettség és grafikonok korábbi védelmeit is ellenőrzi. Nem implementáltunk tarifát és nem feltételeztünk új elszámolási szabályt.

## Valós, csak olvasó időhatár-ellenőrzés

A jelenlegi konfigurációval retrospektíven újraszámoltuk a 2026-12-01-i helyi éjfél körüli tárolt adatot. Az ablak 23:54–00:10 Europe/Budapest: **95 P1-sor, ebből 35 éjfél előtt és 60 utána**, minden lekérdezett sor measured eredetjelölésű. Read-only DB-tranzakció explicit visszaellenőrzéssel, 7 s statement-timeout, P1-limit1001; nyers minták, mérősorozatszámok és credential nem kerültek ki.

A P1-szaldó az ismert **00:04:42,996611–00:09:52,951829** részintervallumra import0,020/export0,000/egyenleg−0,020 kWh, becsült/részleges jelöléssel. Ez nem a teljes első tíz perc vagy teljes nap fogyasztása. A közös monitor a lekérdezett két PV-pontból nem talál aktuális napi közös intervallumot: `insufficient_evidence`, házfogyasztás null. Ez helyes adatminőségi határ, nem feltételezett éjszakai nulla. [Valós időhatár-nyugta](real-midnight.json).

Ez **nem élőben felügyelt napváltás**: a becsült monitor mai konfigurációjával történő utólagos újraszámítás. Nem állítjuk, hogy a mai kiadás már akkor éles volt. Teljes nap-/elszámolási ciklus, jövőbeli UI-napváltás és fizikai PV-idő/eredet átvétele nyitott marad. EN-01/02 nincs lezárva, a szigorú fizikai site off marad.

## Forrás és reprodukció

A 867 fájlos átvett szülőre egy új tesztfájl került: 868 fájlos, hash-elt izolált jelölt. **Alkalmazáskód nem változott, élesítési csomag/build nem szükséges.** Az eredeti 785 forrás változatlan. Az izolált forrás új példányra visszaállt, mind a 868 hash egyezik, közös inode nincs. A Grott 876 fájlos külön jelöltjének kilenc offline forrását nem kevertük az éles alkalmazásjelöltbe.

```bash
python3 -B docs/audit-evidence/energy-development/utility-period-boundaries-20261201/restore.py   --parent /tmp/hc-energy-monitor-candidate-20261201   --destination /tmp/hc-utility-periods-restored-new
python3 -B docs/audit-evidence/energy-development/utility-period-boundaries-20261201/run_checks.py   calendar --source /tmp/hc-utility-periods-restored-new
python3 -B docs/audit-evidence/energy-development/utility-period-boundaries-20261201/run_checks.py   billing --source /tmp/hc-utility-periods-restored-new
```

A runner minden kiválasztott forráshash-t ellenőriz, konkrét helyi image-et használ `--pull never --network none` mellett, csak ideiglenes konténert indít, éles mount és szolgáltatás nélkül. A profilszámnak pontosan 12/77-nek kell lennie, skip nem fogadható el; minden futás új `/tmp` kimenetet kap. A szülő munkafa szükséges, a korábbi lezárt becsültmonitor-kiadásból állítható vissza a saját láncán. A `real_midnight_probe.py` és `preserve_probe.py` ops-nyugták fix scratch-kimenethez kötöttek; új élő vizsgálatot új munkatárba kell másolni, a lezárt csomag nem írható felül.

Az éles záróellenőrzésben négy konténer ID-ja változatlan, healthy/restart0; Compose-hash változatlan, a jelenlegi becsült API elérhető, a day/month/year szigorú mérleg disabled. Nincs DB-, app-, router-, logger-, MQTT-, firmware- vagy site-változás. A P1-sorok lekérdezése nem írt történetet. [Üzemi megőrzés](preservation.json).

Bizonyítékok: [12 új teszt](calendar-summary.json), [77 meglévő teszt](billing-summary.json), [visszaállított runner 12](calendar-restored-summary.json), [visszaállított runner 77](billing-restored-summary.json), [868 hash](source-manifest.json), [restore](restore-verification.json), [státusz](status.json). A következő önálló hardverfüggetlen tervtétel DEV-07/G01/G02 közös identitási és jogosultsági határ; a teljes nap-/elszámolási üzemi átvétel későbbi valós megfigyelés marad.
