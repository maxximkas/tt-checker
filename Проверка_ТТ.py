# -*- coding: utf-8 -*-
"""
Проверка_ТТ.py — автономная проверка технических требований в NX 1980/2000.

Кнопка в форме проверяет ВЫБРАННЫЕ аннотации или уже существующие аннотации с
известным именем/атрибутом (по умолчанию teh_treb, teh_treb2, ...). Журнал:
  * разбирает текст на пункты;
  * сверяет каждый пункт со tt_base.json;
  * проверяет порядок групп и позиций по ГОСТ Р 2.316-2023 п. 6.5;
  * проверяет орфографию словарями и локальной моделью tt_ai.py;
  * пишет HTML-отчёт в reports/ и открывает его в браузере.

Чертёж журнал НЕ изменяет: никаких SetText, CreateNote, Delete, маркировки или
перестановки блоков. Это отдельная копия проекта; основные журналы рядом не
используются и не меняются.

Запуск в NX: Сервис (Tools) -> Журнал (Journal) -> выбрать этот файл.
Для локальной модели нужен Ollama на 127.0.0.1:11434 (или другой поддерживаемый
localhost-сервер) и обычный python.exe вне NX; путь можно задать в конфиге.
"""
import datetime
import html
import io
import json
import os
import re
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

nx_fields = None
nx_assembly = None
tt_symbols = None


def _initial_project_dir():
    """Каталог журнала даже если NX не передал __file__."""
    script = globals().get("__file__")
    if script and os.path.isfile(script):
        return os.path.dirname(os.path.abspath(script))
    try:
        import NXOpen
        journal = NXOpen.Session.GetSession().ExecutingJournal
        return os.path.dirname(os.path.abspath(journal))
    except Exception:
        return os.getcwd()


PROJECT_DIR = _initial_project_dir()


