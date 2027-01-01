# Gruppen verwenden: Beispiel eines großen Konflikts

## Zweck und Begriffe

Dieser Leitfaden zeigt an einem erfundenen Konflikt, wie Sie Streitpunkte und Gruppen in emailtodisk anlegen und lesen. Alle Namen und alle Zahlen in diesem Leitfaden sind erfunden.

Der Leitfaden beschreibt den Stand des Zweigs `ui-disputes-and-sides` vom 28. November 2026. Die Regeln für Gruppen stehen in der Datei `docs/adr/ADR-0016.md`. Die Regeln für Streitpunkte stehen in der Datei `docs/adr/ADR-0018.md`. Jede Änderung an den Gruppen ändert diesen Leitfaden im selben Pull Request.

| Begriff | Bedeutung in emailtodisk |
| --- | --- |
| Gruppe | Ein Name, den Sie wählen, mit den Personen, die Sie zuordnen. |
| Streitpunkt | Ein Thema, über das die Personen streiten. Ein Streitpunkt ist ein Eintrag in der Datei `disputes.json`. |
| Seite | Eine Gruppe, die einen Streitpunkt nennt. Eine Seite ist kein eigener Eintrag. |
| Mitglied | Eine Person einer Gruppe. Eine Person kann Mitglied in mehreren Gruppen sein, auch in keiner. |
| Person | Ein Eintrag unter `people` in der Datei `people.json`. Nur eine Person, die Sie übernommen haben, kann Mitglied sein. |
| Eintrag | Ein Sachverhalt, den das lokale Modell aus einer Nachricht gelesen hat. Die Oberfläche zählt Einträge je Person und je Gruppe. |

Eine Gruppe ohne Streitpunkt ist keine Seite. Ob eine solche Gruppe eine Familie oder eine Behörde bedeutet, legen Sie mit dem Namen und der Beschreibung fest.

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

Dieser Leitfaden empfiehlt für den Konflikt 2 Streitpunkte und 11 Gruppen in 3 Arten: Seiten je Streitpunkt, Kreise und Stellen. Eine Seite nennt ihren Streitpunkt. Ein Kreis und eine Stelle nennen keinen Streitpunkt.

| Streitpunkt | Beschreibung |
| --- | --- |
| Wohnort | Bei wem leben die Kinder? |
| Umgang | Wie oft sehen die Kinder den anderen Elternteil? |

| Art | Gruppe | Streitpunkt | Farbe | Mitglieder |
| --- | --- | --- | --- | --- |
| Seite | Wohnort: Seite Mutter | Wohnort | Rot | Maria Beispiel, Helga Beispiel, Claudia Berg |
| Seite | Wohnort: Seite Vater | Wohnort | Blau | Thomas Muster, Stefan Muster, Sandra Neu, Martin Holz |
| Seite | Umgang: Seite Mutter | Umgang | Rot | Maria Beispiel, Claudia Berg |
| Seite | Umgang: Seite Vater | Umgang | Blau | Thomas Muster, Stefan Muster, Sandra Neu, Helga Beispiel, Martin Holz |
| Kreis | Kinder | kein | Grün | Lena Muster, Jonas Muster |
| Kreis | Familie | kein | Grün | Maria Beispiel, Thomas Muster, Lena Muster, Jonas Muster, Helga Beispiel, Stefan Muster |
| Stelle | Kindergarten | kein | Grau | Petra Kraus, Aylin Demir |
| Stelle | Ärzte | kein | Grau | Dr. Eva Roth, Dr. Jan Winter |
| Stelle | Jugendamt | kein | Grau | Karin Vogel |
| Stelle | Gericht | kein | Grau | Dr. Anne Seidel, Paul Lang |
| Stelle | Anwälte | kein | Grau | Claudia Berg, Martin Holz |

Ein Gruppenname ist eindeutig. Deshalb heißen die Seiten der Mutter „Wohnort: Seite Mutter“ und „Umgang: Seite Mutter“ und nicht beide „Seite Mutter“.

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

### Vier Empfehlungen für die Zuordnung

- Setzen Sie die Kinder in keine Seite. Die Kinder sind der Gegenstand des Streits und keine Partei.
- Setzen Sie Personen einer neutralen Stelle in keine Seite. Das gilt hier für Kindergarten, Ärzte, Jugendamt und Gericht. Eine Zuordnung zu einer Seite wäre eine Wertung von Ihnen, die jeder Leser der Übersicht sieht.
- Geben Sie jeder Seite einen Streitpunkt. Beginnen Sie den Namen der Seite mit dem Streitpunkt, weil ein Gruppenname eindeutig sein muss.
- Geben Sie den Seiten derselben Partei in jedem Streitpunkt dieselbe Farbe. Im Beispiel sind die Seiten der Mutter rot und die Seiten des Vaters blau.

