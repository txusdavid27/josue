import io
import json
import unittest
from datetime import datetime

from josue.voice.brain import Brain, ensure_loopback, parse_ollama_ndjson, parse_openai_sse
from josue.voice.clock import clock_answer, number_words, prompt_context, spoken_time
from josue.voice.persona import EXAMPLES, OPENERS, is_opener, system_prompt, to_usted
from josue.voice.schedule import SpeedEstimate, fragments_before_start, pause_after, shorten_pauses
from josue.voice.text import Pronouncer, SentenceSplitter, clean_for_tts, normalize_numbers, split_long
from josue.voice.wake import EnergyVAD, WakeWord

NOW = datetime(2026, 10, 28, 15, 50)


class TestClock(unittest.TestCase):
    def test_number_words(self):
        self.assertEqual(number_words(2026), "dos mil veintiséis")
        self.assertEqual(number_words(21000), "veintiún mil")
        self.assertEqual(number_words(31000), "treinta y un mil")
        self.assertEqual(number_words(100), "cien")
        self.assertEqual(number_words(1_000_000), "un millón")
        self.assertEqual(number_words(-3), "menos tres")

    def test_spoken_time(self):
        self.assertEqual(spoken_time(datetime(2026, 1, 1, 13, 15)), "Es la una y cuarto de la tarde")
        self.assertEqual(spoken_time(datetime(2026, 1, 1, 0, 0)), "Son las doce en punto de la madrugada")
        self.assertEqual(spoken_time(datetime(2026, 1, 1, 21, 30)), "Son las nueve y media de la noche")

    def test_clock_answers_only_plain_questions(self):
        self.assertEqual(clock_answer("¿Qué hora es?", NOW), "Son las tres y cincuenta de la tarde.")
        self.assertEqual(clock_answer("Tony, ¿qué hora es por favor?", NOW),
                         "Son las tres y cincuenta de la tarde.")
        self.assertIn("veintiocho de octubre de dos mil veintiséis", clock_answer("¿Qué día es hoy?", NOW))
        self.assertIsNone(clock_answer("¿A qué hora es mi reunión?", NOW))
        self.assertIsNone(clock_answer("¿Qué hora es en Japón?", NOW))
        self.assertIsNone(clock_answer("Explícame qué es null en Java", NOW))

    def test_system_prompt_has_real_date_and_offline_rule(self):
        prompt = system_prompt(NOW)
        self.assertIn(prompt_context(NOW), prompt)
        self.assertIn("2026", prompt)
        self.assertIn("sin internet", prompt)
        self.assertIn("TONY", prompt)
        self.assertIn("masculino", prompt)
        self.assertIn("de usted", prompt)
        self.assertIn("nunca finjas", prompt)

    def test_is_opener(self):
        self.assertTrue(is_opener(OPENERS[0]))
        self.assertTrue(is_opener("entendido, señor"))
        self.assertFalse(is_opener("Entendido, señor, son las tres."))


class TestWake(unittest.TestCase):
    def test_split(self):
        wake = WakeWord()
        self.assertEqual(wake.split("Oye Tony, ¿qué hora es?"), (True, "qué hora es?"))
        self.assertEqual(wake.split("¡Toni!"), (True, ""))
        self.assertEqual(wake.split("Tonny, cuéntame algo."), (True, "cuéntame algo."))
        self.assertEqual(wake.split("tony tony apágate"), (True, "apágate"))
        self.assertEqual(wake.split("Hablaba con mi hermano Antonio"), (False, ""))
        self.assertEqual(wake.split(""), (False, ""))

    def test_strip(self):
        self.assertEqual(WakeWord().strip("Gracias, Tony."), "Gracias")
        self.assertEqual(WakeWord().strip("¿Y mañana, Tony?"), "¿Y mañana")
        self.assertEqual(WakeWord().strip("Tony, apágate"), "apágate")


