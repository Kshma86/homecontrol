# Energiatervező – kiadás előtti, csak olvasó ellenőrzés

A lezárt kiadási helper saját `preflight --structure-only` parancsa sikeresen
ellenőrizte a futó alapot, a jelölt image-eket, a megőrzött forráshasheket,
a Utility működését és az új séma hiányát. `preflight.json`.

Ez **nem teljes root preflight**: a védett env feloldása hátravan, ezért
`release_ready=false`, `can_deploy_now=false`. Egy futó Nyestriasztó-munkamenet
is blokkolta a karbantartást; tervezett vége 2026-12-02 22:30:43 CET
(`active-control.json`). Az élesítő frissen ellenőriz és aktív vezérlésnél megáll.
A meglévő programot nem állítottuk le.

A két kiadási image és a forráscsomag kész. A `release.py deploy
--accept-maintenance-window` a teljes ellenőrzést írás előtt végzi el.
A sudo innen jelszót kér, ezért a szerver saját termináljából futtatandó.
Nincs előzetes éles módosítás, MQTT-parancs vagy pilotindítás.

A 51 új backend-, 99 kritikus, 675 frontend- és 21 helperteszt, a tényleges
PG16/HTTP/SQL/1440–390px labor, valamint a megőrzött 785 eredeti forrás
bizonyítéka a lezárt fejlesztési és kiadási csomagban van. A laborpublikáló
szintetikus SQL-driver, nem valódi eszközkapcsolás.

Az időzített P1-napi service legutóbbi natív futása sikeres, a timer aktív.
A december 2-i új lezárt nap mentése még későbbi megfigyelés.
