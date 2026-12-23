# -*- coding: utf-8 -*-
"""Read-only assembly/CALLOUT index for the TT checker.

The drawing is the context, not the source of the position names.  NX can expose
an occurrence in a drawing while its parent prototype is not loaded; therefore
this module first looks for an already loaded assembly and, if necessary, looks
for a candidate .prt by the occurrence's native journal identifier.  A candidate
is accepted only after NX has opened it and its DB_PART_* identity matches.

No drawing object is modified.  NXOpen is imported lazily so the index and HTML
helpers can be tested without NX.
"""
import os
import re
import tempfile
import time
import unicodedata
from pathlib import Path


KNOWN_TITLES = (
    "CALLOUT", "DB_PART_NO", "DB_PART_NAME", "DB_PART_DESC",
    "ОБОЗНАЧЕНИЕ", "НАИМЕНОВАНИЕ", "TC_DESIGNATION", "TC_NAME",
    "DB_PART_TYPE", "DB_PART_MFKID",
)
DRAWING_3D_TITLE = "ОБОЗНАЧЕНИЕ 3D"
REVISION_TITLES = ("DB_PART_REV", "НОМЕР ИЗМЕНЕНИЯ 3D", "НОМЕР ИЗМЕНЕНИЯ")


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
        return list(value)
    try:
        return list(value)
    except Exception:
        pass
    try:
        return [value[i] for i in range(len(value))]
    except Exception:
        return [value]


def _get(obj, *names):
    if obj is None:
        return None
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
    return None


def _call(obj, name, *args):
    try:
        return getattr(obj, name)(*args)
    except Exception:
        return None


def _info(item):
    if isinstance(item, dict):
        def get(*names):
            for name in names:
                if name in item and item[name] is not None:
                    return item[name]
            return None
    else:
        def get(*names):
            return _get(item, *names)
    return {
        "title": _text(get("Title", "title", "get_Title")),
        "alias": _text(get("TitleAlias", "Alias", "alias")),
        "string": _text(get("StringValue", "string", "Value", "value")),
        "reference": _text(get("ReferenceValue", "Reference", "reference")),
        "index": _integer(get("ArrayElementIndex", "Index", "index"), -1),
        "raw": item,
    }


def _integer(value, default=-1):
    try:
        return int(value)
    except Exception:
        return default


def _read_attributes(obj, instance=True):
    """Return normalized attributes, preferring occurrence/instance values."""
    result = []

    def add(info):
        title = _text(info.get("title"))
        value = _text(info.get("string")) or _text(info.get("reference"))
        if not title and not value:
            return
        key = (title.casefold(), _integer(info.get("index"), -1))
        for old_index, old in enumerate(result):
            old_key = (_text(old.get("title")).casefold(),
                       _integer(old.get("index"), -1))
            if old_key == key:
                old_value = _text(old.get("string")) or _text(old.get("reference"))
                new_value = _text(info.get("string")) or _text(info.get("reference"))
                if not old_value and new_value:
                    result[old_index] = info
                return
        result.append(info)

    methods = []
    if instance:
        methods.append(("GetInstanceUserAttributes", ()))
    methods.extend((("GetUserAttributes", ()), ("GetUserAttributes", (False,))))
    for name, args in methods:
        raw = _call(obj, name, *args)
        for item in _items(raw):
            add(_info(item))

    # Direct getters are important for components whose attribute collection is
    # only partially available.  They are fallbacks, not a replacement for the
    # structured attributes above.
    for title in KNOWN_TITLES:
        if any(_text(x.get("title")).casefold() == title.casefold() and
               (_text(x.get("string")) or _text(x.get("reference")))
               for x in result):
            continue
        methods_to_try = []
        if instance:
            methods_to_try.append(("GetInstanceStringUserAttribute", (title, -1)))
        methods_to_try.extend((
            ("GetStringUserAttribute", (title, -1)),
            ("GetStringAttribute", (title,)),
            ("GetPdmReferenceAttributeValue", (title,)),
        ))
        for name, args in methods_to_try:
            value = _text(_call(obj, name, *args))
            if value:
                add({"title": title, "alias": "", "string": value,
                     "reference": "", "index": -1, "raw": None})
                break
    return result


