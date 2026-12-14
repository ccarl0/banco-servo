"""Tutto quello che si puo' cambiare: valori di partenza, salvataggio e traduzione per l'Arduino."""
import copy
import json
import os
from pathlib import Path

# chiave, descrizione, valore di partenza
PARAMETRI = [
    ("fase_min",    "Durata di ogni fase (min)",                              5.0),
    ("ciclo",       "Angoli del ciclo (gradi, positivo = il peso sale)",      "45 -45 0 -45 45 0"),
    ("passo_s",     "Durata di ogni passo del ciclo (s)",                     1.0),
    ("basso",       "Angolo con il peso in basso (gradi)",                    -45),
    ("righe_s",     "Righe al secondo (massimo 200)",                         200),
    ("raggio_mm",   "Raggio del mozzo (mm)",                                  20.0),
    ("shunt_ohm",   "Shunt dell'INA219 (ohm): 0,1 = max 3,2 A",               0.1),
    ("err_max",     "Arresto se il servo manca la posizione di (gradi)",      10.0),
    ("err_passi",   "...per quante volte in una fase",                        5),
    ("us_cal",      "Spostamento nella calibrazione (µs)",                    150),
    ("verso",       "Verso del sensore: -1 o 1 (cambiare se il peso va al contrario)", -1),
    ("gradi_us",    "Senza sensore di posizione: gradi per µs del servo",    0.09),
]

INIZIALI = {
    "cartella": str(Path.home() / "Documents" / "Banco servo"),
    "parametri": {k: v for k, _, v in PARAMETRI},
    # carichi in grammi, totale appeso (gancio e cavo compresi); una fase per carico
    "impieghi": [
        {"nome": "alettoni", "carichi": "500 1000 2000"},
        {"nome": "coda",     "carichi": "500 1000 1400"},
        {"nome": "carrello", "carichi": "1000 2000 3000"},
    ],
    "servo": [
        {"nome": n, "impiego": i, "us_centro": 1500, "us_min": 900, "us_max": 2100}
        for n, i in [
            ("KST DS113MG", "coda"), ("KST CM509MG", "alettoni"),
            ("DS Servo 9g Coreless", "alettoni"), ("JX PDI-HV2613MG", "carrello"),
            ("JX PDI-HV2107MG", "carrello"), ("JX HV2211MG", "carrello"),
        ]
    ],
    "ultimi": {},
}

WD_MS = 5000   # l'Arduino si ferma se il PC tace per questo tempo


def percorso():
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "BancoServo" / "impostazioni.json"


def carica(file=None):
    imp = copy.deepcopy(INIZIALI)
    try:
        salvate = json.loads(Path(file or percorso()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return imp
    vecchi = salvate.get("parametri", {})      # le chiavi tolte nel tempo (es. t_max) si ignorano
    parametri = {k: vecchi.get(k, v) for k, v in imp["parametri"].items()}
    imp.update(salvate)
    imp["parametri"] = parametri
    return imp


def salva(imp, file=None):
    file = Path(file or percorso())
    file.parent.mkdir(parents=True, exist_ok=True)
    nuovo = file.with_suffix(".tmp")
    nuovo.write_text(json.dumps(imp, indent=2, ensure_ascii=False), encoding="utf-8")
    nuovo.replace(file)


def numero(testo):
    """Accetta sia la virgola sia il punto."""
    return float(str(testo).strip().replace(",", "."))


def carichi(imp, impiego):
    for i in imp["impieghi"]:
        if i["nome"] == impiego:
            return [numero(c) for c in str(i["carichi"]).split()]
    raise ValueError(f"impiego sconosciuto: {impiego}")


def valida(imp):
    """Solleva ValueError con un messaggio leggibile se qualcosa non torna."""
    p = imp["parametri"]
    limiti = {"fase_min": (0.02, 60), "passo_s": (0.2, 60), "basso": (-90, 90), "righe_s": (1, 200),
              "raggio_mm": (1, 500), "shunt_ohm": (0.0001, 10), "err_max": (1, 180),
              "err_passi": (1, 30000), "us_cal": (20, 400), "verso": (-1, 1), "gradi_us": (0.03, 0.25)}
    for chiave, testo, _ in PARAMETRI:
        if chiave == "ciclo":
            try:
                angoli = [int(a) for a in p["ciclo"].split()]
            except ValueError:
                raise ValueError("Il ciclo deve contenere solo gradi interi separati da spazi")
            if not 1 <= len(angoli) <= 16 or any(abs(a) > 90 for a in angoli):
                raise ValueError("Il ciclo deve avere da 1 a 16 angoli tra -90 e 90")
            continue
        try:
            v = numero(p[chiave])
        except ValueError:
            raise ValueError(f"Valore non numerico in «{testo}»")
        a, b = limiti[chiave]
        if not a <= v <= b:
            raise ValueError(f"«{testo}» deve essere tra {a} e {b}")
    if numero(p["verso"]) not in (-1, 1):
        raise ValueError("Il verso deve essere -1 oppure 1")

    nomi = [i["nome"] for i in imp["impieghi"]]
    if not nomi or "" in nomi or len(set(nomi)) != len(nomi):
        raise ValueError("Ogni impiego deve avere un nome diverso")
    for n in nomi:
        try:
            c = carichi(imp, n)
        except ValueError:
            raise ValueError(f"Carichi di «{n}»: solo numeri separati da spazi")
        if not c or min(c) < 0:
            raise ValueError(f"«{n}» deve avere almeno un carico, mai negativo")
    if not imp["servo"]:
        raise ValueError("Serve almeno un servo")
    visti = set()
    for s in imp["servo"]:
        if not s["nome"] or s["nome"] in visti:
            raise ValueError("Ogni servo deve avere un nome diverso")
        visti.add(s["nome"])
        if s["impiego"] not in nomi:
            raise ValueError(f"{s['nome']}: impiego «{s['impiego']}» non esiste")
        try:
            lo, c, hi = int(s["us_min"]), int(s["us_centro"]), int(s["us_max"])
        except ValueError:
            raise ValueError(f"{s['nome']}: gli impulsi devono essere numeri interi")
        if not 500 <= lo < c < hi <= 2500:
            raise ValueError(f"{s['nome']}: serve 500 ≤ minimo < centro < massimo ≤ 2500 µs")


def comandi(imp, servo):
    """Righe da inviare all'Arduino prima della calibrazione."""
    p = {k: (v if k == "ciclo" else numero(v)) for k, v in imp["parametri"].items()}
    valori = {
        "us_centro": servo["us_centro"], "us_min": servo["us_min"], "us_max": servo["us_max"],
        "us_cal": p["us_cal"], "verso": p["verso"],
        "passo_ms": p["passo_s"] * 1000, "fase_ms": p["fase_min"] * 60000,
        "campione_us": 1e6 / p["righe_s"],
        "err_max": p["err_max"] * 100, "err_passi": p["err_passi"], "basso": p["basso"],
        "wd_ms": WD_MS, "gpu_stima": p["gradi_us"] * 10000,
    }
    righe = [f"SET {k} {round(float(v))}" for k, v in valori.items()]
    return righe + ["CICLO " + " ".join(str(int(a)) for a in p["ciclo"].split())]
