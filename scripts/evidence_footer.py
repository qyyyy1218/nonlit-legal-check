"""Create a labeled derived evidence PDF, preserving the raw browser capture."""
import argparse, hashlib, io, re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl
from pypdf import PdfReader, PdfWriter, Transformation, PageObject
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

def wrap(s, width, font="Helvetica", size=8):
    lines=[]
    while s:
        i=1
        while i<=len(s) and stringWidth(s[:i],font,size)<=width: i+=1
        n=max(1,i-1)
        lines.append(s[:n])
        s=s[n:]
    return lines

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("raw",type=Path)
    a.add_argument("output",type=Path)
    a.add_argument("--source",required=True)
    a.add_argument("--captured-at",required=True,help="Actual recorded capture time, ISO 8601 with timezone")
    args=a.parse_args()
    if args.raw.resolve()==args.output.resolve() or args.output.exists():
        a.error("Output must be a new file; raw evidence is never overwritten")
    u=urlsplit(args.source)
    if u.scheme not in {"http","https"} or not u.hostname or u.username or u.password or any(ord(c)<32 for c in args.source):
        a.error("Use the recorded public source URL, without credentials")
    try:
        args.source.encode("ascii")
    except UnicodeEncodeError:
        a.error("Use the recorded ASCII/percent-encoded URL")
    if len(args.source)>4096 or any(c.isspace() for c in args.source):
        a.error("Source URL cannot contain spaces or exceed 4096 characters")
    if any(re.search(r"(^|[_-])(token|key|secret|password|session|auth|credential|signature)([_-]|$)|^(accessToken|apiKey|sid|code)$",k,re.I) for k,_ in parse_qsl(u.query,keep_blank_values=True)):
        a.error("Source appears to contain authentication material; use a private evidence index")
    try:
        when=datetime.fromisoformat(args.captured_at)
        if when.utcoffset() is None: raise ValueError
    except ValueError:
        a.error("Actual capture time must include a timezone")
    raw_bytes=args.raw.read_bytes()
    digest=hashlib.sha256(raw_bytes).hexdigest()
    reader=PdfReader(io.BytesIO(raw_bytes))
    writer=PdfWriter()
    if not reader.pages: a.error("Empty source PDF")
    for idx, page in enumerate(reader.pages,1):
        if page.rotation: page.transfer_rotation_to_content()
        crop=page.cropbox
        w,h=float(crop.width),float(crop.height)
        if w<160 or h<150: a.error("Page too small to add readable evidence footer")
        lines=wrap("Source: "+args.source,w-24)
        top=wrap("DERIVED EVIDENCE COPY | Captured: "+when.isoformat(timespec="seconds"),w-24)
        bottom=wrap(f"Raw SHA-256: {digest[:24]}... | Page {idx}/{len(reader.pages)}",w-24)
        footer=18+10*(len(top)+len(lines)+len(bottom))
        if footer>h/4: a.error("Source URL too long for this page; use separate evidence index")
        scale=(h-footer)/h
        blank=PageObject.create_blank_page(width=w,height=h)
        transform=Transformation().translate(-float(crop.left),-float(crop.bottom)).scale(scale).translate((w-w*scale)/2,footer)
        blank.merge_transformed_page(page,transform,over=False)
        buf=io.BytesIO()
        c=canvas.Canvas(buf,pagesize=(w,h))
        c.setStrokeColorRGB(.55,.55,.55);c.line(12,footer-4,w-12,footer-4)
        c.setFont("Helvetica",8)
        y=footer-15
        for line in top+lines+bottom:
            c.drawString(12,y,line);y-=10
        c.showPage();c.save();buf.seek(0)
        blank.merge_page(PdfReader(buf).pages[0])
        writer.add_page(blank)
    writer.add_metadata({"/Title":"Derived evidence copy","/Subject":"Source: "+args.source,"/Keywords":"Raw SHA-256:"+digest})
    with args.output.open("xb") as f: writer.write(f)
    if hashlib.sha256(args.raw.read_bytes()).hexdigest()!=digest:
        raise RuntimeError("Raw PDF changed unexpectedly")
    print(f"OK {len(writer.pages)} pages; raw SHA-256 {digest}")

if __name__=="__main__": main()