def _attr(attributes, titles):
    for title in titles:
        for info in attributes or []:
            if _text(info.get("title")).casefold() == title.casefold():
                value = _text(info.get("string")) or _text(info.get("reference"))
                if value:
                    return value
    return ""


def _identity(obj, attributes=None, include_revision=False):
    attributes = _read_attributes(obj, instance=True) if attributes is None else attributes
    result = {
        "number": _attr(attributes, ("DB_PART_NO", "Part No", "PartNumber")),
        "name": _attr(attributes, ("DB_PART_NAME", "TC_NAME", "НАИМЕНОВАНИЕ", "Part Name")),
        "designation": _attr(attributes, ("ОБОЗНАЧЕНИЕ", "TC_DESIGNATION")),
        "description": _attr(attributes, ("DB_PART_DESC", "Description")),
        "type": _attr(attributes, ("DB_PART_TYPE",)),
        "journal": _text(_get(obj, "JournalIdentifier")),
        "display": _text(_get(obj, "DisplayName")),
        "name_property": _text(_get(obj, "Name")),
    }
    if include_revision:
        result["revision"] = part_revision(obj)
    return result


def _part_path(part):
    return _text(_get(part, "FullPath"))


def _string_attribute(obj, title):
    value = _text(_call(obj, "GetStringAttribute", title))
    if not value:
        value = _text(_call(obj, "GetStringUserAttribute", title, -1))
    return value


def drawing_3d_designation(part):
    """Read the drawing's 3D designation through the official part API."""
    return _string_attribute(part, DRAWING_3D_TITLE)


def part_revision(part):
    """Read revision from the attributes exposed by the current NX part."""
    for title in REVISION_TITLES:
        value = _string_attribute(part, title)
        if value:
            return value
    return ""


def _same_path(a, b):
    a, b = _text(a), _text(b)
    if not a or not b:
        return False
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except Exception:
        return a.casefold() == b.casefold()


def _norm(value):
    return re.sub(r"\s+", " ", _text(value)).strip().casefold()


def _norm_designation(value):
    """Normalize a drawing/assembly designation for identity matching only.

    Whitespace and the document suffixes СБ/МЭ are not part of the assembly
    identity.  A revision following such a suffix is removed as well, but the
    numeric part of the designation itself is preserved.
    """
    text = unicodedata.normalize("NFKC", _text(value))
    text = re.sub(r"\s+", "", text).casefold()
    for _ in range(3):
        updated = re.sub(r"(?:сб|мэ)(?:[/._-]\d+)?$", "", text)
        if updated == text:
            break
        text = updated
    return text


def _norm_revision(value):
    text = re.sub(r"\s+", "", _text(value)).strip()
    if not text or text in ("—", "-"):
        return ""
    text = re.sub(r"^(?:rev|рев)[.\s_-]*", "", text, flags=re.IGNORECASE)
    if text.isdigit():
        return str(int(text))
    return text.casefold()


def _revision_matches(candidate, reference, require_revision=False):
    candidate = _norm_revision(candidate)
    reference = _norm_revision(reference)
    if not reference:
        return True
    if candidate and candidate != reference:
        return False
    return not (require_revision and not candidate)


def _reference_occurrence(occurrences, designation):
    """Find the occurrence that references the requested assembly designation."""
    for item in occurrences:
        if _norm_designation(item.get("number")) == _norm_designation(designation):
            return item
    return None


def _primary_identity(drawing_identity, occurrences, direct_designation):
    """Build primary identity using the referenced occurrence, not drawing revision."""
    if not direct_designation:
        return None
    reference = _reference_occurrence(occurrences, direct_designation)
    return {"number": direct_designation,
            "name": (reference or {}).get("name") or drawing_identity.get("name") or "",
            "revision": (reference or {}).get("revision") or ""}


def _position_key(value):
    text = re.sub(r"\s+", "", _text(value))
    if re.fullmatch(r"\d+", text):
        return str(int(text))
    match = re.fullmatch(r"(\d+)[.,]0+", text)
    if match:
        return str(int(match.group(1)))
    return text.casefold()


