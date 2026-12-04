"""Arduino finto, per provare il programma senza banco. Parla il protocollo 1 di BancoServo.ino."""
import random
import time


class Simulatore:
    GRADI_PER_US = 0.09
    VELOCITA = 500.0          # gradi/s

    def __init__(self):
        self.t0 = time.monotonic()
        self.par = {"passo_ms": 1000, "fase_ms": 300000, "campione_us": 5000, "basso": -45, "t_max": 8000}
        self.ciclo = [45, -45, 0, -45, 45, 0]
        self.out = bytearray(b"#ID BANCO-SERVO 1 AVVIO\n")
        self.resto = b""
        self.dopo = []                    # (istante, funzione): azioni che richiedono tempo
        self.fase = self.seq = self.contatore = 0
        self.attivo = self.calibrato = False
        self.cmd = self.pos = 0.0
        self.temp = 24.0
        self.ultimo = self.prossimo = self._ora()
        self.inizio = 0.0

    def _ora(self):
        return time.monotonic() - self.t0

    def _di(self, testo):
        self.out += testo.encode() + b"\n"

    def scrivi(self, b):
        *righe, self.resto = (self.resto + b).split(b"\n")
        for r in righe:
            self._comando(r.decode().split())

    def chiudi(self):
        pass

    def _tra(self, secondi, f):
        self.dopo.append((self._ora() + secondi, f))

    def _comando(self, c):
        if not c or c[0] == "PING":
            return
        if c[0] == "ID":
            self._di("#ID BANCO-SERVO 1")
        elif c[0] == "STOP":
            self.dopo.clear()
            self._arresto("richiesto dal PC")
        elif self.fase:
            self._di("#ERR prova in corso")
        elif c[0] in ("SET", "CICLO") and self.calibrato:
            self._di("#ERR servo attivo: prima STOP")
        elif c[0] == "SET":
            self.par[c[1]] = int(c[2])
            self._di("#OK " + " ".join(c))
        elif c[0] == "CICLO":
            self.ciclo = [int(a) for a in c[1:]]
            self._di("#OK " + " ".join(c))
        elif c[0] == "CAL":
            self.attivo = True
            self._tra(2, self._calibrato)
        elif c[0] == "RUN":
            if not self.calibrato:
                self._di("#ERR prima calibrare")
                return
            self.cmd = 0
            self._tra(1.5, lambda: self._via(int(c[1])))
        else:
            self._di("#ERR comando sconosciuto")

    def _calibrato(self):
        self.calibrato = True
        self.cmd = self.par["basso"]
        self._di(f"#CAL {round(self.GRADI_PER_US * 1e6)} 1234")

    def _via(self, n):
        self.fase, self.seq, self.contatore = n, 0, 0
        self.cmd = self.ciclo[0]
        self.inizio = self.prossimo = self._ora()
        self._di(f"#START {n}")

    def _arresto(self, motivo):
        self.fase = 0
        self.attivo = self.calibrato = False
        self.cmd = self.par["basso"]
        self._di("#STOP " + motivo)

    def leggi(self):
        time.sleep(0.01)
        ora = self._ora()
        for azione in [d for d in self.dopo if d[0] <= ora]:
            self.dopo.remove(azione)
            azione[1]()
        while self.prossimo <= ora:
            self._campione(self.prossimo)
            self.prossimo += self.par["campione_us"] / 1e6 if self.fase else 0.05
        b, self.out = bytes(self.out), bytearray()
        return b

    def _campione(self, ora):
        if self.fase:
            t = ora - self.inizio
            if t >= (self.contatore + 1) * self.par["passo_ms"] / 1000:
                if t >= self.par["fase_ms"] / 1000:
                    self._di(f"#END {self.fase}")
                    self.fase = 0
                    self.cmd = self.par["basso"]
                else:
                    self.contatore += 1
                    self.cmd = self.ciclo[self.contatore % len(self.ciclo)]
        dt, self.ultimo = max(0.0, ora - self.ultimo), ora
        limite = self.VELOCITA * dt
        mosso = max(-limite, min(limite, self.cmd - self.pos))
        self.pos += mosso
        ampere = 0.0
        if self.attivo:
            ampere = 0.14 + 0.08 * self.fase + (0.9 if abs(mosso) > 0.05 else 0)
        self.temp += dt * (ampere * 0.15 - (self.temp - 24) * 0.004)
        ampere += random.gauss(0, 0.004)
        volt = 7.4 - 0.12 * ampere + random.gauss(0, 0.004)
        pos = self.pos - 0.3 * self.fase + random.gauss(0, 0.04)
        passo = self.contatore % len(self.ciclo) + 1 if self.fase else 0
        t_us = round((ora - self.inizio if self.fase else ora) * 1e6)
        corpo = (f"D,{self.seq},{t_us},{self.fase},{passo},"
                 f"{round(self.cmd * 100) if self.attivo else 'nan'},{round(pos * 100)},"
                 f"{round(ampere * 10000)},{round(volt * 1000)},{round(self.temp * 4) * 25},0")
        self.seq = (self.seq + 1) % 65536
        x = 0
        for b in corpo.encode():
            x ^= b
        self._di(f"{corpo}*{x:02X}")
        if self.attivo and self.temp * 100 >= self.par["t_max"]:
            self._arresto("temperatura massima")
