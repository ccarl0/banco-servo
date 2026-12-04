/*
 * ServoBanco15min.ino  (Arduino Uno / Nano, ATmega328P)
 * ------------------------------------------------------------
 * Prova di un servo: 3 fasi da 5 minuti su raggio 20 mm, con carichi
 * che dipendono dall'impiego (alettoni, coda, carrello): vedi CARICO_G.
 * Misura posizione (AS5600), corrente e tensione (INA219 con shunt) e
 * temperatura (MAX31855 + termocoppia K). Invia tutto al PC via USB in CSV.
 *
 * COLLEGAMENTI
 *   D9        segnale servo
 *   D10       CS  del MAX31855
 *   D12, D13  SO e SCK del MAX31855
 *   A4, A5    SDA e SCL di AS5600 (0x36) e INA219 (0x40)
 *   5V, GND   alimentazione dei moduli; DIR dell'AS5600 a GND
 *   Alimentatore + -> VIN+ INA219, VIN- -> + servo
 *   Alimentatore - -> - servo e GND Arduino (massa comune)
 *   NON collegare il + dell'alimentatore ad Arduino.
 *   AS5600: controllare che il modulo accetti 5 V prima di collegarlo.
 *
 * COMANDI (monitor seriale a 250000 baud, un carattere)
 *   c  calibrazione, con il portapesi VUOTO: trova lo zero e i gradi per us
 *   a  alettoni: 0.5 / 1 / 2 kg      k  coda: 0.5 / 1 / 1.4 kg
 *   r  carrello: 1 / 2 / 3 kg        (da scegliere dopo ogni calibrazione)
 *   1  2  3  avvia la fase con il carico corrispondente
 *   x  arresto: abbassa il peso e toglie il segnale al servo
 *
 * USO: accendere l'alimentatore, "c", scegliere l'impiego (a, k o r),
 * appendere il primo carico, "1"; a fine fase il peso
 * resta in basso con il servo in tenuta: cambiare i dischi, poi "2" e "3".
 *
 * ATTENZIONE
 *   - Aprire o riaprire la porta seriale riavvia l'Arduino: farlo senza carico.
 *   - Senza segnale il peso puo' scendere; alcuni servo digitali invece
 *     continuano a spingere. Dopo un arresto spegnere l'alimentatore.
 *   - Tenere un appoggio morbido sotto i pesi.
 *
 * CICLO (6 s, 50 cicli per fase), a gradino, quindi alla velocita' del servo:
 *   +45 -> -45 -> 0 -> -45 -> +45 -> 0, 1 s per ogni passo.
 *   Positivo = il peso sale. Da' la velocita' in salita e discesa (per il
 *   confronto con i dati dichiarati: tempo tra -30 e +30, cioe' 60 gradi) e
 *   il centramento arrivando da sotto (passo 3) e da sopra (passo 6).
 *
 * CSV, 200 righe al secondo:
 *   t_ms        tempo dall'inizio della fase
 *   fase, carico_g
 *   passo       1..6, vedi ciclo
 *   cmd_cdeg    angolo comandato   [centesimi di grado]
 *   pos_cdeg    angolo misurato    [centesimi di grado], nan = errore
 *   I_mA, V_mV  corrente e tensione al servo, nan = errore
 *   T_cC        temperatura        [centesimi di grado C], nan = errore
 *   flag        somma di: 1 AS5600, 2 INA219, 4 corrente fuori scala,
 *               8 termocoppia, 16 magnete assente o distanza sbagliata
 *   Le righe che iniziano con # sono messaggi.
 */

#include <Servo.h>   // IDE: Gestore librerie -> "Servo" di Arduino
#include <SPI.h>
#include <Wire.h>

// ============================================================
//  CONFIGURAZIONE
// ============================================================

const unsigned long SERIAL_BAUD = 250000UL;

const uint8_t PIN_SERVO = 9;
const uint8_t PIN_TC_CS = 10;