def _root(part):
    assembly = _get(part, "ComponentAssembly")
    return _get(assembly, "RootComponent")


def _walk_components(root, limit=10000):
    if root is None:
        return
    stack = [(root, 0)]
    seen = set()
    count = 0
    while stack and count < limit:
        obj, depth = stack.pop()
        count += 1
        tag = _text(_get(obj, "Tag"))
        journal = _text(_get(obj, "JournalIdentifier"))
        key = (tag, journal) if tag or journal else ("id", id(obj))
        if key in seen:
            continue
        seen.add(key)
        yield obj
        if depth >= 40:
            continue
        children = _items(_call(obj, "GetChildren"))
        for child in reversed(children):
            if child is not None:
                stack.append((child, depth + 1))


def _unique_values(values):
    result, seen = [], set()
    for value in values:
        value = _text(value)
        key = _norm(value)
        if value and key and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _callout_entries(components):
    """Read CALLOUT attributes from one assembly level."""
    entries = []
    for component in components:
        attributes = _read_attributes(component, instance=True)
        callout = _attr(attributes, ("CALLOUT",))
        if not callout:
            continue
        number = _attr(attributes, ("DB_PART_NO", "Part No", "PartNumber"))
        local = _attr(attributes, ("ОБОЗНАЧЕНИЕ", "TC_DESIGNATION"))
        name = _attr(attributes, ("DB_PART_NAME", "TC_NAME", "НАИМЕНОВАНИЕ", "Part Name"))
        description = _attr(attributes, ("DB_PART_DESC", "Description"))
        # DB_PART_NO is the usual designation.  Localized ОБОЗНАЧЕНИЕ and the
        # name are also retained when they add information; duplicate values
        # are removed without changing the drawing text.
        tooltip_values = _unique_values((number, local, name))
        if not tooltip_values and description:
            tooltip_values = _unique_values((description,))
        if not tooltip_values:
            continue
        entries.append({
            "callout": _text(callout),
            "designation": number or local or description,
            "name": name,
            "tooltip": " — ".join(tooltip_values),
        })
    return entries


def build_callout_index(assembly, diagnostics=None):
    """Build {normalized position: [part attributes]} from an assembly part.

    Only top-level components of the selected assembly are indexed.
    Nested descendants are intentionally not loaded or included: drawing
    positions belong to the assembly's top level.
    """
    diagnostics = diagnostics if diagnostics is not None else []
    root = _root(assembly)
    if root is None:
        diagnostics.append("У assembly нет ComponentAssembly.RootComponent")
        return {"assembly": _part_path(assembly), "parts": {}, "entries": [],
                "diagnostics": diagnostics}
    direct = [component for component in _items(_call(root, "GetChildren"))
              if component is not None]
    entries = _callout_entries(direct)
    parts = {}
    for entry in entries:
        parts.setdefault(_position_key(entry["callout"]), []).append(entry)
    return {"assembly": _part_path(assembly), "parts": parts, "entries": entries,
            "diagnostics": diagnostics}


def lookup_callout(index, value):
    """Return (entry, status): ok, missing or ambiguous."""
    if not index:
        return None, "missing"
    entries = (index.get("parts") or {}).get(_position_key(value), [])
    unique = {}
    for entry in entries:
        unique[_norm(entry.get("tooltip"))] = entry
    if len(unique) == 1:
        return next(iter(unique.values())), "ok"
    if len(unique) > 1:
        return None, "ambiguous"
    return None, "missing"


def apply_callout_index(field_map, index):
    """Add assembly names to evaluated CALLOUT fields without changing values."""
    if not index or not field_map:
        return field_map
    result = {}
    for raw, old in (field_map or {}).items():
        info = dict(old or {})
        match = re.match(r"^<(?:WID|WRef|W&ID)\d+(?:\*\d+)?@([^>]+)>$",
                         _text(raw), re.IGNORECASE)
        if match and match.group(1).strip().casefold() == "callout":
            value = info.get("value")
            if value not in (None, "", "—"):
                entry, status = lookup_callout(index, value)
                if status == "ok":
                    info["name"] = entry.get("tooltip", "")
                    info["source"] = "assembly_callout"
                    info["assembly"] = index.get("assembly", "")
                    info["callout"] = entry.get("callout", "")
                elif status == "ambiguous":
                    info["ambiguity"] = "Несколько деталей с этим CALLOUT; имя не выбрано"
        result[raw] = info
    return result


