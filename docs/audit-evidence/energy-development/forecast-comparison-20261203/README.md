# Előrejelző módszerek összehasonlítása és előre rögzített próba –2026-12-03

Négy rögzített helyi módszert hasonlítunk össze azonos adatokon: jelenlegi
medián, számtani átlag, legutóbbi érvényes azonos UTC-óra, időben súlyozott
átlag(legkorábbi1,majd2,legfrissebb3súly). Utólagos szorzó vagy napválasztás
nincs; a legutóbbi módszer adatkimaradásnál legutóbbi érvényes órát jelent,
nem kötelezően az előző naptári napot. Hiány/frissesség/90%lefedettség és
24órás horizont az eredeti modellből megmarad. Nincs időjárási adat vagy
tényleges fizikai pontossági/oksági megtakarítási igazolás.

## Rögzített korábbi adatok

Az eredeti72nem átfedő célórás visszateszt változatlan. Minden jelölt
pontosan ugyanazon baseline-párokon szerepel; PV/ház71óra, grid72óra.
Napokra bontott és aktívóra-diagnosztika is megmarad a JSON-ban. Aktív
diagnosztikai óra: becslés vagy megfigyelés>0,05kWh; nem a teljes pontszám
helyettesítése és nem napfény-azonosítás.

| Módszer | Vételezés MAE | Visszatáplálás MAE | Termelés MAE | Ház MAE |
|---|---:|---:|---:|---:|
| Jelenlegi medián | 0.1781 | 0.1815 | 0.2443 | 0.1485 |
| Háromnapos átlag | 0.1877 | 0.1744 | 0.2346 | 0.1579 |
| Előző nap azonos órája | 0.1799 | 0.1985 | 0.2539 | 0.1747 |
| Időben súlyozott átlag(1:2:3) | 0.1705 | 0.1850 | 0.2413 | 0.1469 |

Egység:kWh/óra. Az átlag PV/export összesített eltérését kismértékben
csökkenti, import/ház eltérését növeli. A súlyozott átlag import/ház esetén
javít, exportnál ront. Nincs egyértelmű általános nyertes; különböző napokon
ellentétes eltérések vannak. Három utólag látott nap nem előre regisztrált
független holdout, modellcserét ebből nem vezettünk le. A reported
recommended_production_method=null/automatic_model_selection=false.

## Első előre rögzített összehasonlítás

Rögzítés:2026-12-03T18:37:18.259953+00:00.
Első teljes jövőbeli célóra:2026-12-03.20:00–21:00CET.
Utolsó célóra:2026-12-04.18:00–19:00CET; összesen23óra.
Mind a négy módszer mind a négy csatornára24becslést készített, de a már
elkezdődött óra ki van zárva az összevetésből.60smentési biztonsági időt
is kihagyunk; a host a mentést a célkezdés előtt külön visszaellenőrizte.
A jövőbeli becslések és a tanítási adatok együttes hash-e:
85f3172c2f79cd960811d9a525f1eb56a482630690e6ec53c81dc1f16797b032.

A fájl teljes JSON-ként,fsync és atomi no-replace kötéssel készült; újabb
futtatás a korábbi eredményt nem írhatja felül. Ez helyi audit-rögzítés,
nem külső időbélyegzés vagy adminisztrátori módosítással szembeni védelem.
A jelentés képzése külön Python-folyamat memóriájában történt az aktuális
ForecastProviderből, nem az alkalmazás cache-ében lévő válasz archiválása.
Az éles modell és cache változatlan. Lejárt vagy késve mentett rekord
elutasítva; a későbbi pontozó újraszámolja a hash-eket és az összes jelöltet.
Csak a mentéskor teljes egészében jövőbeli célórákat és később legalább90%
lefedettségű megfigyeléseket párosít. Hiány nem0, le nem zárt órából nem
készül hibapontszám.

Az első ellenőrző offline replay minden jövőbeli célórát pendingként kezel,
nincs még prospektív hibaérték vagy nyertes. Valódi következő napi ellenőrzés
december4.19:00CETután végezhető. Többnapos pontossági megfigyelés nyitott.

## Ellenőrzés és megőrzés

61teszt(27baseline+11readonlycollector+20összevetés/prospektív+3fájl),0hiba/skip,
valódi jelenlegi backendimage-en,hálózat nélkül. A kezdeti kézi súlyozott
tesztösszeg35/6helyett helyesen32/6; továbbá a hostlauncher útvonalát csak
main()-ben oldjuk fel, hogy a konténeres atomi fájlteszt importálhassa.
Két kezdeti tesztlog megmaradt; a végső teljes futás sikeres. Teljes offline
replay az összevetést és a mentés hash-ét egyezteti; minden jövőbeli eredmény
továbbra pending, nem mesterségesen nullahibás.

Valódi hc_app/REPEATABLE READ READ ONLY snapshot:9lekérdezés,3sSQL-timeout,
40000sor/querylimit, kb.1,62s adatolvasás.176runtime-hash, mind16konténer és
Compose megőrzése igazolt;785eredeti fájl és három lezárt szülő változatlan.
Nincs DB-írás, alkalmazás-újraindítás, image-/modellcsere, időzítő vagy
eszközparancs. Automatikus további gyűjtés nincs engedélyezve.

## Reprodukció és következő ellenőrzés

Új pillanatkép másik könyvtárba(az eredeti eredmények nem írhatók felül):

```bash
python3 -B docs/audit-evidence/energy-development/forecast-comparison-20261203/run.py --output /tmp/hc-forecast-review-20261204
```

A hostlauncher Docker-hozzáférést igényel, DB-admin/sudo nem szükséges.
A jelenlegi power-observation backendimage-hez és lezárt forrásmanifesthez
kötött. Újabb éles backend esetén a kódleltárhoz új ellenőrzés szükséges.
A review.py SQL/hálózat nélkül pontozza az eredeti rekordot és egy későbbi
capture-evidence.json72órás történetét. Ugyanebben a verziózott környezetben:

```bash
docker run --rm --pull never --network none --read-only --user 1000:1000 --memory 256m --cpus 1 --pids-limit 64 --cap-drop ALL --security-opt no-new-privileges --env PYTHONPATH=/app:/kit --mount type=bind,src=/srv/docker/homecontrol/docs/audit-evidence/energy-development/forecast-comparison-20261203,dst=/kit,readonly --mount type=bind,src=/tmp/hc-forecast-review-20261204,dst=/next,readonly --entrypoint python sha256:0e00ba87df031812731a8b26121b1643f31e6175ba7082d0dc96cea93bfc0c65 -B /kit/review.py --record /kit/first-prospective-record.json --evidence /next/capture-evidence.json
```

A későbbi megfigyelési ablakon kívül eső/hiányos órák kizártak maradnak;
a pontozó nem ír új adatbázisrekordot és nem választ automatikusan modellt.
