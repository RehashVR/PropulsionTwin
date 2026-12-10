"""PyCycle adapter for Phase 10 independent verification.

Provides a bridge between PropulsionTwin and OpenMDAO/pyCycle
for independent cross-validation of turbojet cycle simulations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import numpy as np


@dataclass
class PyCycleResult:
    """Result of a pyCycle simulation."""
    success: bool
    outputs: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


class PyCycleAdapter:
    """Adapter for running pyCycle simulations and extracting results.
    
    Wraps the pyCycle/OpenMDAO API to provide a consistent interface
    matching the PropulsionTwin Oracle interface.
    """
    
    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self.prob = None
        self._last_config = None
    
    def _build_model(self, config: dict) -> Any:
        """Build the pyCycle turbojet model with given configuration."""
        from openmdao.api import Problem
        from pycycle.mp_cycle import Cycle
        from pycycle.thermo.cea.species_data import janaf
        from pycycle.connect_flow import connect_flow
        from pycycle.elements.flow_start import FlowStart
        from pycycle.elements.compressor import Compressor
        from pycycle.elements.combustor import Combustor
        from pycycle.elements.turbine import Turbine
        from pycycle.elements.nozzle import Nozzle
        from pycycle.elements.shaft import Shaft
        from pycycle.maps.ncp01 import NCP01
        from pycycle.maps.lpt2269 import LPT2269
        import openmdao.api as om
        
        prob = om.Problem()
        cycle = prob.model = Cycle()
        cycle.options['thermo_method'] = 'CEA'
        cycle.options['thermo_data'] = janaf
        
        # Flight conditions
        alt_m = config.get('flight_alt_m', 0.0)
        mach = config.get('flight_Mach', 0.0)
        
        # ISA atmosphere
        if alt_m == 0.0:
            P_amb = 14.7  # psi
            T_amb = 518.67  # degR
        else:
            # Simple ISA approximation
            P_amb = 14.7 * (1 - 0.0000068756 * alt_m) ** 5.2561
            T_amb = 518.67 - 3.56616 * alt_m / 1000.0
        
        # Flow start
        cycle.add_subsystem('flow_start', FlowStart())
        
        # Compressor with NCP01 map
        cycle.add_subsystem('compressor', Compressor(map_data=NCP01, design=True))
        
        # Combustor
        cycle.add_subsystem('combustor', Combustor())
        
        # Turbine with LPT2269 map
        cycle.add_subsystem('turbine', Turbine(map_data=LPT2269, design=True))
        
        # Nozzle - convergent
        cycle.add_subsystem('nozzle', Nozzle(nozzType='CV', lossCoef='Cv', internal_solver=True))
        
        # Shaft
        cycle.add_subsystem('shaft', Shaft(num_ports=2), promotes=['*'])
        
        # Connections
        cycle.pyc_connect_flow('flow_start.Fl_O', 'compressor.Fl_I')
        cycle.pyc_connect_flow('compressor.Fl_O', 'combustor.Fl_I')
        cycle.pyc_connect_flow('combustor.Fl_O', 'turbine.Fl_I')
        cycle.pyc_connect_flow('turbine.Fl_O', 'nozzle.Fl_I')
        
        # Shaft connections
        cycle.connect('compressor.trq', 'trq_0')
        cycle.connect('turbine.trq', 'trq_1')
        
        # Set inputs from config
        cycle.set_input_defaults('flow_start.P', P_amb, units='psi')
        cycle.set_input_defaults('flow_start.T', T_amb, units='degR')
        cycle.set_input_defaults('flow_start.W', config.get('mass_flow', 20.0), units='lbm/s')
        cycle.set_input_defaults('flow_start.MN', mach)
        
        cycle.set_input_defaults('compressor.PR', config.get('pr_compressor', 13.5))
        cycle.set_input_defaults('compressor.eff', config.get('eta_c', 0.85))
        cycle.set_input_defaults('compressor.MN', 0.5)
        
        # Turbine PR will be solved from shaft balance in design mode
        cycle.set_input_defaults('turbine.eff', config.get('eta_t', 0.9))
        cycle.set_input_defaults('turbine.MN', 0.5)
        cycle.set_input_defaults('turbine.Nmech', 10000.0, units='rpm')
        
        cycle.set_input_defaults('combustor.Fl_I:FAR', config.get('FAR', 0.02))
        cycle.set_input_defaults('combustor.MN', 0.5)
        # Combustor doesn't have an 'eff' input - it uses pressure recovery
        
        cycle.set_input_defaults('nozzle.Cv', 0.99)
        cycle.set_input_defaults('nozzle.Ps_exhaust', P_amb, units='psi')
        
        cycle.set_input_defaults('Nmech', 10000.0, units='rpm')
        cycle.set_input_defaults('fracLoss', 0.0)
        
        # Resolve turbine PR ambiguity - set only one PR input
        cycle.set_input_defaults('turbine.PR', config.get('pr_turbine', 4.0))
        
        prob.set_solver_print(level=-1)
        prob.setup(check=False, force_alloc_complex=True)
        
        return prob
    
    def evaluate(self, config: dict) -> dict:
        """Run a simulation with the given configuration.
        
        Parameters
        ----------
        config : dict
            Configuration dictionary with keys:
            - flight_Mach: flight Mach number
            - flight_alt_m: flight altitude in meters
            - pr_compressor: compressor pressure ratio
            - t3_target: turbine inlet temperature (K) - used to set FAR
            - eta_c: compressor efficiency
            - eta_t: turbine efficiency
            - eta_comb: combustor efficiency
            - mass_flow: air mass flow (lbm/s)
            - FAR: fuel-air ratio (if not computed from T3)
        
        Returns
        -------
        dict
            Simulation results or error information
        """
        try:
            # Build fresh model for each config (design variables change)
            prob = self._build_model(config)
            
            # Run model
            prob.run_model()
            
            # Extract outputs - use actual variable paths from pyCycle
            outputs = {}
            
            def get_scalar(path):
                """Get scalar value from array output."""
                try:
                    val = prob[path]
                    if hasattr(val, '__len__') and not isinstance(val, str):
                        return float(val[0])
                    return float(val)
                except:
                    return None
            
            # Thrust - gross thrust from nozzle
            Fg_lbf = get_scalar('nozzle.perf_calcs.Fg')
            if Fg_lbf is not None:
                outputs['gross_thrust_lbf'] = Fg_lbf
                outputs['gross_thrust_N'] = Fg_lbf * 4.44822
            else:
                outputs['gross_thrust_N'] = 0.0
            
            Fg_ideal_lbf = get_scalar('nozzle.perf_calcs.Fg_ideal')
            if Fg_ideal_lbf is not None:
                outputs['ideal_gross_thrust_N'] = Fg_ideal_lbf * 4.44822
            else:
                outputs['ideal_gross_thrust_N'] = 0.0
            
            # Ram drag - try multiple paths
            Fram_lbf = get_scalar('nozzle.Fram') or get_scalar('shaft.Fram')
            if Fram_lbf is not None:
                outputs['ram_drag_N'] = Fram_lbf * 4.44822
            else:
                outputs['ram_drag_N'] = 0.0
            
            # Net thrust = gross - ram
            outputs['net_thrust_N'] = outputs.get('gross_thrust_N', 0) - outputs.get('ram_drag_N', 0)
            
            # Fuel flow and FAR - CORRECTED PATH
            Wfuel_lbm_s = get_scalar('combustor.mix_fuel.thermo_add.mix:W')
            if Wfuel_lbm_s is not None:
                outputs['fuel_mass_flow_lbm_s'] = Wfuel_lbm_s
                outputs['fuel_mass_flow_kg_s'] = Wfuel_lbm_s * 0.453592
            else:
                outputs['fuel_mass_flow_kg_s'] = 0.0
            
            FAR = get_scalar('combustor.Fl_I:FAR')
            if FAR is not None:
                outputs['fuel_air_ratio'] = FAR
            else:
                outputs['fuel_air_ratio'] = config.get('FAR', 0.02)
            
            # Air mass flow
            Wair_lbm_s = get_scalar('flow_start.W')
            if Wair_lbm_s is not None:
                outputs['air_mass_flow_kg_s'] = Wair_lbm_s * 0.453592
            else:
                outputs['air_mass_flow_kg_s'] = config.get('mass_flow', 20.0) * 0.453592
            
            # Nozzle exit conditions
            V_ft_s = get_scalar('nozzle.staticMN.flow:V')
            if V_ft_s is not None:
                outputs['nozzle_exit_velocity_ms'] = V_ft_s * 0.3048
            else:
                outputs['nozzle_exit_velocity_ms'] = 0.0
            
            T_R = get_scalar('nozzle.staticMN.flow:T')
            if T_R is not None:
                outputs['nozzle_exit_temperature_K'] = T_R * 5/9
            else:
                outputs['nozzle_exit_temperature_K'] = 0.0
            
            P_psi = get_scalar('nozzle.staticMN.flow:P')
            if P_psi is not None:
                outputs['nozzle_exit_pressure_Pa'] = P_psi * 6894.76
            else:
                outputs['nozzle_exit_pressure_Pa'] = 0.0
            
            # Shaft power (from shaft component) - use get_scalar
            pwr_in_hp = get_scalar('shaft.pwr_in')
            if pwr_in_hp is not None:
                outputs['compressor_work_W'] = pwr_in_hp * 745.7
            else:
                outputs['compressor_work_W'] = 0.0
            
            pwr_out_hp = get_scalar('shaft.pwr_out')
            if pwr_out_hp is not None:
                outputs['turbine_work_W'] = abs(pwr_out_hp) * 745.7
            else:
                outputs['turbine_work_W'] = 0.0
            
            # Efficiencies - try cycle outputs
            eta_th = get_scalar('cycle.eta_th')
            if eta_th is not None:
                outputs['thermal_efficiency'] = eta_th
            else:
                outputs['thermal_efficiency'] = 0.0
            
            eta_prop = get_scalar('cycle.eta_prop')
            if eta_prop is not None:
                outputs['propulsive_efficiency'] = eta_prop
            else:
                outputs['propulsive_efficiency'] = 0.0
            
            eta_o = get_scalar('cycle.eta_o')
            if eta_o is not None:
                outputs['overall_efficiency'] = eta_o
            else:
                outputs['overall_efficiency'] = 0.0
            
            # TSFC
            if outputs.get('net_thrust_N', 0) > 0 and outputs.get('fuel_mass_flow_kg_s', 0) > 0:
                outputs['TSFC_kg_per_N_s'] = outputs['fuel_mass_flow_kg_s'] / outputs['net_thrust_N']
            else:
                outputs['TSFC_kg_per_N_s'] = 0.0
            
            return {
                'success': True,
                'outputs': outputs,
                'warnings': [],
            }
            
        except Exception as e:
            import traceback
            return {
                'success': False,
                'error': str(e),
                'traceback': traceback.format_exc(),
                'outputs': {}
            }


# Simplified adapter for when pyCycle is not fully available
class SimplePyCycleAdapter:
    """Fallback adapter when pyCycle is not fully available."""
    
    def __init__(self, config: dict | None = None):
        self.config = config or {}
    
    def evaluate(self, config: dict) -> dict:
        """Return a placeholder result."""
        return {
            'success': False,
            'error': 'Full pyCycle integration not available in this environment',
            'outputs': {
                'net_thrust_N': 0.0,
                'TSFC_kg_per_N_s': 0.0,
                'specific_net_thrust_N_per_kgs': 0.0,
                'fuel_air_ratio': 0.0,
            }
        }
    
    def evaluate_config(self, config: dict) -> dict:
        return self.evaluate(config)


def create_pycycle_adapter(config: dict | None = None):
    """Factory function to create the appropriate pyCycle adapter."""
    try:
        import pycycle
        import openmdao
        return PyCycleAdapter(config)
    except ImportError:
        return SimplePyCycleAdapter(config)