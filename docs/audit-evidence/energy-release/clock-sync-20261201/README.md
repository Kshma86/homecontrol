# Host óraszinkron helyreállítása – 2026-12-01

A DHCP-től érkező `139.78.100.163` nem válaszolt. A jelenlegi `FallbackNTP=ntp.ubuntu.com` nem kerül használatba, ha már ismert per-link időszerver. A [systemd dokumentáció](https://www.freedesktop.org/software/systemd/man/latest/timesyncd.conf.html) szerint az explicit `NTP=` lista a per-link listával együtt kerül próbára, így egy külön timesyncd drop-in elég; nincs szükség DHCP-, IP-, DNS- vagy hálózati újraindításra. A host systemd verziója 249; a használt opciók ebben támogatottak.

Két független szolgáltató (`ntp.ubuntu.com`, `time.cloudflare.com`) kb. +22,82 s eltérést mért. A [csak olvasó teljes preflight](clock-preflight.json) sikeres, mind a négy vezérlési darabszám 0. [14 izolált helperteszt](clock-tests.log) sikeres: aktív ciklus, NTP-eltérés/forráshiány/hibás csomag, túl nagy vagy hátrafelé történő lépés, konfiguráció-/konténereltérés, timeout, rollback, párhuzamos szerkesztés és symlinkvédelem.

## Végrehajtás

A felhasználó mind a négy üzemeltetési pont elvégzését engedélyezte. A következő parancs végrehajtási segítségkérés, nem új engedélykérés; az agent sudo-ja jelszót igényel:

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/clock-sync-20261201/clock_sync.py apply
```

A helper friss teljes preflight után egyetlen fájlt hoz létre: `/etc/systemd/timesyncd.conf.d/60-homecontrol-ntp.conf`. Az eredeti hiányt és effektív konfigurációhash-t root-only állapotba menti, majd csak a `systemd-timesyncd.service` szolgáltatást indítja újra. **A host órája kb. 23 másodpercet előreléphet.** Legfeljebb 60 s előreigazítás, egyező két NTP-forrás és aktív vezérlési ciklusok hiánya szükséges. A megfigyelés legfeljebb 90 s; `NTPSynchronized=yes` és mindkét külső forrás szerinti legfeljebb 0,5 s eltérés kell. Compose/DB/eszközök/site-flagek és alkalmazáskonténerek változatlanok. Sikeres JSON: `phase=clock_synchronized`.

Hiba esetén csak a saját változatlan drop-in fájlt távolítja el és az időszolgáltatást újraindítja. Párhuzamos adminisztrátori szerkesztést megőriz. **A már megtörtént óralépést nem forgatja vissza.** A rollback csak konfigurációra vonatkozik. A root-only backup/receipt helye `maintenance/clock-sync-20261201-state`; meglévő próbára nem telepít rá. Folyamatmegszakítás után a saját drop-in visszaállítása a `rollback` művelettel lehetséges, ha a mentés megvan.

```bash
sudo python3 -B /srv/docker/homecontrol/docs/audit-evidence/energy-release/clock-sync-20261201/clock_sync.py verify
```

Ez a második parancs kizárólag ellenőrzés. A múltbeli P1-minták nyers időbélyege és becsült jelölése változatlan; a korrekció utáni friss P1-mintákat külön kell ellenőrizni. A P1 óra a host javítása után is előrébb járhat, ezért az NTP sikere önmagában nem igazolja a teljes fizikai mérleget.

A kiadás elkészült és preflightja ellenőrzött; **a root apply még nem futott le**. Az aktuális végrehajtást a külön [üzemeltetési bizonyíték](../energy-operations-20261201/README.md) követi; ez a lezárt csomag változatlan marad.
