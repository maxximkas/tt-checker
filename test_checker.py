# -*- coding: utf-8 -*-
"""Автономные тесты проекта «Проверка ТТ». NX и Ollama не нужны."""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location("check_tt_project", os.path.join(ROOT, "Проверка_ТТ.py"))
CT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CT)
TEST_TMP = tempfile.mkdtemp(prefix="check_tt_tests_")
CT.LOG_FILE = os.path.join(TEST_TMP, "check.log")
CT.REPORT_DIR = os.path.join(TEST_TMP, "reports")

BASE = [
    {"id": 1, "group": "2", "text": "Разделка проводов и крепление жил."},
    {"id": 2, "group": "7", "text": "Кабель должен выдержать вибрацию."},
    {"id": 3, "group": "9", "text": "Маркировать жгут несмываемой краской."},
]


def matcher(text, base):
    for item in base:
        if text == item["text"]:
            return item, 1.0, 1.0, ""
    return None, 0.1, 0.1, ""


def summary_for(analysis):
    rows = analysis["rows"]
    return {"items": len(rows),
            "matched": sum(1 for r in rows if r["matched"]),
            "unmatched": sum(1 for r in rows if not r["matched"]),
            "order_errors": len(analysis["order_errors"]),
            "spelling_items": 0, "ai_suggestions": 0,
            "formulation_warnings": sum(1 for r in rows if r["warnings"])}


def make_report(analysis):
    return {"created": "2026-12-21 12:00:00", "part": "test.prt",
            "source": "test", "marker": "teh_treb", "annotations": [],
            "rows": analysis["rows"], "diagnostics": ["test"],
            "order_errors": analysis["order_errors"],
            "numbering_errors": analysis["numbering_errors"],
            "duplicates": analysis["duplicates"], "missing": analysis["missing"],
            "ai": {"available": False, "model": "", "error": ""},
            "engine_report": [], "status": "Ошибки", "summary": summary_for(analysis)}


# 1. Порядок групп: group 7 перед group 2 — это инверсия по п. 6.5.
a = CT.analyze_items([BASE[1]["text"], BASE[0]["text"]], BASE, matcher, numbers=[1, 2])
assert len(a["order_errors"]) == 1, a["order_errors"]
assert a["order_errors"][0]["kind"] == "group"
assert a["numbering_errors"] == []
assert len(a["missing"]) == 1
print("1. порядок групп OK")

# 2. Дубликат и неизвестный пункт.
a = CT.analyze_items([BASE[0]["text"], BASE[0]["text"], "Совершенно чужой пункт"],
                     BASE, matcher, numbers=[1, 2, 3])
assert len(a["duplicates"]) == 1
assert sum(1 for r in a["rows"] if not r["matched"]) == 1
assert len(a["missing"]) == 2
print("2. дубликаты и соответствие списку OK")

# 3. Нумерация: на второй позиции стоит номер 3.
a = CT.analyze_items([BASE[0]["text"], BASE[1]["text"]], BASE, matcher, numbers=[1, 3])
assert len(a["numbering_errors"]) == 1
print("3. нумерация OK")

# Пропуски и дубликаты должны быть видны в отчёте, а не скрыты разбором.
a = CT.analyze_items(["A", "B", "D", "E"], BASE, matcher, numbers=[1, 2, 4, 5])
assert len(a["numbering_errors"]) == 2, a["numbering_errors"]
a = CT.analyze_items(["A", "B", "C", "D"], BASE, matcher, numbers=[1, 2, 2, 3])
assert len(a["numbering_errors"]) == 2, a["numbering_errors"]
print("3b. пропуски и дубликаты номеров OK")

# 4. Перестановка слов — предупреждение, а не отсутствие пункта в базе.
def portrait_matcher(text, base):
    return base[0], 0.90, 0.50, "тот же набор слов, другой порядок"
a = CT.analyze_items(["Переставленная формулировка"], BASE, portrait_matcher)
assert a["rows"][0]["matched"]
assert not a["rows"][0]["issues"]
assert a["rows"][0]["warnings"]
print("4. предупреждение о формулировке OK")

# 5. Маркеры: регистр, нумерованные колонки и произвольный известный маркер.
assert CT.marker_hit("TEH_TREB2", "teh_treb")
assert CT.marker_hit("teh_treb ч", "teh_treb")
assert CT.marker_hit("MY_MARK3", "my_mark")
assert not CT.marker_hit("other", "teh_treb")
print("5. маркеры OK")

# 6. HTML заменяет NX-поля на ссылки и экранирует произвольный текст.
raw_field = "<WRef1*0@CALLOUT>"
analysis = CT.analyze_items(["Текст " + raw_field + " <script>alert(1)</script>"],
                            BASE, matcher)
report = make_report(analysis)
report["rows"][0]["text"] = "Текст " + raw_field + " <script>alert(1)</script>"
report["nx_fields"] = {raw_field: {"value": "40", "name": "Тестовая деталь",
                                      "reference": "ID1", "href": "#"}}
page = CT.render_html(report)
assert ">40</a>" in page
assert 'class="position-menu-trigger"' in page and 'data-copy="Тестовая деталь"' in page
assert 'title="Тестовая деталь | ID1"' in page
assert "WRef" not in page
assert "&lt;script&gt;" in page
assert "<script>alert" not in page
with tempfile.TemporaryDirectory(prefix="check_tt_test_") as tmp:
    saved_report_dir = CT.REPORT_DIR
    CT.REPORT_DIR = tmp
    path = CT.write_report(report)
    assert os.path.isfile(path)
    saved = io.open(path, encoding="utf-8").read()
    assert ">40</a>" in saved and "WRef" not in saved
    assert CT.browser_url(path).startswith("file:///")
    assert "file:////" not in CT.browser_url(path)
CT.REPORT_DIR = saved_report_dir
print("6. HTML и запись отчёта OK")

# Ошибка модели тоже обязана быть экранирована в HTML.
report["ai"]["error"] = '<img src=x onerror="alert(1)">'
page = CT.render_html(report)
assert "&lt;img" in page and '<img src=x' not in page
assert "Легенда цветов" in page and "legend-swatch legend-blue" in page
assert "navigator.clipboard" in page and "execCommand" in page
assert "Поиск в Google" in page and "google.com/search?q=" in page
assert "position-context-menu" in page
print("6b. экранирование ошибки модели OK")

