import subprocess, json
LIB='/home/user/first-aid-app/pipeline/plb/build/library.bin'
P=subprocess.Popen(['/home/user/mock/mock',LIB],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
def cmd(s): P.stdin.write(s+'\n'); P.stdin.flush()
_w={}
def width(st,b,s):
    k=(st,b,s)
    if k not in _w: cmd(f'width {st} {b} {s}'); _w[k]=int(P.stdout.readline())
    return _w[k]
LH={0:14,1:16,2:20}
W_=[242]
OUT='/home/user/mock/out'; screens=[]
def save(n,l): p=f'{OUT}/{n}.pbm'; cmd(f'save {p}'); screens.append((p,l))
def layout(st,words,w=242):
    w=W_[0]
    lines=[[]]; 
    for wd in words:
        t=' '.join(x for x,_ in lines[-1]+[wd])
        if lines[-1] and width(st,0,t)>w: lines.append([wd])
        else: lines[-1].append(wd)
    return lines
def body(text,swap=None,y0=33,y1=96,x0=3):
    # swap = (original, replacement): replacement words are underlined
    words=[]
    if swap:
        a,b=text.split(swap[0]); 
        words=[(x,0) for x in a.split()]+[(x,1) for x in swap[1].split()]+[(x,0) for x in b.split()]
        # punctuation glued to the end stays plain
    else: words=[(x,0) for x in text.split()]
    W_[0]=245-x0
    for st in (2,1,0):
        L=layout(st,words)
        if len(L)*LH[st]<=y1-y0: break
    y=y0
    for ln in L:
        x=x0; cmd(f'text {st} 0 {x0} {y} 244 '+' '.join(t for t,_ in ln))
        for i,(t,f) in enumerate(ln):
            pre=' '.join(tt for tt,_ in ln[:i]); px=x0+(width(st,0,pre+' ') if i else 0); tw=width(st,0,t.rstrip('.,'))
            if f:
                for k in (0,1): cmd(f'hline {px} {px+tw} {y+LH[st]-2+k}')
        y+=LH[st]
def chrome(title,i,n,cite,tag='KIT',banner='Gaping cut  -  left calf'):
    cmd('new'); cmd(f'text 0 1 3 1 150 {title}')
    cnt=f'{i} of {n}' if n else ''
    if cnt: cmd(f'rtext 0 0 247 1 {cnt}')
    tw=width(0,1,tag)+6; xr=247-(width(0,0,cnt)+6 if cnt else 0)
    cmd(f'text 0 1 {xr-tw+3} 1 {tw} {tag}'); cmd(f'inv {xr-tw} 1 {tw} 13')
    cmd('hline 0 249 15')
    # banner: the filled blanks, white on black
    cmd(f'text 0 1 6 17 238 {banner}'); cmd('inv 0 16 250 15')
    if n:
        for d in range(n):
            x=125-n*6+d*12; cmd(f'rect {x} 98 8 8')
            if d<i: cmd(f'fill {x} 98 8 8')
    cmd('hline 0 249 107'); cmd(f'text 0 0 3 108 244 {cite}')
SM='Ship\'s Medicine Chest'
steps=[
 ('The health care provider must scrub hands thoroughly, preferably with an antibacterial soap.',f'{SM}, wound care: infection control',None,'Prep: wash hands'),
 ('If available, use sterile gloves.',f'{SM}, wound care: infection control',None,'Prep: gloves'),
 ('All visible fragments of dirt and/or foreign material should be removed with sterile forceps.',f'{SM}, wound care: infection control',None,'Clean: pick out dirt'),
 ('The skin area surrounding the wound should be cleansed, and the wound area itself should be flushed with sterile water.',f'{SM}, wound care: infection control',None,'Flush'),
 ('WARN',f'{SM}, methods of wound closure',None,'Check before closing (WARNING page)'),
 ('The area around the skin must be dry for effective taping.',f'{SM}, methods of wound closure',None,'Dry the skin'),
 ('Once the wound is cleansed and bleeding has ceased, try to hold the edges together, either touching or approximate, with butterfly strips or strips of half-inch tape directly over the wound.',f'{SM}, methods of wound closure',None,'Long step drops to a smaller size'),
 ('The strips should extend 1 1/2 to 2 inches on either side of the wound, and be placed over the wound with half-inch gaps between tapes.',f'{SM}, methods of wound closure',None,'Strip size and spacing'),
 ('Pinch the wound closed and apply the tape to hold it, starting at the ends and working toward the middle of the wound.',f'{SM}, methods of wound closure',None,'Pinch and tape, ends first'),
 ('Evaluate the closure by putting the patient through gentle range of motion of the limb or area involved.',f'{SM}, methods of wound closure',('the limb or area involved','the calf'),'Marked swap: "the limb or area involved" -> "the calf"'),
 ('Place sterile gauze on the wound.',f'{SM}, principles of bandaging',None,'Dress'),
 ('Wrap with gauze roll or cloth strips, in spiral or a figure 8 fashion to secure.',f'{SM}, principles of bandaging',None,'Wrap'),
 ('All dressings should be changed daily.',f'{SM}, principles of bandaging',None,'Last step'),
]
n=len(steps)
for i,(t,c,sw,lab) in enumerate(steps):
    chrome('Close a gaping cut',i+1,n,c)
    if t=='WARN':
        cmd('fill 0 32 4 64'); cmd('text 0 1 9 33 238 WARNING: DO NOT CLOSE IF')
        body('At no time should dirty or infected wounds be closed. Wounds that continue to bleed inside, particularly if deep, should not be closed either.',y0=48,x0=9)
    else: body(t,sw)
    save(f'BF{i+1:02d}',f'{i+1}. {lab}')
# end screen: tiles
cmd('new'); cmd('text 0 1 3 1 200 Close a gaping cut'); cmd('hline 0 249 15')
cmd('text 0 1 6 17 238 Gaping cut  -  left calf'); cmd('inv 0 16 250 15')
cmd('text 1 1 3 33 244 Done. What next?')
labels=['Signs of infection','Deeper reading','Evacuate?','']
top=51; h=(107-top)//2; w=125
for i,l in enumerate(labels):
    if not l: continue
    x=(i%2)*w; y=top+(i//2)*h; cmd(f'rect {x+1} {y+1} {w-2} {h-2}')
    bx=x+3 if i%2==0 else x+w-14; cmd(f'text 0 1 {bx+3} {y+2} 10 {i+1}'); cmd(f'inv {bx} {y+3} 11 13')
    cmd(f'wrap 0 0 {x+17 if i%2==0 else x+5} {y+3} {w-24} {h-4} {l}')
cmd('hline 0 249 107'); cmd(f'text 0 0 3 108 244 UP: back through the steps'); save('BF14','After the last step: what next')
# makeshift flip
chrome('Close a gaping cut',1,2,'ATP 3-50.21, Gaping Wounds',tag='MAKESHIFT')
body('If a wound is gaping, you can bring the edges together with adhesive tape cut in the form of a "butterfly" or "dumbbell".'); save('BF15','Makeshift button: same endpoint, no kit, 1 of 2')
chrome('Close a gaping cut',2,2,f'{SM}, principles of bandaging',tag='MAKESHIFT')
body('...if sterile supplies are not available, use clean sheets, towels, or clothing torn into 2" or 3" strips.'); save('BF16','Makeshift 2 of 2')
P.stdin.close(); P.wait()
json.dump([{'title':'Procedure endpoint: close a gaping cut (with kit by default, makeshift on one button)','screens':[[p,l] for p,l in screens]}],open('bf.json','w'))
