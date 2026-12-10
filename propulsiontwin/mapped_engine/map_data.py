"""Map data loading, provenance tracking, and interpolation for turbojet maps.

Loads component performance maps from the installed pyCycle package
(NCP01 compressor, LPT2269 turbine) and provides scipy-based multidimensional
interpolation with boundary checking and explicit out-of-domain rejection.

Map data provenance is recorded per map: source package, version, revision,
map identifier, dimensions, units, interpolation method, and attribution.
"""

from __future__ import annotations

import math
import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple
from pathlib import Path

import numpy as np
from scipy.interpolate import RegularGridInterpolator

import pycycle.api as pyc
import pycycle

# Unit conversion factors
LBM_S_TO_KG_S = 0.45359237
KG_S_TO_LBM_S = 1.0 / LBM_S_TO_KG_S


# ---------------------------------------------------------------------------
# Provenance metadata
# ---------------------------------------------------------------------------

@dataclass
class MapProvenance:
    """Provenance metadata for a component map."""

    source_package: str = "pycycle"
    package_version: str = "4.4.1-dev"
    source_revision: str = "ee7e1612"
    map_identifier: str = ""
    map_type: str = ""  # 'compressor' or 'turbine'
    dimensions: Dict[str, int] = field(default_factory=dict)
    units: Dict[str, str] = field(default_factory=dict)
    interpolation_method: str = "slinear"
    extrapolation: bool = False
    attribution: str = (
        "NASA Glenn Research Center / OpenMDAO pyCycle. "
        "Generic reference map, NOT validated for a specific real aircraft engine."
    )

    def as_dict(self) -> Dict[str, Any]:
        return {
            'source_package': self.source_package,
            'package_version': self.package_version,
            'source_revision': self.source_revision,
            'map_identifier': self.map_identifier,
            'map_type': self.map_type,
            'dimensions': self.dimensions,
            'units': self.units,
            'interpolation_method': self.interpolation_method,
            'extrapolation': self.extrapolation,
            'attribution': self.attribution,
        }


# ---------------------------------------------------------------------------
# Map data source container
# ---------------------------------------------------------------------------

@dataclass
class MapDataSource:
    """Container for a loaded turbojet performance map with interpolation."""

    provenance: MapProvenance

    # Map axes (from pyCycle param_data)
    axis_names: list = field(default_factory=list)
    axis_values: list = field(default_factory=list)  # list of 1D arrays
    axis_units: list = field(default_factory=list)

    # Map outputs (from pyCycle output_data)
    output_names: list = field(default_factory=list)
    output_arrays: dict = field(default_factory=dict)  # name -> ND array
    output_units: dict = field(default_factory=dict)

    # Interpolators (lazy-built)
    _interpolators: dict = field(default_factory=dict, repr=False)

    @property
    def ndim(self) -> int:
        return len(self.axis_names)

    def _build_interpolator(self, output_name: str) -> RegularGridInterpolator:
        """Build (or cache) a RegularGridInterpolator for a given output."""
        if output_name in self._interpolators:
            return self._interpolators[output_name]

        if output_name not in self.output_arrays:
            raise KeyError(f"Unknown map output: {output_name}")

        values = self.output_arrays[output_name]
        points = tuple(self.axis_values)

        # RegularGridInterpolator expects points as tuple of 1D arrays,
        # values with shape matching the grid (len(axis0), len(axis1), ...)
        interp = RegularGridInterpolator(
            points,
            values,
            method=self.provenance.interpolation_method,
            bounds_error=False,
            fill_value=None,
        )
        self._interpolators[output_name] = interp
        return interp

    def interpolate(self, output_name: str, point: Tuple[float, ...]) -> float:
        """Interpolate a map output at a given axis point.

        Parameters
        ----------
        output_name : str
            Name of the map output (e.g., 'effMap', 'PRmap', 'WcMap').
        point : tuple of float
            Coordinates along each map axis, in axis order.

        Returns
        -------
        float
            Interpolated output value.

        Raises
        ------
        ValueError
            If the point is outside the map domain (extrapolation not allowed).
        """
        interp = self._build_interpolator(output_name)

        # Check bounds explicitly - RegularGridInterpolator with bounds_error=False
        # returns fill_value (nan) outside bounds; we detect and reject.
        point_arr = np.asarray(point, dtype=float)
        for i, (val, axis) in enumerate(zip(point_arr, self.axis_values)):
            if val < float(np.min(axis)) or val > float(np.max(axis)):
                axis_name = self.axis_names[i]
                raise ValueError(
                    f"Point coordinate {axis_name}={val} is outside map domain "
                    f"[{float(np.min(axis))}, {float(np.max(axis))}]. "
                    f"Extrapolation is not allowed."
                )

        result = interp(point_arr)
        if np.isscalar(result):
            val = float(result)
        else:
            val = float(result[0])

        if not math.isfinite(val):
            raise ValueError(
                f"Interpolated {output_name} at {point} is non-finite ({val}). "
                f"Point may be outside map support."
            )

        return val

    def axis_limits(self) -> Dict[str, Tuple[float, float]]:
        """Return (min, max) for each map axis."""
        return {
            name: (float(np.min(vals)), float(np.max(vals)))
            for name, vals in zip(self.axis_names, self.axis_values)
        }

    def as_dict(self) -> Dict[str, Any]:
        return {
            'provenance': self.provenance.as_dict(),
            'axis_names': self.axis_names,
            'axis_units': self.axis_units,
            'axis_limits': self.axis_limits(),
            'output_names': self.output_names,
            'output_units': self.output_units,
            'ndim': self.ndim,
        }


