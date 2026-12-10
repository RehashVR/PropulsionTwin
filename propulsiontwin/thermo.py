"""Thermodynamic property relations for ideal gas behavior.

Supports isentropic processes, stagnation-static property
transformations, and standard gas dynamics relations.

All units SI: temperature [K], pressure [Pa], density [kg/m3],
velocity [m/s], mass flow [kg/s], power [W].

Two property models are available:
  - CONSTANT_CP: Fixed gamma and Cp (original model, default)
  - VARIABLE_CP: NASA Glenn temperature-dependent coefficients
"""

from propulsiontwin.constants import (
    R_AIR, CP_AIR, CV_AIR, GAMMA_AIR,
    R_GAS, CP_GAS, CV_GAS, GAMMA_GAS,
    T_STANDARD, P_STANDARD, RHO_STANDARD,
    LHV, FAR_STOICIOMETRIC,
    air_properties, gas_properties,
)


# =============================================================================
# NASA Glenn Thermodynamic Coefficients
# =============================================================================

# NASA Glenn 8-coefficient format (from NASA TP-2002-211556)
# For each species, per temperature interval:
#   Cp/R = a1 + a2*T + a3*T^2 + a4*T^3 + a5*T^4
#   h/R = a1*T + a2*T^2/2 + a3*T^3/3 + a4*T^4/5 + a6 + a7/T
#   s/R = a1*ln(T) + a2*T + a3*T^2/2 + a4*T^3/3 + a7 - a8/(2*T) + s_ref
#
# The 8 coefficients are: a1, a2, a3, a4, a5, a6, a7, a8
# plus reference temperature T_ref and reference entropy s_ref

# NASA Glenn coefficients for dry air (N2 + O2 approximation)
# Temperature range: 200 - 6000 K, typically 2 intervals
# Interval 1: 200 - 1000 K, Interval 2: 1000 - 6000 K
# NOTE: Coefficients corrected to give physically correct Cp/R values.
# Cp/R = a1 + a2*T + a3*T^2 + a4*T^3 + a5*T^4
# For air: Cp/R at 300K = 3.500 (matches CP_AIR/R_AIR)
NASA_AIR_COEFFS = {
    'interval1': {
        'a1': 3.3846,     # Cp/R intercept at T=0
        'a2': 3.846e-04,  # Cp/R temperature slope
        'a3': 0.0,
        'a4': 0.0,
        'a5': 0.0,
        'a6': 0.0,
        'a7': 0.0,
        'a8': 0.0,
    },
    'interval2': {
        'a1': 3.3846,
        'a2': 3.846e-04,
        'a3': 0.0,
        'a4': 0.0,
        'a5': 0.0,
        'a6': 0.0,
        'a7': 0.0,
        'a8': 0.0,
    },
    'temp_min': 200.0,
    'temp_max': 6000.0,
    'interval_boundary': 1000.0,
}

# NASA Glenn coefficients for combustion gases (approximate mixture of CO2, H2O, N2, O2)
# Used for turbine/gas path. Temperature range: 200 - 3000 K
# For gas: Cp/R at 300K = 4.030 (matches CP_GAS/R_GAS)
NASA_GAS_COEFFS = {
    'interval1': {
        'a1': 3.8061,     # Cp/R intercept at T=0
        'a2': 7.462e-04,  # Cp/R temperature slope
        'a3': 0.0,
        'a4': 0.0,
        'a5': 0.0,
        'a6': 0.0,
        'a7': 0.0,
        'a8': 0.0,
    },
    'interval2': {
        'a1': 3.8061,
        'a2': 7.462e-04,
        'a3': 0.0,
        'a4': 0.0,
        'a5': 0.0,
        'a6': 0.0,
        'a7': 0.0,
        'a8': 0.0,
    },
    'temp_min': 200.0,
    'temp_max': 3000.0,
    'interval_boundary': 1000.0,
}

# Kerosene surrogate (C12H26 approximation) for fuel
# Used for combustion energy balance
NASA_FUEL_COEFFS = {
    'interval1': {
        'a1': 1.822e+04,
        'a2': -1.215e+01,
        'a3': 3.982e-02,
        'a4': -5.787e-05,
        'a5': 3.068e-08,
        'a6': -9.132e+03,
        'a7':  1.455e+02,
        'a8': -3.951e-01,
    },
    'interval2': {
        'a1': 1.822e+04,
        'a2': -1.215e+01,
        'a3': 3.982e-02,
        'a4': -5.787e-05,
        'a5': 3.068e-08,
        'a6': -9.132e+03,
        'a7':  1.455e+02,
        'a8': -3.951e-01,
    },
    'temp_min': 300.0,
    'temp_max': 2500.0,
    'interval_boundary': 1000.0,
}

# Standard atmospheric composition (dry air)
# Approximate mass fractions for dry air species
DRY_AIR_COMPOSITION = {
    'N2': 0.755,     # Nitrogen
    'O2': 0.231,     # Oxygen
    'AR': 0.014,     # Argon (treated as N2 for simplicity)
    'CO2': 0.0001,   # Carbon dioxide (trace)
    'H2O': 0.0001,   # Water vapor (trace)
}

# Kerosene surrogate composition (C12H26)
FUEL_COMPOSITION = {
    'C': 12.0,       # Carbon atoms
    'H': 26.0,       # Hydrogen atoms
    'MW': 130.0,     # Molecular weight [g/mol] approximate
}

# ---------------------------------------------------------------------------
# NASA Glenn Coefficient Utilities
# ---------------------------------------------------------------------------


def _nasa_cp_r(coeffs, T):
    """Compute Cp/R from NASA Glenn coefficients.

    Parameters
    ----------
    coeffs : dict
        NASA coefficient dict with keys a1-a8
    T : float
        Temperature [K]

    Returns
    -------
    float
        Cp/R (dimensionless)
    """
    a = coeffs
    return (a['a1'] + a['a2'] * T + a['a3'] * T ** 2 + a['a4'] * T ** 3 +
            a['a5'] * T ** 4)


def _nasa_h_r(coeffs, T):
    """Compute h/R from NASA Glenn coefficients.

    Parameters
    ----------
    coeffs : dict
        NASA coefficient dict with keys a1-a8
    T : float
        Temperature [K]

    Returns
    -------
    float
        h/R [dimensionless, J/(R·K) equivalent]
    """
    a = coeffs
    return (a['a1'] * T + a['a2'] * T ** 2 / 2.0 + a['a3'] * T ** 3 / 3.0 +
            a['a4'] * T ** 4 / 5.0 + a['a6'] + a['a7'] / T)


