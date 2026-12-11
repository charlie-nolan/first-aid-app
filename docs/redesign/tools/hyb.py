import sys; sys.argv=['gen','X']
exec(open('gen.py').read().split("which=sys.argv[1]")[0])
def stepscreen(title, i, n, text, cite, lead=None, name='', label=''):
    cmd('new'); header(title, f'{i+1} of {n}')
    y=TOP+3
    if lead: cmd(f'text 0 0 3 {TOP+1} 244 {lead}'); y=TOP+18
    st=next((k for k in (2,1,0) if measure(k,0,242,text)<=96-y),0)
    cmd(f'wrap {st} 0 3 {y} 242 90 {text}')
    for d in range(n):
        x=125-n*6+d*12; cmd(f'rect {x} 98 8 8')
        if d<=i: cmd(f'fill {x} 98 8 8')
    cmd('hline 0 249 107'); cmd(f'text 0 0 3 108 244 {cite}'); save(name,label)
def qscreen(title,q,ans,foot,name,label):
    cmd('new'); header(title); cmd(f'text 1 1 3 {TOP+1} 244 {q}'); tiles(ans, TOP+19, 0); footer(foot); save(name,label)
qscreen('Bleeding',Q,QA,f'TALK: why   {QC}','H1','1  Topic opens on the question + tiles')
crit=QP[1:]
stepscreen('Why: life-threatening',0,len(crit),crit[0][2:],QC,'Bleeding is considered life-threatening when--','H2','2  TALK: "why" as big one-per-screen checks')
qscreen('Bleeding: arm or leg','Have a tourniquet?',['Yes, have a tourniquet','No tourniquet','',''],f'TALK: why   ATP 4-02.11, para 4-6','H3','3  Tile 1 (Arm or leg): next question')
stepscreen(TQ,0,9,STEPS[0],TC,None,'H4','4  Tile 1 (Yes): action card as step pages')
stepscreen(TQ,3,9,STEPS[3],TC,None,'H5','5  A long step drops to medium text to fit')
stepscreen(TQ,4,9,STEPS[4],TC,None,'H6','6  DOWN: next step')
qscreen(TQ,'What now?',TA,'UP: back through the steps','H7','7  After the last step: tiles again')
NT='If a TQ is not available, pack the wound and hold direct pressure over the source of the heaviest bleed, FIRST. If this fails to control the bleeding in an arm or leg, only then consider an alternate improvised TQ.'
ss=sentences(NT)
stepscreen('No tourniquet',0,3,ss[0],'ATP 4-02.11, para 4-80',None,'H8','8  Prose passages split one sentence per page')
cmd('new'); header('No tourniquet','3 of 3')
cmd('text 0 1 9 17 238 WARNING'); cmd('wrap 2 0 9 33 236 60 Avoid packing wounds in the chest or abdomen.')
cmd('fill 0 16 4 90')
cmd('hline 0 249 107'); cmd('text 0 0 3 108 244 ATP 4-02.11, para 4-51'); save('H9','9  A WARNING gets its own marked page')
P.stdin.close(); P.wait()
import json; json.dump([{'title':'A + B hybrid: tile questions lead into big-text step pages','screens':[[p,l] for p,l in screens]}], open('hyb.json','w'))