def position_info(index, value):
    """Data for a plain-text position after 'поз.'; never invents a name."""
    entry, status = lookup_callout(index, value)
    if status == "ok":
        return {"value": _text(value), "name": entry.get("tooltip", ""),
                "source": "assembly_callout", "assembly": index.get("assembly", ""),
                "callout": entry.get("callout", "")}
    if status == "ambiguous":
        return {"value": _text(value), "name": "",
                "ambiguity": "Несколько деталей с этим CALLOUT"}
    return {"value": _text(value), "name": ""}


def drawing_occurrences(part):
    """Read top-level occurrence identities used to locate the parent assembly."""
    root = _root(part)
    if root is None:
        return []
    result = []
    for component in _items(_call(root, "GetChildren")):
        if component is None:
            continue
        identity = _identity(component, include_revision=True)
        identity["tag"] = _text(_get(component, "Tag"))
        result.append(identity)
    return result


def _prefer_assembly_occurrences(occurrences):
    typed = [item for item in occurrences
             if "ASSY" in _text(item.get("type")).upper()]
    return typed or occurrences


def _matches_occurrence(candidate, occurrences, require_revision=False):
    candidate_number = _norm_designation(candidate.get("number"))
    candidate_name = _norm(candidate.get("name"))
    candidate_revision = candidate.get("revision")
    for occurrence in occurrences:
        number = _norm_designation(occurrence.get("number"))
        name = _norm(occurrence.get("name"))
        number_match = bool(number and candidate_number and number == candidate_number)
        name_match = bool(not number and name and candidate_name and name == candidate_name)
        if (number_match or name_match) and _revision_matches(
                candidate_revision, occurrence.get("revision"), require_revision):
            return True
    return False


def _matches_identity(candidate, occurrences, primary=None, require_revision=False):
    """Match occurrence identity, optionally preferring document 3D designation."""
    if not primary or not primary.get("number"):
        return _matches_occurrence(candidate, occurrences, require_revision)
    candidate_number = _norm_designation(candidate.get("number"))
    if not candidate_number or candidate_number != _norm_designation(primary["number"]):
        return False
    candidate_name = _norm(candidate.get("name"))
    primary_name = _norm(primary.get("name"))
    # If both names are known, a different name is not a safe match.
    if primary_name and candidate_name and candidate_name != primary_name:
        return False
    return _revision_matches(candidate.get("revision"), primary.get("revision"),
                             require_revision)


def _is_document(identity):
    kind = _text(identity.get("type")).upper()
    return "DOC" in kind or "DRAW" in kind


def _is_assembly(candidate, identity, index):
    kind = _text(identity.get("type")).upper()
    if _is_document(identity):
        return False
    if "ASSY" in kind:
        return True
    # Some native parts do not expose DB_PART_TYPE.  A component tree with
    # CALLOUT attributes is positive evidence, but an empty tree is not enough.
    return bool(index.get("entries"))


def _loaded_parts(session):
    try:
        return list(session.Parts)
    except Exception:
        return []


def _enable_ngc_components(diagnostics=None):
    """Enable NGC components before NX reads an assembly component tree.

    NX reads UGII_ALLOW_NGC_IN_UGOPEN while building/traversing that tree.
    Setting it after an earlier GetChildren() call does not rebuild an already
    cached tree; the caller must then reopen the assembly or restart NX.
    """
    try:
        old = os.environ.get("UGII_ALLOW_NGC_IN_UGOPEN")
        os.environ["UGII_ALLOW_NGC_IN_UGOPEN"] = "YES"
    except Exception as exc:
        if diagnostics is not None:
            diagnostics.append("Не удалось включить NGC для CALLOUT: %r" % (exc,))
        return False
    if diagnostics is not None and old != "YES":
        diagnostics.append("UGII_ALLOW_NGC_IN_UGOPEN=YES: NGC включены для чтения component tree")
    return True


