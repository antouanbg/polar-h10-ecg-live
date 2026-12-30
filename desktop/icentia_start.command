#!/bin/bash
# Трета база за проверка и настройка: извадка от Icentia11k (един канал от носим сензор на гърдите, като колана).
# Сваля около 320 MB в ~/.polar-h10-validation/icentia11k (еднократно) и смята 20-40 минути.
# Двете други бази (MIT-BIH, INCART) не се свалят и не се смятат наново.
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }; fi
"$V/bin/python3" -c "import numpy, certifi" 2>/dev/null || "$V/bin/python3" -m pip install -q numpy certifi
if command -v caffeinate >/dev/null; then caffeinate -ims "$V/bin/python3" validate_db.py --download --only-icentia; else "$V/bin/python3" validate_db.py --download --only-icentia; fi
echo
read -r -p "Готово. Enter за затваряне"
