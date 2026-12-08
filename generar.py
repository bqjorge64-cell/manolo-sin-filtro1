"""Generación, validación e historial de guiones originales de Manolo."""

import argparse
import hashlib
import json
import logging
import math
import os
import re
import time
import unicodedata
from collections import deque
from datetime import date
from difflib import SequenceMatcher
from itertools import groupby
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PERSONAJES = ("Manolo", "Jefe", "Laura", "RRHH", "Becario", "Cliente")
LUGARES = ("reunion", "oficina", "cafe", "recepcion", "rrhh", "remoto")
ACCIONES = (
    "hablar", "senalar", "encogerse", "teclear", "caminar", "sentarse", "levantarse",
    "beber", "enfadarse", "reirse", "sorprenderse", "asentir", "entregar", "mirar",
)
EMOCIONES = (
    "neutro", "cansado", "enfadado", "alegre", "sorprendido", "nervioso", "ironico",
    "preocupado",
)
CIERRE = "Y mañana, otra vez la misma mierda."
AVISO_IA = "Contenido generado con IA."
MAX_ESCENAS = 34
MAX_PALABRAS = 410
MAX_TEXTO = 170
API = "https://generativelanguage.googleapis.com/v1beta/"
# Los dos precios de texto figuran como gratuitos en la tabla de Free Tier.
# Los alias móviles pueden cambiar de precio, modalidad o versión sin aviso.
MODELOS_GRATUITOS = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3-flash-preview",
)
TRANSITORIOS = {408, 429, 500, 502, 503, 504}
LOG = logging.getLogger(__name__)


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto).casefold()
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in texto if not unicodedata.combining(c))))


def contar_palabras(episodio):
    return sum(len(escena["texto"].split()) for escena in episodio["escenas"])


def campo_texto(objeto, campo, minimo, maximo):
    valor = objeto.get(campo)
    if not isinstance(valor, str) or any(unicodedata.category(c).startswith("C") for c in valor):
        raise ValueError(f"El campo {campo} debe ser texto de una sola línea.")
    valor = " ".join(valor.split())
    if not minimo <= len(valor) <= maximo:
        raise ValueError(f"El campo {campo} debe tener entre {minimo} y {maximo} caracteres.")
    return valor


def validate_episode(episode):
    """Devuelve un guion normalizado y comprueba la compatibilidad con el motor 2D."""
    if not isinstance(episode, dict):
        raise ValueError("El episodio debe ser un objeto JSON.")
    listo = {
        "titulo": campo_texto(episode, "titulo", 3, 58),
        "descripcion": campo_texto(episode, "descripcion", 12, 260),
        "premisa": campo_texto(episode, "premisa", 12, 220),
        "giro": campo_texto(episode, "giro", 12, 220),
        "remate": campo_texto(episode, "remate", 12, 170),
    }
    hashtags = episode.get("hashtags")
    if not isinstance(hashtags, list) or not 2 <= len(hashtags) <= 6:
        raise ValueError("Se necesitan entre dos y seis hashtags.")
    if any(not isinstance(tag, str) or not re.fullmatch(r"#\w{2,34}", tag) or not normalizar(tag) for tag in hashtags):
        raise ValueError("Cada hashtag debe comenzar con # y contener letras, números o guiones bajos.")
    if len({normalizar(tag) for tag in hashtags}) != len(hashtags):
        raise ValueError("Hay hashtags repetidos.")
    listo["hashtags"] = hashtags.copy()
    if AVISO_IA.casefold() not in listo["descripcion"].casefold():
        recortada = listo["descripcion"][: 259 - len(AVISO_IA)]
        if recortada != listo["descripcion"]:
            recortada = recortada.rsplit(" ", 1)[0].rstrip(" ,;:") + "."
        listo["descripcion"] = f"{recortada} {AVISO_IA}"

    escenas = episode.get("escenas")
    if not isinstance(escenas, list) or not 6 <= len(escenas) <= MAX_ESCENAS:
        raise ValueError(f"Un episodio necesita entre 6 y {MAX_ESCENAS} intervenciones.")
    listo["escenas"] = []
    for i, escena in enumerate(escenas, 1):
        try:
            listo["escenas"].append(validar_escena(escena))
        except ValueError as error:
            raise ValueError(f"Intervención {i}. {error}") from error
    reparto = {escena["personaje"] for escena in listo["escenas"]}
    if not 2 <= len(reparto) <= 4 or "Manolo" not in reparto:
        raise ValueError("El episodio debe contar con Manolo y entre uno y tres personajes secundarios.")
    for _, bloque in groupby(listo["escenas"], key=lambda escena: escena["lugar"]):
        if len({escena["personaje"] for escena in bloque}) > 3:
            raise ValueError("Un mismo bloque de lugar admite hasta tres personajes.")
    cierre = listo["escenas"][-1]
    if cierre["personaje"] != "Manolo" or not termina_con_cierre(normalizar(cierre["texto"])):
        raise ValueError("La frase de Manolo debe cerrar el episodio.")
    if contar_palabras(listo) > MAX_PALABRAS:
        raise ValueError(f"El guion supera el máximo de {MAX_PALABRAS} palabras habladas.")
    return listo