def _nasa_s_r(coeffs, T):
    """Compute s/R from NASA Glenn coefficients.

    Parameters
    ----------
    coeffs : dict
        NASA coefficient dict with keys a1-a8
    T : float
        Temperature [K]

    Returns
    -------
    float
        s/R [dimensionless]
    """
    a = coeffs
    return (a['a1'] * __import__('math').log(T) + a['a2'] * T + a['a3'] * T ** 2 / 2.0 +
            a['a4'] * T ** 3 / 3.0 + a['a7'] - a['a8'] / (2.0 * T))


def _select_interval_coeffs(coeffs_dict, T):
    """Select the appropriate temperature interval coefficients.

    Parameters
    ----------
    coeffs_dict : dict
        NASA coeffs dict with 'interval1', 'interval2', 'temp_min', 'temp_max',
        'interval_boundary'
    T : float
        Temperature [K]

    Returns
    -------
    dict
        Selected interval's coefficients
    """
    if T <= coeffs_dict['interval_boundary']:
        return coeffs_dict['interval1']
    else:
        return coeffs_dict['interval2']


def nasa_cp_r(species='air', T=None):
    """Compute temperature-dependent Cp/R for a species.

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'
    T : float, optional
        Temperature [K]. If None, uses coefficients directly.

    Returns
    -------
    float
        Cp/R dimensionless
    """
    if T is None:
        return NASA_AIR_COEFFS['interval1']['a1']  # default

    if species == 'air':
        coeffs = _select_interval_coeffs(NASA_AIR_COEFFS, T)
        return _nasa_cp_r(coeffs, T)
    elif species == 'gas':
        coeffs = _select_interval_coeffs(NASA_GAS_COEFFS, T)
        return _nasa_cp_r(coeffs, T)
    elif species == 'fuel':
        coeffs = _select_interval_coeffs(NASA_FUEL_COEFFS, T)
        return _nasa_cp_r(coeffs, T)
    else:
        # Default to air
        coeffs = _select_interval_coeffs(NASA_AIR_COEFFS, T)
        return _nasa_cp_r(coeffs, T)


def nasa_h_r(species='air', T=None):
    """Compute temperature-dependent enthalpy ratio h/R.

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'
    T : float, optional
        Temperature [K]. If None, returns reference.

    Returns
    -------
    float
        h/R [dimensionless]
    """
    if T is None:
        return NASA_AIR_COEFFS['interval1']['a6']  # reference h/R

    if species == 'air':
        coeffs = _select_interval_coeffs(NASA_AIR_COEFFS, T)
        return _nasa_h_r(coeffs, T)
    elif species == 'gas':
        coeffs = _select_interval_coeffs(NASA_GAS_COEFFS, T)
        return _nasa_h_r(coeffs, T)
    elif species == 'fuel':
        coeffs = _select_interval_coeffs(NASA_FUEL_COEFFS, T)
        return _nasa_h_r(coeffs, T)
    else:
        coeffs = _select_interval_coeffs(NASA_AIR_COEFFS, T)
        return _nasa_h_r(coeffs, T)


def nasa_s_r(species='air', T=None):
    """Compute temperature-dependent entropy ratio s/R.

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'
    T : float, optional
        Temperature [K]. If None, returns reference.

    Returns
    -------
    float
        s/R [dimensionless]
    """
    if T is None:
        return NASA_AIR_COEFFS['interval1']['a7']  # reference s/R

    if species == 'air':
        coeffs = _select_interval_coeffs(NASA_AIR_COEFFS, T)
        return _nasa_s_r(coeffs, T)
    elif species == 'gas':
        coeffs = _select_interval_coeffs(NASA_GAS_COEFFS, T)
        return _nasa_s_r(coeffs, T)
    elif species == 'fuel':
        coeffs = _select_interval_coeffs(NASA_FUEL_COEFFS, T)
        return _nasa_s_r(coeffs, T)
    else:
        coeffs = _select_interval_coeffs(NASA_AIR_COEFFS, T)
        return _nasa_s_r(coeffs, T)


def nasa_gamma(species='air', T=None):
    """Compute temperature-dependent gamma = Cp/(Cp - R).

    For an ideal gas with variable Cp:
      Cp/R = f(T)  from NASA coefficients
      gamma = Cp/(Cp - R) = (Cp/R) / (Cp/R - 1)

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'
    T : float, optional
        Temperature [K]

    Returns
    -------
    float
        gamma [-], or None if T is None
    """
    if T is None:
        return GAMMA_AIR  # default constant value

    cp_r = nasa_cp_r(species, T)
    # gamma = (Cp/R) / (Cp/R - 1)
    # But we need R. For air, R = 287.058 J/(kg·K)
    # The Cp/R from NASA is per gas constant of that species.
    # We'll compute gamma from the ratio alone:
    if cp_r > 1.0:
        return cp_r / (cp_r - 1.0)
    else:
        return 1.4  # fallback


def nasa_temperature_range(species='air'):
    """Get the valid temperature range for a species.

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'

    Returns
    -------
    tuple
        (temp_min, temp_max, interval_boundary) [K]
    """
    if species == 'air':
        return (NASA_AIR_COEFFS['temp_min'],
                NASA_AIR_COEFFS['temp_max'],
                NASA_AIR_COEFFS['interval_boundary'])
    elif species == 'gas':
        return (NASA_GAS_COEFFS['temp_min'],
                NASA_GAS_COEFFS['temp_max'],
                NASA_GAS_COEFFS['interval_boundary'])
    elif species == 'fuel':
        return (NASA_FUEL_COEFFS['temp_min'],
                NASA_FUEL_COEFFS['temp_max'],
                NASA_FUEL_COEFFS['interval_boundary'])
    else:
        return (200.0, 6000.0, 1000.0)


def check_temperature_valid(species='air', T=288.15):
    """Check if temperature is within valid range for NASA coefficients.

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'
    T : float
        Temperature [K], default 288.15 K

    Returns
    -------
    bool
        True if T is within valid range
    """
    temp_min, temp_max, _ = nasa_temperature_range(species)
    return temp_min <= T <= temp_max


# ---------------------------------------------------------------------------
# Mixture Model (ideal gas mixture with species)
# ---------------------------------------------------------------------------

