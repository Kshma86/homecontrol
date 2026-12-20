Ez a helyi diagnosztikai eszköz a telepítés állapotát gyűjti össze. Nem ad
szervizhozzáférést, és nem továbbítja a csomagot. Futtatásához a helyi Docker
socket olvasásához szükséges meglévő hozzáférés kell.

```bash
mkdir -m 700 /tmp/hc-support-private
python3 scripts/support_bundle/collect.py --output /tmp/hc-support-private/support.tar.gz
```

A célkönyvtárnak a futtató felhasználó tulajdonában kell lennie, csoport/egyéb
jogok nélkül. A kimenet kizárólag új, 0600 fájl lehet. Meglévő fájl és symlink
felülírása tiltott. A csomag két szabályos tagja: manifest.json és report.json;
a manifest a jelentés hosszát és SHA-256 hashét, valamint a gyűjtő hashét rögzíti.
Ez integritási ellenőrzés, nem digitális aláírás vagy titkosítás. Átadás előtt
a tulajdonos nézze át a jelentést; image-azonosítókat és időbélyegeket tartalmaz.
A csomag törlése a tulajdonos döntése, automatikus megőrzési feladat nem indul.

Kizárólag az ebben a kiadásban rögzített 16 szolgáltatás image-digestje,
futási/health állapota, indulási ideje és újraindulásszáma, négy backup systemd
unit kiválasztott állapotmezői, a /health HTTP-kódja, valamint legfeljebb húsz
mentési munka típus-/állapot-/idő-/exit mezője kerül bele. Dockerhez a helyi
Unix socket rögzített; DOCKER_* környezeti felülbírálások nem érvényesülnek.
HTTP-hez csak 127.0.0.1 két rögzített útvonala használható, proxy és átirányítás
nélkül. API-törzs legfeljebb 1 MiB. Ismeretlen mezők kimaradnak; az ismert
mezők is csak ellenőrzött enumként, számként, digestként vagy időpontként
kerülnek át. Ismeretlen/hiányzó érték null; ebből nem következik jó állapot.

Nem gyűjt nyers logot, konfigurációt, környezeti értékeket, címkéket, mountokat,
Docker-health kimenetet, mérési értéket, eszköznevet, topicot, IP-t, elérési
utat, run UUID-t, principal adatot vagy szabad szöveges hibaüzenetet. Nincs
DB-kapcsolat, eszközparancs, backup-indítás, service-reset vagy konténerindítás.
Ez minimális diagnosztika: részletes hibakereséshez külön, célzott helyi vizsgálat
kellhet. Más telepítési szolgáltatáslista külön felülvizsgált verziót igényel.

Az available a lekérdezés elérhetőségét jelzi. A collection_complete minden
forrás sikeres lekérdezését jelenti, nem a rendszer hibátlanságát. Például egy
failed mentés vagy HTTP503 sikeresen gyűjtött hibajelzés. A /health nem önálló
worker-/readiness-bizonyíték. A systemd Result=success és exit75 együtt sem
bizonyít sikeres heti archívumot; a kézi munka nem igazol timeres átvételt.
A program exit0-t ad teljes, exit2-t részleges gyűjtésnél; kimeneti hiba exit1.

Ellenőrzés:

```bash
python3 -m unittest discover -s scripts/support_bundle -p 'test_*.py' -v
```

16 teszt: titok-canaryk ismert/ismeretlen mezőkben és hibaszövegben,
típusellenőrzés, nanomásodperces Docker-időbélyeg Python3.10-en, UUID/path
kihagyása, húsz job és 1MiB korlát, rögzített források, részleges gyűjtés,
Docker-környezet leválasztása, csomagtagok/hash/jogok, felülírás/symlink tiltás,
privát célkönyvtár, ismeretlen URL tiltás és valódi loopback HTTP-átirányítás.
Az utóbbihoz a tesztfuttató helyi TCP socket-hozzáférést igényel.
