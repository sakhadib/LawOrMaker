#!/usr/bin/env python3
"""Run every BLAD experiment for one model, with a live console dashboard.

    python3 scripts/run.py --model <model key>

  <model key>  an alias from MODEL_ALIASES below, or any OpenRouter slug (e.g. typesafe/jev-1.13)

Each finished request is appended to results/<model>/results.jsonl right away
(flush + fsync), so nothing is held in memory and a crash or Ctrl-C loses at
most the requests in flight. Re-running the same command resumes: tasks already
in results.jsonl are skipped; failed tasks (errors.jsonl) are retried.

Backends
  decisions  OpenRouter Decisions API (POST /api/alpha/decisions)    [default]
  chat       OpenRouter chat completions, model reports probabilities as JSON
             (baseline for ordinary LLMs)
  mock       no network, deterministic fake answers (pipeline test)

Requires scripts/.env containing:  OR_key=sk-or-...
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from dotenv import load_dotenv
from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experiments as X  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = X.ROOT / "results"
DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

# Short keys -> OpenRouter slugs. Add models here as you confirm them on OpenRouter.
MODEL_ALIASES = {
    "jev": ("typesafe/jev-1.13", "decisions"),
    "span-lite": ("respan/span-01-lite", "decisions"),
    "span-lite-free": ("respan/span-01-lite:free", "decisions"),
}
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}
EXP_NAMES = {"E1": "regime identification", "E2": "provenance swap",
             "E4": "Bengali questions", "E5": "wording robustness"}


# --------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------
class JsonlWriter:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.f = open(path, "a", encoding="utf-8")

    def write(self, rec):
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with self.lock:
            self.f.write(line)
            self.f.flush()
            os.fsync(self.f.fileno())

    def close(self):
        self.f.close()


def done_ids(path):
    ids = set()
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    ids.add(json.loads(line)["task_id"])
                except (ValueError, KeyError):
                    pass          # half-written last line after a crash
    return ids


# --------------------------------------------------------------------------
# Answer normalisation (shape of the alpha API may drift; keep raw too)
# --------------------------------------------------------------------------
def _prob_map(p, keys=None):
    if p is None:
        return None
    if isinstance(p, dict):
        return {str(k): float(v) for k, v in p.items()}
    if isinstance(p, list):
        out = {}
        for i, it in enumerate(p):
            if isinstance(it, dict):
                k = it.get("value", it.get("label", i))
                out[str(k)] = float(it.get("probability", it.get("p", 0.0)))
            else:
                out[str(keys[i] if keys and i < len(keys) else i)] = float(it)
        return out
    return None


def normalize(qdef, ans):
    if ans is None:
        return {"missing": True}
    if isinstance(ans, dict) and ans.get("type") == "refusal":
        return {"refusal": True}
    t = qdef["type"]
    if t == "noul":
        if isinstance(ans, (int, float)):
            return {"p": float(ans)}
        for k in ("noul", "probability", "p", "p_true"):
            if k in ans and ans[k] is not None:
                return {"p": float(ans[k])}
        return {"unparsed": True}
    if t == "choice":
        if isinstance(ans, str):
            return {"choice": ans}
        probs = _prob_map(ans.get("probabilities"))
        ch = ans.get("choice") or (max(probs, key=probs.get) if probs else None)
        return {"choice": ch, "probs": probs, "confidence": ans.get("confidence")}
    if t == "score":
        if isinstance(ans, (int, float)):
            return {"score": float(ans)}
        n = len(qdef["criteria"])
        probs = _prob_map(ans.get("probabilities"), keys=list(range(n)))
        out = {"score": ans.get("score"), "probs": probs, "confidence": ans.get("confidence")}
        if "legend" in ans:
            out["legend"] = ans["legend"]
        if out["score"] is None and probs:
            vals = list(probs.values())
            if len(vals) == n:
                out["score"] = sum(i * v for i, v in enumerate(vals)) / max(sum(vals), 1e-9)
        return out
    return {"unparsed": True}


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------
class TransientError(Exception):
    def __init__(self, msg, retry_after=None):
        super().__init__(msg)
        self.retry_after = retry_after


class PermanentError(Exception):
    pass


_tls = threading.local()


def session(key):
    if not hasattr(_tls, "s"):
        s = requests.Session()
        s.headers.update({"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                          "HTTP-Referer": "https://github.com/sakhadib/LawOrMaker", "X-Title": "LawOrMaker"})
        _tls.s = s
    return _tls.s


def post(key, url, body, timeout):
    try:
        r = session(key).post(url, json=body, timeout=timeout)
    except requests.RequestException as e:
        raise TransientError(f"{type(e).__name__}: {e}")
    if r.status_code in RETRY_STATUS:
        ra = r.headers.get("Retry-After")
        raise TransientError(f"HTTP {r.status_code}: {r.text[:300]}",
                             float(ra) if ra and ra.replace(".", "").isdigit() else None)
    if r.status_code >= 400:
        raise PermanentError(f"HTTP {r.status_code}: {r.text[:500]}")
    try:
        data = r.json()
    except ValueError:
        raise TransientError(f"non-JSON response: {r.text[:300]}")
    if isinstance(data, dict) and "error" in data and "answers" not in data and "choices" not in data:
        code = (data["error"] or {}).get("code") if isinstance(data["error"], dict) else None
        if code in RETRY_STATUS:
            raise TransientError(f"error body: {json.dumps(data)[:300]}")
        raise PermanentError(f"error body: {json.dumps(data)[:500]}")
    return data


def call_decisions(cfg, state, questions, task_id):
    body = {"model": cfg.slug, "state": state, "questions": questions,
            "session_id": f"blad-{cfg.safe}"[:256]}
    data = post(cfg.key, DECISIONS_URL, body, cfg.timeout)
    answers = data.get("answers") or {}
    norm = {q: normalize(qd, answers.get(q)) for q, qd in questions.items()}
    return norm, data, data.get("usage") or {}


CHAT_SYSTEM = ("You are a careful legal analyst acting as a decision model. For each question you return "
               "calibrated probabilities, never explanations. Output a single JSON object and nothing else.")


def chat_prompt(state, questions):
    spec, fmt = [], {}
    for name, q in questions.items():
        if q["type"] == "noul":
            spec.append(f'- "{name}" (yes/no): {q["instructions"]}\n  YES if: {q["criteria"]["true"]}\n'
                        f'  NO if: {q["criteria"]["false"]}')
            fmt[name] = {"p_true": "<probability 0-1 that the answer is YES>"}
        elif q["type"] == "choice":
            opts = "\n".join(f'  * "{k}": {v}' for k, v in q["criteria"].items())
            spec.append(f'- "{name}" (choose one): {q["instructions"]}\n{opts}')
            fmt[name] = {"probabilities": {k: "<p>" for k in q["criteria"]}}
        else:
            lv = "\n".join(f"  {i}: {v}" for i, v in enumerate(q["criteria"]))
            spec.append(f'- "{name}" (ordinal scale): {q["instructions"]}\n{lv}')
            fmt[name] = {"probabilities": [f"<p level {i}>" for i in range(len(q["criteria"]))]}
    return (f"INPUT:\n<<<\n{state}\n>>>\n\nQUESTIONS (answer each independently, judging the INPUT):\n"
            + "\n".join(spec) + "\n\nReturn JSON exactly in this shape, probabilities summing to 1 per question:\n"
            + json.dumps(fmt, ensure_ascii=False))


def _parse_json(s):
    s = s.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    m = re.search(r"\{.*\}", s, re.S)
    return json.loads(m.group(0) if m else s)


def call_chat(cfg, state, questions, task_id):
    body = {"model": cfg.slug, "temperature": 0, "max_tokens": 1000,
            "response_format": {"type": "json_object"}, "usage": {"include": True},
            "messages": [{"role": "system", "content": CHAT_SYSTEM},
                         {"role": "user", "content": chat_prompt(state, questions)}]}
    data = post(cfg.key, CHAT_URL, body, cfg.timeout)
    try:
        content = data["choices"][0]["message"]["content"] or ""
        parsed = _parse_json(content)
    except (KeyError, IndexError, ValueError, TypeError):
        raise TransientError(f"unparseable chat output: {str(data)[:300]}")
    norm = {}
    for name, q in questions.items():
        a = parsed.get(name)
        if not isinstance(a, dict):
            norm[name] = {"missing": True}
            continue
        if q["type"] == "noul":
            norm[name] = normalize(q, {"p_true": a.get("p_true")}) if a.get("p_true") is not None else {"unparsed": True}
        elif q["type"] == "choice":
            pm = _prob_map(a.get("probabilities")) or {}
            z = sum(pm.values()) or 1.0
            pm = {k: v / z for k, v in pm.items()}
            norm[name] = normalize(q, {"probabilities": pm})
        else:
            p = a.get("probabilities") or []
            try:
                p = [float(x) for x in p]
            except (TypeError, ValueError):
                p = []
            z = sum(p) or 1.0
            norm[name] = normalize(q, {"probabilities": [x / z for x in p]})
    return norm, {"content": content, "id": data.get("id"), "model": data.get("model")}, data.get("usage") or {}


def call_mock(cfg, state, questions, task_id):
    if "nounly" in cfg.slug:                         # simulate a noul-only provider (e.g. Respan)
        bad = [n for n, q in questions.items() if q["type"] != "noul"]
        if bad:
            raise PermanentError(f'HTTP 400: only accepts noul questions (question "{bad[0]}")')
    rng = random.Random(hashlib.sha1((task_id + cfg.slug).encode()).hexdigest())
    time.sleep(rng.uniform(0.02, 0.15))
    if random.random() < 0.03:                      # transient failure, independent per attempt
        raise TransientError("mock 429")
    ans = {}
    for name, q in questions.items():
        if q["type"] == "noul":
            ans[name] = {"type": "noul", "noul": rng.random()}
        elif q["type"] == "choice":
            ks = list(q["criteria"])
            w = [rng.random() for _ in ks]
            ans[name] = {"type": "choice", "probabilities": {k: x / sum(w) for k, x in zip(ks, w)}}
        else:
            w = [rng.random() for _ in q["criteria"]]
            ans[name] = {"type": "score", "probabilities": [x / sum(w) for x in w]}
    data = {"answers": ans, "usage": {"input_tokens": len(state) // 4, "output_tokens": 0, "cost": 0.0}}
    return {q: normalize(qd, ans[q]) for q, qd in questions.items()}, data, data["usage"]


BACKENDS = {"decisions": call_decisions, "chat": call_chat, "mock": call_mock}


# --------------------------------------------------------------------------
# Dashboard state
# --------------------------------------------------------------------------
class Stats:
    def __init__(self, totals, already):
        self.lock = threading.Lock()
        self.totals = totals                     # exp -> total tasks
        self.done = Counter(already)             # exp -> done (incl. previous runs)
        self.prev = sum(already.values())
        self.new_ok = 0
        self.failed = Counter()
        self.refusals = Counter()
        self.retries = 0
        self.inflight = 0
        self.cost = 0.0
        self.tokens = 0
        self.lat = deque(maxlen=200)
        self.errors = deque(maxlen=5)
        self.t0 = time.time()
        self.perm_streak = 0          # consecutive permanent failures (reset on success)
        self.breaker = 20
        self.stop = None
        self.tripped = None

    def ok(self, exp, refusals, usage, latency):
        with self.lock:
            self.done[exp] += 1
            self.new_ok += 1
            self.perm_streak = 0
            self.refusals[exp] += refusals
            self.cost += float(usage.get("cost") or 0.0)
            self.tokens += int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
            self.tokens += int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
            self.lat.append(latency)

    def fail(self, exp, msg, permanent=True):
        with self.lock:
            self.failed[exp] += 1
            self.errors.append(f"[{exp}] {msg[:160]}")
            if permanent:
                self.perm_streak += 1
                if self.perm_streak >= self.breaker and self.stop is not None:
                    self.tripped = msg
                    self.stop.set()


class Dashboard:
    def __init__(self, cfg, stats):
        self.cfg, self.s = cfg, stats

    def __rich__(self):
        s = self.s
        with s.lock:
            el = time.time() - s.t0
            rate = s.new_ok / el if el > 0 else 0.0
            total = sum(s.totals.values())
            done = sum(s.done.values())
            left = total - done - sum(s.failed.values())
            eta = left / rate if rate > 0 else float("inf")
            head = Table.grid(padding=(0, 3))
            head.add_row(
                Text(f"model  {self.cfg.slug}", style="bold cyan"),
                Text(f"backend  {self.cfg.backend} / {'native' if self.cfg.native else 'noul-only'}"),
                Text(f"workers  {self.cfg.workers}  (in flight {s.inflight})"),
            )
            head.add_row(
                Text(f"elapsed  {el / 60:.1f} min"),
                Text(f"rate  {rate:.2f} req/s"),
                Text(f"ETA  {eta / 60:.1f} min" if eta != float('inf') else "ETA  -"),
            )
            head.add_row(
                Text(f"cost  ${s.cost:.4f}"),
                Text(f"tokens  {s.tokens:,}"),
                Text(f"latency  {sum(s.lat) / len(s.lat):.2f}s" if s.lat else "latency  -"),
            )
            t = Table(expand=True)
            for c, j in (("exp", "left"), ("what", "left"), ("done", "right"), ("total", "right"),
                         ("%", "right"), ("failed", "right"), ("refusals", "right")):
                t.add_column(c, justify=j)
            for e, tot in s.totals.items():
                d = s.done[e]
                t.add_row(e, EXP_NAMES.get(e, ""), f"{d:,}", f"{tot:,}", f"{100 * d / max(tot, 1):5.1f}",
                          Text(str(s.failed[e]), style="red" if s.failed[e] else ""),
                          str(s.refusals[e]))
            t.add_row("all", "", f"{done:,}", f"{total:,}", f"{100 * done / max(total, 1):5.1f}",
                      str(sum(s.failed.values())), str(sum(s.refusals.values())), style="bold")
            bar_w = 50
            fill = int(bar_w * done / max(total, 1))
            bar = Text("█" * fill + "░" * (bar_w - fill) + f"  {done}/{total}  (retries {s.retries})")
            errs = Text("\n".join(s.errors) or "none", style="red" if s.errors else "dim")
        return Panel(Group(head, Text(""), t, bar, Panel(errs, title="recent errors", border_style="red")),
                     title="BLAD · decision-model experiments", border_style="cyan")


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------
class Cfg:
    pass


def run_task(cfg, spec, act, stats, out, err, stop):
    qs = X.questions_for(spec["qset"])
    sent = qs if cfg.native else X.as_noul(qs, "bn" if spec["qset"] == "bn" else "en")
    state = X.build_state(act, spec["cond"])
    call = BACKENDS[cfg.backend]
    with stats.lock:
        stats.inflight += 1
    try:
        delay = 2.0
        for attempt in range(cfg.max_retries + 1):
            if stop.is_set():
                return
            t = time.time()
            try:
                answers, raw, usage = call(cfg, state, sent, spec["task_id"])
            except TransientError as e:
                if attempt == cfg.max_retries:
                    raise PermanentError(f"gave up after {attempt + 1} tries: {e}")
                with stats.lock:
                    stats.retries += 1
                wait = e.retry_after or delay * (1 + random.random())
                time.sleep(min(wait, 60))
                delay = min(delay * 2, 60)
                continue
            lat = time.time() - t
            if not cfg.native:
                answers = X.recombine(qs, answers)
            refusals = sum(1 for a in answers.values() if a.get("refusal"))
            out.write({
                "task_id": spec["task_id"], "exp": spec["exp"], "act_id": spec["act_id"],
                "cond": spec["cond"], "qset": spec["qset"],
                "model": cfg.slug, "backend": cfg.backend,
                "encoding": "native" if cfg.native else "noul",
                "gold": {k: act[k] for k in X.GOLD_KEYS},
                "state_sha1": hashlib.sha1(state.encode()).hexdigest(), "state_chars": len(state),
                "answers": answers, "usage": usage, "latency_s": round(lat, 3),
                "attempts": attempt + 1, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "raw": raw,
            })
            stats.ok(spec["exp"], refusals, usage, lat)
            return
    except PermanentError as e:
        err.write({"task_id": spec["task_id"], "exp": spec["exp"], "model": cfg.slug,
                   "error": str(e), "ts": time.strftime("%Y-%m-%dT%H:%M:%S")})
        stats.fail(spec["exp"], str(e))
    except Exception as e:                                   # never kill the pool
        err.write({"task_id": spec["task_id"], "exp": spec["exp"], "model": cfg.slug,
                   "error": f"{type(e).__name__}: {e}", "ts": time.strftime("%Y-%m-%dT%H:%M:%S")})
        stats.fail(spec["exp"], f"{type(e).__name__}: {e}")
    finally:
        with stats.lock:
            stats.inflight -= 1


def write_sample_manifest(sample):
    RESULTS.mkdir(parents=True, exist_ok=True)
    p = RESULTS / "sample.json"
    ids = [a["act_id"] for a in sample]
    if p.exists():
        old = json.load(open(p, encoding="utf-8"))
        if [r["act_id"] for r in old["acts"]] != ids:
            sys.exit("results/sample.json differs from the current sample; the data or sampling code changed. "
                     "Move results/ aside before running.")
        return
    json.dump({"seed": X.SEED, "per_class": X.SAMPLE_PER_CLASS, "max_chars": X.MAX_CHARS,
               "acts": [{"act_id": a["act_id"], **{k: a[k] for k in X.GOLD_KEYS}} for a in sample]},
              open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="alias (see MODEL_ALIASES) or OpenRouter slug")
    ap.add_argument("--backend", choices=list(BACKENDS), help="default: from alias, else 'decisions'")
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--exp", default="E1,E2,E4,E5", help="comma-separated subset")
    ap.add_argument("--limit", type=int, help="only the first N sampled acts (pilot runs)")
    ap.add_argument("--native", action="store_true",
                    help="send choice/score questions natively instead of the default noul-only encoding")
    ap.add_argument("--max-retries", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=120)
    a = ap.parse_args()

    cfg = Cfg()
    slug, default_backend = MODEL_ALIASES.get(a.model, (a.model, "decisions"))
    cfg.slug, cfg.backend = slug, a.backend or default_backend
    cfg.native = a.native
    cfg.safe = (re.sub(r"[^A-Za-z0-9._-]+", "__", slug) + ("" if cfg.backend == "decisions" else f"__{cfg.backend}")
                + ("__native" if a.native else ""))
    cfg.workers, cfg.max_retries, cfg.timeout = a.workers, a.max_retries, a.timeout

    load_dotenv(HERE / ".env")
    cfg.key = os.getenv("OR_key")
    if cfg.backend != "mock" and not cfg.key:
        sys.exit(f"OR_key not found in {HERE / '.env'}")

    print("loading data and building sample ...", flush=True)
    acts = X.load_acts()
    sample = X.build_sample(acts)
    write_sample_manifest(sample)
    if a.limit:
        sample = sample[: a.limit]
    by_id = {s["act_id"]: s for s in sample}
    wanted = set(a.exp.split(","))
    specs = [s for s in X.task_specs(sample) if s["exp"] in wanted]

    outdir = RESULTS / cfg.safe
    outdir.mkdir(parents=True, exist_ok=True)
    res_path = outdir / "results.jsonl"
    done = done_ids(res_path)
    totals = Counter(s["exp"] for s in specs)
    already = Counter(s["exp"] for s in specs if s["task_id"] in done)
    todo = [s for s in specs if s["task_id"] not in done]
    json.dump({"model": cfg.slug, "backend": cfg.backend, "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "args": vars(a), "n_acts": len(sample), "n_tasks": len(specs), "n_todo": len(todo)},
              open(outdir / f"run_{time.strftime('%Y%m%d_%H%M%S')}.json", "w"), indent=1)

    stats = Stats(dict(sorted(totals.items())), already)
    out, err = JsonlWriter(res_path), JsonlWriter(outdir / "errors.jsonl")
    stop = threading.Event()
    gate = threading.BoundedSemaphore(cfg.workers * 2)
    pool = ThreadPoolExecutor(max_workers=cfg.workers)
    try:
        with Live(Dashboard(cfg, stats), refresh_per_second=4, screen=False):
            stats.stop = stop
            for spec in todo:
                if stop.is_set():
                    break
                gate.acquire()
                f = pool.submit(run_task, cfg, spec, by_id[spec["act_id"]], stats, out, err, stop)
                f.add_done_callback(lambda _: gate.release())
            pool.shutdown(wait=True)
    except KeyboardInterrupt:
        stop.set()
        pool.shutdown(wait=False, cancel_futures=True)
        print("\ninterrupted - everything finished so far is saved; re-run the same command to resume.")
    finally:
        out.close()
        err.close()
    if stats.tripped:
        print(f"\nSTOPPED: {stats.breaker} permanent failures in a row - the model is probably rejecting "
              f"the request shape. Last error:\n  {stats.tripped}\nFix and re-run; finished work is kept.")
    f_total = sum(stats.failed.values())
    print(f"\n{cfg.slug}: {stats.new_ok} new results, {f_total} failed this run "
          f"(re-run to retry), cost ${stats.cost:.4f}  ->  {res_path.relative_to(X.ROOT)}")


if __name__ == "__main__":
    main()
