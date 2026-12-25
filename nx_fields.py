# -*- coding: utf-8 -*-
"""Разбор NX-полей аннотаций для HTML-отчёта.

NXOpen импортируется только внутри функций, поэтому модуль можно тестировать
без NX. Видимый текст ссылки — StringValue атрибута; title содержит имя детали
и ReferenceValue, если NX их отдал. Чертёж модуль не изменяет.
"""
import html
import os
import re
from pathlib import Path

FIELD_RE = re.compile(r"<(?:WID|WRef|W&ID)[^>]+>", re.IGNORECASE)
FIELD_PART_RE = re.compile(
    r"^(?:WID|WRef|W&ID)(?P<number>\d+)(?:\*(?P<index>\d+))?(?:@(?P<kind>.*))?$",
    re.IGNORECASE)
POSITION_TOKEN_RE = re.compile(
    r"(?P<position>(?<!\w)(?P<prefix>поз\.?\s*)(?P<numbers>\d+(?:\s*[,;]\s*\d+)*))",
    re.IGNORECASE)
TOKEN_RE = re.compile(FIELD_RE.pattern + "|" + POSITION_TOKEN_RE.pattern, re.IGNORECASE)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip()
    if isinstance(value, (list, tuple)):
        return " ".join(x for x in (_text(v) for v in value) if x)
    try:
        return str(value).strip()
    except Exception:
        return ""


def _items(value):
    if value is None:
        return []
    if isinstance(value, (str, bytes, dict)):
        return [value]
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_items(item))
        return out
    if type(value).__name__.endswith(("Array", "List")) or "[]" in type(value).__name__:
        try:
            return list(value)
        except Exception:
            pass
    if "AttributeInformation" in type(value).__name__:
        return [value]
    # Некоторые обёртки NX возвращают .NET array без имени Array/List.
    if (not hasattr(value, "GetUserAttributes") and
            hasattr(value, "__len__") and hasattr(value, "__getitem__")):
        try:
            return [value[i] for i in range(len(value))]
        except Exception:
            pass
    return [value]


def _member(obj, names, default=None):
    if obj is None:
        return default
    for name in names:
        try:
            value = getattr(obj, name)
        except Exception:
            continue
        if callable(value):
            try:
                value = value()
            except Exception:
                continue
        if value is not None:
            return value
    return default


def _integer(value, default=-1):
    try:
        return int(value)
    except Exception:
        return default


def _info(info):
    if isinstance(info, (str, bytes)):
        info = _parse_string_attribute(info) or {}
    if isinstance(info, dict):
        def get(*names):
            fallback = None
            for name in names:
                if name not in info:
                    continue
                value = info[name]
                if fallback is None:
                    fallback = value
                if value is not None and _text(value):
                    return value
            return fallback
    else:
        def get(*names):
            fallback = None
            for name in names:
                value = _member(info, (name,))
                if value is None:
                    continue
                if fallback is None:
                    fallback = value
                if _text(value):
                    return value
            return fallback
    return {
        "title": _text(get("Title", "title", "get_Title")),
        "alias": _text(get("TitleAlias", "Alias", "alias", "get_TitleAlias")),
        "string": _text(get("StringValue", "string", "Value", "value", "DisplayValue", "get_StringValue")),
        "reference": _text(get("ReferenceValue", "Reference", "reference", "get_ReferenceValue")),
        "index": _integer(get("ArrayElementIndex", "Index", "index", "get_ArrayElementIndex"), -1),
        "object": get("Object", "SelectedObject", "SelectedObjects", "Expression", "Unit"),
        "raw": info,
    }


def _parse_string_attribute(value):
    text = _text(value)
    if not text:
        return None
    for separator in (" = ", "=", ":\t", ": ", "\t"):
        if separator in text:
            title, string = text.split(separator, 1)
            title = title.strip()
            index = -1
            array_match = re.match(r"^(.*)\[(\d+)\]$", title)
            if array_match:
                title = array_match.group(1).strip()
                index = int(array_match.group(2))
            return {"title": title, "alias": "", "string": string.strip(),
                    "reference": "", "index": index, "object": None, "raw": value}
    return {"title": text, "alias": "", "string": "", "reference": "",
            "index": -1, "object": None, "raw": value}


