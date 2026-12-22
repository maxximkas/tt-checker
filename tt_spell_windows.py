# -*- coding: utf-8 -*-
"""tt_spell_windows.py — разведка проверки орфографии средствами Windows.

Запускается ПОДПРОЦЕССОМ из ТТ_1.py, а не внутри журнала: COM/ctypes-вызовы
умеют ронять процесс, а ронять сессию NX нельзя. Здесь падать не страшно —
ТТ_1.py получит пустой ответ и продолжит работать по своему словарю.

  tt_spell_windows.py --probe   -> JSON: что есть в системе и почему не годится
  tt_spell_windows.py --check   -> stdin: {"words": ["кабелю", ...]}
                                   stdout: {"words": {"кабелю": [варианты, ...]}}

Найденное на типовой машине (проверено 09.12 на NX 2000 + Office 2016 x86):
  * C:\\Windows\\System32\\msls31.dll  — НЕ проверочный словарь: экспорты Ls*
    (LsCreateLine, LsQueryTextCell...) — это Windows LSClient, линейный
    разрывчик для восточной типографики;
  * <Office>\\root\\Office16\\PROOF\\msspell7.dll — настоящий проверщик
    (экспорты SpellerInit/SpellerOpenLex/SpellerCheck) и русские словари
    MSSP7RU.LEX, но сборка 32-битная: в 64-битный python NX не грузится;
  * python NX (nxbin\\python) без site-packages — pip-модулей нет.
"""
import glob
import importlib.util
import json
import os
import struct
import sys

PROOF_DIRS = [r"C:\Program Files (x86)\Microsoft Office\root\Office16\PROOF",
              r"C:\Program Files\Microsoft Office\root\Office16\PROOF",
              r"C:\Program Files (x86)\Common Files\Microsoft Shared\PROOF",
              r"C:\Program Files\Common Files\Microsoft Shared\PROOF"]
PY_MODS = [("hunspell", "Hunspell (обёртка над libhunspell)"),
           ("spellchecker", "pyspellchecker"),
           ("spellchecker.spellchecker", "pyspellchecker"),
           ("wordfreq", "wordfreq (частотный)"),
           ("winsdk", "WinRT-привязка (Windows.Globalization)"),
           ("winrt", "WinRT-привязка (Windows.Globalization)")]


def pe_bits(path):
    """32 или 64 — разрядность DLL (в чужую разрядность ctypes не загрузит)."""
    try:
        with open(path, "rb") as f:
            d = f.read(4096)
        pe = struct.unpack_from("<I", d, 0x3C)[0]
        return {0x14C: 32, 0x8664: 64}.get(struct.unpack_from("<H", d, pe + 4)[0], 0)
    except Exception:
        return 0


def find_msspell():
    """Настоящий проверщик Office: msspell*.dll + словари MSSP*.LEX."""
    for d in PROOF_DIRS:
        if not os.path.isdir(d):
            continue
        dll = [p for p in glob.glob(os.path.join(d, "msspell*.dll"))]
        lex = sorted({os.path.basename(p).upper()
                      for pat in ("MSSP*.LEX", "MSSP*.lex", "mssp*.lex")
                      for p in glob.glob(os.path.join(d, pat))})
        if dll:
            return dll[0], pe_bits(dll[0]), lex, d
    return None, 0, [], ""


def probe():
    me = struct.calcsize("P") * 8
    out = {"bitness": me, "found": [], "why": [], "module": None}
    for mod, name in PY_MODS:
        try:
            if importlib.util.find_spec(mod):
                out["module"] = mod
                out["found"].append("python-модуль %s (%s)" % (mod, name))
        except Exception:
            pass
    dll, bits, lex, d = find_msspell()
    if dll:
        out["msspell"] = {"path": dll, "bits": bits, "lex": lex, "dir": d}
        ok = bits == me
        out["found"].append("%s — проверщик Office (SpellerCheck), %d-битный, словари: %s"
                            % (os.path.basename(dll), bits, ", ".join(lex) or "нет"))
        out["why"].append(("msspell7.dll %d-битный, а python %d-битный — в этот "
                           "интерпретатор он не загрузится" % (bits, me)) if not ok
                          else "msspell7.dll подходящей разрядности")
    if os.path.isfile(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                   "System32", "msls31.dll")):
        out["found"].append("msls31.dll — это LSClient (экспорты Ls*: линейный "
                            "разрывчик), проверки орфографии там нет")
    out["usable"] = bool(out["module"]) or (dll and bits == me)
    return out


def check(words):
    """Пакетная проверка, если в системе есть что использовать. Не нашли — пустой
    ответ: ТТ_1.py сам решит, что работать будет только словарь базы."""
    rep = probe()
    res = {}
    if rep["module"] == "hunspell":
        try:
            import hunspell                                  # noqa: F401
            dpath = os.environ.get("TT_HUNSPELL_DICT", "")
            aff = os.environ.get("TT_HUNSPELL_AFF", "")
            h = hunspell.HunSpell(dpath, aff)
            for w in words:
                if h.spell(w):
                    continue
                res[w] = list(h.suggest(w))[:3]
        except Exception as e:
            rep["why"].append("hunspell: %r" % (e,))
    elif rep["module"] in ("spellchecker", "spellchecker.spellchecker"):
        try:
            from spellchecker import SpellChecker
            sp = SpellChecker(language="ru")
            for w in words:
                if w in sp:
                    continue
                near = sp.candidates(w)
                res[w] = sorted(near)[:3] if near else []
        except Exception as e:
            rep["why"].append("spellchecker: %r" % (e,))
    return {"words": res, "report": rep}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--probe"
    try:
        if mode == "--check":
            data = json.load(sys.stdin) if not sys.stdin.isatty() else {}
            sys.stdout.write(json.dumps(check(data.get("words") or []),
                                        ensure_ascii=False))
        else:
            sys.stdout.write(json.dumps({"words": {}, "report": probe()},
                                        ensure_ascii=False))
    except Exception as e:
        try:
            sys.stdout.write(json.dumps({"words": {}, "error": repr(e)},
                                        ensure_ascii=False))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
