from lib import S
R="#d00000"; K="#111"; O="#c05a00"; Bl="#2a7ab0"; SV="#9aa0a6"
W,H=2160,1720
s=S(W,H,"Crank board on 9 x 30 perfboard (top view, parts side)",["Columns 1-30 left to right, rows 1-9 top to bottom. Grey = bare wire or solder trail on the BACK. Coloured = insulated wire.",
 "Row 1 = + line (after the bridge). Row 9 = GND line. Wires only join where they share a pad."])
X0,Y0,P=190,330,60
def x(c): return X0+(c-1)*P
def y(r): return Y0+(r-1)*P
s.o.append(f'<rect x="{x(1)-40}" y="{y(1)-40}" width="{29*P+80}" height="{8*P+80}" rx="10" fill="#c8a96a" stroke="#8a6d33" stroke-width="3"/>')
for c in range(1,31):
    s.t(x(c),y(1)-50,str(c),18,"#555",700,"middle")
    for r in range(1,10): s.o.append(f'<circle cx="{x(c)}" cy="{y(r)}" r="13" fill="#e9c46a" stroke="#8a6d33" stroke-width="2"/><circle cx="{x(c)}" cy="{y(r)}" r="5" fill="#5a4318"/>')
for r in range(1,10): s.t(x(1)-52,y(r)+7,str(r),18,"#555",700,"end")
def tr(pts,c=SV,w=11): s.o.append(f'<polyline points="{" ".join(f"{x(a)},{y(b)}" for a,b in pts)}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" opacity="0.95"/>')
def wire(pts,c,w=7): s.o.append(f'<polyline points="{" ".join(f"{x(a)},{y(b)}" for a,b in pts)}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')
def ss14(c1,r1,c2,r2,lab):
    # body between pads, stripe at (c2,r2)
    import math
    x1,y1,x2,y2=x(c1),y(r1),x(c2),y(r2); mx,my=(x1+x2)/2,(y1+y2)/2
    ang=math.degrees(math.atan2(y2-y1,x2-x1))
    s.o.append(f'<g transform="rotate({ang} {mx} {my})"><rect x="{mx-34}" y="{my-20}" width="68" height="40" rx="4" fill="#333"/><rect x="{mx+18}" y="{my-20}" width="10" height="40" fill="#eee"/></g>')
    s.t(mx+(28 if x1==x2 else 0),my+(6 if x1==x2 else -26),lab,18,K,900,"start" if x1==x2 else "middle")
# --- buses
tr([(5,1),(13,1)]); tr([(7,9),(19,9)])
s.t(x(13)+20,y(1)-14,"+ line",20,R,900); s.t(x(26),y(9)+62,"GND line (row 9)",20,K,900,"middle")
# --- node A / B
tr([(5,2),(5,4)]); tr([(5,4),(6,4)])   # A: D1 anode, motor A, D3 stripe
tr([(5,6),(5,8)]); tr([(4,7),(5,7)]); tr([(5,6),(6,6)])   # B
# GND jumper col7 rows 4-9
tr([(7,4),(7,9)])
# D2 jumper col4 rows 1-6
wire([(4,6),(4,1)],R,6); tr([(4,1),(5,1)])
# diodes
ss14(5,2,5,1,"D1"); ss14(7,4,6,4,"D3"); ss14(7,6,6,6,"D4"); ss14(4,7,4,6,"D2")
# motor wires
wire([(5,3),(5.5,3.5),(2.2,3.5)],O,8); s.t(x(1)-50,y(3.5)-14,"motor A",20,O,900,"end")
wire([(5,8),(2.2,8)],Bl,8); s.t(x(1)-50,y(8)-14,"motor B",20,Bl,900,"end")
for c,r,col in [(5,3,O),(5,8,Bl)]: s.dot(x(c),y(r),col,12)
# 470uF standing at (9,2)+ (9,3)-
s.o.append(f'<circle cx="{x(9)}" cy="{y(2.5)}" r="44" fill="#1c3f8a" stroke="#000" stroke-width="3" opacity="0.85"/><path d="M {x(9)+20} {y(2.5)-38} A 44 44 0 0 1 {x(9)+20} {y(2.5)+38}" fill="#9fb3d9" opacity="0.9"/>')
s.t(x(9),y(2.5)+6,"470µF",16,"#fff",900,"middle")
tr([(9,2),(9,1)]); tr([(9,1),(13,1)]); tr([(9,3),(9,9)])
s.t(x(9)-52,y(2)-6,"+",28,R,900,"end"); s.t(x(9)-52,y(3)+10,"−",28,K,900,"end")
# zener col 11 rows 1..9 band at row1
s.o.append(f'<rect x="{x(11)-6}" y="{y(1)}" width="12" height="{8*P}" fill="#bbb"/>')
s.o.append(f'<rect x="{x(11)-16}" y="{y(4)}" width="32" height="{1.6*P}" rx="12" fill="#e86d6d" stroke="#7a1a1a" stroke-width="2"/><rect x="{x(11)-16}" y="{y(4)}" width="32" height="12" fill="#222"/>')
s.t(x(11)+26,y(5),"zener",18,K,900); s.t(x(11)+26,y(5)+22,"band UP",18,R,900)
# pololu col 14 rows 3-7
s.o.append(f'<rect x="{x(13.4)}" y="{y(2.6)}" width="{1.5*P}" height="{4.8*P}" rx="6" fill="#1d6b2a" opacity="0.92"/>')
s.t(x(14.15),y(2.6)-8,"Pololu",18,"#1d6b2a",900,"middle")
for r in range(3,8): s.o.append(f'<circle cx="{x(14)}" cy="{y(r)}" r="12" fill="#d4a017"/>')
s.t(x(14)+22,y(5)+6,"5 pins",15,"#fff",700)
# pololu wires by name (labels off-board)
wire([(14,3),(13,2.3),(13,1)],R,6); s.t(x(12.5),y(2.3)+8,"VIN",17,R,900,"end")
wire([(14,7),(13,8),(13,9)],K,6); s.t(x(12.6),y(8)+6,"GND",17,K,900,"end")
wire([(14,5),(16,5),(16,2),(19,2)],"#e07000",6); s.t(x(16)-8,y(2)-14,"VOUT",17,"#e07000",900,"end")
s.t(x(14),y(9)+62,"Pololu pin spots are an example: wire by PRINTED names. EN, PG: nothing",18,"#333",700,"middle")
# supercaps lying flat, leads at col 19
for (rp,rn,lab) in [(3,4,"CAP 1  3 F"),(6,7,"CAP 2  3 F")]:
    s.o.append(f'<rect x="{x(19.6)}" y="{y(rp)-30}" width="{8*P}" height="{(rn-rp)*P+60}" rx="30" fill="#1a1a1a" opacity="0.88"/><rect x="{x(19.6)}" y="{y(rn)+16}" width="{8*P}" height="14" fill="#888"/>')
    s.t(x(23.5),y(rp)+38,lab,20,"#fff",900,"middle")
    wire([(19,rp),(19.6,rp)],"#bbb",5); wire([(19,rn),(19.6,rn)],"#bbb",5)
