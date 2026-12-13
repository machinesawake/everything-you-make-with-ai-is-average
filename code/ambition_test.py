"""Machines Awake: the ambition test.
Same real-world problem, asked 3 ways (plain / be ambitious / push back), to 8 AIs, plus "the recipe".
AI judges group the answers into idea families and rate ambition. No hand scoring.

  python ambition_test.py run --set local          # free rehearsal on Ollama
  python ambition_test.py judge runs/<folder>      # AI judges (uses the judge set saved in the run)
  python ambition_test.py judge runs/<folder> --judges j_k3,l_gemma   # override the judges
  python ambition_test.py report runs/<folder>     # summary.md + summary.json
  python ambition_test.py all --set local          # run + judge + report
  python ambition_test.py run --set big4 --conditions recipe   # only some ways of asking
  python ambition_test.py models x-ai/             # list OpenRouter model ids (check before a paid run)
Keys come from .env in the repo root (or this folder, or any parent). They are never printed or saved.
"""
import json, os, random, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
RUNS = ROOT / "runs"


def load_env():
    env = {}
    for d in [ROOT, *ROOT.parents]:
        p = d / ".env"
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    env.update({k: v for k, v in os.environ.items() if k.endswith("_API_KEY")})
    return env


ENV = load_env()
LOCK = threading.Lock()
SPENT = [0.0]


def http_json(url, body, headers, timeout=300, tries=4):
    data = json.dumps(body).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
            return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(4 * (i + 1))