# Fallback каталога журнала: __file__ отсутствует, NX отдаёт ExecutingJournal.
old_file = CT.__file__
old_nx = sys.modules.get("NXOpen")
fake_nx = types.ModuleType("NXOpen")
fake_nx.Session = types.SimpleNamespace(
    GetSession=lambda: types.SimpleNamespace(ExecutingJournal=os.path.join(ROOT, "Проверка_ТТ.py")))
try:
    del CT.__file__
    sys.modules["NXOpen"] = fake_nx
    assert CT._initial_project_dir() == ROOT, CT._initial_project_dir()
finally:
    CT.__file__ = old_file
    if old_nx is None:
        sys.modules.pop("NXOpen", None)
    else:
        sys.modules["NXOpen"] = old_nx
print("6c. fallback ExecutingJournal OK")

# 7. Помощник модели в режиме replay: сервер и NX не нужны.
with tempfile.TemporaryDirectory(prefix="check_tt_ai_test_") as tmp:
    batch = os.path.join(tmp, "batch.json")
    replay = os.path.join(tmp, "replay.json")
    with io.open(batch, "w", encoding="utf-8") as f:
        json.dump({"items": [{"n": 1, "text": "Кабель должен выдржать тряску."}],
                   "known": [], "want": ["typos"]}, f, ensure_ascii=False)
    with io.open(replay, "w", encoding="utf-8") as f:
        json.dump({"typos": [{"n": 1, "word": "выдржать", "fix": "выдержать"}]},
                  f, ensure_ascii=False)
    proc = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "tt_ai.py"),
                           "--run", "--in", batch, "--replay", replay],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    answer = json.loads(proc.stdout.decode("utf-8"))
    assert answer["typos"][0]["fix"] == "выдержать", answer
print("7. tt_ai.py replay OK")

# 8. Передача ответов локальной модели: опечатка, подмена и группа.
rows = [{"text": "Кабель должен выдржать тряску.", "matched": True},
        {"text": "Чужой пункт", "matched": False}]
fake_t1 = {
    "ai_available": lambda: (True, {"model": "fake", "engine": "replay"}),
    "ai_run": lambda batch: {"ok": True, "model": "fake", "engine": "replay", "secs": 1,
        "typos": [{"n": 1, "word": "выдржать", "fix": "выдержать"}],
        "swaps": [{"n": 1, "word": "Кабель", "fix": "Провод"}],
        "groups": [{"n": 2, "group": "9"}]},
    "is_ref": lambda word: False, "hun_known": lambda d, word: False,
    "_one_per_group": lambda base: {}, "GROUPS_65": "тест",
    "GROUP_TITLES_HINT": {"9": "маркирование"},
}
original_load = CT.load_libraries
CT.load_libraries = lambda: (fake_t1, {})
notes_ai, groups_ai, ai_info = CT.ask_ai(rows, BASE, (set(), set(), 0), {"hun": None})
notes_ai_set, _groups_set, _info_set = CT.ask_ai(rows, BASE, set(), {"hun": None})
assert any("выдржать" in x for x in notes_ai_set[1]), notes_ai_set
CT.load_libraries = original_load
assert any("выдржать" in x for x in notes_ai[1]), notes_ai
assert any("перепутано" in x for x in notes_ai[1]), notes_ai
assert groups_ai == {2: "9"}, groups_ai
assert ai_info["typos"] == 1 and ai_info["swaps"] == 1 and ai_info["groups"] == 1
print("8. ответы локальной модели OK")

# 9. Если аннотации не найдены, всё равно создаётся понятный HTML-отчёт.
with tempfile.TemporaryDirectory(prefix="check_tt_empty_test_") as tmp:
    saved_report_dir = CT.REPORT_DIR
    CT.REPORT_DIR = tmp
    original_load = CT.load_libraries
    original_find = CT.find_annotations
    CT.load_libraries = lambda: ({"ATTR_NAME": "teh_treb"}, {"ATTR_NAME": "teh_treb"})
    CT.find_annotations = lambda part, marker, mode: ([], "ничего не найдено", [])
    empty = CT.check_active_part(object(), open_browser=False)
    CT.load_libraries = original_load
    CT.find_annotations = original_find
    CT.REPORT_DIR = saved_report_dir
    assert empty.get("error") and os.path.isfile(empty["path"])
    assert "Не найдены аннотации" in io.open(empty["path"], encoding="utf-8").read()
print("9. отчёт при отсутствии аннотации OK")

# 10. AI_TIMEOUT — лимит одного HTTP-запроса, внешний лимит — всего batch.
legacy = CT._exec_file(os.path.join(ROOT, "ТТ_1.py"), "timeout_test")
legacy["ai_cmd"] = lambda: ["python", "tt_ai.py"]
legacy["WORK_DIR"] = TEST_TMP
legacy["AI_TIMEOUT"] = 7
legacy["AI_BATCH"] = 2
legacy["AI_EXTRA"] = []
legacy["log"] = lambda msg: None
calls = []
real_run = legacy["subprocess"].run

def fake_run(cmd, **kwargs):
    calls.append((cmd, kwargs))
    answer = {"ok": True, "model": "fake", "secs": 1, "typos": [], "groups": []}
    return types.SimpleNamespace(stdout=json.dumps(answer).encode("utf-8"))

legacy["subprocess"].run = fake_run
try:
    legacy["ai_run"]({"items": [{"n": i, "text": "текст"} for i in range(1, 6)],
                      "want": ["typos", "swaps", "groups"]})
finally:
    legacy["subprocess"].run = real_run
assert len(calls) == 1
cmd, kwargs = calls[0]
assert float(cmd[cmd.index("--timeout") + 1]) == 7.0, cmd
assert kwargs["timeout"] == 93.0, kwargs  # 3 батча x 3 вопроса x 7 s + 30 s
print("10. таймауты модели OK")

