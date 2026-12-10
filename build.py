"""Build the standalone demo page: engine + agent specs inlined into one HTML file."""
import json
import os

from voice_agents.engine import list_agents, load_spec

BASE = os.path.dirname(os.path.abspath(__file__))


HOSTED_HEAD = ""   # optional extra <head> markup for a hosted copy, set via build_html(head=...)


def build_html(head="", adapter=""):
    with open(os.path.join(BASE, "web", "index.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(BASE, "web", "engine.js"), encoding="utf-8") as f:
        engine = f.read()
    specs = json.dumps({a: load_spec(a) for a in list_agents()}).replace("</", "<\\/")
    html = html.replace("/*SPECS*/", specs)
    html = html.replace("</title>", "</title>" + head, 1)
    return html.replace('<script src="engine.js"></script>', adapter + "<script>\n" + engine + "\n</script>")


if __name__ == "__main__":
    os.makedirs(os.path.join(BASE, "dist"), exist_ok=True)
    out = os.path.join(BASE, "dist", "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html())
    print("wrote", out)
