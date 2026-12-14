"""python -m unittest discover test
I test con lo sketch vero servono g++ su Windows; senza, vengono saltati."""
import copy
import csv
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

from logger import impostazioni as I                                          # noqa: E402
from logger.banco import Banco                                                # noqa: E402
from logger.dati import (Analisi, Campione, Registro, aggiungi_riepilogo, controlla, leggi_riga,  # noqa: E402
                         mancanti)
from logger.simulatore import Simulatore                                      # noqa: E402

SCHEDA = {"servo": "KST DS113MG", "esemplare": "1", "impiego": "coda", "tensione_V": 7.4, "operatore": "x", "note": "a;b"}


def rapide(**altri):
    """Impostazioni con fasi da 6 secondi."""
    imp = copy.deepcopy(I.INIZIALI)
    imp["parametri"].update({"fase_min": 0.1, **altri})
    return imp


class SketchVero:
    """BancoServo.ino compilato per il PC."""
    exe = None

    def __init__(self, **guasti):
        self.p = subprocess.Popen([self.exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                  env={**os.environ, **{k: str(v) for k, v in guasti.items()}})
        self.q = queue.Queue()
        threading.Thread(target=self._pompa, daemon=True).start()

    def _pompa(self):
        while b := self.p.stdout.read(4096):
            self.q.put(b)

    def leggi(self):
        try:
            return self.q.get(timeout=0.05)
        except queue.Empty:
            return b""

    def scrivi(self, b):
        self.p.stdin.write(b)

    def chiudi(self):
        self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()


class Prove:
    """Stesse prove per il simulatore e per lo sketch vero."""
    def setUp(self):
        self.cartella = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cartella, ignore_errors=True)

    def collega(self, link):
        b = Banco(link)
        b.start()
        self.addCleanup(b.chiudi)
        self.aspetta(b, "pronto")
        return b

    def aspetta(self, b, tipo, secondi=15):
        scade = time.monotonic() + secondi
        while True:
            e = b.eventi.get(timeout=max(0.01, scade - time.monotonic()))
            if e[0] == tipo:
                return e
            self.assertNotIn(e[0], ("errore", "perso", "stop"), e)

    def calibra(self, b, imp):
        b.esegui(I.comandi(imp, imp["servo"][0]) + ["CAL"])
        return self.aspetta(b, "calibrato")[1]

    def fase(self, b, n=1):
        r = Registro(self.cartella, SCHEDA, n, 500, 20)
        b.avvia_fase(r)
        self.aspetta(b, "avviata")
        return r

    def test_prova_completa(self):
        b = self.collega(self.nuovo())
        self.assertAlmostEqual(self.calibra(b, rapide()), 0.09, delta=0.002)
        for n in (1, 2):
            r = self.fase(b, n)
            riga = self.aspetta(b, "riepilogo")[1]
            self.aspetta(b, "fine")
            self.assertEqual(riga["esito"], "completa")
            self.assertEqual(riga["righe_perse"], 0)
            self.assertGreater(riga["righe"], 1150)
            self.assertAlmostEqual(riga["salita_s_60gradi"], 60 / self.VEL, delta=0.02)
            self.assertAlmostEqual(riga["discesa_s_60gradi"], 60 / self.VEL, delta=0.02)
            self.assertAlmostEqual(riga["centro_da_sotto_gradi"], 0, delta=1)
            self.assertAlmostEqual(riga["coppia_kgcm"], 1.0)
            testo = r.percorso.read_text(encoding="utf-8-sig").splitlines()
            self.assertEqual(sum(not x.startswith("#") for x in testo), riga["righe"] + 1)
            self.assertIn("completa", testo[-1])
        b.stop()
        self.aspetta(b, "stop")

    def test_messaggio_rovinato(self):
        """Un messaggio che non si capisce non fa cadere il collegamento."""
        link = self.nuovo()
        b = self.collega(link)
        leggi, rovinato = link.leggi, [b"#END x\n"]
        link.leggi = lambda: (rovinato.pop() if rovinato else b"") + leggi()
        self.assertIn("non capito", self.aspetta_errore(b))
        time.sleep(1.5)
        self.assertTrue(b.is_alive())
        self.calibra(b, rapide())

    def aspetta_errore(self, b, secondi=5):
        scade = time.monotonic() + secondi
        while True:
            e = b.eventi.get(timeout=max(0.01, scade - time.monotonic()))
            self.assertNotEqual(e[0], "perso", e)
            if e[0] == "errore":
                return e[1]

    def test_arresto(self):
        b = self.collega(self.nuovo())
        self.calibra(b, rapide())
        self.fase(b)
        time.sleep(1.5)
        b.stop()
        self.assertIn("interrotta", self.aspetta(b, "riepilogo")[1]["esito"])
        self.aspetta(b, "stop")
        self.calibra(b, rapide())            # si riparte


class ConSimulatore(Prove, unittest.TestCase):
    VEL = 500
    nuovo = Simulatore