def _read_attributes(obj):
    """Читает атрибуты и их строковые представления без изменения объекта."""
    result = []
    getter = getattr(obj, "GetUserAttributes", None)
    if getter is not None:
        raw = None
        for args in ((), (False,), (False, True)):
            try:
                raw = getter(*args)
                break
            except Exception:
                continue
        for item in _items(raw):
            normalized = _info(item)
            if (any(normalized.get(key) for key in
                    ("title", "alias", "string", "reference")) or
                    normalized.get("object") is not None or
                    normalized.get("index", -1) >= 0):
                result.append(normalized)
    getter = getattr(obj, "GetUserAttributesAsStrings", None)
    if getter is not None and not result:
        try:
            raw = getter()
        except Exception:
            raw = None
        for item in _items(raw):
            parsed = _parse_string_attribute(item)
            if parsed is not None:
                result.append(parsed)
    return result


def _parse_field(raw):
    inner = raw[1:-1] if len(raw) >= 2 else raw
    match = FIELD_PART_RE.match(inner)
    prefix_match = re.match(r"(?i)(WID|WRef|W&ID)", inner)
    prefix = prefix_match.group(1) if prefix_match else ""
    if match:
        number = match.group("number")
        index = int(match.group("index")) if match.group("index") is not None else None
        kind = match.group("kind") or ""
    else:
        number, index, kind = "", None, inner
    keys = []
    id_keys = []
    if number:
        id_keys.extend(("ID" + number, "WID" + number,
                        prefix + number, prefix + number + "*%s" % index,
                        "ID%s*%s" % (number, index), "WID%s*%s" % (number, index)))
    if prefix.lower() == "wref" and kind:
        keys.extend((kind, inner))
    keys.extend(id_keys)
    keys.extend((inner, kind))
    # Порядок важен: точные ID/WID имеют больший вес при выборе атрибута.
    return {"raw": raw, "inner": inner, "number": number, "index": index,
            "kind": kind, "keys": keys, "prefix": prefix}


def _match_score(info, field):
    title = (info.get("title", "") + " " + info.get("alias", "")).lower()
    reference = info.get("reference", "").lower()
    number = field["number"]
    score = 0
    is_wref = field.get("prefix", "").lower() == "wref"
    info_index = info.get("index", -1)
    if (field["index"] is not None and info_index >= 0 and
            info_index != field["index"]):
        return 0
    if number:
        for key in ("id" + number, "wid" + number,
                    (field.get("prefix", "") + number).lower()):
            if re.search(r"(?<![a-z0-9])%s(?!\d)" % re.escape(key), title):
                score += 20 if is_wref else 100
            if key in reference:
                score += 10 if is_wref else 40
    inner = field["inner"].lower()
    if inner and (inner in title or inner in reference):
        score += 80
    kind = field["kind"].lower()
    if kind and kind in title:
        score += 100 if is_wref else 10
    if score > 0 and field["index"] is not None and info.get("index") in (-1, field["index"]):
        score += 3
    return score


def _direct_values(note, field):
    """Запасной путь для сборок NX, где GetUserAttributes недоступен."""
    value, reference = "", ""
    for title in field["keys"]:
        if not title:
            continue
        for method, args in (
                ("GetPdmReferenceAttributeValue", (title,)),
                ("GetStringUserAttribute", (title, field["index"] if field["index"] is not None else -1)),
                ("GetStringAttribute", (title,)),
                ("GetReferenceAttribute", (title,))):
            function = getattr(note, method, None)
            if function is None:
                continue
            try:
                result = function(*args)
            except Exception:
                continue
            text = _text(result)
            if not text:
                continue
            if method == "GetReferenceAttribute":
                reference = reference or text
            else:
                value = value or text
    return value, reference


