# Motion Studio icon: dark tile, green detection-box corners around a two-lamp signal (red off, green on).
import sys
from PIL import Image, ImageDraw, ImageFilter
S = 1024
im = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(im)
d.rounded_rectangle((32, 32, S - 32, S - 32), 220, fill="#1e1e2e")
G, R = "#a6e3a1", "#f38ba8"
# corner brackets (a detection box)
a, b, L, W = 170, S - 170, 190, 56
for x, y, dx, dy in [(a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)]:
    d.rounded_rectangle(sorted([x, x + dx * L])[:1] + [min(y, y + dy * W)] + [max(x, x + dx * L)] + [max(y, y + dy * W)], 24, fill=G)
    d.rounded_rectangle([min(x, x + dx * W), min(y, y + dy * L), max(x, x + dx * W), max(y, y + dy * L)], 24, fill=G)
# signal housing + lamps
d.rounded_rectangle((382, 262, 642, 762), 130, fill="#11111b")
glow = Image.new("RGBA", (S, S))
ImageDraw.Draw(glow).ellipse((372, 482, 652, 762), fill=G + "b0")
im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(40)))
d = ImageDraw.Draw(im)
d.ellipse((422, 302, 602, 482), fill="#6b3a48")      # red: off (dimmed)
d.ellipse((422, 542, 602, 722), fill=G)             # green: on
out = sys.argv[1]
im.resize((256, 256), Image.LANCZOS).save(out + ".png")
im.save(out + ".ico", sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