@unittest.skipUnless(os.name == "nt" and shutil.which("g++"), "serve g++ su Windows")
class ConSketchVero(Prove, unittest.TestCase):
    VEL = 400
    nuovo = SketchVero

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        ino = (RADICE / "arduino/BancoServo/BancoServo.ino").read_text(encoding="utf-8")
        (cls.dir / "sketch.inc").write_text(
            "\n".join(r for r in ino.splitlines() if not r.startswith("#include")), encoding="utf-8")
        SketchVero.exe = str(cls.dir / "sketch.exe")
        subprocess.run(["g++", "-std=c++17", "-O1", "-static", "-I", str(cls.dir),
                        str(RADICE / "test/sketch_pc.cpp"), "-o", SketchVero.exe], check=True)

    def ferma(self, motivo, imp=None, **guasti):
        b = self.collega(SketchVero(**guasti))
        self.calibra(b, imp or rapide(err_passi=2))
        self.fase(b)
        self.assertIn(motivo, self.aspetta(b, "riepilogo")[1]["esito"])
        self.assertIn(motivo, self.aspetta(b, "stop")[1])

    def test_posizione_scollegata(self):
        self.ferma("posizione non leggibile", GUASTO_POS=9)

    def test_servo_bloccato(self):
        self.ferma("non raggiunge la posizione", SERVO_BLOCCATO=8)

    def test_senza_sensori(self):
        """Senza moduli: dice cosa manca, calibra con gli angoli stimati e la fase va fino in fondo."""
        b = self.collega(SketchVero(SENZA_SENSORI=0))
        time.sleep(1.2)
        campioni = [c for _, c in b.campioni]
        self.assertGreater(len(campioni), 10)
        self.assertEqual(list(mancanti(campioni)), ["posizione (AS5600)", "corrente e tensione (INA219)"])
        b.esegui(I.comandi(rapide(), I.INIZIALI["servo"][0]) + ["CAL"])
        self.assertEqual(self.aspetta(b, "calibrato")[1:], (-0.09, True))      # verso -1, 0,09 gradi/us
        self.fase(b)
        riga = self.aspetta(b, "riepilogo")[1]
        self.assertEqual(riga["esito"], "completa")
        self.assertGreater(riga["righe"], 1000)
        self.assertIsNone(riga["salita_s_60gradi"])
        self.assertIsNone(riga["I_media_mA"])

    def test_pc_scollegato(self):
        """Se il PC tace, l'Arduino si ferma da solo."""
        s = SketchVero()
        self.addCleanup(s.chiudi)
        for c in I.comandi(rapide(), I.INIZIALI["servo"][0]) + ["CAL"]:
            s.scrivi(c.encode() + b"\n")
        fine, testo = time.monotonic() + 14, b""
        while time.monotonic() < fine and b"#STOP" not in testo:
            testo += s.leggi()
        self.assertIn(b"#CAL", testo)
        self.assertIn(b"#STOP PC scollegato", testo)

    def test_comandi_sbagliati(self):
        s = SketchVero()
        self.addCleanup(s.chiudi)
        for c in ["RUN 1", "SET us_min 3", "SET boh 1", "SET", "CICLO 95", "CICLO", "CICLO 1x", "PIPPO", "Z" * 300]:
            s.scrivi(c.encode() + b"\n")
        s.scrivi(b"GET\n")
        testo = b""
        fine = time.monotonic() + 3
        while time.monotonic() < fine and b"#PAR CICLO" not in testo:
            testo += s.leggi()
        self.assertEqual(testo.count(b"#ERR"), 9, testo.decode())
        self.assertIn(b"#PAR us_min 900", testo)
        self.assertIn(b"#PAR CICLO 45 -45 0 -45 45 0", testo)