# 11. Регрессия разбора номеров с NX-заглушкой (реальный NX не нужен).
def install_nx_stub():
    nx = types.ModuleType("NXOpen")
    class MB:
        @staticmethod
        def Show(title, kind, text):
            return 1
    class LW:
        def Open(self): pass
        def Close(self): pass
        def WriteLine(self, text): pass
    class Sess:
        def __init__(self):
            self.ListingWindow = LW()
            self.Parts = types.SimpleNamespace(Work=None)
            self.MarkVisibility = types.SimpleNamespace(Invisible=0, Visible=1)
        def SetUndoMark(self, *args): return 1
        @staticmethod
        def GetSession(): return Sess.inst
    Sess.inst = Sess()
    nx.Session = Sess
    ui = types.SimpleNamespace(NXMessageBox=MB(), SelectionManager=None)
    nx.UI = type("U", (), {"GetUI": staticmethod(lambda: ui)})()
    nx.NXMessageBox = MB
    ann = types.ModuleType("NXOpen.Annotations")
    ann.Note = type("Note", (), {})
    class Drf:
        @staticmethod
        def AskOrigin(tag): return [0.0, 0.0, 0.0]
        @staticmethod
        def SetOrigin(tag, origin): return None
        @staticmethod
        def AskAnnotationTextBox(tag): return ([0.0, 0.0, 0.0], 1.0, 1.0)
    uf = types.ModuleType("NXOpen.UF")
    uf.Drf = Drf()
    uf.Obj = type("O", (), {"CycleObjsInPart": staticmethod(lambda *args: None),
                            "SetName": staticmethod(lambda *args: None)})()
    uf.UFSession = type("S", (), {"GetUFSession": staticmethod(lambda: uf)})()
    nx.Annotations = ann
    nx.UF = uf
    nx.Utilities = type("U", (), {"NXObjectManager": type(
        "M", (), {"Get": staticmethod(lambda tag: None)})()})()
    nx.AxisOrientation = types.SimpleNamespace(Horizontal="HOR")
    nx.Point3d = lambda x, y, z: types.SimpleNamespace(x=x, y=y, z=z)
    sys.modules.update({"NXOpen": nx, "NXOpen.Annotations": ann, "NXOpen.UF": uf})

install_nx_stub()
CT.load_libraries()
conditional_positions = "Позиционные обозначения показаны условно."
assert CT.T1["cut_not_tt"](conditional_positions) == (conditional_positions, [])
for text, expected_items, expected_nums in [
        ("1 A\n2 B\n4 D\n5 E", ["A", "B", "D", "E"], [1, 2, 4, 5]),
        ("1 * A\n2 * B", ["A", "B"], [1, 2]),
        ("1 *Размеры для справок.\n2 A", ["Размеры для справок.", "A"], [1, 2]),
        ("1 **Размеры для справок.\n2 A", ["Размеры для справок.", "A"], [1, 2]),
        ("1 ***Размеры для справок.\n2 A", ["Размеры для справок.", "A"], [1, 2]),
        ("1 Размеры для справок.\n2 A", ["Размеры для справок.", "A"], [1, 2]),
        ("1*Размеры для справок.\n2 A", ["Размеры для справок.", "A"], [1, 2]),
        ("1 Размеры для справок**.\n2 A", ["Размеры для справок**.", "A"], [1, 2]),
        ("1 A\n3 B\n4 C", ["A", "B", "C"], [1, 3, 4]),
        ("1 A\n2 B\n2 C\n3 D", ["A", "B", "C", "D"], [1, 2, 2, 3]),
        ("1 Кабель должен выдержать вибрацию\n30 Гц при амплитуде 19,6 м/с2.\n2 После проверки выполнить осмотр.",
         ["Кабель должен выдержать вибрацию 30 Гц при амплитуде 19,6 м/с2.", "После проверки выполнить осмотр."], [1, 2]),
        ("1 A\n2 " + conditional_positions, ["A", conditional_positions], [1, 2]),
]:
    items, _how, _dropped, nums = CT.parse_check_items(text.splitlines())
    assert items == expected_items, (text, items)
    assert nums == expected_nums, (text, nums)
print("11. разбор пропусков и единиц измерения OK")

class NoteForTest:
    def __init__(self, lines):
        self.lines = lines
        self.AnnotationOrigin = types.SimpleNamespace(X=400.0, Y=0.0, Z=0.0)
    def GetText(self):
        return self.lines

# В одной колонке нумерация есть, в другой её нет: fallback не должен
# вызывать len(None), а непрерывный текст остаётся склеенным.
CT.read_annotations([NoteForTest(["1 A", "2 B"]), NoteForTest(["Без номера"])])
print("11b. колонки с неопознанной нумерацией OK")

# 12. Разрешение NX-поля: StringValue в тексте, имя детали в title.
nx = CT._load_nx_fields()
raw = "<WID3405*0@CALLOUT>"
class Detail:
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="DB_PART_NAME", StringValue="Патрубок соединителя",
                                      ReferenceValue="", ArrayElementIndex=-1)]
class NoteWithField:
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="ID3405", StringValue="40",
                                      ReferenceValue="ref", ArrayElementIndex=0,
                                      Object=Detail())]
    def GetUserAttributesAsStrings(self):
        return []
info = nx.resolve_field(NoteWithField(), raw)
assert info["value"] == "40", info
assert info["name"] == "Патрубок соединителя", info
page = nx.render_text("поз. " + raw, {raw: info})
assert ">40</a>" in page and "Патрубок соединителя" in page and "WID3405" not in page

# WRef отличается от WID: здесь важен атрибут DB_PART_NAME, а не ID12.
class NoteWRef:
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="ID12", StringValue="неправильно",
                                      ReferenceValue="", ArrayElementIndex=0),
                types.SimpleNamespace(Title="DB_PART_NAME", StringValue="Правильное наименование",
                                      ReferenceValue="ref", ArrayElementIndex=0,
                                      Object=Detail())]
    def GetUserAttributesAsStrings(self):
        return []
info_wref = nx.resolve_field(NoteWRef(), "<WRef12*0@DB_PART_NAME>")
assert info_wref["value"] == "Правильное наименование", info_wref

