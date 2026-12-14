# Banco servo

Prova di servo da modellismo sotto carico: un Arduino Uno muove il servo e legge posizione, corrente e tensione; il programma per PC guida la prova, mostra i grafici e salva i dati.

## Prima volta

1. Scarica `BancoServo.exe` e `BancoServo-sketch.zip` dall'ultima release. Non serve installare Python.
2. Apri lo sketch con l'IDE di Arduino, installa la libreria **Servo** e caricalo sulla Uno. Si fa una volta sola: tutto quello che cambia si imposta dal programma. I collegamenti sono all'inizio dello sketch e, disegnati su breadboard, in `docs/collegamenti_breadboard.png`. Per un montaggio definitivo c'è la proto shield da saldare: `docs/shield_millefori.png`.
3. Chiudi il monitor seriale e avvia `BancoServo.exe`. Windows può avvisare che l'autore è sconosciuto, perché il file non è firmato: *Ulteriori informazioni*, poi *Esegui comunque*.

Senza banco si può provare tutto scegliendo la porta **Simulazione**.

## Una prova

1. Togli i pesi, collega l'Arduino, accendi l'alimentatore e guarda se i grafici hanno senso. Quello che non torna diventa rosso, con la causa probabile.
2. Compila i dati e premi **Avvia test**: prima la calibrazione a vuoto, poi una fase per ogni carico.
3. Tra una fase e l'altra il programma si ferma e dice quale peso appendere. Scrivi il peso vero, gancio e cavo compresi.

La barra spaziatrice ferma la prova. **Per l'emergenza vera si spegne l'alimentatore.** L'Arduino si ferma da solo se il servo non raggiunge la posizione, se il sensore di posizione si guasta durante una fase o se il PC smette di rispondere.

La prova parte anche con dei sensori staccati: il diario dice quali mancano e nei file restano vuote le loro colonne. Senza AS5600 gli angoli sono stimati (gradi per µs nelle impostazioni) e manca l'arresto per posizione non raggiunta.

## Dati

In `Documenti\Banco servo` (si cambia nelle impostazioni):

- **un CSV per fase**, con tutte le righe e le impostazioni usate. Si apre in colonne con Excel in inglese (virgola e punto decimale); le righe `#` in alto e in fondo sono scheda, impostazioni ed esito. In Python: `pandas.read_csv(file, comment="#")`
- **`riepilogo.csv`**, una riga per fase, da aprire con Excel in inglese (un riepilogo vecchio con `;` diventa `riepilogo_vecchio_<data>.csv`): velocità (tempo tra -30° e +30°), errore di centramento arrivando da sotto e da sopra, corrente media e massima, tensione minima.

`flag` è la somma di: 1 AS5600, 2 INA219, 4 corrente fuori scala, 8 magnete.

La temperatura non si misura: niente termocoppia né MAX31855. I pin D10, D12 e D13 restano liberi.

## Sviluppo

```
pip install -r requirements.txt
python banco_servo.py
python -m unittest discover test
```

I test compilano anche il vero sketch per PC (serve `g++`) e gli simulano i guasti. Per una nuova release: cambia `VERSIONE` in `logger/__init__.py`, poi `git tag v1.0.1` e `git push --tags`.
