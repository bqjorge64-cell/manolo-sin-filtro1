"""Escenografía y animación 2D articulada, dibujadas directamente sobre cada fotograma."""
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 720, 1280, 24
SAFE = (44, 132, 600, 1020)
MOTION_BOX = (45, 645, 600, 1025)
INK = "#272621"
PAPER = "#fff9ec"
RED = "#b63c32"
TITLE_FONT = Path(__file__).parent / "assets" / "fuentes" / "Bangers-Regular.ttf"

# Color de ropa, piel, pelo, calzado y rasgo distinguible de cada personaje.
CAST = {
    "Manolo": ("#598480", "#f0caa9", "#463426", "#303c3c", "barba"),
    "Jefe": ("#61708b", "#eac4a4", "#848079", "#364055", "corbata"),
    "Laura": ("#b86b56", "#f1c8a9", "#482e27", "#5a3a37", "gafas"),
    "RRHH": ("#876695", "#d69e78", "#422d23", "#4e3a58", "pelo_rizado"),
    "Becario": ("#c18a44", "#e9c398", "#523829", "#61553a", "sudadera"),
    "Cliente": ("#668364", "#b98160", "#29251f", "#3f5141", "bigote"),
}
ROOMS = {
    "reunion": ("Sala de reuniones", "#e6ebdf", "#c5c6ae", "#92a795"),
    "oficina": ("La oficina", "#f4ecda", "#d3bea1", "#a9b5b1"),
    "cafe": ("El café", "#f1dfd3", "#d6b7a3", "#b4806e"),
    "rrhh": ("Recursos humanos", "#eee4ec", "#c5b7c3", "#a38ea4"),
    "recepcion": ("Recepción", "#edebdc", "#c7bca2", "#99a58d"),
    "remoto": ("En remoto", "#e5ebee", "#b7c3ce", "#8ba6b7"),
}
DESKS = {"reunion", "oficina", "rrhh", "recepcion", "remoto"}
SEATED = {"reunion", "oficina", "rrhh", "remoto"}
SLOTS = {
    1: (322,),
    2: (203, 462),
    3: (133, 322, 503),
}


@lru_cache(maxsize=32)
def font(size, title=False):
    family = str(TITLE_FONT) if title else "DejaVuSans.ttf"
    return ImageFont.truetype(family, size)


def line(draw, points, fill=INK, width=4):
    draw.line(points, fill=fill, width=width, joint="curve")


def box(draw, bounds, fill, radius=8, width=3, outline=INK):
    draw.rounded_rectangle(bounds, radius=radius, fill=fill, outline=outline, width=width)


def ellipse(draw, bounds, fill, width=3):
    draw.ellipse(bounds, fill=fill, outline=INK if width else None, width=width)


def lettering(draw, xy, text, size, fill=INK, title=False):
    draw.text(xy, text, font=font(size, title), fill=fill, anchor="mm")


def wrap(text, face, width):
    """Parte por palabras y separa una palabra excepcionalmente larga sin perder letras."""
    words = []
    for word in text.split():
        while face.getlength(word) > width:
            count = 1
            while face.getlength(word[:count + 1] + "‐") <= width:
                count += 1
            words.append(word[:count] + "‐")
            word = word[count:]
        words.append(word)

    rows = []
    row = ""
    for word in words:
        candidate = " ".join(filter(None, (row, word)))
        if row and face.getlength(candidate) > width:
            rows.append(row)
            row = word
        else:
            row = candidate
    if row:
        rows.append(row)
    return rows


@dataclass(frozen=True)
class Text:
    rows: tuple
    x: int
    y: int
    size: int
    spacing: int
    display: bool = False

    def bounds(self):
        face = font(self.size, self.display)
        boxes = [
            face.getbbox(row, anchor="mm")
            for row in self.rows
        ]
        return (
            min(self.x + bounds[0] for bounds in boxes),
            min(self.y + i * self.spacing + bounds[1] for i, bounds in enumerate(boxes)),
            max(self.x + bounds[2] for bounds in boxes),
            max(self.y + i * self.spacing + bounds[3] for i, bounds in enumerate(boxes)),
        )

    def paint(self, draw, colors=(INK,)):
        for i, row in enumerate(self.rows):
            lettering(draw, (self.x, self.y + i * self.spacing), row, self.size,
                      colors[min(i, len(colors) - 1)], self.display)


