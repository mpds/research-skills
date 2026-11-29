# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib==3.11.2", "SciencePlots==2.2.2"]
# ///
"""WHAT THE FIGURE SHOWS"""

import csv
from pathlib import Path

import matplotlib.pyplot as plt
import scienceplots  # noqa: F401

RUN = "runs/RUN"

figures = Path(__file__).parent
experiment = figures.parent
name = Path(__file__).stem

header = []
rows = []

with open(figures / f"{name}.csv", "w", newline="") as handle:
    writer = csv.writer(handle)
    writer.writerow(header)
    writer.writerows(rows)

plt.style.use(["science", "ieee", str(experiment.parents[1] / ".agents" / "skills" / "report" / "assets" / "figure.mplstyle")])
figure, axes = plt.subplots()

figure.savefig(figures / f"{name}.pdf", metadata={"CreationDate": None})