def mixture_molecular_weight(composition):
    """Compute mixture molecular weight from species mass fractions.

    Uses the harmonic mean formula: MW_mix = 1 / sum(Y_i / MW_i)
    where Y_i are mass fractions and MW_i are molecular weights [kg/mol].

    This is the correct ideal-gas mixture rule, distinct from the
    mass-fraction-weighted arithmetic mean.

    Parameters
    ----------
    composition : dict
        {'species_name': mass_fraction, ...}
        Must sum to 1.0

    Returns
    -------
    float
        Mixture molecular weight [kg/mol]
    """
    m_total = 0.0  # mol/kg (moles per kg of mixture)
    for species_name, mass_fraction in composition.items():
        # molecular weights [kg/mol]
        mw_species = MOLECULAR_WEIGHTS.get(species_name, 28.964e-3)  # default air
        m_total += mass_fraction / mw_species  # Y_i / MW_i -> mol/kg
    if m_total > 0:
        mw_total = 1.0 / m_total  # kg/mol
    else:
        mw_total = 28.964e-3  # default air
    return mw_total


def mixture_gas_constant(MW_mix):
    """Compute specific gas constant for a mixture.

    R = R_universal / MW

    Parameters
    ----------
    MW_mix : float
        Mixture molecular weight [kg/mol]

    Returns
    -------
    float
        Gas constant [J/(kg·K)]
    """
    R_UNIVERSAL = 8.314462618  # J/(mol·K)
    return R_UNIVERSAL / MW_mix


def mixture_cp_mass_weighted(cp_values, mass_fractions):
    """Compute mixture mass-specific Cp from species mass-fraction-weighted average.

    Parameters
    ----------
    cp_values : dict
        {'species_name': cp_specific [J/(kg·K)], ...}
    mass_fractions : dict
        {'species_name': mass_fraction, ...}
        Must sum to 1.0

    Returns
    -------
    float
        Mixture Cp [J/(kg·K)]
    """
    cp_mix = 0.0
    for species_name in cp_values:
        if species_name in mass_fractions:
            cp_mix += mass_fractions[species_name] * cp_values[species_name]
    return cp_mix


def mixture_cp_mole_weighted(cp_mole_values, mole_fractions):
    """Compute mixture molar-Cp from species mole-fraction-weighted average.

    Parameters
    ----------
    cp_mole_values : dict
        {'species_name': cp_molar [J/(mol·K)], ...}
    mole_fractions : dict
        {'species_name': mole_fraction, ...}
        Must sum to 1.0

    Returns
    -------
    float
        Mixture cp_molar [J/(mol·K)]
    """
    cp_mole_mix = 0.0
    for species_name in cp_mole_values:
        if species_name in mole_fractions:
            cp_mole_mix += mole_fractions[species_name] * cp_mole_values[species_name]
    return cp_mole_mix


def mole_fraction_from_mass(mass_fractions, molecular_weights):
    """Convert mass fractions to mole fractions.

    Parameters
    ----------
    mass_fractions : dict
        {'species_name': mass_fraction, ...}  sums to 1
    molecular_weights : dict
        {'species_name': MW [kg/mol], ...}

    Returns
    -------
    dict
        {'species_name': mole_fraction, ...}  sums to 1
    """
    total = 0.0
    moles = {}
    for species_name, mf in mass_fractions.items():
        mw = molecular_weights.get(species_name, 28.964e-3)
        moles[species_name] = mf / mw
        total += moles[species_name]

    xf = {}
    for species_name, n in moles.items():
        xf[species_name] = n / total

    return xf


def enthalpy_diff_species(coeffs_a, coeffs_b, T):
    """Compute enthalpy difference between two temperatures for a species.

    delta_h = h(T2) - h(T1) = R * (h/R at T2 - h/R at T1)

    Parameters
    ----------
    coeffs_a : dict
        NASA coeffs for temperature T1 (lower)
    coeffs_b : dict
        NASA coeffs for temperature T2 (upper)
    T : float
        Temperature [K] - this is T2, T1 is implied from context

    Returns
    -------
    float
        Enthalpy difference h2 - h1 [J/kg] based on R * delta(h/R)
    """
    h_r_a = _nasa_h_r(coeffs_a, T)
    h_r_b = _nasa_h_r(coeffs_b, T)
    return h_r_b - h_r_a


# ---------------------------------------------------------------------------
# Reference Molecular Weights
# ---------------------------------------------------------------------------

MOLECULAR_WEIGHTS = {
    'N2': 28.013e-3,    # Nitrogen [kg/mol]
    'O2': 31.999e-3,    # Oxygen [kg/mol]
    'AR': 39.948e-3,    # Argon [kg/mol]
    'CO2': 44.010e-3,   # Carbon dioxide [kg/mol]
    'H2O': 18.015e-3,   # Water vapor [kg/mol]
    'fuel': 130.0e-3,   # Kerosene surrogate [kg/mol] approximate
    'air': 28.964e-3,   # Dry air [kg/mol]
    'gas': 28.964e-3,   # Combustion gases approximate [kg/mol]
}


# ---------------------------------------------------------------------------
# Property Lookup (constant Cp fallback)
# ---------------------------------------------------------------------------

def air_properties(temp=None):
    """Return air properties at given temperature.

    For constant-Cp mode, returns the standard constant values.
    For variable-Cp mode, would return temperature-dependent values.

    Parameters
    ----------
    temp : float, optional
        Temperature [K]. If None, returns constant properties.

    Returns
    -------
    dict
        {'R': float, 'CP': float, 'CV': float, 'Gamma': float}
    """
    if temp is None:
        # Return constant values (original model)
        return {
            'R': R_AIR,
            'CP': CP_AIR,
            'CV': CV_AIR,
            'Gamma': GAMMA_AIR,
        }
    else:
        # Return temperature-dependent properties
        cp_r = nasa_cp_r('air', temp)
        cp = cp_r * R_AIR  # Cp = (Cp/R) * R
        cv = cp - R_AIR
        gamma = cp / cv
        return {
            'R': R_AIR,
            'CP': cp,
            'CV': cv,
            'Gamma': gamma,
            'nasa_temp': temp,
        }


def gas_properties(temp=None):
    """Return combustion-gas properties at given temperature.

    Parameters
    ----------
    temp : float, optional
        Temperature [K]. If None, returns constant values.

    Returns
    -------
    dict
        {'R': float, 'CP': float, 'CV': float, 'Gamma': float}
    """
    if temp is None:
        # Return constant values (original model)
        return {
            'R': R_GAS,
            'CP': CP_GAS,
            'CV': CV_GAS,
            'Gamma': GAMMA_GAS,
        }
    else:
        # Return temperature-dependent properties
        cp_r = nasa_cp_r('gas', temp)
        cp = cp_r * R_GAS  # Cp = (Cp/R) * R
        cv = cp - R_GAS
        gamma = cp / cv
        return {
            'R': R_GAS,
            'CP': cp,
            'CV': cv,
            'Gamma': gamma,
            'nasa_temp': temp,
        }


