"""Righe dell'Arduino: lettura, controlli di plausibilita', misure di fase e salvataggio."""
import csv
import os
import re
import time
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import NamedTuple, Optional

F_POS, F_INA, F_SAT, F_TC, F_MAG = 1, 2, 4, 8, 16


class Campione(NamedTuple):
    seq: int
    t: float                  # s
    fase: int
    passo: int
    cmd: Optional[float]      # gradi
    pos: Optional[float]      # gradi
    i: Optional[float]        # mA
    v: Optional[float]        # V
    temp: Optional[float]     # °C
    flag: int


def leggi_riga(riga, shunt_ohm):
    """Campione da una riga D, oppure None se e' rovinata."""
    corpo, sep, somma = riga.rpartition("*")
    if not sep:
        return None
    x = 0
    for b in corpo.encode("latin-1"):
        x ^= b
    try:
        if x != int(somma, 16):
            return None
        _, seq, t, fase, passo, *mis, flag = corpo.split(",")
        cmd, pos, sh, mv, temp = (None if m == "nan" else int(m) for m in mis)
        return Campione(
            int(seq), int(t) / 1e6, int(fase), int(passo),
            None if cmd is None else cmd / 100, None if pos is None else pos / 100,
            None if sh is None else sh * 0.01 / shunt_ohm, None if mv is None else mv / 1000,
            None if temp is None else temp / 100, int(flag))
    except ValueError:
        return None


def controlla(camp, t_max, v_nominale=None):
    """Guarda l'ultimo secondo di dati: {canale: problema} per quello che non torna."""
    guai = {}
    if not camp:
        return guai
    flag = 0
    for c in camp:
        flag |= c.flag
    i = [c.i for c in camp if c.i is not None]
    v = [c.v for c in camp if c.v is not None]
    t = [c.temp for c in camp if c.temp is not None]

    if flag & F_POS:
        guai["pos"] = "AS5600 scollegato"
    elif flag & F_MAG:
        guai["pos"] = "magnete assente o a distanza sbagliata"

    if flag & F_INA:
        guai["i"] = guai["v"] = "INA219 scollegato"
    else:
        if flag & F_SAT:
            guai["i"] = "corrente oltre il massimo dello shunt"
        elif i and mean(i) < -20:
            guai["i"] = "corrente negativa: VIN+ e VIN- scambiati?"
        if v and mean(v) < 1:
            guai["v"] = "alimentatore spento o scollegato"
        elif v and v_nominale and abs(mean(v) - v_nominale) > 0.1 * v_nominale:
            guai["v"] = f"diversa dai {v_nominale:g} V dichiarati"

    if flag & F_TC:
        guai["temp"] = "termocoppia scollegata o guasta"
    elif t and min(t) < 0:
        guai["temp"] = "temperatura negativa: fili della termocoppia scambiati?"
    elif t and max(t) - min(t) > 10:
        guai["temp"] = "salti improbabili: contatto incerto?"
    elif t and max(t) >= t_max - 10:
        guai["temp"] = f"vicina all'arresto ({t_max:g} °C)"
    return guai


class Analisi:
    """Misure di una fase, calcolate passo per passo mentre i dati arrivano."""
    SOGLIA = 30.0             # la velocita' e' il tempo tra -30 e +30, cioe' 60 gradi
    CODA_S = 0.2              # il centramento e' la media degli ultimi 0,2 s del passo

    def __init__(self):
        self.righe = self.con_errori = 0
        self.ultimo_t = 0.0
        self.salita, self.discesa, self.da_sotto, self.da_sopra = [], [], [], []
        self.somma_i = self.n_i = 0
        self.i_max = self.v_min = self.t_iniz = self.t_max = None
        self._passo = []
        self._prima = 0.0

    def aggiungi(self, c):
        self.righe += 1
        self.con_errori += c.flag != 0
        self.ultimo_t = c.t
        if c.i is not None:
            self.somma_i += c.i
            self.n_i += 1
            self.i_max = c.i if self.i_max is None else max(self.i_max, c.i)
        if c.v is not None:
            self.v_min = c.v if self.v_min is None else min(self.v_min, c.v)
        if c.temp is not None:
            self.t_iniz = c.temp if self.t_iniz is None else self.t_iniz
            self.t_max = c.temp if self.t_max is None else max(self.t_max, c.temp)
        if self._passo and c.passo != self._passo[-1].passo:
            self._chiudi_passo()
        self._passo.append(c)

    def _chiudi_passo(self):
        righe, self._passo = self._passo, []
        cmd = righe[-1].cmd
        prima, self._prima = self._prima, cmd
        punti = [(c.t, c.pos) for c in righe if c.pos is not None]
        if cmd is None or prima is None or not punti:
            return
        s = self.SOGLIA
        if min(prima, cmd) <= -s and max(prima, cmd) >= s:
            verso = 1 if cmd > prima else -1
            a = self._passaggio(punti, -s, verso)
            b = self._passaggio(punti, s, verso)
            if a is not None and b is not None and b > a:
                (self.salita if verso > 0 else self.discesa).append(b - a)
        elif cmd == 0 and prima != 0:
            fine = punti[-1][0]
            m = mean(p for t, p in punti if t >= fine - self.CODA_S)
            (self.da_sotto if prima < 0 else self.da_sopra).append(m)

    @staticmethod
    def _passaggio(punti, soglia, verso):
        """Istante in cui pos*verso supera la soglia, interpolato tra due righe."""
        for (t0, p0), (t1, p1) in zip(punti, punti[1:]):
            p0, p1 = p0 * verso, p1 * verso
            if p0 < soglia <= p1:
                return t0 + (t1 - t0) * (soglia - p0) / (p1 - p0)
        return None

    def risultati(self, completa):
        if completa and self._passo:
            self._chiudi_passo()
        med = lambda x: median(x) if x else None
        med_c = lambda x: mean(x) if x else None
        return {
            "durata_s": self.ultimo_t,
            "salita_s_60gradi": med(self.salita), "discesa_s_60gradi": med(self.discesa),
            "centro_da_sotto_gradi": med_c(self.da_sotto), "centro_da_sopra_gradi": med_c(self.da_sopra),
            "I_media_mA": self.somma_i / self.n_i if self.n_i else None, "I_max_mA": self.i_max,
            "V_min": self.v_min, "T_iniziale_C": self.t_iniz, "T_max_C": self.t_max,
            "aumento_T_C": None if self.t_max is None else self.t_max - self.t_iniz,
            "righe": self.righe, "righe_con_errori": self.con_errori,
        }