s.t(x(28),y(4)+50,"− stripe side",15,"#333",700,"middle")
tr([(19,2),(19,3)]); tr([(19,4),(19,6)]); tr([(19,7),(19,9)])
# balancers standing at col 17
for (r1,r2) in [(3,4),(6,7)]:
    s.o.append(f'<rect x="{x(17)-15}" y="{y(r1)-8}" width="30" height="{P+16}" rx="12" fill="#e8d3a2" stroke="#7a5a1a" stroke-width="2"/>')
    tr([(17,r1),(19,r1)],SV,9); tr([(17,r2),(19,r2)],SV,9)
s.t(x(17),y(5)+6,"100k ×2",16,K,900,"middle")
# output ss14 at row 2 cols 28-29, bank+ jumper insulated over caps on row 1.5
wire([(19,2),(19,1),(28,1),(28,2)],R,6); s.t(x(23.5),y(1)-14,"bank + (insulated, over the caps)",17,R,900,"middle")
ss14(28,2,29,2,"OUT SS14")
wire([(29,2),(30,2),(31,2)],R,8); s.t(x(31)+14,y(2)+8,"→ Plus 5V",22,R,900)
tr([(19,9),(30,9)]); wire([(30,9),(31,9)],K,8); s.t(x(31)+14,y(9)+8,"→ Plus GND",22,K,900)
# steps
steps=["HOW TO BUILD (follow in order)",
"1. Bridge (SS14 = surface-mount; tin both pads, lay the diode across, stripe = white end):",
"     D1 (5,2)→stripe(5,1)   D2 (4,7)→stripe(4,6)   D3 (7,4)→stripe(6,4)   D4 (7,6)→stripe(6,6).",
"2. Solder trails on the back: A node (5,2)-(5,4)-(6,4); B node (5,6)-(5,8) + (4,7)-(5,7) + (5,6)-(6,6);",
"     GND jumper col 7 rows 4→9. D2 stripe (4,6) → INSULATED wire up col 4 to (4,1) (it passes node A).",
"     Keep (4,6)/(5,6) and (6,4)/(6,6) apart: no solder between them.",
"3. Motor tab A wire into (5,3), tab B into (5,8). Any way round: the bridge sorts out polarity.",
"4. 470 µF standing: long + leg (9,2), − leg (9,3). Trail (9,2)-(9,1); bare wire (9,3) down to (9,9).",
"5. Zener lying along column 11, BAND at row 1 (+), other leg at row 9 (GND).",
"6. + line: trail row 1, cols 4→13.  GND line: trail row 9, cols 7→30.",
"7. TEST: crank, meter row 1 (red) vs row 9 (black): positive either crank direction. Then add the Pololu.",
"8. Pololu pins in col 14, rows 3-7. Wire by PRINTED names: VIN→(13,1), GND→(13,9), VOUT→(19,2). EN, PG empty.",
"9. TEST: crank, Pololu VOUT reads about 5 V.","10. Supercaps flat, leads at col 19: cap1 + (19,3) / − (19,4), cap2 + (19,6) / − (19,7).",
"     Trails (19,2)-(19,3), (19,4)-(19,6), (19,7)-(19,9). 100k standing in col 17 across each cap.",
"11. Output SS14 (28,2)→stripe(29,2); insulated bank+ wire (19,2)→(28,2) over the caps. Wire (29,2)→Plus 5V, (30,9)→Plus GND."]
yy=y(9)+150
for i,t in enumerate(steps): s.t(40,yy+i*42,t,24 if i else 28,"#111",900 if i==0 or t[:2] in("7.","9.") else 400)
s.save("perf.svg")
