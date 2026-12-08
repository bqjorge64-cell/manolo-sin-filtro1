import os, json, urllib.request, urllib.error, datetime, pathlib, time

key = os.environ["GEMINI_API_KEY"]
base = "https://generativelanguage.googleapis.com/v1beta/"
def request(path, data=None):
    req = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(), headers={"x-goog-api-key": key, "Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=75) as response:
        return json.load(response)

models = request("models").get("models", [])
available = [m["name"] for m in models if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"] and not any(x in m["name"] for x in ("preview", "image", "audio", "tts", "live", "embedding"))]
if not available:
    raise RuntimeError("No hay modelos Flash compatibles disponibles.")
preferred = os.getenv("GEMINI_MODEL")
choices = sorted(available, key=lambda m: (m != preferred, "latest" not in m, "lite" not in m))
today = datetime.date.today().isoformat()
prompt = f"""Escribe una comedia laboral ORIGINAL en español para una serie de dibujos animados llamada Manolo Sin Filtro, fecha {today}. Entre 290 y 350 palabras HABLADAS en total, repartidas en 20 a 30 intervenciones de diálogo. Cuenta las palabras de los campos texto, no las del JSON; no termines antes de alcanzar 290 palabras. Usa humor absurdo y sarcástico, con gancho, escalada y giro final. Reparto fijo: Manolo, Jefe, Laura. Devuelve únicamente JSON con titulo, descripcion (indicar generado con IA), escenas (lista). Cada escena tiene lugar (reunion, oficina o cafe), personaje (Manolo, Jefe o Laura), accion (hablar, senalar, encogerse, teclear o caminar) y texto (diálogo hablado, máximo 25 palabras). Usa acciones coherentes con el diálogo y cambia de lugar cuando tenga sentido. Si el personaje camina, usa oficina o cafe. En oficina usa Manolo o Laura o Jefe; en reunion pueden hablar todos. Final de Manolo: Y mañana, otra vez la misma mierda. No copies guiones ni personajes ajenos."""
best=None
best_count=0
for model in (choices[:3]*2):
    print("Probando modelo:", model, flush=True)
    try:
        result = request(model + ":generateContent", {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json"}})
        candidate=json.loads("".join(p.get("text","") for p in result["candidates"][0]["content"]["parts"]))
        count=sum(len(s.get("texto","").split()) for s in candidate.get("escenas",[]))
        print("Palabras habladas:",count,flush=True)
        if 200<=count<=350 and count>best_count:
            best=result
            best_count=count
        if not 290<=count<=350:
            continue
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
    if best is None:
        raise RuntimeError("Gemini no devolvió un guion aprovechable; revisar disponibilidad.")
    result=best
    print("Usando mejor guion disponible:",best_count,flush=True)
episode = json.loads("".join(p.get("text","") for p in result["candidates"][0]["content"]["parts"]))
for field in ("titulo","descripcion"):
    if not isinstance(episode.get(field), str) or not episode[field].strip():
        raise ValueError("Respuesta incompleta")
scenes=episode.get("escenas")
if not isinstance(scenes,list) or not 1<=len(scenes)<=30:
    raise ValueError("Lista de escenas no valida")
for s in scenes:
    if s.get("personaje") not in ("Manolo","Jefe","Laura") or s.get("lugar") not in ("reunion","oficina","cafe") or s.get("accion") not in ("hablar","senalar","encogerse","teclear","caminar") or not isinstance(s.get("texto"),str) or not s["texto"].strip():
        raise ValueError("Escena no valida")
out=pathlib.Path("salida")
out.mkdir(exist_ok=True)
(out/"episodio.json").write_text(json.dumps(episode,ensure_ascii=False,indent=2),encoding="utf-8")
(out/"guion.txt").write_text("\n".join(s["texto"] for s in scenes),encoding="utf-8")
print("Guion animado generado correctamente")
