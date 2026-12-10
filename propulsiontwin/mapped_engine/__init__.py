"""Phase 11: Map-based on-design and off-design turbojet performance model.

This package implements a coherent mapped engine-cycle model that can predict
performance over a defined flight envelope, with design-point calibration and
off-design prediction using component performance maps.

Architecture:
- atmosphere: ISA-1976 atmosphere 0-20 km
- corrected_vars: corrected flow and speed transformations
- map_data: map loading from pyCycle, provenance, interpolation
- compressor_map: compressor map model (design + off-design)
- turbine_map: turbine map model (design + off-design)
- design_point: design-point calibration solver
- off_design: off-design prediction solver
- shaft_balance: single-spool shaft power balance
- nozzle_compat: nozzle flow-path compatibility
- envelope: multi-condition performance envelope
- pycycle_comparison: predictive pyCycle cross-validation
- cli: command-line interface
"""

from .atmosphere import FlightConditions, ISAAtmosphere, isa_properties
from .corrected_vars import corrected_flow, corrected_speed, uncorrect_flow, uncorrect_speed
from .map_data import MapDataSource, load_pycycle_map, MapProvenance
from .compressor_map import CompressorMapModel
from .turbine_map import TurbineMapModel
from .design_point import DesignPointEngine, DesignPointResult, MECHANICAL_EFFICIENCY_DEFAULT
from .off_design import OffDesignEngine, OffDesignResult, T4Schedule
from .envelope import PerformanceEnvelope, EnvelopePoint

__all__ = [
    'FlightConditions',
    'ISAAtmosphere',
    'isa_properties',
    'corrected_flow',
    'corrected_speed',
    'uncorrect_flow',
    'uncorrect_speed',
    'MapDataSource',
    'load_pycycle_map',
    'MapProvenance',
    'CompressorMapModel',
    'TurbineMapModel',
    'DesignPointEngine',
    'DesignPointResult',
    'MECHANICAL_EFFICIENCY_DEFAULT',
    'OffDesignEngine',
    'OffDesignResult',
    'T4Schedule',
    'PerformanceEnvelope',
    'EnvelopePoint',
]

__version__ = '11.0.0'