class DirectWRef(NoteWRef):
    def GetUserAttributes(self):
        return []
    def GetStringUserAttribute(self, title, index):
        if title == "DB_PART_NAME" and index == 0:
            return "Прямое наименование"
        if title == "ID12":
            return "неправильно"
        return ""
    def GetReferenceAttribute(self, title):
        return "ref" if title == "DB_PART_NAME" else ""
info_direct_wref = nx.resolve_field(DirectWRef(), "<WRef12*0@DB_PART_NAME>")
assert info_direct_wref["value"] == "Прямое наименование", info_direct_wref

class StringOnlyNote:
    def GetUserAttributes(self):
        return ""
    def GetUserAttributesAsStrings(self):
        return "ID3405 = 40"
assert nx._info("ID3405 = 40")["string"] == "40"
info_string = nx.resolve_field(StringOnlyNote(), raw)
assert info_string["value"] == "40", info_string

# Если объект не встроен в структуру атрибута, FindObject("ID3405") даёт деталь.
class NoteById(NoteWithField):
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="ID3405", StringValue="41",
                                      ReferenceValue="ref", ArrayElementIndex=0)]
nx_module = sys.modules["NXOpen"]
old_nx_object = getattr(nx_module, "NXObject", None)
nx_module.NXObject = type("NXObject", (), {
    "FindObject": staticmethod(lambda value: Detail() if value == "ID3405" else None)})
try:
    info_by_id = nx.resolve_field(NoteById(), raw)
    assert info_by_id["value"] == "41", info_by_id
    assert info_by_id["name"] == "Патрубок соединителя", info_by_id
finally:
    if old_nx_object is None:
        del nx_module.NXObject
    else:
        nx_module.NXObject = old_nx_object

class ContextOnlyNote(NoteById):
    def FindObject(self, value):
        return Detail() if value == "ID3405" else None
info_context = nx.resolve_field(ContextOnlyNote(), raw)
assert info_context["name"] == "Патрубок соединителя", info_context

class Detail2(Detail):
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="DB_PART_NAME", StringValue="Вторая деталь",
                                      ReferenceValue="", ArrayElementIndex=-1)]
class Associated:
    def GetObjects(self):
        return [Detail()]
class NoteAssociated(NoteWithField):
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="ID3405", StringValue="43",
                                      ReferenceValue="unknown", ArrayElementIndex=1)]
    def GetAssociatedObject(self):
        return Associated()
info_associated = nx.resolve_field(NoteAssociated(), "<WID3405*1@CALLOUT>")
assert info_associated["value"] == "43", info_associated
assert info_associated["name"] == "Патрубок соединителя", info_associated

# Несколько разных связанных объектов без идентификатора — не угадываем.
class AmbiguousAssociated(Associated):
    def GetObjects(self):
        return [Detail(), Detail2()]
class NoteAmbiguous(NoteAssociated):
    def GetAssociatedObject(self):
        return AmbiguousAssociated()
info_ambiguous = nx.resolve_field(NoteAmbiguous(), "<WID3405*1@CALLOUT>")
assert info_ambiguous["value"] == "43", info_ambiguous
assert info_ambiguous["name"] == "", info_ambiguous

class NoteArray(NoteWithField):
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title="ID3405", StringValue="40",
                                      ReferenceValue="", ArrayElementIndex=0),
                types.SimpleNamespace(Title="ID3405", StringValue="41",
                                      ReferenceValue="", ArrayElementIndex=1)]
info_array = nx.resolve_field(NoteArray(), "<WID3405*1@CALLOUT>")
assert info_array["value"] == "41", info_array
info_missing_array = nx.resolve_field(NoteArray(), "<WID3405*2@CALLOUT>")
assert info_missing_array["value"] == "—", info_missing_array
print("12. NX-ссылки и имена деталей OK")

# 13. Интеграция prepare_check -> nx_fields -> HTML (NX-заглушка).
class IntegrationNote(NoteWithField):
    def __init__(self):
        self.AnnotationOrigin = types.SimpleNamespace(X=400.0, Y=0.0, Z=0.0)
    def GetText(self):
        return ["1 " + BASE[0]["text"] + " " + raw]
integration_note = IntegrationNote()
old_find_annotations = CT.find_annotations
old_load_base = CT.TT["load_base"]
CT.find_annotations = lambda part, marker=None, mode=None: ([integration_note], "test", [])
CT.TT["load_base"] = lambda: BASE
try:
    state = CT.prepare_check(object(), mode="marked", use_ai=False, open_browser=False)
    integration_report = state["report"]
    assert integration_report["nx_fields"][raw]["value"] == "40", integration_report["nx_fields"]
    integration_page = CT.render_html(integration_report)
    assert ">40</a>" in integration_page and "WID3405" not in integration_page
finally:
    CT.find_annotations = old_find_annotations
    CT.TT["load_base"] = old_load_base
print("13. prepare_check и NX-ссылки в отчёте OK")

# 14. Официальный AssociativeText: значение, владелец и DB_PART_NAME/NO.
class FakeOwner(Detail):
    def GetStringUserAttribute(self, title, index):
        if title == "CALLOUT" and index == 0:
            return "41"
        return ""
class FakeAssociative:
    def __init__(self):
        self.freed = False
    def GetEvaluatedText(self, note, text):
        if text == raw:
            return "40"
        if text == "<W@DB_PART_NO>":
            return "UPRD-001"
        if text == "<W@DB_PART_NAME>":
            return "Патрубок соединителя"
        return text
    def GetObjectAttribute(self, text):
        if text == raw:
            return True, FakeOwner(), "CALLOUT"
        return False, None, None
    def GetPartAttribute(self, text):
        return False, ""
    def GetObjectAttributeText(self, owner, title):
        return "<W@" + title + ">"
    def FreeResource(self):
        self.freed = True
class FakeAnnotations:
    def __init__(self, assoc):
        self.assoc = assoc
    def CreateAssociativeText(self):
        return self.assoc
class FakePart:
    def __init__(self, assoc):
        self.Annotations = FakeAnnotations(assoc)
class OfficialNote:
    def __init__(self, part):
        self.OwningPart = part
    def GetUserAttributes(self):
        return []
    def GetUserAttributesAsStrings(self):
        return []
