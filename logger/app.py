import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
import traceback
from collections import deque
from pathlib import Path
from tkinter import messagebox, ttk

from . import VERSIONE
from . import impostazioni as I
from .banco import Banco, Seriale
from .dati import Registro, aggiungi_riepilogo, controlla, formatta, mancanti
from .finestra_impostazioni import FinestraImpostazioni
from .grafico import Grafico
from .simulatore import Simulatore

SIMULAZIONE = "Simulazione (senza banco)"
SCOLLEGATO, COLLEGAMENTO, PRONTO, VUOTO, CALIBRA, CARICO, AVVIO, IN_FASE, FINE, ARRESTO = range(10)


def porte():
    from serial.tools import list_ports
    # prima le porte con un chip usato dalle schede Arduino
    trovate = sorted(list_ports.comports(), key=lambda p: p.vid not in (0x2341, 0x2A03, 0x1A86, 0x0403))
    return [f"{p.device} - {p.description}" for p in trovate] + [SIMULAZIONE]


def file_errori():
    return I.percorso().parent / "errori.log"


def registra_errore(testo):
    """Scrive il dettaglio di un errore imprevisto: con l'exe non c'e' una console dove leggerlo."""
    try:
        file_errori().parent.mkdir(parents=True, exist_ok=True)
        with open(file_errori(), "a", encoding="utf-8") as f:
            f.write(f"---- {time.strftime('%Y-%m-%d %H:%M:%S')} versione {VERSIONE}\n{testo}\n")
    except OSError:
        pass


