import pathlib, subprocess, re, wave
from PIL import Image, ImageOps

out = pathlib.Path("salida")
img = Image.open("Manolo sin filtro en la oficina.png").convert("RGB")
img = ImageOps.fit(img, (1080, 1920), centering=(0.5, 0.45))
img.save(out / "fondo.jpg", quality=94)
audio = out / "manolo.wav"
with wave.open(str(audio)) as w:
    duration = w.getnframes() / w.getframerate()
words = (out / "guion.txt").read_text(encoding="utf-8").split()
chunks = [words[i:i+6] for i in range(0, len(words), 6)]
weights = [sum(len(w) for w in c) + len(c)*3 for c in chunks]
total = sum(weights)
def stamp(t):
    ms = round(t*1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
elapsed = 0
with (out / "subtitulos.srt").open("w", encoding="utf-8") as f:
    for i,(chunk,weight) in enumerate(zip(chunks,weights),1):
        end = elapsed + duration*weight/total
        f.write(f"{i}\n{stamp(elapsed)} --> {stamp(end)}\n{' '.join(chunk)}\n\n")
        elapsed = end
vf = "scale=1440:2560,zoompan=z='1.02+0.025*(1-cos(on/150))':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=720x1280:fps=24,subtitles=salida/subtitulos.srt:force_style='FontName=DejaVu Sans,FontSize=17,Bold=1,Outline=2,Shadow=1,Alignment=2,MarginV=60'"
subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-loop","1","-framerate","24","-i",str(out/"fondo.jpg"),"-i",str(audio),"-vf",vf,"-c:v","libx264","-preset","ultrafast","-crf","23","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-shortest","-t",str(duration),"-movflags","+faststart",str(out/"manolo.mp4")],check=True)
print(f"Video generado: {duration:.1f} segundos")