### Eine Stelle ist keine Person

Eine Gruppe enthält nur Personen. Die Schreibweise „das Jugendamt“ oder „die Kita“ in einer Nachricht nennt keine Person. emailtodisk führt eine solche Schreibweise in `people.json` unter `topics` und nicht unter `people`. Sie kann deshalb kein Mitglied sein. Die Gruppe „Jugendamt“ enthält in diesem Beispiel nur Karin Vogel. Einträge, die nur „das Jugendamt“ nennen, zählt die Gruppe nicht.

### So steht es in people.json

Die Oberfläche schreibt die Streitpunkte in die Datei `disputes.json`. Die Datei liegt im Archiv neben `people.json`. Jeder Streitpunkt bekommt beim Anlegen eine feste Kennung wie `d-1`:

```json
{
  "disputes": [
    { "id": "d-1", "name": "Wohnort", "description": "Bei wem leben die Kinder?" },
    { "id": "d-2", "name": "Umgang", "description": "Wie oft sehen die Kinder den anderen Elternteil?" }
  ]
}
```

Die Oberfläche schreibt die Gruppen in den Schlüssel `groups` der Datei `people.json`. Zwei der 11 Gruppen als Beispiel:

```json
"groups": [
  {
    "name": "Wohnort: Seite Mutter",
    "members": ["Maria Beispiel", "Helga Beispiel", "Claudia Berg"],
    "dispute": "d-1",
    "colour": "red"
  },
  {
    "name": "Umgang: Seite Vater",
    "members": ["Thomas Muster", "Stefan Muster", "Sandra Neu", "Helga Beispiel", "Martin Holz"],
    "dispute": "d-2",
    "colour": "blue",
    "description": "Mehr Zeit der Kinder beim Vater"
  }
]
```

Ein Mitglied ist der Name der Person, wie er unter `people` steht. Der Schlüssel `dispute` enthält die Kennung des Streitpunkts und nicht seinen Namen. Wenn Sie einen Streitpunkt umbenennen, ändert sich `people.json` deshalb nicht. Die Farbe ist einer von 8 Namen: `blue`, `orange`, `green`, `red`, `purple`, `brown`, `pink` und `grey`.

## Die Schritte in der Oberfläche

Sie brauchen drei Seiten der Oberfläche: die Warteschlange der Personen unter `/queue`, die Seite Gruppen unter `/groups` und die Seite Übersicht unter `/`.

Voraussetzung: Das Archiv hat einen Index, Sie haben `make build` ausgeführt, und `corpus serve` läuft.

1. **Personen übernehmen.** Öffnen Sie `/queue`. Wählen Sie jede der 16 Personen, ordnen Sie ihre Adressen zu und drücken Sie „Übernehmen“.
2. **Index neu erstellen.** Nach Schritt 1 meldet jede Seite, dass sich `people.json` nach dem Index geändert hat. Drücken Sie dort „Index neu aufbauen“ oder führen Sie `corpus index` aus. Ohne diesen Schritt zählt die Übersicht für eine neu übernommene Person keine Einträge.
3. **Streitpunkte anlegen.** Öffnen Sie `/groups`. Der Abschnitt „Streitpunkte“ steht über den Gruppen. Schreiben Sie „Wohnort“ in das Feld „Name des neuen Streitpunkts“ und drücken Sie „Streitpunkt anlegen“. Legen Sie danach „Umgang“ an. Schreiben Sie die Beschreibung in das Feld „Beschreibung des Streitpunkts …“ und drücken Sie „Beschreibung speichern“.
4. **Gruppen anlegen.** Schreiben Sie den Namen in das Feld „Name der neuen Gruppe“ und drücken Sie „Gruppe anlegen“. Eine neue Gruppe steht am Ende der Liste.
5. **Streitpunkt und Farbe wählen.** Jede Gruppe hat die Auswahl „Streitpunkt der Gruppe …“ und „Farbe der Gruppe …“. Die Seite speichert die Wahl sofort. Für „Wohnort: Seite Mutter“ wählen Sie „Wohnort“ und „Rot“. Für einen Kreis und eine Stelle wählen Sie „Kein Streitpunkt“.
6. **Reihenfolge festlegen.** Die Schaltflächen „Nach oben“ und „Nach unten“ verschieben eine Gruppe um einen Platz. Die Übersicht zeigt die Seiten eines Streitpunkts in dieser Reihenfolge von links nach rechts. Setzen Sie im Beispiel die Seiten der Mutter vor die Seiten des Vaters.
7. **Personen zuordnen.** Jede Gruppe zeigt ein Kontrollkästchen für jede übernommene Person. Setzen Sie das Kästchen für jedes Mitglied. Die Seite speichert jede Änderung sofort. Für Helga Beispiel setzen Sie drei Kästchen: in „Wohnort: Seite Mutter“, in „Umgang: Seite Vater“ und in „Familie“.
8. **Ergebnis lesen.** Öffnen Sie `/`. Der Abschnitt „Gruppen“ zeigt jeden Streitpunkt mit seinen Seiten nebeneinander. Darunter stehen unter „Weitere Gruppen“ die Gruppen ohne Streitpunkt.