def main_title(title):
    title = title.upper()
    for size in (78, 70, 64, 58, 52):
        rows = wrap(title, font(size, True), 490)
        if len(rows) <= 2:
            break
    if len(rows) == 1 and len(title.split()) > 1:
        words = title.split()
        cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        rows = [" ".join(words[:cut]), " ".join(words[cut:])]
    return Text(tuple(rows), 322, 218, size, round(size * .89), True)


def speech(text):
    for size in (30, 28, 26):
        rows = wrap(text, font(size), 500)
        if len(rows) <= 5:
            break
    space = round(size * 1.24)
    return Text(tuple(rows), 322, 603 - (len(rows) - 1) * space, size, space)


@dataclass(frozen=True)
class Shot:
    positions: dict
    seated: frozenset
    chairs: frozenset
    speech: Text
    scene: dict


def make_shots(scenes):
    """Mantiene reparto, posición y postura a lo largo de un mismo plano."""
    first = 0
    shots = []
    while first < len(scenes):
        place = scenes[first]["lugar"]
        names = []
        last = first
        for scene in scenes[first:]:
            name = scene["personaje"]
            if scene["lugar"] != place or (name not in names and len(names) == 3):
                break
            if name not in names:
                names.append(name)
            last += 1
        # Orden fijo y Manolo reconocible cuando comparte plano.
        names.sort(key=tuple(CAST).index)
        positions = dict(zip(names, SLOTS[len(names)]))
        segment = scenes[first:last]
        first_postures = {}
        for scene in segment:
            if scene["accion"] in {"sentarse", "levantarse", "caminar"}:
                first_postures.setdefault(scene["personaje"], scene["accion"])
        seated = {
            name for name in names
            if first_postures.get(name) == "levantarse"
            or (place in SEATED and name not in first_postures)
        }
        chairs = frozenset(seated.union(
            scene["personaje"] for scene in segment if scene["accion"] == "sentarse"
        ))
        for scene in segment:
            shots.append(Shot(positions, frozenset(seated), chairs, speech(scene["texto"]), scene))
            if scene["accion"] == "sentarse":
                seated.add(scene["personaje"])
            if scene["accion"] in {"levantarse", "caminar"}:
                seated.discard(scene["personaje"])
        first = last
    return tuple(shots)


def plant(d, x, y, leaves):
    box(d, (x - 26, y - 51, x + 26, y), "#c38863", 7)
    line(d, [(x, y - 50), (x, y - 116)], "#485c45", 5)
    d.ellipse((x - 42, y - 115, x - 1, y - 91), fill=leaves, outline=INK, width=2)
    d.ellipse((x - 4, y - 135, x + 36, y - 110), fill=leaves, outline=INK, width=2)
    d.ellipse((x + 1, y - 95, x + 34, y - 73), fill=leaves, outline=INK, width=2)