def _resolve_object(reference, context=None):
    if reference is None:
        return None
    if not isinstance(reference, str):
        return reference
    reference = reference.strip()
    if not reference:
        return None
    try:
        import NXOpen
    except Exception:
        NXOpen = None
    managers = []
    if context is not None:
        managers.append(context)
    if NXOpen is not None:
        try:
            managers.append(NXOpen.Utilities.NXObjectManager)
        except Exception:
            pass
        try:
            managers.append(NXOpen.NXObject)
        except Exception:
            pass
    arguments = [reference]
    if reference.isdigit():
        arguments.insert(0, int(reference))
    for manager in managers:
        for method_name in ("Get", "FindObject"):
            function = getattr(manager, method_name, None)
            if function is None:
                continue
            for argument in arguments:
                try:
                    obj = function(argument)
                except Exception:
                    continue
                if obj is not None:
                    return obj
    return None


def _object_name(obj, seen=None, depth=0):
    if obj is None or depth > 4:
        return ""
    if seen is None:
        seen = set()
    if id(obj) in seen:
        return ""
    seen.add(id(obj))

    # Сначала пользовательские атрибуты детали: DB_PART_NAME/NO/DESC дают
    # содержательное имя, а не техническое имя вхождения.
    try:
        attributes = _read_attributes(obj)
    except Exception:
        attributes = []
    # PDM-атрибуты могут быть доступны даже без GetUserAttributes().
    pdm_getter = getattr(obj, "GetPdmReferenceAttributeValue", None)
    if pdm_getter is not None:
        for title in ("DB_PART_NAME", "DB_PART_NO", "DB_PART_DESC"):
            try:
                value = _text(pdm_getter(title))
            except Exception:
                value = ""
            if value:
                attributes.append({"title": title, "alias": "", "string": value,
                                   "reference": "", "index": -1, "object": None})
    numbers, names, descriptions = [], [], []
    for info in attributes:
        title = info.get("title", "").lower()
        value = info.get("string", "")
        if not value:
            continue
        if title in ("db_part_no", "part no", "partnumber", "part number", "идентификатор"):
            numbers.append(value)
        elif title in ("db_part_name", "part name", "partname", "наименование"):
            names.append(value)
        elif title in ("db_part_desc", "description", "описание"):
            descriptions.append(value)
    if numbers and names:
        return "%s — %s" % (numbers[0], names[0])
    if names:
        return names[0]
    if descriptions:
        return descriptions[0]
    if numbers:
        return numbers[0]

    # У выноски/аннотации имя компонента может быть только в ReferenceValue
    # атрибута DB Component Instance, а не в DB_PART_NAME самой аннотации.
    for info in attributes:
        title = info.get("title", "").lower()
        if title not in ("db component instance", "ug geometry"):
            continue
        child = info.get("object")
        if child is None and info.get("reference"):
            child = _resolve_object(info.get("reference"), context=obj)
        if child is not None:
            name = _object_name(child, seen, depth + 1)
            if name:
                return name
        value = info.get("string", "")
        if value and value.lower() not in ("none", "null", "-"):
            return value

    for names_to_try in (
            ("DB_PART_NAME", "Part Name", "PartName", "Object Name", "Name",
             "Naimenovanie", "Наименование"),
            ("LeafPartName", "PartName", "ObjectName", "EntityName", "DisplayableName"),
            ("GetName", "AskName", "AskObjectName", "AskDisplayableName")):
        value = _text(_member(obj, names_to_try))
        if value:
            return value

    for relation in ("OwningComponent", "OwningPart", "Prototype"):
        try:
            child = _member(obj, (relation,))
        except Exception:
            child = None
        if child is not None and child is not obj:
            for child_object in _items(child):
                name = _object_name(child_object, seen, depth + 1)
                if name:
                    return name
    return ""


def _display_reference(reference):
    """Только числовое ReferenceValue можно использовать как запасное значение."""
    reference = _text(reference)
    if reference and re.fullmatch(r"[\d.,+\-± ]+", reference):
        return reference
    return ""


