# Nyugalomra váró indító a már engedélyezett négyfunkciós kiadáshoz

2026-12-03. A legutóbbi user deploy a régi unknown867 pilot120sOFF-kapuján
állt meg; külön readonly ellenőrzésben az OFF203s volt. A frissítést a sudo
jelszó megadása UTÁN kell elküldeni. Erre külön lezárt,24tesztes indító készült:
[engedélyezettOFF-indító](../planning-completion-launch-20261203/README.md).

Időközben elindult a120-as Nyestriasztó normál ütemezett ciklusa, id1660,
2026-12-03 21:17:50–21:56:50CET tervezett idővel. Ezt nem állítjuk le és nem
módosítjuk. A várakozó indító alapból legfeljebb2700s-ig (45perc) figyeli a négy
normál vezérlési számlálót,15s-os, csak olvasó lekérdezésekkel. Más aktív pilot,
kötés/mode/manuálállapot változásánál vagy lekérdezési hibánál megáll.
Timeoutkor nem küld OFF-ot és nem telepít. Várakozás közben nincs adatírás,
HTTP-parancs vagy alkalmazás-újraindítás; waiting_for_idle állapotot ír ki.

Ha a normál vezérlések nyugalomban vannak, exec-eli a lezárt OFF-indítót.
Az külön megszerzi az EREDETI release.lock-ot, újra teljes preflightot végez,
ellenőrzi a pontos867-es disabled/manualOFF/unknown kötést, szükség esetén
az eredeti Play API-n egyetlenOFF-ot küld és friss visszajelzést vár.
Ezután az eredeti teljes quiet-kaput és a változatlan eredeti release.deploy
eljárást futtatja, mentéssel, migrációval, image-cserével és rollback-kísérlettel.
Nem változik a120sOFF-kapu, sem a kiadás két image-je/migrációja vagy manifestje.
Nem telepít elavult baseline-ra: az OFF-indító a várakozás után is mindent ellenőriz.

16izolált várakozóteszt +24OFF-indítóteszt sikeres. A várakozó csakolvasó
műveletre képes; kizárólag a már felhasználó által engedélyezett belső indítót
adja át. Nincs új eszköz vagy fizikai beavatkozás engedélyezése.

A szerver saját termináljában futtatandó egyetlen parancs:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/planning-completion-wait-20261203/deploy.py deploy --accept-maintenance-window
```

A jelszókérés után a terminál várakozó JSON-sorokat írhat. Hagyd futni a végső
JSON-ig; ne indítsd el mellette a régi deploy-t. A telepítéskor kb1–2perc backend/
frontendkiesés lehet. Az ingest és a napi gyűjtő tovább fut. A nyestriasztó
tervezett vége tájékoztatás, nem garantált indulási idő; az aktuális DB-állapot dönt.
A végső JSON a változatlan négyfunkciós kiadás nyugtája lesz, külön launch mezővel.
