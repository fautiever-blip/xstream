"""Export the Xstream wordmark with Outfit's variable weight converted to paths."""
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

font = TTFont("node_modules/@fontsource-variable/outfit/files/outfit-latin-wght-normal.woff2")
instantiateVariableFont(font, {"wght": 720}, inplace=True)
glyphs = font.getGlyphSet()
pen = SVGPathPen(glyphs)
x = 1200
for ch in 'stream':
    name = font.getBestCmap()[ord(ch)]
    glyphs[name].draw(TransformPen(pen, (1, 0, 0, -1, x, 887)))
    x += glyphs[name].width - 54
mark = Path("public/symbol.svg").read_text().split('>',1)[1].split('</svg>')[0]
for suffix, color in [("", "#fafafc"), ("-light", "#09090b")]:
    Path("public/logo"+suffix+".svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {x+54} 1080" aria-label="Xstream"><g transform="translate(0 45) scale(20.6)">{mark}</g><path fill="{color}" d="{pen.getCommands()}"/></svg>')
