# -*- coding: utf-8 -*-
"""
ТТ_1.py — ревизия УЖЕ написанных технических требований (NX 1980/2000, Python).

ТТ.py делает ТТ из базы tt_base.json. ТТ_1.py делает обратное: берёт блоки,
которые УЖЕ лежат на чертеже. Порядок поиска блоков (каждый следующий — если
предыдущий NX не отдал):

  1) выделение мышью (выделите ВСЕ колонки ТТ до пуска журнала);
  2) метка teh_treb / teh_treb2… — имя объекта и атрибут, как их отдаёт NX
     (читается всеми способами; в лог пишется строка «Чем NX отвечает на
     маркер» — по ней видно, чем именно NX ответил);
  3) tt_blocks.json — места блоков, записанные прошлым запуском (тот же
     поиск по геометрии, что в режиме файла);
  4) выбор из списка всех примечаний листа.

Найденные блоки разбирает на пункты и приводит к тем же правилам, по которым
ТТ.py их создаёт:

  * один пункт = одно требование, нумерация сквозная (п. 6.6 ГОСТ Р 2.316—2023);
  * порядок групп по п. 6.5 — он же порядок tt_base.json;
  * заголовок «Технические требования» в блоке не нужен (п. 6.9) — убирается;
  * разбивка по МИЛЛИМЕТРАМ (text_width_mm), слова не рвутся, отступ первой
    строки 5 пробелов — всё тем же кодом ТТ.py;
  * ссылок и обозначений не касается вовсе: номера ГОСТов, «рис. 3», «табл. 2»,
    «поз. 40», XXX/YYY/TTT, размеры вида (50 ± 5) мм — для проверки на слово
    это не слова, а данные (см. is_ref);
  * число блоков на листе (колонок ТТ) не меняется: сколько было, столько и
    остаётся, текст делится между ними; аннотации НЕ удаляются — текст меняется
    на месте (см. set_text);
  * орфография: словарь = tt_base.json + tt_words.txt; плюс самый сильный
    проверщик — сам текст базы (пункт, похожий на пункт базы, отличается от
    него на одно слово = почти наверняка опечатка);
  * внешние словари: hunspell-формата (.dic + .aff — те же, что у LibreOffice,
    Chrome, Firefox; читаются своим кодом, pip в python NX не нужен) и
    системные средства Windows (разведка — подпроцессом tt_spell_windows.py,
    чтобы COM/ctypes не уронил сессию). Внешний словарь, знающий слово, снимает
    вопрос: словарь базы из 300 слов не вправе звать «выдерживать» опечаткой.
    Словарь кладётся в <папка журнала>/dict (ru_RU.dic + ru_RU.aff).
  * локальная языковая модель (третий проверщик, подпроцесс tt_ai.py — Ollama
    или любой OpenAI-совместимый сервер на localhost). Спрашиваем три вещи:
    опечатки, подмену похожего слова («потрубков» -> «патрубков»: слово
    настоящее, словарю такое не увидеть) и группу пункта по п. 6.5 для тех
    пунктов, которых база не опознала. Модель ТОЛЬКО задаёт вопросы: строки
    «!   ИИ: …» попадают в файл правки и в окно списка изменений, текст на
    листе она не меняет. Предложения фильтруются: «исправление», равное слову
    или отличающееся от него только знаками, выдуманное слово и ссылки
    (ГОСТ, поз. XXX) выбрасываются; для опечаток дополнительно снимается
    вопрос про слово, которое словарь знает (для подмены слова это не
    аргумент — там слово как раз правильное).
    Нераспознанные пункты (база ставит их в конец как попало) расставляются
    по группе, которую указала модель (AI_GROUP_SORT).

  * строки пункта склеиваются в одну (приём extract_tt_NX.py), а переносятся
    заново по ТТ.py и по ФАКТИЧЕСКОЙ ширине блока: ширины как свойства у
    аннотации NX нет, её рамка всегда ровно по самой длинной строке;
  * ИСКЛЮЧЕНИЕ из склейки — перечисление внутри пункта: строка, начинающаяся
    с «- », остаётся отдельной строкой и на листе, и в файле правки. Моменты
    затяжки резьбовых соединений и подобные перечни оформляются так
    (п. 6.5 примечания оформляют списком):
        2 Моменты затяжки резьбовых соединений:
        - гайки поз. <...> - (4,3±0,45) Н*м;
        - гайки поз. <...> - (0,96±0,1) Н*м;
        - гайки поз. <...> - (2,45±0,25) Н*м.
    Длинная позиция перечня переносится с отступом LIST_INDENT (2 пробела);
  * поля NX (<WRef1*0@CALLOUT> — позиционный номер из спецификации, <$…> —
    спецсимвол, <WID …> — формат) НЕ вырезаются: это ссылки, а не мусор, и при
    записи обратно на их месте осталась бы пустота. При переносе по ширине поле
    подменяется меркой (без пробелов — поле не разрётся пополам), потом
    возвращается на место; ширины строк считаются по мерке, а не по длине
    разметки; убирается только служебная строка «Версия N».

Пуск — ОДИН запуск (так удобнее, двухходовка была только из-за ручной правки):

  "Да"    блоки с листа -> пункты -> окно списка изменений («Применить» /
          «Отмена») -> те же блоки на листе: текст меняется на месте, колонки
          не плодятся и не сливаются, старые аннотации не удаляются; перед
          записью ставится метка отмены (Ctrl+Z снимает весь шаг)
  "Нет"   режим ручной правки: TT_правка_<дата>_<время>.txt (пункты по одному
          на строку, отсортированы, над спорными — строки '!', места блоков в
          строке '# блоки: ...'); затем снова ТТ_1.py -> "Нет" — блоки узнаются
          по геометрии из файла, выделять их второй раз не нужно
  "Отмена" ничего не делает

Файл правки пишется и в режиме "Да" — как запись того, что стало, и как
заготовка, если позже захочется править текст руками.

Файлы рядом с журналом: ТТ.py (механика), tt_base.json, tt_words.txt (словарь,
создаётся сам при первом пуске), tt_spell_windows.py (разведка Windows),
dict/ru_RU.dic + dict/ru_RU.aff (необязательно), TT_правка_*.txt.

Запуск: Сервис (Tools) -> Журнал (Journal) -> Выбрать файл...
"""

import io
import os
import re
import sys
import glob
import shutil
import time
import difflib
import json
import subprocess
import traceback

try:
    WORK_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    WORK_DIR = os.getcwd()

TT_FILE = os.path.join(WORK_DIR, "ТТ.py")           # механика (не дублируем её)
WORDS_FILE = os.path.join(WORK_DIR, "tt_words.txt")  # свой словарь терминов

# --- пороги: всё, что ниже, спорное, и в логе пишется явно -------------------
SIM_MATCH = 0.80      # текст пункта похож на пункт базы >= 0.80 => это ОН
SIM_SET = 0.75      # порог по «портрету» — набору основ слов (порядок не важен)
SIM_SET_MIN = 4     # меньше четырёх общих основ судить не о чем
SIM_DUP = 0.95        # >= 0.95 с уже взятым пунктом базы => дубликат
SIM_WORDS = 0.86      # с этого начинаем предлагать замену слова по базе
SPELL_MIN = 4         # слова короче не проверяем (мм, ГОСТ, поз. и т. п.)
SPELL_CUTOFF = 0.82   # насколько «похожее из словаря» предлагать
STEM_DROP = 4         # окончаний отсекаем при признании формы слова
MAX_SUGGEST = 6       # сколько подсказок на пункт печатать в файл
MAX_PREVIEW = 40      # сколько строк блока показывать в окне целиком

# --- правила вычитки ---------------------------------------------------------
# Механические правки применяются всегда (и пишутся в лог списком), орфография
# только ПРЕДЛАГАЕТСЯ: сам файл правит человек.
MECH = [
    (r"\s+", " "),                       # двойные пробелы, табы
    (r"\s+([,.;:!?)])", r"\1"),          # пробел ПЕРЕД знаком
    (r"([,;])(?=\S)(?!\d)", r"\1 "),           # нет пробела ПОСЛЕ запятой; «4,3» и
                                              # «(0,96» — десятичная запятая, её не трогаем
    (r"(?<!\d):(?=\S)(?!\d)", ": "),       # двоеточие, но масштаб (1:2) не трогаем
    (r",\s*\.", "."),                    # ",."
    (r"\(\s*\)", "()"),                  # пустые скобки — останется в предупреждении
    (r"^\s+|\s+$", ""),                  # по краям
]
# то, что выглядит как опечатка, но правил не имеет — только предупреждаем
WATCH = [
    (r"\b(?:т\.д|т\.п|т\.е)\b(?![.;])", "сокращение т.д./т.п./т.е. без точки"),
    (r"\b(?:рис|см|гл|п)\.\d", "нет пробела после 'рис.', 'см.'"),
    (r"\b([\u0430-\u044f\u0451]{3,})\s+\1\b", "слово повторено дважды"),
    (r"\b(?:ГОСТ|ТУ|РЭ|ТО|ТИ)\d", "слиплось с номером: после ГОСТ/ТУ/ТИ нужен пробел"),
]
HEADING_RE = re.compile(r"^\s*(?:\d+\s*[.)]?\s*)?"
                        r"(?:техни[а-яё]*\s+требования|требования(?:\s+по\s+изготовлению)?|"
                        r"требования\s+к\s+[а-яё\s]*|примечани[а-яё]*)\s*:?\s*$",
                        re.IGNORECASE)
PLACE = re.compile(r"[\u0425XxYyTtNn#]{2,}\d*")      # XXX, YYY, TTT, NNN
# Footnote markers (*, **, ***, ...) may follow the item number or occur
# anywhere in the requirement.  They are delimiters here, not part of the text.
NUM_DELIM = r"(?:[.)]\s*|\s+|\*+)\s*(?:\*+\s*)*"
NUM_START = re.compile(r"^\s*(\d{1,3})" + NUM_DELIM +
                       r"(?=[\u0430-\u044f\u0451\u0410-\u042f\u0401A-Z\u00ab\"])")
NUM_MERE = re.compile(r"^\s*(\d{1,3})\b")     # тот же номер, но не похоже на начало
# тот же номер, но в середине склеенной строки: после номера обязана быть буква,
# иначе «50 ± 5 мм» и «1.1 по чертежу» сойдут за начало пункта. Пробел после
# номера не обязателен: на листах встречается «1.Первый пункт»
NUM_FLAT = re.compile(r"(?:(?<=\s)|(?<=^))(\d{1,3})" + NUM_DELIM +
                      r"(?=[\u0430-\u044f\u0451\u0410-\u042f\u0401A-Z\u00ab\"])")
WORD_RE = re.compile(r"[а-яёА-ЯЁ]{%d,}" % SPELL_MIN)


# ------------------------------------------------------------- механика ТТ ---
def load_tt():
    """Одалживаем ТТ.py: тот же файл, что использует ТТ_1.py для создания
    аннотаций (wrap_item, text_width_mm, tt_placement, pack_columns, create_note,
    mark_note, log, message). Дублировать 1800 стрелок смысла нет; __name__
    подделан, чтобы чужой run() сам не стартовал."""
    if not os.path.isfile(TT_FILE):
        raise IOError("Не найден %s — ТТ_1.py работает поверх него" % TT_FILE)
    ns = {"__file__": TT_FILE, "__name__": "tt_mechanics"}
    exec(compile(io.open(TT_FILE, encoding="utf-8").read(), TT_FILE, "exec"), ns)
    return ns


TT = None                       # заполняется в run()


def log(msg):
    (TT or {}).get("log", lambda m: None)(msg)
    try:
        print(msg)
    except Exception:
        pass


def message(text, warn=False):
    (TT or {}).get("message", lambda *a, **k: None)("ТТ_1.py", text, warn=warn)


# ------------------------------------------------- текст примечания -> пункты -
# Разметка NX внутри текста примечания (<WID...>, <WRef...>, прочие <...>) и
# служебная подпись "Версия N" — те же правила, что в extract_tt_NX .py, которым
# и собиралась база: иначе в пунктах остаются хвосты форматирования.
NX_TAG_RE = re.compile(r"<[^>]+>")
# Поля NX в тексте примечания: <WRef1*0@CALLOUT> — позиционный номер из
# спецификации, <$…> — спецсимвол, <WID …> — формат строки. Вырезать их нельзя:
# при записи обратно ссылка на позицию пропала бы. Они проходят сквозь журнал
# нетронутыми, а для переноса по ширине подменяются меркой (без пробелов, чтобы
# поле не разрезало пополам) и возвращаются на место.
FIELD_RE = NX_TAG_RE
# Сколько знаков ДАСТ поле на листе. <WID520*0@CALLOUT> — это 18 знаков разметки,
# а на листе вместо них номер позиции: 2..7 знаков. Мерить строку по разметке —
# значит разбить её раньше, чем надо, и блок выйдет не 175 мм, а 150 (так и было:
# «ширина на листе 151.3 мм, цель 175»). Поэтому на время переноса поле
# подменяется МЕРКОЙ — символом '¤': у него char_ratio = 0.60 = CHAR_W_DIGIT, то
# есть N штук '¤' измеряются ровно как N цифр. CALLOUT_GUESS=4 — типичный номер
# позиции. Меньше — расчёт занижает и строка вылезет за 175 мм; больше — разобьём
# раньше и блок выйдет уже 175 мм. post_fix сравнивает расчёт с фактом и пишет в
# лог, куда двигать CALLOUT_GUESS.
CALLOUT_GUESS = 4
FIELD_GUESS = (("@CALLOUT", CALLOUT_GUESS), ("@BALLOON", CALLOUT_GUESS),
               ("@LEADER", CALLOUT_GUESS), (None, 1))
FIELD_MARK = tuple((key, ("\u00a4" * max(1, n)) if key else "\u00a6")
                   for key, n in FIELD_GUESS)