def _nx_load_defaults():
    """Return NX options that avoid loading component parts and parents."""
    import NXOpen
    components = getattr(NXOpen.LoadOptions.LoadComponents, "NotSet", None)
    if components is None:
        components = getattr(NXOpen.LoadOptions.LoadComponents, "LastSet", None)
    if components is None:
        components = getattr(NXOpen.LoadOptions.LoadComponents, "All", None)
    parent = getattr(NXOpen.LoadOptions.Parent, "Partial", None)
    if parent is None:
        parent = getattr(NXOpen.LoadOptions.Parent, "All", None)
    return components, parent


def _ensure_full_load(session, part, diagnostics=None, include_children=False):
    """Fully load only the selected part, optionally without its children.

    The default is deliberately top-level-only: no recursive component load and
    no recursive parent load.  Mock and older NX APIs without LoadOptions retain
    the previous best-effort behavior.
    """
    diagnostics = diagnostics if diagnostics is not None else []
    try:
        parts = session.Parts
        options = parts.LoadOptions
    except Exception:
        return True
    if options is None:
        return True
    old_partial = _get(options, "UsePartialLoading")
    old_components = _get(options, "ComponentsToLoad")
    old_interpart = _call(options, "GetInterpartData")
    try:
        options.UsePartialLoading = False
        try:
            components, parent = _nx_load_defaults()
            if components is not None:
                options.ComponentsToLoad = components
            if parent is not None:
                options.SetInterpartData(True, parent)
        except Exception:
            pass
        ensure = getattr(parts, "EnsurePartsLoadedFully", None)
        if ensure is not None:
            ensure([part], include_children)
        return True
    except Exception as e:
        diagnostics.append("Полная загрузка assembly не удалась: %s (%r)" %
                           (_part_path(part), e))
        return False
    finally:
        try:
            options.UsePartialLoading = old_partial
        except Exception:
            pass
        try:
            options.ComponentsToLoad = old_components
        except Exception:
            pass
        try:
            if old_interpart:
                options.SetInterpartData(old_interpart[0], old_interpart[1])
        except Exception:
            pass


def _open_part(session, path, loaded=None):
    for part in loaded or []:
        if _same_path(_part_path(part), path):
            return part
    opened = _call(session.Parts, "Open", path)
    values = _items(opened)
    return values[0] if values else None


def _tokens(occurrence):
    """Native ASCII/UTF-8 tokens used only to locate candidate files."""
    values = []
    journal = _text(occurrence.get("journal"))
    match = re.search(r"PH=([A-Za-z0-9_]+)", journal)
    if match:
        values.extend(("PH=" + match.group(1), match.group(1)))
    for key in ("display", "name_property", "journal", "number", "name", "designation"):
        value = _text(occurrence.get(key))
        if value and len(value) >= 4:
            values.append(value)
    result, seen = [], set()
    for value in values:
        for encoded in (value.encode("utf-8", errors="ignore"),
                        value.encode("utf-16le", errors="ignore")):
            if len(encoded) >= 4 and encoded not in seen:
                seen.add(encoded)
                result.append(encoded)
    return result


def _designation_key(number):
    digits = re.findall(r"\d+", _text(number))
    if len(digits) >= 4:
        digits = digits[:-1]       # revision is often a separate filename suffix
    return "_".join(digits).casefold() if digits else ""


def _roots(part, config, slow=False):
    roots = []
    if not slow:
        roots.append(os.path.join(tempfile.gettempdir(), "TcNavigatorTDV"))
    try:
        roots.append(os.path.dirname(_part_path(part)))
    except Exception:
        pass
    if not slow:
        for key in ("assembly_search_dirs",):
            for directory in config.get(key) or []:
                roots.append(_text(directory))
        try:
            import NXOpen
            options = NXOpen.Session.GetSession().Parts.LoadOptions
            directories, _flags = _call(options, "GetSearchDirectories") or ([], [])
            roots.extend(_text(x) for x in _items(directories))
        except Exception:
            pass
    else:
        roots.append(str(Path.home()))
    result, seen = [], set()
    for root in roots:
        root = _text(root)
        if not root or not os.path.isdir(root):
            continue
        key = os.path.normcase(os.path.abspath(root))
        if key not in seen:
            seen.add(key)
            result.append(root)
    return result


