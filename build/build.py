"""Construit le site à partir des sondages ouverts.

Sources (par ordre de priorité en cas de doublon) :
  1. Mieux Voter, github.com/MieuxVoter/presidentielle2027 (licence MIT)
  2. Sondax, sondax.fr/donnees (CC BY-SA 4.0, d'après Wikipédia)
  3. data/sondages_saisis.csv (recensement saisi à la main)

Règles : sondages dont le terrain se termine dans les 30 derniers jours,
configurations (même liste de candidats, même tour) testées par au moins
2 sondages, moyenne simple. La page refait le calcul côté navigateur pour
que la fenêtre de 30 jours glisse chaque jour.
"""
import csv, datetime as dt, hashlib, io, json, os, re, sys, unicodedata, urllib.request
from collections import defaultdict
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
PARIS = ZoneInfo("Europe/Paris")
MV_URL = "https://raw.githubusercontent.com/MieuxVoter/presidentielle2027/main/presidentielle2027.csv"
SX_URL = "https://sondax.fr/donnees/sondages-presidentielle-2027.csv"
FENETRE = 30      # jours affichés par la page
MARGE = 5         # jours gardés en plus dans le fichier, la page filtre
MIN_SONDAGES = 2

def log(*a): print(*a, file=sys.stderr)

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "sondages-presidentielle-site"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8-sig")
    except Exception as e:
        log("source indisponible :", url, e)
        return None

def key(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

# Instituts : un nom d'affichage par institut
INST = {"ifop": "Ifop", "ifop fiducial": "Ifop", "elabe": "Elabe", "odoxa": "Odoxa",
        "opinionway": "OpinionWay", "yougov": "YouGov", "cluster17": "Cluster17",
        "ipsos": "Ipsos bva", "ipsos bva": "Ipsos bva", "bva": "Ipsos bva",
        "harris interactive": "Toluna Harris Interactive", "harris interactive toluna": "Toluna Harris Interactive",
        "toluna harris interactive": "Toluna Harris Interactive", "verian": "Verian", "kantar": "Verian",
        "csa": "CSA", "viavoice": "Viavoice"}
CORE = [("harris", "Toluna Harris Interactive"), ("ipsos", "Ipsos bva"), ("ifop", "Ifop"), ("elabe", "Elabe"),
        ("odoxa", "Odoxa"), ("opinionway", "OpinionWay"), ("yougov", "YouGov"), ("cluster", "Cluster17"),
        ("verian", "Verian"), ("kantar", "Verian")]
def institut(s):
    k = key(s)
    if k in INST: return INST[k]
    for mot, nom in CORE:
        if mot in k.replace(" ", ""): return nom
    return (s or "").strip()

CANDS = json.load(open(P("data", "candidats.json"), encoding="utf-8"))
CKEY = {key(n): n for n in CANDS}
PARTI_NORM = {"horizon": "Horizons", "europe ecologie les verts": "Les Écologistes", "sans etiquette": "Sans étiquette"}
def candidat(n):
    return CKEY.get(key(n), (n or "").strip())
def parti_source(p):
    p = re.sub(r"\s*\(à vérifier\)", "", p or "").strip()
    return PARTI_NORM.get(key(p), p)

def num(x):
    try: return float(str(x).replace(",", ".").replace("%", "").strip())
    except ValueError: return None

def sondage(src, inst, comm, deb, fin, ech, tour, notice):
    return {"institut": institut(inst), "commanditaire": (comm or "").strip(), "debut": deb, "fin": fin,
            "echantillon": (ech or "").strip(), "tour": int(tour), "notice": (notice or "").strip(),
            "source": src, "scores": {}, "partis": {}}

def lire_mieuxvoter(txt):
    g = {}
    for x in csv.DictReader(io.StringIO(txt)):
        t = 1 if x["tour"].startswith("1") else 2
        k = (x["poll_id"], x["hypothese"])
        if k not in g:
            notice = x.get("filename") or ""
            notice = "https://www.commission-des-sondages.fr/notices/ (" + notice + ")" if notice else ""
            g[k] = sondage("Mieux Voter", x["nom_institut"], x["commanditaire"], x["debut_enquete"],
                           x["fin_enquete"], x["echantillon"], t, notice)
        v = num(x["intentions"])
        if v is not None:
            n = candidat(x["candidat"]); g[k]["scores"][n] = v; g[k]["partis"][n] = parti_source(x["parti"])
    return list(g.values())

def lire_sondax(txt):
    g = {}
    for x in csv.DictReader(io.StringIO(txt)):
        t = 1 if str(x.get("tour", "1")).strip().startswith("1") else 2
        k = (x.get("sondage_id") or (x["institut"] + x["terrain_fin"]), t, x.get("configuration", ""))
        if k not in g:
            g[k] = sondage("Sondax", x["institut"], x.get("commanditaire", ""), x["terrain_debut"],
                           x["terrain_fin"], x.get("echantillon", ""), t, x.get("url_source", ""))
        v = num(x.get("score"))
        if v is not None:
            n = candidat(x["candidat"]); g[k]["scores"][n] = v; g[k]["partis"][n] = parti_source(x.get("parti"))
    return list(g.values())

def lire_saisis(path):
    g = {}
    for x in csv.DictReader(open(path, encoding="utf-8")):
        k = (x["institut"], x["terrain_fin"], x["tour"], x["configuration"])
        if k not in g:
            g[k] = sondage("Saisie manuelle", x["institut"], x["commanditaire"], x["terrain_debut"],
                           x["terrain_fin"], x["echantillon"], x["tour"], x["notice"])
        v = num(x["score"])
        if v is not None:
            n = candidat(x["candidat"]); g[k]["scores"][n] = v; g[k]["partis"][n] = parti_source(x["parti"])
    return list(g.values())

def jours(a, b):
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)

