# Az előrejelzés első, csak olvasó visszatesztje – 2026-12-03

Az éles modell változatlan kódjának három múltbeli indulását rekonstruáltuk,
indulásonként az azt megelőző72lezárt UTC-óra adataiból. A három24órás
értékelési időszak nem fed át: november30.11:00–december3.11:00CET.
Adatpillanat: 2026-12-03T10:39:01.177727+00:00.

| Csatorna | Illeszthető óra /72 | Átlagos abszolút eltérés (kWh/óra) | RMSE (kWh/óra) | Előrejelzett / megfigyelt összeg (kWh) |
|---|---:|---:|---:|---:|
| Hálózati vételezés | 72 | 0.178 | 0.286 | 51.929 / 50.502 |
| Hálózati visszatáplálás | 72 | 0.181 | 0.536 | 5.947 / 17.316 |
| Growatt-termelés | 71 | 0.244 | 0.657 | 11.888 / 27.383 |
| Becsült házfogyasztás | 71 | 0.149 | 0.245 | 57.598 / 60.338 |

A termelés és az abból származtatott házfogyasztás egy órája90%alatti
megfigyelési lefedettség miatt kimaradt. A fenti összegek csak az adott
csatorna egymáshoz illesztett óráira vonatkoznak. Nem hasonlíthatóak
feltétel nélkül eltérő óraszámú csatornák összegei. A „complete” státusz
minden célórára legalább90%-os megfigyelési lefedettséget jelent, nem
100%-os fizikai időhitelesítést. Nincs hiánypótló nulla vagy felskálázás.

## Következtetés és korlát

A modell ezen a rövid időszakon a termelést és visszatáplálást jelentősen
alábecsülte. Az aktuális háromnapos, azonos UTC-órák mediánját használó
modell pontossága további munkát igényel. A termelési hiba okát ez az
elemzés nem azonosítja; nem bizonyít sem időjárási okot, sem hardverhibát.
A jövőben történő modellváltozásokat ugyanezen rögzített adaton és későbbi,
előre rögzített előrejelzéseken is össze kell hasonlítani.

Ez retrospektív rekonstrukció a mostani kóddal és mostani leltárbeállítással.
Nem állítjuk, hogy ezeket az előrejelzéseket akkor valóban kiadtuk, vagy
hogy az akkori DB-commit/láthatóság és konfiguráció visszaállítható. A
lekérdezések felső fogadási időkorlátja minden tanítási induláshoz külön
rögzített; mai órás aggregátumot nem szeleteltünk vissza tanítási adatnak.
Pufferelt fogadás után később DB-be írt minták történeti elérhetősége nem
igazolt. Fizikai mérési pontosság, oksági megtakarítás és prospektív
validáció nincs igazolva. A PV felhős fogadási időt, a ház származtatott
becslést használ. Az órás bizonytalansági sáv találati aránya empirikus,
nem kalibrált megbízhatóság; nullás éjszakai órák is szerepelnek benne.

## Biztonság és reprodukció

38új számítási/adatolvasási teszt és10meglévő előrejelző-regresszió sikeres,
hálózat nélküli korlátozott konténerben, az éles backend image-en. A próba
READ ONLY/REPEATABLE READ,hc_app pillanatképben36lekérdezést futtatott,
3s SQL-timeouttal/40000sorlimittel, kb.5,64s alatt.175runtime-forráshash,
mind16konténer ésCompose megőrzése igazolt;785eredeti fájl és három lezárt
szülőcsomag változatlan. Az adatbázisba nem írtunk, alkalmazást nem
indítottunk újra, PC/eszközparancs/új időzítő nincs.

Az első kiértékelésből rögzített dataset.json és live-report.json változatlan.
replay.py hálózat és SQL nélkül, azonos modellből byte-szinten azonos
JSON-értékeket reprodukál; replay-result.json igazolja. A run.py újabb
futtatáshoz külön --output könyvtárat igényel, meglévő eredményt nem ír
felül. A mostani backend image-hez és lezárt forrásmanifesthez kötött.

```bash
python3 -B docs/audit-evidence/energy-development/forecast-backtest-20261203/run.py --output /tmp/hc-forecast-backtest-new
```

A run.py Docker-hozzáférést igényel; sudo/DB-admin jog nem kell. Nem telepít
új funkciót az alkalmazásba. Modellcsere és UI-integráció külön következő
lépés. A jelenlegi általános Energiatervező továbbra kizárólag számítás.
