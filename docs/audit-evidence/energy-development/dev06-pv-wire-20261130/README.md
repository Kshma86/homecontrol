# DEV-06 – HA Growatt JSON és Energy-adapter átmenet

2026-11-30, Codex. [PROD-LOG-017](../../../../HC_PRODUCT_READINESS_AUDIT.md#prod-log-017).

A poller korábban `Infinity`, `-inf`, `+NaN` vagy numerikus túlcsordulás esetén nem szabványos JSON-t küldhetett, amelyet az Energy-dekóder teljes csomagként elutasít. A javított producer kihagyja a nem véges értéket és hozzá tartozó metát; a többi mérés és a valódi nulla megmarad. Az `entity_count` a ténylegesen küldött metrikák száma. A nem szöveges egység/név/frissítési idő null lesz, a végső JSON-küldő pedig `allow_nan=False` ellenőrzéssel még MQTT-hívás előtt elutasítja az esetleg megmaradt nem véges értéket. Időzóna nélküli megfigyelési idő nem fogadható el.

**425 kiválasztott offline Python-teszt sikeres, 0 failure/error/skip**, a végleges visszaállításból. Az előző 400 mellett a Growatt-profil 18 meglévő és 7 új esete futott. A valódi producer, JSON-szerializáló és Energy-adapter közös szintetikus próbája igazolja a nulla, az egészséges számláló, a hiányzó hibás power és a hibás egység kezelését. A fizikai mérési idő továbbra is null, az eredet és a publisher-hitelesítés unknown; a régi HA-frissítési idő megmarad. [Tesztjelentés](checks-release/offline-test-summary.json), [Growatt-esetek](checks-release/growatt_producer_wire.log).

A teszt a valódi pollermodult importálja szintetikus környezettel és az importkori signal-regisztráció helyettesítésével. A HTTP/MQTT objektumok tesztobjektumok; nincs valódi HA-, broker- vagy eszközkapcsolat. A Python audit hook tiltja a socket connect/bind/DNS és gyermekfolyamat-indítást. A jelentésben a host `requests`/`paho-mqtt` verzió szerepel; ez nem candidate image-ellenőrzés.

**Telepítési adat a felhasználótól:** Growatt MOD 5000TL3-XH; akkumulátor jelenleg nincs. A logger/helyi interfész és HA-integráció továbbra is ismeretlen. A típus megadása nem igazol helyi protokollt, regisztertérképet, fizikai időt vagy közös mintavételt. Ezek és a DEV-03 PG/API/React/Node/build/kapacitás/restore kapui nyitottak.

**Három fájl változott:** poller, tesztje és a mintakontraktus dokumentációja. Az adapter/backend/frontend/DB forrása változatlan az előző jelölthöz képest; V8/Node/HTTP/React/build/PG nem futott újra. Az éles alkalmazás és konfiguráció változatlan. A 860 forráshash, mindkét staging-profil, a 8 modulmásolat, az eredeti 785 bemenet és a 13 korábbi csomag integritása ellenőrizve. [Integritás](final-integrity.json), [staging](staging-integrity.json).

Növekményes patch az [előző jelentésjavításra](../dev06-report-fix-20261130/README.md). A helper automatikusan visszaállítja és ellenőrzi a teljes szülőláncot, majd ezt a javítást. Kézzel nem kell a szülőpatcheket alkalmazni.

```bash
cd /srv/docker/homecontrol/docs/audit-evidence/energy-development/dev06-pv-wire-20261130
sha256sum --quiet -c SHA256SUMS
python3 -B restore_candidate.py --output /tmp/hc-energy-pv-next
python3 -B verify_candidate.py --source /tmp/hc-energy-pv-next --output /tmp/hc-energy-pv-next-checks
```

[Manifest](candidate-manifest.json), [patch](changes.patch). Végleges visszaállítás: `/tmp/hc-energy-pv-wire-release-20261130`.
