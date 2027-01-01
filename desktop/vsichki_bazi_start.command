#!/bin/bash
# Сваля наведнъж всички бази, които още липсват за обучението и проверките (списъкът е в DATASETS.md):
#   1) от physionet.org: edb, sddb, ltafdb, ltstdb, butqdb, cudb, noise-holter-database, qtdb, afdb, stdb (около 15 GB);
#   2) VitalDB Arrhythmia от api.vitaldb.net (на диска под 1 GB, изтеглят се няколко GB);
#   3) CPSC 2020 (един архив).
# Всичко отива в ~/.polar-h10-validation. Може да отнеме няколко часа; компютърът не заспива, докато върви.
# Ако прекъсне, пусни пак - вече сваленото се прескача.
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }; fi
"$V/bin/python3" -c "import numpy, certifi, scipy" 2>/dev/null || "$V/bin/python3" -m pip install -q numpy certifi scipy
df -h "$HOME" | tail -1 | awk '{print "Свободно място на диска: " $4}'
C=""; command -v caffeinate >/dev/null && C="caffeinate -ims"
$C "$V/bin/python3" validate_db.py --more-bases
$C "$V/bin/python3" vitaldb_download.py --both
echo
du -sh "$HOME/.polar-h10-validation"/* 2>/dev/null
read -r -p "Готово. Enter за затваряне"
