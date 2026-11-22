# Újraaudit utáni javítások — 2026-11-08

Az [újraaudit](../HC_REFACTOR_REAUDIT_20261108.md) mind a 48 eredeti tételét és
a négy megmaradt eltérést áttekintettük. **RA-01/02 a munkafában javítva;
a lezárt r23 kiadás nem frissült.** Az eredeti audit változatlan maradt.
A korábbi 1485 tesztvégrehajtás nem ennek a javításnak a teszteredménye.

| Tétel | Eredmény és további feltétel |
|---|---|
| RA-01 / P2 | A kézi shell-indító a közös, ellenőrzött és naplózott visszaállítót használja. Munkafabeli elfogadás; a régi lezárt r23 példány még a korábbi kódot tartalmazza. |
| RA-02 / P3 | A súgó a policy és a mentési beállítások alapján készül. Az aktuális összesítés és a runbook rendezve. A böngészőben megjelenő új súgóhoz backendkiadás szükséges. |
| HC-41 / P1 | Folyamatban: az ESP saját hitelesítése, firmware-átvétele és a legacy kivétel kivezetése szükséges. |
| HC-43 / P2 | Folyamatban: a két jelzett trixie-csomag gyártói javítása továbbra sem érhető el a tracker szerint; ez nem teljes új scan. |

## RA-01: egységes secret-visszaállítás

A [kézi shell-indító](../scripts/restore_secrets_bundle.sh) privát ideiglenes
fájlba végzi el az age-visszafejtést. Sikertelen dekódolás után nem indul
kibontás; a dekódolt átmeneti fájl a script kilépésekor törlődik.

A [közös secret-kibontó](../scripts/restore_archive.py) az egész archívum
allowlist-, traversal-, tagtípus-, névütközés- és célút-ellenőrzése után minden
payloadot előkészít. Ezután a meglévő [restore-motor](../infra/backend/backup_restore.py)
menti a célfájlok előállapotát és naplózza a célírásokat. A fájlok módja 0600,
az új könyvtáraké kezdettől 0700; a létező hostkönyvtárak módja megmarad.
Az apply csak `/` gyökeret fogad el; stagingben a `/`, `//` és normalizált
gyökéralakok is tiltottak. Az éles apply a közös backup-lockot foglalja.

A shell stagingje véletlen utótaggal egyedi. Az archívum nem írhatja felül
a kijelölt recovery-területet. Íráshibánál nem nulla kilépési kód és JSON
jelzi a részleges állapotot; a privát journal és előállapot megmarad.
A `secrets-recover` parancs explicit célgyökérrel és `ROLLBACK` megerősítéssel
visszaállítja az előállapotot. A később kézzel módosított célt elutasítja.
Az új tesztben felismert közös recovery-hibát is javítottuk: a még létre sem
jött szülőkönyvtár többé nem akadályozza az új fájl rollbackjét.

A [runbook](backup-restore-runbook.md) és a [secrets súgó](../secrets/README.md)
ugyanezt a belépési pontot és rollbacket írja le. Lemezhiba esetén nem ígérünk
atomi teljes restore-t: a naplózott részállapotból külön recovery szükséges.
A recovery-terület titkokat tartalmazhat, ezért átvételig privát helyen megőrzendő.

## RA-02: profilfüggő felületi súgó

A [backup dokumentáció](../infra/backend/backup_documentation.py) a
`BackupService.settings()` és az effektív deployment policy alapján készül,
a [SystemStatusService](../infra/backend/system_status_service.py) dokumentációs
payloadjában. Minden frissítés az aktuális beállításokat olvassa, globális
dokumentációs sablon módosítása nélkül.

- **router-ftp:** helyi archívum, routeres restic/rclone és engedélyezett külső
  Git; nincs aktuális AI-ébresztési, AI-leállítási vagy Gitea-dump eljárás.
  A gomb neve a tényleges felülethez igazodva `Run Router Backup`.
- **ai-sftp:** csak AI-t engedélyező policy mellett; a heti feladat, restic,
  Gitea és leállítás feltételei világosan szerepelnek.
- **local-only:** nincs távoli mentési függőség vagy indítógomb. Hibás kötelező
  policy és tiltott, elavult SFTP-beállítás sem tesz AI-műveletet ajánlottá.

Az `AUDIT_REPAIR.md` aktuális összesítése már r23-ra hivatkozik. A történeti
javítási napló és az újraaudit eredeti megállapításai megmaradtak; az újraaudit
tetejére külön utókövetési hivatkozás került. A runbook régi AI/SFTP szakasza
egyértelműen történeti/alternatív leírásként szerepel.

## Ellenőrzés és bizonyítási határ

**149 sikeres tesztvégrehajtás, 0 failure, 0 error, 0 skip.** Ebből 115
standard backup/restore/policy/súgó teszt, 30 kötelező policy mellett futó
routeres szerződés-/worker-teszt és 4 izolált apply/rollback/lock próba.
A tesztszám végrehajtásokat számol; a korábbi fejlesztési próbákat nem adtuk hozzá.

A végső futásszámokat és a profilok teljes naplóit a
[gépi összesítés](audit-evidence/reaudit-fixes-20261108/summary.json) és a
[bizonyítékmappa](audit-evidence/reaudit-fixes-20261108/README.md) tartalmazza.
A reprodukálható futtató külön standard és kötelező policy profilban dolgozik.
Az apply labor a kanonikus célútvonalakat külön, eldobható tmpfs-ekre irányítja,
és ezek meglétét a próbák indulás előtt ellenőrzik.

Az elfogadás kiterjed a tényleges shell-indítóra, hibás csomagra, link/special
tagre, duplikált névre, létező célra, módokra, teljes age-visszafejtésre és
hibás kulcsra, részleges írásra, előállapot-visszaállításra, későbbi kézi
módosítás elutasítására és a közös backup-lockra. A profilfüggő súgót valódi
`documentation_snapshot()` kimeneten ellenőrizzük.

Nincs hálózat vagy host Docker socket a tesztkonténerekben; nem kaptak éles
titkot, adatbázist vagy eszközhozzáférést. Éles szolgáltatásrestart, telepítés,
MQTT-parancs, firmware-csere, fizikai próba és teljes hostrestore nem történt.
Az új backendmodult a Dockerfile meglévő `COPY *.py` szabálya felveszi; a
meglévő lezárt csomagok és image-ek változatlanok.

## HC-41 és HC-43 fennmaradó része

HC-41 előzménye az [ESP-átállási tervben](hc41-staged-mqtt-auth.md) rögzített
firmware-halasztás. A névtelen listener kikapcsolása a még arra csatlakozó ESP
átállítása nélkül megszakítaná a telemetriát és a stop-visszajelzést. Az újraaudit
ezt a maradványt helyesen nyitottnak minősítette; a fizikai átállást ez a
forrásjavítás nem helyettesíti.

HC-43 célzott gyártói újraellenőrzése, 2026-11-08:

- [OpenSSH CVE-2026-60002](https://security-tracker.debian.org/tracker/CVE-2026-60002):
  a trixie `1:10.0p1-7+deb13u4` verziója továbbra is vulnerable / no-dsa minor.
- [libxml2 CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653):
  a trixie `2.12.7+dfsg+really2.9.14-2.1+deb13u3` verziója továbbra is
  vulnerable / no-dsa minor.

Más Debian ágból származó javítást nem kevertünk a támogatott trixie-image-ekbe.
Nem készült teljes új advisory-scan vagy kihasználhatósági vizsgálat, és nem
állítunk sérülékenységmentességet. A korábbi gyártói javításig tartó halasztás
feltétele továbbra sem teljesült.
