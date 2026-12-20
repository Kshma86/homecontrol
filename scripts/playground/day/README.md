# Teljes napi HC-részpróba

A [végrehajtási csomag](../../../maintenance/installation-target-playground-day-159-20261216/README.md)
a december15-i mentés legutolsó teljes budapesti naptári napját használja. Az eredeti
13 klíma-releváns nyílászárót és a kötött elszívó `power` méréseit együtt kezeli.
A napi változat saját korlátai: legfeljebb24 óra,32 nyílászáró,4096 eredeti esemény,
1024 döntés és végrehajtónként240 parancs. Túllépéskor nincs ritkítás vagy részleges
sikernek nevezett eredmény. A korábbi hatórás motorok változatlanok.

Három párhuzamos policy-változat: mentett beállítások; azonnali ablakreakció
(0/0s);25%-kal magasabb fan ON/OFF teljesítményküszöbök, eredeti megerősítési időkkel.
Mindegyik saját fan- és klímamodellt kap: összesen6 ténylegesen MQTT-n vezérelt
Simulator. A mentett HC `_update_fan` és ClimateWindowGuard módszerek változatlanok;
csak a privát memóriabeli állapotuk és a két alternatíva konfigurációja különbözik.

Minden eredeti esemény megmarad. Egyazon időbélyeg eseményei egy csoportban hatnak;
a kezdeti seedek mind betöltődnek a mesterséges22°C/ON kérés előtt. A folyamatos
1s virtuális óra és a késleltetési állapot checkpointnál sem indul újra. Csak a nap
végén történik hatOFF takarítás, amely nem számít történeti állapotváltásnak.
A mintáknak külön csatornaazonosítójuk van; a forráshivatkozás kötött eszközből,
értékből és eredeti időből származik. A történeti MQTT-boríték nem válik friss méréssé.

Csak az igazoltan nyitott `primary` nyílászáró kaphat fan-kivételt. A többi nyitott
vagy ismeretlen nyílászáró továbbra is blokkol. Hiányzó kontaktsorozat ismeretlen
marad, nem hamis zárt esemény. Retained/hiányos metaadat és315s-nél régebbi vagy
negatív teljesítmény nem ad kivételt. A rádiókapcsolat online modellfeltétel;
nincs rádió-, szobahő-, energia- vagy teljes égésbiztonsági modell.

A native launcher csak a rögzített .159 gép/Docker-engine/profil alatt működik,
a megosztott controller-lockot használja. A helper ugyanabban a lo-only namespace-ben
fut, mint a korábbi MQTT-labor; nincs Docker-socket, DB-hitelesítő adat vagy fizikai út.
A visszajátszott input és a teljes napló céloldalon privát. A verifier újraszámolja
az összes döntést/statisztikát és ellenőrzi az egyszeri alkalmazást, ACK-t és pontos
modellállapotot. Újrahashelt hibás csatorna/állapot/hiányzó nyugta/döntés is elutasított.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/playground/day/test_daily.py
```

A UI: `http://127.0.0.1:18080/playground/day/`, a meglévő SSH-tunnelen.
Fix, hash-ellenőrzött napi adatkészlet; nem fogad tetszőleges dátumot, archívumot,
eszközt vagy fájlutat. Minden gombnyomás új ID és külön napló. Same-origin/token,
exact JSON,256B keret, tartós admission és azonos nonce esetén egyszeri indítás.
Reload nem indít munkát; folyamatvesztés után nincs automatikus replay/resume.
A korábbi128 admission/32 reset határ megmarad, a reset nem töröl bizonyítékot.
