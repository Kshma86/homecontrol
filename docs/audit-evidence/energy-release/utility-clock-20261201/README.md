# Utility P1 óraeltérés javítása – kiadás, 2026-12-01

A szaldó/fázisterhelés/P1-görbe hibájára készített kétimage-es javítás. A backend csak négy olvasómodulban változik; a frontend három meglévő komponensben jelzi az óraeltérést. Nincs adatbázis-migráció, adatátírás, ingest-újraindítás, site-aktiválás vagy hostóra-állítás.

A Utility legfeljebb 60 s pozitív mérő–fogadási eltérését fogadási időn alapuló becslésként kezeli; az eredeti mérőidők megmaradnak. A site és fizikai házmérleg időkapuja szigorú marad. A 60 s feletti, CRC-hibás, szimulált/becsült eredetű, retained/replayed és hibás időbélyegű minták továbbra is kizártak. A nyers időket nem helyettesítjük a tárolásban. Hosszabb óraszinkron-hibát ez a javítás nem fed el.

221 backendteszt a kiadási image-en, 564 frontendteszt/build, 60 valódi mintás izolált számítás és 8 helperteszt sikeres. A két image teljes konfigurációja és korábbi alaprétegei változatlanok. Négy backendforrás és mind a 76 frontendfájl image-hash-e ellenőrzött. A részletes [fejlesztési nyugta](../../energy-development/utility-clock-20261201/README.md) és `live-window-comparison.json` tartalmazza az előtte/utána eredményeket.

## Indítás

A felhasználó „javítsd ki ezt a hibát” kérése szerinti célzott javítás. A backend/frontend frissítés alatt rövid, kb. 1–2 perces felületi/backend megszakítás lehetséges, visszaállítás hosszabbíthatja. Az ingest tovább fut; éppen aktív vezérlési ciklusnál a helper nem kezd átállást. A védett Compose-env és root-only mentés miatt a futtatás root jogosultságot igényel.

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/utility-clock-20261201/release.py deploy --accept-maintenance-window
```

A parancs friss teljes preflightot és nyugalmi kaput futtat; ellenőrzi a csomagot, az aktuális két konténert, az image-ek konfigurációját, a feloldott env-et és a változatlan ingestet. Root-only Compose-mentés után kizárólag két image-mezőt ír át atomi cserével, és csak backend/frontend up történik no-deps/no-build/pull-never módban. Nincs DB-módosítás, ezért a mentés Compose-hatókörű.

Az átvételhez nem elég a HTTP200: valós napi szaldószám, pozitív fázislefedettség és legalább két minta, mindkét P1-irányban tényleges órás adat és három disabled site-API kell. Az éves szaldó külön elérhetőségét/okát a helper jelzi; hiányzó fordulónapi nyitóállást nem talál ki. Image/forrás/mount/runtime-beállítás és frontend-index ellenőrzés is fut. Hiba esetén a két régi image/Compose visszaállítását kísérli meg; konkurens Compose-szerkesztést nem ír felül.

Állapot/mentés: `maintenance/utility-clock-20261201-state`, root-only. Kézi rollback ugyanabban az elfogadott ablakban `release.py rollback --accept-maintenance-window`. A visszaállás a korábbi szigorú Utility-szűrést is visszahozza. Az első deploy nem ismételhető vakon; korábbi kísérletnél nyugta alapján kell folytatni.

A host NTP-szinkronját külön javítani kell: engedélyezett és aktív, de az előző ellenőrzéskor nem volt szinkronizált. Ebben a csomagban nincs host-/hálózat-/óra-konfigurációs művelet. A közös fizikai házmérleg továbbra is operátori konfigurációt és valódi PV-mérési idő/eredet bizonyítékot igényel.
