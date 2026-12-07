from lib import S
R="#d00000"; K="#111"; G="#1a9e3a"; P="#8a2be2"; O="#c05a00"
def joint(s,x,y,c="#c0c0c0"): s.o.append(f'<circle cx="{x}" cy="{y}" r="13" fill="{c}" stroke="#777" stroke-width="3"/>')
def resistor(s,x,y,val,horiz=True,big=False,label=None):
    w,h=(130,40) if horiz else (40,130)
    if big: w,h=(170,52) if horiz else (52,170)
    s.o.append(f'<rect x="{x-w/2}" y="{y-h/2}" width="{w}" height="{h}" rx="16" fill="#e8d3a2" stroke="#7a5a1a" stroke-width="3"/>')
    if horiz:
        for i in range(3): s.o.append(f'<rect x="{x-35+i*22}" y="{y-h/2}" width="9" height="{h}" fill="#7a3a10"/>')
        s.t(x,y-h/2-12,val,30,K,900,"middle")
        if label: s.t(x,y+h/2+30,label,22,"#555",400,"middle")
    else:
        for i in range(3): s.o.append(f'<rect x="{x-w/2}" y="{y-35+i*22}" width="{w}" height="9" fill="#7a3a10"/>')
        s.t(x+w/2+14,y+8,val,30,K,900)
        if label: s.t(x+w/2+14,y+38,label,22,"#555")
def ss14(s,x,y,rot=0,label=True):
    # DO-214AC body, stripe = cathode on right when rot=0
    s.o.append(f'<g transform="rotate({rot} {x} {y})"><rect x="{x-50}" y="{y-28}" width="100" height="56" rx="4" fill="#333"/><rect x="{x+28}" y="{y-28}" width="12" height="56" fill="#ddd"/>'
               f'<rect x="{x-70}" y="{y-14}" width="20" height="28" fill="#bbb"/><rect x="{x+50}" y="{y-14}" width="20" height="28" fill="#bbb"/></g>')
    if label: s.t(x,y+5,"SS14",16,"#fff",800,"middle")
def fet220(s,x,y,name="NTE2984"):
    s.o.append(f'<rect x="{x-60}" y="{y-170}" width="120" height="60" rx="6" fill="#aaa" stroke="#555" stroke-width="3"/><circle cx="{x}" cy="{y-140}" r="14" fill="#fbfaf6"/>')
    s.o.append(f'<rect x="{x-60}" y="{y-110}" width="120" height="110" fill="#222"/>'); s.t(x,y-60,name,18,"#fff",800,"middle"); s.t(x,y-36,"(text facing you)",14,"#ccc",400,"middle")
    for i,l in enumerate("GDS"):
        lx=x-38+i*38; s.o.append(f'<rect x="{lx-6}" y="{y}" width="12" height="90" fill="#bbb"/>'); s.t(lx,y+120,l,30,K,900,"middle")
    return [(x-38+i*38,y+90) for i in range(3)]
def sot23(s,x,y,name="AO3400"):
    s.o.append(f'<rect x="{x-60}" y="{y-35}" width="120" height="70" rx="6" fill="#222"/>'); s.t(x,y+8,name,18,"#fff",800,"middle")
    pads=[(x-35,y+55,"1 G"),(x+35,y+55,"2 S"),(x,y-55,"3 D")]
    for px,py,l in pads:
        s.o.append(f'<rect x="{px-10}" y="{py-20}" width="20" height="40" fill="#bbb"/>')
    s.t(x-35,y+100,"G",28,K,900,"middle"); s.t(x+35,y+100,"S",28,K,900,"middle"); s.t(x+30,y-70,"D",28,K,900,"start")
    return pads

