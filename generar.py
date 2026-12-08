import os, json, urllib.request, datetime, pathlib

key = os.environ["GEMINI_API_KEY"]
base = "https://generativelanguage.googleapis.com/v1beta/"
def request(path, data=None):
    req = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(), headers={"x-goog-api-key": key, "Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)

models = request("models").get("models", [])
available = [m["name"] for m in models if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"] and not any(x in m["name"] for x in ("preview", "image", "audio", "tts", "live", "embedding"))]
if not available:
    raise RuntimeError("No hay modelos Flash compatibles disponibles.")
model = os.getenv("GEMINI_MODEL") or next((m for m in available if m == "models/gemini-2.5-flash"), available[0])
today = datetime.date.today().isoformat()
prompt = f"""Escribe un episodio original de humor laboral para TikTok, fecha {today}. Personaje ficticio Manolo García, 43 años, español, sarcástico, voz grave, trabajador de oficina. Guion hablado de 85 a 110 palabras, con gancho inmediato, situación absurda, giro cómico y cierre 'Y mañana, otra vez la misma mierda'. No imites personajes reales ni inventes noticias. Devuelve únicamente JSON con claves titulo, guion y descripcion. La descripción debe identificar el contenido como generado con IA."""
result = request(model + ":generateContent", {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json"}})
episode = json.loads("".join(p.get("text","") for p in result["candidates"][0]["content"]["parts"]))
for field in ("titulo","guion","descripcion"):
    if not isinstance(episode.get(field), str) or not episode[field].strip():
        raise ValueError("Respuesta incompleta")
out = pathlib.Path("salida")
out.mkdir(exist_ok=True)
(out / f"{today}.json").write_text(json.dumps(episode, ensure_ascii=False, indent=2), encoding="utf-8")
(out / "guion.txt").write_text(episode["guion"], encoding="utf-8")
print("Guion generado correctamente")
