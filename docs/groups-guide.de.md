# Gruppen verwenden: Beispiel eines großen Konflikts

## Zweck und Begriffe

Dieser Leitfaden zeigt an einem erfundenen Konflikt, wie Sie Gruppen in emailtodisk anlegen und lesen. Alle Namen und alle Zahlen in diesem Leitfaden sind erfunden.

Der Leitfaden beschreibt den Stand des Zweigs `main` vom 28. November 2026. Die Regeln stehen in der Datei `docs/adr/ADR-0016.md`. Jede Änderung an den Gruppen ändert diesen Leitfaden im selben Pull Request.

| Begriff | Bedeutung in emailtodisk |
| --- | --- |
| Gruppe | Ein Name, den Sie wählen, mit den Personen, die Sie zuordnen. |
| Seite | Kein eigener Begriff der Software. Eine Seite ist eine Gruppe, der Sie einen Namen wie „Seite Mutter“ geben. |
| Mitglied | Eine Person einer Gruppe. Eine Person kann Mitglied in mehreren Gruppen sein, auch in keiner. |
| Person | Ein Eintrag unter `people` in der Datei `people.json`. Nur eine Person, die Sie übernommen haben, kann Mitglied sein. |
| Eintrag | Ein Sachverhalt, den das lokale Modell aus einer Nachricht gelesen hat. Die Oberfläche zählt Einträge je Person und je Gruppe. |

Die Software kennt also nur Gruppen. Ob eine Gruppe eine Seite, eine Familie oder eine Behörde bedeutet, legen Sie allein mit dem Namen fest.

## Der erfundene Konflikt

Maria Beispiel und Thomas Muster leben getrennt und streiten über zwei Punkte: den Wohnort der Kinder und den Umgang mit den Kindern. 16 Personen kommen in den Nachrichten vor.

| Person | Rolle im Konflikt |
| --- | --- |
| Maria Beispiel | Mutter |
| Thomas Muster | Vater |
| Lena Muster | Tochter, 8 Jahre |
| Jonas Muster | Sohn, 5 Jahre |
| Helga Beispiel | Großmutter, Mutter von Maria |
| Stefan Muster | Onkel, Bruder von Thomas |
| Sandra Neu | Partnerin von Thomas |
| Petra Kraus | Leiterin des Kindergartens |
| Aylin Demir | Erzieherin im Kindergarten |
| Dr. Eva Roth | Kinderärztin |
| Dr. Jan Winter | Kinderpsychologe |
| Karin Vogel | Sachbearbeiterin im Jugendamt |
| Dr. Anne Seidel | Richterin am Familiengericht |
| Paul Lang | Verfahrensbeistand der Kinder |
| Claudia Berg | Anwältin von Maria |
| Martin Holz | Anwalt von Thomas |

Eine Besonderheit macht das Beispiel schwierig: Helga Beispiel unterstützt beim Wohnort ihre Tochter Maria. Beim Umgang unterstützt sie Thomas, weil sie mehr Zeit der Kinder mit dem Vater für richtig hält. Sie steht also je nach Streitpunkt auf einer anderen Seite.

## Die Gruppen für diesen Konflikt

Dieser Leitfaden empfiehlt für den Konflikt 11 Gruppen in 3 Arten: Seiten je Streitpunkt, Kreise und Stellen. Die Art steht nur im Namen der Gruppe.

| Art | Gruppe | Mitglieder |
| --- | --- | --- |
| Seite | Wohnort: Seite Mutter | Maria Beispiel, Helga Beispiel, Claudia Berg |
| Seite | Wohnort: Seite Vater | Thomas Muster, Stefan Muster, Sandra Neu, Martin Holz |
| Seite | Umgang: Seite Mutter | Maria Beispiel, Claudia Berg |
| Seite | Umgang: Seite Vater | Thomas Muster, Stefan Muster, Sandra Neu, Helga Beispiel, Martin Holz |
| Kreis | Kinder | Lena Muster, Jonas Muster |
| Kreis | Familie | Maria Beispiel, Thomas Muster, Lena Muster, Jonas Muster, Helga Beispiel, Stefan Muster |
| Stelle | Kindergarten | Petra Kraus, Aylin Demir |
| Stelle | Ärzte | Dr. Eva Roth, Dr. Jan Winter |
| Stelle | Jugendamt | Karin Vogel |
| Stelle | Gericht | Dr. Anne Seidel, Paul Lang |
| Stelle | Anwälte | Claudia Berg, Martin Holz |

