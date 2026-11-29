"""Conversation progression independent of language model output wording."""

from dataclasses import dataclass
import re
import unicodedata


RETRY_ACTIONS = {"correct", "clarify"}
END_ACTIONS = {"finish", "agree"}
PROPOSAL_INVITATION = "Dime si estás de acuerdo con esta propuesta."


@dataclass
class Dialogue:
    scenario: dict
    index: int = 0
    exchanged: bool = False
    extended: bool = False
    proposal: str = ""
    complete: bool = False

    @property
    def questions(self):
        return self.scenario.get("group", {}).get("questions", [])

    @property
    def debate(self):
        return self.scenario.get("section") == "debate"

    @property
    def last_question(self):
        return self.index == len(self.questions) - 1

    def allowed_actions(self):
        actions = ["correct", "clarify"]
        if not self.questions or self.extended:
            return [*actions, "continue"]
        if self.debate:
            actions.append("continue")
            if self.exchanged:
                actions.append("propose" if self.last_question else "next")
            if self.proposal:
                actions.append("agree")
            return actions
        if not self.last_question:
            return [*actions, "next"]
        return [*actions, "extend" if self.scenario["mode"] == "ampliado" else "finish"]

    def apply(self, action, content):
        if self.complete or action not in self.allowed_actions():
            raise ValueError("Ungültiger Gesprächsfortschritt.")
        if action == "next":
            if not content.endswith("\n\n" + self.questions[self.index + 1]):
                raise ValueError("Die nächste Frage passt nicht zum gewählten Teilbereich.")
            self.index += 1
            self.exchanged = False
        elif action == "continue" and self.debate:
            self.exchanged = True
        elif action == "extend":
            self.extended = True
        elif action == "propose":
            if not content.endswith("\n\n" + PROPOSAL_INVITATION):
                raise ValueError("Ungültiger Vorschlag für die Einigung.")
            self.proposal = content.removesuffix("\n\n" + PROPOSAL_INVITATION)
        elif action in END_ACTIONS:
            self.complete = True

    @classmethod
    def from_messages(cls, scenario, messages):
        dialogue = cls(scenario)
        for message in messages[2::2]:
            dialogue.apply(message.get("action"), message["content"])
        return dialogue


def retry_text(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold()))
