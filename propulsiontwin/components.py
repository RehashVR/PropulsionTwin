"""Component models for the turbojet engine.

Individual component classes: compressor, combustor, turbine, nozzle.
Each model provides a simple interface with well-defined inputs/outputs
and supports both ideal and non-ideal (efficiency-corrected) operation.
"""

from propulsiontwin.thermo import (
    compressor_temp_rise_ideal,
    compressor_temp_rise_actual,
    compressor_power,
    combustor_energy_balance,
    fuel_air_ratio,
    turbine_temp_drop_ideal,
    turbine_temp_drop_actual,
    turbine_power,
    nozzle_velocity,
    nozzle_temp_ratio_choked,
    nozzle_pressure_ratio_choked,
    nozzle_is_choked,
    nozzle_exit_velocity,
    nozzle_exit_pressure,
    thermal_efficiency,
    propulsive_efficiency,
    overall_efficiency,
    tsfc,
    gas_properties,
    GAMMA_AIR,
    R_AIR,
    GAMMA_GAS,
    R_GAS,
)


# ---------------------------------------------------------------------------
# Compressor component
# ---------------------------------------------------------------------------

class Compressor:
    """Axial-flow compressor model.

    Parameters
    ----------
    eta_c : float
        Isentropic efficiency [0 to 1].
    gamma : float
        Specific heat ratio [-], default gamma_air.
    R : float
        Gas constant [J/(kg·K)], default R_air.

    Notes
    -----
    State stations:
      - station 1: compressor inlet
      - station 2: compressor exit
    """

    def __init__(self, eta_c=0.85, gamma=None, R=None):
        self.eta_c = eta_c
        self.gamma = gamma if gamma else GAMMA_AIR
        self.R = R if R else R_AIR

    def compute(self, T1, P1, pr):
        """Compute compressor exit state.

        Parameters
        ----------
        T1 : float
            Inlet static temperature [K].
        P1 : float
            Inlet static pressure [Pa].
        pr : float
            Pressure ratio P2/P1.

        Returns
        -------
        dict
            {
                'T2': exit static temperature [K],
                'P2': exit static pressure [Pa],
                'T2_0': exit stagnation temperature [K],
                'P2_0': exit stagnation pressure [Pa],
                'W_dot_ideal': ideal compressor power [W] (air mass flow not included),
            }
        """
        # Ideal temperature rise
        t2_ideal = compressor_temp_rise_ideal(T1, pr, self.gamma)

        # Actual temperature rise
        t2 = compressor_temp_rise_actual(T1, pr, self.eta_c, self.gamma)

        # Stagnation temperatures
        # We need Mach at inlet... for simplicity, assume station 1 is low Mach
        # or use the total temperature directly from the energy equation.
        # T01 = T1 + V1^2/2/Cp, but we'll approximate T2_0 from the actual rise.

        # Stagnation pressure ratio (actual)
        # P02/P01 = (T02/T01)^(gamma/(gamma-1)) for isentropic,
        # but with efficiency we compute differently.
        # Here we just compute the actual P2 from the pressure ratio given.

        p2 = P1 * pr

        # Stagnation temperature approximation:
        # If we assume station 1 has negligible kinetic energy,
        # T01 ≈ T1, and T02 = T2 + (actual rise already accounted for).
        # For a more rigorous treatment, we'd need inlet Mach.
        # Here: T2_0 = T2 + small approximation, but we'll just return T2.

        # Stagnation pressure: we'll compute isentropic efficiency version
        # P02/P01 = (T02/T01)^(gamma/(gamma-1)) * correction for efficiency
        # But since we're given pr = P2/P1 (not necessarily total temp ratio),
        # let's just compute what we can.

        return {
            'T2': t2,
            'P2': p2,
            'T2_0': t2,  # approximation: assume low inlet Mach so T0 ≈ T
            'P2_0': p2,  # approximation
            'W_dot_ideal': None,  # would need mass flow
        }

    def power(self, W_dot_air, T1, pr):
        """Compute compressor power requirement.

        Parameters
        ----------
        W_dot_air : float
            Air mass flow rate [kg/s].
        T1 : float
            Inlet static temperature [K].
        pr : float
            Pressure ratio P2/P1.

        Returns
        -------
        float
            Compressor power [W].
        """
        return compressor_power(W_dot_air, T1, pr, self.eta_c, self.gamma)


# ---------------------------------------------------------------------------
# Combustor component
# ---------------------------------------------------------------------------

