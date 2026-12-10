# Single-spool turbojet cycle solver.
# Assembles component models (compressor, combustor, turbine, nozzle)
# and solves for the complete engine cycle given flight conditions and
# design parameters. Enforces compressor-turbine power balance and
# overall engine performance calculations.
# Model follows ideal/modified Brayton cycle with realistic component
# efficiencies. Supports both design-point and off-point analysis.
# Supports two nozzle types: 'convergent' (existing baseline) and
# 'convergent_divergent' (new C-D nozzle), each with constant- or
# variable-property thermodynamics.
from propulsiontwin.components import Compressor, Combustor, Turbine, Nozzle
from propulsiontwin.nozzle_cd import (
    NozzleGeometry,
    CDNozzleConstant,
    CDNozzleVariable,
    compute_nozzle_thrust,
    classify_expansion,
)
from propulsiontwin.thermo import (
    isentropic_temp_ratio,
    isentropic_pressure_ratio,
    isentropic_density_ratio,
    static_to_stag_temp,
    static_to_stag_pressure,
    stagnation_to_static_temp,
    stagnation_to_static_pressure,
    compressor_temp_rise_ideal,
    compressor_temp_rise_actual,
    brayton_efficiency,
    brayton_temp_ratio,
    tsfc,
    thermal_efficiency,
    propulsive_efficiency,
    overall_efficiency,
    gas_properties,
)
from propulsiontwin.constants import (
    T_STANDARD, P_STANDARD, RHO_STANDARD,
    GAMMA_AIR, R_AIR, GAMMA_GAS, R_GAS, LHV, FAR_STOICIOMETRIC,
)

# ---------------------------------------------------------------------------
# Turbojet cycle class
# ---------------------------------------------------------------------------

