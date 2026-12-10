"""Convergent-divergent (C-D) nozzle model for quasi-1D compressible flow.

Supports both constant-property (calorically perfect gas) and
variable-property (NASA Glenn coefficient) thermodynamic models.

The nozzle model computes the isentropic flow through a C-D nozzle
given stagnation inlet conditions, mass flow, ambient pressure, and
nozzle geometry (throat area, exit area, expansion ratio).

IMPORTANT: This model assumes shock-free isentropic internal flow.
It does NOT model normal shocks inside the divergent section,
flow separation, or viscous effects. Conditions requiring these
physics are reported as unsupported regimes.
"""

import math

from propulsiontwin.constants import (
    GAMMA_AIR, R_AIR, GAMMA_GAS, R_GAS,
    P_STANDARD, T_STANDARD,
)
from propulsiontwin.thermo import (
    nasa_cp_r, nasa_gamma, nasa_h_r, nasa_s_r,
    specific_enthalpy, specific_entropy_diff,
    _select_interval_coeffs, _nasa_h_r, _nasa_s_r,
    NASA_GAS_COEFFS, NASA_AIR_COEFFS,
)

# ---------------------------------------------------------------------------
# Nozzle geometry
# ---------------------------------------------------------------------------

class NozzleGeometry:
    """Configurable convergent-divergent nozzle geometry.

    Parameters
    ----------
    epsilon : float
        Expansion ratio A_exit / A_throat. Must be >= 1.
        Default 4.0 (illustrative design-space sample, NOT an
        optimized nozzle design or hardware specification).
    A_throat : float, optional
        Throat area [m^2]. If None, derived from design-point
        mass flow and critical mass flux.
    A_exit : float, optional
        Exit area [m^2]. If None, derived from epsilon * A_throat.
    """

    def __init__(self, epsilon=4.0, A_throat=None, A_exit=None):
        if epsilon < 1.0:
            raise ValueError(
                f"Expansion ratio epsilon={epsilon} must be >= 1.0"
            )
        self.epsilon = epsilon

        if A_throat is not None and A_throat <= 0:
            raise ValueError(
                f"Throat area A_throat={A_throat} must be > 0"
            )

        if A_exit is not None and A_exit <= 0:
            raise ValueError(
                f"Exit area A_exit={A_exit} must be > 0"
            )

        if A_throat is not None and A_exit is not None:
            if A_exit < A_throat:
                raise ValueError(
                    f"Exit area A_exit={A_exit} must be >= "
                    f"throat area A_throat={A_throat}"
                )
            # Compute epsilon from areas if not explicitly consistent
            self.epsilon = A_exit / A_throat
            self.A_throat = A_throat
            self.A_exit = A_exit
        elif A_throat is not None:
            self.A_throat = A_throat
            self.A_exit = epsilon * A_throat
        elif A_exit is not None:
            self.A_exit = A_exit
            self.A_throat = A_exit / epsilon
        else:
            # No areas given; throat area will be derived later
            self.A_throat = None
            self.A_exit = None

    def derive_throat_area(self, m_dot_gas, P_t, T_t, gamma, R):
        """Derive throat area from design-point mass flow and
        critical mass flux.

        Uses the choked mass-flow equation:

        mdot_star = A_throat * P_t / sqrt(T_t)
                    * sqrt(gamma/R)
                    * (2/(gamma+1))^((gamma+1)/(2*(gamma-1)))

        Solving for A_throat:

        A_throat = mdot_star * sqrt(T_t)
                   / (P_t * sqrt(gamma/R) *
                      (2/(gamma+1))^((gamma+1)/(2*(gamma-1))))

        Parameters
        ----------
        m_dot_gas : float
            Gas mass flow rate [kg/s] at design point.
        P_t : float
            Inlet stagnation pressure [Pa].
        T_t : float
            Inlet stagnation temperature [K].
        gamma : float
            Specific heat ratio [-].
        R : float
            Specific gas constant [J/(kg·K)].

        Returns
        -------
        float
            Throat area [m^2].
        """
        # Critical mass flux function of gamma
        # m_dot/A* = P_t / sqrt(T_t) * sqrt(gamma/R) * (2/(gamma+1))^((gamma+1)/(2*(gamma-1)))
        crit_factor = (2.0 / (gamma + 1.0)) ** (
            (gamma + 1.0) / (2.0 * (gamma - 1.0))
        )
        m_dot_per_area = (P_t / math.sqrt(T_t)) * math.sqrt(gamma / R) * crit_factor

        if m_dot_per_area <= 0:
            raise ValueError(
                f"Critical mass flux is non-positive: {m_dot_per_area:.6e}"
            )

        self.A_throat = m_dot_gas / m_dot_per_area
        self.A_exit = self.epsilon * self.A_throat
        return self.A_throat

    def areas(self):
        """Return (A_throat, A_exit)."""
        return self.A_throat, self.A_exit


