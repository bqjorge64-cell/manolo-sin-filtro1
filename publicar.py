"""Prepara episodios aprobados y permite enviar un borrador de TikTok con revisión humana."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from generar import AVISO_IA, normalizar

API = "https://open.tiktokapis.com/v2/post/publish"
DISCLOSURE = AVISO_IA
TAGS_BASE = ("#ManoloSinFiltro", "#HumorDeOficina")
TAGS_GENERICOS = {"fyp", "foryou", "foryoupage", "parati", "viral", "tendencia", "trending", "tiktok"}
SHA256 = re.compile(r"[0-9a-f]{64}")
BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*")
API_CODE = re.compile(r"[a-zA-Z0-9_]{1,100}")
PUBLISH_ID = re.compile(r"[a-zA-Z0-9_.~-]{1,128}")
INIT_REJECTIONS = {
    "access_token_invalid",
    "invalid_param",
    "rate_limit_exceeded",
    "scope_not_authorized",
    "spam_risk_too_many_pending_share",
    "spam_risk_user_banned_from_posting",
}


class PublicationError(Exception):
    pass


class TikTokError(PublicationError):
    def __init__(self, status, code):
        super().__init__(f"TikTok devolvió HTTP {status} ({code}).")
        self.status = status
        self.code = code


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_json(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise PublicationError(f"{path.name} debe contener un objeto JSON.")
    return value


def write_atomic(path, text):
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(text)
            temporary.close()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)


def caption_text(description, hashtags):
    hook = re.sub(re.escape(DISCLOSURE), "", description, flags=re.IGNORECASE)
    hook = " ".join(hook.split())
    if len(hook) > 110:
        hook = hook[:109].rsplit(" ", 1)[0].rstrip(" ,;:.!?¿¡") + "…"
    tags = list(TAGS_BASE)
    used = TAGS_GENERICOS | {normalizar(tag).replace(" ", "") for tag in tags}
    for tag in hashtags:
        key = normalizar(tag).replace(" ", "")
        if key and key not in used:
            tags.append(tag)
            used.add(key)
        if len(tags) == 5:
            break
    description = f"{hook} {DISCLOSURE}".strip()
    return description, tags, f"{description}\n\n{' '.join(tags)}\n"


def validate_episode(episode_dir):
    report = read_json(episode_dir / "control_calidad.json")
    episode_id = report.get("episodio_id")
    digest = report.get("sha256")
    if (
        report.get("aprobado") is not True
        or report.get("modo") != "produccion"
        or report.get("archivo") != "manolo.mp4"
        or not isinstance(digest, str)
        or not SHA256.fullmatch(digest)
        or not isinstance(episode_id, str)
        or not episode_id.strip()
    ):
        raise PublicationError("El control de calidad debe aprobar este episodio de producción.")

    metadata = read_json(episode_dir / "metadata.json")
    title = metadata.get("titulo")
    description = metadata.get("descripcion")
    hashtags = metadata.get("hashtags")
    if (
        metadata.get("id") != episode_id
        or metadata.get("generado_con_ia") is not True
        or not isinstance(title, str)
        or not title.strip()
        or not isinstance(description, str)
        or not description.strip()
        or not isinstance(hashtags, list)
        or not hashtags
        or any(not isinstance(tag, str) or not re.fullmatch(r"#\w+", tag) for tag in hashtags)
    ):
        raise PublicationError("Los metadatos del episodio están incompletos o no coinciden.")

    description, hashtags, caption = caption_text(description, hashtags)
    if len(caption.encode("utf-16-le")) // 2 > 2200:
        raise PublicationError("El texto supera el límite de TikTok de 2200 unidades UTF-16.")
    return {
        "estado": "pendiente_revision",
        "episodio_id": episode_id,
        "archivo": "manolo.mp4",
        "sha256": digest,
        "titulo": title.strip(),
        "descripcion": description.strip(),
        "hashtags": hashtags,
        "generado_con_ia": True,
        "texto": caption,
    }


def verify_video(media, expected_digest):
    size = os.fstat(media.fileno()).st_size
    if size == 0 or hashlib.file_digest(media, "sha256").hexdigest() != expected_digest:
        raise PublicationError("El MP4 no coincide con la huella SHA-256 del control de calidad.")
    media.seek(0)
    return size


def prepare(episode_dir):
    manifest = validate_episode(episode_dir)
    with (episode_dir / manifest["archivo"]).open("rb") as media:
        verify_video(media, manifest["sha256"])
    write_atomic(episode_dir / "texto_tiktok.txt", manifest["texto"])
    write_atomic(
        episode_dir / "publicacion.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    )
    return manifest


def get_access_token():
    token = os.environ.get("TIKTOK_ACCESS_TOKEN", "").strip()
    if not token:
        raise PublicationError("Falta el token autorizado en la variable TIKTOK_ACCESS_TOKEN.")
    if not BEARER.fullmatch(token):
        raise PublicationError("El token de TikTok tiene un formato no válido.")
    return token


def post_json(opener, path, token, body):
    request = Request(
        API + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        try:
            response = opener.open(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            status, raw = response.status, response.read(64_001)
    except (OSError, HTTPException, ValueError) as error:
        raise PublicationError(
            "No se pudo confirmar la respuesta de TikTok. Consulta el registro antes de repetir."
        ) from error

    try:
        envelope = json.loads(raw)
        code = envelope["error"]["code"]
        if not isinstance(code, str) or not API_CODE.fullmatch(code):
            raise ValueError("Invalid API code")
    except (UnicodeError, ValueError, TypeError, KeyError) as error:
        raise PublicationError(f"TikTok devolvió una respuesta inesperada (HTTP {status}).") from error
    if status != 200 or code != "ok":
        raise TikTokError(status, code)
    data = envelope.get("data")
    if not isinstance(data, dict):
        raise PublicationError("TikTok devolvió una respuesta sin datos de operación.")
    return data


def verify_upload_url(url):
    if not isinstance(url, str):
        raise PublicationError("TikTok no devolvió una URL de transferencia válida.")
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and (parsed.hostname or "").endswith(".tiktokapis.com")
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise PublicationError("TikTok no devolvió una URL de transferencia válida.")


def upload_video(opener, url, media, size, chunk_size, chunk_count):
    for index in range(chunk_count):
        offset = index * chunk_size
        last_chunk = index == chunk_count - 1
        length = size - offset if last_chunk else chunk_size
        chunk = media.read(length)
        if len(chunk) != length:
            raise PublicationError("El archivo de vídeo cambió durante la transferencia.")

        request = Request(
            url,
            data=chunk,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(length),
                "Content-Range": f"bytes {offset}-{offset + length - 1}/{size}",
            },
            method="PUT",
        )
        try:
            with opener.open(request, timeout=90) as response:
                got = response.status
        except HTTPError as error:
            with error:
                got = error.code
        except (OSError, HTTPException, ValueError) as error:
            raise PublicationError(
                "No se pudo confirmar la transferencia. Consulta el estado del borrador."
            ) from error
        expected = 201 if last_chunk else 206
        if got != expected:
            raise PublicationError(f"TikTok rechazó un tramo del MP4 (HTTP {got}). Consulta el estado.")


def open_ledger(ledger_dir):
    ledger_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = sqlite3.connect(ledger_dir / "borradores.sqlite3")
    database.execute(
        """CREATE TABLE IF NOT EXISTS borradores (
               sha256 TEXT PRIMARY KEY,
               episodio_id TEXT UNIQUE NOT NULL,
               estado TEXT NOT NULL,
               publish_id TEXT
           )"""
    )
    return database


def send_draft(episode_dir, confirmed_digest, ledger_dir):
    manifest = validate_episode(episode_dir)
    digest = manifest["sha256"]
    if confirmed_digest != digest:
        raise PublicationError("Confirma la huella SHA-256 del vídeo concreto que has revisado.")

    token = get_access_token()
    opener = build_opener(NoRedirects())
    with (episode_dir / manifest["archivo"]).open("rb") as media, closing(open_ledger(ledger_dir)) as ledger:
        size = verify_video(media, digest)
        if size > 4_000_000_000:
            raise PublicationError("El vídeo supera el tamaño máximo de 4 GB de TikTok.")
        chunk_size = size if size <= 64_000_000 else 32_000_000
        chunk_count = size // chunk_size
        # Reservar antes de la llamada incluso si se pierde su respuesta.
        try:
            with ledger:
                ledger.execute(
                    "INSERT INTO borradores VALUES (?, ?, 'inicio_pendiente', NULL)",
                    (digest, manifest["episodio_id"]),
                )
        except sqlite3.IntegrityError as error:
            raise PublicationError(
                "Ya hay un envío registrado para el episodio o el vídeo. Consulta su estado."
            ) from error

        try:
            initialized = post_json(
                opener, "/inbox/video/init/", token,
                {"source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": size,
                    "chunk_size": chunk_size,
                    "total_chunk_count": chunk_count,
                }},
            )
        except TikTokError as error:
            if 400 <= error.status < 500 and error.code in INIT_REJECTIONS:
                with ledger:
                    ledger.execute("DELETE FROM borradores WHERE sha256 = ?", (digest,))
            raise

        publish_id = initialized.get("publish_id")
        if not isinstance(publish_id, str) or not PUBLISH_ID.fullmatch(publish_id):
            raise PublicationError("TikTok no devolvió un identificador de borrador válido.")
        with ledger:
            ledger.execute(
                "UPDATE borradores SET estado = 'iniciado', publish_id = ? WHERE sha256 = ?",
                (publish_id, digest),
            )

        url = initialized.get("upload_url")
        verify_upload_url(url)
        upload_video(opener, url, media, size, chunk_size, chunk_count)
        with ledger:
            ledger.execute("UPDATE borradores SET estado = 'subido' WHERE sha256 = ?", (digest,))
    return publish_id


def draft_status(digest, ledger_dir):
    if not SHA256.fullmatch(digest):
        raise PublicationError("La huella debe ser un SHA-256 de 64 caracteres en minúsculas.")
    with closing(open_ledger(ledger_dir)) as ledger:
        record = ledger.execute(
            "SELECT estado, publish_id FROM borradores WHERE sha256 = ?", (digest,)
        ).fetchone()
    if record is None:
        raise PublicationError("El envío no está registrado en este directorio.")
    state, publish_id = record
    if publish_id is None:
        return {"estado_local": state, "estado_tiktok": None}
    data = post_json(
        build_opener(NoRedirects()), "/status/fetch/", get_access_token(), {"publish_id": publish_id},
    )
    status = data.get("status")
    if not isinstance(status, str) or not API_CODE.fullmatch(status):
        raise PublicationError("TikTok no devolvió un estado de borrador válido.")
    result = {"estado_local": state, "estado_tiktok": status, "publish_id": publish_id}
    reason = data.get("fail_reason")
    if isinstance(reason, str) and API_CODE.fullmatch(reason):
        result["motivo"] = reason
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_cli = commands.add_parser("prepare", help="Verificar y preparar un paquete local sin enviar nada.")
    prepare_cli.add_argument("--episode-dir", type=Path, default=Path("salida"))
    draft_cli = commands.add_parser("draft", help="Enviar un borrador revisado a la bandeja de TikTok.")
    draft_cli.add_argument("--episode-dir", type=Path, default=Path("salida"))
    draft_cli.add_argument("--confirmar-sha256", required=True, help="Huella del vídeo revisado y autorizado.")
    draft_cli.add_argument("--ledger-dir", type=Path, required=True, help="Directorio privado y persistente.")
    status_cli = commands.add_parser("status", help="Consultar el estado de un envío registrado.")
    status_cli.add_argument("--sha256", required=True)
    status_cli.add_argument("--ledger-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "prepare":
            manifest = prepare(args.episode_dir)
            print(f"Paquete preparado para revisión ({manifest['episodio_id']}).")
        elif args.command == "draft":
            publish_id = send_draft(args.episode_dir, args.confirmar_sha256, args.ledger_dir)
            print(f"Transferencia completada ({publish_id}). TikTok aún debe procesar el borrador.")
        else:
            print(json.dumps(draft_status(args.sha256, args.ledger_dir), ensure_ascii=False))
    except (PublicationError, OSError, ValueError, sqlite3.Error) as error:
        print(f"Error de publicación. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
