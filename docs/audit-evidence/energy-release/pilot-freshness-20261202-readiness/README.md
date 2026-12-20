# Pilotjavítás – csak olvasó szerkezeti átvétel

A lezárt helper `preflight --structure-only` futása sikeres, a jelenlegi
backend/image/forrás, pontos telepített séma, Utility és 15 további konténer
ellenőrzött. Az öt vezérlési számláló nulla. Védett env feloldása hátravan,
ezért release_ready/can_deploy_now false; a root deploy frissen elvégzi.

A felhasználói Play/Karácsony/Második fényfüzér/Kikapcsolás után a HC-ben
manual_value=false és valós OFF-visszajelzés látszik. A történeti unknown
session változatlan, nincs naplóátírás vagy parancs a probe-ból.
`manual-off-observation.json`. A friss OFF feltételt a deploy újra ellenőrzi;
az aktív vagy rendezetlen állapot továbbra blokkol.

63 célzott + 99 kritikus image-teszt, 30 helperteszt és valódi PG/HTTP/SQL
perces-kadencia labor sikeres. A javítás még nem éles, új fizikai próba nincs.
