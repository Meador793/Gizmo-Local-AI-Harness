import os, sys, time, tempfile, shutil
os.environ["GIZMO_WIKI"]=os.path.join(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir(),"gw")
sys.path.insert(0,"app")
import wiki, refs, skills
for c in wiki.CHOICES:
    try: print("CHOICE",c,wiki.newest(c))
    except Exception as e: print("CHOICE",c,"FAILED",repr(e))
print(wiki.state())
Q="""why is the sky blue
who invented the telephone
how tall is mount everest
when did world war 2 end
what is the capital of australia
who wrote pride and prejudice
how does a vaccine work
what is photosynthesis
how many bones are in the human body
who painted the mona lisa
what causes earthquakes
what is a black hole
how do airplanes fly
who was the first person on the moon
who first climbed mount everest
what language do they speak in brazil
how far is the moon from earth
what is the boiling point of water
who was the 16th president of the united states
when was the declaration of independence signed
what is inflation in economics
how does a refrigerator work
what is the largest planet
who discovered penicillin
what does the heart do
what's the difference between a crocodile and an alligator
who made cotton eye joe
how do I tie a bowline knot
what is the tallest building in the world
what happened to the titanic
how do you treat a burn
who was cleopatra
what year did the berlin wall fall
what do pandas eat
how old is the universe
what is mercury""".splitlines()
KINDS=sys.argv[1:] or ['simple','popular']
for kind in KINDS:
    print('=====',kind)
    # start, stop half way, carry on
    print("start",wiki.download(kind))
    t=time.time(); paused=False
    while wiki.job["stage"]:
        if not paused and wiki.job["got"]>50e6:
            wiki.stop(); paused=True
            while wiki.job["stage"]: time.sleep(.1)
            print("paused at",wiki.job["got"],wiki.state()["part"]); print("again",wiki.download(kind))
        time.sleep(.5)
        if time.time()-t>2400: wiki.stop(); break
    print("took",round(time.time()-t),wiki.state())
    for q in Q:
        s=time.time(); r=wiki.find(q)
        print(f"Q {q} [{time.time()-s:.2f}s]"); 
        for x in r: print("   -",x["title"],"|",x["text"][:900].replace("\n"," "))
    wiki.delete(); print("deleted",wiki.state())