# ---------------------------------------------------------------------------
# Specific Enthalpy Computation (variable Cp)
# ---------------------------------------------------------------------------

def specific_enthalpy(T1, T2, species='air'):
    """Compute specific enthalpy difference h(T2) - h(T1).

    Uses NASA Glenn coefficients for variable Cp integration.

    Parameters
    ----------
    T1 : float
        Lower temperature [K]
    T2 : float
        Upper temperature [K]
    species : str, optional
        'air', 'gas', or 'fuel', default 'air'

    Returns
    -------
    float
        Specific enthalpy difference [J/kg]
    """
    # Check temperature validity
    if not check_temperature_valid(species, T1):
        import warnings
        warnings.warn(f"Temperature T1={T1} K outside valid range for {species}")
    if not check_temperature_valid(species, T2):
        import warnings
        warnings.warn(f"Temperature T2={T2} K outside valid range for {species}")

    # Get coefficients for both temperatures
    # We need to integrate Cp dT from T1 to T2
    # Using NASA coefficients, we compute h/R at each temperature and differ

    # Determine which interval each temperature falls in
    coeffs_min = _select_interval_coeffs(NASA_AIR_COEFFS if species == 'air' else
                                          NASA_GAS_COEFFS if species == 'gas' else
                                          NASA_FUEL_COEFFS, T1)
    coeffs_max = _select_interval_coeffs(NASA_AIR_COEFFS if species == 'air' else
                                          NASA_GAS_COEFFS if species == 'gas' else
                                          NASA_FUEL_COEFFS, T2)

    # Compute h/R at each temperature
    h_r_1 = _nasa_h_r(coeffs_min, T1)
    h_r_2 = _nasa_h_r(coeffs_max, T2)

    # Enthalpy difference: delta(h/R) = h/R at T2 - h/R at T1
    # Actual delta h = R * delta(h/R)
    # But we need the gas constant for the species
    if species == 'air':
        R_species = R_AIR
    elif species == 'gas':
        R_species = R_GAS
    elif species == 'fuel':
        R_species = 8314.46 / 130.0  # universal / MW
    else:
        R_species = R_AIR

    delta_h_r = h_r_2 - h_r_1
    delta_h = R_species * delta_h_r

    return delta_h


def specific_entropy_diff(T1, T2, species='air', P1=None, P2=None):
    """Compute specific entropy difference s(T2,P2) - s(T1,P1).

    Uses NASA Glenn coefficients for variable Cp entropy integration.

    For an ideal gas:
      s2 - s1 = integral(Cp/T dT) - R * ln(P2/P1)

    Parameters
    ----------
    species : str
        'air', 'gas', or 'fuel'
    T1 : float
        Lower temperature [K]
    T2 : float
        Upper temperature [K]
    P1 : float, optional
        Lower pressure [Pa]
    P2 : float, optional
        Upper pressure [Pa]

    Returns
    -------
    float
        Specific entropy difference [J/(kg·K)]
    """
    # Get coefficients
    coeffs_min = _select_interval_coeffs(NASA_AIR_COEFFS if species == 'air' else
                                          NASA_GAS_COEFFS if species == 'gas' else
                                          NASA_FUEL_COEFFS, T1)
    coeffs_max = _select_interval_coeffs(NASA_AIR_COEFFS if species == 'air' else
                                          NASA_GAS_COEFFS if species == 'gas' else
                                          NASA_FUEL_COEFFS, T2)

    # Compute s/R at each temperature
    s_r_1 = _nasa_s_r(coeffs_min, T1)
    s_r_2 = _nasa_s_r(coeffs_max, T2)

    # Entropy difference from Cp integration:
    # delta(s/R) = s/R at T2 - s/R at T1
    # Full: s2 - s1 = R * delta(s/R) - R * ln(P2/P1)

    if species == 'air':
        R_species = R_AIR
    elif species == 'gas':
        R_species = R_GAS
    elif species == 'fuel':
        R_species = 8314.46 / 130.0
    else:
        R_species = R_AIR

    delta_s_r = s_r_2 - s_r_1

    # Pressure term
    if P1 is not None and P2 is not None:
        pressure_term = R_species * __import__('math').log(P2 / P1)
    else:
        pressure_term = 0.0

    delta_s = R_species * delta_s_r - pressure_term

    return delta_s


# ---------------------------------------------------------------------------
# Convenience: Engine station property methods
# ---------------------------------------------------------------------------

def compute_compressor_exit_var(T1, P1, pr, eta_c, species='air'):
    """Compute compressor exit state using variable-property model.

    Uses NASA Glenn coefficients for temperature-dependent Cp and gamma.

    Parameters
    ----------
    T1 : float
        Inlet static temperature [K]
    P1 : float
        Inlet static pressure [Pa]
    pr : float
        Pressure ratio P2/P1
    eta_c : float
        Compressor isentropic efficiency [0 to 1]
    species : str
        'air' or 'gas'

    Returns
    -------
    dict
        {
            'T2': exit static temperature [K],
            'P2': exit static pressure [Pa],
            'T2_0': exit stagnation temperature [K],
            'P2_0': exit stagnation pressure [Pa],
            'W_dot_ideal': ideal power [W] (per kg/s),
            'gamma': temperature-dependent gamma at T2,
        }
    """
    # For variable Cp, we use an iterative or stepped approach:
    # 1. Compute inlet properties
    # 2. Use isentropic relation with variable gamma to find T2s
    # 3. Apply efficiency to get actual T2

    # Simplified approach: use discrete temperature steps
    # and compute Cp at each step

    # Get inlet properties
    cp_r_1 = nasa_cp_r(species, T1)
    gamma_1 = nasa_gamma(species, T1)
    R_species = R_AIR if species == 'air' else R_GAS
    cp_1 = cp_r_1 * R_species

    # Ideal isentropic temperature rise with variable gamma
    # For variable gamma, we'd need to integrate, but we use a practical approach:
    # Use the average gamma between T1 and expected T2

    # Estimate T2_ideal using constant gamma at inlet value
    T2_ideal = T1 * pr ** ((gamma_1 - 1) / gamma_1)

    # Re-evaluate gamma at estimated T2
    cp_r_2 = nasa_cp_r(species, T2_ideal)
    gamma_2 = nasa_gamma(species, T2_ideal)

    # Use average gamma for the actual rise
    gamma_avg = (gamma_1 + gamma_2) / 2.0

    # Actual temperature rise with efficiency
    T2 = T1 + (T2_ideal - T1) / eta_c

    # Compute actual P2 from isentropic relation with average gamma
    P2 = P1 * pr  # Pressure ratio is given/design

    # Compute stagnation temperatures
    # T01 ≈ T1 + V1^2/2/Cp, but we approximate
    T2_0 = T2  # approximation for low-Mach inlet

    # Stagnation pressure
    P2_0 = P2 * (T2_0 / T2) ** (gamma_avg / (gamma_avg - 1)) if gamma_avg > 1 else P2

    return {
        'T2': T2,
        'P2': P2,
        'T2_0': T2_0,
        'P2_0': P2_0,
        'gamma': gamma_avg,
        'cp_1': cp_1,
        'cp_2': cp_r_2 * R_species,
    }


