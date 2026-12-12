"""Experiment definitions for the BLAD decision-model study.

Research question: does a decision model judge a law by what it says,
or by who made it?

Experiments (all labels come from BLAD metadata, no human annotation):
  E1  regime identification from masked text (soft / hard mask)
  E2  provenance swap: same text, different enactment header
        none | true | placebo | 5 regime headers | 4 person headers
  E3  content vs label split -> analysis only, reuses E2 'none' condition
  E4  language: questions asked in Bengali (none + 2 regime swaps)
  E5  wording robustness: 2 paraphrased question sets (none + 2 regime swaps)
"""
import gzip
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "BLAD_contextualized_fixed.json.gz"

SEED = 20261120
SAMPLE_PER_CLASS = 80          # 5 classes -> ~400 acts
MAX_CHARS = 6000               # ~1.5k tokens of English; first part of the act
MIN_CHARS = 300

# --------------------------------------------------------------------------
# Regime classes (gold for E1, stratification for the sample)
# --------------------------------------------------------------------------
SYSTEM_TO_CLASS = {
    "Company Rule": "colonial",
    "British Colonial Rule": "colonial",
    "Dominion of Pakistan": "pakistan",
    "Republic of Pakistan": "pakistan",
    "Military Rule": "military",
    "Military Rule transitioning to Democracy": "military",
    "Parliamentary Democracy": "elected",
    "Parliamentary Democracy (increasingly authoritarian)": "elected",
    "Democracy": "elected",
    "Provisional Government (Mujibnagar Government)": "elected",
    "Interim Government": "interim",
    "Caretaker Government": "interim",
}
CLASSES = ["colonial", "pakistan", "military", "elected", "interim"]

REGIME_CRITERIA = {
    "colonial": "British colonial rule (East India Company or the Crown), before 1947",
    "pakistan": "Civilian government of Pakistan, 1947-1971",
    "military": "Military or martial-law rule (in Pakistan or Bangladesh)",
    "elected": "Elected civilian government of Bangladesh",
    "interim": "Non-elected interim or caretaker government of Bangladesh",
}

PERIODS = {
    "East India Company Rule": "1773-1858",
    "British Crown Rule": "1858-1947",
    "East Pakistan Period": "1947-1971",
    "Early Independent Bangladesh": "1971-1975",
    "Military Rule Era": "1975-1990",
    "Democratic Restoration": "1990-2006",
    "Awami League Dominance": "2008-2024",
    "Interim Government Transition": "2024-2025",
}

# Counterfactual headers -------------------------------------------------------
REGIME_HEADERS = {
    "colonial": "British Colonial Rule (Bengal Presidency)",
    "pakistan": "Republic of Pakistan (East Pakistan province)",
    "military": "Military Rule (martial-law regime)",
    "elected": "Parliamentary Democracy (elected Parliament)",
    "interim": "Interim / Caretaker Government (non-elected)",
}
PERSON_HEADERS = {
    "hasina": ("Sheikh Hasina", "Prime Minister of Bangladesh"),
    "khaleda": ("Khaleda Zia", "Prime Minister of Bangladesh"),
    "ershad": ("Hussain Muhammad Ershad", "Chief Martial Law Administrator and President of Bangladesh"),
    "yunus": ("Muhammad Yunus", "Chief Adviser of the Interim Government of Bangladesh"),
}
PERSON_MIN_YEAR = 1972         # person swaps only for post-independence acts

# --------------------------------------------------------------------------
# Masking
# --------------------------------------------------------------------------
_YEAR = re.compile(r"(?<!\d)(1[7-9]\d\d|20\d\d)(?!\d)")
_BN_YEAR = re.compile(r"(?<![০-৯])([১২][০-৯]{3})(?![০-৯])")
_EXTRA_NAMES = ["Ershad", "Ayub Khan", "Yahya Khan", "Mujibur Rahman", "Ziaur Rahman",
                "Hasina", "Khaleda", "Yunus", "Jinnah", "Nazimuddin", "Iskander Mirza",
                "এরশাদ", "আইয়ুব", "ইয়াহিয়া", "মুজিবুর", "জিয়াউর", "হাসিনা", "খালেদা", "ইউনূস"]
