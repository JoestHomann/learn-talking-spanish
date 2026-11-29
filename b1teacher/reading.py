"""User-supplied reading materials and their original conversation questions."""

from pathlib import Path
import re


def load_text(number):
    source = (Path(__file__).with_name("texts") / f"texto-{number}.txt").read_text(encoding="utf-8-sig")
    # The source repeats the title with a different number above the questions.
    # Keep the original file intact; use its first title as the canonical number.
    title, rest = source.split("\n", 1)
    body = re.split(r"\nTEXTO \d+:", rest, maxsplit=1)[0].strip()
    groups = []
    for line in source.splitlines():
        line = line.strip()
        if line.startswith("Preguntas "):
            groups.append({"label": line, "questions": []})
        elif match := re.match(r"^\d+\. (.+)$", line):
            groups[-1]["questions"].append(match[1])
    questions = [question for group in groups for question in group["questions"]]
    if [len(group["questions"]) for group in groups] != [10, 10, 8]:
        raise ValueError(f"Texto {number}: unvollständiger Fragenkatalog")
    return {"number": number, "title": title, "body": body, "groups": groups, "questions": questions}


READINGS = {number: load_text(number) for number in (3, 4)}
SECTIONS = {
    "comprension": "Erkläre den Text in eigenen Worten.",
    "opinion": "Erzähle von deinen Erfahrungen und begründe deine Meinung.",
    "debate": "Tausche Argumente mit Lucía aus und findet eine gemeinsame Position.",
}
READING_SCENARIOS = {}
for number, reading in READINGS.items():
    for (section, description), group in zip(SECTIONS.items(), reading["groups"]):
        for mode in ("basico", "ampliado"):
            label = f"Texto {number} · {group['label']}"
            if mode == "ampliado":
                label += " · Erweitert"
            READING_SCENARIOS[f"texto-{number}-{section}-{mode}"] = {
                "label": label,
                "description": description,
                "opening": group["questions"][0],
                "instructions": "",
                "reading": reading,
                "section": section,
                "group": group,
                "mode": mode,
            }
