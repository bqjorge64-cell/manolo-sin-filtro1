"""Genera, valida y renderiza un episodio vertical de Manolo Sin Filtro."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from audio import PiperSynthesizer, synthesize, validate_timeline
from dibujar import Renderer
from generar import (Gemini, check_originality, read_history, validate_episode, write_episode)
from montar import ARCHIVO_VIDEO, herramientas, inspect_video, render_video

MIN_SECONDS, MAX_SECONDS = 90, 150
MAX_REVISIONS = 2
DEMO = Path(__file__).resolve().parent / "tests" / "fixtures" / "episodio.json"


def write_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def prepare_audio(args, report):
    history = [] if args.demo else read_history(args.history)
    report["episodios_comparados"] = len(history)
    client = None if args.demo else Gemini()
    if args.demo:
        episode = json.loads(DEMO.read_text(encoding="utf-8"))
    elif getattr(args, "topic", None):
        episode = client.generate(history, topic=args.topic)
    else:
        episode = client.generate(history)
    piper = PiperSynthesizer(args.voices)
    for attempt in range(MAX_REVISIONS + 1):
        episode = validate_episode(episode)
        record = check_originality(episode, history)
        write_episode(episode, args.output)
        print(f"Sintetizando voces (intento {attempt + 1}): {episode['titulo']}", flush=True)
        timeline = synthesize(episode, args.output, args.voices, synthesizer=piper)
        validate_timeline(timeline)
        measured = timeline.duration
        print(f"Duración medida del audio: {measured:.2f} s", flush=True)
        report["intentos_duracion"].append({"segundos": measured, "intervenciones": len(timeline.cues),
                                              "palabras": sum(len(s["texto"].split()) for s in episode["escenas"])})
        if MIN_SECONDS <= measured <= MAX_SECONDS:
            return episode, record, timeline
        if client is None or attempt == MAX_REVISIONS:
            break
        episode = client.revise(episode, measured, history)
    raise ValueError(f"La duración debe quedar entre {MIN_SECONDS} y {MAX_SECONDS} s antes del renderizado")


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    report_file = args.output / "control_calidad.json"
    history_entry = args.output / "entrada_historial.json"
    report = {"version": 1, "aprobado": False, "modo": "demo" if args.demo else "produccion",
              "archivo": ARCHIVO_VIDEO, "intentos_duracion": [], "comprobaciones": {}, "fase": "inicio"}
    write_json(report_file, report)
    history_entry.unlink(missing_ok=True)
    try:
        programs = herramientas()
        report["fase"] = "guion_y_audio"
        episode, record, timeline = prepare_audio(args, report)
        report.update(episodio_id=record["id"], duracion=timeline.duration, audio=timeline.diagnostics())
        checks = report["comprobaciones"]
        checks.update(guion_y_acciones_validos=True, originalidad_historial=True,
                      duracion_dentro_de_rango=True, pistas_de_voz_y_boca_validadas=True)

        report["fase"] = "renderizado"
        renderer = Renderer(episode)
        report["movimiento"] = render_video(timeline, renderer, args.output, programs["ffmpeg"])
        report["composicion"] = renderer.layout_diagnostics()
        visual = report["movimiento"]
        checks["movimiento_por_intervencion"] = all(
            scene["pixeles"] >= 40 for scene in visual["por_intervencion"])
        checks["boca_animada_por_personaje"] = bool(visual["por_intervencion"]) and (
            set(visual["boca_renderizada"]) == {cue.scene["personaje"] for cue in timeline.cues})
        checks["textos_en_zona_segura"] = report["composicion"]["ok"]
        if not all(checks.values()):
            failed = ", ".join(name for name, passed in checks.items() if not passed)
            raise ValueError(f"El episodio no supera la comprobación visual: {failed}")

        report["fase"] = "verificacion_mp4"
        report["video"] = inspect_video(args.output / ARCHIVO_VIDEO, timeline,
                                        programs["ffmpeg"], programs["ffprobe"])
        report["sha256"] = report["video"]["sha256"]
        checks["mp4_completo_y_pistas_alineadas"] = True
        if not args.demo:
            write_json(history_entry, record)
        report.update(aprobado=True, fase="completo")
        print(f"Episodio validado: {report['duracion']:.2f} s, {report['video']['fps']} fps", flush=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
        raise
    finally:
        write_json(report_file, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Renderiza un guion original fijo sin Gemini")
    parser.add_argument("--output", type=Path, default=Path("salida"), help="Carpeta del episodio")
    parser.add_argument("--voices", type=Path, default=Path("voces"), help="Carpeta de modelos Piper")
    parser.add_argument("--history", type=Path, default=Path(".estado/historias.json"),
                        help="Historial persistente de episodios de producción")
    args = parser.parse_args()
    try:
        run(args)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Error de producción: {error}")


if __name__ == "__main__":
    main()
