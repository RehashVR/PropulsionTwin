"""Persistence for operability results (JSON and CSV)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from .envelope import OperabilityEnvelope


def save_envelope_json(envelope: OperabilityEnvelope, path: str | Path) -> None:
    """Save the complete operability envelope to JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(envelope.as_dict(), f, indent=2)


def save_envelope_csv(envelope: OperabilityEnvelope, path: str | Path) -> None:
    """Save feasible + infeasible envelope points to CSV."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = envelope.as_csv_rows()
    if not rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('', encoding='utf-8')
        return
    fieldnames = sorted({k for row in rows for k in row.keys()})
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def save_operability_results(
    envelope: OperabilityEnvelope,
    json_path: str | Path,
    csv_path: str | Path,
) -> None:
    """Save both JSON and CSV forms of an operability envelope."""
    save_envelope_json(envelope, json_path)
    save_envelope_csv(envelope, csv_path)
