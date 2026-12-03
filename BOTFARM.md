# Bot-Farm

Ein Start-Bot handelt eine Kryptowährung. Verdient er Geld, sichert er einen Teil davon und
gründet mit einem weiteren Teil Kind-Bots mit abgewandelten Strategien. Bots, die verlieren,
werden beendet.

Es gibt drei Betriebsarten: Spielgeld (`paper`), Probelauf an der echten Börse (`live`, zeigt
Orders nur an) und echte Orders (`live --real-orders`). Die Anbindung für echte Orders ist nur
gegen eine nachgebaute Börse getestet, noch nie gegen eine echte.

## Windows: Bot-Farm per Doppelklick

Doppelklick auf **`Bot-Farm öffnen.bat`**. Das öffnet die Steuerzentrale im Browser
(http://localhost:8501). Dort:

- **Betriebsart** wählen: 🎮 Spielgeld (echte Kurse, erfundenes Geld), 🧪 Probelauf (Bitget-Konto,
  keine Orders) oder 💶 Echtgeld (nach Eingabe von `JA`).
- **▶ Starten**, **■ Beenden** (Positionen bleiben stehen), **⛔ Not-Aus** (alles verkaufen und
  anhalten), **↺ Neu anfangen** (alten Stand zur Seite legen).
- Seiten: **Übersicht** (Karten je Bot mit Gewinn, Position, Stop-Loss und Take-Profits),
  **Bots & Charts**, **Trades**, **Markt & News**, **Protokoll** (Ausgabe des Bots, Ereignisse) und
  **Einstellungen** (Startgeld, Coins, Kerzen, Start-Bots, Hebel, Short, Nachrichten,
  Bitget-Schlüssel).

Der Bot läuft im Hintergrund weiter, auch wenn Browser oder Fenster geschlossen werden. Beenden
geht über **■ Beenden** im Dashboard oder `Bot stoppen (Not-Aus).bat`.
`Desktop-Verknuepfungen erstellen.bat` legt „Bot-Farm“ und „Bot stoppen (Not-Aus)“ auf den
Desktop. Die älteren Startdateien (`Bot starten - …`) funktionieren weiter.

## Starten

```bash
pip install -r requirements-botfarm.txt
```

Test auf alten Kursen einer Börse (hier Bitget, Bitcoin gegen USDT):

```bash
python -m botfarm simulate --exchange bitget --symbols BTC/USDT,ETH/USDT,SOL/USDT --bars 8000 -v
```

Dauerbetrieb mit Spielgeld (Stand liegt in `botfarm_state/`):

```bash
python -m botfarm paper --exchange bitget --symbols BTC/USDT,ETH/USDT,SOL/USDT --capital 100
```

Stand ansehen:

```bash
python -m botfarm status
```

Dashboard im Browser (Kurs, Vermögen, Tresor, alle Bots, Ereignisse; live):

```bash
streamlit run dashboard.py
```

Läuft noch keine Farm, zeigt das Dashboard eine Demo-Simulation mit Zufallskursen.

Not-Aus (alle Positionen verkaufen, nichts mehr handeln):

```bash
touch botfarm_state/STOP
```

Ohne `--exchange` läuft `simulate` auf künstlichen Zufallskursen. Das zeigt nur, dass die
Mechanik funktioniert, und sagt nichts über Gewinne aus.

## Echtes Geld

1. Auf der Börse einen API-Schlüssel anlegen, der nur Spot-Handel darf. **Auszahlungen nicht
   erlauben.**
2. Schlüssel nur lokal als Umgebungsvariablen setzen (Bitget braucht auch die Passphrase):

```bash
export BOTFARM_API_KEY="..."
export BOTFARM_API_SECRET="..."
export BOTFARM_API_PASSPHRASE="..."
```

3. Probelauf: verbindet sich mit dem Konto, zeigt aber nur an, was er ordern würde.

```bash
python -m botfarm live --exchange bitget --symbols BTC/USDT,ETH/USDT,SOL/USDT --capital 50 --dashboard
```

   Zeigt Bitget beim Erstellen des Schlüssels „Unified trading account“ statt „Spot“, läuft dein
   Konto als Unified Trading Account. Dann bei jedem `live`-Befehl `--uta` anhängen und beim
   Schlüssel unter „Unified trading account“ **Manage** (Kontostand) und **Trade** (Orders)
   anhaken.

4. Echte Orders: vorher den Ordner `botfarm_state/` vom Probelauf verschieben oder löschen.

```bash
python -m botfarm live --exchange bitget --symbols BTC/USDT,ETH/USDT,SOL/USDT --capital 50 --dashboard --real-orders
```

So ist das Geld geschützt:

- `--capital` ist das Budget. Der Bot kauft nie für mehr, auch wenn mehr auf dem Konto liegt.
  Gesicherter Gewinn bleibt als USDT auf der Börse liegen und wird nicht mehr gehandelt.
- Beim ersten Start prüft er, ob das Budget frei auf dem Konto liegt.
- Mehrere Bots können denselben Coin handeln. Auf der Börse gibt es je Coin nur eine gemeinsame
  Position; wer welchen Anteil hat, steht in der Buchführung der Farm.
- Ist nach einer Order unklar, ob sie ausgeführt wurde, sperrt sich der Bot
  (`botfarm_state/BOERSE_PRUEFEN`), statt ein zweites Mal zu kaufen.
- War der Bot aus, spielt er verpasste Kerzen nicht nach, sondern macht beim aktuellen Kurs
  weiter.
- Not-Aus per `STOP`-Datei verkauft auch die echte Position.

Buchführung und echtes Konto weichen leicht voneinander ab, weil echte Orders nie genau zum
Schlusskurs ausgeführt werden. `status` und das Dashboard zeigen beide Werte.

## Mehrere Coins, Hebel und Short

- `--symbols BTC/USDT,ETH/USDT,SOL/USDT` gibt die Coins vor. Jeder Bot handelt genau einen Coin.
  Für jeden neuen Bot werden Kandidaten auf allen Coins im Backtest verglichen; der beste gewinnt,
  egal auf welchem Coin.
- `--max-leverage 3` erlaubt Hebel bis 3x, `--short` erlaubt Bots, die auf fallende Kurse setzen.
  Jede Position ist isoliert: Ein Bot kann höchstens sein eigenes Geld verlieren. Fällt die
  Position unter die Mindest-Sicherheit, wird sie liquidiert und der Bot stirbt. Gebühren fallen
  auf die volle, gehebelte Position an, dazu laufende Finanzierungskosten.
- **Hebel und Short gibt es bisher nur mit Spielgeld.** `live` lehnt beides ab und handelt Spot
  ohne Hebel, auf mehreren Coins. Die Futures-Anbindung für echtes Geld fehlt noch.

Auf Zufallskursen (6 Durchläufe, 3 Coins) war die Farm mit 3x-Hebel und Short in 5 von 6
Durchläufen schlechter als ohne Hebel, zweimal mit rund −40 %. Ohne Hebel lag sie zwischen
+41 % und +187 %. Zufallskurse sagen nichts über echte Märkte, aber Hebel erhöht das Risiko
sicher und den Gewinn nicht.

## Strategien und Indikatoren

Sechs Familien: Kreuzung gleitender Durchschnitte (EMA), RSI-Gegenbewegung, Ausbruch aus einer
Kursspanne (Donchian), Bollinger-Bänder, MACD und Supertrend (ATR-basiert), jeweils mit
optionalem Trendfilter. Welcher Indikator mit welchen Werten auf welchem Coin läuft, entscheidet
der Backtest. Es gibt keinen Indikator, der grundsätzlich der beste ist.

## Nachrichten und Marktauswertung

Im Dauerbetrieb liest der Bot alle drei Minuten die RSS-Feeds von CoinDesk, Cointelegraph und
Decrypt und bewertet jede neue Nachricht: welche Coins sie betrifft, ob sie gut oder schlecht für
den Kurs ist und wie wichtig sie ist. Daraus entsteht je Coin eine Stimmung von −1 bis +1; eine
Nachricht zählt nach sechs Stunden nur noch halb.

- Mit `ANTHROPIC_API_KEY` in der Umgebung bewertet Claude die Nachrichten und begründet jede
  Bewertung. Das kostet API-Guthaben.
- Ohne Schlüssel zählt der Bot nur gute und schlechte Stichwörter. Das ist grob.

Steht die Stimmung für einen Coin stärker als 0,5 gegen die Richtung eines Bots, steigt er nicht
ein und schließt eine offene Position (`news_block` in `botfarm/config.py`). `--no-news` schaltet
die Nachrichten ab. Ob diese Regel den Gewinn verbessert, ist nicht belegt.

Das Dashboard zeigt dazu den Gewinn je Bot als Diagramm, eine Markttabelle (Kurs, 24 Stunden,
Trend, RSI, Schwankung, Nachrichten-Stimmung) und die bewerteten Nachrichten.

## Positionen, Trades und Kursmarken im Dashboard

- **Offene Positionen:** je Bot Coin, Richtung und Hebel, Einstiegszeit und -kurs, aktueller Kurs,
  Einsatz, offenes Ergebnis und die Kursmarken.
- **Stop-Loss und Take-Profit je Trade:** Beim Einstieg setzt der Bot einen Stop-Loss 2× ATR
  gegen die Position und zwei Take-Profits 2× und 4× ATR dafür (ATR = durchschnittliche
  Schwankung einer Kerze des Coins). Bei Take-Profit 1 wird die Hälfte verkauft und der Stop-Loss
  auf den Einstieg gezogen, bei Take-Profit 2 der Rest. Nach einem Stop-Loss oder Take-Profit
  steigt der Bot erst wieder ein, wenn das Signal einmal aus war. Geprüft wird bei jedem Live-Kurs
  und mit Hoch und Tief jeder Kerze; liegen Stop-Loss und Take-Profit in derselben Kerze, zählt
  vorsichtshalber der Stop-Loss. Einstellbar in `botfarm/config.py` (`sl_atr`, `tp_atr`,
  `tp_fraction`, `atr_exits`). Die Backtests rechnen genauso.
- **Weitere Kursmarken:** Gewinn-Stufe (dort legt der Bot Gewinn in den Tresor),
  Gewinn-Sicherung (wenn der Gewinn 30 % vom Höchststand zurückfällt), Bot-Stopp (Bot-Konto 30 %
  unter Höchststand: Bot stirbt) und bei Hebel die Liquidation. Sonst steigt der Bot nach dem
  Signal der Strategie aus.
- **Stop-Loss liegt nicht bei der Börse.** Der Bot prüft ihn selbst. Ist der Rechner aus, greift
  er nicht. Bei Kurssprüngen wird zu einem schlechteren Kurs verkauft.

Auf echten Bitget-Kursen (Ende November bis 3. Dezember; Strategien auf den ersten zwei Dritteln
gewählt, auf dem letzten Drittel geprüft) brachten die zehn besten Strategien im Schnitt:
15-Minuten-Kerzen −8,0 % ohne und −0,2 % mit Stop-Loss (größter Einbruch 12,0 % gegen 4,8 %),
Stunden-Kerzen +0,5 % ohne und +2,6 % mit Stop-Loss.
- **Chart je Bot:** Kerzen und Live-Kurs des Coins, die Kursmarken als Linien, Einstiege (▲),
  Teilverkäufe (◆) und Ausstiege (▼).
- **Trades:** alle Einstiege und Ausstiege mit Zeit, Kurs, Teilverkäufen, Ergebnis und Grund.

`--start-bots 3` verteilt das Startgeld auf mehrere Start-Bots, möglichst auf verschiedenen
Coins. Beim Start und solange kein Bot lebt, werden 200 Strategie-Kandidaten verglichen; ohne
lebenden Bot wird alle 12 Kerzen neu gesucht. Ein Start-Bot steigt sofort ein, wenn sein Signal
schon dafür spricht.

## Echtzeit

Im Dauerbetrieb (`paper` und `live`) fragt der Bot alle 10 Sekunden den aktuellen Kurs ab
(`--tick`). Dabei greifen sofort: die Verlustgrenze pro Bot, die Gewinnsicherung und der globale
Stopp. Gekauft und verkauft nach Strategie wird weiterhin am Schluss jeder Kerze; die
Kerzenlänge bestimmt `--timeframe` (die Windows-Startdateien nutzen 15 Minuten). Alle Zeitangaben
der Farm zählen in Kerzen: Bei 15-Minuten-Kerzen dauert eine „Woche“ aus 168 Kerzen 42 Stunden.

Kürzere Kerzen bedeuten mehr Trades und damit mehr Gebühren. Das Dashboard aktualisiert sich
alle 5 Sekunden.

## Wie es funktioniert

**Geld.** Der erste Bot bekommt das Startgeld (Standard 100). Von außen kommt nie Geld dazu.
Jeder Euro liegt in genau einem von drei Töpfen: in einem Bot, im Tresor (gesichert, wird nie
wieder gehandelt) oder in der Reserve (Restgeld gestorbener Bots).

**Gewinnsicherung.** Erreicht der Gewinn eines Bots eine Stufe, wandert ein Teil des Gewinns in
den Tresor. Wie viel, hängt von der Aussicht ab:

- Läuft der Bot gerade gut (zuletzt im Plus, kaum Rückschlag), sichert er nur 15 % und handelt
  mit dem Rest weiter auf die nächste Stufe zu.
- Läuft er schwach, sichert er bis zu 50 %.
- Fällt der Gewinn um 30 % vom Höchststand zurück, sichert er sofort 50 % des verbliebenen
  Gewinns, auch ohne Stufe.

Die Stufen sind Vielfache des Startgelds, standardmäßig 0,25 / 0,5 / 1 / 2 / 3 / 5 / 10. Mit
`--milestones 3,10` wird bei 100 Start erst bei 300 und 1000 Gewinn gesichert.

**Sterben.** Ein Bot wird beendet, wenn er 30 % von seinem Höchststand verliert oder vier
Wochen in Folge keinen Gewinn macht. Sein Restgeld geht an den Eltern-Bot oder in die Reserve.

**Vermehrung.** Einmal pro Woche darf ein Bot mit mindestens 15 % Gewinn im Konto ein Kind
gründen. Es bekommt die Hälfte dieses Gewinns, nie das Startgeld. Dafür werden zwölf
Strategie-Varianten auf den letzten 1000 Kerzen getestet; nur die beste, die dort Gewinn bei
begrenztem Einbruch macht, wird genommen. Das Kind handelt zuerst eine Woche mit Spielgeld und
bekommt sein Geld erst, wenn es dabei im Plus liegt. Mit `--llm` schlägt zusätzlich Claude
Varianten vor (braucht `ANTHROPIC_API_KEY`); sie müssen denselben Test bestehen.

**Sicherheit.** Höchstens 8 Bots gleichzeitig. Fällt das Gesamtvermögen unter 60 % des
Startgelds, hält die Farm alles an.

Alle Werte stehen in `botfarm/config.py`.

## Grenzen

- Ein bestandener Backtest ist keine Gewinngarantie. Die Auswahl der besten Variante aus
  vielen neigt dazu, Zufallstreffer zu bevorzugen; die Probezeit fängt das nur teilweise ab.
- Gehandelt wird zum Schlusskurs der Kerze mit pauschal 0,1 % Gebühr und 0,05 % Kursabweichung.
  Echte Ausführungen können schlechter sein.
- Im Dauerbetrieb werden die Signale auf den letzten 1500 Kerzen berechnet.

## Tests

```bash
python -m pytest tests -q
```
