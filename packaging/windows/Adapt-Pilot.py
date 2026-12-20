"""Add installer-specific paths to a staged, checked-out SoLoData snapshot."""

from pathlib import Path
import sys


def replace_once(text, original, replacement):
    if text.count(original) != 1:
        raise ValueError(f"Unexpected SoLoData snapshot. Anchor: {original}")
    return text.replace(original, replacement, 1)


def adapt_app(path):
    source = path.read_text(encoding="utf-8")
    source = replace_once(source, "import argparse\n", "import argparse\nimport os\n")
    source = replace_once(
        source,
        "    preferences = QtCore.QSettings('FiberLab', 'Desktop')",
        "    pilot_data = os.environ.get('SOLODATA_PILOT_USER_DATA')\n"
        "    if pilot_data:\n"
        "        data_root = Path(pilot_data)\n"
        "        preferences = QtCore.QSettings(str(data_root / 'preferences.ini'),\n"
        "                                       QtCore.QSettings.Format.IniFormat)\n"
        "        from src.pilot_defaults import initialize\n"
        "        initialize(preferences)\n"
        "    else:\n"
        "        data_root = root / 'data'\n"
        "        preferences = QtCore.QSettings('FiberLab', 'Desktop')",
    )
    source = replace_once(
        source, "root / 'data' / 'projects' / 'default' / 'project.json'",
        "data_root / 'projects' / 'default' / 'project.json'",
    )
    path.write_text(source, encoding="utf-8", newline="\n")


def adapt_branding(path):
    source = path.read_text(encoding="utf-8")
    anchor_start = "        powershell = Path("
    anchor_end = "        fmt = Guid.from_buffer_copy("
    start = source.index(anchor_start)
    end = source.index(anchor_end, start)
    fallback = "".join("    " + line for line in source[start:end].splitlines(keepends=True))
    source = (
        source[:start]
        + "        pilot_launcher = os.environ.get('SOLODATA_PILOT_LAUNCHER')\n"
        + "        if pilot_launcher:\n"
        + "            command = list2cmdline([pilot_launcher])\n"
        + "        else:\n"
        + fallback
        + source[end:]
    )
    path.write_text(source, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    adapt_app(root / "app.py")
    adapt_branding(root / "src" / "desktop" / "branding.py")
    desktop = root / "src" / "desktop"
    window = desktop / "main_window.py"
    text = window.read_text(encoding="utf8")
    text = replace_once(text, "\nimport math\n", "\nimport math\nimport os\n")
    original = "Path(__file__).resolve().parents[2] / 'data' / 'projects'"
    if text.count(original) != 2:
        raise ValueError("Unexpected project path in main_window.py")
    installed = "Path(os.environ.get('SOLODATA_PILOT_USER_DATA') or (Path(__file__).resolve().parents[2] / 'data')) / 'projects'"
    window.write_text(text.replace(original, installed), encoding="utf8", newline="\n")
    for file in ("help_center.py", "help_walkthrough.py"):
        path = desktop / file
        text = path.read_text(encoding="utf8")
        if "data/projects" not in text:
            raise ValueError(f"Unexpected project path in {file}")
        path.write_text(text.replace("data/projects", "%LOCALAPPDATA%/SoLoData/UserData/projects"), encoding="utf8", newline="\n")
    from shutil import copyfile
    copyfile(Path(__file__).with_name('pilot_defaults.py'), root / 'src' / 'pilot_defaults.py')
    help_file = desktop / 'help_center.py'
    text = help_file.read_text(encoding='utf8')
    anchor = "        _t('SoLoData reopens the last project"
    note = """        _t('In the Windows installation, new projects start with 1024 px tiles and gamma correction off unless you saved a different profile. The reference tables describe the standard catalog. Automatic tube protection is optional. Close SoLoData and run the update under the same Windows account. Project settings and SAM weights are kept. Upgrading from 0.2.0 requires the full installer. Select CUDA to download the new GPU libraries. Use the offline update for compatible later releases or repairs.',
           'В версии для Windows новые проекты используют тайлы 1024 px и отключённую гамма-коррекцию, если вы не сохранили другой профиль. В справочных таблицах приведены стандартные значения. Автозащита трубочек включается по желанию. Для обновления закройте SoLoData и запустите обновление под тем же пользователем Windows. Сохраняются настройки проектов и веса SAM. Для перехода с 0.2.0 нужен полный установщик. Выберите CUDA для загрузки библиотек GPU. Для последующих совместимых версий и восстановления используйте компактное обновление без сети.',
           'בהתקנה של Windows פרויקטים חדשים מתחילים באריחים של 1024 פיקסלים וללא תיקון גמא, אלא אם שמרתם פרופיל אחר. טבלאות העזר מציגות את ערכי הקטלוג הרגיל. הגנה אוטומטית על צינוריות היא אפשרות לבחירה. סגרו את SoLoData והפעילו את העדכון באותו חשבון Windows. הגדרות הפרויקט ומשקלי SAM נשמרים. לשדרוג מגרסה 0.2.0 דרושה התקנה מלאה. בחרו CUDA להורדת הספריות לכרטיס המסך. לעדכונים תואמים בהמשך ולתיקונים השתמשו בחבילת העדכון הלא מקוונת.'),
"""
    help_file.write_text(replace_once(text, anchor, note + anchor), encoding='utf8', newline='\n')
