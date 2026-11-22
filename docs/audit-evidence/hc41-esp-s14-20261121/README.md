# HC-41 – S14 előkészítés bizonyítékai, 2026-11-21

**Végleges éles átvétel kész, HC-41 lezárva a dokumentált vezérlőbusz/ESP
hatókörben, megtartott P1-kivétellel.** A `final-live-20261121T193632` mappa:
kilenc configfájl-egyezés,10 auth/ACL/retained eset,7 végponttól végpontig
MQTT-hálózati ellenőrzés, korrelált egyedi OFF-nyugta/utóállapot és sikeres
health/adatfolyam utóellenőrzés. A kezdeti TCP-only próba nem került a hét
sikeres hálózati eset közé. Egy engedélyezett OFF publish történt a már álló
pumpának; három, nem létező célra szánt publish-próbát a broker elutasított.
Fizikai terheléses STOP-próba nem történt.
[Lezárási jelentés](../../hc41-closure-20261121.md).

**20:26 CET: S14-feltöltés élőben igazolt.** A
`s14-live-20261121T192628/initial.json` friss, azonos boothoz tartozó S14/Nano
adatot és a valódi brokeroldali hitelesített CONNECT-et rögzíti. A `checks.json`
igazolja a HC/DB/MQTT health-et, a futó HC-kliensek visszakapcsolódását, a P1
kapcsolatot és a final előfeltételeinek teljesülését. Final nincs alkalmazva,
fizikai STOP-próba és vezérlőüzenet nem volt.

**Utókövetés: stage alkalmazva a felhasználó által,20:19 CET.**
A `stage-live-20261121/state.json` igazolja a kilenc brokerfájl egyezését,
a futó brokert és a HC/ESP/Nano visszakapcsolódását. A `connect-only.json`
három élő CONNECT/DISCONNECT próbát rögzít: helyes jelszó0, hibás jelszó5,
legacy névtelen0 CONNACK. Nincs feliratkozás vagy publikálás.
Az S14 még nincs feltöltve; a lenti előkészítési állapot történeti.

**Forrás és feltölthető privát csomag kész; élesítés és audit-lezárás még nincs.**

- `host-tests.log`:154 sikeres firmware-viselkedési ellenőrzés.
- `migration-tests-final.log`:32 sikeres Python-teszt a végleges telepítőkóddal.
  A korábbi `migration-tests.log` a csomag lezárásakor rögzített kör; a két
  futás nem adódik össze a közölt tesztszámban.
- `esp-build.log`: sikeres ESP32-célfordítás; a provisionált, valódi jelszóval
  kitöltött privát sketchből készült, nem az üres jelszavú fejlesztői forrásból.
- `broker-lab/broker.json`:24 sikeres ellenőrzés egyetlen hálózat nélküli,
  szintetikus hitelesítést használó Mosquitto-konténerben.
- `live/unchanged.json`: a hat eredeti brokerfájl változatlanságának összevetése.
- `live-after-power/live-state.json`: a bekapcsolt ESP friss Nano-állapota,
  új ESP-boot és tényleges `192.168.1.179` legacy-kapcsolat. Az S14 még nem fut.
- `summary.json` és `source-sha256.json`: titokmentes összesítés és forráshash-ek.

A laborteszt STOP-üzenete kizárólag a tesztbrokerig és a tesztfeliratkozóig jutott.
Éles vezérlőparancs, brokerrestart, firmware-feltöltés és fizikai STOP-próba nem volt.
A célzott titkosított provisioning-mentés33 fájlja tényleges visszafejtés után
hash szerint egyezett. A csomag és a bináris jelszót tartalmaz, itt nincs közzétéve.

A `sudo -n` hitelesítés jelszót kért; ez nem automatikus jóváhagyási elutasítás.
Az éles alkalmazás helyi sudo-futtatással végezhető el a
[runbook](../../hc41-esp-s14-deployment.md) szerint.
A P1 névtelen, leválasztott mérési kivétele korábbi felhasználói kérés szerint
megmarad; a teljes audit-lezárásnál külön értékelendő.