def fusionner(listes):
    """Garde un seul exemplaire d'un même sondage (même institut, même tour, mêmes candidats,
    fin de terrain à 2 jours près). La première source l'emporte."""
    out = []
    for L in listes:
        for s in L:
            cands = frozenset(s["scores"])
            if len(cands) < 2 or not re.match(r"\d{4}-\d\d-\d\d$", s["fin"] or ""): continue
            if not re.match(r"\d{4}-\d\d-\d\d$", s["debut"] or ""): s["debut"] = s["fin"]
            if any(o["institut"] == s["institut"] and o["tour"] == s["tour"] and frozenset(o["scores"]) == cands
                   and jours(o["fin"], s["fin"]) <= 2 for o in out):
                continue
            out.append(s)
    return out

def configurations(sondages, aujourdhui):
    lim = (aujourdhui - dt.timedelta(days=FENETRE + MARGE)).isoformat()
    g = defaultdict(list)
    for s in sondages:
        if s["fin"] >= lim:
            g[(s["tour"], frozenset(s["scores"]))].append(s)
    cfgs = []
    for (tour, cands), ss in g.items():
        if len(ss) < MIN_SONDAGES: continue
        ss.sort(key=lambda s: (s["fin"], s["institut"]), reverse=True)
        moy = sorted(((n, round(sum(s["scores"][n] for s in ss) / len(ss), 1)) for n in cands), key=lambda x: (-x[1], x[0]))
        def parti(n):
            if n in CANDS: return CANDS[n]
            for s in ss:
                if s["partis"].get(n): return s["partis"][n]
            return ""
        cfgs.append({
            "tour": tour,
            "candidats_testes": [n for n, _ in moy],
            "nb_sondages": len(ss),
            "premier_terrain": min(s["debut"] for s in ss),
            "dernier_terrain": max(s["fin"] for s in ss),
            "instituts": sorted({s["institut"] for s in ss}),
            "moyenne": [{"candidat": n, "parti": parti(n), "score": v} for n, v in moy],
            "sondages": [{"institut": s["institut"], "commanditaire": s["commanditaire"],
                          "terrain": s["debut"] + "/" + s["fin"], "echantillon": s["echantillon"],
                          "notice": s["notice"], "source": s["source"],
                          "scores": {n: s["scores"][n] for n in sorted(s["scores"])}} for s in ss],
        })
    cfgs.sort(key=lambda c: (c["tour"], -c["nb_sondages"], c["dernier_terrain"]))
    n = defaultdict(int)
    for c in cfgs:
        n[c["tour"]] += 1; c["id"] = "T%d-%03d" % (c["tour"], n[c["tour"]])
    return cfgs

