# -*- coding: utf-8 -*-
"""
ТТ_2.py — пополнение базы типовых требований tt_base.json (NX 1980/2000, Python).

ТТ.py печатает ТТ из tt_base.json, ТТ_1.py правит ТТ на листе по базе, а ТТ_2.py
делает базу шире: собирает требования с чертежей и дописывает те, которых в базе
ещё нет. На лист ТТ_2.py НЕ пишет — только читает.

Источник (спрашивает при запуске):
  "Да"  — текущий чертёж: те же блоки ТТ, что берёт ТТ_1.py (выделение, метка
          teh_treb, геометрия из TT_правка_*.txt или выбор из списка);
  "Нет" — collection_TT_TC.md — отчёт extract_tt_NX .py ( десятки чертежей,
          выгруженных из Teamcenter). Разделы '## ...', пункты нумерованными
          строками.

Как решается, что требование «новое»:
  * текст сводится к СЛЕПКУ: позиции/рисунки/таблицы/разъёмы заменяются на
    XXX/YYY/TTT/ZZZ (те же правила, что в extract_tt_NX .py), затем цифры и
    знаки препинания выбрасываются, остаётся последовательность слов;
  * совпал слепок со слепком пункта базы — это то же требование (номера
    ГОСТов, позиции и рисунки различать не нужно — они и свёрнуты в метки);
  * дополнительно мягкая проверка похожести (difflib, порог 0.90), чтобы
    «Разделка проводов и крепление жил» и «Разделка проводов и крепление
    жил — по ГОСТ 23587-96» не легли двумя пунктами;
  * в отчёт попадают и такие «похожие» — их стоит прочитать глазами.

Запись: сначала окно со списком новых пунктов и вопрос, затем обязательная
резервная копия tt_base_<Stamp>.json.bak, и только потом допись. Новые пункты
кладутся в группу «X» (прочие указания) с default=false, rec=false — то есть
в форме ТТ.py они заранее НЕ отмечены. Группу по п. 6.5 подсказывает локальная
языковая модель (tt_ai.py, если стоит), но человек её всё равно проверяет.

Файлы рядом с журналом: ТТ.py, ТТ_1.py, tt_base.json, tt_words.txt,
collection_TT_TC.md (для второго источника), tt_base_новое_*.txt (отчёт).
"""
import io
import json
import os
import re
import sys
import time
import difflib

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
TT_PY = os.path.join(WORK_DIR, "ТТ.py")
TT1_PY = os.path.join(WORK_DIR, "ТТ_1.py")
MD_FILE = os.path.join(WORK_DIR, "collection_TT_TC.md")
SIMILAR = 0.85          # порог «почти то же» для похожих формулировок: ниже —
                        # уже кажется новым пунктом, и его видно в отчёте

REPORT_DIR = WORK_DIR     # куда класть отчёты tt_base_новое_*.txt
BASE = None               # путь к tt_base.json; None = как у ТТ.py (шов для тестов)
SHOW = None               # окно подтверждения; None = show_changes из ТТ_1.py (шов для тестов)
TT = None               # пространство ТТ.py (подключается в run_body)
T1 = None               # пространство ТТ_1.py
_md = None