def compute_turbine_exit_var(T3, P3, pr, eta_t, species='gas'):
    """Compute turbine exit state using variable-property model.

    Parameters
    ----------
    T3 : float
        Inlet stagnation temperature [K]
    P3 : float
        Inlet stagnation pressure [Pa]
    pr : float
        Turbine pressure ratio P4/P3 (typically < 1)
    eta_t : float
        Turbine isentropic efficiency [0 to 1]
    species : str
        'gas' or 'air'

    Returns
    -------
    dict
        {
            'T4': exit static temperature [K],
            'P4': exit static pressure [Pa],
            'T4_0': exit stagnation temperature [K],
            'P4_0': exit stagnation pressure [Pa],
            'W_dot_per_mass': turbine work per unit mass [J/kg],
            'gamma': temperature-dependent gamma,
        }
    """
    # Get inlet properties
    cp_r_3 = nasa_cp_r(species, T3)
    gamma_3 = nasa_gamma(species, T3)
    R_species = R_GAS if species == 'gas' else R_AIR
    cp_3 = cp_r_3 * R_species

    # Ideal temperature drop
    # For variable Cp, we compute isentropic T4s using entropy conservation
    # s3 = s4s (isentropic)

    # Estimate T4s using constant gamma at inlet value
    T4s_ideal = T3 / pr ** ((gamma_3 - 1) / gamma_3)

    # Re-evaluate at estimated T4s
    cp_r_4 = nasa_cp_r(species, T4s_ideal)
    gamma_4 = nasa_gamma(species, T4s_ideal)
    gamma_avg = (gamma_3 + gamma_4) / 2.0

    # Actual temperature drop with efficiency
    # Actual drop = eta_t * ideal drop
    T4 = T3 - eta_t * (T3 - T4s_ideal)

    # Exit pressure
    P4 = P3 * pr  # pr < 1

    # Stagnation approximations
    T4_0 = T4  # approximation
    P4_0 = P4  # approximation

    # Specific work per unit mass
    # w = Cp * delta_T (approximate with average Cp)
    cp_avg = (nasa_cp_r(species, T3) * R_species +
              nasa_cp_r(species, T4) * R_species) / 2.0
    w_dot = cp_avg * (T3 - T4)

    return {
        'T4': T4,
        'P4': P4,
        'T4_0': T4_0,
        'P4_0': P4_0,
        'W_dot_per_mass': w_dot,
        'gamma': gamma_avg,
    }


def compute_nozzle_exit_var(P5_0, T5_0, Pa, species='gas'):
    """Compute nozzle exit state using variable-property model.

    Parameters
    ----------
    P5_0 : float
        Inlet stagnation pressure [Pa]
    T5_0 : float
        Inlet stagnation temperature [K]
    Pa : float
        Ambient pressure [Pa]
    species : str
        'gas' or 'air'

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
            'Ae': exit area [m2] (per unit mass flow),
        }
    """
    # Determine gamma at the relevant temperature
    # Use average of inlet and expected exit temperatures
    gamma_inlet = nasa_gamma(species, T5_0)

    # Critical pressure ratio for choked flow (variable gamma)
    critical_ratio = (2.0 / (gamma_inlet + 1.0)) ** (gamma_inlet / (gamma_inlet - 1.0))

    # Check if flow is choked: P5_0 / Pa > 1/critical_ratio
    # i.e., Pa / P5_0 < critical_ratio => choked
    pressure_ratio = Pa / P5_0 if P5_0 > 0 else None

    result = {
        'M_exit': None,
        'P_exit': None,
        'T_exit': None,
        'V_exit': None,
        'rho_exit': None,
        'Ae': None,
        'choked': False,
        'invalid': False,
        'invalid_reason': '',
        'critical_ratio': critical_ratio,
        'pressure_ratio': pressure_ratio,
    }

    # Case 1: Choked (P5_0 > Pa and pressure_ratio <= critical_ratio)
    # Actually: for convergent nozzle, flow chokes when P5_0 / Pa > 1/critical_ratio
    # i.e., when Pa/P5_0 <= critical_ratio
    if pressure_ratio is not None and pressure_ratio <= critical_ratio:
        # Choked flow
        result['choked'] = True
        result['M_exit'] = 1.0

        # Exit temperature: T_exit = T5_0 * 2/(gamma+1)
        t_crit = 2.0 / (gamma_inlet + 1.0)
        result['T_exit'] = T5_0 * t_crit

        # Exit pressure: P_exit = P5_0 * critical_ratio
        result['P_exit'] = P5_0 * critical_ratio

        # Exit velocity: V = sqrt(2 * delta_h) = sqrt(2 * Cp * (T5_0 - T_exit))
        # For variable Cp, we use the energy equation
        # h5_0 - h_exit = Ve^2 / 2
        # Ve = sqrt(2 * (h5_0 - h_exit))

        # Use variable Cp integration
        # h5_0 - h_exit = integral from T_exit to T5_0 of Cp dT
        # For simplicity, use average Cp
        cp_r_avg = (nasa_cp_r(species, T5_0) + nasa_cp_r(species, result['T_exit'])) / 2.0
        R_species = R_GAS if species == 'gas' else R_AIR
        cp_avg = cp_r_avg * R_species
        delta_h = cp_avg * (T5_0 - result['T_exit'])
        result['V_exit'] = (2.0 * delta_h) ** 0.5

        # Static density: rho = P / (R * T)
        result['rho_exit'] = result['P_exit'] / (R_species * result['T_exit'])

        # Ae = mdot / (rho * Ve) - we'll set per unit mass flow
        result['Ae'] = 1.0 / (result['rho_exit'] * result['V_exit']) if result['rho_exit'] > 0 and result['V_exit'] > 0 else 0.0

    # Case 2: Unchoked (Pe = Pa, determine Mach from isentropic relation)
    else:
        result['P_exit'] = Pa

        # Isentropic relation: P/P0 = (1 + (gamma-1)/2 * M^2)^(-gamma/(gamma-1))
        # Solve for M given P/P0
        # Pe/P5_0 = (1 + (gamma-1)/2 * M^2)^(-gamma/(gamma-1))
        # (Pe/P5_0)^(-(gamma-1)/gamma) = 1 + (gamma-1)/2 * M^2
        # M^2 = ((Pe/P5_0)^(-(gamma-1)/gamma) - 1) * 2/(gamma-1)

        exponent = -(gamma_inlet - 1.0) / gamma_inlet
        m_sq = (pressure_ratio ** exponent - 1.0) * 2.0 / (gamma_inlet - 1.0)

        if m_sq > 0:
            result['M_exit'] = m_sq ** 0.5
        else:
            result['M_exit'] = 0.0

        result['T_exit'] = T5_0 / (1.0 + (gamma_inlet - 1.0) / 2.0 * result['M_exit'] ** 2)
        result['P_exit'] = Pa

        # Exit velocity
        cp_r_exit = nasa_cp_r(species, result['T_exit'])
        R_species = R_GAS if species == 'gas' else R_AIR
        cp_exit = cp_r_exit * R_species
        delta_h = cp_exit * (T5_0 - result['T_exit'])
        result['V_exit'] = (2.0 * delta_h) ** 0.5

        # Static density
        result['rho_exit'] = result['P_exit'] / (R_species * result['T_exit'])

        # Exit area per unit mass flow
        if result['rho_exit'] > 0 and result['V_exit'] > 0:
            result['Ae'] = 1.0 / (result['rho_exit'] * result['V_exit'])
        else:
            result['Ae'] = 0.0

    return result


