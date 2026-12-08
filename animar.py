import pathlib, subprocess, math, wave, json, shutil
from array import array
from PIL import Image, ImageDraw, ImageFont
O=pathlib.Path("salida"); O.mkdir(exist_ok=True)
W,H,FPS=720,1280,24
INK="#292923"; BG="#f5f0e5"
def font(n,b=False):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans"+("-Bold" if b else "")+".ttf",n)
F=font(28); B=font(44,True); S=font(22)
CAST={"Manolo":("#53777a","#e7c7a6","#544034"),"Jefe":("#64708b","#edc9a5","#77716a"),"Laura":("#a66c5f","#efc8a9","#593b2b")}
TEST={"titulo":"Otra reunión","descripcion":"Comedia animada original generada con IA.","escenas":[{"lugar":"reunion","personaje":"Jefe","accion":"senalar","texto":"Buenos días. Tenemos demasiadas reuniones."},{"lugar":"reunion","personaje":"Manolo","accion":"encogerse","texto":"¿Y para decirnos eso has convocado otra reunión?"},{"lugar":"reunion","personaje":"Laura","accion":"teclear","texto":"Os he enviado una invitación para discutirlo mañana."},{"lugar":"oficina","personaje":"Manolo","accion":"caminar","texto":"Me voy a por un café. Y mañana, otra vez la misma mierda."}]}
def render(ep):
    # Each dialogue gets its own synthesized audio and animation timeline.
    audio=[]; timeline=[]; now=0
    for i,s in enumerate(ep["escenas"]):
        p=O/f"voz_{i}.wav"
        model="es_ES-davefx-medium.onnx"
        subprocess.run(["python","-m","piper","-m",model,"--length-scale","1.18","-f",str(p)],input=s["texto"].encode(),check=True)
        with wave.open(str(p)) as a:
            rate=a.getframerate()
            dur=a.getnframes()/rate
            if a.getsampwidth()!=2 or a.getnchannels()!=1: raise ValueError("Se requiere PCM mono de 16 bits")
            samples=array("h",a.readframes(a.getnframes()))
        levels=[]
        for k in range(math.ceil(dur*FPS)):
            seg=samples[int(k*rate/FPS):int((k+1)*rate/FPS)]
            levels.append(math.sqrt(sum(v*v for v in seg)/max(1,len(seg))))
        peak=max(500,max(levels,default=0))
        s["niveles"]=[min(1,max(0,(v/peak-.045)*2.5)) for v in levels]
        pause=round(rate*.35)/rate
        audio.append(p); timeline.append((now,now+dur+pause,s)); now+=dur+pause
    with wave.open(str(audio[0])) as a:
        params=a.getparams()
    with wave.open(str(O/"manolo.wav"),"wb") as w:
        w.setparams(params)
        for p in audio:
            with wave.open(str(p)) as a: w.writeframes(a.readframes(a.getnframes()))
            w.writeframes(b"\x00" * (round(params.framerate*.35)*params.sampwidth*params.nchannels))
    return timeline,now