def periode_interdite(maintenant, scrutin, avance_h=4):
    """Vrai du vendredi 00h (moins une marge, car la mise à jour n'est pas à l'heure pile)
    au dimanche 20h, heure de Paris, pour chaque tour."""
    for t in scrutin["tours"]:
        d = dt.date.fromisoformat(t["date"])
        debut = dt.datetime.combine(d - dt.timedelta(days=2), dt.time(0, 0), PARIS) - dt.timedelta(hours=avance_h)
        fin = dt.datetime.combine(d, dt.time(20, 0), PARIS)
        if debut <= maintenant < fin:
            return t
    return None

def main():
    maintenant = dt.datetime.now(PARIS)
    if os.environ.get("BUILD_NOW"):
        maintenant = dt.datetime.fromisoformat(os.environ["BUILD_NOW"]).replace(tzinfo=PARIS)
    aujourdhui = maintenant.date()
    scrutin = json.load(open(P("data", "scrutin.json"), encoding="utf-8"))

    listes, sources = [], []
    mv = fetch(MV_URL)
    if mv: listes.append(lire_mieuxvoter(mv)); sources.append("Mieux Voter")
    sx = fetch(SX_URL)
    if sx:
        try: listes.append(lire_sondax(sx)); sources.append("Sondax")
        except Exception as e: log("Sondax illisible :", e)
    listes.append(lire_saisis(P("data", "sondages_saisis.csv")))
    sondages = fusionner(listes)
    log("sources :", sources, "| sondages :", len(sondages))
    if not mv and not sx:
        log("aucune source en ligne : on garde les données déjà publiées si elles existent")

    cfgs = configurations(sondages, aujourdhui)
    contenu = {"configurations": cfgs}
    h = hashlib.sha256(json.dumps(contenu, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    ancien = {}
    if os.path.exists(P("data", "configurations.json")):
        ancien = json.load(open(P("data", "configurations.json"), encoding="utf-8"))
    maj = ancien.get("mise_a_jour") if ancien.get("empreinte") == h else aujourdhui.isoformat()
    sortie = {"mise_a_jour": maj, "empreinte": h, "sources_en_ligne": sources, **contenu}
    json.dump(sortie, open(P("data", "configurations.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    interdit = periode_interdite(maintenant, scrutin)
    page_data = {"configurations": [] if interdit else cfgs, "mise_a_jour": maj}
    photos = json.load(open(P("build", "photos.json"), encoding="utf-8"))
    t = open(P("build", "template.html"), encoding="utf-8").read()
    rep = {
        "__DATA__": json.dumps(page_data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
        "__PREFIX__": photos["prefix"],
        "__PHOTOS__": json.dumps(photos["photos"]),
        "__SCRUTIN__": json.dumps(scrutin["tours"], ensure_ascii=False),
        "__INTERDIT__": json.dumps(interdit["nom"] if interdit else ""),
    }
    for k, v in rep.items(): t = t.replace(k, v)
    open(P("index.html"), "w", encoding="utf-8").write(t)
    log("configurations :", len(cfgs), "| mise à jour des données :", maj, "| période d'interdiction :", bool(interdit))

if __name__ == "__main__":
    main()
