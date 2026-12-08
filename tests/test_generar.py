import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

from generar import (
    AVISO_IA,
    CIERRE,
    Gemini,
    check_originality,
    contar_palabras,
    history_record,
    lineas_originalidad,
    read_history,
    validate_episode,
    write_episode,
)

FIXTURE = Path(__file__).parent / "fixtures" / "episodio.json"


def episodio():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def respuesta(guion):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(guion)}]}}]}


def catalogo(*modelos, **paginacion):
    return {
        "models": [
            {"name": f"models/{modelo}", "supportedGenerationMethods": ["generateContent"]}
            for modelo in modelos
        ],
        **paginacion,
    }


class ApiSimulada:
    def __init__(self, respuestas):
        self.respuestas = iter(respuestas)
        self.enviadas = []

    def __call__(self, request, timeout):
        self.enviadas.append((request, timeout))
        valor = next(self.respuestas)
        if isinstance(valor, Exception):
            raise valor
        return io.BytesIO(json.dumps(valor).encode("utf-8"))


def error_http(code, retry_after=""):
    return HTTPError("https://example.invalid", code, "error", {"Retry-After": retry_after}, None)


class GuionTest(unittest.TestCase):
    def test_validate_write_and_read_legacy_history_container(self):
        guion = episodio()
        original = copy.deepcopy(guion)
        validado = validate_episode(guion)
        self.assertEqual(original, guion)
        self.assertIn(AVISO_IA, validado["descripcion"])
        self.assertEqual(validado, validate_episode(validado))
        with tempfile.TemporaryDirectory() as carpeta:
            salida = Path(carpeta)
            write_episode(guion, salida)
            metadata = json.loads((salida / "metadata.json").read_text())
            entrada = history_record(validado)
            self.assertEqual(entrada["id"], metadata["episodio_id"])
            self.assertEqual(metadata["id"], metadata["episodio_id"])
            self.assertTrue(metadata["generado_con_ia"])
            self.assertTrue((salida / "guion.txt").read_text().endswith(CIERRE + "\n"))
            historial = salida / "historial.json"
            self.assertEqual([], read_history(historial))
            historial.write_text(json.dumps({"episodios": [entrada]}))
            self.assertEqual([entrada], read_history(historial))

    def test_validate_action_bubble_and_signature(self):
        guion = episodio()
        guion["escenas"][0].update(lugar="cafe", accion="teclear")
        with self.assertRaisesRegex(ValueError, "cafetería"):
            validate_episode(guion)
        guion = episodio()
        guion["escenas"][0]["texto"] = "página " * 26
        with self.assertRaisesRegex(ValueError, "Intervención 1"):
            validate_episode(guion)
        guion = episodio()
        guion["escenas"][-1]["personaje"] = "Laura"
        with self.assertRaisesRegex(ValueError, "cerrar el episodio"):
            validate_episode(guion)

    def test_duplicate_title_plot_and_dialogue(self):
        guion = validate_episode(episodio())
        entrada = history_record(guion)
        self.assertEqual(entrada, check_originality(guion, []))
        self.assertNotIn("y manana otra vez la misma mierda", lineas_originalidad(guion)[-1])
        cambiado = copy.deepcopy(guion)
        cambiado["escenas"][0]["texto"] = cambiado["escenas"][0]["texto"].upper().replace(".", "!!!")
        with self.assertRaisesRegex(ValueError, "Diálogo completo"):
            check_originality(cambiado, [entrada])
        cambiado["escenas"][0]["texto"] = "Esta intervención sí cambia realmente."
        cambiado["titulo"] = "¿ERROR. ENTUSIASMO INSUFICIENTE?"
        with self.assertRaisesRegex(ValueError, "título|titulo"):
            check_originality(cambiado, [entrada])
        cambiado["titulo"] = "Otro cartel"
        cambiado["premisa"] += " del verano"
        with self.assertRaisesRegex(ValueError, "premisa"):
            check_originality(cambiado, [entrada])


class GeminiTest(unittest.TestCase):
    def test_catalogue_pagination_and_recover_404_503_timeout(self):
        api = ApiSimulada([
            catalogo("gemini-2.5-flash-lite", nextPageToken="dos"),
            catalogo("gemini-3.1-flash-lite", "gemini-3-flash-preview"),
            error_http(404),
            error_http(503, "3"),
            TimeoutError(),
            respuesta(episodio()),
        ])
        esperas = []
        cliente = Gemini(key="clave-simulada", model="models/gemini-3.1-flash-lite", opener=api, sleep=esperas.append)
        guion = cliente.generate([], "entusiasmo")
        self.assertIn(AVISO_IA, guion["descripcion"])
        urls = [request.full_url for request, _ in api.enviadas]
        self.assertIn("pageToken=dos", urls[1])
        self.assertTrue(urls[2].endswith("gemini-3.1-flash-lite:generateContent"))
        self.assertTrue(urls[5].endswith("gemini-2.5-flash-lite:generateContent"))
        self.assertEqual([3, 4], esperas)
        self.assertTrue(all("clave-simulada" not in url for url in urls))

    def test_revise_uses_measured_time_and_preserves_story(self):
        original = episodio()
        largo = copy.deepcopy(original)
        largo["escenas"].insert(-1, {
            "personaje": "Laura", "lugar": "cafe", "accion": "mirar", "emocion": "neutro",
            "texto": "En el justificante pone que el tóner es un familiar de primer grado y puede visitarla.",
        })
        api = ApiSimulada([catalogo("gemini-3.5-flash-lite"), respuesta(largo)])
        cliente = Gemini(key="clave", opener=api, sleep=lambda _: None)
        revision = cliente.revise(original, 79.4, [])
        datos = json.loads(api.enviadas[-1][0].data)
        self.assertIn("79.4 segundos", datos["contents"][0]["parts"][0]["text"])
        self.assertEqual(original["giro"], revision["giro"])
        self.assertGreater(contar_palabras(revision), contar_palabras(original))
        self.assertEqual(revision, cliente.revise(revision, 122.6, []))
        self.assertEqual(2, len(api.enviadas))

    def test_failed_auth_stops_without_consuming_other_models(self):
        api = ApiSimulada([catalogo("gemini-3.5-flash-lite", "gemini-3.8-flash"), error_http(403)])
        cliente = Gemini(key="clave", opener=api, sleep=lambda _: None)
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            cliente.generate([])
        self.assertEqual(2, len(api.enviadas))


if __name__ == "__main__":
    unittest.main()