class Combustor:
    """Combustor (fuel-burning chamber) model.

    Parameters
    ----------
    eta_comb : float
        Combustor efficiency [0 to 1], default 1.0 (ideal).
    gamma : float
        Specific heat ratio [-], default gamma_gas.
    R : float
        Gas constant [J/(kg·K)], default R_gas.

    Notes
    -----
    State stations:
      - station 2: compressor exit (inlet)
      - station 3: combustor exit (turbine inlet)
    """

    def __init__(self, eta_comb=1.0, gamma=None, R=None):
        self.eta_comb = eta_comb
        self.gamma = gamma if gamma else GAMMA_GAS
        self.R = R if R else R_GAS

    def compute(self, T2, P2, W_air, W_fuel):
        """Compute combustor exit state from energy balance.

        Parameters
        ----------
        T2 : float
            Compressor exit static temperature [K].
        P2 : float
            Compressor exit static pressure [Pa].
        W_air : float
            Air mass flow rate [kg/s].
        W_fuel : float
            Fuel mass flow rate [kg/s].

        Returns
        -------
        dict
            {
                'T3': exit static temperature [K],
                'P3': exit static pressure [Pa] (assumed P2 minus losses, or equal),
                'T3_0': exit stagnation temperature [K],
                'P3_0': exit stagnation pressure [Pa],
                'FAR': fuel-air ratio,
                'W_gas': total gas mass flow [kg/s],
            }
        """
        # Fuel-air ratio is computed via combustor_energy_balance below
        # fuel_air_ratio not called here since T3 is not known at this point;
        # it is resolved by combustor_energy_balance returning (T3, FAR).

        # Actually let's compute FAR directly from the formula
        # FAR = (T3 * Cp_gas - Cp_air * T2) / (LHV - T3 * Cp_gas)
        # But we need T3... let's use the combustor_energy_balance which returns T3 given FAR
        # We'll solve iteratively or just use the forward model:

        # Forward: given FAR, compute T3
        T3, FAR_computed = combustor_energy_balance(T2, T2, W_air, W_fuel)

        # Use computed FAR
        FAR = FAR_computed

        # Stagnation temperature - assume station 3 low Mach so T3_0 ≈ T3
        # More accurately: T03 = T3 + V3^2/2/Cp_gas, but we approximate
        P3 = P2  # assume pressure recovery = 1 for ideal, or apply a loss factor later

        # Gas mass flow
        W_gas = W_air * (1 + FAR)

        return {
            'T3': T3,
            'P3': P3,
            'T3_0': T3,  # approximation
            'P3_0': P3,  # approximation
            'FAR': FAR,
            'W_gas': W_gas,
        }

    def fuel_air_ratio(self, T2, W_air, T3_target=None, W_fuel=None):
        """Compute or verify fuel-air ratio.

        Parameters
        ----------
        T2 : float
            compressor exit temperature [K].
        W_air : float
            air mass flow [kg/s].
        T3_target : float, optional
            desired combustor exit temperature [K].
        W_fuel : float, optional
            fuel mass flow [kg/s].

        Returns
        -------
        FAR : float
            fuel-air ratio.
        """
        if W_fuel is not None:
            return W_fuel / W_air
        if T3_target is not None:
            return fuel_air_ratio(T3_target, T2, W_air)
        # default: not computable without more info
        raise ValueError("Either W_fuel or T3_target must be provided")


# ---------------------------------------------------------------------------
# Turbine component
# ---------------------------------------------------------------------------

