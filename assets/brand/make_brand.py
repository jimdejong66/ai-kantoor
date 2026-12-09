import math
from PIL import Image, ImageDraw, ImageFont
F="/usr/share/fonts/opentype/inter/"
BG=(11,17,28); FG=(240,244,248); UP=(46,204,138); DOWN=(235,87,87); MUTED=(140,152,170)
def fork(d, cx, cy, s, w):
    # icon spans [cx-s, cx+s]; stem then a split into "made" (up) and "broke" (down)
    sx, jx = cx-s, cx-0.2*s
    d.line([(sx,cy),(jx,cy)], fill=FG, width=w)
    for col,dy in ((UP,-1),(DOWN,1)):
        ex,ey = cx+0.62*s, cy+dy*0.62*s
        d.line([(jx,cy),(ex,ey)], fill=col, width=w)
        ang=math.atan2(ey-cy, ex-jx); L=0.38*s; hw=0.24*s
        tip=(ex+L*0.55*math.cos(ang), ey+L*0.55*math.sin(ang))
        base=(tip[0]-L*math.cos(ang), tip[1]-L*math.sin(ang))
        px,py=-math.sin(ang),math.cos(ang)
        d.polygon([tip,(base[0]+hw*px,base[1]+hw*py),(base[0]-hw*px,base[1]-hw*py)], fill=col)
    r=w*0.95; d.ellipse([jx-r,cy-r,jx+r,cy+r], fill=FG)
def logo(path, size=800):
    big=size*4; im=Image.new("RGB",(big,big),BG); d=ImageDraw.Draw(im)
    fork(d, big*0.5, big*0.5, big*0.27, int(big*0.05))
    im.resize((size,size), Image.LANCZOS).save(path)
def banner(path):
    W,H=2560,1440; im=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(im)
    for x in range(0,W,80): d.line([(x,0),(x,H)], fill=(18,26,40), width=1)
    for y in range(0,H,80): d.line([(0,y),(W,y)], fill=(18,26,40), width=1)
    t=ImageFont.truetype(F+"InterDisplay-Bold.otf",118); s=ImageFont.truetype(F+"Inter-Medium.otf",44)
    title="MADE OR BROKE"; sub="Tech decisions that made or broke companies"
    tw=d.textlength(title,font=t); icon=170; gap=44
    total=icon+gap+tw; x0=(W-total)/2; cy=H/2-18
    fork(d, x0+icon*0.5, cy, icon*0.5, 14)
    d.text((x0+icon+gap, cy-78), title, font=t, fill=FG)
    d.text((x0+icon+gap+4, cy+62), sub, font=s, fill=MUTED)
    print("safe-area check: width", round(total), "<= 1546")
    im.save(path)
logo("assets/brand/logo.png"); banner("assets/brand/banner.png")
# circle-crop preview like YouTube shows it
im=Image.open("assets/brand/logo.png").resize((200,200)); m=Image.new("L",(200,200),0)
ImageDraw.Draw(m).ellipse([0,0,199,199],fill=255); out=Image.new("RGB",(200,200),(255,255,255)); out.paste(im,(0,0),m); out.save("/tmp/logo_circle.png")
