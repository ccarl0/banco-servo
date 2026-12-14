r"""Proto shield per Arduino Uno del banco servo: stessa funzione della breadboard (collegamenti_breadboard.png).
Uso: python shield.py  ->  shield_millefori.png. Controlla da solo che ogni collegamento richiesto ci sia e che non ci siano corti.
Griglia: colonne 1-22 da sinistra (lato USB) a destra, righe A-N dall'alto (lato pin digitali). Vista dal lato componenti."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# ------------------------------------------------ componenti: piedino -> foro (riga, colonna)
RIGHE = 'ABCDEFGHIJKLMN'
def h(r, c): return (r, c)
PIN = {
    # moduli su strip femmina in riga B, corpo verso il basso (righe C-H): per questo l'ordine dei piedini e' rovesciato
    'INA.VIN+': h('B', 2), 'INA.VIN-': h('B', 3), 'INA.SDA': h('B', 4), 'INA.SCL': h('B', 5), 'INA.GND': h('B', 6), 'INA.VCC': h('B', 7),
    'MAX.CLK': h('B', 10), 'MAX.CS': h('B', 11), 'MAX.DO': h('B', 12), 'MAX.GND': h('B', 13), 'MAX.3Vo': h('B', 14), 'MAX.Vin': h('B', 15),
    # morsetto alimentazione (passo 5 mm = 2 fori), condensatore, connettore servo (- + S dall'alto), connettore AS5600
    'ALIM.+': h('B', 22), 'ALIM.-': h('D', 22), 'C.+': h('B', 19), 'C.-': h('D', 19),
    'SERVO.-': h('G', 22), 'SERVO.+': h('H', 22), 'SERVO.S': h('I', 22),
    'AS.VCC': h('N', 16), 'AS.GND': h('N', 17), 'AS.SCL': h('N', 18), 'AS.SDA': h('N', 19),
}
# collegamenti verso i pin dell'Arduino: fori della shield accanto agli strip
ARD = {'D13': 'D13', 'D12': 'D12', 'D10': 'D10', 'D9': 'D9', 'SDA': 'SDA', 'SCL': 'SCL', '5V': '5V', 'GND': 'GND basso'}
# ------------------------------------------------ fili. tipo: 'p' potenza (0.5 mm2, sopra), 's' segnale (isolato, sopra), 'b' barra nuda sotto
FILI = [
    ('p', 'ALIM.+', 'C.+'), ('p', 'C.+', 'INA.VIN+'), ('p', 'INA.VIN-', 'SERVO.+'),
    ('p', 'ALIM.-', 'C.-'), ('p', 'C.-', 'SERVO.-'), ('s', 'SERVO.-', 'GNDBUS'),
    ('b', 'BUS5V', 'BUS5V'), ('b', 'GNDBUS', 'GNDBUS'),
    ('s', 'ARD.5V', 'BUS5V'), ('s', 'ARD.GND', 'GNDBUS'),
    ('s', 'MAX.Vin', 'BUS5V'), ('s', 'INA.VCC', 'BUS5V'), ('s', 'AS.VCC', 'BUS5V'),
    ('s', 'MAX.GND', 'GNDBUS'), ('s', 'INA.GND', 'GNDBUS'), ('s', 'AS.GND', 'GNDBUS'),
    ('s', 'ARD.SDA', 'INA.SDA'), ('s', 'INA.SDA', 'AS.SDA'), ('s', 'ARD.SCL', 'INA.SCL'), ('s', 'INA.SCL', 'AS.SCL'),
    ('s', 'ARD.D13', 'MAX.CLK'), ('s', 'ARD.D12', 'MAX.DO'), ('s', 'ARD.D10', 'MAX.CS'), ('s', 'ARD.D9', 'SERVO.S'),
]
# reti richieste (dallo sketch BancoServo e dallo schema su breadboard)
RETI = {
    'V_ALIM': {'ALIM.+', 'C.+', 'INA.VIN+'},
    'V_SERVO': {'INA.VIN-', 'SERVO.+'},
    'GND': {'ALIM.-', 'C.-', 'SERVO.-', 'ARD.GND', 'MAX.GND', 'INA.GND', 'AS.GND', 'GNDBUS'},
    '5V': {'ARD.5V', 'MAX.Vin', 'INA.VCC', 'AS.VCC', 'BUS5V'},
    'SDA': {'ARD.SDA', 'INA.SDA', 'AS.SDA'}, 'SCL': {'ARD.SCL', 'INA.SCL', 'AS.SCL'},
    'SCK': {'ARD.D13', 'MAX.CLK'}, 'MISO': {'ARD.D12', 'MAX.DO'}, 'CS': {'ARD.D10', 'MAX.CS'}, 'SERVO': {'ARD.D9', 'SERVO.S'},
}
def verifica():
    padre = {}
    def f(x):
        padre.setdefault(x, x)
        while padre[x] != x: x = padre[x]
        return x
    for _, a, b in FILI: padre[f(a)] = f(b)
    errori = []
    for n, s in RETI.items():
        if len({f(x) for x in s}) != 1: errori.append(f'rete {n} non collegata del tutto')
    radici = {n: f(next(iter(s))) for n, s in RETI.items()}
    if len(set(radici.values())) != len(radici): errori.append(f'corto tra reti: {radici}')
    tutti = set().union(*RETI.values())
    for _, a, b in FILI:
        for x in (a, b):
            if x not in tutti: errori.append(f'piedino non previsto: {x}')
    usati = {}
    for k, v in PIN.items(): usati.setdefault(v, []).append(k)
    errori += [f'due piedini nello stesso foro: {v}' for v, k in usati.items() if len(k) > 1]
    return errori

# ------------------------------------------------ disegno
S = 2; W, H = 2600, 1220
im = Image.new('RGB', (W * S, H * S), 'white'); d = ImageDraw.Draw(im)
def F(n, b=False): return ImageFont.truetype('segoeuib.ttf' if b else 'segoeui.ttf', n * S)
def P(*v): return [x * S for x in v]
INK, GRI = (28, 32, 40), (100, 106, 118)
ROSSO, NERO, VERDE, GIALLO, ARANCIO, VIOLA, BIANCO, MARR = (214, 40, 40), (35, 35, 38), (30, 150, 70), (225, 180, 0), (240, 120, 20), (130, 70, 170), (190, 190, 196), (120, 70, 40)
def rett(x0, y0, x1, y1, f, o=INK, r=8, w=2): d.rounded_rectangle(P(x0, y0, x1, y1), radius=r * S, fill=f, outline=o, width=w * S)
def testo(x, y, t, n=24, b=False, c=INK, a='la', bordo=False):
    d.text(P(x, y), t, c, F(n, b), anchor=a, **({'stroke_width': 5 * S, 'stroke_fill': 'white'} if bordo else {}))
U = 44; BX, BY = 70, 190                        # 0.1 pollici = 44 px; angolo in alto a sinistra della scheda
def X(inch): return BX + inch * 10 * U
def Y(inch): return BY + (2.1 - inch) * 10 * U    # y in pollici dal bordo basso
def foro(rc): r, c = rc; return X(0.35 + 0.1 * (c - 1)), Y(1.80 - 0.1 * RIGHE.index(r))
# scheda e area millefori
rett(X(0), Y(2.1), X(2.7), Y(0), (40, 120, 70), (20, 70, 40), 20, 3)
for c in range(1, 23):
    for r in RIGHE:
        x, y = foro((r, c)); d.ellipse(P(x - 9, y - 9, x + 9, y + 9), fill=(205, 170, 90)); d.ellipse(P(x - 4, y - 4, x + 4, y + 4), fill=(20, 40, 25))
for c in (1, 5, 10, 15, 20, 22): x, y = foro(('A', c)); testo(x, y - 30, str(c), 18, c=(220, 235, 225), a='mm')
for r in RIGHE: x, y = foro((r, 1)); testo(x - 24, y, r, 18, c=(220, 235, 225), a='mm')
# connettori dell'Arduino (posizioni indicative: usare le scritte della propria shield)
TOP = [('SCL', .84), ('SDA', .94), ('AREF', 1.04), ('GND', 1.14), ('D13', 1.24), ('D12', 1.34), ('D11', 1.44), ('D10', 1.54), ('D9', 1.64), ('D8', 1.74)] + [(f'D{7 - i}', 1.9 + i * .1) for i in range(8)]
BOT = [('', 1.0), ('IOREF', 1.1), ('RST', 1.2), ('3.3V', 1.3), ('5V', 1.4), ('GND', 1.5), ('GND ', 1.6), ('Vin', 1.7)] + [(f'A{i}', 1.9 + i * .1) for i in range(6)]
pad = {}
for lista, yy, su in ((TOP, 2.0, True), (BOT, 0.1, False)):
    for n, xx in lista:
        x, y = X(xx), Y(yy); d.rectangle(P(x - 13, y - 13, x + 13, y + 13), fill=(30, 30, 30)); d.ellipse(P(x - 5, y - 5, x + 5, y + 5), fill=(205, 170, 90))
        if n:
            pad.setdefault(n.strip() + ('' if su else ' basso'), (x, y)); pad.setdefault(n.strip(), (x, y))
            tmp = Image.new('RGBA', (70 * S, 24 * S), (0, 0, 0, 0)); ImageDraw.Draw(tmp).text((0, 0), n.strip(), INK, F(17, True)); tmp = tmp.rotate(90, expand=True)
            im.paste(tmp, (int((x - 11) * S), int((y - 22 - 70) * S if su else (y + 22) * S)), tmp)
# barre nude sotto la scheda
def barra(r, c0, c1, k, t):
    x0, y = foro((r, c0)); x1, _ = foro((r, c1)); d.line(P(x0, y, x1, y), fill=k, width=6 * S)
    for c in range(c0, c1 + 1): x, _ = foro((r, c)); d.ellipse(P(x - 7, y - 7, x + 7, y + 7), outline=k, width=3 * S)
    testo(x1 + 22, y, t, 18, True, k, 'lm', True)
barra('L', 1, 16, (255, 120, 120), ''); barra('M', 1, 20, (150, 150, 255), '')
pos = {k: foro(v) for k, v in PIN.items()} | {'ARD.' + k: pad[v] for k, v in ARD.items()}
pos['BUS5V'] = foro(('L', 9)); pos['GNDBUS'] = foro(('M', 9))
# moduli (contorno tratteggiato: il corpo sta sopra, sugli strip femmina)
ETICHETTE = []
def tratteggio(x0, y0, x1, y1, k, t, sotto):
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) // 16)
        for i in range(0, n, 2): d.line(P(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, a[0] + (b[0] - a[0]) * (i + 1) / n, a[1] + (b[1] - a[1]) * (i + 1) / n), fill=k, width=4 * S)
    ETICHETTE.append((x0, y0, x1, y1, k, t, sotto))
def strip(nomi, k):
    for n in nomi:
        x, y = pos[n]; rett(x - 14, y - 14, x + 14, y + 14, (20, 20, 20), (0, 0, 0), 3, 1)
        testo(x, y - 30, n.split('.')[1], 15, True, k, 'mm', True)
x0, y0 = foro(('B', 9)); x1, y1 = foro(('H', 16)); tratteggio(x0 - 22, y0 - 18, x1 + 22, y1 + 18, (255, 215, 225), 'MAX31855', 'termocoppia al suo morsetto')
x0, y0 = foro(('B', 1)); x1, y1 = foro(('H', 8)); tratteggio(x0 - 22, y0 - 18, x1 + 22, y1 + 18, (210, 225, 255), 'INA219', 'modulo sopra')
# morsetto alimentazione, condensatore, connettori
xa, ya = pos['ALIM.+']; _, yb = pos['ALIM.-']; rett(xa - 22, ya - 28, xa + 50, yb + 28, (40, 140, 220), (20, 70, 120), 6)
for n in ('ALIM.+', 'ALIM.-'): x, y = pos[n]; d.ellipse(P(x - 10, y - 10, x + 10, y + 10), fill=(220, 220, 220))
testo(xa + 34, ya, '+', 26, True, 'white', 'mm'); testo(xa + 34, yb, '–', 28, True, 'white', 'mm')
xc, yc = pos['C.+']; _, yd = pos['C.-']; d.ellipse(P(xc - 48, (yc + yd) / 2 - 48, xc + 48, (yc + yd) / 2 + 48), fill=(30, 60, 140), outline=(15, 30, 80), width=3 * S)
ym_ = (yc + yd) / 2; d.chord(P(xc - 48, ym_ - 48, xc + 48, ym_ + 48), 40, 140, fill=(200, 200, 210)); testo(xc, ym_ - 12, '1000µF', 15, True, 'white', 'mm'); testo(xc, ym_ + 34, '–', 22, True, (30, 60, 140), 'mm')
for n in ('C.+', 'C.-'): x, y = pos[n]; d.ellipse(P(x - 8, y - 8, x + 8, y + 8), fill=(220, 220, 220))
strip(['MAX.Vin', 'MAX.3Vo', 'MAX.GND', 'MAX.DO', 'MAX.CS', 'MAX.CLK'], INK); strip(['INA.VCC', 'INA.GND', 'INA.SCL', 'INA.SDA', 'INA.VIN-', 'INA.VIN+'], INK)
for n in ('SERVO.S', 'SERVO.+', 'SERVO.-', 'AS.VCC', 'AS.GND', 'AS.SDA', 'AS.SCL'): x, y = pos[n]; rett(x - 13, y - 13, x + 13, y + 13, (25, 25, 25), (0, 0, 0), 2, 1); d.rectangle(P(x - 4, y - 4, x + 4, y + 4), fill=(230, 190, 60))
# fili: percorsi a squadra, potenza grossa
def filo(pts, k, w):
    q = [v * S for p in pts for v in p]; d.line(q, fill=(255, 255, 255), width=(w + 6) * S, joint='curve'); d.line(q, fill=k, width=w * S, joint='curve')
    for x, y in (pts[0], pts[-1]): d.ellipse(P(x - w, y - w, x + w, y + w), fill=k)
G = foro
def via(*rc): return [G(x) if isinstance(x, tuple) else x for x in rc]
# potenza: + dal morsetto al condensatore e all'INA219 (VIN+), dal VIN- al + del servo; - dal morsetto al condensatore e al - del servo
filo(via(('B', 22), ('B', 19)), ROSSO, 11); filo(via(('D', 22), ('D', 19)), NERO, 11)
filo(via(('B', 19), ('B', 18), ('I', 18), ('I', 2), ('B', 2)), ROSSO, 11)
filo(via(('B', 3), ('J', 3), ('J', 21), ('H', 21), ('H', 22)), ROSSO, 11)
filo(via(('D', 19), ('E', 19), ('E', 20), ('G', 20), ('G', 22)), NERO, 11)
filo(via(('G', 20), ('M', 20)), NERO, 6)                                   # unico collegamento tra il - del servo e il GND dell'Arduino
# alimentazione dei moduli e del connettore AS5600 dalle barre
for a, b, k in ((('B', 7), ('L', 7), ROSSO), (('B', 6), ('M', 6), NERO), (('B', 15), ('L', 15), ROSSO), (('B', 13), ('M', 13), NERO), (('N', 16), ('L', 16), ROSSO), (('N', 17), ('M', 17), NERO)):
    filo(via(a, b), k, 5)
x5, y5 = pad['5V']; ym = (G(('M', 1))[1] + G(('N', 1))[1]) / 2 + 6; filo([(x5, y5), (x5, ym + 30), (G(('L', 11))[0], ym + 30), G(('L', 11))], ROSSO, 6)
xg, yg = pad['GND basso']; filo([(xg, yg), (xg, ym + 50), (G(('M', 12))[0], ym + 50), G(('M', 12))], NERO, 6)
# I2C dall'INA219 al connettore AS5600; dai pin SDA/SCL dell'Arduino all'INA219
filo(via(('B', 4), ('K', 4), ('K', 19), ('N', 19)), VERDE, 5); filo(via(('B', 5), ('H', 5), ('H', 18), ('N', 18)), GIALLO, 5)
def corto(n, dest, k): x, y = pad[n]; xd, yd = G(dest); ym_ = (y + yd) / 2; filo([(x, y), (x, ym_), (xd, ym_), (xd, yd)], k, 5)
corto('SDA', ('B', 4), VERDE); corto('SCL', ('B', 5), GIALLO); corto('D13', ('B', 10), ARANCIO); corto('D12', ('B', 12), VIOLA); corto('D10', ('B', 11), BIANCO)
x, y = pad['D9']; yA = G(('A', 1))[1]; filo([(x, y), (x, yA), (X(2.62), yA), (X(2.62), G(('I', 22))[1]), G(('I', 22))], (255, 150, 40), 5)
# etichette sui connettori esterni
for n, s in (('SERVO.-', '– marrone'), ('SERVO.+', '+ rosso'), ('SERVO.S', 'segnale arancio')): x, y = pos[n]; testo(x + 32, y, s, 17, True, INK, 'lm', True)
testo(pos['SERVO.S'][0] - 10, pos['SERVO.S'][1] + 40, 'SERVO', 20, True, INK, 'la', True)
xa, ya = pos['ALIM.-']; testo(xa - 80, ya + 52, 'ALIMENTATORE', 18, True, INK, 'la', True)
x, y = pos['AS.VCC']; testo(x - 16, y + 34, 'AS5600: VCC GND SCL SDA', 17, True, INK, 'la', True)
testo(G(('L', 16))[0] + 24, G(('L', 16))[1], '5 V, filo nudo sotto', 16, True, (200, 60, 60), 'lm', True)
testo(G(('M', 20))[0] + 24, G(('M', 20))[1] + 2, 'GND', 16, True, (70, 70, 200), 'lm', True)
for x0, y0, x1, y1, k, t_, s_ in ETICHETTE:
    xc_, yc_ = (x0 + x1) / 2, (y0 + y1) / 2 + 40
    rett(xc_ - 120, yc_ - 30, xc_ + 120, yc_ + 32, (255, 255, 255), k, 8, 3); testo(xc_, yc_ - 8, t_, 24, True, INK, 'mm'); testo(xc_, yc_ + 17, s_, 15, False, GRI, 'mm')
# ------------------------------------------------ testo a destra
testo(60, 40, 'Banco servo: proto shield per Arduino Uno', 50, True)
testo(60, 104, 'Stessi collegamenti dello schema su breadboard. Vista dal lato componenti; i fili isolati stanno sopra e si saldano sotto, le barre sono filo nudo sotto.', 22, c=GRI)
tx = 1380
testo(tx, 190, 'Cosa serve', 30, True)
ELENCO = ['Proto shield per Arduino Uno, con strip maschio lunghi', '2 strip femmina 1×6 per INA219 e MAX31855', 'Morsetto a vite 2 poli, passo 5 mm, almeno 5 A',
          'Condensatore 1000 µF, 16 V o più, passo 5 mm', 'Strip maschio 1×3 (servo) e 1×4 (AS5600)', 'Filo 0.5 mm² rosso e nero per la potenza',
          'Filo isolato sottile di colori diversi, filo nudo per le barre', 'Cavo Dupont femmina-femmina a 4 fili per l\'AS5600']
for i, t in enumerate(ELENCO): testo(tx, 236 + i * 34, '• ' + t, 21)
testo(tx, 530, 'Ordine di saldatura', 30, True)
PASSI = ['Barre 5 V (riga L, colonne 1-16) e GND (riga M, 1-20) con filo nudo sotto.', 'Strip femmina dei moduli, strip maschio, morsetto, condensatore (striscia chiara verso il –).',
         'Fili di potenza da 0.5 mm²: sono i più grossi del disegno.', 'Fili di 5 V e GND verso moduli e connettore AS5600.', 'Fili dei segnali: SDA, SCL, D13, D12, D10, D9.',
         'Prima di montare i moduli: col tester nessun contatto tra 5 V e GND, e tra + e – dell\'alimentatore.', 'Moduli, Arduino via USB senza servo: il programma deve vedere i sensori.', 'Solo alla fine il servo, e poi l\'alimentatore.']
for i, t in enumerate(PASSI): testo(tx, 576 + i * 34, f'{i + 1}. ' + t, 21)
testo(tx, 870, 'Da sapere', 30, True)
NOTE = ['La corrente del servo segue i fili grossi: morsetto, condensatore, INA219, servo.', 'Il – del servo si unisce al GND dell\'Arduino in un solo punto, sulla barra.',
        'Controllare che i moduli accettino 5 V: alcuni AS5600 e MAX31855 vanno solo a 3.3 V.', 'I moduli stanno con il corpo verso i pin analogici: l\'ordine dei piedini va letto sul modulo.',
        'Sul modulo AS5600: DIR a GND con un filo corto; OUT e GPO restano scollegati.', 'Strip e shunt INA219 reggono circa 3 A: va bene per questi servo.', 'Posizioni dei pin Arduino indicative: seguire le scritte della shield.']
for i, t in enumerate(NOTE): testo(tx, 916 + i * 34, '• ' + t, 21)
e = verifica(); assert not e, e
out = Path(__file__).with_name('shield_millefori.png'); im.resize((W, H), Image.LANCZOS).save(out); print(out, '- collegamenti verificati')
