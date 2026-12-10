"""Nozzle flow-path compatibility model for design and off-design modes.

Supports convergent and convergent-divergent nozzles. At design point,
derives the throat area from mass flow and critical mass flux. At
off-design, the throat area is fixed (frozen from design) and the
nozzle operating state is computed consistently.

All units SI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from propulsiontwin.constants import GAMMA_GAS, R_GAS


@dataclass
class NozzleDesignResult:
    """Result from nozzle design-point calculation."""

    nozzle_type: str
    gamma: float
    R: float

    # Geometry (derived at design, fixed for off-design)
    A_throat_m2: float
    A_exit_m2: float
    epsilon: float

    # Exit state
    T_exit_K: float
    P_exit_Pa: float
    V_exit_ms: float
    M_exit: float
    rho_exit_kgm3: float

    # Flow properties
    m_dot_gas_kg_s: float
    choked: bool

    # Throat state (for C-D nozzle)
    T_throat_K: Optional[float] = None
    P_throat_Pa: Optional[float] = None
    M_throat: Optional[float] = None

    # Status
    expansion_classification: str = ''
    valid: bool = True
    reason: str = ''

    def as_dict(self) -> dict:
        return {
            'nozzle_type': self.nozzle_type,
            'gamma': self.gamma,
            'R': self.R,
            'A_throat_m2': self.A_throat_m2,
            'A_exit_m2': self.A_exit_m2,
            'epsilon': self.epsilon,
            'T_exit_K': self.T_exit_K,
            'P_exit_Pa': self.P_exit_Pa,
            'V_exit_ms': self.V_exit_ms,
            'M_exit': self.M_exit,
            'rho_exit_kgm3': self.rho_exit_kgm3,
            'm_dot_gas_kg_s': self.m_dot_gas_kg_s,
            'choked': self.choked,
            'T_throat_K': self.T_throat_K,
            'P_throat_Pa': self.P_throat_Pa,
            'M_throat': self.M_throat,
            'expansion_classification': self.expansion_classification,
            'valid': self.valid,
            'reason': self.reason,
        }


@dataclass
class NozzleOffDesignResult:
    """Result from nozzle off-design calculation."""

    nozzle_type: str
    gamma: float
    R: float

    # Fixed geometry (from design)
    A_throat_m2: float
    A_exit_m2: float
    epsilon: float

    # Exit state
    T_exit_K: float
    P_exit_Pa: float
    V_exit_ms: float
    M_exit: float
    rho_exit_kgm3: float

    # Flow properties
    m_dot_gas_kg_s: float
    choked: bool

    # Throat state
    T_throat_K: Optional[float] = None
    P_throat_Pa: Optional[float] = None
    M_throat: Optional[float] = None

    # Status
    expansion_classification: str = ''
    valid: bool = True
    reason: str = ''

    def as_dict(self) -> dict:
        return {
            'nozzle_type': self.nozzle_type,
            'gamma': self.gamma,
            'R': self.R,
            'A_throat_m2': self.A_throat_m2,
            'A_exit_m2': self.A_exit_m2,
            'epsilon': self.epsilon,
            'T_exit_K': self.T_exit_K,
            'P_exit_Pa': self.P_exit_Pa,
            'V_exit_ms': self.V_exit_ms,
            'M_exit': self.M_exit,
            'rho_exit_kgm3': self.rho_exit_kgm3,
            'm_dot_gas_kg_s': self.m_dot_gas_kg_s,
            'choked': self.choked,
            'T_throat_K': self.T_throat_K,
            'P_throat_Pa': self.P_throat_Pa,
            'M_throat': self.M_throat,
            'expansion_classification': self.expansion_classification,
            'valid': self.valid,
            'reason': self.reason,
        }


class NozzleCompatModel:
    """Nozzle compatibility model for design and off-design modes.

    Parameters
    ----------
    nozzle_type : str
        'convergent' or 'convergent_divergent'.
    gamma : float
        Specific heat ratio [-].
    R : float
        Specific gas constant [J/(kg·K)].
    epsilon : float
        Expansion ratio A_exit/A_throat (for C-D nozzle, default 1.0 = convergent).
    """

    def __init__(
        self,
        nozzle_type: str = 'convergent',
        gamma: float = GAMMA_GAS,
        R: float = R_GAS,
        epsilon: float = 1.0,
    ):
        if nozzle_type not in ('convergent', 'convergent_divergent'):
            raise ValueError(
                f"nozzle_type must be 'convergent' or 'convergent_divergent', "
                f"got '{nozzle_type}'"
            )
        self.nozzle_type = nozzle_type
        self.gamma = gamma
        self.R = R
        self.epsilon = epsilon

        # Design-derived geometry (set in design mode, frozen for off-design)
        self._A_throat: Optional[float] = None
        self._A_exit: Optional[float] = None

    # ------------------------------------------------------------------
    # Design mode
    # ------------------------------------------------------------------

    def design(
        self,
        P5_0_Pa: float,
        T5_0_K: float,
        m_dot_gas_kg_s: float,
        P_ambient_Pa: float,
    ) -> NozzleDesignResult:
        """Compute nozzle design-point state and derive throat area.

        For a convergent nozzle: assumes choked flow at design, derives
        throat area = exit area from critical mass flux.

        For a C-D nozzle: assumes choked throat, solves supersonic exit
        from area-Mach relation with given epsilon.

        Parameters
        ----------
        P5_0_Pa : float
            Nozzle inlet stagnation pressure [Pa].
        T5_0_K : float
            Nozzle inlet stagnation temperature [K].
        m_dot_gas_kg_s : float
            Gas mass flow rate [kg/s].
        P_ambient_Pa : float
            Ambient/back pressure [Pa].

        Returns
        -------
        NozzleDesignResult
            Design result with derived geometry and exit state.
        """
        gamma = self.gamma
        R = self.R

        # Critical pressure ratio
        p_crit_ratio = (2.0 / (gamma + 1.0)) ** (gamma / (gamma - 1.0))
        p_back_ratio = P_ambient_Pa / P5_0_Pa
        choked = p_back_ratio <= p_crit_ratio

        # Critical temperature ratio
        t_crit_ratio = 2.0 / (gamma + 1.0)

        if self.nozzle_type == 'convergent':
            # Convergent nozzle: choked at design
            M_exit = 1.0
            T_exit = T5_0_K * t_crit_ratio
            P_exit = P5_0_Pa * p_crit_ratio
            V_exit = math.sqrt(gamma * R * T_exit)  # M=1 => V = a
            rho_exit = P_exit / (R * T_exit)

            # Throat area = exit area (convergent)
            # From mass flow: mdot = rho * V * A
            A_exit = m_dot_gas_kg_s / (rho_exit * V_exit) if rho_exit > 0 and V_exit > 0 else 0.0
            A_throat = A_exit
            epsilon = 1.0

            expansion = 'ideally_expanded' if abs(P_exit - P_ambient_Pa) / P_ambient_Pa < 1e-3 else (
                'underexpanded' if P_exit > P_ambient_Pa else 'overexpanded'
            )

            result = NozzleDesignResult(
                nozzle_type='convergent',
                gamma=gamma,
                R=R,
                A_throat_m2=A_throat,
                A_exit_m2=A_exit,
                epsilon=epsilon,
                T_exit_K=T_exit,
                P_exit_Pa=P_exit,
                V_exit_ms=V_exit,
                M_exit=M_exit,
                rho_exit_kgm3=rho_exit,
                m_dot_gas_kg_s=m_dot_gas_kg_s,
                choked=choked,
                expansion_classification=expansion,
                valid=True,
                reason='',
            )

        else:
            # C-D nozzle: choked throat, supersonic exit
            # Throat state (M=1)
            T_throat = T5_0_K * t_crit_ratio
            P_throat = P5_0_Pa * p_crit_ratio
            rho_throat = P_throat / (R * T_throat)
            a_throat = math.sqrt(gamma * R * T_throat)
            V_throat = a_throat
            M_throat = 1.0

            # Derive throat area from mass flow and critical mass flux
            m_dot_throat = rho_throat * V_throat  # per unit area
            A_throat = m_dot_gas_kg_s / m_dot_throat if m_dot_throat > 0 else 0.0
            A_exit = self.epsilon * A_throat

            # Exit: solve area-Mach for supersonic branch
            # A/A* = (1/M) * [(2/(gamma+1)) * (1 + (gamma-1)*M^2/2)]^((gamma+1)/(2*(gamma-1)))
            # Solve for M given A/A* = epsilon
            M_exit = self._solve_area_mach_supersonic(self.epsilon, gamma)

            T_exit = T5_0_K / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2)
            P_exit = P5_0_Pa / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2) ** (gamma / (gamma - 1.0))
            rho_exit = P_exit / (R * T_exit)
            V_exit = M_exit * math.sqrt(gamma * R * T_exit)

            expansion = 'ideally_expanded' if abs(P_exit - P_ambient_Pa) / P_ambient_Pa < 1e-3 else (
                'underexpanded' if P_exit > P_ambient_Pa else 'overexpanded'
            )

            result = NozzleDesignResult(
                nozzle_type='convergent_divergent',
                gamma=gamma,
                R=R,
                A_throat_m2=A_throat,
                A_exit_m2=A_exit,
                epsilon=self.epsilon,
                T_exit_K=T_exit,
                P_exit_Pa=P_exit,
                V_exit_ms=V_exit,
                M_exit=M_exit,
                rho_exit_kgm3=rho_exit,
                m_dot_gas_kg_s=m_dot_gas_kg_s,
                choked=choked,
                T_throat_K=T_throat,
                P_throat_Pa=P_throat,
                M_throat=M_throat,
                expansion_classification=expansion,
                valid=True,
                reason='',
            )

        # Freeze geometry for off-design
        self._A_throat = result.A_throat_m2
        self._A_exit = result.A_exit_m2

        return result

    # ------------------------------------------------------------------
    # Off-design mode
    # ------------------------------------------------------------------

    def off_design(
        self,
        P5_0_Pa: float,
        T5_0_K: float,
        m_dot_gas_kg_s: float,
        P_ambient_Pa: float,
    ) -> NozzleOffDesignResult:
        """Compute nozzle off-design state with fixed geometry.

        The throat area and exit area are fixed from the design point.
        The nozzle operating state is computed consistently.

        Parameters
        ----------
        P5_0_Pa : float
            Nozzle inlet stagnation pressure [Pa].
        T5_0_K : float
            Nozzle inlet stagnation temperature [K].
        m_dot_gas_kg_s : float
            Gas mass flow rate [kg/s].
        P_ambient_Pa : float
            Ambient/back pressure [Pa].

        Returns
        -------
        NozzleOffDesignResult
            Off-design result.

        Raises
        ------
        ValueError
            If design has not been run (geometry not initialized).
        """
        if self._A_throat is None or self._A_exit is None:
            raise ValueError(
                "Nozzle design must be run before off-design calculation. "
                "Call .design() first to establish geometry."
            )

        gamma = self.gamma
        R = self.R
        A_throat = self._A_throat
        A_exit = self._A_exit

        p_crit_ratio = (2.0 / (gamma + 1.0)) ** (gamma / (gamma - 1.0))
        p_back_ratio = P_ambient_Pa / P5_0_Pa
        choked = p_back_ratio <= p_crit_ratio

        t_crit_ratio = 2.0 / (gamma + 1.0)

        if self.nozzle_type == 'convergent':
            # Convergent nozzle: check if choked
            if choked:
                M_exit = 1.0
                T_exit = T5_0_K * t_crit_ratio
                P_exit = P5_0_Pa * p_crit_ratio
            else:
                # Unchoked: P_exit = P_ambient, solve for M
                P_exit = P_ambient_Pa
                # P/P0 = (1 + (gamma-1)/2 * M^2)^(-gamma/(gamma-1))
                # M^2 = ((P/P0)^(-(gamma-1)/gamma) - 1) * 2/(gamma-1)
                exponent = -(gamma - 1.0) / gamma
                m_sq = (p_back_ratio ** exponent - 1.0) * 2.0 / (gamma - 1.0)
                M_exit = math.sqrt(max(m_sq, 0.0))
                T_exit = T5_0_K / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2)

            rho_exit = P_exit / (R * T_exit)
            V_exit = M_exit * math.sqrt(gamma * R * T_exit)

            expansion = 'ideally_expanded' if abs(P_exit - P_ambient_Pa) / P_ambient_Pa < 1e-3 else (
                'underexpanded' if P_exit > P_ambient_Pa else 'overexpanded'
            )

            return NozzleOffDesignResult(
                nozzle_type='convergent',
                gamma=gamma,
                R=R,
                A_throat_m2=A_throat,
                A_exit_m2=A_exit,
                epsilon=1.0,
                T_exit_K=T_exit,
                P_exit_Pa=P_exit,
                V_exit_ms=V_exit,
                M_exit=M_exit,
                rho_exit_kgm3=rho_exit,
                m_dot_gas_kg_s=m_dot_gas_kg_s,
                choked=choked,
                expansion_classification=expansion,
                valid=True,
                reason='',
            )

        else:
            # C-D nozzle: choked throat
            T_throat = T5_0_K * t_crit_ratio
            P_throat = P5_0_Pa * p_crit_ratio
            rho_throat = P_throat / (R * T_throat)
            a_throat = math.sqrt(gamma * R * T_throat)
            V_throat = a_throat
            M_throat = 1.0

            # Exit: solve area-Mach for supersonic branch with fixed epsilon
            M_exit = self._solve_area_mach_supersonic(self.epsilon, gamma)

            T_exit = T5_0_K / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2)
            P_exit = P5_0_Pa / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2) ** (gamma / (gamma - 1.0))
            rho_exit = P_exit / (R * T_exit)
            V_exit = M_exit * math.sqrt(gamma * R * T_exit)

            expansion = 'ideally_expanded' if abs(P_exit - P_ambient_Pa) / P_ambient_Pa < 1e-3 else (
                'underexpanded' if P_exit > P_ambient_Pa else 'overexpanded'
            )

            return NozzleOffDesignResult(
                nozzle_type='convergent_divergent',
                gamma=gamma,
                R=R,
                A_throat_m2=A_throat,
                A_exit_m2=A_exit,
                epsilon=self.epsilon,
                T_exit_K=T_exit,
                P_exit_Pa=P_exit,
                V_exit_ms=V_exit,
                M_exit=M_exit,
                rho_exit_kgm3=rho_exit,
                m_dot_gas_kg_s=m_dot_gas_kg_s,
                choked=choked,
                T_throat_K=T_throat,
                P_throat_Pa=P_throat,
                M_throat=M_throat,
                expansion_classification=expansion,
                valid=True,
                reason='',
            )

    # ------------------------------------------------------------------
    # Helper: supersonic area-Mach solver
    # ------------------------------------------------------------------

    @staticmethod
    def _solve_area_mach_supersonic(epsilon: float, gamma: float) -> float:
        """Solve A/A* = epsilon for supersonic M using bisection."""
        if epsilon < 1.0:
            raise ValueError(f"Expansion ratio epsilon={epsilon} must be >= 1.0")

        def area_mach(M):
            inner = (2.0 / (gamma + 1.0)) * (1.0 + (gamma - 1.0) / 2.0 * M ** 2)
            exponent = (gamma + 1.0) / (2.0 * (gamma - 1.0))
            return (1.0 / M) * inner ** exponent

        # Bisection on supersonic branch M in (1, 50)
        lo, hi = 1.0 + 1e-8, 50.0
        flo = area_mach(lo) - epsilon

        # Expand hi if needed
        while area_mach(hi) < epsilon:
            hi *= 2.0
            if hi > 1e6:
                raise ValueError(f"Cannot bracket supersonic solution for A/A*={epsilon}")

        fhi = area_mach(hi) - epsilon

        for _ in range(100):
            mid = 0.5 * (lo + hi)
            fmid = area_mach(mid) - epsilon
            if abs(fmid) < 1e-12:
                return mid
            if flo * fmid <= 0:
                hi = mid
                fhi = fmid
            else:
                lo = mid
                flo = fmid

        return 0.5 * (lo + hi)