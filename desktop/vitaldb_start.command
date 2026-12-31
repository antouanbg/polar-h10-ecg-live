#!/bin/bash
# Сваля две бази, които не са в PhysioNet в готов вид, и ги записва във формата на останалите:
#   VitalDB Arrhythmia - ЕКГ по време на операция от 482 души, с разчетени удари (лиценз CC BY 4.0).
#     Тегли се по един случай от api.vitaldb.net; на диска остава само разчетеният отрязък (под 1 GB),
#     но се изтеглят няколко GB. Може да отнеме 1-3 часа.
#   CPSC 2020 - 10 записа по ~24 ч от носим уред с отбелязани камерни и надкамерни удари (лиценз не е обявен).
# Всичко отива в ~/.polar-h10-validation. Ако прекъсне, пусни пак - продължава оттам.
# За проба с 5 случая: смени "--both" с "--cases 5".
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }; fi
"$V/bin/python3" -c "import numpy, certifi, scipy" 2>/dev/null || "$V/bin/python3" -m pip install -q numpy certifi scipy
df -h "$HOME" | tail -1 | awk '{print "Свободно място на диска: " $4}'
if command -v caffeinate >/dev/null; then caffeinate -ims "$V/bin/python3" vitaldb_download.py --both; else "$V/bin/python3" vitaldb_download.py --both; fi
echo
read -r -p "Готово. Enter за затваряне"
