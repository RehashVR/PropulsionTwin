"""Spool dynamics for transient simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Callable

import numpy as np

from propulsiontwin.constants import CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV
from propulsiontwin.transient.transient_config import SpoolConfig
from propulsiontwin.transient.gas_path import GasPathResult


@dataclass
class SpoolResult:
    """Result from spool dynamics evaluation."""
    
    # Inputs (echoed)
    t_s: float
    N_rpm: float
    omega_rad_s: float
    
    # Torques [N·m]
    torque_turbine_Nm: float
    torque_compressor_Nm: float
    torque_loss_Nm: float
    net_torque_Nm: float
    
    # Power [W]
    W_turbine_W: float
    W_compressor_W: float
    W_loss_W: float
    net_shaft_power_W: float
    
    # Angular acceleration [rad/s²]
    alpha_rad_s2: float
    
    # Rotor kinetic energy [J]
    rotor_kinetic_energy_J: float
    
    # Mechanical loss model
    loss_model: str
    eta_mech: float
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            't_s': self.t_s,
            'N_rpm': self.N_rpm,
            'omega_rad_s': self.omega_rad_s,
            'torque_turbine_Nm': self.torque_turbine_Nm,
            'torque_compressor_Nm': self.torque_compressor_Nm,
            'torque_loss_Nm': self.torque_loss_Nm,
            'net_torque_Nm': self.net_torque_Nm,
            'W_turbine_W': self.W_turbine_W,
            'W_compressor_W': self.W_compressor_W,
            'W_loss_W': self.W_loss_W,
            'net_shaft_power_W': self.net_shaft_power_W,
            'alpha_rad_s2': self.alpha_rad_s2,
            'rotor_kinetic_energy_J': self.rotor_kinetic_energy_J,
            'loss_model': self.loss_model,
            'eta_mech': self.eta_mech,
        }


class SpoolDynamics:
    """Spool rotor dynamics.
    
    Equation of motion:
        J * dω/dt = τ_t - τ_c - τ_loss
    
    Where:
        J = spool polar moment of inertia [kg·m²]
        ω = shaft angular velocity [rad/s]
        τ_t = turbine torque [N·m]
        τ_c = compressor torque [N·m]
        τ_loss = mechanical loss torque [N·m]
    
    In terms of power:
        P_t = τ_t * ω
        P_c = τ_c * ω
        P_loss = τ_loss * ω
        J * ω * dω/dt = P_t - P_c - P_loss
    """
    
    def __init__(self, config: SpoolConfig):
        self.config = config
        self.J = config.J_kg_m2
        self.eta_mech = config.eta_mech
        self.loss_model = config.loss_model
        self.loss_constant = config.loss_constant
        self.loss_custom = config.loss_custom
    
    def evaluate(
        self,
        t_s: float,
        N_rpm: float,
        omega_rad_s: float,
        torque_turbine_Nm: float,
        torque_compressor_Nm: float,
        W_turbine_W: float,
        W_compressor_W: float,
    ) -> SpoolResult:
        """Evaluate spool dynamics at current operating point.
        
        Args:
            t_s: Current time [s]
            N_rpm: Shaft speed [rpm]
            omega_rad_s: Shaft angular velocity [rad/s]
            torque_turbine_Nm: Turbine torque [N·m]
            torque_compressor_Nm: Compressor torque [N·m]
            W_turbine_W: Turbine power [W]
            W_compressor_W: Compressor power [W]
            
        Returns:
            SpoolResult with net torque, acceleration, etc.
        """
        # Turbine and compressor torques from gas path
        tau_t = torque_turbine_Nm
        tau_c = torque_compressor_Nm
        
        # Mechanical loss torque
        tau_loss = self._compute_loss_torque(
            N_rpm, omega_rad_s, W_turbine_W, W_compressor_W
        )
        
        # Net torque
        tau_net = tau_t - tau_c - tau_loss
        
        # Angular acceleration
        alpha = tau_net / self.J if self.J > 0 else 0.0
        
        # Rotor kinetic energy
        E_rotor = 0.5 * self.J * omega_rad_s ** 2
        
        # Loss power
        W_loss = tau_loss * omega_rad_s
        
        return SpoolResult(
            t_s=t_s,
            N_rpm=N_rpm,
            omega_rad_s=omega_rad_s,
            torque_turbine_Nm=torque_turbine_Nm,
            torque_compressor_Nm=torque_compressor_Nm,
            torque_loss_Nm=tau_loss,
            net_torque_Nm=tau_net,
            W_turbine_W=torque_turbine_Nm * (N_rpm * 2.0 * np.pi / 60.0),
            W_compressor_W=torque_compressor_Nm * (N_rpm * 2.0 * np.pi / 60.0),
            W_loss_W=tau_loss * (N_rpm * 2.0 * np.pi / 60.0),
            net_shaft_power_W=tau_net * (N_rpm * 2.0 * np.pi / 60.0),
            alpha_rad_s2=tau_net / self.J if self.J > 0 else 0.0,
            rotor_kinetic_energy_J=0.5 * self.J * (N_rpm * 2.0 * np.pi / 60.0) ** 2,
            loss_model=self.loss_model,
            eta_mech=self.eta_mech,
        )
    
    def _compute_loss_torque(
        self,
        N_rpm: float,
        omega_rad_s: float,
        W_turbine_W: float,
        W_compressor_W: float,
    ) -> float:
        """Compute mechanical loss torque based on configured model."""
        
        if self.loss_model == "eta_mech":
            # Derived from mechanical efficiency: W_loss = W_comp * (1/eta - 1)
            # tau_loss = W_loss / omega = W_comp * (1/eta - 1) / omega
            # = tau_c * (1/eta - 1) = tau_c * (1 - eta) / eta
            if omega_rad_s > 0:
                tau_c = W_compressor_W / (N_rpm * 2.0 * np.pi / 60.0)
                return tau_c * (1.0 / self.eta_mech - 1.0)
            return 0.0
        
        elif self.loss_model == "constant_power":
            # Constant loss power
            if omega_rad_s > 0:
                return self.loss_constant / omega_rad_s
            return 0.0
        
        elif self.loss_model == "constant_torque":
            # Constant loss torque
            return self.loss_constant
        
        elif self.loss_model == "custom" and self.loss_custom is not None:
            # Custom function N -> loss power or torque
            return self.loss_custom(N_rpm)
        
        else:
            return 0.0
    
    def compute_energy_balance(
        self,
        t_start: float,
        t_end: float,
        time_history: List[float],
        net_power_history: List[float],
        omega_history: List[float],
    ) -> Dict[str, float]:
        """Compute rotor energy balance residual.
        
        ΔE_rotor = ∫(P_t - P_c - P_loss) dt
        
        Args:
            t_start: Start time [s]
            t_end: End time [s]
            time_history: Time points [s]
            net_power_history: Net shaft power history [W]
            omega_history: Angular velocity history [rad/s]
            
        Returns:
            Dictionary with energy balance results.
        """
        # Integrate net power
        from scipy.integrate import trapezoid
        E_integrated = trapezoid(net_power_history, time_history)
        
        # Rotor energy change
        omega_start = omega_history[0]
        omega_end = omega_history[-1]
        E_rotor_start = 0.5 * self.J * omega_start ** 2
        E_rotor_end = 0.5 * self.J * omega_end ** 2
        E_rotor_change = E_rotor_end - E_rotor_start
        
        # Residual
        residual = E_integrated - E_rotor_change
        
        return {
            'E_integrated_J': E_integrated,
            'E_rotor_change_J': E_rotor_change,
            'residual_J': residual,
            'residual_rel': residual / E_rotor_change if abs(E_rotor_change) > 1e-9 else 0.0,
        }


def create_spool_from_design(
    design_result: Any,  # DesignPointResult
    J_kg_m2: float,
    eta_mech: float = 0.99,
    loss_model: str = "eta_mech",
    J_provenance: str = "illustrative",
    J_source_doc: str = "",
) -> SpoolDynamics:
    """Create spool dynamics with parameters derived from design point."""
    
    config = SpoolConfig(
        J_kg_m2=J_kg_m2,
        eta_mech=eta_mech,
        loss_model=loss_model,
        J_provenance=J_provenance,
        J_source_doc=J_source_doc,
    )
    
    return SpoolDynamics(config)


def estimate_spool_inertia_from_design(
    design_result: Any,  # DesignPointResult
    # Typical specific inertia for single-spool turbojet
    J_specific_kg_m2_per_kg_s: float = 0.01,  # kg·m² per kg/s air flow
) -> float:
    """Estimate spool inertia from design point (illustrative only)."""
    return J_specific_kg_m2_per_kg_s * design_result.W_air_kg_s