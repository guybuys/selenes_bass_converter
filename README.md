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

Kies de song bovenaan. Elke song bewaart zijn eigen drempels, octaaf en drie modes. Het audioapparaat en de drie programmanummers blijven hetzelfde. Kies de Fireface en de basingang, zet **Lowest note** op de laagste noot die je echt speelt, en kies **Song**. **Stop** sluit de ingang. MainStage kiest als MIDI-ingang de poort **bass2midi**. **Tuner** toont alleen de noot en hoeveel cents die ernaast zit, tot een lage B, en stuurt geen MIDI. De laagste noot van de song geldt daar niet. **Pitch bend** staat uit: dan gaan alleen noot-aan en noot-uit naar MainStage, en alleen als de niveaupoort open is. Een nieuwe aanslag terwijl de vorige noot nog klinkt telt als er een stijging is van minstens **Attack** dB, of als de toonhoogte op een andere noot blijft liggen. Een octaaf telt mee wanneer het niveau mee beweegt of de aanslag helderder wordt. Elke mode kiest **Repeat**: uit, vanaf de derde noot, of vanaf de tweede. Daarbij horen een eigen velocity en een eigen MIDI-kanaal, zodat MainStage per kanaal een andere klank kan zetten. Wisselen stopt de noot die nog klinkt, op het kanaal waar ze begon. De FCB1010 blijft program change sturen. Drie programmanummers blijven in dit programma en gaan niet naar MainStage; de rest gaat mee naar **bass2midi**. Zet in MainStage de MIDI-ingang van de Fireface uit. **Gate test** stuurt op kanaal 10 een kick bij elke aanslag en een snare of hi-hat pas als de lijn in een rust eindigt.

**Record debug** schrijft 3 minuten bas weg als wav, plus de metingen als csv. De wav speel je af door erop te dubbelklikken. In het venster opent **Open recording** die wav of csv opnieuw; **Analyze again** tekent het niveau met de silence, attack en laagste noot die nu ingesteld staan. Geel is een begin, rood een einde.

```bash
python -m midicontroller.replay ~/Library/Application\ Support/MidiController/debug/take-YYYYMMDD-HHMMSS.wav --attack 6 --silence -45
```

**MIDI-octaaf** verschuift alleen de uitgaande noot. De wachttijd wordt korter als de gespeelde noot hoger is, omdat het analysevenster dan kleiner mag. Dat venster volgt uit **Laagste noot**.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```