### Personen in mehreren Gruppen

9 der 16 Personen sind in mehr als einer Gruppe.

| Person | Gruppen |
| --- | --- |
| Maria Beispiel | Wohnort: Seite Mutter, Umgang: Seite Mutter, Familie |
| Thomas Muster | Wohnort: Seite Vater, Umgang: Seite Vater, Familie |
| Helga Beispiel | Wohnort: Seite Mutter, Umgang: Seite Vater, Familie |
| Stefan Muster | Wohnort: Seite Vater, Umgang: Seite Vater, Familie |
| Sandra Neu | Wohnort: Seite Vater, Umgang: Seite Vater |
| Claudia Berg | Wohnort: Seite Mutter, Umgang: Seite Mutter, Anwälte |
| Martin Holz | Wohnort: Seite Vater, Umgang: Seite Vater, Anwälte |
| Lena Muster | Kinder, Familie |
| Jonas Muster | Kinder, Familie |

Helga Beispiel zeigt den Nutzen von Seiten je Streitpunkt. Mit nur zwei Gruppen „Seite Mutter“ und „Seite Vater“ müssten Sie Helga in beide Gruppen setzen. Die Übersicht würde dann nicht zeigen, bei welchem Streitpunkt sie wo steht.

### Drei Empfehlungen für die Zuordnung

- Setzen Sie die Kinder in keine Seite. Die Kinder sind der Gegenstand des Streits und keine Partei.
- Setzen Sie Personen einer neutralen Stelle in keine Seite. Das gilt hier für Kindergarten, Ärzte, Jugendamt und Gericht. Eine Zuordnung zu einer Seite wäre eine Wertung von Ihnen, die jeder Leser der Übersicht sieht.
- Beginnen Sie den Namen jeder Seite mit dem Streitpunkt. Die Seiten eines Streitpunkts stehen dann in der Liste erkennbar zusammen.

### Eine Stelle ist keine Person

Eine Gruppe enthält nur Personen. Die Schreibweise „das Jugendamt“ oder „die Kita“ in einer Nachricht nennt keine Person. emailtodisk führt eine solche Schreibweise in `people.json` unter `topics` und nicht unter `people`. Sie kann deshalb kein Mitglied sein. Die Gruppe „Jugendamt“ enthält in diesem Beispiel nur Karin Vogel. Einträge, die nur „das Jugendamt“ nennen, zählt die Gruppe nicht.

### So steht es in people.json

Die Oberfläche schreibt die Gruppen in den Schlüssel `groups` der Datei `people.json`. Zwei der 11 Gruppen als Beispiel:

```json
"groups": [
  {
    "name": "Wohnort: Seite Mutter",
    "members": ["Maria Beispiel", "Helga Beispiel", "Claudia Berg"]
  },
  {
    "name": "Umgang: Seite Vater",
    "members": ["Thomas Muster", "Stefan Muster", "Sandra Neu", "Helga Beispiel", "Martin Holz"]
  }
]
```

Ein Mitglied ist der Name der Person, wie er unter `people` steht.

## Die Schritte in der Oberfläche

Sie brauchen drei Seiten der Oberfläche: die Warteschlange der Personen unter `/classic/people`, die Seite Gruppen unter `/groups` und die Seite Übersicht unter `/`.

Voraussetzung: Das Archiv hat einen Index, Sie haben `make build` ausgeführt, und `corpus serve` läuft.

1. **Personen übernehmen.** Öffnen Sie `/classic/people`. Wählen Sie jede der 16 Personen, ordnen Sie ihre Adressen zu und drücken Sie „Keep“. Diese Seite ist noch Teil der klassischen Oberfläche und hat nur englische Texte.
2. **Index neu erstellen.** Die klassische Oberfläche meldet nach Schritt 1, dass `people.json` neuer ist als der Index. Erstellen Sie den Index dort neu oder mit `corpus index`. Ohne diesen Schritt zählt die Übersicht für eine neu übernommene Person keine Einträge.
3. **Gruppen anlegen.** Öffnen Sie `/groups`. Schreiben Sie den Namen in das Feld „Name der neuen Gruppe“ und drücken Sie „Gruppe anlegen“. Legen Sie die 11 Gruppen in der Reihenfolge der Tabelle oben an. Die Übersicht zeigt die Gruppen in der Reihenfolge, in der Sie sie angelegt haben.
4. **Personen zuordnen.** Jede Gruppe zeigt ein Kontrollkästchen für jede übernommene Person. Setzen Sie das Kästchen für jedes Mitglied. Die Seite speichert jede Änderung sofort. Für Helga Beispiel setzen Sie drei Kästchen: in „Wohnort: Seite Mutter“, in „Umgang: Seite Vater“ und in „Familie“.
5. **Ergebnis lesen.** Öffnen Sie `/`. Der Abschnitt „Gruppen“ zeigt jede Gruppe mit ihren Mitgliedern.