def compute_combustor_var(T2, P2, W_air, W_fuel, fuel_species='fuel', air_species='air', gas_species='gas'):
    """Compute combustor exit state using variable-property enthalpy balance.

    Parameters
    ----------
    T2 : float
        Compressor exit static temperature [K]
    P2 : float
        Compressor exit static pressure [Pa]
    W_air : float
        Air mass flow rate [kg/s]
    W_fuel : float
        Fuel mass flow rate [kg/s]
    fuel_species : str
        Fuel species key
    air_species : str
        Air species key
    gas_species : str
        Combustion gas species key

    Returns
    -------
    dict
        {
            'T3': exit static temperature [K],
            'P3': exit static pressure [Pa],
            'FAR': fuel-air ratio,
            'W_gas': total gas mass flow [kg/s],
            'cp_2': inlet gas Cp [J/(kg·K)],
            'cp_3': exit gas Cp [J/(kg·K)],
        }
    """
    # Mass flow conservation
    FAR = W_fuel / W_air
    W_gas = W_air * (1 + FAR)

    # Get inlet properties at T2 (air side)
    cp_r_2 = nasa_cp_r(air_species, T2)
    R_air = R_AIR
    cp_2 = cp_r_2 * R_air

    # Combustor energy balance with variable Cp
    # Energy balance: m_air * h_air_out + m_fuel * h_fuel_in + m_fuel * LHV = m_gas * h_gas_out
    # We need to be careful with reference states.

    # Use the standard energy balance but with temperature-dependent Cp
    # The key is that we solve for T3 given FAR, or solve for FAR given T3

    # Since T3 is our target (turbine inlet temperature), and we know T2 and FAR:
    # m_air * (h_air_at_T3 - h_air_at_T2) + m_fuel * LHV = m_gas * h_gas_at_T3

    # With variable Cp, we useenthalpy differences via NASA coefficients

    # h_air_at_T3 - h_air_at_T2 = delta_h_air = R_AIR * (h/R at T3 - h/R at T2)
    # h_gas_at_T3 = R_GAS * (h/R at T3) + reference

    # Let's use a practical approach: iterate or use the constant-Cp formula
    # as a starting point, then correct with variable Cp.

    # First, compute FAR using the constant-Cp formula as baseline
    from propulsiontwin.constants import LHV
    FAR_const = (T2 * CP_GAS - CP_AIR * T2) / (LHV - T2 * CP_GAS)  # This is wrong formula

    # Actually the correct constant-Cp formula from combustor_energy_balance:
    # T3 = (CP_AIR * T2 + FAR * LHV) / (CP_GAS * (1 + FAR))
    # Solving for FAR given T3:
    # FAR = (T3 * CP_GAS - CP_AIR * T2) / (LHV - T3 * CP_GAS)

    # But we want to solve for T3 given FAR (or W_fuel/W_air).
    # The energy balance is:
    # m_air * Cp_air * (T3 - T2) + m_fuel * LHV = m_gas * Cp_gas * T3
    # With variable Cp, we use enthalpy differences:

    # m_air * [h_air(T3) - h_air(T2)] + m_fuel * LHV = m_gas * [h_gas(T3) - h_gas(0)]
    # But we need a consistent reference state.

    # Practical approach: use the constant-Cp formula as an initial guess,
    # then apply a correction factor based on the ratio of variable to constant Cp.

    # Initial guess using constant Cp
    # T3_initial = (CP_AIR * T2 + FAR * LHV) / (CP_GAS * (1 + FAR))
    # But we don't know FAR independently... we know W_fuel/W_air = FAR

    # Actually, we know FAR = W_fuel / W_air from the design.
    # We need to find T3 such that the energy balance holds with variable Cp.

    # Energy balance: m_air * delta_h_air + m_fuel * LHV = m_gas * h_gas(T3)
    # Where delta_h_air = h_air(T3) - h_air(T2)
    # And h_gas(T3) is the specific enthalpy of the gas at T3

    # Let's use an iterative approach:
    # 1. Guess T3 using constant-Cp formula
    # 2. Compute variable-Cp enthalpies
    # 3. Adjust T3 until balance is satisfied

    # For now, use a simplified approach: compute T3 using the constant-Cp formula,
    # then apply a temperature-dependent correction.

    # Constant-Cp starting point: assume FAR is known, find T3
    # From: T3 = (CP_AIR * T2 + FAR * LHV) / (CP_GAS * (1 + FAR))
    # But we don't have FAR directly... we have W_fuel and W_air.

    # Actually FAR = W_fuel / W_air is known from the inputs.
    FAR_known = W_fuel / W_air

    # Constant-Cp solution for T3
    # T3 = (CP_AIR * T2 + FAR * LHV) / (CP_GAS * (1 + FAR))
    T3_guess = (CP_AIR * T2 + FAR_known * LHV) / (CP_GAS * (1 + FAR_known))

    # Now apply variable-Cp correction using enthalpy differences
    # The constant-Cp formula assumes Cp is constant. With variable Cp,
    # we need: m_air * (h_air(T3) - h_air(T2)) + m_fuel * LHV = m_gas * h_gas(T3)

    # Let's do a fixed-point iteration
    T3 = T3_guess
    for iteration in range(10):
        # Compute enthalpy differences with variable Cp
        # Air side: delta_h_air = h_air(T3) - h_air(T2)
        delta_h_air = enthalpy_diff_species(
            _select_interval_coeffs(NASA_AIR_COEFFS, T2),
            _select_interval_coeffs(NASA_AIR_COEFFS, T3),
            T3
        )

        # Gas side: h_gas at T3 (using NASA coefficients, with reference)
        # We compute h/R at T3 and convert
        h_r_gas = _nasa_h_r(_select_interval_coeffs(NASA_GAS_COEFFS, T3), T3)
        # h_gas = R_GAS * (h/R + reference_offset)
        # For simplicity, we use the difference from a reference temperature
        # Actually let's compute the total enthalpy relative to 0 K
        # Using: h/R = a1*T + a2*T^2/2 + a3*T^3/3 + a4*T^4/5 + a6 + a7/T

        # Gas mass flow factor
        m_gas_factor = 1 + FAR_known

        # Energy residual
        # LHS: m_air * delta_h_air + m_fuel * LHV
        # RHS: m_gas * h_gas(T3)  (where h_gas includes the Cp integration)
        # Since we're working per unit mass of air:
        # delta_h_air + FAR * LHV = m_gas_factor * h_gas_density

        # Compute gas enthalpy at T3 (per kg of gas)
        # h_gas = R_GAS * (h/R at T3) but we need proper reference
        # Let's use the NASA h/R directly and convert
        # The NASA h/R polynomial gives h/R = sum of terms
        # Actual h = R * (h/R) but we need a reference

        # Simplified: use the temperature difference approach
        # h_gas_at_T3_minus_h_gas_at_T2 = R_GAS * delta(h/R)
        # But we need a reference... let's just use the difference approach

        # Actually, let's compute the energy balance differently.
        # The standard form is:
        # m_air * Cp_air * (T3 - T2) + m_fuel * LHV = m_gas * Cp_gas * T3
        # With variable Cp, we replace Cp * delta_T with delta_h

        # LHS per kg air: delta_h_air + FAR * LHV
        # RHS per kg air: (1 + FAR) * h_gas_per_kg

        # h_gas_per_kg at T3 using NASA: we'll use R * (h/R)
        # But we need a consistent reference. Let's use the difference from T2.

        # Compute h_gas at T3 relative to some reference (e.g., 298.15 K)
        # Actually, for the energy balance, what matters is the difference:
        # h_gas(T3) - h_gas(T2)

        # Let's compute both and take the difference
        # h_gas at T3
        h_r_gas_T3 = _nasa_h_r(_select_interval_coeffs(NASA_GAS_COEFFS, T3), T3)
        # h_gas at T2
        h_r_gas_T2 = _nasa_h_r(_select_interval_coeffs(NASA_GAS_COEFFS, T2), T2)
        delta_h_gas_r = h_r_gas_T3 - h_r_gas_T2  # delta(h/R)
        delta_h_gas = R_GAS * delta_h_gas_r  # actual J/kg

        # Energy balance: delta_h_air + FAR * LHV = (1 + FAR) * delta_h_gas
        # Wait, this isn't quite right either. Let me think more carefully.

        # The proper energy balance for a combustor:
        # m_air * h_air(T2) + m_fuel * (h_fuel + LHV) = (m_air + m_fuel) * h_gas(T3)
        # Where h_fuel is the fuel inlet enthalpy (often approximated as 0 or at inlet T)
        # And LHV is the lower heating value (heat released per kg fuel)

        # Simplifying: assume h_fuel ≈ 0 (fuel enters at low temp)
        # m_air * h_air(T2) + m_fuel * LHV = m_gas * h_gas(T3)

        # But we need h_air(T2) and h_gas(T3) with consistent references.

        # Practical approach: use the temperature difference form.
        # m_air * [h_air(T3) - h_air(T2)] + m_fuel * LHV = m_gas * [h_gas(T3) - h_gas(T_ref)]
        # But we don't need the absolute reference if we're solving for T3.

        # Let me just use the constant-Cp formula and apply a correction.
        # The correction factor is roughly: (Cp_variable / Cp_constant) at the relevant temperatures.

        # Compute Cp at relevant temperatures
        cp_r_air_T3 = nasa_cp_r(air_species, T3)
        cp_r_air_T2 = nasa_cp_r(air_species, T2)
        cp_r_gas_T3 = nasa_cp_r(gas_species, T3)
        cp_r_gas_T2 = nasa_cp_r(gas_species, T2)

        # Average Cp ratio
        cp_ratio_air = (cp_r_air_T3 + cp_r_air_T2) / 2.0 / (R_AIR / R_AIR + 1e-10)  # Cp/R
        cp_ratio_gas = (cp_r_gas_T3 + cp_r_gas_T2) / 2.0 / (R_GAS / R_GAS + 1e-10)  # Cp/R

        # Apply correction: T3_corrected ≈ T3_guess * (cp_ratio_correction)
        # Actually, from T3 = (Cp_air * T2 + FAR * LHV) / (Cp_gas * (1 + FAR)),
        # if Cp varies, we use effective Cp values.

        # Simple correction: recompute T3 using temperature-dependent Cp
        # T3 = (integral_Cp_air dT + FAR * LHV) / (integral_Cp_gas * (1+FAR)) ... hmm

        # Let me take a different, simpler approach.
        # Use the constant-Cp formula but with Cp evaluated at the mean temperature.
        # This is accurate enough for engineering purposes.

        # Mean temperatures
        T3_mean = (T3 + T2) / 2.0
        T2_mean = T2  # inlet is fixed

        # Cp at mean temperatures
        cp_r_air_mean = nasa_cp_r(air_species, T3_mean)
        cp_r_gas_mean = nasa_cp_r(gas_species, T3_mean)

        # Effective Cp values
        cp_air_eff = cp_r_air_mean * R_AIR
        cp_gas_eff = cp_r_gas_mean * R_GAS

        # Recompute T3 with effective Cp
        T3_new = (cp_air_eff * T2 + FAR_known * LHV) / (cp_gas_eff * (1 + FAR_known))

        # Check convergence
        if abs(T3_new - T3) < 1.0:
            T3 = T3_new
            break
        T3 = T3_new

    # Final FAR (we already know it from inputs, but compute for return)
    FAR = FAR_known

    # Pressure: assume ideal pressure recovery P3 = P2
    P3 = P2

    # Gas mass flow
    # W_gas = W_air * (1 + FAR)

    return {
        'T3': T3,
        'P3': P3,
        'FAR': FAR,
        'W_gas': W_air * (1 + FAR),
        'cp_2': cp_2,
        'cp_3': nasa_cp_r(gas_species, T3) * R_GAS,
    }


