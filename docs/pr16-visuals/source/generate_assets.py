#!/usr/bin/env python3
"""Generate the three static PR #16 visual aids.

Run from the repository root. Requires rsvg-convert (for PNG review renders).
The final SVG montage embeds reviewed WebP screenshots so it remains self-contained.
"""
from __future__ import annotations

import base64
import html
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / "docs/pr16-visuals"
SOURCE = WORK / "source"
SHOTS = SOURCE / "screenshots"
RENDERED = WORK / "rendered"
SHOTS.mkdir(parents=True, exist_ok=True)
RENDERED.mkdir(parents=True, exist_ok=True)

BG = "#0b1020"
PANEL = "#151d32"
PANEL2 = "#1b2640"
TEXT = "#f4f7ff"
MUTED = "#b8c4db"
BLUE = "#72b7ff"
CYAN = "#63d7d0"
GOLD = "#f3c969"
PURPLE = "#bd9cff"
GREEN = "#72d6a0"
BORDER = "#53637f"


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def text(x, y, value, size=24, fill=TEXT, weight=500, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{esc(value)}</text>'


def multiline(x, y, lines, size=21, fill=MUTED, line=30, weight=500, anchor="start"):
    spans = "".join(f'<tspan x="{x}" dy="{0 if i == 0 else line}">{esc(v)}</tspan>' for i, v in enumerate(lines))
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{spans}</text>'


def card(x, y, w, h, title, sub, accent=BLUE, dashed=False):
    dash = ' stroke-dasharray="10 8"' if dashed else ""
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{PANEL}" stroke="{accent}" stroke-width="2"{dash}/>'
        + text(x + 22, y + 36, title, 23, TEXT, 700)
        + multiline(x + 22, y + 68, sub if isinstance(sub, list) else [sub], 18, MUTED, 25)
    )


