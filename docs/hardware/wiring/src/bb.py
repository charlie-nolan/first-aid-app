from lib import S
W,H=2200,1500
s=S(W,H,"Whole device on one breadboard (XIAO ESP32-S3 Plus)",["Plus straddles the gap in rows c / h, USB to the left. Small-pad pins (D11 to D19) need flying wires soldered to the pads.",
 "Top rails: + = 3V3, − = GND.  Bottom rails: + = BAT+ (bead supply), − = GND.  Link both GND rails."])
X0=120; PX=30
def cx(c): return X0+c*PX
rows={'T+':330,'T-':360,'a':420,'b':450,'c':480,'d':510,'e':540,'f':620,'g':650,'h':680,'i':710,'j':740,'B+':800,'B-':830}
def cy(r): return rows[r]
# board
s.o.append(f'<rect x="{X0-20}" y="300" width="{63*PX+40}" height="560" rx="16" fill="#efefe8" stroke="#999" stroke-width="3"/>')
s.o.append(f'<rect x="{X0}" y="575" width="{63*PX}" height="10" fill="#d8d8d0"/>')
for r in rows:
    for c in range(1,64):
        if r in('T+','T-','B+','B-') and c%6==0: continue
        s.o.append(f'<rect x="{cx(c)-5}" y="{cy(r)-5}" width="10" height="10" fill="#bbb"/>')
for r,col in [('T+','#d00000'),('B+','#d00000'),('T-','#1f6fd1'),('B-','#1f6fd1')]:
    s.o.append(f'<line x1="{X0}" y1="{cy(r)+(-14 if "+" in r else 14)}" x2="{X0+63*PX}" y2="{cy(r)+(-14 if "+" in r else 14)}" stroke="{col}" stroke-width="3"/>')
s.t(X0-30,cy('T+')+8,"3V3",22,"#d00000",800,"end"); s.t(X0-30,cy('T-')+8,"GND",22,"#1f6fd1",800,"end")
s.t(X0-30,cy('B+')+8,"BAT+",22,"#d00000",800,"end"); s.t(X0-30,cy('B-')+8,"GND",22,"#1f6fd1",800,"end")
for c in (1,10,20,30,40,50,60): s.t(cx(c),395,str(c),18,"#888",400,"middle")
for r in 'abcdefghij': s.t(X0-8,cy(r)+6,r,16,"#888",400,"end")
# Plus
s.o.append(f'<rect x="{cx(2)}" y="{cy("c")-25}" width="{8*PX}" height="{cy("h")-cy("c")+50}" rx="12" fill="#1d3b2a" opacity="0.93"/>')
s.o.append(f'<rect x="{cx(2)-60}" y="{(cy("c")+cy("h"))/2-30}" width="70" height="60" rx="10" fill="#bbb" stroke="#555" stroke-width="3"/>'); s.t(cx(2)-25,(cy("c")+cy("h"))/2+7,"USB",18,"#111",800,"middle")
s.t(cx(6),(cy("c")+cy("h"))/2+8,"PLUS",30,"#cfe",900,"middle")
top=["5V","GND","3V3","D10","D9","D8","D7"]; bot=["D0","D1","D2","D3","D4","D5","D6"]
for i,n in enumerate(top):
    s.o.append(f'<rect x="{cx(3+i)-9}" y="{cy("c")-9}" width="18" height="18" fill="#d4a017"/>'); s.t(cx(3+i),cy("c")+38,n,17,"#fff",800,"middle")
for i,n in enumerate(bot):
    s.o.append(f'<rect x="{cx(3+i)-9}" y="{cy("h")-9}" width="18" height="18" fill="#d4a017"/>'); s.t(cx(3+i),cy("h")-22,n,17,"#fff",800,"middle")
# small pads: top edge between D10-D9 (D17), D9-D8 (D18), D8-D7 (D19); bottom between D0-D1 (D11) ... D5-D6 (D16)
sp_top={"D17":6.5,"D18":7.5,"D19":8.5}; sp_bot={"D11":3.5,"D12":4.5,"D13":5.5,"D14":6.5,"D15":7.5,"D16":8.5}
for n,c in sp_top.items(): s.o.append(f'<rect x="{cx(c)-6}" y="{cy("c")-6}" width="12" height="12" fill="#f5a640" stroke="#fff"/>')
for n,c in sp_bot.items(): s.o.append(f'<rect x="{cx(c)-6}" y="{cy("h")-6}" width="12" height="12" fill="#f5a640" stroke="#fff"/>')
def w(pts,c,wd=6): s.wire(pts,c,wd)
def jump(c1,r1,c2,r2,col,lift=0):
    w([(cx(c1),cy(r1)),(cx(c1),cy(r1)-lift),(cx(c2),cy(r1)-lift),(cx(c2),cy(r2))] if lift else [(cx(c1),cy(r1)),(cx(c2),cy(r2))],col)
