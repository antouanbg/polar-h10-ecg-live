#!/bin/bash
# Проверка на алгоритъма върху публичните бази MIT-BIH и INCART (PhysioNet).
# Сваля около 0,9 GB в ~/.polar-h10-validation (еднократно) и смята 5-15 минути.
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }; fi
"$V/bin/python3" -c "import numpy, certifi" 2>/dev/null || "$V/bin/python3" -m pip install -q numpy certifi
if command -v caffeinate >/dev/null; then caffeinate -ims "$V/bin/python3" validate_db.py --download; else "$V/bin/python3" validate_db.py --download; fi
echo
read -r -p "Готово. Enter за затваряне"
