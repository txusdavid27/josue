import json
import tempfile
import unittest
from pathlib import Path

from josue.voice.train import (State, accepted, conversation_sentences, heard_word, load_corpus, looks_foreign, parse_generated,
                               respellings, word_errors)


class TestTrainerLogic(unittest.TestCase):
    def test_word_errors(self):
        self.assertEqual(word_errors("El backend en Yava", "el backend en Yava."), (0.0, []))
        wer, missing = word_errors("despliegue en kubernetes listo", "despliegue en cubo de netes listo")
        self.assertGreater(wer, 0)
        self.assertEqual(missing, ["kubernetes"])

    def test_looks_foreign(self):
        for word in ("Kubernetes", "backend", "Docker", "API", "deploy", "Spotify"):
            self.assertTrue(looks_foreign(word), word)
        for word in ("casa", "señor", "computadora", "a", "2026"):
            self.assertFalse(looks_foreign(word), word)

    def test_respellings(self):
        self.assertIn("a pe i", respellings("API"))
        self.assertIn("eme tres", respellings("M3"))
        self.assertIn("cinco ge", respellings("5G"))
        self.assertIn("Deploi", respellings("deploy"))
        self.assertTrue(all(candidate != "Docker" for candidate in respellings("Docker")))
        self.assertNotIn("10m", respellings("100m"))

    def test_accepted_needs_clear_evidence(self):
        self.assertEqual(accepted({"JWT": 0.25, "jota doble u te": 1.0}, "JWT"), "jota doble u te")
        self.assertIsNone(accepted({"VPN": 0.0, "vpn": 0.5}, "VPN"))        # one lucky hit
        self.assertIsNone(accepted({"ATP": 0.5, "atp": 0.75}, "ATP"))       # gain too small
        self.assertIsNone(accepted({"100m": 0.0, "10m": 1.0}, "100m"))      # changes the number
        self.assertEqual(accepted({"F1": 0.0, "efe uno": 1.0}, "F1"), "efe uno")

    def test_heard_word(self):
        self.assertTrue(heard_word("Kubernetes", "Le dije kubernetes, señor."))
        self.assertTrue(heard_word("backend", "Le dije back end, señor"))
        self.assertFalse(heard_word("Kubernetes", "Le dije cuba, señor"))

    def test_parse_generated(self):
        text = ('1. El deploy salió bien a las 9:00.\n2) ¡Qué chévere!\n- Revisé el PR en GitHub ayer.\nok\n'
                '3. **"Usuarios activos en Facebook: 2.5 millones"**')
        self.assertEqual(parse_generated(text), ["El deploy salió bien a las 9:00.", "Revisé el PR en GitHub ayer.",
                                                 "Usuarios activos en Facebook: 2.5 millones"])

    def test_corpus_is_loaded(self):
        corpus = load_corpus()
        self.assertGreater(len(corpus), 50)
        self.assertFalse(any(line.startswith("#") for line in corpus))

    def test_state_selects_repeated_foreign_failures(self):
        with tempfile.TemporaryDirectory() as folder:
            state = State(Path(folder) / "estado.json")
            for _ in range(3):
                state.count(["el", "deploy", "salio"], ["deploy"])
            state.count(["casa"], ["casa"])
            state.count(["casa"], ["casa"])
            forms = {"deploy": "deploy", "casa": "casa"}
            self.assertEqual(state.words_to_study(forms), ["deploy"])
            self.assertEqual(state.words_to_study(forms, min_fails=4), [])
            state.data["tried"]["deploy"] = {"deploy": 0.0}
            self.assertEqual(state.words_to_study(forms), [])
            state.remember_forms("El deploy de Kubernetes")
            self.assertEqual(state.data["forms"]["kubernetes"], "Kubernetes")
            state.save()
            self.assertIn("deploy", json.loads((Path(folder) / "estado.json").read_text())["fails"])


    def test_conversation_sentences_are_formal_and_ranked(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as folder:
            journal = Path(folder) / "memory.sqlite3"
            with sqlite3.connect(journal) as db:
                db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, detail TEXT)")
                rows = ["source=mlx; user=x; response=Lo siento, no puedo ayudarte con eso.",
                        "source=mlx; user=y; response=Lo siento, no puedo ayudarte con eso. ¿Algo más?",
                        "source=clock; user=hora; response=Son las tres.",
                        "source=mlx; user=z; response=Hola."]
                db.executemany("INSERT INTO events (ts, kind, detail) VALUES ('t', 'voice', ?)",
                               [(row,) for row in rows])
            sentences = conversation_sentences(str(journal))
            self.assertEqual(sentences[0], "Lo siento, no puedo ayudarle con eso.")
            self.assertIn("¿Algo más?", sentences)
            self.assertNotIn("Son las tres.", sentences)
        self.assertEqual(conversation_sentences("/no/existe.sqlite3"), [])


if __name__ == "__main__":
    unittest.main()
