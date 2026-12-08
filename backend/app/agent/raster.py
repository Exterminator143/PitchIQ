"""Render compact, dependency-light PNGs from validated visualization rows."""
import base64
from io import BytesIO
from math import cos, sin, tau

from PIL import Image, ImageDraw

COLORS = ("#82edac", "#f4d272", "#7ccaff", "#e49fff")
BG = "#0b2119"

def render_png(artifact):
    width, height = 780, 580
    with Image.new("RGB", (width, height), BG) as image:
        draw = ImageDraw.Draw(image)
        def write(x, y, value, size=14, color="#e9f6ef"):
            draw.text((x, y), str(value)[:105], fill=color, font_size=size)
        write(28, 16, artifact["title"], 22)
        write(28, 46, artifact["match"] or artifact["source"], 15)
        rows = artifact["rows"]
        if artifact["kind"] == "chart":
            config = artifact["chart"]
            keys = config["y_keys"]
            ceiling = max([1, *(float(row[key]) for key in keys for row in rows if row.get(key) is not None)])
            if config["type"] == "radar":
                positions = [(390 + 145 * sin(tau * i / len(rows)), 298 - 145 * cos(tau * i / len(rows))) for i in range(len(rows))]
                draw.polygon(positions, outline="#80a992")
                for i, ((x, y), row) in enumerate(zip(positions, rows)):
                    draw.line((390, 298, x, y), fill="#80a992")
                    write(x, y, row[config["x_key"]])
                for k, key in enumerate(keys):
                    points = [(390 + (x - 390) * row[key]/100, 298 + (y - 298)*row[key]/100) for (x,y),row in zip(positions,rows)]
                    draw.polygon(points, outline=COLORS[k%len(COLORS)], width=3)
            else:
                draw.line((60, 100, 60, 475, 748, 475), fill="#80a992")
                for i in range(5):
                    y = 475 - 375 * i/4
                    draw.line((60, y, 748, y), fill="#315246")
                    write(12, y-8, f"{ceiling*i/4:.1f}")
                span = 670 / len(rows)
                for k, key in enumerate(keys):
                    color = COLORS[k%len(COLORS)]
                    previous = None
                    for i, row in enumerate(rows):
                        if k == 0 and i % max(1,(len(rows)+9)//10) == 0:
                            write(62 + (i+.2)*span, 482, str(row[config["x_key"]])[:13], 11)
                        value = row.get(key)
                        if value is None:
                            previous = None
                            continue
                        x, y = 65 + (i+.5)*span, 475 - 375 * value/ceiling
                        if config["type"] == "bar":
                            bar = min(span*.75/len(keys), 55)
                            x += (k-len(keys)/2)*bar
                            draw.rectangle((x,y,x+bar-1,475), fill=color)
                        else:
                            if previous:
                                draw.line((*previous,x,y), fill=color, width=3)
                            draw.ellipse((x-3,y-3,x+3,y+3),fill=color)
                            previous = (x,y)
            for i, key in enumerate(keys[:4]):
                write(28 + i*185, 520, str(key)[:22], 13, COLORS[i%len(COLORS)])
        elif artifact["kind"] != "table":
            def xy(x,y): return (78+5.2*x, 72+5.2*y)
            def rectangle(left,top,right,bottom,**style): draw.rectangle((*xy(left,top),*xy(right,bottom)), **style)
            rectangle(0,0,120,80,fill="#163c2b",outline="#96c7aa",width=2)
            for x in (0,102):
                rectangle(x,18,x+18,62,outline="#96c7aa")
            draw.line((*xy(60,0), *xy(60,80)),fill="#96c7aa",width=2)
            draw.ellipse((*xy(50,30), *xy(70,50)),outline="#96c7aa")
            maximum = max([1, *(row.get("actions",0) for row in rows)])
            for row in rows:
                x,y = row.get("x"),row.get("y")
                if x is None or y is None:
                    continue
                px,py = xy(x,y)
                if artifact["kind"] == "heat":
                    weight = row["actions"]/maximum
                    rectangle(x,y,x+10,y+10,fill=(int(40+210*weight), int(100+107*weight), int(64+20*weight)))
                elif artifact["kind"] == "links":
                    ex,ey = row.get("end_x"),row.get("end_y")
                    if ex is not None and ey is not None and 0<=ex<=120 and 0<=ey<=80:
                        qx,qy = xy(ex,ey)
                        draw.line((px,py,qx,qy),fill="#71bee8",width=min(9,1+row.get("passes",1)))
                        draw.ellipse((qx-2,qy-2,qx+2,qy+2),fill="#ffe098")
                else:
                    color = "#fff" if row.get("side") == "Ball" else "#83caff" if row.get("side") == "Home" else "#ffd573" if row.get("side") == "Away" or row.get("outcome") == "Goal" else "#82edac"
                    radius = 4 + 9 * (row.get("xg") or 0)
                    draw.ellipse((px-radius,py-radius,px+radius,py+radius),fill=color)
                    if row.get("position_number") is not None:
                        radius = 13
                        draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill="#0868cc")
                        draw.text((px, py), str(row["position_number"]), font_size=13, fill="#fff", anchor="mm")
                    if row.get("slot"):
                        score = row["performance_score"]
                        detail = f"{score:.0f}" if score is not None else f"{row['minutes']:.0f} min"
                        caption = f"{row['slot']} {row['player_name'].split()[-1]} ({detail})"
                        draw.text((px, py + 7), caption[:25], font_size=11, fill="#fff", anchor="mt")
            write(30, 514, "Pitch coordinates: 120 × 80 display units", 13)
        write(30, 552, f"{artifact['source']}  |  {len(rows)} returned observations", 13)
        buffer = BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