class Dati(unittest.TestCase):
    def test_riga_rovinata(self):
        corpo = "D,5,1000000,1,2,-4500,-4390,-123,7400,0"
        x = 0
        for c in corpo.encode():
            x ^= c
        c = leggi_riga(f"{corpo}*{x:02X}", 0.1)
        self.assertEqual((c.seq, c.t, c.cmd, c.pos, c.v), (5, 1.0, -45, -43.9, 7.4))
        self.assertAlmostEqual(c.i, -12.3)
        self.assertIsNone(leggi_riga(f"{corpo.replace('7400', '7500')}*{x:02X}", 0.1))
        self.assertIsNone(leggi_riga("D,1,2", 0.1))

    def test_controlli(self):
        ok = dict(seq=0, t=0, fase=0, passo=0, cmd=0, pos=0, i=100, v=7.4, flag=0)
        def guai(**k):
            return controlla([Campione(**{**ok, **k})] * 5, 7.4)
        self.assertEqual(guai(), {})
        self.assertIn("negativa", guai(i=-300)["i"])
        self.assertIn("spento", guai(v=0)["v"])
        self.assertIn("scollegato", guai(flag=1, pos=None)["pos"])
        self.assertEqual(set(guai(flag=2, i=None, v=None)), {"i", "v"})
        self.assertIn("magnete", guai(flag=8)["pos"])

    def test_sensori_mancanti(self):
        ok = Campione(0, 0, 0, 0, None, 0, 100, 7.4, 0)
        self.assertEqual(mancanti([ok] * 3), {})
        self.assertEqual(list(mancanti([ok, ok._replace(flag=1 | 8)])), ["posizione (AS5600)"])
        self.assertEqual(list(mancanti([ok._replace(flag=8)])), ["magnete dell'AS5600"])
        self.assertEqual(mancanti([ok._replace(flag=2)]), {"corrente e tensione (INA219)": ("i", "v")})
        self.assertEqual(len(mancanti([ok._replace(flag=1 | 2 | 4 | 8)])), 2)

    def test_centramento_per_verso(self):
        a = Analisi()
        t = 0
        for passo, cmd, pos in [(1, 45, 45), (2, -45, -45), (3, 0, -0.5), (4, -45, -45), (5, 45, 45), (6, 0, 0.8)]:
            for _ in range(200):
                a.aggiungi(Campione(0, t, 1, passo, cmd, pos, 100, 7.4, 0))
                t += 0.005
        r = a.risultati(True)
        self.assertAlmostEqual(r["centro_da_sotto_gradi"], -0.5)
        self.assertAlmostEqual(r["centro_da_sopra_gradi"], 0.8)

    def test_riepilogo_excel(self):
        with tempfile.TemporaryDirectory() as d:
            r = Registro(d, SCHEDA, 1, 512.5, 20)
            r.scrivi(Campione(0, 0.1, 1, 1, 45, 0, 100, 7.4, 0))
            riga = r.chiudi("completa")
            (Path(d) / "riepilogo.csv").write_text("﻿data;servo\n1;2\n", encoding="utf-8")   # formato vecchio
            aggiungi_riepilogo(d, {**riga, "note": "a, b"})
            aggiungi_riepilogo(d, riga)
            with open(Path(d) / "riepilogo.csv", encoding="utf-8-sig", newline="") as f:
                righe = list(csv.DictReader(f))
            vecchi = list(Path(d).glob("riepilogo_vecchio_*.csv"))
            self.assertEqual(len(vecchi), 1)
            self.assertEqual(vecchi[0].read_text(encoding="utf-8-sig"), "data;servo\n1;2\n")
        self.assertEqual(len(righe), 2)
        self.assertEqual((righe[0]["carico_g"], righe[0]["tensione_V"], righe[0]["note"]), ("512.5", "7.4", "a, b"))
        self.assertEqual(righe[1]["note"], "a;b")

    def test_fase_excel(self):
        """CSV della fase per Excel in inglese: BOM, virgola, intestazione in due colonne."""
        with tempfile.TemporaryDirectory() as d:
            r = Registro(d, {**SCHEDA, "note": 'virgola, "virgolette" e più'}, 1, 512.5, 20, '{"a": 1, "b": 2}')
            r.scrivi(Campione(0, 0.1, 1, 1, 45, None, 100, 7.4, 1))
            r.chiudi("interrotta: prova, con virgola")
            grezzo = r.percorso.read_bytes()
            with open(r.percorso, encoding="utf-8-sig", newline="") as f:
                righe = list(csv.reader(f))
        self.assertTrue(grezzo.startswith(b"\xef\xbb\xbf# data,"))
        meta = {x[0]: x[1] for x in righe if x[0].startswith("#")}
        self.assertTrue(all(len(x) == 2 for x in righe if x[0].startswith("#")))
        self.assertEqual(meta["# note"], 'virgola, "virgolette" e più')
        self.assertEqual(meta["# impostazioni"], '{"a": 1, "b": 2}')
        self.assertEqual(meta["# esito"], "interrotta: prova, con virgola")
        self.assertEqual(meta["# righe perse"], "0")
        dati = [x for x in righe if not x[0].startswith("#")]
        self.assertEqual(dati[0], Registro.COLONNE.split(","))
        self.assertEqual(dati[1], ["0.100000", "1", "512.5", "1", "45.00", "nan", "100.0", "7.400", "1"])

    def test_impostazioni(self):
        I.valida(copy.deepcopy(I.INIZIALI))
        for chiave, valore in [("ciclo", "45 x"), ("verso", 0), ("shunt_ohm", "0"), ("err_max", "boh"), ("gradi_us", 1)]:
            with self.assertRaises(ValueError):
                I.valida(rapide(**{chiave: valore}))
        imp = rapide(passo_s="0,5")
        self.assertIn("SET passo_ms 500", I.comandi(imp, imp["servo"][0]))
        self.assertIn("SET gpu_stima 900", I.comandi(imp, imp["servo"][0]))


if __name__ == "__main__":
    unittest.main()
