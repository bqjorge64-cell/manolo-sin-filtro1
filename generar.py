import os, json, urllib.request, urllib.error, datetime, pathlib, time

key = os.environ["GEMINI_API_KEY"]
base = "https://generativelanguage.googleapis.com/v1beta/"
def request(path, data=None):
    req = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(), headers={"x-goog-api-key": key, "Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.load(response)

models = request("models").get("models", [])
available = [m["name"] for m in models if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"] and not any(x in m["name"] for x in ("preview", "image", "audio", "tts", "live", "embedding"))]
if not available:
    raise RuntimeError("No hay modelos Flash compatibles disponibles.")
preferred = os.getenv("GEMINI_MODEL")
choices = sorted(available, key=lambda m: (m != preferred, "latest" not in m, "lite" not in m))
today = datetime.date.today().isoformat()
prompt = f"""Escribe un episodio original de humor laboral para TikTok, fecha {today}. Personaje ficticio Manolo García, 43 años, español, sarcástico, voz grave, trabajador de oficina. Guion hablado de aproximadamente dos minutos, normalmente entre 210 y 310 palabras, variando naturalmente según la historia. Prioriza el ritmo y la calidad narrativa: no rellenes ni cortes la historia para alcanzar una duración exacta. Incluye gancho inmediato, situación absurda, escalada cómica, giro final y cierre 'Y mañana, otra vez la misma mierda'. No imites personajes reales ni inventes noticias. Devuelve únicamente JSON con claves titulo, guion y descripcion. La descripción debe identificar el contenido como generado con IA."""
for model in choices[:6]:
    print("Probando modelo:", model, flush=True)
    try:
        result = request(model + ":generateContent", {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json"}})
        break
    except (TimeoutError, urllib.error.URLError) as error:
        if isinstance(error, urllib.error.HTTPError):
            if error.code not in (400, 404, 429, 500, 502, 503, 504):
                raise
            print("Respuesta HTTP:", error.code, flush=True)
        else:
            print("Conexión temporalmente no disponible", flush=True)
        time.sleep(2)
        continue
else:
    raise RuntimeError("Ninguno de los modelos probados admite la solicitud.")
episode = json.loads("".join(p.get("text","") for p in result["candidates"][0]["content"]["parts"]))
for field in ("titulo","guion","descripcion"):
    if not isinstance(episode.get(field), str) or not episode[field].strip():
        raise ValueError("Respuesta incompleta")
out = pathlib.Path("salida")
out.mkdir(exist_ok=True)
(out / f"{today}.json").write_text(json.dumps(episode, ensure_ascii=False, indent=2), encoding="utf-8")
(out / "guion.txt").write_text(episode["guion"], encoding="utf-8")
print("Guion generado correctamente")