# ===== 1 BATTERY PADS + DIVIDER =====
s=S(1080,1900,"Zoom 1: battery pads + divider",["Underside of the Plus (flip it over). Where the battery and the","two 100 kΩ resistors go, and how they join the circuit."])
# plus underside
s.o.append('<rect x="300" y="230" width="480" height="560" rx="30" fill="#1d3b2a" stroke="#0c1f14" stroke-width="4"/>')
s.o.append('<rect x="470" y="200" width="140" height="70" rx="16" fill="#bbb" stroke="#555" stroke-width="3"/>'); s.t(540,245,"USB-C",22,K,800,"middle")
s.t(540,330,"UNDERSIDE (back)",26,"#cfe",800,"middle"); s.t(540,362,"edges are mirrored now:",20,"#cfe",400,"middle"); s.t(540,388,"D0–D6 side is on the RIGHT",20,"#cfe",400,"middle")
for i in range(7):
    s.o.append(f'<rect x="300" y="{440+i*48}" width="26" height="30" fill="#d4a017"/><rect x="754" y="{440+i*48}" width="26" height="30" fill="#d4a017"/>')
s.t(290,470,"5V…D7",20,"#555",700,"end"); s.t(800,470,"D0…D6",20,"#555",700)
# D16 pad on right edge between D5 (i=5) and D6 (i=6)
s.o.append('<rect x="760" y="703" width="16" height="16" fill="#f5a640" stroke="#fff"/>'); s.t(800,720,"D16 pad",24,"#d03030",900)
# bat pads
s.o.append('<rect x="450" y="560" width="70" height="50" rx="6" fill="#d9d9d9" stroke="#777" stroke-width="3"/><rect x="560" y="560" width="70" height="50" rx="6" fill="#d9d9d9" stroke="#777" stroke-width="3"/>')
s.t(485,595,"BAT+",18,R,900,"middle"); s.t(595,595,"BAT−",18,K,900,"middle")
s.t(540,650,"pad spot approximate:",18,"#cfe",400,"middle"); s.t(540,674,"follow the + / − silkscreen",18,"#cfe",400,"middle")
joint(s,485,585,R); joint(s,595,585,"#555")
# wires
s.wire([(485,585),(485,520),(200,520),(200,900)],R,8); s.wire([(595,585),(620,620),(620,700),(260,700),(260,900)],K,8)
# JST
s.o.append('<rect x="160" y="900" width="140" height="70" rx="8" fill="#f2f2f2" stroke="#333" stroke-width="3"/>'); s.t(230,945,"JST-PH",22,K,800,"middle")
s.wire([(200,970),(200,1040)],R,8); s.wire([(260,970),(260,1040)],K,8)
s.box(120,1040,220,110,"LiPo","#444",fs=32,sub="red = +")
s.t(30,1200,"JST plug: cell unplugs",20,"#333"); s.t(30,1226,"while you work",20,"#333")
# divider on a scrap of perfboard
s.o.append('<rect x="560" y="880" width="460" height="420" rx="10" fill="#c8a96a" stroke="#8a6d33" stroke-width="3"/>')
s.t(790,915,"perfboard scrap (or breadboard)",20,"#4a3a1a",700,"middle")
resistor(s,700,1010,"100 kΩ",False,label="top")
resistor(s,700,1190,"100 kΩ",False,label="bottom")
joint(s,700,935); joint(s,700,1100,"#d03030"); joint(s,700,1265)
s.wire([(200,820),(700,820),(700,935)],R,6); s.dot(200,820,R,12); s.t(320,812,"BAT+ tap",22,R,800)
s.wire([(700,1100),(940,1100),(940,760),(768,760),(768,711)],"#d03030",6); s.t(950,1000,"to",22,"#d03030",800); s.t(950,1026,"D16",30,"#d03030",900)
s.wire([(700,1265),(700,1350),(260,1350),(260,1040)],K,6); s.t(420,1342,"GND (any GND pad / rail)",22,K,800)
s.note(30,1430,1020,["Order along the chain: BAT+ → 100k → TAP → 100k → GND.","The tap (middle joint) is the ONLY thing that touches D16.","Do the D16 test first: if it already reads ~half of the battery,","skip both resistors (the Plus then has its own divider).","Battery + also feeds the bead supply rail (zoom 5)."],"#fff4d6","#d9a400",fs=25)
s.save("z1.svg")