def _load_nx_fields():
    """Явно загружает модуль из каталога журнала, даже без каталога в sys.path."""
    global nx_fields
    if nx_fields is not None:
        return nx_fields
    import importlib.util
    path = os.path.join(PROJECT_DIR, "nx_fields.py")
    spec = importlib.util.spec_from_file_location("check_tt_nx_fields", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    nx_fields = module
    return module


def _load_nx_assembly():
    """Load the read-only assembly/CALLOUT index helper from this project."""
    global nx_assembly
    if nx_assembly is not None:
        return nx_assembly
    import importlib.util
    path = os.path.join(PROJECT_DIR, "nx_assembly.py")
    spec = importlib.util.spec_from_file_location("check_tt_nx_assembly", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_tt_nx_assembly"] = module
    spec.loader.exec_module(module)
    nx_assembly = module
    return module


def _load_tt_symbols():
    """Load the read-only tt_symbol adapter from this project directory."""
    global tt_symbols
    if tt_symbols is not None:
        return tt_symbols
    import importlib.util
    path = os.path.join(PROJECT_DIR, "tt_symbols.py")
    spec = importlib.util.spec_from_file_location("check_tt_symbols", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_tt_symbols"] = module
    spec.loader.exec_module(module)
    tt_symbols = module
    return module


REPORT_DIR = os.path.join(PROJECT_DIR, "reports")
LOG_FILE = os.path.join(PROJECT_DIR, "check_tt.log")
CONFIG_FILE = os.path.join(PROJECT_DIR, "check_tt_config.json")

# Загружаются только при запуске в NX. Так модуль можно импортировать для
# автономных тестов HTML и тестирования без NXOpen.
T1 = None
TT = None


def _root_registry():
    """Свои roots переживают перезапуск журнала, но не общий tt_nx_state."""
    name = "check_tt_nx_state"
    module = sys.modules.get(name)
    if module is None:
        import types
        module = types.ModuleType(name)
        sys.modules[name] = module
    if not hasattr(module, "roots"):
        module.roots = []
    return module.roots


_ROOTS = _root_registry()
_LOG_LOCK = threading.Lock()

DEFAULT_CONFIG = {
    "marker": "teh_treb",
    "mode": "auto",                 # auto | selected | marked
    "use_ai": True,
    "use_windows_spell": False,
    "ai_timeout": 240,
    "ai_batch": 12,
    "python_exe": "",
    "assembly_enabled": True,
    "assembly_search_home": True,
    "assembly_scan_seconds": 12,
    "assembly_max_files": 5000,
    "assembly_max_file_bytes": 33554432,
    "assembly_max_candidates": 12,
    "assembly_search_dirs": [],
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with io.open(CONFIG_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            cfg.update(saved)
    except Exception:
        pass
    return cfg


CONFIG = load_config()


def log(msg):
    """Локальный журнал проекта; не пишет в tt_journal.log основного проекта."""
    text = str(msg)
    try:
        with _LOG_LOCK:
            if not os.path.isdir(PROJECT_DIR):
                os.makedirs(PROJECT_DIR)
            with io.open(LOG_FILE, "a", encoding="utf-8") as f:
                for line in text.splitlines() or [""]:
                    f.write("%s | %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), line))
    except Exception:
        pass
    try:
        print(text)
    except Exception:
        pass


def _exec_file(path, name):
    ns = {"__file__": path, "__name__": name}
    with io.open(path, encoding="utf-8") as f:
        source = f.read()
    exec(compile(source, path, "exec"), ns)
    return ns


def load_libraries():
    """Загружает КОПИИ ТТ.py/ТТ_1.py из этой папки и переадресует все пути.

    Важно: не использовать исходные файлы из D:\\ИИ\\выпуск. __file__ при exec
    указывает на копию, поэтому WORK_DIR в унаследованном коде тоже будет здесь.
    """
    global T1, TT
    if T1 is not None and TT is not None:
        return T1, TT
    t1_path = os.path.join(PROJECT_DIR, "ТТ_1.py")
    tt_path = os.path.join(PROJECT_DIR, "ТТ.py")
    for path in (t1_path, tt_path):
        if not os.path.isfile(path):
            raise IOError("Не найден обязательный файл проекта: %s" % path)
    T1 = _exec_file(t1_path, "check_tt_legacy")
    # Все пути наследованного кода — внутри отдельного проекта.
    T1["WORK_DIR"] = PROJECT_DIR
    T1["TT_FILE"] = tt_path
    T1["WORDS_FILE"] = os.path.join(PROJECT_DIR, "tt_words.txt")
    T1["AI_PY"] = os.path.join(PROJECT_DIR, "tt_ai.py")
    T1["BLOCKS_FILE"] = os.path.join(PROJECT_DIR, "tt_blocks.json")
    T1["TT_PY"] = CONFIG.get("python_exe") or None
    T1["AI_TIMEOUT"] = float(CONFIG.get("ai_timeout", 240))
    T1["AI_BATCH"] = int(CONFIG.get("ai_batch", 12))
    T1["AI_ASK"] = False             # в этом журнале подтверждение не требуется
    T1["SPELL_WIN"] = bool(CONFIG.get("use_windows_spell", False))
    T1["ENGINES"].clear()
    TT = T1["load_tt"]()
    T1["TT"] = TT
    # Фоновая модель не должна вызывать NX ListingWindow из worker thread.
    T1["log"] = log
    TT["BASE_FILE"] = os.path.join(PROJECT_DIR, "tt_base.json")
    TT["LOG_FILE"] = LOG_FILE
    # Не закрываем окна другого журнала: в этом проекте своя форма и свой реестр.
    TT["SWEEP_ORPHAN_TK"] = False
    log("Загружены копии модуля из %s" % PROJECT_DIR)
    return T1, TT


def _part_location(part):
    if part is None:
        return ""
    for name in ("FullPath", "LeafPartName"):
        try:
            value = getattr(part, name)
            if callable(value):
                value = value()
            if value:
                return str(value)
        except Exception:
            pass
    return ""


def _part_key(part):
    location = _part_location(part)
    if location:
        try:
            return os.path.normcase(os.path.abspath(location))
        except Exception:
            return location.casefold()
    return "id:%s" % id(part)


def _same_part(a, b):
    if a is b:
        return True
    if a is None or b is None:
        return False
    return _part_key(a) == _part_key(b)


def _part_name(part):
    for name in ("LeafPartName", "FullPath"):
        try:
            value = getattr(part, name)
            if callable(value):
                value = value()
            if value:
                return str(value)
        except Exception:
            pass
    return "активный файл"


def _owning_part(note):
    """Return the part that owns an annotation, without changing the session."""
    try:
        owner = getattr(note, "OwningPart")
        if callable(owner):
            owner = owner()
        if owner is not None:
            return owner
    except Exception:
        pass
    try:
        getter = getattr(note, "GetPart", None)
        if callable(getter):
            return getter() or None
    except Exception:
        pass
    return None


def _annotation_part(notes, fallback):
    """Use one common annotation owner; never guess between different parts."""
    owners, keys = [], set()
    for note in notes or []:
        owner = _owning_part(note)
        if owner is None:
            continue
        key = _part_key(owner)
        if key not in keys:
            keys.add(key)
            owners.append(owner)
    if len(owners) == 1:
        return owners[0], ""
    if len(owners) > 1:
        return fallback, ("Выделенные аннотации принадлежат разным part; "
                          "проверка остановлена, чтобы не смешивать assembly")
    return fallback, ""


def active_part():
    _t1, tt = load_libraries()
    parts = tt["NXOpen"].Session.GetSession().Parts
    # Work may be a component of Display (for example an assembly inside a
    # drawing).  Display is the safer fallback for annotation checking.
    for name in ("Display", "Work"):
        try:
            part = getattr(parts, name)
            if part is not None:
                return part
        except Exception:
            pass
    return None


def show_message(title, text, warn=False):
    if TT is not None:
        try:
            TT["message"](title, text, warn=warn)
            return
        except Exception:
            pass
    log("[%s] %s" % (title, text))


def _ask_assembly(candidates):
    """Ask which assembly supplies position names; return the chosen record.

    Discovery calls this only for two or more distinct candidates.  Cancelling
    returns None and never silently selects the first assembly.
    """
    if not candidates:
        return None
    _t1, tt = load_libraries()
    saved = {k: os.environ.get(k) for k in ("TCL_LIBRARY", "TK_LIBRARY")}
    dialog = None
    own_root = None
    try:
        setup = tt.get("setup_tcl_env") if hasattr(tt, "get") else None
        if setup:
            setup()
        import tkinter as tk
        from tkinter import ttk
        parents = [root for root in _ROOTS if root is not None]
        if parents:
            parent = parents[-1]
            dialog = tk.Toplevel(parent)
        else:
            own_root = tk.Tk()
            own_root.withdraw()
            parent = own_root
            dialog = tk.Toplevel(own_root)
        dialog.title("Выбор assembly для позиций")
        dialog.transient(parent)
        dialog.geometry("1050x360")
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Найдено несколько assembly. Выберите, из какой читать позиции:",
                  wraplength=1000).pack(anchor="w", pady=(0, 10))
        list_frame = ttk.Frame(frame)
        list_frame.pack(fill="both", expand=True)
        listbox = tk.Listbox(list_frame, width=125, height=min(10, len(candidates)),
                             activestyle="dotbox")
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scrollbar.set)
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for record in candidates:
            identity = record.get("identity") or {}
            designation = identity.get("number") or identity.get("designation") or ""
            name = identity.get("name") or ""
            positions = len((record.get("index") or {}).get("entries") or [])
            label = "%s | %s%s | позиций: %d" % (
                record.get("path", ""), designation,
                (" — " + name if name else ""), positions)
            listbox.insert("end", label)
        if candidates:
            listbox.selection_set(0)
            listbox.focus_set()
        selected = {"record": None}

        def accept():
            choice = listbox.curselection()
            if choice:
                selected["record"] = candidates[choice[0]]
            dialog.destroy()

        def cancel():
            dialog.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="OK", command=accept).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=cancel).pack(side="right", padx=8)
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.grab_set()
        dialog.wait_window()
        return selected["record"]
    except Exception as exc:
        log("Диалог выбора assembly недоступен (%r)" % (exc,))
        return None
    finally:
        if dialog is not None:
            try:
                dialog.destroy()
            except Exception:
                pass
        if own_root is not None:
            try:
                own_root.destroy()
            except Exception:
                pass
        _restore_env(saved)


# ---------------------------------------------------------------- маркеры ----
def marker_hit(value, marker):
    """Имя/атрибут ТТ: teh_treb, teh_treb2, TEH_TREB и т. п. без регистра.

    Для произвольного известного маркера принимаем точное совпадение и нумерованный хвост
    (marker2, marker3). Лишний текст после первого слова не мешает, как в основном
    журнале («TEH_TREB ч»)."""
    s = str(value or "").strip().lower()
    m = str(marker or "").strip().lower()
    if not s or not m:
        return False
    first = s.split()[0].rstrip(".,;:")
    if first == m:
        return True
    return bool(re.match(r"^%s\d+$" % re.escape(m), first))


def _note_like(obj):
    if T1 is None:
        return False
    try:
        return bool(T1["_note_like"](obj))
    except Exception:
        return False


def _marker_read(note, marker):
    """Читает имя и атрибуты с временным маркером, не меняя постоянные настройки."""
    _t1, tt = load_libraries()
    old = tt["ATTR_NAME"]
    tt["ATTR_NAME"] = marker
    try:
        return tt["note_markers"](note)
    finally:
        tt["ATTR_NAME"] = old


def find_marked(part, marker):
    """Существующие аннотации с именем или атрибутом marker."""
    _t1, tt = load_libraries()
    try:
        notes, how = tt["iter_notes"](part)
    except Exception as e:
        return [], "ошибка чтения примечаний: %r" % (e,)
    if not notes:
        return [], "список примечаний не получен: %s" % how
    found = []
    for note in notes:
        if not _note_like(note):
            continue
        try:
            vals, attrs, _whence = _marker_read(note, marker)
            if any(marker_hit(v, marker) for v in list(vals) + list(attrs)):
                found.append(note)
        except Exception as e:
            log("Не удалось прочитать маркер аннотации (%r)" % (e,))
    return found, how


def _is_tt_symbol_object(obj):
    try:
        return _load_tt_symbols().is_tt_symbol(obj)
    except Exception:
        return False


def find_tt_symbols(part, objects=None):
    """Read all tt_symbol blocks, or only explicitly selected UDO objects."""
    try:
        module = _load_tt_symbols()
        if objects is None:
            return module.read_tt_symbols(part)
        diagnostics = []
        blocks = module.blocks_from_udos(objects, part, diagnostics)
        return blocks, "выбранные UDO", diagnostics
    except Exception as exc:
        return [], "tt_symbol", ["Ошибка чтения tt_symbol: %r" % (exc,)]


def find_annotations(part, marker="teh_treb", mode="auto"):
    """Return note-like blocks, their source, and diagnostics.

    ``auto`` keeps selected annotations first, then checks all ``tt_symbol``
    UDOs, and only then uses the old marked-annotation fallback.  ``selected``
    is intentionally selected-only.  ``marked`` uses an explicitly supplied
    marker; an empty marker in that mode means ``tt_symbol``.
    """
    t1, _tt = load_libraries()
    diagnostics = []
    marker = str(marker or "").strip()
    mode = mode or "auto"
    if mode in ("auto", "selected"):
        try:
            selected, how = t1["ui_selection"]()
        except Exception as e:
            selected, how = [], "ошибка SelectionManager: %r" % (e,)
        selected_notes = [n for n in (selected or []) if _note_like(n)]
        diagnostics.append("выделение: %s" % how)
        if selected_notes:
            return t1["order_blocks"](selected_notes), \
                "выделенные аннотации (%s)" % how, diagnostics
        selected_symbols = [n for n in (selected or []) if _is_tt_symbol_object(n)]
        if selected_symbols:
            blocks, symbol_how, symbol_diagnostics = find_tt_symbols(part, selected_symbols)
            diagnostics.extend(symbol_diagnostics)
            if blocks:
                return blocks, "выбранные tt_symbol (%d блоков)" % len(blocks), diagnostics
        if mode == "selected":
            return [], "выделенных аннотаций или tt_symbol нет (%s)" % how, diagnostics

    if mode == "marked":
        if not marker:
            blocks, how, symbol_diagnostics = find_tt_symbols(part)
            diagnostics.extend(symbol_diagnostics)
            if blocks:
                return blocks, "tt_symbol (%d блоков; %s)" % (len(blocks), how), diagnostics
            return [], "маркер не указан и tt_symbol не найдены", diagnostics
        marked, how = find_marked(part, marker)
        diagnostics.append("существующие с маркером '%s': %s; %s" % (marker, len(marked), how))
        if marked:
            return t1["order_blocks"](marked), \
                "существующие аннотации с маркером '%s'" % marker, diagnostics
        return [], "аннотаций с маркером '%s' не найдено" % marker, diagnostics

    # In auto mode an empty selection means tt_symbol first, as requested.
    blocks, how, symbol_diagnostics = find_tt_symbols(part)
    diagnostics.extend(symbol_diagnostics)
    if blocks:
        return blocks, "tt_symbol (%d блоков; %s)" % (len(blocks), how), diagnostics

    # Backwards-compatible fallback for drawings without tt_symbol UDOs.
    if marker:
        marked, marked_how = find_marked(part, marker)
        diagnostics.append("существующие с маркером '%s': %s; %s" %
                           (marker, len(marked), marked_how))
        if marked:
            return t1["order_blocks"](marked), \
                "существующие аннотации с маркером '%s'" % marker, diagnostics
    return [], "ни выделения, ни tt_symbol, ни аннотаций с маркером '%s' не найдено" % marker, diagnostics


# --------------------------------------------------------------- разбор ------
def source_numbers(lines):
    """Номера пунктов до parse_items, по тем же кандидатам/ряду, что и в ТТ_1.py.

    parse_items возвращает текст без номеров; для отчёта нужны исходные номера,
    чтобы видеть сдвиги и пропуски. Если ряд не опознан — возвращаем [].
    """
    if T1 is None:
        return []
    body = []
    for line in lines:
        line = str(line).rstrip()
        if not body and T1["HEADING_RE"].match(line):
            continue
        body.append(line)
    flat = T1["join_lines"](body)
    if not flat:
        return []
    cands = T1["_cands"](flat)
    cuts = T1["_chain"](cands)
    while cuts and cuts[0][3] <= 0:
        cuts = cuts[1:]
    if len(cuts) < 2 and cands:
        plausible = [c for c in cands if c[3] > 0]
        if len(plausible) > len(cuts):
            cuts = T1["_chain"](plausible)
    return [c[2] for c in cuts] if cuts else []


# Единицы измерения в начале перенесённой строки — не номера пунктов.
# Однобуквенные «А», «В» намеренно не исключаем: это могут быть начала требований.
NUMBER_UNIT_WORDS = frozenset({
    "гц", "кгц", "мгц", "мм", "см", "кг", "мом", "вт", "квт", "ва",
    "н*м", "нм", "мин", "минут", "минуты", "сек", "секунд", "час", "часов", "мл",
})


def _number_marks(lines):
    """(склеенный текст, метки номеров в начале физических строк).

    Параллельно join_lines собираем тот же flat-текст и запоминаем позиции.
    Если перенос изменил текст иначе — меткам нельзя доверять: останется
    стандартный parse_items.
    """
    if T1 is None:
        return "", []
    body = []
    for line in lines:
        line = str(line).rstrip()
        if not body and T1["HEADING_RE"].match(line):
            continue
        body.append(line)
    flat = T1["join_lines"](body)
    if not flat:
        return flat, []
    segments = []
    marks = []
    for raw in body:
        line = re.sub(r"\s+", " ", (raw or "").strip())
        if not line:
            continue
        list_match = T1["LIST_RE"].match(line)
        if list_match:
            segments.append(T1["LIST_MARK"] + line[list_match.end():].strip())
            continue
        if segments:
            segment_index = len(segments) - 1
            offset = len(segments[-1]) + 1
            segments[-1] += " " + line
        else:
            segment_index = 0
            offset = 0
            segments.append(line)
        number = T1["NUM_START"].match(line)
        if not number:
            continue
        start = sum(len(s) + 1 for s in segments[:segment_index]) + offset
        tail = line[number.end():].strip()
        word_match = re.match(r"[A-Za-zА-Яа-яЁё]+", tail)
        word = word_match.group(0).lower() if word_match else ""
        if word in NUMBER_UNIT_WORDS:
            continue
        marks.append((start, start + number.end(), int(number.group(1))))
    if "\n".join(segments) != flat:
        return flat, []
    return flat, marks


def _number_chain(marks):
    """Самая длинная неубывающая цепочка номеров; пропуски и дубликаты разрешены."""
    dp = []
    for mark in marks:
        best = None
        for previous in dp:
            if mark[2] >= previous[-1][2]:
                if best is None or (len(previous), -previous[0][0]) > (len(best), -best[0][0]):
                    best = previous
        dp.append(best + [mark] if best else [mark])
    if not dp:
        return []
    return max(dp, key=lambda chain: (len(chain), -chain[0][0]))


def _split_at_number_marks(flat, cuts):
    """Разрезать flat по меткам и выполнить те же mech_fix/cut_not_tt."""
    head = flat[:cuts[0][0]].strip()
    chunks = []
    pos = cuts[0][1]
    for start, end, _number in cuts[1:]:
        chunk = flat[pos:start].strip()
        if chunk:
            chunks.append(chunk)
        pos = end
    tail = flat[pos:].strip()
    if tail:
        chunks.append(tail)
    items, dropped = [], [head] if head else []
    for chunk in chunks:
        text, _fixed = T1["mech_fix"](chunk)
        text, off = T1["cut_not_tt"](text)
        dropped.extend(off)
        if text:
            items.append(text)
    return items, dropped


def parse_check_items(lines):
    """Разбор для отчёта: обычный ТТ_1.py плюс восстановление пропущенных номеров.

    Возвращает (items, how, dropped, numbers). Если стандартный разбор сообщил
    о ложных номерах, но в начале строк видны независимые пункты, разрезаем по
    ним. Так 1, 2, 4, 5 не превращаются в один склеенный пункт, а 1, 3, 4 не
    теряют первый пункт. Единицы измерения в метки не попадают.
    """
    items, how, dropped = T1["parse_items"](lines)
    flat, marks = _number_marks(lines)
    nums = source_numbers(lines)
    if len(nums) != len(items):
        nums = None
    if len(marks) >= 2:
        chain = _number_chain(marks)
        skipped = "не по счёту" in how
        repaired = False
        cuts = marks if skipped else chain
        if len(cuts) >= 2 and (skipped or len(cuts) > len(items)):
            new_items, new_dropped = _split_at_number_marks(flat, cuts)
            if new_items and len(new_items) >= len(items):
                items = new_items
                nums = [cut[2] for cut in cuts]
                if len(nums) != len(items):
                    nums = None
                for note in new_dropped:
                    if note not in dropped:
                        dropped.append(note)
                how = how.split(";")[0] + "; номера с пропусками/дубликатами разобраны по началам строк"
                repaired = True
        if skipped and not repaired:
            nums = None
            if len(cuts) != len(items):
                how += "; требует ручной проверки нумерации"
    return items, how, dropped, nums


def read_annotations(notes):
    """Текст и пункты нескольких колонок в правильном порядке чтения.

    Обычно колонки — одна непрерывная нумерация, поэтому сначала склеиваем их,
    как в ТТ_1.py. Если же каждая аннотация начинается заново (1, 2 / 1, 2),
    общий разбор склеил бы независимые блоки: тогда разбираем каждую отдельно
    и складываем пункты. Продолжение без собственного номера не
    мешает: переход на разбор по блокам включается только при явном сбросе или полностью
    пронумерованных независимых блоках.
    """
    t1, _tt = load_libraries()
    lines = []
    annotation_info = []
    for i, note in enumerate(notes, 1):
        try:
            note_lines = t1["note_lines"](note)
        except Exception as e:
            note_lines = []
            log("Не прочитать аннотацию %d (%r)" % (i, e))
        try:
            x = t1["note_x"](note)[0]
        except Exception:
            x = None
        lines.extend(note_lines)
        annotation_info.append({"n": i, "x": x, "lines": note_lines})

    items, how, dropped, nums = parse_check_items(lines)
    if nums is None and "не по счёту" not in how:
        source_nums = source_numbers(lines)
        if len(source_nums) == len(items):
            nums = source_nums
    if len(annotation_info) > 1:
        per_items, per_nums, per_how, per_dropped = [], [], [], []
        all_numbered = True
        for ann in annotation_info:
            one_items, one_how, one_dropped, one_nums = parse_check_items(ann["lines"])
            per_items.extend(one_items)
            per_how.append(one_how)
            per_dropped.extend(one_dropped)
            if one_items:
                if one_nums is not None and len(one_nums) == len(one_items):
                    per_nums.extend(one_nums)
                else:
                    all_numbered = False
                    per_nums.extend([None] * len(one_items))
            elif one_nums:
                all_numbered = False
        reset = bool(nums) and any(b <= a for a, b in zip(nums, nums[1:]))
        merged_numbered = (len(items) == 1 and len(per_items) > 1 and all_numbered)
        separate_numbered = all_numbered and len(per_items) != len(items)
        if per_items and (reset or merged_numbered or separate_numbered):
            items = per_items
            how = "отдельные блоки: " + " | ".join(per_how)
            dropped = per_dropped
            nums = per_nums if all_numbered and len(per_nums) == len(items) else None
    if nums is not None and len(nums) != len(items):
        nums = None                 # нумерация не обязательна; не выдумываем её
    return items, nums, how, dropped, lines, annotation_info


# ------------------------------------------------------------- анализ --------
GOST_GROUP_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12",
                    "13", "14", "X"]


def group_rank_item(item):
    try:
        g = str((item or {}).get("group", "X"))
    except Exception:
        g = "X"
    return GOST_GROUP_ORDER.index(g) if g in GOST_GROUP_ORDER else len(GOST_GROUP_ORDER)


def _base_key(item):
    return str((item or {}).get("id", id(item)))


def _match_result(result):
    """Поддержка старого (item, ratio) и нового (item, ratio, raw, how)."""
    if not isinstance(result, (tuple, list)):
        return None, 0.0, 0.0, ""
    if len(result) >= 4:
        return result[0], float(result[1] or 0.0), float(result[2] or 0.0), str(result[3] or "")
    if len(result) == 3:
        return result[0], float(result[1] or 0.0), float(result[2] or 0.0), ""
    if len(result) == 2:
        return result[0], float(result[1] or 0.0), float(result[1] or 0.0), ""
    return None, 0.0, 0.0, ""


def analyze_items(items, base, matcher, numbers=None, sim_match=0.80):
    """Чистый анализ: список, дубликаты, нумерация и порядок по п. 6.5.

    matcher(text, base) должен вернуть best_match из ТТ_1.py. Возвращает rows и
    отдельные списки ошибок; текст на листе не переписывается.
    """
    pos_by_key = dict((_base_key(it), i) for i, it in enumerate(base))
    rows, duplicates, order_errors, numbering_errors = [], [], [], []
    seen = {}
    for i, text in enumerate(items):
        number = numbers[i] if numbers is not None and i < len(numbers) else i + 1
        row = {"n": number, "text": str(text), "item": None, "matched": False,
               "match_id": "", "match_group": "", "match_ratio": 0.0,
               "match_raw": 0.0, "match_how": "", "base_pos": None,
               "expected": None, "issues": [], "warnings": [], "spelling": [], "ai": [],
               "ai_group": None, "status": "OK"}
        try:
            item, score, raw, how = _match_result(matcher(str(text), base))
        except Exception as e:
            item, score, raw, how = None, 0.0, 0.0, ""
            row["issues"].append("ошибка сравнения с базой: %r" % (e,))
        row["item"] = item
        row["match_ratio"] = score
        row["match_raw"] = raw
        row["match_how"] = how
        if item is not None:
            row["match_id"] = str(item.get("id", ""))
            row["match_group"] = str(item.get("group", "X"))
        row["matched"] = bool(item is not None and score >= sim_match)
        if row["matched"]:
            key = _base_key(item)
            row["base_pos"] = pos_by_key.get(key)
            if row["base_pos"] is not None:
                row["expected"] = row["base_pos"] + 1
            if key in seen:
                first = seen[key]
                duplicates.append({"id": key, "first": first["n"], "second": row["n"]})
                row["issues"].append("дубликат пункта базы id %s (уже пункт %s)"
                                     % (key, first["n"]))
            else:
                seen[key] = row
            if how and raw < sim_match:
                row["warnings"].append("слова те же, но формулировка отличается (%.2f) — сверьте"
                                       % raw)
        else:
            candidate = ("; ближайший id %s (%.2f)" % (row["match_id"], score)
                         if item is not None else "")
            row["issues"].append("пункта нет в tt_base.json%s" % candidate)
        rows.append(row)

    # Порядок сравниваем среди опознанных пунктов: неизвестный пункт не может
    # иметь правильную позицию в базе. Инверсии считаем по всем парам, не только
    # соседним, чтобы отчёт показал полную картину.
    known = [r for r in rows if r["matched"] and r["base_pos"] is not None]
    for i in range(len(known)):
        for j in range(i + 1, len(known)):
            a, b = known[i], known[j]
            if a["base_pos"] > b["base_pos"]:
                kind = ("group" if group_rank_item(a["item"]) != group_rank_item(b["item"])
                        else "within_group")
                err = {"kind": kind, "positions": [a["n"], b["n"]],
                       "texts": [a["text"], b["text"]],
                       "message": "пункт %s (%s) стоит раньше пункта %s (%s): порядок по п. 6.5 нарушен"
                       % (a["n"], a["match_group"] or "?", b["n"], b["match_group"] or "?")}
                order_errors.append(err)
                a["issues"].append(err["message"])
                b["issues"].append(err["message"])

    if numbers is not None:
        for i, number in enumerate(numbers, 1):
            if number != i:
                numbering_errors.append({"position": i, "number": number,
                    "message": "на позиции %d стоит номер %s вместо %d" % (i, number, i)})
                if i - 1 < len(rows):
                    rows[i - 1]["issues"].append(numbering_errors[-1]["message"])

    present = set(_base_key(r["item"]) for r in rows if r["matched"] and r["item"] is not None)
    missing = [it for it in base if _base_key(it) not in present]
    for row in rows:
        row["status"] = ("Ошибка" if row["issues"] else
                         ("Проверьте" if row["warnings"] else "OK"))
    return {"rows": rows, "duplicates": duplicates, "order_errors": order_errors,
            "numbering_errors": numbering_errors, "missing": missing,
            "present": present}


# -------------------------------------------------------------- орфография ---
def spell_rows(rows, base, words, stems, eng, t1=None):
    if t1 is None:
        t1, _tt = load_libraries()
    for row in rows:
        base_item = None
        if row["matched"] and row["match_ratio"] >= float(t1.get("SIM_WORDS", 0.86)):
            base_item = row["item"]
        try:
            row["spelling"] = t1["spell_item"](row["text"], words, stems, base_item, eng) or []
        except Exception as e:
            row["spelling"] = ["ошибка проверки орфографии: %r" % (e,)]


def _ai_number(value):
    try:
        return int(value)
    except Exception:
        return None


def ask_ai(rows, base, words, eng, t1=None):
    """Локальная модель только даёт вопросы; возвращает notes/groups/отчёт."""
    if t1 is None:
        t1, _tt = load_libraries()
    empty = dict((i + 1, []) for i in range(len(rows)))
    info = {"available": False, "model": "", "engine": "", "secs": None,
            "error": "", "typos": 0, "swaps": 0, "groups": 0}
    if not rows:
        info["error"] = "нет пунктов для проверки"
        return empty, {}, info
    try:
        ok, probe = t1["ai_available"]()
        info.update({k: probe.get(k, "") for k in ("model", "engine", "url", "version")})
        if not ok:
            info["error"] = probe.get("error", "локальная модель не найдена")
            return empty, {}, info
    except Exception as e:
        info["error"] = repr(e)
        return empty, {}, info
    info["available"] = True
    unmatched = set(i + 1 for i, r in enumerate(rows) if not r["matched"])
    want = ["typos", "swaps"] + (["groups"] if unmatched else [])
    batch = {"items": [{"n": i + 1, "text": r["text"]} for i, r in enumerate(rows)],
             "known": [], "want": want, "groups": t1["GROUPS_65"],
             "examples": [{"group": g, "text": it["text"]}
                          for g, it in t1["_one_per_group"](base).items()]}
    try:
        res = t1["ai_run"](batch)
    except Exception as e:
        info["error"] = repr(e)
        return empty, {}, info
    if not res:
        info["error"] = "подпроцесс tt_ai.py не вернул ответ"
        return empty, {}, info
    info.update({"model": res.get("model") or info.get("model", ""),
                 "engine": res.get("engine") or info.get("engine", ""),
                 "secs": res.get("secs"), "error": res.get("error", "")})
    texts = dict((i + 1, r["text"]) for i, r in enumerate(rows))
    known_words = words[0] if isinstance(words, tuple) else words
    groups = {}

    def usable(x):
        n = _ai_number(x.get("n"))
        word, fix = str(x.get("word") or "").strip(), str(x.get("fix") or "").strip()
        if n not in texts or not word or not fix or word.lower() == fix.lower():
            return None
        if t1["is_ref"](word) or t1["is_ref"](fix):
            return None
        if word.lower() not in texts[n].lower():
            return None                 # выдуманное слово не показываем
        return n, word, fix

    for x in res.get("typos") or []:
        if not isinstance(x, dict):
            continue
        got = usable(x)
        if not got:
            continue
        n, word, fix = got
        # Для опечаток словарь может снять вопрос; для swaps это не аргумент:
        # там слово настоящее, но подменено по смыслу.
        if word.lower() in known_words or t1["hun_known"](eng.get("hun"), word):
            continue
        empty[n].append("ИИ: «%s» — может быть «%s» (в словаре нет)" % (word, fix))
        info["typos"] += 1
    for x in res.get("swaps") or []:
        if not isinstance(x, dict):
            continue
        got = usable(x)
        if not got:
            continue
        n, word, fix = got
        empty[n].append("ИИ: возможно, перепутано слово: «%s» -> «%s» (проверьте по смыслу)"
                        % (word, fix))
        info["swaps"] += 1
    for x in res.get("groups") or []:
        if not isinstance(x, dict):
            continue
        n = _ai_number(x.get("n"))
        g = str(x.get("group") or "").strip()
        if n in unmatched and g:
            groups[n] = g
            hint = t1["GROUP_TITLES_HINT"].get(g, "")
            empty[n].append("ИИ: пункт похож на группу %s%s (в базе группы нет)"
                            % (g, " — " + hint if hint else ""))
            info["groups"] += 1
    return empty, groups, info


# ------------------------------------------------------------------ отчёт ----
def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


_CURRENT_FIELD_MAP = None
_CURRENT_POSITION_INDEX = None


def _br(value):
    if _CURRENT_FIELD_MAP is not None or _CURRENT_POSITION_INDEX is not None:
        try:
            return _load_nx_fields().render_text(
                value, _CURRENT_FIELD_MAP, _CURRENT_POSITION_INDEX)
        except Exception:
            pass
    return _esc(value).replace("\n", "<br>")


def _ul(items):
    if not items:
        return ""
    return "<ul>" + "".join("<li>%s</li>" % _br(x) for x in items) + "</ul>"


def _render_html_body(report):
    """Самодостаточный UTF-8 HTML: без внешних ресурсов и без выполнения текста."""
    summary = report.get("summary") or {}
    rows = report.get("rows") or []
    status = report.get("status") or summary.get("status") or "Ошибка"
    status_class = "ok" if status == "OK" else ("warn" if status == "Проверьте" else "bad")
    out = ["<!doctype html><html lang=\"ru\"><head><meta charset=\"utf-8\">",
           "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
           "<title>Проверка ТТ</title><style>",
           "body{font:14px/1.45 Arial,sans-serif;margin:24px;color:#20242a;background:#f7f8fa}",
           "main{max-width:1500px;margin:auto;background:#fff;padding:24px;border-radius:10px}",
           "h1{font-size:24px;margin:0 0 8px}h2{font-size:19px;margin-top:26px}",
           ".meta{color:#586172;margin-bottom:18px}.cards{display:flex;flex-wrap:wrap;gap:10px}",
           ".card{border:1px solid #d9dee7;border-radius:7px;padding:10px 14px;min-width:125px}",
           ".card b{display:block;font-size:22px}.bad{color:#a61b1b}.warn{color:#8a5a00}.ok{color:#19703a}",
           "table{border-collapse:collapse;width:100%;margin-top:10px}th,td{border:1px solid #d9dee7;padding:8px;vertical-align:top;text-align:left}",
           "th{background:#edf1f6}tr.badrow{background:#fff1f1}tr.warnrow{background:#fff9e8}",
           ".text{min-width:360px;max-width:720px}.small{font-size:12px;color:#586172}",
           "details{margin:12px 0}pre{white-space:pre-wrap;background:#f3f4f6;padding:10px;border-radius:5px}",
           ".note{border-left:4px solid #8a5a00;background:#fff9e8;padding:10px;margin:10px 0}",
           ".error{border-left:4px solid #a61b1b;background:#fff1f1;padding:10px;margin:10px 0}",
           ".nx-ref{color:#0645ad;text-decoration:underline;cursor:help}",
           ".nx-ref-unknown{color:#8a5a00}",
           ".nx-position-plain{color:#a61b1b;cursor:help;text-decoration:none}",
           ".nx-position-unknown{color:#8a5a00;cursor:help;text-decoration:none}",
           ".legend{margin:0 0 14px;padding:8px 10px;border:1px solid #d9dee7;border-radius:6px;background:#fff;color:#586172;font-size:12px}",
           ".legend-row{display:flex;flex-wrap:wrap;align-items:center;gap:5px 14px}.legend-row+.legend-row{margin-top:5px}",
           ".legend-item{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}",
           ".legend-swatch{display:inline-block;width:12px;height:12px;border-radius:2px}",
           ".legend-blue{background:#0645ad}.legend-red{background:#a61b1b}.legend-amber{background:#8a5a00}.legend-green{background:#19703a}",
           ".position-menu-trigger{margin-left:4px;padding:1px 5px;border:1px solid #b8c7d9;border-radius:3px;background:#eef4fb;color:#0645ad;font:11px Arial,sans-serif;cursor:pointer;vertical-align:middle}",
           ".position-menu-trigger:hover{background:#dceafa}",
           ".position-context-menu{position:fixed;z-index:10000;display:none;min-width:190px;padding:4px;background:#fff;border:1px solid #b8c7d9;border-radius:5px;box-shadow:0 4px 14px rgba(0,0,0,.18)}",
           ".position-context-menu button{display:block;width:100%;padding:6px 8px;border:0;background:#fff;color:#20242a;text-align:left;cursor:pointer;font:13px Arial,sans-serif}",
           ".position-context-menu button:hover,.position-context-menu button:focus{background:#eef4fb}",
           "</style></head><body><main>",
           "<div class=\"legend\" aria-label=\"Легенда цветов\">"
           "<div class=\"legend-row\"><b>Позиции:</b>"
           "<span class=\"legend-item\"><span class=\"legend-swatch legend-blue\"></span>NX-поле с именем</span>"
           "<span class=\"legend-item\"><span class=\"legend-swatch legend-red\"></span>поз. с именем</span>"
           "<span class=\"legend-item\"><span class=\"legend-swatch legend-amber\"></span>имя не определено</span></div>"
           "<div class=\"legend-row\"><b>Статус:</b>"
           "<span class=\"legend-item\"><span class=\"legend-swatch legend-green\"></span>OK</span>"
           "<span class=\"legend-item\"><span class=\"legend-swatch legend-amber\"></span>Проверьте</span>"
           "<span class=\"legend-item\"><span class=\"legend-swatch legend-red\"></span>Ошибки</span></div></div>",
           "<h1>Проверка технических требований</h1>",
           "<div class=\"meta\">%s<br>Чертёж: %s<br>Источник: %s<br>Маркер: %s</div>"
           % (_br(report.get("created", "")), _br(report.get("part", "")),
              _br(report.get("source", "")), _br(report.get("marker", ""))),
           "<p class=\"%s\"><b>Итог: %s</b></p>" % (status_class, _esc(status))]
    if report.get("error"):
        out.append("<div class=\"error\">%s</div>" % _br(report["error"]))
    if report.get("assembly"):
        out.append("<div class=\"meta\">Сборка: %s</div>" % _esc(report.get("assembly")))
    out.append("<div class=\"cards\">")
    for label, key in (("Пунктов", "items"), ("Совпало", "matched"),
                       ("Не в списке", "unmatched"), ("Порядок", "order_errors"),
                       ("Дубликаты", "duplicates"), ("Нумерация", "numbering_errors"),
                       ("Орфография", "spelling_items"), ("ИИ", "ai_suggestions")):
        out.append("<div class=\"card\"><b>%s</b>%s</div>" % (_esc(summary.get(key, 0)), _esc(label)))
    out.append("</div>")

    out.append("<h2>Порядок по ГОСТ Р 2.316-2023 п. 6.5</h2>")
    order_errors = report.get("order_errors") or []
    if order_errors:
        out.append("<div class=\"error\">Нарушения порядка (%d):</div>%s"
                   % (len(order_errors), _ul([e.get("message", "") for e in order_errors])))
    else:
        out.append("<p class=\"ok\">Среди опознанных пунктов порядок групп и позиций соответствует базе.</p>")
    if report.get("numbering_errors"):
        out.append("<h3>Нумерация</h3>%s" % _ul([e.get("message", "")
                                                   for e in report["numbering_errors"]]))

    out.append("<h2>Соответствие списку tt_base.json</h2>")
    if not rows:
        out.append("<p>Пункты не разобраны.</p>")
    else:
        out.append("<table><thead><tr><th>№</th><th>Текст с чертежа</th><th>Результат</th>"
                   "<th>База</th><th>Замечания</th></tr></thead><tbody>")
        for row in rows:
            cls = "badrow" if row.get("status") == "Ошибка" else ("warnrow" if row.get("status") == "Проверьте" else "")
            result = "в списке" if row.get("matched") else "не найден"
            base_text = ("id %s, группа %s; позиция %s; сходство %.2f"
                         % (row.get("match_id", ""), row.get("match_group", ""),
                            row.get("expected") or "—", row.get("match_ratio", 0.0))) \
                if row.get("matched") else "—"
            notes = (list(row.get("issues") or []) + list(row.get("warnings") or []) +
                     list(row.get("spelling") or []) + list(row.get("ai") or []))
            out.append("<tr class=\"%s\"><td>%s</td><td class=\"text\">%s</td><td>%s</td>"
                       "<td>%s</td><td>%s</td></tr>"
                       % (cls, _esc(row.get("n", "")), _br(row.get("text", "")),
                          _esc(result), _br(base_text), _ul(notes)))
        out.append("</tbody></table>")

    out.append("<h2>Орфография и локальная модель</h2>")
    ai = report.get("ai") or {}
    out.append("<p class=\"small\">Модель: %s%s</p>"
               % (_esc(ai.get("model") or "не запрошена"),
                  ("; ошибка: " + _esc(ai.get("error"))) if ai.get("error") else ""))
    spell_found = False
    for row in rows:
        if row.get("spelling") or row.get("ai"):
            spell_found = True
            out.append("<details><summary>Пункт %s: %s</summary>%s%s</details>"
                       % (_esc(row.get("n", "")), _br(row.get("text", "")),
                          _ul(row.get("spelling") or []), _ul(row.get("ai") or [])))
    if not spell_found:
        out.append("<p>Подозрительных слов не отмечено или проверка орфографии не выполнялась.</p>")

    missing = report.get("missing") or []
    out.append("<details><summary>Пункты базы, которых нет на чертеже (информативно): %d</summary>"
               % len(missing))
    if missing:
        out.append("<table><tr><th>id</th><th>группа</th><th>текст</th></tr>")
        for it in missing:
            out.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                       % (_esc(it.get("id", "")), _esc(it.get("group", "")), _br(it.get("text", ""))))
        out.append("</table><p class=\"small\">Отсутствие пункта не считается ошибкой: на чертеже может быть только нужный подмножество требований.</p>")
    else:
        out.append("<p>Все пункты базы найдены.</p>")
    out.append("</details>")

    out.append("<h2>Исходные аннотации и диагностика</h2>")
    for ann in report.get("annotations") or []:
        out.append("<details><summary>Аннотация %s, x=%s</summary><pre>%s</pre></details>"
                   % (_esc(ann.get("n", "")), _esc(ann.get("x", "")),
                      _br("\n".join(ann.get("lines") or []))))
    diagnostics = list(report.get("diagnostics") or [])
    diagnostics += list(report.get("engine_report") or [])
    if report.get("parse_how"):
        diagnostics.append("Разбор: " + str(report["parse_how"]))
    if report.get("dropped"):
        diagnostics.append("Убрано служебных строк: " + repr(report["dropped"]))
    out.append("<details><summary>Подробности</summary>%s</details>" % _ul(diagnostics))
    out.append("<p class=\"small\">Отчёт только читает чертёж. Текст аннотаций и порядок блоков не изменялись.</p>")
    out.append("</main>")
    out.append(r'''<script>
(function () {
  var menu = document.createElement("div");
  menu.className = "position-context-menu";
  menu.setAttribute("role", "menu");
  menu.innerHTML = '<button type="button" role="menuitem" data-action="copy">Скопировать имя</button>' +
                   '<button type="button" role="menuitem" data-action="google">Поиск в Google</button>';
  document.body.appendChild(menu);
  var activeTrigger = null;

  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(area);
    return ok;
  }
  function result(trigger, ok) {
    var label = trigger.getAttribute("data-label") || "⋮";
    trigger.setAttribute("data-label", label);
    trigger.textContent = ok ? "✓" : "!";
    setTimeout(function () { trigger.textContent = label; }, 1200);
  }
  function copyText(text, trigger) {
    function done(ok) { result(trigger, ok); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        navigator.clipboard.writeText(text).then(function () { done(true); },
                                                function () { done(fallbackCopy(text)); });
      } catch (e) { done(fallbackCopy(text)); }
    } else {
      done(fallbackCopy(text));
    }
  }
  function closeMenu() {
    menu.style.display = "none";
    if (activeTrigger) activeTrigger.setAttribute("aria-expanded", "false");
    activeTrigger = null;
  }
  function openMenu(trigger, x, y) {
    if (activeTrigger && activeTrigger !== trigger) closeMenu();
    activeTrigger = trigger;
    menu.style.display = "block";
    var rect = trigger.getBoundingClientRect();
    var left = typeof x === "number" ? x : rect.left;
    var top = typeof y === "number" ? y : rect.bottom + 4;
    left = Math.max(8, Math.min(left, window.innerWidth - menu.offsetWidth - 8));
    top = Math.max(8, Math.min(top, window.innerHeight - menu.offsetHeight - 8));
    menu.style.left = left + "px";
    menu.style.top = top + "px";
    trigger.setAttribute("aria-expanded", "true");
    var first = menu.querySelector("button");
    if (first) first.focus();
  }
  function triggerFor(target) {
    if (target.classList && target.classList.contains("position-menu-trigger")) return target;
    var next = target.nextElementSibling;
    return next && next.classList.contains("position-menu-trigger") ? next : null;
  }
  document.addEventListener("click", function (event) {
    var trigger = event.target.closest ? event.target.closest(".position-menu-trigger") : null;
    if (trigger) {
      event.preventDefault();
      event.stopPropagation();
      openMenu(trigger);
      return;
    }
    var position = event.target.closest ? event.target.closest(".nx-position-plain, .nx-ref") : null;
    if (position) {
      var associated = triggerFor(position);
      if (associated) {
        event.preventDefault();
        openMenu(associated);
        return;
      }
    }
    if (activeTrigger && !menu.contains(event.target)) closeMenu();
  });
  document.addEventListener("contextmenu", function (event) {
    var target = event.target.closest ? event.target.closest(
      ".position-menu-trigger, .nx-position-plain, .nx-ref") : null;
    var trigger = target ? triggerFor(target) : null;
    if (!trigger) return;
    event.preventDefault();
    openMenu(trigger, event.clientX, event.clientY);
  });
  menu.addEventListener("click", function (event) {
    var item = event.target.closest ? event.target.closest("button[data-action]") : null;
    if (!item || !activeTrigger) return;
    var trigger = activeTrigger;
    var text = trigger.getAttribute("data-copy") || "";
    var action = item.getAttribute("data-action");
    if (action === "copy") {
      closeMenu();
      copyText(text, trigger);
    }
    if (action === "google") {
      closeMenu();
      window.open("https://www.google.com/search?q=" + encodeURIComponent(text),
                  "_blank", "noopener,noreferrer");
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && activeTrigger) {
      var trigger = activeTrigger;
      closeMenu();
      trigger.focus();
    }
  });
  window.addEventListener("resize", closeMenu);
  window.addEventListener("scroll", closeMenu, true);
})();
</script>''')
    out.append("</body></html>")
    return "\n".join(out)