def svg_wrap(title_value, desc_value, width, height, body):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{esc(title_value)}</title><desc id="desc">{esc(desc_value)}</desc>
<style>text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}} .arrow{{fill:none;stroke:{MUTED};stroke-width:3;marker-end:url(#arrow)}} .label{{paint-order:stroke;stroke:{BG};stroke-width:8px;stroke-linejoin:round}}</style>
<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10z" fill="{MUTED}"/></marker></defs>
<rect width="100%" height="100%" fill="{BG}"/>{body}</svg>'''


def prepare_shots():
    picks = {"dashboard": "Dashboard", "trends": "Trends",
             "journal": "Journal", "medications": "Medications"}
    out = {}
    for slug, label in picks.items():
        path = SHOTS / f"{slug}.webp"
        if not path.exists():
            raise SystemExit(f"Missing reviewed source screenshot: {path}")
        out[slug] = (path, label)
    return out


def data_uri(path):
    return "data:image/webp;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def provenance():
    b = text(70, 70, "Source-aware where shown — demos stop at the boundary", 42, TEXT, 750)
    b += text(70, 110, "Selected surfaces label source or mode; simulation is never presented as a hardware reading.", 22, MUTED)
    b += text(70, 170, "PRODUCTION / IMPORTED SOURCES", 19, GREEN, 800)
    srcs = [("Apple Health", "separate HealthKit read/import source"),("Polar H10", "hardware sensor path"),("EMAY Oximeter", "hardware / imported path"),("CPAP", "imported session data")]
    for i,(a,s) in enumerate(srcs): b += card(70, 195+i*112, 490, 88, a, s, GREEN)

    b += f'<rect x="610" y="195" width="350" height="550" rx="28" fill="{PANEL2}" stroke="{BLUE}" stroke-width="3"/>'
    b += text(785, 242, "Visible label examples", 27, TEXT, 750, "middle")
    b += multiline(645, 292, ["Selected demo surfaces", "identify source/mode."], 21, MUTED, 30)
    for i,(shape,label,col) in enumerate([("◆","Apple Health / import",GREEN),("■","Live sensor",CYAN),("◇","Demo / simulated",GOLD)]):
        b += text(650, 385+i*62, shape, 28, col, 800) + text(695, 382+i*62, label, 20, TEXT, 650)

    b += text(1010, 170, "ISOLATED DEMONSTRATIONS", 19, GOLD, 800)
    b += card(1010, 195, 520, 250, "Simulated Polar + EMAY session", ["DETERMINISTIC · HARDWARE-FREE", "six-hour logical demo clock"], GOLD, True)
    b += multiline(1045, 332, ["⊘ No production BLE or sensor session", "⊘ No HealthKit writes", "⊘ Simulated observations are not saved as readings"], 18, TEXT, 31, 650)
    b += card(1010, 480, 520, 265, "Isolated CNS UI demonstration", ["scripted: Clear → Watch → Confirm → Klaxon", "separate from production tier naming"], GOLD, True)
    b += multiline(1045, 630, ["⊘ No production monitoring or real notification", "⊘ No diagnosis or clinical certainty"], 18, TEXT, 32, 650)
    b += f'<path d="M985 195 V745" stroke="{GOLD}" stroke-width="4" stroke-dasharray="12 10"/>'
    b += text(1000, 782, "ISOLATION BOUNDARY", 16, GOLD, 800)
    b += f'<rect x="70" y="820" width="1460" height="100" rx="18" fill="{PANEL}" stroke="{BORDER}"/>'
    b += text(800, 858, "Deterministic app fixtures may be seeded into the demo store for screenshots.", 21, TEXT, 700, "middle")
    return svg_wrap("AnxietyWatch source provenance and demo boundaries", "Selected demo surfaces show source or mode labels. Apple Health, Polar H10, EMAY and CPAP remain distinct sources. Simulated Polar and EMAY observations activate no production Bluetooth or sensor session, write no HealthKit data, and are not saved as readings. The scripted CNS UI demonstration neither arms production monitoring nor sends a real notification or diagnosis. Deterministic application fixtures may be seeded into the demo store for screenshots.", 1600, 960, b)


def montage():
    shots = prepare_shots()
    selected = [("dashboard", shots["dashboard"]), ("medications", shots["medications"]), ("trends", shots["trends"]), ("journal", shots["journal"])]
    b = text(70, 70, "Representative v3 dark-mode surfaces", 42, TEXT, 750)
    b += text(70, 110, "Four high-value views show the redesign at a readable scale.", 22, MUTED)
    b += f'<rect x="1130" y="45" width="310" height="56" rx="28" fill="{PANEL2}" stroke="{GOLD}"/>'
    b += text(1285, 81, "FICTIONAL DEMO DATA", 18, GOLD, 800, "middle")
    positions = [(70,165),(770,165),(70,790),(770,790)]
    details = {
      "dashboard":("Dashboard", "daily context", ["Status and risk context", "with latest sleep summary"]),
      "medications":("Medications", "treatment context", ["Medication records", "alongside symptoms"]),
      "trends":("Trends", "time-based patterns", ["Anxiety and physiology", "across selected ranges"]),
      "journal":("Journal", "subjective anchor", ["Entries contextualize", "objective measurements"]),
    }
    for (slug,(path,_)),(x,y) in zip(selected,positions):
        title_value,badge,desc = details[slug]
        b += f'<rect x="{x}" y="{y}" width="630" height="565" rx="22" fill="{PANEL}" stroke="{BORDER}" stroke-width="2"/>'
        b += f'<clipPath id="clip2-{slug}"><rect x="{x+28}" y="{y+24}" width="270" height="500" rx="18"/></clipPath>'
        b += f'<image href="{data_uri(path)}" x="{x+28}" y="{y+24}" width="270" height="589" preserveAspectRatio="xMidYMin slice" clip-path="url(#clip2-{slug})"/>'
        b += text(x+340, y+95, title_value, 32, TEXT, 750)
        b += text(x+340, y+137, badge, 19, CYAN, 700)
        b += multiline(x+340, y+205, desc, 22, MUTED, 32)
        b += f'<rect x="{x+340}" y="{y+380}" width="225" height="54" rx="12" fill="{BG}" stroke="{GOLD}"/>'
        b += text(x+452, y+414, "FICTIONAL SIMULATOR", 15, GOLD, 800, "middle")
    b += f'<rect x="70" y="1415" width="1330" height="110" rx="20" fill="{PANEL2}" stroke="{GOLD}"/>'
    b += text(735, 1458, "Representative surfaces — the comprehensive walkthrough is not complete.", 22, TEXT, 700, "middle")
    b += text(735, 1494, "All shown values are deterministic and fictional; route choreography remains follow-up work.", 19, MUTED, 600, "middle")
    return svg_wrap("Representative AnxietyWatch v3 dark-mode surfaces", "Four large simulator screenshots show the Dashboard daily context, Medications treatment context, Trends, and Journal. All shown values are fictional and deterministic. These representative surfaces do not claim a completed comprehensive walkthrough or hardware validation.", 1470, 1570, b)


def architecture():
    b = text(70, 70, "How AnxietyWatch v3 fits together", 42, TEXT, 750)
    b += text(70, 110, "Active iPhone monitoring, watch runtime, app data, and foundations remain distinct.", 22, MUTED)
    b += text(70, 165, "ACTIVE IPHONE MONITORING", 19, GREEN, 800)
    sources = [("Polar H10", "BLE actor"), ("EMAY Oximeter", "BLE actor"), ("Apple Health", "HealthKit read adapter")]
    for i, (name, detail) in enumerate(sources):
        x = 70 + i * 300
        b += card(x, 190, 270, 82, name, detail, GREEN)
        b += f'<path class="arrow" d="M{x + 135} 272 V315 H{570 + i * 35} V350"/>'
    b += card(480, 350, 350, 88, "SensorRouter", "routes supported observations", BLUE)
    b += card(480, 485, 350, 100, "Package CNS processing", ["event step → fusion", "→ tier state"], BLUE)
    b += card(480, 632, 350, 82, "Monitoring view model", "iPhone presentation state", BLUE)
    b += '<path class="arrow" d="M655 438 V479"/><path class="arrow" d="M655 585 V626"/>'
    b += card(940, 190, 590, 245, "Separate watch runtime", ["Apple Health / HealthKit-only router", "→ complication feed and cache", "Not a direct continuation of the iPhone view model"], CYAN, True)
    b += card(940, 485, 590, 229, "Phased coexistence", ["Legacy app services remain during package rollout.", "Existing WatchConnectivity path is active;", "package peer transport is a foundation and", "watch migration is incomplete."], PURPLE, True)

    b += text(70, 780, "SEPARATE APP DATA / PRESENTATION PATHS", 19, PURPLE, 800)
    paths = [ ("CPAP", "imported session records"), ("Deterministic fixtures", "seeded demo-store content")]
    for i, (name, detail) in enumerate(paths):
        b += card(70 + i * 365, 805, 335, 100, name, detail, PURPLE if name == "CPAP" else GOLD, name == "Deterministic fixtures")
    b += card(1165, 805, 365, 100, "Source-aware app surfaces", "Dashboard · Trends · Journal", CYAN)

    b += text(70, 975, "SEPARATE FOUNDATIONS — NOT ONE COMPLETED CHAIN", 19, BLUE, 800)
    foundations = [
        ("Local GRDB + HLC", "package storage/sync foundation"),
        ("Existing app sync", "pushes to personal server mirror"),
    ]
    b += card(70, 1000, 420, 112, foundations[0][0], foundations[0][1], BLUE)
    b += card(540, 1000, 420, 112, foundations[1][0], foundations[1][1], BLUE)
    b += text(70, 1200, "Demo-device observations do not enter the production router, HealthKit, or production sensor sessions.", 20, GOLD, 700)
    b += text(70, 1235, "HealthKit remains the physiological source of truth; the personal server is a push-oriented mirror.", 20, MUTED, 650)
    return svg_wrap("AnxietyWatch v3 architecture and data flow", "On iPhone, Polar H10, EMAY Oximeter, and Apple Health each connect to SensorRouter, then package event processing, fusion, tier state, and the monitoring view model. A separate watch HealthKit-only router drives the complication feed and cache. CPAP, deterministic fixtures, GRDB and HLC, existing server sync, WatchConnectivity are separate paths or foundations.", 1600, 1280, b)


def architecture_mobile():
    b = text(40, 65, "How AnxietyWatch v3 fits together", 34, TEXT, 750)
    b += multiline(40, 108, ["Active iPhone monitoring, watch runtime, app data,", "and foundations remain distinct."], 22, MUTED, 30)
    b += text(40, 205, "ACTIVE IPHONE MONITORING", 20, GREEN, 800)
    y = 235
    for name, detail in [("Polar H10", "BLE actor → router"), ("EMAY Oximeter", "BLE actor → router"), ("Apple Health", "HealthKit read adapter → router")]:
        b += card(40, y, 640, 90, name, detail, GREEN)
        y += 110
    for name, lines in [("SensorRouter", ["routes supported observations"]), ("Package CNS processing", ["event step → fusion → tier state"]), ("Monitoring view model", ["iPhone presentation state"])]:
        b += card(40, y, 640, 96, name, lines, BLUE)
        if y < 780: b += f'<path class="arrow" d="M360 {y + 96} V{y + 108}"/>'
        y += 116
    b += text(40, y + 20, "SEPARATE WATCH RUNTIME", 20, CYAN, 800)
    y += 45
    b += card(40, y, 640, 155, "Watch HealthKit-only path", ["Apple Health → SensorRouter", "→ complication feed and cache", "Not an iPhone-view-model continuation"], CYAN, True)
    y += 185
    b += card(40, y, 640, 175, "Phased coexistence", ["Legacy services remain during rollout.", "Existing WatchConnectivity path is active;", "package peer transport is a foundation;", "watch migration is incomplete."], PURPLE, True)
    y += 215
    b += text(40, y, "SEPARATE APP DATA", 20, PURPLE, 800)
    y += 30
    for name, detail in [ ("CPAP", "imported session records"), ("Deterministic fixtures", "seeded demo-store content; not observations")]:
        b += card(40, y, 640, 90, name, detail, PURPLE if name != "Deterministic fixtures" else GOLD, name == "Deterministic fixtures")
        y += 110
    b += text(40, y + 10, "SEPARATE FOUNDATIONS", 20, BLUE, 800)
    y += 40
    b += card(40, y, 640, 90, "Local GRDB + HLC", "package storage/sync foundation", BLUE)
    y += 110
    b += card(40, y, 640, 90, "Existing app sync", "pushes to personal server mirror", BLUE)
    y += 110
    b += multiline(40, y, ["Demo-device observations do not enter the production", "router, HealthKit, or production sensor sessions.", "HealthKit is the physiological source of truth;", "the personal server is a push-oriented mirror."], 21, GOLD, 31, 700)
    return svg_wrap("AnxietyWatch v3 architecture and data flow — mobile", "A stacked mobile version of the architecture. Three iPhone sources feed SensorRouter, package event processing, fusion, tier state, and iPhone presentation. The watch HealthKit-only runtime, app-data paths, storage, server sync, WatchConnectivity are separate.", 720, y + 155, b)


def provenance_mobile():
    b = text(40, 65, "Source-aware — demos stop here", 34, TEXT, 750)
    b += multiline(40, 108, ["Selected surfaces name source or mode.", "Simulation is not a hardware reading."], 22, MUTED, 30)
    y = 200
    b += text(40, y, "PRODUCTION / IMPORTED SOURCES", 20, GREEN, 800)
    y += 30
    for name, detail in [("◆ Apple Health", "separate HealthKit read/import source"), ("■ Polar H10", "hardware sensor path"), ("■ EMAY Oximeter", "hardware / imported path"), ("■ CPAP", "imported session data")]:
        b += card(40, y, 640, 90, name, detail, GREEN)
        y += 110
    b += text(40, y, "ISOLATED DEMONSTRATIONS", 20, GOLD, 800)
    y += 30
    b += card(40, y, 640, 240, "◇ Simulated Polar + EMAY", ["DETERMINISTIC · HARDWARE-FREE", "six-hour logical demo clock", "⊘ No production BLE or sensor session", "⊘ No HealthKit writes", "⊘ Not saved as readings"], GOLD, True)
    y += 270
    b += card(40, y, 640, 220, "◇ Isolated CNS UI demo", ["scripted: Clear → Watch → Confirm → Klaxon", "separate from production tier naming", "⊘ No production monitoring or real notification", "⊘ No diagnosis or clinical certainty"], GOLD, True)
    y += 260
    b += card(40, y, 640, 135, "Seeded application fixtures", ["Deterministic fixtures may be written to the", "demo store for screenshots; they are distinct", "from simulated device observations."], BLUE)
    y += 175
    b += multiline(40, y, ["All displayed health values in these aids are", "fictional, deterministic simulator content."], 22, TEXT, 31, 700)
    return svg_wrap("AnxietyWatch source provenance and demo boundaries — mobile", "A stacked mobile version listing Apple Health, Polar H10, EMAY and CPAP as distinct sources. Simulated device observations and the scripted CNS demonstration remain isolated from production behavior.", 720, y + 100, b)


def montage_mobile():
    shots = prepare_shots()
    selected = [("dashboard", shots["dashboard"]), ("medications", shots["medications"]), ("trends", shots["trends"]), ("journal", shots["journal"])]
    labels = {"dashboard": ("Dashboard", "daily context"), "medications": ("Medications", "treatment context"), "trends": ("Trends", "time-based patterns"), "journal": ("Journal", "subjective anchor")}
    b = text(40, 65, "Representative v3 surfaces", 34, TEXT, 750)
    b += text(40, 105, "FICTIONAL, DETERMINISTIC SIMULATOR DATA", 19, GOLD, 800)
    y = 145
    for slug, (path, _) in selected:
        title_value, subtitle = labels[slug]
        b += f'<rect x="40" y="{y}" width="640" height="1120" rx="24" fill="{PANEL}" stroke="{BORDER}" stroke-width="2"/>'
        b += f'<clipPath id="mobile-{slug}"><rect x="80" y="{y+35}" width="560" height="900" rx="20"/></clipPath>'
        b += f'<image href="{data_uri(path)}" x="80" y="{y+35}" width="560" height="1096" preserveAspectRatio="xMidYMin slice" clip-path="url(#mobile-{slug})"/>'
        b += text(80, y + 990, title_value, 32, TEXT, 750)
        b += text(80, y + 1030, subtitle, 21, CYAN, 700)
        b += text(80, y + 1070, "FICTIONAL SIMULATOR", 18, GOLD, 800)
        y += 1150
    b += card(40, y, 640, 165, "Representative surfaces only", ["The comprehensive walkthrough is not complete.", "All shown values are deterministic and fictional;", "route choreography remains follow-up work."], GOLD)
    return svg_wrap("Representative AnxietyWatch v3 dark-mode surfaces — mobile", "A one-column mobile montage of four large fictional simulator screenshots: Dashboard, Medications, Trends, and Journal. It does not claim a completed comprehensive walkthrough or hardware validation.", 720, y + 210, b)


def main():
    assets = {
        "architecture": architecture(),
        "architecture-mobile": architecture_mobile(),
        "provenance": provenance(),
        "provenance-mobile": provenance_mobile(),
        "ui-montage": montage(),
        "ui-montage-mobile": montage_mobile(),
    }
    for name, content in assets.items():
        svg = RENDERED / f"{name}.svg"
        svg.write_text(content, encoding="utf-8")
        subprocess.run(["rsvg-convert", str(svg), "-o", str(RENDERED / f"{name}.png")], check=True)
        print(svg)

if __name__ == "__main__":
    main()
