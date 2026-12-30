#!/bin/bash
# Запис на живо от Polar H10 през Bluetooth. Двоен клик или: bash polar_start.command
cd "$(dirname "$0")" || exit 1
V="$HOME/.helti-venv"
if [ ! -x "$V/bin/python3" ]; then
  echo "Първо пускане: подготвям Python среда в $V ..."
  python3 -m venv "$V" || { echo "Няма python3."; read -r -p "Enter за край"; exit 1; }
fi
"$V/bin/python3" -c "import bleak, bleakheart" 2>/dev/null || "$V/bin/python3" -m pip install -q bleak bleakheart
"$V/bin/python3" -c "import numpy, matplotlib" 2>/dev/null || { echo "Свалям библиотеки за анализа на ЕКГ (еднократно) ..."; "$V/bin/python3" -m pip install -q numpy matplotlib; }
# caffeinate държи Mac-а буден, докато върви записът (за нощен запис: на зарядно)
if command -v caffeinate >/dev/null; then caffeinate -ims "$V/bin/python3" polar_h10_read.py "$@"; else "$V/bin/python3" polar_h10_read.py "$@"; fi
echo
if [ -f ../helti_polar.py ]; then   # само при автора: обновява страницата Helti с доклада и картинката
  echo "Обновявам Helti с ЕКГ доклада и картинката ..."
  "$V/bin/python3" ../helti_polar.py || echo "Докладът не се получи."
fi
echo "Правя PDF за лекаря (справка, отрязъци и цялата ЕКГ) ..."
"$V/bin/python3" ecg_report.py || echo "PDF-ът не се получи."
echo
read -r -p "Enter за затваряне"
