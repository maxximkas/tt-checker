# -*- coding: utf-8 -*-
"""
ТТ.py — журнал NX Open (NX 1980/2000, Python) для формирования технических
требований (ТТ) на сборочных чертежах жгутов и кабелей.

Что делает:
  1. Ищет на чертеже существующую аннотацию (Annotation/Note), помеченную как
     ТТ: ИМЯ объекта teh_treb (у колонок teh_treb2, teh_treb3 — п. 6.3) и/или
     атрибут teh_treb. Имя пишется тем же путём, каким его пишет NX в окне
     «Список объектов -> Свойства -> Имя» (ObjectGeneralPropertiesBuilder — путь
     взят из записанного журнала NX 2000), и обязательно проверяется чтением.
     Если нашла — новых ТТ не создаёт, предлагает ТТ_1.py.
  2. Показывает форму (tkinter) со списком типовых требований
     (tt_base.json рядом с журналом): выбор галочками, значения VVV,
     произвольные дополнительные требования.
  3. Формирует текст по п. 6.5 ГОСТ Р 2.316—2023 (порядок групп, сквозная
     нумерация п. 6.6, без заголовка «Технические требования» — п. 6.9),
     создаёт аннотацию на чертеже и навешивает на неё атрибут teh_treb.
  4. Опционально сохраняет текст ТТ в .txt рядом с журналом.

Запуск: в NX — Сервис (Tools) -> Журнал (Journal) -> Выбрать файл...
Файлы рядом с журналом: tt_base.json (база требований).
Обратный ход — ТТ_1.py: берёт УЖЕ написанные на листе ТТ (выделенные или с
атрибутом teh_treb) и через файл правки приводит их к тем же правилам.
Скрипты Tcl/Tk для формы журнал один раз копирует в папку без кириллицы в пути
(по умолчанию %LOCALAPPDATA%/TT_NX/tt_tcl) — см. раздел «Tcl/Tk для NX» ниже.

Позиция аннотации задаётся константами POS_X/POS_Y (мм, от угла листа;
при необходимости переместить вручную). Стиль текста — текущий стиль
примечаний чертежа (из шаблона).

Разделение длинного текста на колонки — вручную (см. п. 6.3 ГОСТ Р 2.316—2023).
"""

import io
import os
import re
import sys
import json
import shutil
import stat
import tempfile
import textwrap
import datetime
import traceback
import types

import NXOpen
import NXOpen.Annotations
import NXOpen.UF

# ---------------------------------------------------------------- настройки --
ATTR_NAME = "teh_treb"      # атрибут-маркер аннотации ТТ
ATTR_VALUE = "1"
POS_X = 0.0                # мм: ЛЕВЫЙ край блока ТТ — действует при PLACE_ABOVE_TITLE=False
POS_Y = 0.0                # мм: НИЗ блока ТТ — действует при PLACE_ABOVE_TITLE=False
POS_Z = 0.0

# --- система координат -----------------------------------------------------
# Нулевая точка — НИЖНИЙ ЛЕВЫЙ угол формата, X вправо, Y вверх. Проверено замером
# "Информация, зависящая от объекта -> Начало объекта": NX отдаёт координаты рисунка
# КАК ЕСТЬ, никакого перевода нет. Для А3: формат 420 x 297, рамка 20,5 .. 415,292,
# основная надпись 230,5 .. 415,(5+TITLE_H). Те же числа уходят в CreateNote, а
# точность попадания обеспечивает place_exact() (измерил -> сдвинул -> измерил).

EXACT_PLACE = True            # True (включено ПО ФАКТУ ЗАМЕРОВ): переданная CreateNote
                              # точка оказывается НЕ низ-левым углом текста, а его
                              # ЦЕНТРОМ. Два независимых замера на живом чертеже:
                              #   A3: просили (230.0, 78.0) -> низ-лево (132.3, -274.3),
                              #       рамка 195.4 x 704.6; 230-195.4/2 = 132.3,
                              #       78-704.6/2 = -274.3 — схождение до последнего
                              #       разряда.  A2: просили (185,-70) -> (75.786,-210.803),
                              #       что даёт рамку 218.4 x 281.6 мм — та же картина.
                              # ALIGN="BottomLeft" при этом читается обратно как
                              # BottomLeft, но на геометрию рамки НЕ влияет.
                              # Поэтому: создали -> измерили рамку (AskAnnotationTextBox)
                              # -> сдвинули (UF.Drf.SetOrigin) -> снова измерили.
                              # False leave проверочную строку в логе, но блок сядет
                              # центром в искомую точку.
PLACE_TOL_MM = 0.2            # считать попаданием, если остаток меньше этого
PLACE_TRIES = 3               # сколько раз подвигать, потом сдаваться и писать в лог

ALIGN = "BottomLeft"        # точка привязки аннотации: NX по умолчанию цепляет её
                            # ЗА ЦЕНТР, из-за чего блок уезжает на пол-ширины/полувьсоты.
                            # Ставится тем же путём, что в записанном журнале (set_align);
                            # если NX её не примет — place_exact() всё равно дотянет блок
                            # LOW-углом. None — не трогать.
OFFSET_X = 0.0              # ручная доводка в КООРДИНАТАХ ЛИСТА (X вправо, Y вверх).
OFFSET_Y = 0.0              # place_exact обычно делает её ненужной: 0 и есть норма.
SHEET_W_OVERRIDE = None     # если NX не отдаёт размер листа, а надпись в шаблоне
SHEET_H_OVERRIDE = None     # врёт (напр. "Формат A1x3" на листе 841x594) — задать
                            # мм напрямую: 1782.0 / 841.0. Тогда формат не ищется.

# --- привязка к основной надписи (ГОСТ 2.104-2006) и поля рамки (ГОСТ 2.301-68) --
PLACE_ABOVE_TITLE = True    # True — ставить блок НАД основной надписью, координаты
                            # считаются от формата листа; False — POS_X/POS_Y
SHEET_SIZES ={
    # --- Основные форматы (длинная, короткая) ---
    "A0": (1189.0, 841.0),
    "A1": (841.0, 594.0),
    "A2": (594.0, 420.0),
    "A3": (420.0, 297.0),
    "A4": (297.0, 210.0),
    "A5": (210.0, 148.0),
    "A6": (148.0, 105.0),
    "A7": (105.0, 74.0),
    "A8": (74.0, 52.0),
    "A9": (52.0, 37.0),
    "A10": (37.0, 26.0),
    "A11": (26.0, 18.0),
    "A12": (18.0, 13.0),
    "A13": (13.0, 9.0),

    # --- Дополнительные форматы (ГОСТ 2.301, п. 1.3) ---
    # Образуются увеличением короткой стороны основного формата в k раз
    "A0x2": (1682.0, 1189.0),   # 841 × 2 = 1682
    "A0x3": (2523.0, 1189.0),   # 841 × 3 = 2523
    "A1x3": (1782.0, 841.0),    # 594 × 3 = 1782
    "A1x4": (2378.0, 841.0),    # 594 × 4 = 2376 ≈ 2378 (округление по ГОСТ)
    "A2x3": (1260.0, 594.0),    # 420 × 3 = 1260
    "A2x4": (1680.0, 594.0),    # 420 × 4 = 1680
    "A2x5": (2100.0, 594.0),    # 420 × 5 = 2100
    "A3x3": (891.0, 420.0),     # 297 × 3 = 891
    "A3x4": (1188.0, 420.0),    # 297 × 4 = 1188
    "A3x5": (1485.0, 420.0),    # 297 × 5 = 1485
    "A3x6": (1782.0, 420.0),    # 297 × 6 = 1782
    "A3x7": (2079.0, 420.0),    # 297 × 7 = 2079
    "A4x3": (630.0, 297.0),     # 210 × 3 = 630
    "A4x4": (840.0, 297.0),     # 210 × 4 = 840
    "A4x5": (1050.0, 297.0),    # 210 × 5 = 1050
    "A4x6": (1260.0, 297.0),    # 210 × 6 = 1260
    "A4x7": (1470.0, 297.0),    # 210 × 7 = 1470
    "A4x8": (1680.0, 297.0),    # 210 × 8 = 1680
    "A4x9": (1890.0, 297.0),    # 210 × 9 = 1890
}  # длинные стороны
MARGIN_LEFT = 20.0          # левое поле рамки, мм (по ГОСТ 20, остальные 5)
MARGIN = 5.0                # верхнее/нижнее/правое поле рамки, мм
TITLE_W = 185.0             # основная надпись, мм (185 x 60 — по ГОСТ 2.104)
TITLE_H = 68.0
TT_GAP = 5.0                # зазор между надписью и блоком ТТ снизу
MAX_COLUMNS = 0             # 0 = столько колонок, сколько нужно (п. 6.3 ГОСТ
                            # Р 2.316—2023), но не больше сколь влезает ПО ШИРИНЕ
                            # (columns_fit). Число > 0 — жёсткий потолок.
                            # 1 = один блок, растущий ВВЕРХ: на 22 пунктах это 118
                            # строк = 1015 мм, т.е. хвост за пределы листа (замер
                            # 2026-12-09: A1, рамка до 589 мм).
COL_GAP = 5.0               # зазор между колонками (слева от предыдущей)
MAX_WIDTH_MM = TITLE_W - 10   # 175 мм: колонка над надписью с отступом 5 мм с боков
SHEET_LIMIT_MM_FALLBACK = 585.0  # верх рамки, если лист не опознан (для предупреждения)
LETTER_HEIGHT_MM = 5.0        # высота шрифта примечания. НЕ угадывается: читается из
                            # настроек чертежа (SettingsManager -> CreatePreferencesBuilder
                            # -> AnnotationStyle.LetteringStyle.GeneralTextSize; зонд на
                            # живом файле дал 5.0). Это значение — запасное, если
                            # настройки файла не прочитались.
CHAR_WIDTH_RATIO = 0.53     # средняя ширина знака в высотах шрифта; 0.53 было
                            # ПОДОБРАНО ВРУЧНУЮ (2026-12-09), теперь это просто
                            # справка: перенос считается по классам (text_width_mm),
                            # а масштаб классов — TEXT_WIDTH_SCALE. Реальный замер
                            # 2026-12-09 дал 195.4 мм вместо расчётных 173.9 мм.
# --- классы ширин знаков (ГОСТ 2.304-84, шрифт типа B, округлённо) ----------
# Доля высоты шрифта h. Раньше все знаки считались одинаковой ширины — отсюда
# и «одни строки норм, другие с дыркой». Числа инженерные (не построчная выписка
# из стандарта); абсолютный масштаб задаёт TEXT_WIDTH_SCALE.
CHAR_W_SPACE = 0.34         # пробел
CHAR_W_PUNCT = 0.32         # . , : ; ' ( ) « » ! / # % и т. п.
CHAR_W_NARROW = 0.45        # и й л ь ъ ы, l I t 1
CHAR_W_DIGIT = 0.60         # цифры
CHAR_W_LOWER = 0.60         # обычные строчные
CHAR_W_CAP = 0.72           # обычные заглавные
CHAR_W_WIDE = 0.90          # Ш Щ Ж Ф Ю М, & @
TEXT_WIDTH_SCALE = 1.07     # общий множитель к классам ширин. ИЗМЕРЕНО В NX
                            # (2026-12-09, лист A3): самая длинная строка из 82-
                            # строчного блока — развёртка AskAnnotationTextBox дала
                            # 195.4 мм при расчёте по классам 173.9 мм (масштаб был
                            # 0.95) -> 0.95 * 195.4/173.9 = 1.067. Шрифт в NX шире,
                            # чем мои доли по ГОСТ 2.304. Править одно это число по
                            # строке лога "Для калибровки: ..."
W_PUNCT = ".,:;'`’(),[]{}«»“”!-–—_/#%&*+=/\"$№"
W_NARROW = "ийлѣьъыtIli|1'`"
W_WIDE = "ШЩЖФЮМщжфюм&@"
LINE_SPACING = 1.72         # межстрочный шаг В ВЫСОТАХ ШРИФТА, т.е. 8.59 мм/строку.
                            # ИЗМЕРЕНО В NX (2026-12-09): 82 строки = 704.6 мм рамки.
                            # Не путать с GeneralTextLineSpaceFactor = 1.0 из настроек:
                            # NX складывает кегль и межстрочный по-своему, и 1.0 там
                            # отнюдь не "5 мм". Это число задаёт РЕАЛЬНУЮ высоту блока,
                            # т.е. сколько строк влезает над надписью и где предупреждение
                            # "не влезает в рамку". Из чего NX набирает 8.59 — уточнить
                            # замером 1/2/5-строчных аннотаций.
FIRST_LINE_INDENT = "     " # отступ ПЕРВОЙ строки пункта — 5 пробелов
CONTINUE_INDENT = ""        # продолжение пункта (2-я и далее строки) — от левого края
LIST_MARK = "- "            # позиция перечисления внутри пункта — с новой строки
LIST_INDENT = "  "          # продолжение длинной позиции перечисления