# ===== 2 MIC =====
s=S(1080,1500,"Zoom 2: Adafruit #3492 PDM mic",["Solder 5 pins (or 5 wires) along the breakout edge.","Mic hole faces OUT of the case."])
s.o.append('<rect x="290" y="220" width="500" height="460" rx="24" fill="#1a1a8a" stroke="#000" stroke-width="4"/>')
s.o.append('<rect x="490" y="320" width="100" height="80" rx="8" fill="#ccc" stroke="#555" stroke-width="3"/><circle cx="540" cy="360" r="10" fill="#333"/>'); s.t(540,440,"mic (sound hole)",20,"#fff",700,"middle")
labs=[("3V",G,"from D12 pad"),("GND",K,"to GND"),("SEL",K,"to GND (left ch.)"),("CLK",G,"from D15 pad"),("DAT",G,"to D14 pad")]
for i,(l,c,t) in enumerate(labs):
    x=350+i*95; s.o.append(f'<circle cx="{x}" cy="630" r="20" fill="#d4a017" stroke="#6b4e00" stroke-width="3"/>'); s.t(x,590,l,26,"#fff",900,"middle")
    yb=760+i*80; s.wire([(x,650),(x,yb),(830,yb)],c,7); joint(s,x,630)
    s.t(845,yb+10,t,28,c,900)
s.wire([(445,760),(445,840),(540,840)],K,5); s.dot(445,840)
s.t(30,1200,"Silkscreen order may differ on your board revision:",24,"#333",700); s.t(30,1232,"match the printed NAMES, not this left-to-right order.",24,"#333",700)
s.note(30,1270,1020,["30 AWG wire works; keep CLK and DAT short (under ~10 cm).","SEL to GND picks the left channel, which the firmware reads."],"#eafaee",G,fs=25)
s.save("z2.svg")

# ===== 3 CRANK =====
s=S(1080,1800,"Zoom 3: crank, SS14 bridge, 470 µF, zener",["Motor makes AC-ish / either-polarity DC; 4 SS14 make it one-way.","Stripe on every SS14 = cathode (the + side out)."])
s.o.append('<rect x="60" y="250" width="200" height="120" rx="20" fill="#bbb" stroke="#555" stroke-width="3"/><rect x="260" y="290" width="70" height="40" fill="#999"/>'); s.t(160,320,"N20 motor",24,K,800,"middle")
s.o.append('<rect x="40" y="270" width="20" height="25" fill="#d4a017"/><rect x="40" y="325" width="20" height="25" fill="#d4a017"/>')
s.t(280,260,"tab A (top)",20,"#555",700); s.t(280,370,"tab B (bottom)",20,"#555",700)
# bridge in diamond
A=(300,700); Bn=(300,1000)
s.wire([(40,282),(20,282),(20,700),(300,700)],O,7); s.wire([(40,338),(0+10,338),(10,1000),(300,1000)],"#2a7ab0",7)
s.t(100,690,"tab A wire",22,O,800); s.t(100,990,"tab B wire",22,"#2a7ab0",800)
# diodes: D1 A->+ , D2 B->+ , D3 GND->A, D4 GND->B
ss14(s,500,600,0); ss14(s,500,800,0); ss14(s,500,900,0); ss14(s,500,1100,0)
s.t(500,565,"D1",22,K,800,"middle"); s.t(500,765,"D3",22,K,800,"middle"); s.t(500,865,"D2",22,K,800,"middle"); s.t(500,1065,"D4",22,K,800,"middle")
for (jx,jy,jc) in [(400,700,O),(400,1000,"#2a7ab0"),(760,600,R),(760,700,R),(760,900,R),(760,1250,R),(340,1100,K),(340,1330,K)]: s.dot(jx,jy,jc,11)
# + rail right x=760, GND rail left x=380
s.wire([(300,700),(400,700),(400,600),(430,600)],O,6); s.wire([(570,600),(760,600)],R,6)  # D1 A->+
s.wire([(300,1000),(400,1000),(400,900),(430,900)],"#2a7ab0",6); s.wire([(570,900),(760,900)],R,6)  # D2 B->+
s.wire([(760,600),(760,1250)],R,7); s.t(770,580,"+ (DC)",26,R,900)
# D3: GND -> A (anode GND, cathode A): body stripe right means cathode right, so anode left from GND
s.wire([(340,1300),(340,800),(430,800)],K,6); s.wire([(570,800),(600,800),(600,700),(400,700)],O,6)
s.wire([(340,1100),(430,1100)],K,6); s.wire([(570,1100),(600,1100),(600,1000),(400,1000)],"#2a7ab0",6)
s.t(330,1330,"− (GND)",26,K,900,"end")
# cap + zener
s.o.append('<rect x="840" y="1060" width="110" height="170" rx="20" fill="#1c3f8a" stroke="#000" stroke-width="3"/><rect x="925" y="1060" width="25" height="170" fill="#9fb3d9"/>')
s.t(895,1150,"470µF",20,"#fff",800,"middle"); s.t(960,1080,"− stripe",18,"#333")
s.wire([(760,1250),(870,1250),(870,1230)],R,6); s.t(860,1290,"long leg = +",20,R,800)
s.wire([(925,1230),(925,1330),(340,1330),(340,1300)],K,6)
# zener glass
s.o.append('<rect x="790" y="1390" width="110" height="40" rx="18" fill="#e86d6d" stroke="#7a1a1a" stroke-width="3"/><rect x="790" y="1390" width="16" height="40" fill="#222"/>')
s.t(845,1460,"1N4742A 12 V zener",22,K,800,"middle"); s.t(845,1488,"black band → + line",22,R,800,"middle")
s.wire([(760,1250),(760,1410),(790,1410)],R,6); s.wire([(900,1410),(960,1410),(960,1330)],K,6)
s.wire([(760,700),(1040,700)],R,7); s.t(1040,690,"to Pololu VIN →",24,R,900,"end")
s.wire([(340,1330),(340,1560),(1040,1560)],K,7); s.t(1040,1550,"to Pololu GND →",24,K,900,"end")
s.note(30,1600,1020,["D1, D2: stripe toward the + line. D3, D4: stripe toward the","motor tab, plain end to GND. Zener: band to +. Wires only join at dots."],"#fff1e6",O,fs=24)
s.save("z3.svg")