def room_set(place, positions, printer_story):
    _, wall, floor, accent = ROOMS[place]
    im = Image.new("RGB", (W, H), wall)
    d = ImageDraw.Draw(im)
    rnd = random.Random(30 + tuple(ROOMS).index(place))
    d.rectangle((0, 1054, W, H), fill=floor)
    d.rectangle((0, 1051, W, 1069), fill=accent)
    line(d, [(0, 1060), (W, 1060)], INK, 3)
    for x in range(-60, W + 140, 132):
        line(d, [(x, 1070), (322 + (x - 322) * 1.32, H)], accent, 2)
    for _ in range(1650):
        x, y = rnd.randrange(W), rnd.randrange(22, H)
        d.point((x, y), fill=floor if y < 1050 else wall)
    d.rectangle((0, 0, W, 16), fill=RED)
    line(d, [(38, 375), (606, 375)], accent, 2)

    if place == "reunion":
        box(d, (73, 414, 642, 666), "#b28c65", 10)
        box(d, (83, 425, 631, 652), "#436157", 4)
        for i, (height, color) in enumerate(((26, "#d4c094"), (54, "#b7c8ac"), (35, "#d4c094"))):
            x = 113 + 36 * i
            d.rectangle((x, 529 - height, x + 21, 529), fill=color)
        for y in (470, 489, 509):
            line(d, [(523, y), (607 - (y % 3) * 12, y)], "#cbd2b6", 3)
        plant(d, 666, 954, "#719071")
    elif place == "oficina":
        box(d, (35, 426, 264, 650), "#b2c9c4", 7)
        for x, y, height in ((48, 601, 43), (89, 591, 58), (137, 608, 40), (178, 579, 72), (215, 572, 90)):
            d.rectangle((x, y - height, x + 25, 641), fill="#a2aaa0")
        line(d, [(147, 429), (147, 646)], INK, 4)
        line(d, [(38, 528), (261, 528)], INK, 4)
        box(d, (580, 599, 710, 934), "#b5a281", 6)
        for y in range(644, 919, 68):
            line(d, [(588, y), (705, y)], INK, 3)
            box(d, (628, y + 10, 666, y + 19), "#e8d8ae", 3, 2)
        plant(d, 57, 926, "#7b9270")
    elif place == "cafe":
        box(d, (404, 738, 704, 906), "#a27d67")
        box(d, (431, 571, 608, 747), "#746d5e", 13)
        box(d, (449, 588, 586, 635), "#302e2a", 9)
        ellipse(d, (539, 603, 551, 615), "#e8aa73", 0)
        ellipse(d, (559, 603, 571, 615), "#c2bd81", 0)
        box(d, (461, 650, 571, 728), "#bdb29a", 6)
        line(d, [(482, 664), (548, 664)], INK, 5)
        box(d, (491, 689, 533, 723), PAPER, 5)
        line(d, [(45, 766), (195, 766)], "#986b50", 8)
        for x in (70, 113, 156):
            box(d, (x, 737, x + 19, 764), "#d8b29a", 4, 2)
        plant(d, 70, 986, "#829171")
    elif place == "rrhh":
        box(d, (68, 420, 644, 670), "#b4977f", 10)
        for x, y, color in ((104, 463, "#f5dd9e"), (225, 491, PAPER), (477, 460, "#ebc7a6"), (563, 510, "#e5dda7")):
            box(d, (x, y, x + 61, y + 79), color, 3, 2)
            ellipse(d, (x + 27, y + 5, x + 34, y + 12), RED, 0)
            for dy in (27, 38, 49):
                line(d, [(x + 9, y + dy), (x + 50, y + dy)], "#76664e", 2)
        plant(d, 652, 923, "#8c9783")
    elif place == "recepcion":
        box(d, (70, 734, 231, 891), "#89967c")
        box(d, (59, 812, 250, 859), "#b2b58a", 10)
        for x in (80, 227):
            line(d, [(x, 852), (x, 894)], INK, 8)
        for x in (123, 584):
            box(d, (x, 423, x + 78, 529), "#bc9978", 5)
            box(d, (x + 8, 431, x + 70, 521), "#c3cbbb", 4, 2)
            line(d, [(x + 13, 506), (x + 44, 465), (x + 65, 495)], "#76947b", 6)
        plant(d, 659, 979, "#728770")
    else:
        for x in positions:
            box(d, (x - 88, 629, x + 88, 933), "#c2d4d7", 12)
            line(d, [(x - 84, 654), (x + 84, 654)], "#809ca6", 2)
            for i, color in enumerate(("#a05c56", "#ba9661", "#6f8d76")):
                ellipse(d, (x - 74 + 15 * i, 639, x - 67 + 15 * i, 646), color, 0)
        for x in (635, 658, 681):
            line(d, [(x, 434 - (x - 635) * .19), (x, 441)], accent, 5)
    if printer_story and place in {"oficina", "reunion", "rrhh"}:
        printer(d, 633, 680 if place == "oficina" else 749)
    return im