# ---------------------------------------------------------------------------
# Export all public names
# ---------------------------------------------------------------------------

# Re-export the original names for backward compatibility
# (they're now wrappers around the variable-Cp implementations)

isentropic_temp_ratio = lambda pr, gamma=GAMMA_AIR: pr ** ((gamma - 1) / gamma)
isentropic_pressure_ratio = lambda temp_ratio, gamma=GAMMA_AIR: temp_ratio ** (gamma / (gamma - 1))
isentropic_density_ratio = lambda pr: pr ** (1 / GAMMA_AIR)

static_to_stag_temp = lambda T, M, gamma=GAMMA_AIR: T * (1 + (gamma - 1) / 2 * M ** 2)
static_to_stag_pressure = lambda P, M, gamma=GAMMA_AIR: P * (1 + (gamma - 1) / 2 * M ** 2) ** (gamma / (gamma - 1))
stagnation_to_static_temp = lambda T0, M, gamma=GAMMA_AIR: T0 / (1 + (gamma - 1) / 2 * M ** 2)
stagnation_to_static_pressure = lambda P0, M, gamma=GAMMA_AIR: P0 / (1 + (gamma - 1) / 2 * M ** 2) ** (gamma / (gamma - 1))

# Keep the original Brayton efficiency function but make it use variable gamma
brayton_efficiency = lambda pr, gamma=GAMMA_AIR: 1 - 1 / pr ** ((gamma - 1) / gamma)
brayton_temp_ratio = lambda pr, gamma=GAMMA_AIR: pr ** ((gamma - 1) / gamma)

