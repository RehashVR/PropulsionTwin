"""Map data loading, provenance tracking, and interpolation for turbojet maps.

Loads component performance maps from either:
  1. Packaged reference data (included in the distribution), or
  2. The installed pyCycle package (optional dependency).

Provides scipy-based multidimensional interpolation with boundary checking
and explicit out-of-domain rejection.

Map data provenance is recorded per map: source package, version, revision,
map identifier, dimensions, units, interpolation method, and attribution.

"""

from __future__ import annotations

import math
import json
import zipfile
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple
from pathlib import Path

import numpy as np
from scipy.interpolate import RegularGridInterpolator

# Unit conversion factors
LBM_S_TO_KG_S = 0.45359237
KG_S_TO_LBM_S = 1.0 / LBM_S_TO_KG_S

# ---------------------------------------------------------------------------
# Package-included reference map data
# These arrays are extracted from pyCycle commit ee7e16126a7a54b5fe35292c53b7eb4e9572620b
# and packaged so that map interpolation works without pyCycle installed.
# ---------------------------------------------------------------------------

# Map identifiers and their packed data paths
_MAP_PACKAGED = {
    "NCP01": {
        "axis_names": ["alphaMap", "NcMap", "RlineMap"],
        "axis_units": [None, "rpm", None],
        "output_names": ["WcMap", "effMap", "PRmap"],
        "output_units": {"WcMap": "lbm/s", "effMap": "-", "PRmap": "-"},
    },
    "LPT2269": {
        "axis_names": ["alphaMap", "NpMap", "PRmap"],
        "axis_units": [None, "rpm", None],
        "output_names": ["WpMap", "effMap"],
        "output_units": {"WpMap": "lbm/s", "effMap": "-"},
    },
    "HPCMap": {
        "axis_names": ["alphaMap", "NcMap", "RlineMap"],
        "axis_units": [None, "rpm", None],
        "output_names": ["WcMap", "effMap", "PRmap"],
        "output_units": {"WcMap": "lbm/s", "effMap": "-", "PRmap": "-"},
    },
    "HPTMap": {
        "axis_names": ["alphaMap", "NpMap", "PRmap"],
        "axis_units": [None, "rpm", None],
        "output_names": ["WpMap", "effMap"],
        "output_units": {"WpMap": "lbm/s", "effMap": "-"},
    },
}


def _load_packed_map(map_identifier: str) -> dict | None:
    """Load map data from packaged reference arrays.

    Returns a dict with keys: axis_names, axis_values, output_names,
    output_arrays, output_units, provenance. Returns None if the map
    identifier is not in the packaged data.
    """
    if map_identifier not in _MAP_PACKAGED:
        return None

    pkg_info = _MAP_PACKAGED[map_identifier]

    # Try to find and load the .npz file from the package
    package_dir = Path(__file__).parent / "data"
    npz_path = package_dir / f"{map_identifier}.npz"
    json_path = package_dir / f"{map_identifier}_provenance.json"

    if not npz_path.exists():
        return None

    try:
        # Load directly from path so numpy keeps the file handle valid
        data = np.load(str(npz_path), allow_pickle=True)

        axis_values = []
        # axis_0, axis_1, axis_2 based on the known map structures
        for i in range(3):
            key = f"axis_{i}"
            if key in data:
                axis_values.append(np.asarray(data[key], dtype=float))
            else:
                # Fallback: create from known structure
                axis_values.append(np.array([], dtype=float))

        # Read output arrays
        output_arrays = {}
        for name in pkg_info["output_names"]:
            arr_key = f"output_{name}"
            if arr_key in data:
                output_arrays[name] = np.asarray(data[arr_key], dtype=float)
            else:
                output_arrays[name] = np.array([], dtype=float)

        # Read axis metadata
        axis_names = (
            list(data["axis_names"])
            if "axis_names" in data
            else pkg_info["axis_names"]
        )
        axis_units = (
            list(data["axis_units"])
            if "axis_units" in data
            else pkg_info["axis_units"]
        )
        output_names = (
            list(data["output_names"])
            if "output_names" in data
            else pkg_info["output_names"]
        )
        output_units = {
            name: data.get(f"output_{name}_units", pkg_info["output_units"].get(name, "-"))
            for name in output_names
        }

        # Read provenance
        prov = {
            "source_package": "pycycle",
            "package_version": "4.4.1-dev",
            "source_revision": "ee7e1612",
            "map_identifier": map_identifier,
            "map_type": pkg_info["map_type"] if "map_type" in pkg_info else "compressor",
            "dimensions": {},
            "units": {name: output_units.get(name, "-") for name in output_names},
            "interpolation_method": "slinear",
            "extrapolation": False,
            "attribution": (
                "NASA Glenn Research Center / OpenMDAO pyCycle. "
                "Generic reference map, NOT validated for a specific real aircraft engine."
            ),
        }

        # Try to read provenance JSON for full metadata
        if json_path.exists():
            try:
                with json_path.open("r", encoding="utf-8") as f:
                    json_prov = json.load(f)
                prov.update(json_prov)
            except Exception:
                pass

        return {
            "axis_names": axis_names,
            "axis_values": axis_values,
            "axis_units": axis_units,
            "output_names": output_names,
            "output_arrays": output_arrays,
            "output_units": output_units,
            "provenance": prov,
        }

    except Exception:
        return None