def chair(d, x):
    box(d, (x - 58, 810, x + 58, 934), "#7b8886", 22)
    line(d, [(x, 925), (x, 1019), (x - 30, 1025)], INK, 6)
    line(d, [(x, 1019), (x + 30, 1025)], INK, 6)


def laptop(d, x):
    box(d, (x - 48, 894, x + 48, 941), "#9da8aa", 8)
    box(d, (x - 53, 939, x + 53, 950), "#adae9e", 4, 2)
    line(d, [(x - 9, 916), (x, 921), (x + 9, 916)], "#eee1b5", 3)


def printer(d, x, y):
    box(d, (x - 54, y + 67, x + 61, y + 79), "#b89571", 5)
    box(d, (x - 46, y + 5, x + 51, y + 69), "#b2b7a9", 10)
    box(d, (x - 36, y + 17, x + 41, y + 42), "#797f74", 5)
    box(d, (x - 27, y - 18, x + 24, y + 15), PAPER, 3, 2)
    for offset in (-10, -3, 4):
        line(d, [(x - 18, y + offset), (x + 13, y + offset)], "#9b8a73", 2)
    box(d, (x - 21, y + 39, x + 28, y + 60), PAPER, 4, 2)
    ellipse(d, (x + 43, y + 47, x + 48, y + 52), RED, 0)


def desk(d, place, positions):
    left, right = min(positions) - 100, max(positions) + 99
    wood = "#b49272" if place != "remoto" else "#a5a190"
    for x in (left + 25, right - 26):
        box(d, (x - 5, 996, x + 6, 1047), wood, 4)
    box(d, (left + 17, 957, right - 18, 1021), wood, 3)
    for x in range(left + 32, right - 22, 38):
        line(d, [(x, 967), (x, 1015)], "#9b795d", 2)
    box(d, (left, 948, right, 966), "#cfad84", 5)
    line(d, [(left + 7, 956), (right - 7, 956)], "#edcfa2", 2)


def smooth(value):
    x = min(1.0, max(0.0, value))
    return x * x * (3 - 2 * x)


def hand_positions(action, x, y, t, emphasis, direction, reach, stride):
    """Dos brazos, cada uno con hombro, codo y muñeca móviles."""
    hands = []
    for side in (-1, 1):
        palm = (x + side * (44 + emphasis * 10), y + 78 - emphasis * 16)
        elbow = (x + side * (59 + emphasis * 9), y + 48)
        if action == "caminar":
            palm = (x + side * 47 + stride * side, y + 75 - abs(stride) * .35)
        elif action == "senalar" and side == direction:
            palm = (x + side * (55 + 53 * reach), y + 54 - reach * 74)
            elbow = (x + side * 77, y + 38 - 26 * reach)
        elif action in {"encogerse", "sorprenderse"}:
            palm = (x + side * (52 + 39 * reach), y + 67 - 68 * reach)
            elbow = (x + side * (62 + 20 * reach), y + 46)
        elif action == "teclear":
            palm = (x + side * 26, 943 - abs(math.sin(t * 15 + side * 2)) * 11)
            elbow = (x + side * 58, (y + 940) / 2)
        elif action == "beber" and side == direction:
            palm = (x + side * (69 - 63 * reach), y + 72 - 93 * reach)
            elbow = (x + side * 73, y + 52 - 39 * reach)
        elif action == "entregar" and side == direction:
            palm = (x + side * (49 + 66 * reach), y + 74 - 24 * reach)
            elbow = (x + side * (59 + 14 * reach), y + 48)
        elif action == "enfadarse":
            palm = (x + side * (50 + 21 * reach), y + 66 - 48 * reach)
            elbow = (x + side * (54 + 10 * reach), y + 47)
        elif action == "reirse":
            palm = (x + side * (34 + 10 * reach), y + 61)
            elbow = (x + side * (58 + 7 * reach), y + 44)
        elif action == "hablar" and side == direction:
            palm = (x + side * (54 + emphasis * 19), y + 71 - emphasis * 40)
        hands.append(((x + side * 40, y + 17), elbow, palm))
    return hands