def draw(t,local,s,title):
    im=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(im)
    def line(points,width=5,fill=INK): d.line(points,fill=fill,width=width,joint="curve")
    def rect(b,fill,r=0): d.rounded_rectangle(b,r,fill=fill,outline=INK,width=4)
    def ell(b,fill): d.ellipse(b,fill=fill,outline=INK,width=4)
    def txt(x,y,text,f=F,fill=INK): d.text((x,y),text,font=f,fill=fill,anchor="mm")
    def wrap(text,f,maxw):
        rows=[]; row=""
        for word in text.split():
            test=(row+" "+word).strip()
            if d.textlength(test,font=f)>maxw and row: rows.append(row); row=word
            else: row=test
        if row: rows.append(row)
        return rows
    for i,l in enumerate(wrap(title.upper(),B,650)[:3]): txt(360,100+i*53,l,B)
    txt(360,235,"MANOLO SIN FILTRO",S,"#a14b3d")
    d.rectangle((0,760,W,H),fill="#e1d7c3"); line([(0,760),(W,760)],3,"#c0b49f")
    loc=s["lugar"]; speaker=s["personaje"]; action=s["accion"]
    if loc=="reunion":
        rect((65,380,655,505),"#dedfd8",8); txt(360,440,"SALA DE REUNIONES",S)
    elif loc=="oficina":
        rect((65,355,280,540),"#c9dce0",8); line([(172,355),(172,540)],3); line([(65,447),(280,447)],3)
        rect((525,405,650,650),"#bfaf96",5)
        for y in (470,530,590): line([(525,y),(650,y)],3)
    else:
        rect((440,390,640,620),"#c4c0b0",8); rect((465,415,615,490),"#484d49",6)
        txt(540,452,"CAFÉ",S,"white")
    def person(name,x,y,active,walking=False):
        shirt,skin,hair=CAST[name]; phase=local*8
        bob=math.sin(phase)*5 if walking else math.sin(t*2+x)*2
        y+=bob; x+=math.sin(local*1.3)*65 if walking else 0
        # legs, torso, arms articulated independently
        stride=math.sin(phase)*22 if walking else 0
        for sign in (-1,1):
            hip=x+sign*21; knee=hip+stride*sign
            line([(hip,y+83),(knee,y+128),(hip+stride*sign,y+161)],13)
            rect((hip+stride*sign-18,y+154,hip+stride*sign+20,y+169),INK,6)
        rect((x-46,y-4,x+46,y+91),shirt,18)
        for sign in (-1,1):
            shoulder=(x+sign*42,y+12)
            elbow=(x+sign*62,y+47)
            hand=(x+sign*43,y+75)
            if walking: hand=(x+sign*60+stride*sign,y+67)
            elif active and action=="senalar" and sign==1: elbow=(x+70,y+8); hand=(x+102,y-38+math.sin(phase)*8)
            elif active and action=="encogerse": elbow=(x+sign*73,y+31); hand=(x+sign*85,y-9+math.sin(phase)*5)
            elif action=="teclear" and active: hand=(x+sign*27,y+65+math.sin(phase+sign)*7)
            elif active: hand=(x+sign*62,y+25+math.sin(phase)*17)
            line([shoulder,elbow,hand],15,INK); line([shoulder,elbow,hand],9,shirt); ell((hand[0]-9,hand[1]-9,hand[0]+9,hand[1]+9),skin)
        hy=y-52+(math.sin(phase)*3 if active else 0)
        ell((x-48,hy-45,x+48,hy+45),skin)
        d.pieslice((x-48,hy-48,x+48,hy+38),180,360,fill=hair,outline=INK,width=4)
        # face with blinking and changing mouth
        blink=(t+x*.013)%3.7<.12
        for sign in (-1,1):
            ex=x+sign*16
            if blink: line([(ex-5,hy),(ex+5,hy)],3)
            else: d.ellipse((ex-4,hy-5,ex+4,hy+5),fill=INK)
            line([(ex-7,hy-12),(ex+7,hy-14+(3 if active else 0))],3)
        if active:
            levels=s.get("niveles",[])
            k=int(local*FPS)
            amp=levels[k] if k<len(levels) else 0
            if amp>.04:
                m=3+amp*15
                ell((x-12,hy+16-m/2,x+12,hy+16+m/2),INK)
            else: line([(x-9,hy+17),(x+9,hy+17)],3)
        else: line([(x-9,hy+17),(x+9,hy+17)],3)
        txt(x,y+193,name,S)
        return x,hy-50
    names=["Manolo","Jefe","Laura"] if loc=="reunion" else ([speaker] if loc=="cafe" else ["Manolo","Laura"] if speaker!="Jefe" else ["Manolo","Jefe"])
    positions=[360] if len(names)==1 else ([200,520] if len(names)==2 else [125,360,595])
    anchor=(360,560)
    for name,x in zip(names,positions):
        a=person(name,x,700,name==speaker,action=="caminar" and name==speaker)
        if name==speaker: anchor=a
    if loc=="reunion" or action=="teclear":
        rect((45,780,675,820),"#ae9170",8)
        for x in positions:
            rect((x-45,732,x+45,780),"#aebac0",4); line([(x-50,780),(x+50,780)],5)
    # Dialogue bubble placed above cast, timed to the current sentence.
    rows=wrap(s["texto"],F,570)
    if len(rows)>5:
        page=min(len(rows)//5,int(local/2.5)); rows=rows[page*5:page*5+5] or rows[-5:]
    top=290; bottom=top+44*len(rows)+28
    rect((50,top,670,bottom),"#fffdfa",20)
    ax=max(85,min(635,anchor[0]))
    d.polygon([(ax-13,bottom-2),(ax+13,bottom-2),(ax, min(bottom+24,anchor[1]))],fill="#fffdfa")
    line([(ax-13,bottom),(ax,min(bottom+24,anchor[1])),(ax+13,bottom)],3)
    for i,l in enumerate(rows): txt(360,top+36+i*44,l)
    return im

def main():
    epfile=O/"episodio.json"
    ep=json.loads(epfile.read_text()) if epfile.exists() else TEST
    timeline,total=render(ep)
    if epfile.exists() and not 90<=total<=150:
        print(f"AVISO: episodio fuera del objetivo de duración: {total:.1f}s",flush=True)
    ff=shutil.which("ffmpeg")
    cmd=[ff,"-y","-loglevel","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","pipe:0","-i",str(O/"manolo.wav"),"-c:v","libx264","-preset","ultrafast","-pix_fmt","yuv420p","-c:a","aac","-shortest","-movflags","+faststart",str(O/"manolo.mp4")]
    p=subprocess.Popen(cmd,stdin=subprocess.PIPE); j=0
    try:
        for i in range(math.ceil(total*FPS)):
            t=i/FPS
            while j+1<len(timeline) and t>=timeline[j][1]: j+=1
            start,end,s=timeline[j]
            p.stdin.write(draw(t,t-start,s,ep["titulo"]).tobytes())
    finally:
        p.stdin.close(); status=p.wait()
    if status: raise RuntimeError("FFmpeg fallo")
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(O/"manolo.mp4")]))
    durations={s["codec_type"]:float(s["duration"]) for s in probe["streams"] if s["codec_type"] in ("audio","video")}
    if set(durations)!={"audio","video"} or abs(durations["audio"]-durations["video"])>.15: raise RuntimeError(f"Desfase de pistas: {durations}")
    (O/"control_calidad.json").write_text(json.dumps({"duracion":total,"pistas":durations,"escenas":[{"inicio":a,"fin":b,"personaje":s["personaje"],"accion":s["accion"]} for a,b,s in timeline]},indent=2))
    print("Animacion 2D generada",total,"Pistas:",durations,flush=True)
if __name__=="__main__": main()
