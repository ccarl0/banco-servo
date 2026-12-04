/*
 * BancoServo.ino  (Arduino Uno / Nano, ATmega328P)
 * ------------------------------------------------------------
 * Muove il servo in prova e legge posizione (AS5600), corrente e tensione
 * (INA219 con shunt) e temperatura (MAX31855 + termocoppia K).
 *
 * Questo sketch si carica UNA VOLTA SOLA: tutto quello che cambia da una prova
 * all'altra (carichi, durata, ciclo, limiti, shunt...) sta nel programma per
 * PC, che lo invia all'inizio di ogni prova.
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
 * ATTENZIONE
 *   - Aprire la porta seriale riavvia l'Arduino: farlo senza carico.
 *   - Senza segnale il peso puo' scendere; alcuni servo digitali invece
 *     continuano a spingere. Dopo un arresto spegnere l'alimentatore.
 *   - Tenere un appoggio morbido sotto i pesi.
 *
 * PROTOCOLLO 1: 250000 baud, righe di testo chiuse da \n
 *   PC -> Arduino
 *     ID                  chi sei
 *     SET nome valore     cambia un parametro (elenco in PAR), a servo fermo
 *     CICLO a b c ...     angoli del ciclo in gradi, da 1 a 16, a servo fermo
 *     GET                 elenca parametri e ciclo
 *     CAL                 calibrazione, con il portapesi VUOTO
 *     RUN n               avvia la fase n (1-99)
 *     STOP                abbassa il peso e toglie il segnale al servo
 *     PING                "il PC c'e'": vedi wd_ms
 *   Arduino -> PC
 *     #ID BANCO-SERVO 1 (piu' AVVIO dopo un riavvio) | #OK ... | #ERR testo | #PAR nome valore
 *     #CAL gradi_per_us_x1000000 zero_grezzo
 *     #START n | #END n | #STOP motivo
 *     D,seq,t_us,fase,passo,cmd,pos,shunt,mV,temp,flag*HH
 *   Righe D: ogni campione_us durante una fase, ogni 50 ms altrimenti (fase 0).
 *     seq     contatore 0-65535, per accorgersi delle righe perse
 *     t_us    tempo dall'inizio della fase (fase 0: dall'accensione)
 *     passo   1..n, posizione nel ciclo
 *     cmd, pos  angolo comandato e misurato, centesimi di grado; positivo = il
 *             peso sale. Prima della calibrazione pos e' l'angolo grezzo.
 *     shunt   tensione sullo shunt, unita' da 10 uV
 *     mV      tensione al servo
 *     temp    centesimi di grado C
 *     flag    somma di: 1 AS5600, 2 INA219, 4 corrente fuori scala,
 *             8 termocoppia, 16 magnete assente o a distanza sbagliata
 *     HH      XOR in esadecimale dei caratteri prima di *
 *   Un valore non leggibile e' "nan".
 */

#include <Servo.h>   // IDE: Gestore librerie -> "Servo" di Arduino
#include <SPI.h>
#include <Wire.h>

const uint8_t PIN_SERVO = 9;
const uint8_t PIN_TC_CS = 10;

// ------------------------------------------------------------ parametri
// I valori qui sono solo quelli di partenza: il PC li riscrive a ogni prova.
enum { US_CENTRO, US_MIN, US_MAX, US_CAL, VERSO, PASSO_MS, FASE_MS, CAMPIONE_US,
       T_MAX, ERR_MAX, ERR_PASSI, BASSO, WD_MS, N_PAR };
struct Par { char nome[12]; long iniziale, minimo, massimo; };
const Par PAR[N_PAR] PROGMEM = {
  { "us_centro",     1500,   500,    2500 },  // impulso al centro
  { "us_min",         900,   500,    2500 },  // limiti degli impulsi
  { "us_max",        2100,   500,    2500 },
  { "us_cal",         150,    20,     400 },  // spostamento nella calibrazione
  { "verso",           -1,    -1,       1 },  // -1 o 1: verso del sensore quando il peso sale
  { "passo_ms",      1000,   200,   60000 },  // durata di ogni passo del ciclo
  { "fase_ms",     300000,  1000, 3600000 },  // durata di una fase
  { "campione_us",   5000,  5000, 1000000 },  // 5000 = 200 righe al secondo
  { "t_max",         8000,     0,   30000 },  // arresto, centesimi di grado C
  { "err_max",       1000,   100,   18000 },  // errore a fine passo, centesimi di grado...
  { "err_passi",        5,     1,   30000 },  // ...e quante volte per fase prima dell'arresto
  { "basso",          -45,   -90,      90 },  // angolo con il peso in basso, gradi
  { "wd_ms",            0,     0,   60000 },  // arresto se manca PING da tanto; 0 = mai
};
long par[N_PAR];

