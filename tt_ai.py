# -*- coding: utf-8 -*-
"""
tt_ai.py — локальная языковая модель как ПРОВЕРЩИК технических требований.
NX 1980/2000, журнал ТТ_1.py; сам файл — обычный Python 3.8+, только стандартная
библиотека (в python, встроенном в NX, нет pip и site-packages — поэтому проверка
живёт отдельным процессом, как tt_spell_windows.py: падение помощника не роняет
сессию NX).

Что умеет:
  --probe                 что стоит на машине (Ollama / любой OpenAI-совместимый
                          сервер на localhost) -> JSON на stdout
  --run   --in batch.json   проверяет батч пунктов:
        {"items": [{"n": 1, "text": "..."}],
         "known": ["жгут", "оплётка", ...],      # отраслевые слова-исключения
         "groups": "2 соединения; 3 размеры; ...", # группы по п. 6.5
         "want": ["typos", "groups"]}             # что спрашиваем
     -> {"ok": true, "engine": "ollama", "model": "...", "secs": 8.4,
         "typos":  [{"n": 3, "word": "изаляцию", "fix": "изоляцию"}],
        "swaps":  [{"n": 1, "word": "потрубков", "fix": "патрубков"}],
         "groups": [{"n": 3, "group": "7"}],
         "raw": "..."}   (raw — ответ модели, если JSON не разобрался)

Журнал НЕ подставляет исправления: модель только задаёт вопросы, а спорное слово
ещё и перепроверяется словарём (hunspell + tt_base.json + tt_words.txt). Так
обычная для маленьких моделей привычка «отвечать на всё» не превращается в
исправленный чертёж.

Модель грузится долго (первый вызов ~60-90 с), дальше быстрые ответы; держим её
в памяти keep_alive (по умолчанию 10 минут).
"""
import argparse
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request

DEFAULT_PORTS = [(11434, "ollama"), (1234, "lmstudio"), (8080, "llama-server"),
                 (8000, "text-generation"), (5000, "localai")]
USER_AGENT = "tt-ai-check/1.0"


def log(msg):
    sys.stderr.write("tt_ai: %s\n" % msg)
    sys.stderr.flush()