# ===== 4 POLOLU + SUPERCAPS + SS14 =====
s=S(1080,1750,"Zoom 4: Pololu, supercaps, output SS14",["Pololu S9V11F5 turns crank voltage into a steady 5 V.","Supercap bank buffers it; one SS14 feeds the Plus 5V pin."])
s.o.append('<rect x="80" y="230" width="380" height="230" rx="10" fill="#1d6b2a" stroke="#000" stroke-width="3"/>'); s.t(270,300,"Pololu S9V11F5",26,"#fff",900,"middle")
pins=[("VIN",R,"from bridge +"),("GND",K,"common GND"),("VOUT",R,"5 V out"),("EN",K,"leave open"),("PG",K,"leave open")]
for i,(l,c,t) in enumerate(pins):
    x=120+i*75; s.o.append(f'<circle cx="{x}" cy="420" r="18" fill="#d4a017" stroke="#6b4e00" stroke-width="3"/>'); s.t(x,380,l,20,"#fff",900,"middle")
s.t(270,500,"pin order varies: go by the printed names",20,"#333",700,"middle")
s.wire([(120,438),(120,560)],R,6); s.t(120,590,"VIN ← crank +",22,R,800,"middle")
s.wire([(195,438),(195,640),(80,640)],K,6); s.t(70,650,"GND",22,K,800,"end")
s.wire([(270,438),(270,520),(600,520),(600,560)],R,7)
# supercaps series vertical
for i,(y,lab) in enumerate([(560,"CAP 1"),(860,"CAP 2")]):
    s.o.append(f'<rect x="560" y="{y}" width="80" height="210" rx="16" fill="#1a1a1a" stroke="#000" stroke-width="3"/><rect x="560" y="{y}" width="20" height="210" fill="#888"/>')
    s.t(600,y+105,lab,18,"#fff",800,"middle"); s.t(600,y+130,"3 F",18,"#fff",400,"middle")
    s.t(550,y+200,"− stripe",18,"#555",700,"end")