def render_html(report):
    """Обертка с контекстом разрешённых NX-полей и CALLOUT-индекса."""
    global _CURRENT_FIELD_MAP, _CURRENT_POSITION_INDEX
    previous = _CURRENT_FIELD_MAP, _CURRENT_POSITION_INDEX
    _CURRENT_FIELD_MAP = report.get("nx_fields") or {}
    _CURRENT_POSITION_INDEX = report.get("callout_index") or {}
    try:
        return _render_html_body(report)
    finally:
        _CURRENT_FIELD_MAP, _CURRENT_POSITION_INDEX = previous


def write_report(report, report_dir=None):
    """Пишет HTML и возвращает путь; имя уникально даже при двух пусках в секунду."""
    directory = report_dir or REPORT_DIR
    if not os.path.isdir(directory):
        os.makedirs(directory)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(directory, "report_TT_%s.html" % stamp)
    n = 2
    while os.path.exists(path):
        path = os.path.join(directory, "report_TT_%s_%d.html" % (stamp, n))
        n += 1
    report["path"] = path
    report["file_name"] = os.path.basename(path)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(render_html(report))
    log("HTML-отчёт: %s" % path)
    return path


def browser_url(path):
    return Path(os.path.abspath(path)).as_uri()


def open_report(path):
    """Открывает локальный HTML в браузере; возвращает (успех, причина)."""
    try:
        if os.name == "nt":
            os.startfile(path)                              # noqa: F821
            return True, ""
    except Exception as e:
        log("os.startfile не сработал (%r), пробую webbrowser" % (e,))
    try:
        ok = webbrowser.open(browser_url(path), new=2)
        return bool(ok), "" if ok else "браузер не открыл файл"
    except Exception as e:
        return False, repr(e)