### Fehler korrigieren

| Sie wollen | So geht es |
| --- | --- |
| Die letzte Änderung zurücknehmen | Drücken Sie „Letzte Änderung rückgängig machen“. Die Seite nimmt nur die eine letzte Änderung zurück. |
| Eine Gruppe umbenennen | Ändern Sie den Namen im Feld der Gruppe und drücken Sie „Umbenennen“. Die Mitglieder und der Platz in der Liste bleiben. |
| Eine Gruppe löschen | Drücken Sie „Gruppe … löschen“ und bestätigen Sie. Die Personen bleiben in `people.json`. |
| Eine Person aus einer Gruppe nehmen | Entfernen Sie das Häkchen im Kästchen der Person. |
| Einen Streitpunkt umbenennen | Ändern Sie den Namen im Feld des Streitpunkts und drücken Sie „Umbenennen“. Jede Seite behält den Streitpunkt, weil sie seine Kennung nennt. |
| Einen Streitpunkt löschen | Wählen Sie zuerst für jede Seite „Kein Streitpunkt“. Drücken Sie dann „Streitpunkt … löschen“ und bestätigen Sie. Solange eine Gruppe den Streitpunkt nennt, lehnt der Server das Löschen ab und nennt die Gruppen. |
| Einer Gruppe die Farbe nehmen | Wählen Sie „Keine Farbe“. |

Wenn der Server eine Änderung ablehnt, zeigt die Seite den Status und den Grund. Ein Beispiel ist ein zweiter Gruppenname „Familie“. Ihre Eingabe bleibt im Feld stehen.

### Was Sie nicht tun müssen

- Nach einer Änderung an einer Gruppe oder an einem Streitpunkt müssen Sie den Index nicht neu erstellen. Der Server liest die Gruppen bei jeder Anfrage aus `people.json` und die Streitpunkte aus `disputes.json`.
- Wenn Sie eine Person in der Warteschlange umbenennen oder mit einer anderen Person zusammenführen, müssen Sie die Gruppen nicht anpassen. Derselbe Schreibvorgang ändert den Namen in jeder Gruppe.
- Wenn `corpus people --ignore-below` eine Person aus `people.json` nimmt, müssen Sie die Gruppen nicht anpassen. Derselbe Schreibvorgang entfernt die Person aus jeder Gruppe.

## Was die Übersicht zeigt und wie der Server zählt

Die Übersicht zeigt für jeden Streitpunkt einen Abschnitt mit dem Namen und der Beschreibung. Im Abschnitt stehen die Seiten nebeneinander, in der Reihenfolge der Gruppen. Ein Streitpunkt ohne Seite zeigt „Keine Gruppe nennt diesen Streitpunkt.“

Für jede Gruppe zeigt die Übersicht den Namen, die Beschreibung, die Zahl der Einträge und jedes Mitglied mit seiner Zahl der Einträge. Die Farbe einer Gruppe erscheint als Streifen links neben der Gruppe. Der Name steht immer daneben, die Farbe ist also nie das einzige Merkmal. Unter „Weitere Gruppen“ stehen die Gruppen ohne Streitpunkt. Eine zweite Liste zeigt die 10 Personen ohne Gruppe mit den meisten Einträgen.

### Die Zählregeln

