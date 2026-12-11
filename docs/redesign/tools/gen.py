import subprocess, re, os, sys
LIB='/home/user/first-aid-app/pipeline/plb/build/library.bin'
P=subprocess.Popen(['/home/user/mock/mock',LIB],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
def cmd(s): P.stdin.write(s.replace('\n',' ')+'\n'); P.stdin.flush()
def measure(st,b,w,s):
    cmd(f'measure {st} {b} 0 0 {w} 999 {s}'); return int(P.stdout.readline())
LH={0:14,1:16,2:20}
OUT='/home/user/mock/out'; screens=[]
def save(name,label):
    p=f'{OUT}/{name}.pbm'; cmd(f'save {p}'); screens.append((p,label))
TOP=16; FT=107  # body area TOP..FT-1
def header(title,right=''):
    cmd(f'text 0 1 3 1 {200 if right else 244} {title}')
    if right: cmd(f'rtext 0 0 247 1 {right}')
    cmd('hline 0 249 15')
def footer(s):
    cmd('hline 0 249 107'); cmd(f'text 0 0 3 108 244 {s}')
def sentences(t):
    return re.split(r'(?<=[.!?;:])\s+', t)
def paginate(paras, st=0, w=242, h=FT-TOP-2, gap=3):
    """pages of paragraphs, broken only between sentences"""
    pages=[]; cur=[]; used=0
    q=list(paras)
    while q:
        p=q.pop(0)
        hp=measure(st,0,w,p)
        if used+hp<=h: cur.append(p); used+=hp+gap; continue
        bullet=p.startswith('- '); body=p[2:] if bullet else p
        ss=sentences(body); take=[]
        for i in range(len(ss)):
            t=('- ' if bullet else '')+' '.join(ss[:i+1])
            if used+measure(st,0,w,t)<=h: take=ss[:i+1]
            else: break
        if take and cur is not None:
            cur.append(('- ' if bullet else '')+' '.join(take)); rest=' '.join(ss[len(take):])
            q.insert(0,rest)
        else:
            if not cur:  # single sentence bigger than page: force
                cur.append(p); pages.append(cur); cur=[]; used=0; continue
            q.insert(0,p)
        pages.append(cur); cur=[]; used=0
    if cur: pages.append(cur)
    return pages
def draw_page(paras, st=0, gap=3):
    y=TOP+1
    for p in paras:
        cmd(f'wrap {st} 0 3 {y} 242 200 {p}'); y+=measure(st,0,242,p)+gap
def tiles(labels, top, st=1):
    """2x2 answer tiles; number badge on the side of its button"""
    h=(FT-top)//2; w=125
    for i,l in enumerate(labels):
        if not l: continue
        x=(i%2)*w; y=top+(i//2)*h
        cmd(f'rect {x+1} {y+1} {w-2} {h-2}')
        bx = x+3 if i%2==0 else x+w-14; cmd(f'fill {bx} {y+3} 11 13'); cmd(f'inv {bx} {y+3} 11 13')
        cmd(f'ctext 0 1 {bx+6} {y+2} {i+1}'); cmd(f'inv {bx} {y+3} 11 13')
        tx = x+17 if i%2==0 else x+5
        cmd(f'wrap {st} 0 {tx} {y+2} {w-24} {h-4} {l}')

Q='Is the bleeding life-threatening?'
QP=['The priority in caring for a casualty, should be to identify and stop life-threatening bleeding and prevent them from bleeding to death. Bleeding is considered life-threatening when--',
'- There is pulsing or steady bleeding from the wound.','- The overlying clothes are soaked with blood.','- Blood is pooling on the ground.',
'- There is a traumatic amputation of an extremity.','- Bandages or makeshift bandages used to cover the wound are ineffective and are steadily becoming soaked with blood.',
'- There was prior bleeding, and the patient is now in shock (unconscious, confused, and pale).']
QA=['Arm or leg','Neck, armpit or groin','Bleeding is controlled','']
QC='ATP 4-02.11, para 4-5'
TQ='Apply a tourniquet'
STEPS=['Remove TQ from JFAK and/or carrying pouch.','Insert the wounded extremity through the loop of the self-adhering band or route the band around the limb, passing the tip through the slit of the routing buckle.',
'Position the TQ above the bleeding site, high on the extremity over the clothing/uniform.','Ensure that all the slack in the self-adhering band is pulled through the routing buckle before the band is fastened back on itself and the windlass is twisted.',
'Twist the rod until bleeding has stopped (complete steps 1-5 in under 1 min).','Lock the windlass rod in place with the windlass clip.','Route the self-adhering band around the rod and between the clips.',
'Secure the windlass safety strap.','If no other major bleeding is present, move to cover. Note. Do not document TQ application time until the TFC phase.']
TA=['One-handed (self-aid)','Still bleeding','Bleeding stopped','']
TC='ATP 4-02.11, para 4-43'
which=sys.argv[1]
if which=='A':
    # Bleeding question: answer on screen 1
    cmd('new'); header('Bleeding'); cmd(f'text 1 1 3 {TOP+1} 244 {Q}'); tiles(QA, TOP+19, 0); footer(f'TALK: read why   {QC}'); save('A1',f'A  Bleeding question: you can answer on screen 1')
    pg=paginate(QP)
    for i,p in enumerate(pg[:2]):
        cmd('new'); header('Why: '+Q, f'{i+1}/{len(pg)}'); draw_page(p); footer(QC); save(f'A{2+i}',f'A  TALK opens "why": the passage, {i+1} of {len(pg)}, sentence breaks')
    # Tourniquet: key steps first
    cmd('new'); header(TQ,'key steps'); draw_page(['- '+STEPS[2],'- '+STEPS[4],'- '+STEPS[5]]); footer(f'TALK: all 9 steps   {TC}'); save('A4','A  Tourniquet card opens on 3 key verbatim lines')
    pg=paginate(['- '+s for s in STEPS])
    cmd('new'); header('All steps: '+TQ, f'1/{len(pg)}'); draw_page(pg[0]); footer(TC); save('A5',f'A  TALK: the full steps, 1 of {len(pg)}')
    cmd('new'); header(TQ); cmd(f'text 1 1 3 {TOP+1} 244 What now?'); tiles(TA, TOP+19, 0); footer('TALK: back to steps'); save('A6','A  DOWN from any page: the answers')
if which=='B':
    crit=QP[1:]
    for k,i in enumerate([0,2]):
        cmd('new'); header('Bleeding', f'{i+1}/{len(crit)}'); cmd(f'text 0 0 3 {TOP+1} 244 Bleeding is considered life-threatening when--')
        cmd(f'wrap 2 0 3 {TOP+20} 242 80 {crit[i][2:]}')
        for d in range(len(crit)):
            x=125-len(crit)*6+d*12; cmd(f'rect {x} 98 8 8')
            if d<=i: cmd(f'fill {x} 98 8 8')
        footer(QC) if False else None
        cmd('hline 0 249 107'); cmd(f'text 0 0 3 108 244 {QC}')
        save(f'B{1+k}',f'B  One check per screen ({i+1} of {len(crit)}), large text')
    cmd('new'); header('Bleeding'); cmd(f'text 1 1 3 {TOP+1} 244 {Q}'); tiles(QA, TOP+19, 0); footer('UP: back through the checks'); save('B3','B  After the last check: the answers')
    for k,i in enumerate([0,4]):
        cmd('new'); header(TQ, f'step {i+1} of 9')
        cmd(f'wrap 2 0 3 {TOP+3} 242 80 {STEPS[i]}')
        for d in range(9):
            x=125-9*6+d*12; cmd(f'rect {x} 98 8 8')
            if d<=i: cmd(f'fill {x} 98 8 8')
        cmd('hline 0 249 107'); cmd(f'text 0 0 3 108 244 {TC}')
        save(f'B{4+k}',f'B  Tourniquet as a checklist: step {i+1} of 9')
    cmd('new'); header(TQ); cmd(f'text 1 1 3 {TOP+1} 244 Did it work?'); tiles(TA, TOP+19, 0); footer('UP: back through the steps'); save('B6','B  After step 9: the answers')
if which=='C':
    pg=paginate(QP); n=len(pg)+1
    for i,p in enumerate(pg[:2]):
        cmd('new'); header(Q, f'{i+1}/{n}'); draw_page(p); footer(QC); save(f'C{1+i}',f'C  Same passage, clean header, page {i+1} of {n}, ends on a sentence')
    cmd('new'); header(Q, f'{n}/{n}'); tiles(QA, TOP, 1); footer(''); save('C3',f'C  Last page: the answers (as today)')
    pg=paginate(['- '+s for s in STEPS]); n=len(pg)+1
    for i,p in enumerate(pg[:2]):
        cmd('new'); header(TQ, f'{i+1}/{n}'); draw_page(p); footer(TC); save(f'C{4+i}',f'C  Tourniquet steps, page {i+1} of {n}')
    cmd('new'); header(TQ, f'{n}/{n}'); tiles(TA, TOP, 1); footer(''); save('C6','C  Last page: the answers')
P.stdin.close(); P.wait()
import json; json.dump(screens, open(f'{OUT}/{which}.json','w'))