// Impulsi: verificare sulla scheda tecnica del servo in prova. Per +-45 gradi
// servono di solito 1000-2000 us; se non bastano US_MIN/US_MAX la calibrazione
// si ferma con un errore. Allargarli solo se il costruttore lo permette.
const int US_CENTRO = 1500;
const int US_MIN    = 900;
const int US_MAX    = 2100;
const int US_CAL    = 150;          // spostamento usato nella calibrazione

const float SHUNT_OHM = 0.100f;     // modulo standard: max 3.2 A. Con 0.010: 32 A
const float T_MAX_C   = 80.0f;      // arresto per temperatura: DA CONFERMARE

// Verso del sensore: -1 ricavato dalla geometria del banco con DIR a GND.
// Se durante la calibrazione il primo movimento letto come "salita" abbassa
// il peso, mettere +1.
const int VERSO_SALITA = -1;

// Carichi per impiego, uguali per tutti i servo dello stesso impiego. Sono il
// totale appeso in grammi, gancio e cavo compresi: pesare tutto e, se il peso
// vero e' diverso, correggere qui (finisce nel CSV). Scelta in tabella_cad.md.
// Coppia statica in kg*cm = grammi / 500 (raggio 20 mm).
const uint8_t N_IMPIEGHI = 3;
const char    TASTO[N_IMPIEGHI]       = { 'a', 'k', 'r' };
const char* const IMPIEGO[N_IMPIEGHI] = { "alettoni", "coda", "carrello" };
const int     CARICO_G[N_IMPIEGHI][3] = {
  {  500, 1000, 2000 },   // alettoni: CM509MG, DS Servo 9g
  {  500, 1000, 1400 },   // coda:     DS113MG
  { 1000, 2000, 3000 },   // carrello: PDI-HV2613MG, PDI-HV2107MG, HV2211MG
};
const uint32_t FASE_MS     = 5UL * 60UL * 1000UL;
const uint16_t PASSO_MS    = 1000;
const int8_t   CICLO[]     = { 45, -45, 0, -45, 45, 0 };   // gradi
const uint8_t  N_PASSI     = sizeof(CICLO);
const int8_t   ANGOLO_BASSO = -45;                         // peso in basso

const uint32_t CAMPIONE_US = 5000;  // 200 Hz
const uint16_t TEMP_MS     = 250;

// Arresto se il servo non arriva: errore oltre ERR_MAX_CDEG a fine passo,
// per ERR_PASSI volte nella stessa fase.
const int     ERR_MAX_CDEG = 1000;
const uint8_t ERR_PASSI    = 5;
const uint8_t ERR_LETTURE  = 20;    // letture fallite di fila (posizione o temperatura)

// ============================================================

const uint8_t AS5600 = 0x36, INA219 = 0x40;
enum { F_POS = 1, F_INA = 2, F_SAT = 4, F_TC = 8, F_MAG = 16 };

Servo    servo;
bool     calibrato = false, inCorso = false;
uint16_t zeroRaw   = 0;
float    gradiPerUs = 0;            // con segno: positivo se +us fa salire il peso

int8_t   impiego = -1;                // -1 = non scelto
uint8_t  fase = 0, passo = 0, errPassi = 0, errLetture = 0, errTemp = 0;
uint32_t inizioMs = 0, prossimoUs = 0, ultimaTemp = 0;

// ultime misure
int   posC = 0, tempC = 0;          // centesimi
long  mA = 0, mV = 0;
uint8_t flagVeloci = 0, flagLenti = 0;

// ------------------------------------------------------------ I2C
bool i2cScrivi(uint8_t ind, const uint8_t* b, uint8_t n) {
  Wire.beginTransmission(ind);
  Wire.write(b, n);
  return Wire.endTransmission() == 0;
}