s.wire([(600,770),(600,860)],K,6); s.t(660,820,"cap1 − to cap2 +",20,"#333")
s.wire([(600,1070),(600,1160),(195,1160),(195,640)],K,6)
# balancers
resistor(s,760,665,"100 kΩ",False,label="across cap 1"); s.wire([(760,600),(760,560),(600,560)],K,4); s.wire([(760,730),(760,815),(600,815)],K,4)
resistor(s,760,965,"100 kΩ",False,label="across cap 2"); s.wire([(760,900),(760,815)],K,4); s.wire([(760,1030),(760,1110),(600,1110)],K,4)
# output SS14
s.wire([(600,540),(900,540),(900,1260)],R,7); s.t(910,540,"bank +",22,R,800)
ss14(s,900,1340,90); s.t(940,1310,"SS14",26,K,900); s.t(940,1340,"stripe down,",22,R,800); s.t(940,1366,"to XIAO",22,R,800)
s.wire([(900,1410),(900,1480),(600,1480)],R,7); s.dot(600,1480,R,14); s.t(580,1490,"Plus 5V pin",36,R,900,"end")
s.note(30,1560,1020,["Supercap stripe marks its − leg: cap 1 − → cap 2 +, cap 2 − → GND.","Bank holds up to 5.4 V; the 100 kΩ pair shares it evenly. EN, PG: leave open."],"#eef3ff","#1f6fd1",fs=24)
s.save("z4.svg")

# ===== 5 BEADS =====
s=S(1080,1850,"Zoom 5: 3 W beads (white D18, IR D11)",["Build this twice: white with 1.5 Ω, IR with 4.7 Ω.","Bench FET = NTE2984 (TO-220); case FET = AO3400 (SOT-23)."])
# bead star
s.o.append('<circle cx="270" cy="400" r="120" fill="#ccc" stroke="#666" stroke-width="4"/><circle cx="270" cy="400" r="40" fill="#fffbe6" stroke="#999" stroke-width="3"/>')
s.t(270,250,"bead on heatsink / Cu pad",22,K,800,"middle")
s.o.append('<rect x="160" y="385" width="40" height="30" fill="#d4a017"/><rect x="340" y="385" width="40" height="30" fill="#d4a017"/>')
s.t(150,375,"+",40,R,900,"end"); s.t(395,375,"−",40,K,900)
s.t(270,560,"+ / − marked on the bead or its tab",20,"#555",700,"middle")
joint(s,180,400,R); joint(s,360,400,"#555")
# resistor from BAT+
resistor(s,180,700,"1.5 Ω / 4.7 Ω",False,True,"1 W, gets warm")
s.wire([(180,400),(180,615)],R,7); s.wire([(180,785),(180,880)],R,7); s.t(180,920,"BAT+ rail",30,R,900,"middle")
# fet
legs=fet220(s,700,850)
s.wire([(360,400),(500,400),(500,600),(700-0,600),(700,680)],K,7); s.t(720,630,"to Drain: middle leg",22,K,800); s.t(720,656,"(metal tab = drain too)",20,"#555")
# drain leg is middle; tab also drain
s.wire([(700,740),(700,740)],K,1)
s.wire([(738,940),(738,1080)],K,7); s.gnd(738,1080); s.t(760,1110,"Source → GND",24,K,800)
# gate
resistor(s,480,1020,"100 Ω",True,label="gate resistor")
s.wire([(662,940),(662,1020),(545,1020)],P,7); s.wire([(415,1020),(200,1020)],P,7); s.t(190,1030,"D18 / D11",32,P,900,"end")
s.dot(600,1020,P,10); s.wire([(600,1020),(600,1100)],K,5); resistor(s,600,1190,"100 kΩ",False,label="gate→GND"); s.wire([(600,1255),(600,1300)],K,5); s.gnd(600,1300)
s.o.append('<line x1="700" y1="690" x2="700" y2="760" stroke="#111" stroke-width="7"/>')
# AO3400 inset
s.o.append('<rect x="40" y="1400" width="1000" height="400" rx="14" fill="#fff" stroke="#999" stroke-width="3"/>')
s.t(60,1440,"Case version: AO3400 (SOT-23), top view",26,K,900)
sot23(s,300,1600)
s.t(500,1540,"pin 1 = G (gate, 100 Ω to D-pin)",22,K,700); s.t(500,1575,"pin 2 = S (source → GND)",22,K,700); s.t(500,1610,"pin 3 = D (drain → bead −)",22,K,700)
s.t(500,1660,"Same wiring, just smaller legs.",22,"#555"); s.t(500,1695,"470 µF across BAT+ / GND near beads.",22,"#555"); s.t(500,1730,"Light ONE bead at a time.",22,K,800)
s.save("z5.svg")

