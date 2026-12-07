from lib import S
s=S(1080,1640,"Battery % divider (D16)",["The ADC pin can only take 3.3 V; a full LiPo is 4.2 V.","So D16 must see HALF the battery voltage, never all of it."])
y=s.note(30,190,1020,["! STEP 1: test first (USB unplugged)","Battery soldered to the BAT+ / BAT− pads.","Meter: red on the D16 pad, black on GND.","About half the battery (e.g. 1.9 to 2.1 V): divider is","   built in. Wire NOTHING to D16. Done.","About 0 V (or wandering): no divider. Do step 2."])
s.t(30,y+60,"STEP 2: add two 100 kΩ resistors",36,"#d03030",900)
# drawing
X=330; top=y+150
s.box(80,top,220,110,"LiPo","#444",sub="1S cell")
s.wire([(300,top+30),(X,top+30)],"#d00000")
s.o=[o for o in s.o]; s.t(310,top+20,"+",34,"#d00000",900)
# BAT+ node
s.wire([(X,top+30),(X+340,top+30)],"#d00000"); s.dot(X+340,top+30,"#d00000")
s.t(X+360,top+40,"BAT+ pad (underside)",28,"#d00000",800)
Rx=X+120
s.dot(Rx,top+30,"#d00000")
s.res(Rx,top+30,Rx,top+330,"top resistor","100 kΩ","#d00000")
s.dot(Rx,top+330,"#d03030",13)
s.wire([(Rx,top+330),(Rx+390,top+330)],"#d03030"); s.dot(Rx+390,top+330,"#d03030")
s.t(Rx+405,top+320,"D16 pad",40,"#d03030",900); s.t(Rx+405,top+352,"GPIO10",24,"#555")
s.t(Rx-30,top+340,"tap",28,"#d03030",800,"end")
s.res(Rx,top+330,Rx,top+630,"bottom resistor","100 kΩ","#111")
s.gnd(Rx,top+630); s.t(Rx+50,top+665,"GND pin",30,"#111",800)
# optional cap
cx=Rx+250
s.wire([(cx,top+330),(cx,top+440)],"#111"); s.wire([(cx-30,top+440),(cx+30,top+440)],w=6); s.wire([(cx-30,top+460),(cx+30,top+460)],w=6); s.wire([(cx,top+460),(cx,top+630)]); s.gnd(cx,top+630)
s.t(cx+45,top+455,"100 nF",26,"#111",800); s.t(cx+45,top+485,"optional:",22,"#555"); s.t(cx+45,top+511,"steadier reading",22,"#555")
s.dot(cx,top+330)
# LiPo - to gnd
s.wire([(300,top+85),(300,top+85)]); s.wire([(190,top+110),(190,top+200)]); s.gnd(190,top+200); s.t(210,top+190,"BAT− pad",26,"#111",700)
yy=top+760
s.note(30,yy,1020,["Equal resistors = 2:1, which matches the firmware","(LIB_BAT_DIVIDER_X100 = 200). The 100 kΩ pair draws","only about 21 µA, fine to leave on all the time.","Any equal pair from 47k to 220k works; keep them equal.","! Never wire BAT+ straight to D16: 4.2 V can kill the pin."],"#eef6ff","#1f6fd1")
s.save("battery.svg")