def profile(d, x, y, skin, hair, feature):
    if feature in {"gafas", "pelo_rizado"}:
        ellipse(d, (x - 56, y - 55, x + 56, y + 62), hair, 4)
    for side in (-1, 1):
        ex = x + side * 46
        ellipse(d, (ex - 8, y - 4, ex + 8, y + 13), skin, 3)
    ellipse(d, (x - 48, y - 46, x + 48, y + 50), skin, 4)
    if feature == "barba":
        d.polygon([(x - 42, y - 23), (x - 46, y - 43), (x - 29, y - 53),
                   (x - 14, y - 51), (x + 6, y - 61), (x + 30, y - 49),
                   (x + 41, y - 35), (x + 45, y - 19), (x + 18, y - 32),
                   (x - 12, y - 25)], fill=hair, outline=INK, width=3)
        d.arc((x - 35, y - 13, x + 35, y + 42), 25, 155, fill="#a77c5e", width=4)
    elif feature in {"gafas", "pelo_rizado", "sudadera"}:
        d.pieslice((x - 48, y - 51, x + 48, y + 32), 180, 335, fill=hair, outline=INK, width=3)
        if feature == "pelo_rizado":
            for dx, dy in ((-37, -34), (-22, -45), (-4, -48), (16, -43), (34, -35)):
                ellipse(d, (x + dx - 11, y + dy - 11, x + dx + 11, y + dy + 11), hair, 2)
    else:
        d.pieslice((x - 48, y - 47, x + 48, y + 30), 176, 339, fill=hair, outline=INK, width=3)
        if feature == "corbata":
            line(d, [(x - 23, y - 37), (x + 30, y - 31)], "#c8bbb0", 3)


def draw_mouth(d, x, y, amplitude, viseme, emotion):
    if amplitude <= .04 or viseme == "cerrada":
        ends = y - 4 if emotion == "alegre" else y
        middle = y - 3 if emotion == "enfadado" else y + 1
        line(d, [(x - 12, ends), (x, middle), (x + 12, ends)], width=3)
    else:
        width = 15
        height = 3 + amplitude * 14
        if viseme == "redonda":
            width, height = 8, height + 3
        elif viseme in {"estrecha", "dientes"}:
            width, height = 17, 2 + amplitude * 7
        elif viseme == "abierta":
            height += 3
        ellipse(d, (x - width, y - height / 2, x + width, y + height / 2), INK, 0)
        if viseme == "dientes" and height > 5:
            line(d, [(x - width + 4, y - 1), (x + width - 4, y - 1)], "#fff1d2", 2)
        elif height > 12:
            ellipse(d, (x - width / 2, y + 2, x + width / 2, y + height / 2 - 1), "#b8665e", 0)


def draw_face(d, name, x, y, t, emotion, look, mouth, viseme):
    _, skin, hair, _, feature = CAST[name]
    profile(d, x, y, skin, hair, feature)
    blink = (t + tuple(CAST).index(name) * .67) % (3.53 if name == "Manolo" else 4.07) < .108
    eye_y = y + 1
    for side in (-1, 1):
        eye_x = x + side * 17
        if feature == "gafas":
            ellipse(d, (eye_x - 14, eye_y - 11, eye_x + 14, eye_y + 12), skin, 3)
        if blink or emotion == "alegre":
            d.arc((eye_x - 7, eye_y - 2, eye_x + 7, eye_y + 6), 185, 355, fill=INK, width=3)
        else:
            radius = 5 if emotion == "sorprendido" else 4
            ellipse(d, (eye_x + look - radius, eye_y - radius, eye_x + look + radius, eye_y + radius), INK, 0)
            if emotion in {"cansado", "preocupado"} or name == "Manolo":
                d.arc((eye_x - 8, eye_y - 3, eye_x + 8, eye_y + 9), 28, 152, fill="#946d57", width=2)
        brow_y = eye_y - (15 if emotion in {"sorprendido", "preocupado"} else 11)
        slant = {
            "enfadado": -6, "preocupado": 5, "ironico": side * 3, "nervioso": 4,
        }.get(emotion, 0)
        line(d, [(eye_x - 9, brow_y - side * slant), (eye_x + 8, brow_y + side * slant)], width=3)
    if feature == "gafas":
        line(d, [(x - 5, eye_y), (x + 5, eye_y)], width=3)
    if feature == "bigote":
        d.arc((x - 19, y + 6, x + 1, y + 21), 201, 358, fill=hair, width=5)
        d.arc((x - 1, y + 6, x + 19, y + 21), 182, 339, fill=hair, width=5)
    draw_mouth(d, x, y + 24, mouth, viseme, emotion)