assoc = FakeAssociative()
part = FakePart(assoc)
info_official = nx.resolve_field(OfficialNote(part), raw, part=part)
assert info_official["value"] == "40", info_official
assert info_official["name"] == "UPRD-001 — Патрубок соединителя", info_official
assert info_official["source"] == "associative", info_official
assert assoc.freed
class FallbackAssociative(FakeAssociative):
    def GetEvaluatedText(self, note, text):
        if text == raw:
            return text
        return super().GetEvaluatedText(note, text)
assoc_fallback = FallbackAssociative()
part_fallback = FakePart(assoc_fallback)
info_fallback = nx.resolve_field(OfficialNote(part_fallback), raw, part=part_fallback)
assert info_fallback["value"] == "41", info_fallback
assert info_fallback["name"] == "UPRD-001 — Патрубок соединителя", info_fallback
print("14. AssociativeText: значения и обозначения деталей OK")

# Checker mode evaluates WID CALLOUT without calling the unsafe legacy owner path.
assoc_value_only = FakeAssociative()
part_value_only = FakePart(assoc_value_only)
info_value_only = nx.resolve_field(OfficialNote(part_value_only), raw,
                                   part=part_value_only, value_only=True)
assert info_value_only["value"] == "40" and not info_value_only["name"], info_value_only
assert assoc_value_only.freed
print("14b. value-only WID CALLOUT mode OK")

# 15. Assembly CALLOUT index, plain positions and automatic loaded-part discovery.
na = CT._load_nx_assembly()

class AttrObject:
    def __init__(self, attrs=None, children=None, tag=1, journal="", path=""):
        self._attrs = attrs or []
        self._children = children or []
        self.Tag = tag
        self.JournalIdentifier = journal
        self.FullPath = path
    def GetUserAttributes(self):
        return [types.SimpleNamespace(Title=k, StringValue=v, ReferenceValue="",
                                      ArrayElementIndex=-1) for k, v in self._attrs]
    def GetChildren(self):
        return self._children

class AssemblyPart(AttrObject):
    def __init__(self, path, identity, root):
        super().__init__(identity, path=path)
        self.ComponentAssembly = types.SimpleNamespace(RootComponent=root)

def attr_component(callout, number, name, tag, children=None):
    return AttrObject([("CALLOUT", callout), ("DB_PART_NO", number),
                       ("DB_PART_NAME", name)], children=children, tag=tag)

plug = attr_component("1", "PLUG-1", "Plug", 11)
socket = attr_component("4", "SOCKET-4", "Socket", 12)
tape = attr_component("5", "010386", "Tape", 13)
other_tape = attr_component("5", "OTHER-5", "Other tape", 14)
root = AttrObject(children=[plug, socket, tape, other_tape], tag=1)
assembly = AssemblyPart("C:/mock/assembly.prt",
                        [("DB_PART_NO", "ASSY-1"), ("DB_PART_NAME", "Cable"),
                         ("DB_PART_TYPE", "SPB5_Assy")], root)
index = na.build_callout_index(assembly)
entry, status = na.lookup_callout(index, "01")
assert status == "ok" and entry["name"] == "Plug", (status, entry)
assert na.lookup_callout(index, "5")[1] == "ambiguous"
field_map = na.apply_callout_index({raw: {"value": "1", "name": ""}}, index)
assert field_map[raw]["name"] == "PLUG-1 — Plug" and field_map[raw]["source"] == "assembly_callout"
ambiguous_map = na.apply_callout_index({raw: {"value": "5", "name": ""}}, index)
assert not ambiguous_map[raw]["name"] and ambiguous_map[raw]["ambiguity"]
page = nx.render_text("поз. 1, 4; 30 Гц <script>", {}, index)
assert ">1</span>" in page and ">4</span>" in page and "30 Гц" in page
assert 'class="nx-position-plain"' in page and '<a ' not in page
assert "&lt;script&gt;" in page and "<script>" not in page
assert "Plug" in page and "Socket" in page
assert page.count('class="position-menu-trigger"') == 2
assert 'data-copy="PLUG-1 — Plug"' in page and 'data-copy="SOCKET-4 — Socket"' in page
escaped_copy = nx._plain_position("1", {"name": 'Деталь "A" <script>', "reference": ""})
assert 'data-copy="Деталь &quot;A&quot; &lt;script&gt;"' in escaped_copy
assert "<script>" not in escaped_copy
ambiguous_page = nx.render_text("поз. 5", {}, index)
assert 'class="nx-position-unknown"' in ambiguous_page
assert "Несколько деталей" in ambiguous_page and '<a ' not in ambiguous_page
assert 'class="position-menu-trigger"' not in ambiguous_page
unknown_page = nx.render_text(raw, {raw: {"value": "40", "name": "", "reference": "", "href": "#"}})
assert 'class="nx-ref nx-ref-unknown"' in unknown_page
assert "Имя детали не определено" in unknown_page
assert 'class="position-menu-trigger"' not in unknown_page
unresolved_page = nx.render_text("поз. 99; 30 Гц", {}, index)
assert 'class="nx-position-unknown"' in unresolved_page
assert ">99</span>" in unresolved_page
assert unresolved_page.count('class="nx-position-unknown"') == 1
assert "30 Гц" in unresolved_page
measurement_page = nx.render_text("поз. 30 Гц; поз. 50 мм; поз. 5 с шагом", {}, None)
assert ">30</span>" not in measurement_page
assert ">50</span>" not in measurement_page
assert ">5</span>" in measurement_page
assert measurement_page.count('class="nx-position-unknown"') == 1
no_index_page = nx.render_text("поз. 9 и 30 Гц", {}, None)
assert ">9</span>" in no_index_page and ">30</span>" not in no_index_page

# Only top-level components are indexed. Nested descendants are intentionally
# excluded; direct duplicate CALLOUT values remain ambiguous.
nested_local = attr_component("50", "NESTED-50", "Nested local", 15)
direct_fifty = attr_component("50", "DIRECT-50", "Direct fifty", 16)
level_root = AttrObject(children=[AttrObject(children=[nested_local], tag=17),
                                  direct_fifty], tag=18)
level_assembly = AssemblyPart("C:/mock/level.prt",
                              [("DB_PART_NO", "ASSY-LEVEL"),
                               ("DB_PART_TYPE", "SPB5_Assy")], level_root)
