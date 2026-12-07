from lib import S
G="#1a9e3a"; B="#1f6fd1"; Y="#c99a00"; P="#8a2be2"; R="#d00000"
# ---------- MIC ----------
s=S(1080,1500,"Mic close-up (Adafruit #3492 PDM)",["5 mic pins, 4 wires to the Plus. SEL tied to GND (left channel)."])
s.box(620,240,400,560,"","#2b2b2b")
s.t(880,760,"PDM mic",34,"#fff",800,"middle")
pins=[("3V",R,"D12",G),("GND","#111","GND",None),("SEL","#111","→ GND (tie)",None),("CLK",G,"D15",G),("DAT",G,"D14",G)]
for i,(p,c,to,_) in enumerate(pins):
    y=310+i*100
    s.pin(620,y,p,"l",c="#fff",fs=30)
    s.wire([(611,y),(330,y)],"#111" if p in("GND","SEL") else G)
    s.dot(330,y,"#111" if p in("GND","SEL") else G,12)
    s.t(310,y+12,to,40 if p not in("GND","SEL") else 32,"#111" if p in("GND","SEL") else G,900,"end")
s.wire([(450,510),(450,410)],"#111"); s.dot(450,410); s.dot(450,510)
y=s.note(30,860,1020,["Why D12 powers it: the mic only draws 0.6 mA, so a GPIO","can feed it and switch it fully off between TALK presses.","D14 / D15 are the same pins the Sense uses for its mic,","so the ESP-SR examples carry straight over.","! D4 / D5 mic wiring was ONLY for the plain bench board.","! On the Plus, D4 = UP button and D5 = DOWN button."],"#eafaee",G)
s.save("mic.svg")
# ---------- E-INK ----------
s=S(1080,1500,"E-ink close-up (Waveshare 2.13\" V4 HAT)",["Header removed; 8 wires into the HAT's labelled holes.","Pi pin numbers shown in case you use the 40-pin holes."])
rows=[("VCC","3V3","Pi 1",R),("GND","GND","Pi 6","#111"),("DIN","D10","Pi 19",B),("CLK","D8","Pi 23",B),("CS","D9","Pi 24",B),("DC","D6","Pi 22",B),("RST","D7","Pi 11",B),("BUSY","D17 (small pad)","Pi 18",B)]
s.box(640,220,360,860,"E-ink HAT","#3a3a3a",fs=36,sub="8-pin side")
for i,(p,to,pi,c) in enumerate(rows):
    y=290+i*100
    s.pin(640,y,p,"l",c="#fff",fs=30); s.wire([(631,y),(330,y)],c); s.dot(330,y,c,12)
    s.t(310,y+12,to,38 if len(to)<6 else 30,c,900,"end"); s.t(1010,y+10,pi,22,"#888",400,"end")
s.note(30,1130,1020,["Same e-ink pins as the bench, except BUSY:","! BUSY moved from D3 (bench) to D17 (Plus).","D6 / D7 wiggle at boot; harmless while CS is high."],"#eef3ff",B)
s.save("eink.svg")
# ---------- BUTTONS ----------
s=S(1080,1560,"Buttons close-up (6 buttons)",["Each button: one leg to its pin, other leg to GND.","No resistors: the firmware turns on the internal pull-ups."])
# case layout sketch
s.o.append('<rect x="140" y="200" width="800" height="400" rx="40" fill="#5b6b3a" stroke="#222" stroke-width="4"/>')
s.o.append('<rect x="300" y="250" width="480" height="300" rx="10" fill="#e9e9e2" stroke="#222" stroke-width="3"/>')
s.t(540,410,"screen",30,"#777",700,"middle")
def btn(x,y,lab,pin,col="#222",big=False):
    r=42 if big else 32
    s.o.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{col}" stroke="#000" stroke-width="3"/>')
    s.t(x,y-r-14,lab,28,"#fff" ,900,"middle"); s.t(x,y+r+34,pin,32,"#ffd84a",900,"middle")
