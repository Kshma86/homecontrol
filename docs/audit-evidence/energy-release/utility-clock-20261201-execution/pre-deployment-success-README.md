# Utility óraeltérés javítás – végrehajtási állapot, 2026-12-01

A javítás elkészült, a kiadási image-eken 221 backendteszt, a frontenden 564 teszt/build és 8 helperteszt sikeres. A 60 valódi P1-mintás összehasonlításban a korábban üres szaldó/fázis/P1-görbe számol, a nyers minták mentése vagy átírása nélkül. 861 fájlos jelölt külön új restore-ban ellenőrzött; az eredeti 785 forrás változatlan.

**A javítás még nem éles.** Az agent a felhasználó „javítsd ki ezt a hibát” kérése szerinti célzott deployt indította volna, de a sudo `a password is required` hibával, exit=1 eredménnyel megállt. A helper nem indult el, production módosítás nincs. Ez szerveroldali sudo-hitelesítési akadály, nem automatikus engedélyezési felülvizsgálati elutasítás.

A [kiadási csomag](../utility-clock-20261201/README.md) teljes, védett env-et feloldó root preflightja még nem futott. A már kért javítást ez az egy parancs indítja a szerver saját termináljában, friss teljes preflight/nyugalom/mentés és szemantikai átvétel mellett:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/utility-clock-20261201/release.py deploy --accept-maintenance-window
```

A végső JSON-kimenetet kell visszaadni; a jelszót csak a saját terminálba írd. Backend/frontend megszakítás kb. 1–2 perc lehet, rollback hosszabbíthatja; az ingestet és adatbázist nem módosítja. A site-funkciók off maradnak. A host NTP-szinkronját ez a kiadás nem módosítja; külön rendezendő. A fizikai házmérleg továbbra is operátori konfigurációra és PV-idő/eredet bizonyítékra vár.
