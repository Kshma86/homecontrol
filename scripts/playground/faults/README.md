# Összetett hibagyakorlat

A `run_faults.py` csak route nélküli, loopback MQTT-n fut. Az első virtuális kapcsolást
végrehajtja, az ACK-t elnyomja, majd ténylegesen bontja a végrehajtó MQTT-kapcsolatát.
Az offline küldés nem hajtódik végre. Kifejezett újracsatlakozás és ugyanannak a kérésnek
az ismétlése után nincs második kapcsolás vagy állapotesemény. A normál ág OFF-fal zárul.

A [céloldali vezérlő](../../../maintenance/installation-target-playground-finish-159-20261215/engine/fault_control.py)
egy második futást az első alkalmazás után, az ACK előtt ténylegesen leállít.
A résznaplót megőrzi és megszakítottként ellenőrzi; nincs automatikus folytatás vagy
bizonytalan kimenetelű parancs újrajátszása. Az új futás új, kezdetben OFF modelleket kap.
A megszakított modell utolsó naplózott állapota nem állítható befejezett OFF eredménynek.

A futás és ellenőrzése a rögzített target image-ben történik. A hash-lánc mellett
független modellrekonstrukció ellenőrzi az alkalmazásokat, a megfigyelt MQTT-állapotokat
és a válaszokat. Az átírt állapotot, dupla alkalmazást, hiányzó választ és teljesként
feltüntetett megszakított futást az újraépített hash-lánc mellett is elutasítja.
Nem ér el valódi végrehajtót vagy éles adatbázist.