def _field_object(field, reference, context=None):
    """Пробует идентификаторы Drafting Note и ReferenceValue как journal identifier."""
    candidates = []
    if reference:
        candidates.append(reference)
    number = field.get("number", "")
    prefix = field.get("prefix", "")
    if number and prefix.lower() in ("wid", "w&id"):
        candidates.extend(("ID" + number, "WID" + number))
    elif number and prefix:
        candidates.append(prefix + number)
    candidates.append(field.get("inner", ""))
    for candidate in candidates:
        if not candidate:
            continue
        obj = _resolve_object(candidate, context=context)
        if obj is not None:
            return obj
    return None


def _source_object(note, field, reference):
    """Ищет объект-источник атрибута через GetUserAttributeSourceObjects()."""
    getter = getattr(note, "GetUserAttributeSourceObjects", None)
    if getter is None:
        return None, None
    try:
        objects = _items(getter())
    except Exception:
        return None, None
    candidates = []
    for obj in objects:
        if obj is note:
            continue
        try:
            attributes = _read_attributes(obj)
        except Exception:
            attributes = []
        for info in attributes:
            score = _match_score(info, field)
            if score > 0:
                candidates.append((score, obj, info))
    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        _score, obj, info = candidates[0]
        return obj, info
    # Если источник один и это не сама аннотация, он наиболее вероятен.
    others = [obj for obj in objects if obj is not note]
    if len(others) == 1:
        return others[0], None
    return None, None


def _generic_name(name):
    name = _text(name).lower()
    return (not name or name.startswith(("id", "wid", "wref")) or
            name in ("none", "null", "object", "note", "face", "edge", "body",
                     "point", "curve", "component"))


def _associated_object(note, field):
    """Однозначно связанные с аннотацией объекты без догадок по порядку."""
    objects = []
    for method_name in ("GetAssociatedObject", "GetSharedAssociatedObject"):
        getter = getattr(note, method_name, None)
        if getter is None:
            continue
        try:
            associated = getter()
        except Exception:
            continue
        for item in _items(associated):
            objects_getter = getattr(item, "GetObjects", None)
            if objects_getter is not None:
                try:
                    objects.extend(_items(objects_getter()))
                except Exception:
                    pass
            else:
                objects.extend(_items(item))
    unique = []
    seen = set()
    for obj in objects:
        if obj is None or id(obj) in seen:
            continue
        seen.add(id(obj))
        unique.append(obj)
    if not unique:
        return None, ""

    # Сначала ищем объект, идентификатор которого прямо назван в поле.
    keys = set()
    if field.get("number"):
        number = field["number"]
        prefix = field.get("prefix", "")
        keys.update(("ID" + number, "WID" + number, prefix + number))
    if field.get("raw"):
        keys.add(field["raw"])
    if field.get("inner"):
        keys.add(field["inner"])
    keys = {str(key).lower() for key in keys if key}
    for obj in unique:
        identifiers = []
        for name in ("JournalIdentifier", "Name", "ObjectName", "LeafPartName",
                     "PartName", "Tag"):
            value = _text(_member(obj, (name,)))
            if value:
                identifiers.append(value.lower())
        if any(any(key in identifier for key in keys) for identifier in identifiers):
            name = _object_name(obj)
            if name and not _generic_name(name):
                return obj, name
        try:
            attributes = _read_attributes(obj)
        except Exception:
            attributes = []
        if any(_match_score(info, field) > 0 for info in attributes):
            name = _object_name(obj)
            if name and not _generic_name(name):
                return obj, name

    names = {}
    for obj in unique:
        name = _object_name(obj)
        if name and not _generic_name(name):
            names[id(obj)] = name
    # Один связанный объект или несколько вхождений одной детали — однозначно.
    if names and (len(unique) == 1 or len(set(names.values())) == 1):
        obj = next(obj for obj in unique if id(obj) in names)
        return obj, names[id(obj)]
    return None, ""


def _reference_display_name(reference):
    reference = _text(reference)
    if not reference or re.fullmatch(r"[\d.,+\-± ]+", reference):
        return ""
    if reference.lower().endswith(".prt"):
        try:
            return Path(reference).stem
        except Exception:
            return ""
    if any(char in reference for char in "<>@\\"):
        return ""
    if re.search(r"[\u0400-\u04ff]", reference) or " " in reference:
        return reference
    return ""