bool i2cLeggi(uint8_t ind, uint8_t reg, uint8_t* b, uint8_t n) {
  if (!i2cScrivi(ind, &reg, 1)) return false;
  if (Wire.requestFrom(ind, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) b[i] = Wire.read();
  return true;
}

bool i2cLeggi16(uint8_t ind, uint8_t reg, uint16_t& v) {
  uint8_t b[2];
  if (!i2cLeggi(ind, reg, b, 2)) return false;
  v = ((uint16_t)b[0] << 8) | b[1];
  return true;
}

// ------------------------------------------------------------ sensori
bool configuraSensori() {
  // AS5600: filtro lento al minimo (2x, 0.29 ms) per non falsare la velocita'.
  // Scrive solo il registro volatile, non la memoria permanente.
  const uint8_t as[3]  = { 0x07, 0x03, 0x00 };
  // INA219: 32 V, +-320 mV, bus 12 bit, shunt media di 4 (2.1 ms), continuo.
  const uint8_t ina[3] = { 0x00, 0x39, 0xD7 };
  bool a = i2cScrivi(AS5600, as, 3), b = i2cScrivi(INA219, ina, 3);
  if (!a) Serial.println(F("# ERRORE: AS5600 non trovato"));
  if (!b) Serial.println(F("# ERRORE: INA219 non trovato"));
  return a && b;
}

bool leggiRaw(uint16_t& r) {
  if (!i2cLeggi16(AS5600, 0x0C, r)) return false;
  r &= 0x0FFF;
  return true;
}

// differenza tra due letture, tra -2048 e 2047
int diffRaw(uint16_t a, uint16_t b) {
  return (int)((a - b + 2048) & 0x0FFF) - 2048;
}

void leggiVeloci() {
  flagVeloci = 0;
  uint16_t r, s, b;
  if (leggiRaw(r)) {
    posC = (int)((long)VERSO_SALITA * diffRaw(r, zeroRaw) * 36000L / 4096L);
    errLetture = 0;
  } else {
    flagVeloci |= F_POS;
    if (errLetture < 255) errLetture++;
  }
  if (i2cLeggi16(INA219, 0x01, s) && i2cLeggi16(INA219, 0x02, b)) {
    int sh = (int)s;                              // 10 uV per unita'
    if (sh >= 31990 || sh <= -31990) flagVeloci |= F_SAT;
    mA = lround(sh * 0.01f / SHUNT_OHM);
    mV = (long)(b >> 3) * 4;
  } else {
    flagVeloci |= F_INA;
  }
}

void leggiLenti() {
  flagLenti = 0;
  uint32_t v = 0;
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_TC_CS, LOW);
  for (uint8_t i = 0; i < 4; i++) v = (v << 8) | SPI.transfer(0);
  digitalWrite(PIN_TC_CS, HIGH);
  SPI.endTransaction();
  // bit 16 = guasto; bit 17 e 3 sempre 0; tutti 0 = modulo scollegato
  if (v == 0 || (v & 0x00030008UL)) flagLenti |= F_TC;
  else tempC = (int)((int32_t)v >> 18) * 25;      // 0.25 C per unita'

  uint8_t st;
  if (!i2cLeggi(AS5600, 0x0B, &st, 1) || (st & 0x38) != 0x20) flagLenti |= F_MAG;
}

// ------------------------------------------------------------ movimento
void vaiA(int gradi) {
  int us = US_CENTRO + (int)lround(gradi / gradiPerUs);
  servo.writeMicroseconds(constrain(us, US_MIN, US_MAX));
}

// media di 64 letture, stabile anche a cavallo dello zero del sensore
bool mediaRaw(uint16_t& m) {
  uint16_t r0, r;
  long somma = 0;
  if (!leggiRaw(r0)) return false;
  for (uint8_t i = 0; i < 64; i++) {
    if (!leggiRaw(r)) return false;
    somma += diffRaw(r, r0);
    delay(3);
  }
  m = (uint16_t)(r0 + (int)lround(somma / 64.0f)) & 0x0FFF;
  return true;
}