DECIMALI = {"salita_s_60gradi": 3, "discesa_s_60gradi": 3, "centro_da_sotto_gradi": 2,
            "centro_da_sopra_gradi": 2, "I_media_mA": 0, "I_max_mA": 0, "V_min": 2,
            "T_iniziale_C": 1, "T_max_C": 1, "aumento_T_C": 1, "durata_s": 1, "coppia_kgcm": 2}


def formatta(chiave, valore):
    """Numero con la virgola, vuoto se manca."""
    if valore is None:
        return ""
    if isinstance(valore, (int, float)):
        d = DECIMALI.get(chiave)
        return (f"{valore:.{d}f}" if d is not None else f"{valore:g}").replace(".", ",")
    return str(valore)


class Registro:
    """Un file CSV per fase, scritto mentre i dati arrivano."""
    COLONNE = "t_s,fase,carico_g,passo,cmd_gradi,pos_gradi,I_mA,V,T_C,flag"

    def __init__(self, cartella, scheda, fase, carico_g, raggio_mm, impostazioni_testo=""):
        self.scheda, self.fase, self.carico = dict(scheda), fase, carico_g
        self.raggio = raggio_mm
        self.perse = 0
        self.analisi = Analisi()
        self.ora = datetime.now()
        nome = "_".join([re.sub(r"[^\w.-]+", "-", scheda["servo"]), f"n{scheda['esemplare']}",
                         f"fase{fase}", f"{carico_g:g}g", f"{self.ora:%Y%m%d-%H%M%S}"]) + ".csv"
        cartella = Path(cartella)
        cartella.mkdir(parents=True, exist_ok=True)
        self.percorso = cartella / nome
        self._f = open(self.percorso, "x", encoding="utf-8", newline="\n")
        self._f.write(f"# data: {self.ora:%Y-%m-%d %H:%M:%S}\n")
        for k, v in scheda.items():
            self._f.write(f"# {k}: {' '.join(str(v).split())}\n")
        if impostazioni_testo:
            self._f.write(f"# impostazioni: {impostazioni_testo}\n")
        self._f.write(self.COLONNE + "\n")
        self._f.flush()
        self._salvato = time.monotonic()

    def scrivi(self, c):
        n = lambda v, d: "nan" if v is None else f"{v:.{d}f}"
        self._f.write(f"{c.t:.6f},{c.fase},{self.carico:g},{c.passo},{n(c.cmd, 2)},{n(c.pos, 2)},"
                      f"{n(c.i, 1)},{n(c.v, 3)},{n(c.temp, 2)},{c.flag}\n")
        self.analisi.aggiungi(c)
        if time.monotonic() - self._salvato > 1:
            self._salvato = time.monotonic()
            self._f.flush()
            os.fsync(self._f.fileno())

    def scarta(self):
        self._f.close()
        self.percorso.unlink()

    def chiudi(self, esito):
        """esito: "completa" oppure il motivo dell'interruzione. Restituisce la riga di riepilogo."""
        self._f.write(f"# esito: {esito}; righe perse: {self.perse}\n")
        self._f.close()
        s = self.scheda
        return {
            "data": f"{self.ora:%Y-%m-%d %H:%M:%S}", "servo": s["servo"], "esemplare": s["esemplare"],
            "impiego": s["impiego"], "tensione_V": s["tensione_V"], "operatore": s["operatore"],
            "fase": self.fase, "carico_g": self.carico,
            "coppia_kgcm": self.carico / 1000 * self.raggio / 10, "esito": esito,
            **self.analisi.risultati(esito == "completa"),
            "righe_perse": self.perse, "note": s["note"], "file": self.percorso.name,
        }


def aggiungi_riepilogo(cartella, riga):
    """Tabella unica, apribile con Excel italiano. PermissionError se e' aperta in Excel."""
    file = Path(cartella) / "riepilogo.csv"
    nuovo = not file.exists() or file.stat().st_size == 0
    with open(file, "a", encoding="utf-8-sig" if nuovo else "utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        if nuovo:
            w.writerow(riga)
        w.writerow(formatta(k, v) for k, v in riga.items())
