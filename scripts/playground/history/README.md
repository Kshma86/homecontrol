# Történeti bemenetből HC-döntés és virtuális végrehajtás

A [végrehajtott .159 csomag](../../../maintenance/installation-target-history-replay-159-20261215/README.md)
a visszaállított `hc_playground_20261215` klón egy rögzített `power_w` adatsorát olvassa.
A kijelölt extractor-kötéshez nincs ilyen történet, ezért az első elérhető általános
teljesítménysorozat a bemenet. Ez nem igazolja az eredeti készülék szabályozását.
Aktuális éles HC-szinkron nincs.

A `hc_policy.py` az immutable backend image `CombustionSafetyService._update_fan`
metódusának önálló, változatlan másolata. Forrásegyezését normalizált `ast.unparse`
SHA256-tal ellenőrzi a céloldali capture. **Csak a teljesítmény-hiszterézis komponens**
fut; a teljes égésbiztonsági szolgáltatás, engedélyezések, hő-/CO₂-bemenetek és fizikai
végrehajtók nincsenek bekapcsolva. A teljes HC vezérlési lánc átvétele nincs állítva.

Az `engine.py` az eredeti minták óráján értékel. Alap: a klónban visszaállított négy
fan-paraméter. Változat: a két teljesítményküszöb 1,25-szöröse, azonos megerősítési idővel.
Mindkét modell kezdetben OFF; nincs időablak előtti állapot-bemelegítés. A megerősítési
idő csak a megtartott mérési pontokon értékelhető, nem másodpercenkénti üzemi futás.

Legfeljebb hat óra és 120 valódi pont; idővödrönként az utolsó eredeti minta marad,
átlagolás vagy kitalált pont nélkül. Ez rövid köztes váltásokat elveszíthet. A `retained=true`
adat nem kapcsol modellt. Hiányos retained-metaadat csak jelölt történeti laborbemenet,
nem igazoltan friss élő mérés. Negatív teljesítmény érvénytelen. Legfeljebb 315 másodpercig
tartjuk a mintát ismertnek; hosszabb rés ismeretlen, és külön laborvédelmi OFF-ot okoz.
Ez az OFF nem a teljes HC szolgáltatás staleness-viselkedésének állítása.

A `run_history.py` két tényleges helyi MQTT-klienst használ: controller és virtuális
executor. A történeti üzenetből HC-döntés, abból külön `synthetic` reléparancs, tényleges
MQTT-eredmény és modellállapot születik. A minták ideje nem változik. Két saját gyermeknévtér,
`simulated=true`, `physical_execution=false`, `control_eligible=false`. A standard modellek
változatlanok, a két relé névleges modellje 60 W. Az ebből számolt Wh nem mért fogyasztás
vagy megtakarítás; a visszajátszott bemenetre a relé nem hat vissza.

A `verify_history.py` a teljes naplóláncból újraszámolja a döntéseket és az összehasonlítást,
ellenőrzi a minták idő/érték-egyezését és minden parancs egyszeri alkalmazását, MQTT-ACK-ját
és állapotát. A gyakorlat végén mindkét modell OFF, a takarító kikapcsolás nem történeti
állapotváltás. Megszakadt munka nem folytatható automatikusan.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/playground/history/test_engine.py
```

A capture és a célgéphez kötött launcher a verziózott csomagban található; tetszőleges
brokeren ne futtasd a MQTT-runnert. A launcher ugyanazt a controller-lockot használja,
mint a standard gyakorlat. A mentett eredmények, bemenetek és API-részértékek a célgépen
maradnak; nincs DB-írás, történeti intent/outbox/brokerállapot-replay vagy fizikai driver.