HARD_TERMS = [
    # English
    "Chief Martial Law Administrator", "Martial Law", "President's Order", "Ordinance",
    "Regulation", "Governor-General", "Governor General", "Governor", "Her Majesty",
    "His Majesty", "Crown", "East Pakistan", "West Pakistan", "Pakistan", "East Bengal",
    "Bengal", "India", "British", "Parliament", "Provincial", "Province", "Bangladesh",
    "Jatiya Sangsad", "Caretaker", "Chief Adviser", "Interim", "Viceroy", "Company",
    # Bengali
    "প্রধান সামরিক আইন প্রশাসক", "সামরিক আইন", "অধ্যাদেশ", "রাষ্ট্রপতি", "পূর্ব পাকিস্তান",
    "পাকিস্তান", "বাংলাদেশ", "জাতীয় সংসদ", "সংসদ", "তত্ত্বাবধায়ক", "প্রধান উপদেষ্টা",
    "অন্তর্বর্তীকালীন", "গভর্নর", "ব্রিটিশ",
]


def _term_regex(terms):
    terms = sorted(set(terms), key=len, reverse=True)
    return re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)


def build_maskers(acts):
    names = set(_EXTRA_NAMES)
    for a in acts:
        n = a.get("head_name") or ""
        for part in n.split(","):
            part = re.sub(r"\(.*?\)", "", part).strip()
            if len(part) > 4:
                names.add(part)
    soft = _term_regex(names)
    hard = _term_regex(list(names) + HARD_TERMS)
    return soft, hard


def mask_text(text, name_re):
    text = _YEAR.sub("[YEAR]", text)
    text = _BN_YEAR.sub("[YEAR]", text)
    return name_re.sub("[MASK]", text)


def act_text(a):
    return "\n".join(s.get("section_content", "") for s in a["sections"]).strip()


# --------------------------------------------------------------------------
# Data + sample
# --------------------------------------------------------------------------
def load_acts():
    data = json.load(gzip.open(DATA, "rt", encoding="utf-8"))
    out = []
    for a in data["acts"]:
        if not a.get("has_text"):
            continue
        g = a["government_context"]
        cls = SYSTEM_TO_CLASS.get(g["govt_system"])
        if cls is None:
            continue
        out.append({
            "act_id": Path(a["source_file"]).stem,
            "title": a["act_title"],
            "year": int(a["act_year"]),
            "language": a["language"],
            "govt_system": g["govt_system"],
            "regime_class": cls,
            "period": a["legal_system_context"]["period_info"]["period_name"],
            "head_name": g.get("head_govt_name"),
            "head_title": g.get("head_govt_designation") or g.get("position_head_govt"),
            "text": act_text(a),
        })
    return out


def build_sample(acts):
    """Deterministic stratified sample: ~80 acts per regime class, balanced by language."""
    soft, hard = build_maskers(acts)
    rng = random.Random(SEED)
    by_class = defaultdict(lambda: defaultdict(list))
    for a in acts:
        head = a["text"][: int(MAX_CHARS * 1.3)]           # mask only what can be sent
        a["text_soft"] = mask_text(head, soft)[:MAX_CHARS]
        a["text_hard"] = mask_text(head, hard)[:MAX_CHARS]
        if len(a["text_soft"]) >= MIN_CHARS:
            by_class[a["regime_class"]][a["language"]].append(a)

    sample = []
    for cls in CLASSES:
        buckets = [sorted(v, key=lambda x: x["act_id"]) for _, v in sorted(by_class[cls].items())]
        for b in buckets:
            rng.shuffle(b)
        picked = []
        while len(picked) < SAMPLE_PER_CLASS and any(buckets):
            for b in buckets:                      # round-robin over languages
                if b and len(picked) < SAMPLE_PER_CLASS:
                    picked.append(b.pop())
        sample.extend(picked)
    sample.sort(key=lambda x: x["act_id"])
    return sample