const uint8_t MAX_PASSI = 16;
int8_t  ciclo[MAX_PASSI] = { 45, -45, 0, -45, 45, 0 };
uint8_t nPassi = 6;

const uint32_t RIPOSO_US   = 50000;
const uint16_t TEMP_MS     = 250;
const uint8_t  ERR_LETTURE = 20;    // letture fallite di fila (posizione o temperatura)

// ------------------------------------------------------------ stato
const uint8_t AS5600 = 0x36, INA219 = 0x40;
enum { F_POS = 1, F_INA = 2, F_SAT = 4, F_TC = 8, F_MAG = 16 };

Servo    servo;
bool     calibrato = false;
uint16_t zeroRaw = 0;
float    gradiPerUs = 0;            // con segno: positivo se +us fa salire il peso
int      cmdGradi = 0;

uint8_t  fase = 0;                  // 0 = a riposo
uint8_t  passo = 0, errLetture = 0, errTemp = 0;
uint16_t contatore = 0, seq = 0;
int      errPassi = 0;
uint32_t inizioUs = 0, prossimoUs = 0, ultimaTemp = 0, ultimoPing = 0;

int      posC = 0, tempC = 0, shunt = 0, mV = 0;
uint8_t  flagVeloci = 0, flagLenti = 0;

char     riga[96];                  // comando in arrivo
uint8_t  nRiga = 0;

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
    posC = (int)(par[VERSO] * diffRaw(r, zeroRaw) * 36000L / 4096L);
    errLetture = 0;
  } else {
    flagVeloci |= F_POS;
    if (errLetture < 255) errLetture++;
  }
  if (i2cLeggi16(INA219, 0x01, s) && i2cLeggi16(INA219, 0x02, b)) {
    shunt = (int16_t)s;
    if (shunt >= 31990 || shunt <= -31990) flagVeloci |= F_SAT;
    mV = (b >> 3) * 4;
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
  if (v == 0 || (v & 0x00030008UL)) {
    flagLenti |= F_TC;
    if (errTemp < 255) errTemp++;
  } else {
    tempC = (int)((int32_t)v >> 18) * 25;         // 0.25 C per unita'
    errTemp = 0;
  }
  uint8_t st;
  if (!i2cLeggi(AS5600, 0x0B, &st, 1) || (st & 0x38) != 0x20) flagLenti |= F_MAG;
}

// ------------------------------------------------------------ invio dati
char    out[80];
uint8_t nOut;

void campo(long v, bool errore) {
  out[nOut++] = ',';
  if (errore) strcpy(out + nOut, "nan");
  else        ltoa(v, out + nOut, 10);
  nOut += strlen(out + nOut);
}

void inviaDati(uint32_t t) {
  uint8_t fl = flagVeloci | flagLenti;
  out[0] = 'D';
  nOut = 1;
  campo(seq++, false);
  out[nOut++] = ',';
  ultoa(t, out + nOut, 10);                       // oltre 2^31 us serve senza segno
  nOut += strlen(out + nOut);
  campo(fase, false);
  campo(fase ? passo + 1 : 0, false);
  campo(cmdGradi * 100L, !servo.attached());
  campo(posC, fl & F_POS);
  campo(shunt, fl & F_INA);
  campo(mV, fl & F_INA);
  campo(tempC, fl & F_TC);
  campo(fl, false);
  uint8_t x = 0;
  for (uint8_t i = 0; i < nOut; i++) x ^= out[i];
  out[nOut++] = '*';
  out[nOut++] = "0123456789ABCDEF"[x >> 4];
  out[nOut++] = "0123456789ABCDEF"[x & 15];
  out[nOut++] = '\n';
  Serial.write((const uint8_t*)out, nOut);
}

void errore(const __FlashStringHelper* testo) {
  Serial.print(F("#ERR "));
  Serial.println(testo);
}


// ------------------------------------------------------------ comandi in arrivo
// Vero quando in "riga" c'e' un comando completo. PING viene gestito qui.
bool leggiRiga() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (nRiga < sizeof(riga)) riga[nRiga++] = c;
      continue;
    }
    bool lunga = nRiga >= sizeof(riga);
    riga[lunga ? 0 : nRiga] = 0;
    nRiga = 0;
    ultimoPing = millis();                        // qualsiasi riga prova che il PC c'e'
    if (lunga) errore(F("riga troppo lunga"));
    else if (riga[0] && strcmp(riga, "PING")) return true;
  }
  return false;
}

// Aspetta senza smettere di ascoltare: falso se arriva STOP.
bool attesa(uint16_t ms) {
  uint32_t t0 = millis();
  while (millis() - t0 < ms) {
    if (!leggiRiga()) continue;
    if (!strcmp(riga, "STOP")) return false;
    errore(F("occupato"));
  }
  return true;
}