btn(220,290,"WIN L","D2"); btn(860,290,"WIN R","D3"); btn(220,470,"UP","D4"); btn(860,470,"DOWN","D5")
s.o.append('<circle cx="140" cy="400" r="26" fill="#222"/>'); s.t(140,350,"BACK",28,"#111",900,"middle"); s.t(140,470,"D1",34,Y,900,"middle")
s.o.append('<circle cx="958" cy="440" r="30" fill="#d22" stroke="#000" stroke-width="3"/>'); s.t(1000,410,"TALK",28,"#111",900); s.t(1000,456,"D0",30,Y,900)
# wiring diagram
s.t(30,700,"Wiring (same for all 6):",34,"#111",900)
items=[("TALK","D0"),("BACK","D1"),("WIN L","D2"),("WIN R","D3"),("UP","D4"),("DOWN","D5")]
for i,(n,p) in enumerate(items):
    y=770+i*95
    s.t(170,y+12,p,40,Y,900,"end"); s.wire([(190,y),(420,y)],Y); 
    s.o.append(f'<rect x="420" y="{y-30}" width="120" height="60" rx="10" fill="#333"/>'); s.t(480,y+10,n,22,"#fff",800,"middle")
    s.wire([(540,y),(760,y)],"#111")
s.wire([(760,770),(760,770+5*95+40)],"#111"); s.gnd(760,770+5*95+40); s.t(800,770+5*95+70,"shared GND",28,"#111",800)
s.note(30,1360,1020,["All six are on RTC pins 1 to 6, so any button wakes the","board from deep sleep. 4-leg tact switch: use 2 diagonal legs."],"#fff8e0","#c99a00",fs=25)
s.save("buttons.svg")
# ---------- LIGHTS ----------
s=S(1080,1900,"Lights close-up",["White + IR 3 W beads switch through N-MOSFETs (low side).","Front light: small LEDs straight off D19."])
def fetblock(x,top,gpio,gcol,rled,ledname,ledcol):
    # supply
    s.wire([(x,top),(x,top+40)],R); s.t(x+16,top+14,"BAT+",28,R,900)
    s.res(x,top+40,x,top+200,"1 W",rled,R)
    s.led(x,top+250,label=ledname,col=ledcol); s.wire([(x,top+200),(x,top+230)],R); s.wire([(x,top+270),(x,top+340)],"#111")
    # mosfet
    s.o.append(f'<rect x="{x-60}" y="{top+340}" width="120" height="130" rx="10" fill="#222"/>'); s.t(x,top+395,"N-FET",24,"#fff",800,"middle"); s.t(x,top+425,"AO3400 /",18,"#ccc",400,"middle"); s.t(x,top+448,"NTE2984",18,"#ccc",400,"middle")
    s.t(x+70,top+360,"D",24,"#111",800); s.t(x+70,top+470,"S",24,"#111",800)
    s.wire([(x,top+470),(x,top+520)]); s.gnd(x,top+520)
    # gate
    gy=top+405
    s.res(x-260,gy,x-60,gy,None,"100 Ω",gcol,ly=gy-34); s.t(x-60-10,gy-8,"G",24,"#fff",800,"end")
    s.wire([(x-330,gy),(x-260,gy)],gcol); s.t(x-340,gy+12,gpio,40,gcol,900,"end")
    s.dot(x-240+0,gy,gcol); 
    s.wire([(x-240,gy),(x-240,gy+40)],gcol); s.res(x-240,gy+40,x-240,gy+200,"gate→GND","100 kΩ","#111",lx=x-220+0,ly=gy+120); s.gnd(x-240,gy+200)
fetblock(560,220,"D18","#8a2be2","1.5 Ω","White","#fffbe6")
fetblock(560,880,"D11","#8a2be2","4.7 Ω","IR 850 nm","#d9b3ff")
# cap note
s.o.append('<line x1="0" y1="1500" x2="1080" y2="1500" stroke="#ccc" stroke-width="2"/>')
s.t(30,1550,"Front light (warm white, D19)",34,"#111",900)
for i in range(2):
    x=220+i*200
    s.wire([(x,1600),(x,1620)],P); s.res(x,1620,x,1760,"","100 Ω",P,lx=x+28,ly=1690)
    s.led(x,1790,col="#ffe9b0"); s.wire([(x,1810),(x,1830)]); s.gnd(x,1830)
s.wire([(150,1600),(420,1600)],P); s.t(140,1612,"D19",38,P,900,"end")
s.t(620,1600,"One 100 Ω per LED (cut off the",24,"#333"); s.t(620,1632,"12 V LEDs' built-in resistor).",24,"#333")
s.t(620,1674,"About 4 mA each; PWM dims it.",24,"#333"); s.t(620,1716,"Add more LEDs in parallel,",24,"#333"); s.t(620,1748,"each with its own 100 Ω.",24,"#333")
s.t(780,300,"470 µF across",24,"#333"); s.t(780,330,"BAT+ to GND,",24,"#333"); s.t(780,360,"near the beads.",24,"#333"); s.t(780,400,"Light ONE bead",24,"#111",800); s.t(780,430,"at a time.",24,"#111",800)
s.save("lights.svg")
