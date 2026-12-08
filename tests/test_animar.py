import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import animar


class DurationGateTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name)
        self.args = SimpleNamespace(demo=False, output=folder, voices=folder / "voces",
                                    history=folder / "historial.json")
        self.episode = json.loads(animar.DEMO.read_text(encoding="utf-8"))

    def audio(self, duration):
        return SimpleNamespace(duration=duration, cues=self.episode["escenas"])

    def test_short_audio_revises_the_same_story_with_measured_seconds(self):
        report = {"intentos_duracion": []}
        with (
            patch("animar.Gemini") as client,
            patch("animar.PiperSynthesizer") as piper,
            patch("animar.validate_timeline"),
            patch("animar.synthesize", side_effect=[self.audio(65.25), self.audio(119.5)]) as synth,
        ):
            client.return_value.generate.return_value = self.episode
            client.return_value.revise.return_value = self.episode
            episode, record, timeline = animar.prepare_audio(self.args, report)
            client.return_value.revise.assert_called_once_with(animar.validate_episode(self.episode), 65.25, [])
            self.assertTrue(all(call.kwargs["synthesizer"] is piper.return_value for call in synth.call_args_list))
        self.assertEqual(timeline.duration, 119.5)
        self.assertEqual([attempt["segundos"] for attempt in report["intentos_duracion"]], [65.25, 119.5])
        self.assertEqual(episode["titulo"], record["titulo"])

    def test_out_of_range_never_reaches_render_or_keeps_a_previous_approval(self):
        (self.args.output / "entrada_historial.json").write_text("{}")
        (self.args.output / "control_calidad.json").write_text('{"aprobado": true}')
        with (
            patch("animar.herramientas"),
            patch("animar.Gemini") as client,
            patch("animar.PiperSynthesizer"),
            patch("animar.validate_timeline"),
            patch("animar.synthesize", side_effect=[self.audio(172.2), self.audio(161.1), self.audio(151.2)]),
            patch("animar.render_video") as renderer,
        ):
            client.return_value.generate.return_value = self.episode
            client.return_value.revise.return_value = self.episode
            with self.assertRaisesRegex(ValueError, "90 y 150"):
                animar.run(self.args)
            renderer.assert_not_called()
            self.assertEqual(client.return_value.revise.call_count, 2)
        self.assertFalse((self.args.output / "entrada_historial.json").exists())
        report = json.loads((self.args.output / "control_calidad.json").read_text())
        self.assertFalse(report["aprobado"])
        self.assertEqual(report["fase"], "guion_y_audio")
        self.assertEqual(len(report["intentos_duracion"]), 3)


if __name__ == "__main__":
    unittest.main()
