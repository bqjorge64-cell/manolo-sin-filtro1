"""Voces ibéricas de Piper y sincronización labial a partir del PCM final."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

import numpy as np


FPS = 24
SAMPLE_RATE = 22050  # Frecuencia del máster y de los modelos principales.
SILENCE_RMS = 0.005  # Aproximadamente -46 dBFS.
VOICES = {
    "Manolo": ("es_ES-davefx-medium", None, 1.04),
    "Jefe": ("es_ES-sharvard-medium", 0, 1.00),
    "Laura": ("es_ES-sharvard-medium", 1, 0.98),
    # Los dos modelos MLS generan fonemas demasiado largos con su valor nominal de 1.
    "RRHH": ("es_ES-mls_10246-low", None, 0.62),
    "Becario": ("es_ES-mls_9972-low", None, 0.54),
    "Cliente": ("es_ES-carlfm-x_low", None, 1.00),
}
EMOTION_TEMPO = {
    "enfadado": 0.96,
    "sorprendido": 0.97,
    "ironico": 1.03,
    "cansado": 1.05,
}
MODEL_DURATION_NOISE = {"es_ES-mls_10246-low": 0.15, "es_ES-mls_9972-low": 0.15}


@dataclass(frozen=True)
class PhonemeSpan:
    start: int
    end: int
    phoneme: str


@dataclass(frozen=True)
class DialogueClip:
    samples: np.ndarray
    phonemes: tuple[PhonemeSpan, ...] = ()


@dataclass(frozen=True)
class Cue:
    scene: dict
    start_frame: int
    speech_end_frame: int
    end_frame: int
    start_sample: int
    speech_end_sample: int
    end_sample: int
    mouth: tuple[float, ...]
    visemes: tuple[str, ...]
    aligned_samples: int


@dataclass(frozen=True)
class Timeline:
    cues: tuple[Cue, ...]
    duration: float
    audio_path: Path
    total_frames: int

    def diagnostics(self) -> dict:
        aligned = sum(cue.aligned_samples for cue in self.cues)
        delivered = sum(cue.speech_end_sample - cue.start_sample for cue in self.cues)
        used_voices = {cue.scene["personaje"] for cue in self.cues}
        return {
            "frecuencia_hz": SAMPLE_RATE,
            "muestras_pcm": self.cues[-1].end_sample,
            "duracion_dialogo_con_pausas_de_frase_s": round(delivered / SAMPLE_RATE, 4),
            "segundos_pausas_entre_turnos": round(self.duration - delivered / SAMPLE_RATE, 4),
            "alineacion": "Piper por fonemas y control de energia PCM" if aligned else "Energia PCM",
            "muestras_con_fonema": aligned,
            "cobertura_fonemas": round(aligned / delivered, 4),
            "umbral_silencio_rms": SILENCE_RMS,
            "voces": {
                name: {"modelo": model, "speaker_id": speaker}
                for name, (model, speaker, _) in VOICES.items() if name in used_voices
            },
            "turnos": [
                {
                    "personaje": cue.scene["personaje"],
                    "inicio_muestra": cue.start_sample,
                    "fin_voz_muestra": cue.speech_end_sample,
                    "fin_turno_muestra": cue.end_sample,
                    "fotogramas_boca_abierta": sum(value > 0 for value in cue.mouth),
                    "visemas": sorted(set(cue.visemes)),
                }
                for cue in self.cues
            ],
        }


class PiperSynthesizer:
    """Reutiliza sesiones ONNX y tomas idénticas durante la revisión del guion."""

    def __init__(self, voice_dir: Path):
        self.voice_dir = Path(voice_dir)
        self.models = {}
        self.cache: dict[tuple[str, float, str], DialogueClip] = {}

    def __call__(self, scene: dict) -> DialogueClip:
        from piper_tts import PiperVoice, SynthesisConfig

        character = scene["personaje"]
        model_name, speaker, length = VOICES[character]
        length *= EMOTION_TEMPO.get(scene.get("emocion"), 1.0)
        text = scene["texto"]
        key = (character, length, text)
        if key in self.cache:
            return self.cache[key]

        if model_name not in self.models:
            path = self.voice_dir / f"{model_name}.onnx"
            if not path.is_file() or not path.with_suffix(".onnx.json").is_file():
                raise FileNotFoundError(f"Faltan los archivos de la voz Piper {model_name} en {self.voice_dir}")
            self.models[model_name] = PiperVoice.load(path, include_alignments=True)

        model = self.models[model_name]
        settings = SynthesisConfig(
            speaker_id=speaker,
            length_scale=length,
            noise_w_scale=MODEL_DURATION_NOISE.get(model_name),
            normalize_audio=False,
        )
        chunks = model.synthesize(text, settings, include_alignments=True)
        clip = _prepare_clip(chunks)
        self.cache[key] = clip
        return clip


def _rms(samples: np.ndarray) -> float:
    # float avoids integer overflow when validating PCM signed samples.
    float_samples = samples.astype(np.float32, copy=False)
    return math.sqrt(float(np.mean(float_samples * float_samples))) if len(samples) else 0.0


def _trim_edges(samples: np.ndarray, sample_rate: int) -> tuple[int, int]:
    step = sample_rate // 100
    levels = [_rms(samples[start : start + step]) for start in range(0, len(samples), step)]
    if not levels:
        return 0, 0
    threshold = max(0.0015, max(levels) * 0.035)
    audible = [index for index, rms in enumerate(levels) if rms >= threshold]
    if not audible:
        return 0, 0
    return max(0, audible[0] - 2) * step, min(len(samples), (audible[-1] + 3) * step)


def _master_index(source_index: int, source_rate: int) -> int:
    return round(source_index * SAMPLE_RATE / source_rate)


def _resample(samples: np.ndarray, source_rate: int) -> np.ndarray:
    if source_rate == SAMPLE_RATE:
        return samples.copy()
    # Linear interpolation keeps the time origin fixed to the Piper alignment.
    count = _master_index(len(samples), source_rate)
    target_points = np.arange(count) * (source_rate / SAMPLE_RATE)
    return np.interp(target_points, np.arange(len(samples)), samples).astype(np.float32)


def _clipped_alignments(chunk, start: int, end: int, offset: int) -> list[PhonemeSpan]:
    phonemes = chunk.phoneme_alignments or []
    if not phonemes or sum(item.num_samples for item in phonemes) != len(chunk.audio_float_array):
        return []
    result = []
    position = 0
    for item in phonemes:
        next_position = position + int(item.num_samples)
        left = _master_index(max(start, position) - start, chunk.sample_rate)
        right = _master_index(min(end, next_position) - start, chunk.sample_rate)
        if left < right:
            result.append(PhonemeSpan(offset + left, offset + right, item.phoneme))
        position = next_position
    return result


def _prepare_clip(chunks) -> DialogueClip:
    pieces, phonemes = [], []
    offset = 0
    pause = np.zeros(round(SAMPLE_RATE * 0.10), dtype=np.float32)
    for chunk in chunks:
        if chunk.sample_channels != 1 or chunk.sample_rate not in (16000, SAMPLE_RATE):
            raise ValueError(f"La voz Piper debe ser mono a 16000 o {SAMPLE_RATE} Hz")
        if not np.isfinite(chunk.audio_float_array).all():
            raise ValueError("La voz Piper contiene muestras no válidas")
        start, end = _trim_edges(chunk.audio_float_array, chunk.sample_rate)
        if start == end:
            raise ValueError("Piper devolvió una frase sin voz audible")
        if pieces:
            pieces.append(pause)
            offset += len(pause)
        samples = _resample(chunk.audio_float_array[start:end], chunk.sample_rate)
        fade = min(round(SAMPLE_RATE * 0.005), len(samples) // 2)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            samples[:fade] *= ramp
            samples[-fade:] *= ramp[::-1]
        phonemes.extend(_clipped_alignments(chunk, start, end, offset))
        pieces.append(samples)
        offset += len(samples)

    if not pieces:
        raise ValueError("Piper no produjo audio para un diálogo")

    samples = np.concatenate(pieces)
    window = SAMPLE_RATE // 50
    levels = [_rms(samples[start : start + window]) for start in range(0, len(samples), window)]
    threshold = max(SILENCE_RMS, max(levels) * 0.12)
    voice_levels = [level for level in levels if level >= threshold]
    if not voice_levels:
        raise ValueError("El diálogo no contiene voz suficiente para normalizar")
    level = _rms(np.asarray(voice_levels))
    gain = min(0.12 / level, 0.85 / float(np.max(np.abs(samples))), 4.0)
    # Normalización fija por toma, sin compresión que cambie el ritmo del habla.
    return DialogueClip(np.rint(samples * gain * 32767).astype("<i2"), tuple(phonemes))


def _viseme(phoneme: str) -> str:
    if phoneme in {"a", "ɐ", "æ", "ɒ", "ɑ"}:
        return "abierta"
    if phoneme in {"o", "ɔ", "u", "w", "ʊ"}:
        return "redonda"
    if phoneme in {"e", "i", "ɛ", "ɪ", "j", "l"}:
        return "estrecha"
    if phoneme in {"f", "v", "s", "z", "θ", "ð", "ʃ"}:
        return "dientes"
    if phoneme in {"b", "m", "p"} or not phoneme.strip("^$_ .,:;?!¡¿…"):
        return "cerrada"
    return "neutra"


def _sample_for_frame(frame: int) -> int:
    return frame * SAMPLE_RATE // FPS


def _frame_at_or_after(sample: int) -> int:
    return (sample * FPS + SAMPLE_RATE - 1) // SAMPLE_RATE


def _pause_samples(scene: dict, next_scene: dict | None) -> int:
    if next_scene is None:
        return round(SAMPLE_RATE * 0.14)
    if scene["lugar"] != next_scene["lugar"]:
        return round(SAMPLE_RATE * 0.28)
    if scene["personaje"] == next_scene["personaje"]:
        return round(SAMPLE_RATE * 0.12)
    return round(SAMPLE_RATE * 0.18)


def _mouth_frames(clip: DialogueClip, start_frame: int, end_frame: int) -> tuple[tuple[float, ...], tuple[str, ...]]:
    aligned_ends = tuple(span.end for span in clip.phonemes)
    first_sample = _sample_for_frame(start_frame)
    mouth, shapes = [], []
    for frame in range(start_frame, end_frame):
        start = _sample_for_frame(frame) - first_sample
        next_start = _sample_for_frame(frame + 1) - first_sample
        end = min(next_start, len(clip.samples))
        segment = clip.samples[start:end]
        rms = _rms(segment) * math.sqrt(len(segment) / (next_start - start)) / 32768
        shape = "cerrada"
        opening = 0.0
        if rms >= SILENCE_RMS:
            center = (start + end) // 2
            phoneme_index = bisect_right(aligned_ends, center)
            if phoneme_index < len(aligned_ends) and center >= clip.phonemes[phoneme_index].start:
                shape = _viseme(clip.phonemes[phoneme_index].phoneme)
            else:
                shape = "neutra"
            if shape != "cerrada":
                opening = min(1.0, math.sqrt((rms - SILENCE_RMS) / 0.16))
        mouth.append(opening)
        shapes.append(shape if opening else "cerrada")
    return tuple(mouth), tuple(shapes)


def synthesize(episode: dict, output_dir: Path, voice_dir: Path, *, synthesizer=None) -> Timeline:
    """Construye una pista PCM secuencial y mide su duración antes del vídeo."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    scenes = episode["escenas"]
    if not scenes:
        raise ValueError("El episodio no tiene diálogos")
    if synthesizer is None:
        synthesizer = PiperSynthesizer(voice_dir)
    cue_list = []
    frame = 0
    audio_path = output_dir / "manolo.wav"

    with TemporaryDirectory(dir=output_dir) as temporary_dir:
        temporary_wav = Path(temporary_dir) / audio_path.name
        with wave.open(str(temporary_wav), "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            for index, scene in enumerate(scenes):
                clip = synthesizer(scene)
                next_scene = scenes[index + 1] if index + 1 < len(scenes) else None
                start = _sample_for_frame(frame)
                speech_end = start + len(clip.samples)
                end_frame = _frame_at_or_after(speech_end + _pause_samples(scene, next_scene))
                end = _sample_for_frame(end_frame)
                mouth, shapes = _mouth_frames(clip, frame, end_frame)
                cue_list.append(Cue(
                    scene, frame, _frame_at_or_after(speech_end), end_frame,
                    start, speech_end, end, mouth, shapes,
                    sum(span.end - span.start for span in clip.phonemes),
                ))
                wav.writeframesraw(clip.samples.astype("<i2", copy=False).tobytes())
                wav.writeframesraw(bytes(2 * (end - speech_end)))
                frame = end_frame
        with wave.open(str(temporary_wav), "rb") as wav:
            duration = wav.getnframes() / wav.getframerate()
        validate_timeline(Timeline(tuple(cue_list), duration, temporary_wav, frame))
        temporary_wav.replace(audio_path)
    return Timeline(tuple(cue_list), duration, audio_path, frame)


def validate_timeline(timeline: Timeline) -> None:
    """Verifica las muestras y ventanas renderizadas, incluidos los silencios."""
    with wave.open(str(timeline.audio_path), "rb") as wav:
        expected = _sample_for_frame(timeline.total_frames)
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) != (SAMPLE_RATE, 1, 2, expected):
            raise ValueError("La pista PCM no coincide con la duración y el formato de la línea temporal")
        samples = np.frombuffer(wav.readframes(expected), dtype="<i2")
    if len(samples) != expected or timeline.duration != expected / SAMPLE_RATE:
        raise ValueError("La pista PCM está truncada o su duración no coincide")
    previous_frame = 0
    for cue in timeline.cues:
        frame_count = cue.end_frame - cue.start_frame
        if (
            cue.start_frame != previous_frame
            or cue.start_sample != _sample_for_frame(cue.start_frame)
            or cue.end_sample != _sample_for_frame(cue.end_frame)
            or cue.speech_end_frame != _frame_at_or_after(cue.speech_end_sample)
            or not cue.start_sample < cue.speech_end_sample < cue.end_sample <= expected
            or len(cue.mouth) != frame_count
            or len(cue.visemes) != frame_count
        ):
            raise ValueError("Hay huecos o solapes entre los turnos de diálogo")
        speech = samples[cue.start_sample : cue.speech_end_sample]
        if np.any(samples[cue.speech_end_sample : cue.end_sample]):
            raise ValueError("Hay audio inesperado en una pausa entre turnos")
        if _rms(speech) / 32768 < SILENCE_RMS:
            raise ValueError("Hay un turno sin voz audible")
        if float(np.max(np.abs(speech.astype(np.float32)))) >= 32767:
            raise ValueError("Hay recorte de picos en la pista de voz")
        for frame, (opening, shape) in enumerate(zip(cue.mouth, cue.visemes), cue.start_frame):
            if not 0 <= opening <= 1 or (opening == 0) != (shape == "cerrada"):
                raise ValueError("El visema y la apertura de la boca no coinciden")
            window = samples[_sample_for_frame(frame) : _sample_for_frame(frame + 1)]
            if opening and _rms(window) / 32768 + 1e-8 < SILENCE_RMS:
                raise ValueError("Hay un fotograma con la boca abierta durante silencio")
        previous_frame = cue.end_frame
    if previous_frame != timeline.total_frames:
        raise ValueError("Los turnos no cubren la línea temporal")
