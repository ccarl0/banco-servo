"""Collegamento con l'Arduino. Gira in un thread suo, cosi' la finestra non rallenta i dati."""
import queue
import threading
import time
from collections import deque

from .dati import leggi_riga


class Seriale:
    """Porta USB. Aprirla riavvia l'Arduino."""
    def __init__(self, porta):
        import serial
        self._s = serial.Serial(porta, 250000, timeout=0.05, write_timeout=1)
        if hasattr(self._s, "set_buffer_size"):
            self._s.set_buffer_size(rx_size=65536)

    def leggi(self):
        return self._s.read(max(1, self._s.in_waiting))

    def scrivi(self, b):
        self._s.write(b)

    def chiudi(self):
        self._s.close()


class Banco(threading.Thread):
    """Eventi in self.eventi, come tuple:
    ("pronto",) ("calibrato", gradi_per_us, stimato) ("avviata", n) ("riepilogo", riga) ("fine", n)
    ("stop", motivo) ("errore", testo) ("avviso", testo) ("perso", testo)
    I campioni finiscono in self.campioni come (istante, campione), da svuotare dalla finestra."""

    ATTESE = {"CAL": ("#CAL", 8), "RUN": ("#START", 5)}

    def __init__(self, collegamento, shunt_ohm=0.1):
        super().__init__(daemon=True)
        self.link = collegamento
        self.shunt_ohm = shunt_ohm
        self.eventi = queue.Queue()
        self.campioni = deque(maxlen=20000)
        self.perse = self.rovinate = 0
        self._comandi = queue.Queue()     # dalla finestra
        self._coda = deque()              # ancora da inviare
        self._atteso = None               # (comando, risposta attesa, scadenza)
        self._stop_scade = None
        self._registro = None
        self._collegato = False
        self._seq = None
        self._chiudi = threading.Event()

    # ---- chiamate dalla finestra
    def esegui(self, righe):
        self._comandi.put(("righe", list(righe)))

    def avvia_fase(self, registro):
        self._comandi.put(("fase", registro))

    def stop(self):
        self._comandi.put(("stop", None))

    def chiudi(self):
        self._chiudi.set()
        self.join(5)

    # ---- thread
    def run(self):
        resto = b""
        inizio = ultimo_ping = ultimi_dati = time.monotonic()
        try:
            while not self._chiudi.is_set():
                dati = self.link.leggi()
                ora = time.monotonic()
                if dati:
                    *righe, resto = (resto + dati).split(b"\n")
                    resto = resto[-200:]
                    ultimi_dati = ora
                    for r in righe:
                        self._riga_sicura(r.decode("latin-1").strip())
                self._dalla_finestra()
                if ora - ultimo_ping >= 1:
                    ultimo_ping = ora
                    self._invia("PING" if self._collegato else "ID")
                if not self._collegato and ora - inizio > 8:
                    raise OSError("nessuna risposta: porta giusta? sketch BancoServo caricato?")
                if self._collegato and ora - ultimi_dati > 10:
                    raise OSError("l'Arduino non risponde piu'")
                if self._stop_scade and ora > self._stop_scade:
                    self._invia_stop()
                if self._atteso and ora > self._atteso[2]:
                    comando, self._atteso = self._atteso[0], None
                    self._fallito(f"nessuna risposta a «{comando}»")
        except Exception as e:            # cavo staccato, porta occupata, disco pieno...
            self._interrompi(f"collegamento perso: {e}")
            self.eventi.put(("perso", str(e)))
        finally:
            if self._registro:
                self._interrompi("programma chiuso")
            try:
                self.link.chiudi()
            except Exception:
                pass

    def _invia(self, riga):
        self.link.scrivi(riga.encode("ascii") + b"\n")

    def _invia_stop(self):
        self._invia("STOP")
        self._stop_scade = time.monotonic() + 3      # l'arresto dura circa 1 s; poi si ripete

    def _dalla_finestra(self):
        while True:
            try:
                tipo, x = self._comandi.get_nowait()
            except queue.Empty:
                return
            if tipo == "stop":
                self._coda.clear()
                self._atteso = None
                self._invia_stop()
            elif tipo == "righe":
                self._coda.extend(x)
                self._prossimo()
            else:
                self._registro = x
                self._coda.append(f"RUN {x.fase}")
                self._prossimo()

    def _prossimo(self):
        if self._atteso or not self._coda:
            return
        riga = self._coda.popleft()
        risposta, secondi = self.ATTESE.get(riga.split()[0], ("#OK " + riga, 2))
        self._atteso = (riga, risposta, time.monotonic() + secondi)
        self._invia(riga)

    def _fallito(self, testo):
        self._coda.clear()
        self._interrompi(testo)
        self.eventi.put(("errore", testo))

    def _interrompi(self, motivo):
        if self._registro:
            r, self._registro = self._registro, None
            self._chiudi_registro(r, motivo)

    def _chiudi_registro(self, r, esito):
        if not r.analisi.righe:           # fase mai partita: niente file vuoti
            r.scarta()
            return
        try:
            self.eventi.put(("riepilogo", r.chiudi(esito)))
        except OSError as e:
            self.eventi.put(("errore", f"file della fase non chiuso bene: {e}"))

    def _riga_sicura(self, r):
        """Una riga che non si capisce non deve far cadere il collegamento."""
        try:
            self._riga(r)
        except (ValueError, IndexError):
            self.rovinate += 1
            # un messaggio dell'Arduino rovinato: durante la prova meglio fermarsi che restare in attesa
            self._fallito(f"messaggio non capito: {r[:60]}")

    def _riga(self, r):
        if r.startswith("D,"):
            self._dati(r)
        elif r.startswith("#ID"):
            self._id(r)
        elif r.startswith("#STOP"):
            self._stop_scade = self._atteso = None
            self._coda.clear()
            motivo = r[6:]
            self._interrompi(f"interrotta: {motivo}")
            self.eventi.put(("stop", motivo))
        elif r.startswith("#END"):
            self._interrompi("completa")
            self.eventi.put(("fine", int(r.split()[1])))
        elif r.startswith("#ERR"):
            if self._atteso and r != "#ERR occupato":
                comando, self._atteso = self._atteso[0], None
                self._fallito(f"{r[5:]} ({comando})")
            else:                         # per esempio un PING rovinato: la prova continua
                self.eventi.put(("avviso", r[5:]))
        elif self._atteso and r.startswith(self._atteso[1]):
            if r.startswith("#OK") and r != self._atteso[1]:
                self._atteso = None
                self._fallito(f"risposta diversa dal comando: {r}")
                return
            self._atteso = None
            if r.startswith("#CAL"):
                p = r.split()
                self.eventi.put(("calibrato", int(p[1]) / 1e6, p[2:] == ["nan"]))
            elif r.startswith("#START"):
                self._seq = 0
                self.eventi.put(("avviata", int(r.split()[1])))
            self._prossimo()

    def _id(self, r):
        if r.split()[:3] != ["#ID", "BANCO-SERVO", "3"]:
            raise OSError(f"sketch non compatibile ({r}): carica sull'Arduino lo sketch BancoServo "
                          "della stessa versione del programma")
        if not self._collegato:
            self._collegato = True
            self.eventi.put(("pronto",))
        elif r.endswith("AVVIO"):
            raise OSError("l'Arduino si e' riavviato da solo: controllare cavo USB e masse")

    def _dati(self, r):
        c = leggi_riga(r, self.shunt_ohm)
        if c is None:
            self.rovinate += 1            # mancheranno anche dalla sequenza
            return
        if self._seq is not None:
            salto = (c.seq - self._seq) % 65536
            self.perse += salto
            if self._registro and c.fase:
                self._registro.perse += salto
        self._seq = (c.seq + 1) % 65536
        self.campioni.append((time.monotonic(), c))
        if self._registro and not c.fase and self._registro.analisi.righe:
            self._interrompi("interrotta: messaggio di fine fase perso")
            self._invia_stop()
        if self._registro and c.fase == self._registro.fase:
            self._registro.scrivi(c)