# ---------------------------------------------------------------------------
# Loading from pyCycle
# ---------------------------------------------------------------------------

def load_pycycle_map(map_identifier: str) -> MapDataSource:
    """Load a turbojet performance map from the installed pyCycle package.

    Parameters
    ----------
    map_identifier : str
        Map identifier. Supported: 'NCP01' (compressor), 'LPT2269' (turbine).

    Returns
    -------
    MapDataSource
        Loaded map with provenance and interpolators.

    Raises
    ------
    ValueError
        If the map identifier is not recognized.
    """
    pyc_version = getattr(pycycle, '__version__', '4.4.1-dev')
    pyc_revision = 'ee7e1612'

    if map_identifier == 'NCP01':
        md = pyc.NCP01
        prov = MapProvenance(
            map_identifier='NCP01',
            map_type='compressor',
            package_version=pyc_version,
            source_revision=pyc_revision,
            dimensions={
                'NcMap': int(md.Npts),
                'RlineMap': int(len(md.RlineMap)),
                'alphaMap': int(len(md.alphaMap)),
            },
            units={
                'NcMap': 'rpm',
                'RlineMap': '-',
                'alphaMap': '-',
                'WcMap': 'lbm/s',
                'PRmap': '-',
                'effMap': '-',
            },
        )

        # Extract axis values from param_data
        axis_names = []
        axis_values = []
        axis_units = []
        for p in md.param_data:
            axis_names.append(p['name'])
            axis_values.append(np.asarray(p['values'], dtype=float))
            axis_units.append(p.get('units', '-'))

        # Extract output arrays
        output_names = []
        output_arrays = {}
        output_units = {}
        for o in md.output_data:
            name = o['name']
            arr = np.asarray(o['values'], dtype=float)
            output_names.append(name)
            output_arrays[name] = arr
            output_units[name] = o.get('units', '-')

        return MapDataSource(
            provenance=prov,
            axis_names=axis_names,
            axis_values=axis_values,
            axis_units=axis_units,
            output_names=output_names,
            output_arrays=output_arrays,
            output_units=output_units,
        )

    elif map_identifier == 'LPT2269':
        md = pyc.LPT2269
        prov = MapProvenance(
            map_identifier='LPT2269',
            map_type='turbine',
            package_version=pyc_version,
            source_revision=pyc_revision,
            dimensions={
                'NpMap': int(md.Npts),
                'PRmap': int(len(md.PRmap)),
                'alphaMap': int(len(md.alphaMap)),
            },
            units={
                'NpMap': 'rpm',
                'PRmap': '-',
                'alphaMap': '-',
                'WpMap': 'lbm/s',
                'effMap': '-',
            },
        )

        axis_names = []
        axis_values = []
        axis_units = []
        for p in md.param_data:
            axis_names.append(p['name'])
            axis_values.append(np.asarray(p['values'], dtype=float))
            axis_units.append(p.get('units', '-'))

        output_names = []
        output_arrays = {}
        output_units = {}
        for o in md.output_data:
            name = o['name']
            arr = np.asarray(o['values'], dtype=float)
            output_names.append(name)
            output_arrays[name] = arr
            output_units[name] = o.get('units', '-')

        return MapDataSource(
            provenance=prov,
            axis_names=axis_names,
            axis_values=axis_values,
            axis_units=axis_units,
            output_names=output_names,
            output_arrays=output_arrays,
            output_units=output_units,
        )

    elif map_identifier == 'HPCMap':
        md = pyc.HPCMap
        prov = MapProvenance(
            map_identifier='HPCMap',
            map_type='compressor',
            package_version=pyc_version,
            source_revision=pyc_revision,
            dimensions={
                'NcMap': int(md.Npts),
                'RlineMap': int(len(md.RlineMap)),
                'alphaMap': int(len(md.alphaMap)),
            },
            units={
                'NcMap': 'rpm',
                'RlineMap': '-',
                'alphaMap': '-',
                'WcMap': 'lbm/s',
                'PRmap': '-',
                'effMap': '-',
            },
        )

        axis_names = []
        axis_values = []
        axis_units = []
        for p in md.param_data:
            axis_names.append(p['name'])
            axis_values.append(np.asarray(p['values'], dtype=float))
            axis_units.append(p.get('units', '-'))

        output_names = []
        output_arrays = {}
        output_units = {}
        for o in md.output_data:
            name = o['name']
            arr = np.asarray(o['values'], dtype=float)
            output_names.append(name)
            output_arrays[name] = arr
            output_units[name] = o.get('units', '-')

        return MapDataSource(
            provenance=prov,
            axis_names=axis_names,
            axis_values=axis_values,
            axis_units=axis_units,
            output_names=output_names,
            output_arrays=output_arrays,
            output_units=output_units,
        )

    elif map_identifier == 'HPTMap':
        md = pyc.HPTMap
        prov = MapProvenance(
            map_identifier='HPTMap',
            map_type='turbine',
            package_version=pyc_version,
            source_revision=pyc_revision,
            dimensions={
                'NpMap': int(md.Npts),
                'PRmap': int(len(md.PRmap)),
                'alphaMap': int(len(md.alphaMap)),
            },
            units={
                'NpMap': 'rpm',
                'PRmap': '-',
                'alphaMap': '-',
                'WpMap': 'lbm/s',
                'effMap': '-',
            },
        )

        axis_names = []
        axis_values = []
        axis_units = []
        for p in md.param_data:
            axis_names.append(p['name'])
            axis_values.append(np.asarray(p['values'], dtype=float))
            axis_units.append(p.get('units', '-'))

        output_names = []
        output_arrays = {}
        output_units = {}
        for o in md.output_data:
            name = o['name']
            arr = np.asarray(o['values'], dtype=float)
            output_names.append(name)
            output_arrays[name] = arr
            output_units[name] = o.get('units', '-')

        return MapDataSource(
            provenance=prov,
            axis_names=axis_names,
            axis_values=axis_values,
            axis_units=axis_units,
            output_names=output_names,
            output_arrays=output_arrays,
            output_units=output_units,
        )

    else:
        available = ['NCP01', 'LPT2269', 'HPCMap', 'HPTMap']
        raise ValueError(
            f"Unknown map identifier '{map_identifier}'. "
            f"Available maps: {available}"
        )


def save_provenance(provenance: MapProvenance, path: str | Path) -> None:
    """Save map provenance metadata to a JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w') as f:
        json.dump(provenance.as_dict(), f, indent=2)