level_index = na.build_callout_index(level_assembly)
assert len(level_index["entries"]) == 1
assert na.lookup_callout(level_index, "50")[0]["designation"] == "DIRECT-50"
fallback_root = AttrObject(children=[AttrObject(children=[
    attr_component("7", "FALLBACK-7", "Fallback", 19)], tag=20)], tag=21)
fallback_assembly = AssemblyPart("C:/mock/fallback.prt",
                                 [("DB_PART_NO", "ASSY-FALLBACK"),
                                  ("DB_PART_TYPE", "SPB5_Assy")], fallback_root)
fallback_index = na.build_callout_index(fallback_assembly)
assert na.lookup_callout(fallback_index, "7")[1] == "missing"
print("15. assembly CALLOUT index and plain positions OK")

# The loaded-part path must not require file scanning or change the drawing.
drawing_root = AttrObject(children=[AttrObject(
    [("DB_PART_NO", "ASSY-1"), ("DB_PART_NAME", "Cable"),
     ("DB_PART_TYPE", "SPB5_Assy")], tag=20, journal="COMPONENT PH=abc 1")], tag=21)
drawing = AssemblyPart("C:/mock/drawing.prt",
                       [("DB_PART_NO", "DRAW-1"), ("DB_PART_TYPE", "SPB5_Doc")],
                       drawing_root)
class PartsList(list):
    pass
class FakeSession:
    def __init__(self, parts):
        self.Parts = PartsList(parts)
fake_session = FakeSession([drawing, assembly])
fake_nx = types.ModuleType("NXOpen")
fake_nx.Session = types.SimpleNamespace(GetSession=lambda: fake_session)
old_nx = sys.modules.get("NXOpen")
sys.modules["NXOpen"] = fake_nx
try:
    discovered = na.discover_assembly(drawing, config={"assembly_enabled": True})
finally:
    if old_nx is None:
        sys.modules.pop("NXOpen", None)
    else:
        sys.modules["NXOpen"] = old_nx
assert discovered["assembly"] == "C:/mock/assembly.prt", discovered
assert na.lookup_callout(discovered, "4")[0]["tooltip"] == "SOCKET-4 — Socket"
assert discovered.get("selection") == "automatic"
assert os.environ.get("UGII_ALLOW_NGC_IN_UGOPEN") == "YES"
print("15b. automatic loaded-assembly discovery OK")

# Designation matching ignores whitespace and document suffixes, not the base number.
base_designation = "УПРД.127.01-01.4000.000"
assert na._norm_designation(" " + base_designation + " СБ ") == na._norm_designation(base_designation)
assert na._norm_designation(base_designation + "МЭ_001") == na._norm_designation(base_designation)
assert na._norm_designation(base_designation) == base_designation.casefold()
assert na._matches_occurrence({"number": base_designation, "name": "x"},
                              [{"number": base_designation + "СБ", "name": "x"}])

class Drawing3D:
    def GetStringAttribute(self, title):
        if title == na.DRAWING_3D_TITLE:
            return base_designation
        if title in na.REVISION_TITLES:
            return "000"
        return ""

assert na.drawing_3d_designation(Drawing3D()) == base_designation
assert na.part_revision(Drawing3D()) == "000"
primary = {"number": base_designation, "name": "x"}
assert na._matches_identity({"number": base_designation + "СБ", "name": "x"}, [], primary)
assert not na._matches_identity({"number": base_designation, "name": "y"}, [], primary)
assert not na._matches_identity({"number": "ДРУГОЕ", "name": "x"}, [], primary)
assert na._matches_identity({"number": base_designation, "name": ""}, [], primary)
assert na._norm_revision("000") == "0"
assert na._norm_revision("001") == "1"
assert na._norm_revision("Рев. 002") == "2"
primary_revision = dict(primary, revision="000")
assert na._matches_identity({"number": base_designation + "СБ", "name": "x", "revision": "000"}, [], primary_revision)
assert not na._matches_identity({"number": base_designation, "name": "x", "revision": "001"}, [], primary_revision)
assert na._matches_identity({"number": base_designation, "name": "x"}, [], primary_revision)
assert not na._matches_identity({"number": base_designation, "name": "x"}, [], primary_revision, require_revision=True)
reference = na._reference_occurrence(
    [{"number": base_designation, "name": "x", "revision": "001"}],
    base_designation + "СБ")
assert reference and reference["revision"] == "001"
primary_from_reference = na._primary_identity(
    {"number": base_designation + "СБ", "name": "x", "revision": "000"},
    [{"number": base_designation, "name": "x", "revision": "001"}],
    base_designation)
assert primary_from_reference["revision"] == "001"
assert na._primary_identity({"number": base_designation + "СБ", "revision": "000"}, [],
                            base_designation)["revision"] == ""
occurrence = [{"number": base_designation, "name": "x", "revision": "001"}]
assert na._matches_occurrence({"number": base_designation + "СБ", "name": "x", "revision": "001"}, occurrence)
assert not na._matches_occurrence({"number": base_designation, "name": "x", "revision": "000"}, occurrence)
assert na._matches_occurrence({"number": base_designation, "name": "x"}, occurrence)
assert not na._matches_occurrence({"number": base_designation, "name": "x"}, occurrence, require_revision=True)
print("15c. designation, 3D primary and reference revision OK")

# Several loaded assemblies require an explicit choice; one is automatic.
other_root = AttrObject(children=[attr_component("1", "OTHER-1", "Other", 30)], tag=31)
other_assembly = AssemblyPart("C:/mock/other.prt",
                              [("DB_PART_NO", "ASSY-2"), ("DB_PART_NAME", "Other assembly"),
                               ("DB_PART_TYPE", "SPB5_Assy")], other_root)
multi_root = AttrObject(children=[
    AttrObject([("DB_PART_NO", "ASSY-1"), ("DB_PART_NAME", "Cable"),
                ("DB_PART_TYPE", "SPB5_Assy")], tag=40, journal="COMPONENT PH=abc 1"),
    AttrObject([("DB_PART_NO", "ASSY-2"), ("DB_PART_NAME", "Other assembly"),
                ("DB_PART_TYPE", "SPB5_Assy")], tag=41, journal="COMPONENT PH=def 1")], tag=42)
