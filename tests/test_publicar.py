import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import publicar


class PublicationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.episode = self.root / "salida"
        self.episode.mkdir()
        self.ledger = self.root / "privado"
        self.video = self.episode / "manolo.mp4"
        self.video.write_bytes(b"video de ensayo")
        self.digest = hashlib.sha256(self.video.read_bytes()).hexdigest()
        self.report = {
            "aprobado": True,
            "modo": "produccion",
            "archivo": "manolo.mp4",
            "sha256": self.digest,
            "episodio_id": "episodio-1",
        }
        self.save_report()
        (self.episode / "metadata.json").write_text(json.dumps({
            "id": "episodio-1",
            "titulo": "El informe eterno",
            "descripcion": "Manolo descubre un informe que nadie puede cerrar.",
            "hashtags": ["#ManoloSinFiltro", "#HumorDeOficina"],
            "generado_con_ia": True,
        }), encoding="utf-8")

    def save_report(self):
        (self.episode / "control_calidad.json").write_text(json.dumps(self.report), encoding="utf-8")

    def test_prepare_is_local_and_marks_generated_content(self):
        with patch.object(publicar, "build_opener") as network:
            manifest = publicar.prepare(self.episode)
            network.assert_not_called()
        self.assertEqual(manifest["estado"], "pendiente_revision")
        self.assertEqual(manifest["sha256"], self.digest)
        output = (self.episode / "texto_tiktok.txt").read_text(encoding="utf-8")
        self.assertIn("Contenido generado con IA.", output)
        self.assertIn("#ManoloSinFiltro #HumorDeOficina", output)
        self.assertNotIn("El informe eterno", output)

    def test_caption_shortens_old_description_and_prioritizes_topic_tags(self):
        long_text = "El jefe instala un escáner que exige sonreír hasta para fichar. " * 4
        description, tags, caption = publicar.caption_text(long_text + publicar.DISCLOSURE, [
            "#Viral", "#Para_Ti", "#ManoloSinFiltro", "#EscánerFacial", "#EscanerFacial", "#FicharEnElTrabajo",
        ])
        self.assertLessEqual(len(description), 110 + 1 + len(publicar.DISCLOSURE))
        self.assertEqual(tags, ["#ManoloSinFiltro", "#HumorDeOficina", "#EscánerFacial", "#FicharEnElTrabajo"])
        self.assertEqual(caption.count(publicar.DISCLOSURE), 1)

    def test_rejects_demo_and_changed_video(self):
        self.report["modo"] = "demo"
        self.save_report()
        with self.assertRaises(publicar.PublicationError):
            publicar.prepare(self.episode)
        self.report["modo"] = "produccion"
        self.save_report()
        self.video.write_bytes(b"cambio no aprobado")
        with self.assertRaises(publicar.PublicationError):
            publicar.prepare(self.episode)
        self.assertFalse((self.episode / "publicacion.json").exists())

    @patch.dict(os.environ, {"TIKTOK_ACCESS_TOKEN": "act.ficticio"})
    def test_draft_upload_only_and_deduplication(self):
        reservation = {
            "publish_id": "v_inbox_file~v2.123",
            "upload_url": "https://open-upload.tiktokapis.com/video/?upload_token=ficticio",
        }
        with (
            patch.object(publicar, "post_json", side_effect=[reservation, {"status": "SEND_TO_USER_INBOX"}]) as api,
            patch.object(publicar, "upload_video") as upload,
        ):
            with self.assertRaises(publicar.PublicationError):
                publicar.send_draft(self.episode, "confirmación incorrecta", self.ledger)
            api.assert_not_called()

            self.assertEqual(publicar.send_draft(self.episode, self.digest, self.ledger), reservation["publish_id"])
            with self.assertRaises(publicar.PublicationError):
                publicar.send_draft(self.episode, self.digest, self.ledger)
            api.assert_called_once()
            self.assertEqual(api.call_args.args[1], "/inbox/video/init/")
            self.assertEqual(api.call_args.args[3]["source_info"]["source"], "FILE_UPLOAD")
            upload.assert_called_once()

            result = publicar.draft_status(self.digest, self.ledger)
            self.assertEqual(api.call_args.args[1], "/status/fetch/")
            self.assertEqual(result["estado_tiktok"], "SEND_TO_USER_INBOX")

    @patch.dict(os.environ, {"TIKTOK_ACCESS_TOKEN": "act.ficticio"})
    def test_uncertain_initialization_cannot_be_retried(self):
        with patch.object(publicar, "post_json", side_effect=publicar.PublicationError("desconocido")) as api:
            with self.assertRaises(publicar.PublicationError):
                publicar.send_draft(self.episode, self.digest, self.ledger)
            with self.assertRaisesRegex(publicar.PublicationError, "Ya hay un envío"):
                publicar.send_draft(self.episode, self.digest, self.ledger)
            api.assert_called_once()
            self.assertEqual(publicar.draft_status(self.digest, self.ledger)["estado_local"], "inicio_pendiente")

    @patch.dict(os.environ, {"TIKTOK_ACCESS_TOKEN": "act.ficticio"})
    def test_official_rejection_allows_a_corrected_attempt(self):
        with patch.object(publicar, "post_json", side_effect=publicar.TikTokError(401, "scope_not_authorized")) as api:
            for _ in range(2):
                with self.assertRaises(publicar.TikTokError):
                    publicar.send_draft(self.episode, self.digest, self.ledger)
            self.assertEqual(api.call_count, 2)

    def test_chunks_use_inclusive_ranges_and_merge_trailing_bytes(self):
        class FakeResponse:
            def __init__(self, status):
                self.status = status

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return None

        opener = Mock()
        opener.open.side_effect = [FakeResponse(206), FakeResponse(201)]
        publicar.upload_video(opener, "https://open-upload.tiktokapis.com/video", io.BytesIO(b"x" * 15), 15, 7, 2)
        first, final = [call.args[0] for call in opener.open.call_args_list]
        self.assertEqual(first.get_header("Content-range"), "bytes 0-6/15")
        self.assertEqual(final.get_header("Content-range"), "bytes 7-14/15")
        self.assertEqual(final.get_header("Content-length"), "8")
        self.assertNotIn("Authorization", final.headers)

    def test_rejects_non_tiktok_urls(self):
        for url in (
            "https://open-upload.tiktokapis.com.otro.example/video",
            "https://token@open-upload.tiktokapis.com/video",
            "http://open-upload.tiktokapis.com/video",
        ):
            with self.subTest(url=url), self.assertRaises(publicar.PublicationError):
                publicar.verify_upload_url(url)


if __name__ == "__main__":
    unittest.main()