# ---------------------------------------------------------------------------
# Constant-gamma area-Mach solver
# ---------------------------------------------------------------------------

def area_mach_relation(M, gamma):
    """Standard isentropic area-Mach relationship.

    A/A* = (1/M) * [ (2/(gamma+1)) * (1 + (gamma-1)*M^2/2) ]^((gamma+1)/(2*(gamma-1)))

    Parameters
    ----------
    M : float
        Mach number.
    gamma : float
        Specific heat ratio.

    Returns
    -------
    float
        Area ratio A/A*.
    """
    if M <= 0:
        return float('inf')
    inner = (2.0 / (gamma + 1.0)) * (1.0 + (gamma - 1.0) / 2.0 * M ** 2)
    exponent = (gamma + 1.0) / (2.0 * (gamma - 1.0))
    return (1.0 / M) * inner ** exponent


def _area_mach_objective(M, target_AAstar, gamma):
    """Objective function for area-Mach root solving."""
    return area_mach_relation(M, gamma) - target_AAstar


def solve_area_mach(target_AAstar, gamma, branch='supersonic'):
    """Solve the area-Mach relation for Mach number.

    Uses bisection on a bracketed interval to find the Mach number
    for a given area ratio. Supports both subsonic and supersonic
    branches.

    Parameters
    ----------
    target_AAstar : float
        Target area ratio A/A*.
    gamma : float
        Specific heat ratio.
    branch : str
        'subsonic' (M < 1) or 'supersonic' (M > 1).

    Returns
    -------
    float
        Mach number on the requested branch.
    """
    if target_AAstar < 1.0:
        raise ValueError(
            f"Area ratio {target_AAstar} < 1.0 is physically impossible "
            f"(minimum A/A* = 1.0 at M=1)"
        )

    if branch == 'subsonic':
        # M in (0, 1): A/A* decreases from inf at M->0 to 1.0 at M=1
        lo, hi = 1e-8, 1.0 - 1e-8
        # Verify bracket
        f_lo = _area_mach_objective(lo, target_AAstar, gamma)
        f_hi = _area_mach_objective(hi, target_AAstar, gamma)
        if f_lo * f_hi > 0:
            raise ValueError(
                f"Cannot bracket subsonic solution for A/A*={target_AAstar}"
            )
    elif branch == 'supersonic':
        # M in (1, inf): A/A* increases from 1.0 at M=1 to inf at M->inf
        lo, hi = 1.0 + 1e-8, 50.0
        # Expand hi if needed
        while _area_mach_objective(hi, target_AAstar, gamma) < 0:
            hi *= 2.0
            if hi > 1e6:
                raise ValueError(
                    f"Cannot bracket supersonic solution for A/A*={target_AAstar}"
                )
        f_lo = _area_mach_objective(lo, target_AAstar, gamma)
        f_hi = _area_mach_objective(hi, target_AAstar, gamma)
        if f_lo * f_hi > 0:
            raise ValueError(
                f"Cannot bracket supersonic solution for A/A*={target_AAstar}"
            )
    else:
        raise ValueError(f"Unknown branch '{branch}'. Use 'subsonic' or 'supersonic'.")

    # Bisection
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        f_mid = _area_mach_objective(mid, target_AAstar, gamma)
        if abs(f_mid) < 1e-12:
            return mid
        if f_lo * f_mid <= 0:
            hi = mid
            f_hi = f_mid
        else:
            lo = mid
            f_lo = f_mid

    return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# Constant-gamma C-D nozzle
# ---------------------------------------------------------------------------