class Turbine:
    """Turbine model extracting power from the gas stream.

    Parameters
    ----------
    eta_t : float
        Isentropic efficiency [0 to 1], default 0.86.
    gamma : float
        Specific heat ratio [-], default gamma_gas.
    R : float
        Gas constant [J/(kg·K)], default R_gas.

    Notes
    -----
    State stations:
      - station 3: turbine inlet (combustor exit)
      - station 4: turbine exit
    """

    def __init__(self, eta_t=0.86, gamma=None, R=None):
        self.eta_t = eta_t
        self.gamma = gamma if gamma else GAMMA_GAS
        self.R = R if R else R_GAS

    def compute(self, T3, P3, pr, W_gas):
        """Compute turbine exit state.

        Parameters
        ----------
        T3 : float
            Inlet stagnation temperature [K].
        P3 : float
            Inlet stagnation pressure [Pa].
        pr : float
            Pressure ratio P4/P3 (turbine pressure ratio, typically < 1).
        W_gas : float
            Gas mass flow rate [kg/s].

        Returns
        -------
        dict
            {
                'T4': exit static temperature [K],
                'P4': exit static pressure [Pa],
                'T4_0': exit stagnation temperature [K],
                'P4_0': exit stagnation pressure [Pa],
                'W_dot': turbine power [W],
                'pr': pressure ratio used,
            }
        """
        # Actual temperature drop
        t4 = turbine_temp_drop_actual(T3, pr, self.eta_t, self.gamma)

        # Exit static temperature
        # If we assume station 4 low Mach, T4 ≈ T4_0
        # But let's be more careful: we need static from stagnation.
        # Without Mach number, we'll approximate T4_static ≈ T4 (stagnation)
        # for low-Mach turbine exit.

        p4 = P3 / pr  # pr = P3/P4 > 1 per task convention

        # Gas power output
        p_dot = turbine_power(W_gas, T3, pr, self.eta_t, self.gamma)

        return {
            'T4': t4,
            'P4': p4,
            'T4_0': t4,  # approximation
            'P4_0': p4,  # approximation
            'W_dot': p_dot,
            'pr': pr,
        }

    def power(self, W_gas, T3, pr):
        """Compute turbine power output.

        Convenience method.
        """
        return turbine_power(W_gas, T3, pr, self.eta_t, self.gamma)


# ---------------------------------------------------------------------------
# Nozzle component (convergent only)
# ---------------------------------------------------------------------------

class Nozzle:
    """Convergent nozzle model.

    Parameters
    ----------
    gamma : float
        Specific heat ratio [-], default gamma_gas.
    R : float
        Gas constant [J/(kg·K)], default R_gas.

    Notes
    -----
    State stations:
      - station 5: nozzle inlet
      - station exit: nozzle exit
    """

    def __init__(self, gamma=None, R=None):
        self.gamma = gamma if gamma else GAMMA_GAS
        self.R = R if R else R_GAS

    def compute(self, P5_0, T5_0, m_dot):
        """Compute nozzle exit state.

        Parameters
        ----------
        P5_0 : float
            Inlet stagnation pressure [Pa].
        T5_0 : float
            Inlet stagnation temperature [K].
        m_dot : float
            Gas mass flow rate [kg/s].

        Returns
        -------
        dict
            {
                'M_exit': exit Mach number [-],
                'T_exit': exit static temperature [K],
                'P_exit': exit static pressure [Pa],
                'V_exit': exit velocity [m/s],
                'rho_exit': exit static density [kg/m3],
                'choked': bool,
                'W_dot': mass flow verification [kg/s],
            }
        """
        # Critical (choked) pressure ratio
        pr_crit = nozzle_pressure_ratio_choked(self.gamma)

        # Check if flow is choked based on pressure ratio
        # If P5_static/P5_0 <= pr_crit, flow is choked at M=1
        # We need static pressure. Since we're given stagnation, let's assume
        # we need to find M first.

        # For a given stagnation condition, the flow chokes when the back
        # pressure is low enough. If the user provides a back pressure or
        # we assume the nozzle is operating at design condition where it's choked:

        # Compute critical temperature ratio
        t_crit = nozzle_temp_ratio_choked(self.gamma)  # T/T0 at M=1

        # If we assume the nozzle is choked (common design point):
        choked = True
        M_exit = 1.0
        t_ratio = t_crit

        # Static temperature
        T_exit = T5_0 * t_ratio

        # Static pressure
        P_exit = P5_0 * nozzle_pressure_ratio_choked(self.gamma)

        # Exit velocity
        V_exit = nozzle_exit_velocity(M_exit, T_exit, self.gamma, self.R)

        # Static density
        # rho = P / (R * T)
        rho_exit = P_exit / (self.R * T_exit)

        # Mass flow verification (for choked nozzle, depends on area which we don't have)
        # We'll just note it
        W_dot_verify = m_dot  # assume consistent

        return {
            'M_exit': M_exit,
            'T_exit': T_exit,
            'P_exit': P_exit,
            'V_exit': V_exit,
            'rho_exit': rho_exit,
            'choked': choked,
            'W_dot': W_dot_verify,
        }

    def is_choked(self, P_ratio):
        """Check if pressure ratio implies choked flow.

        Parameters
        ----------
        P_ratio : float
            P_exit / P0_inlet.

        Returns
        -------
        bool
            True if ratio <= critical ratio (choked).
        """
        crit = nozzle_pressure_ratio_choked(self.gamma)
        return P_ratio <= crit