# ------------------------------------------------------------- проверка ------
def prepare_check(part, marker=None, use_ai=None, use_windows=None,
                  open_browser=True, mode=None, assembly_selector=_ask_assembly):
    """Фаза 1: только NX-чтение, разбор и сопоставление с базой.

    Здесь нет subprocess и локальной модели, поэтому функцию можно вызывать из
    главного потока NX/Tk. Возвращает state для run_background/finish_check.
    """
    t1, tt = load_libraries()
    marker = marker or tt["ATTR_NAME"] or CONFIG.get("marker", "teh_treb")
    use_ai = CONFIG.get("use_ai", True) if use_ai is None else bool(use_ai)
    use_windows = CONFIG.get("use_windows_spell", False) if use_windows is None else bool(use_windows)
    mode = mode or CONFIG.get("mode", "auto")
    created = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    part_name = _part_name(part)
    notes, source, diagnostics = find_annotations(part, marker, mode)
    report = {"created": created, "part": part_name, "source": source,
              "marker": marker, "annotations": [], "rows": [], "diagnostics": diagnostics,
              "order_errors": [], "numbering_errors": [], "duplicates": [], "missing": [],
              "ai": {"available": False, "model": "", "error": ""},
              "engine_report": [], "status": "Ошибка", "error": "", "nx_fields": {},
              "callout_index": {}, "assembly": ""}
    state = {"report": report, "part": part, "marker": marker, "use_ai": use_ai,
             "use_windows": use_windows, "open_browser": open_browser,
             "base": None, "analysis": None, "error": None, "t1": t1, "tt": tt}
    owner_part, owner_error = _annotation_part(notes, part)
    if owner_error:
        diagnostics.append(owner_error)
        state["error"] = owner_error
        report["error"] = owner_error
        report["summary"] = {"items": 0, "matched": 0, "unmatched": 0,
                             "order_errors": 0, "spelling_items": 0, "ai_suggestions": 0}
        return state
    if not _same_part(owner_part, part):
        diagnostics.append("Аннотации принадлежат part: %s; исходный part: %s" %
                           (_part_location(owner_part) or _part_name(owner_part),
                            _part_location(part) or _part_name(part)))
        part = owner_part
        report["part"] = _part_name(part)
        state["part"] = part
    if not notes:
        state["error"] = "Не найдены аннотации, tt_symbol или объекты с маркером для проверки. В auto при пустом выборе ищутся tt_symbol; в marked укажите маркер."
        report["error"] = state["error"]
        report["summary"] = {"items": 0, "matched": 0, "unmatched": 0,
                             "order_errors": 0, "spelling_items": 0, "ai_suggestions": 0}
        return state

    items, nums, parse_how, dropped, lines, annotation_info = read_annotations(notes)
    needs_callout_index = any(
        "callout" in str(line).lower() or "поз." in str(line).lower()
        for line in lines)
    assembly_index = {"assembly": "", "parts": {}, "entries": [], "diagnostics": []}
    if needs_callout_index:
        try:
            assembly_index = _load_nx_assembly().discover_assembly(
                part, log=log, config=CONFIG, selector=assembly_selector or None)
        except Exception as e:
            log("Автоматический поиск assembly не удалось (%r)" % (e,))
            assembly_index = {"assembly": "", "parts": {}, "entries": [],
                              "diagnostics": ["Ошибка поиска assembly: %r" % (e,)]}
    report["callout_index"] = assembly_index
    report["assembly"] = assembly_index.get("assembly", "")
    diagnostics.extend(assembly_index.get("diagnostics") or [])
    try:
        field_map = _load_nx_fields().build_map(
            notes, t1=t1, tt=tt, part=part, value_only_wid_callout=True)
        field_map = _load_nx_assembly().apply_callout_index(field_map, assembly_index)
        report["nx_fields"] = field_map
    except Exception as e:
        log("Разрешение NX-полей не удалось (%r)" % (e,))
        report["nx_fields"] = {}
    field_map = report["nx_fields"]
    diagnostics.append("NX-полей: %d; значение прочитано: %d; имя детали найдено: %d; через AssociativeText: %d; через assembly CALLOUT: %d" % (
        len(field_map),
        sum(1 for value in field_map.values() if value.get("value") not in ("", "—")),
        sum(1 for value in field_map.values() if value.get("name")),
        sum(1 for value in field_map.values() if value.get("source") == "associative"),
        sum(1 for value in field_map.values() if value.get("source") == "assembly_callout")))
    report.update({"annotations": annotation_info, "parse_how": parse_how,
                   "dropped": dropped, "diagnostics": diagnostics + [
                       "строк прочитано: %d" % len(lines)]})
    if not items:
        state["error"] = "В аннотациях не найдено пунктов для проверки."
        report["error"] = state["error"]
        report["summary"] = {"items": 0, "matched": 0, "unmatched": 0,
                             "order_errors": 0, "spelling_items": 0, "ai_suggestions": 0}
        return state

    base = tt["load_base"]()
    analysis = analyze_items(items, base, t1["best_match"], numbers=nums,
                             sim_match=float(t1.get("SIM_MATCH", 0.80)))
    if "требует ручной проверки нумерации" in parse_how:
        warning = "Нумерация разобрана не полностью; сверьте номера пунктов в исходной аннотации"
        analysis["numbering_errors"].append({"position": None, "number": None,
                                             "message": warning})
        for row in analysis["rows"]:
            row["issues"].append(warning)
    report.update({"rows": analysis["rows"], "order_errors": analysis["order_errors"],
                   "numbering_errors": analysis["numbering_errors"],
                   "duplicates": analysis["duplicates"], "missing": analysis["missing"]})
    state.update({"base": base, "analysis": analysis, "rows": analysis["rows"],
                  "parse_how": parse_how})
    return state