# Перечисление внутри пункта: каждая позиция с новой строки, с дефиса
# (моменты затяжки, перечни поз. и т. п.).
LIST_MARK = "- "
LIST_INDENT = "  "        # продолжение длинной строки перечисления
LIST_RE = re.compile(r"^[-\u2013\u2014]\s+")   # дефис + пробел: «-5 мм» — не перечень
NX_VER_RE = re.compile(r"\b\u0412\u0435\u0440\u0441\u0438\u044f\s+\S+", re.IGNORECASE)


def note_lines(note):
    """Строки аннотации списком. Поля (<WRef…@CALLOUT> и пр.) ОСТАЮТСЯ: это не
    мусор, а ссылка на позицию — вырежем и на листе останется пустое место.
    Убираем только «Версия N» (служебная строка NX)."""
    txt = note.GetText()
    raw = [str(x) for x in txt] if isinstance(txt, (list, tuple)) else [str(txt)]
    out = []
    for x in raw:
        x = NX_VER_RE.sub(" ", x)
        out.extend(x.replace("\r", "").split("\n"))
    return [re.sub(r"[ \t]{2,}", " ", l) for l in out]


def hide_fields(text):
    """Поля NX -> мерки. Возвращает (текст с мерками, [(мерка, поле), …] по
    порядку текста)."""
    out, rest, pos = [], [], 0
    for m in FIELD_RE.finditer(text):
        out.append(text[pos:m.start()])
        pos = m.end()
        tok = m.group(0)
        mark = next((mk for key, mk in FIELD_MARK if key and key in tok),
                    FIELD_MARK[-1][1])
        out.append(mark)
        rest.append((mark, tok))
    out.append(text[pos:])
    return "".join(out), rest


def show_fields_lines(lines, rest):
    """Мерки -> поля по порядку. Строки идут в порядке текста, а перенос слов
    порядок не меняет, поэтому достаточно очереди на каждую мерку."""
    q = {}
    for mark, tok in rest:
        q.setdefault(mark, []).append(tok)
    out = []
    for ln in lines:
        res, i = [], 0
        while True:
            hits = [(ln.find(m, i), m) for m in q if ln.find(m, i) >= 0]
            if not hits:
                break
            pos, mark = min(hits)
            res.append(ln[i:pos])
            res.append(q[mark].pop(0) if q[mark] else mark)
            i = pos + len(mark)
        res.append(ln[i:])
        out.append("".join(res))
    return out


def fwidth(line):
    """Ширина строки в мм ТАК, как её увидят на листе: поле считается по мерке,
    а не по длине разметки (<WRef1*0@CALLOUT> — это «40», а не 18 знаков)."""
    return TT["text_width_mm"](hide_fields(line)[0])


def wrap_block(num, text):
    """Строки пункта: нумерованная голова, затем каждое перечисление с новой
    строки ('- …') — перечисление разбивает сам wrap_item (ТТ.py), тут только
    поля NX: на время переноса подменяются меркой, возвращаются в конец."""
    flat, rest = hide_fields(text)
    return show_fields_lines(TT["wrap_item"](num, flat), rest)


def mech_fix(text):
    """Механическая вычитка. Возвращает (текст, [что сделано]). Перевод строки
    перед «- » перечисления прячется за \x00: правило «\\s+ -> » иначе схлопнуло
    бы перечень в одну строку."""
    fixes, cur = [], text.replace("\n", "\x00")
    for rx, rep in MECH:
        new = re.sub(rx, rep, cur)
        if new != cur:
            fixes.append(rx)
            cur = new
    cur = cur.replace("\x00", "\n")
    return re.sub(r"[ \t]+\n", "\n", cur).strip(), fixes


# В аннотацию на листе попадает и не-ТТ текст. «Позиционные обозначения
# показаны условно.» — самостоятельное требование, а не служебный хвост:
# его нужно сохранять в разборе и сверять с tt_base.json.
STAMP_RE = re.compile(r"^\s*(Формат|Масштаб)\b", re.I)


def cut_not_tt(t):
    """Возвращает (текст пункта, что отсекли как не-ТТ).

    Формат/масштаб — служебные штампы. Фраза про условные позиционные
    обозначения здесь намеренно не отрезается.
    """
    off = []
    if STAMP_RE.match(t):
        off.append(t)
        t = ""
    return t, off


def join_lines(lines):
    """Строки примечания -> один текст (приём extract_tt_NX.py: " ".join, потом
    все пробелы в один). Перенос в примечании NX ничего не значит: ширины как
    свойства у заметки нет, её рамка всегда ровно по самой длинной строке, рвём
    текст мы. Поэтому строки пункта сначала склеиваем, а режем заново по правилам
    ТТ.py. ИСКЛЮЧЕНИЕ — перечисление: строка, начинающаяся с «- », это отдельная
    позиция перечня, она остаётся отдельной строкой (\n)."""
    segs = []
    for l in lines:
        l = re.sub(r"\s+", " ", (l or "").strip())
        if not l:
            continue
        m0 = LIST_RE.match(l)
        if m0:
            segs.append(LIST_MARK + l[m0.end():].strip())
        elif segs:
            segs[-1] += " " + l
        else:
            segs.append(l)
    return "\n".join(s.rstrip() for s in segs)


def _cands(flat):
    """Все подозрения на начало пункта: (позиция, конец номера, номер, правдоподобие).
    Правдоподобие нужно, чтобы отличить «. 2 Технические» от разорванного переносом
    числа «(1 2 мм» и от «ГОСТ 21931-76»."""
    out = []
    for m in NUM_FLAT.finditer(flat):
        prev = flat[:m.start()].rstrip()
        nxt = flat[m.end():m.end() + 1]
        n = int(m.group(1))
        score = 1
        if not prev:
            score += 2                       # самое начало текста
        elif prev[-1].isdigit():
            score -= 2                       # «(1 2 мм» — NX разорвал число
        elif prev[-1] in "+-\u00b7\u00b1/*%=":
            score -= 2                       # «\u00b1 2) мм» — это размер, не пункт
        elif prev[-1] in ".:!":
            score += 2                       # предыдущий пункт кончился
        if nxt.isupper():
            score += 2                       # пункт обычно с большой буквы
        elif nxt.isdigit() or nxt in "(±+-/%":
            score -= 2
        out.append((m.start(), m.end(), n, score))
    return out


def _key(ch):
    """Чем лучше ряд: длиннее, потом правдоподобнее, потом начинается раньше."""
    return (len(ch), sum(c[3] for c in ch), -ch[0][0])


def _chain(cands):
    """Самый правдоподобный ряд номеров, растущих на 1. Перебираем все цепочки, а
    не «первое совпадение»: один ложный номер в начале сдвинул бы всю нумерацию.
    На равных длинах ряд выбираем по сумме правдоподобий — иначе «(1 2 \u00b1 2) мм»
    уводил бы ряд дальше, чем настоящее начало пункта."""
    dp = []
    for c in cands:
        best = None
        for prev in dp:
            if prev[-1][2] + 1 == c[2] and (best is None or _key(prev) > _key(best)):
                best = prev
        dp.append(best + [c] if best else [c])
    return max(dp, key=_key) if dp else []


def split_items(flat):
    """Склеенная строка -> пункты. Нумерацию ищем по ВСЕМУ тексту, а не по началу
    строк: NX переносит как хочет, и номер пункта легко сидит в середине
    физической строки. Ряд (1, 2, 3, …) выбираем самый правдоподобный из всех.
    Возвращает (шапку до первого номера, куски, как разобрали, число ложных номеров)."""
    if not flat:
        return "", [], "пусто", 0
    cands = _cands(flat)
    cuts = _chain(cands)
    while cuts and cuts[0][3] <= 0:
        cuts = cuts[1:]                # ряд начался с ложного номера (разорванное число,
    if len(cuts) < 2 and cands:        # размер) — отступаем к первому правдоподобному
        m = [c for c in cands if c[3] > 0]
        if len(m) > len(cuts):
            cuts = _chain(m)
    if not cuts:
        return "", [flat], "номеров вида «1 » / «2.» нет — считаю одним пунктом", 0
    head = flat[:cuts[0][0]].strip()
    items, pos = [], cuts[0][1]
    for st, en, _n, _s in cuts[1:]:
        chunk = flat[pos:st].strip()
        if chunk:
            items.append(chunk)
        pos = en
    tail = flat[pos:].strip()
    if tail:
        items.append(tail)
    how = "по нумерации %d..%d после склейки строк" % (cuts[0][2], cuts[-1][2])
    return head, items, how, len(cands) - len(cuts)


def parse_items(lines):
    """Строки аннотации -> список пунктов (текст каждого — одной строкой).

    Сначала ВСЕ строки склеиваются (join_lines), потом текст режется на пункты по
    нумерации (split_items). Так перенос NX не влияет на разбор, а «50 ± 5 мм» или
    «1.1 по чертежу» не принимаются за начало пункта (после номера обязана быть
    буква, и номер должен продолжать ряд). Нет нумерации — режем по пустым строкам;
    не выходит — один пункт. Возвращает (пункты, как разобрали, что убрали)."""
    raw = [l.rstrip() for l in lines]
    dropped, body = [], []
    for l in raw:
        if not body and HEADING_RE.match(l):
            dropped.append(l.strip())        # заголовок блока (п. 6.9 его не требует)
            continue
        body.append(l)
    flat = join_lines(body)
    if not flat:
        return [], "", dropped
    head, chunks, how, skipped = split_items(flat)
    if head:
        dropped.append(head)
    if skipped:
        how += "; %d номер(ов) не по счёту счёл продолжением" % skipped
    if len(chunks) <= 1:
        paras, cur = [], []
        for l in raw:
            if not l.strip():
                if cur:
                    paras.append(cur)
                    cur = []
            elif not HEADING_RE.match(l):
                cur.append(l)
        if cur:
            paras.append(cur)
        if len(paras) > 1:
            items = []
            for p in paras:
                t, off = cut_not_tt(join_lines(p))
                dropped.extend(off)
                if t:
                    items.append(t)
            return items, "по пустым строкам (%d абзаца)" % len(items), dropped
    items = []
    for c in chunks:
        t, _f = mech_fix(c)
        t, off = cut_not_tt(t)
        dropped.extend(off)
        if t:
            items.append(t)
    return items, how, dropped


# ------------------------------------------------ ссылки и обозначения -------
# Ссылки НЕ заменяются: текст пункта остаётся Ваш, база служит только для
# порядка и для подсказок орфографии. Вокруг ссылок автомат правит лишь
# пробелы и пунктуацию и никогда не предлагает поменять «по рисунку QQQ» на
# «по таблице TTT», номер ГОСТа, обозначение изделия или позицию.
REF_WORDS = set("""
рис рисунок рисунку рисунке таблица таблицы таблицу таблице таблицей
пункт пункта пункту пункте строка строки строке строку граф графа графе графу
лист листа листе схема схеме схем чертеж чертежа чертежу чертеже эскиз эскизе
позиция позиции позиция примечание примечания приложение приложении приложения
""".split())


def is_ref(tok):
    """Токен похож на ссылку / обозначение / размер — такое не правим и не
    предлагаем менять."""
    t = tok.strip()
    if not t:
        return True
    if re.search(r"\d", t):                       # ГОСТ 23586-96, (50 ± 5), 1.1
        return True
    if PLACE.match(t):                             # XXX YYY TTT NNN (и кириллицей)
        return True
    if re.match(r"^[A-ZА-ЯЁ]{2,7}$", t):           # ГОСТ, ТИ, РЭ, ТО, ВЧ, КД, АТ
        return True
    if t.lower().rstrip(".") in REF_WORDS:
        return True
    return False


# ------------------------------------------------------ сверка с tt_base.json --
def norm_key(text):
    """Текст «как он есть» -> канон для сравнения: регистр, XXX/YYY/TTT и
    цифры -> #, пунктуация вон. 'вариант 2.2' и 'вариант VVV' станут равны."""
    t = text.lower().replace("ё", "е")
    t = PLACE.sub("#", t)
    t = re.sub(r"\d+", "#", t)
    t = re.sub(r"[^а-яa-z#]+", " ", t)
    return " ".join(t.split())


def stem4(w):
    """Грубая основа: первые 4 буквы. «провода/проводов/проводке» и
    «рисунка/рисунку» становятся одним словом, «провод» и «программа» — разными."""
    return w[:4] if len(w) > 4 else w


def portrait(text):
    """Портрет требования: основы слов без цифр, знаков и порядка. «по варианту
    1.1 ГОСТ 23587-96» и «по ГОСТ 23587-96, вариант 1.1» дают один портрет
    (цифры в каноне и так '#')."""
    t = re.sub(r"[^а-яa-z ]+", " ", norm_key(text))
    return frozenset(stem4(w) for w in t.split() if len(w) >= 3)


def best_match(item, base):
    """-> (элемент базы или None, сходство, сходство по порядку слов, чем мерено).

    Мeряем дважды. По порядку слов (SequenceMatcher по канону) и по портрету —
    набору основ слов. Одно и то же требование на чертеже часто переставлено:
    «Разделка и крепление жил по варианту 1.1 ГОСТ 23587-96» против «Разделка
    проводов и крепление жил — по ГОСТ 23587-96, вариант 1.1.» — по порядку слов
    0.68, по портрету 1.00. Порядок пунктов на листе берётся из базы, значит
    неопознанное уедет в конец и порядок по п. 6.5 сломается.
    Пересечение считаем относительно БОЛЕЕ КОРОТКОГО текста: на чертеже то же
    требование часто короче (в базе — полный перечень напряжений, на листе —
    одно)."""
    a = norm_key(item)
    mine = portrait(item)
    best, score, raw, how = None, 0.0, 0.0, ""
    for it in base:
        r = difflib.SequenceMatcher(None, a, norm_key(it["text"]), autojunk=False).ratio()
        theirs = portrait(it["text"])
        shared = len(mine & theirs)
        den = min(len(mine), len(theirs))
        p = float(shared) / den if den >= SIM_SET_MIN and shared >= SIM_SET_MIN else 0.0
        cur = r if r >= p or p < SIM_SET else p
        if cur > score:
            best, score, raw = it, cur, r
            how = "тот же набор слов, другой порядок" if cur is p else ""
    return best, score, raw, how