def validar_escena(escena):
    if not isinstance(escena, dict):
        raise ValueError("Cada intervención debe ser un objeto JSON.")
    texto = campo_texto(escena, "texto", 1, MAX_TEXTO)
    if not any(c.isalpha() for c in texto) or len(texto.split()) > 25 or max(map(len, texto.split())) > 30:
        raise ValueError("El bocadillo debe tener como máximo 25 palabras, ninguna de más de 30 caracteres.")
    opciones = {"lugar": LUGARES, "personaje": PERSONAJES, "accion": ACCIONES, "emocion": EMOCIONES}
    limpio = {"texto": texto}
    for campo, validos in opciones.items():
        valor = escena.get(campo, "neutro" if campo == "emocion" else None)
        if valor not in validos:
            raise ValueError(f"Valor desconocido para {campo}.")
        limpio[campo] = valor
    if limpio["lugar"] == "cafe" and limpio["accion"] == "teclear":
        raise ValueError("La cafetería carece de teclado para esta acción.")
    return limpio


def termina_con_cierre(linea):
    firma = normalizar(CIERRE)
    return linea == firma or linea.endswith(" " + firma)


def lineas_originalidad(episode):
    firma = normalizar(CIERRE)
    lineas = []
    for escena in episode["escenas"]:
        linea = normalizar(escena["texto"])
        if termina_con_cierre(linea):
            linea = linea.removesuffix(firma).strip()
        if linea:
            lineas.append(linea)
    return lineas


def history_record(episode):
    lineas = lineas_originalidad(episode)
    huella = hashlib.sha256("\n".join(lineas).encode("utf-8")).hexdigest()
    return {
        "id": huella,
        **{campo: episode[campo] for campo in ("titulo", "premisa", "giro", "remate")},
        "lineas": lineas,
    }


def read_history(path):
    ruta = Path(path)
    if not ruta.exists():
        return []
    registro = json.loads(ruta.read_text(encoding="utf-8"))
    if isinstance(registro, dict):
        registro = registro.get("episodios")
    if not isinstance(registro, list):
        raise ValueError("El historial debe contener una lista de episodios.")
    for entrada in registro:
        if not isinstance(entrada, dict) or not all(isinstance(entrada.get(c), str) for c in ("id", "titulo")):
            raise ValueError("El historial contiene una entrada sin id o título válido.")
        for campo in ("premisa", "giro", "remate"):
            if not isinstance(entrada.get(campo, ""), str):
                raise ValueError(f"El historial contiene un valor inválido en {campo}.")
        if not isinstance(entrada.get("lineas", []), list) or any(
            not isinstance(linea, str) for linea in entrada.get("lineas", [])
        ):
            raise ValueError("El historial contiene líneas de diálogo inválidas.")
    return registro


def parecido(texto, anterior):
    if not texto or not anterior:
        return False
    if texto == anterior:
        return True
    palabras, previas = set(texto.split()), set(anterior.split())
    if min(len(palabras), len(previas)) < 5:
        return False
    comun = len(palabras & previas) / len(palabras | previas)
    return comun >= 0.72 or SequenceMatcher(None, texto, anterior).ratio() >= 0.87