def body(d, name, x, y, action, pose, t, reach, stride, direction, mouth, viseme, emotion, computer):
    shirt, skin, _, shoes, feature = CAST[name]
    # Rodillas y tobillos recorren fases opuestas en la marcha.
    for side in (-1, 1):
        hip = x + side * 22
        knee = (hip + side * 18 * pose + side * stride * .72, y + 139 - 24 * pose)
        ankle = (hip + side * 14 * pose + side * stride, 1028 - max(0, side * stride) * .42)
        points = [(hip, y + 81), knee, ankle]
        line(d, points, INK, 20)
        line(d, points, shoes, 13)
        box(d, (ankle[0] - 13, ankle[1] - 4, ankle[0] + 21, ankle[1] + 11), shoes, 6)
    box(d, (x - 47, y, x + 47, y + 91), shirt, 22, 4)
    box(d, (x - 14, y - 18, x + 14, y + 10), skin, 6, 3)
    if feature == "corbata":
        d.polygon([(x, y + 15), (x - 8, y + 30), (x, y + 66), (x + 8, y + 30)],
                  fill="#a55352", outline=INK, width=2)
    elif feature in {"barba", "gafas", "bigote"}:
        line(d, [(x - 18, y + 7), (x, y + 25), (x + 18, y + 7)], width=3)
        box(d, (x + 14, y + 37, x + 35, y + 48), "#e1bc83", 3, 2)
    elif feature == "sudadera":
        line(d, [(x - 13, y + 13), (x - 10, y + 38)], "#ecce9e", 3)
        line(d, [(x + 13, y + 13), (x + 10, y + 38)], "#ecce9e", 3)
    elif feature == "pelo_rizado":
        ellipse(d, (x + 18, y + 29, x + 32, y + 43), "#e2b79a", 2)

    if computer:
        laptop(d, x)
    emphasis = min(1, mouth * .6 + .25 * (1 + math.sin(t * 5.2)))
    arms = hand_positions(action, x, y, t, emphasis, direction, reach, stride)
    for shoulder, elbow, palm in arms:
        line(d, [shoulder, elbow, palm], INK, 18)
        line(d, [shoulder, elbow, palm], shirt, 11)
        ellipse(d, (palm[0] - 9, palm[1] - 9, palm[0] + 9, palm[1] + 9), skin, 3)
    nod = math.sin(t * 11) * 8 * reach if action in {"asentir", "reirse"} else 0
    lean = direction * (5 if action in {"mirar", "caminar"} else 2) * reach
    draw_face(d, name, x + lean, y - 60 + nod, t, emotion, 3 * direction, mouth, viseme)
    return arms[1 if direction > 0 else 0][-1]


def cup(d, x, y):
    outline = [(x - 18, y - 18), (x + 18, y - 18), (x + 13, y + 20), (x - 13, y + 20)]
    d.polygon(outline, fill="#c69e75", outline=INK, width=3)
    box(d, (x - 20, y - 21, x + 20, y - 13), "#514338", 3, 2)
    d.polygon([(x - 16, y - 3), (x + 16, y - 3), (x + 15, y + 9), (x - 15, y + 9)],
              fill="#86654a", outline=INK, width=2)


