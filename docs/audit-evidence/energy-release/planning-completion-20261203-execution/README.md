# Engedélyezett leállítás és élesítési kísérlet – 2026-12-03

Felhasználó: „Leállítható, az élesítés is mehet”. Egyetlen fizikai parancs:
Play POST /api/play/second/command value=false, előtte a kötés867 és a disabled
időzítés ellenőrizve. Friss, nemretainedOFF megérkezett a küldés után0,304s-mal.
PC ON, PC-tervezet/történet és első füzér teljes Play-csatornája változatlan.
Nem indítottunk új pilotot, nem módosítottuk a régi unknown munkamenetet.

Az agent már engedélyezett `sudo -n ... release.py deploy --accept-maintenance-window`
kísérletét a sudo jelszóigénye a helper indítása előtt megállította. Nincs innen
elindult migráció/Compose/image-csere vagy alkalmazás-újraindítás. A külön Play
manualOFF ténylegesen módosította a fizikai próbalámpa és kézi állapotát.

A kezelő megkapta ugyanennek a kiadásnak a saját termináljában futtatandó sudo
parancsát. A120sOFF-frissességi kapu megmarad; ha az indítás később történik és
active_control_cycle eredmény érkezik, annak állapotát újra ellenőrizni kell,
nem törölni vagy feloldani a gate-et. Root végső deploy-nyugta még hiányzik.