def run_background(state):
    """Фаза 2: словари, необязательный Windows и локальная модель.

    Вызывается в worker thread только из формы. NXOpen здесь не используется:
    T1["log"] в load_libraries переадресован на локальный thread-safe log.
    """
    if state.get("error"):
        return state
    t1 = state.get("t1")
    if t1 is None:
        t1, _tt = load_libraries()
    report = state["report"]
    rows = state["rows"]
    base = state["base"]
    t1["SPELL_WIN"] = bool(state["use_windows"])
    t1["ENGINES"].clear()
    words, stems, _extra = t1["build_dict"](base)
    eng = t1["spell_engines"](refresh=True)
    report["engine_report"] = list(eng.get("report") or [])
    spell_rows(rows, base, words, stems, eng, t1=t1)
    state.update({"words": words, "stems": stems, "eng": eng})
    if state["use_ai"]:
        notes_ai, groups_ai, ai_info = ask_ai(rows, base, words, eng, t1=t1)
        for i, row in enumerate(rows, 1):
            row["ai"] = notes_ai.get(i, [])
            row["ai_group"] = groups_ai.get(i)
        report["ai"] = ai_info
    else:
        report["ai"] = {"available": False, "model": "", "error": "", "disabled": True}
    return state


def finish_check(state):
    """Фаза 3: статусы, сводка, HTML и открытие браузера (главный поток)."""
    report = state["report"]
    if state.get("error"):
        write_report(report)
        if state["open_browser"]:
            report["browser"] = open_report(report["path"])
        return report
    rows = state["rows"]
    analysis = state["analysis"]
    for row in rows:
        if row["issues"]:
            row["status"] = "Ошибка"
        elif row["warnings"] or row["spelling"] or row["ai"]:
            row["status"] = "Проверьте"
        else:
            row["status"] = "OK"
    summary = {"items": len(rows),
               "matched": sum(1 for r in rows if r["matched"]),
               "unmatched": sum(1 for r in rows if not r["matched"]),
               "order_errors": len(analysis["order_errors"]),
               "spelling_items": sum(1 for r in rows if r["spelling"]),
               "ai_suggestions": sum(len(r["ai"]) for r in rows),
               "formulation_warnings": sum(1 for r in rows if r["warnings"]),
               "duplicates": len(analysis["duplicates"]),
               "numbering_errors": len(analysis["numbering_errors"]),
               "missing_base": len(analysis["missing"]),
               "ai_error": bool(state["use_ai"] and
                                (not report["ai"].get("available") or report["ai"].get("error")))}
    critical = (summary["unmatched"] + summary["duplicates"] +
                summary["order_errors"] + summary["numbering_errors"])
    warnings = (summary["spelling_items"] + summary["ai_suggestions"] +
                summary["formulation_warnings"] + int(summary["ai_error"]))
    summary["status"] = "Ошибки" if critical else ("Проверьте" if warnings else "OK")
    report["summary"] = summary
    report["status"] = summary["status"]
    write_report(report)
    if state["open_browser"]:
        report["browser"] = open_report(report["path"])
    log("Проверка завершена: %s" % summary)
    return report