def _resolve_field_legacy(note, raw, tt=None, attributes=None):
    """Возвращает {value, name, reference, raw, href} для одного NX-поля."""
    field = _parse_field(raw)
    if attributes is None:
        try:
            attributes = _read_attributes(note)
        except Exception:
            attributes = []
    candidates = []
    for info in attributes:
        score = _match_score(info, field)
        if score > 0:
            candidates.append((score, info))
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    best = candidates[0][1] if candidates else None
    value = best.get("string", "") if best else ""
    reference = best.get("reference", "") if best else ""
    obj = best.get("object") if best else None

    if not value or not reference:
        direct_value, direct_reference = _direct_values(note, field)
        value = value or direct_value
        reference = reference or direct_reference
    if not value:
        value = _display_reference(reference)
    if obj is None and reference:
        obj = _resolve_object(reference, context=note)
    if obj is None:
        obj = _field_object(field, reference, context=note)
    if isinstance(obj, str):
        obj_reference = obj
        obj = _resolve_object(obj_reference, context=note)
        if obj is None and not reference:
            reference = obj_reference
    if obj is None:
        source_obj, source_info = _source_object(note, field, reference)
        if source_obj is not None:
            obj = source_obj
            if source_info is not None:
                value = value or source_info.get("string", "")
                reference = reference or source_info.get("reference", "")
    if isinstance(obj, (list, tuple)):
        obj = obj[0] if obj else None
    name = _object_name(obj) if obj is not None else ""
    if not name or _generic_name(name):
        associated_obj, associated_name = _associated_object(note, field)
        if associated_name:
            obj = associated_obj
            name = associated_name
    if not name:
        name = _reference_display_name(reference)

    href = "#"
    if reference.lower().endswith(".prt") and os.path.isfile(reference):
        try:
            href = Path(os.path.abspath(reference)).as_uri()
        except Exception:
            pass
    return {"value": value or "—", "name": name, "reference": reference,
            "raw": raw, "href": href}


def _note_part(note, part=None):
    owner = _member(note, ("OwningPart",))
    if isinstance(owner, (list, tuple)):
        owner = owner[0] if owner else None
    if owner is not None:
        return owner
    if part is not None:
        return part
    try:
        import NXOpen
        return NXOpen.Session.GetSession().Parts.Work
    except Exception:
        return None


def _free_associative(assoc):
    if assoc is None:
        return
    for name in ("FreeResource", "Dispose"):
        function = getattr(assoc, name, None)
        if function is None:
            continue
        try:
            function()
            return
        except Exception:
            continue


def _new_associative(note, part=None):
    part = _note_part(note, part)
    if part is None:
        return None, None
    try:
        return part.Annotations.CreateAssociativeText(), part
    except Exception:
        return None, part


def _eval_associative(assoc, note, text):
    if assoc is None or not text:
        return ""
    try:
        result = assoc.GetEvaluatedText(note, text)
    except Exception:
        return ""
    result = _text(result)
    if not result or FIELD_RE.search(result):
        return ""
    return result


def _assoc_owner(assoc, raw):
    owner, title, part_found = None, "", False
    try:
        result = assoc.GetObjectAttribute(raw)
        if isinstance(result, (list, tuple)) and len(result) >= 3:
            if result[0] and result[1] is not None:
                owner = result[1]
                if isinstance(owner, (list, tuple)):
                    owner = owner[0] if owner else None
                title = _text(result[2])
    except Exception:
        pass
    try:
        result = assoc.GetPartAttribute(raw)
        if isinstance(result, (list, tuple)) and len(result) >= 2 and result[0]:
            part_found = True
            if not title:
                title = _text(result[1])
    except Exception:
        pass
    return owner, title, part_found


