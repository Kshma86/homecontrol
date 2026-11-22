# RA-01/02 javítási bizonyíték — 2026-11-08

Kapcsolódó [javítási jegyzőkönyv](../../reaudit-fixes-20261108.md).
**149 sikeres tesztvégrehajtás, 0 failure, 0 error, 0 skip.**
A korábbi újraaudit 1485 futását ettől külön kezeljük.

| Végső profil | Darab | Bizonyíték |
|---|---:|---|
| Standard backup/restore, HTTP, runner, unitok, súgó, policy, shell secret és valódi age/bootstrap | 115 | [napló](standard-tests.log), [összesítés](standard-summary.json) |
| Kötelező deployment policy, routeres szerződések és workerhibák | 30 | [napló](deployed-tests.log), [összesítés](deployed-summary.json) |
| Kanonikus célutak eldobható tmpfs-en: apply, rollback, hibás tag, I/O-hiba és közös lock | 4 | [napló](apply-tests.log), [összesítés](apply-summary.json) |

[Teljes összesítés](summary.json), [forráshashek](source-sha256.json).
A shell tesztjei több negatív esetet is futtatnak egy tesztmetóduson belül;
ezeket nem számoltuk önálló tesztként.

Az első szélesebb futás két sikertelen ellenőrzését az
`initial-regression.log/json` őrzi. Az egyik új szövegteszt kis-/nagybetűs
elvárása hibás volt; ezt javítottuk. A másik a standard tesztmásolat opcionális
policy-ját használta egy kötelező policy-t feltételező routerteszthez. Ezt a
modult a végső kör külön, változatlan kötelező policy-forrással ellenőrzi.
Az első próbát nem adtuk hozzá a sikeres végső futásszámhoz.

A [futtató](run_tests.py) új `/tmp` forrásmásolatokat készít. A standard profil
kizárólag a saját másolat policy-ját teszi opcionálissá; az alkalmazásforrás és
az éles policy nem változik. A deployed és apply profil az eredeti kötelező
policy-forrást használja. A konténerek hálózat nélkül, csak olvasható rooton,
UID 1000-ként, capability-k és host Docker socket nélkül futnak. A tesztek
szintetikus adatokat kapnak. Az apply labor `/srv/docker/homecontrol` és
`/etc/homecontrol` gyökere külön tmpfs, amit a teszt induláskor igazol.

A `*-command.json` a tényleges konténerparamétereket rögzíti. Az ott megadott
ideiglenes snapshotok a futás végén törlődtek. A megmaradt naplók nem
tartalmaznak éles secretértéket. A valódi age-kriptográfiai kör saját ideiglenes
kulcspárt használt; a hibainjektáló shell-próbák külön age-fixture-t használnak.

Újrafuttatás a munkafa gyökeréből, Docker-hozzáféréssel és a rögzített,
helyben meglévő image-dzsel; új bizonyítékkönyvtár választandó:

```bash
python3 -B docs/audit-evidence/reaudit-fixes-20261108/run_tests.py \
  --source /srv/docker/homecontrol --evidence /tmp/hc-new-reaudit-evidence
```

Éles mentés, telepítés, szolgáltatásrestart, eszközparancs, firmware-frissítés
vagy teljes hostrestore nem történt. Ez munkafabeli elfogadás, nem az új
backendverzió éles átadási bizonyítéka.