try:
    WORK_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    WORK_DIR = os.path.dirname(os.path.abspath(NXOpen.Session.GetSession().ExecutingJournal))

BASE_FILE = os.path.join(WORK_DIR, "tt_base.json")
LOG_FILE = os.path.join(WORK_DIR, "tt_journal.log")   # журнал запуска (чтобы NX ничего не «забыл»)
# (подтип note в UF — UFConstants.UF_draft_note_subtype; константа читается в find_existing_note)

# порядок групп по п. 6.5 ГОСТ Р 2.316—2023 (для справки; в tt_base.json
# элементы уже выстроены в нужном порядке)
GROUP_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "X"]
GROUP_TITLES = {
    "0": "Начало ТТ (до группы 1)",
    "2": "Требования к соединениям", "3": "Размеры", "4": "Расположение элементов",
    "6": "Другие требования к качеству", "7": "Условия и методы испытаний",
    "9": "Маркирование", "13": "Ссылки на другую КД", "X": "Прочие указания",
}

theSession = NXOpen.Session.GetSession()
theUF = NXOpen.UF.UFSession.GetUFSession()
lw = theSession.ListingWindow


def log(msg):
    """Пишет в окно листинга NX и в tt_journal.log рядом с журналом (листинг
    теряется, а файл остаётся — в нём видно, на чём встал запуск)."""
    text = str(msg)
    try:
        lw.WriteLine(text)
    except Exception:
        pass
    try:
        with io.open(LOG_FILE, "a", encoding="utf-8") as f:
            for line in text.splitlines() or [""]:
                f.write("%s | %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), line))
    except Exception:
        pass


# Диалог NX: NXMessageBox доступен НЕ через Session, а через UI — проверено по
# докстрингам, вшитым в nxbin\python\NXOpen.pyd NX 1980: «To obtain an instance
# of this class, refer to NXOpen.UI», и по образцам NX
# (theUI.NXMessageBox.Show("...", NXOpen.NXMessageBox.DialogType.Error, str(ex))).
# DialogType: Error | Warning | Information | Question.
# Question возвращает 1 = Да, 2 = Нет, иначе -2 (текст «be 1 for yes or 2 for no»).
try:
    theUI = NXOpen.UI.GetUI()
except Exception as _e:
    theUI = None


def _dlg(kind):
    try:
        t = NXOpen.NXMessageBox.DialogType
        return getattr(t, kind, getattr(t, "Information", None))
    except Exception:
        return None


def message(title, text, warn=False):
    """Сообщение в диалог NX; всегда дублируется в листинг и tt_journal.log.
    Если диалог недоступен — молча остаёмся только с логом (не роняем журнал)."""
    log("[%s] %s" % (title, text))
    if theUI is None:
        return
    try:
        theUI.NXMessageBox.Show(title, _dlg("Warning" if warn else "Information"), text)
    except Exception as e:
        log("Диалог NX показать не удалось (%r) — только листинг/лог." % (e,))


def confirm(title, text):
    """Да/Нет: True = Да. Если диалог недоступен — True (пользователь уже жму
    «Сформировать»), но случай обязательно пишется в листинг и в tt_journal.log."""
    if theUI is None:
        log("[подтверждение пропущено] %s: %s -> Да" % (title, text))
        return True
    try:
        r = theUI.NXMessageBox.Show(title, _dlg("Question"), text)
    except Exception as e:
        log("[подтверждение пропущено] %s (%r) -> Да" % (title, e))
        return True
    log("[подтверждение] %s -> %s" % (title, "Да" if r == 1 else "Нет" if r == 2 else "код %s" % r))
    return r == 1


# ------------------------------------------------------------- загрузка ТТ --
def group_rank(item):
    """Позиция требования в порядке групп по п. 6.5 ГОСТ Р 2.316—2023."""
    g = str(item.get("group", "X"))
    return GROUP_ORDER.index(g) if g in GROUP_ORDER else len(GROUP_ORDER)


def load_base():
    if not os.path.isfile(BASE_FILE):
        raise IOError("Не найден файл базы требований: %s" % BASE_FILE)
    with open(BASE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("items", [])
    if not items:
        raise ValueError("В tt_base.json нет элементов 'items'")
    # Требования всегда выстраиваем по порядку групп п. 6.5 (внутри группы — по id):
    # в tt_base.json элементы могут быть записаны не по порядку, и тогда форма
    # показывает группу, разорванную пополам, а готовый текст не соответствует п. 6.5.
    ordered = sorted(items, key=lambda it: (group_rank(it), it.get("id", 0)))
    if [it.get("id") for it in ordered] != [it.get("id") for it in items]:
        log("tt_base.json: элементы были не по порядку групп — выстроил по п. 6.5.")
    items = ordered
    unknown = sorted({str(it.get("group", "X")) for it in items} - set(GROUP_ORDER))
    if unknown:
        log("Внимание: в tt_base.json группы %s не из перечня п. 6.5 (%s) — "
            "они поставлены в конец." % ("; ".join(unknown), ", ".join(GROUP_ORDER)))
    return items


def apply_tokens(text, variant, font):
    """Замена VVV: 'вариант VVV' -> 'вариант 2.2'; 'VVV-Пр3' -> '3-Пр3'."""
    if variant:
        text = re.sub(r"(вариант\s+VVV\b)", lambda m: m.group(1).replace("VVV", variant), text)
    if font:
        text = re.sub(r"VVV-Пр3", "%s-Пр3" % font, text)
    return text


WIDTH_SAMPLE = ("абвгдеёжзийклмнопрстуфхцчшщъыьэюя абвдеё 0123456789 "
                "ГОСТ 23586-96, мм (рис. поз.)")   # для средней ширины в лог


def mm_per_char():
    """Средняя ширина одного знака, мм — из ТОЙ ЖЕ модели классов, что считает
    перенос (нужна только чтобы сказать в логе «~N знаков на строку»)."""
    return text_width_mm(WIDTH_SAMPLE) / float(len(WIDTH_SAMPLE))


def chars_per_line():
    """Сколько знаков примерно помещается в MAX_WIDTH_MM (для лога)."""
    return max(20, int(MAX_WIDTH_MM / mm_per_char()))


def char_ratio(ch):
    """Доля высоты шрифта, которую занимает знак (ГОСТ 2.304-84, шрифт типа B,
    округлённо: узкие/обычные/широкие). Порядок проверок важен."""
    if ch == " ":
        return CHAR_W_SPACE
    if ch in W_PUNCT:
        return CHAR_W_PUNCT
    if ch in W_NARROW:
        return CHAR_W_NARROW
    if ch in W_WIDE:
        return CHAR_W_WIDE
    if ch.isdigit():
        return CHAR_W_DIGIT
    if ch.isupper():
        return CHAR_W_CAP
    return CHAR_W_LOWER


def text_width_mm(s):
    """Ширина строки текста в мм: сумма ширин знаков (классы char_ratio) с общим
    множителем TEXT_WIDTH_SCALE. Именно по ней, а не по числу знаков, решается,
    влезает ли слово в строку."""
    return LETTER_HEIGHT_MM * TEXT_WIDTH_SCALE * sum(char_ratio(c) for c in s)


def wrap_item(num, text):
    """Строки одного пункта: '     N текст', первая строка с отступом в 5 пробелов,
    продолжение — от левого края.

    Как режутся строки (откуда берутся пустые куски справа):
      - ширина строки считается В МИЛЛИМЕТРАХ: text_width_mm() = кегль *
        TEXT_WIDTH_SCALE * сумма долей высоты по классам знаков (ГОСТ 2.304, тип B);
        раньше все знаки считались одинаковыми, из-за чего строки из «и, л, ь,
        пробел» недобирали до 40 мм, а строки из «Ш, Щ, Ж, Ф» вылезали за лимит;
      - разбивка ЖАДНАЯ ПО СЛОВАМ: слово целиком уходит на следующую строку, если
        не влезает. Переносов с дефисом НЕ делаем, слова и куски «ГОСТ 23586-96»,
        «(12 ± 2) мм», «шнур-чулком» не рвём;
      - первой строке доступно MAX_WIDTH_MM минус ширина «     N », остальным —
        полный MAX_WIDTH_MM.

    Перевод строки внутри текста = перечисление: текст режется на сегменты, и
    каждый следующий рисуется с новой строки с дефиса (моменты затяжки и пр.):
        2 Моменты затяжки резьбовых соединений:
        - гайки поз. 40 - (4,3±0,45) Н*м;
        - гайки поз. 42 - (0,96±0,1) Н*м.
    Перечисление переносится тем же wrap_par(), только с «- » и отступом
    LIST_INDENT на длинных строках."""
    segs = [x.strip() for x in text.split("\n") if x.strip()]
    if not segs:
        return wrap_par("%s%d " % (FIRST_LINE_INDENT, num), "", CONTINUE_INDENT)
    lines = wrap_par("%s%d " % (FIRST_LINE_INDENT, num), segs[0], CONTINUE_INDENT)
    for seg in segs[1:]:
        lines += wrap_par(LIST_MARK, re.sub(r"^\s*[-\u2013\u2014]\s*", "", seg),
                          LIST_INDENT)
    return lines


def wrap_par(prefix, text, indent="", width=None):
    """Жадный перенос ОДНОГО абзаца: 'prefix' только на первой строке, 'indent' —
    на остальных; всё в пределах width (по умолчанию MAX_WIDTH_MM) мм. Того же
    алгоритма держится wrap_item: слово целиком уходит ниже, если не влезло, а
    width первой строки урезается на ширину prefix. Нужно отдельно от wrap_item,
    чтобы перечисления ('- гайки поз. 40 — 4,3 Н*м') переносились теми же
    правилами, что и обычный текст пункта."""
    width = MAX_WIDTH_MM if width is None else width
    lim_first = max(1.0, width - text_width_mm(prefix))
    lines, cur, cur_w = [], "", 0.0
    for word in re.sub(r"\s+", " ", text).strip().split(" "):
        if not word:
            continue
        add = text_width_mm(word) if not cur else text_width_mm(" " + word)
        limit = lim_first if not lines else width
        if cur and cur_w + add > limit:
            lines.append(cur)
            cur, cur_w = word, text_width_mm(word)
        else:
            cur = (cur + " " + word) if cur else word
            cur_w += add
    if cur:
        lines.append(cur)
    if not lines:
        lines = [""]
    return [prefix + lines[0]] + [indent + ln for ln in lines[1:]]


def build_line_groups(items, variant, font, extra_lines):
    """[(номер, [строки пункта]), ...] — по пунктам, чтобы резать по колонкам,
    не разрывая пункт (п. 6.6: сквозная нумерация)."""
    if isinstance(extra_lines, str):
        extra_lines = [x.strip() for x in extra_lines.splitlines() if x.strip()]
    groups, n = [], 0
    for it in items:
        n += 1
        groups.append((n, wrap_item(n, apply_tokens(it["text"], variant, font))))
    for extra in extra_lines:
        n += 1
        groups.append((n, wrap_item(n, extra)))
    too_wide = [ln for _num, g in groups for ln in g if text_width_mm(ln) > MAX_WIDTH_MM + 0.01]
    if too_wide:
        log("Внимание: %d строк шире %.0f мм (не разбиваемые куски вроде ГОСТ 23586-96,"
            " %.1f мм) — проверить по факту: %r"
            % (len(too_wide), MAX_WIDTH_MM, text_width_mm(too_wide[0]), too_wide[0][:60]))
    return groups


def build_lines(items, variant, font, extra_lines):
    """Список строк аннотации: нумерованные пункты со сквозной нумерацией (п. 6.6),
    каждый пункт — с отступом первой строки, шириной не больше MAX_WIDTH_MM."""
    lines = []
    for _num, g in build_line_groups(items, variant, font, extra_lines):
        lines += g
    return lines


def pack_columns(groups, cap_lines, max_cols=0):
    """Режет пункты по колонкам: пункт целиком (если влезает), в колонке не больше
    cap_lines строк. max_cols — сколько колонок разрешено (0 = сколько угодно);
    если влезает не всё, лишнее дописывается в последнюю — create_note предупредит."""
    cap = max(1, int(cap_lines))
    cols, cur = [], []
    for _num, g in groups:
        pieces = [g] if len(g) <= cap else [g[i:i + cap] for i in range(0, len(g), cap)]
        for piece in pieces:
            if cur and len(cur) + len(piece) > cap:
                if max_cols and len(cols) + 1 >= max_cols:
                    cur = cur + piece          # дальше некуда — растём вниз
                else:
                    cols.append(cur)
                    cur = list(piece)
            else:
                cur = cur + piece
    if cur:
        cols.append(cur)
    return cols


def block_height(n_lines):
    """Высота блока ТТ, мм (для привязки по нижнему левому углу)."""
    return max(1, n_lines) * LETTER_HEIGHT_MM * LINE_SPACING


# ------------------------------------------------ поиск существующих ТТ ------
# --------------------------------------------- маркер блока ТТ: чтение -------
# Как NX хранит и отдаёт «имя объекта» и пользовательский атрибут — по сборкам
# разнится, а молчаливая догадка уже стоила времени: mark_note отрапортовал «имя
# teh_treb установлено», а find_existing_note его не нашёл. Поэтому имя и атрибут
# читаем ВСЕМИ доступными способами (NXOpen-свойства, NXOpen-методы, UF.Obj,
# UF.Attr) и при первом вызове пишем в лог, что именно NX ответил — по этой
# строке видно настоящее имя метода, если какая-то из догадок не совпадёт.
NAME_PROPS = ("Name", "ObjectName", "EntityName", "DisplayableName")
NAME_METHODS = ("GetName", "AskName", "AskObjectName", "AskDisplayableName")
UF_NAME_METHODS = ("AskName", "AskObjectName", "AskDisplayableName")
ATTR_GETTERS = ("GetAttribute", "GetAttributeString", "GetAttributeValue",
                "AskAttribute", "AskAttributeValue")
ATTR_LISTERS = ("GetAttributeNames", "AskAttributeNames", "AskAttrNames")
NAME_FIELDS = ("Title", "AttributeName", "Name", "Identifier",
               "AttributeTitle")   # где в билдере лежит имя атрибута
UF_ATTR_METHODS = ("InquireAttribute", "AskAttributeValue", "AskAttrValue",
                   "AskAttribute", "AskAttributeNames", "AskAttrNames")
_marker_seen = []            # диагностика в лог — один раз за пуск


def note_tag(note):
    """Tag аннотации; None, если объект его не отдаёт (тогда ни измерений, ни
    чтения имени через UF). Нужно и поиску маркера, и секции измерений."""
    try:
        return note.Tag
    except Exception:
        return None


def mark_str(v):
    """Значение, которое NX отдал (строка / NXObject / кортеж out-параметров /
    .NET-массив) -> список строк-кандидатов."""
    if v is None or isinstance(v, (int, float, bool)):
        return []
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            out.extend(mark_str(x))
        return out
    try:
        if type(v).__name__.endswith(("Array", "List")) or hasattr(v, "GetValue"):
            return mark_str(list(v))
    except Exception:
        pass
    try:
        t = str(v).strip()
    except Exception:
        return []
    return [t] if t else []


def mark_hit(s):
    """Наше ли это имя: teh_treb, teh_treb2 (колонки). Регистр не важен (в NX
    имя хранится как ввели — «TEH_TREB»), хвост дописывается руками («TEH_TREB
    ч») — поэтому сравниваем первое слово."""
    t = (s or "").strip().lower()
    if not t:
        return False
    base = ATTR_NAME.lower()
    first = t.split()[0].rstrip(".,;:")
    return first == base or bool(re.match(r"^%s\d+$" % re.escape(base), first))


def _probe(obj, names, args_list, label=""):
    """Методы obj.<name> с разными наборами аргументов; [(откуда, [значения])]."""
    out = []
    for nm in names or ():
        try:
            f = getattr(obj, nm, None)
        except Exception:
            continue
        if f is None or not callable(f):
            continue
        for a in args_list:
            try:
                v = f(*a)
            except Exception:
                continue
            vals = mark_str(v)
            if vals:
                out.append(("%s%s%s" % (label, nm, "()" if a == () else "(...)"), vals))
            break
    return out


def fresh_wrapper(note):
    """Свежая Python-обёртка того же объекта. Нужна потому, что присваивание
    note.Name = "..." может остаться только на обёртке (NX о нём не знает), и
    тогда проверка чтением враньёт: на другой обёртке его не будет."""
    t = note_tag(note)
    if t is None:
        return note
    try:
        o = NXOpen.Utilities.NXObjectManager.Get(t)
        return o if o is not None else note
    except Exception:
        return note


def note_markers(note):
    """Всё, чем блок может оказаться «нашим»: (кандидаты-имена, имена атрибутов,
    {'откуда': 'что отдали'} — для лога). Ничего страшного, если половину способов
    NX не отдаёт: важен результат, а не количество."""
    vals, attrs, whence = [], [], {}
    obj = fresh_wrapper(note)
    own = getattr(obj, "__dict__", {}) or {}
    for nm in NAME_PROPS:                      # свойства
        if nm in own and not hasattr(getattr(type(obj), nm, None), "__get__"):
            # значение присвоено самой Python-обёрткой (note.Name = "..."), а в
            # классе дескриптора нет — NX о таком имени не знает: на другой
            # обёртке того имени не будет. Проверке чтением такое не свидетельство.
            whence["свойство." + nm] = "присвоено в Python, NX о нём не знает"
            continue
        try:
            v = mark_str(getattr(obj, nm, None))
        except Exception:
            v = []
        if v:
            vals.extend(v)
            whence["свойство." + nm] = v[0]
    for nm in NAME_METHODS:                    # методы без аргументов
        for w, v in _probe(obj, (nm,), ((),)):
            vals.extend(v)
            whence[w] = v[0]
    t = note_tag(note)
    if t is not None:                          # UF.Obj: имя объекта
        for w, v in _probe(getattr(theUF, "Obj", None), UF_NAME_METHODS,
                           ((t,), (t, [""])), "UF.Obj."):
            vals.extend(v)
            whence[w] = v[0]
            break
    if t is not None:                          # атрибут по имени
        for w, v in _probe(obj, ATTR_GETTERS, ((ATTR_NAME,),), "атрибут."):
            vals.extend(v)
            whence[w] = v[0]
        for w, v in _probe(obj, ATTR_LISTERS, ((), (t,)), "атрибуты."):
            attrs.extend(v)
            whence[w] = " ".join(v[:12])
        for w, v in _probe(getattr(theUF, "Attr", None), UF_ATTR_METHODS,
                           ((t, ATTR_NAME), (t,), (t, ATTR_NAME, [""])), "UF.Attr."):
            if "Names" in w or "AttrNames" in w:
                attrs.extend(v)
            else:
                vals.extend(v)
            whence[w] = " ".join(v[:12])
    return vals, attrs, whence


def _is_marked(obj):
    """Помечен ли блок как ТТ (teh_treb, teh_treb2, …). Первым делом пишет в лог,
    чем NX отвечает на маркер, — иначе «не найдено» снова останется необъяснимым."""
    vals, attrs, whence = note_markers(obj)
    if not _marker_seen:
        _marker_seen.append(1)
        log("Чем NX отвечает на маркер '%s': %s" % (ATTR_NAME, whence or "ничего не отдаёт"))
    for s in list(vals) + list(attrs):
        if mark_hit(s):
            return True
    if attrs and ATTR_NAME.lower() in [a.strip().lower() for a in attrs]:
        return True
    return False


def _collection_count(coll):
    """Count / len() — в NX Open Python по-разному."""
    for attr in ("Count", "count"):
        try:
            return int(getattr(coll, attr))
        except Exception:
            pass
    try:
        return len(coll)
    except Exception:
        return None


def _collection_items(coll, n):
    """Достаёт элементы коллекции: итератор, Item(i), Item(i+1), coll[i]."""
    try:
        return list(coll), "итератор"
    except Exception:
        pass
    for offset in (0, 1):
        got = []
        try:
            for i in range(n):
                got.append(coll.Item(i + offset))
            if got:
                return got, "Item(%d..)" % offset
        except Exception:
            pass
    got = []
    try:
        for i in range(n):
            got.append(coll[i])
        if got:
            return got, "[]"
    except Exception:
        pass
    return None, None


def iter_notes(part):
    """Список примечаний чертежа + описание, как достали (или (None, причина)).
    Зонд по NX 1980 подтвердил part.Notes (NoteCollection), но НЕ подтвердил,
    как именно он перебирается, и что NXOpen.UF.UFConstants вообще доступен
    (theUF.UFConstants его не даёт), поэтому способов несколько."""
    try:
        notes = part.Notes
    except Exception as e:
        notes = None
        reason = "part.Notes недоступен: %r" % (e,)
    else:
        n = _collection_count(notes)
        items, how = _collection_items(notes, n or 0)     # итератор пробуется в любом случае
        if items:
            try:
                only = [o for o in items if isinstance(o, NXOpen.Annotations.Note)]
                items = only or items
            except Exception:
                pass
            return items, "%s (всего %d)" % (how, len(items))
        reason = "part.Notes (%s шт.) перебрать не вышло" % ("?" if n is None else n)
    # обход через UF: нужна константа подтипа
    try:
        uc = getattr(NXOpen.UF, "UFConstants", None)
        subtype = None
        for name in ("UF_draft_note_subtype", "UF_note_subtype", "UF_obj_note_subtype"):
            v = getattr(uc, name, None) if uc is not None else None
            if v is not None:
                subtype, subtype_name = v, name
                break
        if subtype is None:
            return None, reason + "; в NXOpen.UF.UFConstants нет константы подтипа note"
        out, tag = [], None
        while True:
            tag = theUF.Obj.CycleObjsInPart(part.Tag, subtype, tag)   # None = начать сначала
            if tag in (None, 0):
                break
            try:
                out.append(NXOpen.Utilities.NXObjectManager.Get(tag))
            except Exception:
                pass
        return out, "UF CycleObjsInPart(%s=%s)" % (subtype_name, subtype)
    except Exception as e:
        return None, reason + "; UF-обход не удался: %r" % (e,)


def find_existing_note(part):
    """Ищет аннотацию Note, помеченную как ТТ (Name == ATTR_NAME).
    None возвращает и в случае «проверить не удалось» — тогда это записано в лог."""
    notes, how = iter_notes(part)
    if notes is None:
        log("ВНИМАНИЕ: список примечаний не получен (%s) — существующие ТТ НЕ проверены. "
            "Посмотрите глазами, нет ли на чертеже готовых ТТ." % how)
        return None
    log("Примечания чертежа: %d (%s)" % (len(notes), how))
    for n in notes:
        if _is_marked(n):
            return n
    return None


def is_drawing(part):
    """Чертеж ли это. part.Drafting есть у любого Part (проверено зондом), так что
    ориентироваться на «Drafting is None» нельзя — смотрим на количество листов."""
    try:
        sheets = part.Drafting.Sheets
        n = _collection_count(sheets)
        if n is not None:
            return n > 0, "листов: %d" % n
    except Exception as e:
        return True, "листы не насчитал (%r) — считаю чертежом" % (e,)
    return True, "листов не насчитал — считаю чертежом"


# --------------------------- лист, формат, основная надпись ----------------
# ТТ по ГОСТ Р 2.316—2023 ставят колонкой НАД основной надписью, а та 185x60 и
# стоит в правом нижнем углу ВНУТРИ рамки; рамка — поле 20 мм слева и 5 мм с
# остальных сторон (ГОСТ 2.301-68). Зная формат листа, координаты считаются
# сами; POS_X/POS_Y остаются запасным вариантом (PLACE_ABOVE_TITLE = False).
def _sheet(part):
    """Объект активного листа (или None) — имена в NX Open разные."""
    for how in ("Worksheet", "ActiveSheet"):
        try:
            sh = getattr(part.Drafting.Sheets, how)
            if sh is not None:
                return sh, how
        except Exception:
            pass
    try:
        shs = part.Drafting.Sheets
        n = _collection_count(shs) or 0
        for i in range(n):
            for off in (0, 1):
                try:
                    sh = shs.Item(i + off)
                except Exception:
                    continue
                if sh is not None:
                    return sh, "Item(%d)" % (i + off)
    except Exception:
        pass
    return None, None


_SHEET_ATTRS_LOGGED = False   # чтобы dir(листа) не печатать каждый пуск


def _log_sheet_attrs(sh):
    """Раз на пуск: чем вообще лист обладает. Нужно затем, чтобы узнать, КАК в этом
    NX отдаёт размеры листа (Width/Height его не отдаёт — лист берётся из текста
    'Формат А…', а на дополнительных форматах ГОСТ 2.302 это врёт)."""
    global _SHEET_ATTRS_LOGGED
    if _SHEET_ATTRS_LOGGED:
        return
    _SHEET_ATTRS_LOGGED = True
    try:
        names = [a for a in dir(sh) if not a.startswith("_")]
    except Exception as e:
        log("dir(листа) взять не удалось (%r)" % (e,))
        return
    hot = [a for a in names if re.search(r"siz|wid|heig|dim|outl|bound|max|min|form|edge",
                                         a, re.I)]
    log("Размеров листа NX не отдал. Подходящие по имени: %s" % (", ".join(hot) or "ничего"))
    log("Все атрибуты %s (%d): %s" % (type(sh).__name__, len(names),
                                      ", ".join(names))[:1000])


def size_of_format(name):
    """Размеры формата по имени, включая ДОПОЛНИТЕЛЬНЫЕ форматы ГОСТ 2.302:
    'A1x3' — короткая сторона умножается на 3, длинная остаётся (так A1x2 = A0):
    841 x (594*3) = 841 x 1782. Возвращает (сторона1, сторона2) или None."""
    m = re.match(r"^(A\d+)(?:[x\u0445*\u00d7](\d+))?$", str(name).strip(), re.I)
    if not m:
        return None
    base = SHEET_SIZES.get(m.group(1).upper())
    if not base:
        return None
    long_, short = max(base), min(base)
    n = int(m.group(2) or 1)
    return (long_, short * n)


def columns_fit(tb, x):
    """Сколько колонок по MAX_WIDTH_MM (с COL_GAP между) встаёт на листе, если
    правая стоит над основной надписью, её левый край — x."""
    span = x + MAX_WIDTH_MM - (tb["frame_left"] if tb else MARGIN_LEFT)
    return max(1, int((span + COL_GAP) / (MAX_WIDTH_MM + COL_GAP)))


def _sheet_size(sh):
    """Размеры листа в мм, если NX их отдаёт (имена по шаблону разные)."""
    for wn, hn in (("Width", "Height"), ("SheetWidth", "SheetHeight"), ("W", "H")):
        try:
            w, h = getattr(sh, wn), getattr(sh, hn)
            if w and h:
                return float(w), float(h), "%s/%s" % (wn, hn)
        except Exception:
            continue
    try:                                    # Size может быть парой
        s = getattr(sh, "Size")
        return float(s[0]), float(s[1]), "Size"
    except Exception:
        return None, None, None


def _format_from_notes(part):
    """Ищет на листе текст 'формат А3' (в шаблонах это обычно примечание)."""
    notes, how = iter_notes(part)
    if not notes:
        return None, "примечаний не достали (%s)" % how
    rx = re.compile(r"формат\s*[\u0410\u0430Aa]\s*([0-4])\s*(?:[x\u0445*\u00d7]\s*(\d+))?",
                    re.IGNORECASE)
    for n in notes:
        try:
            txt = n.GetText()
        except Exception:
            continue
        if isinstance(txt, (list, tuple)):
            txt = " ".join(str(x) for x in txt)
        m = rx.search(str(txt))
        if m:
            name = "A" + m.group(1)
            if m.group(2) and int(m.group(2)) > 1:
                name += "x%d" % int(m.group(2))    # дополнительный формат ГОСТ 2.302
            return name, "текст на листе %r" % (str(txt)[:60],)
    return None, "среди %d примечаний текста 'формат А_' нет" % len(notes)


def sheet_format(part):
    """(формат, ширина, высота, как узнали). Ориентация — как реально лежит лист.
    Источник: 1) SHEET_W_OVERRIDE/SHEET_H_OVERRIDE; 2) размеры листа от NX;
    3) текст 'формат А…' на листе (в т.ч. множитель: 'A1x3' = 841x1782)."""
    if SHEET_W_OVERRIDE and SHEET_H_OVERRIDE:
        return ("вручную", float(SHEET_W_OVERRIDE), float(SHEET_H_OVERRIDE),
                "задано вручную: SHEET_W_OVERRIDE/SHEET_H_OVERRIDE в ТТ.py")
    sh, show = _sheet(part)
    w = h = None
    how = "лист не найден"
    if sh is not None:
        w, h, how = _sheet_size(sh)
        if not w:
            how = "лист %s, размеры от него не получены" % show
            _log_sheet_attrs(sh)
    if not w:
        fmt, why = _format_from_notes(part)
        if fmt:
            size = size_of_format(fmt)
            if not size:
                return fmt, None, None, "%s; формата %s нет в SHEET_SIZES" % (why, fmt)
            w, h = max(size), min(size)         # ориентация принята горизонтальной
            extra = ("; множитель ГОСТ 2.302: %g x %g" % size) if "x" in fmt else ""
            return fmt, w, h, ("%s%s; ориентация ПРИНЯТА горизонтальной — если лист"
                               " повёрнут, задать SHEET_W_OVERRIDE/SHEET_H_OVERRIDE"
                               % (why, extra))
        return None, None, None, "ни размеров листа, ни надписи о формате: %s; %s" % (how, why)
    best, bestd = None, None
    for name, (a, b) in SHEET_SIZES.items():
        for cand in ((a, b), (b, a)):
            d = abs(cand[0] - w) + abs(cand[1] - h)
            if bestd is None or d < bestd:
                best, bestd = name, d
    note = "" if (bestd or 0) < 5 else " (ни основной, ни кратный ему формат не совпал)"
    return best, w, h, "размеры листа от NX: %.0f x %.0f (%s)%s" % (w, h, how, note)


def title_block_rect(part):
    """Прямоугольник основной надписи TITLE_W x TITLE_H в правом нижнем углу рамки."""
    fmt, W, H, how = sheet_format(part)
    if not W:
        return None
    x2 = W - MARGIN
    return {"fmt": fmt, "W": W, "H": H, "how": how,
            "x1": x2 - TITLE_W, "y1": MARGIN, "x2": x2, "y2": MARGIN + TITLE_H,
            "frame_left": MARGIN_LEFT, "frame_top": H - MARGIN,
            "frame_right": W - MARGIN, "frame_bottom": MARGIN}


def tt_placement(part):
    """Точка вставки блока ТТ над основной надписью (x — левый край колонки,
    y — низ блока) либо None, если лист не опознан."""
    tb = title_block_rect(part)
    if tb is None:
        return None
    # левый край — ровно по основной надписи (x1 = ширина листа - 5 - 185); на А4
    # проверенное положение — с отступом 5 мм от надписи
    x = tb["x1"] + (MARGIN if tb["fmt"] == "A4" else 0.0)
    y = tb["y2"] + TT_GAP                 # низ блока = верх надписи + зазор
    return {"x": x, "y": y, "tb": tb}     # OFFSET_X/OFFSET_Y добавляет create_note


# ---------------------------------------------- метрики текста из файла ---
def read_lettering(part):
    """Вытаскивает метрики текста из НАСТРОЕК ЧЕРТЕЖА (они приходят из шаблона),
    чтобы не жить угаданными LETTER_HEIGHT_MM / LINE_SPACING. Путь — из записанного
    в NX журнала (Настройки -> Черчение -> Текст -> Основной -> Высота):

        part.SettingsManager.CreatePreferencesBuilder()
            .AnnotationStyle.LetteringStyle.GeneralTextSize            = 5.0
            .AnnotationStyle.LetteringStyle.GeneralTextLineSpaceFactor = 1.0

    Только ЧИТАЕМ: Commit() не вызываем, в finally — Destroy(), файл не меняется.
    Из файла берётся ВЫСОТА ШРИФТА (GeneralTextSize). Межстрочный шаг из файла НЕ
    берётся: GeneralTextLineSpaceFactor — это не миллиметры (см. LINE_SPACING).
    Возвращает строку-источник для лога."""
    global LETTER_HEIGHT_MM, LINE_SPACING
    b, got = None, []
    try:
        b = part.SettingsManager.CreatePreferencesBuilder()
        st = b.AnnotationStyle.LetteringStyle
        try:
            size = float(st.GeneralTextSize)
            if 0.5 < size < 50.0:
                LETTER_HEIGHT_MM = size
                got.append("GeneralTextSize=%g" % size)
            else:
                log("GeneralTextSize=%g выглядит дико — оставляю %.1f" % (size, LETTER_HEIGHT_MM))
        except Exception as e:
            log("GeneralTextSize не прочитался (%r) — работаю с LETTER_HEIGHT_MM=%.1f"
                % (e, LETTER_HEIGHT_MM))
        try:
            f = float(st.GeneralTextLineSpaceFactor)
            # СПРАВКА, не расчёт. Замер 2026-12-09: при GeneralTextLineSpaceFactor
            # = 1.0 и кегле 5 мм 82 строки развернулись в 704.6 мм, т.е. 8.59 мм/
            # строку = 1.72 кегля. Реальный шаг задаёт LINE_SPACING (калибруется
            # по строке лога "Для калибровки"), поэтому сюда ничего не пишем.
            got.append("GeneralTextLineSpaceFactor=%g (справка; в расчёт высоты идёт"
                       " LINE_SPACING=%.2f -> %.2f мм/строку)" % (f, LINE_SPACING,
                                                                  LETTER_HEIGHT_MM * LINE_SPACING))
        except Exception as e:
            log("GeneralTextLineSpaceFactor не прочитался (%r) — не страшно, он ни на"
                " что не влияет" % (e,))
        for nm in ("GeneralTextCharSpaceFactor", "GeneralTextAspectRatio", "GeneralTextFont",
                   "GeneralTextItalicized"):
            try:
                got.append("%s=%s" % (nm, getattr(st, nm)))
            except Exception:
                pass
    except Exception as e:
        log("Настройки чертежа не прочитались (%r) — беру LETTER_HEIGHT_MM=%.1f,"
            " LINE_SPACING=%.2f из настроек ТТ.py." % (e, LETTER_HEIGHT_MM, LINE_SPACING))
    finally:
        try:
            if b is not None:
                b.Destroy()          # БЕЗ Commit() — ничего не меняем
        except Exception:
            pass
    return ", ".join(got) if got else "значения по умолчанию ТТ.py"


# ------------------------------------------------------- Tcl/Tk для NX -----
# Python из комплекта NX (nxbin\python) собран с tkinter, но:
#   1) NX не кладёт скрипты Tcl/Tk (init.tcl / tk.tcl) туда, где их ищет
#      интерпретатор -> "Can't find a usable init.tcl";
#   2) скрипты Tcl/Tk в NX (POSTBUILD\tcl\share, MACH\auxiliary\tcl) — версии
#      8.6.7 и требуют «ровно 8.6.7», а DLL, к которой привязан tkinter
#      (nxbin\python\tcl86t.dll), — 8.6.9 -> "version conflict for package Tcl".
# Лечение: один раз копируем скрипты Tcl/Tk из NX в каталог tt_tcl и ослабляем
# в копии проверку версии; Tcl на неё указывает через TCL_LIBRARY / TK_LIBRARY.
#   3) ВАЖНО: Tcl 8.6 читает переменные окружения в кодовой странице ANSI, а
#      внутренние строки — UTF-8, поэтому кириллица в TCL_LIBRARY/TK_LIBRARY
#      портится ("D:\ИИ\выпуск" -> "D:\ÈÈ\âûïóñê") и init.tcl не находится.
#      Поэтому скрипты кладём по пути ТОЛЬКО из ASCII-символов (папка с
#      кириллицей не годится -> %LOCALAPPDATA%\TT_NX, %SystemRoot%\Temp).
# Проверено на NX 1980.
TCL_DIRNAME = "tt_tcl"
TCL_ROOTS_SUBDIR = os.path.join("TT_NX", TCL_DIRNAME)   # путь в TEMP
_TCL_REQ = (r"package\s+require\s+-exact\s+Tcl\s+8\.6\.\d+", "package require Tcl 8.6")
_TK_REQ = (r"package\s+require\s+-exact\s+Tk\s+8\.6\.\d+", "package require Tk 8.6")


def is_ascii_path(p):
    """True, если путь можно передать Tcl (в нём нет не-ASCII символов)."""
    try:
        p.encode("ascii")
        return True
    except (UnicodeEncodeError, AttributeError):
        return False


def tcl_root_candidates():
    """Куда кладём tt_tcl. Первый ASCII-путь = используется."""
    raw = [os.path.join(WORK_DIR, TCL_DIRNAME)]
    for var in ("LOCALAPPDATA", "APPDATA", "TEMP", "TMP"):
        v = os.environ.get(var)
        if v:
            raw.append(os.path.join(v, TCL_ROOTS_SUBDIR))
    raw.append(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp", TCL_ROOTS_SUBDIR))
    raw.append(os.path.join(tempfile.gettempdir(), TCL_ROOTS_SUBDIR))
    out = []
    for c in raw:
        c = os.path.normpath(c)
        if c not in out and is_ascii_path(c):
            out.append(c)
    return out


def _nx_roots():
    """Возможные каталоги установки NX (уровень ...\\NX1980)."""
    cands = [os.environ.get(v) for v in ("UGII_BASE_DIR", "NX_BASE_DIR", "UGII_ROOT_DIR")]
    cands += [getattr(sys, "prefix", ""), getattr(sys, "exec_prefix", ""),
              os.path.dirname(sys.executable or ""), os.path.dirname(os.__file__)]
    found = []
    for c in cands:
        c = os.path.normpath(c or "")
        for _ in range(5):
            if not c or c in ("\\", "/"):
                break
            subs = [d.lower() for d in os.listdir(c)] if os.path.isdir(c) else []
            looks_like_nx = ("nxbin" in subs) or re.match(r"^nx\d{4}$", os.path.basename(c).lower())
            if looks_like_nx:
                if c not in found:
                    found.append(c)
                break
            c = os.path.dirname(c)
    return found


def _shallow_find(root_dir, fname, max_depth=5):
    """Ищет файл fname не глубже max_depth уровней (для редких вариантов установки)."""
    if not os.path.isdir(root_dir):
        return None
    base_depth = os.path.normpath(root_dir).count(os.sep)
    for dir_path, dirs, files in os.walk(root_dir):
        if os.path.normpath(dir_path).count(os.sep) - base_depth >= max_depth:
            dirs[:] = []
            continue
        if fname in files:
            return os.path.normpath(dir_path)
    return None


def _tcl_src_dirs():
    """Находит в NX исходные скрипты Tcl/Tk: (tcl8.6, tk8.6) или (None, None)."""
    known_shares = (os.path.join("POSTBUILD", "tcl", "share"),
                    os.path.join("MACH", "auxiliary", "tcl", "library"),
                    os.path.join("MACH", "auxiliary", "tcl", "lib"),
                    os.path.join("SIMULATION", "samcef", "Exec"))
    roots = _nx_roots()
    for base in roots:
        for share in known_shares:
            tcl, tk = (os.path.join(base, share, "tcl8.6"), os.path.join(base, share, "tk8.6"))
            if os.path.isfile(os.path.join(tcl, "init.tcl")) and os.path.isfile(os.path.join(tk, "tk.tcl")):
                return tcl, tk
    for base in roots:                      # последний шанс: ищем по дереву NX
        tcl, tk = _shallow_find(base, "init.tcl"), _shallow_find(base, "tk.tcl")
        if tcl and tk:
            return tcl, tk
    return None, None


def _unreadOnly(tree):
    for root_dir, dirs, files in os.walk(tree):
        for name in dirs + files:
            p = os.path.join(root_dir, name)
            try:
                os.chmod(p, stat.S_IWRITE)
            except OSError:
                pass


def _patch_version_check(dst_root):
    """Слабляет проверку версии: 'package require -exact Tcl 8.6.7' -> 'package require Tcl 8.6'."""
    for sub, fname, (rx, rep) in (("tcl8.6", "init.tcl", _TCL_REQ), ("tk8.6", "tk.tcl", _TK_REQ)):
        p = os.path.join(dst_root, sub, fname)
        with io.open(p, encoding="utf-8", errors="replace") as f:
            text = f.read()
        patched = re.sub(rx, rep, text, count=1)
        if patched == text:
            raise RuntimeError("в %s не найдена строка проверки версии" % p)
        with io.open(p, "w", encoding="utf-8") as f:
            f.write(patched)


def _tcl_pair_ok(root):
    tcl, tk = os.path.join(root, "tcl8.6"), os.path.join(root, "tk8.6")
    if os.path.isfile(os.path.join(tcl, "init.tcl")) and os.path.isfile(os.path.join(tk, "tk.tcl")):
        return tcl, tk
    return None, None


def _build_tcl_tree(root, src_tcl, src_tk):
    """Копия скриптов Tcl/Tk с ослабленной проверкой версии (атомарно: tmp -> root)."""
    tmp = root + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    parent = os.path.dirname(root)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    os.makedirs(tmp)
    shutil.copytree(src_tcl, os.path.join(tmp, "tcl8.6"))
    shutil.copytree(src_tk, os.path.join(tmp, "tk8.6"))
    _unreadOnly(tmp)
    _patch_version_check(tmp)
    shutil.rmtree(root, ignore_errors=True)
    os.rename(tmp, root)


def ensure_tcl_tree():
    """Готовит tt_tcl\\{tcl8.6,tk8.6} в ASCII-путь; (None, None) если не вышло."""
    usable = tcl_root_candidates()
    if not usable:
        log("Нет ни одного пути без кириллицы для скриптов Tcl/Tk — форма недоступна.")
        return None, None
    for root in usable:                      # уже готово?
        pair = _tcl_pair_ok(root)
        if pair[0]:
            return pair
    src_tcl, src_tk = _tcl_src_dirs()
    if not src_tcl:
        log("Скрипты Tcl/Tk в установке NX не найдены (искали POSTBUILD\\tcl\\share).")
        return None, None
    if not is_ascii_path(WORK_DIR):
        log("Папка журнала с кириллицей (%s) — Tcl такой путь не читает, кладу скрипты в ASCII-путь." % WORK_DIR)
    for root in usable:
        try:
            log("Первое воспроизведение: копию скриптов Tcl/Tk готовлю в %s ..." % root)
            _build_tcl_tree(root, src_tcl, src_tk)
            pair = _tcl_pair_ok(root)
            if pair[0]:
                log("Готово: Tcl/Tk для формы в %s" % root)
                return pair
        except Exception as e:
            log("В %s записать не удалось (%r), пробую следующее место..." % (root, e))
            shutil.rmtree(root + ".tmp", ignore_errors=True)
    return None, None


def setup_tcl_env():
    """Указывает Tcl/Tk на подготовленную копию. Возвращает True при успехе."""
    tcl, tk = ensure_tcl_tree()
    if not tcl:
        return False
    tcl, tk = tcl.replace("\\", "/"), tk.replace("\\", "/")   # Tcl prefers '/'
    os.environ["TCL_LIBRARY"] = tcl
    os.environ["TK_LIBRARY"] = tk
    log("TCL_LIBRARY = %s%s" % (tcl, "" if is_ascii_path(tcl) else "  !!! в пути кириллица"))
    log("TK_LIBRARY  = %s" % tk)
    return True


def _restore_tcl_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


# --------------------------------------------------------------- форма UI ----
WRAP_CHARS = 105          # знаков в строке текста требования при ручном переносе


def wrap_text(s, width=WRAP_CHARS, indent="     "):
    """Перенос длинного текста вручную (для Tk, где у checkbutton нет -wraplength)."""
    return "\n".join(textwrap.wrap(s, width=width, subsequent_indent=indent))


def probe_check_options(root, ttk):
    """Какие необязательные опции принимает ttk::checkbutton в этом Tk.
    В Tk 8.6.7 (скрипты NX) у checkbutton НЕТ -wraplength/-justify/-anchor
    (они есть у ttk::label), поэтому без пробера форма падает «unknown option».
    root обязателен: ttk.Checkbutton() без master создаёт НОВОЕ окно Tk.
    Возвращает (kwargs, manual_wrap)."""
    kwargs = {}
    probe = ttk.Checkbutton(root)
    for opt, val in (("wraplength", 940), ("justify", "left"), ("anchor", "w")):
        try:
            probe.configure(**{opt: val})
            kwargs[opt] = val
        except Exception:
            pass
    try:
        probe.destroy()
    except Exception:
        pass
    return kwargs, ("wraplength" not in kwargs)


# -------------------------------- Tk-окна, переживающие запуск журнала ------
# NX НЕ перезапускает Python-интерпретатор между запусками журнала. Если запуск
# сорвался (исключение при сборке формы), объект Tk остаётся живым, и его окно
# (ещё и с -topmost) висит над NX пустым и ни на что не отвечает. Поэтому:
#   (а) окно создаётся сразу скрытым (withdraw) и показывается только когда
#       форма собрана целиком; (б) все наши Roots пишутся в реестр в sys.modules
#       (он переживает запуск), и в начале работы закрывается всё, что осталось
#       от прошлых запусков.
STATE_MODULE = "tt_nx_state"
FORM_TITLE = "Формирование ТТ — жгут / кабель (ГОСТ Р 2.316—2023 п.6.5)"
SWEEP_ORPHAN_TK = True     # 1 = закрывать осиротевшие Tk-окна этого процесса


def sweep_orphan_tk_windows():
    """Закрывает Tk-окна, оставшиеся от запусков СТАРОЙ версии журнала (когда их
    ещё негде было запомнить): пустые, -topmost, поверх всего NX.
    Консервативно: только класс TkTopLevel, только СВОЙ процесс (nx.exe), только
    с «пустым» заголовком (""/"tk") или заголовком нашей формы. Окна других
    программ не трогает никогда; отказ от ctypes молча пропускает зачистку.
    Закрытие — DestroyWindow: WM_CLOSE/SC_CLOSE Tk-окно не закрывает (проверено),
    а DestroyWindow убирает окно сразу и не ломает брошенный Tcl-интерпретатор."""
    if not SWEEP_ORPHAN_TK:
        return 0
    try:
        import ctypes
        import ctypes.wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        my_pid = int(kernel32.GetCurrentProcessId())
        EMPTY_TITLES = ("", "tk", ".")
        closed = []

        def visit(hwnd, lparam):
            try:
                cls = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, cls, 64)
                if cls.value != "TkTopLevel" or not user32.IsWindowVisible(hwnd):
                    return True
                pid = ctypes.wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if int(pid.value) != my_pid:
                    return True
                title = ctypes.create_unicode_buffer(200)
                user32.GetWindowTextW(hwnd, title, 200)
                t = title.value.strip()
                if t not in EMPTY_TITLES and t != FORM_TITLE:
                    return True                    # чужое Tk-окно — не трогаем
                user32.DestroyWindow(hwnd)          # WM_CLOSE Tk не слушает
                closed.append(hwnd)
            except Exception:
                pass
            return True

        user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND,
                                             ctypes.wintypes.LPARAM)(visit), 0)
        if closed:
            log("Закрыто %d осиротевших Tk-окна (остаток от прежних запусков)" % len(closed))
        return len(closed)
    except Exception as e:
        log("Зачистка осиротевших Tk-окон не удалась: %r" % (e,))
        return 0


