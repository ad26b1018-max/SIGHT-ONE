"""
Math to Speech Utility for Screen Readers & Audio Synthesis.
Translates mathematical formulas, symbols, and expressions into unambiguous spoken English.
"""

import re

MATH_REPLACEMENTS = [
    (r"\bfrac\{([^}]+)\}\{([^}]+)\}", r"the fraction with numerator \1, over denominator \2"),
    (r"(\w+)\^2\b", r"\1 squared"),
    (r"(\w+)\^3\b", r"\1 cubed"),
    (r"(\w+)\^\{([^}]+)\}", r"\1 raised to the power of \2"),
    (r"(\w+)\^(\w+)", r"\1 raised to the power of \2"),
    (r"\\sqrt\{([^}]+)\}", r"square root of \1"),
    (r"\\sqrt\[(\d+)\]\{([^}]+)\}", r"\1th root of \2"),
    (r"\\int_\{([^}]+)\}\^\{([^}]+)\}", r"definite integral from \1 to \2 of"),
    (r"\\sum_\{([^}]+)\}\^\{([^}]+)\}", r"summation from \1 to \2 of"),
    (r"\\pi\b", "pi"),
    (r"\\theta\b", "theta"),
    (r"\\alpha\b", "alpha"),
    (r"\\beta\b", "beta"),
    (r"\\lambda\b", "lambda"),
    (r"\\mu\b", "mu"),
    (r"\\sigma\b", "sigma"),
    (r"\\Delta\b", "Delta"),
    (r"\\delta\b", "delta"),
    (r"\\approx\b", "is approximately equal to"),
    (r"\\neq\b", "is not equal to"),
    (r"\\leq\b", "is less than or equal to"),
    (r"\\geq\b", "is greater than or equal to"),
    (r"\\in\b", "is an element of"),
    (r"\\infty\b", "infinity"),
    (r"\\pm\b", "plus or minus"),
    (r"\\times\b", "multiplied by"),
    (r"\\div\b", "divided by"),
    (r"\\cdot\b", "dot product"),
    (r"\b<=\b", "is less than or equal to"),
    (r"\b>=\b", "is greater than or equal to"),
    (r"\b!=\b", "is not equal to"),
    (r"\b==\b", "is equal to"),
    (r"=", "equals"),
    (r"\+", "plus"),
    (r"\*", "times"),
    (r"/", "divided by"),
]

def make_math_spoken(text: str) -> str:
    """
    Convert a mathematical formula or explanation into spoken text
    suitable for visually impaired students listening to TTS.
    """
    if not text:
        return ""
    result = text
    for pattern, replacement in MATH_REPLACEMENTS:
        result = re.sub(pattern, replacement, result)
    # Clean up double spaces
    result = re.sub(r"\s+", " ", result).strip()
    return result
