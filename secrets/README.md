# HomeControl encrypted secrets bundle

Ez a konyvtar csak titkositott secrets bundle-t tarolhat.

Gitbe/Gitea-ba mehet:

- `age-recipient.txt`
- `manifest.txt`
- `*.age`
- `*.age.sha256`

Gitbe/Gitea-ba nem mehet:

- age identity private key
- `.env`
- `secrets.yaml`
- SSH private key
- restic password
- nyers token vagy jelszo

Az elso beallitas:

```bash
cd /srv/docker/homecontrol
scripts/init_secrets_age_key.sh
sudo scripts/create_secrets_bundle.sh
```

Restore proba stagingbe:

```bash
cd /srv/docker/homecontrol
sudo scripts/restore_secrets_bundle.sh
```

Eles visszaallitas csak tiszta restore gepen:

```bash
cd /srv/docker/homecontrol
sudo scripts/restore_secrets_bundle.sh --apply --confirm
```


A javított kézi visszaállító előbb teljesen visszafejt, majd minden archívumtagot
és célutat ellenőriz; csak ezután ír. A secretfájlok módja 0600, az új
könyvtáraké 0700. A staging egyedi, véletlen utótagot kap. Éles apply csak a
kanonikus `/` gyökérre lehetséges, és a közös backup-lockot használja.

Íráshibánál nem nulla kilépési kód és recovery-JSON jelzi a részleges állapotot.
Őrizd meg a `journal` útját és a `secret-recovery/<run_id>/` privát előállapotait;
a [részletes rollback-eljárás](../docs/backup-restore-runbook.md) szerint lehet
visszaállni. A `BASE` nem helyezi át az apply célját. A
`HC_RESTORE_STAGING_DIR` csak a staging és recovery helyét állítja.
A 2026-11-08-i javítás munkafabeli; a lezárt r23 példány régi belépési pontját
nem frissíti automatikusan.
