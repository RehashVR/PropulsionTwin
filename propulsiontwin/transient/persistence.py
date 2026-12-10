"""Persistence for transient simulation results."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional
from pathlib import Path
import json
import csv

from propulsiontwin.mapped_engine import DesignPointResult
from propulsiontwin.transient.simulation import SimulationResult


def save_transient_results(
    result: Any,  # SimulationResult
    json_path: Optional[Path] = None,
    csv_path: Optional[Path] = None,
) -> None:
    """Save transient simulation results to JSON and/or CSV.
    
    Args:
        result: SimulationResult from transient simulation
        json_path: Path for JSON output
        csv_path: Path for CSV output
    """
    data = result.as_dict()
    
    if json_path:
        path = Path(json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
    
    if csv_path:
        path = Path(csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write state history to CSV
        if result.state_history:
            fieldnames = list(result.state_history[0].as_dict().keys())
            with open(path, 'w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for state in result.state_history:
                    writer.writerow(state.as_dict())


def save_simulation_config(
    config: Any,  # TransientConfig
    path: Path,
) -> None:
    """Save transient simulation configuration to JSON.
    
    Args:
        config: TransientConfig
        path: Output path
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w') as f:
        json.dump(config.to_dict(), f, indent=2)


def load_simulation_config(path: Path) -> Dict[str, Any]:
    """Load simulation configuration from JSON.
    
    Note: Callable parameters (custom throttle functions) cannot be restored.
    
    Args:
        path: Path to configuration JSON
        
    Returns:
        Configuration dictionary
    """
    with open(path) as f:
        return json.load(f)


def load_simulation_results(
    json_path: Path,
) -> Dict[str, Any]:
    """Load simulation results from JSON.
    
    Args:
        json_path: Path to results JSON
        
    Returns:
        Results dictionary
    """
    with open(json_path) as f:
        return json.load(f)


def save_state_history_csv(
    state_history: List[Any],  # List[TransientState]
    path: Path,
) -> None:
    """Save state history to CSV.
    
    Args:
        state_history: List of TransientState
        path: Output path
    """
    if not state_history:
        return
    
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    
    fieldnames = list(state_history[0].as_dict().keys())
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for state in state_history:
            writer.writerow(state.as_dict())


def save_constraint_events_csv(
    constraint_events: List[Any],  # List[ConstraintEvent]
    path: Path,
) -> None:
    """Save constraint events to CSV.
    
    Args:
        constraint_events: List of ConstraintEvent
        path: Output path
    """
    if not constraint_events:
        return
    
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    
    fieldnames = list(constraint_events[0].as_dict().keys())
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for event in constraint_events:
            writer.writerow(event.as_dict())