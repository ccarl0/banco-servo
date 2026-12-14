"""Righe dell'Arduino: lettura, controlli di plausibilita', misure di fase e salvataggio."""
import csv
import os
import re
import time
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import NamedTuple, Optional

F_POS, F_INA, F_SAT, F_MAG = 1, 2, 4, 8


class Campione(NamedTuple):
    seq: int
    t: float                  # s
    fase: int
    passo: int
    cmd: Optional[float]      # gradi
    pos: Optional[float]      # gradi
    i: Optional[float]        # mA
    v: Optional[float]        # V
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
        cmd, pos, sh, mv = (None if m == "nan" else int(m) for m in mis)
        return Campione(
            int(seq), int(t) / 1e6, int(fase), int(passo),
            None if cmd is None else cmd / 100, None if pos is None else pos / 100,
            None if sh is None else sh * 0.01 / shunt_ohm, None if mv is None else mv / 1000, int(flag))
    except ValueError:
        return None


SENSORI = [(F_POS, "posizione (AS5600)", ("pos",)), (F_MAG, "magnete dell'AS5600", ("pos",)),
           (F_INA, "corrente e tensione (INA219)", ("i", "v"))]


def mancanti(camp):
    """{sensore: grafici che riguarda} per i sensori che nell'ultimo secondo non hanno risposto."""
    flag = 0
    for c in camp:
        flag |= c.flag
    if flag & F_POS:
        flag &= ~F_MAG            # senza AS5600 non si legge nemmeno il magnete
    return {nome: canali for f, nome, canali in SENSORI if flag & f}


def controlla(camp, v_nominale=None):
    """Guarda l'ultimo secondo di dati: {canale: problema} per quello che non torna."""
    guai = {}
    if not camp:
        return guai
    flag = 0
    for c in camp:
        flag |= c.flag
    i = [c.i for c in camp if c.i is not None]
    v = [c.v for c in camp if c.v is not None]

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
        self.i_max = self.v_min = None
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
            "V_min": self.v_min,
            "righe": self.righe, "righe_con_errori": self.con_errori,
        }


DECIMALI = {"salita_s_60gradi": 3, "discesa_s_60gradi": 3, "centro_da_sotto_gradi": 2,
            "centro_da_sopra_gradi": 2, "I_media_mA": 0, "I_max_mA": 0, "V_min": 2,
            "durata_s": 1, "coppia_kgcm": 2}


def formatta(chiave, valore):
    """Numero con il punto decimale, vuoto se manca."""
    if valore is None:
        return ""
    if isinstance(valore, (int, float)):
        d = DECIMALI.get(chiave)
        return f"{valore:.{d}f}" if d is not None else f"{valore:g}"
    return str(valore)


class Registro:
    """Un file CSV per fase, scritto mentre i dati arrivano.
    Fatto per Excel in inglese: virgola tra le colonne, punto decimale, UTF-8 con BOM (accenti giusti).
    Le righe di intestazione e di esito sono "# chiave,valore": in Excel due colonne, in pandas
    si saltano con comment="#"."""
    COLONNE = "t_s,fase,carico_g,passo,cmd_gradi,pos_gradi,I_mA,V,flag"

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
        self._f = open(self.percorso, "x", encoding="utf-8-sig", newline="")
        self._meta("data", f"{self.ora:%Y-%m-%d %H:%M:%S}")
        for k, v in scheda.items():
            self._meta(k, v)
        if impostazioni_testo:
            self._meta("impostazioni", impostazioni_testo)
        self._f.write(self.COLONNE + "\n")
        self._f.flush()
        self._salvato = time.monotonic()

    def _meta(self, chiave, valore):
        """Riga "# chiave,valore", tra virgolette se il valore contiene virgole o virgolette."""
        csv.writer(self._f, lineterminator="\n").writerow([f"# {chiave}", " ".join(str(valore).split())])

    def scrivi(self, c):
        n = lambda v, d: "nan" if v is None else f"{v:.{d}f}"
        self._f.write(f"{c.t:.6f},{c.fase},{self.carico:g},{c.passo},{n(c.cmd, 2)},{n(c.pos, 2)},"
                      f"{n(c.i, 1)},{n(c.v, 3)},{c.flag}\n")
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
        self._meta("righe perse", self.perse)
        self._meta("esito", esito)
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
    """Tabella unica per Excel in inglese: virgola e punto decimale. PermissionError se e' aperta in Excel.
    Un riepilogo del formato vecchio (con ;) viene rinominato e se ne comincia uno nuovo."""
    file = Path(cartella) / "riepilogo.csv"
    nuovo = not file.exists() or file.stat().st_size == 0
    if not nuovo:
        with open(file, encoding="utf-8-sig") as f:
            vecchio = ";" in f.readline()
        if vecchio:
            file.rename(file.with_name(f"riepilogo_vecchio_{datetime.now():%Y%m%d-%H%M%S}.csv"))
            nuovo = True
    with open(file, "a", encoding="utf-8-sig" if nuovo else "utf-8", newline="") as f:
        w = csv.writer(f)
        if nuovo:
            w.writerow(riga)
        w.writerow(formatta(k, v) for k, v in riga.items())