def document(d, x, y):
    d.polygon([(x - 14, y - 16), (x + 20, y - 11), (x + 14, y + 17), (x - 20, y + 11)],
              fill=PAPER, outline=INK, width=2)
    for offset in (-4, 4):
        line(d, [(x - 10, y + offset), (x + 10, y + offset + 2)], "#a4947f", 2)


REACTIONS = {"senalar": "preocupado", "sorprenderse": "sorprendido", "reirse": "alegre",
             "enfadarse": "nervioso", "encogerse": "ironico", "entregar": "sorprendido"}
FACE_ACTIONS = {"reirse": "alegre", "enfadarse": "enfadado", "sorprenderse": "sorprendido"}
BRAND = Text(("MANOLO SIN FILTRO",), 322, 152, 31, 32, True)


class Renderer:
    def __init__(self, episode):
        self.title = main_title(episode["titulo"])
        self.shots = make_shots(episode["escenas"])
        self.by_identity = {id(shot.scene): shot for shot in self.shots}
        self.printer_story = "impresora" in episode.get("premisa", "").casefold()
        self.locations = {
            place: Text((location.upper(),), 322, 263, 65, 65, True)
            for place, (location, *_palette) in ROOMS.items()
            if any(shot.scene["lugar"] == place for shot in self.shots)
        }
        self.backdrops = {}
        for shot in self.shots:
            place = shot.scene["lugar"]
            positions = tuple(shot.positions.values())
            key = place, positions
            if key not in self.backdrops:
                background = room_set(place, positions, self.printer_story)
                d = ImageDraw.Draw(background)
                box(d, (185, 132, 459, 171), PAPER, 12, 2)
                BRAND.paint(d, (RED,))
                self.backdrops[key] = background

    def _shot(self, cue):
        shot = self.by_identity.get(id(cue.scene))
        if shot is not None:
            return shot
        index = getattr(cue, "index", None)
        if isinstance(index, int) and 0 <= index < len(self.shots) and self.shots[index].scene == cue.scene:
            return self.shots[index]
        return next(shot for shot in self.shots if shot.scene == cue.scene)

    def layout_diagnostics(self):
        labels = [("serie", BRAND), ("titulo", self.title)]
        labels += [(place, label) for place, label in self.locations.items()]
        labels += [(f"turno {i}", shot.speech) for i, shot in enumerate(self.shots, 1)]
        reports = [
            {"tipo": name, "caja": list(label.bounds()), "fuente_px": label.size}
            for name, label in labels
        ]
        left, top, right, bottom = SAFE
        overflow = [
            report for report in reports
            if report["caja"][0] < left or report["caja"][1] < top
            or report["caja"][2] > right or report["caja"][3] > bottom
            or (report["tipo"].startswith("turno") and report["caja"][1] < 394)
            or (report["tipo"] == "titulo" and report["caja"][3] > 358)
        ]
        return {
            "ok": not overflow,
            "texto_en_zona_segura": not overflow,
            "zona_segura": list(SAFE),
            "min_tamano_fuente": min(label.size for _, label in labels),
            "rotulos": reports,
            "desbordes": overflow,
        }

    def character_box(self, cue, frame_index):
        x = self._shot(cue).positions[cue.scene["personaje"]]
        return max(0, x - 145), 645, min(W, x + 145), 1040

    def frame(self, cue, frame_index, mouth):
        shot = self._shot(cue)
        scene = shot.scene
        place, speaker, action = scene["lugar"], scene["personaje"], scene["accion"]
        x = shot.positions[speaker]
        others = [name for name in shot.positions if name != speaker]
        listener = min(others, key=lambda name: abs(shot.positions[name] - x), default=speaker)
        listener_x = shot.positions[listener]
        direction = 1 if listener_x >= x else -1
        if (self.printer_story and place in {"oficina", "reunion", "rrhh"}
                and action in {"mirar", "senalar"} and "impresora" in scene["texto"].casefold()):
            direction = 1
        age = (frame_index - cue.start_frame) / FPS
        time = frame_index / FPS
        progress = (frame_index - cue.start_frame) / max(1, cue.speech_end_frame - cue.start_frame - 1)
        reach = smooth(age * 5) * (1 - smooth((progress - .78) * 3.8))
        if frame_index >= cue.speech_end_frame:
            mouth = 0.0
        if action == "beber":
            # La taza se aproxima durante la frase y llega a los labios en el relevo.
            after = (frame_index - cue.speech_end_frame) / FPS
            reach = .65 * smooth(age * 3.2) + .16 * smooth(after * 6)
        visemes = getattr(cue, "visemes", ())
        index = frame_index - cue.start_frame
        viseme = visemes[index] if 0 <= index < len(visemes) else "neutra"
        positions = tuple(shot.positions.values())
        frame = self.backdrops[(place, positions)].copy()
        d = ImageDraw.Draw(frame)
        if frame_index < 4 * FPS:
            colors = (INK, RED, INK) if len(self.title.rows) > 1 else (INK,)
            self.title.paint(d, colors)
        else:
            self.locations[place].paint(d)
        # Mientras se mueve el personaje, el lugar y la cámara permanecen fijos.
        anchor = x
        hand = (x, 900)
        held_by_listener = hand
        for slot in (shot.positions[name] for name in shot.chairs):
            chair(d, slot)
        for name, slot in shot.positions.items():
            speaking = name == speaker
            pose = float(name in shot.seated)
            if speaking and action in {"sentarse", "levantarse", "caminar"}:
                target = float(action == "sentarse")
                pose += (target - pose) * smooth(age * 2.4)
            gesture = action if speaking else "mirar"
            if action == "entregar" and name == listener and not speaking:
                gesture = "entregar"
            orientation = direction if speaking else (1 if x >= slot else -1)
            walking = speaking and action == "caminar"
            stride = (math.sin(age * 12) * 32 * reach) if walking else 0
            move = direction * (smooth(progress) - .5) * 72 if walking else 0
            y = 804 + 39 * pose + 2 * math.sin(time * 2.5 + slot)
            if walking:
                y -= abs(stride) * .23
            emotion = scene.get("emocion", "neutro") if speaking else "neutro"
            if speaking and emotion == "neutro":
                emotion = FACE_ACTIONS.get(action, "cansado" if name == "Manolo" else "neutro")
            if not speaking and .24 < progress < .77:
                emotion = REACTIONS.get(action, "cansado" if name == "Manolo" else "neutro")
            computer = place in DESKS and not walking
            if walking and place in DESKS:
                laptop(d, slot)
            palm = body(d, name, slot + move, y, gesture, pose, time, reach, stride, orientation,
                        mouth if speaking else 0.0, viseme if speaking else "cerrada", emotion, computer)
            if speaking:
                anchor, hand = slot + move, palm
            if name == listener:
                held_by_listener = palm
        if action == "beber":
            cup(d, hand[0] + direction * 7, hand[1] - 13)
        if action == "entregar":
            transfer = smooth((progress - .35) * 3.2) if listener != speaker else 0
            document(d, hand[0] + (held_by_listener[0] - hand[0]) * transfer,
                     hand[1] + (held_by_listener[1] - hand[1]) * transfer - 10)
        if place in DESKS:
            desk(d, place, positions)
        self._balloon(d, shot.speech, anchor)
        return frame

    @staticmethod
    def _balloon(d, text, anchor):
        left, top, right, bottom = text.bounds()
        width = max(99, max(322 - left, right - 322) + 32)
        tail = max(322 - width + 26, min(322 + width - 26, anchor))
        box(d, (322 - width + 3, top - 12, 322 + width + 3, bottom + 21), "#766c5b", 20, 0)
        box(d, (322 - width, top - 16, 322 + width, bottom + 16), PAPER, 20, 4)
        points = [(tail - 14, bottom + 14), (anchor, 662), (tail + 15, bottom + 14)]
        d.polygon(points, fill=PAPER)
        line(d, points, width=4)
        text.paint(d)
