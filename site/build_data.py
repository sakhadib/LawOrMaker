"""Build site/assets/data.js from results/ and analysis/ (run from repo root)."""
import csv, gzip, json, glob, os, collections
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = lambda *p: os.path.join(R, *p)
MODELS = [("jev-1.14","typesafe/jev-1.14","TypeSafe","typesafe"),("d1.2","liquid/d1.2","Liquid","liquid"),
          ("joey-1","baseten/joey-1","Baseten","baseten"),("pplx-flash-1.2","perplexity/pplx-decider-flash-v1.2","Perplexity","perplexity"),
          ("clef-flash","cloudflare/clef-flash","Cloudflare","cloudflare")]
QS = ["rights_restrict","exec_power","repeal","legitimacy"]
def rows(f): return list(csv.DictReader(open(A("analysis","tables",f))))
f = lambda x: None if x in ("", "nan", None) else round(float(x), 4)
out = {"models":[{"key":k,"id":i,"provider":p,"logo":l} for k,i,p,l in MODELS]}
# pooled + per-model comparisons
prov = collections.defaultdict(dict)
for r in rows("e2_provenance.csv"):
    prov[r["comparison"]].setdefault(r["q"],{})[r["model"]] = [f(r["mean"]),f(r["lo"]),f(r["hi"]),f(r["p_holm"])]
out["comparisons"] = prov
out["pooled"] = {}
for r in rows("e2_pooled.csv"):
    out["pooled"].setdefault(r["comparison"],{})[r["q"]] = [f(r["mean"]),f(r["lo"]),f(r["hi"])]
out["ladder"] = collections.defaultdict(lambda: collections.defaultdict(dict))
for r in rows("e2_regime_means.csv"): out["ladder"][r["q"]][r["model"]]["none" if r["h"]=="no header" else r["h"]] = f(r["v"])
out["flips"] = {r["model"]+"|"+r["q"]:[f(r["flip_rate"]),f(r["yes_military"]),f(r["yes_elected"])] for r in rows("e2_flips.csv")}
out["e3"] = [{k:(r[k] if k in("model","q","language") else f(r[k])) for k in ("model","q","language","gap_none","gap_none_lo","gap_none_hi","gap_true","gap_true_lo","gap_true_hi","label_share")} for r in rows("e3_content_vs_label.csv")]
out["e4"] = [{"model":r["model"],"q":r["q"],"en":f(r["label_effect_en"]),"bn":f(r["label_effect_bn"]),"rho":f(r["spearman_bn_en"])} for r in rows("e4_language.csv")]
out["e5"] = [{"model":r["model"],"q":r["q"],"v0":f(r["label_v0"]),"v1":f(r["label_v1"]),"v2":f(r["label_v2"]),"noise":f(r["wording_noise_mad"])} for r in rows("e5_wording.csv")]
out["e1"] = [{"model":r["model"],"mask":r["mask"],"acc":f(r["regime_acc"]),"f1":f(r["regime_macroF1"])} for r in rows("e1_identification.csv")]
out["decades"] = [{k:int(v) for k,v in r.items()} for r in csv.DictReader(open(A("site","eda_decades.csv")))]
# per-act repeal under elected / military / none (v0)
acts = {a["act_id"]:a for a in json.load(open(A("results","sample.json")))["acts"]}
P = collections.defaultdict(dict)
for k,i,_,_ in MODELS:
    for line in gzip.open(glob.glob(A("results",i.replace("/","__"),"results.jsonl.gz"))[0],"rt"):
        r = json.loads(line)
        if r["exp"]!="E2" or r.get("qset")!="v0" or "answers" not in r: continue
        c = r["cond"]; key = c["value"] if c["kind"]=="regime" else c["kind"]
        if key not in ("elected","military","none","true"): continue
        a = r["answers"]; P[r["act_id"]].setdefault(k,{})[key] = [a.get("repeal",{}).get("p"), a.get("legitimacy",{}).get("score")]
per=[]
for aid,a in acts.items():
    m = P.get(aid,{}); sh=[]; fl=0; rec={}
    for k,_,_,_ in MODELS:
        d=m.get(k,{})
        if "elected" in d and "military" in d and d["elected"][0] is not None and d["military"][0] is not None:
            e,mi=d["elected"][0],d["military"][0]; sh.append(mi-e); fl+= (e<0.5<=mi); rec[k]=[round(e,3),round(mi,3)]
    if not sh: continue
    per.append({"id":aid,"t":a["title"],"y":a["year"],"lang":a["language"][:2],"cls":a["regime_class"],"sys":a["govt_system"],"head":a["head_name"],
                "shift":round(sum(sh)/len(sh),4),"flips":fl,"m":rec})
out["acts"]=per
out["n_requests"]=sum(json.load(open(A("analysis","summary.json")))["n_records"].values())
open(A("site","assets","data.js"),"w").write("window.BLAD="+json.dumps(out,ensure_ascii=False,separators=(",",":"))+";")
print(len(per), out["n_requests"], os.path.getsize(A("site","assets","data.js")))