- Eine Person zählt alle Einträge jeder Einheit, die die Person nennt. Eine Einheit ist zum Beispiel eine E-Mail mit ihren Anhängen. Die Zahl sagt also nicht, was die Person gesagt hat. Sie sagt, an wie vielen Einträgen die Person beteiligt ist.
- Ein Mitglied, dessen Name in Chats vorkommt, zählt die Einträge unter diesem Namen aus jeder Unterhaltung. Geben zwei Personen in `people.json` denselben Namen an, zählt ihn keine der beiden.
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

Zehn Regeln und vier Grenzen bestimmen, was Sie mit Gruppen und Streitpunkten heute tun können.

### Regeln

- Ein Gruppenname ist eindeutig. Groß- und Kleinschreibung unterscheiden zwei Namen nicht.
- Ein Name eines Streitpunkts ist eindeutig. Er hat höchstens 200 Zeichen. Eine Beschreibung hat höchstens 1.000 Zeichen.
- Eine Gruppe nennt höchstens einen Streitpunkt.
- Der Server löscht einen Streitpunkt nur, wenn keine Gruppe ihn nennt.
- Wenn `disputes.json` kein lesbares JSON ist, zeigt die Oberfläche eine Meldung und ändert die Datei nicht. Korrigieren Sie die Datei dann von Hand.
- Eine Person kann in mehreren Gruppen sein und in keiner.
- Nur eine Person aus `people.json` kann Mitglied sein. Einen Entwurfseintrag, den Sie nicht bearbeitet haben, zeigt die Seite Gruppen nicht.
- Eine Änderung an einer Gruppe braucht keinen neuen Index.
- Die Gruppen stehen nur in `people.json`. Der Index enthält sie nicht.
- `corpus people --draft` behält die Gruppen.

### Grenzen

| Grenze | Folge im Beispiel |
| --- | --- |
| Die Zeitleiste und die Abfrage filtern seit dem 14. Dezember 2026 nach einer Gruppe. Ein Mitglied ohne Eintrag im Index findet nichts. | Sie wählen „Umgang: Seite Vater“ und sehen jeden Eintrag eines Mitglieds, das im Index steht. |
| Die Zeitleiste und die Abfrage kennen keine Streitpunkte. | Sie können nicht nach „Wohnort“ filtern. |
| Ein Gruppenname gilt für alle Streitpunkte. | Zwei Seiten heißen nicht beide „Seite Mutter“. Der Name nennt deshalb den Streitpunkt. |
| Die Seite Gruppen hat keinen Filter für Personen. | Bei 16 Personen und 11 Gruppen zeigt die Seite 176 Kästchen. Bei mehreren hundert Personen wird jede Gruppe eine lange Liste. |

### Vorsicht bei Namen aus Chats

Ein Anzeigename aus einem Chat bezeichnet eine Person nur innerhalb seiner Unterhaltung. Wenn Sie „Helga“ in der Warteschlange übernehmen, führt `people.json` jede „Helga“ aus jeder Unterhaltung zu einer Person zusammen. Die Regel steht in `docs/adr/ADR-0008.md`. Prüfen Sie deshalb vor dem Übernehmen, ob ein Vorname in mehreren Unterhaltungen dieselbe Person meint.

## Was sich ändern wird

Der Eigentümer hat am 27. November 2026 eine weitere Änderung entschieden. Sie ist nicht gebaut. Der Vorschlag `docs/proposals/P-10.md` beschreibt sie.

- `people.json` bekommt Einträge für eine Stelle wie den Kindergarten, mit ihren Adressen und ihren Mitarbeitern. Eine Stelle kann dann Mitglied einer Gruppe sein.

## Wie die Aussagen geprüft sind

Claude hat diesen Leitfaden am 26. November 2026 als Bericht geschrieben und am 28. November 2026 zweimal angepasst: an den Stand von `main` und an die Streitpunkte.

- Claude hat die Regeln und die Zählregeln im Code gelesen und die Tests dazu ausgeführt: `src/email_to_disk/index/people_groups.py`, `src/email_to_disk/index/disputes.py`, `src/email_to_disk/index/overview.py`, `tests/test_people_groups.py`, `tests/test_serve_groups.py`, `tests/test_disputes.py`, `tests/test_serve_disputes.py`.
- Claude hat die Schritte auf den Seiten Gruppen und Übersicht in einem Browser ausgeführt, auf einem erzeugten Archiv mit 4 Personen und 2 Gruppen.
- Claude hat das Beispiel mit 16 Personen und 11 Gruppen nicht ausgeführt.
- Claude hat die Schritte in der Warteschlange `/queue` und die Regel für `corpus people --ignore-below` im Code gelesen und nicht ausgeführt.
