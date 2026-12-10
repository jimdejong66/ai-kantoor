import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pathlib import Path
from ops.media_engine.short_v2 import render, UP, DOWN, ACCENT
text = [("In",0),("2006,",0),("Amazon",0,1),("rented",0),("out",0),
        ("its",1),("spare",1),("servers",1,1),("to",1),("strangers.",1),
        ("Today",2),("that",2),("side",2),("business",2),("earns",2),
        ("over",0),("$100",0,1),("billion",0,1),("a",0),("year.",0),
        ("Made",2,1),("or",2),("broke?",2,1)]
words=[]; t=0.4
for item in text:
    w,pose=item[0],item[1]; key=len(item)>2
    d=0.18+0.045*len(w)
    words.append(dict(w=w,start=t,end=t+d,key=key,pose=pose)); t+=d+0.06
    if w.endswith((".","?")): t+=0.35
scenes=[
 dict(start=0,end=2.2,layout="office",points=[1,1.5,2,3,5,8,13],color=UP),
 dict(start=2.2,end=4.4,layout="full",tag="Amazon's spare servers"),
 dict(start=4.4,end=6.6,layout="split",kind="chart",title="AWS yearly revenue ($bn)",points=[0.5,1,2,3,5,8,12,17,26,35,45,62,80,91,108],end_label="$108bn",color=UP),
 dict(start=6.6,end=8.6,layout="split",kind="counter",to=100,fmt="${:.0f}bn+",label="AWS revenue per year",color=UP),
 dict(start=8.6,end=10.4,layout="closeup"),
 dict(start=10.4,end=30,layout="split",kind="stamp",word="MADE",sub="a side project became the profit engine"),
]
print(render(scenes, words, Path(sys.argv[1]), total=t+0.8))
