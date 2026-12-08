from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave

import numpy as np

from audio import DialogueClip, FPS, PhonemeSpan, SAMPLE_RATE, VOICES, _prepare_clip, synthesize, validate_timeline
from generar import PERSONAJES


class AudioTimelineTest(unittest.TestCase):
    def setUp(self):
        frames = np.ones(8, dtype=np.int16) * 4000
        frames[4:6] = 0
        boundaries = np.arange(len(frames) + 1) * SAMPLE_RATE // FPS
        self.samples = np.repeat(frames, np.diff(boundaries)).astype("<i2")
        self.clip = DialogueClip(self.samples, (
            PhonemeSpan(0, boundaries[2], "a"),
            PhonemeSpan(boundaries[2], boundaries[4], "m"),
            PhonemeSpan(boundaries[4], boundaries[6], "o"),
            PhonemeSpan(boundaries[6], boundaries[8], "o"),
        ))
        episode = {"escenas": [
            {"personaje": "Manolo", "lugar": "oficina", "texto": "Dame el móvil."},
            {"personaje": "Jefe", "lugar": "cafe", "texto": "Va todo por correo."},
        ]}
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.timeline = synthesize(episode, self.directory, self.directory, synthesizer=lambda _: self.clip)

    def test_alignment_is_based_on_final_audio_samples(self):
        first, second = self.timeline.cues
        self.assertEqual(first.visemes[:8], (
            "abierta", "abierta", "cerrada", "cerrada", "cerrada", "cerrada", "redonda", "redonda",
        ))
        self.assertEqual(first.mouth[2:6], (0.0, 0.0, 0.0, 0.0))
        self.assertFalse(any(first.mouth[8:]))
        self.assertEqual(first.end_sample, second.start_sample)
        self.assertEqual(first.end_frame, second.start_frame)
        self.assertEqual(self.timeline.total_frames, second.end_frame)
        self.assertEqual(second.end_sample / SAMPLE_RATE, self.timeline.duration)
        with wave.open(str(self.timeline.audio_path), "rb") as wav:
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        np.testing.assert_array_equal(samples[second.start_sample:second.speech_end_sample], self.samples)
        self.assertFalse(samples[first.speech_end_sample:first.end_sample].any())
        self.assertEqual(self.timeline.diagnostics()["cobertura_fonemas"], 1.0)

    def test_audits_mouth_against_wav_and_detects_invalid_opening(self):
        first, second = self.timeline.cues
        first = replace(first, mouth=(*first.mouth[:4], 0.1, *first.mouth[5:]),
                        visemes=(*first.visemes[:4], "redonda", *first.visemes[5:]))
        mutated = replace(self.timeline, cues=(first, second))
        with self.assertRaisesRegex(ValueError, "abierta durante silencio"):
            validate_timeline(mutated)

    def test_audits_truncated_pcm(self):
        with self.timeline.audio_path.open("r+b") as file:
            file.truncate(file.seek(0, 2) - 2)
        with self.assertRaisesRegex(ValueError, "truncada"):
            validate_timeline(self.timeline)

    def test_pcm_fallback_uses_waveform_with_missing_phonemes(self):
        scene = self.timeline.cues[0].scene
        timeline = synthesize({"escenas": [scene]}, self.directory, self.directory,
                              synthesizer=lambda _: DialogueClip(self.samples))
        cue = timeline.cues[0]
        self.assertEqual(cue.visemes[:8], (
            "neutra", "neutra", "neutra", "neutra", "cerrada", "cerrada", "neutra", "neutra",
        ))
        self.assertEqual(timeline.diagnostics()["cobertura_fonemas"], 0)

    def test_piper_resampling_keeps_phoneme_boundaries_on_the_master(self):
        rate = 16000
        chunk = SimpleNamespace(
            sample_rate=rate,
            sample_channels=1,
            audio_float_array=np.ones(1200, dtype=np.float32) * 0.1,
            phoneme_alignments=[
                SimpleNamespace(phoneme="e", num_samples=400),
                SimpleNamespace(phoneme="o", num_samples=800),
            ],
        )
        clip = _prepare_clip([chunk])
        split = round(400 * SAMPLE_RATE / rate)
        total = round(1200 * SAMPLE_RATE / rate)
        self.assertEqual(len(clip.samples), total)
        self.assertEqual(clip.phonemes, (PhonemeSpan(0, split, "e"), PhonemeSpan(split, total, "o")))

    def test_every_writer_character_has_a_distinct_fixed_voice(self):
        self.assertEqual(set(VOICES), set(PERSONAJES))
        self.assertEqual(len({(model, speaker) for model, speaker, _ in VOICES.values()}), len(PERSONAJES))
