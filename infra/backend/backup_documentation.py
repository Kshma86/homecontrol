"""Backup help derived from effective settings; never starts a backup or reads secrets."""
import deployment_policy


def backup_documentation(settings):
    current = deployment_policy.policy()
    effective = deployment_policy.effective_backup_settings(settings)
    router_allowed = current['valid'] and (
        not current['restricted'] or current.get('backup_profile') == 'router-ftp')
    if effective.get('backup_target') == 'router_ftp' and router_allowed:
        profile = 'router-ftp'
        summary = 'Helyi HC archívum és routerre irányított, titkosított restic mentés rclone/FTP átvitellel.'
        requirements = ['A router mentési lemeze, rclone-konfiguráció és restic jelszófájl legyen elérhető a host futtatónak.']
        remote = [
            'A restic cél a beállított routeres repository; az FTP átvitel előtt a restic titkosítja a mentés tartalmát.',
            'Az AI-gép ébresztése, leállítása és Gitea-dumpja nem része ennek a profilnak.',
            'A heti feladat az engedélyezett külső Git-másolatot és a routeres mentést kezeli; a célok eredménye külön látszik.',
        ]
        outputs = ['Routeres restic snapshot, ha a restic engedélyezett és a futás sikeres.']
    elif not current['restricted'] and effective.get('backup_target', 'ai_sftp') == 'ai_sftp':
        profile = 'ai-sftp'
        summary = 'Helyi HC archívum, valamint a beállítások szerint AI/SFTP restic és Gitea mentés.'
        requirements = ['Engedélyezett távoli feladatnál HC–AI SSH kapcsolat, írható mentési lemez és restic jelszófájl szükséges.']
        remote = [
            'A restic a beállított SFTP repositoryba készít titkosított snapshotot, ha engedélyezett.',
            'Az engedélyezett heti AI-feladat szükség esetén ébreszt, megvárja az AI-gépet és kötelező mentést kér.',
            'Az engedélyezett heti feladat Gitea-dumpot és kötelező restic mentést is megkísérel. Az AI-leállítás a külön beállítástól és a biztonsági guardoktól függ.',
        ]
        outputs = ['AI/SFTP restic snapshot és Gitea-dump az engedélyezett, sikeres feladatok szerint.']
    else:
        profile = 'local-only'
        summary = 'Helyi HC archívum és staging visszaállítás; távoli mentés nem engedélyezett ebben a profilban.'
        requirements = []
        remote = ['Ehhez a profilhoz nem tartozik távoli restic, Gitea, AI-ébresztés vagy AI-leállítás.']
        outputs = []

    enabled = lambda key: 'engedélyezve' if effective.get(key) else 'kikapcsolva'
    remote_state = (['Restic: '+enabled('restic_enabled')+'.',
                     'Heti feladat: '+enabled('ai_weekly_backup_enabled')+'.',
                     'Külső Git-másolat: '+enabled('git_offsite_enabled')+'.']
                    if profile != 'local-only' else [])
    deep_dive = [
        {'title': 'Aktív mentési profil: '+profile, 'body': summary,
         'items': remote+remote_state},
        {'title': 'Helyi archívum és eredményellenőrzés',
         'body': 'A kijelölt komponensekből közös host futtató készít archívumot. A konfigurált időzítés és egy sikeres korábbi futás nem bizonyít minden adatot lefedő visszaállíthatóságot.',
         'items': [
             'A teljes és részleges archívum tartalmát a manifest jelöli; a kihagyott komponens nem tekinthető mentettnek.',
             'PostgreSQL dump, konfiguráció, alkalmazások és egyéb komponensek a beállított kiválasztás szerint kerülnek bele.',
             'Az archívumhoz checksum és befejezési nyugta tartozik; a Git- és restic-cél eredményét külön ellenőrizd.',
             'A timerek tényleges állapotát a Backup panelen és a systemd list-timers kimenetében ellenőrizd.',
             'A távoli check és restore smoke csak az engedélyezett és ténylegesen vizsgált célról ad bizonyítékot.',
         ]},
        {'title': 'Visszaállítás és kézi secret-recovery',
         'body': 'Először külön stagingbe állíts vissza és ellenőrizd a kiválasztott mentést. Az adatbáziscserét és az éles fájlrestore-t külön kell jóváhagyni.',
         'items': [
             'A kézi secret-próba: scripts/restore_secrets_bundle.sh; teljes dekódolás és ellenőrzés után ír stagingbe.',
             'A secretfájlok módja 0600. Íráshiba esetén a JSON state, run_id és journal mezője jelzi a helyreállítás állapotát.',
             'Részleges restore után őrizd meg a recovery-könyvtárat és kövesd a docs/backup-restore-runbook.md rollback eljárását.',
             'A teljes hostrestore külön átvételt igényel; a stagingpróba nem teljes gépvisszaállítás.',
         ]},
    ]
    buttons = [
        {'name': 'Refresh', 'does': 'Frissíti az archívumokat, célállapotokat és időzítőinformációkat.', 'guard': 'Csak olvasás.'},
        {'name': 'Create Backup', 'does': 'Helyi mentést kér a kiválasztott komponensekből.', 'guard': 'A host futtató ellenőrzi a jogosultságot és a közös lockot.'},
        {'name': 'Restore', 'does': 'A kiválasztott archívumot stagingbe állítja vissza vagy engedélyezett éles restore-t kér.', 'guard': 'Az éles restore külön megerősítést és engedélyező policy-t igényel.'},
        {'name': 'Open', 'does': 'Listázza a kiválasztott archívum tartalmát.', 'guard': 'Kiválasztott archívum szükséges.'},
        {'name': 'Save settings', 'does': 'Elmenti a mentési és visszaállítási beállításokat.', 'guard': 'A futtató a deployment policy szerint alkalmazza a beállításokat.'},
        {'name': 'Compare', 'does': 'Összehasonlítja a kiválasztott fájlt a jelenlegi változattal.', 'guard': 'Csak olvasás; engedélyezett fájlút szükséges.'},
        {'name': 'Prev / Next', 'does': 'A diff találatai között léptet.', 'guard': 'Kizárólag felületi navigáció.'},
    ]
    if profile != 'local-only':
        buttons.append({'name': 'Run Router Backup' if profile == 'router-ftp' else 'Run Full AI Backup',
                        'does': ('Routeres teljes mentést kér; AI-gépet nem használ.'
                                 if profile == 'router-ftp' else 'Heti AI/SFTP mentést kér az engedélyezett célokkal.'),
                        'guard': 'A deployment policy, a célbeállítás és a közös lock ellenőrzése kötelező.'})
        buttons.append({'name': 'Commit & Push',
                        'does': ('A szűrt konfigurációs snapshotot a beállított külső Git-célra küldi.'
                                 if profile == 'router-ftp' else 'A szűrt konfigurációs snapshotot az engedélyezett Git-célokra küldi.'),
                        'guard': 'Titkok és runtime adatok kizárva; csak engedélyezett Git-cél használható.'})
        if profile == 'ai-sftp':
            buttons.extend([
                {'name': 'Status / Diff', 'does': 'Összeveti a szűrt snapshotot a Gitea repositoryval.', 'guard': 'Elérhető Gitea SSH kapcsolat szükséges.'},
                {'name': 'Restore to Staging', 'does': 'Git refet klónoz stagingbe.', 'guard': 'Éles fájlt nem ír felül.'},
                {'name': 'Open Gitea', 'does': 'Megnyitja a Gitea webes felületét.', 'guard': 'Privát repository esetén belépés szükséges.'},
            ])
    return dict(backup_profile=profile, summary=summary,
                responsibilities=['Helyi archívum készítése, checksum és befejezési nyugta ellenőrzése.',
                                  'Staging restore, összehasonlítás és naplózott recovery.']+remote,
                prerequisites=['Írható HC backup könyvtár és működő host futtató.']+requirements,
                outputs=['Helyi homecontrol_*.tar.gz archívum, célállapotok és futási napló.',
                         'Staging restore és recovery-journal.']+outputs,
                deep_dive=deep_dive, buttons=buttons)
