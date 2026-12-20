# Pilot – backend-only javítókiadás

A kezdeti, éles kapcsolópróba 30 másodperces adatfrissességi résnél unknown
állapotban megszakadt. Az ON igazolt, az automatikus OFF nem futott le;
a konnektor kézzel OFF-ra került. A kétmodulos javítás laborban tesztelt,
még nem éles. Az első próba történeti naplóját nem írja át.

## Telepítés

Előbb a HC **Play → Karácsony → Második fényfüzér → Kézi kapcsolás → Kikapcsolás**
gombját használd. A telepítő a rögzített kézi OFF-ot, online állapotot és a
szándék utáni, legfeljebb 120 másodperces valódi, nem-retained OFF-ot ellenőrzi.
Ez csak az unknown867 karbantartási feloldása, nem parancsfrissesség-növelés:
parancsot továbbra is csak legfeljebb 30 másodperces állapot alapján küldhet.
Más aktív vagy rendezetlen vezérlés megállítja a telepítőt.

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/pilot-freshness-20261202/release.py deploy --accept-maintenance-window
```

A sudo innen jelszót kér, a saját szerverterminál szükséges. Friss teljes,
védett-envet ellenőrző preflight, mentés, majd kizárólag backend image-csere.
Kb. 1 perc megszakítás. Frontend, ingest, Growatt, napi timer és 15 további
konténer változatlan. Nincs DB-migráció, adatátírás, envváltozás vagy eszközparancs.
A korábbi unknown session megmarad, és új próba nem indul a telepítéstől.

## Ellenőrzés és visszaállítás

63 célzott image-teszt, 99 kritikus teszt, 30 helperteszt, 173 runtime-hash,
változatlan image-config/szülőrétegek és tényleges PG16/HTTP/SQL perces-kadencia
labor sikeres. A frontend változatlan, nincs új frontendbuild. Az új kód a
rövid frissességi rés alatt parancs nélkül vár, legfeljebb 90 másodperces
ismert ON mellett; a befejezési határ után legfeljebb 30 másodperces várás van.
Minden tényleges parancs előtt marad a friss állapot és tulajdon ellenőrzése.

Hiba esetén a helper a korábbi backend image visszaállítását kísérli meg,
a Compose utólagos módosítását megőrzi. Az eredeti session/események nem változnak.
Kézi rollback ugyanazzal a paranccsal, `deploy` helyett `rollback` actionnel.
A root-only végrehajtási állapot: `maintenance/pilot-freshness-20261202-state`.
Új fizikai kapcsolási próba és hosszabb üzemi megfigyelés még hátravan.
