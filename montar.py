"""Codificación del dibujo fotograma a fotograma y comprobación del MP4."""

import hashlib
import json
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import ImageChops

from audio import FPS
from dibujar import W, H

ARCHIVO_VIDEO = "manolo.mp4"


def herramientas():
    programs = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    missing = [name for name, path in programs.items() if not path]
    if missing:
        raise RuntimeError(f"Instala FFmpeg y ffprobe. Faltan: {', '.join(missing)}")
    return programs


def sha256(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def changed_pixels(first, second):
    difference = ImageChops.difference(first, second).convert("L")
    return sum(difference.histogram()[10:])


def render_video(timeline, renderer, output, ffmpeg):
    output = Path(output)
    frames_dir = output / "fotogramas"
    frames_dir.mkdir(exist_ok=True)
    preview_indices = {min(timeline.total_frames - 1, round(timeline.total_frames * pct))
                       for pct in (.035, .24, .47, .70, .92)}
    preview_names = []
    motion = []
    lip_checks = {}
    with tempfile.TemporaryDirectory(prefix=".render-", dir=output) as temp:
        video = Path(temp) / ARCHIVO_VIDEO
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "rawvideo",
               "-pixel_format", "rgb24", "-video_size", f"{W}x{H}", "-framerate", str(FPS),
               "-i", "pipe:0", "-i", str(timeline.audio_path), "-map", "0:v:0", "-map", "1:a:0",
               "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
               str(video)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
            try:
                for cue in timeline.cues:
                    speech_frames = cue.speech_end_frame - cue.start_frame
                    points = {cue.start_frame + min(speech_frames - 1, int(speech_frames * pct))
                              for pct in (.13, .39, .66, .90)}
                    crop_box = renderer.character_box(cue, cue.start_frame)
                    samples = []
                    actor = cue.scene["personaje"]
                    for i in range(cue.start_frame, cue.end_frame):
                        mouth = cue.mouth[i - cue.start_frame]
                        frame = renderer.frame(cue, i, mouth)
                        if i in points:
                            samples.append(frame.crop(crop_box))
                        if mouth >= .35 and actor not in lip_checks:
                            closed = renderer.frame(cue, i, 0.0).crop(crop_box)
                            changed = changed_pixels(frame.crop(crop_box), closed)
                            if changed:
                                lip_checks[actor] = {"fotograma": i, "pixeles": changed}
                        if i in preview_indices:
                            seconds = i / FPS
                            name = f"{seconds:06.2f}s.jpg"
                            frame.save(frames_dir / name, quality=91)
                            preview_names.append(f"fotogramas/{name}")
                        encoder.stdin.write(frame.tobytes())
                    motion.append({"personaje": actor, "accion": cue.scene["accion"],
                                   "fotogramas": sorted(points), "pixeles": max(
                                       (changed_pixels(samples[0], sample) for sample in samples[1:]),
                                       default=0)})
                encoder.stdin.close()
                if encoder.wait(timeout=45):
                    raise RuntimeError("FFmpeg no pudo codificar el episodio")
            except BaseException:
                encoder.kill()
                raise
        video.replace(output / ARCHIVO_VIDEO)
    return {"por_intervencion": motion, "boca_renderizada": lip_checks, "fotogramas": preview_names}


def inspect_video(path, timeline, ffmpeg, ffprobe):
    probe = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-of", "json", str(path)],
                           check=True, capture_output=True, timeout=30)
    streams = json.loads(probe.stdout)["streams"]
    if len(streams) != 2 or {s["codec_type"] for s in streams} != {"audio", "video"}:
        raise ValueError("El MP4 debe contener exactamente una pista de vídeo y una de audio")
    video, audio = sorted(streams, key=lambda s: s["codec_type"], reverse=True)
    if video["codec_name"] != "h264" or audio["codec_name"] != "aac":
        raise ValueError("El episodio requiere vídeo H.264 y audio AAC")
    if (video["width"], video["height"]) != (W, H) or Fraction(video["avg_frame_rate"]) != FPS:
        raise ValueError("Resolución vertical o velocidad de fotogramas incorrectas")
    video_seconds, audio_seconds = float(video["duration"]), float(audio["duration"])
    timing_error = max(abs(video_seconds - audio_seconds), abs(audio_seconds - timeline.duration),
                       abs(video_seconds - timeline.total_frames / FPS),
                       abs(float(video["start_time"])), abs(float(audio["start_time"])))
    if timing_error > 1 / FPS + .001:
        raise ValueError(f"Desajuste de tiempo en el MP4: {timing_error:.4f} s")
    if int(video["nb_frames"]) != timeline.total_frames:
        raise ValueError("El MP4 no contiene todos los fotogramas esperados")
    decoded = subprocess.run([ffmpeg, "-v", "error", "-xerror", "-nostdin", "-nostats",
                              "-progress", "pipe:1", "-threads", "2", "-i", str(path), "-map", "0:v:0",
                              "-map", "0:a:0", "-f", "null", "-"], check=True, capture_output=True,
                             text=True, timeout=120)
    frames = [int(line.partition("=")[2]) for line in decoded.stdout.splitlines()
              if line.startswith("frame=")]
    if not frames or frames[-1] != timeline.total_frames or "progress=end" not in decoded.stdout:
        raise ValueError("La decodificación completa no confirmó todos los fotogramas")
    return {"resolucion": [W, H], "fps": FPS, "codec_video": "h264", "codec_audio": "aac",
            "video_segundos": video_seconds, "audio_segundos": audio_seconds,
            "diferencia_pistas_segundos": abs(video_seconds - audio_seconds),
            "fotogramas_decodificados": frames[-1], "sha256": sha256(path)}