bool misuraA(int us, uint16_t& m) {
  servo.writeMicroseconds(us);
  delay(1000);
  return mediaRaw(m);
}

void calibra() {
  calibrato = false;
  impiego = -1;                     // servo nuovo: l'impiego va scelto di nuovo
  if (!configuraSensori()) return;
  leggiLenti();
  if (flagLenti & F_MAG) {
    Serial.println(F("# ERRORE: magnete assente o a distanza sbagliata"));
    return;
  }
  Serial.println(F("# calibrazione..."));
  servo.writeMicroseconds(US_CENTRO);
  if (!servo.attached()) servo.attach(PIN_SERVO, US_MIN, US_MAX);

  uint16_t piu, meno, centro;
  bool ok = misuraA(US_CENTRO + US_CAL, piu) && misuraA(US_CENTRO - US_CAL, meno)
            && misuraA(US_CENTRO, centro);
  float g = ok ? VERSO_SALITA * diffRaw(piu, meno) * (360.0f / 4096.0f) / (2.0f * US_CAL) : 0;

  // servo comuni: circa 0.09 gradi/us; fuori da 0.04-0.25 c'e' un problema
  if (!ok || fabs(g) < 0.04f || fabs(g) > 0.25f) {
    servo.detach();
    Serial.print(F("# ERRORE: calibrazione non valida, gradi/us = "));
    Serial.println(g, 4);
    return;
  }
  for (uint8_t i = 0; i < N_PASSI; i++) {
    float us = US_CENTRO + CICLO[i] / g;
    if (us < US_MIN || us > US_MAX) {
      servo.detach();
      Serial.println(F("# ERRORE: il ciclo esce da US_MIN/US_MAX"));
      return;
    }
  }
  zeroRaw = centro;
  gradiPerUs = g;
  calibrato = true;
  vaiA(ANGOLO_BASSO);
  Serial.print(F("# calibrato: gradi/us = "));
  Serial.print(g, 4);
  Serial.println(F(". Scegliere l'impiego: a = alettoni, k = coda, r = carrello"));
}

// ------------------------------------------------------------ prova
void arresto(const __FlashStringHelper* motivo) {
  inCorso = false;
  Serial.print(F("# ARRESTO: "));
  Serial.println(motivo);
  if (servo.attached()) {
    if (calibrato) { vaiA(ANGOLO_BASSO); delay(1000); }
    servo.detach();
  }
  calibrato = false;                // prima di ripartire serve di nuovo "c"
  Serial.println(F("# segnale tolto: spegnere l'alimentatore. Per ripartire: c"));
}

void scegliImpiego(uint8_t i) {
  if (!calibrato) { Serial.println(F("# prima calibrare: c")); return; }
  impiego = i;
  Serial.print(F("# impiego: "));
  Serial.print(IMPIEGO[i]);
  Serial.print(F(", carichi in g:"));
  for (uint8_t n = 0; n < 3; n++) { Serial.print(' '); Serial.print(CARICO_G[i][n]); }
  Serial.println(F(". Appendere il carico e inviare 1, 2 o 3"));
}

void avvia(uint8_t f) {
  if (!calibrato) { Serial.println(F("# prima calibrare: c")); return; }
  if (impiego < 0) { Serial.println(F("# prima scegliere l'impiego: a, k o r")); return; }
  leggiVeloci();
  leggiLenti();
  uint8_t fl = flagVeloci | flagLenti;
  if (fl) {
    Serial.print(F("# non parto, sensori non a posto, flag = "));
    Serial.println(fl);
    return;
  }
  fase = f;
  passo = errPassi = errLetture = errTemp = 0;
  Serial.print(F("# fase "));
  Serial.print(fase);
  Serial.print(F(", "));
  Serial.print(IMPIEGO[impiego]);
  Serial.print(F(", carico "));
  Serial.print(CARICO_G[impiego][fase - 1]);
  Serial.println(F(" g"));
  vaiA(0);
  delay(1500);
  Serial.println(F("t_ms,fase,carico_g,passo,cmd_cdeg,pos_cdeg,I_mA,V_mV,T_cC,flag"));
  inCorso = true;
  inizioMs = ultimaTemp = millis();
  prossimoUs = micros();
  vaiA(CICLO[0]);
}

