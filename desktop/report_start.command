#!/bin/bash
# PDF доклад за лекаря от последния запис с Polar H10 (справка, отрязъци, цялата ЕКГ).
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }; fi
"$V/bin/python3" -c "import numpy, matplotlib" 2>/dev/null || "$V/bin/python3" -m pip install -q numpy matplotlib
"$V/bin/python3" ecg_report.py "$@"
echo
read -r -p "Enter за затваряне"
