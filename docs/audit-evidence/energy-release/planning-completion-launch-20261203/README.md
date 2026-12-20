# Sudo utáni, engedélyezett pilotOFF és az eredeti kiadás indítása

2026-12-03. Kizárólag a felhasználó által már engedélyezett867-es próbalámpa
kézi leállítását és a lezárt planning-completion kiadás indítását kapcsolja össze.
A korábbi root deploy energy_pilot1 kapun állt meg; külön readonly ellenőrzéskor
az OFF-visszajelzés203s volt. A kézi parancs és a sudo között telt el a120s kapu.

Nem módosítja a lezárt release.py-t, image-eket, migrációt vagy frissességi küszöböt.
Root+javallott karbantartási ablak elfogadása után ugyanazt a release.lock-ot fogja.
Teljes preflighttal ellenőrzi a csomagot/védett env/aktuális üzemet, más aktív
vezérlésnél OFF előtt megáll. Kizárólag egyetlen unknown867, disabled Play,
kéziOFF és online eszköz esetén alkalmazható; más pilot/schedule/kötés nem állítható le.
Ha az OFF már friss és hiteles, nem küld parancsot. Egyébként egy Play kéziOFF-ot
küld a helyi3000porton az eredeti API-n, előtte rootállapotfájlba rögzíti az intentet.
Friss, nemretained, a küldés utáni megfigyeltOFF-ot vár legfeljebb15s-ig, majd
PCON/PC-tervezet/történet/elsőfüzér csatorna változatlanságot ellenőriz. Visszajelzés
hiányában nincs vak újraküldés, tartós intentből új indítás csak igazoltan újabbOFF
mellett folytatható. A korábbi unknown pilot rekordját nem írja át.

Ezután meghívja az EREDETI teljes quiet-kaput és az eredeti r.deploy eljárást,
amely újra teljes preflightot, mentést, migrációt, image-cserét, szemantikai átvételt
és szükség esetén rollback-kísérletet végez. Korábbi valódi deploy-backup esetén
az indító új OFF előtt megáll; ilyenkor az eredeti rollback/verify eljárás szükséges.
A rootállapotkönyvtár tulajdonos/mód/symlink és közös lock ellenőrzése megmarad.

24 izolált teszt sikeres: pontos kötés, más aktív pilot/vezérlés tiltása,
kéziON/scheduleváltozás, PC/elsőfüzér, friss vagy retained/küldés előttiOFF,
HTTP-timeout és restart, egyetlen küldés, root/maintenance/előzőbackup,
az eredeti quiet/deploy sorrend és tiltó kapu. Alkalmazáskód és DB-séma nem változik.

Az eredeti engedélyezett élesítés indítása, a szerver saját termináljában:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/planning-completion-launch-20261203/deploy.py deploy --accept-maintenance-window
```

A jelszókérés után a teljes előellenőrzés, szükséges OFF és a telepítő indítása
ugyanabban a futásban történik. Legfeljebb egyOFF-parancs/futás; vissza nem igazolt
korábbi küldésnél nem ismétel. Az eredeti120s biztonsági kaput nem kerüli meg.
A 141/99/725/38teszttel igazolt négyfunkciós image-ek és migráció változatlanok.
Az engedélyezés továbbra fennáll; új eszközvezérlési engedélyt ez nem hoz létre.
