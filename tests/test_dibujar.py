from types import SimpleNamespace
import unittest

from PIL import ImageChops

from dibujar import CAST, H, ROOMS, W, Renderer


def turn(person, action="hablar", room="cafe", text="¿Me pasas el formulario?"):
    return {"personaje": person, "accion": action, "lugar": room, "texto": text}


def cue(scene, viseme="neutra"):
    return SimpleNamespace(
        scene=scene, start_frame=0, speech_end_frame=92, end_frame=102,
        visemes=(viseme,) * 102,
    )


class DrawingTests(unittest.TestCase):
    def test_title_and_dialogue_fit_safe_area(self):
        text = (
            "¿Has visto la cola de la fotocopiadora? El último que entró a imprimir "
            "el formulario salió con dos hijos, un perro y una hipoteca."
        )
        scenes = [turn("Jefe", room=room, text=text) for room in ROOMS]
        report = Renderer({"titulo": "Las vacaciones de la impresora", "escenas": scenes}).layout_diagnostics()
        self.assertTrue(report["ok"], report["desbordes"])
        self.assertGreaterEqual(report["min_tamano_fuente"], 26)
        self.assertEqual(len(report["rotulos"]), 2 + 2 * len(ROOMS))

    def test_persistent_cast_and_sitting_position(self):
        scenes = [turn("Manolo", "sentarse"), turn("Laura"), turn("Manolo", "levantarse"), turn("Laura")]
        renderer = Renderer({"titulo": "La silla", "escenas": scenes})
        shots = renderer.shots
        self.assertEqual(shots[0].positions, shots[-1].positions)
        self.assertNotIn("Manolo", shots[0].seated)
        self.assertIn("Manolo", shots[1].seated)
        self.assertIn("Manolo", shots[2].seated)
        self.assertNotIn("Manolo", shots[3].seated)
        self.assertIn("Manolo", shots[3].chairs)

    def test_gait_changes_actor_pixels_without_reframing(self):
        scene = turn("Manolo", "caminar")
        renderer = Renderer({"titulo": "Pasos", "escenas": [scene]})
        active = cue(scene)
        first = renderer.frame(active, 8, 0)
        second = renderer.frame(active, 34, 0)
        self.assertEqual(first.size, (W, H))
        self.assertEqual(first.mode, "RGB")
        area = renderer.character_box(active, 8)
        self.assertIsNotNone(ImageChops.difference(first.crop(area), second.crop(area)).getbbox())
        static_wall = (610, 30, 715, 350)
        self.assertIsNone(ImageChops.difference(first.crop(static_wall), second.crop(static_wall)).getbbox())

    def test_speakers_mouth_distinguishes_visemes_and_closes_during_pause(self):
        scene = turn("Manolo")
        renderer = Renderer({"titulo": "Vocales", "escenas": [scene]})
        open_cue = cue(scene, "abierta")
        round_cue = cue(scene, "redonda")
        open_frame = renderer.frame(open_cue, 20, .8)
        round_frame = renderer.frame(round_cue, 20, .8)
        bbox = ImageChops.difference(open_frame, round_frame).getbbox()
        self.assertIsNotNone(bbox)
        self.assertLess(bbox[3] - bbox[1], 40)
        paused = renderer.frame(open_cue, 99, .8)
        closed = renderer.frame(open_cue, 99, 0.0)
        self.assertIsNone(ImageChops.difference(paused, closed).getbbox())

    def test_draws_every_gesture_and_character(self):
        actions = ("hablar", "caminar", "sentarse", "levantarse", "senalar", "encogerse",
                   "teclear", "beber", "enfadarse", "reirse", "sorprenderse", "asentir",
                   "entregar", "mirar")
        cast = tuple(CAST)
        scenes = [turn(cast[i % len(cast)], action, "oficina") for i, action in enumerate(actions)]
        renderer = Renderer({"titulo": "Turno de tarde", "escenas": scenes})
        for scene in scenes:
            with self.subTest(scene=scene):
                active = cue(scene, "dientes")
                early = renderer.frame(active, 6, .7)
                later = renderer.frame(active, 44, .7)
                area = renderer.character_box(active, 6)
                change = ImageChops.difference(early.crop(area), later.crop(area))
                self.assertIsNotNone(change.getbbox())


if __name__ == "__main__":
    unittest.main()