class CDNozzleConstant:
    """Convergent-divergent nozzle with constant-gamma thermodynamics.

    Solves isentropic flow through a C-D nozzle using the
    area-Mach relationship and total-to-static transformations.
    """

    def __init__(self, geometry, gamma=GAMMA_GAS, R=R_GAS):
        self.geometry = geometry
        self.gamma = gamma
        self.R = R
        self.choked = False
        self.expansion_classification = None
        self.status = {}

    def compute(self, P5_0, T5_0, m_dot_gas, P_ambient):
        """Compute C-D nozzle exit state with constant gamma.

        Parameters
        ----------
        P5_0 : float
            Nozzle inlet stagnation pressure [Pa].
        T5_0 : float
            Nozzle inlet stagnation temperature [K].
        m_dot_gas : float
            Gas mass flow rate [kg/s].
        P_ambient : float
            Ambient/back pressure [Pa].

        Returns
        -------
        dict
            Nozzle exit state and performance metrics.
        """
        gamma = self.gamma
        R = self.R

        # Ensure geometry has areas
        if self.geometry.A_throat is None:
            self.geometry.derive_throat_area(
                m_dot_gas, P5_0, T5_0, gamma, R
            )

        A_throat = self.geometry.A_throat
        A_exit = self.geometry.A_exit
        epsilon = self.geometry.epsilon

        # Critical pressure ratio (choking condition)
        p_crit_ratio = (2.0 / (gamma + 1.0)) ** (gamma / (gamma - 1.0))
        p_back_ratio = P_ambient / P5_0

        # Check choking: flow chokes at throat when P_back/P0 <= p_crit_ratio
        self.choked = p_back_ratio <= p_crit_ratio

        # Throat state (M=1 if choked)
        if self.choked:
            M_throat = 1.0
            T_throat = T5_0 * 2.0 / (gamma + 1.0)
            P_throat = P5_0 * p_crit_ratio
            rho_throat = P_throat / (R * T_throat)
            a_throat = math.sqrt(gamma * R * T_throat)
            V_throat = a_throat  # M=1 => V = a
        else:
            # Unchoked: throat not sonic, compute from pressure ratio
            # For unchoked convergent-divergent, exit pressure = ambient
            # and flow is subsonic throughout
            M_throat = None
            T_throat = T5_0 / (1.0 + (gamma - 1.0) / 2.0 * M_throat ** 2) if M_throat else T5_0
            P_throat = P_ambient
            rho_throat = P_throat / (R * T_throat)
            V_throat = 0.0

        # Exit state: solve area-Mach for supersonic branch
        if epsilon > 1.0:
            M_exit = solve_area_mach(epsilon, gamma, branch='supersonic')
        else:
            M_exit = 1.0  # Convergent-only case

        # Total-to-static at exit
        T_exit = T5_0 / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2)
        P_exit = P5_0 / (1.0 + (gamma - 1.0) / 2.0 * M_exit ** 2) ** (gamma / (gamma - 1.0))
        rho_exit = P_exit / (R * T_exit)
        V_exit = M_exit * math.sqrt(gamma * R * T_exit)

        # Mass flow at exit (continuity check)
        m_dot_exit = rho_exit * V_exit * A_exit

        # Verify energy conservation: h_t = h_exit + V_exit^2/2
        # For constant Cp: Cp * T5_0 = Cp * T_exit + V_exit^2/2
        Cp = gamma * R / (gamma - 1.0)
        h_t = Cp * T5_0
        h_exit = Cp * T_exit
        energy_residual = h_t - (h_exit + V_exit ** 2 / 2.0)

        # Expansion classification
        p_ratio_exit = P_exit / P_ambient
        tol = 1e-3  # 0.1% tolerance for "approximately equal"
        if abs(P_exit - P_ambient) / P_ambient < tol:
            self.expansion_classification = 'ideally_expanded'
        elif P_exit > P_ambient:
            self.expansion_classification = 'underexpanded'
        else:
            self.expansion_classification = 'overexpanded'

        # Detect unsupported regimes
        self.status = {
            'choked': self.choked,
            'expansion_classification': self.expansion_classification,
            'energy_residual': energy_residual,
            'mass_flow_mismatch': abs(m_dot_exit - m_dot_gas),
            'mass_flow_mismatch_rel': abs(m_dot_exit - m_dot_gas) / m_dot_gas if m_dot_gas > 0 else 0.0,
            'M_exit': M_exit,
            'P_exit': P_exit,
            'P_ambient': P_ambient,
            'valid': True,
            'reason': '',
        }

        # Check for conditions requiring unsupported physics
        if not self.choked:
            self.status['valid'] = False
            self.status['reason'] = (
                'Unchoked C-D nozzle: subsonic operation throughout. '
                'Requires internal shock or separate treatment.'
            )
        elif P_exit < P_ambient * 0.7:
            # Severe overexpansion may require shock/separation modeling
            self.status['valid'] = True
            self.status['reason'] = (
                'Severely overexpanded: internal shock or separation may occur. '
                'Shock-free assumption may not hold.'
            )

        return {
            # Geometry
            'A_throat': A_throat,
            'A_exit': A_exit,
            'epsilon': epsilon,
            # Throat state
            'M_throat': M_throat,
            'T_throat': T_throat,
            'P_throat': P_throat,
            'rho_throat': rho_throat,
            'V_throat': V_throat,
            # Exit state
            'M_exit': M_exit,
            'T_exit': T_exit,
            'P_exit': P_exit,
            'rho_exit': rho_exit,
            'V_exit': V_exit,
            # Flow properties
            'choked': self.choked,
            'gamma': gamma,
            'R': R,
            'Cp': Cp,
            # Mass flow
            'm_dot_gas': m_dot_gas,
            'm_dot_exit': m_dot_exit,
            'mass_flow_mismatch': abs(m_dot_exit - m_dot_gas),
            'mass_flow_mismatch_rel': abs(m_dot_exit - m_dot_gas) / m_dot_gas if m_dot_gas > 0 else 0.0,
            # Energy verification
            'energy_residual': energy_residual,
            'h_t': h_t,
            'h_exit_plus_ke': h_exit + V_exit ** 2 / 2.0,
            # Expansion classification
            'expansion_classification': self.expansion_classification,
            'P_exit_over_P_ambient': P_exit / P_ambient if P_ambient > 0 else None,
            # Status
            'status': self.status,
        }


