r"""Schema dei collegamenti su breadboard del banco servo. Uso: python breadboard.py  ->  collegamenti_breadboard.png
Pin come in arduino/BancoServo/BancoServo.ino: D9 servo, A4/A5 I2C (AS5600 0x36, INA219 0x40), D10 CS, D12 SO, D13 SCK del MAX31855."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
S = 2                                   # supercampionamento
W, H = 2600, 1700
im = Image.new('RGB', (W * S, H * S), 'white'); d = ImageDraw.Draw(im)
def F(n, b=False): return ImageFont.truetype('segoeuib.ttf' if b else 'segoeui.ttf', n * S)
def P(*xy): return [v * S for v in xy]
INK, GRI = (28, 32, 40), (100, 106, 118)
ROSSO, NERO, VERDE, GIALLO, ARANCIO, VIOLA, BIANCO, BLU = (214, 40, 40), (35, 35, 38), (30, 150, 70), (225, 180, 0), (240, 120, 20), (130, 70, 170), (200, 200, 205), (40, 90, 200)
def rett(x0, y0, x1, y1, f, o=INK, r=10, w=2): d.rounded_rectangle(P(x0, y0, x1, y1), radius=r * S, fill=f, outline=o, width=w * S)
def testo(x, y, t, n=26, b=False, c=INK, a='la'): d.text(P(x, y), t, c, F(n, b), anchor=a)
def filo(pts, c, w=7):
    q = [v * S for p in pts for v in p]
    d.line(q, fill=(255, 255, 255), width=(w + 6) * S, joint='curve'); d.line(q, fill=c, width=w * S, joint='curve')
    for x, y in (pts[0], pts[-1]): d.ellipse(P(x - w * .9, y - w * .9, x + w * .9, y + w * .9), fill=c)
def punto(x, y, r=7, c=(60, 60, 60)): d.ellipse(P(x - r, y - r, x + r, y + r), fill=c)

# ------------------------------------------------ breadboard
BX, BY, PT = 900, 560, 30               # colonna 1 a BX+PT, righe a..j
def col(c): return BX + c * PT
RIG = {r: BY + 60 + i * PT for i, r in enumerate('abcde')} | {r: BY + 60 + 5 * PT + 40 + i * PT for i, r in enumerate('fghij')}
RP, RM = RIG['j'] + 70, RIG['j'] + 100  # binari in basso: + 5 V e - GND
NC = 30
rett(BX, BY, col(NC + 1), RM + 40, (243, 243, 240), (190, 190, 185), 14)
d.line(P(BX + 10, RP - 22, col(NC + 1) - 10, RP - 22), fill=ROSSO, width=3 * S); d.line(P(BX + 10, RM + 22, col(NC + 1) - 10, RM + 22), fill=BLU, width=3 * S)
testo(BX + 14, RP - 14, '+', 30, True, ROSSO); testo(BX + 14, RM - 10, '–', 30, True, BLU)
for c in range(1, NC + 1):
    for r, y in RIG.items(): rett(col(c) - 6, y - 6, col(c) + 6, y + 6, (70, 70, 70), (70, 70, 70), 2, 1)
    if c % 6 != 0:
        for y in (RP, RM): rett(col(c) - 6, y - 6, col(c) + 6, y + 6, (70, 70, 70), (70, 70, 70), 2, 1)
    if c in (1, 5, 10, 15, 20, 25, 30): testo(col(c), BY + 22, str(c), 18, c=GRI, a='mm')
for r, y in RIG.items(): testo(BX + 14, y, r, 18, c=GRI, a='lm')
d.rectangle(P(BX + 30, RIG['e'] + 20, col(NC) + 10, RIG['f'] - 20), fill=(225, 225, 220))
testo(BX, RM + 52, 'Breadboard: solo segnali e 5 V. La corrente del servo NON passa di qui.', 24, True, ROSSO)

# ------------------------------------------------ moduli sulla breadboard: piedini in riga b, corpo sopra
def modulo(c0, nomi, titolo, sotto, colore, alto=170):
    x0, x1 = col(c0) - 22, col(c0 + len(nomi) - 1) + 22
    rett(x0, RIG['b'] - alto, x1, RIG['b'] + 14, colore, (40, 40, 40), 8)
    for i, n in enumerate(nomi):
        x = col(c0 + i); rett(x - 9, RIG['b'] - 9, x + 9, RIG['b'] + 9, (230, 190, 60), (120, 90, 20), 2, 1)
        tmp = Image.new('RGBA', (90 * S, 26 * S), (0, 0, 0, 0)); ImageDraw.Draw(tmp).text((0, 0), n, 'white', F(18, True))
        tmp = tmp.rotate(90, expand=True); im.paste(tmp, (int((x - 13) * S), int((RIG['b'] - 22 - 90) * S)), tmp)
    testo((x0 + x1) / 2, RIG['b'] - alto + 26, titolo, 26, True, 'white', 'mm'); testo((x0 + x1) / 2, RIG['b'] - alto + 54, sotto, 19, c=(235, 235, 240), a='mm')
    return x0, x1
INA = 3; ix0, ix1 = modulo(INA, ['VCC', 'GND', 'SCL', 'SDA', 'VIN–', 'VIN+'], 'INA219', 'corrente e tensione', (60, 110, 190), 200)
MAX = 13; mx0, mx1 = modulo(MAX, ['Vin', '3Vo', 'GND', 'DO', 'CS', 'CLK'], 'MAX31855', 'termocoppia K', (150, 40, 60), 200)
# morsetti a vite in cima ai moduli
def morsetto(x, y, n, t):
    for i in range(n): rett(x + i * 46, y, x + i * 46 + 40, y + 36, (40, 160, 90), (20, 90, 50), 4); punto(x + i * 46 + 20, y + 18, 9, (200, 200, 200))
    testo(x + n * 23, y - 14, t, 18, True, INK, 'mm')
mt = RIG['b'] - 200 - 44
morsetto(ix0 + 12, mt, 2, ''); testo(ix0 + 4, mt + 18, 'VIN+ VIN–', 18, True, INK, 'rm'); morsetto(mx0 + 30, mt, 2, '+      –')
# connettore del cavo verso l'AS5600 (5 fili) e del segnale servo
AS = 23; SV = 29

# ------------------------------------------------ Arduino Uno (a sinistra)
AX0, AY0, AX1, AY1 = 70, 960, 760, 1440
rett(AX0, AY0, AX1, AY1, (0, 120, 140), (0, 70, 85), 18, 3)
rett(AX0 - 40, AY0 + 70, AX0 + 70, AY0 + 170, (190, 190, 195), (90, 90, 90), 6); testo(AX0 + 15, AY0 + 120, 'USB', 22, True, INK, 'mm')
rett(AX0 - 25, AY1 - 150, AX0 + 70, AY1 - 80, (40, 40, 40), (20, 20, 20), 6)
testo((AX0 + AX1) / 2 + 40, (AY0 + AY1) / 2, 'Arduino Uno', 46, True, 'white', 'mm'); testo((AX0 + AX1) / 2 + 40, (AY0 + AY1) / 2 + 48, 'USB al PC: dati e 5 V per i moduli', 22, c=(220, 240, 245), a='mm')
DIG = ['SCL', 'SDA', 'AREF', 'GND', 'D13', 'D12', 'D11', 'D10', 'D9', 'D8', '', 'D7', 'D6', 'D5', 'D4', 'D3', 'D2', 'D1', 'D0']
POW = ['IOREF', 'RST', '3.3V', '5V', 'GND', 'GND', 'Vin', '', 'A0', 'A1', 'A2', 'A3', 'A4', 'A5']
pin = {}
for i, n in enumerate(DIG):
    if not n: continue
    x = AX0 + 150 + i * 30; rett(x - 11, AY0 + 10, x + 11, AY0 + 32, (25, 25, 25), (25, 25, 25), 2, 1); pin[n] = (x, AY0 + 21)
    tmp = Image.new('RGBA', (70 * S, 24 * S), (0, 0, 0, 0)); ImageDraw.Draw(tmp).text((0, 0), n, 'white', F(17, True)); tmp = tmp.rotate(90, expand=True); im.paste(tmp, (int((x - 11) * S), int((AY0 + 40) * S)), tmp)
for i, n in enumerate(POW):
    if not n: continue
    x = AX0 + 250 + i * 30; rett(x - 11, AY1 - 32, x + 11, AY1 - 10, (25, 25, 25), (25, 25, 25), 2, 1); pin[n] = (x, AY1 - 21)
    tmp = Image.new('RGBA', (70 * S, 24 * S), (0, 0, 0, 0)); ImageDraw.Draw(tmp).text((0, 0), n, 'white', F(17, True)); tmp = tmp.rotate(90, expand=True); im.paste(tmp, (int((x - 11) * S), int((AY1 - 40 - 70) * S)), tmp)

# ------------------------------------------------ fili sulla breadboard (5 V e massa)
def foro(c, r): return (col(c), RIG[r] if r in RIG else {'+': RP, '-': RM}[r])
for c, r, k in ((INA, '+', ROSSO), (INA + 1, '-', NERO), (MAX, '+', ROSSO), (MAX + 2, '-', NERO), (AS, '+', ROSSO), (AS + 1, '-', NERO), (AS + 4, '-', NERO)):
    filo([foro(c, 'e'), foro(c, r)], k, 6)
# bus I2C: INA219 <-> AS5600, passando tra due righe di fori
y1, y2 = (RIG['c'] + RIG['d']) / 2, (RIG['d'] + RIG['e']) / 2
filo([foro(INA + 3, 'c'), (col(INA + 3), y1), (col(AS + 2), y1), foro(AS + 2, 'c')], VERDE, 6)
filo([foro(INA + 2, 'd'), (col(INA + 2), y2), (col(AS + 3), y2), foro(AS + 3, 'd')], GIALLO, 6)
# ------------------------------------------------ Arduino -> breadboard
corsie = iter(range(800, 960, 22))
for n, c, k in (('SCL', INA + 2, GIALLO), ('SDA', INA + 3, VERDE), ('D13', MAX + 5, ARANCIO), ('D12', MAX + 3, VIOLA), ('D10', MAX + 4, BIANCO), ('D9', SV, (255, 150, 40))):
    x, y = pin[n]; L = next(corsie); filo([(x, y), (x, L), (col(c), L), foro(c, 'e')], k, 6)
x, y = pin['5V']; filo([(x, y), (x, 1500), (860, 1500), (860, RP), foro(1, '+')], ROSSO, 7)
x, y = pin['GND']; filo([(x, y), (x, 1480), (840, 1480), (840, RM), foro(1, '-')], NERO, 7)
testo(AX0, AY1 + 75, 'SDA e SCL sono gli stessi pin di A4 e A5: vanno bene entrambi.', 21, c=GRI)

# ------------------------------------------------ AS5600 sul banco
ax, ay = 1590, 300
rett(ax, ay, ax + 230, ay + 160, (235, 240, 248), (60, 70, 90), 10)
rett(ax + 175, ay + 20, ax + 205, ay + 50, (30, 30, 30), (30, 30, 30), 3); testo(ax + 95, ay + 30, 'AS5600', 26, True, INK, 'mm'); testo(ax + 95, ay + 58, 'sul supporto del banco', 18, c=GRI, a='mm')
for i, (n, k) in enumerate((('VCC', ROSSO), ('GND', NERO), ('SDA', VERDE), ('SCL', GIALLO), ('DIR', NERO))):
    x = ax + 35 + i * 40; testo(x, ay + 135, n, 15, True, INK, 'mm'); filo([(x, ay + 158), (x, 500), (col(AS + i), 500), foro(AS + i, 'a')], k, 6)
testo(ax - 10, ay + 56, 'DIR a GND: verso fisso', 19, c=GRI, a='rm'); testo(ax - 10, ay + 82, 'OUT e GPO: scollegati', 19, True, INK, 'rm'); testo(ax - 10, ay + 106, 'GPO non va a GND', 19, c=GRI, a='rm')

# ------------------------------------------------ alimentatore, condensatore, morsettiera, servo
px, py = 2030, 60
rett(px, py, px + 470, py + 200, (60, 64, 72), (30, 30, 34), 14)
testo(px + 235, py + 50, 'Alimentatore da banco', 28, True, 'white', 'mm'); testo(px + 235, py + 86, 'tensione di prova, limite di corrente impostato', 18, c=(210, 214, 220), a='mm')
pp, pm = (px + 360, py + 150), (px + 420, py + 150); punto(*pp, 16, ROSSO); punto(*pm, 16, NERO); testo(pp[0], py + 182, '+', 26, True, 'white', 'mm'); testo(pm[0], py + 182, '–', 26, True, 'white', 'mm')
# alimentazione del servo: niente morsettiera. Il + va diretto dal VIN- dell'INA219 al rosso della prolunga;
# i tre - (alimentatore, servo, massa della breadboard) si uniscono in un morsetto a leva Wago 221 a 3 posti
vp, vm = (ix0 + 32, mt + 18), (ix0 + 78, mt + 18)
sx, sy = 2140, 740                          # servo
kx, ky = 2010, 780                          # spina del servo innestata nella prolunga
wx, wy = 2020, 470                          # Wago
XR, XB, XS = 1975, 1995, 1940               # discese di +, - e segnale verso la prolunga
rett(sx, sy, sx + 280, sy + 160, (40, 40, 44), (20, 20, 20), 10); d.ellipse(P(sx + 30, sy + 40, sx + 110, sy + 120), fill=(200, 200, 200))
testo(sx + 195, sy + 66, 'Servo', 32, True, 'white', 'mm'); testo(sx + 195, sy + 102, 'in prova', 20, c=(200, 200, 205), a='mm')
for y, k in ((800, (120, 70, 40)), (830, ROSSO), (860, (255, 150, 40))): d.line(P(kx + 40, y, sx, y), fill=k, width=5 * S)
rett(kx, ky, kx + 40, ky + 100, (30, 30, 30), (10, 10, 10), 4); rett(kx - 30, ky + 6, kx, ky + 94, (60, 60, 64), (20, 20, 20), 4)
testo(kx + 20, ky + 128, 'spina del servo nella prolunga', 19, True, INK, 'mm'); testo(kx + 20, ky + 152, 'il cavo del servo non si taglia', 18, c=GRI, a='mm')
kx -= 30
rett(wx, wy, wx + 150, wy + 50, (215, 215, 210), (110, 110, 105), 8)
for i in range(3): rett(wx + 14 + i * 46, wy - 22, wx + 46 + i * 46, wy + 6, (245, 140, 30), (160, 80, 10), 4)
w1, w2, w3 = (wx + 30, wy + 50), (wx + 76, wy), (wx + 122, wy + 50)
testo(wx + 166, wy + 12, 'Wago 221 a 3 posti', 20, True, INK, 'lm'); testo(wx + 166, wy + 38, 'unisce i tre –', 18, c=GRI, a='lm')
# condensatore tra + e - dell'alimentatore, prima dell'INA219
cx, cy = 2250, 330
filo([pp, (pp[0], 255), (vp[0], 255), vp], ROSSO, 10)
filo([pm, (pm[0], 400), (w2[0], 400), w2], NERO, 10)
rett(cx - 24, cy - 40, cx + 24, cy + 40, (30, 60, 140), (20, 30, 80), 8); filo([(cx - 8, cy - 40), (cx - 8, 255)], ROSSO, 4); filo([(cx + 8, cy + 40), (cx + 8, 400)], NERO, 4)
testo(cx + 36, cy - 12, '1000 µF, 16 V', 20, True); testo(cx + 36, cy + 14, 'lato alimentatore', 18, c=GRI)
filo([vm, (vm[0], 280), (XR, 280), (XR, 830), (kx, 830)], ROSSO, 10)
filo([(kx, 800), (XB, 800), (XB, 560), (w1[0], 560), w1], (120, 70, 40), 8)
filo([(kx, 860), (XS, 860), (XS, RIG['a'] - 40), (col(SV), RIG['a'] - 40), foro(SV, 'a')], (255, 150, 40), 6)
filo([w3, (w3[0], 560), (2460, 560), (2460, RM), foro(30, '-')], NERO, 6); testo(2150, RM - 18, 'massa comune verso la breadboard', 20, True, INK, 'mm')
testo(1700, 228, 'potenza del servo: fili da almeno 0.5 mm²', 20, True, ROSSO, 'mm')
testo(2060, 630, 'il + va diretto', 19, True, INK, 'lm')
testo(2060, 654, 'al rosso della prolunga', 19, True, INK, 'lm')
# termocoppia
tx = mx0 + 50; ty = mt
filo([(tx, ty + 18), (tx, ty - 70), (ix0 - 20, ty - 70), (ix0 - 20, ty - 95)], (230, 200, 0), 5); filo([(tx + 46, ty + 18), (tx + 46, ty - 55), (ix0 - 5, ty - 55), (ix0 - 5, ty - 95)], ROSSO, 5)
testo(ix0 - 30, ty - 110, 'termocoppia K, sulla cassa del servo', 20, True, INK, 'rm')

# ------------------------------------------------ titolo e note
testo(60, 40, 'Banco servo: collegamenti su breadboard', 52, True)
testo(60, 108, 'Arduino Uno, sketch BancoServo. In grigio scuro ciò che sta sulla breadboard; i fili spessi portano la corrente del servo.', 24, c=GRI)
nx, ny = 1060, 1180
note = ['Prima di dare 5 V controllare i moduli: alcuni AS5600 e MAX31855 accettano solo 3.3 V.',
        'Il + dell\'alimentatore non va mai su 5V o Vin dell\'Arduino: in comune c\'è solo la massa.',
        'INA219 con shunt da 0.1 Ω: fino a 3.2 A. Oltre, shunt da 0.01 Ω e valore nel programma.',
        'Condensatore sul lato alimentatore: così l\'INA219 misura anche i picchi del servo.',
        'Per cambiare servo si stacca la spina dalla prolunga: Wago e INA219 restano collegati.',
        'I piedini VIN+ e VIN– dell\'INA219 sulla breadboard restano liberi: si usano i morsetti.',
        'Aprire la porta seriale riavvia l\'Arduino: farlo senza peso appeso.']
testo(nx, ny, 'Da sapere', 30, True)
for i, n in enumerate(note): punto(nx + 10, ny + 62 + i * 40, 5, INK); testo(nx + 28, ny + 48 + i * 40, n, 22)
out = Path(__file__).with_name('collegamenti_breadboard.png'); im.resize((W, H), Image.LANCZOS).save(out); print(out)