class TestVAD(unittest.TestCase):
    def feed(self, vad, levels):
        results = []
        for index, level in enumerate(levels):
            out = vad.feed(index, level)
            if out is not None:
                results.append(out)
        return results

    def test_detects_one_utterance_with_preroll(self):
        vad = EnergyVAD(frame_s=0.03, end_silence_s=0.3, preroll_s=0.09)
        vad.calibrate([0.001] * 20)
        levels = [0.001] * 10 + [0.1] * 20 + [0.001] * 15
        results = self.feed(vad, levels)
        self.assertEqual(len(results), 1)
        self.assertLessEqual(results[0][0], 10)      # pre-roll keeps the word onset
        self.assertFalse(vad.in_speech)

    def test_ignores_clicks_and_noise(self):
        vad = EnergyVAD(frame_s=0.03, end_silence_s=0.3)
        vad.calibrate([0.002] * 20)
        self.assertEqual(self.feed(vad, [0.002] * 30 + [0.2, 0.002] * 10), [])

    def test_to_usted(self):
        self.assertEqual(to_usted("¿En qué quieres que te hable? Puedo ayudarte con tu código."),
                         "¿En qué quiere que le hable? Puedo ayudarle con su código.")
        self.assertEqual(to_usted("Tú puedes. Se dice jota doble u te."),
                         "Usted puede. Se dice jota doble u te.")
        self.assertEqual(to_usted("Tutorial de estructuras"), "Tutorial de estructuras")

    def test_comma_boundary_barely_pauses(self):
        self.assertLess(pause_after("Primero revise el registro,"), pause_after("Listo."))

    def test_long_silences_inside_a_fragment_are_capped(self):
        import numpy as np
        tone = np.full(2400, 0.5, dtype=np.float32)            # 0.1 s of sound
        audio = np.concatenate([tone, np.zeros(12000, np.float32), tone])  # 0.5 s silence
        shortened = shorten_pauses(audio, 24000, max_pause_s=0.12)
        self.assertAlmostEqual(len(shortened) / 24000, 0.32, places=2)
        self.assertEqual(len(shorten_pauses(tone, 24000)), len(tone))

    def test_short_pause_does_not_split(self):
        vad = EnergyVAD(frame_s=0.03, end_silence_s=0.6)
        vad.calibrate([0.001] * 20)
        levels = [0.1] * 15 + [0.001] * 10 + [0.1] * 15 + [0.001] * 25
        self.assertEqual(len(self.feed(vad, levels)), 1)

    def test_calibration_ignores_speech_during_measurement(self):
        vad = EnergyVAD()
        vad.calibrate([0.002] * 30 + [0.2] * 20)
        self.assertLess(vad.threshold, 0.01)
        vad.calibrate([0.5] * 50)
        self.assertLessEqual(vad.threshold, 0.06)

    def test_max_length_cuts(self):
        vad = EnergyVAD(frame_s=0.03, max_utterance_s=0.9)
        vad.calibrate([0.001] * 20)
        self.assertGreaterEqual(len(self.feed(vad, [0.1] * 100)), 2)