multi_drawing = AssemblyPart("C:/mock/multi_drawing.prt",
                             [("DB_PART_NO", "DRAW-1"), ("DB_PART_TYPE", "SPB5_Doc")],
                             multi_root)

def discover_mock(parts, selector=None):
    fake_session = FakeSession(parts)
    fake_nx = types.ModuleType("NXOpen")
    fake_nx.Session = types.SimpleNamespace(GetSession=lambda: fake_session)
    old_nx = sys.modules.get("NXOpen")
    sys.modules["NXOpen"] = fake_nx
    try:
        return na.discover_assembly(multi_drawing, config={"assembly_enabled": True},
                                    selector=selector)
    finally:
        if old_nx is None:
            sys.modules.pop("NXOpen", None)
        else:
            sys.modules["NXOpen"] = old_nx

chosen = discover_mock([multi_drawing, assembly, other_assembly], selector=lambda records: records[1])
assert chosen["assembly"] == "C:/mock/other.prt" and chosen["selection"] == "user", chosen
multiple = discover_mock([multi_drawing, assembly, other_assembly])
assert multiple["status"] == "multiple" and len(multiple["candidates"]) == 2, multiple
cancelled = discover_mock([multi_drawing, assembly, other_assembly], selector=lambda records: None)
assert cancelled["status"] == "cancelled" and not cancelled["assembly"], cancelled
print("15d. multiple-assembly user choice and cancel OK")

# Native-token file scan is read-only and bounded; non-.prt files are ignored.
with tempfile.TemporaryDirectory(prefix="check_tt_scan_") as tmp:
    candidate = os.path.join(tmp, "candidate.prt")
    with open(candidate, "wb") as stream:
        stream.write(b"header PH=abc 1 trailing")
    with open(os.path.join(tmp, "ignored.txt"), "wb") as stream:
        stream.write(b"PH=abc")
    found, truncated = na._scan_root(tmp, [b"PH=abc"], __import__("time").monotonic() + 2, 10, 1000)
    assert found == [candidate] and not truncated, (found, truncated)
print("15e. native candidate scan OK")

# Full loading is best-effort, restores LoadOptions and never accepts a failed
# load as a valid index.  The fake records the options visible during loading.
class FakeLoadOptions:
    def __init__(self):
        self.UsePartialLoading = True
        self.ComponentsToLoad = "PARTIAL"
        self.interpart = (False, "OLD")
    def GetInterpartData(self):
        return self.interpart
    def SetInterpartData(self, *args):
        self.interpart = args

class FakeFullParts:
    def __init__(self):
        self.LoadOptions = FakeLoadOptions()
        self.calls = []
    def EnsurePartsLoadedFully(self, parts, flag):
        self.calls.append((parts, flag, self.LoadOptions.UsePartialLoading,
                           self.LoadOptions.ComponentsToLoad,
                           self.LoadOptions.interpart))

fake_nx = types.ModuleType("NXOpen")
fake_nx.LoadOptions = types.SimpleNamespace(
    LoadComponents=types.SimpleNamespace(All="ALL"),
    Parent=types.SimpleNamespace(All="PARENT_ALL"))
old_nx = sys.modules.get("NXOpen")
sys.modules["NXOpen"] = fake_nx
try:
    parts = FakeFullParts()
    session = types.SimpleNamespace(Parts=parts)
    diagnostics = []
    assert na._ensure_full_load(session, object(), diagnostics)
    assert len(parts.calls) == 1 and not diagnostics, (parts.calls, diagnostics)
    _parts, flag, partial, components, interpart = parts.calls[0]
    assert flag is False and partial is False and components == "ALL"
    assert interpart == (True, "PARENT_ALL")
    assert parts.LoadOptions.UsePartialLoading is True
    assert parts.LoadOptions.ComponentsToLoad == "PARTIAL"
    assert parts.LoadOptions.interpart == (False, "OLD")

    class FailingParts(FakeFullParts):
        def EnsurePartsLoadedFully(self, parts, flag):
            raise RuntimeError("load failed")
    failing = FailingParts()
    diagnostics = []
    assert not na._ensure_full_load(types.SimpleNamespace(Parts=failing), object(), diagnostics)
    assert diagnostics and failing.LoadOptions.UsePartialLoading is True
finally:
    if old_nx is None:
        sys.modules.pop("NXOpen", None)
    else:
        sys.modules["NXOpen"] = old_nx

# Annotation owner wins over Parts.Work; Display is the fallback when Work is
# a component of the displayed drawing.  Different owners are refused.
class OwnerPart:
    def __init__(self, path):
        self.FullPath = path
class OwnerNote:
    def __init__(self, owner):
        self.OwningPart = owner
owner_a = OwnerPart("C:/mock/a.prt")
owner_b = OwnerPart("C:/mock/b.prt")
chosen_owner, error = CT._annotation_part([OwnerNote(owner_a), OwnerNote(owner_a)], owner_b)
assert chosen_owner is owner_a and not error
fallback_owner, error = CT._annotation_part([OwnerNote(owner_a), OwnerNote(owner_b)], owner_b)
assert fallback_owner is owner_b and error
assert CT._same_part(OwnerPart("C:/mock/a.prt"), owner_a)
old_t1, old_tt = CT.T1, CT.TT
try:
    display, work = OwnerPart("C:/mock/display.prt"), OwnerPart("C:/mock/work.prt")
    fake_session = types.SimpleNamespace(Parts=types.SimpleNamespace(Display=display, Work=work))
    fake_nx = types.SimpleNamespace(Session=types.SimpleNamespace(GetSession=lambda: fake_session))
    CT.T1, CT.TT = {}, {"NXOpen": fake_nx}
    assert CT.active_part() is display
    fake_session = types.SimpleNamespace(Parts=types.SimpleNamespace(Work=work))
    fake_nx = types.SimpleNamespace(Session=types.SimpleNamespace(GetSession=lambda: fake_session))
    CT.TT = {"NXOpen": fake_nx}
    assert CT.active_part() is work
finally:
    CT.T1, CT.TT = old_t1, old_tt
print("15f. full load and annotation owner OK")

