# -*- coding: utf-8 -*-
"""Read-only access to technical-requirement text stored in NX ``tt_symbol`` UDOs.

The original standalone script wrote a separate text file and used the class
manager.  In this NX build the class is not queryable by name, although its
objects are available through UF.  This module keeps the useful part only:
enumerate UDOs, read their strings, and expose them as note-like text blocks
for the checker.  It never writes a drawing or a text report.
"""

CLASS_NAME = "tt_symbol"
PLACEHOLDER = "<%TTSPS09>"
REPLACEMENT = "±"
_MAX_UDOS = 10000


class _Origin(object):
    """A harmless origin for note_x(); UDO enumeration order is preserved."""
    X = 0.0
    Y = 0.0
    Z = 0.0


class TextBlock(object):
    """Adapter accepted by ТТ_1.note_lines() and the existing block parser."""

    def __init__(self, text, part):
        self.text = text
        self.OwningPart = part
        self.AnnotationOrigin = _Origin()

    def GetText(self):
        return [self.text]


def _class_name(obj):
    try:
        value = getattr(obj, "ClassName", "")
        if callable(value):
            value = value()
        return str(value or "").strip().casefold()
    except Exception:
        return ""


def is_tt_symbol(obj):
    return _class_name(obj) == CLASS_NAME.casefold()


def _manager(part, session, name):
    for owner in (part, session):
        if owner is None:
            continue
        try:
            manager = getattr(owner, name)
            if manager is not None:
                return manager
        except Exception:
            pass
    return None


def _class_manager_udos(part, session):
    """Official class-manager path, used when the class is queryable."""
    import NXOpen.UserDefinedObjects  # noqa: F401  (load the NX binding)
    class_manager = _manager(part, session, "UserDefinedClassManager")
    if class_manager is None:
        raise RuntimeError("UserDefinedClassManager is unavailable")
    udo_class = class_manager.GetUserDefinedClassFromClassName(CLASS_NAME)
    if udo_class is None:
        return []
    object_manager = _manager(part, session, "UserDefinedObjectManager")
    if object_manager is None:
        raise RuntimeError("UserDefinedObjectManager is unavailable")
    return list(object_manager.GetUdosOfClass(udo_class))


def _uf_udos(part):
    """Enumerate UDOs without querying the class name.

    UF_user_defined_object_type is available in NX 1980/2000 and includes
    legacy UDOs for which UserDefinedClass is not exposed.
    """
    import NXOpen
    import NXOpen.UF
    object_type = getattr(NXOpen.UF.UFConstants, "UF_user_defined_object_type", None)
    if object_type is None:
        raise RuntimeError("UF_user_defined_object_type is unavailable")
    uf = NXOpen.UF.UFSession.GetUFSession()
    result = []
    cursor = 0
    for _ in range(_MAX_UDOS):
        cursor = uf.Obj.CycleTypedObjsInPart(part.Tag, object_type, cursor)
        if cursor in (None, 0):
            break
        obj = NXOpen.TaggedObjectManager.GetTaggedObject(cursor)
        if obj is not None:
            result.append(obj)
    else:
        raise RuntimeError("UDO cycle exceeded %d objects" % _MAX_UDOS)
    return result


def _object_key(obj):
    try:
        tag = getattr(obj, "Tag")
        if callable(tag):
            tag = tag()
        if tag not in (None, 0):
            return ("tag", str(tag))
    except Exception:
        pass
    return ("id", id(obj))


def blocks_from_udos(objects, part, diagnostics=None):
    """Convert tt_symbol objects to note-like blocks, preserving their text."""
    diagnostics = diagnostics if diagnostics is not None else []
    blocks, seen = [], set()
    for obj in objects or []:
        if not is_tt_symbol(obj):
            continue
        key = _object_key(obj)
        if key in seen:
            continue
        seen.add(key)
        try:
            values = obj.GetStrings()
        except Exception as exc:
            diagnostics.append("Не удалось прочитать tt_symbol (%r)" % (exc,))
            continue
        if isinstance(values, (str, bytes)):
            values = [values]
        else:
            try:
                values = list(values or [])
            except Exception:
                values = []
        for value in values:
            text = str(value).replace(PLACEHOLDER, REPLACEMENT)
            if text.strip():
                blocks.append(TextBlock(text, part))
    return blocks


def read_tt_symbols(part, session=None, diagnostics=None):
    """Return ``(blocks, source, diagnostics)`` without modifying the part.

    UF is tried first because it also works when NX forbids querying this UDO
    class by name.  The class manager is checked as a second source; duplicate
    native objects are removed by tag.
    """
    diagnostics = diagnostics if diagnostics is not None else []
    if session is None:
        try:
            import NXOpen
            session = NXOpen.Session.GetSession()
        except Exception as exc:
            diagnostics.append("NX session недоступна для tt_symbol: %r" % (exc,))
            return [], "NX session", diagnostics

    sources, errors = [], []
    for name, function in (("UF", lambda: _uf_udos(part)),
                           ("UserDefinedClassManager",
                            lambda: _class_manager_udos(part, session))):
        try:
            sources.append((name, function()))
        except Exception as exc:
            errors.append("%s: %r" % (name, exc))

    objects, seen = [], set()
    for _name, source_objects in sources:
        for obj in source_objects or []:
            key = _object_key(obj)
            if key not in seen:
                seen.add(key)
                objects.append(obj)
    blocks = blocks_from_udos(objects, part, diagnostics)
    source = " + ".join(name for name, _objects in sources) or "недоступен"
    if not blocks:
        # Permission errors are expected for this class in some NX sessions;
        # show them only when neither source produced requirements.
        diagnostics.extend(errors)
        diagnostics.append("Объектов tt_symbol с текстом не найдено")
    return blocks, source, diagnostics
