"""Transient constraint monitoring during simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from propulsiontwin.operability import OperatingLimits, ConstraintReport, evaluate_constraints
from propulsiontwin.mapped_engine import OffDesignResult
from propulsiontwin.transient.state import TransientState


@dataclass
class ConstraintEvent:
    """A constraint event during transient simulation."""
    
    t_s: float
    constraint_name: str
    event_type: str  # 'activated', 'violated', 'cleared'
    limit_value: Optional[float] = None
    actual_value: Optional[float] = None
    margin: Optional[float] = None
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            't_s': self.t_s,
            'constraint_name': self.constraint_name,
            'event_type': self.event_type,
            'limit_value': self.limit_value,
            'actual_value': self.actual_value,
            'margin': self.margin,
        }


class TransientConstraintMonitor:
    """Monitors Phase 12 constraints during transient simulation.
    
    Watches for constraint activation, violation, and clearing
    during the transient. Uses Phase 12 evaluate_constraints
    on pseudo OffDesignResult at each time step.
    """
    
    def __init__(
        self,
        limits: Any,  # OperatingLimits
        design_result: Any,  # DesignPointResult
    ):
        self.limits = limits
        self.design_result = design_result
        
        # Track active constraints
        self.active_constraints: Dict[str, Dict] = {}
        self.constraint_history: List[Any] = []  # ConstraintEvent
    
    def evaluate(
        self,
        t_s: float,
        state: Any,  # TransientState
    ) -> List[Any]:  # List[ConstraintEvent]
        """Evaluate all constraints at current state.
        
        Args:
            t_s: Current time [s]
            state: Current transient state
            
        Returns:
            List of constraint events at this time step.
        """
        # Create pseudo OffDesignResult from TransientState
        pseudo_result = self._create_pseudo_off_design(state)
        
        # Evaluate constraints using Phase 12
        comp_scalars = self.design_result.compressor_design.as_dict()
        turb_scalars = self.design_result.turbine_design.as_dict()
        
        report = evaluate_constraints(
            pseudo_result,
            self.limits,
            state.t4_setpoint_K,
            comp_scalars=comp_scalars,
            turb_scalars=turb_scalars,
        )
        
        # Track events
        events = []
        
        # Check for newly violated constraints
        for name in report.violated:
            if name not in self.active_constraints:
                # Find the evaluation
                for eval in report.evaluations:
                    if eval.name == name:
                        events.append(ConstraintEvent(
                            t_s=t_s,
                            constraint_name=name,
                            event_type='violated',
                            limit_value=eval.limit_value,
                            actual_value=eval.actual_value,
                            margin=eval.margin,
                        ))
                        self.active_constraints[name] = {
                            'first_violation_t': t_s,
                            'limit_value': eval.limit_value,
                        }
                        break
        
        # Check for cleared constraints (previously violated, now OK)
        cleared = []
        for name in self.active_constraints:
            if name not in report.violated:
                # Find the evaluation to get current values
                for eval in report.evaluations:
                    if eval.name == name:
                        events.append(ConstraintEvent(
                            t_s=t_s,
                            constraint_name=name,
                            event_type='cleared',
                            limit_value=eval.limit_value,
                            actual_value=eval.actual_value,
                            margin=eval.margin,
                        ))
                        cleared.append(name)
                        break
        
        for name in cleared:
            del self.active_constraints[name]
        
        # Check for newly activated (but not violated) constraints
        for name in report.active:
            if name not in self.active_constraints and name not in report.violated:
                for eval in report.evaluations:
                    if eval.name == name:
                        events.append(ConstraintEvent(
                            t_s=t_s,
                            constraint_name=name,
                            event_type='activated',
                            limit_value=eval.limit_value,
                            actual_value=eval.actual_value,
                            margin=eval.margin,
                        ))
                        self.active_constraints[name] = {
                            'activation_t': t_s,
                            'limit_value': eval.limit_value,
                        }
                        break
        
        # Store events
        self.constraint_history.extend(events)
        
        return events
    
    def _create_pseudo_off_design(self, state: Any) -> Any:
        """Create pseudo OffDesignResult from TransientState for constraint evaluation."""
        # This is a minimal pseudo-result for constraint evaluation
        class PseudoOffDesignResult:
            def __init__(self, state):
                self.N_rpm = state.N_rpm
                self.W_air_kg_s = state.w_air_kg_s
                self.W_gas_kg_s = state.w_gas_kg_s
                self.T1_K = state.T1_K
                self.P1_Pa = state.P1_Pa
                self.T3_K = state.T3_K
                self.P3_Pa = state.P3_Pa
                self.pr_turbine = state.pr_turbine
                self.W_compressor_W = state.W_compressor_W
                self.W_turbine_W = state.W_turbine_W
                self.shaft_power_residual_W = state.shaft_power_residual_W
                self.FAR = state.FAR
                self.F_net_N = state.F_net_N
                
                # Component off-design results
                class CompOff:
                    PR = state.pr_compressor
                class TurbOff:
                    pass
                class NozzleOff:
                    pass
                
                self.compressor_off_design = CompOff()
                self.turbine_off_design = TurbOff()
                self.nozzle_off_design = NozzleOff()
                
                # Add map boundary status
                self.map_boundary_status = state.map_boundary_status
                self.converged = state.gas_path_converged
                self.warnings = state.gas_path_warnings
                
                # Add gas mass flow and nozzle mass flow residual
                self.nozzle_mass_flow_residual = state.nozzle_mass_flow_residual_kg_s
        
        return PseudoOffDesignResult(state)
    
    def get_active_constraints(self) -> List[str]:
        """Get list of currently active/violated constraints."""
        return list(self.active_constraints.keys())
    
    def get_history(self) -> List[Any]:
        """Get full constraint event history."""
        return self.constraint_history
    
    def get_active_with_info(self) -> Dict[str, Dict]:
        """Get active constraints with timing info."""
        return self.active_constraints
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            'active_constraints': self.get_active_with_info(),
            'history': [e.as_dict() for e in self.constraint_history],
        }