def state():
    """Хранилище, живущее между запусками журнала (тот же Python-интерпретатор)."""
    m = sys.modules.get(STATE_MODULE)
    if m is None:
        m = types.ModuleType(STATE_MODULE)
        m.roots = []
        sys.modules[STATE_MODULE] = m
    return m


def close_root(root):
    """Тихо гасит Tk-root: сначала прячем, потом разрушаем."""
    for act in ("withdraw", "destroy"):
        try:
            getattr(root, act)()
        except Exception:
            pass


def close_stale_roots():
    """Закрывает Tk-окна, оставшиеся от предыдущих (сорванных) запусков журнала."""
    st = state()
    n = 0
    for r in list(st.roots):
        close_root(r)
        n += 1
    st.roots = []
    try:
        import tkinter
        if getattr(tkinter, "_default_root", None) is not None:
            close_root(tkinter._default_root)
            tkinter._default_root = None
            n += 1
    except Exception:
        pass
    if n:
        log("Закрыто пустых окон Tk от прошлых запусков журнала: %d" % n)
    sweep_orphan_tk_windows()   # плюс то, что осталось от старой версии журнала


def form_defaults(items, why):
    """Запасной вариант без окна: только флаги 'default' из tt_base.json."""
    message("Форма недоступна",
            "%s\n\nБудут выбраны требования по умолчанию (флаги 'default' из "
            "tt_base.json), VVV без изменений." % why, warn=True)
    return {
        "selected": {it["id"] for it in items if it.get("default")},
        "variant": "", "font": "", "extras": [], "export": True,
    }


