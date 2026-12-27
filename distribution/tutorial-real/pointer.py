from PIL import Image, ImageDraw


def marker(d):
    im = Image.new("RGBA", (132, 132), (0, 0, 0, 0))
    p = ImageDraw.Draw(im)
    p.ellipse(
        (17, 17, 115, 115),
        fill=(255, 143, 44, 35),
        outline=(240, 120, 13, 235),
        width=6,
    )
    p.ellipse((49, 49, 83, 83), fill="#e87914", outline="white", width=4)
    im.save(d / "pointer.png")


def pointfilters(d, parts):
    marker(d)
    keys = {
        "g1": [(0.03, 0.32, 178, 187)],
        "g2": [(0.03, 0.52, 586, 167)],
        "voice": [(0.21, 0.66, 185, 63)],
        "voice3": [(0.08, 0.49, 589, 82)],
        "folder": [(0.18, 0.71, 320, 164)],
        "key": [(0.4, 0.78, 530, 222)],
        "article": [(0.26, 0.66, 262, 86)],
        "handout": [(0.07, 0.52, 369, 86)],
        "slides": [(0.06, 0.56, 476, 86)],
        "map": [(0.19, 0.64, 529, 86)],
        "file2": [(0.23, 0.68, 253, 160)],
        "file3": [(0.51, 0.91, 314, 236)],
    }
    t = 0
    xx = "-256"
    yy = "-256"
    for k, _, _, _, _, uid, dur in parts:
        for u, v, x, y in [] if uid == "1-6" else keys.get(k, []):
            a = round(t + dur * u, 3)
            b = round(t + dur * v, 3)
            xx = f"if(between(t,{a},{b}),{3 * x - 66}+62*pow(max(0,1-(t-{a})/0.56),2),{xx})"
            yy = f"if(between(t,{a},{b}),{3 * y - 66}+24*pow(max(0,1-(t-{a})/0.56),2),{yy})"
        t += dur
    return f"[0:v]fps=25,format=yuv420p[base];[base][2:v]overlay=x='{xx}':y='{yy}':eval=frame[v]"
