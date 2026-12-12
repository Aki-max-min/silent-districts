"""Fixed-vintage female population sensitivity calculations."""


def registration_rate(case_counts, female_population, years, scale):
    if years < 1 or scale <= 0 or not female_population.gt(0).all():
        raise ValueError("Positive window, scale and Census female exposure are required")
    return (scale * case_counts / (years * female_population)).astype("Float64")