def _owner_attribute_value(assoc, note, owner, title, field):
    if owner is None or not title:
        return ""
    index = field["index"] if field["index"] is not None else -1
    for method, args in (
            ("GetStringUserAttribute", (title, index)),
            ("GetPdmReferenceAttributeValue", (title,)),
            ("GetStringAttribute", (title,))):
        function = getattr(owner, method, None)
        if function is None:
            continue
        try:
            result = function(*args)
        except Exception:
            continue
        text = _text(result)
        if text and not FIELD_RE.search(text) and text.lower() not in ("none", "null"):
            return text
    try:
        attributes = _read_attributes(owner)
    except Exception:
        attributes = []
    for info in attributes:
        if info.get("title", "").lower() != title.lower():
            continue
        if field["index"] is not None and info.get("index", -1) not in (-1, field["index"]):
            continue
        if info.get("string"):
            return info["string"]
    return ""


def _assoc_text_value(assoc, note, owner, part, part_found, attribute):
    if owner is not None:
        function = getattr(assoc, "GetObjectAttributeText", None)
        if function is None:
            return ""
        try:
            reference = function(owner, attribute)
        except Exception:
            return ""
    elif part_found and part is not None:
        function = getattr(assoc, "GetPartAttributeText", None)
        if function is None:
            return ""
        try:
            reference = function(attribute)
        except Exception:
            return ""
    else:
        return ""
    if not _text(reference) or _text(reference) == attribute:
        return ""
    return _eval_associative(assoc, note, reference)


def _assoc_name(assoc, note, owner, part, part_found, field, value):
    target = owner if owner is not None else (part if part_found else None)
    numbers, names, descriptions = [], [], []
    if target is not None:
        for attribute in ("DB_PART_NO", "DB_PART_NAME", "DB_PART_DESC"):
            item = _assoc_text_value(assoc, note, owner, part, part_found, attribute)
            if not item:
                continue
            if attribute == "DB_PART_NO":
                numbers.append(item)
            elif attribute == "DB_PART_NAME":
                names.append(item)
            else:
                descriptions.append(item)
    if numbers and names:
        return "%s — %s" % (numbers[0], names[0])
    if names:
        return names[0]
    if descriptions:
        return descriptions[0]
    if numbers:
        return numbers[0]

    if target is not None:
        fallback = _object_name(target)
        if fallback and not _generic_name(fallback):
            return fallback
        for relation in ("Prototype", "OwningComponent", "OwningPart"):
            child = _member(target, (relation,))
            for child_object in _items(child):
                if child_object is target:
                    continue
                fallback = _object_name(child_object)
                if fallback and not _generic_name(fallback):
                    return fallback

    # Для поля самого атрибута DB_PART_* вычисленное значение уже является
    # обозначеним детали; для CALLOUT это был бы только номер позиции.
    if (field["kind"].lower() in ("db_part_name", "db_part_no", "db_part_desc")
            and value and not _generic_name(value)):
        return value
    return ""


def _is_wid_callout(raw):
    field = _parse_field(raw)
    return (field.get("prefix", "").lower() in ("wid", "w&id") and
            field.get("kind", "").strip().lower() == "callout")


def _resolve_associative_field(note, raw, part=None, associative=None, value_only=False):
    own_associative = associative is None
    if own_associative:
        associative, part = _new_associative(note, part)
    else:
        part = _note_part(note, part)
    if associative is None or part is None:
        return {}
    try:
        field = _parse_field(raw)
        value = _eval_associative(associative, note, raw)
        if value_only and _is_wid_callout(raw):
            # GetObjectAttribute() is not valid for these WID CALLOUT fields in
            # NX1980 and can raise native severe errors.  The evaluated value is
            # sufficient here; the assembly CALLOUT index supplies the name.
            return {"value": value or "—", "name": "", "reference": "",
                    "raw": raw, "href": "#", "attribute_title": "CALLOUT",
                    "source": "associative"}
        owner, title, part_found = _assoc_owner(associative, raw)
        if not value and (owner is not None or part_found):
            target = owner if owner is not None else part
            value = _owner_attribute_value(associative, note, target, title, field)
        name = _assoc_name(associative, note, owner, part, part_found, field, value)
        return {"value": value or "—", "name": name, "reference": "",
                "raw": raw, "href": "#", "attribute_title": title,
                "source": "associative"}
    except Exception:
        return {}
    finally:
        if own_associative:
            _free_associative(associative)