def check_originality(episode, history):
    """Rechaza coincidencias de título, argumento, giro, remate y diálogo con el archivo local."""
    nuevo = history_record(episode)
    campos = ("titulo", "premisa", "giro", "remate")
    campos_nuevos = {c: normalizar(nuevo[c]) for c in campos}
    lineas_nuevas = {linea for linea in nuevo["lineas"] if len(linea.split()) >= 8}
    for anterior in history:
        if nuevo["id"] == anterior["id"]:
            raise ValueError("Diálogo completo repetido en el historial.")
        for campo in campos:
            if parecido(campos_nuevos[campo], normalizar(anterior.get(campo, ""))):
                raise ValueError(f"Coincidencia de {campo} con un episodio del historial.")
        repetidas = lineas_nuevas.intersection(anterior.get("lineas", []))
        if len(repetidas) >= 2 or any(len(linea.split()) >= 12 for linea in repetidas):
            raise ValueError("Hay líneas de diálogo repetidas en el historial.")
    return nuevo


def guardar_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_episode(episode, output_dir):
    episode = validate_episode(episode)
    salida = Path(output_dir)
    salida.mkdir(parents=True, exist_ok=True)
    guardar_json(salida / "episodio.json", episode)
    guion = "\n".join(escena["texto"] for escena in episode["escenas"])
    (salida / "guion.txt").write_text(guion + "\n", encoding="utf-8")
    episodio_id = history_record(episode)["id"]
    metadata = {
        "id": episodio_id,
        "episodio_id": episodio_id,
        "titulo": episode["titulo"],
        "descripcion": episode["descripcion"],
        "hashtags": episode["hashtags"],
        "generado_con_ia": True,
    }
    guardar_json(salida / "metadata.json", metadata)


def esquema():
    opciones = {"lugar": LUGARES, "personaje": PERSONAJES, "accion": ACCIONES, "emocion": EMOCIONES}
    texto = {"type": "string"}
    linea = {campo: {"type": "string", "enum": list(valores)} for campo, valores in opciones.items()}
    linea["texto"] = texto
    propiedades = {campo: texto for campo in ("titulo", "descripcion", "premisa", "giro", "remate")}
    propiedades["hashtags"] = {"type": "array", "items": texto}
    propiedades["escenas"] = {
        "type": "array",
        "items": {"type": "object", "properties": linea, "required": list(linea)},
    }
    return {"type": "object", "properties": propiedades, "required": list(propiedades)}


def contexto_historial(history):
    campos = ("titulo", "premisa", "giro", "remate")
    recientes = [{c: item.get(c, "") for c in campos} for item in history[-12:]]
    return json.dumps(recientes, ensure_ascii=False)


INSTRUCCIONES = f"""Escribe un episodio original de la comedia animada española Manolo Sin Filtro.
Manolo García, 43 años, es sarcástico, cansado y directo. Jefe confunde burocracia con liderazgo;
Laura es práctica; RRHH habla con diplomacia; Becario resuelve problemas sin querer;
Cliente exige resultados contradictorios. Conserva sus voces narrativas.
Diálogos cotidianos de España, con ironía, interrupciones breves y humor absurdo de oficina.
Abre con un gancho hablado. Presenta el conflicto, sube las apuestas, da un giro concreto y remata.
Termina con Manolo diciendo exactamente «{CIERRE}» al final de su último turno.
Usa de 2 a 4 personajes por episodio y como máximo 3 por bloque continuo de lugar.
Usa el mismo lugar durante varios turnos si la acción sigue allí. Evita entradas y salidas gratuitas.
Cada entrada es una intervención hablada. Usa emociones y acciones que correspondan a lo que ocurre.
Para teclear, usa oficina, reunion, rrhh, recepcion o remoto: en cafe no hay teclado.
Alterna gestos significativos con pausas visuales; no repitas el mismo gesto en turnos consecutivos.
No incluyas acotaciones entre paréntesis, emojis, URLs ni onomatopeyas que alarguen las voces.
Escribe con letras los números que se pronuncien. Cada texto debe tener hasta 25 palabras y 170 caracteres.
Pon un título de hasta 58 caracteres y una descripción para TikTok de hasta 100 caracteres.
En la descripción, escribe un gancho concreto en una frase y guarda la sorpresa del remate.
Añade tres hashtags específicos del chiste: su situación, su objeto o su tema en la oficina.
Evita etiquetas genéricas como #FYP, #ParaTi y #Viral. El sistema añade la marca y el género.
Escribe premisa y giro de 12 a 220 caracteres y remate de 12 a 170. Describe el chiste específico de cierre en remate,
sin copiar la frase recurrente de Manolo. No copies guiones, marcas o personajes ajenos.
Escribe premisa, giro y remate suficientemente específicos para reconocer una historia repetida.
"""


