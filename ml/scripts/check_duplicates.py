import csv
from collections import Counter
from pathlib import Path


# Retrouver la racine du projet à partir de ce script.
ROOT = Path(__file__).resolve().parents[2]

# Choisir le projet à examiner.
PROJECT = "adamfisk@LittleProxy"

CSV_PATH = (
    ROOT
    / "data"
    / "raw"
    / "rtptorrent"
    / "MSR2"
    / PROJECT
    / f"{PROJECT}.csv"
)

# Ce compteur mémorise combien de fois chaque clé apparaît.
occurrences = Counter()
total_rows = 0

with CSV_PATH.open(encoding="utf-8-sig", newline="") as source:
    reader = csv.DictReader(source)

    for row in reader:
        job = row["travisJobId"]
        test_class = row["testName"]

        key = (job, test_class)
        occurrences[key] += 1
        total_rows += 1

# Garder uniquement les clés présentes plusieurs fois.
repeated = {
    key: count
    for key, count in occurrences.items()
    if count > 1
}

extra_rows = sum(count - 1 for count in repeated.values())

print(f"Projet : {PROJECT}")
print(f"Lignes lues : {total_rows}")
print(f"Couples (job, classe) distincts : {len(occurrences)}")
print(f"Couples présents plusieurs fois : {len(repeated)}")
print(f"Occurrences supplémentaires : {extra_rows}")

print("\nExemples de répétitions :")

for (job, test_class), count in list(repeated.items())[:5]:
    print(f"- Job {job} | {test_class} | {count} occurrences")

TARGET_JOB = "6029914"
TARGET_CLASS = "org.littleshoot.proxy.RegexHttpRequestFilterTest"

print("\nDétail des lignes à comparer :")

with CSV_PATH.open(encoding="utf-8-sig", newline="") as source:
    reader = csv.DictReader(source)

    for row in reader:
        if (
                row["travisJobId"] == TARGET_JOB
                and row["testName"] == TARGET_CLASS
        ):
            print(f"Ligne {reader.line_num} : {row}")
# Compter les lignes ayant exactement les mêmes valeurs CSV.
full_rows = Counter()

with CSV_PATH.open(encoding="utf-8-sig", newline="") as source:
    reader = csv.DictReader(source)

    for row in reader:
        signature = tuple(row.values())
        full_rows[signature] += 1

identical_extra_rows = sum(
    count - 1
    for count in full_rows.values()
    if count > 1
)

print(
    "\nCopies supplémentaires strictement identiques :",
    identical_extra_rows,
)
# Pour chaque couple répété, conserver les résultats observés.
labels_by_pair = {key: set() for key in repeated}

with CSV_PATH.open(encoding="utf-8-sig", newline="") as source:
    reader = csv.DictReader(source)

    for row in reader:
        key = (row["travisJobId"], row["testName"])

        if key in labels_by_pair:
            failed = (
                    int(row["failures"]) > 0
                    or int(row["errors"]) > 0
            )

            labels_by_pair[key].add(failed)

only_success = 0
only_failure = 0
mixed_results = 0

for labels in labels_by_pair.values():
    if labels == {False}:
        only_success += 1
    elif labels == {True}:
        only_failure += 1
    else:
        mixed_results += 1

print("\nRésultats des couples répétés :")
print("Sans échec dans les deux observations :", only_success)
print("En échec dans les deux observations :", only_failure)
print("Avec une observation sans échec et une en échec :", mixed_results)

# Associer chaque position d'un job aux classes qui l'occupent.
classes_by_position = {}

with CSV_PATH.open(encoding="utf-8-sig", newline="") as source:
    reader = csv.DictReader(source)

    for row in reader:
        key = (row["travisJobId"], int(row["index"]))

        if key not in classes_by_position:
            classes_by_position[key] = set()

        classes_by_position[key].add(row["testName"])

# Repérer les positions occupées par plusieurs classes différentes.
position_conflicts = {
    key: classes
    for key, classes in classes_by_position.items()
    if len(classes) > 1
}

print(
    "\nPositions occupées par plusieurs classes dans un même job :",
    len(position_conflicts),
)

for (job, position), classes in list(position_conflicts.items())[:5]:
    print(f"- Job {job}, position {position} : {sorted(classes)}")