### Fehler korrigieren

| Sie wollen | So geht es |
| --- | --- |
| Die letzte Änderung zurücknehmen | Drücken Sie „Letzte Änderung rückgängig machen“. Die Seite nimmt nur die eine letzte Änderung zurück. |
| Eine Gruppe umbenennen | Ändern Sie den Namen im Feld der Gruppe und drücken Sie „Umbenennen“. Die Mitglieder und der Platz in der Liste bleiben. |
| Eine Gruppe löschen | Drücken Sie „Gruppe … löschen“ und bestätigen Sie. Die Personen bleiben in `people.json`. |
| Eine Person aus einer Gruppe nehmen | Entfernen Sie das Häkchen im Kästchen der Person. |

Wenn der Server eine Änderung ablehnt, zeigt die Seite den Status und den Grund. Ein Beispiel ist ein zweiter Gruppenname „Familie“. Ihre Eingabe bleibt im Feld stehen.

### Was Sie nicht tun müssen

- Nach einer Änderung an einer Gruppe müssen Sie den Index nicht neu erstellen. Der Server liest die Gruppen bei jeder Anfrage aus `people.json`.
- Wenn Sie eine Person in der Warteschlange umbenennen oder mit einer anderen Person zusammenführen, müssen Sie die Gruppen nicht anpassen. Derselbe Schreibvorgang ändert den Namen in jeder Gruppe.
- Wenn `corpus people --ignore-below` eine Person aus `people.json` nimmt, müssen Sie die Gruppen nicht anpassen. Derselbe Schreibvorgang entfernt die Person aus jeder Gruppe.

## Was die Übersicht zeigt und wie der Server zählt

Die Übersicht zeigt für jede Gruppe den Namen, die Zahl der Einträge und jedes Mitglied mit seiner Zahl der Einträge. Eine zweite Liste zeigt die 10 Personen ohne Gruppe mit den meisten Einträgen.

### Die Zählregeln

- Eine Person zählt alle Einträge jeder Einheit, die die Person nennt. Eine Einheit ist zum Beispiel eine E-Mail mit ihren Anhängen. Die Zahl sagt also nicht, was die Person gesagt hat. Sie sagt, an wie vielen Einträgen die Person beteiligt ist.
- Eine Gruppe zählt jeden Eintrag einmal, auch wenn die Einheit zwei Mitglieder nennt.
- Verschiedene Gruppen zählen denselben Eintrag jeweils mit. Die Summe aller Gruppen ist deshalb größer als die Zahl der Einträge im Archiv.
- Einen ausgeblendeten Eintrag zählt der Server nicht.

### Ein Rechenbeispiel mit erfundenen Zahlen

| Zeile der Übersicht | Einträge |
| --- | --- |
| Gruppe „Wohnort: Seite Mutter“ | 500 |
| Mitglied Maria Beispiel | 420 |
| Mitglied Claudia Berg | 90 |
| Mitglied Helga Beispiel | 60 |

Die drei Mitglieder ergeben zusammen 570. Die Gruppe zeigt 500, weil 70 Einträge aus Einheiten stammen, die zwei Mitglieder nennen.

### Was das für zwei Seiten bedeutet

Eine E-Mail von Maria an Thomas nennt beide. Ihre Einträge zählen deshalb in „Wohnort: Seite Mutter“ und in „Wohnort: Seite Vater“. Die Zahlen zweier Seiten überschneiden sich in einem Streit zwischen zwei Personen stark. Lesen Sie die Zahl einer Seite als „so viel Material betrifft diese Seite“ und nicht als „so viel hat diese Seite gesagt“.

### Hinweise an einem Mitglied