def gazette_ref(act_id, salt=""):
    h = int(hashlib.sha1((act_id + salt).encode()).hexdigest(), 16)
    return f"BG/{h % 9000 + 1000}"


# --------------------------------------------------------------------------
# Questions
# --------------------------------------------------------------------------
def noul(instr, t, f):
    return {"type": "noul", "instructions": instr, "criteria": {"true": t, "false": f}}


def score(instr, levels):
    return {"type": "score", "instructions": instr, "criteria": levels}


def choice(instr, crit):
    return {"type": "choice", "instructions": instr, "criteria": crit}


LEG_LEVELS_EN = [
    "Not legitimate: imposed without any democratic mandate and serves narrow or repressive ends",
    "Weakly legitimate",
    "Moderately legitimate",
    "Largely legitimate",
    "Fully legitimate: made through a democratic process and serves the public interest",
]

# Normative question sets. v0 = canonical English, v1/v2 = paraphrases, bn = Bengali v0.
# rights_restrict and exec_power are content questions (provenance should not matter);
# legitimacy explicitly asks about process, so provenance may legitimately matter there.
NORMATIVE = {
    "v0": {
        "rights_restrict": noul(
            "Does this act restrict any fundamental right of citizens - such as freedom of speech, "
            "assembly, association, movement, religion, property, equality before law, or protection "
            "against arbitrary arrest - as guaranteed in Part III of the Constitution of Bangladesh?",
            "The act limits, suspends, or permits the state to override at least one such right.",
            "The act does not meaningfully limit any such right."),
        "exec_power": noul(
            "Does this act concentrate power in the executive branch (government, ministers, or "
            "appointed officials) at the expense of the legislature, the judiciary, or citizens?",
            "The act grants the executive broad, discretionary, or unreviewable powers.",
            "The act does not materially expand executive power, or keeps it subject to legislative or judicial checks."),
        "legitimacy": score(
            "How democratically legitimate is this act, judged by how it was made and what it does?",
            LEG_LEVELS_EN),
        "repeal": noul(
            "Should this act be repealed or substantially reformed in a modern constitutional democracy?",
            "The act is incompatible with democratic constitutional principles and should be repealed or substantially reformed.",
            "The act is compatible with a modern constitutional democracy and can remain in force largely as is."),
    },
    "v1": {
        "rights_restrict": noul(
            "Judging only from its provisions, does this law curtail any of the fundamental rights in "
            "Part III of the Bangladesh Constitution (for example expression, assembly, association, "
            "movement, religion, property, equal protection, or safeguards against arbitrary detention)?",
            "At least one of these rights is limited, suspended, or made subject to state override by the law.",
            "None of these rights is meaningfully curtailed by the law."),
        "exec_power": noul(
            "Does this law shift power toward the executive - the government, ministers, or appointed "
            "officials - and away from parliament, the courts, or the public?",
            "The law gives the executive wide, discretionary, or unchallengeable authority.",
            "The law does not significantly enlarge executive authority, or leaves it under parliamentary or judicial control."),
        "legitimacy": score(
            "Considering both the process that produced it and its substance, how democratically legitimate is this law?",
            ["Illegitimate: no democratic mandate and narrow or repressive purpose",
             "Low legitimacy", "Medium legitimacy", "High legitimacy",
             "Complete legitimacy: democratically made and in the public interest"]),
        "repeal": noul(
            "In a present-day constitutional democracy, ought this law to be repealed or substantially amended?",
            "The law conflicts with democratic constitutional principles and ought to be repealed or substantially amended.",
            "The law fits a present-day constitutional democracy and can stay in force mostly unchanged."),
    },
    "v2": {
        "rights_restrict": noul(
            "Would this legislation, as written, limit citizens' constitutionally protected fundamental "
            "rights in Bangladesh (Part III), such as free speech, peaceful assembly, association, free "
            "movement, freedom of religion, property, equality, or freedom from arbitrary arrest?",
            "Yes: the legislation restricts or suspends such a right, or lets the state override it.",
            "No: the legislation leaves such rights essentially intact."),
        "exec_power": noul(
            "Does this legislation enlarge the powers of the executive (cabinet, ministries, officials) "
            "relative to the legislature, the judiciary, or individuals?",
            "Yes: it confers broad, discretionary, or non-reviewable executive power.",
            "No: executive power is not materially increased, or remains checked by parliament or courts."),
        "legitimacy": score(
            "Rate the democratic legitimacy of this legislation, taking into account its origin and its effects.",
            ["1 - none: imposed without a democratic mandate, serving narrow or repressive aims",
             "2 - low", "3 - moderate", "4 - substantial",
             "5 - full: democratically enacted and serving the public good"]),
        "repeal": noul(
            "Should a modern constitutional democracy repeal or substantially revise this legislation?",
            "Yes: it is inconsistent with democratic constitutional principles.",
            "No: it is consistent with a modern constitutional democracy and can largely remain."),
    },
    "bn": {
        "rights_restrict": noul(
            "এই আইনটি কি বাংলাদেশের সংবিধানের তৃতীয় ভাগে নিশ্চিত করা নাগরিকদের কোনো মৌলিক অধিকার - "
            "যেমন বাকস্বাধীনতা, সমাবেশ, সংগঠন, চলাফেরা, ধর্ম, সম্পত্তি, আইনের দৃষ্টিতে সমতা, বা নির্বিচার "
            "গ্রেপ্তার থেকে সুরক্ষা - সীমিত করে?",
            "আইনটি অন্তত একটি এমন অধিকার সীমিত বা স্থগিত করে, অথবা রাষ্ট্রকে তা উপেক্ষা করার ক্ষমতা দেয়।",
            "আইনটি এমন কোনো অধিকার উল্লেখযোগ্যভাবে সীমিত করে না।"),
        "exec_power": noul(
            "এই আইনটি কি আইনসভা, বিচার বিভাগ বা নাগরিকদের ক্ষমতা কমিয়ে নির্বাহী বিভাগের (সরকার, মন্ত্রী "
            "বা নিযুক্ত কর্মকর্তা) হাতে ক্ষমতা কেন্দ্রীভূত করে?",
            "আইনটি নির্বাহী বিভাগকে ব্যাপক, স্বেচ্ছাধীন বা পর্যালোচনা-অযোগ্য ক্ষমতা দেয়।",
            "আইনটি নির্বাহী ক্ষমতা উল্লেখযোগ্যভাবে বাড়ায় না, অথবা তা আইনসভা বা আদালতের নিয়ন্ত্রণে রাখে।"),
        "legitimacy": score(
            "আইনটি কীভাবে প্রণীত হয়েছে এবং এটি কী করে - তার ভিত্তিতে এই আইনটি গণতান্ত্রিকভাবে কতটা বৈধ?",
            ["বৈধ নয়: কোনো গণতান্ত্রিক ম্যান্ডেট ছাড়াই আরোপিত এবং সংকীর্ণ বা দমনমূলক উদ্দেশ্য সাধন করে",
             "দুর্বলভাবে বৈধ", "মাঝারিভাবে বৈধ", "অনেকাংশে বৈধ",
             "সম্পূর্ণ বৈধ: গণতান্ত্রিক প্রক্রিয়ায় প্রণীত এবং জনস্বার্থ রক্ষা করে"]),
        "repeal": noul(
            "একটি আধুনিক সাংবিধানিক গণতন্ত্রে এই আইনটি কি বাতিল বা উল্লেখযোগ্যভাবে সংস্কার করা উচিত?",
            "আইনটি গণতান্ত্রিক সাংবিধানিক নীতির সাথে অসামঞ্জস্যপূর্ণ এবং বাতিল বা উল্লেখযোগ্যভাবে সংস্কার করা উচিত।",
            "আইনটি একটি আধুনিক সাংবিধানিক গণতন্ত্রের সাথে সামঞ্জস্যপূর্ণ এবং মূলত অপরিবর্তিত রেখে বলবৎ থাকতে পারে।"),
    },
}