# 16. tt_symbol UDO text is read without a side file and feeds the same parser.
with io.open(os.path.join(ROOT, "tt_base.json"), encoding="utf-8") as stream:
    saved_base = json.load(stream)
expected_groups = ["0"] + [str(i) for i in range(1, 15)] + ["X"]
assert list(saved_base["groups"].keys()) == expected_groups
assert all(saved_base["groups"][group] for group in expected_groups)
assert saved_base["empty_groups"] == ["1", "3", "5", "10", "11", "12", "14"]
assert CT.GOST_GROUP_ORDER[0] == "0" and CT.TT["GROUP_ORDER"][0] == "0"
assert saved_base["items"][0]["id"] == 29 and saved_base["items"][0]["group"] == "0"
assert saved_base["items"][-1]["id"] == 30 and saved_base["items"][-1]["group"] == "X"
assert [item["id"] for item in saved_base["items"] if item["group"] == "8"] == [4, 5]
assert "8" not in saved_base["empty_groups"] and "3" in saved_base["empty_groups"]
assert not any(item["group"] == "3" for item in saved_base["items"])
assert next(item for item in saved_base["items"] if item["id"] == 15)["group"] == "2"
loaded_base = CT.TT["load_base"]()
assert loaded_base[0]["id"] == 29 and loaded_base[-1]["id"] == 30
size_items = [item for item in saved_base["items"] if "справ" in item.get("text", "").casefold()]
assert len(size_items) == 1 and size_items[0]["id"] == 29
assert size_items[0]["text"] == "Размеры для справок."
assert next(item for item in saved_base["items"] if item["id"] == 20)["group"] == "6"
gost_rank = {group: i for i, group in enumerate(CT.GOST_GROUP_ORDER)}
base_ranks = [gost_rank[item["group"]] for item in saved_base["items"]]
assert base_ranks == sorted(base_ranks), base_ranks
for text in ("Размеры для справок.", "*Размеры для справок.",
             "**Размеры для справок.", "Размеры для справок**",
             "Размеры **для** справок."):
    matched, score, _raw, _how = CT.T1["best_match"](text, size_items)
    assert matched["id"] == 29 and score >= 0.99, (text, matched, score)
symbol_module = CT._load_tt_symbols()
class FakeSymbol:
    def __init__(self, tag, text, class_name="tt_symbol"):
        self.Tag = tag
        self.ClassName = class_name
        self.text = text
    def GetStrings(self):
        return [self.text]

fake_part = OwnerPart("C:/mock/symbol_drawing.prt")
fake_symbols = [FakeSymbol(1, "1 * A\n\n2 B <%TTSPS09> 2 мм"),
                FakeSymbol(2, "посторонний объект", "other_class"),
                FakeSymbol(1, "duplicate")]
blocks = symbol_module.blocks_from_udos(fake_symbols, fake_part)
assert len(blocks) == 1, blocks
assert "±" in blocks[0].GetText()[0] and "<%TTSPS09>" not in blocks[0].GetText()[0]
assert blocks[0].OwningPart is fake_part
assert symbol_module.is_tt_symbol(fake_symbols[0])
assert not symbol_module.is_tt_symbol(fake_symbols[1])

old_uf_udos = symbol_module._uf_udos
old_class_udos = symbol_module._class_manager_udos
try:
    symbol_module._uf_udos = lambda part: [fake_symbols[0]]
    def denied_class_query(part, session):
        raise RuntimeError("permission denied")
    symbol_module._class_manager_udos = denied_class_query
    read_blocks, read_source, read_diagnostics = symbol_module.read_tt_symbols(
        fake_part, session=object())
    assert len(read_blocks) == 1 and read_source == "UF", (read_source, read_diagnostics)
    assert not read_diagnostics, read_diagnostics
finally:
    symbol_module._uf_udos = old_uf_udos
    symbol_module._class_manager_udos = old_class_udos

# Source selection: auto uses tt_symbol when nothing is selected; marked uses
# the explicit marker; selected notes and selected UDOs keep priority.
old_load = CT.load_libraries
old_find_marked = CT.find_marked
old_find_symbols = CT.find_tt_symbols
old_note_like = CT._note_like
old_is_symbol = CT._is_tt_symbol_object
fake_note = NoteForTest(["1 A"])
fake_t1 = {"ui_selection": lambda: ([], "empty"), "order_blocks": lambda values: values}
try:
    CT.load_libraries = lambda: (fake_t1, {})
    CT._note_like = lambda obj: isinstance(obj, NoteForTest)
    CT._is_tt_symbol_object = lambda obj: isinstance(obj, FakeSymbol)
    CT.find_marked = lambda part, marker: ([fake_note], "marked")
    CT.find_tt_symbols = lambda part, objects=None: (
        [symbol_module.TextBlock("1 A", fake_part)], "fake", [])
    found, source, _diagnostics = CT.find_annotations(fake_part, mode="auto")
    assert source.startswith("tt_symbol"), source
    fake_t1["ui_selection"] = lambda: ([fake_note], "selected")
    found, source, _diagnostics = CT.find_annotations(fake_part, mode="auto")
    assert found == [fake_note] and source.startswith("выделенные"), source
    fake_t1["ui_selection"] = lambda: ([], "empty")
    found, source, _diagnostics = CT.find_annotations(fake_part, mode="marked")
    assert found == [fake_note] and "маркером" in source, source
    found, source, _diagnostics = CT.find_annotations(fake_part, marker="", mode="marked")
    assert source.startswith("tt_symbol"), source
    fake_t1["ui_selection"] = lambda: ([fake_symbols[0]], "selected UDO")
    found, source, _diagnostics = CT.find_annotations(fake_part, mode="selected")
    assert source.startswith("выбранные tt_symbol"), source
finally:
    CT.load_libraries = old_load
    CT.find_marked = old_find_marked
    CT.find_tt_symbols = old_find_symbols
    CT._note_like = old_note_like
    CT._is_tt_symbol_object = old_is_symbol
print("16. tt_symbol extraction and source selection OK")

print("ВСЕ ТЕСТЫ ПРОВЕРКИ ТТ OK")
shutil.rmtree(TEST_TMP, ignore_errors=True)