# power from Plus
jump(5,'b',5,'T+',"#d00000"); jump(4,'a',4,'T-',"#1f6fd1")
jump(4,'a',4,'T-',"#1f6fd1")
# GND link rails at col 62
w([(cx(62),cy('T-')),(cx(62),cy('B-'))],"#1f6fd1",5)
# ---- E-ink HAT off board top
s.box(cx(3)-10,170,520,90,"E-ink HAT (8 wires)","#3a3a3a",fs=26)
B="#1f6fd1"
for i,(c,lab) in enumerate([(6,"DIN"),(7,"CS"),(8,"CLK"),(9,"RST")]):
    w([(cx(c),cy('a')),(cx(c),260)],B,5)
for xx,lab,pt in [(cx(14),"VCC",cy('T+')),(cx(15),"GND",cy('T-'))]:
    w([(xx,pt),(xx,260)],"#d00000" if lab=="VCC" else "#111",5)
# DC from D6 (bottom col9) and BUSY from D17 pad -> HAT
w([(cx(9.5),cy('h')),(cx(10.5),cy('h')+0),(cx(10.5),300),(cx(10.5),260)],B,4)
w([(cx(6.5),cy('c')),(cx(6.5),cy('b')+10),(cx(11.5),cy('b')+10),(cx(11.5),260)],B,4)
s.t(cx(12),285,"DC, BUSY (D17 pad)",18,B,800)
# ---- Mic on top half cols 20-24
s.o.append(f'<rect x="{cx(19.5)}" y="{cy("a")-40}" width="{5*PX}" height="70" rx="8" fill="#2b2b2b"/>'); s.t(cx(22),cy("a")-16,"MIC #3492",16,"#fff",800,"middle")
for i,n in enumerate(["3V","GND","SEL","CLK","DAT"]):
    s.o.append(f'<rect x="{cx(20+i)-6}" y="{cy("c")-6}" width="12" height="12" fill="#d4a017"/>'); s.t(cx(20+i),cy("a")+12,n,13,"#9f9",800,"middle")
jump(21,'d',21,'T-',"#111"); w([(cx(22),cy('d')),(cx(21),cy('d'))],"#111",4)
G="#1a9e3a"
# flying wires from D12 (4.5), D15 (7.5), D14 (6.5) pads bottom edge to mic cols 20,23,24 row e
for pc,mc in [(4.5,20),(6.5,24),(7.5,23)]:
    yy=cy('j')+22+(pc-4.5)*6; w([(cx(pc),cy('h')),(cx(pc),yy),(cx(mc),yy),(cx(mc),cy('d'))],G,4)

# ---- Buttons bottom half cols 28-50
Y="#c99a00"
names=[("TALK","D0",3),("BACK","D1",4),("WIN L","D2",5),("WIN R","D3",6),("UP","D4",7),("DOWN","D5",8)]
for k,(n,p,pc) in enumerate(names):
    c=28+k*4
    s.o.append(f'<rect x="{cx(c)-6}" y="{cy("f")-4}" width="{2*PX+12}" height="40" rx="6" fill="#333"/>'); s.t(cx(c+1),cy('f')+22,n,14,"#fff",800,"middle")
    jump(c+2,'i',c+2,'B-',"#111")
    w([(cx(pc),cy('i')),(cx(pc),cy('i')+12+k*0),(cx(c),cy('i')+12+k*0),(cx(c),cy('g'))],Y,4) if False else None
    w([(cx(pc),cy('h')+0),(cx(pc),cy('j')-4+k*0)],Y,4)
    yb=cy('B-')+40+k*14
    w([(cx(pc),cy('j')),(cx(pc),yb),(cx(c),yb),(cx(c),cy('j'))],Y,4)
s.t(cx(28),cy('e')+30,"6 buttons: pin → button → GND rail",18,Y,800)
# ---- Lights: white FET cols 52-54, IR FET cols 57-59 (G D S) bottom half
P="#8a2be2"
for (g,lab,pad,rled) in [(52,"WHITE","D18",'1.5 Ω'),(57,"IR","D11",'4.7 Ω')]:
    s.o.append(f'<rect x="{cx(g)-12}" y="{cy("f")-30}" width="{2*PX+24}" height="40" rx="4" fill="#222"/>'); s.t(cx(g+1),cy('f')-4,"FET "+lab,14,"#fff",800,"middle")
    for i,l in enumerate("GDS"): s.t(cx(g+i),cy('g')+6,l,16,"#111",900,"middle")
    jump(g+2,'j',g+2,'B-',"#111")
    # 100k gate->GND: col g row i -> GND rail
    s.o.append(f'<rect x="{cx(g)-8}" y="{cy("i")}" width="16" height="50" fill="#e8d3a2" stroke="#7a5a1a"/>'); 
    w([(cx(g),cy('i')+50),(cx(g),cy('B-'))],"#111",3)
    # bead off board below
    bx=cx(g+1)
    s.o.append(f'<circle cx="{bx}" cy="1000" r="26" fill="{"#fffbe6" if lab=="WHITE" else "#d9b3ff"}" stroke="#111" stroke-width="3"/>'); s.t(bx,1050,lab+" bead",18,"#111",800,"middle")
    w([(bx,cy('h')),(bx,974)],"#111",4)
    w([(bx+26,1000),(bx+60,1000),(bx+60,cy('B+'))],"#d00000",4); s.t(bx+66,960,rled,18,"#d00000",800)
