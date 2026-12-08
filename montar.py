"""Montaje 2D con movimiento de cámara y boca reactiva al audio."""
import pathlib, subprocess, wave, math, json, shutil
from array import array
from PIL import Image, ImageOps, ImageDraw, ImageFilter

out = pathlib.Path("salida")
W,H,FPS = 720,1280,24
img = ImageOps.fit(Image.open("Manolo sin filtro en la oficina.png").convert("RGB"), (W,H), centering=(0.5,0.45))
audio = out / "manolo.wav"
with wave.open(str(audio)) as w:
    rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
    duration = w.getnframes()/rate
    raw = w.readframes(w.getnframes())
if width != 2:
    raise ValueError("Se requiere WAV PCM de 16 bits")
samples = array("h", raw)
words = (out/"guion.txt").read_text(encoding="utf-8").split()
chunks = [words[i:i+6] for i in range(0,len(words),6)]
weights = [sum(len(w) for w in c)+3*len(c) for c in chunks]
def stamp(t):
    ms=round(t*1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
elapsed=0
with (out/"subtitulos.srt").open("w",encoding="utf-8") as f:
    for i,(chunk,weight) in enumerate(zip(chunks,weights),1):
        end=elapsed+duration*weight/sum(weights)
        f.write(f"{i}\n{stamp(elapsed)} --> {stamp(end)}\n{' '.join(chunk)}\n\n")
        elapsed=end

# Coordenadas normalizadas sobre el recorte vertical. Configuración manual
# opcional: boca.json con x, y, ancho y alto, todos entre 0 y 1.
mouth=None
cfg=pathlib.Path("boca.json")
if cfg.exists():
    c=json.loads(cfg.read_text())
    mouth=tuple(round(c[k]*s) for k,s in zip(("x","y","ancho","alto"),(W,H,W,H)))
else:
    try:
        import cv2, numpy as np
        gray=cv2.cvtColor(np.asarray(img),cv2.COLOR_RGB2GRAY)
        detector=cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_frontalface_default.xml")
        faces=detector.detectMultiScale(gray,1.1,5,minSize=(65,65))
        if len(faces)==1:
            x,y,w,h=map(int,faces[0])
            mouth=(x+w//2,y+int(h*.76),int(w*.30),max(4,int(h*.045)))
    except ImportError:
        pass
if mouth:
    x,y,mw,mh=mouth
    if not (0<x<W and 0<y<H and 2<mw<W//2 and 1<mh<H//5):
        raise ValueError("Coordenadas de boca no válidas")
    print("Boca localizada:",mouth,flush=True)
else:
    print("No se detectó una cara única. Se usa movimiento de cámara; configurar boca.json para sincronizar la boca.",flush=True)
(out/"diagnostico_animacion.json").write_text(json.dumps({"boca":mouth,"resolucion":[W,H],"duracion":duration}),encoding="utf-8")
preview=img.copy()
if mouth:
    x,y,mw,mh=mouth
    ImageDraw.Draw(preview).rectangle((x-mw//2,y-mh,x+mw//2,y+mh),outline="red",width=3)
preview.save(out/"calibracion.jpg")
n=math.ceil(duration*FPS)
levels=[]
for i in range(n):
    a=int(i*rate/FPS)*channels
    b=min(len(samples),int((i+1)*rate/FPS)*channels)
    seg=samples[a:b:4]
    levels.append(math.sqrt(sum(v*v for v in seg)/max(1,len(seg))))
peak=max(100,max(levels))
ff=shutil.which("ffmpeg")
if not ff: raise RuntimeError("FFmpeg no disponible")
vf="subtitles=salida/subtitulos.srt:force_style='FontName=DejaVu Sans,FontSize=17,Bold=1,Outline=2,Shadow=1,Alignment=2,MarginV=60'"
cmd=[ff,"-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","pipe:0","-i",str(audio),"-vf",vf,"-c:v","libx264","-preset","ultrafast","-crf","23","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",str(out/"manolo.mp4")]
p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
smooth=0
try:
    for i,level in enumerate(levels):
        t=i/FPS
        target=min(1,max(0,(level/peak-.045)*2.8))
        smooth=.38*smooth+.62*target
        frame=img.copy()
        if mouth and smooth>.09:
            x,y,mw,mh=mouth
            # Apertura estilizada: deformación de la zona de la boca, no una
            # reconstrucción facial ni sincronización fonética.
            left=max(0,x-mw//2); right=min(W,x+mw//2)
            top=max(0,y-mh); bottom=min(H,y+mh)
            patch=img.crop((left,top,right,bottom))
            extra=round(mh*smooth*1.6)
            if extra>0:
                patch=patch.resize((right-left,bottom-top+extra),Image.Resampling.BILINEAR)
                mask=Image.new("L",patch.size,0)
                ImageDraw.Draw(mask).ellipse((1,1,patch.width-2,patch.height-2),fill=255)
                mask=mask.filter(ImageFilter.GaussianBlur(2))
                frame.paste(patch,(left,top-extra//2),mask)
        # Reencuadres suaves cada pocos segundos y movimiento en los acentos.
        zoom=1.025+.025*(1+math.sin(t*.55))/2+.008*smooth
        cw,ch=int(W/zoom),int(H/zoom)
        dx=int((W-cw)*(.5+.32*math.sin(t*.37)))
        dy=int((H-ch)*(.5+.22*math.sin(t*.29)))
        frame=frame.crop((dx,dy,dx+cw,dy+ch)).resize((W,H),Image.Resampling.BILINEAR)
        p.stdin.write(frame.tobytes())
finally:
    p.stdin.close()
    status=p.wait()
if status: raise RuntimeError(f"FFmpeg terminó con código {status}")
print(f"Video generado: {duration:.1f} segundos")
