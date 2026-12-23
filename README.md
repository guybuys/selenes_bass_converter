# Bass Converter

Zet een eenstemmig bassignaal om naar MIDI (noot plus pitch bend) en stuurt dat naar een virtuele poort waar MainStage naar kan luisteren.

Het venster is het kale debugscherm: apparaat, ingang, meter, octaaf en de drempels van de meting. De meting zelf zit los van het venster. Toonhoogte komt uit YIN, dezelfde methode als aubio yinfast, hier in het project zelf zodat er niets gecompileerd hoeft te worden.

## Starten

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m unittest discover -s tests
python -m midicontroller
```

Kies de song bovenaan. Elke song bewaart zijn eigen drempels, octaaf en drie parts. **Start part** is de part die gekozen wordt wanneer de song binnenkomt, standaard part 1. Een part-pedaal kan daarna wisselen, tot de volgende song. **Convert** zet voor die song de bas en de drums aan. Staat drums aan, dan kiest **Forward drums** per part of de kick en de snare ook echt vertrekken. Zonder forward gaat de **Idle cue** als `/cue` naar 127.0.0.1 poort 9000. Die ruststand geldt voor alle songs en staat in **Settings**. Met forward stuurt een kick 4, een snare 6, en stilte van beide 1. **Kick note** en **Snare note** kies je bij die song; ze gaan naar kanaal 10. In het signaalvenster lichten Kick en Snare groen op als de noot vertrekt, rood als de part ze tegenhoudt, en blijven ze donker onder de drempel. Een klik erop stuurt die noot ter test, op de velocity van de part, dezelfde als een echte aanslag. Die drempel staat in **Settings** bij Kick threshold en Snare threshold, met een meter en een streep op de drempel. **Empty patch** blijft de opvang voor een programmanummer zonder song, en stuurt geen bas. Het audioapparaat en de drie programmanummers blijven hetzelfde. **Part** bovenaan zijn drie blokjes. Het blokje dat speelt licht op, na een song en na een pedaal. De drie blokjes staan even hoog. Een klik op een blokje kiest die part. **Settings** kiest het audioapparaat, de kanalen voor bas, kick en snare, en de MIDI-ingang van de FCB1010. **Retro look** zet het venster op groen fosfor en een terminallettertype. Zet **Lowest note** op de laagste noot die je echt speelt, en kies **Song**. **Stop** sluit de ingang. MainStage kiest als MIDI-ingang de poort **bass2midi**. Voor de MIDI-clock maak je in MainStage een External Instrument op concertniveau, zet je de MIDI-uitgang op **bass2clock** en vink je Send MIDI Clock aan. Het venster toont dan het tempo en de tel zodra MainStage op play staat. Een program change op diezelfde poort kiest de song met dat nummer. Elk ander nummer kiest **Empty** en stuurt geen basnoten. De drie part-nummers blijven ook daar buiten: MainStage stuurt ze soms terug, en dan blijft de song staan. De pedalen blijven op hun eigen ingang en wisselen alleen van part. **Quantize** houdt de noot vast tot de volgende tel, twee tellen of maat (vier tellen) en laat haar ook op een tel los. Zonder lopende clock gaat de noot meteen naar buiten. Een part kan een **Sequence** hebben, één geschreven noot per quantize-stap. Die lijn speelt alleen terwijl **On** aan staat. De noten en de blokjes in het signaalvenster blijven weg zolang **On** uit staat. Het blokje van de stap waar de lijn zit licht op. Bij Osmosis staat ze op part 1: D2 E2 A2 F2 D2 E2 A2 A2, op twee tellen. De eerste noot, stabiel aangehouden, start de lijn. Komt ze pas binnen na die tel, nog voor de volgende, dan blijft de eerste stap stil en speelt de tweede noot op tijd. Daarna telt hij op elk raster verder en speelt de geschreven noot. Op de overgang volstaat de vorige of de huidige noot, ook een octaaf hoger. Een korte aanslag die ernaast zit stopt hem niet. Hij stopt bij een stabiele andere noot, of na een halve maat rust, en wacht dan weer op vakje 1. Een program change van de part doet datzelfde. **Settings** heeft **Show test window** voor opname, analyse, de gate test en de MIDI-monitor. Die toont program changes, noten en controllers van de pedalen en van bass2clock, houdt de laatste regels en is te scrollen. Dezelfde regels gaan naar midi.csv in de debug-map. De opname-csv blijft de audio. **Tuner** toont alleen de noot en hoeveel cents die ernaast zit, tot een lage B, en stuurt geen MIDI. De laagste noot van de song geldt daar niet. **Pitch bend** staat uit: dan gaan alleen noot-aan en noot-uit naar MainStage, en alleen als de niveaupoort open is. Een nieuwe aanslag terwijl de vorige noot nog klinkt telt als er een stijging is van minstens **Attack** dB, of als de toonhoogte op een andere noot blijft liggen. Een octaaf telt mee wanneer het niveau mee beweegt of de aanslag helderder wordt. Elke mode kiest **Repeat**: uit, vanaf de derde noot, of vanaf de tweede. Daarbij horen een eigen velocity en een eigen MIDI-kanaal, zodat MainStage per kanaal een andere klank kan zetten. Wisselen stopt de noot die nog klinkt, op het kanaal waar ze begon. De FCB1010 blijft program change sturen. Drie programmanummers blijven in dit programma en gaan niet naar MainStage; de rest gaat mee naar **bass2midi**. Zet in MainStage de MIDI-ingang van de Fireface uit. **Gate test** stuurt op kanaal 10 een kick bij elke aanslag en een snare of hi-hat pas als de lijn in een rust eindigt.

**Record debug** schrijft 3 minuten bas weg als wav, plus de metingen als csv. Elke rij heeft ook `clock_tick` (24 ticks per tel) en `clock_running`, de stand van de MIDI-clock op dat moment. De wav speel je af door erop te dubbelklikken. In het venster opent **Open recording** die wav of csv opnieuw; **Analyze again** tekent het niveau met de silence, attack en laagste noot die nu ingesteld staan. Geel is een begin, rood een einde.

```bash
python -m midicontroller.replay ~/Library/Application\ Support/MidiController/debug/take-YYYYMMDD-HHMMSS.wav --attack 6 --silence -45
```

**MIDI-octaaf** verschuift alleen de uitgaande noot. De wachttijd wordt korter als de gespeelde noot hoger is, omdat het analysevenster dan kleiner mag. Dat venster volgt uit **Laagste noot**.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```
