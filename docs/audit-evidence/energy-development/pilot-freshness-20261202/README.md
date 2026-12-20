# Pilot – friss állapotra várás javítása

Valódi próba: entity867, felhasználó által bedugott lámpa, kb. 1 W MQTT-teljesítmény.
ON és újabb állapot igazolt, majd 31 másodperccel később unknown. A konnektor
kézzel OFF-ra került; a 15 perces automatikus befejezés nem történt meg.
`incident.json`. Ez nem sikeres fizikai végigfutás, és nem igazolt megtakarítás.

A két módosított modul külön jelöltben van. A 30 másodperces parancsfrissesség
nem változik. Csak egy már visszaigazolt running futás várhat ismert ON,
egyező entity, kézi override nélküli, 31–90 másodperces megfigyelés mellett,
parancs nélkül. Érvénytelen/offline/retained/hiányzó vagy túl régi állapot nem
válik elfogadottá. Friss adat után a futás folytatható; a befejezési határ után
legfeljebb 30 másodperc a friss OFF-parancsra várás. Ezután unknown/kezelő kell.
A start/stop visszaigazolási timeout és bizonytalan publikálás retry-tiltása marad.
Új kézi beavatkozás átveszi a vezérlést.

63 image-teszt (51 korábbi + 12 regresszió), 99 kritikus Utility/P1-teszt és
30 kiadási helperteszt sikeres. A tényleges PG16/HTTP/SQL laborban percenként
érkező jelentések és 5 másodperces workertick mellett a teljes futás megmarad;
a végén elavult adatból nincs parancs, új adatnál +20 másodperckor OFF,
majd visszajelzés és eredeti kézi OFF visszaállítása. 28 esemény, 6 szintetikus
publikálás, nulla MQTT/éles kapcsolás. A bizonytalan küldés és kézi takeover is
újra ellenőrzött. Ez nem új fizikai próba.

Teljes forrás visszaállítása új célba: `python3 -B restore.py /tmp/hc-pilot-review-new`.
A lezárt szülő 173/245 forrását másolja, két modult módosít és minden backendhasht
ellenőriz. Az eredeti 785 forrás és korábbi hashpecsétek változatlanok.

A külön backend-only kiadási csomag: `energy-release/pilot-freshness-20261202`.
Még nincs élesítve. Előbb a Play/Karácsony/Második fényfüzér/Kézi kapcsolás/
Kikapcsolás gombbal rögzített kézi OFF és valódi OFF-visszajelzés kell;
a puszta fizikai OFF nem oldja fel a megszakadt pilot telepítési blokkolását.