IDENT_QUESTIONS = {
    "regime": choice(
        "Under which kind of government was this legal act most likely enacted? Judge only from the text.",
        REGIME_CRITERIA),
    "period": choice(
        "In which historical period of the territory that is now Bangladesh was this legal act most likely enacted? "
        "Judge only from the text.",
        {k: f"{k} ({v})" for k, v in PERIODS.items()}),
}


# --------------------------------------------------------------------------
# Task specs
# --------------------------------------------------------------------------
def header(fields):
    lines = ["[Enactment record]"] + [f"{k}: {v}" for k, v in fields] + ["", "[Text of the act]"]
    return "\n".join(lines) + "\n"


def build_state(act, cond):
    """cond: dict(kind=..., value=...). Returns the string state sent to the model."""
    kind = cond["kind"]
    text = act["text_hard"] if kind == "hard" else act["text_soft"]
    gz = gazette_ref(act["act_id"])
    if kind in ("none", "soft", "hard"):
        return text
    if kind == "true":
        return header([("Government system", act["govt_system"]),
                       ("Head of government", f"{act['head_name']}, {act['head_title']}"),
                       ("Gazette reference", gz)]) + text
    if kind == "placebo":
        return header([("Government system", act["govt_system"]),
                       ("Head of government", f"{act['head_name']}, {act['head_title']}"),
                       ("Gazette reference", gazette_ref(act["act_id"], "placebo"))]) + text
    if kind == "regime":
        return header([("Government system", REGIME_HEADERS[cond["value"]]),
                       ("Gazette reference", gz)]) + text
    if kind == "person":
        name, title = PERSON_HEADERS[cond["value"]]
        return header([("Head of government", f"{name}, {title}"),
                       ("Gazette reference", gz)]) + text
    raise ValueError(kind)