def make_tk_root(tk):
    """Создаёт СКРЫТОЕ окно Tk; при первой неудаче повторяет без переменных окружения."""
    close_stale_roots()
    env_saved = {k: os.environ.get(k) for k in ("TCL_LIBRARY", "TK_LIBRARY")}
    setup_tcl_env()
    try:
        root = tk.Tk()
    except Exception as e:
        log("tk.Tk() с TCL_LIBRARY/TK_LIBRARY не удалось (%s); повторяю без них..." % e)
        for k in ("TCL_LIBRARY", "TK_LIBRARY"):
            os.environ.pop(k, None)
        try:
            root = tk.Tk()
        except Exception as e2:
            _restore_tcl_env(env_saved)
            raise
    try:
        root.withdraw()          # пустое окно не мелькнёт и не останется, если сборка упадёт
    except Exception:
        pass
    state().roots.append(root)   # закроем в следующем запуске, если этот сорвётся
    return root, env_saved


def show_form(items):
    """Возвращает dict(selected=set(ids), variant=str, font=str, extras=[..],
    export=bool) или None при отмене. При недоступности tkinter — defaults."""
    try:
        import tkinter as tk
        from tkinter import ttk, scrolledtext
    except Exception as e:
        return form_defaults(items, "tkinter не импортируется: %r" % (e,))

    result = {}

    try:
        root, env_saved = make_tk_root(tk)
    except Exception as e:
        return form_defaults(items,
                             "Окно параметров не открывается (Tcl/Tk в NX недоступен):\n%s" % e)

    root.title(FORM_TITLE)
    root.geometry("1000x680")

    top = ttk.Frame(root, padding=6)
    top.pack(fill="x")
    ttk.Label(top, text="Вариант ГОСТ 23586-96 (VVV):").grid(row=0, column=0, sticky="w")
    var_entry = ttk.Entry(top, width=8)
    var_entry.grid(row=0, column=1, sticky="w")
    var_entry.insert(0, "2.2")
    ttk.Label(top, text="Шрифт маркировки (VVV-Пр3):").grid(row=0, column=2, sticky="w", padx=(12, 0))
    font_entry = ttk.Entry(top, width=8)
    font_entry.grid(row=0, column=3, sticky="w")
    font_entry.insert(0, "3")
    export_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(top, text="Экспорт ТТ в .txt", variable=export_var).grid(row=0, column=4, padx=(12, 0))

    body = ttk.Frame(root, padding=(6, 0))
    body.pack(fill="both", expand=True)

    canvas = tk.Canvas(body, highlightthickness=0)
    vsb = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
    inner = ttk.Frame(canvas)
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
    canvas.configure(yscrollcommand=vsb.set)
    canvas.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")

    vars_map = {}
    check_kwargs, manual_wrap = probe_check_options(root, ttk)
    if manual_wrap:
        log("Tk: ttk::checkbutton без -wraplength, переношу текст вручную (по %d знаков)." % WRAP_CHARS)
    cur_group = None
    for it in items:
        g = it.get("group", "X")
        if g != cur_group:
            cur_group = g
            ttk.Label(inner, text="Группа %s. %s" % (g, GROUP_TITLES.get(g, "")),
                      foreground="#0a4a8a").pack(anchor="w", pady=(8, 2))
        v = tk.BooleanVar(value=bool(it.get("default")))
        vars_map[it["id"]] = v
        mark = "★ " if it.get("rec") else "   "
        short = re.sub(r"\s+", " ", it["text"])
        if len(short) > 150:
            short = short[:150] + "…"
        label = "%s[%d] %s" % (mark, it["id"], short)
        if manual_wrap:
            label = wrap_text(label)
        cb = ttk.Checkbutton(inner, text=label, variable=v, **check_kwargs)
        cb.pack(anchor="w")

    mid = ttk.Frame(root, padding=6)
    mid.pack(fill="x")
    ttk.Label(mid, text="Дополнительные требования (по одному в строке, добавляются в конец):").pack(anchor="w")
    extra = scrolledtext.ScrolledText(root, height=5)
    extra.pack(fill="x", padx=6)

    def select_all(val):
        for v in vars_map.values():
            v.set(val)

    btns = ttk.Frame(root, padding=8)
    btns.pack(fill="x")
    ttk.Button(btns, text="Выбрать все", command=lambda: select_all(True)).pack(side="left")
    ttk.Button(btns, text="Снять все", command=lambda: select_all(False)).pack(side="left", padx=6)

    def on_ok():
        extras = [ln.strip() for ln in extra.get("1.0", "end").splitlines() if ln.strip()]
        result.update({
            "selected": {i for i, v in vars_map.items() if v.get()},
            "variant": var_entry.get().strip(),
            "font": font_entry.get().strip(),
            "extras": extras,
            "export": bool(export_var.get()),
        })
        root.destroy()

    ttk.Button(btns, text="Сформировать", command=on_ok).pack(side="right")
    ttk.Button(btns, text="Отмена", command=root.destroy).pack(side="right", padx=6)

    # Показываем окно только когда форма собрана целиком (до этого оно withdraw'нуто).
    root.protocol("WM_DELETE_WINDOW", root.destroy)   # крестик = Отмена
    try:
        root.attributes("-topmost", True)             # иначе теряется за окнами NX
    except Exception:
        pass
    root.deiconify()
    root.lift()
    try:
        root.focus_force()
    except Exception:
        pass

    try:
        root.mainloop()
    finally:
        close_root(root)
        if root in state().roots:
            state().roots.remove(root)
        _restore_tcl_env(env_saved)
    return result or None