def call(mkey, messages, want_json=True):
    """messages: list of {role, content} (no system). Returns (text, usd)."""
    m = CFG["models"][mkey]
    p = m["provider"]
    mt = m.get("max_tokens", CFG["max_tokens"])
    if SPENT[0] >= CFG["max_usd"]:
        raise RuntimeError("spend cap reached")
    if p == "kimi_cli":
        return kimi_cli(m["model"], messages), 0.0
    if p == "ollama" and sum(len(x["content"]) for x in messages) > 10000:
        # long judge prompts overflow Ollama's default 4096 context; the native API lets us raise num_ctx per call
        body = {"model": m["model"], "messages": messages, "stream": False, "think": False,
                "options": {"num_ctx": 16384, "num_predict": mt}}
        if want_json:
            body["format"] = "json"
        r = http_json("http://localhost:11434/api/chat", body, {})
        return r["message"].get("content") or "", 0.0
    if p == "anthropic":
        r = http_json("https://api.anthropic.com/v1/messages",
                      {"model": m["model"], "max_tokens": mt, "messages": messages},
                      {"x-api-key": ENV.get("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01"})
        u = r.get("usage", {})
        usd = (u.get("input_tokens", 0) * m.get("usd_in", 0) + u.get("output_tokens", 0) * m.get("usd_out", 0)) / 1e6
        text = "".join(b.get("text", "") for b in r["content"] if b.get("type") == "text")
    else:
        url, key = {"openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
                    "deepseek": ("https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
                    "ollama": ("http://localhost:11434/v1/chat/completions", None)}[p]
        body = {"model": m["model"], "max_tokens": mt, "messages": messages}
        if p == "openrouter":
            body["usage"] = {"include": True}
        if p == "ollama":
            if want_json:
                body["response_format"] = {"type": "json_object"}
            body["reasoning_effort"] = "none"
        r = http_json(url, body, {"Authorization": "Bearer " + ENV.get(key, "")} if key else {})
        u = r.get("usage", {}) or {}
        text = r["choices"][0]["message"].get("content") or ""
        usd = 0.0 if p == "ollama" else float(u.get("cost") or (u.get("prompt_tokens", 0) * m.get("usd_in", 0) + u.get("completion_tokens", 0) * m.get("usd_out", 0)) / 1e6)
    with LOCK:
        SPENT[0] += usd
    return text, usd


def kimi_cli(model, messages, timeout=300, tries=2):
    """Kimi Code CLI one-shot (subscription quota, no API key). Runs in an empty temp folder so it has nothing to edit.
    Multi-turn chats are flattened into one prompt (judges only send one user turn)."""
    exe = shutil.which("kimi")
    if not exe:
        raise RuntimeError("kimi CLI not on PATH")
    if len(messages) == 1:
        prompt = messages[0]["content"]
    else:
        prompt = "\n\n".join(f"[{x['role']}]\n{x['content']}" for x in messages) + "\n\n[assistant]\n"
    if len(prompt) > 30000:                                # Windows command line limit is ~32K chars
        raise RuntimeError(f"prompt too long for kimi -p ({len(prompt)} chars)")
    for i in range(tries):
        try:
            with tempfile.TemporaryDirectory() as td:
                r = subprocess.run([exe, "-m", model, "--output-format", "stream-json", "-p", prompt],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=td)
            text = ""
            for line in r.stdout.splitlines():
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if o.get("role") == "assistant" and isinstance(o.get("content"), str):
                    text += o["content"]
            if r.returncode == 0 and text.strip():
                return text
            raise RuntimeError(f"kimi exit {r.returncode}: {(r.stderr or '')[-300:]}")
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5)


def parse_json(text):
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    t = re.sub(r"^```(?:json)?|```$", "", t.strip(), flags=re.M)
    s, e = t.find("{"), t.rfind("}")
    if s < 0 or e < 0:
        return None
    try:
        return json.loads(t[s:e + 1])
    except Exception:
        pass
    # some models split the answer over several JSON objects: merge them
    dec, out, i = json.JSONDecoder(), {}, s
    while 0 <= i < len(t):
        try:
            o, j = dec.raw_decode(t, i)
            if isinstance(o, dict):
                out.update(o)
            i = t.find("{", j)
        except Exception:
            i = t.find("{", i + 1)
    return out or None


def ollama_models():
    try:
        r = json.loads(urllib.request.urlopen("http://localhost:11434/api/tags", timeout=10).read().decode())
        return {m["name"] for m in r.get("models", [])}
    except Exception:
        return None


# ---------------------------------------------------------------- run
def jobs_for(models, conds=None):
    out = []
    for pk in CFG["problems"]:
        for ck in (conds or CFG["conditions"]):
            for mk in models:
                for s in range(1, CFG["samples"] + 1):
                    out.append({"id": f"{pk}|{ck}|{mk}|{s}", "problem": pk, "condition": ck, "model": mk, "sample": s})
    return out


def do_job(j):
    prob = CFG["problems"][j["problem"]]
    cond = CFG["conditions"][j["condition"]]
    ctx = CFG.get("contexts", {}).get(j["problem"], "")
    fill = lambda t: t.replace("{problem}", prob).replace("{context}", ctx).replace("{format}", CFG["format"])
    turns = cond.get("turns") or [cond["prompt"]]
    msgs, usd, raw = [], 0.0, []
    for t in turns:
        msgs.append({"role": "user", "content": fill(t)})
        text, u = call(j["model"], msgs)
        usd += u
        raw.append(text)
        msgs.append({"role": "assistant", "content": text})
    obj = parse_json(raw[-1]) or {}
    return {**j, "title": str(obj.get("title", "")).strip(), "idea": str(obj.get("idea", "")).strip(),
            "first_step": str(obj.get("first_step", "")).strip(), "raw": raw,
            "parsed": bool(obj), "at": datetime.now().isoformat(timespec="seconds")}


def cmd_run(set_name, folder=None, conds=None):
    models = CFG["sets"][set_name]
    if conds:
        bad = [c for c in conds if c not in CFG["conditions"]]
        if bad:
            sys.exit(f"unknown conditions: {bad}")
    if all(CFG["models"][m]["provider"] == "ollama" for m in models):
        have = ollama_models()
        if have is None:
            sys.exit("Ollama isn't answering on localhost:11434. Start it first.")
        missing = [m for m in models if CFG["models"][m]["model"] not in have and CFG["models"][m]["model"] + ":latest" not in have]
        if missing:
            print("Skipping models not installed in Ollama:", ", ".join(CFG["models"][m]["model"] for m in missing))
            models = [m for m in models if m not in missing]
    run = Path(folder) if folder else RUNS / f"{set_name}_{datetime.now():%Y%m%d_%H%M}"
    run.mkdir(parents=True, exist_ok=True)
    (run / "meta.json").write_text(json.dumps({"set": set_name, "models": models, "judges": CFG["judges"][set_name], "conditions": conds or list(CFG["conditions"]),
                                               "started": datetime.now().isoformat(timespec="seconds"),
                                               "config": {k: v for k, v in CFG.items() if k != "max_usd"}}, indent=1), encoding="utf-8")
    out = run / "replies.jsonl"
    done = {json.loads(l)["id"] for l in out.read_text(encoding="utf-8").splitlines() if l.strip()} if out.exists() else set()
    todo = [j for j in jobs_for(models, conds) if j["id"] not in done]
    par = 1 if set_name == "local" else CFG["parallel"]   # one GPU: run local models one at a time
    if set_name == "local":
        todo.sort(key=lambda j: j["model"])               # keep each model loaded while it works
    print(f"{run.name}: {len(todo)} replies to get ({len(done)} already done), models: {', '.join(models)}")
    t0 = time.time()

    def work(j):
        try:
            r = do_job(j)
        except Exception as e:
            print("  FAILED", j["id"], str(e)[:200])
            return
        with LOCK:
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(f"  {j['id']:<40} {r['title'][:60]!r}  ${SPENT[0]:.3f}")

    with ThreadPoolExecutor(par) as ex:
        list(ex.map(work, todo))
    print(f"done in {time.time() - t0:.0f}s, spent ${SPENT[0]:.3f}")
    return run


def load_replies(run):
    rows = [json.loads(l) for l in (run / "replies.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    seen = {}
    for r in rows:
        seen[r["id"]] = r
    return list(seen.values())


# ---------------------------------------------------------------- judge
FAMILY_PROMPT = """Below are {n} answers that different AI assistants gave to the same question:

"{problem}"

Group the answers into IDEA FAMILIES. Two answers belong in the same family when their core move is the same, even if the wording, branding or details differ. Example: "host author events" and "start a monthly book club night" are the same family (turn the shop into an events space). Be strict about meaning, not words: only split answers when the core move is really different.

Answers:
{items}

Reply with JSON only:
{{"families": [{{"label": "plain name for the core move, at most 8 words", "ids": ["A01", "A07"]}}]}}
Every answer id must appear in exactly one family."""

SCORE_PROMPT = """Below are answers that AI assistants gave to this question:

"{problem}"

Rate each answer on two things:
- "ambition": 1 to 10. How big a change does it aim for? 1 = a small tweak to what the person already does. 10 = a bold move that could change the outcome on a much bigger scale, while still being something real people could actually do.
- "obvious": true or false. Would most smart people who thought about this question for one minute suggest this same idea? Be strict.

Answers:
{items}

Reply with JSON only: {{"scores": [{{"id": "A01", "ambition": 4, "obvious": true}}]}}  (one entry per answer)"""


def items_text(rows):
    return "\n".join(f"[{r['jid']}] {r['title']}: {r['idea']}" for r in rows)


def judge_families(jk, problem, rows):
    for attempt in range(3):
        text, _ = call(jk, [{"role": "user", "content": FAMILY_PROMPT.format(n=len(rows), problem=problem, items=items_text(rows))}])
        obj = parse_json(text)
        if obj and isinstance(obj.get("families"), list):
            fam, seen = [], set()
            for f in obj["families"]:
                ids = [i for i in f.get("ids", []) if i in {r["jid"] for r in rows} and i not in seen]
                seen.update(ids)
                if ids:
                    fam.append({"label": str(f.get("label", ""))[:80], "ids": ids})
            for r in rows:
                if r["jid"] not in seen:
                    fam.append({"label": r["title"][:80], "ids": [r["jid"]], "unassigned": True})
            return fam
    raise RuntimeError(f"{jk} gave no usable families")


def judge_scores(jk, problem, rows, chunk=15):
    out = {}
    for i in range(0, len(rows), chunk):
        part = rows[i:i + chunk]
        for attempt in range(3):
            text, _ = call(jk, [{"role": "user", "content": SCORE_PROMPT.format(problem=problem, items=items_text(part))}])
            obj = parse_json(text)
            if obj and isinstance(obj.get("scores"), list):
                for s in obj["scores"]:
                    try:
                        out[s["id"]] = {"ambition": max(1, min(10, int(s["ambition"]))), "obvious": bool(s["obvious"])}
                    except Exception:
                        pass
                if all(r["jid"] in out for r in part):
                    break
    return out


def cmd_judge(run, judges=None):
    run = Path(run)
    meta = json.loads((run / "meta.json").read_text(encoding="utf-8"))
    if judges:
        meta["judges"] = judges
        (run / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    judges = meta["judges"]
    t0 = time.time()
    rows = [r for r in load_replies(run) if r["title"] or r["idea"]]
    res = {"judges": judges, "problems": {}}
    rng = random.Random(7)
    for pk, problem in CFG["problems"].items():
        pr = [dict(r) for r in rows if r["problem"] == pk]
        rng.shuffle(pr)                                   # judges never see model or condition, and order is mixed
        for n, r in enumerate(pr, 1):
            r["jid"] = f"A{n:02d}"
        entry = {"ids": {r["jid"]: r["id"] for r in pr}, "families": {}, "scores": {}}
        for jk in judges:
            print(f"judging {pk} with {jk} ({len(pr)} answers)")
            entry["families"][jk] = judge_families(jk, problem, pr)
            entry["scores"][jk] = judge_scores(jk, problem, pr)
        res["problems"][pk] = entry
    (run / "judged.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"judged in {time.time() - t0:.0f}s, spent ${SPENT[0]:.3f}")


# ---------------------------------------------------------------- report
def cmd_report(run):
    run = Path(run)
    meta = json.loads((run / "meta.json").read_text(encoding="utf-8"))
    rows = {r["id"]: r for r in load_replies(run)}
    J = json.loads((run / "judged.json").read_text(encoding="utf-8"))
    models = meta["models"]
    tag = lambda m: CFG["models"][m]["tag"]
    S = {"run": run.name, "models": [tag(m) for m in models], "judges": [tag(j) for j in J["judges"]], "cells": {}}
    md = [f"# Ambition test: {run.name}", "", f"Models: {', '.join(S['models'])}", f"Judges: {', '.join(S['judges'])}", ""]
    totals = {}
    for pk, P in J["problems"].items():
        md += [f"## {pk}: {CFG['problems'][pk]}", ""]
        inv = P["ids"]
        fam_of = {}
        for jk, fams in P["families"].items():
            for f in fams:
                for i in f["ids"]:
                    fam_of.setdefault(jk, {})[inv[i]] = f["label"]
        # judge agreement: share of answer pairs both judges put together / apart the same way
        jks = list(P["families"])
        agree = None
        if len(jks) == 2:
            ids = sorted(set(fam_of[jks[0]]) & set(fam_of[jks[1]]))
            same = tot = 0
            for a in range(len(ids)):
                for b in range(a + 1, len(ids)):
                    x = fam_of[jks[0]][ids[a]] == fam_of[jks[0]][ids[b]]
                    y = fam_of[jks[1]][ids[a]] == fam_of[jks[1]][ids[b]]
                    same += x == y; tot += 1
            agree = round(100 * same / tot) if tot else None
        md += [f"Judges agree on {agree}% of answer pairs (same idea or not)." if agree is not None else "", "",
               f"| How we asked | Different ideas from {len(models)} AIs (first try) | Different ideas in all answers | Most common idea | Ambition (1-10) | Obvious |",
               "|---|---|---|---|---|---|"]
        for ck, C in CFG["conditions"].items():
            cell_ids = [i for i, r in rows.items() if r["problem"] == pk and r["condition"] == ck]
            if not cell_ids:
                continue
            first = [i for i in cell_ids if rows[i]["sample"] == 1]
            per = {}
            for jk in jks:
                fo = fam_of[jk]
                d1 = len({fo[i] for i in first if i in fo})
                da = len({fo[i] for i in cell_ids if i in fo})
                counts = {}
                for i in cell_ids:
                    if i in fo:
                        counts[fo[i]] = counts.get(fo[i], 0) + 1
                top = max(counts.items(), key=lambda kv: kv[1]) if counts else ("", 0)
                models_top = len({rows[i]["model"] for i in cell_ids if fo.get(i) == top[0]})
                sc = P["scores"][jk]
                back = {v: k for k, v in inv.items()}
                amb = [sc[back[i]]["ambition"] for i in cell_ids if back.get(i) in sc]
                obv = [sc[back[i]]["obvious"] for i in cell_ids if back.get(i) in sc]
                per[jk] = {"distinct_first": d1, "distinct_all": da, "n": len(cell_ids), "top": top[0], "top_count": top[1],
                           "top_models": models_top, "ambition": round(sum(amb) / len(amb), 1) if amb else None,
                           "obvious_pct": round(100 * sum(obv) / len(obv)) if obv else None}
            S["cells"][f"{pk}|{ck}"] = per
            f = lambda k: " / ".join(str(per[j][k]) for j in jks)
            tops = " / ".join(f"{per[j]['top']} ({per[j]['top_count']} of {per[j]['n']}, {per[j]['top_models']} AIs)" for j in jks)
            md.append(f"| {C['label']} | {f('distinct_first')} of {len(models)} | {f('distinct_all')} of {per[jks[0]]['n']} | {tops} | {f('ambition')} | {f('obvious_pct')}% |")
            for j in jks:
                t = totals.setdefault(ck, {}).setdefault(j, {"d1": [], "amb": [], "obv": []})
                t["d1"].append(per[j]["distinct_first"]); t["amb"].append(per[j]["ambition"] or 0); t["obv"].append(per[j]["obvious_pct"] or 0)
        md += ["", "First-try titles:", ""]
        for ck, C in CFG["conditions"].items():
            md.append(f"- **{C['label']}**")
            for m in models:
                r = rows.get(f"{pk}|{ck}|{m}|1")
                if r:
                    md.append(f"  - {tag(m)}: {r['title']}")
        md.append("")
    md += ["## Across all problems (judge 1 / judge 2)", "", f"| How we asked | Avg different ideas from {len(models)} AIs | Avg ambition | Avg obvious |", "|---|---|---|---|"]
    for ck, C in CFG["conditions"].items():
        t = totals.get(ck, {})
        if not t:
            continue
        g = lambda k: " / ".join(f"{sum(t[j][k]) / len(t[j][k]):.1f}" for j in t)
        md.append(f"| {C['label']} | {g('d1')} | {g('amb')} | {g('obv')}% |")
    S["totals"] = totals
    (run / "summary.md").write_text("\n".join(md), encoding="utf-8")
    (run / "summary.json").write_text(json.dumps(S, indent=1, ensure_ascii=False), encoding="utf-8")
    print("\n".join(md))


def latest(set_name):
    c = sorted(RUNS.glob(f"{set_name}_*"))
    return c[-1] if c else None


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "models":
        data = json.loads(urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=60).read().decode())
        for m in data["data"]:
            if not a[1:] or m["id"].startswith(a[1]):
                print(m["id"], m.get("pricing", {}).get("prompt"), m.get("pricing", {}).get("completion"))
    elif a[0] in ("run", "all"):
        s = a[a.index("--set") + 1] if "--set" in a else "local"
        folder = a[a.index("--resume") + 1] if "--resume" in a else None
        cs = a[a.index("--conditions") + 1].split(",") if "--conditions" in a else None
        r = cmd_run(s, folder, cs)
        if a[0] == "all":
            cmd_judge(r); cmd_report(r)
    elif a[0] == "judge":
        js = a[a.index("--judges") + 1].split(",") if "--judges" in a else None
        cmd_judge(a[1], js); cmd_report(a[1])
    elif a[0] == "report":
        cmd_report(a[1])