def _scan_root(root, tokens, deadline, max_files, max_bytes):
    """Find .prt files containing a native token; read-only, bounded scan."""
    matches, count, truncated = [], 0, False
    longest = max([len(x) for x in tokens] or [1])
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__", "node_modules"))
        for filename in sorted(filenames):
            if not filename.lower().endswith(".prt"):
                continue
            if count >= max_files or time.monotonic() > deadline:
                truncated = True
                return matches, truncated
            count += 1
            path = os.path.join(directory, filename)
            try:
                remaining = max_bytes
                overlap = b""
                found = False
                with open(path, "rb") as stream:
                    while remaining > 0:
                        chunk = stream.read(min(1024 * 1024, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        data = overlap + chunk
                        if any(token in data for token in tokens):
                            found = True
                            break
                        overlap = data[-(longest - 1):] if longest > 1 else b""
                if found:
                    matches.append(path)
            except Exception:
                continue
    return matches, truncated


def _rank_paths(paths, part, occurrences):
    drawing_dir = os.path.dirname(_part_path(part)).casefold()
    key = _designation_key(occurrences[0].get("number")) if occurrences else ""

    def rank(path):
        low = path.casefold()
        score = 0
        if "tcnavigatortdv" in low:
            score -= 4
        if key and key in os.path.basename(low):
            score -= 3
        if os.path.dirname(low) == drawing_dir:
            score += 1
        return score, low
    return sorted(paths, key=rank)


def _index_signature(identity, index):
    return (_norm_designation(identity.get("number")), _norm(identity.get("name")),
            tuple(sorted((_position_key(x.get("callout")), _norm(x.get("tooltip")))
                         for x in index.get("entries", []))))


def _record(candidate, index, identity=None):
    identity = identity or _identity(candidate)
    return {"part": candidate, "path": _part_path(candidate), "identity": identity,
            "index": index, "signature": _index_signature(identity, index)}


def _add_record(records, record):
    if all(old["signature"] != record["signature"] for old in records):
        records.append(record)


def _candidate_label(record):
    identity = record["identity"]
    designation = identity.get("number") or identity.get("designation") or ""
    name = identity.get("name") or ""
    return "%s | %s%s | позиций: %d" % (
        record["path"], designation, (" — " + name if name else ""),
        len((record["index"].get("entries") or [])))


def _public_candidates(records):
    result = []
    for record in records:
        identity = record["identity"]
        result.append({"path": record["path"],
                       "designation": identity.get("number") or identity.get("designation") or "",
                       "name": identity.get("name") or "",
                       "positions": len(record["index"].get("entries") or [])})
    return result


def _choose_record(chosen, records):
    if isinstance(chosen, int) and not isinstance(chosen, bool):
        return records[chosen] if 0 <= chosen < len(records) else None
    if isinstance(chosen, dict):
        if "part" in chosen:
            for record in records:
                if record is chosen or (chosen.get("path") and
                                        _same_path(chosen.get("path"), record["path"])):
                    return record
        for record in records:
            if record["index"] is chosen:
                return record
    for record in records:
        if chosen is record["part"]:
            return record
        if isinstance(chosen, str) and _same_path(chosen, record["path"]):
            return record
    return None


def _finish_records(records, selector, diagnostics, session=None, primary=None, occurrences=None):
    if not records:
        return _empty_index(diagnostics)

    def prepare(record):
        if session is None:
            return record["index"]
        if not _ensure_full_load(session, record["part"], diagnostics,
                                 include_children=False):
            return None
        with_revision = bool((primary and primary.get("number")) or
                             any(_norm_revision(item.get("revision"))
                                 for item in occurrences or []))
        identity = _identity(record["part"], include_revision=with_revision)
        if not _matches_identity(identity, occurrences or [], primary,
                                 require_revision=True):
            diagnostics.append("Selected assembly failed identity/revision verification: %s" %
                               record["path"])
            return None
        index = build_callout_index(record["part"], diagnostics)
        if not index.get("entries"):
            diagnostics.append("Selected assembly has no top-level CALLOUT: %s" %
                               record["path"])
            return None
        record["identity"] = identity
        record["index"] = index
        record["signature"] = _index_signature(identity, index)
        return index

    if len(records) == 1:
        result = prepare(records[0])
        if result is None:
            result = _empty_index(diagnostics)
            result["status"] = "load_failed"
        else:
            result["diagnostics"] = diagnostics
            result["selection"] = "automatic"
        return result
    diagnostics.append("Найдено несколько assembly: " +
                       " | ".join(_candidate_label(record) for record in records))
    result = _empty_index(diagnostics)
    result["candidates"] = _public_candidates(records)
    result["status"] = "multiple"
    if selector is None:
        diagnostics.append("Несколько assembly: автоматический выбор отключён, нужен выбор пользователя")
        result["diagnostics"] = diagnostics
        return result
    try:
        chosen = selector(records)
    except Exception as exc:
        diagnostics.append("Диалог выбора assembly: %r" % (exc,))
        chosen = None
    record = _choose_record(chosen, records) if chosen is not None else None
    if record is None:
        diagnostics.append("Выбор assembly отменён или недоступен; позиции не назначены")
        result["status"] = "cancelled"
        result["diagnostics"] = diagnostics
        return result
    selected = prepare(record)
    if selected is None:
        result["status"] = "load_failed"
        result["diagnostics"] = diagnostics
        return result
    selected["diagnostics"] = diagnostics
    selected["selection"] = "user"
    return selected


def _verify_paths(paths, part, occurrences, session, loaded, diagnostics, limit=12, primary=None):
    """Open native-token candidates and return all distinct valid records."""
    records, signatures = [], set()
    drawing_path = _part_path(part)
    with_revision = bool((primary and primary.get("number")) or
                         any(_norm_revision(item.get("revision")) for item in occurrences))
    for path in _rank_paths(paths, part, occurrences)[:limit]:
        if _same_path(path, drawing_path):
            continue
        candidate = _open_part(session, path, loaded)
        if candidate is None:
            diagnostics.append("Не удалось открыть candidate: %s" % path)
            continue
        identity = _identity(candidate, include_revision=with_revision)
        if not _matches_identity(identity, occurrences, primary):
            continue
        if _is_document(identity):
            continue
        index = build_callout_index(candidate, diagnostics)
        if not _is_assembly(candidate, identity, index):
            continue
        if not index.get("entries") and "ASSY" not in _text(identity.get("type")).upper():
            continue
        signature = _index_signature(identity, index)
        if signature in signatures:
            continue
        signatures.add(signature)
        records.append(_record(candidate, index, identity))
    return records


def _empty_index(diagnostics):
    return {"assembly": "", "parts": {}, "entries": [], "diagnostics": diagnostics}


def discover_assembly(part, log=None, config=None, selector=None):
    """Find assembly candidates and return one CALLOUT index.

    One valid assembly is selected automatically.  If several remain, selector
    is called with candidate records and must return the record/part/path chosen
    by the user.  Without a selector, a multiple result is returned for the UI.
    """
    config = config or {}
    diagnostics = []
    index = _empty_index(diagnostics)
    if not config.get("assembly_enabled", True):
        diagnostics.append("Поиск assembly отключен в конфигурации")
        return index
    _enable_ngc_components(diagnostics)
    try:
        import NXOpen
        session = NXOpen.Session.GetSession()
    except Exception as exc:
        diagnostics.append("NX session недоступна: %r" % (exc,))
        return index
    occurrences = _prefer_assembly_occurrences(drawing_occurrences(part))
    drawing_identity = _identity(part)
    primary = None
    direct_designation = drawing_3d_designation(part)
    if direct_designation:
        primary = _primary_identity(drawing_identity, occurrences, direct_designation)
        diagnostics.append("ОБОЗНАЧЕНИЕ 3D документа: %s" % direct_designation)
        if primary["revision"]:
            diagnostics.append("Ревизия referenced assembly (occurrence DB_PART_REV): %s" % primary["revision"])
        else:
            diagnostics.append("Ревизия referenced assembly не указана в occurrence")
    if drawing_identity.get("number") and all(
            _norm_designation(item.get("number")) != _norm_designation(drawing_identity.get("number"))
            for item in occurrences):
        # The drawing itself can carry СБ/МЭ while the assembly does not.
        occurrences.append(drawing_identity)
    if not occurrences and not primary:
        diagnostics.append("В чертеже не найдены top-level component occurrence")
        return index
    loaded = _loaded_parts(session)
    related = _items(_call(part, "GetInterpartParents")) + _items(_call(part, "GetInterpartChildren"))
    loaded = related + loaded
    records = []
    with_revision = bool((primary and primary.get("number")) or
                         any(_norm_revision(item.get("revision")) for item in occurrences))
    for candidate in loaded:
        if _same_path(_part_path(candidate), _part_path(part)):
            continue
        identity = _identity(candidate, include_revision=with_revision)
        if not _matches_identity(identity, occurrences, primary):
            continue
        if _is_document(identity):
            continue
        candidate_index = build_callout_index(candidate, diagnostics)
        if not _is_assembly(candidate, identity, candidate_index):
            continue
        if not candidate_index.get("entries") and "ASSY" not in _text(identity.get("type")).upper():
            continue
        _add_record(records, _record(candidate, candidate_index, identity))
    if records:
        return _finish_records(records, selector, diagnostics, session=session,
                               primary=primary, occurrences=occurrences)

    options = None
    old_partial = None
    old_components = None
    old_interpart = None
    try:
        options = session.Parts.LoadOptions
        old_partial = _get(options, "UsePartialLoading")
        old_components = _get(options, "ComponentsToLoad")
        old_interpart = _call(options, "GetInterpartData")
        options.UsePartialLoading = True
        try:
            components, parent = _nx_load_defaults()
            if components is not None:
                options.ComponentsToLoad = components
            if parent is not None:
                options.SetInterpartData(True, parent)
        except Exception:
            pass
        tokens = []
        if primary:
            tokens.extend(_tokens(primary))
        for occurrence in occurrences:
            tokens.extend(_tokens(occurrence))
        tokens = list(dict.fromkeys(tokens))
        if not tokens:
            diagnostics.append("Не удалось получить native identifier или ОБОЗНАЧЕНИЕ 3D")
            return index
        timeout = float(config.get("assembly_scan_seconds", 12))
        max_files = int(config.get("assembly_max_files", 5000))
        max_bytes = int(config.get("assembly_max_file_bytes", 33554432))
        max_candidates = int(config.get("assembly_max_candidates", 12))
        for slow in (False, True):
            if slow and not config.get("assembly_search_home", True):
                continue
            roots = _roots(part, config, slow=slow)
            if not roots:
                continue
            deadline = time.monotonic() + timeout
            paths = []
            for root in roots:
                found, truncated = _scan_root(root, tokens, deadline, max_files, max_bytes)
                paths.extend(found)
                if truncated:
                    diagnostics.append("Поиск candidate прерван по лимиту: %s" % root)
                if time.monotonic() > deadline:
                    break
            paths = list(dict.fromkeys(paths))
            if not paths:
                continue
            diagnostics.append("Найдено %d candidate .prt по native identifier" % len(paths))
            records = _verify_paths(paths, part, occurrences or ([primary] if primary else []),
                                    session, loaded, diagnostics, limit=max_candidates,
                                    primary=primary)
            if records:
                return _finish_records(records, selector, diagnostics, session=session,
                                       primary=primary, occurrences=occurrences)
            if slow:
                break
    except Exception as exc:
        diagnostics.append("Ошибка автоматического поиска assembly: %r" % (exc,))
    finally:
        try:
            if options is not None:
                options.UsePartialLoading = old_partial
                options.ComponentsToLoad = old_components
                if old_interpart:
                    options.SetInterpartData(old_interpart[0], old_interpart[1])
        except Exception:
            pass
    if primary:
        diagnostics.append("Assembly по ОБОЗНАЧЕНИЮ 3D '%s' не найдена; имена CALLOUT останутся неопределенными" % primary["number"])
    else:
        diagnostics.append("Assembly по чертежу не найдена; имена CALLOUT останутся неопределенными")
    index["diagnostics"] = diagnostics
    if log:
        for message in diagnostics:
            log(message)
    return index