# ------------------------------------------------------ создание аннотации ---
def note_orientation():
    """Горизонтальная ориентация примечания. Зондом не проверялось, ка exactly
    называется член NXOpen.AxisOrientation, поэтому берём первое доступное."""
    ao = getattr(NXOpen, "AxisOrientation", None)
    for name in ("Horizontal", "AxisHorizontal", "Infer"):
        try:
            v = getattr(ao, name, None)
            if v is not None:
                return v, name
        except Exception:
            pass
    try:
        return ao.ValueOf(0), "ValueOf(0)"
    except Exception as e:
        log("Ориентацию примечания определить не удалось (%r) — передаю None." % (e,))
        return None, "None"


def fmt_pt(v):
    """Точка в читаемом виде (Point3d / список / кортеж)."""
    try:
        if hasattr(v, "x"):
            return "(%.1f, %.1f, %.1f)" % (v.x, v.y, v.z)
        if isinstance(v, (list, tuple)) and len(v) == 3:
            return "(%.1f, %.1f, %.1f)" % tuple(float(a) for a in v)
    except Exception:
        pass
    return str(v)


def pt_xy(v):
    """Из точки (Point3d / список / кортеж) -> (x, y) либо None."""
    try:
        if hasattr(v, "x"):
            return float(v.x), float(v.y)
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            return float(v[0]), float(v[1])
    except Exception:
        pass
    return None