class Gemini:
    def __init__(self, key=None, model=None, *, opener=urlopen, sleep=time.sleep):
        self.key = key if key is not None else os.getenv("GEMINI_API_KEY")
        if not self.key:
            raise RuntimeError("Falta el secreto GEMINI_API_KEY de un proyecto de Google AI Studio gratuito.")
        preferido = (model or os.getenv("GEMINI_MODEL", "")).removeprefix("models/")
        if preferido and preferido not in MODELOS_GRATUITOS:
            raise ValueError("GEMINI_MODEL debe ser uno de los modelos de texto con nivel gratuito verificable.")
        self.preferido = preferido
        self.opener = opener
        self.sleep = sleep
        self.modelos = None
        self.activo = None
        self.llamadas_restantes = 8
        self.descartados = set()

    def _request(self, path, payload, timeout):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = Request(API + path, data=data, headers={
            "x-goog-api-key": self.key,
            "Content-Type": "application/json",
        })
        with self.opener(req, timeout=timeout) as response:
            return json.load(response)

    def _modelos_disponibles(self):
        disponibles = set()
        token = None
        for _ in range(3):
            query = {"pageSize": 100}
            if token:
                query["pageToken"] = token
            try:
                pagina = self._request("models?" + urlencode(query), None, 12)
                disponibles.update(
                    model["name"].removeprefix("models/")
                    for model in pagina.get("models", [])
                    if "generateContent" in model.get("supportedGenerationMethods", [])
                )
                token = pagina.get("nextPageToken")
            except HTTPError as error:
                if error.code in {401, 403}:
                    raise RuntimeError(f"Gemini no autorizó el acceso a la API (HTTP {error.code}).") from None
                LOG.warning("Catálogo Gemini no disponible (HTTP %s).", error.code)
                break
            except (TimeoutError, URLError, ValueError, TypeError, KeyError, AttributeError) as error:
                LOG.warning("Catálogo Gemini no disponible (%s).", type(error).__name__)
                break
            if not token:
                break
        filtrados = [model for model in MODELOS_GRATUITOS if model in disponibles]
        if not filtrados:
            LOG.warning("Se probarán identificadores conocidos del nivel gratuito.")
            filtrados = list(MODELOS_GRATUITOS)
        if self.preferido and self.preferido in filtrados:
            filtrados.remove(self.preferido)
            filtrados.insert(0, self.preferido)
        return filtrados

    def _respuesta(self, model, prompt):
        respuesta = self._request(f"models/{model}:generateContent", {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": esquema(),
                "maxOutputTokens": 8192,
            },
        }, 55)
        try:
            candidatos = respuesta.get("candidates", [])
            partes = candidatos[0].get("content", {}).get("parts", []) if candidatos else []
            texto = "".join(parte.get("text", "") for parte in partes if not parte.get("thought"))
        except (AttributeError, KeyError, TypeError):
            raise ValueError("Gemini devolvió una respuesta inesperada.") from None
        if not texto:
            raise ValueError("Gemini no devolvió un guion.")
        try:
            return validate_episode(json.loads(texto))
        except json.JSONDecodeError:
            raise ValueError("Gemini devolvió JSON incompleto o inválido.") from None

    def _guion(self, prompt, history, comprobar_cambio=None):
        if self.modelos is None:
            self.modelos = self._modelos_disponibles()
        rotacion = deque(model for model in self.modelos if model not in self.descartados)
        if self.activo in rotacion:
            rotacion.remove(self.activo)
            rotacion.appendleft(self.activo)
        feedback = ""
        ultimo = "No hay modelos de Gemini disponibles."
        errores_temporales = 0
        for _ in range(5):
            if not rotacion or self.llamadas_restantes <= 0:
                break
            model = rotacion.popleft()
            self.llamadas_restantes -= 1
            try:
                guion = self._respuesta(model, prompt + feedback)
                check_originality(guion, history)
                if comprobar_cambio:
                    comprobar_cambio(guion)
            except HTTPError as error:
                ultimo = f"HTTP {error.code} de {model}."
                LOG.warning("Gemini: %s", ultimo)
                if error.code in {400, 404}:
                    self.descartados.add(model)
                    continue
                if error.code not in TRANSITORIOS:
                    raise RuntimeError(f"Gemini rechazó la petición (HTTP {error.code}).") from None
                rotacion.append(model)
                errores_temporales += 1
                reintento = error.headers.get("Retry-After", "") if error.headers else ""
                self._esperar(errores_temporales, reintento)
            except (TimeoutError, URLError) as error:
                ultimo = f"Tiempo de espera o conexión temporal de {model} ({type(error).__name__})."
                LOG.warning("Gemini: %s", ultimo)
                rotacion.append(model)
                errores_temporales += 1
                self._esperar(errores_temporales)
            except ValueError as error:
                ultimo = str(error)
                LOG.warning("Guion descartado de %s. %s", model, ultimo)
                feedback = "\nCorrige este error de validación del intento anterior: " + ultimo
                rotacion.append(model)
            else:
                self.activo = model
                LOG.info("Guion de %s con %s palabras habladas.", model, contar_palabras(guion))
                return guion
        raise RuntimeError(f"Gemini no produjo un guion válido dentro de los reintentos. {ultimo}")

    def _esperar(self, consecutivos, retry_after=""):
        if self.llamadas_restantes:
            segundos = int(retry_after) if retry_after.isascii() and retry_after.isdecimal() else 0
            self.sleep(min(8, max(2 ** consecutivos, segundos)))

    def generate(self, history, topic=None):
        prompt = (
            f"{INSTRUCCIONES}\nFecha de producción: {date.today().isoformat()}. "
            "Escribe unas 350 a 385 palabras habladas en 23 a 32 turnos. Cuenta solo los campos texto. "
            "Varía la situación laboral, el loco reglamento que la complica y cómo lo desbarata Manolo. "
            "Usa una situación española cotidiana como punto de partida. "
            f"Evita los títulos, premisas, giros y remates siguientes: {contexto_historial(history)}."
        )
        if topic:
            prompt += "\nTema propuesto: " + json.dumps(topic, ensure_ascii=False)
        return self._guion(prompt, history)

    def revise(self, episode, measured_seconds, history):
        episode = validate_episode(episode)
        if not math.isfinite(measured_seconds) or measured_seconds <= 0:
            raise ValueError("Se necesita una duración de audio real mayor que cero.")
        if 90 <= measured_seconds <= 150:
            return episode
        actuales = contar_palabras(episode)
        objetivo = max(160, min(MAX_PALABRAS - 10, round(actuales * 120 / measured_seconds)))
        ampliar = measured_seconds < 90
        verbo = "Amplía" if ampliar else "Recorta"
        cambios = (
            "Inserta nuevos intercambios que eleven la apuesta o hagan avanzar la acción. "
            "Mantén las intervenciones originales palabra por palabra cuando funcionen."
            if ampliar else "Corta desvíos y palabras de relleno; mantén los mejores intercambios enteros."
        )
        prompt = (
            f"{INSTRUCCIONES}\n{verbo} este guion completo después de medir {measured_seconds:.1f} segundos "
            f"de audio real con {actuales} palabras. Aproxima {objetivo} palabras para llegar a 120 segundos. "
            f"{cambios} Conserva literalmente el título, la premisa, el giro y el remate de la ficha. "
            "Conserva el conflicto, el orden general de los acontecimientos y el cierre. "
            f"Historial que no debes repetir: {contexto_historial(history)}. "
            "Devuelve completo el guion revisado, no una lista de cambios. Guion a revisar: "
            + json.dumps(episode, ensure_ascii=False)
        )

        def comprobar_cambio(candidato):
            for campo in ("titulo", "premisa", "giro", "remate"):
                if normalizar(candidato[campo]) != normalizar(episode[campo]):
                    raise ValueError(f"La revisión debe conservar el campo {campo}.")
            diferencia = contar_palabras(candidato) - actuales
            minimo = min(12, max(1, abs(objetivo - actuales)))
            if (ampliar and diferencia < minimo) or (not ampliar and diferencia > -minimo):
                raise ValueError(f"La revisión debe {verbo.lower()} el diálogo en al menos {minimo} palabras.")
            lineas_antes = set(lineas_originalidad(episode))
            conservadas = len(lineas_antes.intersection(lineas_originalidad(candidato)))
            if conservadas < min(3, len(lineas_antes)):
                raise ValueError("La revisión debe conservar al menos tres intervenciones exactas del original.")

        return self._guion(prompt, history, comprobar_cambio)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historial", type=Path, default=Path("historial.json"))
    parser.add_argument("--salida", type=Path, default=Path("salida"))
    parser.add_argument("--tema")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    episodio = Gemini().generate(read_history(args.historial), args.tema)
    write_episode(episodio, args.salida)


if __name__ == "__main__":
    main()