def resolve_field(note, raw, tt=None, attributes=None, part=None, associative=None,
                  value_only=False):
    """Официальный AssociativeText как основной источник; legacy — запасной."""
    try:
        official = _resolve_associative_field(
            note, raw, part=part, associative=associative,
            value_only=value_only and _is_wid_callout(raw))
    except Exception:
        official = {}
    if value_only and official:
        return official
    if (official.get("value") not in ("", "—", None)
            and official.get("name")):
        return official
    try:
        legacy = _resolve_field_legacy(note, raw, tt=tt, attributes=attributes)
    except Exception:
        legacy = {"value": "—", "name": "", "reference": "", "raw": raw, "href": "#"}
    if not official:
        return legacy
    result = dict(legacy)
    if official.get("value") not in ("", "—", None):
        result["value"] = official["value"]
    if official.get("name"):
        result["name"] = official["name"]
        # Имя детали уже содержится в подсказке; служебный ReferenceValue
        # не нужен и может только запутать пользователя.
        result["reference"] = ""
    if official.get("value") not in ("", "—", None) or official.get("name"):
        result["source"] = official.get("source", "")
    return result


def build_map(notes, t1=None, tt=None, part=None, value_only_wid_callout=False):
    """Карта unique NX-полей -> данные для HTML. Ошибки одного поля не роняют отчёт."""
    result = {}
    for note in notes or []:
        try:
            if t1 is not None:
                lines = t1["note_lines"](note)
            else:
                lines = note.GetText()
            if isinstance(lines, (list, tuple)):
                text = "\n".join(_text(line) for line in lines)
            else:
                text = _text(lines)
        except Exception:
            continue
        raw_fields = FIELD_RE.findall(text)
        if not raw_fields:
            continue
        try:
            note_attributes = _read_attributes(note)
        except Exception:
            note_attributes = []
        for raw in raw_fields:
            old = result.get(raw)
            if (old and old.get("name") and
                    old.get("value") not in ("", "—")):
                continue
            try:
                info = resolve_field(note, raw, tt=tt, attributes=note_attributes, part=part,
                                     value_only=value_only_wid_callout and _is_wid_callout(raw))
            except Exception:
                info = {"value": "—", "name": "", "reference": "", "raw": raw, "href": "#"}
            replace = old is None
            if old is not None:
                replace = ((not old.get("name") and info.get("name")) or
                           (old.get("value") in ("", "—") and
                            info.get("value") not in ("", "—")))
            if replace:
                result[raw] = info
    return result


def _menu_button(name):
    """A compact context-menu trigger for a resolved part/position name."""
    if not name:
        return ""
    return (' <button type="button" class="position-menu-trigger" data-copy="%s" '
            'title="Действия с именем детали" aria-label="Действия с именем детали" '
            'aria-haspopup="menu" aria-expanded="false">⋮</button>') % html.escape(str(name), quote=True)


def _link(raw, info):
    value = info.get("value") or "—"
    name = info.get("name") or ""
    reference = info.get("reference") or ""
    ambiguity = info.get("ambiguity") or ""
    if ambiguity:
        title = "%s — имя детали не определено" % ambiguity
    elif name and reference and reference != name:
        title = "%s | %s" % (name, reference)
    elif name:
        title = name
    elif reference:
        title = "%s — имя детали не определено" % reference
    else:
        title = "Имя детали не определено"
    href = info.get("href") or "#"
    css_class = "nx-ref nx-ref-unknown" if (ambiguity or not name) else "nx-ref"
    link = ('<a href="%s" class="%s" title="%s" '
            'onclick="return false">%s</a>') % (
                html.escape(str(href), quote=True),
                css_class,
                html.escape(title, quote=True),
                html.escape(str(value), quote=True))
    return link + _menu_button(name)