class TurbojetCycle:
    """Single-spool turbojet thermodynamic cycle solver.

    Stations (numbering from flight condition):
      0  : Freestream / inlet free-stream
      1   : Compressor inlet (after inlet)
      2   : Compressor exit
      3   : Combustor exit / turbine inlet
      4   : Turbine exit
      5   : Nozzle inlet
      exit: Nozzle exit

    Subscripts:
      - static: T1, P1, rho1, V1, M1
      - stagnation: T0, P0, rho0, V0, M0

    Nozzle configurations:
      - 'convergent': existing convergent nozzle (baseline)
      - 'convergent_divergent': new C-D nozzle

    Property models:
      - 'constant': constant Cp and gamma
      - 'variable': NASA Glenn temperature-dependent coefficients
    """

    def __init__(self):
        # Component instances
        self.compressor = Compressor()
        self.combustor = Combustor()
        self.turbine = Turbine()
        self.nozzle = Nozzle()

        # Cycle design parameters (overridden in solve())
        self.pr_compressor = 13.5
        self.pr_turbine = 2.86
        self.eta_c = 0.85
        self.eta_t = 0.86
        self.eta_comb = 1.0
        self.T3_target = 1600.0
        self.W_air_design = 20.0

        # Nozzle configuration
        self.nozzle_type = 'convergent'  # 'convergent' or 'convergent_divergent'
        self.property_model = 'constant'  # 'constant' or 'variable'
        self.epsilon = 4.0  # C-D nozzle expansion ratio (illustrative)

    def solve(self, flight_Mach=0.0, flight_alt_m=0, **design_params):
        """Solve the complete turbojet cycle.

        Parameters
        ----------
        flight_Mach : float
            Flight Mach number [-, default 0.0 sea level static].
        flight_alt_m : float
            Flight altitude [m], used for density adjustment (not full ISA model yet).
        **design_params : dict
            Design parameter overrides:
              - pr_compressor: compressor pressure ratio
              - pr_turbine: turbine pressure ratio magnitude
              - eta_comb: combustor efficiency
              - eta_c: compressor isentropic efficiency
              - eta_t: turbine isentropic efficiency
              - nozzle_type: 'convergent' or 'convergent_divergent'
              - property_model: 'constant' or 'variable'
              - epsilon: C-D nozzle expansion ratio (default 4.0)

        Returns
        -------
        dict
            Cycle results with station properties and performance metrics.
        """
        # Store design params
        if 'pr_compressor' in design_params:
            self.pr_compressor = design_params['pr_compressor']
        if 'pr_turbine' in design_params:
            self.pr_turbine = design_params['pr_turbine']
        if 'nozzle_type' in design_params:
            self.nozzle_type = design_params['nozzle_type']
        if 'property_model' in design_params:
            self.property_model = design_params['property_model']
        if 'epsilon' in design_params:
            self.epsilon = design_params['epsilon']

        self.M_0 = flight_Mach

        # --- Freestream static conditions ---
        if self.M_0 == 0:
            # Sea-level static conditions
            self.T_0 = T_STANDARD
            self.P_0 = P_STANDARD
            self.rho_0 = self.P_0 / (R_AIR * self.T_0)
        else:
            # TODO: implement standard atmosphere model
            self.T_0 = T_STANDARD
            self.P_0 = P_STANDARD
            self.rho_0 = self.P_0 / (R_AIR * self.T_0)

        # --- Step 1: Freestream (station 0) ---
        T0_freestream = self.T_0
        P0_freestream = self.P_0

        if self.M_0 > 0:
            T0_stag_0 = self.T_0
            T_static_0 = stagnation_to_static_temp(T0_stag_0, self.M_0, GAMMA_AIR)
            P_static_0 = stagnation_to_static_pressure(P0_freestream, self.M_0, GAMMA_AIR)
            rho_static_0 = P_static_0 / (R_AIR * T_static_0)
            V_0 = self.M_0 * ((GAMMA_AIR * R_AIR * T_static_0) ** 0.5)
        else:
            T_static_0 = self.T_0
            P_static_0 = self.P_0
            rho_static_0 = self.rho_0
            V_0 = 0.0
            T0_stag_0 = self.T_0

        # Flight speed (for ram drag and thrust calculations)
        V_flight = V_0

        # --- Step 2: Inlet (station 1) ---
        T1 = T_static_0
        P1 = P_static_0
        rho1 = rho_static_0
        V1 = V_0
        M1 = self.M_0

        T1_0 = static_to_stag_temp(T1, M1, GAMMA_AIR)
        P1_0 = static_to_stag_pressure(P1, M1, GAMMA_AIR)

        # --- Step 3: Compressor (station 2) ---
        pr_c = self.pr_compressor
        T2 = compressor_temp_rise_actual(T1, pr_c, self.compressor.eta_c, self.compressor.gamma)
        P2 = P1 * pr_c

        comp_result = self.compressor.compute(T1, P1, pr_c)
        T2 = comp_result['T2']
        P2 = comp_result['P2']

        T2_0 = static_to_stag_temp(T2, M1 if M1 > 0 else 0.0, self.compressor.gamma)
        P2_0 = static_to_stag_pressure(P2, M1 if M1 > 0 else 0.0, self.compressor.gamma)

        # --- Step 4: Combustor (station 3) ---
        T3_target = 1600.0
        from .constants import LHV, CP_AIR, CP_GAS
        FAR = (T3_target * CP_GAS - CP_AIR * T2) / (LHV - T3_target * CP_GAS)

        if FAR <= 0 or FAR > 0.1:
            FAR = 0.02

        W_air_design = 20.0
        W_fuel = FAR * W_air_design

        comb_result = self.combustor.compute(T2, P2, W_air_design, W_fuel)
        T3 = comb_result['T3']
        P3 = comb_result['P3']
        FAR = comb_result['FAR']
        W_gas = comb_result['W_gas']

        T3_0 = T3
        P3_0 = P3

        # --- Step 5: Turbine (station 4) ---
        W_dot_comp = self.compressor.power(W_air_design, T1, pr_c)

        delta_T_comp = T2 - T1
        delta_T_turb = (W_air_design * CP_AIR * delta_T_comp) / (W_gas * CP_GAS)
        T4 = T3_target - delta_T_turb

        pr_turb_ideal_denom = T3_target - delta_T_turb / self.turbine.eta_t
        if pr_turb_ideal_denom > 0 and pr_turb_ideal_denom < T3_target:
            pr_turb = (T3_target / pr_turb_ideal_denom) ** (self.turbine.gamma / (self.turbine.gamma - 1))
        else:
            pr_turb = self.pr_turbine

        turb_result = self.turbine.compute(T3_target, P3, pr_turb, W_gas)
        T4 = turb_result['T4']
        P4 = turb_result['P4']
        W_dot_turb = turb_result['W_dot']

        # --- Step 6: Nozzle (station 5 / exit) ---
        P5_0 = P4
        T5_0 = T4
        P_ambient = P_static_0  # ambient = freestream static pressure

        nozzle_result = None
        thrust_result = None

        if self.nozzle_type == 'convergent_divergent':
            # --- New C-D nozzle ---
            geometry = NozzleGeometry(epsilon=self.epsilon)

            if self.property_model == 'variable':
                nozzle_model = CDNozzleVariable(geometry, species='gas')
            else:
                nozzle_model = CDNozzleConstant(
                    geometry, gamma=GAMMA_GAS, R=R_GAS
                )

            nozzle_result = nozzle_model.compute(
                P5_0, T5_0, W_gas, P_ambient
            )

            # Extract nozzle results
            M_exit = nozzle_result['M_exit']
            T_exit = nozzle_result['T_exit']
            P_exit = nozzle_result['P_exit']
            V_exit = nozzle_result['V_exit']
            rho_exit = nozzle_result['rho_exit']
            choked = nozzle_result['choked']
            A_throat = nozzle_result['A_throat']
            A_exit = nozzle_result['A_exit']
            epsilon = nozzle_result['epsilon']

            # Thrust: keep all components separate
            thrust_result = compute_nozzle_thrust(
                m_dot_gas=W_gas,
                V_exit=V_exit,
                P_exit=P_exit,
                P_ambient=P_ambient,
                A_exit=A_exit,
                m_dot_air=W_air_design,
                V_flight=V_flight,
            )

            # Station 5 (nozzle inlet) - turbine exit stagnation
            T5_static = T4  # approximation
            P5_static = P4  # approximation

            # Station exit (nozzle exit)
            station_exit_T = T_exit
            station_exit_P = P_exit
            station_exit_M = M_exit
            station_exit_V = V_exit

        else:
            # --- Existing convergent nozzle (baseline) ---
            nozzle_result = self.nozzle.compute(P5_0, T5_0, W_gas)

            M_exit = nozzle_result['M_exit']
            T_exit = nozzle_result['T_exit']
            P_exit = nozzle_result['P_exit']
            V_exit = nozzle_result['V_exit']
            rho_exit = nozzle_result['rho_exit']
            choked = nozzle_result['choked']

            # Convergent nozzle: no explicit area, use m_dot / (rho * V) as effective area
            A_exit = W_gas / (rho_exit * V_exit) if rho_exit > 0 and V_exit > 0 else 0.0
            A_throat = A_exit  # convergent: throat = exit
            epsilon = 1.0

            # Thrust: keep all components separate (fix for existing nozzle too)
            thrust_result = compute_nozzle_thrust(
                m_dot_gas=W_gas,
                V_exit=V_exit,
                P_exit=P_exit,
                P_ambient=P_ambient,
                A_exit=A_exit,
                m_dot_air=W_air_design,
                V_flight=V_flight,
            )

            T5_static = T4
            P5_static = P4
            station_exit_T = T_exit
            station_exit_P = P_exit
            station_exit_M = M_exit
            station_exit_V = V_exit

        # --- Step 7: Performance calculations ---
        # Net thrust: F_net = F_gross + F_pressure - F_ram_drag
        # (NOT just gross momentum thrust)
        F_gross = thrust_result['F_gross']
        F_pressure = thrust_result['F_pressure']
        F_nozzle_gross = thrust_result['F_nozzle_gross']
        F_ram_drag = thrust_result['F_ram_drag']
        self.f_net = thrust_result['F_net']

        # Thermal efficiency
        eta_th = 0.0
        V0 = V_flight
        if self.pr_compressor > 0 and hasattr(self, 'compressor') and hasattr(self, 'turbine'):
            gamma = self.compressor.gamma if hasattr(self.compressor, 'gamma') else 1.4
            eta_brayton = 1.0 - self.pr_compressor ** (-(gamma - 1) / gamma)
            if V0 > 0 and self.f_net > 0 and W_fuel > 0 and LHV > 0:
                thrust_power = self.f_net * V0
                fuel_power = W_fuel * LHV
            else:
                thrust_power = 0.0
                fuel_power = 1.0
            eta_o = thrust_power / fuel_power
        else:
            eta_o = overall_efficiency(eta_th, eta_prop) if eta_th > 0 and eta_prop > 0 else 0.0

        # Specific thrust values
        specific_thrust_gross = F_gross / W_air_design
        specific_thrust_net = self.f_net / W_air_design

        # TSFC
        far_val = W_fuel / W_air_design if W_air_design > 0 else 0.0
        tsfc_val = far_val / specific_thrust_net if specific_thrust_net > 0 else 0.0

        # Propulsive efficiency
        if V0 > 0 and V_exit > 0:
            eta_prop = propulsive_efficiency(V_exit, V0)
        else:
            eta_prop = 0.0

        # Overall efficiency
        if V0 > 0 and self.f_net > 0 and W_fuel > 0 and LHV > 0:
            thrust_power = self.f_net * V0
            fuel_power = W_fuel * LHV
        else:
            thrust_power = 0.0
            fuel_power = 1.0

        # Expansion classification
        expansion_classification = None
        if nozzle_result is not None and 'expansion_classification' in nozzle_result:
            expansion_classification = nozzle_result['expansion_classification']
        elif P_exit is not None and P_ambient is not None:
            expansion_classification = classify_expansion(P_exit, P_ambient)

        # -----------------------------------------------------------------
        # Store all results
        # -----------------------------------------------------------------
        self.results = {
            # Flight condition
            'flight_Mach': self.M_0,
            'flight_alt_m': flight_alt_m,
            'V_flight': V_flight,
            'T0_static': T_static_0,
            'P0_static': P_static_0,
            'rho0_static': rho_static_0,

            # Station 0 (freestream)
            'station_0_T': T_static_0,

            # Station 1 (compressor inlet)
            'station_1_T': T1,
            'station_1_P': P1,
            'station_1_rho': rho1,
            'station_1_V': V1,
            'station_1_M': M1,

            # Station 2 (compressor exit)
            'station_2_T': T2,
            'station_2_P': P2,

            # Station 3 (combustor exit / turbine inlet)
            'station_3_T': T3,
            'station_3_P': P3,

            # Station 4 (turbine exit)
            'station_4_T': T4,
            'station_4_P': P4,

            # Station 5 (nozzle inlet)
            'station_5_T': T5_static,
            'station_5_P': P5_static,

            # Station exit (nozzle exit)
            'station_exit_T': station_exit_T,
            'station_exit_P': station_exit_P,
            'station_exit_M': station_exit_M,
            'station_exit_V': station_exit_V,

            # Nozzle configuration
            'nozzle_type': self.nozzle_type,
            'property_model': self.property_model,
            'epsilon': epsilon,
            'A_throat': A_throat,
            'A_exit': A_exit,
            'choked': choked,

            # Nozzle exit state
            'M_exit': M_exit,
            'T_exit': T_exit,
            'P_exit': P_exit,
            'rho_exit': rho_exit,
            'V_exit': V_exit,

            # Thrust components (kept separate)
            'F_gross': F_gross,
            'F_pressure': F_pressure,
            'F_nozzle_gross': F_nozzle_gross,
            'F_ram_drag': F_ram_drag,
            'net_thrust': self.f_net,

            # Performance metrics
            'specific_thrust_gross': specific_thrust_gross,
            'specific_thrust': specific_thrust_net,
            'TSFC': tsfc_val,
            'eta_th': eta_th,
            'eta_brayton': eta_brayton if 'eta_brayton' in dir() else 0.0,
            'eta_o': eta_o,
            'eta_prop': eta_prop,
            'overall_efficiency': eta_o,

            # Expansion classification
            'expansion_classification': expansion_classification,

            # Nozzle diagnostics (if available)
            'nozzle_diagnostics': nozzle_result.get('status', {}) if nozzle_result else {},
            'mass_flow_mismatch': nozzle_result.get('mass_flow_mismatch', 0.0) if nozzle_result else 0.0,
            'energy_residual': nozzle_result.get('energy_residual', 0.0) if nozzle_result else 0.0,
        }

        return self.results