def log(msg):
    """Строка в листинг NX и в tt_journal.log — тем же кодом ТТ.py, чтобы формат
    времени и файл журнала не разъезжались (у ТТ_2 есть свой путь лишь на случай,
    если ТТ.py рядом нет)."""
    line = "%s | %s" % (time.strftime("%H:%M:%S"), msg)
    if TT is not None and callable(TT.get("log")):
        try:
            TT["log"](str(msg))
            return
        except Exception:
            pass
    try:
        if TT is not None:
            TT["lw"].WriteLine(line)
    except Exception:
        pass
    try:
        with io.open(os.path.join(WORK_DIR, "tt_journal.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line)


def message(text, warn=False):
    log("[ТТ_2.py] %s" % text.replace("\n", " | "))
    try:
        TT["message"]("ТТ_2.py", text, warn=warn)
    except Exception:
        pass


def load(path, name):
    ns = {"__file__": path, "__name__": name}
    exec(compile(io.open(path, encoding="utf-8").read(), path, "exec"), ns)
    return ns


# ------------------------------------------------------------------ слепки ---
# Метки вместо нумерации — правила extract_tt_NX .py: два требования,
# отличающиеся только номером позиции или рисунка, должны узнать друг друга.
PLACE = [
    (r"(?i)\b(поз\.?)\s*(?:\w+\d+\w*)(?:\s*(?:,|-|–|и)\s*(?:\w+\d+\w*))*", r"\g<1> xxx"),
    (r"(?i)(поз\.?)\s*\d+(?:\s*(?:,|-|–|и)\s*\d+)*", r"\g<1> xxx"),
    (r"(?i)(рис(?:унок|унка|унку|унке|унков|ункам|унками|унках)?|рис\.)"
     r"\s*\d+(?:\s*(?:,|-|–|и)\s*\d+)*", r"\g<1> yyy"),
    (r"(?i)(таблиц(?:а|у|е|ей|ы|ам|ами|ах)?|табл\.)\s*\d+(?:\s*(?:,|-|–|и)\s*\d+)*",
     r"\g<1> ttt"),
    (r"(?<![А-Яа-яA-Za-z0-9])(?:X[PSTAKGCRW]?|Х[РСТКМ]?|[АА]\d)\d{1,4}(?:\.\d+)?"
     r"(?![А-Яа-яA-Za-z0-9])", "zzz"),
]
WORD_RE = re.compile(r"[а-яёa-z]+")


def stem(w):
    """Грубая основа слова: первые 4 буквы — этого хватает, чтобы «жгут/жгуты»,
    «провода/проводов/проводке» и «рисунка/рисунку» стали одним словом, но
    «провод» и «программа» остались разными."""
    return w[:4] if len(w) > 4 else w


def skeleton(text):
    """Слова требования по порядку, в грубой основе, без цифр и пунктуации."""
    t = text
    if T1 is not None:
        try:
            t = T1["mech_fix"](t)[0]
        except Exception:
            pass
    t = t.lower()
    for rx, rep in PLACE:
        t = re.sub(rx, rep, t)
    t = re.sub(r"[^а-яёa-z ]+", " ", t)
    return " ".join(WORD_RE.findall(t))


def keyset(text):
    """Портрет требования: основы слов без порядка. «по ГОСТ 23587-96, вариант
    1.1» и «по варианту 1.1 ГОСТ 23587-96» — одно и то же требование, поэтому
    сверяемся по портрету, а порядок слов потом проверяем похожестью (merge)."""
    return frozenset(stem(w) for w in skeleton(text).split())


def fingerprint(text):
    """Синоним skeleton — оставлено, чтобы не плодить имена."""
    return skeleton(text)


# ------------------------------------------------------------- источники -----
def from_drawing(part):
    """Пункты ТТ с текущего листа (блоки берёт ТТ_1.py)."""
    blocks, how = T1["pick_blocks"](part)
    if not blocks:
        return [], "блоков не нашлось (%s)" % how
    lines = []
    for b in blocks:
        lines.extend(T1["note_lines"](b))
    items, how2, dropped = T1["parse_items"](lines)
    log("Чертёж: блоков %d (%s), строк %d -> пунктов %d%s"
        % (len(blocks), how, len(lines), len(items),
           ", отсековано не-ТТ: %d" % len(dropped) if dropped else ""))
    return items, "%d блок(ов) с листа" % len(blocks)


def from_md(path):
    """Пункты из отчёта extract_tt_NX .py: разделы '## ...', внутри нумерация.

    Новый пункт признаётся пунктом, только если его номер продолжает ряд (1, 2,
    3, ...). Иначе это продолжение: «…частотой 5» + «5 Гц при амплитуде…» — один
    пункт, а не два (та же логика, что в parse_items у ТТ_1.py)."""
    if not os.path.isfile(path):
        return [], "нет файла %s" % os.path.basename(path)
    text = io.open(path, encoding="utf-8").read()
    items, drawings = [], 0
    num = re.compile(r"^\s*(\d{1,3})[.)]?\s*(\S.*)$")
    for sec in re.split(r"^##\s+", text, flags=re.M)[1:]:
        if "не найден" in sec.splitlines()[0]:
            continue
        cur, expect, got = None, 1, 0
        for ln in sec.splitlines():
            if ln.startswith("#"):
                continue
            m = num.match(ln)
            if m and int(m.group(1)) == expect:
                if cur:
                    items.append(cur)
                    got += 1
                cur, expect = m.group(2).strip(), expect + 1
            elif cur is not None and ln.strip():
                cur += " " + ln.strip()     # продолжение предыдущего пункта
        if cur:
            items.append(cur)
            got += 1
        if got:
            drawings += 1
    clean = []
    for t in items:
        try:
            t, _off = T1["cut_not_tt"](t)
        except Exception:
            pass
        if t:
            clean.append(" ".join(t.split()))
    log("Отчёт: %s, чертежей с ТТ %d, пунктов %d"
        % (os.path.basename(path), drawings, len(clean)))
    return clean, "отчёт %s (%d чертежей)" % (os.path.basename(path), drawings)


# ------------------------------------------------------------------ сверка ---
def merge(items, base):
    """Собранные пункты -> (совпало, похожие, новые, переформулированные).

    * совпало — портрет слов (см. keyset) одинаковый и порядок слов близок
      (>= 0.60), то есть это то же требование. «A без B» с «B без A» портрет
      делит, но не проходит по порядку слов — не сливаются;
    * переформулированные — то же требование, но написано иначе. Их не дописываем,
      а показываем: возможно, в базе формулировка хуже;
    * похожие — портрет разный, но текст почти дословный (>= 0.90). Тоже на
      прочтение: это может быть новый пункт, а может испорченный старый;
    * новые — ничему не соответствуют. Идут по частоте: что чаще встречается на
      чертежах, то в базе нужнее."""
    base_fp, base_keys = {}, {}
    for it in base:
        sk = skeleton(it["text"])
        base_fp.setdefault(sk, it)
        base_keys.setdefault(keyset(it["text"]), []).append((sk, it))
    counts = {}
    for t in items:
        sk = skeleton(t)
        if len(sk.split()) < 2:
            continue
        c = counts.setdefault(sk, {"fp": sk, "text": t, "n": 0})
        c["n"] += 1
        if len(t) > len(c["text"]):     # из написаний оставляем самое полное
            c["text"] = t
    matched, similar, new, reworded = 0, [], [], []
    fps = list(base_fp)
    for c in sorted(counts.values(), key=lambda c: (-c["n"], c["fp"])):
        near, same = None, False
        for sk, it in base_keys.get(keyset(c["fp"]), ()):
            ratio = difflib.SequenceMatcher(None, c["fp"], sk).ratio()
            if ratio >= 0.60 and (near is None or ratio > near[1]):
                near, same = (it, ratio), True
        if near is None:
            close = difflib.get_close_matches(c["fp"], fps, n=1, cutoff=SIMILAR)
            if close:
                near = (base_fp[close[0]],
                        difflib.SequenceMatcher(None, c["fp"], close[0]).ratio())
        if near:
            matched += c["n"] if same else 0
            if same and near[1] < 0.95:
                reworded.append({"text": c["text"], "n": c["n"], "item": near[0],
                                 "ratio": near[1]})
            elif not same:
                similar.append({"text": c["text"], "n": c["n"], "item": near[0],
                                "ratio": near[1]})
            continue
        new.append(c)
    return matched, similar, new, reworded


# ------------------------------------------------ локальная модель (ИИ) -----
AI_GROUPS = True         # группу новым пунктам подсказывает tt_ai.py (иначе всем «X»)


def ai_groups(new, base):
    """Номер группы по п. 6.5 для каждого НОВОГО пункта — от локальной модели.
    Спрашиваем только про новые: у прежних группа уже записана в базе.
    Возвращает {номер_в_new (1..): "7"}; пустой словарь — модели нет / отказ."""
    if not new:
        return {}
    ok, info = T1["ai_available"]()
    if not ok:
        return {}
    if not TT["confirm"](
            "ТТ_2.py",
            "Подсказать группу для %d новых пунктов?\n\n"
            "  Модель: %s\n"
            "  Займёт примерно минуту (первый запуск дольше — модель грузится).\n\n"
            "  Группа берётся из ГОСТ Р 2.316-2023 п. 6.5 по образцам вашей же"
            " базы. Она не истина: список подсказок попадёт в отчёт, группы"
            " всегда можно поправить в tt_base.json."
            % (len(new), info.get("model") or "?")):
        log("Группы по подсказке модели не берём (отказ).")
        return {}
    res = T1["ai_run"]({"items": [{"n": i, "text": c["text"]}
                                  for i, c in enumerate(new, 1)],
                        "known": [], "want": ["groups"],
                        "groups": T1["GROUPS_65"],
                        "examples": [{"group": g, "text": it["text"]}
                                     for g, it in T1["_one_per_group"](base).items()]})
    out = {}
    for x in (res or {}).get("groups") or []:
        n, g = x.get("n"), str(x.get("group") or "")
        if isinstance(n, int) and 1 <= n <= len(new) and g:
            out[n] = g
    log("Модель подсказала группу для %d из %d новых пунктов"
        % (len(out), len(new)))
    return out


def report(new, similar, matched, src, stamp, reworded=(), ai=None):
    """Текст для окна и файл отчёта: что предложим в базу и что стоит прочесть."""
    L = ["Источник: %s" % src,
         "Совпало с базой: %d (из них переформулировано: %d); похоже на"
         " существующие (не дописываем): %d; новых: %d"
         % (matched, len(reworded), len(similar), len(new)), ""]
    L.append("НОВЫЕ (добавятся в tt_base.json, не отмечены по умолчанию; группа%s):"
             % (" по модели" if ai else " X"))
    for i, c in enumerate(new, 1):
        g = (ai or {}).get(i)
        L.append("  %2d. [%d шт] %s%s" % (i, c["n"], c["text"],
                                          "" if not g else "   [группа %s]" % g))
    if reworded:
        L.append("")
        L.append("ТЕ ЖЕ требования, но на чертежах написано иначе (в базе остаётся"
                 " то, что в базе):")
        for c in reworded[:40]:
            L.append("  на чертежах [%d шт]: %s" % (c["n"], c["text"]))
            L.append("     в базе (%d): %s  [похожесть %.2f]"
                     % (c["item"].get("id"), c["item"]["text"], c["ratio"]))
        if len(reworded) > 40:
            L.append("  ... ещё %d" % (len(reworded) - 40))
    if similar:
        L.append("")
        L.append("ПОХОЖИЕ на пункт базы — дописывать не будем, но сверьте формулировку:")
        for c in similar[:40]:
            L.append("  на чертежах: %s" % c["text"])
            L.append("     в базе (%d): %s  [похожесть %.2f]"
                     % (c["item"].get("id"), c["item"]["text"], c["ratio"]))
        if len(similar) > 40:
            L.append("  ... ещё %d (полный список в файле отчёта)" % (len(similar) - 40))
    return "\n".join(L)


def write_base(path, base, new, dry=False, ai=None):
    """Дописывает новые пункты в tt_base.json. Резервная копия обязательна."""
    data = json.load(io.open(path, encoding="utf-8"))
    items = data.get("items", [])
    if len(items) != len(base):
        # базу поправили, пока человек читал список, — перечитайте и запустите заново
        raise ValueError("tt_base.json изменился с момента чтения (%d пунктов против"
                         " %d): ничего не записано" % (len(items), len(base)))
    max_id = max([int(it.get("id", 0)) for it in items] or [0])
    added = []
    for i, c in enumerate(new, 1):
        added.append({"id": max_id + i, "group": (ai or {}).get(i) or "X",
                      "rec": False, "default": False,
                      "text": c["text"], "source": "ТТ_2.py %s (%d шт)"
                      % (time.strftime("%Y-%m-%d"), c["n"])})
    data["items"] = items + added
    if dry:
        return added, None
    bak = path.replace(".json", "_%s.json.bak" % time.strftime("%Y%m%d_%H%M%S"))
    io.open(bak, "w", encoding="utf-8").write(io.open(path, encoding="utf-8").read())
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, path)
    return added, bak


# -------------------------------------------------------------------- пуск ---
def run_body():
    global TT, T1, _md
    T1 = load(TT1_PY, "tt1_journal")
    TT = T1["load_tt"]()
    T1["TT"] = TT
    for name in ("log", "message"):
        T1[name] = globals()[name]
    log("=== ТТ_2.py: пополнение базы tt_base.json (пуск) ===")
    if BASE:                      # шов для тестов: читать и писать один и тот же файл
        TT["BASE_FILE"] = BASE
    base_file = TT["BASE_FILE"]
    show = SHOW or T1["show_changes"]
    nx = TT["NXOpen"]
    part = nx.Session.GetSession().Parts.Work
    base = TT["load_base"]()
    log("База: %s, пунктов %d" % (os.path.basename(base_file), len(base)))

    use_md = TT["confirm"](
        "ТТ_2.py",
        "Собрать требования из отчёта collection_TT_TC.md?\n\n"
        "  \"Да\"   — %s: все чертежи, выгруженные extract_tt_NX .py\n"
        "  \"Нет\"  — взять ТТ с ТЕКУЩЕГО чертежа (%s)\n\n"
        "На лист ТТ_2.py ничего не пишет: он только дописывает tt_base.json,"
        " и то после списка новых пунктов и резервной копии."
        % (os.path.basename(MD_FILE), getattr(part, "LeafPartName", "активный файл")))
    if use_md:
        items, src = from_md(MD_FILE)
    else:
        ok, why = TT["is_drawing"](part)
        items, src = from_drawing(part) if ok else ([], why)
    if not items:
        message("Собирать нечего: %s." % src, warn=True)
        return
    matched, similar, new, reworded = merge(items, base)
    ai = ai_groups(new, base) if AI_GROUPS else {}
    text = report(new, similar, matched, src, time.strftime("%Y-%m-%d %H:%M"),
                  reworded, ai)
    out = os.path.join(REPORT_DIR, "tt_base_новое_%s.txt"
                       % time.strftime("%Y%m%d_%H%M%S"))
    io.open(out, "w", encoding="utf-8").write(text)
    log("Отчёт: %s" % out)
    if not new:
        message("Новых требований нет: %d совпало, %d похожи (отчёт %s)."
                % (matched, len(similar), os.path.basename(out)))
        return
    if not show(text, "Добавить в базу"):
        log("Отменено пользователем — tt_base.json не тронут. Отчёт: %s" % out)
        return
    added, bak = write_base(base_file, base, new, ai=ai)
    msg = ("Добавлено %d пунктов (из %d собранных; совпало %d, похожих %d).\n"
           "Резервная копия: %s\n\n"
           % (len(added), len(items), matched, len(similar), os.path.basename(bak)))
    if ai:
        msg += ("Группу новым пунктам подсказала локальная модель (п. 6.5 по"
                " образцам вашей базы) — сверьте: порядок пунктов на чертеже"
                " строится по ней. У %d пунктов группа осталась «X» (прочие)."
                % (len(added) - len(ai)))
    else:
        msg += ("Группа у новых — «X» (прочие), в форме они не отмечены:"
                " проверьте тексты и расставьте группы 2..14 по п. 6.5.")
    message(msg)
    log("=== готово ===")


def run():
    try:
        run_body()
    except Exception:
        tb = __import__("traceback").format_exc()
        log(tb)
        try:
            (TT or {}).get("message", lambda *a, **k: None)(
                "ТТ_2.py", "Ошибка (подробности в tt_journal.log):\n%s" % tb, warn=True)
        except Exception:
            pass


if __name__ == "__main__":
    run()