void campo(long v, bool errore) {
  if (errore) Serial.print(F("nan"));
  else        Serial.print(v);
  Serial.print(',');
}

void riga(uint32_t t) {
  uint8_t fl = flagVeloci | flagLenti;
  campo(t, false);
  campo(fase, false);
  campo(CARICO_G[impiego][fase - 1], false);
  campo(passo % N_PASSI + 1, false);
  campo(CICLO[passo % N_PASSI] * 100, false);
  campo(posC, fl & F_POS);
  campo(mA, fl & F_INA);
  campo(mV, fl & F_INA);
  campo(tempC, fl & F_TC);
  Serial.println(fl);
}

void aggiornaProva() {
  uint32_t t = millis() - inizioMs;

  // cambio di passo (massimo 300 per fase: serve un contatore a 16 bit)
  static uint16_t contatore;
  if (t < PASSO_MS) contatore = 0;
  if (t >= (uint32_t)(contatore + 1) * PASSO_MS) {
    if (abs(posC - CICLO[passo] * 100) > ERR_MAX_CDEG && ++errPassi >= ERR_PASSI) {
      arresto(F("il servo non raggiunge la posizione"));
      return;
    }
    if (t >= FASE_MS) {
      inCorso = false;
      vaiA(ANGOLO_BASSO);
      Serial.print(F("# fine fase "));
      Serial.print(fase);
      Serial.println(F(". Peso in basso, servo in tenuta: cambiare il carico, oppure x"));
      return;
    }
    contatore++;
    passo = contatore % N_PASSI;
    vaiA(CICLO[passo]);
  }

  if ((int32_t)(micros() - prossimoUs) < 0) return;
  prossimoUs += CAMPIONE_US;
  if ((int32_t)(micros() - prossimoUs) > (int32_t)CAMPIONE_US) prossimoUs = micros();  // in ritardo: non accumulare

  if (millis() - ultimaTemp >= TEMP_MS) {
    ultimaTemp += TEMP_MS;
    leggiLenti();
    errTemp = (flagLenti & F_TC) ? errTemp + 1 : 0;
  }
  t = millis() - inizioMs;
  leggiVeloci();
  riga(t);

  if (errLetture >= ERR_LETTURE)                             arresto(F("posizione non leggibile"));
  else if (errTemp >= ERR_LETTURE)                           arresto(F("termocoppia guasta per 5 s"));
  else if (!(flagLenti & F_TC) && tempC >= T_MAX_C * 100.0f) arresto(F("temperatura massima"));
}

// ------------------------------------------------------------
void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(PIN_TC_CS, OUTPUT);
  digitalWrite(PIN_TC_CS, HIGH);
  SPI.begin();
  Wire.begin();
  Wire.setClock(400000);
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);  // un disturbo sul bus non blocca la prova
#endif
  delay(500);                       // prima conversione del MAX31855
  Serial.println(F("# banco servo pronto. c = calibra (portapesi vuoto), a k r = impiego, 1 2 3 = fasi, x = arresto"));
  configuraSensori();
}

void loop() {
  if (Serial.available()) {
    char k = Serial.read();
    if (k == 'x' || k == 'X') arresto(F("comando x"));
    else if (!inCorso) {
      if (k == 'c' || k == 'C')      calibra();
      else if (k >= '1' && k <= '3') avvia(k - '0');
      else for (uint8_t i = 0; i < N_IMPIEGHI; i++)
        if ((k | 0x20) == TASTO[i]) scegliImpiego(i);   // anche maiuscole
    }
  }
  if (inCorso) aggiornaProva();
}
