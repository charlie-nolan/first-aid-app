# (label, gpio, short, long, color, pos)
L=[("D0","1","TALK btn","TALK button (big red, right end) → GND","#c99a00",0),
("D11","38","IR gate","IR bead MOSFET gate, via 100 Ω","#8a2be2",.5),
("D1","2","BACK btn","BACK button (left end) → GND","#c99a00",1),
("D12","39","Mic 3V","Mic power → mic 3V pin","#1a9e3a",1.5),
("D2","3","WIN L btn","WIN L button (top left) → GND","#c99a00",2),
("D13","40","Mesh pwr","Mesh board power switch","#c05a00",2.5),
("D3","4","WIN R btn","WIN R button (top right) → GND","#c99a00",3),
("D14","41","Mic DATA","Mic DATA","#1a9e3a",3.5),
("D4","5","UP btn","UP button (bottom left) → GND","#c99a00",4),
("D15","42","Mic CLK","Mic CLK","#1a9e3a",4.5),
("D5","6","DOWN btn","DOWN button (bottom right) → GND","#c99a00",5),
("D16","10","Battery","Battery sense: divider tap (see page 3)","#d03030",5.5),
("D6","43","E-ink DC","E-ink DC","#1f6fd1",6)]
R=[("5V","","5V in","5V: crank/supercap in, via SS14","#d00000",0),
("GND","","GND","GND: common ground (all grounds)","#222",1),
("3V3","","3V3 out","3V3 out → e-ink VCC","#d00000",2),
("D10","9","E-ink DIN","E-ink DIN (MOSI)","#1f6fd1",3),
("D17","13","E-ink BUSY","E-ink BUSY","#1f6fd1",3.5),
("D9","8","E-ink CS","E-ink CS","#1f6fd1",4),
("D18","12","White gate","White 3 W bead MOSFET gate, via 100 Ω","#8a2be2",4.5),
("D8","7","E-ink CLK","E-ink CLK (SCK)","#1f6fd1",5),
("D19","11","Front light","Warm-white front light, 100 Ω per LED","#8a2be2",5.5),
("D7","44","E-ink RST","E-ink RST","#1f6fd1",6)]
FONT='font-family="DejaVu Sans, Arial, sans-serif"'
def pad(x,y,lab,small,inside_anchor,ix):
    s=34 if small else 56
    f="#f5a640" if small else "#d4a017"
    return (f'<rect x="{x-s/2}" y="{y-s/2}" width="{s}" height="{s}" rx="6" fill="{f}" stroke="#6b4e00" stroke-width="3"/>'
            f'<text x="{ix}" y="{y+11}" font-size="{28 if small else 34}" font-weight="800" fill="#fff" text-anchor="{inside_anchor}">{lab}</text>')
def legend(H):
    o=[];x=30;ly=H-60
    for c,t in [("#c99a00","buttons"),("#1f6fd1","e-ink"),("#1a9e3a","mic"),("#8a2be2","lights"),("#c05a00","mesh"),("#d03030","battery"),("#d00000","power")]:
        o.append(f'<rect x="{x}" y="{ly}" width="24" height="24" fill="{c}"/><text x="{x+32}" y="{ly+21}" font-size="23">{t}</text>');x+=148
    return "".join(o)
def head(W,H,t,sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" {FONT}>',f'<rect width="{W}" height="{H}" fill="#fbfaf6"/>',
            f'<text x="30" y="66" font-size="46" font-weight="800">{t}</text>']+[f'<text x="30" y="{108+i*34}" font-size="26" fill="#444">{s}</text>' for i,s in enumerate(sub)]
