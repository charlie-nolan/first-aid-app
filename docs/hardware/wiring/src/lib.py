FONT='font-family="DejaVu Sans, Arial, sans-serif"'
class S:
    def __init__(s,W,H,title,sub=()):
        s.W,s.H=W,H; s.o=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" {FONT}>',f'<rect width="{W}" height="{H}" fill="#fbfaf6"/>',
            f'<text x="30" y="66" font-size="44" font-weight="800">{title}</text>']
        for i,t in enumerate(sub): s.o.append(f'<text x="30" y="{108+i*34}" font-size="26" fill="#444">{t}</text>')
    def t(s,x,y,txt,fs=28,c="#111",w=400,a="start",it=False):
        s.o.append(f'<text x="{x}" y="{y}" font-size="{fs}" fill="{c}" font-weight="{w}" text-anchor="{a}"{" font-style=\"italic\"" if it else ""}>{txt}</text>')
    def wire(s,pts,c="#222",w=7):
        s.o.append(f'<polyline points="{" ".join(f"{x},{y}" for x,y in pts)}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"/>')
    def dot(s,x,y,c="#222",r=10): s.o.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>')
    def box(s,x,y,w,h,label,fill="#2d4a8a",fc="#fff",fs=30,sub=None):
        s.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="#111" stroke-width="3"/>')
        s.t(x+w/2,y+(h/2+10 if not sub else h/2-6),label,fs,fc,800,"middle")
        if sub: s.t(x+w/2,y+h/2+28,sub,22,fc,400,"middle")
    def pin(s,x,y,label,side="r",c="#111",fs=26):
        s.o.append(f'<rect x="{x-9}" y="{y-9}" width="18" height="18" fill="#d4a017" stroke="#6b4e00" stroke-width="2"/>')
        if side=="r": s.t(x-16,y+9,label,fs,c,700,"end")
        else: s.t(x+16,y+9,label,fs,c,700,"start")
    def res(s,x1,y1,x2,y2,label,val,c="#222",lx=None,ly=None):
        # vertical or horizontal resistor body with bands
        if x1==x2:
            mid=(y1+y2)/2; s.wire([(x1,y1),(x1,mid-45)],c); s.wire([(x1,mid+45),(x1,y2)],c)
            s.o.append(f'<rect x="{x1-20}" y="{mid-45}" width="40" height="90" rx="12" fill="#e8d3a2" stroke="#7a5a1a" stroke-width="3"/>')
            s.t(lx if lx else x1+34,ly if ly else mid-4,val,34,"#111",900); s.t(lx if lx else x1+34,(ly if ly else mid-4)+32,label,22,"#555")
        else:
            mid=(x1+x2)/2; s.wire([(x1,y1),(mid-45,y1)],c); s.wire([(mid+45,y1),(x2,y1)],c)
            s.o.append(f'<rect x="{mid-45}" y="{y1-20}" width="90" height="40" rx="12" fill="#e8d3a2" stroke="#7a5a1a" stroke-width="3"/>')
            s.t(lx if lx else mid,ly if ly else y1-34,val,32,"#111",900,"middle"); 
            if label: s.t(lx if lx else mid,(ly if ly else y1-34)+72+20,label,22,"#555",400,"middle")
    def gnd(s,x,y):
        s.wire([(x,y),(x,y+20)]); 
        for i,w in enumerate([44,28,12]): s.wire([(x-w/2,y+20+i*10),(x+w/2,y+20+i*10)],w=5)
    def led(s,x,y,c="#fff",label="",down=True,col="#ffd23f"):
        # triangle pointing down
        s.o.append(f'<polygon points="{x-26},{y-20} {x+26},{y-20} {x},{y+20}" fill="{col}" stroke="#111" stroke-width="3"/>')
        s.wire([(x-26,y+20),(x+26,y+20)],w=5)
        if label: s.t(x+40,y+10,label,26,"#111",700)
    def note(s,x,y,w,lines,fill="#fff4d6",stroke="#d9a400",fs=26):
        h=len(lines)*(fs+10)+26
        s.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="3"/>')
        for i,l in enumerate(lines): s.t(x+18,y+fs+12+i*(fs+10),l.lstrip("! "),fs,"#111",700 if l.startswith("!") else 400)
        return y+h
    def save(s,fn):
        s.o.append("</svg>"); open(fn,"w").write("\n".join(s.o))