def http(url, payload=None, timeout=15):
    """GET (payload=None) или POST -> разобранный JSON; бросает исключение."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def port_open(port, host="127.0.0.1", timeout=0.4):
    try:
        s = socket.create_connection((host, port), timeout)
        s.close()
        return True
    except Exception:
        return False


def find_server():
    """(base_url, вид) первого откликнувшегося локального сервера. Ollama
    опрашивается и на /api/tags, и на /v1/models (LM Studio, llama-server)."""
    for port, kind in DEFAULT_PORTS:
        if not port_open(port):
            continue
        base = "http://127.0.0.1:%d" % port
        try:
            t = http(base + "/api/tags", timeout=6)
            if isinstance(t, dict) and "models" in t:
                return base, "ollama", t.get("models") or []
        except Exception:
            pass
        try:
            m = http(base + "/v1/models", timeout=6)
            items = (m or {}).get("data") or []
            models = [{"name": x.get("id"), "size": x.get("size") or 0} for x in items]
            if models:
                return base, kind, models
        except Exception:
            pass
    return None, None, []


def pick_model(models):
    """Какую модель взять. Многоязычные (gemma, qwen, aya, mistral-nemo) лучше
    берут русский; берём самую крупную из них, иначе первую."""
    def good(n):
        n = (n or "").lower()
        return any(k in n for k in ("gemma", "qwen", "aya", "nemo", "mistral",
                                    "llama-3", "phi-3", "phi-4"))
    want = [m for m in models if good(m.get("name"))] or models
    if not want:
        return None
    return sorted(want, key=lambda m: -(m.get("size") or 0))[0].get("name")


def do_probe(args):
    base, kind, models = find_server()
    out = {"ok": bool(base), "url": base, "engine": kind,
           "models": [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1e9, 1)}
                      for m in models],
           "model": pick_model(models)}
    if base and kind == "ollama":
        try:
            out["version"] = http(base + "/api/version", timeout=5).get("version")
        except Exception:
            pass
        try:
            running = http(base + "/api/ps", timeout=5).get("models") or []
            out["loaded"] = [m.get("name") for m in running]
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ промпты --
TYPOS_HEAD = (
    "Найди орфографические ошибки в русских технических требованиях: испорченная, "
    "пропущенная или лишняя буква, неверное окончание, слипшееся слово. "
    "НЕ трогай: обозначения (ГОСТ, ТУ, РЭ, ТИ), номера, размеры, единицы "
    "(Н*м, Гц, мм, кГц), латиницу, заглушки XXX/YYY/TTV/VVV, слова из списка "
    "ниже — они правильные.\n")
TYPOS_EXAMPLES = (
    "Пример 1.\nВход:\n[1] Подготовте поверхность, закрутите потрубки.\n"
    'Выход: {"typos":[{"n":1,"word":"потрубки","fix":"патрубки"},'
    '{"n":1,"word":"Подготовте","fix":"Подготовьте"}]}\n'
    "Пример 2.\nВход:\n[1] Паять припоем ПОС 61 по ГОСТ 21931-76.\n"
    'Выход: {"typos":[]}\n'
    "Пример 3.\nВход:\n[1] Кабель должен выдржать тряску, изаляцию снять.\n"
    'Выход: {"typos":[{"n":1,"word":"выдржать","fix":"выдержать"},'
    '{"n":1,"word":"изаляцию","fix":"изоляцию"}]}\n')
SWAPS_HEAD = (
    "В технических требованиях возможны слова, написанные правильно, но НЕ те по"
    " смыслу: например «потрубок» (штуцер другого изделия) вместо «патрубок»,"
    " «крепёж» вместо «крепление», «марка» вместо «маркировка».\n"
    "Для каждого пункта: если слово похоже на подменённое — назови его и предложи"
    " замену. Если пункт нормальный — не выдумывай. Орфографию здесь НЕ правь:\n"
    "только подмена похожего слова.\n")
SWAPS_TAIL = ('Ответь строго JSON: {"swaps":[{"n":<номер>,"word":"<как в тексте>",'
              '"fix":"<что имелось в виду>"}]}, если такого нет — {"swaps":[]}')
TYPOS_TAIL = ('Ответь строго одним JSON вида '
              '{"typos":[{"n":<номер>,"word":"<как в тексте>",'
              '"fix":"<как правильно>"}]}. Исправление ОБЯЗАНО отличаться от слова; '
              "если ошибок нет — верни {\"typos\":[]}.")
GROUPS_HEAD = (
    "Технические требования на чертеже расставляют по группам ГОСТ Р 2.316-2023 "
    "п.6.5, в таком порядке:\n{groups}\n\n")
# Образцы берём из tt_base.json: без них модель лепит на всё «6 — прочие по
# качеству», с ними — различает 2/4/7/9 уверенно.
GROUPS_EXAMPLES = "Образцы (группа — текст требования):\n{examples}\n\n"
GROUPS_ASK = "Определи группу для каждого пункта.\n"
GROUPS_TAIL = ('Ответь строго одним JSON вида {"groups":[{"n":<номер>,'
               '"group":"<2|3|4|6|7|9|13|X>"}]}. Без пояснений.')


def build_prompt(items, known, groups, want, examples=None):
    body = "\n".join("[%d] %s" % (it["n"], re.sub(r"\s+", " ", it["text"])[:400])
                     for it in items)
    if want == ["swaps"]:
        return (SWAPS_HEAD + "Вход:\n" + body + "\n" + SWAPS_TAIL)
    if want == ["groups"]:
        head = GROUPS_HEAD.format(groups=groups)
        if examples:
            head += GROUPS_EXAMPLES.format(examples=examples)
        return head + GROUPS_ASK + "Вход:\n" + body + "\n" + GROUPS_TAIL
    parts = [TYPOS_HEAD]
    if known:
        parts.append("Слова, которые считаются правильными: " + ", ".join(known[:400]) + "\n")
    parts.append(TYPOS_EXAMPLES + "Вход:\n" + body + "\n" + TYPOS_TAIL)
    return "".join(parts)


def ollama_generate(base, model, prompt, args, timeout):
    return http(base + "/api/generate", {
        "model": model, "prompt": prompt, "stream": False,
        "format": "json", "keep_alive": args.keep_alive,
        "options": {"temperature": args.temperature,
                    "num_predict": args.num_predict}}, timeout=timeout)


def openai_generate(base, model, prompt, args, timeout):
    return http(base + "/v1/completions", {
        "model": model, "prompt": prompt, "max_tokens": args.num_predict,
        "temperature": args.temperature, "stop": ["\n\n\n"]}, timeout=timeout)


def parse_json_loose(txt):
    """Модель может обернуть JSON текстом — ищем первый {...}."""
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        pass
    m = re.search(r"\{.*\}", txt, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


def clean_typos(got, texts, only_unknown=None):
    """Фильтр доверия: выкидываем «word == fix» (мелкие модели любят отвечать на
    всё), выкидываем слова, которых нет в пункте, и (если задан словарь) слова,
    которые словарь ЗНАЕТ — то, что словарь знает, не опечатка."""
    known = set(w.lower() for w in (only_unknown or []))
    out = []
    for x in got or []:
        if not isinstance(x, dict):
            continue
        n, word, fix = x.get("n"), (x.get("word") or "").strip(), (x.get("fix") or "").strip()
        if not word or not fix or word.lower() == fix.lower():
            continue
        # отличается только пунктуацией («поз» -> «поз.») — не опечатка
        def letters(w):
            return re.sub(r"[^a-z\u0430-\u044f\u0451]", "", w.lower())
        if not letters(word) or letters(word) == letters(fix):
            continue
        try:
            n = int(n)
        except Exception:
            continue
        if n not in texts:
            continue
        if word.lower() not in texts[n].lower():
            continue                      # выдуманного слова не предлагаем
        if known and word.lower() in known:
            continue                      # словарь базы знает — вопрос снимаем
        out.append({"n": n, "word": word, "fix": fix})
    return out


def clean_groups(got, texts, valid):
    out = []
    for x in got or []:
        if not isinstance(x, dict):
            continue
        try:
            n = int(x.get("n"))
        except Exception:
            continue
        g = str(x.get("group") or "").strip()
        if n in texts and g in valid:
            out.append({"n": n, "group": g})
    return out


def do_run(args):
    t0 = time.time()
    raw = io_read(args.inp)
    batch = json.loads(raw)
    items = [{"n": int(x["n"]), "text": str(x["text"])} for x in batch.get("items") or []]
    texts = dict((it["n"], it["text"]) for it in items)
    want = batch.get("want") or ["typos"]
    known = batch.get("known") or []
    groups = batch.get("groups") or "2 соединения; 3 размеры; 4 расположение; " \
        "6 прочие по качеству; 7 испытания; 9 маркирование; 13 ссылки; X прочие"
    # примеры: [{"group": "2", "text": "..."}] — по одному на группу из базы
    examples = batch.get("examples") or []
    if examples and isinstance(examples[0], dict):
        examples = "\n".join(
            "%s — %s" % (e.get("group"), re.sub(r"\s+", " ", str(e.get("text", "")))[:120])
            for e in examples)
    else:
        examples = "\n".join(str(e)[:140] for e in examples)
    out = {"ok": False, "secs": 0.0, "typos": [], "swaps": [], "groups": [],
           "items": len(items)}
    if args.replay:                                  # для тестов без модели
        data = json.loads(io_read(args.replay))
        out.update({"ok": True, "engine": "replay", "model": "replay",
                    "swaps": clean_typos(data.get("swaps"), texts),
                    "typos": clean_typos(data.get("typos"), texts, known),
                    "groups": clean_groups(data.get("groups"), texts,
                                           set("2 3 4 6 7 9 13 X".split()))})
        out["secs"] = time.time() - t0
        return out
    base, kind, models = find_server()
    if not base:
        out["error"] = "локальный сервер не найден (порты %s)" % \
            ", ".join(str(p) for p, _ in DEFAULT_PORTS)
        return out
    model = args.model or pick_model(models)
    if not model:
        out["error"] = "в %s нет ни одной модели" % base
        return out
    out.update({"url": base, "engine": kind, "model": model})
    chunks = [items[i:i + args.batch] for i in range(0, len(items), args.batch)] or [[]]
    for want_one in want:
        for chunk in chunks:
            if not chunk:
                continue
            prompt = build_prompt(chunk, known, groups, [want_one],
                                  batch.get("examples"))
            try:
                if kind == "ollama":
                    r = ollama_generate(base, model, prompt, args, args.timeout)
                    txt = r.get("response") or ""
                else:
                    r = openai_generate(base, model, prompt, args, args.timeout)
                    txt = ((r.get("choices") or [{}])[0]).get("text") or ""
            except Exception as e:
                out["error"] = "%s -> %r" % (want_one, e)
                continue
            data = parse_json_loose(txt)
            if data is None:
                out["raw"] = (out.get("raw") or "") + txt[:400]
                continue
            if want_one == "swaps":
                # словарь здесь не помощник: «крепёж» слово правильное, а подменено
                out["swaps"] = out.get("swaps") + clean_typos(data.get("swaps"), texts)
            elif want_one == "typos":
                out["typos"] += clean_typos(data.get("typos"), texts, known)
            else:
                out["groups"] += clean_groups(data.get("groups"), texts,
                                              set("2 3 4 6 7 9 13 X".split()))
    out["ok"] = not out.get("error") or bool(out["typos"] or out["groups"])
    out["secs"] = round(time.time() - t0, 1)
    return out


def io_read(path):
    """Читает файл; '-' — stdin (файл, а не stdin, потому что из NX удобнее)."""
    if path == "-":
        return sys.stdin.read()
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def main():
    # журнал может запустить нас без -X utf8: на русской Windows тогда кириллица
    # в stdout уйдёт в cp1251 и разбор ответа сломается
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    p = argparse.ArgumentParser(description="Локальная модель как корректор ТТ")
    p.add_argument("--probe", action="store_true", help="что установлено")
    p.add_argument("--run", action="store_true", help="проверить батч из --in")
    p.add_argument("--in", dest="inp", default="-", help="batch.json (или -)")
    p.add_argument("--replay", help="готовые ответы модели (для тестов, без сервера)")
    p.add_argument("--model", help="какую модель брать (по умолчанию — самую "
                                   "многоязычную и крупную из имеющихся)")
    p.add_argument("--batch", type=int, default=12, help="пунктов за один запрос")
    p.add_argument("--timeout", type=float, default=300.0, help="секунд на запрос")
    p.add_argument("--num-predict", dest="num_predict", type=int, default=600)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--keep-alive", dest="keep_alive", default="10m",
                   help="сколько держать модель в памяти (Ollama)")
    args = p.parse_args()
    try:
        res = do_probe(args) if args.probe else do_run(args)
    except Exception as e:
        res = {"ok": False, "error": "%r" % (e,)}
    sys.stdout.write(json.dumps(res, ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
