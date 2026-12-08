"""Guarda registros de episodios en una rama de Git dedicada al historial."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import date
from pathlib import Path

REF = "refs/heads/manolo-historial"
ARCHIVO = "historias.json"
HISTORIAS_PREVIAS = Path(__file__).with_name("historias_previas.json")


def git(*args, entrada=None, check=True):
    return subprocess.run(
        ["git", *args], input=entrada, text=True, stdout=subprocess.PIPE, check=check,
    )


def leer_rama():
    """Obtiene el último historial, distinguiendo una rama nueva de un fallo de red."""
    rama = git("ls-remote", "--exit-code", "origin", REF, check=False)
    if rama.returncode == 2:
        from generar import read_history

        return None, read_history(HISTORIAS_PREVIAS)
    rama.check_returncode()
    git("fetch", "--quiet", "--depth=1", "origin", REF)
    revision = git("rev-parse", "FETCH_HEAD").stdout.strip()
    historias = json.loads(git("show", f"{revision}:{ARCHIVO}").stdout)
    if not isinstance(historias, list) or not all(
        isinstance(registro, dict) and isinstance(registro.get("id"), str)
        for registro in historias
    ):
        raise ValueError(f"{ARCHIVO} no tiene el formato esperado")
    return revision, historias


def grabar_rama(historias, revision, fecha):
    """Crea un commit con solo el JSON y lo publica mediante un push normal."""
    contenido = json.dumps(historias, ensure_ascii=False, indent=2) + "\n"
    blob = git("hash-object", "-w", "--stdin", entrada=contenido).stdout.strip()
    tree = git("mktree", entrada=f"100644 blob {blob}\t{ARCHIVO}\n").stdout.strip()
    padre = ["-p", revision] if revision else []
    commit = git(
        "-c", "user.name=github-actions[bot]",
        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit-tree", tree, *padre, "-m", f"Archivar episodio del {fecha} (UTC)",
    ).stdout.strip()
    git("push", "origin", f"{commit}:{REF}")


def fecha_utc(valor):
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Usa una fecha UTC en formato AAAA-MM-DD") from exc


def ejecucion(fecha, artefacto):
    return {
        "fecha_utc": fecha,
        "run_id": os.environ["GITHUB_RUN_ID"],
        "repositorio": os.environ["GITHUB_REPOSITORY"],
        "revision": os.environ["GITHUB_SHA"],
        "artefacto": artefacto,
    }


def leer_paquete(salida):
    """Vincula el registro del episodio al informe aprobado y al MP4 exacto."""
    informe = json.loads((salida / "control_calidad.json").read_text(encoding="utf-8"))
    if (
        informe.get("aprobado") is not True
        or informe.get("modo") != "produccion"
        or informe.get("archivo") != "manolo.mp4"
    ):
        raise ValueError("El historial requiere un episodio de producción aprobado")
    registro = json.loads((salida / "entrada_historial.json").read_text(encoding="utf-8"))
    if not registro.get("id") or registro["id"] != informe.get("episodio_id"):
        raise ValueError("El registro pertenece a otro episodio")
    with (salida / "manolo.mp4").open("rb") as video:
        sha256 = hashlib.file_digest(video, "sha256").hexdigest()
    if sha256 != informe.get("sha256"):
        raise ValueError("El vídeo archivado no coincide con su informe de calidad")
    return registro, sha256


def registrar(salida, contexto):
    from generar import check_originality

    guardado = json.loads((salida / "ejecucion.json").read_text(encoding="utf-8"))
    if guardado != contexto:
        raise ValueError("El paquete archivado pertenece a otra ejecución")
    registro, sha256 = leer_paquete(salida)
    revision, historias = leer_rama()
    for anterior in historias:
        if anterior.get("fecha_utc") == contexto["fecha_utc"]:
            if (
                anterior["id"] == registro["id"]
                and anterior.get("run_id") == contexto["run_id"]
                and anterior.get("sha256") == sha256
            ):
                return
            raise ValueError("Ya existe otro episodio para esta fecha UTC")
    episodio = json.loads((salida / "episodio.json").read_text(encoding="utf-8"))
    if check_originality(episodio, historias) != registro:
        raise ValueError("El registro no corresponde al guion archivado")
    historias.append({**registro, **contexto, "sha256": sha256})
    grabar_rama(historias, revision, contexto["fecha_utc"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    cargar = comandos.add_parser("cargar")
    cargar.add_argument("--archivo", required=True, type=Path)
    cargar.add_argument("--fecha", required=True, type=fecha_utc)
    for nombre in ("identificar", "registrar"):
        comando = comandos.add_parser(nombre)
        comando.add_argument("--salida", required=True, type=Path)
        comando.add_argument("--fecha", required=True, type=fecha_utc)
        comando.add_argument("--artefacto", required=True)
    args = parser.parse_args()
    if args.comando == "cargar":
        _, historias = leer_rama()
        args.archivo.parent.mkdir(parents=True, exist_ok=True)
        args.archivo.write_text(json.dumps(historias, ensure_ascii=False, indent=2), encoding="utf-8")
        completo = any(item.get("fecha_utc") == args.fecha for item in historias)
        print("completo" if completo else "pendiente")
        return
    contexto = ejecucion(args.fecha, args.artefacto)
    if args.comando == "registrar":
        registrar(args.salida, contexto)
        return
    leer_paquete(args.salida)
    (args.salida / "ejecucion.json").write_text(
        json.dumps(contexto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
