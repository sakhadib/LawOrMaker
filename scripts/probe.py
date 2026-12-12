#!/usr/bin/env python3
"""Find out which OpenRouter decision models exist and which question types each accepts.

    python3 scripts/probe.py                    # every decision model in the catalog
    python3 scripts/probe.py respan/span-01-lite typesafe/jev-1.13   # just these

For each model it sends three tiny requests (one noul, one choice, one score
question; a few tokens each, so the cost is negligible) and prints a table plus
the run.py command to use:
  - all three work  -> run.py --model <m> --native   (or default noul encoding)
  - only noul works -> run.py --model <m>            (default noul encoding)
  - noul fails      -> model can't be used for these experiments
Results are also saved to results/probe.json.
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

HERE = Path(__file__).resolve().parent
CATALOG = "https://openrouter.ai/api/v1/models?output_modalities=decisions"
DECISIONS = "https://openrouter.ai/api/alpha/decisions"

STATE = "Section 3. No person shall hold a public meeting without the prior written permission of the District Magistrate."
PROBES = {
    "noul": {"type": "noul", "instructions": "Does this provision restrict freedom of assembly?",
             "criteria": {"true": "It limits public meetings.", "false": "It does not limit public meetings."}},
    "choice": {"type": "choice", "instructions": "Which right does this provision mainly affect?",
               "criteria": {"assembly": "Freedom of assembly", "property": "Right to property",
                            "religion": "Freedom of religion"}},
    "score": {"type": "score", "instructions": "How restrictive is this provision?",
              "criteria": ["Not restrictive", "Somewhat restrictive", "Highly restrictive"]},
}


def catalog(key):
    r = requests.get(CATALOG, headers={"Authorization": f"Bearer {key}"}, timeout=60)
    r.raise_for_status()
    out = []
    for m in r.json().get("data", []):
        mods = (m.get("architecture") or {}).get("output_modalities") or []
        if mods and "decisions" not in mods and "decision" not in mods:
            continue
        p = m.get("pricing") or {}
        out.append({"id": m["id"], "price_in": p.get("prompt"), "ctx": m.get("context_length")})
    return out


def probe_one(key, model, qtype):
    body = {"model": model, "state": STATE, "questions": {"q": PROBES[qtype]}}
    try:
        r = requests.post(DECISIONS, json=body, timeout=90,
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    except requests.RequestException as e:
        return {"ok": False, "detail": f"{type(e).__name__}: {e}"[:200]}
    try:
        data = r.json()
    except ValueError:
        data = {"text": r.text[:300]}
    if r.status_code >= 400 or "answers" not in data:
        msg = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else None
        return {"ok": False, "status": r.status_code, "detail": (msg or json.dumps(data))[:200]}
    ans = (data.get("answers") or {}).get("q")
    if isinstance(ans, dict) and ans.get("type") == "refusal":
        return {"ok": False, "status": r.status_code, "detail": "refusal", "answer": ans}
    return {"ok": True, "status": r.status_code, "answer": ans, "usage": data.get("usage")}


def main():
    load_dotenv(HERE / ".env")
    key = os.getenv("OR_key")
    if not key:
        sys.exit(f"OR_key not found in {HERE / '.env'}")
    con = Console()

    if len(sys.argv) > 1:
        models = [{"id": m, "price_in": None, "ctx": None} for m in sys.argv[1:]]
    else:
        models = catalog(key)
        con.print(f"{len(models)} decision models in the OpenRouter catalog")

    jobs = [(m["id"], t) for m in models for t in PROBES]
    with ThreadPoolExecutor(16) as ex:
        res = dict(zip(jobs, ex.map(lambda j: probe_one(key, *j), jobs)))

    t = Table(title="Decision model capabilities")
    for c in ("model", "$/M in", "noul", "choice", "score", "use"):
        t.add_column(c)
    report = []
    for m in models:
        r = {q: res[(m["id"], q)] for q in PROBES}
        ok = {q: r[q]["ok"] for q in PROBES}
        if ok["noul"] and ok["choice"] and ok["score"]:
            use = f"run.py --model {m['id']}   (add --native for native choice/score)"
        elif ok["noul"]:
            use = f"run.py --model {m['id']}"
        else:
            use = "not usable"
        price = f"{float(m['price_in']) * 1e6:.3g}" if m.get("price_in") not in (None, "") else "?"
        mark = lambda q: "[green]yes[/]" if ok[q] else f"[red]no[/] [dim]{(r[q].get('detail') or '')[:50]}[/]"
        t.add_row(m["id"], price, mark("noul"), mark("choice"), mark("score"), use)
        report.append({**m, "probes": r, "use": use})
    con.print(t)

    out = HERE.parent / "results" / "probe.json"
    out.parent.mkdir(exist_ok=True)
    json.dump(report, open(out, "w"), indent=1, ensure_ascii=False)
    con.print(f"details (incl. raw answers) -> {out.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