def both():
    W,H=1080,1820; P=200; y0=330; bx0,bx1=420,660
    o=head(W,H,"XIAO ESP32-S3 Plus: used pads",["Top view, parts side up, USB-C at the top.","Big pads = normal XIAO pins. Small orange = Plus half-hole pads."])
    o.append(f'<rect x="{bx0-45}" y="{y0-90}" width="{bx1-bx0+90}" height="{6*P+180}" rx="30" fill="#1d3b2a"/>')
    cx=(bx0+bx1)/2
    o.append(f'<rect x="{cx-75}" y="{y0-120}" width="150" height="80" rx="18" fill="#bbb" stroke="#555" stroke-width="4"/><text x="{cx}" y="{y0-72}" font-size="26" text-anchor="middle" font-weight="700">USB-C</text>')
    o.append(f'<text x="{cx}" y="{y0+6*P+60}" font-size="21" fill="#cfe" text-anchor="middle">BAT+ / BAT− pads underneath</text>')
    for lab,g,sh,lg,c,p in L:
        y=y0+p*P; sm=p%1>0
        o.append(pad(bx0,y,lab,sm,"start",bx0+(17 if sm else 28)+10))
        o.append(f'<text x="{bx0-(30 if sm else 28)-14}" y="{y+12}" font-size="{32 if sm else 38}" font-weight="800" fill="{c}" text-anchor="end">{sh}</text>')
    for lab,g,sh,lg,c,p in R:
        y=y0+p*P; sm=p%1>0
        o.append(pad(bx1,y,lab,sm,"end",bx1-(17 if sm else 28)-10))
        o.append(f'<text x="{bx1+(30 if sm else 28)+14}" y="{y+12}" font-size="{32 if sm else 38}" font-weight="800" fill="{c}">{sh}</text>')
    o.append(legend(H)); o.append('</svg>'); return "\n".join(o)
def one(rows,side):
    W,H=1080,1900; P=225; y0=330
    t="LEFT edge close-up (D0 to D6 side)" if side=="L" else "RIGHT edge close-up (5V to D7 side)"
    o=head(W,H,t,["Top view, USB-C at the top. Small orange = Plus half-hole pads","between the big pins: solder thin wire to them from the edge."])
    if side=="L":
        bx=960; o.append(f'<rect x="{bx-50}" y="{y0-90}" width="200" height="{6*P+180}" rx="28" fill="#1d3b2a"/>')
        o.append(f'<rect x="{bx+40}" y="{y0-120}" width="110" height="80" rx="18" fill="#bbb" stroke="#555" stroke-width="4"/><text x="{bx+95}" y="{y0-72}" font-size="22" text-anchor="middle" font-weight="700">USB</text>')
    else:
        bx=120; o.append(f'<rect x="{bx-150}" y="{y0-90}" width="200" height="{6*P+180}" rx="28" fill="#1d3b2a"/>')
        o.append(f'<rect x="{bx-150}" y="{y0-120}" width="110" height="80" rx="18" fill="#bbb" stroke="#555" stroke-width="4"/><text x="{bx-95}" y="{y0-72}" font-size="22" text-anchor="middle" font-weight="700">USB</text>')
    for lab,g,sh,lg,c,p in rows:
        y=y0+p*P; sm=p%1>0; s=17 if sm else 28
        if side=="L":
            o.append(pad(bx,y,"",sm,"start",0)); tx=bx-s-30; a="end"
            o.append(f'<line x1="{bx-s}" y1="{y}" x2="{tx+8}" y2="{y}" stroke="{c}" stroke-width="5"/>')
            tx2=tx-8
        else:
            o.append(pad(bx,y,"",sm,"start",0)); tx=bx+s+30; a="start"
            o.append(f'<line x1="{bx+s}" y1="{y}" x2="{tx-8}" y2="{y}" stroke="{c}" stroke-width="5"/>')
            tx2=tx+8
        gp=f"  GPIO{g}" if g else ""
        o.append(f'<text x="{tx2}" y="{y-10}" font-size="{50 if not sm else 44}" font-weight="900" fill="{c}" text-anchor="{a}">{lab}<tspan font-size="26" font-weight="400" fill="#666">{gp}</tspan></text>')
        o.append(f'<text x="{tx2}" y="{y+30}" font-size="29" fill="#111" text-anchor="{a}">{lg}</text>')
        if sm: o.append(f'<text x="{tx2}" y="{y+62}" font-size="21" fill="#b06000" font-style="italic" text-anchor="{a}">small half-hole pad</text>')
    o.append(legend(H)); o.append('</svg>'); return "\n".join(o)
open("pins_both.svg","w").write(both()); open("pins_left.svg","w").write(one(L,"L")); open("pins_right.svg","w").write(one(R,"R"))
