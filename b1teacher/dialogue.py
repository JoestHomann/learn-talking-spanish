"""Conversation progression independent of language model output wording."""

from dataclasses import dataclass
import re
import unicodedata


RETRY_ACTIONS = {"correct", "clarify"}
END_ACTIONS = {"finish", "agree"}
PROPOSAL_INVITATION = "Dime si estás de acuerdo con esta propuesta."
DEBATE_ANSWER_LIMIT = 2


@dataclass
class Dialogue:
    scenario: dict
    index: int = 0
    debate_answers: int = 0
    closing: bool = False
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

    @property
    def debate_transition(self):
        if self.debate and not self.closing and self.debate_answers >= DEBATE_ANSWER_LIMIT - 1:
            return "propose" if self.last_question else "next"
        return None

    def allowed_actions(self, *, replay=False):
        actions = ["correct", "clarify"]
        if not self.questions or self.extended:
            return [*actions, "continue"]
        if self.debate:
            if self.debate_transition and not replay:
                return [self.debate_transition]
            actions.extend(("continue", "propose" if self.last_question else "next"))
            if self.proposal:
                actions.append("agree")
            return actions
        if not self.last_question:
            return [*actions, "next"]
        return [*actions, "extend" if self.scenario["mode"] == "ampliado" else "finish"]

    def apply(self, action, content, *, replay=False):
        # Accept older transcripts with more than two replies on a topic.
        closing_fallback = self.debate_transition == "propose" and action == "closing"
        if self.complete or (not closing_fallback and action not in self.allowed_actions(replay=replay)):
            raise ValueError("Ungültiger Gesprächsfortschritt.")
        if action == "next":
            if not content.endswith("\n\n" + self.questions[self.index + 1]):
                raise ValueError("Die nächste Frage passt nicht zum gewählten Teilbereich.")
            self.index += 1
            self.debate_answers = 0
        elif self.debate and not self.closing and action in {"continue", *RETRY_ACTIONS}:
            self.debate_answers += 1
        elif action == "extend":
            self.extended = True
        elif action == "propose":
            if not content.endswith("\n\n" + PROPOSAL_INVITATION):
                raise ValueError("Ungültiger Vorschlag für die Einigung.")
            self.proposal = content.removesuffix("\n\n" + PROPOSAL_INVITATION)
            self.closing = True
        elif action == "closing":
            self.closing = True
        elif action in END_ACTIONS:
            self.complete = True

    @classmethod
    def from_messages(cls, scenario, messages):
        dialogue = cls(scenario)
        for message in messages[2::2]:
            dialogue.apply(message.get("action"), message["content"], replay=True)
        return dialogue


def retry_text(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold()))
