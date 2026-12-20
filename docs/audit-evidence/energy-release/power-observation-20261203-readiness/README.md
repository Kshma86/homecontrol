# Teljesítménymintás visszamérés – readonly kiadási ellenőrzés

A lezárt saját release.py preflight --structure-only eredménye ok,
öt karbantartási quiet0. Ez nem root/védett-env teljes preflight:
protected_env_resolved=false/release_ready=false helyes és szándékos.
A teljes ellenőrzés a deploy része. sudo -n true: password required,
ezért a saját szerverterminálban szükséges a már kért javítás telepítése.
Nincs éles változás.