def tieni_sveglio(si):
    """Impedisce a Windows di andare in sospensione durante la prova."""
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x3 if si else 0))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Banco servo {VERSIONE}")
        self.k = k = max(1.0, self.winfo_fpixels("1i") / 96)        # ingrandimento dello schermo
        self.geometry(f"{min(int(1200 * k), self.winfo_screenwidth() - 40)}x"
                      f"{min(int(780 * k), self.winfo_screenheight() - 90)}+10+10")
        self.imp = I.carica()
        self.banco = None
        self.simulato = False
        self.stato = SCOLLEGATO
        self.fase = 1
        self.inizio_fase = 0.0
        self.recenti = deque()               # (istante, campione) dell'ultimo secondo
        self.in_attesa = []                  # righe di riepilogo non ancora scritte
        self.ultimo_tentativo = 0.0
        self.ultimo_dato = 0.0
        self.errori_visti = set()
        s = ttk.Style(self)
        s.configure("Avanti.TButton", font=("Segoe UI", 12, "bold"), padding=8)
        s.configure("Treeview", rowheight=int(20 * k))
        self._costruisci()
        self._elenchi()
        self._aggiorna_porte()
        self._mostra()
        self.protocol("WM_DELETE_WINDOW", self._esci)
        # barra spaziatrice = arresto, ovunque sia il cursore: i pulsanti non devono usarla
        for classe in ("TButton", "TCombobox", "Button"):
            self.unbind_class(classe, "<space>")
        self.bind_all("<space>", self._spazio)
        self.after(100, self._tick)

    # ------------------------------------------------------------ aspetto
    def _costruisci(self):
        k = self.k
        sx = ttk.Frame(self, padding=14)
        sx.pack(side="left", fill="y")
        dx = ttk.Frame(self, padding=(0, 14, 14, 14))
        dx.pack(side="left", fill="both", expand=True)

        r = ttk.Frame(sx)
        r.pack(fill="x")
        self.porta = tk.StringVar()
        self.b_collega = ttk.Button(r, command=self._collega)
        self.b_collega.pack(side="right", padx=(6, 0))
        self.c_porta = ttk.Combobox(r, textvariable=self.porta, postcommand=self._aggiorna_porte)
        self.c_porta.pack(side="left", fill="x", expand=True)

        f = ttk.LabelFrame(sx, text="Prova", padding=10)
        f.pack(fill="x", pady=10)
        f.columnconfigure(1, weight=1)
        ultimi = self.imp["ultimi"]
        self.v = {c: tk.StringVar(value=ultimi.get(c, d)) for c, d in
                  [("servo", ""), ("esemplare", "1"), ("impiego", ""), ("tensione_V", ""), ("operatore", ""),
                   ("note", "")]}
        self.parti_da = tk.StringVar(value="1")
        self.campi = []
        for n, (testo, var, tipo) in enumerate([
                ("Servo", self.v["servo"], ttk.Combobox), ("Esemplare", self.v["esemplare"], ttk.Entry),
                ("Impiego", self.v["impiego"], ttk.Combobox),
                ("Tensione alimentatore (V)", self.v["tensione_V"], ttk.Entry),
                ("Operatore", self.v["operatore"], ttk.Entry), ("Note", self.v["note"], ttk.Entry),
                ("Parti dalla fase", self.parti_da, ttk.Combobox)]):
            ttk.Label(f, text=testo).grid(row=n, column=0, sticky="w", pady=2)
            w = tipo(f, textvariable=var, width=24)
            w.grid(row=n, column=1, sticky="ew", padx=(10, 0))
            self.campi.append(w)
        self.c_servo, _, self.c_impiego, *_, self.c_da = self.campi
        self.c_servo.bind("<<ComboboxSelected>>", lambda e: self._servo_scelto())
        self.c_impiego.bind("<<ComboboxSelected>>", lambda e: self._fasi())

        # altezza fissa: i pulsanti non devono spostarsi quando cambia il testo
        r = ttk.Frame(sx, height=int(112 * k), width=int(370 * k))
        r.pack_propagate(False)
        r.pack(fill="x")
        self.guida = ttk.Label(r, font=("Segoe UI", 11), wraplength=int(365 * k), justify="left")
        self.guida.pack(anchor="w")
        r = ttk.Frame(sx)
        r.pack(fill="x", pady=8)
        ttk.Label(r, text="Peso vero appeso (g)").pack(side="left")
        self.peso = tk.StringVar()
        self.e_peso = ttk.Entry(r, textvariable=self.peso, width=10)
        self.e_peso.pack(side="left", padx=10)

        self.b_avanti = ttk.Button(sx, style="Avanti.TButton", command=self._avanti)
        self.b_avanti.pack(fill="x")
        self.barra = ttk.Progressbar(sx, maximum=1.0)
        self.barra.pack(fill="x", pady=8)
        self.b_stop = tk.Button(sx, text="ARRESTO  (barra spaziatrice)", command=self._stop, bg="#c62828", fg="white",
                                activebackground="#8e0000", activeforeground="white", disabledforeground="#f0c4c4",
                                font=("Segoe UI", 13, "bold"), relief="flat", pady=10, takefocus=0)
        self.b_stop.pack(fill="x")
        ttk.Label(sx, text="Per l'emergenza vera spegnere l'alimentatore.", foreground="#68737d").pack(
            anchor="w", pady=(4, 0))

        piede = ttk.Frame(sx)
        piede.pack(side="bottom", fill="x")
        self.b_imp = ttk.Button(piede, text="Impostazioni", command=self._impostazioni)
        self.b_imp.pack(side="left")
        ttk.Button(piede, text="Apri cartella dati", command=self._apri_cartella).pack(side="left", padx=6)
        self.diario = tk.Text(sx, height=3, width=40, state="disabled", wrap="word", relief="flat",
                              bg="#f5f6f7", font=("Segoe UI", 9), takefocus=0)
        self.diario.pack(side="bottom", fill="both", expand=True, pady=10)

        colonne = [("servo", "Servo", 120), ("esemplare", "N.", 30), ("fase", "Fase", 38), ("carico_g", "Carico g", 60),
                   ("salita_s_60gradi", "Salita s/60°", 76), ("discesa_s_60gradi", "Discesa s/60°", 84),
                   ("centro_da_sotto_gradi", "Centro ↑ °", 66), ("centro_da_sopra_gradi", "Centro ↓ °", 66),
                   ("I_media_mA", "I media", 55), ("I_max_mA", "I max", 50),
                   ("esito", "Esito", 100)]
        self.tab = ttk.Treeview(dx, columns=[c[0] for c in colonne], show="headings", height=4, takefocus=0)
        for chiave, testo, larghezza in colonne:
            largo = chiave in ("servo", "esito")
            self.tab.heading(chiave, text=testo, anchor="w" if largo else "e")
            self.tab.column(chiave, width=int(larghezza * k), anchor="w" if largo else "e", stretch=largo)
        self.tab.pack(side="bottom", fill="x")
        self.contatori = ttk.Label(dx, foreground="#68737d")
        self.contatori.pack(side="bottom", anchor="w", pady=(0, 6))
        self.grafici = {
            "pos": Grafico(dx, "Posizione", "°", "#1565c0", 20, "pos", "tratteggio = comando", con_comando=True, k=k),
            "i": Grafico(dx, "Corrente", "mA", "#c2570c", 20, "i", decimali=0, k=k),
            "v": Grafico(dx, "Tensione", "V", "#2e7d32", 20, "v", decimali=2, k=k),
        }
        for g in self.grafici.values():
            g.pack(fill="both", expand=True, pady=(0, 8))

    def _elenchi(self):
        servo = [s["nome"] for s in self.imp["servo"]]
        impieghi = [i["nome"] for i in self.imp["impieghi"]]
        self.c_servo["values"], self.c_impiego["values"] = servo, impieghi
        if self.v["servo"].get() not in servo:
            self.v["servo"].set(servo[0])
            self.v["impiego"].set("")
        if self.v["impiego"].get() not in impieghi:
            self.v["impiego"].set(self._servo()["impiego"])
        self._fasi()

    def _servo(self):
        return next(s for s in self.imp["servo"] if s["nome"] == self.v["servo"].get())

    def _servo_scelto(self):
        self.v["impiego"].set(self._servo()["impiego"])
        self.parti_da.set("1")
        self._fasi()

    def _fasi(self):
        self.carichi = I.carichi(self.imp, self.v["impiego"].get())
        self.c_da["values"] = [str(n + 1) for n in range(len(self.carichi))]
        if int(self.parti_da.get()) > len(self.carichi):
            self.parti_da.set("1")

    def _aggiorna_porte(self):
        p = porte()
        self.c_porta["values"] = p
        if self.porta.get() not in p:
            self.porta.set(p[0])

    def _scrivi(self, testo):
        self.diario.configure(state="normal")
        self.diario.insert("end", f"{time.strftime('%H:%M:%S')}  {testo}\n")
        self.diario.see("end")
        self.diario.configure(state="disabled")

    # ------------------------------------------------------------ stati
    def _in_prova(self):
        return self.stato >= VUOTO

    def _cambia(self, stato):
        self.stato = stato
        self._mostra()

    def _mostra(self):
        n, totale = self.fase, len(self.carichi)
        g = self.carichi[n - 1] if n <= totale else 0
        guida, bottone = {
            SCOLLEGATO: ("Togli i pesi, scegli la porta e premi Collega: il collegamento riavvia l'Arduino.", None),
            COLLEGAMENTO: ("Aspetto l'Arduino...", None),
            PRONTO: ("Pesi tolti? Controlla che i grafici abbiano senso, compila i dati e avvia.", "Avvia test"),
            VUOTO: ("Portapesi VUOTO, alimentatore acceso, mani lontane: il servo sta per muoversi.",
                    "È vuoto: calibra"),
            CALIBRA: ("Calibrazione in corso...", None),
            CARICO: (f"Appendi {g:g} g per la fase {n} di {totale}. Il portapesi deve essere in basso: "
                     "se è in alto premi ARRESTO e cambia il verso del sensore nelle impostazioni.",
                     f"Peso appeso: avvia fase {n}"),
            AVVIO: (f"Parte la fase {n}...", None),
            IN_FASE: (f"Fase {n} di {totale} in corso.", None),
            FINE: ("Prova finita. Togli il peso, poi conferma: il servo resterà senza segnale.",
                   "Peso tolto: concludi"),
            ARRESTO: ("Arresto in corso. Se il servo non si ferma, spegni l'alimentatore.", None),
        }[self.stato]
        self.guida.configure(text=guida)
        self.b_avanti.configure(text=bottone or "...", state="normal" if bottone else "disabled")
        self.peso.set(f"{g:g}" if self.stato == CARICO else "")
        self.e_peso.configure(state="normal" if self.stato == CARICO else "disabled")
        libero = self.stato in (SCOLLEGATO, PRONTO)
        for w in self.campi:
            scelta = "readonly" if isinstance(w, ttk.Combobox) else "normal"
            w.configure(state=scelta if libero else "disabled")
        self.b_imp.configure(state="normal" if libero else "disabled")
        self.c_porta.configure(state="readonly" if self.stato == SCOLLEGATO else "disabled")
        self.b_collega.configure(text="Collega" if self.stato == SCOLLEGATO else "Scollega",
                                 state="normal" if libero else "disabled")
        self.b_stop.configure(state="normal" if self._in_prova() else "disabled")
        if self.stato != IN_FASE:
            self.barra["value"] = 0
        tieni_sveglio(self._in_prova())

    def _collega(self):
        if self.banco:
            self.banco.chiudi()
            self.banco = None
            self._cambia(SCOLLEGATO)
            return
        self.simulato = self.porta.get() == SIMULAZIONE
        try:
            link = Simulatore() if self.simulato else Seriale(self.porta.get().split(" - ")[0])
        except Exception as e:
            messagebox.showerror("Collegamento", f"Non riesco ad aprire la porta: {e}\n\n"
                                 "Se è aperto il monitor seriale dell'IDE di Arduino, chiudilo.")
            return
        for g in self.grafici.values():
            g.svuota()
        self.recenti.clear()
        self.banco = Banco(link, I.numero(self.imp["parametri"]["shunt_ohm"]))
        self.banco.start()
        self._cambia(COLLEGAMENTO)

    def _avanti(self):
        if self.stato == PRONTO:
            self._avvia_test()
        elif self.stato == VUOTO:
            self._cambia(CALIBRA)
            self.banco.esegui(I.comandi(self.imp, self._servo()) + ["CAL"])
        elif self.stato == CARICO:
            self._avvia_fase()
        elif self.stato == FINE:
            self._cambia(ARRESTO)
            self.banco.stop()

    def _avvia_test(self):
        if not (self.v["esemplare"].get().strip().isdigit() and 0 < (self._nominale() or 0) < 100):
            messagebox.showwarning("Dati della prova", "Servono il numero dell'esemplare e la tensione dell'alimentatore.")
            return
        manca = mancanti([c for _, c in self.recenti])
        if manca:
            self._scrivi("Test senza: " + ", ".join(manca))
        # i sensori mancanti si vedono gia' nei grafici: si chiede solo per il resto
        guai = {c: t for c, t in self._guai().items() if not any(c in canali for canali in manca.values())}
        if guai and not messagebox.askyesno("Sensori", "Qualcosa non torna:\n\n" + "\n".join(
                f"• {self.grafici[c].titolo}: {t}" for c, t in guai.items()) + "\n\nContinuare lo stesso?"):
            return
        if self.stato != PRONTO:             # scollegato mentre l'avviso era aperto
            return
        self.imp["ultimi"] = {c: v.get() for c, v in self.v.items() if c != "note"}
        try:
            I.salva(self.imp)
        except OSError as e:
            self._scrivi(f"Impostazioni non salvate: {e}")
        self.fase = int(self.parti_da.get())
        self._cambia(VUOTO)

    def _cartella(self):
        c = Path(self.imp["cartella"])
        return c / "simulazioni" if self.simulato else c

    def _avvia_fase(self):
        try:
            peso = I.numero(self.peso.get())
            if not 0 <= peso <= 50000:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Peso", "Scrivi il peso in grammi.")
            return
        scheda = {c: v.get().strip() for c, v in self.v.items()}
        scheda["tensione_V"] = self._nominale()
        scheda["sensori_mancanti"] = ", ".join(mancanti([c for _, c in self.recenti])) or "nessuno"
        testo = json.dumps({**self.imp["parametri"], "servo": self._servo(), "programma": VERSIONE}, ensure_ascii=False)
        try:
            r = Registro(self._cartella(), scheda, self.fase, peso, I.numero(self.imp["parametri"]["raggio_mm"]), testo)
        except OSError as e:
            messagebox.showerror("Dati", f"Non riesco a creare il file:\n{e}")
            return
        self._cambia(AVVIO)
        self.banco.avvia_fase(r)

    def _stop(self):
        if self.stato == VUOTO:
            self._cambia(PRONTO)
        elif self._in_prova() and self.banco:
            self.banco.stop()
            self._cambia(ARRESTO)

    def _spazio(self, evento):
        if self._in_prova():
            self._stop()

    # ------------------------------------------------------------ eventi dal banco
    def _evento(self, tipo, *x):
        if tipo == "pronto":
            self._scrivi("Arduino collegato")
            self._cambia(PRONTO)
            self.after(1500, self._controlla_sensori, self.banco)   # prima serve un secondo di dati
        elif tipo == "calibrato":
            stima = " (stimato: manca il sensore di posizione)" if x[1] else ""
            self._scrivi(f"Calibrato: {x[0]:.4f} gradi/µs{stima}".replace(".", ","))
            if self.stato == CALIBRA:
                self._cambia(CARICO)
        elif tipo == "avviata":
            self._scrivi(f"Fase {x[0]} avviata")
            self.inizio_fase = time.monotonic()
            if self.stato == AVVIO:
                self._cambia(IN_FASE)
        elif tipo == "riepilogo":
            self.tab.insert("", 0, values=[formatta(c, x[0][c]) for c in self.tab["columns"]])
            self.in_attesa.append((self._cartella(), x[0]))
            self._scrivi(f"Salvato {x[0]['file']}")
            self._scrivi_riepilogo()
        elif tipo == "fine":
            self._scrivi(f"Fase {x[0]} finita")
            if self.stato == IN_FASE:
                self.fase += 1
                self._cambia(CARICO if self.fase <= len(self.carichi) else FINE)
                self.bell()
        elif tipo == "avviso":
            self._scrivi(f"Avviso dall'Arduino: {x[0]}")
        elif tipo == "errore":
            self._scrivi(f"Errore: {x[0]}")
            if self.stato in (CALIBRA, AVVIO, IN_FASE):
                self.banco.stop()            # dopo un errore il servo resta senza segnale
                self._cambia(ARRESTO)
                messagebox.showerror("Errore", x[0])
        elif tipo == "stop":
            finita = self.fase > len(self.carichi)
            self._scrivi("Prova conclusa, servo senza segnale" if finita else f"ARRESTO: {x[0]}")
            chiesto = self.stato == ARRESTO
            self.parti_da.set("1" if finita else str(self.fase))
            self._cambia(PRONTO)
            if not finita:
                messagebox.showwarning("Arresto", (
                    "" if chiesto else f"L'Arduino ha fermato la prova: {x[0]}.\n\n") +
                    "Spegni l'alimentatore e togli il peso. Per ripartire serve una nuova calibrazione.")
        elif tipo == "perso":
            in_prova = self._in_prova()
            self._scrivi(f"Scollegato: {x[0]}")
            self.banco = None
            self._cambia(SCOLLEGATO)
            messagebox.showerror("Collegamento perso", x[0] + (
                "\n\nSPEGNI SUBITO L'ALIMENTATORE e togli il peso." if in_prova else ""))

    def _controlla_sensori(self, banco):
        """Dopo il collegamento: scrive nel diario quali sensori mancano, senza fermare niente."""
        if banco is not self.banco or self.stato != PRONTO or not self.recenti:
            return
        manca = mancanti([c for _, c in self.recenti])
        self._scrivi("Sensori che non rispondono: " + ", ".join(manca) if manca else "Sensori a posto")

    def report_callback_exception(self, tipo, valore, tb):
        """Un errore imprevisto non deve chiudere il programma: lo annota e si va avanti."""
        chiave = f"{tipo.__name__}: {valore}"
        if chiave in self.errori_visti:          # per esempio ripetuto a ogni aggiornamento dei grafici
            return
        self.errori_visti.add(chiave)
        registra_errore("".join(traceback.format_exception(tipo, valore, tb)))
        try:
            self._scrivi(f"Errore interno: {chiave}")
        except Exception:
            pass
        messagebox.showerror("Errore interno", f"{chiave}\n\nIl programma continua. Dettagli in:\n{file_errori()}")

    def _scrivi_riepilogo(self):
        self.ultimo_tentativo = time.monotonic()
        while self.in_attesa:
            try:
                aggiungi_riepilogo(*self.in_attesa[0])
            except OSError:
                return False
            self.in_attesa.pop(0)
        return True

    def _nominale(self):
        try:
            return I.numero(self.v["tensione_V"].get())
        except ValueError:
            return None

    def _guai(self):
        return controlla([c for _, c in self.recenti], self._nominale())

    # ------------------------------------------------------------ ciclo della finestra
    def _tick(self):
        # riprogrammato subito: un avviso aperto non deve fermare grafici e arresto
        self.after(100, self._tick)
        self._aggiorna()

    def _aggiorna(self):
        ora = time.monotonic()
        b = self.banco
        while b and b.campioni:
            istante, c = b.campioni.popleft()
            self.recenti.append((istante, c))
            self.ultimo_dato = istante
            for g in self.grafici.values():
                g.aggiungi(getattr(c, g.campo), c.cmd, istante)
        while self.recenti and ora - self.recenti[0][0] > 1:
            self.recenti.popleft()
        guai = self._guai()
        for chiave, g in self.grafici.items():
            g.guaio = guai.get(chiave, "")
            if ora - self.ultimo_dato > 1:
                g.valore = None
            g.disegna()
        testo = f"{len(self.recenti)} righe nell'ultimo secondo, {b.perse} perse dal collegamento" if b else ""
        if self.in_attesa:
            testo += "     riepilogo.csv non si lascia scrivere: se è aperto in Excel, chiudilo"
            if ora - self.ultimo_tentativo > 2:
                self._scrivi_riepilogo()
        self.contatori.configure(text=testo)
        if self.stato == IN_FASE:
            totale = I.numero(self.imp["parametri"]["fase_min"]) * 60
            passati = ora - self.inizio_fase
            self.barra["value"] = min(1.0, passati / totale)
            resta = max(0, round(totale - passati))
            self.guida.configure(text=f"Fase {self.fase} di {len(self.carichi)} in corso, "
                                      f"mancano {resta // 60}:{resta % 60:02d}.")
        while b and not b.eventi.empty():
            self._evento(*b.eventi.get())

    def _impostazioni(self):
        def salvate(nuove):
            self.imp = nuove
            if self.banco:
                self.banco.shunt_ohm = I.numero(nuove["parametri"]["shunt_ohm"])
            self._elenchi()
            self._mostra()
        FinestraImpostazioni(self, self.imp, salvate)

    def _apri_cartella(self):
        c = Path(self.imp["cartella"])
        c.mkdir(parents=True, exist_ok=True)
        os.startfile(c)

    def _esci(self):
        if self._in_prova():
            messagebox.showwarning("Prova in corso", "Prima premi ARRESTO o concludi la prova.")
            return
        if self.in_attesa and not self._scrivi_riepilogo() and not messagebox.askyesno(
                "Riepilogo", "riepilogo.csv non si lascia scrivere: uscendo adesso le ultime fasi non ci finiscono "
                "(i file delle fasi sono salvi). Uscire lo stesso?"):
            return
        if self.banco:
            self.banco.chiudi()
        tieni_sveglio(False)
        self.destroy()


def main():
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except OSError:
            pass
    threading.excepthook = lambda a: registra_errore(
        f"thread {a.thread.name if a.thread else ''}\n" + "".join(traceback.format_exception(a.exc_value)))
    try:
        App().mainloop()
    except Exception as e:
        registra_errore(traceback.format_exc())
        messagebox.showerror("Banco servo", f"Il programma si e' fermato: {e}\n\nDettagli in:\n{file_errori()}")
        sys.exit(1)