# ---------------------------------------------------------------------------
# Variable-property C-D nozzle
# ---------------------------------------------------------------------------

class CDNozzleVariable:
    """Convergent-divergent nozzle with variable-property thermodynamics.

    Uses NASA Glenn coefficients and solves the governing equations:
    1. Conserved stagnation enthalpy
    2. Conserved entropy
    3. Ideal-gas mixture equation of state
    4. Mass continuity
    5. Sonic throat condition

    Does NOT fall back to constant-gamma if variable-property
    convergence fails — returns an explicit engineering error.
    """

    def __init__(self, geometry, species='gas'):
        self.geometry = geometry
        self.species = species
        self.R = R_GAS if species == 'gas' else R_AIR
        self.choked = False
        self.expansion_classification = None
        self.status = {}

    def _nasa_cp_at_T(self, T):
        """Cp [J/(kg·K)] at temperature T using NASA coefficients."""
        cp_r = nasa_cp_r(self.species, T)
        return cp_r * self.R

    def _nasa_gamma_at_T(self, T):
        """Gamma at temperature T using NASA coefficients."""
        return nasa_gamma(self.species, T)

    def _h_at_T(self, T):
        """Specific enthalpy at T relative to reference, [J/kg]."""
        coeffs = _select_interval_coeffs(
            NASA_AIR_COEFFS if self.species == 'air' else NASA_GAS_COEFFS,
            T
        )
        h_r = _nasa_h_r(coeffs, T)
        return self.R * h_r

    def _s_at_T_P(self, T, P):
        """Specific entropy at T, P relative to reference, [J/(kg·K)]."""
        coeffs = _select_interval_coeffs(
            NASA_AIR_COEFFS if self.species == 'air' else NASA_GAS_COEFFS,
            T
        )
        s_r = _nasa_s_r(coeffs, T)
        return self.R * s_r - self.R * math.log(P / P_STANDARD)

    def _sound_speed_at_T(self, T):
        """Speed of sound at T: a^2 = gamma * R * T."""
        gamma = self._nasa_gamma_at_T(T)
        return math.sqrt(gamma * self.R * T)

    def compute(self, P5_0, T5_0, m_dot_gas, P_ambient):
        """Compute C-D nozzle exit state with variable properties.

        Parameters
        ----------
        P5_0 : float
            Nozzle inlet stagnation pressure [Pa].
        T5_0 : float
            Nozzle inlet stagnation temperature [K].
        m_dot_gas : float
            Gas mass flow rate [kg/s].
        P_ambient : float
            Ambient/back pressure [Pa].

        Returns
        -------
        dict
            Nozzle exit state and performance metrics.
        """
        R = self.R
        species = self.species

        # Stagnation enthalpy at inlet (conserved)
        h_t = self._h_at_T(T5_0)

        # Stagnation entropy at inlet (conserved for isentropic flow)
        s_t = self._s_at_T_P(T5_0, P5_0)

        # --- Throat: solve for sonic condition ---
        # At throat: M=1, h_t = h_star + a_star^2/2
        # where a_star^2 = gamma_star * R * T_star
        # Solve: h_t - h(T_star) - 0.5 * gamma(T_star) * R * T_star = 0

        def throat_residual(T_star):
            h_star = self._h_at_T(T_star)
            a_star_sq = self._nasa_gamma_at_T(T_star) * R * T_star
            return h_t - h_star - 0.5 * a_star_sq

        # Bracket the throat temperature solution
        # T_star < T5_0 (enthalpy drops as flow accelerates)
        T_lo = 100.0  # lower bound
        T_hi = T5_0 * 0.99  # upper bound (must be < T5_0)

        # Expand bracket if needed
        while throat_residual(T_lo) < 0:
            T_lo *= 0.5
            if T_lo < 1.0:
                break

        f_lo = throat_residual(T_lo)
        f_hi = throat_residual(T_hi)
        if f_lo * f_hi > 0:
            return self._error_result(
                'Cannot bracket throat temperature solution',
                P5_0, T5_0, m_dot_gas, P_ambient
            )

        # Bisection for throat temperature
        for _ in range(100):
            T_mid = 0.5 * (T_lo + T_hi)
            f_mid = throat_residual(T_mid)
            if abs(f_mid) < 1e-6:
                break
            if f_lo * f_mid <= 0:
                T_hi = T_mid
                f_hi = f_mid
            else:
                T_lo = T_mid
                f_lo = f_mid

        T_star = 0.5 * (T_lo + T_hi)
        h_star = self._h_at_T(T_star)
        gamma_star = self._nasa_gamma_at_T(T_star)
        a_star = math.sqrt(gamma_star * R * T_star)
        V_star = a_star  # M=1 at throat

        # Throat pressure from isentropic relation (entropy conserved)
        # s(T_star, P_star) = s_t
        # s(T_star, P_star) = R * s_r(T_star) - R * ln(P_star/P_ref)
        # s_t = R * s_r(T5_0) - R * ln(P5_0/P_ref)
        # => R * s_r(T_star) - R * ln(P_star/P_ref) = R * s_r(T5_0) - R * ln(P5_0/P_ref)
        # => ln(P_star/P5_0) = s_r(T_star) - s_r(T5_0)
        # => P_star = P5_0 * exp(s_r(T_star) - s_r(T5_0))

        coeffs_star = _select_interval_coeffs(
            NASA_AIR_COEFFS if species == 'air' else NASA_GAS_COEFFS, T_star
        )
        coeffs_0 = _select_interval_coeffs(
            NASA_AIR_COEFFS if species == 'air' else NASA_GAS_COEFFS, T5_0
        )
        s_r_star = _nasa_s_r(coeffs_star, T_star)
        s_r_0 = _nasa_s_r(coeffs_0, T5_0)
        P_star = P5_0 * math.exp(s_r_star - s_r_0)
        rho_star = P_star / (R * T_star)

        # Critical mass flux at throat
        m_dot_throat = rho_star * V_star

        # Derive throat area from mass flow continuity
        if self.geometry.A_throat is None:
            self.geometry.A_throat = m_dot_gas / m_dot_throat
            self.geometry.A_exit = self.geometry.epsilon * self.geometry.A_throat

        A_throat = self.geometry.A_throat
        A_exit = self.geometry.A_exit
        epsilon = self.geometry.epsilon

        self.choked = True  # Throat is sonic by construction

        # --- Exit: solve for supersonic branch ---
        # Unknowns: T_exit, P_exit, M_exit, V_exit, rho_exit
        # Equations:
        # 1. Energy: h_t = h(T_exit) + V_exit^2/2
        # 2. Entropy: s(T_exit, P_exit) = s_t
        # 3. Continuity: m_dot_gas = rho_exit * V_exit * A_exit
        # 4. Ideal gas: P_exit = rho_exit * R * T_exit
        # 5. Mach: M_exit = V_exit / sqrt(gamma(T_exit) * R * T_exit)
        # 6. Area-Mach (from continuity + isentropic relations)

        # Approach: iterate on M_exit (supersonic branch)
        # For each M, compute T_exit from energy, P_exit from entropy,
        # then check continuity.

        def exit_residual_logM(logM):
            M_exit = math.exp(logM)
            if M_exit <= 1.0:
                return 1e10  # penalize subsonic

            # Energy: h_t = h(T_exit) + V_exit^2/2
            # V_exit = M_exit * a(T_exit)
            # => h_t - h(T_exit) - 0.5 * M^2 * gamma(T_exit) * R * T_exit = 0
            # Solve for T_exit given M

            def energy_residual_T(T):
                h = self._h_at_T(T)
                gamma_T = self._nasa_gamma_at_T(T)
                V_sq = M_exit ** 2 * gamma_T * R * T
                return h_t - h - 0.5 * V_sq

            # Bracket T_exit: T_exit < T5_0
            T_e_lo = 100.0
            T_e_hi = T5_0 * 0.999
            while energy_residual_T(T_e_lo) < 0:
                T_e_lo *= 0.5
                if T_e_lo < 1.0:
                    break

            f_e_lo = energy_residual_T(T_e_lo)
            f_e_hi = energy_residual_T(T_e_hi)
            if f_e_lo * f_e_hi > 0:
                return 1e10  # no solution for this M

            for _ in range(50):
                T_e_mid = 0.5 * (T_e_lo + T_e_hi)
                f_e_mid = energy_residual_T(T_e_mid)
                if abs(f_e_mid) < 1e-8:
                    break
                if f_e_lo * f_e_mid <= 0:
                    T_e_hi = T_e_mid
                    f_e_hi = f_e_mid
                else:
                    T_e_lo = T_e_mid
                    f_e_lo = f_e_mid

            T_exit = 0.5 * (T_e_lo + T_e_hi)
            h_exit = self._h_at_T(T_exit)
            gamma_exit = self._nasa_gamma_at_T(T_exit)
            a_exit = math.sqrt(gamma_exit * R * T_exit)
            V_exit = M_exit * a_exit

            # Entropy: find P_exit such that s(T_exit, P_exit) = s_t
            # s(T_exit, P_exit) = R * s_r(T_exit) - R * ln(P_exit/P_ref)
            # s_t = R * s_r(T5_0) - R * ln(P5_0/P_ref)
            # => ln(P_exit/P_ref) = s_r(T_exit) - s_r(T5_0) + ln(P5_0/P_ref)
            # => P_exit = P5_0 * exp(s_r(T_exit) - s_r(T5_0))
            coeffs_exit = _select_interval_coeffs(
                NASA_AIR_COEFFS if species == 'air' else NASA_GAS_COEFFS, T_exit
            )
            s_r_exit = _nasa_s_r(coeffs_exit, T_exit)
            P_exit = P5_0 * math.exp(s_r_exit - s_r_0)
            rho_exit = P_exit / (R * T_exit)

            # Continuity: m_dot = rho * V * A_exit
            m_dot_continuity = rho_exit * V_exit * A_exit
            continuity_residual = m_dot_continuity - m_dot_gas

            return continuity_residual / m_dot_gas  # relative residual

        # Solve for log(M_exit) on supersonic branch
        # Start with M near 1, expand upward until residual changes sign
        logM_lo = math.log(1.0 + 1e-6)
        logM_hi = math.log(2.0)

        # Expand hi while residual is still positive (looking for sign change)
        # At M~1, residual is positive; at high M, it becomes negative
        max_M = 50.0
        while math.exp(logM_hi) < max_M:
            f_hi_test = exit_residual_logM(logM_hi)
            if f_hi_test < 0:
                break  # Found sign change
            logM_hi = math.log(math.exp(logM_hi) * 1.5)

        f_lo = exit_residual_logM(logM_lo)
        f_hi = exit_residual_logM(logM_hi)

        if f_lo * f_hi > 0:
            return self._error_result(
                'No supersonic exit solution satisfies continuity',
                P5_0, T5_0, m_dot_gas, P_ambient
            )

        # Bisection on log(M)
        for _ in range(100):
            logM_mid = 0.5 * (logM_lo + logM_hi)
            f_mid = exit_residual_logM(logM_mid)
            if abs(f_mid) < 1e-10:
                break
            if f_lo * f_mid <= 0:
                logM_hi = logM_mid
                f_hi = f_mid
            else:
                logM_lo = logM_mid
                f_lo = f_mid

        logM_exit = 0.5 * (logM_lo + logM_hi)
        M_exit = math.exp(logM_exit)

        # Recompute exit state at final M
        def energy_residual_T(T):
            h = self._h_at_T(T)
            gamma_T = self._nasa_gamma_at_T(T)
            V_sq = M_exit ** 2 * gamma_T * R * T
            return h_t - h - 0.5 * V_sq

        T_e_lo = 100.0
        T_e_hi = T5_0 * 0.999
        while energy_residual_T(T_e_lo) < 0:
            T_e_lo *= 0.5
            if T_e_lo < 1.0:
                break

        f_e_lo = energy_residual_T(T_e_lo)
        f_e_hi = energy_residual_T(T_e_hi)
        for _ in range(50):
            T_e_mid = 0.5 * (T_e_lo + T_e_hi)
            f_e_mid = energy_residual_T(T_e_mid)
            if abs(f_e_mid) < 1e-8:
                break
            if f_e_lo * f_e_mid <= 0:
                T_e_hi = T_e_mid
                f_e_hi = f_e_mid
            else:
                T_e_lo = T_e_mid
                f_e_lo = f_e_mid

        T_exit = 0.5 * (T_e_lo + T_e_hi)
        h_exit = self._h_at_T(T_exit)
        gamma_exit = self._nasa_gamma_at_T(T_exit)
        a_exit = math.sqrt(gamma_exit * R * T_exit)
        V_exit = M_exit * a_exit

        coeffs_exit = _select_interval_coeffs(
            NASA_AIR_COEFFS if species == 'air' else NASA_GAS_COEFFS, T_exit
        )
        s_r_exit = _nasa_s_r(coeffs_exit, T_exit)
        P_exit = P5_0 * math.exp(s_r_exit - s_r_0)
        rho_exit = P_exit / (R * T_exit)

        m_dot_exit = rho_exit * V_exit * A_exit

        # Energy verification
        energy_residual = h_t - (h_exit + V_exit ** 2 / 2.0)

        # Entropy verification
        s_exit = self._s_at_T_P(T_exit, P_exit)
        entropy_residual = s_exit - s_t

        # Mass flow check
        mass_flow_mismatch = abs(m_dot_exit - m_dot_gas)
        mass_flow_mismatch_rel = mass_flow_mismatch / m_dot_gas if m_dot_gas > 0 else 0.0

        # Expansion classification
        tol = 1e-3
        if abs(P_exit - P_ambient) / P_ambient < tol:
            self.expansion_classification = 'ideally_expanded'
        elif P_exit > P_ambient:
            self.expansion_classification = 'underexpanded'
        else:
            self.expansion_classification = 'overexpanded'

        self.status = {
            'choked': self.choked,
            'expansion_classification': self.expansion_classification,
            'energy_residual': energy_residual,
            'energy_residual_rel': abs(energy_residual) / h_t if h_t != 0 else 0.0,
            'entropy_residual': entropy_residual,
            'entropy_residual_rel': abs(entropy_residual) / abs(s_t) if s_t != 0 else 0.0,
            'mass_flow_mismatch': mass_flow_mismatch,
            'mass_flow_mismatch_rel': mass_flow_mismatch_rel,
            'M_exit': M_exit,
            'P_exit': P_exit,
            'P_ambient': P_ambient,
            'valid': True,
            'reason': '',
        }

        # Check for unsupported conditions
        if P_exit < P_ambient * 0.7:
            self.status['reason'] = (
                'Severely overexpanded: internal shock or separation may occur. '
                'Shock-free assumption may not hold.'
            )

        return {
            # Geometry
            'A_throat': A_throat,
            'A_exit': A_exit,
            'epsilon': epsilon,
            # Throat state
            'M_throat': 1.0,
            'T_throat': T_star,
            'P_throat': P_star,
            'rho_throat': rho_star,
            'V_throat': V_star,
            # Exit state
            'M_exit': M_exit,
            'T_exit': T_exit,
            'P_exit': P_exit,
            'rho_exit': rho_exit,
            'V_exit': V_exit,
            # Flow properties
            'choked': self.choked,
            'gamma_exit': gamma_exit,
            'gamma_star': gamma_star,
            'R': R,
            # Mass flow
            'm_dot_gas': m_dot_gas,
            'm_dot_exit': m_dot_exit,
            'mass_flow_mismatch': mass_flow_mismatch,
            'mass_flow_mismatch_rel': mass_flow_mismatch_rel,
            # Energy verification
            'energy_residual': energy_residual,
            'h_t': h_t,
            'h_exit_plus_ke': h_exit + V_exit ** 2 / 2.0,
            # Entropy verification
            'entropy_residual': entropy_residual,
            's_t': s_t,
            's_exit': s_exit,
            # Expansion classification
            'expansion_classification': self.expansion_classification,
            'P_exit_over_P_ambient': P_exit / P_ambient if P_ambient > 0 else None,
            # Status
            'status': self.status,
        }

    def _error_result(self, reason, P5_0, T5_0, m_dot_gas, P_ambient):
        """Return an explicit engineering error result."""
        self.status = {
            'choked': False,
            'expansion_classification': 'error',
            'valid': False,
            'reason': reason,
            'M_exit': None,
            'P_exit': None,
        }
        return {
            'A_throat': self.geometry.A_throat,
            'A_exit': self.geometry.A_exit,
            'epsilon': self.geometry.epsilon,
            'M_throat': None,
            'T_throat': None,
            'P_throat': None,
            'rho_throat': None,
            'V_throat': None,
            'M_exit': None,
            'T_exit': None,
            'P_exit': None,
            'rho_exit': None,
            'V_exit': None,
            'choked': False,
            'gamma_exit': None,
            'gamma_star': None,
            'R': self.R,
            'm_dot_gas': m_dot_gas,
            'm_dot_exit': None,
            'mass_flow_mismatch': None,
            'mass_flow_mismatch_rel': None,
            'energy_residual': None,
            'h_t': None,
            'h_exit_plus_ke': None,
            'entropy_residual': None,
            's_t': None,
            's_exit': None,
            'expansion_classification': 'error',
            'P_exit_over_P_ambient': None,
            'status': self.status,
        }