| Hinweis in der Übersicht | Ursache | Was Sie tun |
| --- | --- | --- |
| „Der Index enthält diese Person noch nicht.“ | Sie haben die Person nach dem letzten Lauf von `corpus index` übernommen. | Führen Sie `corpus index` aus. |
| „people.json enthält diese Person nicht.“ | Jemand hat den Namen von Hand in `groups` geschrieben, oder jemand hat die Person von Hand aus `people` gelöscht. | Entfernen Sie das Mitglied auf der Seite Gruppen, oder übernehmen Sie die Person in der Warteschlange. |

Ein Klick auf ein Mitglied öffnet die Abfrage der klassischen Oberfläche für diese Person. Dort sehen Sie jeden Eintrag mit seiner Quelle.

## Regeln und Grenzen

Sechs Regeln und vier Grenzen bestimmen, was Sie mit Gruppen heute tun können.

### Regeln

- Ein Gruppenname ist eindeutig. Groß- und Kleinschreibung unterscheiden zwei Namen nicht.
- Eine Person kann in mehreren Gruppen sein und in keiner.
- Nur eine Person aus `people.json` kann Mitglied sein. Einen Entwurfseintrag, den Sie nicht bearbeitet haben, zeigt die Seite Gruppen nicht.
- Eine Änderung an einer Gruppe braucht keinen neuen Index.
- Die Gruppen stehen nur in `people.json`. Der Index enthält sie nicht.
- `corpus people --draft` behält die Gruppen.

### Grenzen

| Grenze | Folge im Beispiel |
| --- | --- |
| Die Zeitleiste und die Abfrage kennen keine Gruppen. | Sie können nicht nach „Umgang: Seite Vater“ filtern. Sie öffnen die Abfrage für jede Person einzeln. |
| Eine Gruppe hat keine Farbe und keine Beschreibung. | Die Art der Gruppe steht nur im Namen. |
| Sie können die Reihenfolge der Gruppen nicht ändern. | Legen Sie die Gruppen in der gewünschten Reihenfolge an. |
| Die Seite Gruppen hat keinen Filter für Personen. | Bei 16 Personen und 11 Gruppen zeigt die Seite 176 Kästchen. Bei mehreren hundert Personen wird jede Gruppe eine lange Liste. |

### Vorsicht bei Namen aus Chats

Ein Anzeigename aus einem Chat bezeichnet eine Person nur innerhalb seiner Unterhaltung. Wenn Sie „Helga“ in der Warteschlange übernehmen, führt `people.json` jede „Helga“ aus jeder Unterhaltung zu einer Person zusammen. Die Regel steht in `docs/adr/ADR-0008.md`. Prüfen Sie deshalb vor dem Übernehmen, ob ein Vorname in mehreren Unterhaltungen dieselbe Person meint.

## Was sich ändern wird

Der Eigentümer hat am 27. November 2026 drei Änderungen entschieden. Keine davon ist gebaut. Der Vorschlag `docs/proposals/P-10.md` beschreibt sie.

- Ein Streitpunkt bekommt einen eigenen Eintrag in einer Datei `disputes.json`. Eine Gruppe kann einen Streitpunkt nennen und ist dann eine Seite dieses Streitpunkts. Die Übersicht zeigt die Seiten eines Streitpunkts nebeneinander. Der Streitpunkt steht dann nicht mehr im Namen der Gruppe.
- Eine Gruppe bekommt eine Position, die Sie wählen, eine Farbe und eine Beschreibung.
- `people.json` bekommt Einträge für eine Stelle wie den Kindergarten, mit ihren Adressen und ihren Mitarbeitern. Eine Stelle kann dann Mitglied einer Gruppe sein.

## Wie die Aussagen geprüft sind

Claude hat diesen Leitfaden am 26. November 2026 als Bericht geschrieben und am 28. November 2026 an den Stand von `main` angepasst.

- Claude hat die Regeln und die Zählregeln im Code gelesen und die Tests dazu ausgeführt: `src/email_to_disk/index/people_groups.py`, `src/email_to_disk/index/overview.py`, `tests/test_people_groups.py`, `tests/test_serve_groups.py`.
- Claude hat die Schritte auf den Seiten Gruppen und Übersicht in einem Browser ausgeführt, auf einem erzeugten Archiv mit 4 Personen und 2 Gruppen.
- Claude hat das Beispiel mit 16 Personen und 11 Gruppen nicht ausgeführt.
- Claude hat die Schritte in der Warteschlange `/classic/people` und die Regel für `corpus people --ignore-below` im Code gelesen und nicht ausgeführt.
