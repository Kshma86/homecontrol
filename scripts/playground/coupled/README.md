# Elszívó + elsődleges levegőbevezető + virtuális klímák

A [végrehajtott .159 csomag](../../../maintenance/installation-target-coupled-replay-159-20261215/README.md)
három összekapcsolt lépést ad: valódi eszközkötések/időben átfedő történet ellenőrzése,
közös HC-részfolyamat, és bemenet→döntés→visszaigazolt modellállapot idővonal.

A bemenet a **beállított elszívó** történeti `power` mérése és az egyetlen aktív,
klíma-releváns, `primary` szerepű nyílászáró `contact` eseménye. A mentésben az elszívó
kulcsa `power`, nem `power_w`; a korábbi általános power_w összehasonlítást nem használjuk
helyettesítésnek. A privát katalógus és a capture minden futásnál ellenőrzi a kötést,
szerepet, konfigurációt és eredeti időhatárokat. Többértelmű kötés elutasított.

A `coupled_engine.py` a rögzített immutable backend két komponensét kapcsolja össze:
`CombustionSafetyService._update_fan`, majd `ClimateWindowGuard.status/command/tick`.
Az utóbbihoz a változatlan `__init__` is használatos. Ezek a korábbi lezárt, az image-ből
helyben kivont modulok hash-azonos másolatai; a céloldali capture rekurzív AST-normalizálással
ellenőrzi az egyezést. Ez nem a teljes égésbiztonsági szolgáltatás futtatása.

A fan-hiszterézis a megtartott eredeti teljesítményt gyorsított1s virtuális tickeken
értékeli. Csak finite, nem negatív, `retained=false` és legfeljebb315s korú bemenet ismert.
A következő tickben észlelt elévülés megszünteti a levegőbevezető-kivételt és laborvédelmi
OFF-ot ad a virtuális elszívónak. Ez külön laborhatár, nem a teljes production safety
szolgáltatás staleness-viselkedésének állítása. Az eredeti timestamp/érték nem frissül.

Két klíma kap új, mesterséges22°C/ON kérést az időszak elején, OFF kezdőállapotból:

- `coordinated`: az eredeti HC-ablakvédelem látja a modellezett elszívóállapotot;
  az igazoltan nyitott elsődleges levegőbevezető működő elszívónál kivétel lehet.
- `window_only`: ugyanaz a komponens és mentett késleltetések, de a fan-kivétel nélkül.

Mindkét klíma és a virtuális elszívó külön, tényleges MQTT-n vezérelt Simulator-példány.
A relé60W-os rögzített végrehajtómodell, nem az eredeti elszívó fogyasztásmodellje.
A klíma power/setpoint modell22°C-on, szobahőmodell/energia/megtakarítás nélkül.

Max6h, összesen120 eredeti esemény a két sorozat seedjeivel együtt; nincs ritkítás/átlagolás.
Túl sűrű ablaknál rövidebb szakasz szükséges. A seed eredeti korábbi esemény; a fan kezdő
kapcsolási állapota OFF, a korábbi desired/suspended/klímaállapotot nem vesszük át.
A bool kontakt replayben0/1. Retained/hiányos metaadat ismeretlen, nem igazolt zárás.
A rádiót a labor online-nak modellezi, eredeti rádiótörténetet nem állít helyre.
Csak egy kiválasztott elsődleges nyílászárót vizsgálunk, nem az egész házat.

Minden új parancs `synthetic`, a történeti bemenet `backup-replay`; külön gyermeknévterek,
`simulated=true`, `physical_execution=false`, `control_eligible=false`.
Minden parancs egyszeri alkalmazása, MQTT-eredménye és pontos modellállapota ellenőrzött;
a teljes naplóláncból újraszámoljuk a döntéseket/statisztikát. A UI külön rekonstruálja a
parancs nélküli engedélyező/tiltó állapotokat is, és ellenőrzi, hogy ez a megfigyelés nem
változtatja meg a már igazolt futási eredményt. Max240 generált döntés, utána rövidebb szakasz kell.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/playground/coupled/test_coupled.py
```

Ne futtasd a MQTT-runnert tetszőleges hoszton/brokeren: a target launcher a rögzített
gép/engine/profil/HBA/payload és megosztott controller-lock mellett, netnone namespace-ben
indít. Nincs éles HC-szinkron, normál készüléktéma, DB-írás, történeti intent/outbox-replay
vagy automatikus folytatás. Befejezéskor mindhárom modell OFF; ez a takarítás nem történeti kapcsolásszám.