class TestText(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(normalize_numbers("a las 14:30"), "a las catorce y media")
        self.assertEqual(normalize_numbers("85%"), "ochenta y cinco por ciento")
        self.assertEqual(normalize_numbers("$1,500"), "mil quinientos dólares")
        self.assertEqual(normalize_numbers("3.5"), "tres coma cinco")

    def test_pronouncer_and_cleanup(self):
        spoken = clean_for_tts(Pronouncer("/nonexistent/dir/p.json").apply("**Soy TONY**, uso Java 🚀 永"))
        self.assertEqual(spoken, "Soy Toni, uso Yava")

    def test_symbols_and_abbreviations(self):
        p = Pronouncer("/nonexistent/dir/p.json")
        cases = {
            "Escríbame a jesus.t@ejemplo.com": "Escríbame a jesus punto t arroba ejemplo punto com",
            "Visite www.google.com hoy": "Visite Gúgol punto com hoy",
            "Nació el 28/10/2026": "Nació el veintiocho de octubre de dos mil veintiséis",
            "Llego a las 5pm": "Llego a las cinco de la tarde",
            "Quedó en 1º lugar y ella 2ª": "Quedó en primero lugar y ella segunda",
            "En el siglo XIX": "En el siglo diecinueve",
            "Vamos a 120 km/h": "Vamos a ciento veinte kilómetros por hora",
            "p. ej. Java vs. Python": "por ejemplo Yava versus Páiton",
            "Viajó a EE. UU. con el Dr. Pérez": "Viajó a Estados Unidos con el doctor Pérez",
            "Usa #python y R&D": "Usa hashtag Páiton y R y D",
            "De 3-5 días, 2x3 y -4 grados": "De tres a cinco días, dos por tres y menos cuatro grados",
        }
        for written, spoken in cases.items():
            self.assertEqual(clean_for_tts(p.apply(written)), spoken, written)

    def test_list_numbering_is_not_read(self):
        self.assertEqual(clean_for_tts("Pasos:\n1. **Datos**: reúnalos.\n2) Entrene."),
                         "Pasos: Datos: reúnalos. Entrene.")

    def test_code_is_not_read_aloud(self):
        self.assertEqual(clean_for_tts("Mira: ```x = None``` listo"), "Mira: listo")

    def test_splitter_streaming(self):
        splitter = SentenceSplitter()
        out = []
        for token in ["Entendido, ", "señor. Todo ", "listo! ¿Algo ", "más?"]:
            out += list(splitter.feed(token))
        out += list(splitter.flush())
        self.assertEqual(out, ["Entendido, señor.", "Todo listo!", "¿Algo más?"])

    def test_split_long(self):
        parts = split_long(("palabra, " * 40).strip(), 100)
        self.assertTrue(all(len(p) <= 100 for p in parts))

    def test_split_long_never_cuts_words_or_leaves_tiny_tails(self):
        text = ("Número de páginas web en el mundo en dos mil veintitrés cuarenta y cinco "
                "millones aproximadamente")
        parts = split_long(text, 80)
        self.assertEqual(" ".join(parts), text)
        self.assertTrue(all(len(p) >= 15 for p in parts), parts)
        self.assertFalse(any(p.split()[-1] in ("de", "en", "y", "el") for p in parts[:-1]), parts)


class TestSchedule(unittest.TestCase):
    def test_fast_synthesis_starts_after_first_fragment(self):
        self.assertEqual(fragments_before_start([(40, False), (40, False), (40, False)],
                                                SpeedEstimate(rtf=0.5, chars_per_second=14)), 1)

    def test_long_fragment_after_short_one_waits(self):
        speed = SpeedEstimate(rtf=0.9, chars_per_second=14)
        self.assertGreater(fragments_before_start([(33, False), (33, False), (80, False)], speed), 1)

    def test_cached_fragments_need_no_wait(self):
        speed = SpeedEstimate(rtf=1.5, chars_per_second=14)
        self.assertEqual(fragments_before_start([(30, False), (80, True), (80, True)], speed), 1)

    def test_slow_machine_waits_for_everything(self):
        self.assertEqual(fragments_before_start([(40, False)] * 4, SpeedEstimate(rtf=3.0)), 4)

    def test_speed_learns_rate(self):
        speed = SpeedEstimate(rtf=1.0, chars_per_second=14)
        speed.update(synth_s=4.0, audio_s=5.0, chars=100)
        self.assertLess(speed.rtf, 1.0)
        self.assertGreater(speed.chars_per_second, 14)


class TestBrain(unittest.TestCase):
    def test_loopback_only(self):
        self.assertEqual(ensure_loopback("http://127.0.0.1:8765/"), "http://127.0.0.1:8765")
        with self.assertRaises(ValueError):
            ensure_loopback("https://api.example.com")
        with self.assertRaises(ValueError):
            Brain("mlx", url="http://192.168.1.10:8765")

    def test_parse_openai_sse(self):
        lines = [b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n',
                 b'data: {"choices":[{"delta":{"content":"Hola"}}]}\n', b"\n",
                 b'data: {"choices":[{"delta":{"content":", se\xc3\xb1or."}}]}\n',
                 b"data: [DONE]\n", b'data: {"choices":[{"delta":{"content":"extra"}}]}\n']
        self.assertEqual("".join(parse_openai_sse(lines)), "Hola, señor.")

    def test_parse_ollama(self):
        lines = [json.dumps({"message": {"content": "Hola"}, "done": False}).encode(),
                 json.dumps({"message": {"content": "!"}, "done": True}).encode()]
        self.assertEqual("".join(parse_ollama_ndjson(lines)), "Hola!")

    def test_history_is_bounded_and_resettable(self):
        brain = Brain("mlx", history_turns=2)
        for i in range(5):
            brain.remember(f"q{i}", f"a{i}")
        messages = brain.messages("nueva", NOW)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual([m["content"] for m in messages[-5:]], ["q3", "a3", "q4", "a4", "nueva"])
        self.assertEqual(len(messages), 1 + 2 * len(EXAMPLES) + 5)
        brain.reset()
        self.assertEqual(len(brain.messages("x", NOW)), 2 + 2 * len(EXAMPLES))
        self.assertEqual(len(Brain("mlx", examples=False).messages("x", NOW)), 2)

    def test_stream_records_answer(self):
        brain = Brain("mlx")

        class FakeResponse(io.BytesIO):
            pass

        payload = b'data: {"choices":[{"delta":{"content":"Son las tres."}}]}\ndata: [DONE]\n'
        brain._request = lambda messages, max_tokens: FakeResponse(payload)
        self.assertEqual("".join(brain.stream("hora", NOW)), "Son las tres.")
        self.assertEqual(brain.history[-1], {"role": "assistant", "content": "Son las tres."})


if __name__ == "__main__":
    unittest.main()