s.t(cx(57)-46,cy("f")-40,"D11",18,P,900,"end")
# gate wires from D18 pad (top 7.5) and D11 pad (bottom 3.5)
w([(cx(7.5),cy('c')),(cx(7.5),cy('a')-50),(cx(52)-40,cy('a')-50),(cx(52)-40,cy('g')),(cx(52),cy('g'))],P,4)
s.t(cx(50)-46,cy("f")-40,"D18",18,P,900,"end")
w([(cx(3.5),cy('h')),(cx(3.5),1100),(cx(57)-40,1100),(cx(57)-40,cy('g')),(cx(57),cy('g'))],P,4)

# ---- front light D19 top half cols 50-56
w([(cx(8.5),cy('c')),(cx(8.5),cy('a')-80),(cx(56),cy('a')-80),(cx(56),cy('a'))],P,4)
s.t(cx(56)+8,cy("a")-6,"D19",18,P,900)
s.o.append(f'<circle cx="{cx(58)}" cy="{cy("c")}" r="12" fill="#ffe9b0" stroke="#111"/>'); jump(59,'c',59,'T-',"#111")
s.o.append(f'<rect x="{cx(56)}" y="{cy("b")-8}" width="{2*PX}" height="16" fill="#e8d3a2" stroke="#7a5a1a"/>')
# ---- Battery divider bottom half cols 14-17 between BAT+ and GND rail; tap to D16 pad
R="#d03030"
s.o.append(f'<rect x="{cx(14)-8}" y="{cy("g")}" width="16" height="{cy("j")-cy("g")}" fill="#e8d3a2" stroke="#7a5a1a"/>')
s.t(cx(14)-14,cy('g')+20,"100k",15,"#111",800,"end")
w([(cx(14),cy('j')),(cx(14),cy('B+'))],"#d00000",4)
s.o.append(f'<rect x="{cx(16)-8}" y="{cy("g")}" width="16" height="{cy("j")-cy("g")}" fill="#e8d3a2" stroke="#7a5a1a"/>'); w([(cx(16),cy('j')),(cx(16),cy('B-'))],"#111",4)
s.t(cx(16)+12,cy("g")+20,"100k",15,"#111",800)
w([(cx(14),cy('g')),(cx(14),cy('f')),(cx(16),cy('f')),(cx(16),cy('g'))],R,4)
w([(cx(8.5),cy('h')),(cx(8.5),cy('f')+8),(cx(14),cy('f')+8)],R,4)
s.t(cx(12),cy('e')+30,"D16 tap",17,R,800)
# ---- Off-board power
s.box(40,1160,330,120,"LiPo → BAT+/BAT−","#444",fs=24,sub="pads under the Plus")
w([(370,1200),(cx(13),1200),(cx(13),cy('B+'))],"#d00000",5); s.t(cx(13)+10,1190,"BAT+ pad also → BAT+ rail",17,"#d00000",800)
s.box(40,1310,560,120,"Crank, Pololu, supercaps, SS14 → 5V","#3a3a3a",fs=22,sub="(charging/power page)")
w([(cx(1),1310),(cx(1),cy('a')-30),(cx(3),cy('a')-30),(cx(3),cy('b'))],"#d00000",5); s.t(cx(0.5),cy('a')-40,"5V pin",17,"#d00000",800,"end")
s.box(700,1310,420,120,"Mesh board via AO3400 + AO3401","#7a3a10",fs=22,sub="D13 pad (power page)")
w([(cx(5.5),cy('h')),(cx(5.5),1130),(910,1130),(910,1310)],"#c05a00",4)
s.note(1200,1150,960,["This is a tidy suggested layout, not the only one.","Pins with a square on the Plus plug into the board.","Small orange pads: solder 30 AWG wire, then plug it in.","Gate wires D18 / D11 each go through 100 Ω; 100 kΩ gate→GND.","D19 → 100 Ω → warm LED → GND. Close-ups have exact values."],"#fff","#999",fs=22)
s.save("bb.svg")