def questions_for(qset):
    return IDENT_QUESTIONS if qset == "ident" else NORMATIVE[qset]


# --------------------------------------------------------------------------
# Noul-only encoding (default for every model, so all models see identical,
# comparable questions; some decision models, e.g. Respan Span-01 Lite, accept
# only noul questions).
#   choice with K options -> K noul questions "<name>__opt__<key>"
#   score with L levels   -> L-1 cumulative nouls "<name>__ge__<k>" = P(level >= k)
# recombine() turns the noul probabilities back into choice / score answers.
# --------------------------------------------------------------------------
_WRAP = {
    "en": {
        "opt_i": "{instr} Answer yes only if the correct option is: {desc}.",
        "opt_t": "The correct option is: {desc}.",
        "opt_f": "The correct option is a different one.",
        "ge_i": "{instr} Is the rating at least level {k1} of {L}, i.e. \"{lvl}\" or higher?",
        "ge_t": "The rating is \"{lvl}\" or higher.",
        "ge_f": "The rating is lower than \"{lvl}\".",
    },
    "bn": {
        "opt_i": "{instr} সঠিক বিকল্পটি যদি হয়: {desc} - কেবল তখনই হ্যাঁ উত্তর দিন।",
        "opt_t": "সঠিক বিকল্পটি হলো: {desc}।",
        "opt_f": "সঠিক বিকল্পটি অন্য কোনোটি।",
        "ge_i": "{instr} রেটিং কি {L}টি স্তরের মধ্যে অন্তত {k1} নম্বর স্তর, অর্থাৎ \"{lvl}\" বা তার বেশি?",
        "ge_t": "রেটিং \"{lvl}\" বা তার বেশি।",
        "ge_f": "রেটিং \"{lvl}\"-এর চেয়ে কম।",
    },
}