def sort_items(items, base):
    """Сортировка по порядку базы (п. 6.5), возвращает список словарей:
    {text, item(база), ratio, issues:[...]} — нераспознанные в конце."""
    matched, rest = [], []
    used = set()
    for text in items:
        it, r, raw, how = best_match(text, base)
        if it is not None and r >= SIM_MATCH:
            if it.get("id") in used:
                matched.append({"text": text, "item": it, "ratio": r,
                                "issues": ["дубликат: в базе это уже есть (id %s)"
                                           % it.get("id")]})
            else:
                used.add(it.get("id"))
                issues = []
                if how and raw < SIM_WORDS:
                    issues.append("слов тот же, что у id %s, но порядок слов и"
                                  " формулировка другие (%.2f) — сверьте текст"
                                  % (it.get("id"), raw))
                matched.append({"text": text, "item": it, "ratio": r,
                                "issues": issues})
        else:
            rest.append({"text": text, "item": None, "ratio": r, "issues": [
                "в базе такого нет (макс. сходство %.2f с id %s) — останется в конце"
                % (r, (best_match(text, base)[0] or {}).get("id"))]})
    order = {id(it): i for i, it in enumerate(base)}
    matched.sort(key=lambda m: (order.get(id(m["item"]), 10 ** 6), m["text"]))
    matched.extend(rest)
    for m in matched:
        if m["item"] is not None and m["ratio"] < SIM_MATCH + 0.10:
            m["issues"].append("похоже на id %s лишь отчасти (%.2f) — сверьте текст"
                               % (m["item"].get("id"), m["ratio"]))
    return matched


# ------------------------------------------------------------ орфография ------
def build_dict(base):
    """Слова словаря: база требований + tt_words.txt. Формы слова узнаём по
    основанию (отсекаем до STEM_DROP последних знаков), иначе русский
    превратит проверку в список из 500 ложных подозрений."""
    words = set()
    for it in base:
        words.update(w.lower() for w in WORD_RE.findall(it["text"]))
    extra = 0
    if not os.path.isfile(WORDS_FILE):
        try:
            with io.open(WORDS_FILE, "w", encoding="utf-8") as f:
                f.write("# tt_words.txt — свои термины для ТТ_1.py, по одному на\n"
                        "# строку (регистр не важен, # — комментарий). То, чего нет\n"
                        "# в tt_base.json: обозначения, материалы, марки.\n"
                        "вязальщик\nшнур-чулок\nцерезин\n")
        except Exception as e:
            log("tt_words.txt создать не удалось (%r) — словарь только из базы." % (e,))
    else:
        try:
            for ln in io.open(WORDS_FILE, encoding="utf-8"):
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    words.update(w.lower() for w in WORD_RE.findall(ln))
                    extra += 1
        except Exception as e:
            log("tt_words.txt не прочитан (%r)." % (e,))
    stems = set()
    for w in words:
        for k in range(STEM_DROP + 1):
            if len(w) - k >= 5:
                stems.add(w[:len(w) - k] if k else w)
    return words, stems, extra


# ------------------------------------------ внешние движки проверки ---------
# Словарь из tt_base.json + tt_words.txt знает НАШИ термины, но слов в нём
# несколько сотен: любое нормальное русское слово он посчитает опечаткой. Поэтому
# подключаем внешние словари:
#   * hunspell-формата (.dic + .aff) — тот же, что у LibreOffice, Chrome, Firefox,
#     VS Code. Читается СВОИМ кодом: в python NX (nxbin\python) нет ни pip, ни
#     site-packages, так что библиотека hunspell недоступна, а её словарь —
#     обычный текст;
#   * системные средства Windows — через подпроцесс tt_spell_windows.py (COM и
#     ctypes валют процесс, а сессию NX ронять нельзя). Что реально есть в
#     Windows 10 + Office 2016: msspell7.dll с русским MSSP7RU.LEX — но 32-битная,
#     в 64-битный python не грузится; msls31.dll — это не словарь (LSClient).
SPELL_HUN_FILES = ("ru_RU.dic", "ru-RU.dic", "ru.dic", "russian.dic")
SPELL_HUN_DIRS = ("dict", ".")        # куда положить словарь: <журнал>\dict или <журнал>
SPELL_WIN = True                      # спрашивать ли Windows (один подпроцесс)
SPELL_WIN_TIMEOUT = 90                # секунд на разведку/пакетную проверку
SPELL_EXT_SUGGEST = 3                 # подсказок из внешнего словаря на слово
SPELL_HUN_MAX = 900000                # потолок записей словаря: не жрать память
ENGINES = {}                          # кэш на пуск: report / hun / win / win_words


def hun_load(dic):
    """Hunspell-словарь: .dic (слово/флаг) + .aff (правила SFX/PFX). Правилами
    пользуемся ОБРАТНО: от слова отнимаем окончание и ищем основание в словаре —
    так не надо раскрывать миллионы форм. .aff без правил = только точные формы."""
    flags, rules = {}, []
    try:
        with io.open(dic, encoding="utf-8", errors="replace") as f:
            for i, ln in enumerate(f):
                ln = ln.strip()
                if not ln or ln.startswith("#"):
                    continue
                if i == 0 and ln.isdigit():
                    continue                      # заголовок: число записей
                w, sep, fl = ln.partition("/")
                w = w.lower()
                if not w or len(flags) >= SPELL_HUN_MAX:
                    continue
                flags[w] = fl.strip()
    except Exception as e:
        log("hunspell: %s не прочитан (%r)" % (os.path.basename(dic), e))
        return None
    aff = os.path.splitext(dic)[0] + ".aff"
    if os.path.isfile(aff):
        try:
            with io.open(aff, encoding="utf-8", errors="replace") as f:
                for ln in f:
                    p = ln.split()
                    if p[:1] not in (["SFX"], ["PFX"]) or len(p) < 4:
                        continue
                    if len(p) == 4 and p[3].isdigit():
                        continue        # 'SFX A Y 93' — шапка блока из 93 правил
                    kind, flag = p[0], p[1]
                    # правило: SFX <флаг> <срезать> <добавить> <условие>; флаг
                    # переноса (Y/S) в русловарских .aff стоит в шапке, поэтому
                    # 4 поля = правило, 5 полей = правило с флагом переноса
                    if len(p) >= 6:
                        _cross, strip, add, cond = p[2], p[3], p[4], p[5]
                    else:
                        strip, add, cond = p[2], p[3], p[4]
                    # условие — регулярка (hunspell): '[^ц]ый', '[цжшщч]еваться'.
                    # Сравнивать её как текст нельзя: половина форм отвергалась
                    rx = None
                    try:
                        rx = re.compile((cond + "$") if kind == "SFX" else ("^" + cond))
                    except re.error:
                        pass
                    rules.append((kind, flag, strip, add, cond, rx))
        except Exception as e:
            log("hunspell: %s не прочитан (%r)" % (os.path.basename(aff), e))
    else:
        log("hunspell: нет %s — только точные формы из .dic (окончания будут"
            " помечаться)." % os.path.basename(aff))
    index = {}
    for w in flags:
        index.setdefault(w[:2], []).append(w)
    d = {"path": dic, "flags": flags, "sfx": [r for r in rules if r[0] == "SFX"],
         "pfx": [r for r in rules if r[0] == "PFX"], "index": index}
    return d


def hun_known(d, word):
    """Знаком ли hunspell слово (точное совпадение или образование по правилу)."""
    if not d:
        return False
    if word in d["flags"]:
        return True
    for _kind, flag, strip, add, cond, rx in d["sfx"]:
        if add == "0":
            stem = word
        elif word.endswith(add):
            stem = word[:len(word) - len(add)]
        else:
            continue
        if strip != "0":
            stem += strip
        if rx is not None:
            if not rx.search(stem):
                continue
        elif cond != "." and not stem.endswith(cond):
            continue
        fl = d["flags"].get(stem)
        if fl and flag in fl:
            return True
    for _kind, flag, strip, add, cond, rx in d["pfx"]:
        if add == "0" or not word.startswith(add):
            continue
        stem = word[len(add):]
        if strip != "0":
            stem += strip
        if rx is not None:
            if not rx.search(stem):
                continue
        elif cond != "." and not stem.startswith(cond):
            continue
        fl = d["flags"].get(stem)
        if fl and flag in fl:
            return True
    return False


def hun_suggest(d, word, n=SPELL_EXT_SUGGEST):
    """Подсказки из hunspell-словаря: близкие слова с тем же началом (иначе
    перебирать миллионы форм)."""
    if not d:
        return []
    for key in (word[:2], word[:1]):
        cands = d["index"].get(key)
        if not cands:
            continue
        cands = [w for w in cands if abs(len(w) - len(word)) <= 2]
        if len(cands) > 3000:
            cands = sorted(cands)[:3000]
        got = difflib.get_close_matches(word, cands, n=n, cutoff=SPELL_CUTOFF)
        if got:
            return got
    return []


# ------------------------------- чем запускать подпроцессы-помощников -------
TT_PY = None             # свой интерпретатор (путь строкой), если поиск не найдёт
_PY_CACHE = []


