# Ablak-eseményekből virtuális klímavédelem

A [végrehajtott .159 csomag](../../../maintenance/installation-target-window-replay-159-20261215/README.md)
a visszaállított klón egyik, klíma szempontjából relevánsnak jelölt ablakának `contact`
eseményeit játssza vissza. A kiválasztott sorozat rögzített, a háztartási azonosító a
célgépen marad. Ez egyetlen ablak részpróbája, nem minden nyílászáró vagy a teljes ház modellje.

A `hc_window_policy.py` a rögzített backend image `ClimateWindowGuard` négy metódusát
tartalmazza: `__init__`, `status`, `command`, `tick`. A metódusok AST-tartalma egyezik az
image-ével; az üres Python-verziófüggő `type_params` mezőt a hash normalizálása kihagyja.
A `window_engine.py` példányonként külön virtuális órát és callbackeket kapcsol hozzájuk.
Az SQL-hatásokat szigorú allowlist csak memóriabeli konfigurációváltozássá alakítja;
valódi DB-író vagy eszközpublikáló függvény nincs átadva.

Alapváltozat: a mentett nyitási/zárási késleltetések. Második változat: mindkettő0s.
Mindkét klíma kezdetben OFF, majd a gyakorlat kezdetén új, mesterséges ON/22°C kérés érkezik.
Az ablakvédelem ezt engedi, halasztja, illetve nyitáskor leállítja és zárás után visszaállítja.
A kiválasztott időszak előtti utolsó **eredeti** kontakt-esemény kezdő állapot lehet;
a korábbi klímaállapot/desired/suspended adatot nem vesszük át.

Legfeljebb6h és120 valódi esemény, a kezdő eseménnyel együtt. Nincs ritkítás/átlagolás;
túl sűrű ablaknál rövidebb időszakot kell választani. A timestamp változatlan, a bool
kontakt a replay envelope-ban0/1, a UI-ban nyitva/zárva. A kapcsolási késleltetéseket
gyorsított1s virtuális tickek járják végig; ezek nem új mérések. A tényleges eseményeknél
is értékelünk, a seed ideje a mérési táblában az eredeti, időszak előtti időpont marad.
Retained vagy hiányos metaadatú esemény ismeretlen, nem igazoltan zárt ablak.

**Modellfeltevés:** a virtuális rádió online, a virtuális elszívó OFF, egy ablak releváns.
Az eredeti rádiójelenlét története nincs helyreállítva, ezért ez nem az eredeti ház teljes
vezérlési rekonstrukciója. A klíma csak power/setpoint modell22°C-on; nincs szobahőmérséklet,
fogyasztás vagy megtakarítás számítás. A bekapcsolt idő összehasonlítás, nem ajánlott üzemi beállítás.

A két tényleges MQTT-kliens minden generált `sim-climate` parancshoz egyszeri alkalmazást,
eredményt és modellállapotot ellenőriz. Külön gyermeknévtér, synthetic parancseredet és
backup-replay bemenet; `physical_execution=false`, `control_eligible=false`.
A verifier újraszámolja a teljes döntéssort és statisztikát az eredeti bemenetből.
A végén a modellek OFF; a takarító kikapcsolás nem növeli a történeti váltásszámot.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/playground/window/test_window.py
```

Ne futtasd a MQTT-runnert tetszőleges hoszton/brokeren. A verziózott célgép-launcher
rögzített gép/engine/profil/HBA/payload és megosztott controller-lock mellett indítja.
Nincs éles HC-szinkron, normál készüléktéma, történeti intent/outbox-replay vagy automatikus resume.
