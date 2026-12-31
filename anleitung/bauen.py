"""Baut aus index.html und img/ eine einzige HTML-Datei: python bauen.py ZIEL"""
import base64, re, sys
from pathlib import Path
o=Path(__file__).parent; s=(o/'index.html').read_text(encoding='utf-8')
namen=sorted(set(re.findall(r'img:"([^"]+)"',s)))
b="const B={"+",".join(f'"{n}":"data:image/png;base64,{base64.b64encode((o/"img"/(n+".png")).read_bytes()).decode()}"' for n in namen)+"};\n"
a='<img src="img/${s.img}.png"'; assert s.count(a)==1
s=s.replace(a,'<img src="${B[s.img]}"').replace("<script>\n{\n","<script>\n{\n"+b,1)
Path(sys.argv[1]).write_text(s,encoding='utf-8',newline='\n')