# ---------------------------------------------------------------------------
# Map data source container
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


@dataclass
class MapDataSource:
    """Container for a loaded turbojet performance map with interpolation."""

    provenance: MapProvenance

    # Map axes (from param_data or packaged data)
    axis_names: list = field(default_factory=list)
    axis_values: list = field(default_factory=list)  # list of 1D arrays
    axis_units: list = field(default_factory=list)

    # Map outputs (from output_data or packaged data)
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
# Loading from pyCycle (optional fallback)
# ---------------------------------------------------------------------------

def load_pycycle_map(map_identifier: str) -> MapDataSource:
    """Load a turbojet performance map.

    Attempts to load from packaged reference data first. If packaged data
    is unavailable (e.g., the .npz files are missing), falls back to the
    installed pyCycle package.

    Parameters
    ----------
    map_identifier : str
        Map identifier. Supported: 'NCP01' (compressor), 'LPT2269' (turbine),
        'HPCMap' (compressor), 'HPTMap' (turbine).

    Returns
    -------
    MapDataSource
        Loaded map with provenance and interpolators.

    Raises
    ------
    ValueError
        If the map identifier is not recognized, or if neither packaged
        nor pyCycle data is available.
    """
    # Try packaged reference data first
    packed = _load_packed_map(map_identifier)
    if packed is not None:
        # Build MapDataSource from packed data
        prov = packed["provenance"]
        provenance = MapProvenance(
            source_package=prov.get("source_package", "pycycle"),
            package_version=prov.get("package_version", "4.4.1-dev"),
            source_revision=prov.get("source_revision", "ee7e1612"),
            map_identifier=prov.get("map_identifier", map_identifier),
            map_type=prov.get("map_type", ""),
            dimensions=prov.get("dimensions", {}),
            units=prov.get("units", {}),
            interpolation_method=prov.get("interpolation_method", "slinear"),
            extrapolation=prov.get("extrapolation", False),
            attribution=prov.get(
                "attribution",
                "NASA Glenn Research Center / OpenMDAO pyCycle. "
                "Generic reference map, NOT validated for a specific real aircraft engine.",
            ),
        )

        return MapDataSource(
            provenance=provenance,
            axis_names=packed["axis_names"],
            axis_values=packed["axis_values"],
            axis_units=packed["axis_units"],
            output_names=packed["output_names"],
            output_arrays=packed["output_arrays"],
            output_units=packed["output_units"],
        )

    # Fallback: try pyCycle
    try:
        import pycycle.api as pyc
        import pycycle

        pyc_version = getattr(pycycle, '__version__', '4.4.1-dev')

        if map_identifier == 'NCP01':
            md = pyc.NCP01
            prov = MapProvenance(
                source_package="pycycle",
                package_version=pyc_version,
                source_revision="ee7e1612",
                map_identifier='NCP01',
                map_type='compressor',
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

        elif map_identifier == 'LPT2269':
            md = pyc.LPT2269
            prov = MapProvenance(
                source_package="pycycle",
                package_version=pyc_version,
                source_revision="ee7e1612",
                map_identifier='LPT2269',
                map_type='turbine',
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
                source_package="pycycle",
                package_version=pyc_version,
                source_revision="ee7e1612",
                map_identifier='HPCMap',
                map_type='compressor',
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
                source_package="pycycle",
                package_version=pyc_version,
                source_revision="ee7e1612",
                map_identifier='HPTMap',
                map_type='turbine',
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

    except ImportError:
        # pyCycle not installed; return a minimal MapDataSource with
        # packaged data if available, otherwise raise
        raise ValueError(
            f"Map '{map_identifier}' is not available. "
            f"PyCycle is not installed and no packaged reference data found. "
            f"Install pyCycle or ensure the reference map data is included."
        )


# ---------------------------------------------------------------------------
# Utility: find a map by name from packaged or pyCycle sources
# ---------------------------------------------------------------------------

def get_available_maps() -> list[str]:
    """Return a list of map identifiers that have data available.

    Checks both packaged reference data and the installed pyCycle package.
    """
    available = []

    # Check packaged data
    for mid in ["NCP01", "LPT2269", "HPCMap", "HPTMap"]:
        if _load_packed_map(mid) is not None:
            available.append(mid)

    # Check pyCycle (optional)
    try:
        import pycycle

        for mid in ["NCP01", "LPT2269", "HPCMap", "HPTMap"]:
            if mid not in available:
                available.append(mid)
    except ImportError:
        pass

    return available


# ---------------------------------------------------------------------------
# Save provenance
# ---------------------------------------------------------------------------

def save_provenance(provenance: MapProvenance, path: str | Path) -> None:
    """Save map provenance metadata to a JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w') as f:
        json.dump(provenance.as_dict(), f, indent=2)
