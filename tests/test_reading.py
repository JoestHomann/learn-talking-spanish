import json
import unittest
from unittest.mock import patch

from b1teacher import teacher
from b1teacher.evaluation import RUBRIC, validate_evaluation
from b1teacher.reading import READINGS
from b1teacher.scenarios import public_scenarios


def turn(payload, learner, action, text, corrected=""):
    payload["messages"].append({"role": "user", "content": learner})
    model_reply = json.dumps({"action": action, "text": text, "corrected": corrected})
    with patch.object(teacher, "request_text", return_value=model_reply) as request:
        reply = teacher.reply(payload, teacher.conversation(payload), "model", "")
    payload["messages"].append({"role": "assistant", "content": reply["reply"], "action": reply["action"]})
    return reply, request


def chat(key):
    return {"scenario": key, "messages": [
        {"role": "assistant", "content": public_scenarios()[key]["opening"]},
    ]}


class ReadingTest(unittest.TestCase):
    def test_original_questions_are_available_in_each_section(self):
        topics = public_scenarios()
        for number, reading in READINGS.items():
            self.assertTrue(reading["title"].startswith(f"TEXTO {number}:"))
            sections = ("comprension", "opinion", "debate")
            for section, group, count in zip(sections, reading["groups"], (10, 10, 8)):
                key = f"texto-{number}-{section}-basico"
                self.assertEqual(topics[key]["group"], group)
                self.assertEqual(len(group["questions"]), count)
                self.assertEqual(topics[key]["opening"], group["questions"][0])

    def test_correction_and_content_retry_keep_the_same_question(self):
        key = "texto-4-comprension-basico"
        payload = chat(key)
        question = public_scenarios()[key]["opening"]
        original = "Los jóvenes dudó por la inteligencia artificial."
        corrected = "Los jóvenes dudan por la inteligencia artificial."
        correction, _ = turn(payload, original, "correct", "Usa el presente en plural.", corrected)
        self.assertIn(corrected, correction["reply"])
        for unchanged in ("¡LOS JÓVENES DUDÓ POR LA INTELIGENCIA ARTIFICIAL!", "Vale."):
            retry, request = turn(payload, unchanged, "next", "Bien.")
            self.assertEqual(retry, correction)
            request.assert_not_called()
        clarify, request = turn(payload, corrected, "clarify", "Explica también qué pueden hacer las máquinas.")
        self.assertIn(question, request.call_args.args[1])
        self.assertIn("correcta según el texto", request.call_args.args[1])
        self.assertEqual(clarify["action"], "clarify")
        next_turn, request = turn(payload, "Dudan porque las máquinas hacen tareas complejas.", "next", "Exacto.")
        self.assertIn(question, request.call_args.args[1])
        self.assertEqual(next_turn["reply"].split("\n\n")[-1], public_scenarios()[key]["group"]["questions"][1])

    def test_basic_opinion_finishes_and_extended_opinion_allows_a_fresh_question(self):
        for mode in ("basico", "ampliado"):
            key = f"texto-3-opinion-{mode}"
            payload = chat(key)
            for question in public_scenarios()[key]["group"]["questions"][1:]:
                result, request = turn(payload, "Me parece útil porque me ayuda a comunicarme.", "next", "Bien explicado.")
                self.assertTrue(result["reply"].endswith(question))
                self.assertIn("incluso si discrepa", request.call_args.args[1])
            if mode == "basico":
                result, _ = turn(payload, "Cambiaría el diseño.", "finish", "Gracias por tu respuesta.")
                self.assertTrue(result["complete"])
            else:
                result, _ = turn(payload, "Cambiaría el diseño.", "extend", "¿Cómo diseñarías el botón para cerrar la aplicación?")
                self.assertFalse(result["complete"])
                self.assertIn("botón", result["reply"])

    def test_basic_mode_rejects_an_extra_question_and_tampered_progress(self):
        key = "texto-3-opinion-basico"
        payload = chat(key)
        with self.assertRaises(teacher.chatgpt.AuthError):
            turn(payload, "Dos horas al día.", "next", "¿Y qué opinas de la televisión?")
        payload["messages"].append({"role": "assistant", "content": "¿Otra pregunta?", "action": "next"})
        with self.assertRaises(teacher.InputError):
            teacher.conversation(payload)

    def test_debate_moves_on_after_at_most_two_answers(self):
        for mode in ("basico", "ampliado"):
            key = f"texto-3-debate-{mode}"
            payload = chat(key)
            questions = public_scenarios()[key]["group"]["questions"]
            advanced, request = turn(payload, "Mejora mi vida porque puedo hablar con mi familia.", "next", "Buen ejemplo.")
            self.assertTrue(advanced["reply"].endswith(questions[1]))
            self.assertIn("80–90 %", request.call_args.args[1])
            for question in questions[2:]:
                feedback, _ = turn(payload, "Ayer voy.", "correct", "Usa el pasado.", "Ayer fui.")
                self.assertEqual(feedback["action"], "correct")
                advanced, request = turn(payload, "Ayer voy.", "correct", "Usa el pasado.", "Ayer fui.")
                self.assertTrue(advanced["reply"].endswith(question))
                request.assert_not_called()
            turn(payload, "No sé.", "clarify", "Intenta explicar cómo ha cambiado la presión.")
            closing, request = turn(payload, "No sé.", "continue", "Algo más.")
            self.assertEqual(closing["action"], "closing")
            self.assertFalse(closing["complete"])
            self.assertEqual(request.call_args.args[3]["schema"]["properties"]["action"]["enum"], ["propose"])
            proposed, _ = turn(payload, "Podemos hacer pausas.", "propose", "Podemos hacer pausas para reducir la presión.")
            self.assertEqual(proposed["action"], "propose")
            self.assertFalse(proposed["complete"])

    def test_debate_requires_acceptance_of_the_current_proposal(self):
        key = "texto-3-debate-basico"
        payload = chat(key)
        questions = public_scenarios()[key]["group"]["questions"]
        for question in questions[1:]:
            exchange, _ = turn(payload, "A veces nos ayuda.", "continue",
                               "Yo creo que también nos distrae. Piensa en un ejemplo.")
            self.assertFalse(exchange["complete"])
            advanced, _ = turn(payload, "Estoy de acuerdo si la usamos demasiado.", "next", "Entiendo tu punto.")
            self.assertTrue(advanced["reply"].endswith(question))
        with self.assertRaises(teacher.chatgpt.AuthError):
            turn({**payload, "messages": payload["messages"].copy()}, "Sí.", "agree", "De acuerdo.")
        turn(payload, "Los jóvenes tienen mucha presión.", "continue", "Creo que ahora también hay más opciones.")
        proposed, request = turn(payload, "Es verdad, pero a veces es difícil desconectar.", "propose",
                           "Podemos usar la tecnología con límites razonables.")
        self.assertEqual(request.call_args.args[3]["schema"]["properties"]["action"]["enum"], ["propose"])
        self.assertFalse(proposed["complete"])
        objection = "Estoy de acuerdo con una parte, pero prefiero limitar las notificaciones."
        proposal = "Podemos silenciar notificaciones durante el estudio."
        revised, request = turn({**payload, "messages": payload["messages"].copy()}, objection, "propose",
                                proposal + " ¿Te parece bien?")
        self.assertEqual(revised["reply"], proposal + "\n\n" + teacher.PROPOSAL_INVITATION)
        self.assertFalse(revised["complete"])
        request.assert_called_once()

        payload["messages"].append({"role": "user", "content": objection})
        with patch.object(teacher, "request_text", side_effect=[
            '{"action": "propose",',
            json.dumps({"action": "propose", "text": proposal, "corrected": ""}),
        ]) as request:
            revised = teacher.reply(payload, teacher.conversation(payload), "model", "")
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0].args[2], request.call_args_list[1].args[2])
        self.assertEqual(json.loads(request.call_args.args[2][0]["content"])[-1]["content"], objection)
        self.assertEqual(revised["reply"], proposal + "\n\n" + teacher.PROPOSAL_INVITATION)
        self.assertFalse(revised["complete"])
        payload["messages"].append({"role": "assistant", "content": revised["reply"], "action": revised["action"]})
        turn(payload, "Sí, me parece bien si silenciamos las notificacione.", "correct",
             "Usa el plural completo.", "Me parece bien si silenciamos las notificaciones.")
        agreed, request = turn(payload, "Me parece bien si silenciamos las notificaciones.", "agree", "De acuerdo.")
        self.assertIn("silenciar notificaciones durante el estudio", request.call_args.args[1])
        self.assertTrue(agreed["complete"])
        self.assertIn("silenciar notificaciones durante el estudio", agreed["reply"])

    def test_evaluation_uses_six_criteria_and_validated_evidence(self):
        evidence = "Creo que es importante porque ayuda a aprender."
        data = {key: {"score": 4, "reason": "Begründete Antwort.", "evidence": evidence} for key in RUBRIC}
        result = validate_evaluation(data, [evidence], True)
        self.assertEqual((result["total"], result["maximum"]), (24, 24))
        self.assertEqual(len(result["criteria"]), 6)
        self.assertEqual(result["criteria"][0]["descriptor"], "Excelente")
        self.assertEqual(validate_evaluation(data, [evidence], False)["maximum"], 20)
        for bad in (-1, 5, True, 2.5, "3"):
            with self.subTest(bad=bad):
                data["gramatica"]["score"] = bad
                with self.assertRaises(ValueError):
                    validate_evaluation(data, [evidence], True)
        data["gramatica"]["score"] = 3
        with self.assertRaises(ValueError):
            validate_evaluation(data, ["Una frase distinta."], True)
        for item in data.values():
            item.update(score=None, evidence="", reason="Noch keine ausreichenden Belege.")
        result = validate_evaluation(data, [evidence], True)
        self.assertEqual((result["total"], result["maximum"]), (0, 0))

    def test_report_uses_reading_rubric_and_does_not_penalize_unasked_questions(self):
        key = "texto-4-comprension-basico"
        topic = public_scenarios()[key]
        messages = chat(key)["messages"] + [{"role": "user", "content": "Los jóvenes tienen dudas."}]
        evidence = messages[1]["content"]
        data = {field: "Eine konkrete Rückmeldung." for field in teacher.REPORT_FIELDS}
        data.update(corrections=[], evaluation={
            criterion: {"score": None, "reason": "Noch nicht bewertbar.", "evidence": ""}
            for criterion in RUBRIC})
        data["evaluation"]["comprension"].update(score=3, evidence=evidence)
        with patch.object(teacher, "request_text", return_value=json.dumps(data)) as request:
            result = teacher.report({"scenario": key}, messages, "model")
        self.assertEqual(result["evaluation"]["total"], 3)
        self.assertEqual(result["evaluation"]["maximum"], 4)
        instructions = request.call_args.args[1]
        self.assertIn(json.dumps(topic["reading"]["body"], ensure_ascii=False), instructions)
        self.assertIn("noch nicht gestellte Fragen sind kein Fehler", instructions)
        self.assertIn("Aussprache", instructions)
        data["evaluation"]["comprension"]["evidence"] = "Erfundener Beleg"
        with patch.object(teacher, "request_text", return_value=json.dumps(data)):
            with self.assertRaises(teacher.chatgpt.AuthError):
                teacher.report({"scenario": key}, messages, "model")


if __name__ == "__main__":
    unittest.main()
