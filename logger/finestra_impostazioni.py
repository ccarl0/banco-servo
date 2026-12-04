import copy
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import impostazioni as I


class Tabella(ttk.Frame):
    """Righe modificabili, con aggiungi ed elimina. colonne: (chiave, titolo, larghezza)."""
    def __init__(self, master, colonne, righe, nuova):
        super().__init__(master, padding=12)
        self.colonne, self.righe = colonne, []
        for c, (_, titolo, _) in enumerate(colonne):
            ttk.Label(self, text=titolo).grid(row=0, column=c, sticky="w", padx=3)
        ttk.Button(self, text="Aggiungi riga", command=lambda: self._aggiungi(nuova)).grid(
            row=999, column=0, sticky="w", pady=8)
        for r in righe:
            self._aggiungi(r)

    def _aggiungi(self, dati):
        n = self.righe[-1][0] + 1 if self.righe else 1
        var, widget = {}, []
        for c, (chiave, _, larghezza) in enumerate(self.colonne):
            var[chiave] = tk.StringVar(value=str(dati[chiave]))
            e = ttk.Entry(self, textvariable=var[chiave], width=larghezza)
            e.grid(row=n, column=c, padx=3, pady=2)
            widget.append(e)
        riga = (n, var, widget)
        b = ttk.Button(self, text="Elimina", command=lambda: self._elimina(riga))
        b.grid(row=n, column=len(self.colonne), padx=3)
        widget.append(b)
        self.righe.append(riga)

    def _elimina(self, riga):
        for w in riga[2]:
            w.destroy()
        self.righe.remove(riga)

    def valori(self):
        return [{k: v.get().strip() for k, v in r[1].items()} for r in self.righe]


class FinestraImpostazioni(tk.Toplevel):
    def __init__(self, master, imp, al_salvataggio):
        super().__init__(master)
        self.title("Impostazioni")
        self.transient(master)
        self.grab_set()
        self.imp, self.al_salvataggio = imp, al_salvataggio
        self.corpo = ttk.Frame(self)
        self.corpo.pack(fill="both", expand=True)
        self._costruisci(imp)
        piede = ttk.Frame(self, padding=12)
        piede.pack(fill="x")
        ttk.Button(piede, text="Valori di partenza", command=self._ripristina).pack(side="left")
        ttk.Button(piede, text="Salva", command=self._salva).pack(side="right")
        ttk.Button(piede, text="Annulla", command=self.destroy).pack(side="right", padx=6)

    def _costruisci(self, imp):
        for w in self.corpo.winfo_children():
            w.destroy()
        nb = self.schede = ttk.Notebook(self.corpo)
        nb.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        p = ttk.Frame(nb, padding=12)
        nb.add(p, text="Prova")
        self.var = {}
        for n, (chiave, testo, _) in enumerate(I.PARAMETRI):
            ttk.Label(p, text=testo).grid(row=n, column=0, sticky="w", pady=3)
            valore = imp["parametri"][chiave]
            if isinstance(valore, float):
                valore = f"{valore:g}".replace(".", ",")
            self.var[chiave] = tk.StringVar(value=str(valore))
            ttk.Entry(p, textvariable=self.var[chiave], width=22).grid(row=n, column=1, padx=(16, 0))
        n = len(I.PARAMETRI)
        ttk.Label(p, text="Cartella dei dati").grid(row=n, column=0, sticky="w", pady=(12, 0))
        self.cartella = tk.StringVar(value=imp["cartella"])
        ttk.Button(p, text="Scegli...", command=self._scegli).grid(row=n, column=1, sticky="e", pady=(12, 0))
        ttk.Label(p, textvariable=self.cartella, foreground="#68737d").grid(
            row=n + 1, column=0, columnspan=2, sticky="w")

        self.impieghi = Tabella(nb, [("nome", "Impiego", 20), ("carichi", "Carichi in grammi, uno per fase", 36)],
                                imp["impieghi"], {"nome": "", "carichi": ""})
        nb.add(self.impieghi, text="Carichi")
        self.servo = Tabella(nb, [("nome", "Servo", 26), ("impiego", "Impiego", 12), ("us_centro", "Centro µs", 9),
                                  ("us_min", "Min µs", 9), ("us_max", "Max µs", 9)], imp["servo"],
                             {"nome": "", "impiego": "", "us_centro": 1500, "us_min": 900, "us_max": 2100})
        nb.add(self.servo, text="Servo")

    def _scegli(self):
        c = filedialog.askdirectory(parent=self, initialdir=self.cartella.get())
        if c:
            self.cartella.set(c)

    def _ripristina(self):
        if messagebox.askyesno("Valori di partenza", "Rimettere tutti i valori di partenza? "
                               "Diventano definitivi solo premendo Salva.", parent=self):
            self._costruisci(I.INIZIALI)

    def _salva(self):
        nuove = copy.deepcopy(self.imp)
        nuove["cartella"] = self.cartella.get()
        nuove["impieghi"], nuove["servo"] = self.impieghi.valori(), self.servo.valori()
        nuove["parametri"] = {k: v.get().strip() for k, v in self.var.items()}
        try:
            I.valida(nuove)
            I.salva(nuove)
        except (ValueError, OSError) as e:
            messagebox.showerror("Impostazioni", str(e), parent=self)
            return
        self.destroy()
        self.al_salvataggio(nuove)