# ------------------------------------------- измерение и точная привязка ---
# В NX 1980 у NXOpen.Annotations.Note НЕТ ни Origin, ни GetBoundingBox (проверено
# журналом), зато на UF.Drf есть пара измерительных вызовов:
#   AskOrigin(annotation)            -> начало аннотации, "with respect to drawing
#                                       coordinates" (т.е. координаты рисунка)
#   SetOrigin(annotation, newOrigin) -> передвигает аннотацию
#   AskAnnotationTextBox(annotation) -> (upperLeft, length, height) — рамка текста
# Поэтому размещение делается ЗАМКНУТЫМ КОНТУРОМ: измерил -> сдвинул -> измерил.
# Он не требует угадывать, какой угол NX считает точкой привязки и в какой он
# системе: важно только, чтобы SetOrigin двигал на то же число, что показывает
# AskOrigin (проверяется повторным измерением).
_drf_bad = set()


def drf(method, *args):
    """(ok, value) для NXOpen.UF.Drf.<method>(*args). ok=False — метода нет или
    он бросил (пишется в лог один раз, чтобы не заспамить)."""
    obj = getattr(theUF, "Drf", None)
    f = getattr(obj, method, None) if obj is not None else None
    if f is None:
        if method not in _drf_bad:
            _drf_bad.add(method)
            log("UF.Drf.%s в этой сборке не найден" % method)
        return False, None
    try:
        return True, f(*args)
    except Exception as e:
        if method not in _drf_bad:
            _drf_bad.add(method)
            log("UF.Drf.%s вернул ошибку: %r" % (method, e))
        return False, None


def uf_origin(note):
    """Начало аннотации в координатах рисунка, либо None."""
    t = note_tag(note)
    if t is None:
        return None
    ok, v = drf("AskOrigin", t)
    return pt_xy(v) if ok else None


def uf_set_origin(note, x, y):
    t = note_tag(note)
    if t is None:
        return False
    ok, _ = drf("SetOrigin", t, [float(x), float(y), float(POS_Z)])
    return ok


def uf_textbox(note):
    """(левый, нижний, ширина, высота) рамки текста в координатах рисунка, либо None.
    AskAnnotationTextBox отдаёт ВЕРХНИЙ левый угол + длину + высоту."""
    t = note_tag(note)
    if t is None:
        return None
    ok, r = drf("AskAnnotationTextBox", t)
    if not ok or r is None:
        return None
    try:
        ul, length, height = r[0], float(r[1]), float(r[2])
        ux, uy = float(ul[0]), float(ul[1])
        return (ux, uy - abs(height), abs(length), abs(height))
    except Exception:
        log("Не разобрал AskAnnotationTextBox: %r" % (r,))
        return None


def place_exact(note, bx, by):
    """Ставит НИЗ-ЛЕВЫЙ угол текста блока точно в (bx, by) — координаты рисунка.
    Возвращает (описание последнего замера, остаток (dx, dy)); остаток None —
    попали в допуск либо сдвиг недоступен; (None, None) — измерять нечем."""
    for i in range(PLACE_TRIES + 1):
        box = uf_textbox(note)
        if box is not None:
            dx, dy = bx - box[0], by - box[1]
            meas = "текст %.1f x %.1f мм, низ-лево (%.1f, %.1f)" % (box[2], box[3], box[0], box[1])
        else:
            o = uf_origin(note)
            if o is None:
                return None, None                 # измерять нечем — наружу
            dx, dy = bx - o[0], by - o[1]
            meas = "начало (%.1f, %.1f); рамку текста NX не отдал" % (o[0], o[1])
        if (dx * dx + dy * dy) ** 0.5 <= PLACE_TOL_MM:
            return meas, None
        if i == PLACE_TRIES:
            return meas, (dx, dy)
        o = uf_origin(note)
        if o is None or not uf_set_origin(note, o[0] + dx, o[1] + dy):
            return meas, (dx, dy)
    return meas, (dx, dy)


def read_note_position(note):
    """Где аннотация по мнению NX — чтобы каждая проверка привязки не требовала
    отдельного зонда. (None, None), если NX позицию не отдаёт."""
    for n in ("Origin", "EditingOrigin"):
        try:
            return getattr(note, n), n
        except Exception:
            pass
    annot = getattr(theUF, "Annot", None)
    for n in ("AskAnnotationDisplayingOrigin", "AskObjectDisplayingOrigin", "AskAnnotationOrigin"):
        f = getattr(annot, n, None) if annot is not None else None
        if f is None:
            continue
        try:
            out = [0.0, 0.0, 0.0]
            f(note.Tag, out)
            return out, "UF.Annot." + n
        except Exception:
            continue
    o = uf_origin(note)                 # UF.Drf.AskOrigin — координаты рисунка
    if o is not None:
        return [o[0], o[1], 0.0], "UF.Drf.AskOrigin"
    return None, None


def align_name(ap, value):
    """Имя значения AlignmentPosition: NX отдаёт число (например 7), и по нему не
    понять, что реально выставилось."""
    for n in dir(ap):
        if n.startswith("_"):
            continue
        try:
            if getattr(ap, n) == value:
                return n
        except Exception:
            pass
    return str(value)


def set_align(part, note, align=None):
    """Меняет точку привязки аннотации. Путь — ровно из записанного в NX журнала
    (Изменить -> Параметры -> Позиция выравнивания):
        workPart.SettingsManager.CreateAnnotationEditSettingsBuilder([note])
            .AnnotationStyle.LetteringStyle.AlignPosition
                = NXOpen.Annotations.AlignmentPosition.BottomLeft
        .Commit() / .Destroy()
    Возвращает (успех, что выставилось фактически)."""
    a = ALIGN if align is None else align
    ap = getattr(NXOpen.Annotations, "AlignmentPosition", None)
    if not a or ap is None:
        log("Выравнивание менять нечем (ALIGN=%r, AlignmentPosition: %s)"
            % (a, "есть" if ap is not None else "НЕТ В БИНДИНГЕ"))
        return False, None
    val = getattr(ap, a, None)
    if val is None:
        log("AlignmentPosition.%s нет; доступны: %s" % (a, [x for x in dir(ap) if not x.startswith("_")]))
        return False, None
    try:
        theSession.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "ТТ: позиция привязки")
    except Exception:
        pass
    b = None
    try:
        b = part.SettingsManager.CreateAnnotationEditSettingsBuilder([note])
        try:
            part.SettingsManager.ProcessForMultipleObjectsSettings([b])
        except Exception:
            pass                      # нужно для диалога, журналу обычно не мешает
        b.AnnotationStyle.LetteringStyle.AlignPosition = val
        b.Commit()
        got = a
        try:
            got = align_name(ap, b.AnnotationStyle.LetteringStyle.AlignPosition)
        except Exception:
            pass
        return True, got
    except Exception as e:
        log("Задать выравнивание %s не удалось: %r" % (a, e))
        return False, None
    finally:
        try:
            if b is not None:
                b.Destroy()
        except Exception:
            pass


def measure_note(note):
    """Фактические границы блока -> (ширина, высота, (левый, нижний), чем мерили).
    Нужно для калибровки TEXT_WIDTH_SCALE / LINE_SPACING; ни на что не влияет. Сначала
    GetBoundingBox (в NX 1980 его у Note нет), потом UF.Drf.AskAnnotationTextBox."""
    why = ""
    try:
        lo, hi = note.GetBoundingBox()[0], note.GetBoundingBox()[1]
        return (abs(float(hi[0]) - float(lo[0])), abs(float(hi[1]) - float(lo[1])),
                (min(float(lo[0]), float(hi[0])), min(float(lo[1]), float(hi[1]))),
                "GetBoundingBox")
    except Exception as e:
        why = "GetBoundingBox недоступен (%r)" % (e,)
    box = uf_textbox(note)
    if box:
        return box[2], box[3], (box[0], box[1]), "UF.Drf.AskAnnotationTextBox"
    return None, None, None, why + "; UF.Drf.AskAnnotationTextBox тоже не отдал"


def open_undo(what):
    """Метка отмены ПЕРЕД тем, как трогать чертёж: весь шаг журнала снимается
    одной Ctrl+Z. Без неё каждая смена текста — отдельный шаг отмены, и отменять
    пришлось бы по колонке. Метка видимая — её видно в «Правка -> Отменить».
    Не вышло — говорим прямо: тогда отмена будет по частям."""
    try:
        sess = NXOpen.Session.GetSession()
        # в NX Visible лежит в NXOpen.Session.MarkVisibility; в части сборок — на
        # самой сессии, поэтому пробуем и там, и там
        mv = getattr(sess, "MarkVisibility", None) or \
            getattr(NXOpen.Session, "MarkVisibility", None)
        sess.SetUndoMark(mv.Visible, what)
        log("Метка отмены: \"%s\" — снять одной Ctrl+Z" % what)
        return True
    except Exception as e:
        log("Метку отмены поставить не удалось (%r) — Ctrl+Z будет снимать по"
            " одному шагу, а не всё сразу." % (e,))
        return False


