# Közös tervek, Zigbee-visszamérés, költségtervezés és eredményértékelés

2026-12-03. Két jelölt image és hozzáfűzött `hc.energy_joint_plan` tábla.
141backend-/99kritikus-/725frontend-/38helperteszt sikeres, valódiPG16/HTTP/asztali–mobil
mentés/retry/árverzió/visszamérés/újratöltés és adatmentés/restore sikeres.
[Fejlesztési részletek és korlátok](../../energy-development/planning-completion-20261203/README.md).

Még nincs élesítve. Először a teljes, csak olvasó preflight szükséges:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/planning-completion-20261203/release.py preflight
```

A védett Compose-env miatt root kell. A parancs nem élesít vagy migrál.
A jelszó kizárólag a szerver saját termináljába kerüljön.

A kiadás friss preflight/aktív ciklusok ellenőrzése, Compose- és hc-sémamentés után
hozzáadja az archívumtáblát, majd csak a backend/frontendimage-eket cseréli. Kb1–2perc
alkalmazáskiesés lehet. Hiba esetén Compose/image-visszaállítást kísérel meg; a hozzáadott
tábla és elmentett tervek megmaradnak. Nem futtat adateldobó downmigrációt.
Konkurens Compose-szerkesztést nem ír felül, ismételt deploy meglévő tranzakciómentésnél
megáll. Részlegesen létrejött/eltérő séma nem tekinthető telepített állapotnak.

Élesítési parancs későbbi engedélyezett karbantartási ablakban:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/planning-completion-20261203/release.py deploy --accept-maintenance-window
```

Visszaellenőrzés: `release.py verify`; szükséges visszaállítás: root
`release.py rollback --accept-maintenance-window`. A helper read-only szemantikai
ellenőrzése nem ment tervezetet/tervet/tarifát és nem kapcsol eszközt.

Az ingest, a napi gyűjtő, a Play, a meglévő fizikai pilot, site-konfiguráció és env
nem változik. A korábbi unknown pilot rendezett friss kéziOFF-kapuja megmarad;
active_control_cycle esetén nem töröljük és nem kerüljük meg a kaput.
A PC/programgépek kapcsolása továbbra tiltott. A szűk négy funkció implementált,
de teljes EN-03/06/08 és terméklezárás nincs: valós díjak, fizikai PV-idő,
oksági megtakarítás és hosszabb üzemi megfigyelés továbbra külön feladat.