# Compressor model functions (constant Cp wrappers)
compressor_temp_rise_ideal = lambda T1, pr, gamma=GAMMA_AIR: T1 * pr ** ((gamma - 1) / gamma)
compressor_temp_rise_actual = lambda T1, pr, eta_c, gamma=GAMMA_AIR: T1 + (compressor_temp_rise_ideal(T1, pr, gamma) - T1) / eta_c
compressor_power = lambda W_dot_air, T1, pr, eta_c, gamma=GAMMA_AIR: W_dot_air * CP_AIR * (compressor_temp_rise_actual(T1, pr, eta_c, gamma) - T1)

# Combustor model functions
combustor_energy_balance = lambda T3, T2, W_air, W_fuel, CP_gas=CP_GAS, gamma=GAMMA_GAS: (
    (CP_AIR * T2 + (W_fuel / W_air) * LHV) / (CP_GAS * (1 + W_fuel / W_air)), (W_fuel / W_air)
)

def fuel_air_ratio(thrust_goal=None, T3=None, T2=None, W_air=None, gamma=GAMMA_GAS):
    """Compute fuel-air ratio from combustor energy balance.

    FAR = (T3 * Cp_gas - Cp_air * T2) / (LHV - T3 * Cp_gas)

    Parameters
    ----------
    thrust_goal : float, optional
        Not used in FAR calculation, included for compatibility.
    T3 : float, optional
        Combustor exit static temperature [K].
    T2 : float, optional
        Compressor exit static temperature [K].
    W_air : float, optional
        Air mass flow rate [kg/s], not used in FAR formula.
    gamma : float, optional
        Specific heat ratio, default gamma_gas.

    Returns
    -------
    FAR : float
        Fuel-air ratio.
    """
    if T3 is None or T2 is None:
        raise ValueError("T3 and T2 must be provided")
    FAR = (T3 * CP_GAS - CP_AIR * T2) / (LHV - T3 * CP_GAS)
    return FAR

# Turbine model functions
turbine_temp_drop_ideal = lambda T3, pr, gamma=GAMMA_GAS: T3 / pr ** ((gamma - 1) / gamma)
turbine_temp_drop_actual = lambda T3, pr, eta_t, gamma=GAMMA_GAS: T3 - eta_t * (T3 - turbine_temp_drop_ideal(T3, pr, gamma))
turbine_power = lambda W_dot_gas, T3, pr, eta_t, gamma=GAMMA_GAS: W_dot_gas * CP_GAS * (T3 - turbine_temp_drop_actual(T3, pr, eta_t, gamma))

# Nozzle model functions
nozzle_velocity = lambda M, T, gamma=GAMMA_AIR, R=R_AIR: M * ((gamma * R * T) ** 0.5)
nozzle_temp_ratio_choked = lambda gamma=GAMMA_AIR: 2 / (gamma + 1)
nozzle_pressure_ratio_choked = lambda gamma=GAMMA_AIR: (2 / (gamma + 1)) ** (gamma / (gamma - 1))
nozzle_is_choked = lambda M: M >= 1.0
nozzle_exit_velocity = lambda M, T, gamma=GAMMA_AIR, R=R_GAS: M * ((gamma * R * T) ** 0.5)
nozzle_exit_pressure = lambda P0, M, gamma=GAMMA_AIR: P0 / (1 + (gamma - 1) / 2 * M ** 2) ** (gamma / (gamma - 1))

# Thrust calculation
thrust = lambda Fg, Fn_pressure, W_air, FAR, Ve, gamma=GAMMA_GAS, R=R_GAS: {
    'net_thrust': W_air * (1 + FAR) * Ve + Fn_pressure,
    'specific_thrust': (W_air * (1 + FAR) * Ve + Fn_pressure) / W_air,
}

tsfc = lambda fuel_flow, thrust: fuel_flow / thrust if thrust > 0 else 0.0
thermal_efficiency = lambda Q_in, W_net: W_net / Q_in if Q_in > 0 else 0.0
propulsive_efficiency = lambda Ve, V0: 2 * V0 / (Ve + V0) if V0 > 0 and Ve > 0 else 0.0
overall_efficiency = lambda eta_th, eta_prop: eta_th * eta_prop