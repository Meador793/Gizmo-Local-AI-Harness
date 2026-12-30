import json,subprocess,sys,time,threading,queue,shutil
from pathlib import Path
sys.path.insert(0,"app"); import office
A=Path("app"); K=A/"knowledge"; K.mkdir(exist_ok=True)
s=json.loads((A/"settings.json").read_text(encoding="utf-8-sig")); s.update(model=sys.argv[1],speak=False,listen=False,think=False); (A/"settings.json").write_text(json.dumps(s))
office.make_word(K/"lease.docx","# Lease renewal\n\nDear Ms. Okafor, your lease ends on August 31, 2027. The new monthly rent is $1,480.\n\n## Fees\n\n| Fee | Amount |\n|---|---|\n| Late | $35 |\n| Pet | $20 |\n\nReturn page two by June 15.")
office.make_excel(K/"staff.xlsx","Name,Role,Hourly pay,Hours,Weekly\nPriya,Packer,21.5,40,=C2*D2\nTomas,Driver,19,30,=C3*D3\nTotal,,,,=SUM(E2:E3)")
p=subprocess.Popen([sys.executable,"-X","utf8","-u","robot.py","--app"],cwd=A,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",bufsize=1)
q=queue.Queue(); threading.Thread(target=lambda:[q.put(l.rstrip()) for l in p.stdout],daemon=True).start()
def until(mark,limit,times=1):
    t=time.time(); out=[]; toks=""
    while time.time()-t<limit:
        try:l=q.get(timeout=2)
        except queue.Empty:
            if p.poll() is not None: break
            continue
        if l.startswith("@@tok "): toks+=json.loads(l[6:])
        elif l.startswith("@@tool ") or l.startswith("@@file "): out.append(l[:700])
        elif "failed" in l or "Error" in l or "Asking again" in l: out.append(l[:300])
        if l.startswith(mark):
            times-=1
            if not times: break
    else: out.append("TIMEOUT")
    return toks,out,round(time.time()-t)
print(until("Robot: Ready",400)[1:])
for text,files in [("Make me an Excel budget for a birthday party with food, drinks and decorations, with a total at the bottom",[]),("add music for $150",[]),
  ("Change the rent to $1,600 and the late fee to $50",["lease.docx"]),("now add a line at the end that says parking is included",[]),
  ("Give Priya a raise to 24 an hour, and add Lena, a packer at 20 an hour for 25 hours",["staff.xlsx"]),
  ("Write a short cover letter for a barista job as a Word document",[]),("Translate the letter into Spanish",["lease.docx"])]:
    p.stdin.write(json.dumps({"typed":text,"files":files})+"\n"); p.stdin.flush()
    toks,out,t=until("@@end",900,2); print("\n#### USER:",text,files,f"({t}s)"); print("\n".join(out)); print("SAID:",toks[:700])
    for l in out:
        if l.startswith("@@file "):
            f=A/"workspace"/json.loads(l[7:])["path"]
            if f.suffix in(".xlsx",".docx"): print("FILE",f.name); print((office.grid if f.suffix==".xlsx" else office.read)(f)[:1300])
p.kill()