def _plain_position(value, info):
    """Plain position: red when resolved, amber when its name is unknown."""
    ambiguity = info.get("ambiguity") or ""
    name = info.get("name") or ""
    if ambiguity:
        title = "%s — имя детали не определено" % ambiguity
    else:
        title = name or "Имя детали не определено"
    css_class = "nx-position-unknown" if (ambiguity or not name) else "nx-position-plain"
    position = '<span class="%s" title="%s">%s</span>' % (
        css_class,
        html.escape(str(title), quote=True),
        html.escape(str(value), quote=True))
    return position + _menu_button("" if ambiguity else name)


def _position_key(value):
    text = re.sub(r"\s+", "", _text(value))
    if re.fullmatch(r"\d+", text):
        return str(int(text))
    match = re.fullmatch(r"(\d+)[.,]0+", text)
    if match:
        return str(int(match.group(1)))
    return text.casefold()


def _position_info(index, value):
    entries = ((index or {}).get("parts") or {}).get(_position_key(value), [])
    unique = {}
    for entry in entries:
        key = re.sub(r"\s+", " ", _text(entry.get("tooltip"))).strip().casefold()
        unique[key] = entry
    if len(unique) == 1:
        entry = next(iter(unique.values()))
        return {"value": _text(value), "name": entry.get("tooltip", ""),
                "source": "assembly_callout", "assembly": index.get("assembly", ""),
                "callout": entry.get("callout", "")}
    if len(unique) > 1:
        return {"value": _text(value), "name": "",
                "ambiguity": "Несколько деталей с этим CALLOUT"}
    return {"value": _text(value), "name": ""}


POSITION_UNIT_WORDS = frozenset({
    "гц", "кгц", "мгц", "мм", "см", "м", "кг", "мом", "вт", "квт", "ва",
    "н*м", "нм", "мин", "минут", "минуты", "сек", "секунд", "час", "часов",
    "мл", "м/с", "м/с²", "ом", "моом", "ком", "hz", "mm", "cm", "kg",
    "min", "h", "s", "v", "a", "ω",
})


def _is_measurement(match, number):
    """Check the unit belonging to one number in a position token.

    ``numbers`` may contain several values (``1, 4; 30 Гц``).  Only the last
    number can own the unit following the whole token; earlier numbers are
    positions in the list.  Single-letter ``с`` is also the Russian preposition
    in phrases such as ``5 с шагом``.
    """
    numbers = match.group("numbers")
    if number.end() < len(numbers):
        return False
    tail = getattr(match, "string", "")[match.end():]
    if re.match(r"^\s*[.)]\s*\d", tail):
        return True
    found = re.match(r"^\s*([A-Za-zА-Яа-яЁё0-9*/²·]+)", tail)
    if not found:
        return False
    word = found.group(1).lower().rstrip(".,;:")
    if word == "с":
        return not re.match(r"^\s*с\s+\w", tail, re.IGNORECASE)
    return word in POSITION_UNIT_WORDS


def _render_position(match, position_index):
    """Render plain positions as red/amber non-links, preserving measurements."""
    out = [html.escape(match.group("prefix"), quote=False)]
    numbers = match.group("numbers")
    position = 0
    for number in re.finditer(r"\d+", numbers):
        out.append(html.escape(numbers[position:number.start()], quote=False))
        value = number.group(0)
        if _is_measurement(match, number):
            out.append(html.escape(value, quote=False))
        else:
            info = _position_info(position_index, value) if position_index else None
            if info is None:
                info = {"name": "", "ambiguity": ""}
            out.append(_plain_position(value, info))
        position = number.end()
    out.append(html.escape(numbers[position:], quote=False))
    return "".join(out)


def render_text(value, field_map=None, position_index=None):
    """Escape text; render NX fields as links and plain positions as red non-links."""
    text = _text(value)
    field_map = field_map or {}
    out, position = [], 0
    for match in TOKEN_RE.finditer(text):
        out.append(html.escape(text[position:match.start()], quote=False))
        raw = match.group(0)
        if match.group("position") is not None:
            out.append(_render_position(match, position_index))
        else:
            info = field_map.get(raw) or {"value": "—", "name": "", "reference": "", "href": "#"}
            out.append(_link(raw, info))
        position = match.end()
    out.append(html.escape(text[position:], quote=False))
    return "".join(out).replace("\n", "<br>")
