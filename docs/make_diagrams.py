"""Regenerate the four ParkSense diagrams (needs Graphviz `dot` and matplotlib).

    python docs/make_diagrams.py
"""

from __future__ import annotations

import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = "DejaVu Sans"
HEAD = f'bgcolor="white"; node [fontname="{FONT}", fontsize=11]; edge [fontname="{FONT}", fontsize=9, color="#54657a"];'

USE_CASE = f"""digraph usecase {{ rankdir=LR; {HEAD}
  drv [label="Driver", shape=box, style="rounded,filled", fillcolor="#DCE8FF"];
  att [label="Attendant", shape=box, style="rounded,filled", fillcolor="#E6E6E6"];
  mgr [label="Garage manager", shape=box, style="rounded,filled", fillcolor="#FFE9C2"];
  node [shape=ellipse, style=filled, fillcolor="white", color="#135AFF"];
  a1 [label="Find a free bay"]; a2 [label="Reserve and pay"]; a3 [label="Pay the ticket, charge the EV"]; a4 [label="Buy a permit, top up wallet"];
  node [color="#1B1E21"];
  b1 [label="Entry and exit lanes"]; b2 [label="Lost ticket, validations"]; b3 [label="Fines and incidents"]; b4 [label="Shifts and cash"];
  node [color="#E0940A"];
  c1 [label="Dashboard and reports"]; c2 [label="Rates and event pricing"]; c3 [label="Promo codes, permits, people"];
  drv -> a1; drv -> a2; drv -> a3; drv -> a4; att -> b1; att -> b2; att -> b3; att -> b4; mgr -> c1; mgr -> c2; mgr -> c3;
}}"""

DATA_FLOW = f"""digraph dfd {{ rankdir=LR; {HEAD}
  user [label="Driver, attendant or manager", shape=box];
  web [label="Browser app\\n(HTML, CSS, JS)", shape=ellipse, style=filled, fillcolor="#DCE8FF"];
  api [label="JSON API", shape=ellipse, style=filled, fillcolor="#E6E6E6"];
  hub [label="ParkSenseHub\\nrules P1-P20", shape=ellipse, style=filled, fillcolor="#D5F2D5"];
  db [label="SQLite\\n24 tables", shape=cylinder, style=filled, fillcolor="#FFF1CC"];
  user -> web [label="clicks"]; web -> api [label="fetch"]; api -> hub [label="call"]; hub -> db [label="SQL"]; db -> hub; hub -> api; api -> web [label="JSON"];
}}"""

ACTIVITY = f"""digraph act {{ rankdir=TB; {HEAD} node [shape=box, style="rounded,filled", fillcolor="white", color="#135AFF"];
  subgraph cluster_u {{ label="Driver and attendant"; style=filled; fillcolor="#F4F4F4"; a1 [label="Drive in, take ticket"]; a2 [label="Park in a bay"]; a3 [label="Pay at kiosk or app"]; a4 [label="Drive out"]; }}
  subgraph cluster_s {{ label="System"; style=filled; fillcolor="#DCE8FF"; b1 [label="P10: one open session per plate, height check"]; b2 [label="P1-P5: free minutes, surge, caps, permit"]; b3 [label="P11: no exit before payment"]; b4 [label="Bay turns free, waiting list is offered the bay"]; }}
  a1 -> b1 -> a2 -> b2 -> a3 -> b3 -> a4 -> b4;
}}"""

def render_dot(name: str, src: str) -> None:
    path = os.path.join(HERE, name + ".dot")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(src)
    subprocess.run(["dot", "-Tpng", "-Gdpi=130", path, "-o", os.path.join(HERE, name + ".png")], check=True)


def sequence() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    actors = ["Driver", "Browser", "API", "ParkSenseHub", "SQLite"]
    msgs = [(0, 1, "click Pay and leave"), (1, 2, "POST /api/session/pay"), (2, 3, "pay_session()"), (3, 4, "compute fee (P1-P5)"), (4, 3, "amount due"), (3, 4, "INSERT payment, UPDATE session"), (3, 3, "apply validation, wallet (P13, P15)"), (3, 2, "receipt"), (2, 1, "JSON"), (1, 0, "exit code shown, gate opens")]
    fig, ax = plt.subplots(figsize=(11, 7))
    for i, a in enumerate(actors):
        ax.text(i, 0.3, a, ha="center", fontsize=11, bbox=dict(boxstyle="round", fc="#DCE8FF", ec="#135AFF"))
        ax.plot([i, i], [0, -len(msgs) - 0.5], color="#9ca3af", lw=1, ls="--")
    for n, (a, b, t) in enumerate(msgs):
        y = -n - 0.5
        ax.annotate("", xy=(b, y), xytext=(a, y), arrowprops=dict(arrowstyle="->", color="#135AFF"))
        ax.text((a + b) / 2, y + 0.1, t, ha="center", fontsize=9)
    ax.set_xlim(-0.5, 4.5)
    ax.set_ylim(-len(msgs) - 1, 1)
    ax.axis("off")
    fig.savefig(os.path.join(HERE, "03-sequence-diagram.png"), dpi=130, bbox_inches="tight")


if __name__ == "__main__":
    render_dot("01-use-case-diagram", USE_CASE)
    render_dot("02-activity-diagram", ACTIVITY)
    render_dot("04-data-flow-diagram", DATA_FLOW)
    sequence()
