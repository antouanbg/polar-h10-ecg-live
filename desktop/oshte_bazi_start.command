#!/bin/bash
# Трета порция бази с разчетени удари, за да се обучи модел, който не зависи от Icentia11k:
#   edb (0,5 GB), sddb (1,5 GB), ltafdb (2,8 GB), ltstdb (5,5 GB) и butqdb (3,5 GB, носим уред, оценка на
#   качеството) - общо около 14 GB, от physionet.org.
# Само се свалят в ~/.polar-h10-validation. Може да отнеме 1-3 часа; ако прекъсне, пусни пак - продължава оттам.
# За по-малко: отвори файла и остави само желаните имена след --more-bases (например: --more-bases edb sddb).
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }; fi
"$V/bin/python3" -c "import numpy, certifi" 2>/dev/null || "$V/bin/python3" -m pip install -q numpy certifi
df -h "$HOME" | tail -1 | awk '{print "Свободно място на диска: " $4}'
if command -v caffeinate >/dev/null; then caffeinate -ims "$V/bin/python3" validate_db.py --more-bases; else "$V/bin/python3" validate_db.py --more-bases; fi
echo
read -r -p "Готово. Enter за затваряне"
