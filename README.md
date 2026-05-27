# Evaluate GitHub Activities

Dieses Projekt wertet die Interaktion von Studierenden mit GitHub in der
Organisation
[Ifi-Softwareentwicklung-SoSe2026](https://github.com/orgs/Ifi-Softwareentwicklung-SoSe2026/)
aus.

## Ziele

* **Nutzungsmuster erkennen** – Wann committen Studierende? Wie oft? An welchen
  Wochentagen und zu welchen Uhrzeiten?
* **Hemmnisse identifizieren** – Welche Studierenden haben nie einen eigenen
  Commit abgegeben? Welche haben nur einen einzigen Commit (kein iteratives
  Arbeiten)?

## Voraussetzungen

| Werkzeug | Version |
|----------|---------|
| Python   | ≥ 3.10  |
| pip      | aktuell |

Abhängigkeiten installieren:

```bash
pip install -r requirements.txt
```

## Konfiguration

```bash
cp .env.example .env
# .env öffnen und GITHUB_TOKEN eintragen
```

Ein **Fine-grained Personal Access Token** mit den Berechtigungen
*Contents: Read* und *Metadata: Read* für die Organisation ist ausreichend.
Ohne Token sind nur 60 API-Anfragen pro Stunde möglich (reicht meist nicht
aus).

## Nutzung

```bash
python analyze.py
```

Das Skript:

1. Lädt alle Repositories der Organisation.
2. Trennt Aufgaben-Beschreibungs-Repos (`exercise_NN`) von Studierenden-Repos
   (GitHub-Classroom-Repos mit dem Präfix
   `ifi-softwareentwicklung-sose2026-classroom-`).
3. Sammelt alle menschlichen Commits (Bot-Commits werden herausgefiltert).
4. Berechnet Statistiken je Repo und Aufgabe.
5. Erstellt Grafiken und CSV-Dateien im Ordner `reports/`.

## Ausgaben (`reports/`)

| Datei | Inhalt |
|-------|--------|
| `all_commits.csv` | Alle gesammelten Commits mit Zeitstempel, Autor, Aufgabe |
| `repo_stats.csv` | Pro-Repo-Statistik (Anzahl Commits, Abgabe ja/nein) |
| `barrier_no_submission.csv` | Repos ohne eigene Commits |
| `barrier_single_commit.csv` | Repos mit genau einem Commit |
| `submission_rate.png` | Abgabequote je Aufgabe (gestapeltes Balkendiagramm) |
| `commits_per_exercise.png` | Commit-Anzahl je Aufgabe (Box-Plot) |
| `hour_distribution.png` | Commit-Aktivität nach Tageszeit |
| `weekday_distribution.png` | Commit-Aktivität nach Wochentag |
| `commit_timeline.png` | Zeitlicher Verlauf aller Commits |

## Organisationsstruktur

Die Organisation enthält zwei Repo-Typen:

* **Aufgaben-Repos** (`exercise_00`, `exercise_01`, …) – enthalten die
  Aufgabenstellungen und Muster-Lösungen.
* **Studierenden-Repos** – werden von GitHub Classroom nach dem Muster
  `ifi-softwareentwicklung-sose2026-classroom-<aufgabe>-<aufgabe>-<N>` erstellt.
