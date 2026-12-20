# Előrejelzés – lezárt órák és lefedettség

A valódi API-részletezés 23/24 használható termelési/házfogyasztási órát mutatott,
nem teljes csatornakiesést. Az óravégi becslés a következő mentett számlálóminta
nélkül elvesztette az utolsó szakaszt: a régi lekérdezés a mesterséges történeti
cutoffnál megállt. A 3 lezárt naptári nap miatt a mai lezárt órák is kimaradtak.

A jelölt az utolsó 72 lezárt UTC-órát veszi, nem a folyamatban lévő órát.
A megfigyelési lekérdezés a történeti óravéghez szükséges jobb oldali mintát is
olvassa, a valós mostnál soha nem tovább; legfeljebb 2 óra számláló-/360 s P1-
horgonykeresés, változatlan hézag/reset/provenance/90% lefedettségi szabályokkal.
Csak az elfogadott páros megfigyelésekből számolunk; hiány nem válik nullává.
Ez továbbra órás, receipt/cloud alapú történeti becslés, nem igazolt fizikai mérleg.

A csak olvasó éles összevetés ugyanarra a pillanatra régi 24/24/23/23, új
24/24/24/24 órát adott (import/export/termelés/ház). `readonly-comparison.json`
a teljes 72 órás bemenettel, éles írás nélkül. Ez a konkrét adatkészlet
bizonyítéka, nem minden későbbi nap teljes lefedettségének ígérete.

A UI csatornánként kiírja az ismert órák számát/24-et, és megkülönbözteti a
teljes/részleges/hiányzó előzményt. A valódi nullát ismert adatként kezeli.
Megjeleníti a felhasznált lezárt időszakot és a becsült házmérleg határát.

73 backend-image teszt (63 korábbi + 10 új), 99 kritikus és 30 helperteszt,
678 frontendteszt (675 + 3 új) és build sikeres. Valódi HTTP/SQL/Chromium
1440/390 px laborban a 23/24 részleges jelzés, editor/szimuláció/ajánlás/eredmény
és szintetikus pilotciklus is működik, JS-hiba és kilógás nélkül. Nincs MQTT
vagy valódi kapcsolás. A provider előtte/utána valós adatpróbája readonly.

Forrás-visszaállítás: `python3 -B restore.py /tmp/hc-forecast-review-new`.
A lezárt pilot-fix szülőre teszi az egy backend- és három frontend-overlayt,
majd mind a 173/245 forráshasht ellenőrzi. Az eredeti 785 forrás megmarad.
Két image és a kiadási helper külön `energy-release/forecast-coverage-20261202`.
Még nincs élesítve; a meglévő kapcsolópróba és annak időablaka nem változik.