def check_active_part(part, marker=None, use_ai=None, use_windows=None,
                      open_browser=True, mode=None, assembly_selector=_ask_assembly):
    """Синхронный полный цикл для тестов и запуска без формы."""
    state = prepare_check(part, marker=marker, use_ai=use_ai,
                          use_windows=use_windows, open_browser=open_browser, mode=mode,
                          assembly_selector=assembly_selector)
    if not state.get("error"):
        run_background(state)
    return finish_check(state)


# -------------------------------------------------------------------- формы --
def _close_own_roots():
    for root in list(_ROOTS):
        try:
            root.withdraw()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass
    _ROOTS[:] = []


def _make_root(tk):
    """Своя Tk-форма без общего state/сweep основного журнала."""
    _close_own_roots()
    _t1, tt = load_libraries()
    saved = {k: os.environ.get(k) for k in ("TCL_LIBRARY", "TK_LIBRARY")}
    try:
        tt["setup_tcl_env"]()
    except Exception as e:
        log("Tcl/Tk bootstrap не удался (%r), пробую системные настройки" % (e,))
    try:
        root = tk.Tk()
    except Exception:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        root = tk.Tk()          # повтор без переменных окружения
    try:
        root.withdraw()
    except Exception:
        pass
    _ROOTS.append(root)
    return root, saved