# ===== 6 D19 FRONT LIGHT =====
s=S(1080,1800,"Zoom 6: D19 front light (warm-white LEDs)",["Pre-wired 0603 LEDs are the 12 V type: cut off the little","in-line resistor and fit a 100 Ω per LED."])
s.note(30,190,1020,["! Up to 4 LEDs: wire them straight off D19 (about 4 mA each).","! 5 to 10 LEDs: too much for one pin (40 mA): add an AO3400","! like the beads and feed the LEDs from 3V3 (drawing below)."],"#ffecec","#d03030",fs=26)
# FET version
sot=sot23(s,300,760,"AO3400")
s.wire([(265,815),(265,835)],P,6); resistor(s,265,900,"100 Ω",False,label="gate"); s.wire([(265,965),(265,1000),(120,1000)],P,6); s.t(110,1010,"D19",40,P,900,"end")
s.dot(170,1000,P,9); s.wire([(170,1000),(170,1060)],K,4); resistor(s,170,1140,"100 kΩ",False); s.wire([(170,1205),(170,1240)],K,4); s.gnd(170,1240)
s.wire([(335,805),(335,860),(420,860),(420,1300)],K,6); s.gnd(420,1300); s.t(440,1290,"S → GND",22,K,800)
# 3V3 rail and LEDs
s.wire([(560,560),(1040,560)],R,7); s.t(560,545,"3V3 pin / rail",26,R,900)
s.wire([(300,705),(300,640),(1040,640)],K,6); s.t(560,630,"LED − bus (to FET drain)",22,K,800)
for i in range(10):
    x=590+i*48
    s.wire([(x,560),(x,575)],R,3)
    s.o.append(f'<rect x="{x-10}" y="575" width="20" height="36" rx="5" fill="#e8d3a2" stroke="#7a5a1a" stroke-width="2"/>')
s.t(820,700,"10 × (100 Ω → LED +, LED − → bus)",22,K,800,"middle")
# detail of one LED chain
s.o.append('<rect x="560" y="760" width="480" height="420" rx="12" fill="#fff" stroke="#999" stroke-width="3"/>'); s.t(580,800,"One LED chain, close up",24,K,900)
s.wire([(620,850),(620,880)],R,6); s.t(640,865,"3V3",22,R,800)
resistor(s,620,960,"100 Ω",False); s.wire([(620,1025),(620,1050)],R,5)
s.o.append('<rect x="600" y="1050" width="40" height="22" fill="#fff3c4" stroke="#333" stroke-width="2"/>'); s.t(660,1068,"0603 LED (+ side up)",20,K,800)
s.wire([(620,1072),(620,1130)],K,5); s.t(640,1120,"− to bus",22,K,800)
s.t(800,980,"red wire = +",20,R,700); s.t(800,1010,"(pre-wired LED leads)",20,"#555")
s.note(30,1380,1020,["Straight-off-D19 version (≤4 LEDs): D19 → 100 Ω → LED → GND,","one resistor per LED, no FET. Firmware PWMs D19 for dim/bright","either way (long-press BACK)."],"#f3eaff",P,fs=24)
s.save("z6.svg")
