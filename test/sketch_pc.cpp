// Compila il vero BancoServo.ino per il PC, con sensori e servo finti.
// Serve ai test: parla su stdin/stdout invece che sulla porta USB.
// Variabili d'ambiente per simulare guasti (secondi dall'avvio): GUASTO_POS,
// GUASTO_TC, SERVO_BLOCCATO, CALDO.
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <io.h>
#include <windows.h>

typedef unsigned char byte;
#define PROGMEM
#define F(x) ((const __FlashStringHelper*)(x))
class __FlashStringHelper;
#define memcpy_P memcpy
#define pgm_read_dword(p) (*(p))
#define OUTPUT 1
#define HIGH 1
#define LOW 0
#define MSBFIRST 1
#define SPI_MODE0 0
#define constrain(x, a, b) ((x) < (a) ? (a) : ((x) > (b) ? (b) : (x)))

static double adesso() {
  static auto t0 = std::chrono::steady_clock::now();
  return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
}
static bool guasto(const char* nome) {
  const char* v = getenv(nome);
  return v && adesso() > atof(v);
}
static uint32_t micros() { return (uint32_t)(uint64_t)(adesso() * 1e6); }
static uint32_t millis() { return (uint32_t)(uint64_t)(adesso() * 1e3); }
static void delay(int ms) { Sleep(ms); }
static void pinMode(int, int) {}
static void digitalWrite(int, int) {}
static char* ultoa_(uint32_t v, char* b) { sprintf(b, "%u", (unsigned)v); return b; }
#define ultoa(v, b, base) ultoa_(v, b)
#define ltoa(v, b, base) (sprintf(b, "%ld", (long)(v)), b)

// servo: 0.09 gradi/us, 400 gradi/s
struct Mondo {
  double angolo = 0, meta = 0, t = 0;
  bool attivo = false;
  void avanza() {
    double ora = adesso(), d = (ora - t) * 400;
    t = ora;
    if (!attivo || guasto("SERVO_BLOCCATO")) return;
    angolo += fmax(-d, fmin(d, meta - angolo));
  }
} mondo;

struct Servo {
  void writeMicroseconds(int us) { mondo.avanza(); mondo.meta = (us - 1500) * 0.09; }
  void attach(int, int, int) { mondo.avanza(); mondo.attivo = true; }
  void detach() { mondo.avanza(); mondo.attivo = false; }
  bool attached() { return mondo.attivo; }
};

struct Wire_ {
  uint8_t ind, reg, b[4], n, i;
  void begin() {}
  void setClock(long) {}
  void beginTransmission(uint8_t a) { ind = a; }
  void write(const uint8_t* d, uint8_t) { reg = d[0]; }
  int endTransmission() { return ind == 0x36 && guasto("GUASTO_POS") ? 2 : 0; }
  uint8_t requestFrom(uint8_t a, uint8_t quanti) {
    mondo.avanza();
    uint16_t v = 0;
    if (a == 0x36 && reg == 0x0C) {
      v = (uint16_t)((int)lround(100 - mondo.angolo * 4096 / 360) & 0x0FFF);
    } else if (a == 0x36) {
      b[0] = 0x20; i = 0; return quanti;
    } else if (reg == 1) {
      v = (uint16_t)(int16_t)(fabs(mondo.meta - mondo.angolo) > 0.5 && mondo.attivo ? 10000 : 2000);
    } else {
      v = (7400 / 4) << 3;
    }
    b[0] = v >> 8; b[1] = v & 255; i = 0;
    return quanti;
  }
  uint8_t read() { return b[i++]; }
} Wire;

struct SPISettings { SPISettings(long, int, int) {} };
struct SPI_ {
  int i = 0;
  void begin() {}
  void beginTransaction(SPISettings) { i = 0; }
  void endTransaction() {}
  uint8_t transfer(int) {
    uint32_t v = (uint32_t)((guasto("CALDO") ? 90 : 25) * 4) << 18;
    if (guasto("GUASTO_TC")) v = 0x00010001;
    return (uint8_t)(v >> (24 - 8 * i++));
  }
} SPI;

struct Serial_ {
  static constexpr int N = 4096;
  char coda[N];
  std::atomic<int> scritti{0}, letti{0};
  void begin(long) {}
  int available() { return scritti - letti; }
  int read() { char c = coda[letti % N]; letti++; return c; }
  void write(const uint8_t* b, int n) { fwrite(b, 1, n, stdout); fflush(stdout); }
  void print(const char* s) { fputs(s, stdout); }
  void print(char* s) { fputs(s, stdout); }
  void print(const __FlashStringHelper* s) { fputs((const char*)s, stdout); }
  void print(char c) { fputc(c, stdout); }
  template <class T> void print(T v) { printf("%ld", (long)v); }
  void println() { fputs("\r\n", stdout); fflush(stdout); }
  template <class T> void println(T v) { print(v); println(); }
} Serial;

static DWORD WINAPI ascolta(void*) {
  int c;
  while ((c = getchar()) != EOF) { Serial.coda[Serial.scritti % Serial_::N] = (char)c; Serial.scritti++; }
  exit(0);
}

#include "sketch.inc"       // BancoServo.ino senza le righe #include

int main() {
  _setmode(_fileno(stdout), _O_BINARY);
  adesso();
  CreateThread(0, 0, ascolta, 0, 0, 0);
  setup();
  for (;;) { loop(); Sleep(0); }
}
