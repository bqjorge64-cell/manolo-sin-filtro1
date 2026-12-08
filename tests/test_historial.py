import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import historial


class HistorialTests(unittest.TestCase):
    def test_historial_crea_rama_y_protege_actualizaciones_simultaneas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            base = Path(carpeta)
            remoto = base / "remoto"
            local = base / "local"
            local.mkdir()

            def git(*args, entrada=None, check=True):
                return subprocess.run(
                    ["git", *args], cwd=local, input=entrada, text=True,
                    capture_output=True, check=check,
                )

            git("init", "--bare", str(remoto))
            git("init")
            git("remote", "add", "origin", remoto.as_uri())
            primer_registro = {"id": "uno", "titulo": "Café de guardia", "fecha_utc": "2026-12-08"}
            segundo_registro = {"id": "dos", "titulo": "El fax al habla"}
            archivo = base / "estado" / "historias.json"
            args = ["historial.py", "cargar", "--fecha", "2026-12-08", "--archivo", str(archivo)]
            with patch.object(historial, "git", side_effect=git):
                with patch("sys.argv", args), redirect_stdout(io.StringIO()) as stdout:
                    historial.main()
                self.assertEqual(stdout.getvalue().strip(), "pendiente")
                iniciales = json.loads(archivo.read_text(encoding="utf-8"))
                self.assertEqual([registro["run_id"] for registro in iniciales],
                                 ["48167107514", "48171127430"])
                self.assertEqual(len({registro["id"] for registro in iniciales}), 2)
                self.assertEqual(historial.leer_rama(), (None, iniciales))
                historial.grabar_rama([*iniciales, primer_registro], None, "2026-12-08")
                with patch("sys.argv", args), redirect_stdout(io.StringIO()) as stdout:
                    historial.main()
                self.assertEqual(stdout.getvalue().strip(), "completo")
                primera_revision, historias = historial.leer_rama()
                self.assertEqual(historias, [*iniciales, primer_registro])
                actualizadas = [*historias, segundo_registro]
                historial.grabar_rama(actualizadas, primera_revision, "2026-12-09")
                with self.assertRaises(subprocess.CalledProcessError):
                    historial.grabar_rama([{"id": "desactualizado"}], primera_revision, "2026-12-09")
                segunda_revision, historias = historial.leer_rama()
                self.assertNotEqual(primera_revision, segunda_revision)
                self.assertEqual(historias, actualizadas)
                self.assertEqual(git("ls-tree", "--name-only", segunda_revision).stdout.splitlines(),
                                 ["historias.json"])

    def test_informe_y_hash_del_video_para_registrar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            salida = Path(carpeta)
            video = b"contenido del mp4 aprobado"
            sha256 = hashlib.sha256(video).hexdigest()
            registro = {"id": "historia"}
            informe = {
                "aprobado": True, "modo": "produccion", "archivo": "manolo.mp4",
                "sha256": sha256, "episodio_id": "historia",
            }
            (salida / "control_calidad.json").write_text(json.dumps(informe), encoding="utf-8")
            (salida / "entrada_historial.json").write_text(json.dumps(registro), encoding="utf-8")
            (salida / "manolo.mp4").write_bytes(video)
            self.assertEqual(historial.leer_paquete(salida), (registro, sha256))
            (salida / "manolo.mp4").write_bytes(b"mp4 cambiado")
            with self.assertRaisesRegex(ValueError, "no coincide"):
                historial.leer_paquete(salida)
            informe["modo"] = "demo"
            (salida / "control_calidad.json").write_text(json.dumps(informe), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "producción aprobado"):
                historial.leer_paquete(salida)


if __name__ == "__main__":
    unittest.main()
