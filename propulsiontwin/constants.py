"""Physical constants and reference data in SI units."""

# Gas constant for dry air [J/(kg·K)]
R_AIR = 287.058

# Specific heat ratio for dry air (constant range)
GAMMA_AIR = 1.4

# Specific heat at constant pressure for dry air [J/(kg·K)]
CP_AIR = GAMMA_AIR * R_AIR / (GAMMA_AIR - 1)

# Specific heat at constant volume for dry air [J/(kg·K)]
CV_AIR = CP_AIR - R_AIR

# Gas constant for combustion gases [J/(kg·K)]
# Approximate value assuming combustion gases behave similarly to air
R_GAS = 287.058

# Specific heat ratio for combustion gases (constant range)
GAMMA_GAS = 1.33

# Specific heat at constant pressure for combustion gases [J/(kg·K)]
CP_GAS = GAMMA_GAS * R_GAS / (GAMMA_GAS - 1)

# Specific heat at constant volume for combustion gases [J/(kg·K)]
CV_GAS = CP_GAS - R_GAS

# Standard temperature [K]
T_STANDARD = 288.15

# Standard pressure [Pa]
P_STANDARD = 101325.0

# Standard density [kg/m3]
RHO_STANDARD = P_STANDARD / (R_AIR * T_STANDARD)

# Gravitational acceleration [m/s2]
G = 9.80665

# Gas constant for fuel vapor (approximate) [J/(kg·K)]
# Kerosene-type jet fuel approximate molecular weight ~130 g/mol
R_FUEL = 8314.46 / 130.0  # universal gas constant / MW

# Lower heating value of jet fuel [J/kg]
# Approximate value for Jet-A-1
LHV_JET_FUEL = 43.0e6  # 43 MJ/kg

# Molecular weight of air [kg/mol]
MW_AIR = 28.964e-3

# Molecular weight of combustion gases [kg/mol]
MW_GAS = 28.964e-3  # approximate

# Ratio of specific heats for air
GAMMA = 1.4

# Ratio of specific heats for combustion gases
GAMMA_G = 1.33

# Universal gas constant [J/(kmol·K)]
R_UNIVERSAL = 8314.462618


# Fuel properties
# Lower heating value [J/kg]
LHV = 43.0e6

# Stoichiometric fuel-air ratio for typical jet combustion
FAR_STOICIOMETRIC = 0.0667  # approximately 1:15


def air_properties(temp):
    """Return air properties at given temperature.

    Parameters
    ----------
    temp : float
        Temperature in Kelvin.

    Returns
    -------
    dict
        Dictionary with R, CP, CV, Gamma values.
    """
    return {
        'R': R_AIR,
        'CP': CP_AIR,
        'CV': CV_AIR,
        'Gamma': GAMMA_AIR,
    }


def gas_properties(temp):
    """Return combustion-gas properties at given temperature.

    Parameters
    ----------
    temp : float
        Temperature in Kelvin.

    Returns
    -------
    dict
        Dictionary with R, CP, CV, Gamma values.
    """
    return {
        'R': R_GAS,
        'CP': CP_GAS,
        'CV': CV_GAS,
        'Gamma': GAMMA_GAS,
    }