# ---------------------------------------------------------------------------
# Thrust calculations
# ---------------------------------------------------------------------------

def compute_nozzle_thrust(m_dot_gas, V_exit, P_exit, P_ambient, A_exit,
                          m_dot_air, V_flight):
    """Compute nozzle and engine thrust components.

    All quantities are kept separately named to avoid confusion
    between gross momentum thrust, pressure thrust, and net thrust.

    Parameters
    ----------
    m_dot_gas : float
        Gas mass flow rate [kg/s].
    V_exit : float
        Nozzle exit velocity [m/s].
    P_exit : float
        Nozzle exit static pressure [Pa].
    P_ambient : float
        Ambient pressure [Pa].
    A_exit : float
        Nozzle exit area [m^2].
    m_dot_air : float
        Air mass flow rate [kg/s].
    V_flight : float
        Flight velocity [m/s].

    Returns
    -------
    dict
        {
            'F_gross': mdot_gas * V_exit [N],
            'F_pressure': (P_exit - P_ambient) * A_exit [N],
            'F_nozzle_gross': F_gross + F_pressure [N],
            'F_ram_drag': mdot_air * V_flight [N],
            'F_net': F_nozzle_gross - F_ram_drag [N],
        }
    """
    F_gross = m_dot_gas * V_exit
    F_pressure = (P_exit - P_ambient) * A_exit
    F_nozzle_gross = F_gross + F_pressure
    F_ram_drag = m_dot_air * V_flight
    F_net = F_nozzle_gross - F_ram_drag

    return {
        'F_gross': F_gross,
        'F_pressure': F_pressure,
        'F_nozzle_gross': F_nozzle_gross,
        'F_ram_drag': F_ram_drag,
        'F_net': F_net,
    }


# ---------------------------------------------------------------------------
# Expansion classification helper
# ---------------------------------------------------------------------------

def classify_expansion(P_exit, P_ambient, tol=1e-3):
    """Classify nozzle expansion condition.

    Parameters
    ----------
    P_exit : float
        Nozzle exit static pressure [Pa].
    P_ambient : float
        Ambient pressure [Pa].
    tol : float
        Relative tolerance for "ideally expanded".

    Returns
    -------
    str
        'ideally_expanded', 'underexpanded', or 'overexpanded'.
    """
    if abs(P_exit - P_ambient) / P_ambient < tol:
        return 'ideally_expanded'
    elif P_exit > P_ambient:
        return 'underexpanded'
    else:
        return 'overexpanded'