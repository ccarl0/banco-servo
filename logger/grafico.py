"""Grafico scorrevole leggero: serve a vedere se i dati hanno senso, non ad analizzarli."""
import math
import time
import tkinter as tk
from collections import deque

SFONDO, GRIGLIA, TESTO, TENUE, ROSSO = "#ffffff", "#e6e8eb", "#1f2933", "#68737d", "#c62828"


class Grafico(tk.Canvas):
    """Tiene minimo e massimo di ogni intervallo, cosi' i picchi restano visibili."""
    PUNTI = 400

    def __init__(self, master, titolo, unita, colore, secondi, campo, nota="", con_comando=False, decimali=1, k=1.0):
        super().__init__(master, bg=SFONDO, highlightthickness=1, highlightbackground=GRIGLIA,
                         height=int(100 * k), width=int(500 * k))
        self.titolo, self.unita, self.colore = titolo, unita, colore
        self.secondi, self.campo, self.decimali = secondi, campo, decimali
        self.nota, self.con_comando, self.k = nota, con_comando, k
        self.dt = secondi / self.PUNTI
        self.serie = deque(maxlen=self.PUNTI + 1)       # [intervallo, min, max, comando, primo, ultimo]
        self.valore = None
        self.guaio = ""

    def svuota(self):
        self.serie.clear()
        self.valore = None

    def aggiungi(self, valore, comando, istante):
        n = int(istante / self.dt)
        self.valore = valore
        comando = comando if self.con_comando else None
        if not self.serie or self.serie[-1][0] != n:
            self.serie.append([n, valore, valore, comando, valore, valore])
            return
        s = self.serie[-1]
        if valore is not None:
            s[1] = valore if s[1] is None else min(s[1], valore)
            s[2] = valore if s[2] is None else max(s[2], valore)
            s[4] = valore if s[4] is None else s[4]
            s[5] = valore
        s[3] = comando

    def disegna(self):
        self.delete("all")
        k = self.k
        w, h = self.winfo_width(), self.winfo_height()
        x0, x1, y0, y1 = 52 * k, w - 12 * k, 34 * k, h - 20 * k
        if x1 - x0 < 50 or y1 - y0 < 20:
            return
        self.create_text(10 * k, 15 * k, anchor="w", text=self.titolo, fill=TESTO, font=("Segoe UI", 10, "bold"))
        self.create_text(115 * k, 15 * k, anchor="w", text=self.guaio or self.nota,
                         fill=ROSSO if self.guaio else TENUE, font=("Segoe UI", 9))
        v = "--" if self.valore is None else f"{self.valore:.{self.decimali}f}".replace(".", ",")
        self.create_text(w - 12 * k, 15 * k, anchor="e", text=f"{v} {self.unita}",
                         fill=ROSSO if self.guaio else TESTO, font=("Segoe UI", 13, "bold"))

        ora = int(time.monotonic() / self.dt)
        punti = [s for s in self.serie if s[0] >= ora - self.PUNTI]
        basso, alto, passo = self._scala([x for s in punti for x in s[1:4] if x is not None])

        def y(val):
            return y1 - (val - basso) / (alto - basso) * (y1 - y0)

        def x(n):
            return x1 - (ora - n) / self.PUNTI * (x1 - x0)

        for n in range(round((alto - basso) / passo) + 1):
            val = round(basso + n * passo, 9)
            self.create_line(x0, y(val), x1, y(val), fill="#b5bdc4" if val == 0 else GRIGLIA)
            self.create_text(x0 - 6 * k, y(val), anchor="e", text=f"{val:g}".replace(".", ","),
                             fill=TENUE, font=("Segoe UI", 8))
        durata = f"{self.secondi // 60} min" if self.secondi >= 60 else f"{self.secondi} s"
        self.create_text(x0, h - 9 * k, anchor="w", text=f"{durata} fa", fill=TENUE, font=("Segoe UI", 8))
        self.create_text(x1, h - 9 * k, anchor="e", text="adesso", fill=TENUE, font=("Segoe UI", 8))

        if self.con_comando:
            self._linea([None if s[3] is None else (x(s[0]), y(s[3])) for s in punti], "#8b96a1", (4, 3))
        linea = []
        for s in punti:
            if s[1] is None:
                linea.append(None)
                continue
            a, b = (s[1], s[2]) if s[4] <= s[5] else (s[2], s[1])     # nell'ordine in cui sono arrivati
            linea += [(x(s[0]), y(a)), (x(s[0]), y(b))]
        self._linea(linea, self.colore)

    def _linea(self, punti, colore, tratteggio=()):
        tratto = []
        for p in punti + [None]:          # None interrompe la linea: dato mancante
            if p:
                tratto.append(p)
                continue
            if len(tratto) > 1:
                self.create_line(*[c for q in tratto for c in q], fill=colore, width=1.5 * self.k, dash=tratteggio)
            tratto = []

    @staticmethod
    def _scala(valori):
        """(minimo, massimo, passo). Comprende sempre lo zero: un valore negativo salta all'occhio."""
        a, b = min(valori + [0]), max(valori + [0])
        if b - a < 1e-9:
            b = a + 1
        grezzo = (b - a) / 3
        base = 10 ** math.floor(math.log10(grezzo))
        passo = next(m * base for m in (1, 2, 5, 10) if m * base >= grezzo * 0.999)
        return math.floor(a / passo + 1e-9) * passo, math.ceil(b / passo - 1e-9) * passo, passo