JUSTIFY = "Justified"       # выключка строк по ширине; "" — не трогать
JUST_ENUMS = ("JustificationType", "TextJustificationType", "Justification")
JUST_PROPS = ("Justification", "TextJustification", "Justify")


def enum_name(cls, value):
    """Имя члена enum по его значению (NX возвращает числа)."""
    try:
        v = int(value)
    except Exception:
        return str(value)
    for n in dir(cls):
        if n.startswith("_"):
            continue
        try:
            if int(getattr(cls, n)) == v:
                return n
        except Exception:
            pass
    return str(value)


def justify_value(nx):
    """Найти в биндинге NX значение «по ширине»: имена enum по версиям плавают."""
    ann = getattr(nx, "Annotations", None)
    for en in JUST_ENUMS:
        cls = getattr(ann, en, None)
        if cls is None:
            continue
        for mem in dir(cls):
            m = mem.lower()
            if ("justif" in m or m == "full") and not any(
                    k in m for k in ("left", "right", "center", "top", "bottom")):
                return getattr(cls, mem), "%s.%s" % (en, mem), cls
    return None, None, None


def justify_note(part, note):
    """Выключка строк по ширине — тем же AnnotationEditSettingsBuilder, что и
    точка привязки. Возвращает (успех, пояснение); не умеем — пишет в лог,
    что именно есть в биндинге, чтобы было чем править JUSTIFY/JUST_ENUMS."""
    if not JUSTIFY:
        return False, "JUSTIFY пуст — выключку не трогаем"
    val, how, cls = justify_value(NXOpen)
    if val is None:
        near = [x for x in dir(NXOpen.Annotations) if "just" in x.lower()]
        return False, ("значения «по ширине» в биндинге нет (похожее: %s) —"
                      " поставьте выключку вручную или в шаблоне"
                      % (", ".join(near) or "нет ничего"))
    b = None
    try:
        b = part.SettingsManager.CreateAnnotationEditSettingsBuilder([note])
        try:
            part.SettingsManager.ProcessForMultipleObjectsSettings([b])
        except Exception:
            pass
        st = b.AnnotationStyle.LetteringStyle
        for prop in JUST_PROPS:
            if hasattr(st, prop):
                setattr(st, prop, val)
                b.Commit()
                try:
                    got = enum_name(cls, getattr(st, prop))
                except Exception:
                    got = how
                return True, "%s = %s" % (prop, got)
        return False, ("в LetteringStyle нет %s; похожее: %s"
                       % ("/".join(JUST_PROPS),
                          ", ".join(a for a in dir(st)
                                    if "just" in a.lower() or "text" in a.lower())
                          or "нет ничего"))
    except Exception as e:
        return False, "исключение %r" % (e,)
    finally:
        try:
            if b is not None:
                b.Destroy()
        except Exception:
            pass


def create_note(part, lines, place=None):
    """part.Annotations.CreateNote(textLines, origin, orientation, None, None).
    ПОДТВЕРЖДЕНО ЗОНДОМ В NX 1980: -> NXOpen.Annotations.Note,
    versionadded NX3.0.0, license drafting; None -> настройки по умолчанию.
    place — результат tt_placement() в координатах рисунка: x — левый край блока,
    y — его НИЗ; точка вставки — тот же низ-левый угол. Если place нет — POS_X/POS_Y."""
    x = (place["x"] if place else POS_X) + OFFSET_X
    y0 = (place["y"] if place else POS_Y) + OFFSET_Y   # где должен быть НИЗ блока
    n = len(lines)
    h = block_height(n)
    frame_top = (place["tb"]["frame_top"] if place else SHEET_LIMIT_MM_FALLBACK)
    log("Блок ТТ: %d строк; ширина <= %.0f мм (~%d знаков), высота ~%.1f мм"
        % (n, MAX_WIDTH_MM, chars_per_line(), h))
    log("Точка вставки (он же низ-левый угол текста): (%.1f, %.1f)" % (x, y0))
    top, bottom = y0 + h, y0
    if top > frame_top or bottom < MARGIN:
        over = max(top - frame_top, MARGIN - bottom)
        log("ВНИМАНИЕ: блок ТТ (низ %.1f, верх ~%.1f) не влезает в рамку (полоса %.1f .. %.1f)."
            " Перевисает ~%.0f мм (~%d строк). Варианты: снять часть требований в форме,"
            " разбить на две колонки (п. 6.3 ГОСТ Р 2.316—2023) или уменьшить"
            " LETTER_HEIGHT_MM." % (bottom, top, MARGIN, frame_top, over,
                                    int(over / (LETTER_HEIGHT_MM * LINE_SPACING)) + 1))
    orient, oname = note_orientation()
    note = part.Annotations.CreateNote(lines, NXOpen.Point3d(x, y0, POS_Z),
                                       orient, None, None)
    if ALIGN:
        applied, real = set_align(part, note)
        if applied:
            log("Позиция привязки: %s" % real)
        elif EXACT_PLACE:
            log("Выравнивание НЕ применено — позицию доведёт place_exact()")
        else:
            log("Выравнивание НЕ применено: блок сядет центром в точку.")
    okj, howj = justify_note(part, note)
    log("Выключка строк: %s" % (howj if okj else "не задана: " + howj))
    if EXACT_PLACE:
        try:
            meas, resid = place_exact(note, x, y0)      # низ-левый угол текста = (x, y0)
        except Exception as e:
            log("Доводить позицию нечем (place_exact): %r" % (e,))
            meas, resid = None, None
        if meas is None:
            log("Измерить аннотацию нечем (ни UF.Drf.AskOrigin, ни AskAnnotationTextBox)"
                " — низ-лево (%.1f, %.1f) проверяем глазами." % (x, y0))
        elif resid is None:
            log("Село как просили: %s" % meas)
        else:
            log("Мимо %+.1f / %+.1f мм после %d попыток UF.Drf.SetOrigin: %s; цель —"
                " низ-левый угол (%.1f, %.1f)" % (resid[0], resid[1], PLACE_TRIES, meas, x, y0))
    pos, howp = read_note_position(note)
    if pos is not None:
        xy = pt_xy(pos)
        if xy:
            log("Начало аннотации по NX: %s (%s); просили точку (%.1f, %.1f);"
                " %+.1f / %+.1f мм" % (fmt_pt(pos), howp, x, y0, xy[0] - x, xy[1] - y0))
    try:
        w, hh, corner, how = measure_note(note)
    except Exception as e:
        w, hh, corner, how = None, None, None, "исключение %r" % (e,)
    if w:
        ok = ("в лимит %.0f мм укладывается" % MAX_WIDTH_MM if w <= MAX_WIDTH_MM + 0.01
              else "ШИРЕ лимита %.0f мм: уменьшите TEXT_WIDTH_SCALE или LETTER_HEIGHT_MM" % MAX_WIDTH_MM)
        log("Фактические размеры блока: %.1f x %.1f мм (%s) — %s" % (w, hh, how, ok))
        if corner and not EXACT_PLACE:
            log("Низ-левый угол текста: %.1f, %.1f (цель %.1f, %.1f); %+.1f / %+.1f мм"
                % (corner[0], corner[1], x, y0, corner[0] - x, corner[1] - y0))
        if hh and n:
            wide = max(lines, key=text_width_mm)   # самая широкая В ММ, а не в знаках
            model_w = text_width_mm(wide)
            line_meas = hh / float(n)
            log("Для калибровки: по самой длинной строке измерено %.1f мм, расчёт по"
                " классам — %.1f мм -> TEXT_WIDTH_SCALE = %.3f (сейчас %.2f); строка"
                " %.2f мм -> LINE_SPACING = %.2f (сейчас %.2f). Шире лимита — масштаб"
                " меньше, большая дырка справа — больше"
                % (w, model_w, TEXT_WIDTH_SCALE * ((w / model_w) if model_w else 0.0),
                   TEXT_WIDTH_SCALE, line_meas, line_meas / LETTER_HEIGHT_MM, LINE_SPACING))
    else:
        log("Размеры блока измерить не удалось (%s) — ширина контролируется знакоместами;"
            " замерьте блоком 'Анализ -> Расстояние' и поправьте TEXT_WIDTH_SCALE." % how)
    return note


def set_object_name(part, note, name):
    """Переименовать объект — ровно тем путём, каким это делает NX в окне
    «Список объектов -> Свойства -> Имя». Путь взят из записанного в NX 2000
    журнала (Инструменты -> Запись журнала), см. также GetSelectedTaggedObject:

        objects1[0] = theUI.SelectionManager.GetSelectedTaggedObject(0)
        b = workPart.PropertiesManager.CreateObjectGeneralPropertiesBuilder(objects1)
        b.Name = "TEH_TREB"
        nXObject1 = b.Commit()
        theSession.UpdateManager.DoUpdate(theSession.GetNewestUndoMark(Visible))

    note.Name = "..." так не работает: присваивание может остаться только на
    Python-обёртке, и NX про новое имя не узнает. Возвращает [что пробовали]."""
    tried = []
    try:
        pm = part.PropertiesManager
    except Exception as e:
        return ["part.PropertiesManager -> %r" % (e,)]
    if pm is None:
        return ["part.PropertiesManager = None"]
    create = getattr(pm, "CreateObjectGeneralPropertiesBuilder", None)
    if create is None:
        return ["в PropertiesManager нет CreateObjectGeneralPropertiesBuilder"]
    b = None
    try:
        b = create([note])
    except Exception as e:
        tried.append("CreateObjectGeneralPropertiesBuilder([note]) -> %r" % (e,))
        try:                                 # вдруг просит список тегов
            b = create([note_tag(note)])
            tried.append("CreateObjectGeneralPropertiesBuilder([tag]) ok")
        except Exception as e2:
            tried.append("([tag]) -> %r" % (e2,))
    if b is None:
        return tried
    try:
        b.Name = name
        for extra, val in (("NameLocationSpecified", False), ("Index", 1)):
            try:
                setattr(b, extra, val)       # как в записанном журнале
            except Exception:
                pass
        b.Commit()
        tried.append("ObjectGeneralPropertiesBuilder.Commit")
        try:
            mv = getattr(theSession, "MarkVisibility", None) or \
                getattr(NXOpen.Session, "MarkVisibility", None)
            theSession.UpdateManager.DoUpdate(
                theSession.GetNewestUndoMark(mv.Visible))
        except Exception:
            pass                             # обновление экрана — не важно
    except Exception as e:
        tried.append("ObjectGeneralPropertiesBuilder -> %r" % (e,))
    finally:
        try:
            b.Destroy()
        except Exception:
            pass
    return tried


def _attr_name_value():
    """Значение DataTypeOptions.String (тип атрибута из окна «Замечание свойства»)."""
    for cls in ("AttributePropertiesBaseBuilder", "AttributePropertiesBuilder"):
        opts = getattr(getattr(NXOpen, cls, None), "DataTypeOptions", None)
        v = getattr(opts, "String", None) if opts is not None else None
        if v is not None:
            return v
    return None


def define_string_attribute(part, note, name):
    """Определить строковый атрибут объекта (то же, что окно «Замечание
    свойства»): NX требует, чтобы имя атрибута было определено, прежде чем на
    объект повесить значение. Тот же журнал NX 2000:

        b = theSession.AttributeManager.CreateAttributePropertiesBuilder(
                workPart, objects, NXOpen.AttributePropertiesBuilder.OperationType.NotSet)
        b.DataType = NXOpen.AttributePropertiesBaseBuilder.DataTypeOptions.String
        b.SetAttributeObjects(objects)
        b.Commit()

    Название атрибута в разных сборках лежит в разных свойствах, поэтому
    перебираем NAME_FIELDS: что-то одно обязано откликнуться, и это пишется в
    лог. Не вышло — говорим прямо: тогда остаётся имя объекта (его поиск
    работает)."""
    tried = []
    am = getattr(theSession, "AttributeManager", None)
    create = getattr(am, "CreateAttributePropertiesBuilder", None) if am else None
    if create is None:
        return ["в Session нет AttributeManager.CreateAttributePropertiesBuilder"], False
    objs = [note]
    op = None
    apt = getattr(NXOpen, "AttributePropertiesBuilder", None)
    op = getattr(getattr(apt, "OperationType", None), "NotSet", None)
    b = None
    for args in ((part, objs, op), (part, objs)):
        try:
            b = create(*args)
            break
        except Exception as e:
            tried.append("CreateAttributePropertiesBuilder%r -> %r" % (args, e))
    if b is None:
        return tried, False
    ok = False
    try:
        dv = _attr_name_value()
        if dv is not None:
            try:
                b.DataType = dv            # строковый атрибут
            except Exception as e:
                tried.append("DataType -> %r" % (e,))
        for prop in NAME_FIELDS:
            try:
                setattr(b, prop, name)
                tried.append("%s = '%s'" % (prop, name))
                ok = True
                break
            except Exception:
                continue
        if not ok:
            tried.append("в билдере нет поля для имени атрибута (пробовали %s)"
                         % "/".join(NAME_FIELDS))
        f = getattr(b, "SetAttributeObjects", None)
        if f is not None:
            try:
                f(objs)
            except Exception as e:
                tried.append("SetAttributeObjects -> %r" % (e,))
        b.Commit()
        tried.append("AttributePropertiesBuilder.Commit")
        ok = True
    except Exception as e:
        tried.append("AttributePropertiesBuilder -> %r" % (e,))
    finally:
        try:
            b.Destroy()
        except Exception:
            pass
    return tried, ok