def py_exe():
    """Настоящий python для помощников (tt_ai.py, tt_spell_windows.py).

    Внутри NX sys.executable — это ugraf.exe: NX встраивает python в себя
    (NXBIN\\python38.dll + NXBIN\\python\\Python38.zip), отдельного python.exe в
    поставке нет. subprocess([sys.executable, "tt_ai.py"]) поэтому запускает не
    скрипт, а ещё один NX — в логе это выглядит как TimeoutExpired, и помощники
    молча не работают. Ищем интерпретатор вне NX; результат кэшируется."""
    if _PY_CACHE:
        return _PY_CACHE[0]
    cands = []
    if TT_PY:
        cands.append(TT_PY)
    exe = sys.executable or ""
    if os.path.basename(exe).lower().startswith("python"):
        cands.append(exe)                       # тесты и запуск не из NX
    for name in ("python", "python3", "py"):
        w = shutil.which(name)
        if w:
            cands.append(w)
    for pat in (os.path.expanduser(
                    r"~\AppData\Local\Programs\Python\Python3*\python.exe"),
                os.path.expandvars(r"%PROGRAMFILES%\Python3*\python.exe"),
                r"C:\Python3*\python.exe"):
        cands.extend(sorted(glob.glob(pat), reverse=True))       # свежие вперёд
    found = None
    for c in cands:
        if not c or not os.path.isfile(c):
            continue
        try:
            r = subprocess.run([c, "-c", "import sys; sys.stdout.write('ok')"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=12, **helper_kwargs())
        except Exception:
            continue
        if b"ok" in (r.stdout or b""):
            found = c
            break
    _PY_CACHE[:] = [found]
    log("Интерпретатор для помощников: %s"
        % (found or "не найден — tt_ai.py и tt_spell_windows.py не запускаются"))
    return found


def helper_kwargs():
    """Одинаковые условия для всех помощников: UTF-8 в stdout (PYTHONUTF8, а не
    -X utf8 — через py.exe флаг не проходит) и без чёрного окна консоли поверх
    NX (CREATE_NO_WINDOW)."""
    kw = {"env": dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if flags:
        kw["creationflags"] = flags
    return kw


def win_probe():
    """Разведка Windows — ПОДПРОЦЕССОМ (ctypes/COM валит процесс). Возвращает
    (отчёт|None, почему). Никакого вреда NX: worst case — молчим."""
    helper = os.path.join(WORK_DIR, "tt_spell_windows.py")
    if not os.path.isfile(helper):
        return None, "нет tt_spell_windows.py рядом с журналом"
    exe = py_exe()
    if not exe:
        return None, "нет python-интерпретатора вне NX (TT_PY не задан)"
    try:
        out = subprocess.run([exe, helper, "--probe"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=SPELL_WIN_TIMEOUT, **helper_kwargs())
        rep = json.loads(out.stdout.decode("utf-8", "replace")).get("report") or {}
    except Exception as e:
        return None, "разведка не ответила (%s)" % (type(e).__name__,)
    why = "; ".join(rep.get("why") or []) or "подходящего движка нет"
    if rep.get("found"):
        why += " | найдено: " + "; ".join(rep["found"])
    return (rep if rep.get("usable") else None), why


def win_words(words):
    """Пакет: все слова за один подпроцесс -> {слово: [варианты]}. Пустой dict,
    если Windows-движка нет или он не ответил."""
    eng = spell_engines()
    if not eng.get("win"):
        return {}
    helper = os.path.join(WORK_DIR, "tt_spell_windows.py")
    exe = py_exe()
    if not exe:
        return {}
    try:
        out = subprocess.run([exe, helper, "--check"],
                             input=json.dumps({"words": list(words)}).encode("utf-8"),
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=SPELL_WIN_TIMEOUT, **helper_kwargs())
        return (json.loads(out.stdout.decode("utf-8", "replace")).get("words") or {})
    except Exception as e:
        log("Windows-проверка не ответила (%s) — работаем по словарям."
            % (type(e).__name__,))
        return {}


def spell_engines(refresh=False):
    """Что доступно (один раз на пуск, потом кэш): {'report': [...], 'hun': ...,
    'win': ...}. Движок номер ноль — словарь базы — он всегда."""
    if ENGINES and not refresh:
        return ENGINES
    rep = ["движки: словарь базы (tt_base.json + tt_words.txt)"]
    hun = None
    for d in SPELL_HUN_DIRS:
        for fn in SPELL_HUN_FILES:
            p = os.path.normpath(os.path.join(WORK_DIR, d, fn))
            if os.path.isfile(p):
                hun = hun_load(p)
                if hun:
                    rep.append("hunspell %s: %d основ, %d правил окончаний"
                               % (os.path.basename(p), len(hun["flags"]),
                                  len(hun["sfx"]) + len(hun["pfx"])))
                    break
        if hun:
            break
    if not hun:
        rep.append("hunspell-словаря нет — правильные русские формы будут"
                   " помечаться как подозрительные (положите ru_RU.dic и"
                   " ru_RU.aff в %s)"
                   % " или ".join(sorted(set(os.path.normpath(
                       os.path.join(WORK_DIR, d)) for d in SPELL_HUN_DIRS))))
    win = None
    if SPELL_WIN:
        win, why = win_probe()
        rep.append("Windows: " + why)
    ENGINES.clear()
    ENGINES.update({"report": rep, "hun": hun, "win": win})
    for r in rep:
        log(r)
    return ENGINES


def spell_item(text, words, stems, base_item=None, eng=None):
    """Подозрения по одному пункту: список строк вида 'слово -> вариант? (откуда)'.

    eng — spell_engines(): если внешний словарь (hunspell, Windows) слово ЗНАЕТ,
    вопроса не задаём — словарь базы из нескольких сотен слов не вправе считать
    «выдерживать» опечаткой. Не знает — предлагаем варианты оттуда же, с пометкой
    источника, чтобы было видно, кто так решил."""
    out = []
    wl = sorted(set(w.lower() for w in WORD_RE.findall(text)))
    wl = [w for w in wl if not is_ref(w)]      # ссылки и обозначения не проверяем
    dict_sorted = sorted(words)
    hun = (eng or {}).get("hun")
    winmap = (eng or {}).get("win_words") or {}
    for w in wl:
        if w in words:
            continue
        if hun_known(hun, w):
            continue
        if w in winmap and not winmap[w]:
            continue                           # Windows-движок считает слово верным
        near = difflib.get_close_matches(w, dict_sorted, n=1, cutoff=SPELL_CUTOFF)
        ext = ["%s [hunspell]" % x for x in hun_suggest(hun, w)]
        ext += ["%s [Windows]" % x for x in winmap.get(w, [])][:SPELL_EXT_SUGGEST]
        if w[:max(5, len(w) - STEM_DROP)] in stems:
            # основание из базы есть, а такой концовки нет: окончание под вопросом
            if near and difflib.SequenceMatcher(None, w, near[0]).ratio() >= 0.80:
                out.append("\"%s\" — проверьте окончание (в базе \"%s\")" % (w, near[0]))
            elif ext:
                out.append("\"%s\" — проверьте окончание: %s" % (w, ", ".join(ext)))
            continue
        if ext:
            out.append("\"%s\" (в словаре базы нет): %s" % (w, ", ".join(ext)))
        elif near:
            out.append("\"%s\" -> \"%s\"? (в словаре нет; ближайшее)" % (w, near[0]))
        else:
            out.append("\"%s\" (в словаре нет)" % w)
    for rx, why in WATCH:
        if why and re.search(rx, text):
            out.append("проверьте: %s" % why)
    # самый сильный проверщик: пункт почти совпадает с пунктом базы
    if base_item is not None:
        a = [w.lower() for w in re.findall(r"[а-яёА-ЯЁ]{3,}", text)]
        b = [w.lower() for w in re.findall(r"[а-яёА-ЯЁ]{3,}", base_item["text"])]
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "replace" and (i2 - i1) == (j2 - j1):
                for x, y in zip(a[i1:i2], b[j1:j2]):
                    if x == y or is_ref(x) or is_ref(y):
                        continue                  # ссылки, номера, обозначения — мимо
                    if difflib.SequenceMatcher(None, x, y).ratio() >= 0.60:
                        line = "\"%s\" -> \"%s\" (так в базе)" % (x, y)
                        if line not in out:
                            out.append(line)
    return out


# ----------------------------------------------------- промежуточный файл -----
def render_file(matched, src_how, words_info, stamp, geom=""):
    """Один пункт = одна строка. Над спорным пунктом — строки '!'."""
    L = (["# ТТ_1.py %s — ревизия технических требований" % stamp,
          "# Источник: %s" % src_how]
         + (["# " + geom] if geom else [])
         + [
         "#",
         "# ПРАВИТЕ ЗДЕСЬ. Один пункт = одна строка (начинается с номера);",
         "# строка без номера — продолжение предыдущего пункта. Строки '#' и '!'",
         "# читаю только я. Порядок НЕ важен: пересортирую по tt_base.json (п. 6.5).",
         "# Разбивку по миллиметрам, отступ 5 пробелов и колонки сделаю сам при",
         "# записи на чертёж — здесь текст плоский.",
         "#",
         "# Ссылки (ГОСТ, 'по рисунку YYY', 'таблице TTT', 'поз. XXX', обозначения,",
         "# размеры) остаются КАК У ВАС: текст базы в пункт не подставляется и",
         "# подсказки их не предлагают.  Порядок пунктов изменится — ссылки вида",
         "# «согласно п. 5» после переноса проверьте глазами.",
         "#",
          "# Совпало с базой: %d из %d. Словарь: %d слов%s."
          % (sum(1 for m in matched if m["item"]), len(matched), words_info[0],
             "" if not words_info[1] else " + %d из tt_words.txt" % words_info[1])]
         + (["# Проверка орфографии: %s" % words_info[2]]
            if len(words_info) > 2 and words_info[2] else [])
         + [""])
    for i, m in enumerate(matched, 1):
        if m["item"] is not None:
            L.append("! пункт %d = id %s%s, сходство %.2f"
                     % (i, m["item"].get("id"),
                        ", группа %s" % m["item"].get("group") if m["item"].get("group") else "",
                        m["ratio"]))
        else:
            L.append("! пункт %d — в базе не опознан" % i)
        for s in m["issues"][:MAX_SUGGEST]:
            L.append("!   %s" % s)
        segs = [x.strip() for x in m["text"].split("\n") if x.strip()]
        L.append(("%d %s" % (i, segs[0] if segs else "")).rstrip())
        for seg in segs[1:]:                 # перечисление — отдельной строкой
            L.append((LIST_MARK + re.sub(r"^\s*[-\u2013\u2014]\s*", "", seg)).rstrip())
        L.append("")
    return "\n".join(L) + "\n"


FILE_ITEM = re.compile(r"^\s*(\d{1,3})\s*[.)]?\s+(.*)$")


def _glue(parts):
    """Куски пункта обратно в текст: строка с «- » — новая позиция перечня (её
    держим отдельной строкой), остальное — просто перенос, через пробел."""
    out = ""
    for p in parts:
        if p.startswith("\n"):
            out += p
        else:
            out = (out + " " + p) if out else p
    return out


def parse_file(text):
    """Обратное чтение TT_правка_*.txt: '#' и '!' — комментарии, строка с
    номером — новый пункт, остальное — продолжение."""
    items, cur = [], []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("!"):
            continue
        m = FILE_ITEM.match(s)
        if m:
            if cur:
                items.append(_glue(cur))
            cur = [m.group(2)]
        elif cur:
            cur.append(("\n" + s) if LIST_RE.match(s) else s)
        else:
            cur = [s]
    if cur:
        items.append(_glue(cur))
    return [mech_fix(i)[0] for i in items if mech_fix(i)[0]]


GEOM_RE = re.compile(r"^#\s*блоки:\s*(\d+)\s*\|\s*(.*)$")


def read_geom(text):
    """Читает из файла правки строку '# блоки: N | x=.. низ=.. шир=.. | ...'.
    Нужна, чтобы раскладывать текст по тем же местам, где блоки стояли."""
    out = {"n": 0, "x": [], "y": [], "w": []}
    for ln in text.splitlines():
        m = GEOM_RE.match(ln.strip())
        if not m:
            continue
        out["n"] = int(m.group(1))
        for grp in m.group(2).split("|"):
            kv = dict(p.split("=") for p in grp.strip().split() if "=" in p)
            vals = []
            for keys in (("x", "x"), ("y", "низ"), ("w", "шир")):
                v = next((kv[k] for k in keys if k in kv), None)
                if v is None:
                    break
                try:
                    vals.append(float(v))
                except ValueError:
                    break
            if len(vals) == 3:
                out["x"].append(vals[0]); out["y"].append(vals[1]); out["w"].append(vals[2])
        break
    return out


def newest_out_file():
    # glob считаем при вызове: тогда тест (и любой перенос папки) может подменить
    # один WORK_DIR — и ничего не запишется и не прочитается рядом с журналом
    files = sorted(glob.glob(os.path.join(WORK_DIR, "TT_правка_*.txt")))
    return files[-1] if files else None


# ------------------------------------------------------------- NX: выбор ------
def get_object(o):
    """Тег -> объект (NX отдаёт теги), заодно пропускаем уже объекты."""
    if not isinstance(o, (int, float)):
        return o
    try:
        return sys.modules["NXOpen"].Utilities.NXObjectManager.Get(int(o))
    except Exception:
        return None


def _flatten(got, depth=0):
    """Что бы метод ни вернул — объекты, теги, .NET-массив, кортеж (объекты,
    типы), ref-массив — получаем список объектов."""
    out = []
    if got is None or depth > 3 or isinstance(got, (int, float, str, bytes)):
        return out
    if hasattr(got, "GetText"):
        return [got]
    try:
        seq = list(got)
    except TypeError:
        seq = [got]
    for x in seq:
        if x is None or isinstance(x, (str, bytes)):
            continue
        if isinstance(x, (int, float)):
            o = get_object(x)
            if o is not None:
                out.append(o)
        elif hasattr(x, "GetText"):
            out.append(x)
        elif isinstance(x, (list, tuple)) or type(x).__name__.endswith(("Array", "List")):
            out.extend(_flatten(x, depth + 1))
        else:
            out.append(x)   # NXObject без GetText: пусть его отфильтрует _note_like
    return out


def note_x(note):
    """X аннотации (для порядка колонок). AnnotationOrigin — имя, которое отдаёт
    этот NX (его использует extract_tt_NX .py); запасной путь — UF.Drf."""
    for attr in ("AnnotationOrigin", "Origin"):
        try:
            return float(getattr(note, attr).X), attr
        except Exception:
            pass
    try:
        p = TT["uf_origin"](note)
        if p:
            return float(p[0]), "UF.Drf.AskOrigin"
    except Exception:
        pass
    return 0.0, "?"


def order_blocks(notes):
    """Колонки ТТ читаются СПРАВА НАЛЕВО: первая стоит над основной надписью,
    следующие левее (п. 6.3) — так же их собирал extract_tt_NX .py."""
    return sorted(notes, key=lambda n: -note_x(n)[0])


def _note_like(o):
    try:
        return o is not None and callable(getattr(o, "GetText", None))
    except Exception:
        return False


def ui_selection():
    """Выделенные объекты. В этом NX имена SelectionManager не угадываются, поэтому
    пробуем все варианты и в лог пишем ВСЕ: что есть в dir(), что вернул каждый
    метод и чем бросился — по этому логу и подбирается настоящее имя."""
    if TT is None or TT.get("theUI") is None:
        return [], "UI нет"
    sm = None
    for nm in ("SelectionManager", "Selector"):
        try:
            sm = getattr(TT["theUI"], nm)
        except Exception:
            sm = None
        if sm is not None:
            break
    if sm is None:
        return [], "у UI нет SelectionManager"
    try:
        names = [a for a in dir(sm) if re.search(r"selec|object|tag|count", a, re.I)]
        log("SelectionManager %s умеет: %s" % (type(sm).__name__, ", ".join(names[:40])))
    except Exception as e:
        log("dir(SelectionManager) не взят (%r)" % (e,))
    report = []
    # Имена и АРГУМЕНТЫ — из лога живого NX 2000 (там SelectionManager умеет
    # AskSelectionListCount, AskSelectionObjectList, AskSelectionTaggedObjectList,
    # GetNumSelectedObjects, GetSelectedObject(i), GetSelectedTaggedObject(i)).
    # Прежний код спотыкался на аргументах: AskSelectionObjectList() просил 1
    # аргумент ("Функция учитывает 1 аргументов. Обработано: 0"), а
    # GetNumSelectedObjects() вызывался с -1 и отвечал TypeError("takes no
    # arguments") — счёт не получался, по индексам никто не ходил, ВЫДЕЛЕННЫЙ ДО
    # ПУСКА БЛОК не находился. Поэтому каждый метод пробуется с разными наборами
    # аргументов, и в лог пишется, чем именно он ответил.
    def _ask(fn, shapes):
        """(значение, какие аргументы сработали) или (None, последняя ошибка)."""
        err = None
        for a in shapes:
            try:
                return fn(*a), a
            except Exception as e:
                err = e
        return None, err

    # (0) чем вообще можно достать объект по номеру — перебираем один раз
    IDX_METHODS = tuple(mn for mn in ("GetSelectedTaggedObject",   # доказан записью
                                      "AskSelectionObjectList", "GetSelectedObject",
                                      "AskSelectedObject", "GetSelectedObjectList",
                                      "GetObject", "Item")
                        if getattr(sm, mn, None) is not None)

    def _by_index(indices):
        """Обойти перечисленные номера и собрать объекты (теги -> объекты)."""
        objs = []
        for i in indices:
            for mn in IDX_METHODS:
                mf = getattr(sm, mn, None)
                if mf is None:
                    continue
                o = None
                for args in ((i,), (i, -1)):
                    try:
                        o = get_object(mf(*args))
                        if o is not None:
                            break
                    except Exception:
                        continue
                if o is not None:
                    objs.append(o)
                    break
        return objs

    # (1) списки целиком — если метод отдаёт всё сразу БЕЗ аргументов. Метод,
    # который чего-то требует, — это getter по индексу (AskSelectionObjectList(i)),
    # его место во втором проходе: иначе на двух выделенных блоках вернули бы
    # первый попавшийся.
    for nm in ("AskSelectionObjectList", "AskSelectionTaggedObjectList",
               "GetSelectedObjects", "GetSelectedObjectArray", "AskSelectedObjects",
               "GetSelectionData"):
        fn = getattr(sm, nm, None)
        if fn is None:
            continue
        got, a = _ask(fn, ((), ([],), (None,)))
        if got is None:
            report.append("%s() -> %r" % (nm, a))
            continue
        if a != ():
            continue
        objs = _flatten(got)
        report.append("%s%s -> %s, объектов %d" % (nm, str(a), type(got).__name__, len(objs)))
        if objs:
            return objs, report[-1]
    # (2) счётчик + обход по индексам
    for cn in ("GetNumSelectedObjects", "AskSelectionListCount",
               "GetSelectedObjectCount", "GetSelectedObjectCount2",
               "AskSelectedObjectCount"):
        fn = getattr(sm, cn, None)
        if fn is None:
            continue
        got_n, used = None, None
        for args in ((), (-1,), (0,)):
            try:
                got_n, used = int(fn(*args)), args
                break
            except Exception as e:
                n = e
        if got_n is None:
            report.append("%s -> %r" % (cn, n))
            continue
        report.append("%s%s = %d" % (cn, str(used), got_n))
        got_objs = _by_index(range(min(got_n, 60)))
        if got_objs:
            return got_objs, "%s%s, по индексам %d шт" % (cn, str(used), len(got_objs))
    # (3) счётчика так и не допросились — пробуем номера напрямую: 0 обязан
    # отдаться (в NX 2000 блоки достаются GetSelectedTaggedObject(i) — это видно
    # из записанного журнала), а стопаемся после двух пустых номеров подряд
    probe = _by_index(range(4))
    if probe:
        probe += _by_index(range(4, 64))
        report.append("без счётчика, по номерам 0.. -> %d объектов" % len(probe))
        return probe, report[-1]
    for line in report:
        log("  выделение: " + line)
    return [], "; ".join(report) or "методов выделения не нашёл"


def _marked_safe(n):
    """Помечен ли блок (через маркерный поиск ТТ.py — имя, атрибут, UF), но без
    риска уронить окно выбора."""
    try:
        return bool(TT["_is_marked"](n))
    except Exception:
        return False


def choose_notes(notes):
    """NX выделение не отдал — блоки выбираются мышью в списке (можно несколько —
    это колонки одного текста). Tk тот же, что у формы ТТ.py."""
    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception as e:
        log("tkinter недоступен (%r) — выбирать нечем." % (e,))
        return []
    rows = []
    for n in order_blocks(notes):
        try:
            t = note_lines(n)
        except Exception:
            t = []
        head = " / ".join(x.strip() for x in t[:2])[:86]
        mark = "ТТ " if _marked_safe(n) else "   "
        joined = " ".join(t).lower()
        hint = " <похоже на ТТ>" if (len(t) > 4 and ("\u0442\u0440\u0435\u0431\u043e\u0432\u0430\u043d" in joined
                                                     or "\u044d\u043b\u0435\u043a\u0442\u0440\u043e\u043c\u043e\u043d\u0442\u0430\u0436" in joined
                                                     or "\u0436\u0433\u0443\u0442" in joined)) else ""
        rows.append(("%s x=%-7.1f%2d \u0441\u0442\u0440%s  %s"
                     % (mark, note_x(n)[0], len(t), hint, head), n))

    picked = []
    try:
        root, env_saved = TT["make_tk_root"](tk)
    except Exception as e:
        log("Окно выбора не открывается (%r)." % (e,))
        return []
    try:
        root.title("ТТ_1.py \u2014 какие примечания \u044fвля\u044e\u0442\u0441\u044f ТТ?"
                   " (\u043a\u043e\u043b\u043e\u043d\u043a\u0438 \u2014 \u043d\u0435\u0441\u043a\u043e\u043b\u044c\u043a\u043e)")
        ttk.Label(root, text="Выделите все блоки одного текста (Ctrl/Shift), затем «Выбрать»;"
                             " двойной щелчок — взять этот блок:"
                  ).pack(anchor="w", padx=8, pady=(8, 2))
        lb = tk.Listbox(root, width=118, height=min(18, max(6, len(rows))),
                        selectmode="extended")
        for label, _n in rows:
            lb.insert("end", label)
        lb.pack(padx=8, pady=4)
        box = ttk.Frame(root)
        box.pack(pady=6)

        def take(all_rows=False):
            sel = list(lb.curselection())
            if all_rows and not sel:
                sel = [0]
            picked.extend([rows[i][1] for i in sel])
            root.destroy()

        def take_none():
            root.destroy()

        lb.bind("<Double-Button-1>", lambda e: take())
        ttk.Button(box, text="Выбрать", command=take).pack(side="right")
        ttk.Button(box, text="Отмена", command=take_none).pack(side="right", padx=6)
        root.protocol("WM_DELETE_WINDOW", take_none)
        try:
            root.attributes("-topmost", True)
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
            TT["close_root"](root)
            if root in TT["state"]().roots:
                TT["state"]().roots.remove(root)
            TT["_restore_tcl_env"](env_saved)
    except Exception as e:
        log("Окно выбора упало (%r)." % (e,))
        return []
    return picked


def marked_notes(part):
    """Все блоки, помеченные как ТТ: teh_treb, teh_treb2, teh_treb3... (одна
    аннотация = одна колонка, см. mark_note в ТТ.py)."""
    notes, how = TT["iter_notes"](part)
    out = []
    for n in (notes or []):
        try:
            if TT["_is_marked"](n):
                out.append(n)
        except Exception:
            continue
    return out, how


def match_by_geom(part, geom, notes=None, whence="из файла правки"):
    """Блоки по геометрии, записанной в файл правки ('# блоки: ...'). Нужен потому,
    что между шагами 1 и 2 NX успевает снять выделение, а метку teh_treb никто на
    чужих чертежах не вешал. Берём примечание, чей левый край и ширина ближе всего
    к записанным (допуск 25 мм); совпало не всё — возвращаем пустой список."""
    if not geom or not geom.get("n"):
        return [], "нет геометрии в файле"
    if notes is None:
        notes, _how = TT["iter_notes"](part)
    notes = [n for n in (notes or []) if _note_like(n)]
    if not notes:
        return [], "примечаний на листе нет"
    taken, out = set(), []
    for x, y, w in list(zip(geom["x"], geom["y"], geom["w"]))[:geom["n"]]:
        best, dist = None, None
        for n in notes:
            if id(n) in taken:
                continue
            try:
                bw, bh, corner, mhow = TT["measure_note"](n)
            except Exception:
                bw, corner = None, None
            if not corner:
                continue
            d = abs(corner[0] - x) + abs((bw or 0) - w)
            if d <= 50.0 and (dist is None or d < dist):
                best, dist = n, d
        if best is None:
            return [], "не нашлись все блоки (найдено %d из %d)" % (len(out), geom["n"])
        taken.add(id(best))
        out.append(best)
    return order_blocks(out), "по геометрии %s (%d блока)" % (whence, len(out))


def pick_blocks(part, geom=None):
    """Блоки ТТ (аннотация = колонка), упорядоченные для чтения. Порядок поиска:
    (1) выделение в NX; (2) метки teh_treb*; (3) геометрия из файла правки;
    (4) выбор из списка всех примечаний. Возвращает ([блоки], как_нашли)."""
    sel, how = ui_selection()
    notes = [o for o in sel if _note_like(o)]
    if len(notes) == 1:
        return order_blocks(notes), "выделен 1 блок (%s)" % how
    if len(notes) > 1:
        blocks = order_blocks(notes)
        log("Выделено %d примечаний — считаю их блоками одного текста (справа налево):"
            % len(notes))
        for i, n in enumerate(blocks, 1):
            try:
                head = " ".join(x.strip() for x in note_lines(n) if x.strip())[:60]
            except Exception:
                head = "?"
            log("  блок %d: x=%.1f  %s" % (i, note_x(n)[0], head))
        return blocks, "выделено %d блока (%s)" % (len(notes), how)
    mk, how2 = marked_notes(part)
    if mk:
        return order_blocks(mk), "атрибут %s*: блоков %d" % (TT["ATTR_NAME"], len(mk))
    one = None
    try:
        one = TT["find_existing_note"](part)
    except Exception as e:
        log("find_existing_note: %r" % (e,))
    if one is not None:
        return order_blocks([one]), "атрибут %s (один блок, старым способом)" % TT["ATTR_NAME"]
    mem = None if geom else load_blocks(part)
    got, howg = match_by_geom(part, geom or mem,
                              whence="tt_blocks.json" if mem else "из файла правки")
    if got:
        return got, howg
    log("Из выделения ничего (%s), помеченных %s нет (%s), по геометрии тоже (%s)"
        " — предлагаю список." % (how, TT["ATTR_NAME"], how2, howg))
    allnotes, how3 = TT["iter_notes"](part)
    if allnotes:
        chosen = choose_notes(allnotes)
        if chosen:
            return order_blocks(chosen), "выбрано из списка: %d блока (%s)" % (len(chosen), how3)
    return [], "не найдено (%s; %s)" % (how, how3)


def no_blocks_hint():
    """Что сказать, если блоков не нашли. К этому моменту в tt_journal.log уже
    есть строка «Чем NX отвечает на маркер …»: по ней видно, каким способом NX
    отдаёт имя и атрибут, если помеченные блоки не нашлись."""
    return ("Не нашёл, что править: выделите мышкой ВСЕ блоки технических"
            " требований (если их несколько) и запустите журнал снова; либо"
            " блоки должны быть помечены именем (атрибутом) '%s'. Если помечены,"
            " а журнал их не видит — в tt_journal.log ищите строку «Чем NX"
            " отвечает на маркер '%s»: там записано, чем именно NX отвечает на"
            " mark_note." % (TT["ATTR_NAME"], TT["ATTR_NAME"]))


def delete_note(note):
    """Удалить старый блок. Пробуем всё, чем принято; не вышло — скажем прямо."""
    tried = []
    for arg in (1, 0):
        try:
            note.Delete(arg)
            return True, "Note.Delete(%d)" % arg
        except Exception as e:
            tried.append("Delete(%d): %r" % (arg, e))
    part = None
    try:
        part = note.GetPart()
    except Exception:
        pass
    for nm in ("DeleteNoteObject", "Delete"):
        try:
            getattr(TT["NXOpen"].Session.GetSession().Parts.Work.Annotations, nm)([note])
            return True, "Annotations.%s([note])" % nm
        except Exception as e:
            tried.append("Annotations.%s([note]): %r" % (nm, e))
    log("Удалить не вышло: " + "; ".join(tried[:4]))
    return False, tried[0] if tried else "нечем"


# ------------------------------------------------------------------- режимы ---
BLOCKS_FILE = os.path.join(WORK_DIR, "tt_blocks.json")
# Память о том, ГДЕ стоят блоки ТТ. Нужна на случай, когда NX не отдаёт ни
# выделение, ни имя/атрибут: блоки находятся по месту (тот же match_by_geom), и
# журнал не гоняет каждый раз окно «выберите примечания из списка».


def save_blocks(part, slots):
    """Записать места блоков (левый край, низ, ширина) + имя файла: в следующий
    раз журнал найдёт их по геометрии. Молчит, если записать не вышло."""
    if not slots:
        return
    try:
        data = {"part": str(getattr(part, "LeafPartName", "")),
                "blocks": [{"x": round(x, 1), "y": round(y, 1), "w": round(w, 1)}
                           for x, y, w in slots]}
        with io.open(BLOCKS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        log("Места блоков сохранены: %s (%d блока) — в следующий раз найдусь по ним"
            % (os.path.basename(BLOCKS_FILE), len(slots)))
    except Exception as e:
        log("Сохранить места блоков не удалось (%r) — не страшно" % (e,))


def load_blocks(part):
    """Места блоков из прошлых запусков (или None). Чужой файл не берёт: на
    другом чертеже и блоки другие."""
    try:
        with io.open(BLOCKS_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None
    rows = d.get("blocks") or []
    if not rows:
        return None
    here = str(getattr(part, "LeafPartName", ""))
    if d.get("part") and here and d["part"] != here:
        log("tt_blocks.json от другого файла (%s) — места не беру." % d["part"])
        return None
    return {"n": len(rows),
            "x": [float(r.get("x", 0.0)) for r in rows],
            "y": [float(r.get("y", 0.0)) for r in rows],
            "w": [float(r.get("w", 0.0)) for r in rows]}


def collect(part, geom=None):
    """Лист -> (блоки, как нашли, места, строки текста). Блоки читаются СПРАВА
    НАЛЕВО: правый стоит над основной надписью, остальные левее (п. 6.3)."""
    blocks, how = pick_blocks(part, geom)
    lines, slots = [], []
    for n in blocks:
        ln = note_lines(n)
        lines.extend(ln)
        try:
            w, h, corner, mhow = TT["measure_note"](n)
        except Exception as e:
            w = h = None
            corner, mhow = None, repr(e)
        slots.append((corner[0] if corner else note_x(n)[0],
                      corner[1] if corner else 0.0,
                      w or TT["MAX_WIDTH_MM"]))
        log("Блок %d: %d строк, левый край %.1f, низ %.1f, ширина %.1f мм (%s)"
            % (len(slots), len(ln), slots[-1][0], slots[-1][1], slots[-1][2], mhow))
    save_blocks(part, slots)
    return blocks, how, slots, lines


def geom_str(slots):
    """Строка мест блоков для файла правки — по ней шаг 2 найдёт те же блоки."""
    return "блоки: %d | %s" % (len(slots),
                               " | ".join("x=%.1f низ=%.1f шир=%.1f" % (x, y, w)
                                          for x, y, w in slots))


# -------------------------------------------- локальная модель (Ollama и пр.) --
# Третий проверщик — локальная языковая модель: tt_ai.py (подпроцесс, только
# стандартная библиотека; в python, встроенном в NX, pip нет). Модель ОТВЕЧАЕТ НА
# ВОПРОСЫ: предлагает подозрительные слова и номер группы по п. 6.5, но текст на
# листе сама не меняет — предложения попадают в файл правки (строки '!') и в окно
# списка изменений. Спорное слово перепроверяется словарём: мелкая модель охотно
# «исправляет» то, что и так правильно.
AI_PY = os.path.join(WORK_DIR, "tt_ai.py")
AI_CMD = None            # шов для тестов: [python, подставка] вместо AI_PY
AI_EXTRA = []            # доп. аргументы (--replay файл — ответы без сервера)
AI_TIMEOUT = 240.0       # секунд на проверку: дольше всего грузится сама модель
AI_BATCH = 12            # пунктов за один запрос
AI_GROUP_SORT = True     # нераспознанные пункты вставлять в конец группы от модели
AI_ASK = True            # спрашивать разрешения (False — проверять молча, если стоит)
_ai_info = []            # кэш ответа --probe
GROUPS_65 = ("2 — требования к соединениям; 3 — размеры; 4 — расположение элементов; "
             "6 — другие требования по качеству; 7 — условия и методы испытаний; "
             "9 — маркирование; 13 — ссылки на другую КД; X — прочие")
GROUP_TITLES_HINT = {"2": "требования к соединениям", "3": "размеры",
                     "4": "расположение элементов", "6": "прочие по качеству",
                     "7": "условия и методы испытаний", "9": "маркирование",
                     "13": "ссылки на другую КД", "X": "прочие"}


def ai_cmd():
    """Чем запускать tt_ai.py: python, в котором сидит журнал (помощник использует
    только стандартную библиотеку, отдельный интерпретатор не нужен)."""
    if AI_CMD:
        return list(AI_CMD)
    exe = py_exe()          # НЕ sys.executable: в NX это ugraf.exe, не python
    return [exe, AI_PY] if exe else None


def ai_probe():
    """(стоит ли, {model, engine, url, models, loaded, version}). Кэш на пуск."""
    if _ai_info:
        return _ai_info[0]
    cmd = ai_cmd()
    if cmd is None:
        info = {"ok": False, "error": "нет python-интерпретатора вне NX (TT_PY)"}
    elif not AI_CMD and not os.path.isfile(AI_PY):
        info = {"ok": False, "error": "нет tt_ai.py рядом с журналом"}
    else:
        try:
            r = subprocess.run(cmd + ["--probe"] + list(AI_EXTRA),
                               capture_output=True, timeout=25, **helper_kwargs())
            info = json.loads(r.stdout.decode("utf-8", "replace"))
        except Exception as e:
            info = {"ok": False, "error": "%r" % (e,)}
    _ai_info[:] = [info]
    log("Локальная модель: %s" % (info.get("model") or
                                  "не найдена (%s)" % info.get("error", "?")))
    return info


def ai_available():
    info = ai_probe()
    return bool(info.get("ok")), info


def ai_run(batch):
    """Один запуск помощника: batch -> dict (или None, причина в логе)."""
    cmd = ai_cmd()
    if cmd is None:
        log("Модель не зову: нет python-интерпретатора вне NX.")
        return None
    tmp = os.path.join(WORK_DIR, "_tt_ai_batch_%d.json" % os.getpid())
    # AI_TIMEOUT — лимит ОДНОГО HTTP-запроса, а не всего batch: typos/swaps/groups
    # и несколько батчей выполняются последовательно. Передаём его помощнику,
    # а внешний subprocess ограничен на все запросы с запасом.
    request_timeout = max(1.0, float(AI_TIMEOUT))
    items_n = max(1, len(batch.get("items") or []))
    batch_size = max(1, int(AI_BATCH))
    chunks_n = (items_n + batch_size - 1) // batch_size
    wants_n = max(1, len(batch.get("want") or ["typos"]))
    requests_n = chunks_n * wants_n
    process_timeout = request_timeout * requests_n + 30.0
    try:
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False)
        r = subprocess.run(cmd + ["--run", "--in", tmp, "--batch", str(batch_size),
                                  "--timeout", str(request_timeout)] + list(AI_EXTRA),
                           capture_output=True, timeout=process_timeout, **helper_kwargs())
        out = json.loads(r.stdout.decode("utf-8", "replace"))
        if not out.get("ok"):
            log("Модель не ответила: %s" % out.get("error"))
        else:
            log("Модель %s: %s с; подозрительных слов %d, групп %d"
                % (out.get("model"), out.get("secs"), len(out.get("typos") or []),
                   len(out.get("groups") or [])))
        return out
    except Exception as e:
        log("Подпроцесс tt_ai.py не задался (%r) — продолжаем без модели" % (e,))
        return None
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def _one_per_group(base):
    """По одному образцу на группу из tt_base.json: по ним модель различает
    группы именно вашей номенклатуры (без образцов она лепила на всё «6»)."""
    out = {}
    for it in base:
        g = str(it.get("group", "X"))
        if g not in out and it.get("text"):
            out[g] = it
    return out


def ai_review(matched, base, words, eng):
    """Спросить модель про пункты. Возвращает (заметки {номер: [текст]},
    {номер: группа}); номера — порядок matched (1..N), они же в файле правки.

    Группу просим ТОЛЬКО для пунктов, которые база не опознала: для опознанных
    группа уже записана в tt_base.json, а на таксономии п. 6.5 модель ошибается."""
    texts = dict((i + 1, m["text"]) for i, m in enumerate(matched))
    rest = [i for i, m in enumerate(matched, 1) if m["item"] is None]
    want = ["typos", "swaps"] + (["groups"] if rest else [])
    res = ai_run({"items": [{"n": n, "text": texts[n]} for n in sorted(texts)],
                  "known": [], "want": want, "groups": GROUPS_65,
                  "examples": [{"group": g, "text": it["text"]}
                               for g, it in _one_per_group(base).items()]})
    notes = dict((n, []) for n in texts)
    groups = {}
    if not res:
        return notes, groups
    for x in res.get("typos") or []:
        n, word, fix = x.get("n"), x.get("word"), x.get("fix")
        if n not in texts or not word or not fix:
            continue
        if is_ref(word) or is_ref(fix):
            continue                                  # обозначения не трогаем
        if word.lower() in words[0] or hun_known(eng.get("hun"), word):
            continue                                  # словарь знает — вопроса нет
        notes[n].append("ИИ: «%s» — может быть «%s» (в словаре нет)" % (word, fix))
    for x in res.get("swaps") or []:
        # словарь тут не аргумент: «крепёж» — слово правильное, а подменено оно
        n, word, fix = x.get("n"), x.get("word"), x.get("fix")
        if n not in texts or not word or not fix or is_ref(word) or is_ref(fix):
            continue
        if len([l for l in notes[n] if "перепутано" in l]) >= 2:
            continue                                  # не засоряем пункт
        notes[n].append("ИИ: возможно, перепутано слово: «%s» -> «%s» (проверьте"
                        " по смыслу)" % (word, fix))
    for x in res.get("groups") or []:
        n, g = x.get("n"), str(x.get("group") or "")
        if n in texts and g and n in rest:
            groups[n] = g
            hint = GROUP_TITLES_HINT.get(g, "")
            notes[n].append("ИИ: пункт похож на группу %s%s (в базе группы нет)"
                            % (g, " — " + hint if hint else ""))
    return notes, groups


def ai_ask_run(matched, base, words, eng):
    """Спросить разрешения и проверить. ({}, {}) — модели нет или отказались."""
    ok, info = ai_available()
    if not ok:
        return {}, {}
    if AI_ASK and not TT["confirm"](
            "ТТ_1.py",
            "Проверить тексты локальной моделью?\n\n"
            "  Модель: %s\n"
            "  Займёт примерно минуту: первый запуск дольше — модель грузится"
            " в память.\n\n"
            "  Модель только задаёт вопросы: предложения попадут в файл правки"
            " (строки '!') и в окно списка изменений. Текст на листе она не"
            " меняет." % (info.get("model") or "?")):
        log("Проверка моделью отклонена пользователем.")
        return {}, {}
    return ai_review(matched, base, words, eng)


def move_ai_order(matched, groups):
    """Нераспознанные пункты (база их не нашла, и обычно они сваливаются в конец)
    вставить в конец ГРУППЫ, которую указала модель, а не в конец блока: по
    п. 6.5 требование про маркирование должно стоять среди маркирования, а не
    после всех прочих. Опознанные пункты НЕ переставляем — их порядок задан
    tt_base.json; среди своих группах нераспознанные идут после опознанных."""
    try:
        head = [m for m in matched if m["item"] is not None]
        rest = [(i, m) for i, m in enumerate(matched, 1) if m["item"] is None]
        if not rest or not any(groups.get(i) for i, _m in rest):
            return
        def rank(pair):
            i, _m = pair
            g = groups.get(i)
            return TT["group_rank"]({"group": g}) if g else 10 ** 6
        rest.sort(key=rank)                      # порядок среди самих себя
        out = [(TT["group_rank"](m["item"]), m) for m in head]
        for pair in rest:
            r = rank(pair)
            pos = len(out)
            if r < 10 ** 6:                      # группа известна — в конец группы
                while pos and out[pos - 1][0] > r:
                    pos -= 1
            out.insert(pos, (r, pair[1]))
            log("Пункт %r вставлен в группу %s (п. 6.5), а не в конец блока."
                % (pair[1]["text"][:40], groups.get(pair[0])))
        matched[:] = [m for _r, m in out]
    except Exception as e:
        log("Порядок по группам модели не меняю (%r)" % (e,))


def check_and_record(items, src, geom):
    """Порядок по п. 6.5, сверка с tt_base.json, орфография — и запись
    TT_правка_*.txt. Возвращает (matched, путь, число пунктов с вопросами)."""
    base = TT["load_base"]()
    matched = sort_items(items, base)
    words = build_dict(base)
    eng = dict(spell_engines())
    if eng.get("win"):
        # Windows-движок спрашиваем ОДНОЙ пачкой (подпроцесс дороже слова)
        wl = set()
        for t in items:
            wl.update(w.lower() for w in WORD_RE.findall(t) if not is_ref(w))
        eng["win_words"] = win_words(sorted(wl))
    for m in matched:
        m["issues"] = (m["issues"] or []) + spell_item(
            m["text"], words[0], words[1],
            m["item"] if (m["item"] and m["ratio"] >= SIM_WORDS) else None,
            eng)[:MAX_SUGGEST]
    notes, groups = ai_ask_run(matched, base, words, eng)
    for i, m in enumerate(matched, 1):
        m["issues"] = m["issues"] + notes.get(i, [])
    if groups and AI_GROUP_SORT:
        move_ai_order(matched, groups)
    body = render_file(matched, src, (len(words[0]), words[2],
                                      "; ".join(eng["report"])),
                       time.strftime("%Y-%m-%d %H:%M"), geom)
    out = os.path.join(WORK_DIR, "TT_правка_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
    with io.open(out, "w", encoding="utf-8") as f:
        f.write(body)
    n_iss = sum(1 for m in matched if m["issues"])
    log("Файл правки: %s — пунктов %d, с вопросами %d, не опознано %d"
        % (out, len(matched), n_iss, sum(1 for m in matched if m["item"] is None)))
    return matched, out, n_iss


def to_file(part):
    """Режим файла: блоки с листа -> TT_правка_*.txt, дальше текст правит человек."""
    blocks, how, slots, lines = collect(part)
    if not blocks:
        message(no_blocks_hint(), warn=True)
        return None
    items, parsed_how, dropped = parse_items(lines)
    if not items:
        message("В блоках (%d строк) не оказалось текста требований." % len(lines), warn=True)
        return None
    src = "%d блок(ов) (%s), %d строк -> %d пунктов%s" % (
        len(blocks), how, len(lines), len(items),
        "; убран заголовок: %s" % "; ".join(dropped) if dropped else "")
    matched, out, n_iss = check_and_record(items, src, geom_str(slots))
    log("Разбор: %s; убрано заголовков: %d" % (parsed_how, len(dropped)))
    message("Готово: блоков %d, пунктов %d, %d из них с вопросами (строки '!' в файле)."
            "\n\n%s\n\nПравьте файл, потом: Журнал -> ТТ_1.py -> \"Нет\" — разложу по"
            " тем же %d блокам. (Если правка в файле не нужна, отвечайте \"Да\" —"
            " тот же результат без файла, в одном запуске.)"
            % (len(blocks), len(matched), n_iss, out, len(blocks)))
    return out


def open_undo(what):
    """Метка отмены ПЕРЕД тем, как трогать чертёж: весь шаг журнала снимается
    одной Ctrl+Z. Без неё каждая смена текста — отдельный шаг отмены, и отменять
    пришлось бы по колонке. Метка видимая — её видно в «Правка -> Отменить».
    Не вышло — говорим прямо: тогда отмена будет по частям."""
    try:
        sess = TT["NXOpen"].Session.GetSession()
        # в NX Visible лежит в NXOpen.Session.MarkVisibility; в части сборок — на
        # самой сессии, поэтому пробуем и там, и там
        mv = getattr(sess, "MarkVisibility", None) or \
            getattr(TT["NXOpen"].Session, "MarkVisibility", None)
        sess.SetUndoMark(mv.Visible, what)
        log("Метка отмены: \"%s\" — снять одной Ctrl+Z" % what)
        return True
    except Exception as e:
        log("Метку отмены поставить не удалось (%r) — Ctrl+Z будет снимать по"
            " одному шагу, а не всё сразу." % (e,))
        return False


def post_fix(part, note, no, at=None, wp=None):
    """Довести блок до вида, как ТТ.py делает новые: точка привязки — низ-лево,
    выключка строк по ширине, имя teh_treb (колонки: teh_treb, teh_treb2, …) —
    иначе ТТ.py не найдёт эти ТТ и создаст дубли. Идемпотентно: можно гонять и по
    неизменённым блокам. Порядок важен: привязка и выключка МЕНЯЮТ рамку текста,
    поэтому низ-левый угол возвращаем на место после них."""
    al, real = TT["set_align"](part, note)
    log("Блок %d: позиция привязки — %s"
        % (no, real if al else "не применена (позицию держит place_exact)"))
    okj, howj = TT["justify_note"](part, note)
    log("Блок %d: выключка — %s" % (no, howj if okj else "не задана: " + howj))
    want = TT["ATTR_NAME"] if no == 1 else "%s%d" % (TT["ATTR_NAME"], no)
    named, attr = TT["mark_note"](note, want)
    log("Блок %d: имя '%s' %s%s" % (no, want, "установлено" if named else "НЕ установлено",
                                    "" if attr else "; атрибут задать не удалось"))
    if not named:
        message("Блок %d: имя '%s' установить не удалось — назначьте вручную,"
                " иначе ТТ.py эти ТТ не найдёт и создаст дубли." % (no, want), warn=True)
    if at:
        # текст мог стать длиннее: NX держит блок за центр, поэтому низ-левый угол
        # возвращаем на то же место, что был
        try:
            TT["place_exact"](note, at[0], at[1])
        except Exception as e:
            log("Блок %d: низ-левый угол не зафиксировал (%r) — проверьте, чтобы"
                " текст не залез на основную надпись." % (no, e))
    # ширина: блок ровно по самой длинной строке, сверяемся с целью и говорим,
    # если не сошлось (и почему)
    try:
        w_now, _h, _c, _m = TT["measure_note"](note)
    except Exception:
        w_now = None
    if w_now:
        d = w_now - TT["MAX_WIDTH_MM"]
        if wp:
            # сверка с РАСЧЁТОМ этого блока (не с целью): если факт и расчёт
            # разошлись, врёт не разметка текста, а модель — ширина знаков
            # (TEXT_WIDTH_SCALE) или длина полей <…> на листе (CALLOUT_GUESS)
            dc = w_now - wp
            log("Блок %d: ширина на листе %.1f мм, расчёт был %.1f мм (%+.1f), цель"
                " %.0f мм (%+.1f)%s"
                % (no, w_now, wp, dc, TT["MAX_WIDTH_MM"], d,
                   "" if abs(dc) <= 2.0 else
                   (" — факт шире расчёта: знаки на листе шире (увеличьте"
                    " TEXT_WIDTH_SCALE) или поля <…> длиннее %d знаков"
                    " (CALLOUT_GUESS, сейчас %d)" % (CALLOUT_GUESS, CALLOUT_GUESS)
                    if dc > 0 else
                    " — факт уже расчёта: знаки уже (TEXT_WIDTH_SCALE) или поля"
                    " <…> короче %d знаков (CALLOUT_GUESS, сейчас %d)"
                    % (CALLOUT_GUESS, CALLOUT_GUESS))))
        else:
            log("Блок %d: ширина на листе %.1f мм (цель %.0f, %+.1f)%s"
                % (no, w_now, TT["MAX_WIDTH_MM"], d,
                   "" if abs(d) <= 2.0 else
                   (" — шире цели: модель ширины знаков занижает, уменьшите"
                    " TEXT_WIDTH_SCALE" if d > 0 else
                    " — уже цели: слов на колонку не хватает, растянуть нечем")))
    return want


def note_methods(note):
    """Что у аннотации вообще можно спросить про текст — в лог, если догадки не
    сработали: по этой строке видно настоящее имя метода данного NX."""
    try:
        return sorted(a for a in dir(note)
                      if re.search(r"text|set|edit|label|string|line", a, re.I))
    except Exception:
        return []


def _same_text(note, lines):
    """Прочитался ли ровно тот текст, который записали."""
    try:
        got = [g.strip() for g in note_lines(note) if g.strip()]
    except Exception:
        return False
    want = [w.strip() for w in lines if w.strip()]
    return bool(want) and got == want


def set_text(note, lines):
    """Меняет текст аннотации НА МЕСТЕ, не удаляя её. Набор способов такой, потому
    что в разных версиях NX Open текст сетится то SetText, то полем, то через UF;
    что сработало — пишется в лог. Возвращает (получилось, чем)."""
    tried = []
    for name in ("SetText", "SetNoteText", "SetTextLines", "ChangeText"):
        m = getattr(note, name, None)
        if m is None:
            continue
        for arg in (list(lines), "\n".join(lines)):
            try:
                m(arg)
                if not _same_text(note, lines):
                    log("Блок: %s(%s) отработал, но прочиталось не то —"
                        " проверьте текст глазами." % (name, type(arg).__name__))
                return True, "%s(%s)" % (name, type(arg).__name__)
            except Exception as e:
                tried.append("%s(%s) -> %r" % (name, type(arg).__name__, e))
    for prop in ("Text", "String"):
        try:
            setattr(note, prop, list(lines))
        except Exception as e:
            tried.append("%s = list -> %r" % (prop, e))
            continue
        # свойства NXOpen обычно read-only, а в Python присвоить атрибут можно
        # кому угодно — верим только если текст прочитался ровно такой
        if _same_text(note, lines):
            return True, "%s = list" % prop
        tried.append("%s = list -> back не прочиталось так же" % prop)
    drf = getattr(TT["theUF"], "Drf", None)
    names = [n for n in dir(drf)
             if "text" in n.lower() and n.lower().startswith(("set", "edit", "change"))] \
        if drf is not None else []
    for name in names:
        f = getattr(drf, name, None)
        if not callable(f):
            continue
        for arg in (list(lines), "\n".join(lines)):
            try:
                f(note.Tag, arg)
                return True, "UF.Drf.%s(%s)" % (name, type(arg).__name__)
            except Exception as e:
                tried.append("UF.Drf.%s(%s) -> %r" % (name, type(arg).__name__, e))
    log("Текст на месте изменить не удалось. Доступно у аннотации: %s"
        % (", ".join(note_methods(note)) or "ничего"))
    for t in tried:
        log("  пробовал: %s" % t)
    return False, tried[0] if tried else "метода смены текста не найдено"


def _flat(text_lines):
    """Строки в одну строку сжатым пробелом — сравнить, изменились ли слова."""
    return " ".join(l.strip() for l in text_lines if l.strip())


def vis(line):
    """Строка для окна: ведущие пробелы заменены на «·», иначе отступ первой строки
    пункта (5 пробелов) в proportional-шрифте не виден глазом."""
    n = len(line) - len(line.lstrip(" "))
    return "\u00b7" * n + line[n:]


def indent_check(lines):
    """Отступы по месту (FIRST_LINE_INDENT / CONTINUE_INDENT из ТТ.py): первая
    строка пункта — с 5 пробелов, продолжение — от левого края.
    Начало пункта узнаём по номеру, который ПРОДОЛЖАЕТ ряд (тот же признак, что в
    parse_items): иначе строка продолжения «50 ± 5 мм» стала бы пунктом, а «1.1 по
    чертежу» — пунктом 1. Возвращает (заметка для окна, [нарушения])."""
    need = len(TT["FIRST_LINE_INDENT"])
    cont = TT["CONTINUE_INDENT"]
    cand = re.compile(r"^(\s*)(\d{1,3})([.)]?)(?:\s|$)")
    starts = conts = 0
    bad = []
    prev = None
    in_list = False          # шли строки перечисления ('- …'): для них свой отступ
    for n, l in enumerate(lines, 1):
        if not l.strip():
            continue
        m0 = LIST_RE.match(l)
        if m0:
            conts += 1                       # позиция перечисления — не пункт
            in_list = True
            if len(l) - len(l.lstrip(" ")) != len(cont):
                bad.append("строка %d: перечисление с %d пробелами, надо %d"
                           % (n, len(l) - len(l.lstrip(" ")), len(cont)))
            continue
        if in_list and l.startswith(LIST_INDENT):
            conts += 1                       # продолжение длинной позиции перечня
            continue
        m = cand.match(l)
        num = int(m.group(2)) if m else None
        head = bool(m) and (prev is None or num == prev + 1)
        if head:
            in_list = False                  # с нового пункта перечень кончился
            prev = num
            starts += 1
            if len(m.group(1)) != need:
                bad.append("строка %d: пункт %s начался с %d пробелов, надо %d"
                           % (n, m.group(2), len(m.group(1)), need))
        else:
            conts += 1
            # CONTINUE_INDENT = "" — значит продолжение строго от края
            if len(l) - len(l.lstrip(" ")) != len(cont):
                bad.append("строка %d: продолжение с %d пробелами, надо %d"
                           % (n, len(l) - len(l.lstrip(" ")), len(cont)))
    note = "отступы: %d первых строк по %d пробела, %d продолжений от левого края" % (
        starts, need, conts)
    return note, bad


def plan_text(plan, left, warns, src, fmt):
    """Человеческий список того, что будет сделано (для окна подтверждения).
    Отступы видно («·» = пробел) и проверяются, чтобы не открывать ради этого
    файл правки в блокноте."""
    import difflib
    out = ["Файл: %s      Лист: %s      Блоков: %d" % (src, fmt, len(plan)),
           "«\u00b7» — это пробелы: первая строка пункта \u0441 5 пробелов, продолжение \u2014 от"
           " левого края (п. 6.6). В сравнении слов пробелы не учитываются.", ""]
    nf = sum(1 for p in plan for l in p["new"] if FIELD_RE.search(l))
    if nf:
        out.append("В %d строках есть поля <…> (поз. из спецификации): на листе вместо"
                   " них номер позиции, в расчёте ширины считаем его по %d знакам"
                   " (CALLOUT_GUESS — от него зависит, блок выйдет 175 мм или меньше)."
                   % (nf, CALLOUT_GUESS))
    for p in plan:
        head = "Блок %d  (x=%.0f, низ=%.0f, ширина %.0f → ~%.0f мм): %d строк -> %d" % (
            p["no"], p["x"], p["y"], p["w"], p.get("wp", p["w"]),
            len(p["old"]), len(p["new"]))
        note, bad = p.get("ind") or indent_check(p["new"])
        out.append(head)
        out.append("  " + note + (" — нарушений нет" if not bad else ""))
        for b in bad:
            out.append("  ВНИМАНИЕ: " + b)
        if not p["old"]:
            out.append("  [нового блока раньше не было]")
        elif [x.strip() for x in p["old"] if x.strip()] == \
                [x.strip() for x in p["new"] if x.strip()]:
            if p["old"] == p["new"]:
                out.append("  БЕЗ ИЗМЕНЕНИЙ")
            elif len(p["old"]) == len(p["new"]):
                out.append("  слова те же — меняются только отступы")
            else:
                out.append("  слова те же — меняются переносы (и, возможно, отступы)")
        else:
            d = [l for l in difflib.unified_diff([vis(x) for x in p["old"] if x.strip()],
                                                [vis(x) for x in p["new"] if x.strip()],
                                                lineterm="", n=1)
                 if l[:1] in "+-" and l[:3] not in ("+++", "---")]
            out.append("  разница: +%d строк, -%d"
                       % (sum(1 for l in d if l[0] == "+"), sum(1 for l in d if l[0] == "-")))
            for l in d[:60]:
                out.append("  " + l)
            if len(d) > 60:
                out.append("  ... ещё %d строк разницы (полностью — в tt_journal.log)"
                           % (len(d) - 60))
        out.append("  как будет выглядеть:")
        for l in p["new"][:MAX_PREVIEW]:
            out.append("    " + vis(l))
        if len(p["new"]) > MAX_PREVIEW:
            out.append("    ... ещё %d строк (полный текст блока — в файле правки)"
                       % (len(p["new"]) - MAX_PREVIEW))
        out.append("")
    for j in left:
        out.append("Блок %d: пунктов на все блоки не хватило — этот блок ТРОГАТЬ"
                   " НЕ БУДЕМ, удалите его вручную, если он лишний." % j)
    for w in warns:
        out.append("")
        out.append("ВНИМАНИЕ: " + w)
    out.append("")
    out.append("После «Применить» всё снимается одной Ctrl+Z (метка отмены"
               " видна в «Правка -> Отменить»).")
    out.append("Кроме текста каждый блок получит то же, что делает ТТ.py: точку"
               " привязки — низ-лево, выключку строк по ширине и имя teh_treb"
               " (колонки: teh_treb, teh_treb2, …).")
    out.append("Проверка орфографии — %s. Орфографию журнал НЕ правит: спорные"
               " слова перечислены в файле правки над своим пунктом (строки '!')."
               % "; ".join(spell_engines()["report"]))
    return "\n".join(out)


def show_changes(text, button="Применить"):
    """Показывает список изменений и спрашивает, применить ли их. Tk (тот же, что
    у формы ТТ.py); если Tk недоступен — NXMessageBox со срезанным списком."""
    log("СПИСОК ИЗМЕНЕНИЙ:\n" + text)
    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception as e:
        log("Tk недоступен (%r) — спрошу через NXMessageBox." % (e,))
        short = text if len(text) < 1100 else text[:1100] + "\n... (дальше — в логе)"
        return bool(TT["confirm"]("ТТ_1.py", short + "\n\n%s?" % button))
    answer = []
    try:
        root, env_saved = TT["make_tk_root"](tk)
    except Exception as e:
        log("Окно списка изменений не открылось (%r) — спрошу через NXMessageBox." % (e,))
        return bool(TT["confirm"]("ТТ_1.py", text[:1100] + "\n\n%s?" % button))
    try:
        root.title("ТТ_1.py \u2014 \u0447\u0442\u043e \u0438\u0437\u043c\u0435\u043d\u0438\u0442\u0441\u044f"
                   " \u043d\u0430 \u043b\u0438\u0441\u0442\u0435")
        txt = tk.Text(root, width=120, height=28, wrap="word", padx=8, pady=6,
                      font=("Courier New", 9))
        txt.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        txt.tag_configure("add", foreground="#0a6b1f")
        txt.tag_configure("del", foreground="#a1111a")
        for ln in text.split("\n"):
            # «+»/«-» в начале — маркеры разницы, они стоят сразу после двух
            # пробелов отступа. Строка перечисления внутри пункта («- гайки
            # поз. 40 — 4,3 Н*м») в предпросмотре блока идёт с 4 пробелами и
            # краситься под удаление не должна.
            m = re.match(r"^ {0,2}([+-])(?=\S)", ln)
            tag = {"+": "add", "-": "del"}.get(m.group(1)) if m else ""
            txt.insert("end", ln + "\n", tag)
        txt.configure(state="disabled")
        box = ttk.Frame(root)
        box.pack(pady=6)

        def yes():
            answer.append(True)
            root.destroy()

        def no():
            answer.append(False)
            root.destroy()

        ttk.Button(box, text=button, command=yes).pack(side="right")
        ttk.Button(box, text="\u041e\u0442\u043c\u0435\u043d\u0430",
                   command=no).pack(side="right", padx=6)
        root.protocol("WM_DELETE_WINDOW", no)
        try:
            root.attributes("-topmost", True)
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
            TT["close_root"](root)
            if root in TT["state"]().roots:
                TT["state"]().roots.remove(root)
            TT["_restore_tcl_env"](env_saved)
    except Exception as e:
        log("Окно списка изменений упало (%r)." % (e,))
        return False
    log("Окно изменений: %s" % ("«Применить»" if answer and answer[0]
                                 else "«Отмена»/закрыто без ответа"))
    return bool(answer and answer[0])


def apply_items(part, items, blocks, slots, src, rec=""):
    """Готовые пункты -> план по ТЕМ ЖЕ блокам -> окно изменений -> применить.
    slots — [(левый край, низ, ширина), …] по блокам справа налево. Текст меняется
    НА МЕСТЕ (аннотации не удаляются), число блоков остаётся каким было: сколько
    колонок на листе, столько и остаётся, текст делится между ними поровну."""
    log("Пунктов к разметке: %d; блоков на листе: %d" % (len(items), len(blocks)))

    place = None
    try:
        place = TT["tt_placement"](part)
    except Exception as e:
        log("Привязку не удалось посчитать (%r)." % (e,))
    if place:
        log("Лист: формат %s, %.0f x %.0f мм — %s"
            % (place["tb"]["fmt"], place["tb"]["W"], place["tb"]["H"], place["tb"]["how"]))
    line_h = TT["LETTER_HEIGHT_MM"] * TT["LINE_SPACING"]
    band = (place["tb"]["frame_top"] - (min([s[1] for s in slots]) if slots
                                        else (place["y"] if place else 78.0))) \
        if place else 0.0
    cap = max(1, int(band / line_h)) if place else 10 ** 6

    # Ширины у аннотации NX как свойства нет: рамка всегда ровно по самой длинной
    # строке. Значит «блок шириной 175 мм» делается НЕ сохранением переносов с
    # листа, а переносом ПО 175 мм: строки заполняют ширину, и блок становится
    # таким, как велено (если слов на колонку хватает). Что было на листе — только
    # показываем: после правки ширина изменится.
    if slots:
        was = max(w for _x, _y, w in slots)
        if abs(was - TT["MAX_WIDTH_MM"]) > 1.0:
            log("Блоки на листе %.0f мм — переношу по %.0f мм (MAX_WIDTH_MM):"
                " после правки блок будет ~%.0f мм."
                % (was, TT["MAX_WIDTH_MM"], TT["MAX_WIDTH_MM"]))
    groups = [(n, wrap_block(n, t)) for n, t in enumerate(items, 1)]
    lines = [ln for _n, g in groups for ln in g]
    if blocks:
        nblk = len(blocks)
        even = max(1, -(-len(lines) // nblk))
        columns = TT["pack_columns"](groups, even, nblk)
        tall = max(len(c) for c in columns) * line_h
        log("Текст: %d пунктов, %d строк; блоков %d, в блоке до %d строк (%.0f мм)"
            % (len(items), len(lines), nblk, max(len(c) for c in columns), tall))
        if place and tall > band:
            log("ВНИМАНИЕ: текста больше, чем влезает в %d блок(а) (нужно %.0f мм,"
                " места %.0f мм) — блок вырастет вверх за рамку. Либо снимите часть"
                " требований, либо добавьте на лист ещё блок и запустите журнал заново."
                % (nblk, tall, band))
    else:
        # блоков на листе нет вовсе (ТТ ещё не создавали) — тогда создаём, как ТТ.py
        fit = TT["columns_fit"](place["tb"], place["x"]) if place else 0
        columns = TT["pack_columns"](groups, cap, 0)
        if fit and len(columns) > fit:
            log("ВНИМАНИЕ: нужно %d колонок, по ширине влезает %d — лишнее дорастёт"
                " вверх." % (len(columns), fit))
            columns = TT["pack_columns"](groups, cap, fit)
        log("Блоков на листе не нашлось — создам %d новых (текст: %d пунктов,"
            " %d строк)." % (len(columns), len(items), len(lines)))

    plan, warns = [], []
    for i, col in enumerate(columns):
        x_i, y_i = (slots[i][0], slots[i][1]) if i < len(slots) else (
            (place["x"] - i * (TT["MAX_WIDTH_MM"] + TT["COL_GAP"]), place["y"]) if place
            else (0.0, 0.0))
        if y_i <= 0 and place:
            y_i = place["y"]
        ind = indent_check(col)
        for b in ind[1]:
            log("ВНИМАНИЕ (блок %d): %s" % (i + 1, b))
        wp = max([fwidth(l) for l in col] or [0.0])     # что получится (поля по мерке)
        if place and x_i + wp > place["tb"]["frame_right"] + 0.01:
            warns.append("блок %d при ширине %.0f мм упрётся в правую рамку (%.0f"
                         " мм): левый край %.0f мм — сдвиньте блок левее или"
                         " уменьшите MAX_WIDTH_MM."
                         % (i + 1, wp, place["tb"]["frame_right"], x_i))
        if TT["MAX_WIDTH_MM"] - wp > 8.0:
            warns.append("блок %d выйдет ~%.0f мм, а не %.0f: самая длинная строка"
                         " короче — растянуть нечем (у аннотации нет ширины), на"
                         " колонку текста мало." % (i + 1, wp, TT["MAX_WIDTH_MM"]))
        plan.append({"ind": ind, "no": i + 1, "col": col, "x": x_i, "y": y_i, "wp": wp,
                     "w": (slots[i][2] if i < len(slots) else TT["MAX_WIDTH_MM"]),
                     "note": blocks[i] if i < len(blocks) else None,
                     "old": note_lines(blocks[i]) if i < len(blocks) else []})
    if place and blocks and tall > band:
        warns.append("текста больше, чем влезает в %d блок(а): нужно %.0f мм, места"
                     " %.0f мм — блоки вырастут вверх%s."
                     % (len(blocks), tall, band,
                        " и выйдут за рамку" if place else ""))
    if not blocks:
        warns.append("блоков ТТ на листе не нашлось — %d блок(ов) будут СОЗДАНЫ"
                     " заново над основной надписью." % len(columns))
    left = list(range(len(columns) + 1, len(blocks) + 1))
    summary = plan_text([{"no": p["no"], "old": p["old"], "new": p["col"], "x": p["x"],
                          "y": p["y"], "w": p["w"], "wp": p["wp"], "ind": p["ind"]}
                         for p in plan], left, warns, src,
                        place["tb"]["fmt"] if place else "?")
    if not show_changes(summary):
        log("Отменено пользователем на списке изменений — чертёж не тронут.")
        return

    open_undo("ТТ_1.py: ТТ (%s)" % (os.path.basename(rec) if rec else src))
    done, replaced = [], []
    for p in plan:
        i, col, x_i, y_i = p["no"] - 1, p["col"], p["x"], p["y"]
        wp_i = p.get("wp")            # расчётная ширина блока: с ней сверяем факт
        note = p["note"]
        if note is not None and p["old"] == col:
            log("Блок %d: текст без изменений — довожу привязку, выключку и имя."
                % p["no"])
            post_fix(part, note, p["no"], wp=wp_i)
            done.append(note)
            continue
        if note is not None:
            ok, how2 = set_text(note, col)
            if ok:
                log("Блок %d: текст изменён на месте — %s" % (p["no"], how2))
                post_fix(part, note, p["no"], at=(x_i, y_i), wp=wp_i)
                done.append(note)
                continue
            if not TT["confirm"]("ТТ_1.py",
                    "Блок %d: менять текст на месте не умею (%s).\n"
                    "Удалить его и создать такой же на том же месте?" % (p["no"], how2)):
                message("Блок %d оставлен со СТАРЫМ текстом. Файл правки на месте: %s"
                        % (p["no"], rec or "не сохранялся"), warn=True)
                return
            okd, howd = delete_note(note)
            log("Блок %d: на месте не вышло (%s), старый %s"
                % (p["no"], how2, "удалён" if okd else "НЕ удалён (%s)" % howd))
        try:
            p2 = dict(place or {})
            p2.update({"x": x_i, "y": y_i})
            if place:
                p2["tb"] = place["tb"]
            note = TT["create_note"](part, col, p2)
        except Exception as e:
            log(repr(e))
            message("Создать блок %d не удалось: %r\n\nФайл правки никуда не делся:"
                    " %s" % (p["no"], e, rec or "не сохранялся"), warn=True)
            return
        replaced.append(note)
        log("Блок %d: создан заново на месте старого (x=%.1f, низ=%.1f)"
            % (p["no"], x_i, y_i))
        post_fix(part, note, p["no"], wp=wp_i)   # привязка/выключка уже в create_note
        done.append(note)
    for j in range(len(columns), len(blocks)):
        log("ВНИМАНИЕ: пунктов меньше, чем блоков — блок %d (%s) остался БЕЗ изменений."
            " Удалите его вручную, если он лишний."
            % (j + 1, str(getattr(blocks[j], "Name", "аннотация"))))
    message("ТТ приведены: пунктов %d, строк %d, блоков %d (изменено на месте %d,"
            " создано заново %d). Источник — %s.\nПроверьте текст и размещение"
            " (п. 6.2, 6.3). Не понравится — Ctrl+Z отменяет весь шаг целиком."
            % (len(items), len(lines), len(done),
               len(done) - len(replaced), len(replaced), src))
    return done


def to_drawing(path=None):
    """Режим файла (шаг 2): TT_правка_*.txt -> те же блоки на листе."""
    path = path or newest_out_file()
    if not path or not os.path.isfile(path):
        message("Не найден файл правки (TT_правка_*.txt рядом с журналом). Сначала"
                " режим файла: выделите блоки ТТ и ответьте \"Нет\".", warn=True)
        return None
    text = io.open(path, encoding="utf-8").read()
    items = parse_file(text)
    if not items:
        message("В %s не осталось пунктов — файл пустой/испорченный." % path, warn=True)
        return None
    part = TT["NXOpen"].Session.GetSession().Parts.Work
    blocks, _how, slots, _lines = collect(part, read_geom(text))
    return apply_items(part, items, blocks, slots, os.path.basename(path), path)


def to_live(part):
    """Один запуск: блоки с листа -> пункты -> окно изменений -> применить. Файл
    правки всё равно пишется — это запись того, что стало, и заготовка на случай
    ручной правки (её затем применяет to_drawing)."""
    blocks, how, slots, lines = collect(part)
    if not blocks:
        message(no_blocks_hint(), warn=True)
        return None
    items, parsed_how, dropped = parse_items(lines)
    if not items:
        message("В блоках (%d строк) не оказалось текста требований." % len(lines), warn=True)
        return None
    src = "%d блок(ов) с листа (%s), %d строк -> %d пунктов" % (
        len(blocks), how, len(lines), len(items))
    matched, out, n_iss = check_and_record(items, src, geom_str(slots))
    log("Разбор: %s; убрано заголовков: %d; с вопросами: %d"
        % (parsed_how, len(dropped), n_iss))
    if n_iss:
        message("Часть пунктов спорна (%d) — подсказки в файле: %s\n"
                "В окне изменений увидите только правку порядка, нумерации и"
                " механики; орфографию журнал сам не меняет." % (n_iss, out))
    # текст берём из matched: он уже отсортирован по п. 6.5 и с механикой MECH
    return apply_items(part, [m["text"] for m in matched], blocks, slots, src, out)


# --------------------------------------------------------------------- пуск ---
def ask3(title, text):
    """Да / Нет / Отмена (коды NXMessageBox 1 / 2 / 3). Диалога нет — считаем «Да»,
    но пишем об этом в лог."""
    ui = TT.get("theUI")
    nx = TT["NXOpen"]
    bt = getattr(getattr(nx, "NXMessageBox", None), "ButtonType", None)
    if ui is None or bt is None:
        log("[подтверждение пропущено] %s -> Да" % title)
        return 1
    try:
        r = int(ui.NXMessageBox.Show(title, TT["_dlg"]("Question"), text, bt.YesNoCancel))
    except Exception as e:
        log("[подтверждение пропущено] %s (%r) -> Да" % (title, e))
        return 1
    log("[подтверждение] %s -> %s" % (title, {1: "Да", 2: "Нет", 3: "Отмена"}.get(r, "код %s" % r)))
    return r


def run_body():
    global TT
    TT = load_tt()
    log("=== ТТ_1.py: ревизия технических требований (пуск) ===")
    nx = TT["NXOpen"]
    part = nx.Session.GetSession().Parts.Work
    ok, why = TT["is_drawing"](part)
    log("Активный файл: %s (%s)" % (getattr(part, "LeafPartName", "?"), why))
    if not ok:
        message("Открыт не чертёж (%s) — ТТ править негде." % why, warn=True)
        return
    r = ask3(
        "ТТ_1.py",
        "ТТ на листе приведутся к правилам, по которым их делает ТТ.py: строки"
        " пунктов склеиваются, текст переносится по фактической ширине блока,"
        " нумерация сквозная, порядок по п. 6.5, заголовок убирается, ссылки"
        " (ГОСТы, \u00abрис.\u00bb, \u00abтабл.\u00bb, \u00abпоз.\u00bb, XXX/YYY, размеры) не"
        " трогаются. Блоки остаются на своих местах, текст меняется на месте."
        "\n\n"
        "  \"Да\"     — один запуск: собрать с листа, показать список изменений,"
        "\n             после \"Применить\" записать в те же блоки."
        "\n             (файл TT_правка_*.txt всё равно запишется — как запись)"
        "\n\n"
        "  \"Нет\"    — режим файла: собрать с листа в TT_правка_*.txt, ВЫ правите"
        "\n             текст руками, потом снова ТТ_1.py -> \"Нет\" -> применю."
        "\n\n"
        "  \"Отмена\" — ничего не делаю.")
    if r == 3:
        log("Отменено пользователем.")
        return
    if r == 2:
        to_file(part)
    else:
        to_live(part)
    log("=== готово ===")


def run():
    try:
        run_body()
    except Exception:
        tb = traceback.format_exc()
        log(tb)
        try:
            (TT or {}).get("message", lambda *a, **k: None)(
                "ТТ_1.py", "Ошибка (подробности в tt_journal.log):\n%s" % tb, warn=True)
        except Exception:
            pass


if __name__ == "__main__":
    run()
