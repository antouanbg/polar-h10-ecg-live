# Компютър (macOS, Linux, Windows) - програмата на Python

Това е частта за компютър от [polar-h10-ecg-live](../README.md). Сегашна версия: 2.4.1.

Запис и анализ на живо на ЕКГ от гръден колан **Polar H10** през Bluetooth на компютъра (macOS, Linux, Windows).
Брои камерните екстрасистоли ("слабите удари"), товара им в проценти, бигеминията и другите показатели от
справката на холтер - докато записва. Свободен софтуер; **не е медицинско изделие**.

## Какво прави

* записва ЕКГ (130 Hz, едно отвеждане), интервалите между ударите и акселерометъра на колана в CSV файлове;
* на екрана, като таблица, която се обновява всяка секунда:
  товар от началото / за 5 мин / за час, време в бигеминия, тригеминия, двойки и серии, камерна тахикардия,
  надкамерни удари, паузи, тахикардия и брадикардия, неравен ритъм, QTc (ориентир), поза и движение,
  товар и бигеминия по поза, състояние на колана (контакт, обърнат, свален);
* сам чака и се свързва наново, ако връзката прекъсне;
* прави PDF за лекаря: справка в реда на холтера, ленти с ЕКГ при 25 mm/s и цялата ЕКГ ред по ред;
* кой удар е камерен решава обучен модел (`pvc_model.json`), проверен върху публични бази - виж
  [VALIDATION.md](VALIDATION.md).

## Пускане

macOS: двоен клик върху `polar_start.command` (първия път сам си слага нужните библиотеки).
Ако системата откаже - `chmod +x *.command` в папката.

На ръка:

    python3 -m pip install bleak bleakheart numpy matplotlib
    python3 polar_h10_read.py              # пише до Ctrl-C
    python3 polar_h10_read.py --simulate   # проба без колан

Коланът трябва да е на гърдите с навлажнени електроди, а приложението на Polar в телефона - затворено.
Файловете отиват в `./recordings` (или в папката от променливата `POLAR_H10_OUT`).

| Файл | Какво е |
|---|---|
| `polar_h10_read.py` | връзката с колана, записът и таблото |
| `ecg_live.py` | намиране на ударите, признаци, броене, събития |
| `pvc_model.json` | обученият модел за камерните удари (градиентни дървета) |
| `rhythm_model.json` | моделите за предсърдно мъждене и за камерно мъждене / бърза камерна тахикардия |
| `ecg_report.py`, `report_start.command` | PDF за лекаря от записаните файлове |
| `validate_db.py`, `validate_start.command`, `icentia_start.command` | проверка върху MIT-BIH, INCART и Icentia11k |
| `ritam_bazi_start.command`, `udari_bazi_start.command` | свалят още бази от PhysioNet (VFDB, CPSC 2021, svdb, ltdb, nsrdb, nstdb) |
| `obuchenie/` | скриптовете, с които са обучени моделите |

## Какво НЕ може

Едно отвеждане при 130 Hz не стига за ST промени (исхемия), за мястото на огнището и за точни ширини на
QRS и QT. Точността върху самия колан не е мерена срещу холтер. Резултатите са за разговор с лекар, не за диагноза.

## Версии

X.Y.Z: Z - поправка, Y - нещо ново, X - нов начин на броене. Историята е в началото на `polar_h10_read.py`.

## Благодарности и лицензи

* [bleakheart](https://github.com/fsmeraldi/bleakheart) (MPL-2.0) и [bleak](https://github.com/hbldh/bleak) - връзката с колана;
* идеи от [OpenHolter](https://github.com/JoonasFI/OpenHolter) (поза по акселерометър, флаг за контакт) и
  [detectPVC](https://github.com/kbroman/detectPVC);
* бази (всички от PhysioNet): MIT-BIH Arrhythmia, St Petersburg INCART, Icentia11k, CPSC 2021, MIT-BIH Malignant
  Ventricular Ectopy (VFDB), MIT-BIH Supraventricular, MIT-BIH Long-Term, MIT-BIH Normal Sinus Rhythm, MIT-BIH Noise Stress Test.
  Кой модел с кои е обучен: [MODELS.md](../MODELS.md).

Кодът е под лиценз MIT. Файловете `pvc_model.json` и `rhythm_model.json` са обучени и върху Icentia11k
(CC BY-NC-SA 4.0) и затова са само за нетърговска употреба - виж [LICENSE](../LICENSE).