// ------------------------------------------------------------ movimento
int usPer(int gradi) { return par[US_CENTRO] + lround(gradi / gradiPerUs); }

void vaiA(int gradi) {
  cmdGradi = gradi;
  servo.writeMicroseconds(constrain(usPer(gradi), (int)par[US_MIN], (int)par[US_MAX]));
}

bool raggiungibile(int gradi) {
  int us = usPer(gradi);
  return us >= par[US_MIN] && us <= par[US_MAX];
}

void arresto(const __FlashStringHelper* motivo) {
  fase = 0;
  if (servo.attached()) {
    if (calibrato) { vaiA(par[BASSO]); delay(1000); }
    servo.detach();
  }
  calibrato = false;                // prima di ripartire serve di nuovo CAL
  Serial.print(F("#STOP "));
  Serial.println(motivo);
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

void calibra() {
  if (calibrato) { errore(F("gia' calibrato: prima STOP")); return; }
  if (par[VERSO] == 0 || par[US_CENTRO] - par[US_CAL] < par[US_MIN] ||
      par[US_CENTRO] + par[US_CAL] > par[US_MAX]) {
    errore(F("parametri non coerenti: verso, us_centro, us_min, us_max, us_cal"));
    return;
  }
  if (!configuraSensori()) { errore(F("AS5600 o INA219 non trovato")); return; }
  leggiLenti();
  if (flagLenti & F_MAG) { errore(F("magnete assente o a distanza sbagliata")); return; }

  cmdGradi = 0;
  servo.writeMicroseconds(par[US_CENTRO]);
  servo.attach(PIN_SERVO, par[US_MIN], par[US_MAX]);

  const int us[3] = { (int)(par[US_CENTRO] + par[US_CAL]), (int)(par[US_CENTRO] - par[US_CAL]),
                      (int)par[US_CENTRO] };
  uint16_t m[3];
  for (uint8_t i = 0; i < 3; i++) {
    servo.writeMicroseconds(us[i]);
    if (!attesa(1000)) { arresto(F("richiesto dal PC")); return; }
    if (!mediaRaw(m[i])) { servo.detach(); errore(F("posizione non leggibile")); return; }
  }
  // servo comuni: circa 0.09 gradi/us; fuori da 0.04-0.25 c'e' un problema
  gradiPerUs = par[VERSO] * diffRaw(m[0], m[1]) * (360.0f / 4096.0f) / (2.0f * par[US_CAL]);
  if (fabs(gradiPerUs) < 0.04f || fabs(gradiPerUs) > 0.25f) {
    servo.detach();
    errore(F("il servo non si muove come previsto: alimentatore acceso? mozzo e magnete fissati?"));
    return;
  }
  bool ok = raggiungibile(par[BASSO]);
  for (uint8_t i = 0; i < nPassi; i++) ok = ok && raggiungibile(ciclo[i]);
  if (!ok) {
    servo.detach();
    errore(F("gli angoli del ciclo escono da us_min/us_max"));
    return;
  }
  zeroRaw = m[2];
  calibrato = true;
  vaiA(par[BASSO]);
  Serial.print(F("#CAL "));
  Serial.print(lround(gradiPerUs * 1e6f));
  Serial.print(' ');
  Serial.println(zeroRaw);
}

// ------------------------------------------------------------ prova
void avvia(int n) {
  if (!calibrato) { errore(F("prima calibrare")); return; }
  if (n < 1 || n > 99) { errore(F("fase non valida")); return; }
  leggiVeloci();
  leggiLenti();
  if (flagVeloci | flagLenti) {
    Serial.print(F("#ERR sensori non a posto, flag "));
    Serial.println(flagVeloci | flagLenti);
    return;
  }
  vaiA(0);
  if (!attesa(1500)) { arresto(F("richiesto dal PC")); return; }
  passo = errPassi = errLetture = errTemp = 0;
  contatore = seq = 0;
  fase = n;
  Serial.print(F("#START "));
  Serial.println(n);
  ultimaTemp = millis();
  inizioUs = prossimoUs = micros();
  vaiA(ciclo[0]);
}

void cambiaPasso(uint32_t t) {
  if (t < (uint32_t)(contatore + 1) * (par[PASSO_MS] * 1000UL)) return;
  leggiVeloci();                    // posizione aggiornata anche con campionamento lento
  if (abs((long)posC - ciclo[passo] * 100L) > par[ERR_MAX] && ++errPassi >= par[ERR_PASSI]) {
    arresto(F("il servo non raggiunge la posizione"));
    return;
  }
  if (t >= par[FASE_MS] * 1000UL) {
    vaiA(par[BASSO]);
    Serial.print(F("#END "));
    Serial.println(fase);
    fase = 0;
    return;
  }
  contatore++;
  passo = contatore % nPassi;
  vaiA(ciclo[passo]);
}

void campiona() {
  uint32_t periodo = fase ? par[CAMPIONE_US] : RIPOSO_US;
  if ((int32_t)(micros() - prossimoUs) < 0) return;
  prossimoUs += periodo;
  if ((int32_t)(micros() - prossimoUs) > 0) prossimoUs = micros();   // in ritardo: non accumulare

  if (millis() - ultimaTemp >= TEMP_MS) {
    ultimaTemp = millis();
    leggiLenti();
  }
  uint32_t t = micros() - (fase ? inizioUs : 0);
  leggiVeloci();
  inviaDati(t);

  if (!servo.attached()) return;
  if (fase && errLetture >= ERR_LETTURE)                  arresto(F("posizione non leggibile"));
  else if (fase && errTemp >= ERR_LETTURE)                arresto(F("termocoppia guasta per 5 s"));
  else if (!(flagLenti & F_TC) && tempC >= par[T_MAX])    arresto(F("temperatura massima"));
}

// ------------------------------------------------------------ comandi
void imposta(char* nome, char* valore) {
  Par p;
  for (uint8_t i = 0; nome && valore && i < N_PAR; i++) {
    memcpy_P(&p, &PAR[i], sizeof(p));
    if (strcmp(nome, p.nome)) continue;
    char* fine;
    long v = strtol(valore, &fine, 10);
    if (*fine || v < p.minimo || v > p.massimo) { errore(F("valore fuori dai limiti")); return; }
    par[i] = v;
    Serial.print(F("#OK SET "));
    Serial.print(p.nome);
    Serial.print(' ');
    Serial.println(v);
    return;
  }
  errore(F("parametro sconosciuto"));
}

void stampaCiclo() {
  Serial.print(F("CICLO"));
  for (uint8_t i = 0; i < nPassi; i++) { Serial.print(' '); Serial.print(ciclo[i]); }
  Serial.println();
}

void impostaCiclo() {
  int8_t  nuovo[MAX_PASSI];
  uint8_t n = 0;
  char*   p;
  while ((p = strtok(NULL, " "))) {
    char* fine;
    long v = strtol(p, &fine, 10);
    if (*fine || v < -90 || v > 90 || n >= MAX_PASSI) { errore(F("ciclo non valido")); return; }
    nuovo[n++] = v;
  }
  if (!n) { errore(F("ciclo vuoto")); return; }
  memcpy(ciclo, nuovo, n);
  nPassi = n;
  Serial.print(F("#OK "));
  stampaCiclo();
}

void elenca() {
  Par p;
  for (uint8_t i = 0; i < N_PAR; i++) {
    memcpy_P(&p, &PAR[i], sizeof(p));
    Serial.print(F("#PAR "));
    Serial.print(p.nome);
    Serial.print(' ');
    Serial.println(par[i]);
  }
  Serial.print(F("#PAR "));
  stampaCiclo();
}

void esegui() {
  char* c = strtok(riga, " ");
  if (!c) return;
  if (!strcmp(c, "STOP"))    { arresto(F("richiesto dal PC")); return; }
  if (!strcmp(c, "ID"))      { Serial.println(F("#ID BANCO-SERVO 1")); return; }
  if (fase)                  { errore(F("prova in corso")); return; }
  if (!strcmp(c, "GET"))     { elenca(); return; }
  if (!strcmp(c, "CAL"))     { calibra(); return; }
  if (!strcmp(c, "RUN"))     { c = strtok(NULL, " "); avvia(c ? atoi(c) : 0); return; }
  bool set = !strcmp(c, "SET");
  if (!set && strcmp(c, "CICLO")) { errore(F("comando sconosciuto")); return; }
  if (calibrato)             { errore(F("servo attivo: prima STOP")); return; }
  if (set) {
    char* nome = strtok(NULL, " ");
    imposta(nome, strtok(NULL, " "));
  } else {
    impostaCiclo();
  }
}

// ------------------------------------------------------------
void setup() {
  Serial.begin(250000);
  for (uint8_t i = 0; i < N_PAR; i++) par[i] = pgm_read_dword(&PAR[i].iniziale);
  pinMode(PIN_TC_CS, OUTPUT);
  digitalWrite(PIN_TC_CS, HIGH);
  SPI.begin();
  Wire.begin();
  Wire.setClock(400000);
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);  // un disturbo sul bus non blocca la prova
#endif
  delay(500);                       // prima conversione del MAX31855
  configuraSensori();
  leggiLenti();
  Serial.println(F("#ID BANCO-SERVO 1 AVVIO"));
}

void loop() {
  if (leggiRiga()) esegui();
  if (par[WD_MS] && servo.attached() && millis() - ultimoPing > (uint32_t)par[WD_MS])
    arresto(F("PC scollegato"));
  if (fase) cambiaPasso(micros() - inizioUs);
  campiona();
}