def mark_note(note, name=None):
    """Маркер ТТ: ИМЯ объекта + атрибут teh_treb. У колонок имена teh_treb,
    teh_treb2, teh_treb3 (в файле они уникальны).

    Порядок важен. Первым — UF.Obj.SetName / NXOpen.SetName: они пишут в сам
    объект. Свойство note.Name пробует ПОСЛЕДНИМ: оно может «приняться» и не
    бросить исключений, оставшись только на Python-обёртке, — тогда журнал
    рапортует «имя установлено», а NX о нём ничего не знает (так и было).
    Поэтому результат проверяется ЧТЕНИЕМ через note_markers(), причём на свежей
    обёртке объекта; рапортуем только то, что прочитали."""
    name = name or ATTR_NAME
    tried, t = [], note_tag(note)
    tag = getattr(note, "Tag", t)          # Tag есть не у всякой обёртки
    try:
        part = theSession.Parts.Work
    except Exception as e:
        part = None
        tried.append("Parts.Work -> %r" % (e,))
    if part is not None:                   # путь окна «Свойства -> Имя» (NX 2000)
        tried += set_object_name(part, note, name)
    for nm in ("SetName", "SetObjectName"):       # UF: пишем в сам объект
        f = getattr(getattr(theUF, "Obj", None), nm, None)
        if f is None:
            continue
        for args in ((t, name), (tag, name)):
            try:
                f(*args)
                tried.append("UF.Obj." + nm)
                break
            except Exception as e:
                tried.append("UF.Obj.%s -> %r" % (nm, e))
    for nm in ("SetName", "SetObjectName"):              # NXOpen-метод, если есть
        f = getattr(note, nm, None)
        if f is None or not callable(f):
            continue
        for args in ((name,), (t, name)):
            try:
                f(*args)
                tried.append("note." + nm + "()")
                break
            except Exception as e:
                tried.append("note.%s -> %r" % (nm, e))
    try:                                                 # свойство — в последнюю очередь
        note.Name = name
        tried.append("note.Name =")
    except Exception as e:
        tried.append("note.Name = -> %r" % (e,))
    vals, attrs, whence = note_markers(note)
    named = any(mark_hit(x) for x in vals)
    attr = False
    for attempt in (1, 2):
        if attr:
            break
        try:
            note.SetAttribute(ATTR_NAME, ATTR_VALUE)
            vals2, attrs2, _w2 = note_markers(note)
            attr = (ATTR_NAME.lower() in [a.strip().lower() for a in attrs2] or
                    any(mark_hit(x) for x in vals2))
            if not attr:
                tried.append("SetAttribute записан, но обратно не читается")
        except Exception as e:
            tried.append("SetAttribute -> %r" % (e,))
        if not attr and attempt == 1 and part is not None:
            # NX не принимает атрибут, которого нет в списке атрибутов файла:
            # определяем его (окно «Замечание свойства») и пробуем ещё раз
            d_tried, ok = define_string_attribute(part, note, ATTR_NAME)
            tried += d_tried
            if not ok:
                break
    log("Маркер '%s': записано %s; читаемость: имя=%s, атрибут=%s%s"
        % (name, ", ".join(tried) or "ничем", named, attr,
           "; NX отвечает: %s" % (whence or "ничего") if not (named or attr) else ""))
    return named, attr


# -------------------------------------------------------------------- main ---
def run():
    """Точка входа: любая ошибка -> внятное сообщение + traceback в листинге."""
    try:
        run_body()
    except Exception:
        try:                       # только прячем: разрушать Tk внутри обработки
            import tkinter         # ошибки, пока NX в промежуточном состоянии, опасно
            if getattr(tkinter, "_default_root", None) is not None:
                tkinter._default_root.withdraw()
        except Exception:
            pass
        tb = traceback.format_exc()
        log(tb)
        try:
            message("ТТ.py: ошибка", tb[-900:], warn=True)
        except Exception:
            pass


def run_body():
    lw.Open()
    log("\n" + "=" * 62)
    log("=== ТТ.py: формирование технических требований (пуск) ===")

    part = theSession.Parts.Work
    if part is None:
        message("ТТ.py", "Нет активного файла.", warn=True)
        return
    drawing, why = is_drawing(part)
    log("Активный файл: %s (%s)" % (getattr(part, "LeafPartName", "?"), why))
    if not drawing:
        message("ТТ.py", "Активный файл — не чертеж (%s). Запустите журнал на чертеже." % why, warn=True)
        return

    # метрики текста — из настроек файла (шаблона), а не из угаданных констант:
    # от них зависят и перенос по ширине, и оценка "влезает/не влезает"
    src = read_lettering(part)
    log("Шрифт примечания: %.1f мм, межстрочный %.2g (%s) -> %.2f мм/строка,"
        " %d знаков на %.0f мм" % (LETTER_HEIGHT_MM, LINE_SPACING, src,
                                   LETTER_HEIGHT_MM * LINE_SPACING, chars_per_line(),
                                   MAX_WIDTH_MM))

    old = find_existing_note(part)
    if old is not None:
        message("ТТ.py",
                "На чертеже уже есть ТТ (аннотация с атрибутом '%s').\n"
                "Новые ТТ не создаются. Привести существующие к правилам (порядок"
                " по п. 6.5, нумерация, орфография) — журнал ТТ_1.py: выделите"
                " примечание мышкой и запустите его." % ATTR_NAME,
                warn=True)
        log("Найдена существующая аннотация ТТ, id=%s" % old.JournalIdentifier)
        return

    items = load_base()
    form = show_form(items)
    if not form:
        log("Отменено пользователем.")
        return
    selected = form.get("selected", set())
    if not selected:
        message("ТТ.py", "Не выбрано ни одного требования. Действий не выполнено.", warn=True)
        return

    chosen = [it for it in items if it["id"] in selected]
    # порядок групп по п. 6.5 (load_base уже выстроил, здесь — страховка)
    ranks = [group_rank(it) for it in chosen]
    if ranks != sorted(ranks):
        log("Порядок групп по п. 6.5 оказался нарушен — исправил сортировкой.")
        chosen = sorted(chosen, key=lambda it: (group_rank(it), it.get("id", 0)))
    missed_rec = [it["id"] for it in items if it.get("rec") and it["id"] not in selected]
    if missed_rec and not confirm("ТТ.py",
            "Не выбраны рекомендованные пункты: %s.\nФормировать без них?" % ", ".join(map(str, missed_rec))):
        log("Отменено на подтверждении.")
        return

    groups = build_line_groups(chosen, form.get("variant", ""), form.get("font", ""),
                               form.get("extras", []))
    lines = [ln for _n, g in groups for ln in g]
    for ln in lines:
        log(ln)

    # Сначала экспорт, потом аннотация: если API NX на этот раз не даст создать
    # примечание, текст ТТ всё равно остаётся на руках (в прошлый раз при ошибке
    # CreateNote не было ни того, ни другого).
    out = ""
    if form.get("export"):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = os.path.join(WORK_DIR, "TT_export_%s.txt" % stamp)
        try:
            with open(out, "w", encoding="utf-8") as f:
                f.write("Технические требования\n")
                for ln in lines:
                    f.write(ln + "\n")
            log("Экспорт: %s" % out)
        except Exception as e:
            message("ТТ.py", "Экспорт в .txt не получился: %r" % (e,), warn=True)
            out = ""

    place = None
    if PLACE_ABOVE_TITLE:
        try:
            place = tt_placement(part)
        except Exception as e:
            log("Привязку к основной надписи посчитать не удалось (%r) — работаю по POS_X/POS_Y." % (e,))
        if place:
            tb = place["tb"]
            log("Лист: формат %s, %.0f x %.0f мм — %s"
                % (tb["fmt"], tb["W"], tb["H"], tb["how"]))
            log("Основная надпись %.0f x %.0f: x %.1f .. %.1f, y %.1f .. %.1f; рамка: x %.1f .. %.1f, y %.1f .. %.1f"
                % (TITLE_W, TITLE_H, tb["x1"], tb["x2"], tb["y1"], tb["y2"],
                   tb["frame_left"], tb["frame_right"], tb["frame_bottom"], tb["frame_top"]))
            log("Колонка ТТ: левый край %.1f, ширина %.0f, низ %.1f"
                % (place["x"], MAX_WIDTH_MM, place["y"]))
        else:
            message("ТТ.py",
                    "Формат листа определить не удалось — ТТ встанут в POS_X/POS_Y\n"
                    "(сейчас %.1f, %.1f). Проверьте, есть ли на листе текст 'формат А…'."
                    % (POS_X, POS_Y), warn=True)
    else:
        log("PLACE_ABOVE_TITLE = False — привязка по POS_X/POS_Y (%.1f, %.1f)" % (POS_X, POS_Y))

    # Разбивка на колонки (п. 6.3): емкость рамки над основной надписью + сколько
    # колонок встаёт по ШИРИНЕ листа
    cap = 10 ** 6
    fit, band = 0, 0.0
    if place:
        line_h = LETTER_HEIGHT_MM * LINE_SPACING
        band = place["tb"]["frame_top"] - place["y"]
        cap = max(1, int(band / line_h))
        fit = columns_fit(place["tb"], place["x"])
    allow = fit
    if MAX_COLUMNS > 0:
        allow = min(allow, MAX_COLUMNS) if allow else MAX_COLUMNS
    columns = pack_columns(groups, cap, 0)          # сколько нужно вовсе
    if allow and len(columns) > allow:
        log("ВНИМАНИЕ: по высоте нужно %d колонок(ки), а разрешено/влезает %d (полоса"
            " %.0f мм / %.2f мм = %d строк на колонку; по ширине встаёт %d,"
            " MAX_COLUMNS=%s) — лишнее дорастёт ВВЕРХ за лист. Снять требования"
            " в форме, уменьшить LETTER_HEIGHT_MM (сейчас %.1f) или формат крупнее."
            % (len(columns), allow, band, LETTER_HEIGHT_MM * LINE_SPACING, cap, fit,
               MAX_COLUMNS or "не ограничен", LETTER_HEIGHT_MM))
        columns = pack_columns(groups, cap, allow)
    log("Помещение: %d строк; полоса над надписью %.0f мм -> %d строк на колонку;"
        " по ширине встаёт %d колонок(ки), MAX_COLUMNS=%s -> колонок %d"
        % (len(lines), band, cap, fit, MAX_COLUMNS or "не ограничен", len(columns)))

    notes = []
    open_undo("ТТ.py: ТТ на лист")
    for i, col in enumerate(columns):
        p2 = dict(place) if place else None
        if p2 and i:
            p2["x"] = place["x"] - i * (MAX_WIDTH_MM + COL_GAP)
            left_limit = place["tb"]["frame_left"] if place else MARGIN_LEFT
            if p2["x"] < left_limit:
                log("ВНИМАНИЕ: колонке %d не хватает места слева (левый край получился"
                    " %.1f, а рамка начинается с %.1f) — она встанет внахлест. Меньше"
                    " требований, уже MAX_WIDTH_MM или крупнее шрифт?"
                    % (i + 1, p2["x"], left_limit))
        log("--- колонка %d из %d: %d строк ---" % (i + 1, len(columns), len(col)))
        try:
            note = create_note(part, col, p2)
        except Exception as e:
            message("ТТ.py",
                    "Создать аннотацию (колонка %d) не удалось:\n%r\n\n%s"
                    % (i + 1, e, "Текст ТТ сохранён в файл: %s" % out if out else "Текст ТТ — в окне листинга."),
                    warn=True)
            log(repr(e))
            if notes:
                break
            return
        named, attr = mark_note(note, ATTR_NAME if i == 0 else "%s%d" % (ATTR_NAME, i + 1))
        notes.append(note)
        if not named:
            message("ТТ.py",
                    "Колонка %d создана, но маркер '%s' установить не удалось — назначьте имя"
                    " вручную, иначе повторный запуск не найдёт ТТ." % (i + 1, ATTR_NAME), warn=True)
        elif not attr:
            log("Маркер '%s' установлен как имя объекта; атрибут задать не удалось (не критично)."
                % (ATTR_NAME if i == 0 else "%s%d" % (ATTR_NAME, i + 1)))

    if not notes:
        return
    message("ТТ.py", "ТТ сформированы: пунктов — %d, строк — %d, колонок — %d%s.\n"
            "Проверьте размещение (п. 6.2, 6.3)."
            % (len(chosen), len(lines), len(notes), ", экспорт: %s" % out if out else ""))
    log("=== готово ===")


if __name__ == "__main__":
    run()