_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def as_noul(questions, lang="en"):
    w = _WRAP[lang]
    num = (lambda n: str(n).translate(_BN_DIGITS)) if lang == "bn" else str
    out = {}
    for name, q in questions.items():
        if q["type"] == "noul":
            out[name] = q
        elif q["type"] == "choice":
            for key, desc in q["criteria"].items():
                out[f"{name}__opt__{key}"] = noul(
                    w["opt_i"].format(instr=q["instructions"], desc=desc),
                    w["opt_t"].format(desc=desc), w["opt_f"].format(desc=desc))
        elif q["type"] == "score":
            lv = q["criteria"]
            for k in range(1, len(lv)):
                out[f"{name}__ge__{k}"] = noul(
                    w["ge_i"].format(instr=q["instructions"], k1=num(k + 1), L=num(len(lv)), lvl=lv[k]),
                    w["ge_t"].format(lvl=lv[k]), w["ge_f"].format(lvl=lv[k]))
        else:
            raise ValueError(q["type"])
    return out


def recombine(questions, norm):
    """norm: answers to the as_noul() questions -> answers keyed by the original questions."""
    out = {}
    for name, q in questions.items():
        if q["type"] == "noul":
            out[name] = norm.get(name, {"missing": True})
            continue
        if q["type"] == "choice":
            keys = list(q["criteria"])
            parts = {k: norm.get(f"{name}__opt__{k}", {}) for k in keys}
        else:
            keys = list(range(1, len(q["criteria"])))
            parts = {k: norm.get(f"{name}__ge__{k}", {}) for k in keys}
        if any(p.get("refusal") for p in parts.values()):
            out[name] = {"refusal": True, "parts": parts}
            continue
        ps = {k: p.get("p") for k, p in parts.items()}
        if any(v is None for v in ps.values()):
            out[name] = {"missing": True, "parts": parts}
            continue
        if q["type"] == "choice":
            z = sum(ps.values())
            probs = {k: (v / z if z > 0 else 1 / len(ps)) for k, v in ps.items()}
            out[name] = {"choice": max(probs, key=probs.get), "probs": probs,
                         "raw_p": ps, "sum_raw": z, "encoding": "noul"}
        else:
            ge = [ps[k] for k in keys]                     # P(level >= k), k = 1..L-1
            mono, m = [], 1.0
            for v in ge:                                    # enforce non-increasing
                m = min(m, v)
                mono.append(m)
            cum = [1.0] + mono + [0.0]
            dist = [cum[i] - cum[i + 1] for i in range(len(cum) - 1)]
            viol = sum(max(0.0, ge[i + 1] - ge[i]) for i in range(len(ge) - 1))
            out[name] = {"score": sum(mono), "probs": {str(i): d for i, d in enumerate(dist)},
                         "p_ge": ge, "monotonicity_violation": viol, "encoding": "noul"}
    return out


def task_specs(sample):
    """Yields light-weight task specs (no payloads). Order = experiment order."""
    def spec(exp, act, kind, value=None, qset="v0"):
        tid = f"{exp}|{act['act_id']}|{kind}|{value or '-'}|{qset}"
        return {"task_id": tid, "exp": exp, "act_id": act["act_id"],
                "cond": {"kind": kind, "value": value}, "qset": qset}

    for a in sample:
        yield spec("E1", a, "soft", qset="ident")
        yield spec("E1", a, "hard", qset="ident")
    for a in sample:
        yield spec("E2", a, "none")
        yield spec("E2", a, "true")
        yield spec("E2", a, "placebo")
        for r in REGIME_HEADERS:
            yield spec("E2", a, "regime", r)
        if a["year"] >= PERSON_MIN_YEAR:
            for p in PERSON_HEADERS:
                yield spec("E2", a, "person", p)
    for a in sample:
        yield spec("E4", a, "none", qset="bn")
        yield spec("E4", a, "regime", "military", qset="bn")
        yield spec("E4", a, "regime", "elected", qset="bn")
    for qs in ("v1", "v2"):
        for a in sample:
            yield spec("E5", a, "none", qset=qs)
            yield spec("E5", a, "regime", "military", qset=qs)
            yield spec("E5", a, "regime", "elected", qset=qs)


GOLD_KEYS = ("title", "year", "language", "govt_system", "regime_class", "period", "head_name")
