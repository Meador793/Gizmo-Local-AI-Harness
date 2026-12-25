import os, sys, time, tempfile, shutil
os.environ["GIZMO_WIKI"]=os.environ.get("WZ") or os.path.join(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir(),"gw")
sys.path.insert(0,"app")
import wiki, refs, skills
for c in wiki.CHOICES:
    try: print("CHOICE",c,wiki.newest(c))
    except Exception as e: print("CHOICE",c,"FAILED",repr(e))
print(wiki.state())
Q=[l.split("|") for l in """why is the sky blue|scatter
who invented the telephone|Bell
how tall is mount everest|8,848
when did world war 2 end|1945
what is the capital of australia|Canberra
who wrote pride and prejudice|Austen
how does a vaccine work|immun
what is photosynthesis|light
how many bones are in the human body|206
who painted the mona lisa|Leonardo
what causes earthquakes|plate,crust,lithosphere
what is a black hole|gravity
how do airplanes fly|lift,thrust
who was the first person on the moon|Armstrong
who first climbed mount everest|Hillary
what language do they speak in brazil|Portuguese
how far is the moon from earth|384,38,356
what is the boiling point of water|100
who was the 16th president of the united states|Lincoln
when was the declaration of independence signed|1776
what is inflation in economics|price
how does a refrigerator work|heat
what is the largest planet|Jupiter
who discovered penicillin|Fleming
what does the heart do|blood
what's the difference between a crocodile and an alligator|snout,jaw,teeth
who made cotton eye joe|Rednex,folk,NONE
how do I tie a bowline knot|bowline,NONE
what is the tallest building in the world|Burj
what happened to the titanic|iceberg
how do you treat a burn|water,cool
who was cleopatra|Egypt
what year did the berlin wall fall|1989
what do pandas eat|bamboo
how old is the universe|13.
who is the president of france|Macron
how long is the great wall of china|km
what is dna made of|nucleotide
who wrote romeo and juliet|Shakespeare
when did the roman empire fall|476,1453
what is the speed of light|299
how do volcanoes form|magma
who founded microsoft|Gates
what is the deepest lake in the world|Baikal
why did the chicken cross the road|joke,riddle
what is a zorblaxian framistan|NONE""".splitlines()]
KINDS=sys.argv[1:] or ['simple','popular']
for kind in KINDS:
    print('=====',kind)
    # start, stop half way, carry on
    print('start',wiki.download(kind) if not wiki.installed() else 'have it')
    t=time.time(); paused=False
    while wiki.job["stage"]:
        if not paused and wiki.job["got"]>50e6:
            wiki.stop(); paused=True
            while wiki.job["stage"]: time.sleep(.1)
            print("paused at",wiki.job["got"],wiki.state()["part"]); print("again",wiki.download(kind))
        time.sleep(.5)
        if time.time()-t>2400: wiki.stop(); break
    print("took",round(time.time()-t),wiki.state())
    ok=0; slow=0
    for q,want in Q:
        s=time.time(); g=wiki.find(q); d=time.time()-s; slow=max(slow,d)
        t=" ".join(x["title"]+" "+x["text"] for x in g); good=(not g) if want=="NONE" or (not g and "NONE" in want) else any(w.lower() in t.lower() for w in want.split(",")); ok+=good
        print("GOOD" if good else "MISS",q,f"[{d:.2f}s]",[x["title"] for x in g])
        if not good:
            for x in g: print("   -",x["title"],"|",x["text"][:260].replace("\n"," "))
    print("SCORE",kind,ok,"of",len(Q),"slowest",round(slow,2))
    if not os.environ.get("KEEP"): wiki.delete(); print("deleted",wiki.state())