def _restore_env(saved):
    for k, v in (saved or {}).items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def show_ui(part):
    """Форма с кнопкой: проверка по нажатию, затем HTML в браузере."""
    _t1, tt = load_libraries()
    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception as e:
        show_message("Проверка ТТ", "Tkinter недоступен (%r).\n\nЗапуск проверки напрямую..." % (e,), warn=True)
        return check_active_part(part, open_browser=True)
    try:
        root, saved = _make_root(tk)
    except Exception as e:
        show_message("Проверка ТТ", "Окно не открылось (%r).\n\nЗапуск проверки напрямую..." % (e,), warn=True)
        return check_active_part(part, open_browser=True)
    closed = {"value": False}
    try:
        root.title("Проверка ТТ — отчёт HTML")
        root.geometry("760x430")
        frame = ttk.Frame(root, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Проверка аннотаций ТТ и tt_symbol",
                  font=("Arial", 13, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Чертёж не изменяется. Отчёт создаётся в папке reports и открывается в браузере.",
                  wraplength=700, justify="left").pack(anchor="w", pady=(8, 14))
        ttk.Label(frame, text="Маркер аннотаций (marked; пусто — tt_symbol):").pack(anchor="w")
        marker_var = tk.StringVar(value=CONFIG.get("marker", tt["ATTR_NAME"]))
        ttk.Entry(frame, textvariable=marker_var, width=32).pack(anchor="w", pady=4)
        ttk.Label(frame, text="Источник (auto: выделение → tt_symbol → метка):").pack(anchor="w", pady=(8, 0))
        mode_var = tk.StringVar(value=CONFIG.get("mode", "auto"))
        mode_box = ttk.Combobox(frame, textvariable=mode_var, state="readonly",
                                values=("auto", "selected", "marked"), width=30)
        mode_box.pack(anchor="w", pady=4)
        ai_var = tk.BooleanVar(value=bool(CONFIG.get("use_ai", True)))
        win_var = tk.BooleanVar(value=bool(CONFIG.get("use_windows_spell", False)))
        ttk.Checkbutton(frame, text="Орфография локальной моделью (Ollama)", variable=ai_var).pack(anchor="w")
        ttk.Checkbutton(frame, text="Дополнительно проверять орфографию Windows", variable=win_var).pack(anchor="w")
        status = tk.StringVar(value="Пустой выбор в auto: будут проверены tt_symbol. Для метки выберите режим marked.")
        ttk.Label(frame, textvariable=status, wraplength=700, justify="left").pack(anchor="w", pady=14)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")

        def enable_button():
            try:
                button.config(state="normal")
            except Exception:
                pass

        def show_result(result):
            path = result.get("path", "")
            summary = result.get("summary") or {}
            status.set("Готово: %s\nОтчёт: %s" % (summary.get("status", "ошибка"), path))
            log("Форма: %s" % status.get())

        def fail(error, trace=None):
            log(trace or repr(error))
            status.set("Ошибка: %r. Подробности в check_tt.log" % (error,))
            enable_button()
            show_message("Проверка ТТ", "Ошибка проверки:\n%r" % (error,), warn=True)

        def on_check():
            if closed["value"]:
                return
            button.config(state="disabled")
            status.set("Чтение аннотаций и подготовка проверки...")
            root.update_idletasks()
            try:
                state = prepare_check(part, marker=marker_var.get(), use_ai=ai_var.get(),
                                      use_windows=win_var.get(), open_browser=True,
                                      mode=mode_var.get())
            except Exception as e:
                fail(e, traceback.format_exc())
                return
            if state.get("error"):
                try:
                    show_result(finish_check(state))
                except Exception as e:
                    fail(e, traceback.format_exc())
                enable_button()
                return
            status.set("Словари и локальная модель проверяются в фоне; форма остаётся доступна...")
            outcome = {}

            def worker():
                try:
                    run_background(state)
                    outcome["done"] = True
                except Exception as e:
                    outcome["error"] = e
                    outcome["traceback"] = traceback.format_exc()

            thread = threading.Thread(target=worker, daemon=True)
            thread.start()

            def poll():
                if closed["value"]:
                    return
                if thread.is_alive():
                    try:
                        root.after(100, poll)
                    except Exception:
                        pass
                    return
                try:
                    if outcome.get("error"):
                        fail(outcome["error"], outcome.get("traceback"))
                    else:
                        show_result(finish_check(state))
                except Exception as e:
                    fail(e, traceback.format_exc())
                finally:
                    enable_button()

            try:
                root.after(100, poll)
            except Exception:
                enable_button()

        def close():
            closed["value"] = True
            try:
                root.destroy()
            except Exception:
                pass

        icon_image = None
        icon_path = os.path.join(PROJECT_DIR, "assets", "check_tt.png")
        try:
            icon_image = tk.PhotoImage(file=icon_path)
            button = ttk.Button(buttons, text="Проверить и открыть отчёт",
                                command=on_check, image=icon_image, compound="left")
            # PhotoImage must remain referenced for the lifetime of the button.
            button._check_tt_icon = icon_image
        except Exception as e:
            log("Иконка кнопки не загружена (%r); используется текст" % (e,))
            button = ttk.Button(buttons, text="Проверить и открыть отчёт", command=on_check)
        button.pack(side="right")
        ttk.Button(buttons, text="Закрыть", command=close).pack(side="right", padx=8)
        root.protocol("WM_DELETE_WINDOW", close)
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        root.deiconify()
        root.lift()
        root.focus_force()
        root.mainloop()
        return None
    finally:
        closed["value"] = True
        try:
            root.destroy()
        except Exception:
            pass
        if root in _ROOTS:
            _ROOTS.remove(root)
        _restore_env(saved)


def run():
    """Точка входа NX-журнала."""
    try:
        _t1, tt = load_libraries()
        part = active_part()
        if part is None:
            show_message("Проверка ТТ", "Нет активного файла.", warn=True)
            return
        drawing, why = tt["is_drawing"](part)
        if not drawing:
            show_message("Проверка ТТ", "Открыт не чертёж (%s)." % why, warn=True)
            return
        show_ui(part)
    except Exception:
        tb = traceback.format_exc()
        log(tb)
        try:
            show_message("Проверка ТТ", "Ошибка запуска:\n%s" % tb[-1200:], warn=True)
        except Exception:
            print(tb)


if __name__ == "__main__":
    run()
