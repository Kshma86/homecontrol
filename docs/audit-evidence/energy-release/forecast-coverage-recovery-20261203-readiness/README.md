# Helyreállított előrejelzési telepítő – readonly átvétel

A korábbi próbálkozásnál nincs futó program, az unknown867 rendezett kézi OFF-ja
blokkolt: a PostgreSQL ötjegyű törtmásodpercét a host Python 3.10.12 nem tudta
feldolgozni. A tényleges `2026-12-03T08:56:57.12045+01:00` ValueError; ugyanaz
hat jeggyel azonos időpontként érvényes. `diagnosis.json`.

A javított helper 38 tesztje sikeres. Saját lezárt `preflight --structure-only`
futásában mind az öt quiet számláló nulla, az éles alap/egészség/Utility/séma és
a változatlan két jelölt image egyezik. Nincs éles írás vagy eszközparancs.
A védett env feloldása hátravan, ezért release_ready/can_deploy_now false;
a root deploy ezt frissen végzi. `preflight.json`.

A régi Compose és két alkalmazáskonténer változatlan/healthy, új képek még nem
futnak. A teljes korábbi forrás/image/build/laborbizonyíték megmarad. A recovery
külön állapotkönyvtárból dolgozik, a régi mentéseket nem módosítja. Telepítés
után független API/UI-ellenőrzés szükséges, fizikai pilot külön később.
